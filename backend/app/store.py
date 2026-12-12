"""Durable module records; a write transaction holds its snapshot through validation.

报告字段迁移所需的台账表（迁移回执、更正请求、报告复核台账）与模块 JSON 记录
建在同一个 SQLite 文件中，使一次正式修改可以在单条事务内同时落台账与业务记录。
"""

from contextlib import closing, contextmanager
from contextvars import ContextVar
import json
import os
from pathlib import Path
import sqlite3

from app.seed import SEED_ROWS

# ---------------------------------------------------------------------------
# 报告行数字段迁移：台账表结构
# ---------------------------------------------------------------------------
LEDGER_DDL = [
    """
    CREATE TABLE IF NOT EXISTS report_migration_state (
        id INTEGER PRIMARY KEY CHECK (id = 1),
        status TEXT NOT NULL,
        last_report_id INTEGER NOT NULL DEFAULT 0,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS report_migration_receipts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        report_id INTEGER NOT NULL,
        field_name TEXT NOT NULL,
        source_value TEXT,
        parsed_value INTEGER,
        parse_state TEXT NOT NULL,
        origin TEXT NOT NULL,
        note TEXT,
        migrated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS report_corrections (
        request_id TEXT PRIMARY KEY,
        report_id INTEGER NOT NULL,
        field_name TEXT NOT NULL,
        old_value TEXT,
        new_value INTEGER NOT NULL,
        origin TEXT NOT NULL,
        state TEXT NOT NULL,
        created_at TEXT NOT NULL,
        confirmed_at TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS report_review_ledger (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        report_id INTEGER NOT NULL,
        request_id TEXT NOT NULL UNIQUE,
        field_name TEXT NOT NULL,
        legacy_value TEXT,
        before_value INTEGER,
        after_value INTEGER NOT NULL,
        origin TEXT NOT NULL,
        result TEXT NOT NULL,
        recorded_at TEXT NOT NULL
    )
    """,
]


class Store:
    def __init__(self):
        self.path = Path(os.environ.get("WORKBENCH_DB", "runtime/workbench.sqlite3"))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # 活动事务：(连接, {模块名: 记录快照})
        self.active = ContextVar("workbench_transaction", default=None)
        with closing(self.connect()) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS modules (name TEXT PRIMARY KEY, records TEXT NOT NULL)"
            )
            db.executemany(
                "INSERT OR IGNORE INTO modules VALUES (?,?)",
                [
                    (name, json.dumps(rows, ensure_ascii=False))
                    for name, rows in SEED_ROWS.items()
                ],
            )
            self.ensure_ledger_tables(db)

    def connect(self):
        conn = sqlite3.connect(self.path, timeout=10)
        # Row 同时支持下标与列名访问，台账代码统一按列名读取。
        conn.row_factory = sqlite3.Row
        return conn

    def reopen(self, path: str | os.PathLike[str]) -> None:
        """测试支持：切换底层数据库文件并重建表结构。"""
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS modules (name TEXT PRIMARY KEY, records TEXT NOT NULL)"
            )
            db.executemany(
                "INSERT OR IGNORE INTO modules VALUES (?,?)",
                [
                    (name, json.dumps(rows, ensure_ascii=False))
                    for name, rows in SEED_ROWS.items()
                ],
            )
            self.ensure_ledger_tables(db)

    @staticmethod
    def ensure_ledger_tables(db: sqlite3.Connection) -> None:
        for statement in LEDGER_DDL:
            db.execute(statement)

    @contextmanager
    def edit(self, module):
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            records = self.read(db, module)
            token = self.active.set((db, {module: records}))
            try:
                yield
                db.execute(
                    "UPDATE modules SET records=? WHERE name=?",
                    (json.dumps(records, ensure_ascii=False), module),
                )
            finally:
                self.active.reset(token)

    @contextmanager
    def edit_many(self, modules):
        """跨模块 + 台账的单事务上下文：BEGIN IMMEDIATE 串行化所有正式写入。"""
        names = list(dict.fromkeys(modules))
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            snapshots = {name: self.read(db, name) for name in names}
            token = self.active.set((db, snapshots))
            try:
                yield db, snapshots
                for name in names:
                    db.execute(
                        "UPDATE modules SET records=? WHERE name=?",
                        (json.dumps(snapshots[name], ensure_ascii=False), name),
                    )
            finally:
                self.active.reset(token)

    @staticmethod
    def read(db, module):
        row = db.execute(
            "SELECT records FROM modules WHERE name=?", (module,)
        ).fetchone()
        return json.loads(row[0]) if row else []

    def module_names(self):
        return sorted(SEED_ROWS)

    def rows(self, module):
        active = self.active.get()
        if active:
            db, snapshots = active
            if module in snapshots:
                return snapshots[module]
            return self.read(db, module)
        with closing(self.connect()) as db:
            return self.read(db, module)

    def find(self, module, entry_id):
        return next((row for row in self.rows(module) if row["id"] == entry_id), None)

    def overview(self):
        with closing(self.connect()) as db:
            modules = []
            for key, encoded in db.execute(
                "SELECT name, records FROM modules ORDER BY name"
            ):
                rows = json.loads(encoded)
                modules.append(
                    dict(
                        name=key,
                        created=len(rows),
                        pending=sum(bool(r.get("pending")) for r in rows),
                        abnormal=sum(bool(r.get("abnormal")) for r in rows),
                    )
                )
        cards = [{"label": "业务模块", "value": len(modules)}]
        for field, label in [
            ("created", "记录总数"),
            ("pending", "待处理"),
            ("abnormal", "异常量"),
        ]:
            cards.append({"label": label, "value": sum(row[field] for row in modules)})
        return {"cards": cards, "modules": modules}


store = Store()
