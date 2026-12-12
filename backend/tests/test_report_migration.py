"""报告行数字段迁移：严格整数解析、双写登记、更正两阶段、中断恢复与统计口径。"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from app.services import service_for
from app.services.report_migration import (
    MigrationInterrupted,
    ORIGIN_LEGACY,
    ORIGIN_MIGRATION,
    ORIGIN_NEW,
    STATE_ACCEPTED,
    STATE_CONFIRMED,
    manager,
    parse_verified_int,
)
from app.store import store


class ReportMigrationTests(unittest.TestCase):
    def setUp(self):
        # 每个用例一个全新的 SQLite 文件，避免样例数据互相干扰。
        self.temp = self.enterContext(tempfile.TemporaryDirectory())
        store.reopen(Path(self.temp) / "workbench.sqlite3")
        self.report_service = service_for("report")
        self.quality_service = service_for("quality")

    # ------------------------------------------------------------------
    # 1. 严格解析：12 必须是十二行，含义不明不得默认 0
    # ------------------------------------------------------------------
    def test_strict_integer_parsing_never_defaults_unknown_to_zero(self):
        self.assertEqual(parse_verified_int("12").value, 12)
        self.assertTrue(parse_verified_int("12").verified)
        self.assertEqual(parse_verified_int("０").value, 0)  # 全角 0 也是显式 0
        self.assertEqual(parse_verified_int(12).value, 12)
        for bad in (None, "", "  ", "十二", "12行", "1.2", "N/A", "unknown", "-3"):
            with self.subTest(bad=bad):
                parsed = parse_verified_int(bad)
                self.assertFalse(parsed.verified)
                self.assertIsNone(parsed.value)

    def test_legacy_string_twelve_rows_remains_twelve(self):
        entry, missing = self.report_service.create_entry({
            "任务编号": "T-LEGACY-1",
            "校验行数": "12",
            "通过行数": "12",
            "异常行数": "0",
        })
        self.assertEqual(missing, [])
        self.assertEqual(entry["校验行数"], "12")          # 原字符串保留
        self.assertEqual(entry["校验行数_整数"], 12)        # 十二行，不是 0
        self.assertEqual(entry["通过行数_整数"], 12)
        self.assertEqual(entry["异常行数_整数"], 0)
        self.assertEqual(entry["迁移来源"], ORIGIN_LEGACY)

    def test_ambiguous_legacy_record_is_pending_not_zero(self):
        entry, missing = self.report_service.create_entry({
            "任务编号": "T-LEGACY-2",
            "校验行数": "十二",   # 含义不明
            "通过行数": "7",
        })
        self.assertEqual(missing, [])
        self.assertNotIn("校验行数_整数", entry)
        self.assertEqual(entry["迁移状态_校验行数"], "pending")
        self.assertEqual(entry["校验行数"], "十二")  # 原内容原样保留
        # 质量统计不得把它当成 0 行报告
        stats = self.quality_service.aggregate_pipeline_stats()
        self.assertEqual(stats["total_checked_rows"], 0)
        pending_ids = {item["report_id"] for item in stats["pending_correction_reports"]}
        self.assertIn(entry["id"], pending_ids)

    # ------------------------------------------------------------------
    # 2. 新登记方式：整数入口拒绝含义不明的值
    # ------------------------------------------------------------------
    def test_new_integer_registration_and_rejects_bad_input(self):
        entry, missing = self.report_service.create_entry({
            "任务编号": "T-NEW-1",
            "校验行数_整数": 20,
            "通过行数_整数": 15,
            "异常行数_整数": 5,
        })
        self.assertEqual(missing, [])
        self.assertEqual(entry["校验行数_整数"], 20)
        self.assertEqual(entry["校验行数"], "20")  # 字符串形态同步保留
        self.assertEqual(entry["迁移来源"], ORIGIN_NEW)

        _, missing = self.report_service.create_entry({
            "任务编号": "T-NEW-BAD",
            "校验行数_整数": "十二",
            "通过行数_整数": 1,
            "异常行数_整数": 0,
        })
        self.assertIn("校验行数", missing)

    # ------------------------------------------------------------------
    # 3. 迁移：旧字段保留、回执可核对、待校正标注
    # ------------------------------------------------------------------
    def test_migration_issues_receipts_and_keeps_legacy_fields(self):
        r1, _ = self.report_service.create_entry({
            "任务编号": "T-M1", "校验行数": "10", "通过行数": "8", "异常行数": "2",
        })
        r2, _ = self.report_service.create_entry({
            "任务编号": "T-M2", "校验行数": "未知", "通过行数": "3",
        })
        result = manager.run_migration()
        self.assertEqual(result["status"], "已完成")

        migrated_1 = self.report_service.get_entry(r1["id"])
        self.assertEqual(migrated_1["校验行数_整数"], 10)
        self.assertEqual(migrated_1["校验行数"], "10")  # 原字段不动
        migrated_2 = self.report_service.get_entry(r2["id"])
        self.assertNotIn("校验行数_整数", migrated_2)
        self.assertEqual(migrated_2["迁移状态_校验行数"], "pending")
        self.assertEqual(migrated_2["校验行数"], "未知")

        reconcile = manager.reconcile()
        self.assertEqual(reconcile["summary"]["pending_fields"] >= 1, True)
        r2_view = next(x for x in reconcile["reports"] if x["report_id"] == r2["id"])
        self.assertIsNone(r2_view["fields"]["校验行数"]["effective_value"])
        self.assertEqual(r2_view["fields"]["通过行数"]["effective_value"], 3)

    def test_migration_is_idempotent_on_rerun(self):
        entry, _ = self.report_service.create_entry({
            "任务编号": "T-IDEM", "校验行数": "5", "通过行数": "5",
        })
        manager.run_migration()
        first_count = self._receipt_count(entry["id"])
        manager.run_migration()  # 再次运行不应重复登记
        # 登记回执 3 张 + 迁移凭证 3 张；重跑迁移后数量不再增长
        self.assertEqual(first_count, 6)
        self.assertEqual(self._receipt_count(entry["id"]), first_count)

    @staticmethod
    def _receipt_count(report_id: int) -> int:
        with _read_only() as db:
            return db.execute(
                "SELECT COUNT(*) FROM report_migration_receipts WHERE report_id=?",
                (report_id,),
            ).fetchone()[0]

    # ------------------------------------------------------------------
    # 4. 更正两阶段：受理不进通过率，确认后 7→8 一次正式修改
    # ------------------------------------------------------------------
    def test_correction_accepted_then_confirmed_once(self):
        report, _ = self.report_service.create_entry({
            "任务编号": "RADIO-017", "校验行数": "10", "通过行数": "7",
            "异常行数": "3",
        })
        report_id = report["id"]

        accepted = manager.submit_correction(
            report_id, "通过行数", 8, request_id="REQ-17-1"
        )
        self.assertEqual(accepted["state"], STATE_ACCEPTED)

        # 受理但未确认：统计仍是 7，且该请求不进通过率
        stats = self.quality_service.aggregate_pipeline_stats()
        self.assertEqual(stats["total_passed_rows"], 7)
        self.assertEqual(len(stats["unconfirmed_corrections"]), 1)

        confirmed = manager.confirm_correction(report_id, "REQ-17-1")
        self.assertEqual(confirmed["state"], STATE_CONFIRMED)
        stored = self.report_service.get_entry(report_id)
        self.assertEqual(stored["通过行数_整数"], 8)
        self.assertEqual(stored["通过行数"], "7")  # 原字符串字段保留
        stats = self.quality_service.aggregate_pipeline_stats()
        self.assertEqual(stats["total_passed_rows"], 8)
        self.assertEqual(stats["unconfirmed_corrections"], [])

        # 复核台账可查原记录与本次通过数
        ledger = manager.review_ledger(report_id)
        self.assertEqual(len(ledger), 1)
        self.assertEqual(ledger[0]["legacy_value"], "7")
        self.assertEqual(ledger[0]["after_value"], 8)

        # 重复确认只回放同一笔，不产生第二次正式修改
        again = manager.confirm_correction(report_id, "REQ-17-1")
        self.assertEqual(again["request_id"], "REQ-17-1")
        self.assertEqual(len(manager.review_ledger(report_id)), 1)

    def test_two_entries_only_one_formal_modification(self):
        report, _ = self.report_service.create_entry({
            "任务编号": "RADIO-017B", "校验行数": "9", "通过行数": "7",
        })
        # 两个入口拿同一个原请求号（模拟旧入口与新环境交接）
        manager.submit_correction(report["id"], "通过行数", 8, request_id="HANDOFF-1")
        first = manager.confirm_correction(report["id"], "HANDOFF-1")
        second = manager.confirm_correction(report["id"], "HANDOFF-1")
        self.assertEqual(first["state"], STATE_CONFIRMED)
        self.assertEqual(second["state"], STATE_CONFIRMED)
        self.assertEqual(len(manager.review_ledger(report["id"])), 1)
        # 已确认整数不会回退成旧格式
        self.assertEqual(
            self.report_service.get_entry(report["id"])["通过行数_整数"], 8
        )
        with self.assertRaises(ValueError):
            # 原请求验证失败（数值不符）必须拒绝
            manager.confirm_correction(
                report["id"], "HANDOFF-1", expected_value=99
            )

    # ------------------------------------------------------------------
    # 5. 迁移与更正并发：迁移读到 7，旧更正 8 在回执前写入并中断
    # ------------------------------------------------------------------
    def test_interrupted_migration_then_old_entry_confirms_correction(self):
        report, _ = self.report_service.create_entry({
            "任务编号": "RADIO-017C", "校验行数": "10", "通过行数": "7",
            "异常行数": "3",
        })
        report_id = report["id"]
        # 另一份报告用新登记方式登记，不受报告 17 待核拖累
        other, _ = self.report_service.create_entry({
            "任务编号": "RADIO-OTHER",
            "校验行数_整数": 4,
            "通过行数_整数": 4,
            "异常行数_整数": 0,
        })

        # 迁移在报告 17 的新回执给出之前中断
        with self.assertRaises(MigrationInterrupted):
            manager.run_migration(crash_before_report_id=report_id)
        self.assertEqual(manager.migration_status()["status"], "已中断")

        # 旧入口确认这笔更正，真实写入带过切换
        manager.submit_correction(report_id, "通过行数", 8, request_id="REQ-CRASH-1")
        manager.confirm_correction(report_id, "REQ-CRASH-1")
        self.assertEqual(
            self.report_service.get_entry(report_id)["通过行数_整数"], 8
        )

        # 恢复迁移：已确认字段跳过不回退，整份迁移完成
        result = manager.resume_migration()
        self.assertEqual(result["status"], "已完成")
        stored_17 = self.report_service.get_entry(report_id)
        self.assertEqual(stored_17["通过行数_整数"], 8)
        self.assertEqual(stored_17["通过行数"], "7")

        # 另一份报告保持自己的正确数，重投同一请求不会再多一条记录
        other_stats = self.quality_service.compute_report_quality(other["id"])
        self.assertEqual(other_stats["total"], 4)
        manager.submit_correction(report_id, "通过行数", 8, request_id="REQ-CRASH-1")
        self.assertEqual(len(manager.review_ledger(report_id)), 1)

        # 质量统计能查到正式使用的是 8
        stats = self.quality_service.aggregate_pipeline_stats()
        self.assertIn(8, (stored_17["通过行数_整数"],))
        self.assertEqual(
            self.report_service.get_entry(report_id)["通过行数_整数"], 8
        )
        self.assertEqual(stats["total_passed_rows"], 8 + 4)

    def test_interrupted_then_new_environment_takes_over_with_original_request(self):
        report, _ = self.report_service.create_entry({
            "任务编号": "RADIO-017D", "校验行数": "10", "通过行数": "7",
        })
        report_id = report["id"]
        manager.submit_correction(report_id, "通过行数", 8, request_id="REQ-TAKE-1")
        with self.assertRaises(MigrationInterrupted):
            manager.run_migration(crash_before_report_id=report_id)

        # 回滚后凭旧编号重提：请求仍在，新环境接手确认
        manager.rollback_migration()
        self.assertEqual(manager.migration_status()["status"], "已回滚")
        manager.submit_correction(report_id, "通过行数", 8, request_id="REQ-TAKE-1")
        taken = manager.confirm_correction(report_id, "REQ-TAKE-1")
        self.assertEqual(taken["state"], STATE_CONFIRMED)
        manager.resume_migration()
        self.assertEqual(
            self.report_service.get_entry(report_id)["通过行数_整数"], 8
        )
        # 重投不是新报告，记录数不增加
        before = len(store.rows("report"))
        manager.submit_correction(report_id, "通过行数", 8, request_id="REQ-TAKE-1")
        self.assertEqual(len(store.rows("report")), before)

    def test_rollback_preserves_confirmed_integer_never_reverts_format(self):
        report, _ = self.report_service.create_entry({
            "任务编号": "RADIO-017E", "校验行数": "6", "通过行数": "5",
        })
        report_id = report["id"]
        manager.run_migration()
        manager.submit_correction(report_id, "通过行数", 6, request_id="REQ-KEEP-1")
        manager.confirm_correction(report_id, "REQ-KEEP-1")
        manager.rollback_migration()
        stored = self.report_service.get_entry(report_id)
        # 已确认更正的通过行数整数保留，不回退旧格式
        self.assertEqual(stored["通过行数_整数"], 6)
        # 未被更正接管的校验行数：迁移整数撤销，旧字符串原字段保留
        self.assertNotIn("校验行数_整数", stored)
        self.assertEqual(stored["校验行数"], "6")
        # 复核台账是正式修改的留痕，回滚不抹除
        self.assertEqual(len(manager.review_ledger(report_id)), 1)

    # ------------------------------------------------------------------
    # 6. 统计口径与同请求号冲突保护
    # ------------------------------------------------------------------
    def test_request_id_conflict_is_rejected(self):
        r1, _ = self.report_service.create_entry({
            "任务编号": "T-C1", "校验行数": "3", "通过行数": "1",
        })
        r2, _ = self.report_service.create_entry({
            "任务编号": "T-C2", "校验行数": "3", "通过行数": "2",
        })
        manager.submit_correction(r1["id"], "通过行数", 2, request_id="DUP-1")
        with self.assertRaises(ValueError):
            manager.submit_correction(r2["id"], "通过行数", 3, request_id="DUP-1")

    def test_pending_correction_never_enters_pass_rate(self):
        report, _ = self.report_service.create_entry({
            "任务编号": "T-PEND", "校验行数": "5", "通过行数": "2", "异常行数": "3",
        })
        manager.submit_correction(report["id"], "通过行数", 4, request_id="REQ-PEND")
        single = self.quality_service.compute_report_quality(report["id"])
        self.assertEqual(single["passed"], 2)
        manager.confirm_correction(report["id"], "REQ-PEND")
        single = self.quality_service.compute_report_quality(report["id"])
        self.assertEqual(single["passed"], 4)
        self.assertEqual(single["pass_rate"], 80.0)

    def test_rollback_without_migration_is_safe_noop(self):
        report, _ = self.report_service.create_entry({
            "任务编号": "T-NOOP", "校验行数": "2", "通过行数": "2", "异常行数": "0",
        })
        result = manager.rollback_migration()  # 未跑过迁移，不应报错
        self.assertEqual(result["rolled_back_reports"], 0)
        # 登记回执与整数仍在，旧字符串原字段也在
        stored = self.report_service.get_entry(report["id"])
        self.assertEqual(stored["校验行数_整数"], 2)
        self.assertEqual(stored["校验行数"], "2")

    def test_new_registration_after_migration_keeps_own_result(self):
        manager.run_migration()  # 先迁移种子报告
        fresh, missing = self.report_service.create_entry({
            "任务编号": "T-AFTER",
            "校验行数_整数": 9,
            "通过行数_整数": 7,
            "异常行数_整数": 2,
        })
        self.assertEqual(missing, [])
        # 迁移为新报告补迁移凭证，再跑不会重复出具
        manager.run_migration()
        first = self._receipt_count(fresh["id"])
        self.assertEqual(first, 6)  # 登记回执 3 + 迁移凭证 3
        manager.run_migration()
        self.assertEqual(self._receipt_count(fresh["id"]), first)
        self.assertEqual(
            self.report_service.get_entry(fresh["id"])["通过行数_整数"], 7
        )

    def test_other_report_not_blocked_by_pending_report(self):
        blocked, _ = self.report_service.create_entry({
            "任务编号": "T-BLOCKED", "校验行数": "未知", "通过行数": "1",
        })
        ok, _ = self.report_service.create_entry({
            "任务编号": "T-FREE",
            "校验行数_整数": 5,
            "通过行数_整数": 5,
            "异常行数_整数": 0,
        })
        manager.run_migration()
        # 待校正报告不拖累另一份报告的正常统计
        quality = self.quality_service.compute_report_quality(ok["id"])
        self.assertTrue(quality["verified"])
        self.assertEqual(quality["total"], 5)
        blocked_quality = self.quality_service.compute_report_quality(blocked["id"])
        self.assertFalse(blocked_quality["verified"])


# 测试辅助：只读连接上下文，避免与 edit_many 的事务语义混淆。
from contextlib import contextmanager  # noqa: E402


@contextmanager
def _read_only():
    from contextlib import closing
    with closing(store.connect()) as db:
        yield db


if __name__ == "__main__":
    unittest.main()
