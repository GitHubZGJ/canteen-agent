# 膳见 · 校园食堂经营分析与决策助手

[![CI](https://github.com/GitHubZGJ/canteen-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/GitHubZGJ/canteen-agent/actions/workflows/ci.yml) · [下载 Windows 版 v1.0.2](https://github.com/GitHubZGJ/canteen-agent/releases/tag/v1.0.2)

食堂经理可以从一条滞销预警出发，查看菜品销量与毛利，回测备餐量，再把菜单调整建议交给人审批。执行后，系统保留前后两个窗口的经营指标、流转记录和可导出的周报。没有大模型密钥也能走完整条演示流程。

[Windows 桌面版](docs/desktop.md) · [交接与排查报告](docs/handover.md) · [安全审查](docs/security-review.md) · [代码清理记录](docs/unused-code.md) · [三分钟面试演示](docs/interview.md) · [架构与指标口径](docs/architecture.md) · [部署与备份](docs/deployment.md) · [桌面交付与回归](docs/benchmarks/desktop-1.0.2.json) · [Web 优化基线](docs/benchmarks/verification.json)

## Windows 桌面版 1.0.2

[下载安装程序](https://github.com/GitHubZGJ/canteen-agent/releases/download/v1.0.2/CanteenDesk-1.0.2-windows-x64-setup.exe) · [下载免安装 ZIP](https://github.com/GitHubZGJ/canteen-agent/releases/download/v1.0.2/CanteenDesk-1.0.2-windows-x64.zip) · [SHA-256 校验文件](https://github.com/GitHubZGJ/canteen-agent/releases/download/v1.0.2/SHA256SUMS.txt)

双击安装程序，或完整解压 ZIP 后打开 `CanteenDesk\膳见.exe`。首次启动默认进入“示例食堂”，无需登录、Docker 或模型密钥。点击“看经营指标”，按 Enter 即可演示。

**从旧版升级前，先在“设置 → 常规”分别备份工作区。** 完全退出旧版，安装 1.0.2 或将 ZIP 完整解压到新目录。首次进入工作区时会自动升级数据库。旧版模型连接若不符合新规则，仍可使用本地模式。[升级与数据核对](docs/desktop.md#升级到-102)

用 **Ctrl+K** 搜索功能和最近对话，**Ctrl+N** 新建会话，**Ctrl+B** 收起侧栏，**Ctrl+,** 打开设置。左上角切换到独立的“我的食堂”，从“数据管理”导入自己的菜品和订单。首次导入菜品时填写“归属食堂”，按有效行建立缺少的档口。

![膳见桌面版的对话入口和经营工具侧栏](docs/screenshots/desktop_home.png)

[使用、备份和本机构建](docs/desktop.md) · [原生窗口](desktop/host/DeskWindow.cs) · [桌面服务](desktop/server.py) · [成品验收](desktop/verify.py)

桌面版面向单个 Windows 账户，需要 .NET Framework 4.8 和系统 WebView2 运行时。主程序及安装包均未签名。请从 [GitHub Releases](https://github.com/GitHubZGJ/canteen-agent/releases/tag/v1.0.2) 下载程序，仓库的 Source code 压缩包仅含源码。多人协作可沿用下方的 Web 部署和角色权限。

在 1.0.0 上用同一安装目录的 6 个独立副本做 3 轮对照，预编译随包 Python 依赖后，从启动到可输入的中位耗时从 8.94 秒降到 5.25 秒，缩短 41.3%。测量包含首次复制示例库与自动检测开销。[启动原始样本及整机验收](docs/benchmarks/desktop.json)

## 能做什么

| 业务问题 | 可以现场验证的行为 |
| --- | --- |
| 哪些菜值得推广或调整？ | 按销量与毛利率划分四象限，结合 ABC 营收分层、连续滞销、浪费与评价分析。可追溯到单品趋势 |
| 明天应备多少份？ | 先用最近 7–28 天做历史回测，比较 Holt-Winters 与季节朴素基线，按安全系数给出备餐参考。训练与检验分开 |
| 谁决定调整菜单？ | 智能助手可调用 8 个工具。输入“帮我创建建议”会保存优化依据与待审批草稿，审批、执行与复盘由经理完成 |
| 如何复查结果？ | SSE 展示工具调用，历史记录保留状态和耗时。工单展示事件、前后指标与日期，周报注明数据来源并支持 Markdown 导出 |

**技术栈**　FastAPI、SQLAlchemy、Alembic、SQLite、pandas、statsmodels、Vue 3、TypeScript、Pinia、Element Plus、ECharts、Docker Compose、C# WinForms、WebView2、NSIS。版本见 [Python 约束](backend/constraints.txt)与 [npm 锁文件](frontend/package-lock.json)。

## Docker Desktop 快速演示

在仓库根目录打开新的 PowerShell 窗口。确认 Docker Desktop 运行且 8000、8080 端口空闲。首次构建需要访问镜像和依赖仓库。示例只向本机发布端口，使用独立项目 `canteen-demo`。若已存在同名项目，请先更换项目名。

```powershell
$key = New-Object byte[] 48
$rng = [Security.Cryptography.RandomNumberGenerator]::Create()
$rng.GetBytes($key)
$rng.Dispose()
$env:JWT_SECRET = [Convert]::ToBase64String($key)
$env:SEED_DEMO_USERS = 'true'
$env:CANTEEN_BIND_HOST = '127.0.0.1'
$env:BUSINESS_TIMEZONE = 'Asia/Shanghai'
$env:LLM_API_KEY = $env:LLM_BASE_URL = $env:LLM_MODEL = ''
$dc = @('compose','-p','canteen-demo','--env-file','.env.example','-f','docker-compose.yml')
docker @dc config --quiet
docker @dc up -d --build --wait
docker @dc ps
Invoke-RestMethod http://127.0.0.1:8000/api/health
```

**仅首次在空演示卷执行一次**，生成 180 天模拟数据。已有经营数据时脚本会拒绝重复生成。

```powershell
docker @dc exec -T backend python scripts/generate_data.py --days 180 --seed 42 --end-date 2026-11-06
```

打开[经营大屏](http://127.0.0.1:8080/dashboard)，使用 `admin` / `Admin@123` 登录。依次打开预测备餐、智能助手、建议工单和报告中心。接口契约见 [FastAPI 文档](http://127.0.0.1:8000/docs)。在同一窗口执行 `docker @dc down` 可停止演示并保留卷。换窗口重新生成密钥会使旧登录失效。

| 用途 | 演示账号 | 公开演示密码 |
| --- | --- | --- |
| 管理员 | admin | Admin@123 |
| 食堂经理 | manager | Manager@123 |
| 只读浏览 | viewer | Viewer@123 |

当前源码只在显式开启播种且用户表为空时创建演示账号。关闭开关并重启后，仍使用对应公开密码的预置账号及其旧会话将无法通过校验。正式环境保持 `SEED_DEMO_USERS=false`，用 [set_password.py](backend/scripts/set_password.py) 初始化管理员并轮换已有演示密码。真实模型、数据库迁移和恢复流程见[部署手册](docs/deployment.md)。

**Web 升级提示**　1.0.2 引入同源 HttpOnly Cookie 和持久化会话注销。请先备份数据库，再同步更新前后端并重新登录。非回环地址请通过同源 HTTPS 访问。下方计时来自此前的 Web 版优化对照。

## Web 版优化实测

使用种子 42 生成截至 2026-11-06 的 180 天模拟记录，共 2 个食堂、8 个档口、120 道菜、259,949 笔订单和 416,035 条明细。全菜单留出最后 14 天，360 条序列共 5,040 个点，350 条采用 Holt-Winters，10 条回退。在相同 350 条序列上，MAE 由 3.622 份降到 3.024 份，减少 **16.5%**，MAPE 从 57.62% 降到 48.47%。单次模拟留出无法证明真实经营收益。

下表采用本机 5 轮新旧版本交替测试，单位为毫秒。每格依次给出改造前中位数、改造后中位数和两者之比。每个场景、版本、轮次使用独立进程和临时库。每次浏览器操作使用新上下文。

| 操作 | 首次（各 5 次） | 重复（各 25 次） | 更新后首次（各 5 次） |
| --- | ---: | ---: | ---: |
| 单菜品 14 天回测含入库 | 815.66 → 224.73（3.63×） | 835.06 → 4.94（169.04×） | 793.57 → 81.94（9.68×） |
| 已登录后打开看板 | 2848.48 → 790.53（3.60×） | 2468.88 → 354.74（6.96×） | 2611.60 → 364.00（7.17×） |
| 登录至周报显示的完整流程 | 5473.24 → 1777.89（3.08×） | 4931.34 → 966.21（5.10×） | 4941.94 → 1201.94（4.11×） |

重复单菜品回测的中位耗时缩短到原来的约 1/169，另外八组均未达到 100 倍。即使命中缓存，每次也会新增独立运行和 42 个结果点。看板计时到金额和四个图表画布出现且加载遮罩消失。完整流程从登录请求开始，经过看板、API 回测与详情、规则助手 SSE，到周报标题在页面呈现。未计启动、数据生成与外部模型。

30 个独立进程共采集 210 个操作耗时。计时结束后按主键核对七张经营表，排除数据库自动生成的菜品创建时间。三个场景的末次指定业务输出也分别一致。旧版本由原始提交 `a4f0e51` 与基线差异还原。公开复测可使用文件树完全相同的 [`4b813f1`](https://github.com/GitHubZGJ/canteen-agent/commit/4b813f13aa777534eca78cbfb0b9734b3a949ef1)。

两项单独核对的成本与收益如下。

- 180 天模拟库首次生成各测 15 次，中位耗时从 17.03 秒变为 17.27 秒。交付版重建 365 天、606,335 单的独立单次观测为 46.972 秒。
- Docker 构建时预压缩 JS 和 CSS，Nginx 保留原文件供不接受 gzip 的浏览器使用。1.0.1 容器回归中 56 个文件的响应体合计减少 69.48%，解压后逐字节相同。上述浏览器计时使用本机临时服务，未计入这项传输优化。

[五轮原始样本与校验值](docs/benchmarks/workflows-paired.json) · [阶段耗时](docs/benchmarks/workflows-profile.json) · [生成和重建专项](docs/benchmarks/generation.json) · [基线还原与复测方法](docs/handover.md#构建与运行步骤) · [测量脚本](backend/scripts/benchmark_workflows.py)

## 本地开发与测试

1.0.2 在本机通过 246 项后端、11 项桌面服务、14 项 Node、54 项业务和 52 项 Edge 检查，另通过 12 组 Compose 验收、39 项安装包与原生窗口检查。种子 42 下，109 条属性测试合计通过 2,183 个有效生成样本。各层检查有重叠。升级与重启后，个人工作区的 13 张表逐行一致。[逐项结果与验证边界](docs/benchmarks/desktop-1.0.2.json)

本次使用 Python 3.12.3、Node.js 24.11.0 和 Edge。按[本地开发步骤](docs/deployment.md#方式二--本地开发)安装后，在仓库根目录执行以下命令。验收脚本使用临时数据库，关闭外部模型。性能测量请在其他测试结束后单独运行。

```powershell
$python = (Resolve-Path .\backend\.venv\Scripts\python.exe).Path
npm.cmd --prefix frontend test
npm.cmd --prefix frontend run build
& $python -X utf8 -m pytest desktop/test_server.py -q --hypothesis-seed=42
Push-Location backend
& $python -m ruff check app scripts tests alembic
& $python -X utf8 -m pytest tests -q --hypothesis-seed=42 --hypothesis-show-statistics --tb=short --durations=15 -W error::sqlalchemy.exc.SAWarning
& $python -X utf8 scripts/benchmark_workflows.py --acceptance
& $python -X utf8 scripts/verify_compose.py
& $python -X utf8 scripts/benchmark_workflows.py --samples 5
Pop-Location
```

## 更多画面

![Windows 桌面版经营大屏的指标、趋势、餐段、档口和时段热力图](docs/screenshots/desktop_dashboard.png)

| 智能助手与工具记录 | 工单流转与评估窗口 |
| --- | --- |
| ![规则助手查询经营指标](docs/screenshots/agent.png) | ![工单依据与闭环详情](docs/screenshots/suggestion_detail.png) |

<details>
<summary>查看手机看板、菜品分析、回测、菜单优化、工单与周报</summary>

<img src="docs/screenshots/dashboard_mobile.png" alt="390 像素宽度的经营大屏" width="300">

| 菜品分析 | 单菜品回测 |
| --- | --- |
| ![四象限和滞销预警](docs/screenshots/dishes_portfolio.png) | ![单菜历史回测](docs/screenshots/forecast.png) |
| **菜单优化** | **建议工单** |
| ![四项目标打分](docs/screenshots/optimization.png) | ![工单状态分列](docs/screenshots/suggestions.png) |

![经营周报](docs/screenshots/reports.png)

</details>

[项目范围](docs/project-plan.md) · [贡献指南](CONTRIBUTING.md) · [MIT 许可](LICENSE)
