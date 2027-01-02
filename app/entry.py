"""命令行入口：启动 API、执行数据库迁移、重置用户密码。

所有实际代码都位于 app/ 目录，项目根目录的 app.py 仅为启动脚本：
    python app.py                                  # 启动 API 服务
    python app.py migrate                          # 数据库迁移到最新版本
    python app.py reset-password <username>        # 重置用户密码
"""
from __future__ import annotations

import sys
from pathlib import Path

from app.core.config import BASE_DIR


def run_server() -> None:
    import uvicorn

    from app.core.config import get_settings
    from app.main import app

    settings = get_settings()
    uvicorn.run(app, host=settings.app_host, port=settings.app_port)


def run_migrations(revision: str = "head") -> None:
    from alembic import command
    from alembic.config import Config

    config = Config(str(BASE_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BASE_DIR / "app" / "migrations"))
    config.set_main_option("prepend_sys_path", str(BASE_DIR))
    command.upgrade(config, revision)


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    command = args[0] if args else "serve"

    if command in ("serve", "run"):
        run_server()
        return 0
    if command == "migrate":
        run_migrations()
        return 0
    if command == "reset-password":
        from app.cli import main as cli_main

        return cli_main(args[1:])

    print(
        "用法：python app.py [serve | migrate | reset-password <username>]",
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
