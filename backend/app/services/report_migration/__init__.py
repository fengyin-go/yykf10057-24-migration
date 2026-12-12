"""报告行数字段迁移子包：严格整数解析、迁移/更正事务与核对台账。"""
from app.services.report_migration.manager import (
    MigrationInterrupted,
    ORIGIN_CORRECTION,
    ORIGIN_LEGACY,
    ORIGIN_MIGRATION,
    ORIGIN_NEW,
    STATE_ACCEPTED,
    STATE_CONFIRMED,
    ReportMigrationManager,
    manager,
)
from app.services.report_migration.parsing import (
    NUMERIC_FIELD_MAP,
    PARSE_PENDING,
    PARSE_VERIFIED,
    ParsedInteger,
    parse_verified_int,
    require_int,
)

__all__ = [
    "MigrationInterrupted",
    "NUMERIC_FIELD_MAP",
    "ORIGIN_CORRECTION",
    "ORIGIN_LEGACY",
    "ORIGIN_MIGRATION",
    "ORIGIN_NEW",
    "PARSE_PENDING",
    "PARSE_VERIFIED",
    "ParsedInteger",
    "ReportMigrationManager",
    "STATE_ACCEPTED",
    "STATE_CONFIRMED",
    "manager",
    "parse_verified_int",
    "require_int",
]
