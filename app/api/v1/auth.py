"""认证接口。"""
from __future__ import annotations

from fastapi import APIRouter, Response

from app.api.deps import DbSession, SettingsDep
from app.schemas import LoginRequest, LogoutRequest, RefreshRequest, RegisterRequest
from app.services import auth as auth_service

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", status_code=201)
def register(payload: RegisterRequest, session: DbSession, settings: SettingsDep):
    return auth_service.register(session, payload, settings)


@router.post("/login")
def login(payload: LoginRequest, session: DbSession, settings: SettingsDep):
    return auth_service.login(session, payload, settings)


@router.post("/refresh")
def refresh(payload: RefreshRequest, session: DbSession, settings: SettingsDep):
    return auth_service.refresh(session, payload, settings)


@router.post("/logout", status_code=204)
def logout(payload: LogoutRequest, session: DbSession) -> Response:
    auth_service.logout(session, payload)
    return Response(status_code=204)
