# 膳见 · 食堂助手 Windows 桌面版 1.0.2

在自己的电脑上打开工作区、查看经营数据、和助手讨论问题。界面从对话开始，左侧保留最近会话和七个经营入口。规则模式可离线运行，模型连接按需开启。Web 版、Docker 部署与桌面版各有自己的运行入口。

![膳见桌面窗口中的新对话、示例食堂和七个经营工具](screenshots/desktop_home.png)

## 升级到 1.0.2

1. **先用旧版备份。** 在用过的每个工作区分别打开“设置 → 常规 → 另存为备份”，将数据库保存到程序目录之外。完全退出旧程序，再安装 1.0.2 或将 ZIP 完整解压到新目录。首次打开工作区时会自动迁移，账户目录不变。
2. 对照营业日、订单量、评价和工单历史。1.0.0 工单缺少可靠的数据集标识，升级后按原状态保留，只可查看。需要继续处理时，请核对依据并在当前数据集重新建单。之后只有清空重建才会切换数据集，正常追加订单仍可继续评估。
3. 迁移不会猜测错误日期、删除已重复的历史评价或覆盖已存回测与报告。发现异常时先保留原始 CSV、备份和旧结果，再按下面步骤更正并重新计算。若需回到旧版，请用升级前的备份恢复旧库，避免用旧程序直接打开升级后的文件。

[1.0.1 → 1.0.2 升级实测](benchmarks/desktop-1.0.2.json)使用旧版在临时工作区导入 1 单、3 份、28.50 元及 2 条评价，再由新版升级并重启。两次均可切换工作区，个人工作区 13 张表逐行一致，外键检查通过。示例工作区保留 259,949 单。

[1.0.0 → 1.0.1 历史演练](benchmarks/desktop-1.0.1.json)使用另一份旧版数据库。升级和重启均保留 13 单、1,052 元。将误录的 2035 年更正为 2026 年后，重复提交被拒绝，审计只有一次更正。演练只使用临时库。

## 第一次打开

在 [GitHub Releases](https://github.com/GitHubZGJ/canteen-agent/releases/tag/v1.0.2) 选择 Windows x64 安装程序或免安装 ZIP。两者均包含应用、运行库与示例数据库。GitHub 自动生成的 Source code 压缩包供源码构建使用。

| 使用方式 | 操作 |
| --- | --- |
| 安装到当前账户 | 双击 [`CanteenDesk-1.0.2-windows-x64-setup.exe`](https://github.com/GitHubZGJ/canteen-agent/releases/download/v1.0.2/CanteenDesk-1.0.2-windows-x64-setup.exe)。安装后从开始菜单打开“膳见”，完成页可选择创建桌面快捷方式 |
| 免安装运行 | 完整解压 [`CanteenDesk-1.0.2-windows-x64.zip`](https://github.com/GitHubZGJ/canteen-agent/releases/download/v1.0.2/CanteenDesk-1.0.2-windows-x64.zip)，进入 `CanteenDesk` 文件夹，双击 `膳见.exe`。请保留整个文件夹，旁边的 DLL、`service` 和资源都要一起移动 |
| 核对下载文件 | 在下载目录打开 PowerShell，执行 `Get-FileHash -Algorithm SHA256 .\CanteenDesk-1.0.2-windows-x64*`，与 [`SHA256SUMS.txt`](https://github.com/GitHubZGJ/canteen-agent/releases/download/v1.0.2/SHA256SUMS.txt) 中的相应文件逐项核对 |

自己从源码构建时，输出目录中的文件名为 `膳见-安装程序.exe` 和 `SHA256.txt`。发布的安装程序使用英文文件名，文件内容与[本次验收的安装包](benchmarks/desktop-1.0.2.json)完全一致。

面向 64 位 Windows，在本机 Windows 11 上完成实测。运行需要 .NET Framework 4.8 和 [Microsoft Edge WebView2 运行时](https://developer.microsoft.com/microsoft-edge/webview2/)。已随包提供 Python、38 个后端运行依赖、编译后的前端和仅含模拟经营数据的示例库。无需另装 Python、Node 或 Docker。安装程序和主程序未做 Authenticode 签名，Windows 可能显示“未知发布者”。校验值只能帮助核对文件是否一致，无法证明发布者身份。

1. 首次打开默认进入“示例食堂”。这里有截至 2026-11-06 的 180 天模拟数据，含 120 道菜、259,949 笔订单与 416,035 条明细。界面右上角显示订单数据截止日。
2. 点击“看经营指标”，按 Enter 发送。展开“查询经营指标”可看到工具、参数和结果摘要。随后打开“查看经营大屏”，对照 30 天营收 ¥1,424,218 和 57,799 笔订单。
3. 按 Ctrl+N 新建对话，输入“帮我创建建议”。助手可保存待审批草稿。进入“建议工单”后由人决定是否采纳、登记执行并评估。
4. 输入“请生成最近 7 天的经营周报”，从回复进入报告中心。点击“导出 Markdown”，使用 Windows 另存为窗口选择位置。单菜预测页展示历史留出期回测，模拟节约量不代表实际经营收益。

![工具调用、金额与进入大屏的操作](screenshots/desktop_chat.png)

## 导入自己的数据

点击左上角工作区名称，选择“我的食堂”并确认切换。首次打开是空库，示例订单、对话和模型配置不会复制过来。切换会重新打开窗口内容，先保存未提交的输入。

进入**数据管理**，按菜品、订单、评价的顺序导入。首次导入菜品时填写“归属食堂”，例如“北苑食堂”。只为通过校验的菜品行建立缺少的食堂和档口。留空时只匹配已有档口。不同食堂间的同名档口或同一档口内的同名菜品均需先消除歧义。

下面两份 CSV 可以单独存成 UTF-8 文本，按顺序导入一个全新的个人工作区。每份文件保留首行列名。

```csv
stall_name,name,price,cost
面食,青菜面,9.50,3
```

```csv
order_no,stall_name,dish_name,quantity,dining_time
N01,面食,青菜面,3,2026-10-03 12:00:00
```

回到对话问“核对刚导入的营收”，应得到一单、28.50 元。桌面验收另加了一条无效菜品行，验证它不会产生空档口。每个订单号只接收一笔单菜品订单。每次最多 5,000 行、5 MiB，支持 UTF-8 和 GB18030。合法行会提交，错误行显示行号和原因，最多展示前 20 条。下载模板后请替换示例行，保持菜品、订单、评价的档口名和菜品名一致。

### 更正与重传

- 新订单的就餐日期不能晚于当前营业日。错误行不占用订单号，改正后可重新导入。旧库已保存的错误日期可从“数据管理 → 更正订单时间”处理。输入原订单号，核对食堂、档口、金额和原时间，填写例如 `2026-10-03 12:00:00`，确认后再查看看板。操作只改就餐时间，订单已变化时需要重新查询。
- 评价模板可填写 `review_id`。建议使用稳定、每条唯一的来源编号，同一评价重传须沿用原编号。不同人的同内容评价请使用不同编号。无编号时按菜品、评分、内容、标签、评价时间和文件内的出现次数识别重复。相同内容在不同文件中恰好相同且没有编号时，无法可靠区分。重复行在结果中提示，不会再次参与平均分。
- 数据重建期间，基于旧数据发起的回测或优化可能提示经营数据已变化。请刷新，核对当前工作区与日期后再提交。旧版工单的操作按钮已停用。

**清空重建会替换当前工作区的经营数据。** 已有自己的数据时，先做备份。演示优先使用“示例食堂”。桌面库和 Docker 卷没有自动同步。

## 快捷键与会话

| 快捷键 | 操作 |
| --- | --- |
| Ctrl+N | 新建对话。首次发送后用问题命名 |
| Ctrl+K | 搜索功能和最近 30 个会话标题。上下选择，Enter 打开，Esc 关闭 |
| Ctrl+B | 收起或展开侧栏 |
| Ctrl+, | 打开设置 |
| Enter / Shift+Enter | 发送 / 换行。中文输入法组词时按 Enter 不提交 |
| 停止按钮 | 中止接收回复。已提交的工具写入可能仍然生效，请先核对历史、工单或周报，避免重复执行 |

窗口内切换会话保留每个会话的草稿。退出应用、切换工作区或更改模型连接会重启工作区，未发出的草稿不会持久化。已入库的消息和工具审计可在下次打开后查看。

## 本地规则与模型连接

默认选择**本地规则**。可以问“最近七天的营收和订单数”或“2026-11-01 至 2026-11-06 的营业额”。最近 N 天以最新订单日结束，“今天”和“昨天”按营业时区计算。遇到不完整日期或混合区间，请分两次写明日期。

需要保存记录时请单独发送明确指令，例如“请生成最近 7 天的经营周报”“创建建议工单”“优化菜单”或“发起菜品 1 的回测”。回测编号要与菜品一致。引用、否定、询问流程不会授权写操作。模型调用失败后，助手只继续查询或展示已完成步骤，写操作请先核对历史。

本地规则按问题选择经营工具。它不提供任意通用问答或编程能力。需要自由表达和多步工具调用时，打开“设置 → 模型连接”，填写兼容 OpenAI Chat Completions 的服务地址、模型名和密钥。地址填写到基础路径，例如 `https://example.com/v1`，程序会追加 `/chat/completions`。远程服务要求 HTTPS，本机测试可使用回环 HTTP。

当前源码在设置界面、Windows 宿主和本机服务校验连接参数。密钥只允许不含空格的可见 ASCII 字符。若旧连接无法解密或不符合当前规则，工作区仍可按本地规则打开。进入“设置 → 模型连接”重新填写，或明确选择停用并删除旧凭据。桌面登录令牌仅放在当前窗口内存中。上述校验随 1.0.2 提供。[审查与验证记录](security-review.md)

保存会重启当前工作区，不会主动发起模型测试。请在输入框左下角选择已设置的模型，并确认相应服务可以接收业务内容。模型会话会发送当前问题、最多 10 条历史消息、工具定义和必要的工具结果。重配服务后继续原模型会话，也可能将该会话历史送往新服务。可先新建对话。远端实际效果、成本、数据保留规则和可用性待确认。

- 模型失败时当轮可回退到本地规则，输入框仍显示下轮将使用的连接。已经执行的工具结果会被保留。
- 选择“停用并删除凭据”后，已有模型对话仍可查看。在旧模型对话继续发送会新建本地会话。
- 模型连接由宿主通过 [Windows ProtectedData](https://learn.microsoft.com/en-us/dotnet/api/system.security.cryptography.protecteddata?view=netframework-4.8.1) 按当前账户保护。普通数据库、导出的备份和周报没有加密。此应用信任当前 Windows 登录账户，请使用独立账户和受控的存储位置。

## 数据、备份与恢复

| 内容 | 默认位置 |
| --- | --- |
| 应用文件 | `%LOCALAPPDATA%\Programs\CanteenDesk` |
| 示例食堂 | `%LOCALAPPDATA%\CanteenDesk\Workspaces\demo` |
| 我的食堂 | `%LOCALAPPDATA%\CanteenDesk\Workspaces\personal` |
| 经营与历史 | 每个工作区的 `canteen.db`，运行中可能另有 `-wal` 和 `-shm` |
| 模型连接 | 每个工作区的 `model.dat`，只有配置后才会创建 |
| 窗口与故障记录 | `%LOCALAPPDATA%\CanteenDesk` 下的 `window.txt`、`workspace.txt` 和 `desktop.log` |

在“设置 → 常规”选择“另存为备份”。[SQLite 在线备份](https://www.sqlite.org/backup.html)包含已提交的经营数据、对话、工单和审计，传输前执行完整性和外键检查。备份不含模型连接。请保存到应用及工作区目录之外，按敏感经营数据保管。

恢复前先为当前工作区另做备份，再点击“打开数据目录”确认路径。完全退出膳见并等待本机服务停止。把原有 `canteen.db` 及同名 `-wal`、`-shm` 一起移动至另一个保留目录，再把本应用生成的可信备份复制为 `canteen.db`。不要把旧的日志文件和新数据库混放。重新启动核对最新业务日期、订单量和历史记录。若恢复失败，关闭程序后换回整组原文件。当前采用手动恢复。卸载保留工作区、模型配置和历史，如需移除连接可在卸载前分别停用。

![常规设置、数据目录与另存为备份](screenshots/desktop_settings.png)

## 从源码构建

在 Windows x64 上准备 Python 3.12 x64、Node.js 22.18 以上或 24、npm、系统 .NET Framework 4.8 的 C# 编译器及 WebView2。以下 PowerShell 命令在仓库根目录执行。首次构建需要联网下载锁定依赖及工具。已准备好的环境可跳过前三条安装命令。

```powershell
py -3.12 -m venv backend\.venv
.\backend\.venv\Scripts\python.exe -m pip install -r backend\requirements-dev.txt
npm.cmd --prefix frontend ci
$python = (Resolve-Path .\backend\.venv\Scripts\python.exe).Path
$out = Join-Path $PWD ('desktop\dist\build-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
& $python -X utf8 desktop\build.py --out $out
if ($LASTEXITCODE -ne 0) { throw '桌面构建失败' }
& $python -X utf8 -m pytest desktop\test_server.py -q --hypothesis-seed=42
& $python -X utf8 desktop\verify.py --dist $out --installer
```

[构建器](../desktop/build.py)使用 [WebView2 SDK 1.0.4022.49](https://www.nuget.org/packages/Microsoft.Web.WebView2/1.0.4022.49)、[Python 3.12.10 嵌入包](https://www.python.org/downloads/release/python-31210/)和 [NSIS](https://nsis.sourceforge.io/Download)。下载缓存放在 `.run\desktop-build`，使用前核对 SHA-256。构建器按锁定版本与安装记录验证 Python 运行文件，预编译第三方模块，生成独立模拟库。前端以 `desktop` 模式构建，字体、前端许可证、WebView2 与 Python 依赖许可随包保留。模拟库已变化、已有便携数据或目录混入其他数据库时，安装包生成会中止。

[原生验收](../desktop/verify.py)只在 `.run` 下解包并对比每个文件，用 `--portable` 启动测试副本，将测试数据留在临时目录。验收使用 [WebView2 与 Playwright](https://learn.microsoft.com/en-us/microsoft-edge/webview2/how-to/playwright) 连接本次测试进程，通过窗口控件操作另存为对话框，使用回环模拟模型。正式入口不设置调试端口。`--installer` 覆盖静默独立解包，交互安装写入开始菜单、卸载注册表和用户快捷方式的效果待确认。

```powershell
& $python -X utf8 desktop\verify.py --dist $out --startup-pairs 3
```

以下是 1.0.0 的历史启动对照。测试将同一构建复制到全新目录，仅在对照侧省略第三方字节码。轮次交替先后顺序，计时包含程序启动、首份模拟库复制、页面出现、输入框可用和自动化检测开销。没有清空操作系统文件缓存。原始加载组耗时为 8.938、9.188、8.781 秒，预编译组为 5.047、5.250、5.297 秒。中位数从 8.938 秒降到 5.250 秒。详细数据见[桌面交付与复测记录](benchmarks/desktop.json)。

## 维护入口与排错

- [原生窗口](../desktop/host/DeskWindow.cs)负责启动状态、窗口尺寸、导航限制、工作区切换和另存为。[进程管理](../desktop/host/LocalService.cs)通过匿名管道传递一次性配置。关窗会关闭管道，服务收到 EOF 后退出。
- [本机入口](../desktop/server.py)仅监听 `127.0.0.1` 的动态端口，核对 Host、Origin 与窗口注入的随机请求头，使用单独的签名密钥。它沿用现有权限、迁移和业务路由，额外提供桌面会话、工作区状态与备份。请勿把端口映射到公网。
- [侧栏与搜索](../frontend/src/desktop/DeskShell.vue)、[桌面对话](../frontend/src/desktop/DeskChat.vue)与[设置](../frontend/src/desktop/DeskSettings.vue)组成界面。Web 和桌面共用[会话逻辑](../frontend/src/useConversation.ts)及[工具记录](../frontend/src/components/ToolTrace.vue)。
- 如果程序无法启动，先检查 WebView2、可用空间与应用目录是否完整。失败页可重试、查看数据目录或打开另一个工作区。出现库异常时先保留原文件。请勿用“清空重建”处理打不开的库。
- 同一工作区根目录只运行一个窗口。正常双击和已安装版共用当前账户数据。独立解包目录中的 `--portable` 会改用程序旁的 `PortableData`，跨 Windows 账户移动时需重新配置模型密钥。
