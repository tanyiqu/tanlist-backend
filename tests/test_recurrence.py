"""重复规则推进纯函数单元测试（不依赖数据库）。"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta

import pytest

from app.core.timeutil import local_datetime_to_utc, local_midnight_utc
from app.services.recurrence import (
    RecurrenceError,
    add_months,
    advance,
    advance_after_completion,
    advance_fixed_day,
    advance_scheduled,
)


def sh(year: int, month: int, day: int, hour: int = 0, minute: int = 0) -> datetime:
    """Asia/Shanghai 本地时间 -> naive UTC。"""
    return local_datetime_to_utc(date(year, month, day), time(hour, minute))


def rule(mode: str, interval: int, unit: str, anchor: str | None = None, weekdays=None) -> dict:
    return {
        "version": 1,
        "mode": mode,
        "interval": interval,
        "unit": unit,
        "weekdays": weekdays or [],
        "anchor_date": anchor,
    }


# ---------- scheduled ----------


def test_scheduled_daily_late_completion_skips_elapsed_periods():
    r = rule("scheduled", 1, "day", "2027-01-01")
    due = sh(2027, 1, 1, 9)
    completed = sh(2027, 1, 5, 10)
    nxt, all_day = advance_scheduled(r, due, False, completed)
    assert all_day is False
    assert nxt == sh(2027, 1, 6, 9)


def test_scheduled_weekly_early_completion_keeps_schedule():
    r = rule("scheduled", 1, "week", "2027-01-03")
    due = sh(2027, 1, 10, 9)  # 周日
    completed = sh(2027, 1, 8, 12)  # 周五提前完成
    nxt, _ = advance_scheduled(r, due, False, completed)
    assert nxt == sh(2027, 1, 17, 9)


def test_scheduled_monthly_anchor_day_does_not_drift():
    r = rule("scheduled", 1, "month", "2027-01-31")
    due1 = sh(2027, 1, 31, 10)
    completed1 = sh(2027, 1, 31, 10)
    next1, _ = advance_scheduled(r, due1, False, completed1)
    assert next1 == sh(2027, 2, 28, 10)

    # 锚点仍为 1 月 31 日，2 月完成后应回到 3 月 31 日
    completed2 = sh(2027, 2, 28, 10)
    next2, _ = advance_scheduled(r, next1, False, completed2)
    assert next2 == sh(2027, 3, 31, 10)


def test_scheduled_yearly_leap_day():
    r = rule("scheduled", 1, "year", "2024-02-29")
    due = sh(2027, 2, 28, 9)
    nxt, _ = advance_scheduled(r, due, False, sh(2027, 2, 28, 9))
    assert nxt == sh(2028, 2, 29, 9)

    r2 = rule("scheduled", 1, "year", "2024-02-29")
    nxt2, _ = advance_scheduled(r2, sh(2024, 2, 29, 9), False, sh(2024, 2, 29, 9))
    assert nxt2 == sh(2025, 2, 28, 9)


def test_scheduled_all_day_daily_completed_today_next_tomorrow():
    r = rule("scheduled", 1, "day", "2027-01-02")
    due = local_midnight_utc(date(2027, 1, 2))
    completed = sh(2027, 1, 2, 23, 30)
    nxt, all_day = advance_scheduled(r, due, True, completed)
    assert all_day is True
    assert nxt == local_midnight_utc(date(2027, 1, 3))


def test_scheduled_monthly_interval_and_time_preserved():
    r = rule("scheduled", 2, "month", "2027-01-15")
    due = sh(2027, 1, 15, 8, 30)
    nxt, _ = advance_scheduled(r, due, False, sh(2027, 1, 15, 8, 30))
    assert nxt == sh(2027, 3, 15, 8, 30)


def test_scheduled_requires_due_at():
    with pytest.raises(RecurrenceError):
        advance_scheduled(rule("scheduled", 1, "day", "2027-01-01"), None, False, sh(2027, 1, 1))


# ---------- after_completion ----------


def test_after_completion_timed_every_3_days():
    r = rule("after_completion", 3, "day")
    due = sh(2027, 1, 2, 9)
    completed = sh(2027, 1, 5, 20)
    nxt, all_day = advance_after_completion(r, due, False, completed)
    assert all_day is False
    assert nxt == sh(2027, 1, 8, 20)


def test_after_completion_all_day_daily():
    r = rule("after_completion", 1, "day")
    due = local_midnight_utc(date(2027, 1, 5))
    completed = sh(2027, 1, 5, 15, 20)
    nxt, all_day = advance_after_completion(r, due, True, completed)
    assert all_day is True
    assert nxt == local_midnight_utc(date(2027, 1, 6))


def test_after_completion_no_due_becomes_all_day():
    r = rule("after_completion", 1, "week")
    completed = sh(2027, 1, 5, 10)
    nxt, all_day = advance_after_completion(r, None, False, completed)
    assert all_day is True
    assert nxt == local_midnight_utc(date(2027, 1, 12))


def test_after_completion_month_end_clamp_and_week_cross_month():
    r = rule("after_completion", 1, "month")
    due = sh(2027, 1, 2, 9)
    completed = sh(2027, 1, 31, 10)
    nxt, all_day = advance_after_completion(r, due, False, completed)
    assert all_day is False
    assert nxt == sh(2027, 2, 28, 10)


def test_after_completion_week_7_days():
    r = rule("after_completion", 2, "week")
    due = sh(2027, 1, 2, 9)
    completed = sh(2027, 1, 5, 18)
    nxt, _ = advance_after_completion(r, due, False, completed)
    assert nxt == sh(2027, 1, 19, 18)


# ---------- fixed_day ----------


def test_fixed_day_next_occurrence_after_current():
    r = rule("fixed_day", 1, "week", "2027-01-04", [1, 3, 5])
    due = sh(2027, 1, 6, 9)  # 周三
    nxt, _ = advance_fixed_day(r, due, False, sh(2027, 1, 6, 9))
    assert nxt == sh(2027, 1, 8, 9)  # 周五


def test_fixed_day_skips_elapsed_after_late_completion():
    r = rule("fixed_day", 1, "week", "2027-01-04", [1, 3, 5])
    due = sh(2027, 1, 6, 9)
    completed = sh(2027, 1, 12, 10)  # 周二才完成，跳过 1/8、1/11
    nxt, _ = advance_fixed_day(r, due, False, completed)
    assert nxt == sh(2027, 1, 13, 9)


def test_fixed_day_biweekly_next_active_week():
    r = rule("fixed_day", 2, "week", "2027-01-04", [1, 3, 5])
    due = sh(2027, 1, 8, 9)  # 周五
    nxt, _ = advance_fixed_day(r, due, False, sh(2027, 1, 8, 9))
    assert nxt == sh(2027, 1, 18, 9)  # 两周后的周一


def test_fixed_day_anchor_week_earlier_weekdays_not_selected():
    r = rule("fixed_day", 1, "week", "2027-01-04", [1, 3, 5])
    due = sh(2027, 1, 6, 9)
    nxt, _ = advance_fixed_day(r, due, False, sh(2027, 1, 6, 9))
    assert nxt == sh(2027, 1, 8, 9)


def test_fixed_day_all_day_comparison_by_date():
    r = rule("fixed_day", 1, "week", "2027-01-04", [6, 7])  # 周六周日
    due = local_midnight_utc(date(2027, 1, 9))  # 周六
    completed = sh(2027, 1, 9, 22)
    nxt, all_day = advance_fixed_day(r, due, True, completed)
    assert all_day is True
    assert nxt == local_midnight_utc(date(2027, 1, 10))  # 周日


def test_fixed_day_requires_week_unit():
    with pytest.raises(RecurrenceError):
        advance_fixed_day(rule("fixed_day", 1, "month", "2027-01-04", [1]), sh(2027, 1, 4), False, sh(2027, 1, 4))


# ---------- 通用 ----------


def test_advance_dispatches_modes():
    nxt, all_day = advance(rule("after_completion", 1, "day"), None, False, sh(2027, 1, 2, 10))
    assert all_day is True
    assert nxt == local_midnight_utc(date(2027, 1, 3))


def test_add_months_clamps():
    assert add_months(date(2027, 1, 31), 1) == date(2027, 2, 28)
    assert add_months(date(2028, 1, 31), 1) == date(2028, 2, 29)
    assert add_months(date(2027, 12, 31), 2) == date(2028, 2, 29)


def test_three_rules_never_return_past_time_even_with_weird_clock():
    # 完成时刻早于当前截止时间，下一次仍必须严格晚于当前截止和完成时刻
    r = rule("scheduled", 1, "day", "2027-01-01")
    due = sh(2027, 1, 10, 9)
    completed = sh(2027, 1, 1, 8)
    nxt, _ = advance_scheduled(r, due, False, completed)
    assert nxt > due
    assert nxt > completed
