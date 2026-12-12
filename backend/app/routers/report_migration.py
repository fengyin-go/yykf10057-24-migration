"""报告行数字段迁移路由。

覆盖：新登记方式（整数）登记、旧客户端更正的受理与确认、迁移执行/恢复/回滚、
迁移回执核对视图与报告复核台账。固定路径全部在 /{report_id} 之前注册。
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from app.intake_fields import ReportIntegerInput
from app.schemas import ActionResult
from app.services import service_for
from app.services.report_migration import (
    MigrationInterrupted,
    manager,
)

router = APIRouter(prefix="/api/reports", tags=["报告字段迁移"])


class CorrectionPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    field_name: str = Field(min_length=1, description="待更正字段：校验行数/通过行数/异常行数")
    new_value: int = Field(ge=0, description="可验证的非负整数，拒绝含义不明的值")
    request_id: str | None = Field(default=None, description="原请求编号；重投必须沿用")


class CorrectionConfirmPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_field: str | None = Field(default=None, description="可选：凭原请求校验字段")
    expected_value: int | None = Field(default=None, ge=0, description="可选：凭原请求校验数值")


# ---------------------------------------------------------------------------
# 新登记方式：整数校验结果直接登记为可验证记录
# ---------------------------------------------------------------------------
@router.post("/register-integer", response_model=ActionResult, status_code=201)
def register_integer_report(payload: ReportIntegerInput) -> ActionResult:
    """新登记方式：整数不可解析或行数自相矛盾时直接 422，不产生待校正记录。"""
    service = service_for("report")
    entry, missing = service.create_entry(
        payload.model_dump(by_alias=True, exclude_none=True)
    )
    if missing:
        raise HTTPException(422, detail={"missing_or_invalid": missing})
    return ActionResult(ok=True, message="校验报告已按整数登记并出具迁移回执", entry=entry)


# ---------------------------------------------------------------------------
# 迁移运行控制与核对视图（固定路径，必须先于 /{report_id} 注册）
# ---------------------------------------------------------------------------
@router.get("/migration/status")
def migration_status() -> dict:
    return manager.migration_status()


@router.post("/migration/run")
def run_migration(
    crash_before_report_id: int | None = Query(
        default=None, description="故障注入：迁移到该报告前中断（该报告不出回执）"
    ),
) -> ActionResult:
    try:
        result = manager.run_migration(crash_before_report_id=crash_before_report_id)
    except MigrationInterrupted as exc:
        raise HTTPException(409, detail=str(exc)) from exc
    return ActionResult(ok=True, message="字段迁移已完成", entry=result)


@router.post("/migration/resume")
def resume_migration() -> ActionResult:
    """中断恢复：从旧编号检查点重提，已提交报告不会重复登记。"""
    try:
        result = manager.resume_migration()
    except MigrationInterrupted as exc:
        raise HTTPException(409, detail=str(exc)) from exc
    return ActionResult(ok=True, message="字段迁移已恢复并完成", entry=result)


@router.post("/migration/rollback")
def rollback_migration() -> ActionResult:
    result = manager.rollback_migration()
    return ActionResult(
        ok=True,
        message="迁移回执已回滚；已确认更正的整数保留，不回退旧格式",
        entry=result,
    )


@router.get("/reconcile")
def reconcile() -> dict:
    """质量统计核对：已生效整数、待校正历史数据、未确认更正一目了然。"""
    return manager.reconcile()


@router.get("/review-ledger")
def review_ledger(
    report_id: int | None = Query(default=None, description="可选：限定报告编号"),
) -> dict:
    """报告复核台账：实际更正结果的回写记录。"""
    if report_id is not None and service_for("report").get_entry(report_id) is None:
        raise HTTPException(404, detail=f"校验报告 {report_id} 不存在或已归档")
    return {"items": manager.review_ledger(report_id)}


# ---------------------------------------------------------------------------
# 更正两阶段：受理（202，不进通过率）→ 确认（一次正式修改）
# ---------------------------------------------------------------------------
@router.post("/{report_id}/corrections", response_model=ActionResult, status_code=202)
def submit_correction(report_id: int, payload: CorrectionPayload) -> ActionResult:
    service = service_for("report")
    if service.get_entry(report_id) is None:
        raise HTTPException(404, detail=f"校验报告 {report_id} 不存在或已归档")
    try:
        result = service.submit_correction(
            report_id,
            payload.field_name,
            payload.new_value,
            request_id=payload.request_id,
        )
    except KeyError as exc:
        raise HTTPException(404, detail=str(exc)) from exc
    except ValueError as exc:
        status = 409 if "冲突" in str(exc) else 422
        raise HTTPException(status, detail=str(exc)) from exc
    return ActionResult(
        ok=True,
        message="更正已受理；确认前不写入整数、不进入通过率",
        entry=result,
    )


@router.post("/{report_id}/corrections/{request_id}/confirm", response_model=ActionResult)
def confirm_correction(
    report_id: int, request_id: str, payload: CorrectionConfirmPayload
) -> ActionResult:
    """旧入口或新环境都可调用：凭原请求验证，重复确认只回放同一笔正式修改。"""
    service = service_for("report")
    if service.get_entry(report_id) is None:
        raise HTTPException(404, detail=f"校验报告 {report_id} 不存在或已归档")
    try:
        result = service.confirm_correction(
            report_id,
            request_id,
            expected_field=payload.expected_field,
            expected_value=payload.expected_value,
        )
    except KeyError as exc:
        raise HTTPException(404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(409, detail=str(exc)) from exc
    return ActionResult(
        ok=True,
        message="更正已确认并回写报告复核台账，整数正式生效",
        entry=result,
    )


@router.get("/{report_id}/corrections")
def list_corrections(report_id: int) -> dict:
    service = service_for("report")
    if service.get_entry(report_id) is None:
        raise HTTPException(404, detail=f"校验报告 {report_id} 不存在或已归档")
    return {"items": manager.list_corrections(report_id)}
