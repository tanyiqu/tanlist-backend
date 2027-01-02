# tanlist-backend 开发指引

完整设计以工作区根目录 `AGENTS.md` 为准，本文件只记录本仓库专属命令与约定。

- 运行/测试：见 `README.md`。启动命令 `python app.py`（使用本机 Python 3.13，暂不使用虚拟环境）。
- 目录约定：业务代码、迁移脚本与测试统一放在 `app/` 下，根目录 `app.py` 仅作为启动入口。
- 配置约定：本地配置写在根目录 `config.ini`（已忽略，不提交），模板为 `config.ini.example`。
- 修改接口契约、字段语义或枚举值前，必须先更新根目录 `AGENTS.md` 并在其变更记录中登记。
- 只实现 v1.0 范围；不提交 `config.ini`、日志、缓存或虚拟环境。
- 集成测试只能使用库名以 `_test` 结尾的测试库（`config.ini` 的 `[database] test_database` 或环境变量 `TEST_DATABASE_URL`），不得对正式库 `tanlist` 运行测试。
- 不修改 `deploy/` 样例中的占位域名与密钥占位符为真实凭据。
