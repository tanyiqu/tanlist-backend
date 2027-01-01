"""清单业务逻辑。"""
from __future__ import annotations

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, not_found
from app.core.timeutil import utc_now
from app.models import STATUS_PENDING, Task, TaskList, User
from app.schemas import ListCreateRequest, ListUpdateRequest
from app.services.serializers import serialize_list
from app.services.auth import INBOX_COLOR, INBOX_ICON, INBOX_NAME


def get_inbox(session: Session, user_id: int) -> TaskList:
    inbox = session.scalar(
        select(TaskList).where(TaskList.user_id == user_id, TaskList.is_inbox.is_(True))
    )
    if inbox is None:  # pragma: no cover - 正常情况下注册流程保证存在
        raise AppError(500, "INTERNAL_ERROR", "账号数据异常，缺少收集箱")
    return inbox


def _pending_counts(session: Session, user_id: int) -> dict[int, int]:
    rows = session.execute(
        select(Task.list_id, func.count(Task.id))
        .where(
            Task.user_id == user_id,
            Task.deleted_at.is_(None),
            Task.status == STATUS_PENDING,
        )
        .group_by(Task.list_id)
    ).all()
    return {int(list_id): int(count) for list_id, count in rows}


def list_lists(session: Session, user: User) -> list[dict]:
    lists = session.scalars(
        select(TaskList)
        .where(TaskList.user_id == user.id)
        .order_by(TaskList.is_inbox.desc(), TaskList.id.asc())
    ).all()
    counts = _pending_counts(session, user.id)
    return [serialize_list(item, counts.get(item.id, 0)) for item in lists]


def create_list(session: Session, user: User, payload: ListCreateRequest) -> dict:
    existing_count = session.scalar(
        select(func.count(TaskList.id)).where(TaskList.user_id == user.id)
    ) or 0
    if existing_count >= 100:
        raise AppError(409, "CONFLICT", "清单数量已达上限（100 个）")
    now = utc_now()
    item = TaskList(
        user_id=user.id,
        name=payload.name,
        color=payload.color,
        icon=payload.icon,
        is_inbox=False,
        created_at=now,
        updated_at=now,
    )
    try:
        session.add(item)
        session.commit()
    except IntegrityError:
        session.rollback()
        raise AppError(409, "DUPLICATE", "清单名称已存在")
    return serialize_list(item, 0)


def update_list(session: Session, user: User, list_id: int, payload: ListUpdateRequest) -> dict:
    item = session.scalar(
        select(TaskList).where(TaskList.id == list_id, TaskList.user_id == user.id)
    )
    if item is None:
        raise not_found("清单不存在")
    if item.is_inbox:
        raise AppError(409, "INBOX_IMMUTABLE", "收集箱不可修改")
    fields = payload.model_fields_set
    if "name" in fields:
        item.name = payload.name  # type: ignore[assignment]
    if "color" in fields:
        item.color = payload.color  # type: ignore[assignment]
    if "icon" in fields:
        item.icon = payload.icon  # type: ignore[assignment]
    item.updated_at = utc_now()
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise AppError(409, "DUPLICATE", "清单名称已存在")
    counts = _pending_counts(session, user.id)
    return serialize_list(item, counts.get(item.id, 0))


def delete_list(session: Session, user: User, list_id: int) -> None:
    item = session.scalar(
        select(TaskList).where(TaskList.id == list_id, TaskList.user_id == user.id)
    )
    if item is None:
        raise not_found("清单不存在")
    if item.is_inbox:
        raise AppError(409, "INBOX_IMMUTABLE", "收集箱不可删除")
    inbox = get_inbox(session, user.id)
    session.execute(
        update(Task)
        .where(Task.user_id == user.id, Task.list_id == item.id)
        .values(list_id=inbox.id)
    )
    session.delete(item)
    session.commit()
