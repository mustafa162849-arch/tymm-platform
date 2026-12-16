"""Ebbinghaus tabanlı aralıklı tekrar: R(t) = exp(-t/S)."""
from __future__ import annotations

import math
from datetime import datetime, timedelta

REVIEW_THRESHOLD = 0.85
SUCCESS_MULT = 2.2
FAIL_MULT = 0.5
MIN_S, MAX_S = 1.0, 365.0


def retention(days_since: float, stability: float) -> float:
    if stability <= 0:
        raise ValueError("stability > 0 olmalı")
    return math.exp(-max(days_since, 0.0) / stability)


def next_review(last: datetime, stability: float, threshold: float = REVIEW_THRESHOLD) -> datetime:
    """R(t) eşiğe düştüğü an: t = -S ln(threshold)."""
    return last + timedelta(days=-stability * math.log(threshold))


def update_stability(stability: float, success: bool) -> float:
    s = stability * (SUCCESS_MULT if success else FAIL_MULT)
    return min(max(s, MIN_S), MAX_S)


def is_due(now: datetime, last: datetime, stability: float, threshold: float = REVIEW_THRESHOLD) -> bool:
    return retention((now - last).total_seconds() / 86400, stability) < threshold
