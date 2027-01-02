"""范围、排序、分页、搜索、from/to 与 overview 集成测试。"""
from __future__ import annotations

from datetime import date, time, timedelta

from app.core.timeutil import (
    format_api_dt,
    local_datetime_to_utc,
    local_midnight_utc,
    to_local,
    utc_now,
)
from app.tests.conftest import auth_headers, create_task, register_user


def today_local() -> date:
    return to_local(utc_now()).date()


def due_iso(day: date, hour: int = 10, minute: int = 0, all_day: bool = False) -> str:
    if all_day:
        return format_api_dt(local_midnight_utc(day))
    return format_api_dt(local_datetime_to_utc(day, time(hour, minute)))


def next_month_first(day: date) -> date:
    if day.month == 12:
        return date(day.year + 1, 1, 1)
    return date(day.year, day.month + 1, 1)


def test_scopes_overview_and_ordering(client):
    auth = register_user(client, "alice")
    headers = auth_headers(auth)
    today = today_local()
    monday = today - timedelta(days=today.weekday())
    sunday = monday + timedelta(days=6)
    month_first = date(today.year, today.month, 1)

    tracked: dict[int, date | None] = {}
    priorities = {}

    def add(title, day, hour=10, minute=0, all_day=False, priority=0):
        payload = {"title": title, "priority": priority}
        if day is not None:
            payload["due_at"] = due_iso(day, hour, minute, all_day)
            payload["is_all_day"] = all_day
        task = create_task(client, auth, **payload)
        tracked[task["id"]] = day
        priorities[task["id"]] = priority
        return task

    add("上周过期", monday - timedelta(days=7), 10)
    add("本周周一", monday, 10)
    add("今天凌晨定时", today, 0, 0)  # 今天已过时刻仍属于今天，不算过期
    add("今天全天", today, all_day=True)
    add("今天两个高优先级", today, 23, 0, priority=3)
    add("今天两个低优先级", today, 23, 0, priority=1)
    add("明天", today + timedelta(days=1), 10)
    add("本周日", sunday, 23, 59)
    add("下周一", sunday + timedelta(days=1), 0, 0)
    add("本月一日", month_first, 12)
    add("下月一日", next_month_first(today), 12)
    add("未安排一", None)
    add("未安排二", None)

    deleted = add("已删除", today, 18)
    client.delete(f"/api/v1/tasks/{deleted['id']}", headers=headers)
    tracked.pop(deleted["id"])
    completed = add("已完成", today, 19)
    client.post(
        f"/api/v1/tasks/{completed['id']}/complete", headers={**headers, "Idempotency-Key": "scope-done"}
    )
    tracked.pop(completed["id"])

    def expected(scope: str) -> set[int]:
        result: set[int] = set()
        for task_id, day in tracked.items():
            if scope == "all":
                ok = True
            elif scope == "unscheduled":
                ok = day is None
            elif scope == "today":
                ok = day is not None and day <= today
            elif scope == "tomorrow":
                ok = day == today + timedelta(days=1)
            elif scope == "overdue":
                ok = day is not None and day < today
            elif scope == "week":
                ok = day is not None and monday <= day <= sunday
            elif scope == "month":
                ok = day is not None and day.year == today.year and day.month == today.month
            else:
                raise AssertionError(scope)
            if ok:
                result.add(task_id)
        return result

    overview = client.get("/api/v1/overview", headers=headers).json()
    assert overview["completed"] == 1
    for scope in ("all", "today", "tomorrow", "week", "month", "overdue", "unscheduled"):
        exp = expected(scope)
        resp = client.get(f"/api/v1/tasks?scope={scope}&page_size=200", headers=headers)
        assert resp.status_code == 200, (scope, resp.text)
        body = resp.json()
        assert body["total"] == len(exp), scope
        assert {item["id"] for item in body["items"]} == exp, scope
        assert overview["pending"][scope] == len(exp), scope
        # 默认 scope=all
        if scope == "all":
            default = client.get("/api/v1/tasks?page_size=200", headers=headers).json()
            assert default["total"] == len(exp)
            assert {x["id"] for x in default["items"]} == exp
            # 排序：due_at 升序、未安排最后；同时间 priority 降序；created_at 升序
            items = body["items"]
            keys = [
                (1 if item["due_at"] is None else 0, item["due_at"] or "", -item["priority"])
                for item in items
            ]
            assert keys == sorted(keys)
            # 同一时间两个优先级检查
            today_23 = [
                item
                for item in items
                if item["title"] in {"今天两个高优先级", "今天两个低优先级"}
            ]
            assert [x["title"] for x in today_23] == ["今天两个高优先级", "今天两个低优先级"]

    # overview 与列表 total 一致性再检查
    assert sum(1 for item in tracked) == overview["pending"]["all"] == len(tracked)


def test_pagination_and_invalid_query_params(client):
    auth = register_user(client, "alice")
    headers = auth_headers(auth)
    today = today_local()
    ids = [create_task(client, auth, title=f"分页{i}", due_at=due_iso(today, 10, i))["id"] for i in range(7)]

    seen: list[int] = []
    for page in (1, 2, 3):
        resp = client.get(f"/api/v1/tasks?page={page}&page_size=3&scope=all", headers=headers)
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["total"] == 7
        assert body["page"] == page
        assert body["page_size"] == 3
        expected_len = 3 if page < 3 else 1
        assert len(body["items"]) == expected_len
        seen.extend(item["id"] for item in body["items"])
    assert seen == ids  # 不重不漏且保持排序
    empty = client.get("/api/v1/tasks?page=4&page_size=3", headers=headers).json()
    assert empty["total"] == 7 and empty["items"] == []

    invalid_queries = [
        "page=0",
        "page_size=0",
        "page_size=201",
        "status=unknown",
        "scope=unknown",
        "status=completed&scope=all",
        "status=completed&scope=today",
        f"status=completed&from={today.isoformat()}",
        f"status=completed&to={today.isoformat()}",
        f"scope=all&from={today.isoformat()}",
        f"scope=today&to={today.isoformat()}",
        f"from={today.isoformat()}&to={(today - timedelta(days=1)).isoformat()}",
        f"from=2027-1-1",
    ]
    for query in invalid_queries:
        resp = client.get(f"/api/v1/tasks?{query}", headers=headers)
        assert resp.status_code == 422, (query, resp.text)
        assert resp.json()["error"]["code"] == "VALIDATION_ERROR"


def test_search_escapes_wildcards_and_is_case_insensitive(client):
    auth = register_user(client, "alice")
    headers = auth_headers(auth)
    today = today_local()
    t1 = create_task(client, auth, title="Report 2027", notes="季度总结", due_at=due_iso(today))
    t2 = create_task(client, auth, title="100% 完成", notes="含百分号")
    t3 = create_task(client, auth, title="a_b 测试", notes="下划线")
    t4 = create_task(client, auth, title="abc", notes="大写备注 ABC")
    t5 = create_task(client, auth, title="其他", notes="contains abc keyword")

    def search(q: str, status: str | None = None) -> list[int]:
        params = {"q": q, "page_size": 200}
        if status:
            params["status"] = status
        resp = client.get("/api/v1/tasks", params=params, headers=headers)
        assert resp.status_code == 200, (q, resp.text)
        return [item["id"] for item in resp.json()["items"]]

    assert search("report") == [t1["id"]]
    assert search("REPORT") == [t1["id"]]
    assert set(search("季度")) == {t1["id"]}
    assert search("%") == [t2["id"]]
    assert search("100%") == [t2["id"]]
    assert search("_") == [t3["id"]]
    assert search("a_b") == [t3["id"]]
    assert set(search("abc")) == {t4["id"], t5["id"]}
    assert search("  report  ") == [t1["id"]]

    # 搜索 + 已完成页签
    client.post(f"/api/v1/tasks/{t2['id']}/complete", headers={**headers, "Idempotency-Key": "search-done"})
    assert search("%") == []
    assert search("%", status="completed") == [t2["id"]]

    for bad_q in ("", "   ", "a" * 101):
        resp = client.get("/api/v1/tasks", params={"q": bad_q}, headers=headers)
        assert resp.status_code == 422, (bad_q, resp.text)


def test_from_to_filters_include_whole_local_days(client):
    auth = register_user(client, "alice")
    headers = auth_headers(auth)
    day_a = today_local()
    day_b = day_a + timedelta(days=1)
    day_c = day_a + timedelta(days=2)

    a_start = create_task(client, auth, title="A 00:00", due_at=due_iso(day_a, 0, 0))
    a_allday = create_task(client, auth, title="A 全天", due_at=due_iso(day_a, all_day=True), is_all_day=True)
    b_late = create_task(client, auth, title="B 23:59", due_at=due_iso(day_b, 23, 59))
    c_start = create_task(client, auth, title="C 00:00", due_at=due_iso(day_c, 0, 0))
    unscheduled = create_task(client, auth, title="未安排")

    url = f"/api/v1/tasks?from={day_a.isoformat()}&to={day_b.isoformat()}&page_size=200"
    body = client.get(url, headers=headers).json()
    assert body["total"] == 3
    assert {x["id"] for x in body["items"]} == {a_start["id"], a_allday["id"], b_late["id"]}
    assert c_start["id"] not in {x["id"] for x in body["items"]}
    assert unscheduled["id"] not in {x["id"] for x in body["items"]}

    only_from = client.get(f"/api/v1/tasks?from={day_a.isoformat()}&page_size=200", headers=headers).json()
    assert {x["id"] for x in only_from["items"]} == {
        a_start["id"],
        a_allday["id"],
        b_late["id"],
        c_start["id"],
    }
    only_to = client.get(f"/api/v1/tasks?to={day_b.isoformat()}&page_size=200", headers=headers).json()
    assert {x["id"] for x in only_to["items"]} == {a_start["id"], a_allday["id"], b_late["id"]}

    # 单日精确边界
    one_day = client.get(
        f"/api/v1/tasks?from={day_a.isoformat()}&to={day_a.isoformat()}&page_size=200", headers=headers
    ).json()
    assert {x["id"] for x in one_day["items"]} == {a_start["id"], a_allday["id"]}


def test_list_tag_filters_and_completed_view(client):
    auth = register_user(client, "alice")
    headers = auth_headers(auth)
    lists = client.get("/api/v1/lists", headers=headers).json()
    work = lists[2]
    tag = client.post("/api/v1/tags", json={"name": "重要"}, headers=headers).json()
    today = today_local()

    work_task = create_task(client, auth, title="工作 写周报", list_id=work["id"], tag_ids=[tag["id"]], due_at=due_iso(today))
    inbox_tag = create_task(client, auth, title="收集箱带标签", tag_ids=[tag["id"]], due_at=due_iso(today, 11))
    other = create_task(client, auth, title="其他", due_at=due_iso(today, 12))
    done_work = create_task(client, auth, title="已完成工作", list_id=work["id"])
    client.post(f"/api/v1/tasks/{done_work['id']}/complete", headers={**headers, "Idempotency-Key": "list-done-1"})
    done_other = create_task(client, auth, title="已完成其他")
    client.post(f"/api/v1/tasks/{done_other['id']}/complete", headers={**headers, "Idempotency-Key": "list-done-2"})

    by_list = client.get(f"/api/v1/tasks?list_id={work['id']}&page_size=200", headers=headers).json()
    assert {x["id"] for x in by_list["items"]} == {work_task["id"]}
    assert by_list["total"] == 1

    by_tag = client.get(f"/api/v1/tasks?tag_id={tag['id']}&page_size=200", headers=headers).json()
    assert {x["id"] for x in by_tag["items"]} == {work_task["id"], inbox_tag["id"]}

    combined = client.get(
        "/api/v1/tasks",
        params={"list_id": work["id"], "tag_id": tag["id"], "q": "周报"},
        headers=headers,
    ).json()
    assert {x["id"] for x in combined["items"]} == {work_task["id"]}

    completed_list = client.get(
        f"/api/v1/tasks?status=completed&list_id={work['id']}", headers=headers
    ).json()
    assert {x["id"] for x in completed_list["items"]} == {done_work["id"]}
    completed_all = client.get("/api/v1/tasks?status=completed", headers=headers).json()
    assert completed_all["total"] == 2
    assert {x["id"] for x in completed_all["items"]} == {done_work["id"], done_other["id"]}
    for item in completed_all["items"]:
        assert item["status"] == "completed" and item["completed_at"] is not None
    # 已完成查询支持标签与关键词
    assert (
        client.get(
            "/api/v1/tasks",
            params={"status": "completed", "list_id": work["id"], "q": "工作"},
            headers=headers,
        ).json()["total"]
        == 1
    )
    assert client.get("/api/v1/tasks?status=completed&tag_id=999999", headers=headers).status_code == 404

    overview = client.get("/api/v1/overview", headers=headers).json()
    assert overview["completed"] == 2
    assert overview["pending"]["all"] == 3

    # 清单与标签 pending_count 不包含已完成
    lists_after = {x["id"]: x for x in client.get("/api/v1/lists", headers=headers).json()}
    assert lists_after[work["id"]]["pending_count"] == 1
    tags_after = {x["id"]: x for x in client.get("/api/v1/tags", headers=headers).json()}
    assert tags_after[tag["id"]]["pending_count"] == 2
    assert other["id"] in {x["id"] for x in client.get("/api/v1/tasks", headers=headers).json()["items"]}
