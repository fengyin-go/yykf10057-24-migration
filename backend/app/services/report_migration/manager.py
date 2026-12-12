"""报告行数字段迁移的事务与台账管理。

设计约定：
- 迁移回执、更正请求、复核台账与模块 JSON 记录同在一个 SQLite 文件，
  一次正式修改在单条 BEGIN IMMEDIATE 事务内完成，两个入口不可能各产生一次正式修改。
- 旧字符串原字段永不覆盖、永不删除；整数只写入独立的「*_整数」字段。
- 已确认的整数不可回退：回滚只撤销迁移来源的回执，保留更正来源的整数。
- 未确认的更正只停留在「已受理」，不写整数、不进通过率。
"""
from __future__ import annotations

from contextlib import closing
from datetime import datetime
from typing import Any

from app.services.report_migration.parsing import (
    NUMERIC_FIELD_MAP,
    PARSE_PENDING,
    PARSE_VERIFIED,
    ParsedInteger,
    parse_verified_int,
    require_int,
)
from app.store import store

ORIGIN_MIGRATION = "字段迁移"
ORIGIN_LEGACY = "旧客户端登记"
ORIGIN_NEW = "新登记方式"
ORIGIN_CORRECTION = "报告更正"

STATE_ACCEPTED = "已受理"
STATE_CONFIRMED = "已确认"

MIGRATION_NOT_STARTED = "未开始"
MIGRATION_RUNNING = "进行中"
MIGRATION_INTERRUPTED = "已中断"
MIGRATION_DONE = "已完成"
MIGRATION_ROLLED_BACK = "已回滚"


class MigrationInterrupted(RuntimeError):
    """迁移在指定报告处被中断（测试/故障注入用），该报告所在事务已回滚。"""


class ReportMigrationManager:
    # ------------------------------------------------------------------
    # 基础工具
    # ------------------------------------------------------------------
    @staticmethod
    def _now() -> str:
        return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    @staticmethod
    def _require_report(report_id: int) -> dict[str, Any]:
        report = store.find("report", report_id)
        if report is None:
            raise KeyError(f"校验报告 {report_id} 不存在或已归档")
        return report

    @staticmethod
    def _require_legacy_field(field_name: str) -> str:
        if field_name not in NUMERIC_FIELD_MAP:
            raise ValueError(f"字段 {field_name!r} 不属于可迁移的计数字段")
        return NUMERIC_FIELD_MAP[field_name]

    def _insert_receipt(
        self,
        db,
        *,
        report_id: int,
        field_name: str,
        parsed: ParsedInteger,
        origin: str,
        note: str | None = None,
    ) -> None:
        """追加一张回执。同一字段可同时存在迁移回执与更正回执，互不覆盖。"""
        db.execute(
            """
            INSERT INTO report_migration_receipts
                (report_id, field_name, source_value, parsed_value, parse_state,
                 origin, note, migrated_at)
            VALUES (?,?,?,?,?,?,?,?)
            """,
            (
                report_id,
                field_name,
                parsed.source,
                parsed.value,
                parsed.state,
                origin,
                note or parsed.note,
                self._now(),
            ),
        )

    def _latest_receipts(self, db, report_id: int) -> dict[str, Any]:
        """每字段取最新一张回执作为当前生效依据。"""
        rows = db.execute(
            """
            SELECT * FROM report_migration_receipts
            WHERE id IN (
                SELECT MAX(id) FROM report_migration_receipts
                WHERE report_id=? GROUP BY field_name
            )
            ORDER BY field_name
            """,
            (report_id,),
        ).fetchall()
        return {row["field_name"]: row for row in rows}

    @staticmethod
    def _set_state_row(db, status: str, last_report_id: int) -> None:
        db.execute(
            """
            INSERT INTO report_migration_state(id, status, last_report_id, updated_at)
            VALUES (1,?,?,?)
            ON CONFLICT(id) DO UPDATE SET
                status=excluded.status,
                last_report_id=excluded.last_report_id,
                updated_at=excluded.updated_at
            """,
            (status, last_report_id, datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
        )

    def migration_status(self) -> dict[str, Any]:
        with closing(store.connect()) as db:
            row = db.execute(
                "SELECT * FROM report_migration_state WHERE id=1"
            ).fetchone()
            if row is None:
                return {"status": MIGRATION_NOT_STARTED, "last_report_id": 0}
            return {"status": row["status"], "last_report_id": row["last_report_id"],
                    "updated_at": row["updated_at"]}

    # ------------------------------------------------------------------
    # 登记：旧客户端（字符串）与新登记方式（整数）共用同一条双写路径
    # ------------------------------------------------------------------
    def register_report(self, values: dict[str, Any], *, origin: str) -> dict[str, Any]:
        """登记一份校验报告，旧字符串原字段与可验证整数同时落库并出具回执。"""
        with store.edit_many(["report"]) as (db, snapshots):
            rows = snapshots["report"]
            report_id = max((int(r.get("id", 0)) for r in rows), default=0) + 1
            report: dict[str, Any] = {
                "id": report_id,
                "status": "草稿",
                "pending": True,
                "abnormal": False,
            }
            field_states: dict[str, str] = {}
            for legacy_field, int_field in NUMERIC_FIELD_MAP.items():
                if int_field in values and values[int_field] is not None:
                    # 新登记方式：必须是可验证非负整数，拒绝含义不明的输入。
                    value = require_int(values[int_field], legacy_field)
                    report[legacy_field] = str(value)          # 同步保留字符串形态
                    report[int_field] = value
                    parsed = ParsedInteger(PARSE_VERIFIED, value, str(value))
                else:
                    # 旧客户端登记：原字段内容原样保留，再严格解析决定整数是否生效。
                    raw = values.get(legacy_field)
                    report[legacy_field] = "" if raw is None else raw
                    parsed = parse_verified_int(raw)
                    if parsed.verified:
                        report[int_field] = parsed.value
                field_states[legacy_field] = parsed.state
                self._insert_receipt(
                    db,
                    report_id=report_id,
                    field_name=legacy_field,
                    parsed=parsed,
                    origin=origin,
                )
                report[f"迁移状态_{legacy_field}"] = parsed.state
                if parsed.note:
                    report[f"迁移说明_{legacy_field}"] = parsed.note

            for extra in (
                "任务编号", "登记编号", "负责人", "生效版本", "附注"
            ):
                if values.get(extra) is not None:
                    report[extra] = values[extra]
            report["迁移状态"] = (
                "已生效"
                if all(state == PARSE_VERIFIED for state in field_states.values())
                else "待校正"
            )
            report["迁移来源"] = origin
            report["迁移时间"] = self._now()
            rows.append(report)
            return report

    # ------------------------------------------------------------------
    # 更正：两阶段（受理 → 确认），凭请求号幂等
    # ------------------------------------------------------------------
    @staticmethod
    def _natural_request_id(report_id: int, field_name: str, new_value: int) -> str:
        return f"CORR-{report_id}-{field_name}-{new_value}"

    def submit_correction(
        self,
        report_id: int,
        field_name: str,
        new_value: Any,
        *,
        request_id: str | None = None,
        origin: str = ORIGIN_CORRECTION,
    ) -> dict[str, Any]:
        """受理一笔更正：登记请求但不写整数，通过率暂不变化。"""
        self._require_legacy_field(field_name)
        value = require_int(new_value, field_name)
        request_id = request_id or self._natural_request_id(report_id, field_name, value)
        with store.edit_many(["report"]) as (db, snapshots):
            self._require_report(report_id)
            existing = db.execute(
                "SELECT * FROM report_corrections WHERE request_id=?", (request_id,)
            ).fetchone()
            if existing is not None:
                # 同一原请求的重投：原样返回受理记录，绝不产生第二笔。
                if (existing["report_id"] != report_id
                        or existing["field_name"] != field_name
                        or existing["new_value"] != value):
                    raise ValueError("请求号已用于另一笔更正，内容冲突")
                return self._correction_view(existing)
            legacy_value = snapshots["report"]
            report = next(r for r in legacy_value if r["id"] == report_id)
            db.execute(
                """
                INSERT INTO report_corrections
                    (request_id, report_id, field_name, old_value, new_value,
                     origin, state, created_at, confirmed_at)
                VALUES (?,?,?,?,?,?,?,?,NULL)
                """,
                (
                    request_id, report_id, field_name,
                    str(report.get(field_name, "")), value,
                    origin, STATE_ACCEPTED, self._now(),
                ),
            )
            row = db.execute(
                "SELECT * FROM report_corrections WHERE request_id=?", (request_id,)
            ).fetchone()
            return self._correction_view(row)

    def confirm_correction(
        self,
        report_id: int,
        request_id: str,
        *,
        expected_field: str | None = None,
        expected_value: int | None = None,
        origin: str = ORIGIN_CORRECTION,
    ) -> dict[str, Any]:
        """凭原请求验证并完成更正：整数、新回执、复核台账在同一事务内一次写完。"""
        with store.edit_many(["report"]) as (db, snapshots):
            row = db.execute(
                "SELECT * FROM report_corrections WHERE request_id=?", (request_id,)
            ).fetchone()
            if row is None:
                raise KeyError(f"更正请求 {request_id} 不存在，无法确认")
            if row["report_id"] != report_id:
                raise ValueError("请求号与报告编号不匹配，拒绝确认")
            if expected_field is not None and row["field_name"] != expected_field:
                raise ValueError("原请求字段与本次确认不一致，拒绝确认")
            if expected_value is not None and row["new_value"] != expected_value:
                raise ValueError("原请求数值与本次确认不一致，拒绝确认")

            if row["state"] == STATE_CONFIRMED:
                # 幂等：重投/另一入口重复确认只回放回写结果，不产生第二次正式修改。
                ledger = db.execute(
                    "SELECT * FROM report_review_ledger WHERE request_id=?",
                    (request_id,),
                ).fetchone()
                return self._confirmed_view(row, ledger)

            field_name = row["field_name"]
            int_field = self._require_legacy_field(field_name)
            report = next(r for r in snapshots["report"] if r["id"] == report_id)
            before_value = report.get(int_field)
            new_value = int(row["new_value"])

            report[int_field] = new_value
            report[f"迁移状态_{field_name}"] = PARSE_VERIFIED
            report[f"迁移说明_{field_name}"] = f"经更正请求 {request_id} 确认生效"
            report["迁移状态"] = "已生效"
            # 来源转为「报告更正」后，迁移回滚不会删除这张回执，整数不会回退。
            self._insert_receipt(
                db,
                report_id=report_id,
                field_name=field_name,
                parsed=ParsedInteger(PARSE_VERIFIED, new_value, str(new_value)),
                origin=ORIGIN_CORRECTION,
                note=f"更正请求 {request_id} 确认；原字段保留为 {report.get(field_name)!r}",
            )
            db.execute(
                """
                INSERT INTO report_review_ledger
                    (report_id, request_id, field_name, legacy_value, before_value,
                     after_value, origin, result, recorded_at)
                VALUES (?,?,?,?,?,?,?,?,?)
                """,
                (
                    report_id, request_id, field_name,
                    str(report.get(field_name, "")), before_value, new_value,
                    origin, "已回写", self._now(),
                ),
            )
            db.execute(
                "UPDATE report_corrections SET state=?, confirmed_at=? WHERE request_id=?",
                (STATE_CONFIRMED, self._now(), request_id),
            )
            row = db.execute(
                "SELECT * FROM report_corrections WHERE request_id=?", (request_id,)
            ).fetchone()
            ledger = db.execute(
                "SELECT * FROM report_review_ledger WHERE request_id=?",
                (request_id,),
            ).fetchone()
            return self._confirmed_view(row, ledger)

    def list_corrections(self, report_id: int) -> list[dict[str, Any]]:
        self._require_report(report_id)
        with closing(store.connect()) as db:
            rows = db.execute(
                "SELECT * FROM report_corrections WHERE report_id=? ORDER BY created_at",
                (report_id,),
            ).fetchall()
            return [self._correction_view(row) for row in rows]

    def list_accepted_corrections(self) -> list[dict[str, Any]]:
        """全量「已受理未确认」更正：质量统计用，单连接读取。"""
        with closing(store.connect()) as db:
            rows = db.execute(
                "SELECT * FROM report_corrections WHERE state=? ORDER BY created_at",
                (STATE_ACCEPTED,),
            ).fetchall()
            return [self._correction_view(row) for row in rows]

    @staticmethod
    def _correction_view(row) -> dict[str, Any]:
        return {
            "request_id": row["request_id"],
            "report_id": row["report_id"],
            "field_name": row["field_name"],
            "old_value": row["old_value"],
            "new_value": row["new_value"],
            "origin": row["origin"],
            "state": row["state"],
            "created_at": row["created_at"],
            "confirmed_at": row["confirmed_at"],
        }

    def _confirmed_view(self, row, ledger) -> dict[str, Any]:
        view = self._correction_view(row)
        view["review_ledger"] = dict(ledger) if ledger is not None else None
        return view

    # ------------------------------------------------------------------
    # 字段迁移：逐报告事务，可中断、可恢复、可回滚
    # ------------------------------------------------------------------
    def _migrate_one(self, db, report: dict[str, Any]) -> dict[str, Any]:
        report_id = report["id"]
        # 已有迁移回执的字段不重复迁移；登记/更正回执不阻挡迁移补建迁移凭证。
        migrated = {
            row["field_name"] for row in db.execute(
                "SELECT field_name FROM report_migration_receipts "
                "WHERE report_id=? AND origin=?",
                (report_id, ORIGIN_MIGRATION),
            ).fetchall()
        }
        results: dict[str, str] = {}
        for legacy_field, int_field in NUMERIC_FIELD_MAP.items():
            if legacy_field in migrated:
                # 已确认更正等场景下字段已有迁移凭证，绝不回退覆盖。
                results[legacy_field] = "已跳过"
                continue
            parsed = parse_verified_int(report.get(legacy_field))
            if parsed.verified and int_field not in report:
                report[int_field] = parsed.value
            report[f"迁移状态_{legacy_field}"] = parsed.state
            if parsed.note:
                report[f"迁移说明_{legacy_field}"] = parsed.note
            self._insert_receipt(
                db,
                report_id=report_id,
                field_name=legacy_field,
                parsed=parsed,
                origin=ORIGIN_MIGRATION,
            )
            results[legacy_field] = parsed.state
        states = [
            report.get(f"迁移状态_{legacy_field}")
            for legacy_field in NUMERIC_FIELD_MAP
        ]
        report["迁移状态"] = (
            "已生效" if states and all(s == PARSE_VERIFIED for s in states) else "待校正"
        )
        report["迁移来源"] = ORIGIN_MIGRATION
        report["迁移时间"] = self._now()
        return {"report_id": report_id, "fields": results}

    def run_migration(
        self,
        *,
        crash_before_report_id: int | None = None,
    ) -> dict[str, Any]:
        """执行（或恢复执行）字段迁移。每个报告一条独立事务，提交后即为检查点。"""
        processed: list[dict[str, Any]] = []
        # 恢复点：上次已提交到哪个报告编号。
        status = self.migration_status()
        resume_after = status["last_report_id"] if status["status"] in (
            MIGRATION_RUNNING, MIGRATION_INTERRUPTED
        ) else 0

        ordered_ids = sorted(r["id"] for r in store.rows("report"))
        candidates = [rid for rid in ordered_ids if rid > resume_after]
        for report_id in candidates:
            if crash_before_report_id is not None and report_id == crash_before_report_id:
                # 先把中断检查点落盘，再抛出：本报告的回执尚未给出。
                with store.edit_many(["report"]) as (db, _):
                    self._set_state_row(db, MIGRATION_INTERRUPTED, resume_after)
                raise MigrationInterrupted(
                    f"字段迁移在报告 {report_id} 处中断：旧更正可能已写入，新回执尚未给出"
                )
            with store.edit_many(["report"]) as (db, snapshots):
                report = next(r for r in snapshots["report"] if r["id"] == report_id)
                outcome = self._migrate_one(db, report)
                self._set_state_row(db, MIGRATION_RUNNING, report_id)
                # 检查点随本报告事务一起提交；中断后 resume_after 即本编号。
                resume_after = report_id
            processed.append(outcome)

        with store.edit_many(["report"]) as (db, _):
            self._set_state_row(db, MIGRATION_DONE, resume_after)
        return {
            "status": MIGRATION_DONE,
            "last_report_id": resume_after,
            "processed": processed,
        }

    def resume_migration(self) -> dict[str, Any]:
        """从中断检查点继续；已提交的报告不会重复登记。"""
        return self.run_migration()

    def rollback_migration(self) -> dict[str, Any]:
        """回滚迁移：撤销迁移/登记回执与整数；已确认更正的整数保留，不回退旧格式。

        判断标准是字段而非来源：某字段只要存在「报告更正」回执，其整数与回执
        一律保留；其余字段的迁移/登记回执和整数键整体撤销，旧字符串原字段不动。
        """
        with store.edit_many(["report"]) as (db, snapshots):
            touched_reports = [
                row["report_id"] for row in db.execute(
                    "SELECT DISTINCT report_id FROM report_migration_receipts "
                    "WHERE origin=?",
                    (ORIGIN_MIGRATION,),
                ).fetchall()
            ]
            for report_id in touched_reports:
                report = next(
                    (r for r in snapshots["report"] if r["id"] == report_id), None
                )
                if report is None:
                    continue
                corrected_fields = {
                    row["field_name"] for row in db.execute(
                        "SELECT DISTINCT field_name FROM report_migration_receipts "
                        "WHERE report_id=? AND origin=?",
                        (report_id, ORIGIN_CORRECTION),
                    ).fetchall()
                }
                for legacy_field, int_field in NUMERIC_FIELD_MAP.items():
                    if legacy_field in corrected_fields:
                        # 已确认更正接管的字段：整数保留，绝不回退旧格式。
                        continue
                    report.pop(int_field, None)
                    report.pop(f"迁移状态_{legacy_field}", None)
                    report.pop(f"迁移说明_{legacy_field}", None)
                if corrected_fields:
                    report["迁移状态"] = "更正生效"
                    report["迁移来源"] = ORIGIN_CORRECTION
                else:
                    report.pop("迁移状态", None)
                    report.pop("迁移来源", None)
                    report.pop("迁移时间", None)

            # 删除未被更正接管字段的全部迁移/登记回执；更正回执保留。
            db.execute(
                """
                DELETE FROM report_migration_receipts
                WHERE origin != ?
                  AND report_id IN (
                      SELECT report_id FROM report_migration_receipts WHERE origin=?
                  )
                  AND field_name NOT IN (
                      SELECT field_name FROM report_migration_receipts AS inner_r
                      WHERE inner_r.report_id = report_migration_receipts.report_id
                        AND inner_r.origin = ?
                  )
                """,
                (ORIGIN_CORRECTION, ORIGIN_MIGRATION, ORIGIN_CORRECTION),
            )
            db.execute(
                "DELETE FROM report_migration_receipts WHERE origin=?",
                (ORIGIN_MIGRATION,),
            )
            preserved = db.execute(
                "SELECT COUNT(*) FROM report_migration_receipts"
            ).fetchone()[0]
            self._set_state_row(db, MIGRATION_ROLLED_BACK, 0)
        return {
            "status": MIGRATION_ROLLED_BACK,
            "rolled_back_reports": len(touched_reports),
            "preserved_corrected_receipts": preserved,
        }

    # ------------------------------------------------------------------
    # 核对视图：迁移回执、已生效数值、待校正历史、复核台账
    # ------------------------------------------------------------------
    @staticmethod
    def effective_value(report: dict[str, Any], legacy_field: str) -> int | None:
        """正式生效的整数：整数字段为准；未迁移时严格回退解析，待校正返回 None。"""
        int_field = NUMERIC_FIELD_MAP[legacy_field]
        value = report.get(int_field)
        if isinstance(value, bool):
            return None
        if isinstance(value, int):
            return value
        parsed = parse_verified_int(report.get(legacy_field))
        return parsed.value if parsed.verified else None

    def reconcile(self) -> dict[str, Any]:
        """质量统计凭此核对：已生效数值、待校正历史数据、未确认更正。"""
        with closing(store.connect()) as db:
            items: list[dict[str, Any]] = []
            verified_fields = 0
            pending_fields = 0
            for report in store.rows("report"):
                receipts = self._latest_receipts(db, report["id"])
                receipt_history = db.execute(
                    "SELECT COUNT(*) FROM report_migration_receipts WHERE report_id=?",
                    (report["id"],),
                ).fetchone()[0]
                pending_corrections = [
                    dict(row) for row in db.execute(
                        "SELECT * FROM report_corrections WHERE report_id=? AND state=?",
                        (report["id"], STATE_ACCEPTED),
                    ).fetchall()
                ]
                fields_view: dict[str, Any] = {}
                for legacy_field in NUMERIC_FIELD_MAP:
                    receipt = receipts.get(legacy_field)
                    state = receipt["parse_state"] if receipt else PARSE_PENDING
                    if state == PARSE_VERIFIED:
                        verified_fields += 1
                    else:
                        pending_fields += 1
                    fields_view[legacy_field] = {
                        "legacy_value": report.get(legacy_field),
                        "effective_value": self.effective_value(report, legacy_field),
                        "parse_state": state,
                        "receipt_origin": receipt["origin"] if receipt else None,
                        "receipt_note": receipt["note"] if receipt else None,
                    }
                items.append({
                    "report_id": report["id"],
                    "任务编号": report.get("任务编号"),
                    "migration_state": report.get("迁移状态", MIGRATION_NOT_STARTED),
                    "receipt_history_count": receipt_history,
                    "fields": fields_view,
                    "pending_corrections": pending_corrections,
                })
            return {
                "migration": self.migration_status(),
                "summary": {
                    "verified_fields": verified_fields,
                    "pending_fields": pending_fields,
                    "reports": len(items),
                },
                "reports": items,
            }

    def review_ledger(self, report_id: int | None = None) -> list[dict[str, Any]]:
        """报告复核台账：每一笔实际更正结果的回写记录。"""
        with closing(store.connect()) as db:
            if report_id is None:
                rows = db.execute(
                    "SELECT * FROM report_review_ledger ORDER BY id"
                ).fetchall()
            else:
                rows = db.execute(
                    "SELECT * FROM report_review_ledger WHERE report_id=? ORDER BY id",
                    (report_id,),
                ).fetchall()
            return [dict(row) for row in rows]


manager = ReportMigrationManager()
