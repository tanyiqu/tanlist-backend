"""统计接口。"""
from __future__ import annotations

from fastapi import APIRouter

from app.api.deps import CurrentUser, DbSession
from app.services.overview import get_overview

router = APIRouter(tags=["overview"])


@router.get("/overview")
def overview(user: CurrentUser, session: DbSession):
    return get_overview(session, user)
