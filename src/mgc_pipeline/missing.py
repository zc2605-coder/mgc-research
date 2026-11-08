from __future__ import annotations

import math
import re
from decimal import Decimal, InvalidOperation
from typing import Any
from .models import MissingCode

MISSING_CODES = {x.value for x in MissingCode}
UNKNOWN_TOKENS = {"", "unknown", "n/a", "na", "null", "none", "nan", "not known", "-", "--"}


def missing(value: Any) -> bool:
    return value is None or (isinstance(value, float) and math.isnan(value)) or (
        isinstance(value, str) and (value.strip().casefold() in UNKNOWN_TOKENS | MISSING_CODES))


def missing_code(value: Any, declared: Any = None) -> str | None:
    if isinstance(value, str) and value.strip() in MISSING_CODES:
        return value.strip()
    # Row-level missing markers do not erase a present value or prove absence.
    if missing(value):
        return str(declared) if declared in MISSING_CODES else "not_yet_searched"
    return None


def text(value: Any) -> str:
    if missing(value):
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def number(value: Any, *, percentage: bool = False, scale: Any = 1) -> Decimal | None:
    if missing(value) or isinstance(value, bool):
        return None
    s = str(value).strip()
    if percentage:
        s = s.removesuffix("%").strip()
    # Locale-dependent commas/units must be specified by configuration, never guessed.
    if not re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?", s):
        return None
    try:
        result = Decimal(s) * Decimal(str(scale))
        return result if result.is_finite() else None
    except InvalidOperation:
        return None
