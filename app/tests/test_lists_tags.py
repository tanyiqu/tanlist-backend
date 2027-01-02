"""清单与标签集成测试。"""
from __future__ import annotations

from sqlalchemy import select

from app.core.timeutil import utc_now
from app.models import Task, TaskList, Tag
from app.tests.conftest import auth_headers, create_task, register_user


def test_lists_crud_and_inbox_immutable(client):
    auth = register_user(client, "alice")
    headers = auth_headers(auth)
    lists = client.get("/api/v1/lists", headers=headers).json()
    inbox, personal, work = lists

    created = client.post(
        "/api/v1/lists",
        json={"name": "  学习  ", "color": "#abcdef", "icon": " 📚 "},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    item = created.json()
    assert item["name"] == "学习"
    assert item["color"] == "#ABCDEF"
    assert item["icon"] == "📚"
    assert item["is_inbox"] is False
    assert item["pending_count"] == 0

    # 默认颜色与图标
    default_created = client.post("/api/v1/lists", json={"name": "默认样式"}, headers=headers)
    assert default_created.status_code == 201
    assert default_created.json()["color"] == "#4C7DF0"
    assert default_created.json()["icon"] == "📋"

    # 重名（含收集箱名称）、非法参数
    duplicate = client.post("/api/v1/lists", json={"name": "学习"}, headers=headers)
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "DUPLICATE"
    assert client.post("/api/v1/lists", json={"name": "收集箱"}, headers=headers).status_code == 409
    assert client.post("/api/v1/lists", json={"name": "x", "color": "red"}, headers=headers).status_code == 422
    assert client.post("/api/v1/lists", json={"name": "x", "icon": "   "}, headers=headers).status_code == 422
    assert client.post("/api/v1/lists", json={"name": "x" * 31}, headers=headers).status_code == 422
    assert client.post("/api/v1/lists", json={"name": "  "}, headers=headers).status_code == 422

    # 修改普通清单
    patched = client.patch(
        f"/api/v1/lists/{item['id']}", json={"name": "读书", "color": "#2F9E6B"}, headers=headers
    )
    assert patched.status_code == 200
    assert patched.json()["name"] == "读书"
    assert patched.json()["color"] == "#2F9E6B"
    assert patched.json()["icon"] == "📚"

    # 重命名为已有名称冲突
    conflict = client.patch(f"/api/v1/lists/{item['id']}", json={"name": "个人"}, headers=headers)
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "DUPLICATE"

    # 收集箱不可修改、不可删除
    for method, kwargs in [
        ("patch", {"json": {"name": "新收集箱"}}),
        ("delete", {}),
    ]:
        resp = getattr(client, method)(f"/api/v1/lists/{inbox['id']}", headers=headers, **kwargs)
        assert resp.status_code == 409
        assert resp.json()["error"]["code"] == "INBOX_IMMUTABLE"

    # 顺序：收集箱永远第一，其余按 id 升序
    final_lists = client.get("/api/v1/lists", headers=headers).json()
    assert final_lists[0]["id"] == inbox["id"]
    assert [x["id"] for x in final_lists[1:]] == sorted(x["id"] for x in final_lists[1:])


def test_delete_list_moves_all_tasks_including_completed_and_deleted(client, db_session):
    auth = register_user(client, "alice")
    headers = auth_headers(auth)
    lists = client.get("/api/v1/lists", headers=headers).json()
    inbox, _personal, work = lists

    pending = create_task(client, auth, title="待办", list_id=work["id"])
    completed = create_task(client, auth, title="已完成", list_id=work["id"])
    deleted = create_task(client, auth, title="已删除", list_id=work["id"])
    assert client.post(f"/api/v1/tasks/{completed['id']}/complete", headers=headers).status_code == 200
    assert client.delete(f"/api/v1/tasks/{deleted['id']}", headers=headers).status_code == 204

    resp = client.delete(f"/api/v1/lists/{work['id']}", headers=headers)
    assert resp.status_code == 204
    assert all(item["id"] != work["id"] for item in client.get("/api/v1/lists", headers=headers).json())

    pending_after = client.get(f"/api/v1/tasks/{pending['id']}", headers=headers).json()
    assert pending_after["list"]["id"] == inbox["id"]
    completed_after = client.get(f"/api/v1/tasks/{completed['id']}", headers=headers).json()
    assert completed_after["list"]["id"] == inbox["id"]
    assert completed_after["status"] == "completed"

    deleted_row = db_session.scalar(select(Task).where(Task.id == deleted["id"]))
    assert deleted_row is not None
    assert deleted_row.deleted_at is not None
    assert deleted_row.list_id == inbox["id"]

    inbox_now = client.get("/api/v1/lists", headers=headers).json()[0]
    assert inbox_now["pending_count"] == 1


def test_list_limit_100(client, db_session):
    auth = register_user(client, "alice")
    headers = auth_headers(auth)
    user_id = auth["user"]["id"]
    now = utc_now()
    for i in range(96):
        db_session.add(
            TaskList(
                user_id=user_id,
                name=f"批量{i}",
                color="#4C7DF0",
                icon="📋",
                is_inbox=False,
                created_at=now,
                updated_at=now,
            )
        )
    db_session.commit()
    # 3 个默认 + 96 = 99
    created = client.post("/api/v1/lists", json={"name": "第100个"}, headers=headers)
    assert created.status_code == 201
    overflow = client.post("/api/v1/lists", json={"name": "第101个"}, headers=headers)
    assert overflow.status_code == 409
    assert overflow.json()["error"]["code"] == "CONFLICT"


def test_tags_crud_counts_and_delete_keeps_tasks(client):
    auth = register_user(client, "alice")
    headers = auth_headers(auth)

    created = client.post("/api/v1/tags", json={"name": " 重要 ", "color": "#e5484d"}, headers=headers)
    assert created.status_code == 201
    tag = created.json()
    assert tag["name"] == "重要"
    assert tag["color"] == "#E5484D"
    assert tag["pending_count"] == 0

    default_tag = client.post("/api/v1/tags", json={"name": "默认"}, headers=headers).json()
    assert default_tag["color"] == "#4C7DF0"

    dup = client.post("/api/v1/tags", json={"name": "重要"}, headers=headers)
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "DUPLICATE"
    assert client.post("/api/v1/tags", json={"name": "x" * 21}, headers=headers).status_code == 422
    assert client.post("/api/v1/tags", json={"name": "x", "color": "#12345"}, headers=headers).status_code == 422

    task1 = create_task(client, auth, title="任务1", tag_ids=[tag["id"]])
    task2 = create_task(client, auth, title="任务2", tag_ids=[tag["id"], tag["id"]])
    assert [t["id"] for t in task1["tags"]] == [tag["id"]]
    assert [t["id"] for t in task2["tags"]] == [tag["id"]]
    completed = create_task(client, auth, title="任务3", tag_ids=[tag["id"]])
    client.post(f"/api/v1/tasks/{completed['id']}/complete", headers=headers)
    deleted = create_task(client, auth, title="任务4", tag_ids=[tag["id"]])
    client.delete(f"/api/v1/tasks/{deleted['id']}", headers=headers)

    tags = client.get("/api/v1/tags", headers=headers).json()
    by_id = {x["id"]: x for x in tags}
    assert by_id[tag["id"]]["pending_count"] == 2  # 只统计未完成、未删除任务

    patched = client.patch(f"/api/v1/tags/{tag['id']}", json={"name": "紧急", "color": "#D9822B"}, headers=headers)
    assert patched.status_code == 200
    assert patched.json()["name"] == "紧急"
    assert patched.json()["color"] == "#D9822B"
    assert patched.json()["pending_count"] == 2

    conflict = client.patch(f"/api/v1/tags/{tag['id']}", json={"name": "默认"}, headers=headers)
    assert conflict.status_code == 409

    deleted_resp = client.delete(f"/api/v1/tags/{tag['id']}", headers=headers)
    assert deleted_resp.status_code == 204
    # 任务保留，只是解除标签关联
    for task_id in (task1["id"], task2["id"]):
        resp = client.get(f"/api/v1/tasks/{task_id}", headers=headers)
        assert resp.status_code == 200
        assert resp.json()["tags"] == []
    assert client.delete(f"/api/v1/tags/{tag['id']}", headers=headers).status_code == 404


def test_task_tag_limit_and_dedupe(client):
    auth = register_user(client, "alice")
    headers = auth_headers(auth)
    tag_ids = []
    for i in range(11):
        resp = client.post("/api/v1/tags", json={"name": f"标签{i}"}, headers=headers)
        assert resp.status_code == 201
        tag_ids.append(resp.json()["id"])

    eleven = client.post("/api/v1/tasks", json={"title": "x", "tag_ids": tag_ids}, headers=headers)
    assert eleven.status_code == 422

    ten_dedup = client.post(
        "/api/v1/tasks", json={"title": "x", "tag_ids": tag_ids[:10] + [tag_ids[0]]}, headers=headers
    )
    assert ten_dedup.status_code == 201
    assert len(ten_dedup.json()["tags"]) == 10
    assert [t["id"] for t in ten_dedup.json()["tags"]] == sorted(tag_ids[:10])

    task_id = ten_dedup.json()["id"]
    cleared = client.patch(f"/api/v1/tasks/{task_id}", json={"tag_ids": []}, headers=headers)
    assert cleared.status_code == 200
    assert cleared.json()["tags"] == []
    assert client.patch(f"/api/v1/tasks/{task_id}", json={"tag_ids": None}, headers=headers).status_code == 422


def test_tag_limit_200(client, db_session):
    auth = register_user(client, "alice")
    headers = auth_headers(auth)
    user_id = auth["user"]["id"]
    now = utc_now()
    for i in range(199):
        db_session.add(
            Tag(user_id=user_id, name=f"批量{i}", color="#4C7DF0", created_at=now, updated_at=now)
        )
    db_session.commit()
    created = client.post("/api/v1/tags", json={"name": "第200个"}, headers=headers)
    assert created.status_code == 201
    overflow = client.post("/api/v1/tags", json={"name": "第201个"}, headers=headers)
    assert overflow.status_code == 409
    assert overflow.json()["error"]["code"] == "CONFLICT"
