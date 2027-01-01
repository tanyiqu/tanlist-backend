"""当前用户接口。"""
from __future__ import annotations

from fastapi import APIRouter, Response

from app.api.deps import CurrentUser, DbSession
from app.schemas import PasswordChangeRequest, UserUpdateRequest
from app.services import auth as auth_service
from app.services.serializers import serialize_user

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/me")
def get_me(user: CurrentUser):
    return serialize_user(user)


@router.patch("/me")
def update_me(payload: UserUpdateRequest, user: CurrentUser, session: DbSession):
    return auth_service.update_me(session, user, payload)


@router.post("/me/password", status_code=204)
def change_password(
    payload: PasswordChangeRequest, user: CurrentUser, session: DbSession
) -> Response:
    auth_service.change_password(session, user, payload)
    return Response(status_code=204)
