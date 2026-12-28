# 构建、部署与恢复

以下命令从仓库根目录的 Windows PowerShell 执行。Docker 演示和本地开发任选一种。两者默认都占用 8000 端口。演示只需要本机服务，首次安装或构建仍需访问依赖仓库。已验证的数据库是 SQLite。

## 方式一 · Docker Desktop 演示

打开 Docker Desktop，确认 `docker version` 能显示 Server。下面在新的 PowerShell 窗口中创建一个独立 Compose 项目，使用公开的示例文件和仅本窗口有效的随机签名密钥。它不会读取项目私有 `.env` 或复用默认项目的数据卷。已有同名演示项目请换一个名字，或直接使用原项目的配置。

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

首次创建的空卷只包含表结构和演示用户。生成经营数据需要单独运行下面一条命令。

```powershell
docker @dc exec -T backend python scripts/generate_data.py --days 180 --seed 42 --end-date 2026-11-06
```

打开 [经营看板](http://127.0.0.1:8080/dashboard)，用 `admin` 和 `Admin@123` 登录。可在 [API 文档](http://127.0.0.1:8000/docs) 查看契约。容器内数据库在 `/data/canteen.db`，命名卷由项目名隔离。下次在新窗口重新生成密钥并执行 `up` 会使旧登录失效，数据卷保留。需要固定登录有效期时，应在受保护的部署配置里保存同一随机密钥。

```powershell
docker @dc logs --tail 80 backend frontend
docker @dc down
```

`down` 默认保留命名卷。不要在业务环境附加 `-v`。演示端口默认仅发布到回环地址，变更 `CANTEEN_BIND_HOST` 前先评估访问范围、账号和 TLS。[Compose 配置](../docker-compose.yml) · [Docker 端口发布说明](https://docs.docker.com/engine/network/port-publishing/)

## 方式二 · 本地开发

本次实测 Python 3.12.3、Node 24.11.0。若只有 `python` 命令，确认版本为 3.12 后可用它替代 `py -3.12`。已有可用虚拟环境可跳过创建。`npm ci` 按锁文件重新安装前端依赖。

```powershell
py -3.12 -m venv backend\.venv
$python = (Resolve-Path .\backend\.venv\Scripts\python.exe).Path
& $python -m pip install -r backend/requirements-dev.txt
& $python -m pip check
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run build
```

下列命令每次为演示创建单独的 SQLite 文件，保留在被 Git 忽略的 `.run` 目录。不要把演示账号开关用于已有业务库。需要长期复用同一个演示库时，请保存原路径和签名密钥。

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

另开终端并从仓库根目录执行 `npm.cmd --prefix frontend run dev`。访问 [本地前端](http://127.0.0.1:5173)，Vite 将 `/api` 转给 8000。两个前台进程均可用 Ctrl+C 退出。也可在设置了同一环境的窗口中，进入 `backend` 运行 `.\.venv\Scripts\python.exe scripts/dev.py start`，用 `status` 和 `stop` 管理该实例。脚本用实例标记请求退出，并对 Windows 短暂的文件共享冲突做有限重试。遇到旧版 PID 记录不会强行结束进程。

## 配置与账号

[配置模型](../backend/app/core/config.py) 从进程环境和项目根目录 `.env` 读取，进程环境优先。可通过进程变量 `CANTEEN_ENV_FILE` 指定另一个文件。Docker 仅传入 [Compose](../docker-compose.yml) 明确列出的变量。复制 [.env.example](../.env.example) 时只新建缺失的文件，不要覆盖已有配置，也不要把真实值写入仓库。

| 变量 | 默认或要求 |
| --- | --- |
| `DATABASE_URL` | 本机默认项目 `data/canteen.db`。Compose 固定为 `sqlite:////data/canteen.db` |
| `JWT_SECRET` | 启动必填，去掉两端空白后至少 32 个 UTF-8 字节。应随机生成 |
| `JWT_EXPIRE_HOURS`、`JWT_ALGORITHM` | 默认 24 小时，可配置 1–8,760 小时。仅接受 HS256 |
| `BUSINESS_TIMEZONE` | 默认 Asia/Shanghai，使用 IANA 时区名 |
| `SEED_DEMO_USERS` | 默认 false。仅在隔离的演示库显式开启。关闭后拒绝仍使用对应公开密码的预置账号 |
| `LLM_BASE_URL`、`LLM_API_KEY`、`LLM_MODEL` | 三项齐全才启用外部模型，缺任一项走规则模式。远程地址须为 HTTPS，回环地址支持 HTTP。禁止在地址内嵌凭据、查询和片段。访问密钥只能含可见 ASCII 字符，最长 4,096 字符。地址后追加 `/chat/completions` |
| `AGENT_MAX_STEPS` | 默认 8，可配置 1–64，控制模型单轮的工具调用数 |
| `CANTEEN_BIND_HOST` | Compose 默认 127.0.0.1 |
| `UI_BASE_URL`、`UI_SCREENSHOT_DIR` | 浏览器脚本可覆盖服务地址和截图目录。优先使用下方隔离验收入口 |

本机演示账号为 `admin / Admin@123`、`manager / Manager@123`、`viewer / Viewer@123`。关闭播种并重启后，已有账号仍会保留。仍使用各自公开演示密码的账号将无法登录，原令牌也无法通过检查。已改为独立密码的预置账号可继续使用。正式部署保持 `SEED_DEMO_USERS=false`，完成启动迁移后，用以下命令之一交互初始化管理员或更新密码。

```powershell
.\backend\.venv\Scripts\python.exe backend/scripts/set_password.py admin
docker compose exec backend python scripts/set_password.py admin
```

命令使用当前环境指向的数据库。只有 `admin` 可以由该脚本从零创建，其他名称要求用户已存在。密码至少 12 个字符且不超过 72 个 UTF-8 字节。接手旧演示库时分别轮换三个账号。改密令该用户旧令牌失效，轮换签名密钥会影响所有账号。

### 升级登录与反向代理

1. **先备份，再同步升级后端和前端。** 1.0.2 新增 `revoked_session` 表。前端首次加载会清理旧版登录缓存，请重新登录。升级前签发的 Bearer 令牌仍按签名、有效期、账号状态和版本核验。若有泄露迹象，应立即轮换受影响的密钥，并同步更新使用方。
2. 本机演示使用 `http://127.0.0.1` 或 `http://localhost`。远程浏览器从同一个 HTTPS 站点访问页面和 `/api/`。TLS 可在受信的反向代理终止。代理须保留外部 `Host` 及非默认端口，透传浏览器的 `Origin` 以及会话请求头。默认 Compose 只提供回环 HTTP。对外部署还应限制后端直连、关闭或保护调试文档，并在网关配置独立的流量限制。
3. 使用浏览器的 **退出登录** 会在后端撤销当前会话。若退出时网络中断，请恢复连接后再次退出。已提交的数据不会被撤回。CLI 登录保留原 Bearer 接口，调用 `POST /api/auth/logout` 可注销该令牌。
4. JSON 请求最多 128 KiB，查询串最多 8 KiB。日期使用 `YYYY-MM-DD`。重建和审批开关使用 JSON 布尔值。CSV 只接收单文件表单，完整表单上限 6 MiB，文件上限 5 MiB。详见[安全审查与回归](security-review.md)。

## 数据准备、迁移和备份

- 首次启动自动升级至 [当前迁移](../backend/alembic/versions/73ea6d93421a_revoked_sessions.py)。无版本标记的 SQLite 库先核对结构，未知结构会拒绝接管。不要为绕过报错手工盖章。已标记的历史库仍应先对副本升级、检查外键、比对订单和回测点数。旧库升级后，不能追溯批次的数据来源保留为待确认。没有数据集代次的历史工单保留原状态供查阅，不再允许审批、执行或评估。请使用升级前备份回退，勿用旧版本直接连接升级后的库。
- `generate_data.py` 无 `--reset` 且发现食堂后会拒绝重复生成。重建会替换食堂、档口、菜单、订单、评价、浪费等经营事实。已有回测引用的菜品、档口或食堂身份若不再匹配，整批回滚。匹配时保留回测点和归档周报，老回测缺失的实际量仍会按当前经营数据重算。仅在确认可重建的独立演示库使用。生成界面允许 30–365 天，命令行默认 180 天，截至 2026-11-06。
- CSV [模板](../backend/app/data_templates) 含菜品、订单、评价。空库首次导入菜品时提供归属食堂，按有效记录建立缺少的档口。编码支持 UTF-8 和 GB18030，每次最多 5,000 条数据行且文件不超过 5 MiB。错误示例最多返回 20 条。Nginx 接收 6 MiB 的请求体，给表单边界留空间，文件上限仍由后端检查。[Nginx 文档](https://nginx.org/en/docs/http/ngx_http_core_module.html#client_max_body_size)
- 启用 WAL 时不要在有写入的情况下只复制主文件。下面是本机默认库的 SQLite 在线备份示例，源文件以只读模式打开，备份文件名随机。自定义数据库请改为实际文件路径，另行保管备份。

```powershell
$source = (Resolve-Path .\data\canteen.db).Path
$backup = Join-Path $env:TEMP ("canteen-backup-" + [guid]::NewGuid() + ".db")
& .\backend\.venv\Scripts\python.exe -c "import sqlite3, pathlib, sys; src=sqlite3.connect(pathlib.Path(sys.argv[1]).as_uri()+'?mode=ro',uri=True); dst=sqlite3.connect(sys.argv[2]); src.backup(dst); print(dst.execute('PRAGMA integrity_check').fetchone(), dst.execute('PRAGMA foreign_key_check').fetchall()); dst.close(); src.close()" $source $backup
```

恢复时先停写，在独立目录还原完整备份。在副本上运行迁移、检查完整性、外键和已知经营数字，再切换连接配置。不要把旧库的 WAL 文件和新主文件混用。容器卷需在容器内或挂载该卷的维护环境中备份。[SQLite 在线备份说明](https://www.sqlite.org/backup.html)

## 验收与排错

在已安装开发依赖和构建前端的情况下执行。浏览器步骤使用本机 Microsoft Edge。Docker 验收使用支持 `!override` 的 Compose，检查随机项目、临时卷与回环端口后才启动，退出时只清本次项目的容器和卷。

```powershell
$python = (Resolve-Path .\backend\.venv\Scripts\python.exe).Path
npm.cmd --prefix frontend test
npm.cmd --prefix frontend run build
Push-Location backend
& $python -m ruff check app scripts tests alembic
& $python -X utf8 -m pytest tests -q --hypothesis-seed=42 --hypothesis-show-statistics
& $python -X utf8 scripts/scan_secrets.py
& $python -X utf8 scripts/audit_duplication.py
& $python -X utf8 scripts/benchmark_workflows.py --acceptance --screenshots ../.run/acceptance-ui
& $python -X utf8 scripts/verify_compose.py
Pop-Location
```

| 症状 | 检查点 |
| --- | --- |
| 服务启动就退出 | 先检查签名密钥长度、时区名、目录权限和迁移日志。Compose 运行 `docker compose config --quiet`，避免在共享日志打印展开后的密钥 |
| 提示生成结果待确认 | 页面与代理等待生成响应的上限均为 300 秒。网络断开后后台仍可能完成提交，先核对看板日期、订单量和操作记录。页面不会自动重试，重新勾选重建前请确认备份 |
| 登录成功但没有指标 | 用户播种和经营数据生成是两步。确认生成器与服务连接同一个库 |
| 登录返回 429 | 单进程内按账号限制近期失败或并发请求，等待 60 秒窗口释放后再试 |
| 浏览器检查失败 | 确认 Edge 可执行文件存在、`frontend/dist` 为最新构建，查看脚本输出的失败检查和截图 |
| 数据库版本无法识别 | 备份后在副本核查表结构、外键、检查约束、触发器和视图。不要删表或强制标记 |
| 只有规则答复 | 检查模型三项是否齐全以及会话模式。旧规则会话不会因后来配置密钥自动变为模型会话 |

`verify_m1.py` 至 `verify_m4.py` 单独运行会连接当前数据库，部分阶段写入业务记录。`npm run ui:check` 直接指向服务时也会产生数据。优先使用上面的 `--acceptance`，它在临时库中关闭外部模型。`verify_m4.py --live-llm`、`probe_llm.py` 和 `smoke_llm_agent.py` 涉及真实服务，可能传输输入或经营摘要并产生费用，只在明确允许的脱敏环境使用。

## 验证静态资源传输

前端镜像在构建时为 JS 和 CSS 生成 gzip 文件。Nginx 只在 `/assets/` 启用[预压缩文件协商](https://nginx.org/en/docs/http/ngx_http_gzip_static_module.html)，保留原文件。接口响应和 SSE 沿用原配置。替换 Nginx 基础镜像时，应确认它包含 `http_gzip_static_module`。

在仓库根目录执行 `.\backend\.venv\Scripts\python.exe -X utf8 backend/scripts/verify_compose.py`。脚本构建隔离项目，按文件验证 `identity`、`gzip` 和 `gzip;q=0, identity` 三种请求的响应、缓存与正文一致性，再测试业务和重启。当前构建的 54 个静态文件响应体合计减少 69.51%。其中 HTML 直接声明的 4 个文件减少 76.92%。详见[验收记录](benchmarks/verification.json)。
