# 1.0.2 代码清理记录

**已按确认范围删除两组代码和三条重复忽略规则。** 保留 12 个 TypeScript 导出类型和 17 个未读形参。[清理前扫描](benchmarks/security-2026-12.json)与[1.0.2 回归](benchmarks/desktop-1.0.2.json)分别记录候选范围和验证结果。仓库外调用、未纳入版本控制的插件和临时脚本不在扫描范围内。

## 已删除的两组代码

| 序号 | 原位置 | 判断依据与保留边界 |
| --- | --- | --- |
| 1 | [旧版响应模块第 2–12 行](https://github.com/GitHubZGJ/canteen-agent/blob/869a44b375dcd486ef1cd355191461f3647b0c1c/backend/app/core/response.py#L2-L12) | 删除无人引用的 `Result` 泛型类、类型变量 `T` 和专用导入，保留 `Any` 与 [`ok()`](../backend/app/core/response.py#L5-L6)。仓库外是否曾直接导入该类待确认。 |
| 2 | [旧版桌面样式第 2–7 行](https://github.com/GitHubZGJ/canteen-agent/blob/869a44b375dcd486ef1cd355191461f3647b0c1c/frontend/src/desktop/font.css#L2-L7) | 删除未被界面使用的 `.ts-title` 及专用变量 `--taste-gap-figtree`。保留 [`@font-face` 和字体数据](../frontend/src/desktop/font.css#L2)、字体许可和[桌面入口的样式导入](../frontend/src/desktop/DeskShell.vue#L16)。 |

另删除 [3 条重复规则](https://github.com/GitHubZGJ/canteen-agent/blob/869a44b375dcd486ef1cd355191461f3647b0c1c/.gitignore#L24-L26) `data/*.db`、`data/*.db-shm` 和 `data/*.db-wal`。保留[覆盖所有目录的数据库忽略规则](../.gitignore#L21-L23)。用 `git check-ignore` 复核，15 个数据库路径仍被忽略，6 个正常文件路径未被误忽略。

## 仅在本模块使用的 12 个导出类型

这些接口都有真实引用。若团队希望减少模块公开的类型，后续可只收窄 `export`，保留声明。编译后的 JavaScript 不包含 TypeScript 接口，不能把此项计为运行时提速。

| 类型 | 声明 | 本文件内的一处使用 |
| --- | --- | --- |
| `ApiResult` | [frontend/src/api/http.ts:5](../frontend/src/api/http.ts#L5) | [frontend/src/api/http.ts:34](../frontend/src/api/http.ts#L34) |
| `KpiValue` | [frontend/src/api/types.ts:12](../frontend/src/api/types.ts#L12) | [frontend/src/api/types.ts:27](../frontend/src/api/types.ts#L27) |
| `SlotItem` | [frontend/src/api/types.ts:18](../frontend/src/api/types.ts#L18) | [frontend/src/api/types.ts:28](../frontend/src/api/types.ts#L28) |
| `SlowMover` | [frontend/src/api/types.ts:72](../frontend/src/api/types.ts#L72) | [frontend/src/api/types.ts:84](../frontend/src/api/types.ts#L84) |
| `WasteDish` | [frontend/src/api/types.ts:87](../frontend/src/api/types.ts#L87) | [frontend/src/api/types.ts:99](../frontend/src/api/types.ts#L99) |
| `ReviewSummary` | [frontend/src/api/types.ts:105](../frontend/src/api/types.ts#L105) | [frontend/src/api/types.ts:115](../frontend/src/api/types.ts#L115) |
| `ForecastMetrics` | [frontend/src/api/types.ts:149](../frontend/src/api/types.ts#L149) | [frontend/src/api/types.ts:165](../frontend/src/api/types.ts#L165) |
| `PrepSuggestion` | [frontend/src/api/types.ts:154](../frontend/src/api/types.ts#L154) | [frontend/src/api/types.ts:173](../frontend/src/api/types.ts#L173) |
| `ForecastPoint` | [frontend/src/api/types.ts:176](../frontend/src/api/types.ts#L176) | [frontend/src/api/types.ts:188](../frontend/src/api/types.ts#L188) |
| `ForecastSeries` | [frontend/src/api/types.ts:184](../frontend/src/api/types.ts#L184) | [frontend/src/api/types.ts:209](../frontend/src/api/types.ts#L209) |
| `OptimizationDish` | [frontend/src/api/types.ts:223](../frontend/src/api/types.ts#L223) | [frontend/src/api/types.ts:240](../frontend/src/api/types.ts#L240) |
| `AgentHistoryMessage` | [frontend/src/api/types.ts:266](../frontend/src/api/types.ts#L266) | [frontend/src/api/types.ts:277](../frontend/src/api/types.ts#L277) |

初查另有 `SessionState`。安全修复后，[frontend/src/stores/session.ts:4](../frontend/src/stores/session.ts#L4) 已由 [frontend/src/api/http.ts:3](../frontend/src/api/http.ts#L3) 导入并在[frontend/src/api/http.ts:13](../frontend/src/api/http.ts#L13)保存每个请求对应的登录状态，因此不再列为候选。

## 不建议删除的 17 个未读形参

Ruff 的附加规则提示参数在函数体里没有读取。逐项核对了调用约定，直接删除可能破坏回调、统一调度或测试替身。

| 数量 | 位置 | 原因 |
| --- | --- | --- |
| 3 | [backend/app/core/analytics_cache.py:40](../backend/app/core/analytics_cache.py#L40)、[backend/app/core/analytics_cache.py:47](../backend/app/core/analytics_cache.py#L47)、[backend/app/core/analytics_cache.py:53](../backend/app/core/analytics_cache.py#L53) | `**kwargs` 接收 SQLAlchemy 元数据事件的附加参数。 |
| 4 | [backend/app/tools/business_tools.py:23](../backend/app/tools/business_tools.py#L23)、[backend/app/tools/business_tools.py:30](../backend/app/tools/business_tools.py#L30)、[backend/app/tools/business_tools.py:80](../backend/app/tools/business_tools.py#L80)、[backend/app/tools/business_tools.py:92](../backend/app/tools/business_tools.py#L92) | 四个只读工具接收统一的 `user` 位置参数。[backend/app/tools/registry.py:68–71](../backend/app/tools/registry.py#L68-L71) 统一传入数据库会话和用户。 |
| 1 | [backend/scripts/benchmark_workflows.py:135–137](../backend/scripts/benchmark_workflows.py#L135-L137) | `page` 对应临时 SPA 路由的路径参数。 |
| 6 | [backend/tests/test_agent_api.py:39](../backend/tests/test_agent_api.py#L39)、[backend/tests/test_agent_api.py:48](../backend/tests/test_agent_api.py#L48)、[backend/tests/test_agent_recovery.py:33](../backend/tests/test_agent_recovery.py#L33) | 三个模拟模型各保留 `messages` 和 `tools`，与[backend/app/agent/providers.py:8](../backend/app/agent/providers.py#L8)的方法签名一致。 |
| 3 | [desktop/test_server.py:24](../desktop/test_server.py#L24)、[desktop/test_server.py:93](../desktop/test_server.py#L93) | 模拟 ASGI 应用接收 `scope` 和 `receive`，故障注入函数接收 `source`。 |

## 清理前的扫描范围与依据

- 对 131 个 Python 文件做 AST 引用检查，交叉核对 718 个函数及异步函数定义和 62 个类定义。单独核对了全局变量、命令行入口、动态注册和测试引用。未找到可确认整文件删除的业务模块。
- 用 TypeScript 编译器解析 54 个前端源码、入口和脚本文件的依赖关系，包括 Vue 脚本块、类型导入与路由动态导入。识别 108 个具名导出声明，全部文件均能从页面、构建或脚本入口到达。未把编译工具 `typescript` 当作未用运行依赖。
- 对照样式中的 119 个不同类名，筛除组件库和 Vue 运行时生成的常见类后，剩下 `.ts-title` 未找到字面引用。核对 5 个 C# 源文件与宿主回调，未发现另一个有充分证据的生产代码候选。运行时动态拼接和仓库外调用仍有静态检查盲区。
- [backend/app/api/__init__.py:13–18](../backend/app/api/__init__.py#L13-L18) 自动加载路由，[backend/app/models/__init__.py:1](../backend/app/models/__init__.py#L1) 注册 ORM 元数据，[backend/app/tools/registry.py:24](../backend/app/tools/registry.py#L24) 注册助手工具。迁移脚本、CLI、测试夹具和回调都不能只因缺少常规函数调用就判为废弃。

## 可重复核对

在 Windows PowerShell 的仓库根目录运行。第一条额外启用未读参数规则，预期列出上述 17 项并返回非零退出码。常规 Ruff 规则、Vue 严格未用检查和前端测试均已通过。

```powershell
.\backend\.venv\Scripts\ruff.exe check --no-cache --select F401,F811,F821,F841,F842,ARG001,ARG002,ARG005 backend/app backend/scripts backend/tests desktop
.\frontend\node_modules\.bin\vue-tsc.cmd --project frontend\tsconfig.json --noEmit --noUnusedLocals --noUnusedParameters --incremental false
git grep -n -E '(^|[^[:alnum:]_])Result([^[:alnum:]_]|$)' -- '*.py'
git grep -n -E 'ts-title|taste-gap-figtree' -- frontend/src desktop/host
git check-ignore -v -- data/sample.db data/sample.db-wal data/sample.db-shm scratch/example.db
```

清理完成后，两条 `git grep` 命令均应无匹配并返回 1。单独对照清理前后版本，57 个 Web 构建文件内容相同，5 个桌面画面逐像素一致。该对照在更新桌面版本号之前完成。1.0.2 随后重新构建并通过全套回归。
