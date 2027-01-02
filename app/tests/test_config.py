"""配置加载与数据库连接串拼接的单元测试。"""
from __future__ import annotations

from app.core.config import DEFAULT_DB_CHARSET, Settings, build_database_url, read_ini_config

_JWT = "unit-test-secret-key-0123456789abcdef0123456789abcdef"


def test_read_ini_config_supports_component_format(tmp_path):
    config_file = tmp_path / "config.ini"
    config_file.write_text(
        "[database]\n"
        "host = 10.0.0.5\n"
        "port = 3307\n"
        "username = app_user\n"
        "password = pass@word\n"
        "database = tanlist\n"
        "test_database =\n",
        encoding="utf-8",
    )
    values = read_ini_config(config_file)
    assert values["database_host"] == "10.0.0.5"
    assert values["database_port"] == "3307"
    assert values["database_username"] == "app_user"
    assert values["database_password"] == "pass@word"
    assert values["database_name"] == "tanlist"
    # 空值不写入，交给默认值处理
    assert "database_charset" not in values
    assert "test_database_name" not in values


def test_build_database_url_escapes_password_and_defaults_charset():
    url = build_database_url(
        host="127.0.0.1",
        port=3306,
        username="tanlist",
        password="p@ss:w/rd#1",
        database="tanlist",
        charset="",
    )
    assert url.startswith("mysql+pymysql://tanlist:p%40ss%3Aw%2Frd%231@127.0.0.1:3306/tanlist")
    assert url.endswith("?charset=utf8mb4")


def test_settings_resolves_database_url_from_components():
    settings = Settings(
        jwt_secret=_JWT,
        database_host="10.0.0.5",
        database_port=3307,
        database_username="app_user",
        database_password="secret",
        database_name="mydb",
        database_charset="",
    )
    assert settings.database_charset == DEFAULT_DB_CHARSET
    assert settings.resolved_database_url == (
        "mysql+pymysql://app_user:secret@10.0.0.5:3307/mydb?charset=utf8mb4"
    )


def test_settings_resolves_test_database_inheriting_primary():
    settings = Settings(
        jwt_secret=_JWT,
        database_host="127.0.0.1",
        database_port=3306,
        database_username="tanlist",
        database_password="secret",
        database_charset="utf8mb4",
        test_database_name="tanlist_test",
    )
    assert settings.resolved_test_database_url == (
        "mysql+pymysql://tanlist:secret@127.0.0.1:3306/tanlist_test?charset=utf8mb4"
    )
    assert Settings(jwt_secret=_JWT, test_database_name="").resolved_test_database_url is None
