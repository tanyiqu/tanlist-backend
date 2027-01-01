"""时间与时区工具：业务日期固定按 Asia/Shanghai，存储统一为无时区 UTC（毫秒精度）。"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

UTC = timezone.utc
SHANGHAI = ZoneInfo("Asia/Shanghai")


def _truncate_ms(dt: datetime) -> datetime:
    return dt.replace(microsecond=(dt.microsecond // 1000) * 1000)


def utc_now() -> datetime:
    """当前 UTC 时间（naive，毫秒精度），用于写入数据库。"""
    return _truncate_ms(datetime.now(UTC).replace(tzinfo=None))


def db_to_utc(dt: datetime) -> datetime:
    """数据库中的 naive UTC 转 aware UTC。"""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def to_local(dt: datetime) -> datetime:
    """naive/aware UTC 转 Asia/Shanghai 本地时间。"""
    return db_to_utc(dt).astimezone(SHANGHAI)


def local_naive_to_utc(local_dt: datetime) -> datetime:
    """Asia/Shanghai 本地 naive 时间转 UTC naive。"""
    aware = local_dt.replace(tzinfo=SHANGHAI)
    return _truncate_ms(aware.astimezone(UTC).replace(tzinfo=None))


def local_date_of(dt: datetime) -> date:
    return to_local(dt).date()


def local_time_of(dt: datetime) -> time:
    return to_local(dt).time().replace(microsecond=0)


def local_midnight_utc(day: date) -> datetime:
    """Asia/Shanghai 某天 00:00 对应的 UTC naive。"""
    return local_naive_to_utc(datetime.combine(day, time(0, 0, 0)))


def local_datetime_to_utc(day: date, local_time: time, ms: int | None = None) -> datetime:
    dt = datetime.combine(day, local_time)
    if ms is not None:
        dt = dt.replace(microsecond=ms * 1000)
    return local_naive_to_utc(dt)


def local_day_bounds_utc(day: date) -> tuple[datetime, datetime]:
    """[当天 00:00, 次日 00:00) 的 UTC naive 区间。"""
    return local_midnight_utc(day), local_midnight_utc(day + timedelta(days=1))


def is_local_midnight(dt: datetime) -> bool:
    local = to_local(dt)
    return local.hour == 0 and local.minute == 0 and local.second == 0 and local.microsecond == 0


def format_api_dt(dt: datetime | None) -> str | None:
    """输出 ISO 8601 UTC，毫秒精度，以 Z 结尾。"""
    if dt is None:
        return None
    value = db_to_utc(dt)
    ms = value.microsecond // 1000
    return value.strftime("%Y-%m-%dT%H:%M:%S") + f".{ms:03d}Z"


def parse_date_str(value: str, field: str = "date") -> date:
    from .errors import validation_error

    try:
        if len(value) != 10:
            raise ValueError
        return date.fromisoformat(value)
    except ValueError:
        raise validation_error("日期格式应为 YYYY-MM-DD", field=field, reason="日期格式应为 YYYY-MM-DD")
