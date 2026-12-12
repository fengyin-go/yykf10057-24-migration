"""报告行数字段迁移：字符串 → 可验证整数的严格解析。

含义不明的记录只能标记为「待校正」，绝不默认为 0；
0 是一个合法的业务数值，只有显式写出的 "0" 才能解析成 0。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

# 报告登记接口历史上以字符串保存的三个计数字段，及迁移后对应的整数字段。
NUMERIC_FIELD_MAP: dict[str, str] = {
    "校验行数": "校验行数_整数",
    "通过行数": "通过行数_整数",
    "异常行数": "异常行数_整数",
}

PARSE_VERIFIED = "verified"   # 可验证整数，已生效
PARSE_PENDING = "pending"     # 含义不明，待人工校正，禁止默认 0

# 全角数字到半角数字的转换表。
_FULLWIDTH_DIGITS = {ord(chr(0xFF10 + i)): str(i) for i in range(10)}


@dataclass(frozen=True)
class ParsedInteger:
    state: str
    value: int | None
    source: str
    note: str | None = None

    @property
    def verified(self) -> bool:
        return self.state == PARSE_VERIFIED

    def as_dict(self) -> dict[str, Any]:
        return {
            "state": self.state,
            "value": self.value,
            "source": self.source,
            "note": self.note,
        }


def parse_verified_int(raw: Any) -> ParsedInteger:
    """把旧登记值解析为可验证整数。

    接受：int、纯十进制数字字符串（允许全角数字与首尾空白）。
    拒绝：None、空串、带小数/单位/文字的值——这些进入待校正而非 0。
    """
    if isinstance(raw, bool):
        # bool 是 int 的子类，但业务上不接受布尔充当计数。
        return ParsedInteger(PARSE_PENDING, None, str(raw), "非计数类型，待校正")
    if isinstance(raw, int):
        if raw < 0:
            return ParsedInteger(PARSE_PENDING, None, str(raw), "计数不能为负，待校正")
        return ParsedInteger(PARSE_VERIFIED, raw, str(raw))

    if raw is None:
        return ParsedInteger(PARSE_PENDING, None, "", "原字段为空，待校正")

    text = str(raw).translate(_FULLWIDTH_DIGITS).strip()
    if not text:
        return ParsedInteger(PARSE_PENDING, None, str(raw), "原字段为空，待校正")
    if text.isdigit():
        # 纯数字串（含 "0"、"12"、全角数字）才是可验证整数。
        return ParsedInteger(PARSE_VERIFIED, int(text), text)
    return ParsedInteger(
        PARSE_PENDING,
        None,
        str(raw),
        "含义不明的字符串，待人工校正（不得默认 0）",
    )


def require_int(raw: Any, field_name: str) -> int:
    """新登记方式入口用：必须给出可验证的非负整数，否则拒绝登记。"""
    parsed = parse_verified_int(raw)
    if not parsed.verified:
        raise ValueError(f"{field_name} 必须是非负整数，收到：{raw!r}")
    assert parsed.value is not None
    return parsed.value
