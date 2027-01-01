"""标签接口。"""
from __future__ import annotations

from fastapi import APIRouter, Response

from app.api.deps import CurrentUser, DbSession
from app.schemas import TagCreateRequest, TagUpdateRequest
from app.services import tags as tag_service

router = APIRouter(prefix="/tags", tags=["tags"])


@router.get("")
def get_tags(user: CurrentUser, session: DbSession):
    return tag_service.list_tags(session, user)


@router.post("", status_code=201)
def create_tag(payload: TagCreateRequest, user: CurrentUser, session: DbSession):
    return tag_service.create_tag(session, user, payload)


@router.patch("/{tag_id}")
def update_tag(tag_id: int, payload: TagUpdateRequest, user: CurrentUser, session: DbSession):
    return tag_service.update_tag(session, user, tag_id, payload)


@router.delete("/{tag_id}", status_code=204)
def delete_tag(tag_id: int, user: CurrentUser, session: DbSession) -> Response:
    tag_service.delete_tag(session, user, tag_id)
    return Response(status_code=204)
