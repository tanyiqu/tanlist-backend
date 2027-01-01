"""核心配置：环境变量读取与基础常量。"""
from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: str = "development"
    app_host: str = "127.0.0.1"
    app_port: int = 8000

    database_url: str = "mysql+pymysql://tanlist:tanlist@127.0.0.1:3306/tanlist?charset=utf8mb4"
    test_database_url: str | None = None

    jwt_secret: str
    access_token_minutes: int = 30
    refresh_token_days: int = 30
    allow_register: bool = True
    cors_origins: str = ""
    log_level: str = "INFO"
    log_file: str = "logs/tanlist.log"

    @field_validator("jwt_secret")
    @classmethod
    def _check_jwt_secret(cls, value: str) -> str:
        if len(value) < 32:
            raise ValueError("JWT_SECRET 至少需要 32 个字符")
        return value

    @property
    def is_production(self) -> bool:
        return self.app_env.strip().lower() == "production"

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    @property
    def access_token_seconds(self) -> int:
        return self.access_token_minutes * 60


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
