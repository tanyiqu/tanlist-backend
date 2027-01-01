"""ORM 模型（MySQL 5.7，InnoDB / utf8mb4_unicode_ci）。"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.timeutil import utc_now
from app.db.base import Base

BIGINT_UNSIGNED = mysql.BIGINT(unsigned=True)
TINYINT_UNSIGNED = mysql.TINYINT(unsigned=True)
INT_UNSIGNED = mysql.INTEGER(unsigned=True)
DATETIME_MS = mysql.DATETIME(fsp=3)

TABLE_ARGS = {
    "mysql_engine": "InnoDB",
    "mysql_charset": "utf8mb4",
    "mysql_collate": "utf8mb4_unicode_ci",
}


class User(Base):
    __tablename__ = "users"
    __table_args__ = (TABLE_ARGS,)

    id: Mapped[int] = mapped_column(BIGINT_UNSIGNED, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    display_name: Mapped[str] = mapped_column(String(30), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DATETIME_MS, nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DATETIME_MS, nullable=False, default=utc_now)


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"
    __table_args__ = (
        Index("ix_refresh_tokens_user_expires", "user_id", "expires_at"),
        TABLE_ARGS,
    )

    id: Mapped[int] = mapped_column(BIGINT_UNSIGNED, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        BIGINT_UNSIGNED, ForeignKey("users.id", name="fk_refresh_tokens_user"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    expires_at: Mapped[datetime] = mapped_column(DATETIME_MS, nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DATETIME_MS, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DATETIME_MS, nullable=False, default=utc_now)


class TaskList(Base):
    __tablename__ = "lists"
    __table_args__ = (
        UniqueConstraint("user_id", "name", name="uq_lists_user_name"),
        Index("ix_lists_user_id_id", "user_id", "id"),
        TABLE_ARGS,
    )

    id: Mapped[int] = mapped_column(BIGINT_UNSIGNED, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        BIGINT_UNSIGNED, ForeignKey("users.id", name="fk_lists_user"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(30), nullable=False)
    color: Mapped[str] = mapped_column(String(7), nullable=False)
    icon: Mapped[str] = mapped_column(String(16), nullable=False)
    is_inbox: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DATETIME_MS, nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DATETIME_MS, nullable=False, default=utc_now)


class Tag(Base):
    __tablename__ = "tags"
    __table_args__ = (
        UniqueConstraint("user_id", "name", name="uq_tags_user_name"),
        TABLE_ARGS,
    )

    id: Mapped[int] = mapped_column(BIGINT_UNSIGNED, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        BIGINT_UNSIGNED, ForeignKey("users.id", name="fk_tags_user"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(20), nullable=False)
    color: Mapped[str] = mapped_column(String(7), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DATETIME_MS, nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DATETIME_MS, nullable=False, default=utc_now)


class Task(Base):
    __tablename__ = "tasks"
    __table_args__ = (
        Index("ix_tasks_user_deleted_status_due", "user_id", "deleted_at", "status", "due_at"),
        Index("ix_tasks_user_list_deleted_status", "user_id", "list_id", "deleted_at", "status"),
        Index("ix_tasks_user_status_completed", "user_id", "status", "completed_at"),
        Index("ix_tasks_user_deleted_updated", "user_id", "deleted_at", "updated_at"),
        TABLE_ARGS,
    )

    id: Mapped[int] = mapped_column(BIGINT_UNSIGNED, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        BIGINT_UNSIGNED, ForeignKey("users.id", name="fk_tasks_user"), nullable=False
    )
    list_id: Mapped[int] = mapped_column(
        BIGINT_UNSIGNED, ForeignKey("lists.id", name="fk_tasks_list"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    due_at: Mapped[datetime | None] = mapped_column(DATETIME_MS, nullable=True)
    is_all_day: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    priority: Mapped[int] = mapped_column(TINYINT_UNSIGNED, nullable=False, default=0)
    reminder_minutes_before: Mapped[int | None] = mapped_column(INT_UNSIGNED, nullable=True)
    status: Mapped[int] = mapped_column(TINYINT_UNSIGNED, nullable=False, default=0)
    completed_at: Mapped[datetime | None] = mapped_column(DATETIME_MS, nullable=True)
    recurrence_rule: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DATETIME_MS, nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DATETIME_MS, nullable=False, default=utc_now)
    deleted_at: Mapped[datetime | None] = mapped_column(DATETIME_MS, nullable=True)

    list = relationship("TaskList", lazy="joined", uselist=False)
    tags = relationship(
        "Tag", secondary="task_tags", lazy="selectin", order_by="Tag.id", uselist=True
    )


class TaskTag(Base):
    __tablename__ = "task_tags"
    __table_args__ = (
        Index("ix_task_tags_tag_id", "tag_id"),
        TABLE_ARGS,
    )

    task_id: Mapped[int] = mapped_column(
        BIGINT_UNSIGNED,
        ForeignKey("tasks.id", name="fk_task_tags_task", ondelete="CASCADE"),
        primary_key=True,
    )
    tag_id: Mapped[int] = mapped_column(
        BIGINT_UNSIGNED,
        ForeignKey("tags.id", name="fk_task_tags_tag", ondelete="CASCADE"),
        primary_key=True,
    )
    created_at: Mapped[datetime] = mapped_column(DATETIME_MS, nullable=False, default=utc_now)


class TaskCompletion(Base):
    __tablename__ = "task_completions"
    __table_args__ = (
        UniqueConstraint("task_id", "idempotency_key", name="uq_task_completions_task_key"),
        Index("ix_task_completions_user_completed", "user_id", "completed_at"),
        Index("ix_task_completions_task_id", "task_id", "id"),
        TABLE_ARGS,
    )

    id: Mapped[int] = mapped_column(BIGINT_UNSIGNED, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        BIGINT_UNSIGNED, ForeignKey("users.id", name="fk_task_completions_user"), nullable=False
    )
    task_id: Mapped[int] = mapped_column(
        BIGINT_UNSIGNED, ForeignKey("tasks.id", name="fk_task_completions_task"), nullable=False
    )
    title_snapshot: Mapped[str] = mapped_column(String(200), nullable=False)
    occurrence_due_at: Mapped[datetime | None] = mapped_column(DATETIME_MS, nullable=True)
    completed_at: Mapped[datetime] = mapped_column(DATETIME_MS, nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DATETIME_MS, nullable=False, default=utc_now)


STATUS_PENDING = 0
STATUS_COMPLETED = 1
