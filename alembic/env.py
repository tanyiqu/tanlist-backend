"""Alembic 环境配置：数据库地址从环境变量或 backend 目录下的 .env 读取。"""
from __future__ import annotations

import os
from logging.config import fileConfig

from alembic import context
from dotenv import dotenv_values
from sqlalchemy import create_engine, pool
from sqlalchemy.engine import Connection

from app.db.base import Base
from app import models  # noqa: F401  确保所有模型已注册到 metadata

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _database_url() -> str:
    env_file = dotenv_values(".env")
    url = os.environ.get("DATABASE_URL") or env_file.get("DATABASE_URL")
    if not url:
        raise RuntimeError(
            "未配置 DATABASE_URL：请在 tanlist-backend 目录创建 .env（参考 .env.example），"
            "或通过环境变量提供。"
        )
    return url


def run_migrations_offline() -> None:
    context.configure(
        url=_database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = create_engine(_database_url(), poolclass=pool.NullPool)
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
