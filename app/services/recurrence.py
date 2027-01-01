"""重复规则推进引擎（纯函数，不依赖数据库）。

规则结构见设计文档 5.2：
{
  "version": 1, "mode": "scheduled", "interval": 1, "unit": "week",
  "weekdays": [], "anchor_date": "2027-01-02"
}
所有输入输出的时间均为 naive UTC（毫秒精度）；日期计算统一按 Asia/Shanghai。
"""
from __future__ import annotations

import calendar
from datetime import date, datetime, time, timedelta
from typing import Any, Mapping

from app.core.timeutil import (
    local_date_of,
    local_datetime_to_utc,
    local_midnight_utc,
    to_local,
)

MAX_STEPS = 200_000


class RecurrenceError(ValueError):
    """规则无法推进或规则非法。"""


def add_months(day: date, months: int) -> date:
    total = day.year * 12 + (day.month - 1) + months
    year, month_index = divmod(total, 12)
    month = month_index + 1
    if not (1 <= year <= 9999):
        raise RecurrenceError("日期超出可表示范围")
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(day.day, last_day))


def add_unit(day: date, unit: str, amount: int) -> date:
    if unit == "day":
        try:
            return day + timedelta(days=amount)
        except OverflowError as exc:  # pragma: no cover - 极端日期
            raise RecurrenceError("日期超出可表示范围") from exc
    if unit == "week":
        try:
            return day + timedelta(weeks=amount)
        except OverflowError as exc:  # pragma: no cover
            raise RecurrenceError("日期超出可表示范围") from exc
    if unit == "month":
        return add_months(day, amount)
    if unit == "year":
        return add_months(day, amount * 12)
    raise RecurrenceError("未知的时间单位")


def _rule_value(rule: Mapping[str, Any], key: str, default: Any = None) -> Any:
    return rule.get(key, default)


def _anchor(rule: Mapping[str, Any]) -> date:
    raw = _rule_value(rule, "anchor_date")
    if isinstance(raw, date) and not isinstance(raw, datetime):
        return raw
    if isinstance(raw, str) and raw:
        try:
            return date.fromisoformat(raw)
        except ValueError as exc:
            raise RecurrenceError("anchor_date 非法") from exc
    raise RecurrenceError("缺少 anchor_date")


def advance_scheduled(
    rule: Mapping[str, Any],
    due_at: datetime,
    is_all_day: bool,
    completed_at: datetime,
) -> tuple[datetime, bool]:
    """按时间（scheduled）：以锚点日期为基准，与何时完成无关。"""
    if due_at is None:
        raise RecurrenceError("按时间重复必须设置截止时间")
    unit = _rule_value(rule, "unit")
    interval = int(_rule_value(rule, "interval"))
    anchor = _anchor(rule)
    current_date = local_date_of(due_at)
    current_local = to_local(due_at)
    local_time_including_ms = current_local.time().replace(tzinfo=None)
    completed_date = local_date_of(completed_at)

    for k in range(MAX_STEPS):
        candidate_date = add_unit(anchor, unit, k * interval)
        if is_all_day:
            if candidate_date > current_date and candidate_date > completed_date:
                return local_midnight_utc(candidate_date), True
        else:
            candidate = local_datetime_to_utc(candidate_date, local_time_including_ms)
            if candidate > due_at and candidate > completed_at:
                return candidate, False
    raise RecurrenceError("重复规则推进次数超出上限")


def advance_fixed_day(
    rule: Mapping[str, Any],
    due_at: datetime,
    is_all_day: bool,
    completed_at: datetime,
) -> tuple[datetime, bool]:
    """固定日（fixed_day）：每 N 周的指定星期几，unit 必须是 week。"""
    if due_at is None:
        raise RecurrenceError("固定日重复必须设置截止时间")
    if _rule_value(rule, "unit") != "week":
        raise RecurrenceError("固定日重复只支持周")
    interval = int(_rule_value(rule, "interval"))
    weekdays = sorted(int(d) for d in _rule_value(rule, "weekdays", []))
    if not weekdays:
        raise RecurrenceError("固定日重复必须选择星期")
    anchor = _anchor(rule)
    anchor_monday = anchor - timedelta(days=anchor.weekday())
    current_date = local_date_of(due_at)
    local_time = to_local(due_at).time().replace(tzinfo=None)
    completed_date = local_date_of(completed_at)

    for k in range(MAX_STEPS):
        try:
            week_monday = anchor_monday + timedelta(weeks=k * interval)
        except OverflowError:
            break
        if week_monday.year > 9999:
            break
        for weekday in weekdays:
            try:
                candidate_date = week_monday + timedelta(days=weekday - 1)
            except OverflowError:
                continue
            if candidate_date.year > 9999:
                continue
            if is_all_day:
                if candidate_date > current_date and candidate_date > completed_date:
                    return local_midnight_utc(candidate_date), True
            else:
                candidate = local_datetime_to_utc(candidate_date, local_time)
                if candidate > due_at and candidate > completed_at:
                    return candidate, False
    raise RecurrenceError("重复规则推进次数超出上限")


def advance_after_completion(
    rule: Mapping[str, Any],
    due_at: datetime | None,
    is_all_day: bool,
    completed_at: datetime,
) -> tuple[datetime, bool]:
    """完成后（after_completion）：以实际完成时刻为起点。"""
    unit = _rule_value(rule, "unit")
    interval = int(_rule_value(rule, "interval"))
    completed_local = to_local(completed_at)
    base_date = completed_local.date()
    target_date = add_unit(base_date, unit, interval)

    if is_all_day or due_at is None:
        return local_midnight_utc(target_date), True

    local_clock = completed_local.time().replace(tzinfo=None)
    return local_datetime_to_utc(target_date, local_clock), False


def advance(
    rule: Mapping[str, Any],
    due_at: datetime | None,
    is_all_day: bool,
    completed_at: datetime,
) -> tuple[datetime, bool]:
    mode = _rule_value(rule, "mode")
    if mode == "scheduled":
        assert due_at is not None
        return advance_scheduled(rule, due_at, is_all_day, completed_at)
    if mode == "fixed_day":
        assert due_at is not None
        return advance_fixed_day(rule, due_at, is_all_day, completed_at)
    if mode == "after_completion":
        return advance_after_completion(rule, due_at, is_all_day, completed_at)
    raise RecurrenceError("未知的重复模式")


def describe_recurrence(rule: Mapping[str, Any] | None) -> str:
    """给日志与调试用的简短中文摘要（客户端各自实现展示）。"""
    if not rule:
        return "不重复"
    mode = rule.get("mode")
    interval = rule.get("interval")
    unit_map = {"day": "天", "week": "周", "month": "月", "year": "年"}
    unit = unit_map.get(rule.get("unit"), str(rule.get("unit")))
    base = f"每 {interval} {unit}"
    if mode == "after_completion":
        return f"{base}（完成后）"
    if mode == "fixed_day":
        weekdays = rule.get("weekdays") or []
        names = "、".join("一二三四五六日"[int(d) - 1] for d in weekdays)
        return f"{base} · 周{names}"
    return base


__all__ = [
    "MAX_STEPS",
    "RecurrenceError",
    "add_months",
    "add_unit",
    "advance",
    "advance_after_completion",
    "advance_fixed_day",
    "advance_scheduled",
    "describe_recurrence",
]
