"""标签业务逻辑。"""
from __future__ import annotations

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, not_found
from app.core.timeutil import utc_now
from app.models import STATUS_PENDING, Tag, Task, TaskTag, User
from app.schemas import TagCreateRequest, TagUpdateRequest
from app.services.serializers import serialize_tag


def _pending_counts(session: Session, user_id: int) -> dict[int, int]:
    rows = session.execute(
        select(TaskTag.tag_id, func.count(func.distinct(Task.id)))
        .join(Task, Task.id == TaskTag.task_id)
        .join(Tag, Tag.id == TaskTag.tag_id)
        .where(
            Tag.user_id == user_id,
            Task.user_id == user_id,
            Task.deleted_at.is_(None),
            Task.status == STATUS_PENDING,
        )
        .group_by(TaskTag.tag_id)
    ).all()
    return {int(tag_id): int(count) for tag_id, count in rows}


def list_tags(session: Session, user: User) -> list[dict]:
    tags = session.scalars(
        select(Tag).where(Tag.user_id == user.id).order_by(Tag.id.asc())
    ).all()
    counts = _pending_counts(session, user.id)
    return [serialize_tag(item, counts.get(item.id, 0)) for item in tags]


def create_tag(session: Session, user: User, payload: TagCreateRequest) -> dict:
    existing_count = session.scalar(
        select(func.count(Tag.id)).where(Tag.user_id == user.id)
    ) or 0
    if existing_count >= 200:
        raise AppError(409, "CONFLICT", "标签数量已达上限（200 个）")
    now = utc_now()
    item = Tag(
        user_id=user.id,
        name=payload.name,
        color=payload.color,
        created_at=now,
        updated_at=now,
    )
    try:
        session.add(item)
        session.commit()
    except IntegrityError:
        session.rollback()
        raise AppError(409, "DUPLICATE", "标签名称已存在")
    return serialize_tag(item, 0)


def update_tag(session: Session, user: User, tag_id: int, payload: TagUpdateRequest) -> dict:
    item = session.scalar(select(Tag).where(Tag.id == tag_id, Tag.user_id == user.id))
    if item is None:
        raise not_found("标签不存在")
    fields = payload.model_fields_set
    if "name" in fields:
        item.name = payload.name  # type: ignore[assignment]
    if "color" in fields:
        item.color = payload.color  # type: ignore[assignment]
    item.updated_at = utc_now()
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise AppError(409, "DUPLICATE", "标签名称已存在")
    counts = _pending_counts(session, user.id)
    return serialize_tag(item, counts.get(item.id, 0))


def delete_tag(session: Session, user: User, tag_id: int) -> None:
    item = session.scalar(select(Tag).where(Tag.id == tag_id, Tag.user_id == user.id))
    if item is None:
        raise not_found("标签不存在")
    session.execute(delete(TaskTag).where(TaskTag.tag_id == item.id))
    session.delete(item)
    session.commit()
