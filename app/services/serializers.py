"""API 输出序列化。"""
from __future__ import annotations

from typing import Any

from app.core.timeutil import format_api_dt
from app.models import Task, TaskCompletion, TaskList, Tag, User
from app.models.entities import STATUS_COMPLETED


def serialize_user(user: User) -> dict[str, Any]:
    return {
        "id": user.id,
        "username": user.username,
        "display_name": user.display_name,
        "timezone": "Asia/Shanghai",
        "created_at": format_api_dt(user.created_at),
    }


def serialize_list_brief(task_list: TaskList) -> dict[str, Any]:
    return {
        "id": task_list.id,
        "name": task_list.name,
        "color": task_list.color,
        "icon": task_list.icon,
        "is_inbox": bool(task_list.is_inbox),
    }


def serialize_list(task_list: TaskList, pending_count: int) -> dict[str, Any]:
    data = serialize_list_brief(task_list)
    data["pending_count"] = int(pending_count)
    return data


def serialize_tag(tag: Tag, pending_count: int | None = None) -> dict[str, Any]:
    data: dict[str, Any] = {"id": tag.id, "name": tag.name, "color": tag.color}
    if pending_count is not None:
        data["pending_count"] = int(pending_count)
    return data


def serialize_rule(rule: dict[str, Any] | None) -> dict[str, Any] | None:
    if not rule:
        return None
    return {
        "version": 1,
        "mode": rule.get("mode"),
        "interval": int(rule.get("interval")),
        "unit": rule.get("unit"),
        "weekdays": list(rule.get("weekdays") or []),
        "anchor_date": rule.get("anchor_date"),
    }


def serialize_task(task: Task) -> dict[str, Any]:
    list_brief = serialize_list_brief(task.list)
    return {
        "id": task.id,
        "title": task.title,
        "notes": task.notes,
        "list": list_brief,
        "tags": [serialize_tag(t) for t in sorted(task.tags, key=lambda item: item.id)],
        "due_at": format_api_dt(task.due_at),
        "is_all_day": bool(task.is_all_day),
        "priority": int(task.priority),
        "reminder_minutes_before": task.reminder_minutes_before,
        "status": "completed" if task.status == STATUS_COMPLETED else "pending",
        "completed_at": format_api_dt(task.completed_at),
        "recurrence_rule": serialize_rule(task.recurrence_rule),
        "created_at": format_api_dt(task.created_at),
        "updated_at": format_api_dt(task.updated_at),
    }


def serialize_completion(completion: TaskCompletion) -> dict[str, Any]:
    return {
        "id": completion.id,
        "title_snapshot": completion.title_snapshot,
        "occurrence_due_at": format_api_dt(completion.occurrence_due_at),
        "completed_at": format_api_dt(completion.completed_at),
    }


def serialize_page(items: list[dict[str, Any]], total: int, page: int, page_size: int) -> dict[str, Any]:
    return {"items": items, "total": int(total), "page": page, "page_size": page_size}
