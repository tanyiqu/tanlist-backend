"""任务创建、编辑与字段校验集成测试。"""
from __future__ import annotations

from datetime import date, time

from app.core.timeutil import format_api_dt, local_datetime_to_utc
from app.tests.conftest import auth_headers, create_task, register_user


def sh_iso(year: int, month: int, day: int, hour: int = 0, minute: int = 0) -> str:
    return format_api_dt(local_datetime_to_utc(date(year, month, day), time(hour, minute)))


def test_create_task_defaults(client):
    auth = register_user(client, "alice")
    headers = auth_headers(auth)
    resp = client.post("/api/v1/tasks", json={"title": "  写周报  "}, headers=headers)
    assert resp.status_code == 201, resp.text
    task = resp.json()
    assert task["title"] == "写周报"
    assert task["notes"] is None
    assert task["list"]["name"] == "收集箱"
    assert task["list"]["is_inbox"] is True
    assert task["tags"] == []
    assert task["due_at"] is None
    assert task["is_all_day"] is False
    assert task["priority"] == 0
    assert task["reminder_minutes_before"] is None
    assert task["status"] == "pending"
    assert task["completed_at"] is None
    assert task["recurrence_rule"] is None
    assert task["created_at"].endswith("Z") and task["updated_at"].endswith("Z")
    for forbidden in ("user_id", "deleted_at", "due_date"):
        assert forbidden not in task

    fetched = client.get(f"/api/v1/tasks/{task['id']}", headers=headers)
    assert fetched.status_code == 200
    assert fetched.json() == task


def test_create_task_with_all_fields(client):
    auth = register_user(client, "alice")
    headers = auth_headers(auth)
    lists = client.get("/api/v1/lists", headers=headers).json()
    work = lists[2]
    tag = client.post("/api/v1/tags", json={"name": "重要", "color": "#E5484D"}, headers=headers).json()
    payload = {
        "title": "写周报",
        "notes": "第一行\n第二行",
        "list_id": work["id"],
        "due_at": "2027-01-04T01:00:00Z",
        "priority": 2,
        "reminder_minutes_before": 15,
        "tag_ids": [tag["id"]],
    }
    resp = client.post("/api/v1/tasks", json=payload, headers=headers)
    assert resp.status_code == 201, resp.text
    task = resp.json()
    assert task["notes"] == "第一行\n第二行"
    assert task["list"] == {
        "id": work["id"],
        "name": "工作",
        "color": "#4C9AFF",
        "icon": "💻",
        "is_inbox": False,
    }
    assert task["tags"] == [{"id": tag["id"], "name": "重要", "color": "#E5484D"}]
    assert task["due_at"] == "2027-01-04T01:00:00.000Z"
    assert task["priority"] == 2
    assert task["reminder_minutes_before"] == 15


def test_create_task_validation_matrix(client):
    auth = register_user(client, "alice")
    headers = auth_headers(auth)
    lists = client.get("/api/v1/lists", headers=headers).json()
    tag = client.post("/api/v1/tags", json={"name": "重要"}, headers=headers).json()

    invalid_payloads = [
        {"title": ""},
        {"title": "   "},
        {"title": "a" * 201},
        {"title": "x", "status": "completed"},
        {"title": "x", "completed_at": "2027-01-01T00:00:00Z"},
        {"title": "x", "unknown_field": 1},
        {"title": "x", "priority": 4},
        {"title": "x", "priority": -1},
        {"title": "x", "notes": "a" * 10001},
        {"title": "x", "reminder_minutes_before": 10081},
        {"title": "x", "reminder_minutes_before": 15},
        {"title": "x", "reminder_minutes_before": 0, "due_at": "2027-01-04T01:00:00Z", "is_all_day": True},
        {"title": "x", "is_all_day": True},
        {"title": "x", "due_at": "2027-01-04T01:00:00Z", "is_all_day": True},
        {"title": "x", "due_at": "2027-01-04T09:00:00+08:00"},
        {"title": "x", "due_at": "2027-01-04T09:00:00"},
        {"title": "x", "due_at": "2027-01-04"},
        {"title": "x", "list_id": None},
        {"title": "x", "tag_ids": None},
        {"title": "x", "tag_ids": list(range(1, 12))},
        {"title": "x", "notes": 123},
    ]
    for payload in invalid_payloads:
        resp = client.post("/api/v1/tasks", json=payload, headers=headers)
        assert resp.status_code == 422, (payload, resp.text)
        body = resp.json()
        assert body["error"]["code"] == "VALIDATION_ERROR"
        assert body["error"]["message"]

    missing_list = client.post("/api/v1/tasks", json={"title": "x", "list_id": 999999}, headers=headers)
    assert missing_list.status_code == 404
    missing_tag = client.post("/api/v1/tasks", json={"title": "x", "tag_ids": [999999]}, headers=headers)
    assert missing_tag.status_code == 404


def test_create_all_day_and_reminder_rules(client):
    auth = register_user(client, "alice")
    headers = auth_headers(auth)

    all_day = client.post(
        "/api/v1/tasks",
        json={"title": "全天任务", "due_at": sh_iso(2027, 1, 2), "is_all_day": True},
        headers=headers,
    )
    assert all_day.status_code == 201, all_day.text
    body = all_day.json()
    assert body["due_at"] == "2027-01-01T16:00:00.000Z"
    assert body["is_all_day"] is True
    assert body["reminder_minutes_before"] is None

    max_reminder = client.post(
        "/api/v1/tasks",
        json={"title": "最大提醒", "due_at": sh_iso(2027, 1, 2, 9), "reminder_minutes_before": 10080},
        headers=headers,
    )
    assert max_reminder.status_code == 201
    assert max_reminder.json()["reminder_minutes_before"] == 10080

    zero_reminder = client.post(
        "/api/v1/tasks",
        json={"title": "准时提醒", "due_at": sh_iso(2027, 1, 2, 9), "reminder_minutes_before": 0},
        headers=headers,
    )
    assert zero_reminder.status_code == 201
    assert zero_reminder.json()["reminder_minutes_before"] == 0

    empty_notes = client.post("/api/v1/tasks", json={"title": "空备注", "notes": ""}, headers=headers)
    assert empty_notes.status_code == 201
    assert empty_notes.json()["notes"] is None

    notes_10000 = client.post("/api/v1/tasks", json={"title": "长备注", "notes": "字" * 10000}, headers=headers)
    assert notes_10000.status_code == 201
    assert len(notes_10000.json()["notes"]) == 10000


def test_patch_merge_and_clearable_fields(client):
    auth = register_user(client, "alice")
    headers = auth_headers(auth)
    work = client.get("/api/v1/lists", headers=headers).json()[2]
    tag = client.post("/api/v1/tags", json={"name": "重要"}, headers=headers).json()
    task = create_task(
        client,
        auth,
        title="原标题",
        notes="原备注",
        list_id=work["id"],
        due_at=sh_iso(2027, 1, 4, 9),
        priority=2,
        reminder_minutes_before=30,
        tag_ids=[tag["id"]],
    )
    task_id = task["id"]

    # 只改标题，其他保持不变
    resp = client.patch(f"/api/v1/tasks/{task_id}", json={"title": "新标题"}, headers=headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["title"] == "新标题"
    assert data["notes"] == "原备注"
    assert data["list"]["id"] == work["id"]
    assert data["priority"] == 2
    assert data["reminder_minutes_before"] == 30
    assert data["due_at"] == task["due_at"]
    assert [t["id"] for t in data["tags"]] == [tag["id"]]

    # 空字符串备注保存为 null；显式 null 清空
    empty = client.patch(f"/api/v1/tasks/{task_id}", json={"notes": ""}, headers=headers)
    assert empty.json()["notes"] is None
    null_notes = client.patch(f"/api/v1/tasks/{task_id}", json={"notes": None}, headers=headers)
    assert null_notes.status_code == 200 and null_notes.json()["notes"] is None

    # 不可空字段显式 null 与未知字段
    for payload in [
        {"title": None},
        {"list_id": None},
        {"priority": None},
        {"tag_ids": None},
        {"is_all_day": None},
        {"status": "completed"},
        {"completed_at": "2027-01-01T00:00:00Z"},
        {"foo": "bar"},
    ]:
        bad = client.patch(f"/api/v1/tasks/{task_id}", json=payload, headers=headers)
        assert bad.status_code == 422, (payload, bad.text)

    # 清空截止时间：提醒自动清空，is_all_day 保持 false
    cleared = client.patch(f"/api/v1/tasks/{task_id}", json={"due_at": None}, headers=headers)
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["due_at"] is None
    assert cleared.json()["reminder_minutes_before"] is None
    assert cleared.json()["is_all_day"] is False

    # 重新设置定时截止 + 提醒；再切换为全天：提醒自动清空
    timed = client.patch(
        f"/api/v1/tasks/{task_id}",
        json={"due_at": sh_iso(2027, 1, 5, 9), "reminder_minutes_before": 15},
        headers=headers,
    )
    assert timed.json()["reminder_minutes_before"] == 15
    allday = client.patch(
        f"/api/v1/tasks/{task_id}",
        json={"due_at": sh_iso(2027, 1, 5), "is_all_day": True},
        headers=headers,
    )
    assert allday.status_code == 200, allday.text
    assert allday.json()["is_all_day"] is True
    assert allday.json()["reminder_minutes_before"] is None

    # 全天任务清空截止时间：自动回到非全天
    cleared_allday = client.patch(f"/api/v1/tasks/{task_id}", json={"due_at": None}, headers=headers)
    assert cleared_allday.status_code == 200, cleared_allday.text
    assert cleared_allday.json()["due_at"] is None
    assert cleared_allday.json()["is_all_day"] is False

    # 全天任务显式设置提醒必须报错
    bad_reminder = client.patch(
        f"/api/v1/tasks/{task_id}",
        json={"due_at": sh_iso(2027, 1, 5), "is_all_day": True, "reminder_minutes_before": 15},
        headers=headers,
    )
    assert bad_reminder.status_code == 422


def test_patch_tags_replace_whole_set(client):
    auth = register_user(client, "alice")
    headers = auth_headers(auth)
    tag1 = client.post("/api/v1/tags", json={"name": "标签1"}, headers=headers).json()
    tag2 = client.post("/api/v1/tags", json={"name": "标签2"}, headers=headers).json()
    task = create_task(client, auth, title="任务", tag_ids=[tag1["id"]])

    replaced = client.patch(f"/api/v1/tasks/{task['id']}", json={"tag_ids": [tag2["id"]]}, headers=headers)
    assert replaced.status_code == 200
    assert [t["id"] for t in replaced.json()["tags"]] == [tag2["id"]]
    cleared = client.patch(f"/api/v1/tasks/{task['id']}", json={"tag_ids": []}, headers=headers)
    assert cleared.json()["tags"] == []


def test_recurrence_rule_create_and_validation(client):
    auth = register_user(client, "alice")
    headers = auth_headers(auth)

    # 缺截止时间的 scheduled / fixed_day -> INVALID_RECURRENCE
    for rule in [
        {"version": 1, "mode": "scheduled", "interval": 1, "unit": "day", "weekdays": [], "anchor_date": None},
        {"version": 1, "mode": "fixed_day", "interval": 1, "unit": "week", "weekdays": [1], "anchor_date": None},
    ]:
        resp = client.post("/api/v1/tasks", json={"title": "x", "recurrence_rule": rule}, headers=headers)
        assert resp.status_code == 422, resp.text
        assert resp.json()["error"]["code"] == "INVALID_RECURRENCE"

    # 结构错误统一 422 INVALID_RECURRENCE
    bad_rules = [
        {"version": 2, "mode": "scheduled", "interval": 1, "unit": "day"},
        {"version": 1, "mode": "scheduled", "interval": 0, "unit": "day"},
        {"version": 1, "mode": "scheduled", "interval": 1, "unit": "minute"},
        {"version": 1, "mode": "fixed_day", "interval": 1, "unit": "month", "weekdays": [1]},
        {"version": 1, "mode": "fixed_day", "interval": 1, "unit": "week", "weekdays": []},
        {"version": 1, "mode": "fixed_day", "interval": 1, "unit": "week", "weekdays": [8]},
        {"version": 1, "mode": "scheduled", "interval": 1, "unit": "day", "weekdays": [1]},
        {"version": 1, "mode": "after_completion", "interval": 1, "unit": "day", "anchor_date": "2027-01-01"},
        {"version": 1, "mode": "unknown", "interval": 1, "unit": "day"},
        {"version": 1, "mode": "scheduled", "interval": 1, "unit": "day", "extra": 1},
    ]
    for rule in bad_rules:
        resp = client.post(
            "/api/v1/tasks",
            json={"title": "x", "due_at": sh_iso(2027, 1, 2, 9), "recurrence_rule": rule},
            headers=headers,
        )
        assert resp.status_code == 422, (rule, resp.text)
        assert resp.json()["error"]["code"] == "INVALID_RECURRENCE", rule

    # scheduled：客户端 anchor_date 被忽略，统一取最终 due_at 的上海本地日期
    due = sh_iso(2027, 1, 2, 9)
    created = client.post(
        "/api/v1/tasks",
        json={
            "title": "每日复盘",
            "due_at": due,
            "recurrence_rule": {
                "version": 1,
                "mode": "scheduled",
                "interval": 1,
                "unit": "day",
                "weekdays": [],
                "anchor_date": "2020-01-01",
            },
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text
    assert created.json()["recurrence_rule"] == {
        "version": 1,
        "mode": "scheduled",
        "interval": 1,
        "unit": "day",
        "weekdays": [],
        "anchor_date": "2027-01-02",
    }

    # fixed_day 允许没有 anchor_date，自动生成
    created_fixed = client.post(
        "/api/v1/tasks",
        json={
            "title": "固定日",
            "due_at": due,
            "recurrence_rule": {
                "version": 1,
                "mode": "fixed_day",
                "interval": 2,
                "unit": "week",
                "weekdays": [5, 1, 3, 3],
            },
        },
        headers=headers,
    )
    assert created_fixed.status_code == 201, created_fixed.text
    assert created_fixed.json()["recurrence_rule"] == {
        "version": 1,
        "mode": "fixed_day",
        "interval": 2,
        "unit": "week",
        "weekdays": [1, 3, 5],
        "anchor_date": "2027-01-02",
    }

    # after_completion 允许没有截止时间
    created_after = client.post(
        "/api/v1/tasks",
        json={
            "title": "完成后重复",
            "recurrence_rule": {
                "version": 1,
                "mode": "after_completion",
                "interval": 3,
                "unit": "day",
                "weekdays": [],
                "anchor_date": None,
            },
        },
        headers=headers,
    )
    assert created_after.status_code == 201, created_after.text
    assert created_after.json()["due_at"] is None
    assert created_after.json()["recurrence_rule"]["anchor_date"] is None


def test_patch_recurrence_clear_and_conflicts(client):
    auth = register_user(client, "alice")
    headers = auth_headers(auth)
    rule = {"version": 1, "mode": "scheduled", "interval": 1, "unit": "week", "weekdays": [], "anchor_date": None}
    task = create_task(client, auth, title="每周", due_at=sh_iso(2027, 1, 2, 9), recurrence_rule=rule)
    task_id = task["id"]

    # 只清空截止时间但保留 scheduled 规则 -> 422 INVALID_RECURRENCE
    bad = client.patch(f"/api/v1/tasks/{task_id}", json={"due_at": None}, headers=headers)
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "INVALID_RECURRENCE"

    # 同时清空截止时间和重复规则 -> 成功
    ok = client.patch(
        f"/api/v1/tasks/{task_id}", json={"due_at": None, "recurrence_rule": None}, headers=headers
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["due_at"] is None
    assert ok.json()["recurrence_rule"] is None

    # 改为 after_completion 时 anchor_date 置空；随后清空截止时间成功
    task2 = create_task(client, auth, title="每周2", due_at=sh_iso(2027, 1, 2, 9), recurrence_rule=rule)
    changed = client.patch(
        f"/api/v1/tasks/{task2['id']}",
        json={
            "recurrence_rule": {
                "version": 1,
                "mode": "after_completion",
                "interval": 2,
                "unit": "day",
                "weekdays": [],
                "anchor_date": None,
            }
        },
        headers=headers,
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["recurrence_rule"]["mode"] == "after_completion"
    assert changed.json()["recurrence_rule"]["anchor_date"] is None
    without_due = client.patch(f"/api/v1/tasks/{task2['id']}", json={"due_at": None}, headers=headers)
    assert without_due.status_code == 200
    assert without_due.json()["due_at"] is None
    assert without_due.json()["recurrence_rule"]["mode"] == "after_completion"


def test_anchor_reset_rules(client):
    auth = register_user(client, "alice")
    headers = auth_headers(auth)
    rule = {"version": 1, "mode": "scheduled", "interval": 1, "unit": "month", "weekdays": [], "anchor_date": None}
    task = create_task(
        client, auth, title="每月月底", due_at=sh_iso(2027, 1, 31, 10), recurrence_rule=rule
    )
    task_id = task["id"]
    assert task["recurrence_rule"]["anchor_date"] == "2027-01-31"

    # 完成 1 月这次 -> 下一次 2 月 28 日，锚点仍为 1 月 31 日
    completed = client.post(
        f"/api/v1/tasks/{task_id}/complete",
        headers={**headers, "Idempotency-Key": "anchor-test-1"},
    )
    assert completed.status_code == 200, completed.text
    after_complete = completed.json()["task"]
    assert after_complete["due_at"] == "2027-02-28T02:00:00.000Z"  # 上海 2/28 10:00
    assert after_complete["recurrence_rule"]["anchor_date"] == "2027-01-31"

    # 同一天只改具体时刻：锚点保持不变
    same_day = client.patch(f"/api/v1/tasks/{task_id}", json={"due_at": sh_iso(2027, 2, 28, 11)}, headers=headers)
    assert same_day.status_code == 200, same_day.text
    assert same_day.json()["recurrence_rule"]["anchor_date"] == "2027-01-31"

    # 同一天切换全天：锚点保持不变
    same_day_all_day = client.patch(
        f"/api/v1/tasks/{task_id}",
        json={"due_at": sh_iso(2027, 2, 28), "is_all_day": True},
        headers=headers,
    )
    assert same_day_all_day.status_code == 200, same_day_all_day.text
    assert same_day_all_day.json()["recurrence_rule"]["anchor_date"] == "2027-01-31"

    # 改到另一天（同时关闭全天）：锚点重置为新的本地日期
    other_day = client.patch(
        f"/api/v1/tasks/{task_id}",
        json={"due_at": sh_iso(2027, 3, 15, 9), "is_all_day": False},
        headers=headers,
    )
    assert other_day.status_code == 200, other_day.text
    assert other_day.json()["recurrence_rule"]["anchor_date"] == "2027-03-15"

    # 显式修改规则：以规则优先，但锚点仍取最终截止时间的本地日期
    explicit = client.patch(
        f"/api/v1/tasks/{task_id}",
        json={
            "recurrence_rule": {
                "version": 1,
                "mode": "scheduled",
                "interval": 2,
                "unit": "week",
                "weekdays": [],
                "anchor_date": "2020-01-01",
            }
        },
        headers=headers,
    )
    assert explicit.status_code == 200, explicit.text
    assert explicit.json()["recurrence_rule"] == {
        "version": 1,
        "mode": "scheduled",
        "interval": 2,
        "unit": "week",
        "weekdays": [],
        "anchor_date": "2027-03-15",
    }


def test_delete_task_is_soft_and_hidden(client, db_session):
    from sqlalchemy import select

    from app.models import Task

    auth = register_user(client, "alice")
    headers = auth_headers(auth)
    task = create_task(client, auth, title="要删除")
    assert client.delete(f"/api/v1/tasks/{task['id']}", headers=headers).status_code == 204
    assert client.get(f"/api/v1/tasks/{task['id']}", headers=headers).status_code == 404
    assert client.patch(f"/api/v1/tasks/{task['id']}", json={"title": "x"}, headers=headers).status_code == 404
    assert client.delete(f"/api/v1/tasks/{task['id']}", headers=headers).status_code == 404
    assert client.post(f"/api/v1/tasks/{task['id']}/complete", headers=headers).status_code == 404
    assert client.post(f"/api/v1/tasks/{task['id']}/uncomplete", headers=headers).status_code == 404

    row = db_session.scalar(select(Task).where(Task.id == task["id"]))
    assert row is not None and row.deleted_at is not None
    assert client.get("/api/v1/tasks", headers=headers).json()["total"] == 0
    overview = client.get("/api/v1/overview", headers=headers).json()
    assert overview["pending"]["all"] == 0
