"""pytest 公共配置：仅当测试库指向 *_test 库时启用集成测试。"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path
from urllib.parse import urlparse

import pytest
from sqlalchemy import create_engine, text

BACKEND_DIR = str(Path(__file__).resolve().parents[2])

# 单元测试需要的非敏感环境变量（先于配置加载，保证缺少 config.ini 时也能运行单元测试）
os.environ.setdefault("JWT_SECRET", "unit-test-secret-key-0123456789abcdef0123456789abcdef")
os.environ.setdefault("APP_ENV", "development")
os.environ.setdefault("ALLOW_REGISTER", "true")
os.environ.setdefault("CORS_ORIGINS", "")
os.environ.setdefault("LOG_FILE", os.path.join(tempfile.gettempdir(), "tanlist-test.log"))

# 优先使用环境变量 TEST_DATABASE_URL，其次读取 config.ini 的 [database] test_database 等分项
_SETTINGS = None
try:
    from app.core.config import get_settings

    _SETTINGS = get_settings()
    TEST_DB_URL = (_SETTINGS.resolved_test_database_url or "").strip()
except Exception:  # pragma: no cover - 配置文件缺失等场景不影响单元测试
    TEST_DB_URL = ""


def _is_test_database(url: str) -> bool:
    if not url:
        return False
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    return parsed.path.lstrip("/").endswith("_test")


HAS_TEST_DB = _is_test_database(TEST_DB_URL)

if HAS_TEST_DB and _SETTINGS is not None:
    # 集成测试只允许使用 *_test 测试库，绝不连接生产库 tanlist
    _SETTINGS.database_url = TEST_DB_URL


_TABLES = ["task_completions", "task_tags", "tasks", "tags", "lists", "refresh_tokens", "users"]


def truncate_all(engine) -> None:
    with engine.begin() as conn:
        conn.execute(text("SET FOREIGN_KEY_CHECKS=0"))
        for table in _TABLES:
            conn.execute(text(f"TRUNCATE TABLE `{table}`"))
        conn.execute(text("SET FOREIGN_KEY_CHECKS=1"))


@pytest.fixture(scope="session")
def test_engine():
    if not HAS_TEST_DB:
        pytest.skip("未设置合法的 TEST_DATABASE_URL（库名须以 _test 结尾），跳过集成测试")
    from app import models  # noqa: F401
    from app.db.base import Base

    engine = create_engine(TEST_DB_URL, pool_pre_ping=True)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield engine
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture
def client(test_engine):
    truncate_all(test_engine)
    from fastapi.testclient import TestClient

    from app.core.config import get_settings
    from app.main import app

    settings = get_settings()
    settings.allow_register = True
    settings.app_env = "development"
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client
    settings.allow_register = True


@pytest.fixture
def db_session(test_engine):
    from app.core.config import get_settings
    from app.db.session import SessionLocal

    get_settings()
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def settings():
    from app.core.config import get_settings

    return get_settings()


def register_user(
    client,
    username: str = "alice",
    password: str = "password123",
    display_name: str | None = None,
) -> dict:
    payload: dict = {"username": username, "password": password}
    if display_name is not None:
        payload["display_name"] = display_name
    response = client.post("/api/v1/auth/register", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def auth_headers(auth: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {auth['access_token']}"}


def create_task(client, auth: dict, **fields) -> dict:
    payload = {"title": "测试任务"}
    payload.update(fields)
    response = client.post("/api/v1/tasks", json=payload, headers=auth_headers(auth))
    assert response.status_code == 201, response.text
    return response.json()
