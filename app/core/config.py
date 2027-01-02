"""核心配置：从项目根目录 config.ini 读取配置，环境变量优先级更高。"""
from __future__ import annotations

import configparser
from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import ValidationError, field_validator
from pydantic_settings import BaseSettings, PydanticBaseSettingsSource, SettingsConfigDict
from sqlalchemy.engine import URL

BASE_DIR = Path(__file__).resolve().parents[2]
CONFIG_FILE = BASE_DIR / "config.ini"
DEFAULT_DB_CHARSET = "utf8mb4"
DEFAULT_DB_PORT = 3306

# config.ini 中 (分节, 配置项) 到 Settings 字段的映射
_INI_FIELD_MAP: dict[tuple[str, str], str] = {
    ("app", "env"): "app_env",
    ("app", "host"): "app_host",
    ("app", "port"): "app_port",
    ("app", "cors_origins"): "cors_origins",
    ("database", "host"): "database_host",
    ("database", "port"): "database_port",
    ("database", "username"): "database_username",
    ("database", "password"): "database_password",
    ("database", "database"): "database_name",
    ("database", "charset"): "database_charset",
    # 兼容旧版整串连接串写法（可选，环境变量 DATABASE_URL 同样可覆盖）
    ("database", "url"): "database_url",
    # 集成测试库：库名必须以 _test 结尾；其余 test_* 项留空时沿用主库配置
    ("database", "test_database"): "test_database_name",
    ("database", "test_host"): "test_database_host",
    ("database", "test_port"): "test_database_port",
    ("database", "test_username"): "test_database_username",
    ("database", "test_password"): "test_database_password",
    ("database", "test_charset"): "test_database_charset",
    ("database", "test_url"): "test_database_url",
    ("security", "jwt_secret"): "jwt_secret",
    ("security", "access_token_minutes"): "access_token_minutes",
    ("security", "refresh_token_days"): "refresh_token_days",
    ("security", "allow_register"): "allow_register",
    ("logging", "level"): "log_level",
    ("logging", "file"): "log_file",
}


def build_database_url(
    *,
    host: str,
    port: int,
    username: str,
    password: str,
    database: str,
    charset: str = DEFAULT_DB_CHARSET,
) -> str:
    """按字段拼出 SQLAlchemy 的 MySQL 连接串，账号口令会自动转义。"""
    return URL.create(
        drivername="mysql+pymysql",
        username=username,
        password=password,
        host=host,
        port=port,
        database=database,
        query={"charset": charset or DEFAULT_DB_CHARSET},
    ).render_as_string(hide_password=False)


def read_ini_config(path: Path = CONFIG_FILE) -> dict[str, Any]:
    """读取 config.ini，文件不存在时返回空字典。"""
    if not path.is_file():
        return {}
    parser = configparser.ConfigParser(interpolation=None)
    parser.read(path, encoding="utf-8")
    values: dict[str, Any] = {}
    for (section, option), field_name in _INI_FIELD_MAP.items():
        if not parser.has_option(section, option):
            continue
        raw = parser.get(section, option).strip()
        if raw == "" and field_name != "cors_origins":
            continue
        values[field_name] = raw
    return values


class IniConfigSettingsSource(PydanticBaseSettingsSource):
    """把 config.ini 作为最低优先级配置源，环境变量可覆盖其中的配置。"""

    def __init__(self, settings_cls: type[BaseSettings], config_path: Path = CONFIG_FILE):
        super().__init__(settings_cls)
        self._values = read_ini_config(config_path)

    def get_field_value(self, field: Any, field_name: str) -> tuple[Any, str, bool]:
        return self._values.get(field_name), field_name, False

    def __call__(self) -> dict[str, Any]:
        return self._values


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        extra="ignore",
        case_sensitive=False,
    )

    app_env: str = "development"
    app_host: str = "127.0.0.1"
    app_port: int = 8000

    # 主数据库连接参数（对应 config.ini 的 [database]）
    database_host: str = "127.0.0.1"
    database_port: int = DEFAULT_DB_PORT
    database_username: str = "tanlist"
    database_password: str = "tanlist"
    database_name: str = "tanlist"
    database_charset: str = DEFAULT_DB_CHARSET
    # 可选：整串连接串覆盖（环境变量 DATABASE_URL），设置后忽略上面的分项参数
    database_url: str | None = None

    # 集成测试库：test_database_name 指定库名；其余项留空沿用主库
    test_database_name: str | None = None
    test_database_host: str | None = None
    test_database_port: int | None = None
    test_database_username: str | None = None
    test_database_password: str | None = None
    test_database_charset: str | None = None
    # 可选：测试库整串连接串覆盖（环境变量 TEST_DATABASE_URL）
    test_database_url: str | None = None

    jwt_secret: str
    access_token_minutes: int = 30
    refresh_token_days: int = 30
    allow_register: bool = True
    cors_origins: str = ""
    log_level: str = "INFO"
    log_file: str = "logs/tanlist.log"

    @field_validator("database_charset")
    @classmethod
    def _check_database_charset(cls, value: str) -> str:
        value = (value or "").strip()
        return value or DEFAULT_DB_CHARSET

    @field_validator("test_database_charset")
    @classmethod
    def _check_test_database_charset(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None

    @field_validator("jwt_secret")
    @classmethod
    def _check_jwt_secret(cls, value: str) -> str:
        if len(value) < 32:
            raise ValueError("JWT_SECRET 至少需要 32 个字符")
        return value

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        return (
            init_settings,
            env_settings,
            dotenv_settings,
            file_secret_settings,
            IniConfigSettingsSource(settings_cls),
        )

    @property
    def is_production(self) -> bool:
        return self.app_env.strip().lower() == "production"

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    @property
    def access_token_seconds(self) -> int:
        return self.access_token_minutes * 60

    @property
    def log_file_path(self) -> Path:
        path = Path(self.log_file)
        return path if path.is_absolute() else BASE_DIR / path

    @property
    def resolved_database_url(self) -> str:
        """主数据库实际使用的连接串，优先使用整串覆盖。"""
        if self.database_url:
            return self.database_url
        return build_database_url(
            host=self.database_host,
            port=self.database_port,
            username=self.database_username,
            password=self.database_password,
            database=self.database_name,
            charset=self.database_charset,
        )

    @property
    def resolved_test_database_url(self) -> str | None:
        """集成测试库连接串；未配置测试库时返回 None。"""
        if self.test_database_url:
            return self.test_database_url
        name = (self.test_database_name or "").strip()
        if not name:
            return None
        return build_database_url(
            host=(self.test_database_host or "").strip() or self.database_host,
            port=self.test_database_port or self.database_port,
            username=(self.test_database_username or "").strip() or self.database_username,
            password=(
                self.test_database_password
                if self.test_database_password is not None
                else self.database_password
            ),
            database=name,
            charset=(self.test_database_charset or "").strip() or self.database_charset,
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    try:
        return Settings()  # type: ignore[call-arg]
    except ValidationError as exc:
        missing = {str(error["loc"][0]) for error in exc.errors() if error["type"] == "missing"}
        if "jwt_secret" in missing and not CONFIG_FILE.is_file():
            raise RuntimeError(
                f"未找到配置文件 {CONFIG_FILE}。请先复制 config.ini.example 为 config.ini，"
                "并填写数据库连接与至少 32 个字符的 jwt_secret。"
            ) from exc
        raise
