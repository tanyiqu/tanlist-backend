"""依赖注入：数据库会话、当前登录用户。"""
from __future__ import annotations

from typing import Annotated

import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.core.security import decode_access_token
from app.db.session import get_db
from app.models import User

bearer_scheme = HTTPBearer(auto_error=False)

DbSession = Annotated[Session, Depends(get_db)]
SettingsDep = Annotated[Settings, Depends(get_settings)]


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    session: DbSession,
    settings: SettingsDep,
) -> User:
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise AppError(401, "UNAUTHORIZED", "请先登录")
    try:
        payload = decode_access_token(credentials.credentials, settings.jwt_secret)
    except jwt.ExpiredSignatureError:
        raise AppError(401, "TOKEN_INVALID", "登录状态已过期，请重新登录")
    except jwt.PyJWTError:
        raise AppError(401, "TOKEN_INVALID", "登录状态无效，请重新登录")
    if payload.get("type") != "access":
        raise AppError(401, "TOKEN_INVALID", "登录状态无效，请重新登录")
    try:
        user_id = int(payload.get("sub", ""))
    except (TypeError, ValueError):
        raise AppError(401, "TOKEN_INVALID", "登录状态无效，请重新登录")
    user = session.get(User, user_id)
    if user is None:
        raise AppError(401, "TOKEN_INVALID", "登录状态无效，请重新登录")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
