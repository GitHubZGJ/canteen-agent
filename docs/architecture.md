# 校园食堂智能体架构

本项目是一套面向食堂经理的模块化单体。业务主线从订单和评价出发，经经营分析、备餐回测或菜单优化形成建议，经理决定是否执行，最后查看前后指标和周报。演示使用程序生成的经营数据。部署命令见[部署手册](deployment.md)，实测结果和故障证据见[交接报告](handover.md)。

## Windows 桌面入口

[桌面宿主](../desktop/host/Program.cs)按数据目录限定单实例，拉起本机服务并在关窗时回收。示例食堂从随包的模拟库创建，个人工作区从空库开始。两者的订单、历史和连接各自独立。[服务端入口](../desktop/server.py)在业务路由外核对请求来源，加入桌面会话、状态和在线备份接口。桌面模式授予当前 Windows 账户本机管理员角色，供单人使用。多人访问应使用下方 Web 登录流程。

两种界面共用[对话逻辑](../frontend/src/useConversation.ts)和工具记录。首次导入菜品可以显式指定 `canteen_name`，系统仅为合法菜品行创建缺少的食堂和档口。重名、跨食堂冲突和非法金额会作为行级错误，数据库约束失败则整个事务回滚。[建档回归](../backend/tests/test_catalog_bootstrap.py) · [桌面安装、配置与备份](desktop.md)

## 从页面到数据库

```text
Vue 路由、Pinia 登录态与日期范围
    ├─ Axios → JSON API → 参数模型、JWT、角色校验 → 领域服务
    └─ fetch → POST 事件流 → 规则规划器或兼容模型 → 工具注册表 → 领域服务
                                                    ↓
                            SQLAlchemy 查询、pandas 数据帧与纯计算函数
                                                    ↓
                SQLite 订单、菜单、评价、浪费 → 汇总视图、回测点、工单、审计
```

- [应用入口](../backend/app/main.py) 在生命周期内检查签名密钥，升级数据库，按配置决定是否给空用户表播种。路由通过 [include_routers](../backend/app/api/__init__.py) 发现。启动失败应先看配置与迁移错误。
- [前端入口](../frontend/src/main.ts) 注册 Vue、Pinia 和路由。登录之外有八个业务页面，导航定义见 [router/index.ts](../frontend/src/router/index.ts)。Web 首次加载调用 `/api/auth/me` 恢复身份。路由守卫仅负责页面导航，每个受保护请求由后端重新校验登录与角色。
- [HTTP 层](../frontend/src/api/http.ts) 解包 `{code, msg, data}`，401 只清除发起请求时仍有效的那份页面状态，避免旧响应清掉新登录。SSE 走 [fetch 读取器](../frontend/src/api/agentStream.ts)，支持分片、多字节文本和无尾部空行的最后一帧。切换账号时其他标签页重新加载。
- [数据模型](../backend/app/models) 共 22 张 ORM 表，含经营库来源、数据集代次和注销记录。Alembic 版本表、SQLite 分析版本表、变更日表、两张汇总表和两个视图另行管理。已验证的部署组合为 SQLite 与单个 Uvicorn 工作进程。

## 接口和权限

接口统一使用 `/api` 前缀。精确请求结构可在本机 `/docs` 查看。下表中的路径省略该前缀。

| 范围 | 读取 | 写入与约束 |
| --- | --- | --- |
| 健康与登录 | `GET /health` 公开，`GET /auth/me` 需认证 | `POST /auth/login` 根据客户端签发 Cookie 或 Bearer 凭据，`POST /auth/logout` 撤销当前会话 |
| 看板、菜品 | `/dashboard/summary` 及 overview、trend、ranking、heatmap，`/dishes`、options、单品 analysis | 登录用户可读 |
| 分析 | `/analysis/summary` 及 portfolio、waste、reviews、nutrition | 四个标签页的整包来自同一快照 |
| 数据 | `/data/templates/{kind}` | 经理或管理员可生成、导入、按订单号查询并更正就餐时间 |
| 预测、优化 | `/forecast/runs`、`/optimization/runs` 列表及详情 | 经理或管理员发起运行，每次独立留痕 |
| 助手 | `/agent/sessions` 及所属会话 messages | 登录用户只能访问自己的会话，工具单独校验角色 |
| 工单 | `/suggestions` 列表及详情 | 经理或管理员可对当前数据集创建、审批、登记执行、评估 |
| 报告 | `/reports` 列表及详情 | 经理或管理员可生成 `/reports/weekly` |

[错误协议](../backend/app/core/exceptions.py) 中 1001 表示参数或状态不允许，1002 表示资源不存在，2001 表示未通过认证，2002 表示权限不足，3001 表示登录信息错误，3002 表示登录限流，5000 表示未处理的内部错误。会话忙返回 HTTP 409，登录限流返回 429。流开始后的失败通过 `error` 帧提示。

### 登录与会话

[认证服务](../backend/app/services/auth_service.py) 以 bcrypt 验密，对未知账号也执行校验。每个账号在 60 秒内最多保留 8 次失败或仍在进行的尝试，成功释放名额。单进程最多保存 2,048 个配额队列，未知用户名分到 128 个共享组。容量满时只回收已过期或空的队列，正在验密的请求始终占用名额。进程重启会清空限流记录。当前约束用于单进程演示，不能替代网关的全局流量控制。[OWASP 登录限流说明](https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html#login-throttling)

[Web 会话](../backend/app/core/web_session.py)通过 `HttpOnly`、`SameSite=Strict`、路径 `/api/` 的 Cookie 传递凭据，HTTPS 和非回环地址使用 `Secure`。浏览器发送 `X-Canteen-Client: web`，写请求还要通过来源校验。页面用登录响应或身份恢复响应中的会话标识绑定后续请求，跨标签登录后旧页面无法借用新身份写入。脚本通过 Bearer 认证，桌面令牌仅在当前窗口内存中保存。[客户端状态](../frontend/src/stores/session.ts) · [身份校验](../backend/app/core/deps.py)

[登录与退出](../backend/app/api/modules/auth.py)为新登录签发随机 `jti`。退出后，数据库 [revoked_session](../backend/app/models/user.py) 只保存会话指纹和到期时间，重启后仍生效。下一次退出会清理过期记录。历史上内容完全相同的无 `jti` 令牌共享同一指纹。

JWT 的 `sub` 是用户编号，`exp` 是到期时间，`sv` 是会话版本。旧库升级时已有用户以 0 开始，旧令牌缺少 `sv` 时按 0 校验。新建 ORM 账号使用随机起始版本。改密与递增版本在同一事务完成，SQLite 触发器覆盖其他连接对密码摘要的更新。登录后的每次请求都核对当前版本。改密不影响其他账号。[改密脚本](../backend/scripts/set_password.py) · [会话检查](../backend/app/core/deps.py) · [认证回归](../backend/tests/test_auth.py)

## 数据流和一致性

1. [模拟生成服务](../backend/app/services/simulation.py) 供 HTTP 和[命令行](../backend/scripts/generate_data.py) 共用。固定日期、天数和种子后，按累计权重抽样，每批最多 5,000 笔订单，分批写入、整批提交。SQLite 批量返回主键时按集合核对，兼容分支在驱动能提供可靠行数时核对写入量。导入走 [data_service](../backend/app/services/data_service.py)，按档口名定位档口，按档口和菜名定位菜品。重名歧义会报错。结构错误整批拒绝，合法文件中的错误行单独报告。单个订单导入行对应一笔订单和一个明细，重复订单号不会自动合并成多菜订单。
2. [SQLite 汇总](../backend/app/core/sales_rollup.py) 将明细金额转为整数分，按日、档口、菜品、餐段汇总销量和金额，另按日、小时汇总订单数与金额。小时表用左连接计数，保留没有明细的订单。生成和订单导入在写事务内刷新汇总。重建先开启 SQLite 写事务，再延迟外键检查到提交时，并比较重建前后历史回测引用的菜品、档口和食堂身份。编号失配或变成其他菜品时整批回滚。
3. 外部连接写入时，触发器登记旧日期和新日期。读取视图时只合并未变化日期的汇总与变化日期的原始计算结果。`INSERT OR REPLACE` 和 `UPDATE OR REPLACE` 还要登记被隐式删除的冲突行所属日期。可对照 [SQLite 冲突处理说明](https://www.sqlite.org/lang_conflict.html) 和 [SQL 对账测试](../backend/tests/test_sales_rollup.py)。
4. [分析缓存](../backend/app/core/analytics_cache.py) 由七张来源表的触发器更新 16 字节版本标记。键含引擎、函数、版本和参数。在同一读取快照内获取版本和数据，命中时反序列化新对象。最多 32 项，每项上限 1,000,000 字节。大结果不进入该缓存。全局版本会让无关菜品变更也触发重算。
5. [周报](../backend/app/services/report_service.py)、[分析整包](../backend/app/services/analysis_service.py) 和[菜单优化](../backend/app/services/optimization_service.py) 的多次查询共享快照。趋势、热力、工单列表与详情、回测详情、会话历史也按一次读取固定快照，工单和会话不放入分析缓存。周报中的工单状态按生成时全库统计，其他经营指标按所选日期计算。负面评价等外部文本在写入 Markdown 前按行转义，网页再用 DOMPurify 净化。导出文件保留原始周报正文。
6. [迁移入口](../backend/app/core/migrations.py) 对无版本标记的 SQLite 库建立内存参考库，比较已知结构、外键、索引、检查约束、视图和触发器。未知结构拒绝接管。已标记的库走 Alembic 版本链，升级前仍需备份。迁移期间不要同时运行多个实例。

## 指标与算法口径

周报标注来自 [dataset_origin](../backend/app/models/system.py)。模拟生成成功时记录种子、天数与截止日，CSV 有成功行时记录最近一次导入的类型与行数。该记录与经营数据一起提交。老库没有来源记录时标为待确认。它描述通过本项目写入的当前数据集，不能识别绕过应用的外部写入，也不能证明每一行的来源。已归档正文保持不变。

| 项目 | 计算方式与边界 |
| --- | --- |
| 统计区间 | 默认以最新订单日期结束，取最近 30 个自然日。日期两端均包含，单次查询最多 3,660 天。经营时区默认 Asia/Shanghai |
| 营收和客单价 | 营收按订单明细金额求和。客单价除以订单数，订单数不等于就餐人数。成本使用当前菜品成本乘历史销量，未保存逐单成本快照 |
| 毛利率、浪费率、满意度 | 毛利率为毛利除以营收，浪费率为浪费份数除以备餐份数。零分母时两者返回 0。满意度为评分均值，无评价时缺省。环比基期为零或缺失时不显示百分比 |
| 餐段 | 早餐 07–10、午餐 11–14、晚餐 17–20，均含开始小时且不含结束小时。其余时段进入看板的“其他”，回测只含前三类 |
| 组合和预警 | 销量、毛利率分别以中位数切分四象限。ABC 按营收降序，以加入当前菜品前的累计分值比较 70% 和 90% 阈值。滞销要求连续 7 天低于档口当日菜均销量的 20%。浪费预警要求备餐至少 50 份且浪费率大于 15% |
| 回测 | 固定起点留出最后 7–28 天，缺日补零，训练期至少 28 天。有效销量日不足 28 或总销量不足 50 时按档口同餐段日均量分摊。其余尝试周季节 Holt-Winters，数值拟合失败回退到季节朴素基线 |
| 误差和备餐 | MAE 使用全部观测，MAPE 排除实际为零的点。模型和基线在相同可拟合序列上比较。建议备餐向上取整，安全系数 1.0–1.5。上下带取训练期同星期销量差标准差的 1.96 倍，覆盖率待验证 |
| 菜单优化 | 毛利、满意度、营养、低浪费四项做 min-max，默认权重 0.4、0.3、0.15、0.15。得分相同时按菜品编号排序。顶部约 20% 推广，底部约 20% 从低分起选择，保护指定菜品，每个档口至少保留 10 道，原不足 10 道则不汰换 |

实现见 [metrics](../backend/app/analytics/metrics.py)、[portfolio](../backend/app/analytics/portfolio.py)、[waste](../backend/app/analytics/waste.py)、[forecast_service](../backend/app/services/forecast_service.py) 和 [optimization](../backend/app/analytics/optimization.py)。新回测点保存当时实际销量。新运行还保存菜品、档口、食堂身份和数据集代次。未切换数据集时，旧点没有实际量可按当前订单回算并标明数量。归档记录缺失实际量时保留缺失，不从新数据集补算。无法确定菜品归属的旧点单独计数。拟合缓存最多 512 条，键含完整训练序列和预测期，每次发起仍会新增运行与结果。

## 数据集与历史记录

[数据集服务](../backend/app/services/dataset.py)区分日常修改和清空重建。回测和优化在读取快照中取得分析版本与数据集代次，保存前取得 SQLite 写锁并复核。计算期间经营数据变化时返回 HTTP 409，业务结果与成功日志都不会提交。清空重建和代次递增在同一事务内。旧工单只能查阅，当前周报排除这些工单。正常的增量导入不会让现有工单失去评估资格。

[导入服务](../backend/app/services/data_service.py)逐行拒绝未来的就餐日期。更正时校验原订单号、主键、时间和数据集代次，更新新旧日期汇总并保留操作日志。评价优先使用稳定的 `review_id` 去重，缺少编号时使用标准化内容及同批次出现次数。现有历史重复项保留，避免误删。

## 智能体与工单

[编排器](../backend/app/agent/engine.py) 支持规则与 OpenAI 兼容模型。[本轮指令](../backend/app/agent/intent.py)限定可写的工具与回测菜品。查询区间和报告天数以明确的用户输入为准，规则与模型复用同一校验，含糊区间会要求补全。模型出错时只回放已完成的结果或退回只读查询。规则一般最多选择 3 个工具。模型使用最近 10 条消息，每轮实际工具调用数受 `AGENT_MAX_STEPS` 限制。模型重复发出相同写入时，按校验后的参数去重。模型、规则和 HTTP 都复用同一批领域服务。

| 工具 | 行为 |
| --- | --- |
| `query_metrics`、`analyze_portfolio`、`analyze_reviews`、`detect_waste` | 查询经营指标、组合、评价、浪费 |
| `forecast_demand` | 未指定菜品时查最近一次结果，用户明确指定菜品且工具编号一致时可按写权限新建回测 |
| `optimize_menu`、`generate_report` | 分别保存优化运行和周报，需写权限 |
| `create_suggestion` | 仅创建待审批草稿，需写权限 |

[工具注册表](../backend/app/tools/registry.py) 禁止未知字段并校验权限。模型调用前、工具执行前后以及完成答复前均复核本轮账号、角色、会话版本、到期与注销状态。等待期间退出、降权或改密会在下一检查点停止该轮，已完成的提交仍会保留。每次工具的业务写入、审计和可恢复答复一并提交，再发送成功结果事件。后续模型异常时已有成功写入不会重放。提交边界是单个工具，多工具中途失败时前面的成功记录会保留。相同会话的并发保护只在同一进程生效。

[工单状态机](../backend/app/services/suggestion_service.py) 通过带原状态条件的更新竞争一次迁移。路径为 `draft → approved → in_progress → evaluating → closed`，也可 `draft → rejected`。评估把最后两步放在同一事务内。执行日期晚于订单数据时，窗口以最新数据日为锚并在事件注明。前后差异是描述性比较，无法单独证明建议带来的因果收益。
