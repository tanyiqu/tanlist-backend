"""任务接口。"""
from __future__ import annotations

from fastapi import APIRouter, Header, Query, Response

from app.api.deps import CurrentUser, DbSession
from app.schemas import TaskCreateRequest, TaskUpdateRequest
from app.services import tasks as task_service

router = APIRouter(prefix="/tasks", tags=["tasks"])


@router.get("")
def list_tasks(
    user: CurrentUser,
    session: DbSession,
    status: str | None = Query(default=None),
    scope: str | None = Query(default=None),
    list_id: int | None = Query(default=None),
    tag_id: int | None = Query(default=None),
    q: str | None = Query(default=None),
    from_: str | None = Query(default=None, alias="from"),
    to: str | None = Query(default=None),
    page: int = Query(default=1),
    page_size: int = Query(default=50),
):
    return task_service.list_tasks(
        session,
        user,
        status=status,
        scope=scope,
        list_id=list_id,
        tag_id=tag_id,
        q=q,
        from_str=from_,
        to_str=to,
        page=page,
        page_size=page_size,
    )


@router.post("", status_code=201)
def create_task(payload: TaskCreateRequest, user: CurrentUser, session: DbSession):
    return task_service.create_task(session, user, payload)


@router.get("/{task_id}")
def get_task(task_id: int, user: CurrentUser, session: DbSession):
    return task_service.get_task(session, user, task_id)


@router.patch("/{task_id}")
def update_task(
    task_id: int, payload: TaskUpdateRequest, user: CurrentUser, session: DbSession
):
    return task_service.update_task(session, user, task_id, payload)


@router.delete("/{task_id}", status_code=204)
def delete_task(task_id: int, user: CurrentUser, session: DbSession) -> Response:
    task_service.delete_task(session, user, task_id)
    return Response(status_code=204)


@router.post("/{task_id}/complete")
def complete_task(
    task_id: int,
    user: CurrentUser,
    session: DbSession,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    return task_service.complete_task(session, user, task_id, idempotency_key)


@router.post("/{task_id}/uncomplete")
def uncomplete_task(task_id: int, user: CurrentUser, session: DbSession):
    return task_service.uncomplete_task(session, user, task_id)
