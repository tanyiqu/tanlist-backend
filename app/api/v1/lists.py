"""清单接口。"""
from __future__ import annotations

from fastapi import APIRouter, Response

from app.api.deps import CurrentUser, DbSession
from app.schemas import ListCreateRequest, ListUpdateRequest
from app.services import lists as list_service

router = APIRouter(prefix="/lists", tags=["lists"])


@router.get("")
def get_lists(user: CurrentUser, session: DbSession):
    return list_service.list_lists(session, user)


@router.post("", status_code=201)
def create_list(payload: ListCreateRequest, user: CurrentUser, session: DbSession):
    return list_service.create_list(session, user, payload)


@router.patch("/{list_id}")
def update_list(list_id: int, payload: ListUpdateRequest, user: CurrentUser, session: DbSession):
    return list_service.update_list(session, user, list_id, payload)


@router.delete("/{list_id}", status_code=204)
def delete_list(list_id: int, user: CurrentUser, session: DbSession) -> Response:
    list_service.delete_list(session, user, list_id)
    return Response(status_code=204)
