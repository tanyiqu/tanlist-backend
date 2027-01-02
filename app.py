"""TanList 后端启动脚本：在项目根目录执行 python app.py。"""
from __future__ import annotations

import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from app.entry import main

if __name__ == "__main__":
    raise SystemExit(main())
