"""认证、用户与跨账号隔离集成测试。"""
from __future__ import annotations

from sqlalchemy import func, select

from app.core.security import create_access_token
from app.tests.conftest import auth_headers, create_task, register_user


def test_register_creates_default_lists_and_returns_tokens(client):
    response = client.post(
        "/api/v1/auth/register",
        json={"username": " Alice ", "password": "password123"},
    )
    assert response.status_code == 201, response.text
    data = response.json()
    assert data["token_type"] == "bearer"
    assert data["expires_in"] == 1800
    assert data["access_token"]
    assert data["refresh_token"]
    assert data["user"]["username"] == "alice"
    assert data["user"]["display_name"] == "alice"
    assert data["user"]["timezone"] == "Asia/Shanghai"
    assert data["user"]["created_at"].endswith("Z")

    lists = client.get("/api/v1/lists", headers=auth_headers(data)).json()
    assert [item["name"] for item in lists] == ["收集箱", "个人", "工作"]
    assert lists[0]["is_inbox"] is True
    assert lists[0]["color"] == "#4C7DF0"
    assert lists[0]["icon"] == "📥"
    assert lists[1]["color"] == "#7C6CF2" and lists[1]["icon"] == "👤"
    assert lists[2]["color"] == "#4C9AFF" and lists[2]["icon"] == "💻"
    assert all(item["pending_count"] == 0 for item in lists)


def test_register_validation_and_duplicate(client):
    invalid_payloads = [
        {"username": "ab", "password": "password123"},
        {"username": "Bad-Name", "password": "password123"},
        {"username": "alice", "password": "short"},
        {"username": "alice", "password": "x" * 73},
        {"username": "alice", "password": "password123", "display_name": "   "},
        {"username": "alice", "password": "password123", "email": "a@b.com"},
    ]
    for payload in invalid_payloads:
        resp = client.post("/api/v1/auth/register", json=payload)
        assert resp.status_code == 422, (payload, resp.text)
        body = resp.json()
        assert body["error"]["code"] == "VALIDATION_ERROR"
        assert body["error"]["message"] == "请求参数不合法"

    first = client.post(
        "/api/v1/auth/register",
        json={"username": "Alice", "password": "password123", "display_name": "爱丽丝"},
    )
    assert first.status_code == 201
    assert first.json()["user"]["display_name"] == "爱丽丝"

    duplicate = client.post(
        "/api/v1/auth/register",
        json={"username": "ALICE", "password": "password456"},
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "DUPLICATE"
    assert duplicate.json()["error"]["message"] == "用户名已被占用"


def test_registration_disabled_after_first_user(client, settings):
    register_user(client, "alice")
    settings.allow_register = False
    resp = client.post(
        "/api/v1/auth/register",
        json={"username": "bob", "password": "password123"},
    )
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "REGISTRATION_DISABLED"
    assert resp.json()["error"]["message"] == "当前未开放注册"


def test_empty_database_allows_first_user_when_register_disabled(client, settings):
    settings.allow_register = False
    data = register_user(client, "first_user")
    assert data["user"]["username"] == "first_user"


def test_login_refresh_logout_flow(client, db_session):
    from app.models import RefreshToken

    auth = register_user(client, "alice", "password123")
    refresh_token = auth["refresh_token"]

    wrong = client.post("/api/v1/auth/login", json={"username": "alice", "password": "wrongpass1"})
    assert wrong.status_code == 401
    assert wrong.json()["error"]["code"] == "INVALID_CREDENTIALS"
    assert wrong.json()["error"]["message"] == "用户名或密码错误"

    unknown = client.post("/api/v1/auth/login", json={"username": "nobody", "password": "password123"})
    assert unknown.status_code == 401
    assert unknown.json()["error"]["message"] == "用户名或密码错误"

    login = client.post("/api/v1/auth/login", json={"username": " ALICE ", "password": "password123"})
    assert login.status_code == 200
    login_data = login.json()
    assert login_data["user"]["username"] == "alice"
    assert login_data["refresh_token"] != refresh_token

    refreshed = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_token})
    assert refreshed.status_code == 200
    new_data = refreshed.json()
    assert set(new_data.keys()) == {"access_token", "token_type", "expires_in"}
    assert new_data["token_type"] == "bearer"
    assert new_data["expires_in"] == 1800
    me = client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {new_data['access_token']}"})
    assert me.status_code == 200

    # 刷新令牌不轮换，旧令牌仍可用且有效期被滑动延长
    old_record = db_session.scalar(
        select(RefreshToken).where(RefreshToken.user_id == auth["user"]["id"]).order_by(RefreshToken.id.asc())
    )
    assert old_record is not None

    logout = client.post("/api/v1/auth/logout", json={"refresh_token": refresh_token})
    assert logout.status_code == 204
    assert logout.content == b""

    revoked = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_token})
    assert revoked.status_code == 401
    assert revoked.json()["error"]["code"] == "TOKEN_INVALID"

    # 重复退出仍返回成功
    assert client.post("/api/v1/auth/logout", json={"refresh_token": refresh_token}).status_code == 204
    # 不存在的刷新令牌退出也成功
    assert client.post("/api/v1/auth/logout", json={"refresh_token": "not-exist"}).status_code == 204


def test_change_password_revokes_all_refresh_tokens(client, db_session):
    from app.models import RefreshToken

    auth1 = register_user(client, "alice", "password123")
    login = client.post("/api/v1/auth/login", json={"username": "alice", "password": "password123"})
    token2 = login.json()["refresh_token"]

    wrong_old = client.post(
        "/api/v1/users/me/password",
        json={"old_password": "wrongpass1", "new_password": "newpassword123"},
        headers=auth_headers(auth1),
    )
    assert wrong_old.status_code == 422
    assert wrong_old.json()["error"]["code"] == "VALIDATION_ERROR"
    assert wrong_old.json()["error"]["message"] == "原密码不正确"

    short_new = client.post(
        "/api/v1/users/me/password",
        json={"old_password": "password123", "new_password": "short"},
        headers=auth_headers(auth1),
    )
    assert short_new.status_code == 422

    changed = client.post(
        "/api/v1/users/me/password",
        json={"old_password": "password123", "new_password": "newpassword123"},
        headers=auth_headers(auth1),
    )
    assert changed.status_code == 204

    # 全部刷新令牌失效
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": auth1["refresh_token"]}).status_code == 401
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": token2}).status_code == 401
    active_count = db_session.scalar(
        select(func.count(RefreshToken.id)).where(
            RefreshToken.user_id == auth1["user"]["id"], RefreshToken.revoked_at.is_(None)
        )
    )
    assert active_count == 0

    # 旧密码失效，新密码可登录
    assert client.post("/api/v1/auth/login", json={"username": "alice", "password": "password123"}).status_code == 401
    assert client.post("/api/v1/auth/login", json={"username": "alice", "password": "newpassword123"}).status_code == 200


def test_user_profile_endpoints(client):
    auth = register_user(client, "alice", display_name="Alice")
    headers = auth_headers(auth)
    me = client.get("/api/v1/users/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["timezone"] == "Asia/Shanghai"
    assert me.json()["display_name"] == "Alice"

    updated = client.patch("/api/v1/users/me", json={"display_name": "  新名字  "}, headers=headers)
    assert updated.status_code == 200
    assert updated.json()["display_name"] == "新名字"

    bad = client.patch("/api/v1/users/me", json={"display_name": "名字", "username": "bob"}, headers=headers)
    assert bad.status_code == 422
    empty = client.patch("/api/v1/users/me", json={"display_name": ""}, headers=headers)
    assert empty.status_code == 422


def test_protected_endpoints_require_valid_token(client, settings):
    auth = register_user(client, "alice")
    no_token = client.get("/api/v1/tasks")
    assert no_token.status_code == 401
    assert no_token.json()["error"]["code"] == "UNAUTHORIZED"

    bad = client.get("/api/v1/tasks", headers={"Authorization": "Bearer not-a-token"})
    assert bad.status_code == 401
    assert bad.json()["error"]["code"] == "TOKEN_INVALID"

    expired = create_access_token(auth["user"]["id"], settings.jwt_secret, -5)
    expired_resp = client.get("/api/v1/tasks", headers={"Authorization": f"Bearer {expired}"})
    assert expired_resp.status_code == 401
    assert expired_resp.json()["error"]["code"] == "TOKEN_INVALID"

    # 分享同一密钥但类型不对
    import jwt
    from datetime import datetime, timedelta, timezone

    now = datetime.now(timezone.utc)
    wrong_type = jwt.encode(
        {"sub": str(auth["user"]["id"]), "iat": int(now.timestamp()), "exp": int((now + timedelta(minutes=10)).timestamp()), "type": "refresh"},
        settings.jwt_secret,
        algorithm="HS256",
    )
    assert client.get("/api/v1/tasks", headers={"Authorization": f"Bearer {wrong_type}"}).status_code == 401


def test_cross_user_isolation(client):
    alice = register_user(client, "alice")
    bob = register_user(client, "bob")
    ah, bh = auth_headers(alice), auth_headers(bob)

    alice_lists = client.get("/api/v1/lists", headers=ah).json()
    alice_work = alice_lists[2]
    alice_inbox = alice_lists[0]
    alice_tag = client.post("/api/v1/tags", json={"name": "重要"}, headers=ah).json()
    alice_task = create_task(client, alice, title="Alice 的任务", list_id=alice_work["id"], tag_ids=[alice_tag["id"]])

    # 清单、标签互不可见
    bob_lists = client.get("/api/v1/lists", headers=bh).json()
    assert {item["id"] for item in bob_lists}.isdisjoint({item["id"] for item in alice_lists})
    assert client.get("/api/v1/tags", headers=bh).json() == []
    assert client.get("/api/v1/tasks", headers=bh).json()["total"] == 0
    assert client.get("/api/v1/tasks", headers=bh).json()["items"] == []

    # 访问他人任务/清单/标签均 404
    assert client.get(f"/api/v1/tasks/{alice_task['id']}", headers=bh).status_code == 404
    assert client.patch(f"/api/v1/tasks/{alice_task['id']}", json={"title": "x"}, headers=bh).status_code == 404
    assert client.delete(f"/api/v1/tasks/{alice_task['id']}", headers=bh).status_code == 404
    assert client.post(f"/api/v1/tasks/{alice_task['id']}/complete", headers=bh).status_code == 404
    assert client.post(f"/api/v1/tasks/{alice_task['id']}/uncomplete", headers=bh).status_code == 404
    assert client.patch(f"/api/v1/lists/{alice_work['id']}", json={"name": "x"}, headers=bh).status_code == 404
    assert client.delete(f"/api/v1/lists/{alice_work['id']}", headers=bh).status_code == 404
    assert client.patch(f"/api/v1/tags/{alice_tag['id']}", json={"name": "x"}, headers=bh).status_code == 404
    assert client.delete(f"/api/v1/tags/{alice_tag['id']}", headers=bh).status_code == 404

    # 不能绑定他人的清单或标签
    assert (
        client.post("/api/v1/tasks", json={"title": "x", "list_id": alice_work["id"]}, headers=bh).status_code
        == 404
    )
    assert (
        client.post("/api/v1/tasks", json={"title": "x", "tag_ids": [alice_tag["id"]]}, headers=bh).status_code
        == 404
    )
    bob_task = create_task(client, bob, title="Bob 的任务")
    assert (
        client.patch(f"/api/v1/tasks/{bob_task['id']}", json={"list_id": alice_inbox["id"]}, headers=bh).status_code
        == 404
    )
    assert (
        client.patch(f"/api/v1/tasks/{bob_task['id']}", json={"tag_ids": [alice_tag["id"]]}, headers=bh).status_code
        == 404
    )

    # 查询过滤参数也不能使用他人资源
    assert client.get(f"/api/v1/tasks?list_id={alice_work['id']}", headers=bh).status_code == 404
    assert client.get(f"/api/v1/tasks?tag_id={alice_tag['id']}", headers=bh).status_code == 404

    # Alice 数据未被影响
    still = client.get(f"/api/v1/tasks/{alice_task['id']}", headers=ah)
    assert still.status_code == 200 and still.json()["title"] == "Alice 的任务"
