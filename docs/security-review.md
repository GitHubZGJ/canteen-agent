# 密钥、输入校验与认证审查

复核于 2026-12-27 至 2026-12-28（UTC）。以 [v1.0.1 的源码提交](https://github.com/GitHubZGJ/canteen-agent/commit/869a44b375dcd486ef1cd355191461f3647b0c1c) 为修复前基线。本轮先报告风险，修复与获准清理的代码一并纳入 [v1.0.2](https://github.com/GitHubZGJ/canteen-agent/releases/tag/v1.0.2)。

**本轮没有在已检查的源码、可达历史或交付目录中命中当前配置的两项密钥。** 优先处理的风险有两项。关闭演示开关后，原公开密码仍可能有效。配置远程明文模型地址时，旧客户端可能通过未加密连接发送凭据。两项均已在 1.0.2 中修复，未发现足以证明实际泄露或账号被滥用的证据。

[1.0.2 正式包与升级验收](benchmarks/desktop-1.0.2.json) · [清理前的安全修复预览验收](benchmarks/security-2026-12.json) · [部署及备份](deployment.md) · [代码清理记录](unused-code.md)

## 检查范围与结论边界

- **源码与历史**　初查包含 245 个受控文件和本地全部引用可达的 9 个提交，共 369 个不同的文件对象、3,947,007 字节。用本机 `.env` 内的 `JWT_SECRET` 与 `LLM_API_KEY` 在内存中做精确比对，另检查常见凭据字面量、私钥文件名及历史示例。未跟踪真实 `.env`。旧签名示例是 28 字节的公开占位值，与当前私有配置不同，无法通过现有 32 字节下限。[docs/benchmarks/security-2026-12.json:8](../docs/benchmarks/security-2026-12.json#L8) · [backend/app/core/config.py:86](../backend/app/core/config.py#L86) · [backend/scripts/scan_secrets.py:24](../backend/scripts/scan_secrets.py#L24)
- **1.0.1 发布物与修复预览构建**　1.0.1 的三个附件本地副本均与[发布清单](benchmarks/desktop-1.0.1.json)的 SHA-256 一致。精确比对覆盖已发布 ZIP 的 7,329 个文件、原桌面解包目录、原 Web 的 57 个文件，以及预览版 Web 的 57 个文件和桌面包的 7,332 个文件。新安装包独立解包后逐文件一致，90 个项目源文件与工作区逐字节一致。[docs/benchmarks/security-2026-12.json:108](../docs/benchmarks/security-2026-12.json#L108) · [desktop/verify.py:160–175](../desktop/verify.py#L160-L175)
- **配置与环境**　本机演示开关已关闭，模型地址使用 HTTPS。实际部署的环境变量、服务器与代理日志、CI 私密设置、旧的已轮换密钥、不可达 Git 对象、第三方留存和真实用户表均待确认。未向模型供应商发送请求，未改动私有配置、业务数据库或原部署卷。精确匹配不能排除被拆分、编码或已经替换的历史凭据。
- **权限范围**　Web 业务路由由 40 个操作增至 41 个，新增退出接口。39 个要求登录，其中 11 个要求经理或管理员。公开业务操作只有 `GET /api/health` 和 `POST /api/auth/login`。此统计不含 FastAPI 自带文档与 OpenAPI，也不含桌面专用路由。桌面入口另核对本机 Host、Origin 和每次启动的随机请求头。[docs/benchmarks/security-2026-12.json:33](../docs/benchmarks/security-2026-12.json#L33) · [backend/tests/test_security_controls.py:52](../backend/tests/test_security_controls.py#L52) · [desktop/server.py:92](../desktop/server.py#L92)

## 修复前发现与当前状态

按修复前风险排序。高风险项能否影响真实用户取决于部署条件。原始证据固定到修复前的 Git 提交，修复与测试链接指向当前工作区。

| 优先级 | 修复前风险及证据 | 当前处理与验证 |
| --- | --- | --- |
| 高，取决于账号状态 | **关闭播种后仍能使用旧演示凭据。** 开关只控制空库是否创建用户，已有公开密码与令牌继续通过认证。[backend/app/main.py:26](https://github.com/GitHubZGJ/canteen-agent/blob/869a44b375dcd486ef1cd355191461f3647b0c1c/backend/app/main.py#L26) · [backend/app/services/auth_service.py:67](https://github.com/GitHubZGJ/canteen-agent/blob/869a44b375dcd486ef1cd355191461f3647b0c1c/backend/app/services/auth_service.py#L67) | 登录与后续鉴权共用账号检查。关闭开关并重启后，仍使用对应公开密码的预置账号与原会话被拒绝。改成独立密码后可登录。[backend/app/services/seed.py:28](../backend/app/services/seed.py#L28) · [backend/app/services/auth_service.py:101](../backend/app/services/auth_service.py#L101) · [backend/tests/test_security_controls.py:79](../backend/tests/test_security_controls.py#L79) |
| 高，取决于模型配置 | **远程明文传输模型密钥。** 基础地址未限制传输协议，模型调用和探测都附带凭据。[backend/app/core/config.py:26](https://github.com/GitHubZGJ/canteen-agent/blob/869a44b375dcd486ef1cd355191461f3647b0c1c/backend/app/core/config.py#L26) · [backend/app/agent/providers.py:22](https://github.com/GitHubZGJ/canteen-agent/blob/869a44b375dcd486ef1cd355191461f3647b0c1c/backend/app/agent/providers.py#L22) · [backend/scripts/probe_llm.py:26](https://github.com/GitHubZGJ/canteen-agent/blob/869a44b375dcd486ef1cd355191461f3647b0c1c/backend/scripts/probe_llm.py#L26) | 远程只接受 HTTPS，HTTP 仅限回环。拒绝 URL 内嵌认证、查询、片段和无效地址，按实际客户端解析结果再核对。密钥限制为适合请求头的可见 ASCII。[backend/app/core/config.py:27](../backend/app/core/config.py#L27) · [backend/app/agent/providers.py:9](../backend/app/agent/providers.py#L9) · [backend/scripts/probe_llm.py:14](../backend/scripts/probe_llm.py#L14) · [backend/tests/test_security_controls.py:247](../backend/tests/test_security_controls.py#L247) |
| 中 | **退出只清本地登录缓存。** Web 令牌位于脚本可读存储，退出后服务端未单独撤销，默认有效期 24 小时。[frontend/src/stores/auth.ts:16](https://github.com/GitHubZGJ/canteen-agent/blob/869a44b375dcd486ef1cd355191461f3647b0c1c/frontend/src/stores/auth.ts#L16) · [frontend/src/stores/auth.ts:19](https://github.com/GitHubZGJ/canteen-agent/blob/869a44b375dcd486ef1cd355191461f3647b0c1c/frontend/src/stores/auth.ts#L19) · [backend/app/core/deps.py:28](https://github.com/GitHubZGJ/canteen-agent/blob/869a44b375dcd486ef1cd355191461f3647b0c1c/backend/app/core/deps.py#L28) | Web 改为同源 HttpOnly Cookie，桌面令牌仅在内存。签发随机会话标识，注销指纹持久化，校验当前角色、版本、过期和撤销状态。等待模型时退出会在下一校验点中止该轮。[backend/app/core/web_session.py:35–42](../backend/app/core/web_session.py#L35-L42) · [backend/app/api/modules/auth.py:39](../backend/app/api/modules/auth.py#L39) · [backend/app/services/auth_service.py:111](../backend/app/services/auth_service.py#L111) · [backend/app/agent/engine.py:117](../backend/app/agent/engine.py#L117) · [backend/tests/test_security_controls.py:372](../backend/tests/test_security_controls.py#L372) |
| 中 | **登录配额可能被提前淘汰。** 队列满后移除较早条目，未保证窗口期内或正在验密的名额保留。[backend/app/services/auth_service.py:41](https://github.com/GitHubZGJ/canteen-agent/blob/869a44b375dcd486ef1cd355191461f3647b0c1c/backend/app/services/auth_service.py#L41) | 满载只回收已过期或空的队列，未知用户名共享有限分组。并发、时钟推进和容量边界均有回归。[backend/app/services/auth_service.py:34](../backend/app/services/auth_service.py#L34) · [backend/tests/test_security_controls.py:182](../backend/tests/test_security_controls.py#L182) · [backend/tests/test_auth.py:191](../backend/tests/test_auth.py#L191) |
| 中 | **写入字段被隐式转换。** 旧模型接受非布尔重建或审批值、布尔菜品编号和空白标题。日期查询也可能接受数字时间戳。[backend/app/api/modules/data.py:23](https://github.com/GitHubZGJ/canteen-agent/blob/869a44b375dcd486ef1cd355191461f3647b0c1c/backend/app/api/modules/data.py#L23) · [backend/app/schemas/suggestions.py:30](https://github.com/GitHubZGJ/canteen-agent/blob/869a44b375dcd486ef1cd355191461f3647b0c1c/backend/app/schemas/suggestions.py#L30) · [backend/app/schemas/common.py:9](https://github.com/GitHubZGJ/canteen-agent/blob/869a44b375dcd486ef1cd355191461f3647b0c1c/backend/app/schemas/common.py#L9) · [backend/app/api/modules/dashboard.py:18](https://github.com/GitHubZGJ/canteen-agent/blob/869a44b375dcd486ef1cd355191461f3647b0c1c/backend/app/api/modules/dashboard.py#L18) | 严格布尔值、正整数编号、日历日期及范围，拒绝多余字段、重复 JSON 键和非有限数。校验登录密码的 UTF-8 字节数，保留原值，不自动截断。[backend/app/schemas/common.py:11](../backend/app/schemas/common.py#L11) · [backend/app/schemas/auth.py:20–24](../backend/app/schemas/auth.py#L20-L24) · [backend/tests/test_security_controls.py:199](../backend/tests/test_security_controls.py#L199) · [backend/tests/test_security_controls.py:338](../backend/tests/test_security_controls.py#L338) |
| 中 | **上传解析先于文件大小检查。** 原路由先接收表单再读文件，直连服务缺少统一的总量边界。[backend/app/api/modules/data.py:62](https://github.com/GitHubZGJ/canteen-agent/blob/869a44b375dcd486ef1cd355191461f3647b0c1c/backend/app/api/modules/data.py#L62) · [backend/app/api/modules/data.py:65](https://github.com/GitHubZGJ/canteen-agent/blob/869a44b375dcd486ef1cd355191461f3647b0c1c/backend/app/api/modules/data.py#L65) | 在解析前限制 JSON 128 KiB、完整表单 6 MiB、查询串 8 KiB，兼顾分块传输。CSV 先完成权限检查再解析，限制为单文件、5 MiB 和 5,000 行。[backend/app/core/request_limits.py:8](../backend/app/core/request_limits.py#L8) · [backend/app/api/modules/data.py:74](../backend/app/api/modules/data.py#L74) · [backend/app/services/data_service.py:38–39](../backend/app/services/data_service.py#L38-L39) · [backend/tests/test_security_controls.py:267](../backend/tests/test_security_controls.py#L267) · [backend/tests/test_security_controls.py:300](../backend/tests/test_security_controls.py#L300) |
| 中，取决于暂存文件 | **打包规则未覆盖部分私钥容器。** 旧后缀判断遗漏部分证书和私钥格式。现有附件未发现对应的私密文件。[desktop/build.py:189](https://github.com/GitHubZGJ/canteen-agent/blob/869a44b375dcd486ef1cd355191461f3647b0c1c/desktop/build.py#L189) | 阻止敏感后缀及用户工作区进入包。只允许指定的 certifi 公共 PEM 证书集，并检查私钥标记。[desktop/build.py:173](../desktop/build.py#L173) · [desktop/test_server.py:156](../desktop/test_server.py#L156) · [desktop/test_server.py:162](../desktop/test_server.py#L162) |
| 低 | **扫描脚本漏查短值。** 旧脚本只比对至少 20 个字符的配置值。[backend/scripts/scan_secrets.py:24](https://github.com/GitHubZGJ/canteen-agent/blob/869a44b375dcd486ef1cd355191461f3647b0c1c/backend/scripts/scan_secrets.py#L24) | 所有非空配置值均参与比对。可追加本地 Git 历史、构建目录和 ZIP，跨块检查 UTF-8 与 UTF-16LE。报告不包含命中行的正文。[backend/scripts/scan_secrets.py:57](../backend/scripts/scan_secrets.py#L57) · [backend/scripts/scan_secrets.py:75](../backend/scripts/scan_secrets.py#L75) · [backend/scripts/scan_secrets.py:98](../backend/scripts/scan_secrets.py#L98) · [backend/tests/test_development_tools.py:168](../backend/tests/test_development_tools.py#L168) |

**兼容性补充**　桌面界面和 Windows 宿主在保存前统一检查密钥。旧连接无效时本地规则仍可工作，原连接文件保留，设置页可重新配置。数据库操作隐藏 SQL 参数，应用异常日志只记录异常类型与必要的定位信息。部署端仍应单独核查 Web 服务器、反向代理和第三方日志。[frontend/src/desktop/DeskSettings.vue:66](../frontend/src/desktop/DeskSettings.vue#L66) · [desktop/host/LocalService.cs:40](../desktop/host/LocalService.cs#L40) · [desktop/server.py:22](../desktop/server.py#L22) · [desktop/test_server.py:136](../desktop/test_server.py#L136) · [backend/app/core/database.py:20](../backend/app/core/database.py#L20) · [backend/app/core/exceptions.py:53](../backend/app/core/exceptions.py#L53)

## 实跑验收

下表记录清理前的修复预览。1.0.2 重新构建并复跑了完整回归，正式附件的 SHA-256、逐项检查和升级记录见[发布验收](benchmarks/desktop-1.0.2.json)。

| 验证面 | 结果 | 关键证据 |
| --- | --- | --- |
| 后端与桌面 Python | 后端 246 项、桌面 11 项通过。共 109 条属性测试，2,183 个有效生成样本、50 个丢弃样本，生成阶段无失败 | [docs/benchmarks/security-2026-12.json:50](../docs/benchmarks/security-2026-12.json#L50) · [backend/tests/test_security_controls.py:144](../backend/tests/test_security_controls.py#L144) · [desktop/test_server.py:136](../desktop/test_server.py#L136) |
| Web 与业务 | Node 14 项通过，严格类型检查、Web 和桌面构建通过。四阶段离线验收分别通过 10、17、15、12 项，Edge 52 项通过 | [frontend/scripts/ui_check.mjs:102](../frontend/scripts/ui_check.mjs#L102) · [frontend/scripts/ui_check.mjs:442](../frontend/scripts/ui_check.mjs#L442) |
| Docker | 12 组通过。Nginx 保留同源端口，已注销 Cookie 在后端重启后仍被拒绝，同时另一会话可继续读取原周报 | [backend/scripts/verify_compose.py:29–40](../backend/scripts/verify_compose.py#L29-L40) · [backend/scripts/verify_compose.py:163–170](../backend/scripts/verify_compose.py#L163-L170) |
| 桌面安装包 | 39 项原生窗口检查通过。覆盖本机凭据、两工作区隔离、备份、CSV 和模拟模型失败回退。预览安装包仅用于本地测试，未签名 | [frontend/scripts/verify_desktop.mjs:137](../frontend/scripts/verify_desktop.mjs#L137) · [frontend/scripts/verify_desktop.mjs:194](../frontend/scripts/verify_desktop.mjs#L194) · [docs/benchmarks/security-2026-12.json:108](../docs/benchmarks/security-2026-12.json#L108) |
| 业务一致性 | 当前源码和发布基线各用 259,949 单及 416,035 条明细，完整流程各执行首次、重复、更新后三个阶段。最终七张经营表与周报校验一致。本次没有据此重新推算性能倍率 | [docs/benchmarks/security-2026-12.json:94](../docs/benchmarks/security-2026-12.json#L94) · [frontend/scripts/measure_flow.mjs:7](../frontend/scripts/measure_flow.mjs#L7) · [frontend/scripts/measure_flow.mjs:25](../frontend/scripts/measure_flow.mjs#L25) |
| 静态检查 | 常规 Ruff、`pip check` 与 `git diff --check` 通过。额外启用未读形参规则出现 17 项，已按调用约定单独分类 | [逐项说明](unused-code.md) |

## 部署与升级建议

1. **先备份，再同步升级前后端。** 新迁移 [backend/alembic/versions/73ea6d93421a_revoked_sessions.py:12–18](../backend/alembic/versions/73ea6d93421a_revoked_sessions.py#L12-L18) 建立注销记录表。已验证临时新库和历史结构升级，未升级真实库。回退使用升级前的受控备份。Web 首次加载清除旧版登录缓存，需要重新登录。仍在使用的旧 Bearer 凭据会按签名、有效期和用户状态检查。若要全部失效，需要轮换签名密钥。
2. **关闭演示开关并轮换默认密码。** 关闭开关保留既有账号，不会永久改变其密码。重新开启会恢复符合其他登录条件的演示账号。正式环境请用[交互改密脚本](../backend/scripts/set_password.py)设置独立密码。若有密钥泄露迹象，先在供应商侧吊销并轮换，随后核对调用记录、部署配置、历史和构建物。[OWASP 密钥管理](https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html)
3. **远程部署使用同源 HTTPS。** 代理应保留外部 Host 和端口，写请求需通过 Origin 校验。浏览器设置会话 Cookie 后还要为后续操作携带绑定标识，避免多个标签页切换账号时误用新身份。当前登录限流只在单进程内生效，进程重启会清空配额。公网或多实例需要独立的网关限流、访问控制和日志脱敏。[frontend/nginx.conf:12](../frontend/nginx.conf#L12) · [backend/app/core/web_session.py:11](../backend/app/core/web_session.py#L11) · [backend/app/core/deps.py:35](../backend/app/core/deps.py#L35) · [OWASP 会话管理](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html) · [来源防护](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html)
4. **保留输入边界测试。** 当前请求体检查仍会在权限检查前接收至多一个受限请求体。并发请求的总内存占用需结合部署实测。外部模型仍应视为独立的数据接收方，真实服务的数据保留策略和费用待确认。[OWASP 输入校验](https://cheatsheetseries.owasp.org/cheatsheets/Input_Validation_Cheat_Sheet.html)

## 本地复核命令

从仓库根目录的 PowerShell 运行。需先按[部署手册](deployment.md)安装依赖。测试使用临时数据库，配置变量只对当前终端生效。扫描脚本直接读取仓库根目录的本地 `.env`，不联网。执行 `--history` 或 `--build` 需要本机至少配置一个非空待比对值。无私有配置时可直接运行不带附加参数的脚本做字面量检查。

```powershell
$python = (Resolve-Path .\backend\.venv\Scripts\python.exe).Path
$env:CANTEEN_ENV_FILE = 'NUL'
$env:DATABASE_URL = 'sqlite://'
$env:LLM_BASE_URL = $env:LLM_MODEL = $env:LLM_API_KEY = ''
& $python -B -X utf8 backend/scripts/scan_secrets.py --history
& $python -B -X utf8 -m pytest desktop/test_server.py -q --hypothesis-seed=42
Push-Location backend
& $python -B -X utf8 -m pytest tests -q --hypothesis-seed=42 --hypothesis-show-statistics -W error::sqlalchemy.exc.SAWarning
Pop-Location
npm.cmd --prefix frontend test
npm.cmd --prefix frontend run build
& $python -B -X utf8 backend/scripts/scan_secrets.py --history --build frontend/dist
& $python -B -X utf8 backend/scripts/benchmark_workflows.py --acceptance
& $python -B -X utf8 backend/scripts/verify_compose.py
```

`--build` 可重复指定干净的构建目录或 ZIP。桌面打包及真实窗口验证见[桌面手册](desktop.md)。测试采用临时卷和本机模拟服务，不需要把真实密钥、数据库或用户目录放入构建目录。
