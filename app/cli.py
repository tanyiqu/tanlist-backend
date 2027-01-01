"""管理员命令行工具：重置用户密码。

用法：
    python -m app.cli reset-password <username>

新密码只从环境变量 TANLIST_NEW_PASSWORD 读取，或在交互终端中通过隐藏输入读取，
不接受命令行参数，避免口令进入命令历史。
"""
from __future__ import annotations

import argparse
import getpass
import os
import sys

from sqlalchemy import select, update

from app.core.security import hash_password
from app.core.timeutil import utc_now
from app.db.session import SessionLocal
from app.models import RefreshToken, User


def _read_new_password() -> str:
    env_password = os.environ.get("TANLIST_NEW_PASSWORD")
    if env_password is not None:
        return env_password
    if not sys.stdin.isatty():
        print("错误：非交互环境请通过环境变量 TANLIST_NEW_PASSWORD 提供新密码", file=sys.stderr)
        raise SystemExit(2)
    first = getpass.getpass("请输入新密码（8-72 个字符）：")
    second = getpass.getpass("请再次输入新密码：")
    if first != second:
        print("错误：两次输入的密码不一致", file=sys.stderr)
        raise SystemExit(2)
    return first


def reset_password(username: str) -> int:
    password = _read_new_password()
    if not (8 <= len(password) <= 72):
        print("错误：密码长度需为 8-72 个字符", file=sys.stderr)
        return 2
    normalized = username.strip().lower()
    session = SessionLocal()
    try:
        user = session.scalar(select(User).where(User.username == normalized))
        if user is None:
            print(f"错误：用户 {normalized} 不存在", file=sys.stderr)
            return 1
        now = utc_now()
        user.password_hash = hash_password(password)
        user.updated_at = now
        session.execute(
            update(RefreshToken)
            .where(RefreshToken.user_id == user.id)
            .where(RefreshToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        session.commit()
        print(f"已重置用户 {normalized} 的密码，并吊销其全部刷新令牌。")
        return 0
    finally:
        session.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli", description="一曲清单管理命令")
    subparsers = parser.add_subparsers(dest="command", required=True)
    reset_parser = subparsers.add_parser("reset-password", help="重置指定用户密码")
    reset_parser.add_argument("username", help="要重置密码的用户名")
    args = parser.parse_args(argv)

    if args.command == "reset-password":
        return reset_password(args.username)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
