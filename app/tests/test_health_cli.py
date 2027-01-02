"""健康检查、生产文档关闭与 CLI 重置密码测试。"""
from __future__ import annotations

from sqlalchemy.exc import OperationalError

from app.tests.conftest import auth_headers, register_user


def test_health_endpoints(client):
    health = client.get("/healthz")
    assert health.status_code == 200
    assert health.json() == {"status": "ok"}

    ready = client.get("/readyz")
    assert ready.status_code == 200
    assert ready.json() == {"status": "ok", "database": "ok"}


def test_root_reports_service_and_database_status(client):
    resp = client.get("/")
    assert resp.status_code == 200
    body = resp.json()
    assert body["service"] == "一曲清单 API"
    assert body["status"] == "ok"
    assert body["database"] == "ok"
    assert body["version"] == "1.0.0"
    assert body["time"].endswith("Z")


def test_root_returns_503_when_database_unavailable(client, monkeypatch):
    import app.main as main_module

    class BrokenSession:
        def execute(self, *args, **kwargs):
            raise OperationalError("SELECT 1", {}, Exception("database down"))

        def close(self):
            return None

    monkeypatch.setattr(main_module, "SessionLocal", lambda: BrokenSession())
    resp = client.get("/")
    assert resp.status_code == 503
    body = resp.json()
    assert body["status"] == "error"
    assert body["database"] == "error"


def test_readyz_returns_503_when_database_unavailable(client, monkeypatch):
    import app.main as main_module

    class BrokenSession:
        def execute(self, *args, **kwargs):
            raise OperationalError("SELECT 1", {}, Exception("database down"))

        def close(self):
            return None

    monkeypatch.setattr(main_module, "SessionLocal", lambda: BrokenSession())
    resp = client.get("/readyz")
    assert resp.status_code == 503
    assert resp.json() == {"status": "error"}


def test_docs_disabled_in_production(client, settings, monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import create_app

    monkeypatch.setattr(settings, "app_env", "production")
    prod_app = create_app()
    with TestClient(prod_app) as prod_client:
        assert prod_client.get("/docs").status_code == 404
        assert prod_client.get("/redoc").status_code == 404
        assert prod_client.get("/openapi.json").status_code == 404
        assert prod_client.get("/healthz").status_code == 200


def test_error_responses_are_unified_and_chinese(client):
    resp = client.get("/api/v1/tasks")
    assert resp.status_code == 401
    body = resp.json()
    assert set(body.keys()) == {"error"}
    assert body["error"]["code"] == "UNAUTHORIZED"
    assert isinstance(body["error"]["message"], str) and body["error"]["message"]
    assert "detail" not in body

    not_found = client.get("/api/v1/not-exists")
    assert not_found.status_code == 404
    assert not_found.json()["error"]["code"] == "NOT_FOUND"
    assert not_found.json()["error"]["message"] == "资源不存在"


def test_cli_reset_password(client, monkeypatch, capsys):
    from app.cli import reset_password
    from app.core.config import get_settings

    auth = register_user(client, "alice", "password123")

    monkeypatch.setenv("TANLIST_NEW_PASSWORD", "newpassword123")
    assert reset_password("nobody") == 1

    monkeypatch.setenv("TANLIST_NEW_PASSWORD", "short")
    assert reset_password("alice") == 2

    monkeypatch.setenv("TANLIST_NEW_PASSWORD", "newpassword123")
    assert reset_password(" ALICE ") == 0
    captured = capsys.readouterr()
    assert "已重置" in captured.out

    # 旧密码失效、刷新令牌全部吊销、新密码可登录
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": auth["refresh_token"]}).status_code == 401
    assert client.post("/api/v1/auth/login", json={"username": "alice", "password": "password123"}).status_code == 401
    assert client.post("/api/v1/auth/login", json={"username": "alice", "password": "newpassword123"}).status_code == 200

    # 服务重启后相关 token 不应泄漏进日志
    assert get_settings().jwt_secret
    assert "newpassword123" not in captured.out
    assert "newpassword123" not in captured.err
