"""各视图数量统计。"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.timeutil import to_local, utc_now
from app.models import STATUS_COMPLETED, STATUS_PENDING, Task, User
from app.services.tasks import VALID_SCOPES, scope_condition


def get_overview(session: Session, user: User, now: datetime | None = None) -> dict:
    reference_now = now or utc_now()
    today = to_local(reference_now).date()
    pending: dict[str, int] = {}
    for scope in ("all", "today", "tomorrow", "week", "month", "overdue", "unscheduled"):
        conditions = [
            Task.user_id == user.id,
            Task.deleted_at.is_(None),
            Task.status == STATUS_PENDING,
        ]
        cond = scope_condition(scope, today)
        if cond is not None:
            conditions.append(cond)
        pending[scope] = int(session.scalar(select(func.count(Task.id)).where(*conditions)) or 0)

    completed = int(
        session.scalar(
            select(func.count(Task.id)).where(
                Task.user_id == user.id,
                Task.deleted_at.is_(None),
                Task.status == STATUS_COMPLETED,
            )
        )
        or 0
    )
    return {"pending": pending, "completed": completed}


__all__ = ["get_overview", "VALID_SCOPES"]
