"""任务完成、幂等、取消完成与重复推进集成测试。"""
from __future__ import annotations

from datetime import datetime, time, timedelta, timezone

from sqlalchemy import func, select

from app.core.timeutil import (
    format_api_dt,
    local_datetime_to_utc,
    local_midnight_utc,
    to_local,
    utc_now,
)
from app.models import TaskCompletion
from app.services.recurrence import advance
from app.tests.conftest import auth_headers, create_task, register_user


def parse_api_dt(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%S.%fZ")


def today_local():
    return to_local(utc_now()).date()


def test_complete_non_recurring_idempotent_and_uncomplete(client, db_session):
    auth = register_user(client, "alice")
    headers = auth_headers(auth)
    due = local_datetime_to_utc(today_local() + timedelta(days=1), time(9, 0))
    task = create_task(client, auth, title="写周报", due_at=format_api_dt(due))
    task_id = task["id"]

    first = client.post(
        f"/api/v1/tasks/{task_id}/complete", headers={**headers, "Idempotency-Key": "key-1"}
    )
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["advanced"] is False
    assert body["task"]["status"] == "completed"
    assert body["task"]["completed_at"] is not None
    assert body["completion"]["id"] is not None
    assert body["completion"]["title_snapshot"] == "写周报"
    assert body["completion"]["occurrence_due_at"] == format_api_dt(due)
    assert body["completion"]["completed_at"] == body["task"]["completed_at"]
    completion_id = body["completion"]["id"]
    assert db_session.scalar(select(func.count(TaskCompletion.id))) == 1

    # 同一幂等键重试：返回同一条完成记录，不重复写
    retry = client.post(
        f"/api/v1/tasks/{task_id}/complete", headers={**headers, "Idempotency-Key": "key-1"}
    )
    assert retry.status_code == 200
    assert retry.json()["completion"]["id"] == completion_id
    assert retry.json()["advanced"] is False
    assert db_session.scalar(select(func.count(TaskCompletion.id))) == 1

    # 已完成任务再次完成（不同键或不带键）：返回 200，不新增记录，completion 为 null
    again = client.post(
        f"/api/v1/tasks/{task_id}/complete", headers={**headers, "Idempotency-Key": "key-2"}
    )
    assert again.status_code == 200
    assert again.json()["completion"] is None
    assert again.json()["task"]["status"] == "completed"
    again_no_key = client.post(f"/api/v1/tasks/{task_id}/complete", headers=headers)
    assert again_no_key.status_code == 200
    assert again_no_key.json()["completion"] is None
    assert db_session.scalar(select(func.count(TaskCompletion.id))) == 1

    # 已完成视图可查到
    completed_list = client.get("/api/v1/tasks?status=completed", headers=headers).json()
    assert completed_list["total"] == 1
    assert completed_list["items"][0]["id"] == task_id
    assert client.get("/api/v1/tasks", headers=headers).json()["total"] == 0

    # 取消完成：回到待办并删除最近一条完成记录
    uncompleted = client.post(f"/api/v1/tasks/{task_id}/uncomplete", headers=headers)
    assert uncompleted.status_code == 200, uncompleted.text
    assert uncompleted.json()["status"] == "pending"
    assert uncompleted.json()["completed_at"] is None
    db_session.rollback()
    assert db_session.scalar(select(func.count(TaskCompletion.id))) == 0
    assert client.get("/api/v1/tasks", headers=headers).json()["total"] == 1

    # 待办任务再次取消完成：原样返回
    unchanged = client.post(f"/api/v1/tasks/{task_id}/uncomplete", headers=headers)
    assert unchanged.status_code == 200
    assert unchanged.json()["status"] == "pending"


def test_uncomplete_deletes_latest_completion_record(client, db_session):
    from app.models import Task

    auth = register_user(client, "alice")
    headers = auth_headers(auth)
    task = create_task(client, auth, title="记录")
    now = utc_now()
    db_session.add_all(
        [
            TaskCompletion(
                user_id=auth["user"]["id"],
                task_id=task["id"],
                title_snapshot="记录",
                occurrence_due_at=None,
                completed_at=now - timedelta(minutes=2),
                idempotency_key="old",
                created_at=now,
            ),
            TaskCompletion(
                user_id=auth["user"]["id"],
                task_id=task["id"],
                title_snapshot="记录",
                occurrence_due_at=None,
                completed_at=now,
                idempotency_key="new",
                created_at=now,
            ),
        ]
    )
    row = db_session.get(Task, task["id"])
    assert row is not None
    row.status = 1
    row.completed_at = now
    db_session.commit()

    resp = client.post(f"/api/v1/tasks/{task['id']}/uncomplete", headers=headers)
    assert resp.status_code == 200
    db_session.rollback()
    remaining = db_session.scalars(
        select(TaskCompletion).where(TaskCompletion.task_id == task["id"])
    ).all()
    assert [item.idempotency_key for item in remaining] == ["old"]


def test_complete_without_key_allowed_for_non_recurring(client):
    auth = register_user(client, "alice")
    headers = auth_headers(auth)
    task = create_task(client, auth, title="普通任务")
    resp = client.post(f"/api/v1/tasks/{task['id']}/complete", headers=headers)
    assert resp.status_code == 200
    assert resp.json()["completion"] is not None
    assert resp.json()["completion"]["occurrence_due_at"] is None


def test_complete_rejects_invalid_idempotency_key(client):
    auth = register_user(client, "alice")
    headers = auth_headers(auth)
    task = create_task(client, auth, title="任务")
    too_long = client.post(
        f"/api/v1/tasks/{task['id']}/complete", headers={**headers, "Idempotency-Key": "a" * 65}
    )
    assert too_long.status_code == 422
    with_space = client.post(
        f"/api/v1/tasks/{task['id']}/complete", headers={**headers, "Idempotency-Key": "a b"}
    )
    assert with_space.status_code == 422


def test_recurring_completion_requires_key_and_is_idempotent(client, db_session):
    auth = register_user(client, "alice")
    headers = auth_headers(auth)
    due_date = today_local() + timedelta(days=1)
    due = local_datetime_to_utc(due_date, time(9, 0))
    expected_next = local_datetime_to_utc(due_date + timedelta(days=1), time(9, 0))
    rule = {
        "version": 1,
        "mode": "scheduled",
        "interval": 1,
        "unit": "day",
        "weekdays": [],
        "anchor_date": due_date.isoformat(),
    }
    task = create_task(
        client, auth, title="每日喝水", due_at=format_api_dt(due), recurrence_rule=rule
    )
    task_id = task["id"]

    missing_key = client.post(f"/api/v1/tasks/{task_id}/complete", headers=headers)
    assert missing_key.status_code == 422
    assert missing_key.json()["error"]["code"] == "VALIDATION_ERROR"

    first = client.post(
        f"/api/v1/tasks/{task_id}/complete", headers={**headers, "Idempotency-Key": "daily-1"}
    )
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["advanced"] is True
    assert body["task"]["status"] == "pending"
    assert body["task"]["completed_at"] is None
    assert body["task"]["due_at"] == format_api_dt(expected_next)
    assert body["task"]["recurrence_rule"]["anchor_date"] == due_date.isoformat()
    assert body["completion"]["occurrence_due_at"] == format_api_dt(due)
    completion_id = body["completion"]["id"]
    assert db_session.scalar(select(func.count(TaskCompletion.id))) == 1

    # 同一幂等键重试：不二次推进
    retry = client.post(
        f"/api/v1/tasks/{task_id}/complete", headers={**headers, "Idempotency-Key": "daily-1"}
    )
    assert retry.status_code == 200
    assert retry.json()["advanced"] is True
    assert retry.json()["task"]["due_at"] == format_api_dt(expected_next)
    assert retry.json()["completion"]["id"] == completion_id
    assert db_session.scalar(select(func.count(TaskCompletion.id))) == 1

    # 新幂等键再次完成：再推进一次
    second = client.post(
        f"/api/v1/tasks/{task_id}/complete", headers={**headers, "Idempotency-Key": "daily-2"}
    )
    assert second.status_code == 200
    assert second.json()["advanced"] is True
    assert second.json()["task"]["due_at"] == format_api_dt(expected_next + timedelta(days=1))
    db_session.rollback()
    assert db_session.scalar(select(func.count(TaskCompletion.id))) == 2

    # 重复任务（无论待办还是已完成状态）都不能取消完成
    for _ in range(1):
        uncomplete = client.post(f"/api/v1/tasks/{task_id}/uncomplete", headers=headers)
        assert uncomplete.status_code == 409
        assert uncomplete.json()["error"]["code"] == "RECURRING_UNCOMPLETE_UNSUPPORTED"
        assert uncomplete.json()["error"]["message"] == "重复任务不支持取消完成，可直接修改截止时间"


def test_scheduled_all_day_complete_next_day_and_clear_reminder(client):
    auth = register_user(client, "alice")
    headers = auth_headers(auth)
    today = today_local()
    due = local_midnight_utc(today)
    rule = {
        "version": 1,
        "mode": "scheduled",
        "interval": 1,
        "unit": "day",
        "weekdays": [],
        "anchor_date": today.isoformat(),
    }
    task = create_task(
        client,
        auth,
        title="每天打卡",
        due_at=format_api_dt(due),
        is_all_day=True,
        recurrence_rule=rule,
    )
    assert task["reminder_minutes_before"] is None
    resp = client.post(
        f"/api/v1/tasks/{task['id']}/complete", headers={**headers, "Idempotency-Key": "allday-1"}
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["advanced"] is True
    assert body["task"]["is_all_day"] is True
    assert body["task"]["due_at"] == format_api_dt(local_midnight_utc(today + timedelta(days=1)))
    assert body["task"]["reminder_minutes_before"] is None
    assert body["completion"]["occurrence_due_at"] == format_api_dt(due)


def test_after_completion_timed_keeps_reminder_and_uses_completion_time(client):
    auth = register_user(client, "alice")
    headers = auth_headers(auth)
    due = local_datetime_to_utc(today_local() + timedelta(days=1), time(9, 0))
    rule = {
        "version": 1,
        "mode": "after_completion",
        "interval": 3,
        "unit": "day",
        "weekdays": [],
        "anchor_date": None,
    }
    task = create_task(
        client,
        auth,
        title="每3天",
        due_at=format_api_dt(due),
        reminder_minutes_before=15,
        recurrence_rule=rule,
    )
    resp = client.post(
        f"/api/v1/tasks/{task['id']}/complete", headers={**headers, "Idempotency-Key": "after-1"}
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["advanced"] is True
    assert body["task"]["is_all_day"] is False
    assert body["task"]["reminder_minutes_before"] == 15
    assert body["task"]["recurrence_rule"]["anchor_date"] is None
    completed_at = parse_api_dt(body["completion"]["completed_at"])
    assert parse_api_dt(body["task"]["due_at"]) == completed_at + timedelta(days=3)


def test_after_completion_without_due_becomes_all_day(client):
    auth = register_user(client, "alice")
    headers = auth_headers(auth)
    rule = {
        "version": 1,
        "mode": "after_completion",
        "interval": 1,
        "unit": "day",
        "weekdays": [],
        "anchor_date": None,
    }
    task = create_task(client, auth, title="无截止", recurrence_rule=rule)
    resp = client.post(
        f"/api/v1/tasks/{task['id']}/complete", headers={**headers, "Idempotency-Key": "nodue-1"}
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["advanced"] is True
    assert body["task"]["is_all_day"] is True
    assert body["task"]["due_at"] is not None
    assert body["completion"]["occurrence_due_at"] is None
    completed_at = parse_api_dt(body["completion"]["completed_at"]).replace(tzinfo=timezone.utc)
    completed_local_date = to_local(completed_at.replace(tzinfo=None)).date()
    assert body["task"]["due_at"] == format_api_dt(local_midnight_utc(completed_local_date + timedelta(days=1)))


def test_fixed_day_completion_advances_to_next_selected_weekday(client):
    auth = register_user(client, "alice")
    headers = auth_headers(auth)
    due_date = today_local() + timedelta(days=1)
    due = local_datetime_to_utc(due_date, time(9, 0))
    rule = {
        "version": 1,
        "mode": "fixed_day",
        "interval": 1,
        "unit": "week",
        "weekdays": [1, 2, 3, 4, 5, 6, 7],
        "anchor_date": due_date.isoformat(),
    }
    task = create_task(client, auth, title="每天固定", due_at=format_api_dt(due), recurrence_rule=rule)
    resp = client.post(
        f"/api/v1/tasks/{task['id']}/complete", headers={**headers, "Idempotency-Key": "fixed-1"}
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["task"]["due_at"] == format_api_dt(due + timedelta(days=1))
    assert resp.json()["task"]["recurrence_rule"]["weekdays"] == [1, 2, 3, 4, 5, 6, 7]


def test_recurring_rule_can_be_removed_by_edit(client):
    auth = register_user(client, "alice")
    headers = auth_headers(auth)
    due = format_api_dt(local_datetime_to_utc(today_local() + timedelta(days=1), time(9, 0)))
    task = create_task(
        client,
        auth,
        title="每周",
        due_at=due,
        recurrence_rule={
            "version": 1,
            "mode": "scheduled",
            "interval": 1,
            "unit": "week",
            "weekdays": [],
            "anchor_date": None,
        },
    )
    removed = client.patch(f"/api/v1/tasks/{task['id']}", json={"recurrence_rule": None}, headers=headers)
    assert removed.status_code == 200
    assert removed.json()["recurrence_rule"] is None
    # 现在可以正常完成并取消完成
    done = client.post(
        f"/api/v1/tasks/{task['id']}/complete", headers={**headers, "Idempotency-Key": "plain-1"}
    )
    assert done.json()["advanced"] is False
    assert done.json()["task"]["status"] == "completed"
    undone = client.post(f"/api/v1/tasks/{task['id']}/uncomplete", headers=headers)
    assert undone.status_code == 200
