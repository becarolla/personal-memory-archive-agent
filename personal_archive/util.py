"""小型共享工具。"""

from __future__ import annotations

import datetime as _dt
import re

_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def utcnow() -> str:
    """固定返回带 UTC 偏移的秒级时间戳。"""

    return _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")


def display_text(value: str) -> str:
    """把控制字符替换为可见占位符，避免终端转义注入。"""

    return _CONTROL_RE.sub("\ufffd", value)
