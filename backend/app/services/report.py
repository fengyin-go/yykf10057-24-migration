"""校验报告领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用；
管道路由：report(生成校验报告) → 汇总规则执行结果。

新版数据库中，校验行数/通过行数/异常行数在保留旧字符串原字段的同时，
额外保存可验证整数（*_整数）并出具字段迁移回执；旧客户端登记方式继续可用。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.report_migration import (
    NUMERIC_FIELD_MAP,
    ORIGIN_LEGACY,
    ORIGIN_NEW,
    manager,
    require_int,
)
from app.store import store


class ReportService(BaseModuleService):
    MODULE = "report"
    ENTITY = "校验报告"
    OPERATION_TERM = "签收报告"
    ACTION_HOLD = None
    LIST_FIELDS = ["任务编号", "校验行数", "通过行数", "异常行数", "登记编号", "负责人", "生效版本", "附注"]
    REQUIRED_FIELDS = ["任务编号", "校验行数", "通过行数"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"签收报告": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        """登记报告：自动识别新登记方式（整数）与旧客户端登记（字符串）。

        两种方式都保留旧字符串原字段，并由迁移管理器出具整数字段回执。
        """
        missing: list[str] = []
        if not str(values.get("任务编号") or "").strip():
            missing.append("任务编号")

        int_keys = set(NUMERIC_FIELD_MAP.values())
        uses_integer_form = any(values.get(key) is not None for key in int_keys)
        if uses_integer_form:
            # 新登记方式：三个整数必须全部可验证，含义不明直接拒绝，不落成待校正。
            for legacy_field, int_field in NUMERIC_FIELD_MAP.items():
                if values.get(int_field) is None:
                    missing.append(legacy_field)
                    continue
                try:
                    require_int(values[int_field], legacy_field)
                except ValueError:
                    missing.append(legacy_field)
        else:
            # 旧客户端登记：沿用原必填契约，计数字段以字符串提交。
            for field in ("校验行数", "通过行数"):
                if not str(values.get(field) or "").strip():
                    missing.append(field)
        if missing:
            return None, missing

        origin = ORIGIN_NEW if uses_integer_form else ORIGIN_LEGACY
        entry = manager.register_report(values, origin=origin)
        return entry, []

    def generate_pipeline_report(
        self, task_ref: str, rule_results: list[dict[str, Any]]
    ) -> dict[str, Any]:
        """根据管道规则执行结果生成校验报告（新登记方式，整数可验证）。"""
        total = len(rule_results)
        passed = sum(1 for r in rule_results if r.get("passed"))
        failed = total - passed
        report = manager.register_report(
            {
                "任务编号": task_ref,
                "校验行数_整数": total,
                "通过行数_整数": passed,
                "异常行数_整数": failed,
                "登记编号": f"RPT-{task_ref}",
                "负责人": "pipeline",
                "生效版本": "1.0",
                "附注": f"管道生成: 通过{passed}/{total}",
            },
            origin=ORIGIN_NEW,
        )
        # 管理器事务已提交，报告状态在后续事务中正式落库。
        with store.edit("report"):
            stored = store.find("report", report["id"])
            stored["status"] = "已确认"
            stored["pending"] = False
            stored["abnormal"] = failed > 0
            report = stored
        return {"ok": True, "report": report, "passed": passed, "failed": failed}

    # ------------------------------------------------------------------
    # 更正两阶段入口：受理后由原入口或新环境凭原请求确认，仅一次正式修改
    # ------------------------------------------------------------------
    def submit_correction(
        self,
        report_id: int,
        field_name: str,
        new_value: Any,
        *,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        return manager.submit_correction(
            report_id, field_name, new_value, request_id=request_id
        )

    def confirm_correction(
        self,
        report_id: int,
        request_id: str,
        *,
        expected_field: str | None = None,
        expected_value: int | None = None,
    ) -> dict[str, Any]:
        return manager.confirm_correction(
            report_id,
            request_id,
            expected_field=expected_field,
            expected_value=expected_value,
        )
