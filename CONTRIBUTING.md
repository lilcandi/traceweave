# 贡献指南 / Contributing

感谢你愿意帮助改进 **蛛丝马迹 / TraceWeave**。

## 开发环境
- Python 3.10–3.12（推荐 3.12）；Windows 10/11 为主要目标平台
- 依赖：`pip install -r requirements.txt`；测试依赖：`pip install -r requirements-dev.txt`
- 启动：`python -m magent.ui`（源码模式）

## 提交前检查
1. `python -m pytest tests/ -q` 必须全绿
2. 新功能请附至少一个离线测试；涉及网络/爬虫的改动不要打真实网络（参考现有测试 fixture 风格）
3. 改动涉及 SQLite schema 时，必须同时验证「全新库」与「老库迁移」两条路径（`HANDOFF.md` 记录过 Schema 迁移事故）
4. 不要提交 `data/`、`*.db`、`browser_profile/`、`dist/`、`build/` 等运行时/构建产物

## 提交规范
- `feat(scope): 简述`、`fix(scope): 简述`、`docs(scope): 简述`
- 每个 PR 只做一件事；大改动请先开 Issue 讨论方案

## 行为准则
- 尊重第三方站点的 robots.txt / ToS；不实现绕过付费墙/登录墙/Cloudflare Turnstile 的功能
- 不加入遥测、账号、上传用户数据的功能
- 成人站点检索仅限成年用户；不展示露骨宣传物料

## 安全报告
请通过 GitHub Security Advisory 私下报告，不要公开 Issue。
