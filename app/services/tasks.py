"""任务业务逻辑：创建/编辑校验、范围查询、完成推进、软删除。"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, not_found, validation_error
from app.core.timeutil import (
    local_date_of,
    local_midnight_utc,
    parse_date_str,
    to_local,
    utc_now,
)
from app.models import STATUS_COMPLETED, STATUS_PENDING, Tag, Task, TaskCompletion, User
from app.models.entities import TaskList
from app.schemas import TaskCreateRequest, TaskUpdateRequest
from app.schemas.common import RecurrenceRuleInput
from app.services.recurrence import RecurrenceError, advance
from app.services.serializers import (
    serialize_completion,
    serialize_page,
    serialize_task,
)
from app.services.lists import get_inbox

VALID_SCOPES = {"all", "today", "tomorrow", "week", "month", "overdue", "unscheduled"}
MAX_PAGE_SIZE = 200
DEFAULT_PAGE_SIZE = 50


def _invalid_recurrence(reason: str) -> AppError:
    return AppError(
        422,
        "INVALID_RECURRENCE",
        "重复规则不合法",
        details=[{"field": "recurrence_rule", "reason": reason}],
    )


def _get_list(session: Session, user_id: int, list_id: int) -> TaskList:
    item = session.scalar(select(TaskList).where(TaskList.id == list_id, TaskList.user_id == user_id))
    if item is None:
        raise not_found("清单不存在")
    return item


def _resolve_tags(session: Session, user_id: int, tag_ids: list[int]) -> list[Tag]:
    if not tag_ids:
        return []
    tags = session.scalars(
        select(Tag).where(Tag.user_id == user_id, Tag.id.in_(tag_ids))
    ).all()
    by_id = {tag.id: tag for tag in tags}
    if any(tag_id not in by_id for tag_id in tag_ids):
        raise not_found("标签不存在")
    return [by_id[tag_id] for tag_id in tag_ids]


def _build_rule_from_input(rule_input: RecurrenceRuleInput, final_due: datetime | None) -> dict:
    if rule_input.mode in {"scheduled", "fixed_day"}:
        if final_due is None:
            raise _invalid_recurrence("按时间或固定日重复必须设置截止时间")
        anchor = local_date_of(final_due).isoformat()
    else:
        anchor = None
    return rule_input.to_stored(anchor)


def _normalize_rule_dict(rule: dict | None) -> dict | None:
    if not rule:
        return None
    return {
        "version": 1,
        "mode": rule["mode"],
        "interval": int(rule["interval"]),
        "unit": rule["unit"],
        "weekdays": list(rule.get("weekdays") or []),
        "anchor_date": rule.get("anchor_date"),
    }


def _validate_due_and_allday(due_at: datetime | None, is_all_day: bool) -> None:
    from app.core.timeutil import is_local_midnight

    if is_all_day:
        if due_at is None:
            raise validation_error(
                "全天任务必须设置截止日期", field="due_at", reason="全天任务必须设置截止日期"
            )
        if not is_local_midnight(due_at):
            raise validation_error(
                "全天任务的截止时间必须是当天 00:00（Asia/Shanghai）",
                field="due_at",
                reason="必须是 Asia/Shanghai 当天 00:00 对应的 UTC 时刻",
            )


def _check_rule_with_due(rule: dict | None, due_at: datetime | None) -> None:
    if rule is None:
        return
    if rule.get("mode") in {"scheduled", "fixed_day"} and due_at is None:
        raise _invalid_recurrence("按时间或固定日重复必须设置截止时间")
    if rule.get("mode") in {"scheduled", "fixed_day"} and not rule.get("anchor_date"):
        raise _invalid_recurrence("缺少 anchor_date")


def create_task(session: Session, user: User, payload: TaskCreateRequest) -> dict:
    now = utc_now()
    if payload.list_id is not None:
        target_list = _get_list(session, user.id, payload.list_id)
    else:
        target_list = get_inbox(session, user.id)
    tags = _resolve_tags(session, user.id, payload.tag_ids)

    due_at = payload.due_at
    is_all_day = payload.is_all_day
    _validate_due_and_allday(due_at, is_all_day)

    reminder = payload.reminder_minutes_before
    if reminder is not None:
        if due_at is None:
            raise validation_error(
                "设置截止时间后才能设置提醒",
                field="reminder_minutes_before",
                reason="未设置截止时间时不能设置提醒",
            )
        if is_all_day:
            raise validation_error(
                "全天任务不能设置提醒",
                field="reminder_minutes_before",
                reason="全天任务不能设置提醒",
            )

    rule = None
    if payload.recurrence_rule is not None:
        rule = _build_rule_from_input(payload.recurrence_rule, due_at)
    _check_rule_with_due(rule, due_at)

    task = Task(
        user_id=user.id,
        list_id=target_list.id,
        title=payload.title,
        notes=payload.notes,
        due_at=due_at,
        is_all_day=is_all_day,
        priority=payload.priority,
        reminder_minutes_before=reminder,
        status=STATUS_PENDING,
        completed_at=None,
        recurrence_rule=rule,
        created_at=now,
        updated_at=now,
        deleted_at=None,
    )
    task.list = target_list
    task.tags = tags
    session.add(task)
    session.commit()
    return serialize_task(task)


def update_task(session: Session, user: User, task_id: int, payload: TaskUpdateRequest) -> dict:
    task = session.scalar(
        select(Task)
        .where(Task.id == task_id, Task.user_id == user.id, Task.deleted_at.is_(None))
        .with_for_update()
    )
    if task is None:
        raise not_found("任务不存在")

    fields = payload.model_fields_set
    now = utc_now()
    old_due_at = task.due_at

    title = payload.title if "title" in fields else task.title
    notes = payload.notes if "notes" in fields else task.notes
    priority = payload.priority if "priority" in fields else task.priority

    target_list = task.list
    if "list_id" in fields:
        target_list = _get_list(session, user.id, payload.list_id)  # type: ignore[arg-type]

    due_at = payload.due_at if "due_at" in fields else task.due_at
    if "is_all_day" in fields:
        is_all_day = payload.is_all_day  # type: ignore[assignment]
    else:
        is_all_day = bool(task.is_all_day)
        if "due_at" in fields and due_at is None:
            # 清空截止时间时自动回到非全天，保证 due_at=null 时 is_all_day=false
            is_all_day = False

    _validate_due_and_allday(due_at, is_all_day)

    # 提醒：修改为全天或清除截止时间时自动清空；显式要求设置提醒则校验报错
    explicit_reminder = "reminder_minutes_before" in fields
    reminder = payload.reminder_minutes_before if explicit_reminder else task.reminder_minutes_before
    if due_at is None or is_all_day:
        if explicit_reminder and reminder is not None:
            if due_at is None:
                raise validation_error(
                    "设置截止时间后才能设置提醒",
                    field="reminder_minutes_before",
                    reason="未设置截止时间时不能设置提醒",
                )
            raise validation_error(
                "全天任务不能设置提醒",
                field="reminder_minutes_before",
                reason="全天任务不能设置提醒",
            )
        reminder = None

    # 重复规则与锚点
    if "recurrence_rule" in fields:
        if payload.recurrence_rule is None:
            new_rule: dict | None = None
        else:
            new_rule = _build_rule_from_input(payload.recurrence_rule, due_at)
    else:
        new_rule = _normalize_rule_dict(task.recurrence_rule)
        if new_rule is not None and new_rule["mode"] in {"scheduled", "fixed_day"}:
            if due_at is None:
                raise _invalid_recurrence("按时间或固定日重复必须设置截止时间")
            old_local = local_date_of(old_due_at) if old_due_at is not None else None
            new_local = local_date_of(due_at)
            if old_local != new_local:
                new_rule["anchor_date"] = new_local.isoformat()

    _check_rule_with_due(new_rule, due_at)

    if task.status == STATUS_COMPLETED and new_rule is not None:
        raise validation_error(
            "已完成任务不能设置重复规则", field="recurrence_rule", reason="请先取消完成再设置重复"
        )

    tags = task.tags
    if "tag_ids" in fields:
        tags = _resolve_tags(session, user.id, payload.tag_ids)  # type: ignore[arg-type]

    task.title = title
    task.notes = notes
    task.priority = priority
    task.list_id = target_list.id
    task.list = target_list
    task.due_at = due_at
    task.is_all_day = is_all_day
    task.reminder_minutes_before = reminder
    task.recurrence_rule = new_rule
    task.tags = tags
    task.updated_at = now
    session.commit()
    return serialize_task(task)


def delete_task(session: Session, user: User, task_id: int) -> None:
    task = session.scalar(
        select(Task)
        .where(Task.id == task_id, Task.user_id == user.id, Task.deleted_at.is_(None))
        .with_for_update()
    )
    if task is None:
        raise not_found("任务不存在")
    now = utc_now()
    task.deleted_at = now
    task.updated_at = now
    session.commit()


def get_task(session: Session, user: User, task_id: int) -> dict:
    task = session.scalar(
        select(Task).where(Task.id == task_id, Task.user_id == user.id, Task.deleted_at.is_(None))
    )
    if task is None:
        raise not_found("任务不存在")
    return serialize_task(task)


def _validate_idempotency_key(key: str | None) -> str | None:
    if key is None:
        return None
    if not (1 <= len(key) <= 64) or any(ch.isspace() for ch in key):
        raise validation_error(
            "Idempotency-Key 需为 1-64 个字符",
            field="Idempotency-Key",
            reason="Idempotency-Key 需为 1-64 个字符",
        )
    return key


def complete_task(
    session: Session, user: User, task_id: int, idempotency_key: str | None
) -> dict:
    key = _validate_idempotency_key(idempotency_key)
    task = session.scalar(
        select(Task)
        .where(Task.id == task_id, Task.user_id == user.id, Task.deleted_at.is_(None))
        .with_for_update()
    )
    if task is None:
        raise not_found("任务不存在")

    if key is not None:
        existing = session.scalar(
            select(TaskCompletion).where(
                TaskCompletion.task_id == task.id, TaskCompletion.idempotency_key == key
            )
        )
        if existing is not None:
            return {
                "task": serialize_task(task),
                "advanced": task.recurrence_rule is not None,
                "completion": serialize_completion(existing),
            }

    if task.status == STATUS_COMPLETED:
        return {"task": serialize_task(task), "advanced": False, "completion": None}

    now = utc_now()

    if task.recurrence_rule is None:
        task.status = STATUS_COMPLETED
        task.completed_at = now
        task.updated_at = now
        completion = TaskCompletion(
            user_id=user.id,
            task_id=task.id,
            title_snapshot=task.title,
            occurrence_due_at=task.due_at,
            completed_at=now,
            idempotency_key=key,
            created_at=now,
        )
        session.add(completion)
        try:
            session.commit()
        except IntegrityError:
            session.rollback()
            raise AppError(409, "CONFLICT", "操作冲突，请重试")
        return {
            "task": serialize_task(task),
            "advanced": False,
            "completion": serialize_completion(completion),
        }

    if key is None:
        raise validation_error(
            "完成重复任务需要 Idempotency-Key 请求头",
            field="Idempotency-Key",
            reason="请携带 Idempotency-Key 请求头",
        )

    old_due_at = task.due_at
    old_is_all_day = bool(task.is_all_day)
    rule = _normalize_rule_dict(task.recurrence_rule) or {}
    try:
        next_due_at, next_is_all_day = advance(rule, old_due_at, old_is_all_day, now)
    except RecurrenceError as exc:
        raise _invalid_recurrence(str(exc))

    completion = TaskCompletion(
        user_id=user.id,
        task_id=task.id,
        title_snapshot=task.title,
        occurrence_due_at=old_due_at,
        completed_at=now,
        idempotency_key=key,
        created_at=now,
    )
    session.add(completion)
    task.due_at = next_due_at
    task.is_all_day = next_is_all_day
    if next_is_all_day:
        task.reminder_minutes_before = None
    task.status = STATUS_PENDING
    task.completed_at = None
    task.updated_at = now
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        existing = session.scalar(
            select(TaskCompletion).where(
                TaskCompletion.task_id == task_id, TaskCompletion.idempotency_key == key
            )
        )
        if existing is not None:
            task = session.scalar(
                select(Task).where(Task.id == task_id, Task.user_id == user.id)
            )
            return {
                "task": serialize_task(task),  # type: ignore[arg-type]
                "advanced": True,
                "completion": serialize_completion(existing),
            }
        raise AppError(409, "CONFLICT", "操作冲突，请重试")
    return {
        "task": serialize_task(task),
        "advanced": True,
        "completion": serialize_completion(completion),
    }


def uncomplete_task(session: Session, user: User, task_id: int) -> dict:
    task = session.scalar(
        select(Task)
        .where(Task.id == task_id, Task.user_id == user.id, Task.deleted_at.is_(None))
        .with_for_update()
    )
    if task is None:
        raise not_found("任务不存在")
    if task.recurrence_rule is not None:
        raise AppError(
            409,
            "RECURRING_UNCOMPLETE_UNSUPPORTED",
            "重复任务不支持取消完成，可直接修改截止时间",
        )
    if task.status == STATUS_PENDING:
        return serialize_task(task)

    latest = session.scalar(
        select(TaskCompletion)
        .where(TaskCompletion.task_id == task.id)
        .order_by(TaskCompletion.id.desc())
        .limit(1)
    )
    if latest is not None:
        session.delete(latest)
    task.status = STATUS_PENDING
    task.completed_at = None
    task.updated_at = utc_now()
    session.commit()
    return serialize_task(task)


# ---------- 范围查询与统计 ----------


def scope_condition(scope: str, today: date):
    if scope == "all":
        return None
    if scope == "unscheduled":
        return Task.due_at.is_(None)
    if scope == "today":
        return Task.due_at.is_not(None) & (Task.due_at < local_midnight_utc(today + timedelta(days=1)))
    if scope == "tomorrow":
        start = local_midnight_utc(today + timedelta(days=1))
        end = local_midnight_utc(today + timedelta(days=2))
        return (Task.due_at >= start) & (Task.due_at < end)
    if scope == "overdue":
        return Task.due_at.is_not(None) & (Task.due_at < local_midnight_utc(today))
    if scope == "week":
        monday = today - timedelta(days=today.weekday())
        start = local_midnight_utc(monday)
        end = local_midnight_utc(monday + timedelta(days=7))
        return (Task.due_at >= start) & (Task.due_at < end)
    if scope == "month":
        first = date(today.year, today.month, 1)
        if first.month == 12:
            next_first = date(first.year + 1, 1, 1)
        else:
            next_first = date(first.year, first.month + 1, 1)
        start = local_midnight_utc(first)
        end = local_midnight_utc(next_first)
        return (Task.due_at >= start) & (Task.due_at < end)
    raise validation_error("scope 参数不合法", field="scope", reason="scope 参数不合法")


def _escape_like(value: str) -> str:
    return value.replace("!", "!!").replace("%", "!%").replace("_", "!_")


def _parse_q(q: str | None) -> str | None:
    if q is None:
        return None
    cleaned = q.strip()
    if not cleaned or len(cleaned) > 100:
        raise validation_error("搜索关键词需为 1-100 个字符", field="q", reason="搜索关键词需为 1-100 个字符")
    return cleaned


def _get_user_tag(session: Session, user_id: int, tag_id: int) -> Tag:
    tag = session.scalar(select(Tag).where(Tag.id == tag_id, Tag.user_id == user_id))
    if tag is None:
        raise not_found("标签不存在")
    return tag


def list_tasks(
    session: Session,
    user: User,
    *,
    status: str | None = None,
    scope: str | None = None,
    list_id: int | None = None,
    tag_id: int | None = None,
    q: str | None = None,
    from_str: str | None = None,
    to_str: str | None = None,
    page: int = 1,
    page_size: int = DEFAULT_PAGE_SIZE,
    now: datetime | None = None,
) -> dict:
    status_value = status or "pending"
    if status_value not in {"pending", "completed"}:
        raise validation_error("status 只能是 pending 或 completed", field="status", reason="不支持的 status")

    if page < 1:
        raise validation_error("page 必须大于等于 1", field="page", reason="page 必须大于等于 1")
    if not (1 <= page_size <= MAX_PAGE_SIZE):
        raise validation_error(
            f"page_size 需在 1-{MAX_PAGE_SIZE} 之间", field="page_size", reason="超出范围"
        )

    if status_value == "completed":
        if scope is not None or from_str is not None or to_str is not None:
            raise validation_error(
                "已完成查询不支持 scope、from、to 参数", field="scope", reason="与 status=completed 互斥"
            )
        effective_scope = None
    else:
        if scope is not None and scope not in VALID_SCOPES:
            raise validation_error("scope 参数不合法", field="scope", reason="不支持的 scope")
        if (from_str is not None or to_str is not None) and scope is not None:
            raise validation_error(
                "scope 与 from/to 不能同时使用", field="scope", reason="参数互斥"
            )
        effective_scope = scope if (from_str is None and to_str is None) else None
        if effective_scope is None and from_str is None and to_str is None:
            effective_scope = "all"

    from_date: date | None = parse_date_str(from_str, "from") if from_str is not None else None
    to_date: date | None = parse_date_str(to_str, "to") if to_str is not None else None
    if from_date is not None and to_date is not None and from_date > to_date:
        raise validation_error("from 不能晚于 to", field="from", reason="from 不能晚于 to")

    query_text = _parse_q(q)

    conditions = [
        Task.user_id == user.id,
        Task.deleted_at.is_(None),
        Task.status == (STATUS_COMPLETED if status_value == "completed" else STATUS_PENDING),
    ]

    if list_id is not None:
        _get_list(session, user.id, list_id)
        conditions.append(Task.list_id == list_id)
    if tag_id is not None:
        _get_user_tag(session, user.id, tag_id)
        conditions.append(Task.tags.any(Tag.id == tag_id))
    if query_text is not None:
        pattern = f"%{_escape_like(query_text)}%"
        conditions.append(
            or_(
                Task.title.like(pattern, escape="!"),
                Task.notes.like(pattern, escape="!"),
            )
        )

    if status_value == "pending":
        reference_now = now or utc_now()
        today = to_local(reference_now).date()
        if effective_scope is not None:
            cond = scope_condition(effective_scope, today)
            if cond is not None:
                conditions.append(cond)
        else:
            if from_date is not None:
                conditions.append(Task.due_at >= local_midnight_utc(from_date))
            if to_date is not None:
                conditions.append(Task.due_at < local_midnight_utc(to_date + timedelta(days=1)))

    total = session.scalar(select(func.count(Task.id)).where(*conditions)) or 0

    if status_value == "completed":
        order_by = (Task.completed_at.desc(), Task.id.desc())
    else:
        order_by = (
            Task.due_at.is_(None).asc(),
            Task.due_at.asc(),
            Task.priority.desc(),
            Task.created_at.asc(),
            Task.id.asc(),
        )

    offset = (page - 1) * page_size
    tasks = (
        session.scalars(
            select(Task).where(*conditions).order_by(*order_by).offset(offset).limit(page_size)
        ).all()
        if offset < total
        else []
    )
    return serialize_page([serialize_task(item) for item in tasks], int(total), page, page_size)
