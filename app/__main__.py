"""支持 python -m app 启动，与 python app.py 等价。"""
from app.entry import main

if __name__ == "__main__":
    raise SystemExit(main())
