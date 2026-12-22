# 贡献指南

先按[部署手册](docs/deployment.md)准备 Python 3.12、前端依赖和一次性演示库。改动已有功能时，先写一个能在旧实现上失败的输入，修复后保留该输入，并扩展为可生成的性质或状态序列。

## 本地检查

以下 PowerShell 命令从仓库根目录执行。页面检查需要本机 Edge。`--acceptance` 在独立临时库中走完整业务流程，关闭外部模型。

```powershell
$python = (Resolve-Path .\backend\.venv\Scripts\python.exe).Path
npm.cmd --prefix frontend test
npm.cmd --prefix frontend run build
Push-Location backend
& $python -m ruff check app scripts tests alembic
& $python -X utf8 -m pytest tests -q --hypothesis-show-statistics
& $python -X utf8 scripts/scan_secrets.py
& $python -X utf8 scripts/audit_duplication.py
& $python -X utf8 scripts/benchmark_workflows.py --acceptance --screenshots ../.run/acceptance-ui
Pop-Location
```

改动桌面入口、打包脚本或复用的会话逻辑时，执行 `& $python -m pytest desktop\test_server.py -q --hypothesis-seed=42`，再按[桌面构建与验收](docs/desktop.md#从源码构建)在新目录打包，使用 `desktop\verify.py --installer` 验证独立解包、工作区、回测、导入导出和关窗。桌面测试只使用回环模拟模型。安装包、用户数据与运行时不进 Git。

修改 Dockerfile、反向代理或 Compose 时另跑 `.\backend\.venv\Scripts\python.exe backend/scripts/verify_compose.py`。性能测量单独执行，避免构建、测试或其他压力任务干扰。记录数据集、首次和更新后的观测、重复样本、业务校验值及测量边界。

## 代码约定

- API 负责输入、鉴权、响应，领域服务管理业务事务，分析函数接收数据并返回结果。修改金额、日期或餐段时核对 SQL、汇总视图和前端显示。
- 已部署的 SQLite 汇总、触发器和迁移按版本维护。改动口径需要升级步骤、真实旧布局测试和原始 SQL 对账。不要靠重建数据库让历史数据测试通过。
- 新增工具使用 `app/tools/business_tools.py` 注册，声明 Pydantic 模型和写权限。复用领域服务，覆盖非法参数、查看者拒绝、审计失败回滚、重复调用、模型中断。工具可创建草稿，不得审批或执行工单。
- 新增页面请求要考虑旧响应晚到、退出或跨标签换号、断流、失败重试和移动端滚动。公开截图只用模拟数据。
- 测试失败时在问题记录里写清输入、期望、实际结果和复现命令。日志移除令牌、密钥、真实评价和个人信息。

提交说明可使用 `feat`、`fix`、`docs`、`refactor`、`test`、`chore` 前缀。远端 CI 项目见 [ci.yml](.github/workflows/ci.yml)。
