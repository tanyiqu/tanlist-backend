# tanlist-backend

「一曲清单」（TanList）后端服务：Python 3.13 + FastAPI + SQLAlchemy 2 + Alembic + MySQL 5.7，为 Web 与安卓客户端提供同一套 REST API。完整产品与接口设计以工作区根目录 `AGENTS.md` 为准，本仓库只实现 v1.0 范围。

## 目录结构

```
app/
  main.py              # create_app / 请求日志 / CORS / /healthz /readyz
  cli.py               # python -m app.cli reset-password <username>
  core/                # 配置、统一错误、时区工具、密码与 JWT
  db/                  # 引擎与会话
  models/entities.py   # ORM 模型
  api/v1/              # auth / users / lists / tags / tasks / overview
  services/            # 业务规则：重复推进、认证、清单、标签、任务、统计
alembic/               # 数据库迁移脚本
tests/                 # pytest 单元与接口测试
deploy/                # Nginx / systemd / 备份样例
.env.example           # 环境变量样例（占位符）
```

## 运行环境

- Python 3.13
- MySQL 5.7（数据库、账号需事先由管理员创建，后端不负责建库与建账号）
- 依赖见 `requirements.txt`、`requirements-dev.txt`

## 本地启动

```bash
# 1. 虚拟环境与依赖
python -m venv .venv
.venv/Scripts/activate          # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt

# 2. 准备配置：复制 .env.example 为 .env，并填入真实数据库口令与 JWT_SECRET
cp .env.example .env

# 3. 执行数据库迁移（幂等，可重复执行）
python -m alembic upgrade head

# 4. 启动 API（只监听本机回环地址）
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

- 健康检查：`curl http://127.0.0.1:8000/healthz`、`curl http://127.0.0.1:8000/readyz`
- 开发环境接口文档：`http://127.0.0.1:8000/docs`（`APP_ENV=production` 时自动关闭）
- 接口前缀：`/api/v1`

## 环境变量（完整说明见 `.env.example` 与根目录 `AGENTS.md` 第 7.3 节）

| 变量 | 说明 |
| --- | --- |
| `APP_ENV` | `development` 或 `production`；production 关闭 `/docs`、`/redoc`、`/openapi.json` |
| `APP_HOST` / `APP_PORT` | 默认 `127.0.0.1` / `8000`，只监听回环 |
| `DATABASE_URL` | `mysql+pymysql://tanlist:<DB_PASSWORD>@127.0.0.1:3306/tanlist?charset=utf8mb4` |
| `TEST_DATABASE_URL` | 可选；集成测试专用，库名必须以 `_test` 结尾，未设置时跳过集成测试 |
| `JWT_SECRET` | 至少 32 字符的随机串，不得与数据库口令相同 |
| `ACCESS_TOKEN_MINUTES` / `REFRESH_TOKEN_DAYS` | 默认 30 分钟 / 30 天 |
| `ALLOW_REGISTER` | 上线并注册完账号后改为 `false` 并重启 API |
| `CORS_ORIGINS` | 逗号分隔的开发来源；生产同源部署可留空 |
| `LOG_LEVEL` / `LOG_FILE` | 日志级别与文件路径，按天轮转保留 14 天 |

`.env` 只放在本机或服务器上，绝不提交到 Git。数据库口令只写在 `.env` 中。

## 数据库迁移

```bash
python -m alembic upgrade head      # 升级到最新
python -m alembic downgrade base    # 回退（仅用于开发验证）
python -m alembic current
```

## 重置用户密码

不提供找回密码。忘记密码时由服务器管理员执行：

```bash
# 推荐：通过环境变量传入新密码，不进入命令历史
TANLIST_NEW_PASSWORD='新密码' python -m app.cli reset-password <username>

# 或在交互式终端下由脚本提示输入（不会回显）
python -m app.cli reset-password <username>
```

重置成功后会同时吊销该用户的全部刷新令牌。

## 自动化测试

```bash
# 仅单元测试（不需要数据库，集成用例自动跳过）
pytest

# 接口集成测试需要设置 TEST_DATABASE_URL（库名必须以 _test 结尾，绝不能指向正式库 tanlist）
TEST_DATABASE_URL='mysql+pymysql://tanlist:<DB_PASSWORD>@127.0.0.1:3306/tanlist_test?charset=utf8mb4' pytest
```

若本机 3306 上的 MySQL 账号没有建库/授权权限，可另起一个隔离的 MySQL 5.7 实例（例如端口 3307），在其中创建 `tanlist_test` 库与 `tanlist` 账号后再运行集成测试。本次交付验证即在 3307 隔离实例上完成（79 项测试通过，Alembic 升级/回退/再升级通过）。

## 部署

`deploy/` 提供三份样例：

- `deploy/nginx.conf.example`：80 跳转 443、同域托管 Web `dist/` 与反代 `/api/`、`/api/v1/auth/` 限流、安全响应头与 CSP、哈希资源长缓存、`index.html` 不缓存、`try_files $uri $uri/ /index.html`。
- `deploy/tanlist-api.service.example`：systemd 托管，`ExecStartPre` 执行 Alembic 升级，Uvicorn 监听 `127.0.0.1:8000`、`--proxy-headers --forwarded-allow-ips=127.0.0.1 --workers 2`、`Restart=always`。
- `deploy/backup-tanlist.sh.example`：`mysqldump --single-transaction --routines --triggers` 按日备份、`600` 权限、保留 14 天，口令放在权限 `600` 的选项文件里而不是命令行。

建议上线顺序：配置数据库与 `.env` → `alembic upgrade head` → 启动并检查 API（`/healthz`、`/readyz`）→ 构建并部署 Web `dist/` 到 Nginx `root` → 配置 Nginx 与 HTTPS → 用 Web/安卓注册首个账号 → 将 `ALLOW_REGISTER` 改为 `false` 并重启 API → 验证注册已返回 403 `REGISTRATION_DISABLED`、外部无法连接 3306/8000。

## 约定与限制（v1.0）

- 所有日期时间字段使用 ISO 8601 UTC（毫秒精度，如 `2027-01-02T01:00:00.000Z`），业务日期归属按 Asia/Shanghai 自然日计算；全天任务的 `due_at` 为本地 00:00 对应的 UTC 时刻（前一天 `16:00:00.000Z`）。
- 统一错误响应：`{"error": {"code": "...", "message": "...", "details": [...]}}`，`message` 为简体中文。
- 服务端只保存提醒偏移 `reminder_minutes_before`，不负责推送；提醒由安卓本地闹钟与 Web 页面内提醒完成。
- 重复任务完成后直接推进到下一次并写入 `task_completions`，需携带 `Idempotency-Key` 请求头；重复任务不支持取消完成（409 `RECURRING_UNCOMPLETE_UNSUPPORTED`）。
- 删除任务为软删除，v1.0 不提供恢复入口；删除普通清单会把其下全部任务（含已软删除任务）迁入收集箱。
- 不实现笔记、习惯、番茄钟、富文本、附件、服务端推送、协作、回收站、导出、深色模式等（见根目录 `AGENTS.md` 第 3.2 节）。
