# 校园食堂经营分析与决策助手 · 项目交接报告

> 本文记录 v1.0.1 发布快照。历史统计、文件行号和性能数据请对照[该版本的原始报告](https://github.com/GitHubZGJ/canteen-agent/blob/869a44b375dcd486ef1cd355191461f3647b0c1c/docs/handover.md)。v1.0.2 的变更见[安全审查](security-review.md)、[代码清理记录](unused-code.md)和[桌面发布与升级验收](benchmarks/desktop-1.0.2.json)。

复核日期为 2026-12-20 至 2026-12-22（UTC）。桌面交付与新增回归见[1.0.1 验收](benchmarks/desktop-1.0.1.json)，早期 Web 优化与依赖检查见[原始验收](benchmarks/verification.json)。范围是 `canteen-agent` 的 [v1.0.1](https://github.com/GitHubZGJ/canteen-agent/releases/tag/v1.0.1) 源码与发布记录。代码证据按本次扫描的物理行号定位。原始本地提交 `a4f0e51` 与 GitHub 上的 [`4b813f1`](https://github.com/GitHubZGJ/canteen-agent/commit/4b813f13aa777534eca78cbfb0b9734b3a949ef1) 具有相同的 Git 文件树，复测使用公开提交。改造前实际工作树还包含一份[可重放差异](benchmarks/before-refactor.patch)。[docs/benchmarks/verification.json:6](benchmarks/verification.json#L6) · [docs/benchmarks/desktop-1.0.1.json:491](benchmarks/desktop-1.0.1.json#L491)

## 项目概览

**项目已在本机跑通完整演示流程。** 项目面向食堂经理，把订单、菜品、评价和浪费记录汇总为经营指标，用历史回测辅助备餐，用多目标打分生成菜单调整建议。助手只能创建待审批草稿，经理负责审批、执行和复盘。报告可导出 Markdown。[frontend/src/router/index.ts:15](../frontend/src/router/index.ts#L15) · [backend/app/tools/business_tools.py:107](../backend/app/tools/business_tools.py#L107) · [backend/app/services/suggestion_service.py:28](../backend/app/services/suggestion_service.py#L28) · [frontend/src/views/ReportsView.vue:29](../frontend/src/views/ReportsView.vue#L29)

| 接手时最关心的事项 | 本次验证结果 |
| --- | --- |
| 跑起来需要什么 | 可从 [GitHub Releases](https://github.com/GitHubZGJ/canteen-agent/releases/tag/v1.0.1) 下载 Windows x64 安装包或 ZIP。免安装版请完整解压后运行 `CanteenDesk\膳见.exe`。需要 WebView2 和 .NET Framework，示例经营数据与 Python 已随包提供。Web 版可选 Docker 或 Python 3.12 与 Node 环境，需配置签名密钥。两种入口均可使用离线规则。[docs/benchmarks/desktop-1.0.1.json:13](benchmarks/desktop-1.0.1.json#L13) · [desktop/build.py:134](../desktop/build.py#L134) · [backend/app/core/config.py:44](../backend/app/core/config.py#L44) |
| 业务规模 | 180 天模拟数据，2 个食堂、8 个档口、120 道菜、259,949 笔订单、416,035 条明细、21,091 条评价、21,600 条浪费记录。[docs/benchmarks/verification.json:635](benchmarks/verification.json#L635) |
| 是否做过端到端验证 | 208 项后端测试、8 项桌面服务测试、11 项 Node 测试、54 项业务检查、49 项 Edge 检查和 10 组 Compose 验收通过。38 项安装包与原生窗口检查通过，解出的 7,329 个文件与构建目录一致，实跑原生窗口、三种另存为、跨工作区隔离和重启恢复。各层有重叠。[docs/benchmarks/desktop-1.0.1.json:65](benchmarks/desktop-1.0.1.json#L65) · [docs/benchmarks/desktop-1.0.1.json:181](benchmarks/desktop-1.0.1.json#L181) · [docs/benchmarks/desktop-1.0.1.json:221](benchmarks/desktop-1.0.1.json#L221) |
| 最有把握的简历数据 | 桌面接入前 Web 版的单菜品 14 天重复回测含入库，5 轮配对、每版 25 次重复操作的中位耗时为 835.06 → 4.94 ms，约 **169.04 倍**。九组对照只有这一组达到 100 倍。[docs/benchmarks/workflows-paired.json:28](benchmarks/workflows-paired.json#L28) · [backend/scripts/benchmark_workflows.py:179](../backend/scripts/benchmark_workflows.py#L179) |
| 优先处理什么 | 演示前保留隔离库和回环端口。接入真实数据前先解决公开演示账号、备份恢复、成本快照与效果评估口径。多实例共享限流和会话互斥待确认。[backend/app/services/seed.py:11](../backend/app/services/seed.py#L11) · [backend/app/services/auth_service.py:20](../backend/app/services/auth_service.py#L20) · [backend/app/api/modules/agent.py:27](../backend/app/api/modules/agent.py#L27) · [backend/app/services/dashboard_service.py:22](../backend/app/services/dashboard_service.py#L22) |
| 升级时要做什么 | 先分别备份各工作区。新版保留旧工单的状态和事件，缺少数据集标识的历史工单只能查看。已保存的误录年份须通过“更正订单时间”处理，旧的重复评价和错误回测不会自动重写。[操作说明](desktop.md#从-100-升级) · [docs/benchmarks/desktop-1.0.1.json:248](benchmarks/desktop-1.0.1.json#L248) · [backend/tests/test_dataset_integrity.py:184](../backend/tests/test_dataset_integrity.py#L184) |

**阅读顺序**　[关键发现](#关键发现) → [改进建议](#改进建议) → [构建与运行步骤](#构建与运行步骤)。另附[三分钟演示与简历措辞](interview.md)、[Windows 桌面手册](desktop.md)、[桌面截图](screenshots/desktop_home.png)、[Web 看板](screenshots/dashboard.png)、[手机截图](screenshots/dashboard_mobile.png)和[验收原始数字](benchmarks/verification.json)。

## 目录结构摘要

以 `git ls-files --cached --others --exclude-standard -z` 和 `rg --files --hidden` 交叉检查，按同一排除范围双向差集均为 0。下表和树排除本报告，避免自引用改变报告自身大小。共 **244 个文件、33 个子目录、2,570,262 字节**，其中 231 个文本文件占 1,245,570 字节，13 张验收截图只统计路径与大小。目录统计仅含有入选文件的目录。

未遍历 Git 对象、虚拟环境、`node_modules`、`dist`、`.run` 运行产物、数据库、日志和大缓存。私有 `.env` 排除在清单外，密钥检查仅在本机匹配指定配置值，未复制到报告。验收数字单独从本次测试输出提取。[.gitignore:6](../.gitignore#L6) · [backend/scripts/scan_secrets.py:21](../backend/scripts/scan_secrets.py#L21) · [backend/scripts/scan_secrets.py:27](../backend/scripts/scan_secrets.py#L27)

在 [首次发布检查](https://github.com/GitHubZGJ/canteen-agent/actions/runs/51006278951) 中，Gitleaks 8.24.3 把 Alembic 的公开迁移编号识别为凭据。迁移定义与下一版的前置版本均可核对这个值。仅登记该提交、文件、规则和行号的误报指纹。复扫公开主分支的完整历史后无其他命中，在隔离仓库将同一行提交为新版本仍可触发告警。[backend/app/core/migrations.py:12](../backend/app/core/migrations.py#L12) · [backend/alembic/versions/b9c4a7615d02_analytics_revision.py:5](../backend/alembic/versions/b9c4a7615d02_analytics_revision.py#L5) · [backend/alembic/versions/cc78b80e114e_snapshot_forecast_actuals.py:7](../backend/alembic/versions/cc78b80e114e_snapshot_forecast_actuals.py#L7) · [.gitleaksignore:3](../.gitleaksignore#L3)

| 区域 | 文件 | 字节 |
| --- | ---: | ---: |
| backend | 134 | 492,625 |
| frontend | 61 | 349,354 |
| docs | 30 | 1,632,120 |
| desktop | 10 | 76,505 |
| 根目录直属文件 | 8 | 17,787 |
| .github | 1 | 1,871 |

- `backend/app` 放置 HTTP 路由、账号和数据库基础设施、模型、输入约束、分析计算、领域服务、工具和智能体。`backend/alembic/versions` 内有 10 个迁移版本。[backend/app/api/__init__.py:13](../backend/app/api/__init__.py#L13) · [backend/app/core/migrations.py:17](../backend/app/core/migrations.py#L17) · [docs/benchmarks/desktop-1.0.1.json:169](benchmarks/desktop-1.0.1.json#L169)
- `backend/scripts` 放置生成、改密、开发进程管理、四阶段验收、Docker 验收、模型探测、性能和质量检查。`backend/tests` 含 24 个 `test_*.py` 模块、夹具和共享样本工厂。[backend/scripts/benchmark_workflows.py:78](../backend/scripts/benchmark_workflows.py#L78) · [backend/tests/conftest.py:43](../backend/tests/conftest.py#L43) · [backend/tests/factories.py:10](../backend/tests/factories.py#L10) · [docs/benchmarks/desktop-1.0.1.json:170](benchmarks/desktop-1.0.1.json#L170)
- `desktop` 包含 C# 原生宿主、嵌入式 Python 服务、安装脚本、图标与验收工具。`frontend/src/desktop` 提供工作区、对话页及设置。[desktop/host/Program.cs:28](../desktop/host/Program.cs#L28) · [desktop/server.py:205](../desktop/server.py#L205) · [desktop/verify.py:220](../desktop/verify.py#L220)
- `frontend/src` 包含登录页、8 个业务页、布局、状态、请求与绘图组件。`frontend/scripts` 包含 Node 测试、浏览器检查和计时驱动。[frontend/src/router/index.ts:11](../frontend/src/router/index.ts#L11) · [frontend/package.json:6](../frontend/package.json#L6) · [frontend/scripts/measure_flow.mjs:11](../frontend/scripts/measure_flow.mjs#L11)
- `docs` 包含架构、部署、验收、基准数据、演示说明和截图。根目录提供 Compose、环境示例、协作指南、MIT 许可证与 CI 配置。[docker-compose.yml:1](../docker-compose.yml#L1) · [.github/workflows/ci.yml:8](../.github/workflows/ci.yml#L8) · [LICENSE:1](../LICENSE#L1)

<details>
<summary>按语言与文件类型查看数量和字节</summary>

| 类型 | 文件 | 字节 |
| --- | ---: | ---: |
| Python | 127 | 533,278 |
| TypeScript | 23 | 37,257 |
| Vue 单文件组件 | 21 | 132,515 |
| JSON 与锁文件 | 14 | 287,091 |
| PNG（只计元数据） | 13 | 1,324,692 |
| JavaScript 模块 | 8 | 56,604 |
| Markdown | 7 | 66,907 |
| C# | 5 | 28,745 |
| 环境示例与 Git、Docker 忽略规则 | 5 | 1,310 |
| 依赖清单与约束 | 4 | 5,842 |
| CSV 模板 | 3 | 623 |
| Dockerfile | 2 | 1,210 |
| YAML | 2 | 2,925 |
| Alembic 模板 | 1 | 592 |
| CSS 与内嵌字体 | 1 | 27,241 |
| Git 还原差异 | 1 | 56,743 |
| Gitleaks 误报指纹 | 1 | 275 |
| HTML | 1 | 308 |
| INI | 1 | 167 |
| NSIS 安装脚本 | 1 | 3,685 |
| Nginx 配置 | 1 | 927 |
| TOML | 1 | 243 |
| 许可证 | 1 | 1,082 |

</details>

<details>
<summary>展开完整目录树与每个文件的字节数</summary>

```text
canteen-agent/
├── .github/
│   └── workflows/
│       └── ci.yml  1,871 B
├── backend/
│   ├── alembic/
│   │   ├── versions/
│   │   │   ├── 42b33fce9270_dataset_integrity.py  1,071 B
│   │   │   ├── 5e6deec0363d_forecast_result_dish_id.py  1,338 B
│   │   │   ├── 94f16c073a21_allow_unassigned_forecast_history.py  719 B
│   │   │   ├── a0257ec18a4d_initial_schema.py  16,505 B
│   │   │   ├── b9c4a7615d02_analytics_revision.py  640 B
│   │   │   ├── cc78b80e114e_snapshot_forecast_actuals.py  457 B
│   │   │   ├── dc720c4372b3_sales_rollups.py  372 B
│   │   │   ├── ef491b2d0768_replace_conflicts.py  540 B
│   │   │   ├── f038a623ae14_session_version.py  666 B
│   │   │   └── fc52ea6a04d1_dataset_origin.py  595 B
│   │   ├── env.py  1,281 B
│   │   └── script.py.mako  592 B
│   ├── app/
│   │   ├── agent/
│   │   │   ├── __init__.py  51 B
│   │   │   ├── engine.py  16,296 B
│   │   │   ├── intent.py  5,351 B
│   │   │   └── providers.py  1,454 B
│   │   ├── analytics/
│   │   │   ├── __init__.py  98 B
│   │   │   ├── forecast.py  2,598 B
│   │   │   ├── metrics.py  1,441 B
│   │   │   ├── optimization.py  3,585 B
│   │   │   ├── portfolio.py  2,736 B
│   │   │   ├── reviews.py  1,405 B
│   │   │   └── waste.py  526 B
│   │   ├── api/
│   │   │   ├── modules/
│   │   │   │   ├── __init__.py  0 B
│   │   │   │   ├── agent.py  6,647 B
│   │   │   │   ├── analysis.py  1,407 B
│   │   │   │   ├── auth.py  704 B
│   │   │   │   ├── dashboard.py  1,560 B
│   │   │   │   ├── data.py  2,496 B
│   │   │   │   ├── dishes.py  1,627 B
│   │   │   │   ├── forecast.py  1,175 B
│   │   │   │   ├── health.py  220 B
│   │   │   │   ├── optimization.py  1,131 B
│   │   │   │   ├── reports.py  1,164 B
│   │   │   │   └── suggestions.py  2,130 B
│   │   │   └── __init__.py  593 B
│   │   ├── core/
│   │   │   ├── __init__.py  0 B
│   │   │   ├── analytics_cache.py  3,936 B
│   │   │   ├── business_time.py  580 B
│   │   │   ├── config.py  1,732 B
│   │   │   ├── database.py  1,704 B
│   │   │   ├── deps.py  1,600 B
│   │   │   ├── exceptions.py  2,391 B
│   │   │   ├── migrations.py  4,694 B
│   │   │   ├── response.py  364 B
│   │   │   ├── sales_rollup.py  6,044 B
│   │   │   └── security.py  1,722 B
│   │   ├── data_templates/
│   │   │   ├── dishes.csv  197 B
│   │   │   ├── orders.csv  208 B
│   │   │   └── reviews.csv  218 B
│   │   ├── models/
│   │   │   ├── __init__.py  943 B
│   │   │   ├── agent.py  1,725 B
│   │   │   ├── analysis.py  2,059 B
│   │   │   ├── canteen.py  1,444 B
│   │   │   ├── order.py  2,650 B
│   │   │   ├── suggestion.py  2,502 B
│   │   │   ├── system.py  1,772 B
│   │   │   └── user.py  1,297 B
│   │   ├── schemas/
│   │   │   ├── __init__.py  0 B
│   │   │   ├── agent.py  389 B
│   │   │   ├── auth.py  204 B
│   │   │   ├── common.py  331 B
│   │   │   ├── runs.py  582 B
│   │   │   └── suggestions.py  994 B
│   │   ├── services/
│   │   │   ├── __init__.py  0 B
│   │   │   ├── analysis_service.py  6,517 B
│   │   │   ├── auth_service.py  3,089 B
│   │   │   ├── common.py  2,584 B
│   │   │   ├── dashboard_service.py  5,761 B
│   │   │   ├── data_service.py  19,665 B
│   │   │   ├── dataset.py  2,317 B
│   │   │   ├── dish_service.py  3,131 B
│   │   │   ├── forecast_service.py  13,405 B
│   │   │   ├── frames.py  3,645 B
│   │   │   ├── optimization_service.py  3,245 B
│   │   │   ├── report_service.py  4,720 B
│   │   │   ├── sales.py  2,273 B
│   │   │   ├── seed.py  717 B
│   │   │   ├── simulation.py  16,162 B
│   │   │   └── suggestion_service.py  9,682 B
│   │   ├── tools/
│   │   │   ├── __init__.py  243 B
│   │   │   ├── business_tools.py  6,388 B
│   │   │   └── registry.py  3,009 B
│   │   ├── __init__.py  0 B
│   │   └── main.py  1,465 B
│   ├── scripts/
│   │   ├── audit_duplication.py  2,694 B
│   │   ├── benchmark_forecast.py  1,674 B
│   │   ├── benchmark_workflows.py  15,129 B
│   │   ├── dev.py  4,986 B
│   │   ├── generate_data.py  1,987 B
│   │   ├── probe_llm.py  1,988 B
│   │   ├── scan_secrets.py  2,486 B
│   │   ├── set_password.py  1,621 B
│   │   ├── smoke_llm_agent.py  868 B
│   │   ├── verification.py  2,599 B
│   │   ├── verify_compose.py  11,393 B
│   │   ├── verify_m1.py  3,132 B
│   │   ├── verify_m2.py  7,792 B
│   │   ├── verify_m3.py  4,388 B
│   │   └── verify_m4.py  4,972 B
│   ├── tests/
│   │   ├── __init__.py  0 B
│   │   ├── conftest.py  3,851 B
│   │   ├── factories.py  1,245 B
│   │   ├── test_agent_api.py  10,423 B
│   │   ├── test_agent_intent.py  10,097 B
│   │   ├── test_agent_recovery.py  9,620 B
│   │   ├── test_analysis_api.py  8,780 B
│   │   ├── test_auth.py  8,250 B
│   │   ├── test_build_contracts.py  3,400 B
│   │   ├── test_cache_properties.py  10,035 B
│   │   ├── test_catalog_bootstrap.py  5,520 B
│   │   ├── test_data_api.py  7,454 B
│   │   ├── test_dataset_integrity.py  10,184 B
│   │   ├── test_development_tools.py  12,158 B
│   │   ├── test_forecast.py  4,132 B
│   │   ├── test_generator.py  8,597 B
│   │   ├── test_import_integrity.py  11,025 B
│   │   ├── test_input_boundaries.py  11,289 B
│   │   ├── test_legacy_database.py  6,687 B
│   │   ├── test_metrics.py  2,399 B
│   │   ├── test_migrations.py  5,311 B
│   │   ├── test_optimization.py  3,557 B
│   │   ├── test_portfolio.py  4,298 B
│   │   ├── test_properties.py  10,594 B
│   │   ├── test_runs_api.py  5,168 B
│   │   ├── test_sales_rollup.py  7,219 B
│   │   └── test_suggestions_api.py  9,945 B
│   ├── .dockerignore  79 B
│   ├── alembic.ini  167 B
│   ├── constraints.txt  958 B
│   ├── Dockerfile  467 B
│   ├── requirements-dev.txt  76 B
│   ├── requirements.txt  217 B
│   └── ruff.toml  243 B
├── desktop/
│   ├── host/
│   │   ├── AssemblyInfo.cs  316 B
│   │   ├── DeskWindow.cs  14,955 B
│   │   ├── LocalService.cs  6,711 B
│   │   └── Program.cs  3,891 B
│   ├── artwork.cs  2,872 B
│   ├── build.py  11,164 B
│   ├── installer.nsi  3,685 B
│   ├── server.py  10,853 B
│   ├── test_server.py  5,077 B
│   └── verify.py  16,981 B
├── docs/
│   ├── benchmarks/
│   │   ├── before-refactor.patch  56,743 B
│   │   ├── desktop-1.0.1.json  59,066 B
│   │   ├── desktop.json  24,451 B
│   │   ├── generation.json  3,996 B
│   │   ├── verification.json  42,841 B
│   │   ├── workflows-audit.json  4,168 B
│   │   ├── workflows-confirm.json  4,825 B
│   │   ├── workflows-exploratory.json  16,471 B
│   │   ├── workflows-final.json  4,627 B
│   │   ├── workflows-paired.json  23,583 B
│   │   ├── workflows-profile.json  10,828 B
│   │   └── workflows.json  3,105 B
│   ├── screenshots/
│   │   ├── agent.png  73,155 B
│   │   ├── dashboard.png  119,444 B
│   │   ├── dashboard_mobile.png  45,777 B
│   │   ├── desktop_chat.png  121,558 B
│   │   ├── desktop_dashboard.png  268,119 B
│   │   ├── desktop_home.png  82,547 B
│   │   ├── desktop_settings.png  108,949 B
│   │   ├── dishes_portfolio.png  97,713 B
│   │   ├── forecast.png  92,570 B
│   │   ├── optimization.png  95,071 B
│   │   ├── reports.png  74,888 B
│   │   ├── suggestion_detail.png  98,877 B
│   │   └── suggestions.png  46,024 B
│   ├── architecture.md  14,518 B
│   ├── deployment.md  12,172 B
│   ├── desktop.md  15,558 B
│   ├── interview.md  6,396 B
│   └── project-plan.md  4,080 B
├── frontend/
│   ├── scripts/
│   │   ├── check_agent_stream.mjs  3,334 B
│   │   ├── measure_flow.mjs  2,833 B
│   │   ├── test_display.mjs  2,295 B
│   │   ├── test_range.mjs  3,393 B
│   │   ├── test_session.mjs  1,095 B
│   │   ├── test_stream.mjs  2,384 B
│   │   ├── ui_check.mjs  24,154 B
│   │   └── verify_desktop.mjs  17,116 B
│   ├── src/
│   │   ├── api/
│   │   │   ├── agent.ts  1,280 B
│   │   │   ├── agentStream.ts  1,935 B
│   │   │   ├── analysis.ts  467 B
│   │   │   ├── dashboard.ts  307 B
│   │   │   ├── data.ts  1,871 B
│   │   │   ├── http.ts  1,685 B
│   │   │   ├── reports.ts  371 B
│   │   │   ├── runs.ts  960 B
│   │   │   ├── suggestions.ts  818 B
│   │   │   └── types.ts  7,494 B
│   │   ├── components/
│   │   │   ├── ChartPanel.vue  1,830 B
│   │   │   ├── DishDrawer.vue  3,475 B
│   │   │   ├── DishOptions.vue  310 B
│   │   │   ├── OrderTimeCorrection.vue  3,142 B
│   │   │   └── ToolTrace.vue  1,931 B
│   │   ├── desktop/
│   │   │   ├── BrandMark.vue  483 B
│   │   │   ├── connection.ts  2,655 B
│   │   │   ├── DeskChat.vue  12,351 B
│   │   │   ├── DeskSettings.vue  7,329 B
│   │   │   ├── DeskShell.vue  14,516 B
│   │   │   ├── font.css  27,241 B
│   │   │   └── OFL.txt  4,591 B
│   │   ├── layouts/
│   │   │   ├── MainLayout.vue  3,237 B
│   │   │   └── WorkNav.vue  1,983 B
│   │   ├── router/
│   │   │   └── index.ts  2,378 B
│   │   ├── stores/
│   │   │   ├── app.ts  312 B
│   │   │   ├── auth.ts  750 B
│   │   │   └── session.ts  1,001 B
│   │   ├── views/
│   │   │   ├── AgentView.vue  6,127 B
│   │   │   ├── DashboardView.vue  9,292 B
│   │   │   ├── DataView.vue  9,719 B
│   │   │   ├── DishesView.vue  14,971 B
│   │   │   ├── ForecastView.vue  10,425 B
│   │   │   ├── LoginView.vue  2,252 B
│   │   │   ├── OptimizationView.vue  7,497 B
│   │   │   ├── ReportsView.vue  4,854 B
│   │   │   └── SuggestionsView.vue  13,894 B
│   │   ├── analysisDisplay.ts  1,117 B
│   │   ├── App.vue  2,897 B
│   │   ├── latestRequest.ts  244 B
│   │   ├── main.ts  1,004 B
│   │   ├── useConversation.ts  6,223 B
│   │   ├── useDishOptions.ts  407 B
│   │   ├── useHistory.ts  1,670 B
│   │   └── useRangeQuery.ts  1,699 B
│   ├── .dockerignore  38 B
│   ├── Dockerfile  743 B
│   ├── index.html  308 B
│   ├── nginx.conf  927 B
│   ├── package-lock.json  87,899 B
│   ├── package.json  778 B
│   ├── tsconfig.json  453 B
│   └── vite.config.ts  609 B
├── .env.example  552 B
├── .gitattributes  260 B
├── .gitignore  381 B
├── .gitleaksignore  275 B
├── CONTRIBUTING.md  2,775 B
├── docker-compose.yml  1,054 B
├── LICENSE  1,082 B
└── README.md  11,408 B
```

</details>

## 技术栈与依赖

版本取自本次运行环境、Python 约束与前端锁文件。安装入口分别是 `requirements-dev.txt` 和 `npm ci`。Python 依赖范围由 `requirements.txt` 声明，精确版本由 `constraints.txt` 约束。[backend/requirements-dev.txt:1](../backend/requirements-dev.txt#L1) · [backend/requirements.txt:1](../backend/requirements.txt#L1) · [frontend/package.json:13](../frontend/package.json#L13) · [docs/benchmarks/verification.json:16](benchmarks/verification.json#L16)

| 层次 | 已核对版本及用途 | 依据 |
| --- | --- | --- |
| Windows 桌面 | C# WinForms、WebView2 SDK 1.0.4022.49、嵌入式 CPython 3.12.10 x64、38 个锁定后端运行依赖、NSIS 3.13。系统 WebView2 运行时单独提供 | [docs/benchmarks/desktop-1.0.1.json:58](benchmarks/desktop-1.0.1.json#L58) · [docs/benchmarks/desktop-1.0.1.json:1326](benchmarks/desktop-1.0.1.json#L1326) · [desktop/build.py:55](../desktop/build.py#L55) |
| Web 后端运行时 | Python 3.12.3、FastAPI 0.162.2、Uvicorn 0.54.0、Starlette 1.10.0、Pydantic 2.14.3、pydantic-settings 2.16.2，提供请求校验、OpenAPI 和 SSE | [backend/constraints.txt:10](../backend/constraints.txt#L10) · [backend/constraints.txt:30](../backend/constraints.txt#L30) · [backend/constraints.txt:49](../backend/constraints.txt#L49) · [backend/app/api/modules/agent.py:146](../backend/app/api/modules/agent.py#L146) |
| 持久化与认证 | 本机 SQLite 3.45.1、SQLAlchemy 2.1.8、Alembic 1.20.1、PyJWT 2.15.1、bcrypt 5.0.0 | [docs/benchmarks/verification.json:18](benchmarks/verification.json#L18) · [backend/constraints.txt:2](../backend/constraints.txt#L2) · [backend/constraints.txt:42](../backend/constraints.txt#L42) · [backend/app/core/security.py:14](../backend/app/core/security.py#L14) |
| 计算与分析 | pandas 3.1.1、NumPy 2.5.4、SciPy 1.18.1、statsmodels 0.15.0，负责数据帧、分层、时序回测与误差计算 | [backend/constraints.txt:24](../backend/constraints.txt#L24) · [backend/constraints.txt:27](../backend/constraints.txt#L27) · [backend/constraints.txt:40](../backend/constraints.txt#L40) · [backend/app/analytics/forecast.py:10](../backend/app/analytics/forecast.py#L10) |
| 数据与模型接口 | python-multipart 0.0.33、httpx 0.28.1、tzdata 2026.6。通过 HTTP 调用兼容的聊天补全接口，规则流程可离线执行 | [backend/constraints.txt:38](../backend/constraints.txt#L38) · [backend/constraints.txt:15](../backend/constraints.txt#L15) · [backend/app/agent/providers.py:9](../backend/app/agent/providers.py#L9) · [backend/app/core/business_time.py:3](../backend/app/core/business_time.py#L3) |
| 页面与数据展示 | Vue 3.5.45、Vue Router 5.4.0、Pinia 4.1.0、Element Plus 2.14.8、图标 2.3.2、ECharts 6.1.0、Axios 1.21.0、marked 18.1.3、DOMPurify 3.5.1 | [frontend/package.json:14](../frontend/package.json#L14) · [docs/benchmarks/verification.json:916](benchmarks/verification.json#L916) · [frontend/src/views/ReportsView.vue:20](../frontend/src/views/ReportsView.vue#L20) |
| 构建与验证 | Node 24.11.0、npm 11.12.0、TypeScript 6.0.3、Vite 8.3.8、Vue 插件 6.0.10、vue-tsc 3.3.14、playwright-core 1.65.0、pytest 9.2.0、Hypothesis 6.172.0、Ruff 0.17.4 | [frontend/package.json:24](../frontend/package.json#L24) · [backend/constraints.txt:17](../backend/constraints.txt#L17) · [backend/constraints.txt:35](../backend/constraints.txt#L35) · [docs/benchmarks/verification.json:19](benchmarks/verification.json#L19) |
| 交付 | Docker Engine 29.10.1、Compose 5.8.1。后端用 Python 3.12 slim，前端在 Node 24.15 Alpine 构建后由 Nginx Alpine 托管，镜像基准以摘要固定 | [backend/Dockerfile:1](../backend/Dockerfile#L1) · [frontend/Dockerfile:1](../frontend/Dockerfile#L1) · [docs/benchmarks/verification.json:21](benchmarks/verification.json#L21) |
| 持续集成 | GitHub Actions 在 Ubuntu 运行后端检查和测试、Node 22 前端测试及构建、桌面服务测试与桌面 UI 构建、Gitleaks。浏览器实操与容器验收目前由本地脚本执行，远端执行结果见 [GitHub Actions](https://github.com/GitHubZGJ/canteen-agent/actions/workflows/ci.yml) | [.github/workflows/ci.yml:23](../.github/workflows/ci.yml#L23) · [.github/workflows/ci.yml:52](../.github/workflows/ci.yml#L52) · [.github/workflows/ci.yml:64](../.github/workflows/ci.yml#L64) |

### 配置与运行边界

| 变量 | 默认行为与操作提示 | 依据 |
| --- | --- | --- |
| `CANTEEN_ENV_FILE`、`DATABASE_URL` | 默认读取仓库根目录的 `.env`，本地数据库默认在 `data/canteen.db`。进程变量可覆盖。Compose 固定使用卷内 `/data/canteen.db` | [backend/app/core/config.py:19](../backend/app/core/config.py#L19) · [backend/app/core/config.py:49](../backend/app/core/config.py#L49) · [docker-compose.yml:5](../docker-compose.yml#L5) |
| `JWT_SECRET`、`JWT_EXPIRE_HOURS`、`JWT_ALGORITHM` | 签名密钥去首尾空白后至少 32 个 UTF-8 字节。默认 HS256，24 小时。Compose 未透传自定义算法 | [backend/app/core/config.py:20](../backend/app/core/config.py#L20) · [backend/app/core/config.py:44](../backend/app/core/config.py#L44) · [docker-compose.yml:6](../docker-compose.yml#L6) |
| `SEED_DEMO_USERS`、`BUSINESS_TIMEZONE` | 默认不创建演示账号。若显式启用，仅在空用户表播种。经营日期和审计展示默认使用 Asia/Shanghai | [backend/app/core/config.py:23](../backend/app/core/config.py#L23) · [backend/app/services/seed.py:18](../backend/app/services/seed.py#L18) · [backend/app/core/business_time.py:12](../backend/app/core/business_time.py#L12) |
| `LLM_BASE_URL`、`LLM_API_KEY`、`LLM_MODEL`、`AGENT_MAX_STEPS` | 三项连接配置齐全才启用模型，地址后追加 `/chat/completions`。每轮模型工具调用默认最多 8 次。真实服务效果、授权和成本待确认 | [backend/app/core/config.py:29](../backend/app/core/config.py#L29) · [backend/app/core/config.py:41](../backend/app/core/config.py#L41) · [backend/app/agent/engine.py:275](../backend/app/agent/engine.py#L275) · [backend/app/agent/providers.py:19](../backend/app/agent/providers.py#L19) |
| `CANTEEN_BIND_HOST` | Compose 默认绑定 127.0.0.1，宿主端口为 8000 与 8080。本地 Vite 使用 5173 并将 `/api` 转到 8000 | [docker-compose.yml:17](../docker-compose.yml#L17) · [frontend/vite.config.ts:18](../frontend/vite.config.ts#L18) |
| `UI_BASE_URL`、`UI_SCREENSHOT_DIR` | 可覆盖浏览器目标地址与截图路径。直接运行浏览器脚本会创建业务数据，推荐使用隔离验收命令 | [frontend/scripts/ui_check.mjs:11](../frontend/scripts/ui_check.mjs#L11) · [frontend/scripts/ui_check.mjs:30](../frontend/scripts/ui_check.mjs#L30) · [backend/scripts/benchmark_workflows.py:157](../backend/scripts/benchmark_workflows.py#L157) |

完整安装清单、检测到的新版及原始版本见[依赖核对记录](benchmarks/verification.json)。Python 当前环境共 51 个发行包，包含开发工具和 pip。前端有 9 个直接运行依赖、5 个直接开发依赖。[docs/benchmarks/verification.json:829](benchmarks/verification.json#L829) · [frontend/package.json:13](../frontend/package.json#L13) · [frontend/package.json:24](../frontend/package.json#L24)

## 架构说明

**Windows 单用户入口。** WinForms 管理单实例、窗口和子进程。程序通过匿名管道传递临时凭据，只在本机随机端口服务。桌面中间件核对 Host、Origin 和随机请求头，桌面入口补充本机登录、状态和在线备份。两个工作区使用独立数据库。单用户版信任当前 Windows 账户，团队权限管理仍由 Web 版承担。[desktop/host/Program.cs:47](../desktop/host/Program.cs#L47) · [desktop/host/LocalService.cs:73](../desktop/host/LocalService.cs#L73) · [desktop/server.py:74](../desktop/server.py#L74) · [desktop/server.py:151](../desktop/server.py#L151) · [desktop/server.py:175](../desktop/server.py#L175)

**Web 版采用模块化单体，前后端分开构建。** 前端入口挂载 Vue、Pinia 和路由，后端入口注册异常处理、自动发现路由，在生命周期内先校验密钥再迁移和播种。生产构建由 Nginx 回退到单页应用入口，`/api` 转发到后端，事件流关闭代理缓冲。[frontend/src/main.ts:9](../frontend/src/main.ts#L9) · [backend/app/main.py:32](../backend/app/main.py#L32) · [backend/app/api/__init__.py:14](../backend/app/api/__init__.py#L14) · [frontend/nginx.conf:17](../frontend/nginx.conf#L17)

```text
Vue 页面 → Axios JSON / fetch SSE → FastAPI 路由 → 参数、令牌和角色校验
                                                  ├─ 领域服务 → SQLAlchemy / pandas / 分析函数
                                                  └─ 规则或模型 → 工具注册表 → 同一批领域服务
SQLite 来源表 → 每日菜品与每小时订单汇总 → 看板、回测、菜单优化
回测点与优化运行 → 人工审批工单 → 执行、效果记录 → 可导出周报
```

### 请求入口与模块边界

`backend/app/api/modules` 下共 11 个路由模块、40 个 HTTP 操作，按路由装饰器计数。常规接口返回 `code / msg / data`，模板下载和事件流独立处理。令牌由后端校验，并从数据库取得当前账号角色。写权限由经理和管理员共享，助手工具还会独立校验参数与权限。[docs/benchmarks/desktop-1.0.1.json:131](benchmarks/desktop-1.0.1.json#L131) · [backend/app/core/deps.py:15](../backend/app/core/deps.py#L15) · [backend/app/core/deps.py:44](../backend/app/core/deps.py#L44) · [backend/app/tools/registry.py:42](../backend/app/tools/registry.py#L42)

| 模块 | 操作数 | 职责 | 首个路由 |
| --- | ---: | --- | --- |
| health | 1 | 公开健康检查 | [backend/app/api/modules/health.py:9](../backend/app/api/modules/health.py#L9) |
| auth | 2 | 登录与当前账号 | [backend/app/api/modules/auth.py:15](../backend/app/api/modules/auth.py#L15) |
| data | 5 | 下载模板，经理或管理员生成、导入、核对和更正订单时间 | [backend/app/api/modules/data.py:37](../backend/app/api/modules/data.py#L37) |
| dashboard | 5 | 看板汇总、指标、趋势、排行与热力图 | [backend/app/api/modules/dashboard.py:17](../backend/app/api/modules/dashboard.py#L17) |
| dishes | 3 | 候选菜品、分页与单品详情 | [backend/app/api/modules/dishes.py:19](../backend/app/api/modules/dishes.py#L19) |
| analysis | 5 | 组合、浪费、评价、营养及同一快照的汇总 | [backend/app/api/modules/analysis.py:16](../backend/app/api/modules/analysis.py#L16) |
| forecast | 3 | 发起回测、查看列表及历史点 | [backend/app/api/modules/forecast.py:16](../backend/app/api/modules/forecast.py#L16) |
| optimization | 3 | 启动优化、查看列表及优化依据 | [backend/app/api/modules/optimization.py:16](../backend/app/api/modules/optimization.py#L16) |
| agent | 4 | 个人会话、消息历史和 POST SSE | [backend/app/api/modules/agent.py:56](../backend/app/api/modules/agent.py#L56) |
| suggestions | 6 | 列表、创建、详情、审批、执行、评估 | [backend/app/api/modules/suggestions.py:17](../backend/app/api/modules/suggestions.py#L17) |
| reports | 3 | 生成周报、查列表及正文 | [backend/app/api/modules/reports.py:23](../backend/app/api/modules/reports.py#L23) |

### 五条核心数据流

1. **写入经营事实。** HTTP 与命令行共用模拟生成服务，先建食堂、档口、菜品，再分批写订单、明细与评价，最后写每日备餐和浪费。CSV 支持菜品、订单、评价三类，先检查编码、列结构和大小，再按档口与菜名匹配，返回错误行号。首次导入菜品时可显式指定食堂，缺少的档口仅根据有效行创建。订单 CSV 一行对应一单一明细，重复订单号不会合并，未来就餐日期逐行拒绝。评价以来源编号或标准化内容与文件内出现次数防重。[backend/app/services/simulation.py:158](../backend/app/services/simulation.py#L158) · [backend/app/services/data_service.py:387](../backend/app/services/data_service.py#L387) · [backend/app/services/data_service.py:282](../backend/app/services/data_service.py#L282) · [backend/app/services/data_service.py:420](../backend/app/services/data_service.py#L420) · [backend/app/services/data_service.py:242](../backend/app/services/data_service.py#L242) · [backend/app/services/data_service.py:349](../backend/app/services/data_service.py#L349)
2. **读取同一版本的指标。** 七个来源表的触发器随事务更新版本令牌。未变日期读取汇总，变化日期查询原始订单并按分求和。缓存以引擎、函数、版本和参数区分，最多 32 项，每项限制 1,000,000 字节。看板默认以最新订单日结束，覆盖最近 30 天，单次查询最多 3,660 天。营收取明细，订单数包含无明细订单，满意度缺值单独处理。[backend/app/core/analytics_cache.py:17](../backend/app/core/analytics_cache.py#L17) · [backend/app/core/analytics_cache.py:79](../backend/app/core/analytics_cache.py#L79) · [backend/app/core/sales_rollup.py:27](../backend/app/core/sales_rollup.py#L27) · [backend/app/services/dashboard_service.py:18](../backend/app/services/dashboard_service.py#L18) · [backend/app/services/common.py:13](../backend/app/services/common.py#L13)
3. **回测与菜单优化。** 每道菜按早、午、晚形成三个日序列，固定起点留出最后 7–28 天，训练至少 28 天。样本不足回退到档口餐段均值，拟合异常回退到季节朴素预测。缓存键包含完整训练序列和预测期，每次成功发起仍创建独立运行与结果。写入前在写锁内复核快照版本，防止和清空重建交错。优化把毛利、满意度、营养、低浪费归一后加权，保底菜免汰换，每档至少保留 10 道，原不足 10 道则全部保留。[backend/app/services/forecast_service.py:74](../backend/app/services/forecast_service.py#L74) · [backend/app/analytics/forecast.py:31](../backend/app/analytics/forecast.py#L31) · [backend/app/services/forecast_service.py:196](../backend/app/services/forecast_service.py#L196) · [backend/app/analytics/optimization.py:68](../backend/app/analytics/optimization.py#L68) · [backend/app/services/optimization_service.py:21](../backend/app/services/optimization_service.py#L21) · [backend/app/services/dataset.py:53](../backend/app/services/dataset.py#L53) · [backend/app/services/forecast_service.py:196](../backend/app/services/forecast_service.py#L196)
4. **助手与审计。** 规则按关键词选查询工具，写权限由当轮完整肯定指令限定。模型读取最近 10 条对话。日期和回测目标由服务端核对。8 个工具分别负责指标、组合、评价、浪费、回测、菜单优化、草稿和周报。一次工具操作的写入、审计和可恢复答复先提交，再发送结果。每轮按校验后的参数去重。流开始后用 `error` 事件提示异常，客户端断流会引导用户先核对历史。[backend/app/api/modules/agent.py:119](../backend/app/api/modules/agent.py#L119) · [backend/app/agent/engine.py:103](../backend/app/agent/engine.py#L103) · [backend/app/tools/registry.py:69](../backend/app/tools/registry.py#L69) · [docs/benchmarks/verification.json:989](benchmarks/verification.json#L989) · [frontend/src/api/agentStream.ts:43](../frontend/src/api/agentStream.ts#L43) · [backend/app/agent/intent.py:35](../backend/app/agent/intent.py#L35) · [backend/app/agent/engine.py:151](../backend/app/agent/engine.py#L151) · [backend/app/tools/registry.py:62](../backend/app/tools/registry.py#L62)
5. **从草稿到周报。** 草稿可驳回，或依次经过采纳、执行、评估和闭环。带原状态条件的更新决定哪个请求成功。评估在同一事务写事件和最多六项指标，经营数据滞后时使用最新订单日期，并在事件中注明。周报按窗口读取经营数据，只统计当前数据集的工单，正文生成后归档。[backend/app/services/suggestion_service.py:133](../backend/app/services/suggestion_service.py#L133) · [backend/app/services/suggestion_service.py:166](../backend/app/services/suggestion_service.py#L166) · [backend/app/services/report_service.py:24](../backend/app/services/report_service.py#L24) · [backend/app/services/report_service.py:34](../backend/app/services/report_service.py#L34) · [backend/app/services/report_service.py:36](../backend/app/services/report_service.py#L36)

### 存储、错误和可观察性

- 21 张 ORM 业务表中有 7 张经营来源表、3 张回测与优化表、3 张助手表、3 张工单表，余下为用户、数据来源、数据集代次、报告和操作日志。Alembic 版本、分析版本、变化日期、两张销售汇总表和两个视图另计。当前迁移头为 `42b33fce9270`。[docs/benchmarks/desktop-1.0.1.json:145](benchmarks/desktop-1.0.1.json#L145) · [backend/app/core/sales_rollup.py:70](../backend/app/core/sales_rollup.py#L70) · [backend/alembic/versions/42b33fce9270_dataset_integrity.py:6](../backend/alembic/versions/42b33fce9270_dataset_integrity.py#L6)
- 参数或状态错误返回业务码 1001，资源缺失 1002，未认证和权限不足分别为 2001、2002。并发会话冲突返回 HTTP 409，登录限流为 429。未捕获异常记录路径和堆栈，响应只给通用错误。操作日志与工具审计分别记录动作、对象、工具状态和耗时。[backend/app/core/exceptions.py:33](../backend/app/core/exceptions.py#L33) · [backend/app/api/modules/agent.py:47](../backend/app/api/modules/agent.py#L47) · [backend/app/services/auth_service.py:36](../backend/app/services/auth_service.py#L36) · [backend/app/services/common.py:17](../backend/app/services/common.py#L17) · [backend/app/agent/engine.py:132](../backend/app/agent/engine.py#L132)

更多指标公式、角色与兼容性边界见[架构说明](architecture.md)。

## 关键发现

以下按问题发生时的影响排序。标有“已修复并复测”的条目保留触发条件和回归入口，便于接手者定位历史原因。尚未解决的部署和业务边界单独标记。测试均在隔离环境运行。[docs/benchmarks/verification.json:3](benchmarks/verification.json#L3) · [docs/benchmarks/verification.json:33](benchmarks/verification.json#L33) · [docs/benchmarks/verification.json:621](benchmarks/verification.json#L621) · [docs/benchmarks/verification.json:1026](benchmarks/verification.json#L1026)

### 高风险

**1.0.1 修复的三项高风险缺陷**

| 缺陷与触发条件 | 复现实测和修复结果 | 证据 |
| --- | --- | --- |
| 重建与回测同时提交 | 旧版把鲜虾馄饨的 259 份午餐销量显示到重用编号 1 的宫保鸡丁上，外键仍然合法。现在回测和优化在取数时记录版本，持有写锁后复核，再写结果。4 次独立重放均为重建 200、旧回测 409，错误回测、结果点和对应成功审计均为零。保存的回测保留菜品及所属档口和食堂 | [docs/benchmarks/desktop-1.0.1.json:252](benchmarks/desktop-1.0.1.json#L252) · [docs/benchmarks/desktop-1.0.1.json:302](benchmarks/desktop-1.0.1.json#L302) · [backend/app/services/dataset.py:53](../backend/app/services/dataset.py#L53) · [backend/app/services/forecast_service.py:196](../backend/app/services/forecast_service.py#L196) · [backend/app/services/optimization_service.py:50](../backend/app/services/optimization_service.py#L50) · [backend/tests/test_dataset_integrity.py:71](../backend/tests/test_dataset_integrity.py#L71) |
| 旧工单拿新数据计算效果 | 旧版把重建后无关的 8,744 元差额写入旧工单并关闭。清空和换代现在同事务提交。旧工单只读，评估返回 409，无新增效果，周报仅统计当前数据集。增量导入仍能继续评估。1.0.0 缺少数据集标识的工单保留原状态和事件 | [docs/benchmarks/desktop-1.0.1.json:263](benchmarks/desktop-1.0.1.json#L263) · [docs/benchmarks/desktop-1.0.1.json:336](benchmarks/desktop-1.0.1.json#L336) · [backend/app/services/simulation.py:97](../backend/app/services/simulation.py#L97) · [backend/app/services/suggestion_service.py:137](../backend/app/services/suggestion_service.py#L137) · [backend/app/services/report_service.py:36](../backend/app/services/report_service.py#L36) · [backend/tests/test_dataset_integrity.py:131](../backend/tests/test_dataset_integrity.py#L131) · [frontend/src/views/SuggestionsView.vue:240](../frontend/src/views/SuggestionsView.vue#L240) |
| 助手把否定句当成写指令 | “只看经营指标，不要创建建议工单”曾新增一次优化和一张工单。现在写权限由当轮用户原文完整匹配，提问、引用和否定都不会授权。工具层复核动作、角色与菜品编号，模型出错后仅查数据或展示既有结果。本地规则和模拟 503 重放均无意外写入，明确要求生成周报仍保存一份 | [docs/benchmarks/desktop-1.0.1.json:269](benchmarks/desktop-1.0.1.json#L269) · [docs/benchmarks/desktop-1.0.1.json:349](benchmarks/desktop-1.0.1.json#L349) · [docs/benchmarks/desktop-1.0.1.json:359](benchmarks/desktop-1.0.1.json#L359) · [backend/app/agent/intent.py:35](../backend/app/agent/intent.py#L35) · [backend/app/tools/registry.py:62](../backend/app/tools/registry.py#L62) · [backend/app/agent/engine.py:293](../backend/app/agent/engine.py#L293) · [backend/tests/test_agent_intent.py:45](../backend/tests/test_agent_intent.py#L45) |

升级演练在临时工作区由 1.0.0 建库，随后用两个新的 1.0.1 服务进程先后打开。13 单、1,052 元及已执行工单的原始事件保持一致。旧评价重传没有重复计分，订单时间从 2035 年更正到 2026 年后仅记一次审计。已存在的历史错账需要结合原始单据人工核对，新版本不会自动删除或覆盖。[docs/benchmarks/desktop-1.0.1.json:248](benchmarks/desktop-1.0.1.json#L248) · [docs/benchmarks/desktop-1.0.1.json:298](benchmarks/desktop-1.0.1.json#L298) · [backend/tests/test_dataset_integrity.py:184](../backend/tests/test_dataset_integrity.py#L184) · [backend/tests/test_import_integrity.py:171](../backend/tests/test_import_integrity.py#L171)

**1. 公开演示账号与写操作共用同一后台（上线前必须处理）**

只要显式播种，三个公开口令就可用于空库。管理员和经理能导入、重建经营数据，关闭播种开关不会移除已有账号。默认回环地址只适用于本机演示。面向真实数据前应换专用库、轮换已有口令并收紧网络入口。

依据见 [backend/app/services/seed.py:11](../backend/app/services/seed.py#L11) · [backend/app/api/modules/data.py:55](../backend/app/api/modules/data.py#L55) · [docker-compose.yml:17](../docker-compose.yml#L17) · [backend/scripts/set_password.py:16](../backend/scripts/set_password.py#L16)。

**2. 改密或撤权后长会话仍能写入（已修复并复测）**

在复现中，等工具调用事件发出后，再用另一会话修改密码或把经理降为只读。旧实现两种情形各写入一份草稿。修复后各为 0，审计记录失败并终止本轮。改密后旧管理员令牌返回 401，新令牌及其他用户令牌仍为 200。

依据见 [backend/app/agent/engine.py:69](../backend/app/agent/engine.py#L69) · [backend/app/agent/engine.py:118](../backend/app/agent/engine.py#L118) · [backend/tests/test_agent_recovery.py:183](../backend/tests/test_agent_recovery.py#L183) · [backend/tests/test_auth.py:115](../backend/tests/test_auth.py#L115)。

**3. 重建或迁移可能破坏历史关联（已修复并复测）**

已有回测时，读取表结构曾让延迟外键检查失效，删除菜品报错。现在先开启 SQLite 写事务，再延迟检查并比对历史菜品、档口、食堂身份。失配或中断会回滚。无版本旧库若有未知对象或替换过同名触发器则拒绝接管。另见 [SQLite 延迟外键说明](https://www.sqlite.org/pragma.html#pragma_defer_foreign_keys)。

依据见 [backend/app/services/simulation.py:104](../backend/app/services/simulation.py#L104) · [backend/app/services/simulation.py:123](../backend/app/services/simulation.py#L123) · [backend/app/core/migrations.py:27](../backend/app/core/migrations.py#L27) · [backend/tests/test_generator.py:116](../backend/tests/test_generator.py#L116) · [backend/tests/test_legacy_database.py:88](../backend/tests/test_legacy_database.py#L88)。

**4. 跨日替换导致看板多算一单（已修复并复测）**

曾出现原始库只剩 1 单而汇总显示 2 单。SQLite 替换冲突可能隐式删除其他行。触发器现在把冲突行原日期也列为变化日，迁移重建旧投影。独立 SQL 覆盖更新、替换和回滚。参见 [SQLite 冲突处理](https://www.sqlite.org/lang_conflict.html)。

依据见 [backend/app/core/sales_rollup.py:21](../backend/app/core/sales_rollup.py#L21) · [backend/app/core/sales_rollup.py:108](../backend/app/core/sales_rollup.py#L108) · [backend/alembic/versions/ef491b2d0768_replace_conflicts.py:15](../backend/alembic/versions/ef491b2d0768_replace_conflicts.py#L15) · [backend/tests/test_sales_rollup.py:123](../backend/tests/test_sales_rollup.py#L123)。

**5. 并发读取使同一响应自相矛盾（已修复并复测）**

反例包括周报营收 4 元而第一档口为 10 元，以及工单头部仍待审批而末条事件已采纳。现在单次响应使用一致快照，旧 ORM 实体会重读。新请求再读取已提交版本。

依据见 [backend/app/core/analytics_cache.py:59](../backend/app/core/analytics_cache.py#L59) · [backend/app/services/suggestion_service.py:109](../backend/app/services/suggestion_service.py#L109) · [backend/tests/test_cache_properties.py:166](../backend/tests/test_cache_properties.py#L166) · [backend/tests/test_suggestions_api.py:152](../backend/tests/test_suggestions_api.py#L152) · [backend/tests/test_cache_properties.py:141](../backend/tests/test_cache_properties.py#L141)。

**6. 模型异常后重复写入或业务与审计脱节（已修复并复测）**

同一轮按校验后的工具参数去重。单个工具、操作审计、调用审计和可恢复答复一起提交。模拟审计插入失败时四类记录均为 0。断流前已提交的成功工具仍可查。跨请求完全幂等和多进程互斥待确认。

依据见 [backend/app/tools/registry.py:69](../backend/app/tools/registry.py#L69) · [backend/app/agent/engine.py:103](../backend/app/agent/engine.py#L103) · [backend/tests/test_agent_recovery.py:71](../backend/tests/test_agent_recovery.py#L71) · [backend/tests/test_agent_recovery.py:169](../backend/tests/test_agent_recovery.py#L169) · [backend/tests/test_agent_recovery.py:205](../backend/tests/test_agent_recovery.py#L205)。

**7. 旧开发服务器版本命中严重公告（已升级）**

还原基线的前端锁文件含 Vite 8.3.6，命中 [GHSA-p4f5-76q4-ffq7](https://github.com/advisories/GHSA-p4f5-76q4-ffq7) 的 8.3.0 至低于 8.3.7 分支。公告涉及网络暴露的开发服务器。当前锁定 8.3.8，历史服务是否曾对外暴露待确认。

依据见 [frontend/package-lock.json:2220](../frontend/package-lock.json#L2220) · [docs/benchmarks/verification.json:944](benchmarks/verification.json#L944) · [frontend/vite.config.ts:16](../frontend/vite.config.ts#L16)。

### 中风险

**1.0.1 修复的三项中风险缺陷**

| 缺陷与触发条件 | 复现实测和修复结果 | 证据 |
| --- | --- | --- |
| 错填未来年份阻断全库回测 | 同一笔 2035 年订单曾使两道菜和全菜单回测都返回 400。现在逐行拒绝，不占单号，三个回测均返回 200。已入库订单可按编号查询，经理或管理员更正前须复核原时间、主键和数据集代次，两天的汇总与审计一起提交 | [docs/benchmarks/desktop-1.0.1.json:365](benchmarks/desktop-1.0.1.json#L365) · [backend/app/services/data_service.py:242](../backend/app/services/data_service.py#L242) · [backend/app/services/data_service.py:261](../backend/app/services/data_service.py#L261) · [backend/app/api/modules/data.py:37](../backend/app/api/modules/data.py#L37) · [backend/tests/test_import_integrity.py:110](../backend/tests/test_import_integrity.py#L110) |
| 评价整批重传重复计分 | 一条 5 分有效、一条 0 分无效，修正成 1 分后重传。旧版计为 3 条、均分 3.67，再传变成 5 条。现在始终为 2 条、均分 3.00。按唯一 `review_id` 或标准化字段与批内出现次数去重。无编号且内容完全相同的不同来源仍可能无法区分。Docker 另验证 1,000 条同内容评价整批重传 | [docs/benchmarks/desktop-1.0.1.json:380](benchmarks/desktop-1.0.1.json#L380) · [docs/benchmarks/desktop-1.0.1.json:226](benchmarks/desktop-1.0.1.json#L226) · [backend/app/services/data_service.py:329](../backend/app/services/data_service.py#L329) · [backend/app/services/data_service.py:349](../backend/app/services/data_service.py#L349) · [backend/tests/test_import_integrity.py:49](../backend/tests/test_import_integrity.py#L49) · [backend/tests/test_import_integrity.py:70](../backend/tests/test_import_integrity.py#L70) |
| “最近 7 天”被当作 30 天 | 旧回答为 30 单、9,990 元。新版按最新订单日计算 2025-02-19 至 25 日，得到 7 单、2,331 元，与直接查询相符。模拟模型漏传日期或将周报误传为 30 天时，也按用户的 7 天执行。区间不完整会提示补全，回测编号未指定或不一致时不写入 | [docs/benchmarks/desktop-1.0.1.json:386](benchmarks/desktop-1.0.1.json#L386) · [docs/benchmarks/desktop-1.0.1.json:404](benchmarks/desktop-1.0.1.json#L404) · [backend/app/agent/intent.py:66](../backend/app/agent/intent.py#L66) · [backend/app/agent/engine.py:103](../backend/app/agent/engine.py#L103) · [backend/tests/test_agent_intent.py:94](../backend/tests/test_agent_intent.py#L94) · [backend/tests/test_agent_intent.py:160](../backend/tests/test_agent_intent.py#L160) · [backend/tests/test_agent_intent.py:184](../backend/tests/test_agent_intent.py#L184) |

**8. 限流和会话互斥只在一个进程内生效（仍有边界）**

账号在 60 秒窗口内最多保留 8 次失败或进行中的尝试，最多保留 2,048 个账号。同一进程内会话重入返回 409。重启、淘汰和多副本会改变保护范围。跨实例部署前需共享限流及互斥，并做并发验收。

依据见 [backend/app/services/auth_service.py:22](../backend/app/services/auth_service.py#L22) · [backend/app/api/modules/agent.py:27](../backend/app/api/modules/agent.py#L27) · [backend/tests/test_agent_api.py:74](../backend/tests/test_agent_api.py#L74) · [backend/tests/test_auth.py:191](../backend/tests/test_auth.py#L191)。

**9. 评估结果可能被误读成真实收益（仍有边界）**

执行时间晚于经营数据时，评估会用历史时间段。实现检查日历边界，未逐日确认有完整营业数据。毛利采用当前菜品成本回算历史销量。单次留出、预测带和备餐节约测算都没有真实试点证据，缺货与因果收益待确认。

依据见 [backend/app/services/suggestion_service.py:171](../backend/app/services/suggestion_service.py#L171) · [backend/app/services/suggestion_service.py:180](../backend/app/services/suggestion_service.py#L180) · [backend/app/services/dashboard_service.py:22](../backend/app/services/dashboard_service.py#L22) · [backend/app/services/forecast_service.py:166](../backend/app/services/forecast_service.py#L166) · [backend/app/analytics/forecast.py:59](../backend/app/analytics/forecast.py#L59)。

**10. 来源记录与历史还原粒度有限（仍有边界）**

生成和成功导入会更新当前库最近批次。外部 SQL 修改无法由该标记追踪。旧预测点缺少实际量时，仅在未归档的同一数据集内回算并标注。归档后缺失实际量保持为空，缺少菜品归属时单独计数。需要原始审计证据时仍须保留来源文件与历史快照。

依据见 [backend/app/models/system.py:19](../backend/app/models/system.py#L19) · [backend/app/services/report_service.py:79](../backend/app/services/report_service.py#L79) · [backend/app/services/forecast_service.py:258](../backend/app/services/forecast_service.py#L258) · [backend/tests/test_cache_properties.py:198](../backend/tests/test_cache_properties.py#L198)。

**11. 日志、隐私与长会话容量（仍有边界）**

桌面应用用当前 Windows 账户保护模型凭据。经营数据库和备份为明文 SQLite 文件。已验证凭据无明文回显，停用后会删除连接文件。模型服务商的实际数据保留行为、应用签名、交互安装和卸载后的系统集成仍待确认。[desktop/host/LocalService.cs:39](../desktop/host/LocalService.cs#L39) · [desktop/installer.nsi:79](../desktop/installer.nsi#L79) · [docs/benchmarks/desktop-1.0.1.json:5](benchmarks/desktop-1.0.1.json#L5) · [docs/benchmarks/desktop-1.0.1.json:181](benchmarks/desktop-1.0.1.json#L181)

模型模式可能将近期消息、工具摘要和评价片段传给已配置的外部地址。历史接口整批读一个会话，普通异常记录路径与堆栈。没有在本次扫描中找到跨请求追踪、集中脱敏或自动保留期限的配置。真实授权范围、最大并发与日志留存待确认。

依据见 [backend/app/agent/engine.py:272](../backend/app/agent/engine.py#L272) · [backend/app/tools/business_tools.py:90](../backend/app/tools/business_tools.py#L90) · [backend/app/agent/providers.py:20](../backend/app/agent/providers.py#L20) · [backend/app/api/modules/agent.py:86](../backend/app/api/modules/agent.py#L86) · [backend/app/core/exceptions.py:54](../backend/app/core/exceptions.py#L54)。

**12. 回测泄漏、重复计算和结果追溯（已修复并复测）**

训练与留出按固定日期分开，安全备餐只取训练期浪费记录。改变留出期数据后，预测和备餐参考不变，误差可变。新的实际量随预测点保存，缓存命中仍产生独立运行和 42 个单菜结果点。

依据见 [backend/app/services/forecast_service.py:98](../backend/app/services/forecast_service.py#L98) · [backend/app/services/forecast_service.py:155](../backend/app/services/forecast_service.py#L155) · [backend/tests/test_properties.py:42](../backend/tests/test_properties.py#L42) · [backend/tests/test_runs_api.py:40](../backend/tests/test_runs_api.py#L40)。

**13. CSV 错误行、重名和上传限制（已修复并复测）**

空库原先必须先有档口，导致新用户无法直接导入自己的菜单。现在导入菜品时填写“归属食堂”即可建档，留空维持只匹配的行为。无效行不会生成孤立档口，重复提交不会新增相同菜品，跨食堂同名会拒绝，数据库约束错误会回滚整批操作。实测独立库导入三份 9.50 元的青菜面，订单、助手与 SQLite 均为 28.50 元。[backend/app/services/data_service.py:181](../backend/app/services/data_service.py#L181) · [frontend/src/views/DataView.vue:171](../frontend/src/views/DataView.vue#L171) · [backend/tests/test_catalog_bootstrap.py:102](../backend/tests/test_catalog_bootstrap.py#L102) · [docs/benchmarks/desktop-1.0.1.json:205](benchmarks/desktop-1.0.1.json#L205)

同名档口或菜品拒绝歧义匹配。金额精确到分，拒绝非有限值和溢出，保留合法相邻行。单文件最多 5,000 行、5 MiB，错误样例最多 20 条。Nginx 上限 6 MiB 用于容纳表单封装，容器实测超过 1 MiB 的文件导入成功，5 MiB 加 1 字节被应用拒绝。

依据见 [backend/app/services/data_service.py:138](../backend/app/services/data_service.py#L138) · [backend/app/services/data_service.py:73](../backend/app/services/data_service.py#L73) · [backend/app/services/data_service.py:387](../backend/app/services/data_service.py#L387) · [frontend/nginx.conf:10](../frontend/nginx.conf#L10) · [backend/scripts/verify_compose.py:52](../backend/scripts/verify_compose.py#L52)。

**14. 菜单分层、汰换和缺失值（已修复并复测）**

30 道菜各营收 0.13 元时，浮点累计曾得到 A/B/C 为 21/7/2。按分比较后为 21/6/3。同分排序以菜品编号决定，汰换从最低分开始，营养均值只计已知份数。

依据见 [backend/app/analytics/portfolio.py:34](../backend/app/analytics/portfolio.py#L34) · [backend/tests/test_portfolio.py:45](../backend/tests/test_portfolio.py#L45) · [backend/app/analytics/optimization.py:68](../backend/app/analytics/optimization.py#L68) · [backend/app/analytics/reviews.py:23](../backend/app/analytics/reviews.py#L23)。

**15. 页面乱序、事件流异常与报告渲染（已修复并复测）**

模型请求失败时，本轮回退到本地规则，后端仍会在下一轮尝试已配置的服务。客户端已分开显示本轮回退和下轮连接，避免误报离线。停用模型后，继续原模型线程会另建本地对话。回环服务只收到预期的两次请求。[frontend/src/useConversation.ts:118](../frontend/src/useConversation.ts#L118) · [frontend/src/desktop/DeskChat.vue:51](../frontend/src/desktop/DeskChat.vue#L51) · [frontend/scripts/verify_desktop.mjs:174](../frontend/scripts/verify_desktop.mjs#L174) · [desktop/verify.py:186](../desktop/verify.py#L186)

看板与菜品分析共用日期查询。晚到请求和已离开页面的响应都不能改写当前选择。最新请求失败时，控件恢复到已展示的日期。跨标签页切换账号后自动刷新页面。SSE 按实际字节和行边界解码，缺少终止帧时提示核对历史。导出前保留归档原文，页面使用 DOMPurify，Edge 验证了 24 种富文本组合。

依据见 [frontend/src/useRangeQuery.ts:20](../frontend/src/useRangeQuery.ts#L20) · [frontend/scripts/test_range.mjs:27](../frontend/scripts/test_range.mjs#L27) · [frontend/scripts/test_range.mjs:59](../frontend/scripts/test_range.mjs#L59) · [frontend/src/latestRequest.ts:1](../frontend/src/latestRequest.ts#L1) · [frontend/src/main.ts:26](../frontend/src/main.ts#L26) · [frontend/src/api/agentStream.ts:4](../frontend/src/api/agentStream.ts#L4) · [frontend/src/views/ReportsView.vue:20](../frontend/src/views/ReportsView.vue#L20) · [docs/benchmarks/verification.json:756](benchmarks/verification.json#L756)。

**16. 重建请求失联时，页面无法判断是否已提交（已修复交互并复测）**

重建会替换经营数据。请求失联后，服务端仍可能提交。页面现会锁定本次参数，生成请求的超时上限单独设为 300 秒，失联则显示“生成结果待确认”，关闭重建开关，不自动重试。Edge 分别模拟请求失败、超时、连接重置以及 HTTP 500、502、503、504，核对天数、随机种子、重建开关和实际请求数。实际断网时仍须核对后台结果。

依据见 [frontend/src/api/data.ts:13](../frontend/src/api/data.ts#L13) · [frontend/src/views/DataView.vue:45](../frontend/src/views/DataView.vue#L45) · [frontend/src/views/DataView.vue:64](../frontend/src/views/DataView.vue#L64) · [frontend/scripts/ui_check.mjs:418](../frontend/scripts/ui_check.mjs#L418) · [frontend/scripts/ui_check.mjs:419](../frontend/scripts/ui_check.mjs#L419) · [frontend/nginx.conf:18](../frontend/nginx.conf#L18)。

**17. 独立验收脚本曾漏掉边界数据（已修复并复测）**

旧对账上界只写到秒，会漏掉 23:59:59.500000 的订单。滞销对账还曾把每个档口的菜品数固定为 15，并跳过停业日拼凑七天。现在按实际菜单和最后七个自然日逐菜校验，末秒包含到 999999 微秒，浪费预警逐项比对完整名单。受影响的是对账工具，不能由此推断已归档报表也有同样错误。

依据见 [backend/scripts/verify_m2.py:29](../backend/scripts/verify_m2.py#L29) · [backend/scripts/verify_m2.py:34](../backend/scripts/verify_m2.py#L34) · [backend/scripts/verify_m2.py:121](../backend/scripts/verify_m2.py#L121) · [backend/tests/test_analysis_api.py:151](../backend/tests/test_analysis_api.py#L151) · [backend/tests/test_analysis_api.py:177](../backend/tests/test_analysis_api.py#L177)。

**18. 九组对照中有八组未达到 100 倍（部分达标）**

5 轮配对中，重复回测的中位数加速 169.04 倍。完整流程首次达到 100 倍需要在 54.73 ms 内完成。对比本机 bcrypt 成功验密的五次观测，中位数为 200.10 ms，最短为 198.14 ms。仅验密就已超出预算。此次保留了密码验证、结果写库和浏览器实际渲染。

依据见 [docs/benchmarks/workflows-paired.json:20](benchmarks/workflows-paired.json#L20) · [docs/benchmarks/verification.json:814](benchmarks/verification.json#L814) · [backend/app/core/security.py:16](../backend/app/core/security.py#L16) · [frontend/scripts/measure_flow.mjs:14](../frontend/scripts/measure_flow.mjs#L14)。

### 低风险

**19. Windows 实例标记存在读写竞争（已修复并复测）**

并发读取与回收 backend.pid 时曾出现共享冲突和退出确认超时。现在仅有限重试，每次删除前重新核对实例。临时目录连续 25 轮通过，永久权限错误仍会向上报告。

依据见 [backend/scripts/dev.py:29](../backend/scripts/dev.py#L29) · [backend/scripts/dev.py:53](../backend/scripts/dev.py#L53) · [backend/tests/test_development_tools.py:81](../backend/tests/test_development_tools.py#L81) · [docs/benchmarks/verification.json:793](benchmarks/verification.json#L793)。

**20. 已安装版本有更新（持续维护）**

以下为前次依赖审计快照，未在 1.0.1 重新查询全部公告。PyPI 逐一核对 51 个已安装发行包，21 个有新版，0 个查询失败，未命中未撤回公告或撤回发行。npm 官方审计返回 0 项，11 个前端直接依赖存在新版。版本差距包含 TypeScript 大版本，需按兼容性分批升级。未核验基础镜像全部操作系统组件。

依据见 [docs/benchmarks/verification.json:829](benchmarks/verification.json#L829) · [docs/benchmarks/verification.json:886](benchmarks/verification.json#L886) · [docs/benchmarks/verification.json:913](benchmarks/verification.json#L913) · [docs/benchmarks/verification.json:930](benchmarks/verification.json#L930)。

**21. 生成核心已移入应用层，部分服务仍自行提交（持续维护）**

HTTP 与 CLI 现已共用应用层的模拟生成服务。回测等服务仍自行提交，工具执行依赖外层事务与连接绑定，保持业务、日志和审计一致。调整提交边界时，应保留不同写入阶段的故障注入和新连接读盘测试。

依据见 [backend/app/services/data_service.py:28](../backend/app/services/data_service.py#L28) · [backend/scripts/generate_data.py:12](../backend/scripts/generate_data.py#L12) · [backend/app/services/simulation.py:112](../backend/app/services/simulation.py#L112) · [backend/app/agent/engine.py:116](../backend/app/agent/engine.py#L116) · [backend/app/services/forecast_service.py:215](../backend/app/services/forecast_service.py#L215) · [backend/tests/test_agent_recovery.py:205](../backend/tests/test_agent_recovery.py#L205)。

### 性能对照与验收边界

**1.0.0 桌面启动历史对照。** 同一程序复制到六个互相独立的临时目录，轮换两种版本的先后顺序。仅对照组省略第三方预编译字节码。从启动到新工作区可输入的中位数为 8.938 → 5.250 秒，缩短 41.26%。含复制示例库、界面加载和自动检测，不含解包及复制应用目录，未清空系统缓存。该结果仅代表本机三轮观测。[desktop/verify.py:295](../desktop/verify.py#L295) · [docs/benchmarks/desktop.json:119](benchmarks/desktop.json#L119)

**1.0.1 的独立复核。** 从正式目录再次启动后，窗口、单实例、样本库、退出与端口释放均通过。Web 版另为每个场景重建独立的 180 天模拟库，首次和更新后各试一次，重复阶段取 5 次的中位数。三组更新后的七表指纹、末次业务结果均与前次五轮记录一致。跨版本比较前校验新回测的身份快照，再对齐共有字段。未同时重测旧版，不能据此重新计算倍数。[docs/benchmarks/desktop-1.0.1.json:415](benchmarks/desktop-1.0.1.json#L415) · [backend/scripts/benchmark_workflows.py:30](../backend/scripts/benchmark_workflows.py#L30) · [backend/scripts/benchmark_workflows.py:51](../backend/scripts/benchmark_workflows.py#L51)

| 1.0.1 快检，毫秒 | 首次 | 重复中位数 | 更新后 |
| --- | ---: | ---: | ---: |
| 单菜回测含入库 | 272.42 | 5.26 | 97.38 |
| 已登录打开看板 | 504.97 | 292.51 | 318.59 |
| 登录至周报显示 | 1419.01 | 853.90 | 1118.02 |

**以下九组为桌面接入前的 Web 优化基线。** 包含浏览器或服务端对应业务操作，不能用来推算原生窗口的启动速度。

单位为毫秒。每格依次列出改造前中位数、改造后中位数和两者之比。新旧工作树使用同一驱动和 Python 环境，前端各自按锁文件构建。每轮轮换场景顺序和先运行的版本。每轮为每个场景的每个版本启动独立进程，生成相同的 180 天临时库，测首次 1 次、重复 5 次和更新后 1 次。共 30 个进程，记录 210 次操作的耗时。[docs/benchmarks/workflows-paired.json:5](benchmarks/workflows-paired.json#L5) · [docs/benchmarks/workflows-paired.json:20](benchmarks/workflows-paired.json#L20) · [backend/scripts/benchmark_workflows.py:259](../backend/scripts/benchmark_workflows.py#L259)

| 操作 | 首次（各 5 次） | 重复（各 25 次） | 更新后首次（各 5 次） |
| --- | ---: | ---: | ---: |
| 单菜品 14 天回测含入库 | 815.66 → 224.73（3.63×） | 835.06 → 4.94（169.04×） | 793.57 → 81.94（9.68×） |
| 已登录后打开看板 | 2848.48 → 790.53（3.60×） | 2468.88 → 354.74（6.96×） | 2611.60 → 364.00（7.17×） |
| 登录至周报显示的完整流程 | 5473.24 → 1777.89（3.08×） | 4931.34 → 966.21（5.10×） | 4941.94 → 1201.94（4.11×） |

- **计时范围。** 单菜回测从调用服务开始，计时到结果写库并返回。看板从已登录导航到金额、四个画布出现且遮罩消失。完整流程从登录请求开始，经过看板、API 回测与详情、规则助手事件流，直到新周报标题可见。每次浏览器操作使用新上下文。更新在计时前给符合条件的一条明细增加一份并同步金额。未计造数、服务启动或外部模型耗时，未清操作系统页缓存。[backend/scripts/benchmark_workflows.py:162](../backend/scripts/benchmark_workflows.py#L162) · [backend/scripts/benchmark_workflows.py:179](../backend/scripts/benchmark_workflows.py#L179) · [frontend/scripts/measure_flow.mjs:14](../frontend/scripts/measure_flow.mjs#L14) · [frontend/scripts/measure_flow.mjs:24](../frontend/scripts/measure_flow.mjs#L24) · [frontend/scripts/measure_flow.mjs:36](../frontend/scripts/measure_flow.mjs#L36) · [frontend/scripts/measure_flow.mjs:47](../frontend/scripts/measure_flow.mjs#L47)

- **数据与结果核验。** 计时结束后按主键逐行核对更新后的七张经营表，排除自动生成的菜品创建时间，30 份指纹相同。各场景还分别核对末次回测与详情（去掉时间戳）、看板概览与趋势及热力和档口前八、归档周报正文。缺样本、无效耗时、数据或指定输出不一致时拒绝报告倍数。校验范围未覆盖整站每一次响应。[backend/scripts/benchmark_workflows.py:30](../backend/scripts/benchmark_workflows.py#L30) · [backend/scripts/benchmark_workflows.py:223](../backend/scripts/benchmark_workflows.py#L223) · [docs/benchmarks/workflows-paired.json:206](benchmarks/workflows-paired.json#L206) · [docs/benchmarks/workflows-paired.json:207](benchmarks/workflows-paired.json#L207) · [backend/tests/test_development_tools.py:222](../backend/tests/test_development_tools.py#L222)

- **波动。** 五轮各自计算时，重复回测的加速范围为 141.14 至 282.96 倍。主表按全部有效样本的中位数计算。首次和更新后每版各 5 个样本，无法据此推断长期分位数。[探索轮](benchmarks/workflows-exploratory.json) 的第 2 轮曾与后端测试并行，单独存档。上表采用代码冻结后独立串行复测的结果，未混入探索轮样本。[docs/benchmarks/workflows-exploratory.json:2](benchmarks/workflows-exploratory.json#L2) · [docs/benchmarks/workflows-paired.json:96](benchmarks/workflows-paired.json#L96) · [docs/benchmarks/workflows-paired.json:183](benchmarks/workflows-paired.json#L183)

### 哪些阶段限制了提速

单独增加 3 个进程、21 次操作，保留相同原始输入、更新以及校验规则。记录应用函数的实际调用次数和页面各阶段耗时。下列诊断只有一轮，未计入上表。浏览器网络请求和渲染可能重叠。[docs/benchmarks/workflows-profile.json:8](benchmarks/workflows-profile.json#L8) · [docs/benchmarks/workflows-profile.json:15](benchmarks/workflows-profile.json#L15)

- **回测。** 按上表基线计算，首次和更新后要达到 100 倍，分别需在 8.16 和 7.94 ms 内结束。诊断中首次三个餐段的实际拟合合计 230.84 ms，修改训练期明细后重新拟合一个餐段，用时 59.39 ms。五次重复均跳过拟合，计算返回至完成入库、构造响应的中位耗时为 4.89 ms。[backend/app/analytics/forecast.py:32](../backend/app/analytics/forecast.py#L32) · [backend/app/services/forecast_service.py:200](../backend/app/services/forecast_service.py#L200) · [backend/app/services/forecast_service.py:215](../backend/app/services/forecast_service.py#L215) · [docs/benchmarks/workflows-profile.json:29](benchmarks/workflows-profile.json#L29) · [docs/benchmarks/workflows-profile.json:86](benchmarks/workflows-profile.json#L86)

- **看板和周报。** 重复打开看板的百倍预算为 24.69 ms。诊断中导航调用和返回后等到看板可见的中位耗时分别为 93.24、228.99 ms。每次只发出一次看板汇总请求，重复阶段该请求的中位耗时为 55.30 ms。完整流程重复阶段的登录和周报步骤分别为 245.03、392.71 ms。周报步骤包含切换页面、点击、写入和渲染。[docs/benchmarks/workflows-profile.json:102](benchmarks/workflows-profile.json#L102) · [docs/benchmarks/workflows-profile.json:202](benchmarks/workflows-profile.json#L202) · [frontend/scripts/measure_flow.mjs:25](../frontend/scripts/measure_flow.mjs#L25) · [frontend/scripts/measure_flow.mjs:42](../frontend/scripts/measure_flow.mjs#L42)

- **建库代价。** 正式配对测试还记录了 30 次模拟数据生成。基线和交付版各 15 个样本，180 天首次生成中位数为 17.03 → 17.27 秒。交付版增加了持久汇总、来源和写入完整性检查。这组实测未显示造数提速。[docs/benchmarks/workflows-paired.json:82](benchmarks/workflows-paired.json#L82) · [backend/scripts/benchmark_workflows.py:128](../backend/scripts/benchmark_workflows.py#L128) · [backend/app/services/simulation.py:88](../backend/app/services/simulation.py#L88)

### Docker 静态资源传输

构建阶段生成 JS、CSS 的 gzip 文件，保留未压缩版本。Nginx 只在静态资源路径启用编码协商。用同一构建验证 identity、gzip、明确拒绝 gzip 三种请求，检查缓存、类型和解压后内容。1.0.1 的 56 个文件响应体合计为 1,899,243 → 579,651 字节，减少 69.48%。HTML 直接声明的 4 个文件为 610,957 → 141,013 字节，减少 76.92%。[docs/benchmarks/desktop-1.0.1.json:223](benchmarks/desktop-1.0.1.json#L223) 字节降幅不能直接换算为页面提速。上表的计时服务直接托管构建产物，没有使用此项代理优化。参见 [Nginx 预压缩说明](https://nginx.org/en/docs/http/ngx_http_gzip_static_module.html)。[frontend/Dockerfile:14](../frontend/Dockerfile#L14) · [frontend/nginx.conf:23](../frontend/nginx.conf#L23) · [backend/scripts/verify_compose.py:160](../backend/scripts/verify_compose.py#L160) · [docs/benchmarks/verification.json:1042](benchmarks/verification.json#L1042) · [backend/scripts/benchmark_workflows.py:133](../backend/scripts/benchmark_workflows.py#L133)

### 数据生成与重建复测

模拟服务预先计算累计权重，保持原随机抽样次序。支持批量返回主键的 SQLite 使用多行写入并核验主键集合，兼容分支在驱动能报告可靠行数时核对写入量。保留默认页缓存、日志、同步和外键配置。参见 [SQLAlchemy 批量写入说明](https://docs.sqlalchemy.org/en/21/core/connections.html#batched-mode-operation)。[backend/app/services/simulation.py:143](../backend/app/services/simulation.py#L143) · [backend/app/services/simulation.py:200](../backend/app/services/simulation.py#L200) · [backend/app/services/simulation.py:272](../backend/app/services/simulation.py#L272) · [docs/benchmarks/generation.json:94](benchmarks/generation.json#L94)

| 天数 | 订单数 | 明细数 | 拆分前首次 / 重建（秒） | 交付版首次 / 重建（秒） |
| ---: | ---: | ---: | ---: | ---: |
| 45 | 77,647 | 124,338 | 4.992 / 28.881 | 4.578 / 5.776 |
| 180 | 259,949 | 416,035 | 88.904 / 96.595 | 17.433 / 20.364 |
| 365 | 606,335 | 970,123 | 未测 | 40.226 / 46.972 |

此处对照为引入汇总和事务保护后、拆分生成服务前的中间版本，与五轮配对的 Git 基线不同。每种条件只测一次，用于定位瓶颈。45 天和 180 天的前后版本七表指纹均一致。365 天覆盖页面允许的最大时长，首次和重建的指纹一致。重建前另插入一个历史回测点，重建后确认实际量和菜品编号保留。每次均检查外键、完整性、销量、金额、小时汇总和未刷新日期。[docs/benchmarks/generation.json:20](benchmarks/generation.json#L20) · [docs/benchmarks/generation.json:41](benchmarks/generation.json#L41) · [docs/benchmarks/generation.json:59](benchmarks/generation.json#L59) · [backend/app/api/modules/data.py:20](../backend/app/api/modules/data.py#L20)

**实跑反例。** 临时库中的测试触发器跳过第一条浪费记录，旧生成器报告 120 条，实际只有 119 条，来源种子从 42 变为 43。交付版两种写入路径都会拒绝提交，保留 120 条、种子 42 和旧版本号。对应属性还会轮流让其他六张经营表漏写一行。[docs/benchmarks/generation.json:73](benchmarks/generation.json#L73) · [backend/tests/test_generator.py:167](../backend/tests/test_generator.py#L167) · [backend/tests/test_generator.py:69](../backend/tests/test_generator.py#L69)

### 回测与业务核对

- 同一模拟库中，2026-10-08 至 2026-11-06 的看板营收为 1,424,218 元，订单、毛利率、浪费率和排行与独立计算对账。四阶段分别通过 10、17、15、12 项。[docs/benchmarks/verification.json:630](benchmarks/verification.json#L630) · [docs/benchmarks/verification.json:650](benchmarks/verification.json#L650) · [docs/benchmarks/verification.json:671](benchmarks/verification.json#L671) · [docs/benchmarks/verification.json:693](benchmarks/verification.json#L693)
- 120 道菜 × 3 个餐段 × 14 天共 5,040 个点。350 条序列使用 Holt-Winters，10 条回退。在相同的 350 条序列上，相比季节朴素基线，MAE 从 3.622 份降至 3.024 份，降低约 16.5%，MAPE 从 57.62% 降至 48.47%。15.8 份的日节约量仅为模拟测算。默认优化结果为保留 72、推广 24、汰换 24。[docs/benchmarks/verification.json:673](benchmarks/verification.json#L673) · [docs/benchmarks/verification.json:676](benchmarks/verification.json#L676) · [docs/benchmarks/verification.json:682](benchmarks/verification.json#L682)
- Edge 在 1440 × 900 与 390 × 844 两种视口进行检查。工单闭环后比对页面与数据库的五条事件、六项指标，导出文件与归档正文逐字相同。Docker 新卷另生成 77,647 单，复查代理、登录、上传、助手、重建历史及重启持久性。隔离项目的容器、临时卷、网络及两个自建镜像均已清理。[backend/scripts/verify_compose.py:152](../backend/scripts/verify_compose.py#L152) · [docs/benchmarks/verification.json:1038](benchmarks/verification.json#L1038) · [docs/benchmarks/verification.json:23](benchmarks/verification.json#L23) · [docs/benchmarks/verification.json:629](benchmarks/verification.json#L629) · [docs/benchmarks/verification.json:750](benchmarks/verification.json#L750) · [docs/benchmarks/verification.json:755](benchmarks/verification.json#L755) · [docs/benchmarks/verification.json:1026](benchmarks/verification.json#L1026)

### 重复、死代码、命名与未完成项

| 检查 | 结论与限制 | 证据 |
| --- | --- | --- |
| 重复代码 | 包含应用、测试、脚本、前端和桌面 C# 及 NSIS 文件。去掉空行、独立注释和首尾空白，连续五行相同的后续副本计入重复，重叠行只算一次。改造前 7,154 行中有 214 行，当前 15,376 行中有 103 行。重复行净减 111 行，降幅 **51.87%**。总代码量增加，语义重复未计入 | [backend/scripts/audit_duplication.py:7](../backend/scripts/audit_duplication.py#L7) · [backend/scripts/audit_duplication.py:27](../backend/scripts/audit_duplication.py#L27) · [backend/scripts/audit_duplication.py:34](../backend/scripts/audit_duplication.py#L34) · [docs/benchmarks/desktop-1.0.1.json:112](benchmarks/desktop-1.0.1.json#L112) |
| 死代码 | Ruff、Vue 类型构建与额外的未使用变量、参数检查通过。按名称搜索仅出现一次的候选要排除路由、装饰器和自动注册，例如时区校验器由 Pydantic 调用。运行时动态分支仍可能有未触达代码，完整可达性待确认 | [backend/app/core/config.py:31](../backend/app/core/config.py#L31) · [backend/app/api/__init__.py:14](../backend/app/api/__init__.py#L14) · [docs/benchmarks/verification.json:614](benchmarks/verification.json#L614) · [docs/benchmarks/verification.json:784](benchmarks/verification.json#L784) |
| 命名与层次 | 界面使用“预测备餐”，服务名含 forecast，实际核验的是历史留出期。建议在产品说明和导出中明确区分历史回测、未来预测与执行效果。数据生成入口与应用层的依赖方向见第 21 项 | [frontend/src/router/index.ts:28](../frontend/src/router/index.ts#L28) · [backend/app/services/forecast_service.py:98](../backend/app/services/forecast_service.py#L98) · [frontend/src/views/ForecastView.vue:58](../frontend/src/views/ForecastView.vue#L58) · [backend/app/services/data_service.py:28](../backend/app/services/data_service.py#L28) |
| 待办与缺口 | Python、TypeScript、Vue、MJS 搜索 TODO、FIXME、HACK、NotImplementedError 没有命中。真实模型验收、真实营业数据的成本和效果、跨进程互斥仍待确认 | [docs/benchmarks/verification.json:809](benchmarks/verification.json#L809) · [docs/benchmarks/verification.json:3](benchmarks/verification.json#L3) · [backend/app/api/modules/agent.py:27](../backend/app/api/modules/agent.py#L27) · [backend/app/services/dashboard_service.py:22](../backend/app/services/dashboard_service.py#L22) |
| 凭据 | 当前项目文本与两项本地长配置值比对未命中，特定长字面量检查通过。演示密码公开且另有用途。该范围不覆盖全部提交、短口令、外部部署或未识别格式 | [backend/scripts/scan_secrets.py:21](../backend/scripts/scan_secrets.py#L21) · [backend/scripts/scan_secrets.py:27](../backend/scripts/scan_secrets.py#L27) · [docs/benchmarks/verification.json:787](benchmarks/verification.json#L787) · [backend/app/services/seed.py:11](../backend/app/services/seed.py#L11) |

### 可执行不变量与历史缺陷覆盖

固定 Hypothesis 种子 42，后端 208 项全部通过，耗时 191.62 秒。94 条后端属性通过 1,938 个有效生成样本，另有 52 个无效样本被丢弃，69 个显式 `@example` 单列。桌面服务 8 项通过，含 5 条属性和 109 个有效样本。两组共 99 条属性、2,047 个有效生成样本。前端 11 项 Node 测试覆盖 SSE 分片、乱序、卸载、跨页排序和登录缓存。各层检查有重叠。[docs/benchmarks/desktop-1.0.1.json:66](benchmarks/desktop-1.0.1.json#L66) · [docs/benchmarks/desktop-1.0.1.json:79](benchmarks/desktop-1.0.1.json#L79) · [docs/benchmarks/desktop-1.0.1.json:530](benchmarks/desktop-1.0.1.json#L530) · [docs/benchmarks/desktop-1.0.1.json:572](benchmarks/desktop-1.0.1.json#L572)

桌面接入前另外使用种子 7 和 20261220 验证当时的 69 个属性，分别通过 1,636 个生成样本，丢弃 63 和 47 个无效样本。各轮可能命中相同输入，表中只列种子 42 的样本数。[docs/benchmarks/verification.json:1000](benchmarks/verification.json#L1000)

有限样本能够复现反例、检验给定输入范围和调度，不能证明所有输入下的全部隐含约束。改造前本地仓库只有一个提交。2026-12-22 发布前核对 GitHub，当时主分支共有 6 个提交，其中 3 个明确记录了修复。三项都补了属性回归，旧缺陷单与未公开历史的覆盖率仍为**待确认**。[docs/benchmarks/desktop-1.0.1.json:491](benchmarks/desktop-1.0.1.json#L491) · [docs/benchmarks/desktop-1.0.1.json:495](benchmarks/desktop-1.0.1.json#L495)

| GitHub 历史修复 | 当前回归与边界 | 证据 |
| --- | --- | --- |
| [依赖被错误拼接](https://github.com/GitHubZGJ/canteen-agent/commit/c6a446032d3071faa786fef77fb3d2cc052722c7) | 解析真实清单，覆盖 CRLF、LF 和有无末尾换行，确保 httpx、python-multipart 独立且版本满足约束 | [backend/requirements.txt:12](../backend/requirements.txt#L12) · [backend/tests/test_build_contracts.py:19](../backend/tests/test_build_contracts.py#L19) |
| [容器路径与仓库布局不同](https://github.com/GitHubZGJ/canteen-agent/commit/ac73a980e8b84076bf2f3ed6b7e2b805bad7785d) | 复制真实配置到多个随机深度目录和名为 app 的目录，核对后端路径、项目根和配置位置 | [backend/app/core/config.py:10](../backend/app/core/config.py#L10) · [backend/tests/test_build_contracts.py:38](../backend/tests/test_build_contracts.py#L38) |
| [Linux 原生绑定缺失](https://github.com/GitHubZGJ/canteen-agent/commit/a6a17c8e80ead4a883566429529123c4d8bfc3b8) | 核对 Rolldown 和 Lightning CSS 在 x64、arm64，musl、glibc 下的锁定依赖与完整性字段。当前镜像另经本机 Docker 实跑。其余平台只查锁文件，实际可用性待确认 | [frontend/Dockerfile:1](../frontend/Dockerfile#L1) · [backend/tests/test_build_contracts.py:53](../backend/tests/test_build_contracts.py#L53) · [docs/benchmarks/desktop-1.0.1.json:221](benchmarks/desktop-1.0.1.json#L221) |

下面按发现编号列出常用回归入口。数字索引对应下方属性表，浏览器交互与部署依赖单独验证。

| 发现编号 | 要回归的行为 | 属性序号或检查方式 | 代表性证据 |
| --- | --- | --- | --- |
| 2、6、8 | 会话撤权、并发与审计失败 | 1–10、13–14、55 | [backend/tests/test_agent_recovery.py:183](../backend/tests/test_agent_recovery.py#L183) · [backend/tests/test_agent_recovery.py:205](../backend/tests/test_agent_recovery.py#L205) · [backend/tests/test_auth.py:134](../backend/tests/test_auth.py#L134) |
| 3、10 | 数据来源、重建、迁移回滚 | 19、32–34、45–47、49–50 | [backend/tests/test_cache_properties.py:198](../backend/tests/test_cache_properties.py#L198) · [backend/tests/test_generator.py:116](../backend/tests/test_generator.py#L116) · [backend/tests/test_generator.py:167](../backend/tests/test_generator.py#L167) · [backend/tests/test_legacy_database.py:116](../backend/tests/test_legacy_database.py#L116) |
| 4、5 | 跨日替换、缓存与快照一致性 | 15–18、62、64–65、68 | [backend/tests/test_cache_properties.py:106](../backend/tests/test_cache_properties.py#L106) · [backend/tests/test_cache_properties.py:166](../backend/tests/test_cache_properties.py#L166) · [backend/tests/test_sales_rollup.py:123](../backend/tests/test_sales_rollup.py#L123) · [backend/tests/test_suggestions_api.py:152](../backend/tests/test_suggestions_api.py#L152) |
| 9、12 | 回测留出、缺失数据与工单评估 | 28–31、41、48、54、66–69 | [backend/tests/test_forecast.py:62](../backend/tests/test_forecast.py#L62) · [backend/tests/test_properties.py:42](../backend/tests/test_properties.py#L42) · [backend/tests/test_suggestions_api.py:197](../backend/tests/test_suggestions_api.py#L197) |
| 13、14 | CSV 对账、菜单配额及营养缺失 | 20–21、39、42–44、51–53、59–61、63 | [backend/tests/test_data_api.py:89](../backend/tests/test_data_api.py#L89) · [backend/tests/test_input_boundaries.py:208](../backend/tests/test_input_boundaries.py#L208) · [backend/tests/test_portfolio.py:45](../backend/tests/test_portfolio.py#L45) · [backend/tests/test_properties.py:210](../backend/tests/test_properties.py#L210) |
| 17–19 | 自然日、计时样本、进程回收 | 11–12、23、27 | [backend/tests/test_analysis_api.py:151](../backend/tests/test_analysis_api.py#L151) · [backend/tests/test_analysis_api.py:177](../backend/tests/test_analysis_api.py#L177) · [backend/tests/test_development_tools.py:81](../backend/tests/test_development_tools.py#L81) · [backend/tests/test_development_tools.py:222](../backend/tests/test_development_tools.py#L222) |
| 15、16 | 响应乱序、流中断和重建失败 | Node 的顺序与字节组合、Edge 的七种失败场景 | [frontend/scripts/test_range.mjs:27](../frontend/scripts/test_range.mjs#L27) · [docs/benchmarks/verification.json:609](benchmarks/verification.json#L609) · [frontend/scripts/ui_check.mjs:384](../frontend/scripts/ui_check.mjs#L384) · [docs/benchmarks/verification.json:1063](benchmarks/verification.json#L1063) |
| 7、20 | 依赖版本和已知公告 | 安装版本与公告快照，需定期复查 | [docs/benchmarks/verification.json:825](benchmarks/verification.json#L825) · [docs/benchmarks/verification.json:944](benchmarks/verification.json#L944) |
| 1.0.1 助手授权和日期 | 否定、降级、回测目标与报告区间 | 77–86 | [backend/tests/test_agent_intent.py:45](../backend/tests/test_agent_intent.py#L45) · [backend/tests/test_agent_intent.py:160](../backend/tests/test_agent_intent.py#L160) · [backend/tests/test_agent_intent.py:184](../backend/tests/test_agent_intent.py#L184) |
| GitHub 构建修复 | 依赖、目录与原生绑定 | 87–89 | [backend/tests/test_build_contracts.py:19](../backend/tests/test_build_contracts.py#L19) · [backend/tests/test_build_contracts.py:38](../backend/tests/test_build_contracts.py#L38) · [backend/tests/test_build_contracts.py:53](../backend/tests/test_build_contracts.py#L53) |
| 1.0.1 数据归属与比对 | 版本复核、旧工单、回测身份和跨版本结果 | 90–94 | [backend/tests/test_dataset_integrity.py:71](../backend/tests/test_dataset_integrity.py#L71) · [backend/tests/test_dataset_integrity.py:131](../backend/tests/test_dataset_integrity.py#L131) · [backend/tests/test_development_tools.py:266](../backend/tests/test_development_tools.py#L266) |
| 1.0.1 导入与纠错 | 评价重试、未来日期、旧订单更正及中断回滚 | 95–99 | [backend/tests/test_import_integrity.py:49](../backend/tests/test_import_integrity.py#L49) · [backend/tests/test_import_integrity.py:83](../backend/tests/test_import_integrity.py#L83) · [backend/tests/test_import_integrity.py:140](../backend/tests/test_import_integrity.py#L140) |

<details>
<summary>展开 99 条已运行的属性、有效生成样本数和测试入口</summary>

| 序号 | 被检查的不变量 | 有效样本 | 测试证据 |
| ---: | --- | ---: | --- |
| 1 | 同一会话的并发请求被拒绝且不写入历史，其他会话可继续，结束后释放占用 | 6 | [backend/tests/test_agent_api.py:74](../backend/tests/test_agent_api.py#L74) |
| 2 | 空白消息被拒绝，连续发生流异常后同一会话仍可再次正常响应 | 6 | [backend/tests/test_agent_api.py:114](../backend/tests/test_agent_api.py#L114) |
| 3 | 本轮重复写操作只建一份草稿，模型故障后仍有可恢复答复和审计 | 10 | [backend/tests/test_agent_recovery.py:71](../backend/tests/test_agent_recovery.py#L71) |
| 4 | 缺少订单时，无论是否已有菜单，四种建议信号都不能创建无依据的草稿 | 8 | [backend/tests/test_agent_recovery.py:88](../backend/tests/test_agent_recovery.py#L88) |
| 5 | 周报提交后上游失败不重放 | 5 | [backend/tests/test_agent_recovery.py:100](../backend/tests/test_agent_recovery.py#L100) |
| 6 | 单条模型回复中的多次调用逐项消耗预算 | 8 | [backend/tests/test_agent_recovery.py:115](../backend/tests/test_agent_recovery.py#L115) |
| 7 | 畸形、重复键、非有限或未知参数不能触发默认写入 | 12 | [backend/tests/test_agent_recovery.py:130](../backend/tests/test_agent_recovery.py#L130) |
| 8 | 在工具开始前或提交后断流，只有已完成的草稿、事件、审计和可恢复答复保留 | 10 | [backend/tests/test_agent_recovery.py:169](../backend/tests/test_agent_recovery.py#L169) |
| 9 | 等待中撤权或改密后停止后续操作，先前提交保留 | 12 | [backend/tests/test_agent_recovery.py:183](../backend/tests/test_agent_recovery.py#L183) |
| 10 | 业务、事件、日志、答复和工具审计任一写入失败，只回滚当前工具并保留前序提交 | 20 | [backend/tests/test_agent_recovery.py:205](../backend/tests/test_agent_recovery.py#L205) |
| 11 | 原始 SQL 和看板同时包含末日最后一秒的微秒记录，排除次日零点，覆盖最小和最大日期 | 15 | [backend/tests/test_analysis_api.py:151](../backend/tests/test_analysis_api.py#L151) |
| 12 | 独立滞销对账使用实际档口菜品数与连续七个自然日，空档口、停业日和压线样本不会误报 | 45 | [backend/tests/test_analysis_api.py:177](../backend/tests/test_analysis_api.py#L177) |
| 13 | 仅已提交的改密提高会话版本，回滚不使旧登录失效 | 20 | [backend/tests/test_auth.py:134](../backend/tests/test_auth.py#L134) |
| 14 | 限流窗口只保留最近失败及进行中的尝试 | 30 | [backend/tests/test_auth.py:170](../backend/tests/test_auth.py#L170) |
| 15 | 插入、更新、删除和回滚后，各连接看到正确版本 | 20 | [backend/tests/test_cache_properties.py:31](../backend/tests/test_cache_properties.py#L31) |
| 16 | 日期上界和小时汇总来自同一快照，后续请求能看到新日期 | 8 | [backend/tests/test_cache_properties.py:106](../backend/tests/test_cache_properties.py#L106) |
| 17 | 旧 ORM 实体不会把过期菜名或档口名写入共享缓存 | 6 | [backend/tests/test_cache_properties.py:141](../backend/tests/test_cache_properties.py#L141) |
| 18 | 周报指标与排行不混用两次提交 | 6 | [backend/tests/test_cache_properties.py:166](../backend/tests/test_cache_properties.py#L166) |
| 19 | 仅成功写入的批次更新来源，归档周报保留原文 | 6 | [backend/tests/test_cache_properties.py:198](../backend/tests/test_cache_properties.py#L198) |
| 20 | 评价换行和标记字符不会在周报新增标题、图片或标签，保留原文且操作日志不带正文 | 9 | [backend/tests/test_data_api.py:20](../backend/tests/test_data_api.py#L20) |
| 21 | 同一批和整批重试的重复订单仅接受第一次合法数量，错误行号按原始文件返回 | 8 | [backend/tests/test_data_api.py:89](../backend/tests/test_data_api.py#L89) |
| 22 | 同一模板的独立客户端交错写入时相互隔离 | 5 | [backend/tests/test_development_tools.py:23](../backend/tests/test_development_tools.py#L23) |
| 23 | 短暂的文件冲突后重试重新核验实例，保留后继实例与其停止请求 | 10 | [backend/tests/test_development_tools.py:81](../backend/tests/test_development_tools.py#L81) |
| 24 | 源文件或配置命中密钥时仅报告位置与变量名 | 8 | [backend/tests/test_development_tools.py:150](../backend/tests/test_development_tools.py#L150) |
| 25 | 真实模型验收拒绝缺帧、重复帧、错误、拒权、规则降级和本地合成回答 | 40 | [backend/tests/test_development_tools.py:169](../backend/tests/test_development_tools.py#L169) |
| 26 | 模拟供应商返回异常状态、空答复、坏格式或断网时不泄漏响应，只有有效答复通过探测 | 25 | [backend/tests/test_development_tools.py:200](../backend/tests/test_development_tools.py#L200) |
| 27 | 配对计时按全部样本取中位数，缺轮、重复、无效耗时、经营表或末次结果不一致时拒绝报告倍数 | 30 | [backend/tests/test_development_tools.py:222](../backend/tests/test_development_tools.py#L222) |
| 28 | 缓存拟合与全新拟合一致，修改返回数组不污染后续调用 | 8 | [backend/tests/test_forecast.py:62](../backend/tests/test_forecast.py#L62) |
| 29 | 季节朴素预测只重复训练期最后一周 | 100 | [backend/tests/test_forecast.py:72](../backend/tests/test_forecast.py#L72) |
| 30 | 零销量参与绝对误差，排除在百分比误差之外，全零销量时百分比误差缺省 | 40 | [backend/tests/test_forecast.py:79](../backend/tests/test_forecast.py#L79) |
| 31 | 拟合资格同时满足有效销量日和总销量下限，补零天数不能代替有效销量日 | 32 | [backend/tests/test_forecast.py:95](../backend/tests/test_forecast.py#L95) |
| 32 | 重建分批写入前后中断时，七张经营表指纹、版本和数据来源不变 | 6 | [backend/tests/test_generator.py:69](../backend/tests/test_generator.py#L69) |
| 33 | 历史菜品、档口和食堂身份不能在重建时悄悄改变，失配时整批回滚 | 12 | [backend/tests/test_generator.py:116](../backend/tests/test_generator.py#L116) |
| 34 | 七表任一插入被触发器静默跳过时，多行插入和兼容路径都拒绝提交，旧数据、来源和版本不变 | 14 | [backend/tests/test_generator.py:167](../backend/tests/test_generator.py#L167) |
| 35 | 审计时间按配置的经营时区转换 | 24 | [backend/tests/test_input_boundaries.py:44](../backend/tests/test_input_boundaries.py#L44) |
| 36 | 无效经营时区在配置加载时被拒绝 | 100 | [backend/tests/test_input_boundaries.py:54](../backend/tests/test_input_boundaries.py#L54) |
| 37 | 缺失或超出数据库范围的优化运行编号不会产生工单或操作记录 | 10 | [backend/tests/test_input_boundaries.py:74](../backend/tests/test_input_boundaries.py#L74) |
| 38 | 开始日超出日历下界时拒绝生成与周报，原经营来源和报告均不改变 | 16 | [backend/tests/test_input_boundaries.py:89](../backend/tests/test_input_boundaries.py#L89) |
| 39 | 非法金额或营养值不会使同文件合法行丢失 | 15 | [backend/tests/test_input_boundaries.py:114](../backend/tests/test_input_boundaries.py#L114) |
| 40 | 嵌套深度变化时非有限值均不能写入，已有坏数据仍可安全列出且原始内容保持不变 | 8 | [backend/tests/test_input_boundaries.py:132](../backend/tests/test_input_boundaries.py#L132) |
| 41 | 空区间可序列化，分组与总量一致 | 6 | [backend/tests/test_input_boundaries.py:155](../backend/tests/test_input_boundaries.py#L155) |
| 42 | 超限订单的相邻合法行仍能入库 | 12 | [backend/tests/test_input_boundaries.py:177](../backend/tests/test_input_boundaries.py#L177) |
| 43 | 不同换行方式下，CSV 未闭合引号或超大字段均返回可定位的受控行号错误 | 18 | [backend/tests/test_input_boundaries.py:197](../backend/tests/test_input_boundaries.py#L197) |
| 44 | 同名档口与同档口重名菜品不能将订单或评价错误写入其中一项，失败时批次来源不变 | 10 | [backend/tests/test_input_boundaries.py:208](../backend/tests/test_input_boundaries.py#L208) |
| 45 | 已知无版本布局可反复升级，保留用户与外键完整性 | 22 | [backend/tests/test_legacy_database.py:41](../backend/tests/test_legacy_database.py#L41) |
| 46 | 同名异义视图或触发器不会被错误接管 | 5 | [backend/tests/test_legacy_database.py:89](../backend/tests/test_legacy_database.py#L89) |
| 47 | 旧库接管中断时，表、视图、触发器和版本标记一起回滚，原库可重新升级 | 6 | [backend/tests/test_legacy_database.py:117](../backend/tests/test_legacy_database.py#L117) |
| 48 | 按相同比例扩充样本时均价、毛利率、浪费率和评分不变，基期为零或缺失时不计算环比 | 40 | [backend/tests/test_metrics.py:42](../backend/tests/test_metrics.py#L42) |
| 49 | 保留可归属及无法归属的旧预测点 | 12 | [backend/tests/test_migrations.py:24](../backend/tests/test_migrations.py#L24) |
| 50 | 菜品编号曾非空的中间版本升级后不丢预测点 | 6 | [backend/tests/test_migrations.py:63](../backend/tests/test_migrations.py#L63) |
| 51 | 每个档口从允许汰换的最低分菜品开始消耗名额 | 32 | [backend/tests/test_optimization.py:74](../backend/tests/test_optimization.py#L74) |
| 52 | 等营收时保持固定次序，70% 和 90% 累计边界按整数分比较 | 100 | [backend/tests/test_portfolio.py:45](../backend/tests/test_portfolio.py#L45) |
| 53 | 滞销要求最后七天每天严格低于阈值，窗口外压线、窗口内压线和不足七天分别处理 | 100 | [backend/tests/test_portfolio.py:94](../backend/tests/test_portfolio.py#L94) |
| 54 | 改动留出期销量或浪费不影响训练预测，重复运行独立入库 | 16 | [backend/tests/test_properties.py:42](../backend/tests/test_properties.py#L42) |
| 55 | 没有写权限的角色不能通过工具写入 | 100 | [backend/tests/test_properties.py:80](../backend/tests/test_properties.py#L80) |
| 56 | 未指定菜品时只查最近回测，无记录时也不新增运行 | 66 | [backend/tests/test_properties.py:91](../backend/tests/test_properties.py#L91) |
| 57 | 签名密钥按去空白后的 UTF-8 字节数检查下限 | 100 | [backend/tests/test_properties.py:104](../backend/tests/test_properties.py#L104) |
| 58 | 只有显式开启且用户表为空时才播种，重复启动保留账号 | 14 | [backend/tests/test_properties.py:115](../backend/tests/test_properties.py#L115) |
| 59 | CSV 合法行与错误行守恒，表头空白规范化，错误示例不超过 20 条 | 30 | [backend/tests/test_properties.py:141](../backend/tests/test_properties.py#L141) |
| 60 | 行顺序和权重同比缩放不改变结果，保底菜和档口下限受保护 | 40 | [backend/tests/test_properties.py:159](../backend/tests/test_properties.py#L159) |
| 61 | 拒绝全零、负数和非有限权重 | 4 | [backend/tests/test_properties.py:174](../backend/tests/test_properties.py#L174) |
| 62 | 订单数、营收、趋势、餐段与热力图对账，覆盖无明细订单 | 24 | [backend/tests/test_properties.py:181](../backend/tests/test_properties.py#L181) |
| 63 | 每项营养素只按有该项数值的销售份数加权 | 10 | [backend/tests/test_properties.py:210](../backend/tests/test_properties.py#L210) |
| 64 | 跨日编辑、提交及回滚后，销售汇总与独立原始 SQL 一致 | 30 | [backend/tests/test_sales_rollup.py:77](../backend/tests/test_sales_rollup.py#L77) |
| 65 | 替换冲突隐式删除会使旧日期失效，迁移可修复存量汇总 | 12 | [backend/tests/test_sales_rollup.py:123](../backend/tests/test_sales_rollup.py#L123) |
| 66 | 审批、驳回、执行、评估遵循状态机，非法迁移不增加事件 | 18 | [backend/tests/test_suggestions_api.py:110](../backend/tests/test_suggestions_api.py#L110) |
| 67 | 2 至 6 个同意或驳回请求同时竞争，只有一个成功且最终状态与胜出事件一致 | 12 | [backend/tests/test_suggestions_api.py:138](../backend/tests/test_suggestions_api.py#L138) |
| 68 | 并发审批时工单头部和最后一条事件保持一致 | 8 | [backend/tests/test_suggestions_api.py:152](../backend/tests/test_suggestions_api.py#L152) |
| 69 | 超出日历边界无法组成两个窗口时，评估回滚且之后可重试 | 12 | [backend/tests/test_suggestions_api.py:197](../backend/tests/test_suggestions_api.py#L197) |
| 70 | 仅有效且唯一的菜品行建立食堂和档口，重试不重复创建 | 18 | [backend/tests/test_catalog_bootstrap.py:36](../backend/tests/test_catalog_bootstrap.py#L36) |
| 71 | 空白、控制字符和超长食堂或档口名不会产生空记录 | 10 | [backend/tests/test_catalog_bootstrap.py:62](../backend/tests/test_catalog_bootstrap.py#L62) |
| 72 | 来源、地址或窗口凭据不符及重复安全请求头都不能进入服务 | 40 | [desktop/test_server.py:38](../desktop/test_server.py#L38) |
| 73 | 合法导航与同源请求保留 SSE 分片和窗口安全响应头 | 12 | [desktop/test_server.py:57](../desktop/test_server.py#L57) |
| 74 | 两个工作区首次打开独立，重复打开不会覆盖各自内容 | 15 | [desktop/test_server.py:69](../desktop/test_server.py#L69) |
| 75 | 首次复制在任意数据长度下中断不会发布半份库，可以重试 | 12 | [desktop/test_server.py:86](../desktop/test_server.py#L86) |
| 76 | 工作区参数只接受预设标识，其他字符串不会创建路径 | 30 | [desktop/test_server.py:105](../desktop/test_server.py#L105) |
| 77 | 询问、否定、引用或取消写操作不会创建业务记录 | 30 | [backend/tests/test_agent_intent.py:45](../backend/tests/test_agent_intent.py#L45) |
| 78 | 模型不能把用户的只读问题升级为写操作，失败工具留有审计 | 12 | [backend/tests/test_agent_intent.py:61](../backend/tests/test_agent_intent.py#L61) |
| 79 | 模型故障降级时只执行查询，不能由规则替用户补做写入 | 7 | [backend/tests/test_agent_intent.py:77](../backend/tests/test_agent_intent.py#L77) |
| 80 | 相对日期两端、回答订单量和审计参数与用户请求一致 | 16 | [backend/tests/test_agent_intent.py:94](../backend/tests/test_agent_intent.py#L94) |
| 81 | 明确生成报告时只保存一份指定区间的周报 | 12 | [backend/tests/test_agent_intent.py:111](../backend/tests/test_agent_intent.py#L111) |
| 82 | 明示的起止日包含首尾两天，单一日期只查当天 | 25 | [backend/tests/test_agent_intent.py:123](../backend/tests/test_agent_intent.py#L123) |
| 83 | 非法、混合或不完整的日期表达不能静默退回默认 30 天 | 10 | [backend/tests/test_agent_intent.py:146](../backend/tests/test_agent_intent.py#L146) |
| 84 | 模型漏传或替换区间时仍按用户明确的日期查询或保存周报 | 16 | [backend/tests/test_agent_intent.py:160](../backend/tests/test_agent_intent.py#L160) |
| 85 | 模型不能凭空指定菜品或将其他菜品替换成回测目标 | 8 | [backend/tests/test_agent_intent.py:184](../backend/tests/test_agent_intent.py#L184) |
| 86 | 本地规则和模型只对用户点名的菜品保存回测和审计 | 6 | [backend/tests/test_agent_intent.py:197](../backend/tests/test_agent_intent.py#L197) |
| 87 | 不同换行约定和文件末尾格式均能独立解析 HTTP 客户端和表单解析依赖 | 4 | [backend/tests/test_build_contracts.py:19](../backend/tests/test_build_contracts.py#L19) |
| 88 | 部署目录可任意命名，配置始终从实际文件定位后端与项目根目录 | 14 | [backend/tests/test_build_contracts.py:38](../backend/tests/test_build_contracts.py#L38) |
| 89 | Linux x64、ARM64 的 glibc 与 musl 原生绑定均有匹配锁定版本和完整性字段 | 8 | [backend/tests/test_build_contracts.py:53](../backend/tests/test_build_contracts.py#L53) |
| 90 | 计算后若其他连接提交经营变更，旧版本结果和操作日志都不能写入 | 10 | [backend/tests/test_dataset_integrity.py:71](../backend/tests/test_dataset_integrity.py#L71) |
| 91 | 历史回测的菜名、档口、食堂与实际销量同时冻结 | 6 | [backend/tests/test_dataset_integrity.py:112](../backend/tests/test_dataset_integrity.py#L112) |
| 92 | 整库重建后所有旧工单只读，当期周报排除旧工单 | 10 | [backend/tests/test_dataset_integrity.py:131](../backend/tests/test_dataset_integrity.py#L131) |
| 93 | 普通增量导入不会使当前数据集内的工单失去评估资格 | 5 | [backend/tests/test_dataset_integrity.py:169](../backend/tests/test_dataset_integrity.py#L169) |
| 94 | 跨版本对照保留业务字段与真实销量差异，并拒绝菜品与归属快照不一致 | 18 | [backend/tests/test_development_tools.py:266](../backend/tests/test_development_tools.py#L266) |
| 95 | 评价部分成功后修正并重传，已保存的行不会重复计分 | 18 | [backend/tests/test_import_integrity.py:49](../backend/tests/test_import_integrity.py#L49) |
| 96 | 不同编号的相同评价可以分别计分，同一编号冲突只能入库一次 | 9 | [backend/tests/test_import_integrity.py:70](../backend/tests/test_import_integrity.py#L70) |
| 97 | 未来日期订单不会改变营业日或占用单号，修正后可提交 | 10 | [backend/tests/test_import_integrity.py:83](../backend/tests/test_import_integrity.py#L83) |
| 98 | 更正就餐时间刷新新旧日期，过期核对信息或跨数据集修改被拒绝 | 12 | [backend/tests/test_import_integrity.py:110](../backend/tests/test_import_integrity.py#L110) |
| 99 | 评价导入或订单时间更正中断后，业务数据、派生统计和审计保持一致 | 6 | [backend/tests/test_import_integrity.py:140](../backend/tests/test_import_integrity.py#L140) |

</details>

## 改进建议

优先级按接入真实数据的风险和验证成本排列。以下是接手后的待办与验收条件。

| 优先级 | 建议与负责层 | 可以验收的结果 | 依据 |
| --- | --- | --- | --- |
| P0 · 真实数据接入前 | 部署时隔离演示库、签名密钥和账号，禁用播种，轮换旧账号口令。限制数据重建入口，按使用范围配置 TLS、网络访问和角色 | 从全新业务卷启动，公开演示账号均无法登录。只读账号无法生成、导入或审批。改密后旧令牌失效 | [backend/app/services/seed.py:11](../backend/app/services/seed.py#L11) · [backend/scripts/set_password.py:16](../backend/scripts/set_password.py#L16) · [backend/app/api/modules/data.py:55](../backend/app/api/modules/data.py#L55) · [backend/tests/test_auth.py:115](../backend/tests/test_auth.py#L115) |
| P0 · 数据迁移前 | 对旧库做在线备份和副本升级。保留源文件、批次信息和恢复记录，检查已有重复评价、异常年份及旧版回测归属 | 在独立目录恢复，完整性检查为 ok，外键错误为零，订单、回测点、周报正文与迁移前逐项相符。误配菜品身份时整批拒绝 | [backend/app/core/migrations.py:27](../backend/app/core/migrations.py#L27) · [backend/app/services/simulation.py:104](../backend/app/services/simulation.py#L104) · [docs/benchmarks/verification.json:796](benchmarks/verification.json#L796) · [docs/deployment.md:105](deployment.md#L105) |
| P1 · 桌面分发前 | 在干净 Windows 账户上验证安装、升级、卸载、备份恢复与签名发布 | 保留已有工作区和本地数据，卸载清理程序快捷方式。模型凭据不会进入安装包，升级前完成独立恢复演练 | [desktop/installer.nsi:79](../desktop/installer.nsi#L79) · [desktop/build.py:173](../desktop/build.py#L173) · [docs/benchmarks/desktop-1.0.1.json:5](benchmarks/desktop-1.0.1.json#L5) |
| P1 · 对外宣称业务收益前 | 交易发生时留存成本，记录缺货与营业日完整性，按菜品和档口核对可比窗口。以滚动回测和有对照的试点复核效果 | 调整今日成本不会改变已确认历史毛利。数据不足时暂缓评估。报告列明样本数、缺失日和回退序列 | [backend/app/services/dashboard_service.py:22](../backend/app/services/dashboard_service.py#L22) · [backend/app/services/suggestion_service.py:171](../backend/app/services/suggestion_service.py#L171) · [docs/benchmarks/verification.json:673](benchmarks/verification.json#L673) |
| P1 · 启用模型前 | 明确外部服务的数据授权、允许字段、日志脱敏和保留期。将真实模型验收与规则回退分开 | 获授权的脱敏环境中才能运行真实调用。错误、缺少结束帧、拒权、降级和本地合成答复均不计为模型验收成功 | [backend/app/agent/providers.py:20](../backend/app/agent/providers.py#L20) · [backend/app/agent/engine.py:272](../backend/app/agent/engine.py#L272) · [backend/scripts/verification.py:40](../backend/scripts/verification.py#L40) · [docs/benchmarks/verification.json:3](benchmarks/verification.json#L3) |
| P1 · 横向扩容前 | 将账号限流和会话互斥改为多实例共享。为写工具补跨请求幂等标识和唯一约束 | 两实例同时处理同一请求及超时重试时，业务对象只有一份。权限变更能中止等待中的工具。进程重启后限流窗口仍有效 | [backend/app/services/auth_service.py:22](../backend/app/services/auth_service.py#L22) · [backend/app/api/modules/agent.py:27](../backend/app/api/modules/agent.py#L27) · [backend/app/tools/registry.py:69](../backend/app/tools/registry.py#L69) |
| P2 · 性能 | 扩大首次和更新后的独立样本量，记录各阶段 p50、p95 和数据库写放大。继续分开测量浏览器渲染、验密、模型拟合和入库，保持原计时终点 | 保留环境、原始样本、结果校验值和失败记录。在相同数据与操作下复核，不能用跳过登录、复用页面或取消入库换取倍数 | [backend/scripts/benchmark_workflows.py:162](../backend/scripts/benchmark_workflows.py#L162) · [frontend/scripts/measure_flow.mjs:14](../frontend/scripts/measure_flow.mjs#L14) · [frontend/scripts/measure_flow.mjs:24](../frontend/scripts/measure_flow.mjs#L24) · [docs/benchmarks/verification.json:814](benchmarks/verification.json#L814) · [docs/benchmarks/workflows-paired.json:5](benchmarks/workflows-paired.json#L5) |
| P2 · 工程质量 | 统一服务事务边界，保留写入故障注入和提交后重读。分批更新依赖，并给 CI 增加隔离的浏览器、容器与镜像检查 | 当前属性、写入中断和业务对账继续通过。更新锁文件时给出公告核对结果、页面截图及容器重启记录，可在远端重放 | [backend/app/services/data_service.py:28](../backend/app/services/data_service.py#L28) · [backend/app/agent/engine.py:116](../backend/app/agent/engine.py#L116) · [.github/workflows/ci.yml:23](../.github/workflows/ci.yml#L23) · [.github/workflows/ci.yml:52](../.github/workflows/ci.yml#L52) · [docs/benchmarks/verification.json:825](benchmarks/verification.json#L825) |

用于简历时优先使用[已复测的项目描述](interview.md)。建议同时写清模拟订单规模、回测区间、计时范围和重复次数。按本次证据，可说“单菜品 14 天重复回测含入库中位耗时由 835.06 ms 降至 4.94 ms”。整站百倍提升、真实节约份数和生产使用规模均缺少依据。[docs/benchmarks/workflows-paired.json:28](benchmarks/workflows-paired.json#L28) · [docs/benchmarks/workflows-paired.json:5](benchmarks/workflows-paired.json#L5) · [docs/benchmarks/verification.json:676](benchmarks/verification.json#L676)

## 构建与运行步骤

### Windows 桌面应用

请先下载 [1.0.1 Windows 版](https://github.com/GitHubZGJ/canteen-agent/releases/tag/v1.0.1)，或从源码构建。使用本机构建默认输出目录时，可直接打开 `desktop\dist\CanteenDesk\膳见.exe`，或运行 `desktop\dist\膳见-安装程序.exe`。保留整个应用文件夹。首次运行选择示例食堂，真实数据导入选择“我的食堂”。模型默认关闭。使用手册、源码构建、备份与测试方法见[桌面版手册](desktop.md)。安装包未签名，其他机器上的系统集成待确认。[docs/benchmarks/desktop-1.0.1.json:5](benchmarks/desktop-1.0.1.json#L5) · [docs/benchmarks/desktop-1.0.1.json:13](benchmarks/desktop-1.0.1.json#L13) · [desktop/build.py:209](../desktop/build.py#L209)

升级前请先在旧版对每个工作区分别“另存为备份”，再完全退出并打开新版。回退须使用升级前备份，旧程序与新版库不混用。桌面验证通过临时解包和独立窗口完成，没有执行系统安装和卸载。[docs/benchmarks/desktop-1.0.1.json:5](benchmarks/desktop-1.0.1.json#L5) · [docs/benchmarks/desktop-1.0.1.json:181](benchmarks/desktop-1.0.1.json#L181) · [docs/benchmarks/desktop-1.0.1.json:248](benchmarks/desktop-1.0.1.json#L248)

### Web 服务与前端

下列命令从仓库根目录的 Windows PowerShell 开始。首次安装要能访问依赖仓库。Web 演示可选 Docker 或本地方式，两者默认共用 8000 端口。应用启动时校验签名密钥、执行迁移并按开关播种用户。经营数据需要另行生成或导入。[backend/app/main.py:23](../backend/app/main.py#L23) · [docker-compose.yml:5](../docker-compose.yml#L5) · [docs/deployment.md:3](deployment.md#L3)

### 1. Docker Desktop 本机演示

在新窗口运行 `docker version`，确认有 Server 输出，8000 和 8080 未占用。以下使用独立 Compose 项目 `canteen-demo` 和公开的 `.env.example`，若已有同名项目请换一个项目名。签名密钥只在当前终端有效，模型配置清空。[docker-compose.yml:6](../docker-compose.yml#L6) · [docker-compose.yml:17](../docker-compose.yml#L17) · [docs/deployment.md:7](deployment.md#L7)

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

只在首次创建的空演示卷执行一次。已有食堂数据时，生成器会拒绝重复生成。不要在业务库使用 `--reset`。[backend/scripts/generate_data.py:35](../backend/scripts/generate_data.py#L35) · [backend/app/services/simulation.py:104](../backend/app/services/simulation.py#L104)

```powershell
docker @dc exec -T backend python scripts/generate_data.py --days 180 --seed 42 --end-date 2026-11-06
```

打开[食堂看板](http://127.0.0.1:8080/dashboard)，用公开演示账号 `admin` 和演示密码 `Admin@123` 登录。经理与只读账号见 [README](../README.md)。按[演示脚本](interview.md)走完回测、助手、工单和周报，接口可在 [FastAPI 文档](http://127.0.0.1:8000/docs) 查看。出现问题先看日志，演示结束后在同一窗口停止项目。下面的 `down` 保留命名卷。轮换签名密钥会使旧登录失效。[backend/app/services/seed.py:11](../backend/app/services/seed.py#L11) · [docs/deployment.md:32](deployment.md#L32) · [backend/app/core/security.py:14](../backend/app/core/security.py#L14)

```powershell
docker @dc logs --tail 80 backend frontend
docker @dc down
```

### 2. 本地开发

本次环境为 Python 3.12.3、Node.js 24.11.0、npm 11.12.0。使用 Windows Python 启动器 `py`，也可用已确认版本为 3.12 的 `python` 替代 `py -3.12`。按锁文件安装并构建。[docs/benchmarks/verification.json:16](benchmarks/verification.json#L16) · [frontend/package.json:6](../frontend/package.json#L6) · [backend/requirements-dev.txt:1](../backend/requirements-dev.txt#L1)

```powershell
py -3.12 -m venv backend\.venv
$python = (Resolve-Path .\backend\.venv\Scripts\python.exe).Path
& $python -m pip install -r backend/requirements-dev.txt
& $python -m pip check
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run build
```

在同一窗口创建隔离配置和数据库，先生成经营数据，再启动后端。演示文件保留在被忽略的 `.run` 目录中。后端前台进程可按 Ctrl+C 停止。[backend/app/core/config.py:49](../backend/app/core/config.py#L49) · [backend/scripts/generate_data.py:31](../backend/scripts/generate_data.py#L31) · [backend/app/main.py:23](../backend/app/main.py#L23) · [.gitignore:13](../.gitignore#L13)

```powershell
$run = New-Item -ItemType Directory -Force .run
$id = [guid]::NewGuid().ToString('N')
$env:CANTEEN_ENV_FILE = Join-Path $run.FullName "$id.env"
New-Item -ItemType File -Path $env:CANTEEN_ENV_FILE | Out-Null
$db = (Join-Path $run.FullName "$id.db").Replace('\','/')
$env:DATABASE_URL = "sqlite:///$db"
$env:JWT_SECRET = & $python -c "import secrets; print(secrets.token_urlsafe(48))"
$env:SEED_DEMO_USERS = 'true'
$env:BUSINESS_TIMEZONE = 'Asia/Shanghai'
$env:LLM_API_KEY = $env:LLM_BASE_URL = $env:LLM_MODEL = ''
Push-Location backend
& $python -X utf8 scripts/generate_data.py --days 180 --seed 42 --end-date 2026-11-06
& $python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
Pop-Location
```

另开 PowerShell 窗口，在仓库根目录运行以下命令。打开[本地前端](http://127.0.0.1:5173)，确认 API 代理可用。[frontend/vite.config.ts:18](../frontend/vite.config.ts#L18) · [frontend/package.json:6](../frontend/package.json#L6)

```powershell
npm.cmd --prefix frontend run dev
```

**使用真实数据前**，将 `SEED_DEMO_USERS` 设为 `false`，先在独立业务库启动迁移。确认当前连接的目标库后，运行 `.\backend\.venv\Scripts\python.exe backend/scripts/set_password.py admin` 交互初始化或更新管理员。Docker 项目在同一窗口用 `docker @dc exec backend python scripts/set_password.py admin`。已有演示用户还需分别换密。备份、恢复和时区说明见[部署与恢复](deployment.md)。[backend/scripts/set_password.py:16](../backend/scripts/set_password.py#L16) · [docs/deployment.md:100](deployment.md#L100) · [docs/deployment.md:107](deployment.md#L107)

### 3. 自动测试、静态检查与端到端验收

先执行本地安装步骤。浏览器验收需要 Microsoft Edge 和前端构建产物，容器验收需要 Docker Desktop 以及支持 `!override` 的 Compose。性能及集成脚本使用临时库和独立回环端口。容器脚本会清理自己创建的临时项目、卷和默认镜像。[backend/scripts/benchmark_workflows.py:111](../backend/scripts/benchmark_workflows.py#L111) · [backend/scripts/benchmark_workflows.py:151](../backend/scripts/benchmark_workflows.py#L151) · [backend/scripts/verify_compose.py:130](../backend/scripts/verify_compose.py#L130) · [docs/benchmarks/verification.json:1026](benchmarks/verification.json#L1026)

```powershell
$python = (Resolve-Path .\backend\.venv\Scripts\python.exe).Path
npm.cmd --prefix frontend test
npm.cmd --prefix frontend run build
& $python -m ruff check desktop
& $python -X utf8 -m pytest desktop/test_server.py -q --hypothesis-seed=42 --hypothesis-show-statistics
& $python -m pip check
Push-Location backend
& $python -m ruff check app scripts tests alembic
& $python -X utf8 -m pytest tests -q --hypothesis-seed=42 --hypothesis-show-statistics --tb=short --durations=15 -W error::sqlalchemy.exc.SAWarning -W error::sqlalchemy.exc.SADeprecationWarning
& $python -X utf8 scripts/scan_secrets.py
& $python -X utf8 scripts/audit_duplication.py
& $python -X utf8 scripts/benchmark_workflows.py --acceptance --screenshots ../.run/acceptance-ui
& $python -X utf8 scripts/verify_compose.py
Pop-Location
```

通过标准可与[本轮逐项验收结果](benchmarks/desktop-1.0.1.json)核对。不要在真实数据库直接运行 `verify_m1.py` 至 `verify_m4.py` 或对真实地址运行 `npm run ui:check`，这些流程可能产生业务记录。`--acceptance` 使用离线规则模式。真实模型脚本会把输入发送到配置地址，可能产生费用，本次未执行。[backend/scripts/benchmark_workflows.py:152](../backend/scripts/benchmark_workflows.py#L152) · [docs/benchmarks/verification.json:3](benchmarks/verification.json#L3) · [docs/deployment.md:143](deployment.md#L143)

### 4. 独立复测性能

等其他测试结束后运行。每个场景输出首次、重复和更新后的毫秒样本、各自中位数及最后一次业务输出校验值。可追加 `--scenario forecast`、`--scenario dashboard` 或 `--scenario mixed` 单独复测。[backend/scripts/benchmark_workflows.py:74](../backend/scripts/benchmark_workflows.py#L74) · [backend/scripts/benchmark_workflows.py:162](../backend/scripts/benchmark_workflows.py#L162) · [backend/scripts/benchmark_workflows.py:191](../backend/scripts/benchmark_workflows.py#L191)

```powershell
$python = (Resolve-Path .\backend\.venv\Scripts\python.exe).Path
Push-Location backend
& $python -X utf8 scripts/benchmark_workflows.py --samples 5
Pop-Location
```

### 5. 还原改造前基准

在新的临时克隆上应用[基线差异](benchmarks/before-refactor.patch)，保持当前目录不变。已在隔离克隆复核 `git apply --check` 和实际应用。差异文件 SHA-256 为 `0d08fe888e986896840c1459b39da54b4094ecae69343d77715495d87d25a93f`。下列命令使用当前项目的驱动和 Python 环境，前端按基线锁文件构建。旧版本仅用于隔离对比，不对外提供开发服务。[docs/benchmarks/verification.json:13](benchmarks/verification.json#L13) · [backend/scripts/benchmark_workflows.py:74](../backend/scripts/benchmark_workflows.py#L74) · [backend/scripts/audit_duplication.py:7](../backend/scripts/audit_duplication.py#L7) · [docs/benchmarks/verification.json:944](benchmarks/verification.json#L944)

```powershell
$root = (Get-Location).Path
$before = Join-Path $env:TEMP ("canteen-before-" + [guid]::NewGuid())
$patch = (Resolve-Path docs\benchmarks\before-refactor.patch).Path
git clone --quiet --no-hardlinks $root $before
git -C $before checkout --quiet --detach 4b813f13aa777534eca78cbfb0b9734b3a949ef1
git -C $before apply --check $patch
git -C $before apply $patch
npm.cmd --prefix "$before\frontend" ci
npm.cmd --prefix "$before\frontend" run build
$python = (Resolve-Path .\backend\.venv\Scripts\python.exe).Path
Push-Location backend
& $python -X utf8 scripts/audit_duplication.py $before
& $python -X utf8 scripts/benchmark_workflows.py --compare $before --rounds 5 --samples 5
Pop-Location
```

驱动将进度输出到标准错误，标准输出为 JSON。每轮检查订单数、明细数、七表指纹与末次业务输出，全部一致才汇总倍数。[backend/scripts/benchmark_workflows.py:259](../backend/scripts/benchmark_workflows.py#L259) · [backend/scripts/benchmark_workflows.py:223](../backend/scripts/benchmark_workflows.py#L223)。若锁文件、硬件、浏览器版本或样本规模有变化，应保留环境差异和新样本。排错与备份见[部署手册](deployment.md)，原始范围与口径见[五轮原始数据](benchmarks/workflows-paired.json)。
