"""注册、登录、刷新令牌与账号设置。"""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError, validation_error
from app.core.security import (
    create_access_token,
    generate_refresh_token,
    hash_password,
    hash_refresh_token,
    verify_password,
)
from app.core.timeutil import utc_now
from app.models import RefreshToken, TaskList, User
from app.schemas import (
    LoginRequest,
    PasswordChangeRequest,
    RefreshRequest,
    RegisterRequest,
    UserUpdateRequest,
)
from app.services.serializers import serialize_user

INBOX_NAME = "收集箱"
INBOX_COLOR = "#4C7DF0"
INBOX_ICON = "📥"


def _issue_tokens(session: Session, user: User, settings: Settings, now) -> tuple[str, str]:  # type: ignore[no-untyped-def]
    access_token = create_access_token(user.id, settings.jwt_secret, settings.access_token_minutes)
    refresh_token = generate_refresh_token()
    session.add(
        RefreshToken(
            user_id=user.id,
            token_hash=hash_refresh_token(refresh_token),
            expires_at=now + timedelta(days=settings.refresh_token_days),
            revoked_at=None,
            created_at=now,
        )
    )
    return access_token, refresh_token


def _auth_response(user: User, access_token: str, refresh_token: str, settings: Settings) -> dict:
    return {
        "user": serialize_user(user),
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer",
        "expires_in": settings.access_token_seconds,
    }


def register(session: Session, payload: RegisterRequest, settings: Settings) -> dict:
    now = utc_now()
    if not settings.allow_register:
        user_count = session.scalar(select(func.count(User.id))) or 0
        if user_count > 0:
            raise AppError(403, "REGISTRATION_DISABLED", "当前未开放注册")

    user = User(
        username=payload.username,
        display_name=payload.display_name or payload.username,
        password_hash=hash_password(payload.password),
        created_at=now,
        updated_at=now,
    )
    try:
        session.add(user)
        session.flush()
        session.add_all(
            [
                TaskList(
                    user_id=user.id,
                    name=INBOX_NAME,
                    color=INBOX_COLOR,
                    icon=INBOX_ICON,
                    is_inbox=True,
                    created_at=now,
                    updated_at=now,
                ),
                TaskList(
                    user_id=user.id,
                    name="个人",
                    color="#7C6CF2",
                    icon="👤",
                    is_inbox=False,
                    created_at=now,
                    updated_at=now,
                ),
                TaskList(
                    user_id=user.id,
                    name="工作",
                    color="#4C9AFF",
                    icon="💻",
                    is_inbox=False,
                    created_at=now,
                    updated_at=now,
                ),
            ]
        )
        access_token, refresh_token = _issue_tokens(session, user, settings, now)
        session.commit()
    except IntegrityError:
        session.rollback()
        raise AppError(409, "DUPLICATE", "用户名已被占用")
    return _auth_response(user, access_token, refresh_token, settings)


def login(session: Session, payload: LoginRequest, settings: Settings) -> dict:
    user = session.scalar(select(User).where(User.username == payload.username))
    if user is None or not verify_password(payload.password, user.password_hash):
        raise AppError(401, "INVALID_CREDENTIALS", "用户名或密码错误")
    now = utc_now()
    access_token, refresh_token = _issue_tokens(session, user, settings, now)
    session.commit()
    return _auth_response(user, access_token, refresh_token, settings)


def refresh(session: Session, payload: RefreshRequest, settings: Settings) -> dict:
    now = utc_now()
    token_hash = hash_refresh_token(payload.refresh_token)
    record = session.scalar(select(RefreshToken).where(RefreshToken.token_hash == token_hash))
    if record is None or record.revoked_at is not None or record.expires_at <= now:
        raise AppError(401, "TOKEN_INVALID", "登录状态已失效，请重新登录")
    record.expires_at = now + timedelta(days=settings.refresh_token_days)
    access_token = create_access_token(record.user_id, settings.jwt_secret, settings.access_token_minutes)
    session.commit()
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "expires_in": settings.access_token_seconds,
    }


def logout(session: Session, payload: RefreshRequest) -> None:
    now = utc_now()
    session.execute(
        update(RefreshToken)
        .where(RefreshToken.token_hash == hash_refresh_token(payload.refresh_token))
        .where(RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    session.commit()


def update_me(session: Session, user: User, payload: UserUpdateRequest) -> dict:
    user.display_name = payload.display_name
    user.updated_at = utc_now()
    session.commit()
    return serialize_user(user)


def change_password(session: Session, user: User, payload: PasswordChangeRequest) -> None:
    if not verify_password(payload.old_password, user.password_hash):
        raise validation_error("原密码不正确", field="old_password", reason="原密码不正确")
    now = utc_now()
    user.password_hash = hash_password(payload.new_password)
    user.updated_at = now
    session.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user.id)
        .where(RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    session.commit()
