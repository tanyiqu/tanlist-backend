"""时间、时区与安全工具单元测试。"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import jwt
import pytest
from pydantic import ValidationError

from app.core.security import (
    create_access_token,
    decode_access_token,
    generate_refresh_token,
    hash_password,
    hash_refresh_token,
    verify_password,
)
from app.core.timeutil import (
    format_api_dt,
    is_local_midnight,
    local_date_of,
    local_midnight_utc,
    parse_date_str,
    to_local,
    utc_now,
)
from app.schemas.common import RecurrenceRuleInput, TaskCreateRequest, TaskUpdateRequest


def test_utc_boundary_maps_to_next_local_day():
    # UTC 2027-01-01T16:30Z 属于 Asia/Shanghai 2027-01-02
    dt = datetime(2027, 1, 1, 16, 30, 0)
    assert local_date_of(dt) == date(2027, 1, 2)
    local = to_local(dt)
    assert local.hour == 0 and local.minute == 30


def test_local_midnight_to_utc():
    assert local_midnight_utc(date(2027, 1, 2)) == datetime(2027, 1, 1, 16, 0, 0)
    assert is_local_midnight(datetime(2027, 1, 1, 16, 0, 0)) is True
    assert is_local_midnight(datetime(2027, 1, 1, 16, 0, 0, 1000)) is False
    assert is_local_midnight(datetime(2027, 1, 2, 1, 0, 0)) is False


def test_format_api_dt_millisecond_z():
    assert format_api_dt(datetime(2027, 1, 4, 1, 0, 0)) == "2027-01-04T01:00:00.000Z"
    assert format_api_dt(datetime(2027, 1, 4, 1, 0, 0, 250000)) == "2027-01-04T01:00:00.250Z"
    assert format_api_dt(None) is None


def test_utc_now_is_millisecond_precision():
    now = utc_now()
    assert now.microsecond % 1000 == 0
    assert now.tzinfo is None


def test_parse_date_str_rejects_bad_format():
    assert parse_date_str("2027-01-02") == date(2027, 1, 2)
    with pytest.raises(Exception):
        parse_date_str("2027-1-2")


def test_task_schema_parses_utc_and_rejects_offset_or_naive():
    parsed = TaskCreateRequest(title="任务", due_at="2027-01-04T01:00:00.500Z")
    assert parsed.due_at == datetime(2027, 1, 4, 1, 0, 0, 500000)
    with pytest.raises(ValidationError):
        TaskCreateRequest(title="任务", due_at="2027-01-04T09:00:00+08:00")
    with pytest.raises(ValidationError):
        TaskCreateRequest(title="任务", due_at="2027-01-04T09:00:00")
    with pytest.raises(ValidationError):
        TaskCreateRequest(title="任务", due_at="2027-01-04")


def test_task_schema_explicit_null_and_unknown_fields():
    with pytest.raises(ValidationError):
        TaskCreateRequest(title="任务", list_id=None)
    with pytest.raises(ValidationError):
        TaskCreateRequest(title="任务", tag_ids=None)
    with pytest.raises(ValidationError):
        TaskCreateRequest(title="任务", priority=None)
    with pytest.raises(ValidationError):
        TaskCreateRequest(title="任务", status="completed")
    with pytest.raises(ValidationError):
        TaskUpdateRequest(title=None)
    with pytest.raises(ValidationError):
        TaskUpdateRequest(completed_at="2027-01-01T00:00:00Z")
    # 可空字段允许显式 null
    upd = TaskUpdateRequest(notes=None, due_at=None, reminder_minutes_before=None, recurrence_rule=None)
    assert "notes" in upd.model_fields_set and upd.notes is None


def test_task_schema_notes_empty_becomes_null_and_title_trimmed():
    payload = TaskCreateRequest(title="  写周报  ", notes="")
    assert payload.title == "写周报"
    assert payload.notes is None
    with pytest.raises(ValidationError):
        TaskCreateRequest(title="   ")
    with pytest.raises(ValidationError):
        TaskCreateRequest(title="a" * 201)
    with pytest.raises(ValidationError):
        TaskCreateRequest(title="a", notes="x" * 10001)
    with pytest.raises(ValidationError):
        TaskCreateRequest(title="a", priority=4)
    with pytest.raises(ValidationError):
        TaskCreateRequest(title="a", reminder_minutes_before=10081)


def test_task_schema_tag_ids_dedupe_and_limit():
    tags = [1, 2, 2, 3, 4, 5, 6, 7, 8, 9, 10]
    payload = TaskCreateRequest(title="a", tag_ids=tags)
    assert payload.tag_ids == [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
    with pytest.raises(ValidationError):
        TaskCreateRequest(title="a", tag_ids=list(range(1, 12)))


def test_recurrence_input_validation():
    rule = RecurrenceRuleInput(
        mode="fixed_day",
        interval=2,
        unit="week",
        weekdays=[5, 1, 3, 3],
        anchor_date="2027-01-04",
    )
    assert rule.weekdays == [1, 3, 5]
    assert rule.version == 1

    invalid_cases = [
        dict(mode="fixed_day", interval=1, unit="month", weekdays=[1]),
        dict(mode="fixed_day", interval=1, unit="week", weekdays=[]),
        dict(mode="scheduled", interval=1, unit="day", weekdays=[1]),
        dict(mode="after_completion", interval=1, unit="day", anchor_date="2027-01-01"),
        dict(mode="scheduled", interval=0, unit="day"),
        dict(mode="scheduled", interval=1, unit="day", version=2),
        dict(mode="unknown", interval=1, unit="day"),
        dict(mode="scheduled", interval=1, unit="minute"),
    ]
    for kwargs in invalid_cases:
        with pytest.raises(ValidationError):
            RecurrenceRuleInput(**kwargs)


def test_password_hashing_and_verification():
    hashed = hash_password("password123")
    assert hashed != "password123"
    assert hashed.startswith("$argon2")
    assert verify_password("password123", hashed) is True
    assert verify_password("wrongpass1", hashed) is False
    assert verify_password("password123", "not-a-hash") is False


def test_jwt_claims_and_expiry():
    token = create_access_token(42, "secret-key-0123456789abcdef0123456789", 30)
    payload = decode_access_token(token, "secret-key-0123456789abcdef0123456789")
    assert payload["sub"] == "42"
    assert payload["type"] == "access"
    assert payload["exp"] - payload["iat"] == 1800

    expired = create_access_token(
        42,
        "secret-key-0123456789abcdef0123456789",
        30,
        now=datetime.now(timezone.utc) - timedelta(hours=2),
    )
    with pytest.raises(jwt.ExpiredSignatureError):
        decode_access_token(expired, "secret-key-0123456789abcdef0123456789")

    with pytest.raises(jwt.InvalidTokenError):
        decode_access_token(token, "another-secret-key-0123456789abcdef")


def test_refresh_token_is_random_and_hashed_as_sha256():
    first = generate_refresh_token()
    second = generate_refresh_token()
    assert first != second
    assert len(first) >= 32
    digest = hash_refresh_token(first)
    assert len(digest) == 64
    assert digest == hash_refresh_token(first)
    assert all(ch in "0123456789abcdef" for ch in digest)
