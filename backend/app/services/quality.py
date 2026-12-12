"""质量统计领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用；
管道路由：quality(质量统计) 汇总通过率/异常率。

通过率只统计「可验证、已生效」的整数字段：
- 已迁移/新登记的整数直接生效；
- 尚未迁移但旧字符串为纯数字的，严格解析后计入；
- 含义不明的待校正记录不参与统计，绝不按 0 处理；
- 仅「已受理」未确认的更正不进通过率，确认后下一次统计自动生效。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.report_migration import NUMERIC_FIELD_MAP, manager
from app.store import store


class QualityService(BaseModuleService):
    MODULE = "quality"
    ENTITY = "质量统计"
    OPERATION_TERM = "确认统计"
    ACTION_HOLD = None
    LIST_FIELDS = ["统计周期", "总校验量", "通过率", "异常率", "登记编号", "负责人", "生效版本", "附注"]
    REQUIRED_FIELDS = ["统计周期", "总校验量", "通过率"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"确认统计": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    @staticmethod
    def _effective(report: dict[str, Any], legacy_field: str) -> int | None:
        """正式生效整数；待校正/含义不明返回 None，调用方必须跳过而不是按 0 计。"""
        return manager.effective_value(report, legacy_field)

    def aggregate_pipeline_stats(self) -> dict[str, Any]:
        """汇总全部管道执行的质量统计：通过率、异常率、隔离率（只计已生效整数）。"""
        all_reports = store.rows("report")
        pending_reports: list[dict[str, Any]] = []
        total_checked = 0
        total_passed = 0
        total_failed = 0
        for report in all_reports:
            checked = self._effective(report, "校验行数")
            passed = self._effective(report, "通过行数")
            failed = self._effective(report, "异常行数")
            if checked is None or passed is None or failed is None:
                pending_reports.append({
                    "report_id": report.get("id"),
                    "任务编号": report.get("任务编号"),
                    "reason": report.get("迁移状态", "待校正"),
                })
                continue
            total_checked += checked
            total_passed += passed
            total_failed += failed

        pass_rate = round(total_passed / total_checked * 100, 2) if total_checked > 0 else 0
        anomaly_rate = round(total_failed / total_checked * 100, 2) if total_checked > 0 else 0

        all_tasks = store.rows("task")
        anomaly_records = store.rows("anomaly")
        quarantine_records = [
            r for r in store.rows("quarantine") if r.get("status") == "已确认"
        ]

        # 未确认更正不进通过率，仅作为核对提示返回。
        accepted_corrections = manager.list_accepted_corrections()

        return {
            "total_tasks": len(all_tasks),
            "total_reports": len(all_reports),
            "total_checked_rows": total_checked,
            "total_passed_rows": total_passed,
            "total_failed_rows": total_failed,
            "pass_rate_percent": pass_rate,
            "anomaly_rate_percent": anomaly_rate,
            "total_anomalies": len(anomaly_records),
            "quarantined_tasks": len(quarantine_records),
            "pending_correction_reports": pending_reports,
            "unconfirmed_corrections": accepted_corrections,
        }

    def compute_report_quality(self, report_id: int) -> dict[str, Any]:
        """计算单个报告的通过率和异常率；待校正报告如实标注，不虚构 0。"""
        report = store.find("report", report_id)
        if report is None:
            return {"report_id": report_id, "found": False}
        total = self._effective(report, "校验行数")
        passed = self._effective(report, "通过行数")
        failed = self._effective(report, "异常行数")
        anomalies = [
            a for a in store.rows("anomaly")
            if str(a.get("报告编号")) == str(report_id)
        ]
        if total is None or passed is None or failed is None:
            return {
                "report": report,
                "found": True,
                "verified": False,
                "reason": "含含义不明的待校正字段，不能按 0 计算通过率",
                "anomaly_count": len(anomalies),
            }
        pass_rate = round(passed / total * 100, 2) if total > 0 else 0
        anomaly_rate = round(failed / total * 100, 2) if total > 0 else 0
        return {
            "report": report,
            "found": True,
            "verified": True,
            "total": total,
            "passed": passed,
            "failed": failed,
            "pass_rate": pass_rate,
            "anomaly_rate": anomaly_rate,
            "anomaly_count": len(anomalies),
        }
