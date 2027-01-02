"""initial schema

Revision ID: 0001_initial_schema
Revises:
Create Date: 2027-01-02 00:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql

revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLE_ARGS = {
    "mysql_engine": "InnoDB",
    "mysql_charset": "utf8mb4",
    "mysql_collate": "utf8mb4_unicode_ci",
}
BIGINT_U = mysql.BIGINT(unsigned=True)
TINYINT_U = mysql.TINYINT(unsigned=True)
INT_U = mysql.INTEGER(unsigned=True)
DT3 = mysql.DATETIME(fsp=3)


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", BIGINT_U, autoincrement=True, nullable=False),
        sa.Column("username", sa.String(length=32), nullable=False),
        sa.Column("display_name", sa.String(length=30), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("created_at", DT3, nullable=False),
        sa.Column("updated_at", DT3, nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("username", name="uq_users_username"),
        **TABLE_ARGS,
    )

    op.create_table(
        "refresh_tokens",
        sa.Column("id", BIGINT_U, autoincrement=True, nullable=False),
        sa.Column("user_id", BIGINT_U, nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", DT3, nullable=False),
        sa.Column("revoked_at", DT3, nullable=True),
        sa.Column("created_at", DT3, nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_refresh_tokens_user"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash", name="uq_refresh_tokens_token_hash"),
        **TABLE_ARGS,
    )
    op.create_index(
        "ix_refresh_tokens_user_expires", "refresh_tokens", ["user_id", "expires_at"], unique=False
    )

    op.create_table(
        "lists",
        sa.Column("id", BIGINT_U, autoincrement=True, nullable=False),
        sa.Column("user_id", BIGINT_U, nullable=False),
        sa.Column("name", sa.String(length=30), nullable=False),
        sa.Column("color", sa.String(length=7), nullable=False),
        sa.Column("icon", sa.String(length=16), nullable=False),
        sa.Column("is_inbox", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("created_at", DT3, nullable=False),
        sa.Column("updated_at", DT3, nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_lists_user"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "name", name="uq_lists_user_name"),
        **TABLE_ARGS,
    )
    op.create_index("ix_lists_user_id_id", "lists", ["user_id", "id"], unique=False)

    op.create_table(
        "tags",
        sa.Column("id", BIGINT_U, autoincrement=True, nullable=False),
        sa.Column("user_id", BIGINT_U, nullable=False),
        sa.Column("name", sa.String(length=20), nullable=False),
        sa.Column("color", sa.String(length=7), nullable=False),
        sa.Column("created_at", DT3, nullable=False),
        sa.Column("updated_at", DT3, nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_tags_user"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "name", name="uq_tags_user_name"),
        **TABLE_ARGS,
    )

    op.create_table(
        "tasks",
        sa.Column("id", BIGINT_U, autoincrement=True, nullable=False),
        sa.Column("user_id", BIGINT_U, nullable=False),
        sa.Column("list_id", BIGINT_U, nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("due_at", DT3, nullable=True),
        sa.Column("is_all_day", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("priority", TINYINT_U, nullable=False, server_default=sa.text("0")),
        sa.Column("reminder_minutes_before", INT_U, nullable=True),
        sa.Column("status", TINYINT_U, nullable=False, server_default=sa.text("0")),
        sa.Column("completed_at", DT3, nullable=True),
        sa.Column("recurrence_rule", sa.JSON(), nullable=True),
        sa.Column("created_at", DT3, nullable=False),
        sa.Column("updated_at", DT3, nullable=False),
        sa.Column("deleted_at", DT3, nullable=True),
        sa.ForeignKeyConstraint(["list_id"], ["lists.id"], name="fk_tasks_list"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_tasks_user"),
        sa.PrimaryKeyConstraint("id"),
        **TABLE_ARGS,
    )
    op.create_index(
        "ix_tasks_user_deleted_status_due",
        "tasks",
        ["user_id", "deleted_at", "status", "due_at"],
        unique=False,
    )
    op.create_index(
        "ix_tasks_user_list_deleted_status",
        "tasks",
        ["user_id", "list_id", "deleted_at", "status"],
        unique=False,
    )
    op.create_index(
        "ix_tasks_user_status_completed",
        "tasks",
        ["user_id", "status", "completed_at"],
        unique=False,
    )
    op.create_index(
        "ix_tasks_user_deleted_updated",
        "tasks",
        ["user_id", "deleted_at", "updated_at"],
        unique=False,
    )

    op.create_table(
        "task_tags",
        sa.Column("task_id", BIGINT_U, nullable=False),
        sa.Column("tag_id", BIGINT_U, nullable=False),
        sa.Column("created_at", DT3, nullable=False),
        sa.ForeignKeyConstraint(
            ["task_id"], ["tasks.id"], name="fk_task_tags_task", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["tag_id"], ["tags.id"], name="fk_task_tags_tag", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("task_id", "tag_id"),
        **TABLE_ARGS,
    )
    op.create_index("ix_task_tags_tag_id", "task_tags", ["tag_id"], unique=False)

    op.create_table(
        "task_completions",
        sa.Column("id", BIGINT_U, autoincrement=True, nullable=False),
        sa.Column("user_id", BIGINT_U, nullable=False),
        sa.Column("task_id", BIGINT_U, nullable=False),
        sa.Column("title_snapshot", sa.String(length=200), nullable=False),
        sa.Column("occurrence_due_at", DT3, nullable=True),
        sa.Column("completed_at", DT3, nullable=False),
        sa.Column("idempotency_key", sa.String(length=64), nullable=True),
        sa.Column("created_at", DT3, nullable=False),
        sa.ForeignKeyConstraint(
            ["task_id"], ["tasks.id"], name="fk_task_completions_task"
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_task_completions_user"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("task_id", "idempotency_key", name="uq_task_completions_task_key"),
        **TABLE_ARGS,
    )
    op.create_index(
        "ix_task_completions_user_completed",
        "task_completions",
        ["user_id", "completed_at"],
        unique=False,
    )
    op.create_index(
        "ix_task_completions_task_id", "task_completions", ["task_id", "id"], unique=False
    )


def downgrade() -> None:
    # 按外键依赖的逆序删表；索引与约束随表一起删除（先删索引会因 MySQL 外键依赖失败）
    op.drop_table("task_completions")
    op.drop_table("task_tags")
    op.drop_table("tasks")
    op.drop_table("tags")
    op.drop_table("lists")
    op.drop_table("refresh_tokens")
    op.drop_table("users")
