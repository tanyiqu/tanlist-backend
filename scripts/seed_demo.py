"""开发环境演示数据脚本：注册 demo 账号并写入一组示例清单、标签与任务。

用法（在 tanlist-backend 目录下执行，需先运行 python app.py migrate）：
    python scripts/seed_demo.py

说明：
- 数据全部通过 /api/v1 接口写入，遵循与正式客户端完全一致的业务校验。
- 示例任务的日期按运行当天的 Asia/Shanghai 自然日相对计算。
- 若 demo 账号已存在会直接退出，不覆盖、不重复写入。
"""
from __future__ import annotations

import sys
import uuid
from datetime import date, datetime, time, timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import select  # noqa: E402

from app.core.timeutil import (  # noqa: E402
    SHANGHAI,
    format_api_dt,
    local_midnight_utc,
    local_naive_to_utc,
)
from app.db.session import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import User  # noqa: E402

DEMO_USERNAME = "demo"
DEMO_PASSWORD = "demo123456"
DEMO_DISPLAY_NAME = "演示用户"
API = "/api/v1"

_now_local = datetime.now(SHANGHAI).replace(tzinfo=None)
TODAY: date = _now_local.date()


def at(day_offset: int, hour: int, minute: int = 0) -> str:
    """Asia/Shanghai 本地时间（今天 + 偏移天数）转接口所需的 UTC 字符串。"""
    local_dt = datetime.combine(TODAY + timedelta(days=day_offset), time(hour, minute))
    return format_api_dt(local_naive_to_utc(local_dt))  # type: ignore[arg-type]


def later_today(minutes: int = 90) -> str:
    """今天稍后的某个时刻（若已跨天则落在今天 23:50）。"""
    candidate = _now_local + timedelta(minutes=minutes)
    if candidate.date() != TODAY:
        candidate = datetime.combine(TODAY, time(23, 50))
    return format_api_dt(local_naive_to_utc(candidate.replace(second=0, microsecond=0)))  # type: ignore[arg-type]


def all_day(day_offset: int) -> str:
    """全天任务的截止时间：Asia/Shanghai 当天 00:00 对应的 UTC 时刻。"""
    return format_api_dt(local_midnight_utc(TODAY + timedelta(days=day_offset)))  # type: ignore[arg-type]


def last_day_of_month(day: date) -> date:
    if day.month == 12:
        return date(day.year, 12, 31)
    return date(day.year, day.month + 1, 1) - timedelta(days=1)


def day_offset_to(target: date) -> int:
    return (target - TODAY).days


def main() -> int:
    session = SessionLocal()
    try:
        exists = session.scalar(select(User).where(User.username == DEMO_USERNAME))
    finally:
        session.close()
    if exists is not None:
        print(f"账号 {DEMO_USERNAME} 已存在，跳过写入演示数据。")
        return 1

    client = TestClient(app)

    def expect(response, *codes: int):
        if not codes:
            codes = (200,)
        if response.status_code not in codes:
            print(f"请求失败：{response.request.method} {response.request.url} -> "
                  f"{response.status_code} {response.text}")
            raise SystemExit(1)
        return response.json() if response.content else None

    # 1. 注册账号（自动创建收集箱、个人、工作三个清单）
    auth = expect(
        client.post(
            f"{API}/auth/register",
            json={
                "username": DEMO_USERNAME,
                "password": DEMO_PASSWORD,
                "display_name": DEMO_DISPLAY_NAME,
            },
        ),
        201,
    )
    headers = {"Authorization": f"Bearer {auth['access_token']}"}

    # 2. 额外清单
    lists = {
        item["name"]: item["id"] for item in expect(client.get(f"{API}/lists", headers=headers))
    }
    for payload in (
        {"name": "学习", "color": "#F59E0B", "icon": "📚"},
        {"name": "健康", "color": "#10B981", "icon": "🏃"},
    ):
        created = expect(client.post(f"{API}/lists", headers=headers, json=payload), 201)
        lists[created["name"]] = created["id"]

    inbox_id = lists["收集箱"]
    personal_id = lists["个人"]
    work_id = lists["工作"]
    study_id = lists["学习"]
    health_id = lists["健康"]

    # 3. 标签
    tags = {}
    for payload in (
        {"name": "重要", "color": "#EF4444"},
        {"name": "工作", "color": "#4C9AFF"},
        {"name": "学习", "color": "#7C6CF2"},
        {"name": "生活", "color": "#10B981"},
        {"name": "阅读", "color": "#F59E0B"},
    ):
        created = expect(client.post(f"{API}/tags", headers=headers, json=payload), 201)
        tags[created["name"]] = created["id"]

    def tag_ids(*names: str) -> list[int]:
        return [tags[name] for name in names]

    def create_task(payload: dict) -> dict:
        return expect(client.post(f"{API}/tasks", headers=headers, json=payload), 201)

    # 4. 待处理任务：过期（今天以前）
    create_task(
        {
            "title": "整理上周工作周报",
            "notes": "汇总上周进展、风险与下周计划。\n重点补充项目延期原因。",
            "list_id": work_id,
            "due_at": at(-3, 18, 0),
            "priority": 2,
            "reminder_minutes_before": 30,
            "tag_ids": tag_ids("工作", "重要"),
        }
    )
    create_task(
        {
            "title": "归还图书馆借书",
            "list_id": personal_id,
            "due_at": all_day(-4),
            "is_all_day": True,
            "priority": 1,
            "tag_ids": tag_ids("生活"),
        }
    )

    # 5. 今天
    create_task(
        {
            "title": "写年终总结初稿",
            "notes": "大纲：\n1. 年度目标完成情况\n2. 亮点与不足\n3. 明年计划",
            "list_id": work_id,
            "due_at": later_today(90),
            "priority": 3,
            "reminder_minutes_before": 15,
            "tag_ids": tag_ids("工作", "重要"),
        }
    )
    create_task(
        {
            "title": "健身 30 分钟",
            "list_id": health_id,
            "due_at": all_day(0),
            "is_all_day": True,
            "priority": 1,
            "recurrence_rule": {"mode": "scheduled", "interval": 1, "unit": "day"},
            "tag_ids": tag_ids("生活"),
        }
    )
    create_task(
        {
            "title": "给阳台的绿植浇水",
            "list_id": personal_id,
            "due_at": at(0, 18, 0),
            "priority": 1,
            "recurrence_rule": {"mode": "after_completion", "interval": 3, "unit": "day"},
            "tag_ids": tag_ids("生活"),
        }
    )

    # 6. 明天
    create_task(
        {
            "title": "家庭聚餐",
            "list_id": personal_id,
            "due_at": at(1, 12, 0),
            "priority": 1,
            "reminder_minutes_before": 60,
            "tag_ids": tag_ids("生活"),
        }
    )
    create_task(
        {
            "title": "预习 Python 异步编程",
            "notes": "阅读官方文档 asyncio 章节，整理协程与事件循环笔记。",
            "list_id": study_id,
            "due_at": all_day(1),
            "is_all_day": True,
            "tag_ids": tag_ids("学习", "阅读"),
        }
    )

    # 7. 本周内 / 未来
    next_monday = TODAY + timedelta(days=(7 - TODAY.weekday()) % 7 or 7)
    create_task(
        {
            "title": "每周三次晨跑",
            "list_id": health_id,
            "due_at": at(day_offset_to(next_monday), 7, 30),
            "priority": 1,
            "reminder_minutes_before": 10,
            "recurrence_rule": {
                "mode": "fixed_day",
                "interval": 1,
                "unit": "week",
                "weekdays": [1, 3, 5],
            },
            "tag_ids": tag_ids("生活"),
        }
    )
    create_task(
        {
            "title": "项目迭代评审会",
            "notes": "提前准备演示环境与评审材料。",
            "list_id": work_id,
            "due_at": at(3, 14, 0),
            "priority": 3,
            "reminder_minutes_before": 60,
            "tag_ids": tag_ids("工作"),
        }
    )
    month_end = last_day_of_month(TODAY)
    create_task(
        {
            "title": "完成本月记账",
            "list_id": personal_id,
            "due_at": all_day(day_offset_to(month_end)),
            "is_all_day": True,
            "tag_ids": tag_ids("生活"),
        }
    )

    # 8. 未安排
    create_task(
        {
            "title": "读《深入理解计算机系统》第 3 章",
            "notes": "重点：程序的机器级表示。",
            "list_id": study_id,
            "tag_ids": tag_ids("学习", "阅读"),
        }
    )
    create_task({"title": "整理手机相册", "list_id": inbox_id})

    # 9. 已完成任务
    buy = create_task(
        {
            "title": "买牛奶和面包",
            "list_id": personal_id,
            "due_at": at(0, 10, 0),
            "tag_ids": tag_ids("生活"),
        }
    )
    expect(client.post(f"{API}/tasks/{buy['id']}/complete", headers=headers), 200)

    report = create_task(
        {
            "title": "提交上周周报",
            "list_id": work_id,
            "due_at": at(-1, 18, 0),
            "tag_ids": tag_ids("工作"),
        }
    )
    expect(client.post(f"{API}/tasks/{report['id']}/complete", headers=headers), 200)

    # 10. 完成一次重复任务：写入完成记录并自动推进到下一次
    daily = create_task(
        {
            "title": "每日复盘 10 分钟",
            "notes": "回顾今天完成的事，列出明天最重要的三件事。",
            "list_id": personal_id,
            "due_at": at(0, 8, 0),
            "priority": 1,
            "recurrence_rule": {"mode": "scheduled", "interval": 1, "unit": "day"},
            "tag_ids": tag_ids("生活"),
        }
    )
    expect(
        client.post(
            f"{API}/tasks/{daily['id']}/complete",
            headers={**headers, "Idempotency-Key": uuid.uuid4().hex},
        ),
        200,
    )

    # 汇总输出
    pending = expect(client.get(f"{API}/tasks", headers=headers, params={"page_size": 200}))["total"]
    completed = expect(
        client.get(f"{API}/tasks", headers=headers, params={"status": "completed"})
    )["total"]
    overview = expect(client.get(f"{API}/overview", headers=headers))

    print("演示数据写入完成：")
    print(f"  账号：{DEMO_USERNAME} / {DEMO_PASSWORD}（显示名称：{DEMO_DISPLAY_NAME}）")
    print(f"  清单 {len(lists)} 个：{'、'.join(lists.keys())}")
    print(f"  标签 {len(tags)} 个：{'、'.join(tags.keys())}")
    print(f"  待处理任务 {pending} 条，已完成任务 {completed} 条")
    print(f"  统计概览：{overview}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
