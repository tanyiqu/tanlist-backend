# tanlist-backend

「一曲清单」（TanList）后端服务，基于 Python 3.13、FastAPI、SQLAlchemy 2、Alembic 和 MySQL 5.7 构建，为 Web 端与安卓客户端提供统一的 REST API。产品范围与完整接口设计以工作区根目录 `AGENTS.md` 为准，本仓库实现 v1.0 功能。

## 技术栈

- Python 3.13（直接使用本机系统环境，暂不使用虚拟环境）
- FastAPI + Uvicorn
- SQLAlchemy 2 + PyMySQL
- Alembic 数据库迁移
- Pydantic Settings 配置管理
- pwdlib（Argon2id 密码哈希）与 PyJWT
- pytest + httpx 自动化测试

## 目录结构

```text
tanlist-backend/
├── app.py                         # 启动入口：python app.py
├── alembic.ini                    # Alembic 配置，脚本目录指向 app/migrations
├── config.ini                     # 本地实际配置（已忽略，不提交）
├── config.ini.example             # 配置文件模板
├── requirements.txt               # 运行依赖
├── requirements-dev.txt           # 测试依赖
├── deploy/
│   ├── nginx.conf.example         # Nginx 反向代理与静态资源样例
│   ├── tanlist-api.service.example# systemd 服务样例
│   └── backup-tanlist.sh.example  # MySQL 备份脚本样例
└── app/                           # 全部业务代码
    ├── __init__.py
    ├── __main__.py                # 支持 python -m app 启动
    ├── entry.py                   # 命令行入口分发：启动/迁移/重置密码
    ├── main.py                    # create_app、请求日志、CORS、健康检查
    ├── cli.py                     # 重置用户密码
    ├── api/
    │   ├── deps.py                # 登录态与数据库会话依赖
    │   └── v1/                    # auth/users/lists/tags/tasks/overview 路由
    ├── core/
    │   ├── config.py              # config.ini 与环境变量配置加载
    │   ├── errors.py              # 统一错误响应
    │   ├── security.py            # 密码哈希与 JWT
    │   └── timeutil.py            # UTC 与 Asia/Shanghai 时间换算
    ├── db/
    │   ├── base.py                # 声明基类
    │   └── session.py             # 引擎、会话与依赖
    ├── models/
    │   └── entities.py            # ORM 实体
    ├── schemas/
    │   └── common.py              # Pydantic 响应结构
    ├── services/                  # 认证、清单、标签、任务、重复规则、统计
    ├── migrations/                # Alembic 迁移脚本与版本文件
    └── tests/                     # pytest 单元测试与接口集成测试
```

除根目录的 `app.py` 启动脚本外，其余 Python 代码、数据库迁移脚本和测试全部位于 `app/` 目录下。

## 环境要求

- Python 3.13（本机已安装依赖）
- MySQL 5.7，需提前创建数据库 `tanlist` 与账号 `tanlist`
- 不需要创建或激活虚拟环境

## 快速开始

1. 安装依赖到系统 Python：

```bash
python -m pip install -r requirements.txt -r requirements-dev.txt
```

2. 准备配置文件，将 `config.ini.example` 复制为 `config.ini`，并填写数据库口令与 `jwt_secret`：

```bash
# Windows
copy config.ini.example config.ini

# Linux / macOS
cp config.ini.example config.ini
```

3. 执行数据库迁移：

```bash
python app.py migrate
```

4. 启动 API 服务：

```bash
python app.py
```

服务默认监听 `127.0.0.1:8000`，实际主机和端口读取 `config.ini` 的 `[app]` 配置。

常用地址：

- 服务状态：`http://127.0.0.1:8000/`（返回服务名称、版本、服务状态、数据库状态与当前 UTC 时间；数据库不可用时返回 503）
- 健康检查：`http://127.0.0.1:8000/healthz`
- 数据库就绪检查：`http://127.0.0.1:8000/readyz`
- 开发环境接口文档：`http://127.0.0.1:8000/docs`
- 接口前缀：`/api/v1`

当 `[app] env = production` 时，`/docs`、`/redoc`、`/openapi.json` 会自动关闭。

## 配置文件

实际配置写在项目根目录的 `config.ini`，该文件已加入 `.gitignore`，不会被提交；仓库只保留 `config.ini.example`。环境变量优先级高于 `config.ini`，可用于测试或临时覆盖。

```ini
[app]
env = development
host = 127.0.0.1
port = 8000
cors_origins = http://localhost:5173

[database]
host = 127.0.0.1
port = 3306
username = tanlist
password = <DB_PASSWORD>
database = tanlist
charset = utf8mb4
test_database =

[security]
jwt_secret = replace-with-a-long-random-secret-at-least-32-characters
access_token_minutes = 30
refresh_token_days = 30
allow_register = true

[logging]
level = INFO
file = logs/tanlist.log
```

配置说明：

| 配置节 | 配置项 | 说明 |
| --- | --- | --- |
| `[app]` | `env` | `development` 开放接口文档，`production` 关闭接口文档 |
| `[app]` | `host` / `port` | 监听地址与端口，默认 `127.0.0.1` / `8000` |
| `[app]` | `cors_origins` | 允许跨域的来源，多个用英文逗号分隔；同源部署可留空 |
| `[database]` | `host` / `port` | 数据库地址与端口，默认 `127.0.0.1` / `3306` |
| `[database]` | `username` / `password` | 数据库账号与口令 |
| `[database]` | `database` | 数据库名，默认 `tanlist` |
| `[database]` | `charset` | 连接字符集，默认 `utf8mb4` |
| `[database]` | `test_database` | 集成测试数据库名，必须以 `_test` 结尾；留空时跳过集成测试 |
| `[database]` | `test_host` / `test_port` / `test_username` / `test_password` / `test_charset` | 可选，测试库连接信息，留空时沿用主库配置 |
| `[security]` | `jwt_secret` | 至少 32 个字符的随机字符串，不得与数据库口令相同 |
| `[security]` | `access_token_minutes` | 访问令牌有效分钟数，默认 30 |
| `[security]` | `refresh_token_days` | 刷新令牌有效天数，默认 30 |
| `[security]` | `allow_register` | 是否开放注册；上线并注册完账号后改为 `false` 并重启 |
| `[logging]` | `level` | 日志级别，默认 `INFO` |
| `[logging]` | `file` | 日志文件路径，相对路径以项目根目录为基准，按天轮转保留 14 天 |

对应的环境变量名为：`APP_ENV`、`APP_HOST`、`APP_PORT`、`CORS_ORIGINS`、`DATABASE_HOST`、`DATABASE_PORT`、`DATABASE_USERNAME`、`DATABASE_PASSWORD`、`DATABASE_NAME`、`DATABASE_CHARSET`、`DATABASE_URL`、`TEST_DATABASE_NAME`、`TEST_DATABASE_URL`、`JWT_SECRET`、`ACCESS_TOKEN_MINUTES`、`REFRESH_TOKEN_DAYS`、`ALLOW_REGISTER`、`LOG_LEVEL`、`LOG_FILE`。其中 `DATABASE_URL` 与 `TEST_DATABASE_URL` 为可选的整串连接串覆盖（兼容旧部署），设置后优先于分项参数。

## 演示数据

空库完成迁移后，可执行演示数据脚本写入一组示例内容，便于直接体验 Web 与安卓端：

```bash
python scripts/seed_demo.py
```

- 脚本通过 `/api/v1` 接口创建账号 `demo`（密码 `demo123456`，显示名称 `演示用户`），自动获得`收集箱`、`个人`、`工作`三个默认清单。
- 额外创建`学习`、`健康`两个清单，`重要`、`工作`、`学习`、`生活`、`阅读`五个标签，以及覆盖今天以前、今天、明天、本周、本月、未安排、已完成和三种重复规则的示例任务。
- 示例任务日期按运行当天的 Asia/Shanghai 自然日相对计算；若 `demo` 账号已存在则直接退出，不会重复写入或覆盖数据。

## 启动与命令行

| 命令 | 说明 |
| --- | --- |
| `python app.py` | 启动 API 服务（等价于 `python app.py serve`） |
| `python app.py migrate` | 执行数据库迁移到最新版本 |
| `python app.py reset-password <username>` | 重置指定用户密码并吊销其全部刷新令牌 |
| `python -m app` | 与 `python app.py` 等价 |
| `python -m app.cli reset-password <username>` | 直接调用重置密码 CLI |

## 数据库迁移

```bash
python app.py migrate              # 升级到最新版本
python -m alembic upgrade head     # 等价命令
python -m alembic downgrade base   # 回退到初始状态（仅用于开发验证）
python -m alembic current          # 查看当前版本
```

迁移脚本位于 `app/migrations/versions/`，数据库连接信息从 `config.ini` 或环境变量读取。

## 重置用户密码

不提供找回密码功能。管理员可执行：

```bash
# 推荐：通过环境变量传入新密码，避免进入命令历史
TANLIST_NEW_PASSWORD='新密码' python app.py reset-password <username>

# 或在交互式终端下按提示输入（不会回显）
python app.py reset-password <username>
```

重置成功后该用户的所有刷新令牌会立即吊销。

## 自动化测试

```bash
python -m pytest
```

- 未配置合法测试库时，单元测试会运行，接口集成测试自动跳过。
- 如需运行集成测试，在 `config.ini` 的 `[database] test_database` 中填写名称以 `_test` 结尾的数据库（例如 `tanlist_test`，连接信息默认沿用主库），或通过环境变量 `TEST_DATABASE_URL` 提供整串连接串；测试会清空该库的业务表，绝不能指向正式库 `tanlist`。
- 若本机 3306 端口的 MySQL 账号没有建库权限，可另起隔离的 MySQL 5.7 实例，在其中创建 `tanlist_test` 数据库与账号后再执行测试。

## API 概览

所有业务接口以 `/api/v1` 为前缀，日期时间字段统一使用 ISO 8601 UTC（毫秒精度），业务日期按 Asia/Shanghai 自然日计算。

| 模块 | 主要接口 |
| --- | --- |
| 认证 `auth` | `POST /auth/register`、`POST /auth/login`、`POST /auth/refresh`、`POST /auth/logout` |
| 用户 `users` | `GET /users/me`、`PATCH /users/me`、`POST /users/me/password` |
| 清单 `lists` | `GET /lists`、`POST /lists`、`PATCH /lists/{id}`、`DELETE /lists/{id}` |
| 标签 `tags` | `GET /tags`、`POST /tags`、`PATCH /tags/{id}`、`DELETE /tags/{id}` |
| 任务 `tasks` | `GET /tasks`、`POST /tasks`、`GET /tasks/{id}`、`PATCH /tasks/{id}`、`DELETE /tasks/{id}`、`POST /tasks/{id}/complete`、`POST /tasks/{id}/uncomplete` |
| 统计 `overview` | `GET /overview` |
| 健康检查 | `GET /`、`GET /healthz`、`GET /readyz` |

错误响应统一为：

```json
{"error": {"code": "ERROR_CODE", "message": "中文错误提示", "details": []}}
```

## 部署

`deploy/` 目录提供三份部署样例：

- `deploy/nginx.conf.example`：HTTP 跳转 HTTPS、托管 Web 构建产物、反向代理 `/api/`、认证接口限流、安全响应头与 CSP。
- `deploy/tanlist-api.service.example`：systemd 托管服务，启动前执行 `python app.py migrate`，随后通过 `python app.py` 启动后端。
- `deploy/backup-tanlist.sh.example`：使用 `mysqldump --single-transaction --routines --triggers` 按日备份，文件权限 600，保留 14 天。

上线前需将 `config.ini` 放置到部署目录并设置权限为 600，将 `[app] env` 改为 `production`，注册完首个账号后将 `allow_register` 改为 `false` 并重启服务。公网仅开放 Nginx 的 80/443，MySQL 与后端进程只监听本机回环地址。

## 开发约定与限制（v1.0）

- 服务端只保存提醒偏移 `reminder_minutes_before`，不负责推送；提醒由安卓本地闹钟和 Web 页面内提醒完成。
- 重复任务完成后直接推进到下一次并写入 `task_completions`，需携带 `Idempotency-Key` 请求头；重复任务不支持取消完成，返回 409 `RECURRING_UNCOMPLETE_UNSUPPORTED`。
- 删除任务为软删除，v1.0 不提供恢复入口；删除普通清单会把其下全部任务（含已软删除任务）迁入收集箱。
- 不实现独立笔记、习惯打卡、番茄钟、富文本、图片附件、服务端推送、多端协作、回收站、导入导出与深色模式，详见根目录 `AGENTS.md` 第 3.2 节。
- 修改接口契约、字段语义或枚举值前，必须先更新根目录 `AGENTS.md` 并在变更记录中登记。
