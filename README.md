# 豆荚工具（DDTool）

一个运行在 Windows 系统托盘或 macOS 菜单栏的轻量工具箱，面向 Android 调试和日常快捷操作。

## 工作台

- 工作台使用系统标题栏。工具库支持网格与列表，单击工具后需确认才会运行，右键或点击「•••」编辑。「整理」模式下点击只选中，可批量删除、撤销或拖动到左侧分组。
- 按 `Ctrl+K`（macOS 用 `⌘K`）搜索工具和页面，支持拼音、首字母、方向键选择和 Tab 编辑。要从其他应用唤出搜索，请在「全局快捷键」设置「唤出快速搜索」。
- 在「全局快捷键」选择工具，点击录制或「手动设置」，选择修饰键和主键后保存。看到「已注册」后点击「测试」，10 秒内按下组合键，测试期间不会执行绑定的工具。若注册失败，请更换组合，检查其他软件或系统是否占用。
- 新建操作支持打开应用、文件、文件夹、网址以及执行命令和脚本。文件和网址等类型保存后按生成的命令编辑。
- 「自动化 → 添加自动化」可在弹窗中选择尚未排程的指令，或直接编写多行代码。新代码会保存在工具库的「自动化」分组。编辑任务时取消所有触发方式可停止自动运行，指令仍保留。
- 操作详情中的「自动运行」可设置**应用启动时运行**（配合登录启动即开机自动执行）、**事件触发** 和 **Cron 定时运行**；频率可在图形界面选择（每隔 N 分钟/每小时/每天/每周/每月），也可直接填写 5 段 Cron 表达式。
- 事件可以多选，任一发生即运行。支持退出应用、锁屏与解锁、睡眠与唤醒、熄屏与亮屏、空闲 5 分钟与恢复操作、网络连接与切换、Wi-Fi、有线网络、VPN、电源、省电模式、开合盖、USB、ADB 和显示器。运行动态会记录触发原因。唤醒、亮屏、解锁和恢复联网等连续通知在 10 秒内合并，定时任务独立执行。
- 请保持豆荚工具在托盘或菜单栏运行。网络按活动网卡及所在网段判断，切换到同网段的 Wi-Fi 可能无法识别，VPN 仅识别部分隧道接口。按需每 3 秒检查状态，短暂变化可能漏报。睡眠期间无法执行，建议恢复热点时勾选「睡眠唤醒」「解锁电脑」「连接网络」，使用可重复执行的开启命令。退出前仅在正常退出时尝试发起操作。
- 自定义操作支持多级分组。用「新建分组」创建根分组，右键分组可新建子分组、重命名或删除空分组；拖住 `⋮⋮`，放在分组中心以移入，放在行边缘以排序。内置工具按固定类别展示，不能改动分组，但可固定到右键。
- 运行动态记录设备反馈及外部命令的发起状态。关闭窗口回到托盘，从托盘菜单或工作台的退出快捷键结束进程。

## Windows 移动热点

从左侧「设备与网络 → 移动热点」或托盘打开。面板显示热点名称、共享来源和连接设备数，每 15 秒刷新一次。开关操作会核对 Windows 返回的状态，失败原因可在运行动态查看。修改名称、密码和节能选项请点击「打开系统设置」。原有快捷指令保持不变，Android USB 共享仍在「手机工具」中。

## 托盘菜单

- 默认依次固定手机镜像、快捷截屏、防睡眠、立即锁屏。防睡眠会打开设置页，立即锁屏会直接执行。
- 托盘菜单跟随工作台的浅色或深色外观，右侧显示防睡眠剩余时间、镜像和网络共享状态。点击「常用操作」右侧的「管理」，或打开「设置 → 托盘菜单」。可固定内置工具和自定义操作，拖动手柄或点击箭头排序。更改立即保存到本机，与系统右键入口分开。
- Windows 单击托盘图标打开快速搜索，双击打开工作台，右键展开菜单。macOS 可从菜单栏选择快速搜索和工作台。
- 托盘截屏不再弹出工作台。可点击系统通知查看运行动态，通知是否显示取决于系统设置。

## 系统右键快捷入口

1. 从稳定位置运行打包版（macOS 请先将应用移到「应用程序」）。在工作台打开「设置 → 系统右键」，启用入口、修改菜单名称，点击「保存并应用」。注册仅作用于当前用户，不需要管理员权限。
2. 可直达一个功能，也可显示自选列表。在工作台每个操作旁可直接「固定到右键」。Windows 可选择「每个固定项分别显示（经典菜单）」，并开启「点击固定操作即执行，不弹出确认」。只对信任的命令启用；修改固定命令或导入操作配置后需重新开启。命令使用所点目录作为工作目录；页面入口仍只打开对应页面。
3. Windows 支持桌面空白处、文件夹空白处和单个文件夹项。Windows 11 上如未直接看到入口，请先点「显示更多选项」。macOS 在 Finder 中右键点选一个文件夹后，从「快捷操作」或「服务」进入，不支持空白处；如未显示，请检查「系统设置」中的快捷操作／服务开关。
4. 搬动应用后重新保存可更新启动路径；移除应用前可关闭入口并保存。源码运行不注册系统菜单。安卓编译不包含在本版。

## 功能

- 手机镜像：内嵌控制 Android 手机，支持独立置顶小窗和无声录屏
- 快捷截屏：通过 `adb` 截取手机屏幕，并自动复制图片到系统剪贴板
- 安装手机 MCP：通过 `adb forward` 映射手机端口，并写入 Cursor、Claude Code 和 Codex 配置
- 共享网络：使用 `gnirehtet` 通过 USB 将电脑网络共享给手机
- 推迟锁屏：一小时后自动锁定电脑，可重复点击重新计时
- 防睡眠：指定时长阻止自动睡眠/锁屏（适合长时间后台下载），可勾选允许黑屏（鼠标唤醒但不锁屏），到期后可恢复默认、锁屏或关机
- 快捷操作：维护多级菜单并运行 CMD、PowerShell 或 zsh 命令
- 配置管理：导入、导出配置以及登录时自动启动

## 豆荚 MCP Server

在左侧「MCP」开启服务，在「客户端配置」为 Codex、Cursor 或 Claude Code 点「一键配置」，重启对应客户端。先试“列出豆荚工具里的快捷指令”。默认关闭，保存开关后随工作台启动。请保持托盘程序运行。独立的 `ddtool` 与手机端 `phone-mcp` 可以同时使用。V1 仅提供 Server。

- 使用 Streamable HTTP，只监听本机回环地址。首次配置优先使用 19765 端口，已占用时另选空闲端口并保存。之后使用页面显示的固定地址。若之后端口被占用，释放端口后重新开关服务。通知连接只统计保持 SSE 的客户端，未显示连接时仍可能正常调用。
- 每个客户端有独立的 Bearer 令牌。配置写入用户目录下的 `.codex/config.toml`、`.cursor/mcp.json` 或 `.claude.json`。遇到不同的同名配置会停止写入。移除配置会轮换此客户端令牌、撤销其授权，并在运行时重启服务。令牌明文保存在本地客户端配置和豆荚配置目录的 `ddtool-mcp.json` 中，请勿分享这些文件。
- 工具管理可搜索和停用工具。默认允许已认证客户端直接调用全部已启用工具，包括执行脚本、删除数据和操作手机。旧版配置升级后也采用此默认值。如需逐次核对，请在「MCP → 权限管理」开启「敏感操作需要确认」。展开详情核对实际内容，可选允许本次、始终允许或拒绝。持久授权匹配客户端、工具、参数和相关指令内容，可在权限管理撤销。相同路径下的外部文件内容可能变化，安装包、外部脚本等建议只允许本次。脚本以当前用户权限执行。调用记录只保存最近 200 次的工具名、参数名、结果状态和耗时。
- 默认有 `annotation`（投屏标注）、`device`（设备）、`action`（快捷指令）、`automation`（自动化）四个内置入口。发送 `{"action":"help"}` 看可用操作，`{"action":"help","topic":"app"}` 查看子模块，`{"action":"help","topic":"app.install"}` 获取参数和示例。已知操作直接调用，无需先查帮助。工具管理可展开模块，独立停用子操作或整个模块。客户端未刷新时请重连；依赖旧名称的脚本可打开「旧版独立入口」，两套入口不同时展示。
- `device` 传 `{"action":"list"}` 获取在线 Android 设备，用返回的 key 作 serial，例如 `{"action":"screenshot","params":{"serial":"设备ID"}}`。支持应用管理、文件、安装、投屏和录屏。录屏需要已就绪的镜像及新的本机 MP4 绝对路径。
- `annotation` 传 `{"action":"get","params":{"latest":true}}` 获取最新未处理组的标注图与定位信息，跨项目时先返回候选，可指定 `project`、`platform`（`android` / `ios`）。也可按 `number` 或 `key` 读取。`view` 默认 `context`，另有 `detail`、`original`、`annotated`、`crop` 和 `tree`。坐标为相对原图左上角的比例，矩形为 x、y、宽、高；界面文字仅作定位。整组可能包含已处理项，请按编号和状态处理。
- `annotation` 的 `list` 支持项目、平台、组、包名、状态及时间筛选；`update`、`delete` 使用 `keys` 或 `numbers`，例如 `{"action":"update","params":{"numbers":[23],"status":"待验证","comment":"已调整"}}`。删除最后一条时才移除共享原图。旧版模式下 `get_annotation_context` 取整组，`get_annotation_image` 默认原图，可传 `variant` 选择 `annotated` 或 `crop`。
- 自动化绑定现有指令。先创建指令，再配置启动、事件或五段 Cron。暂停会保留条件，删除自动化会保留指令。运行历史包含最近启动记录和本次会话动态。

### 发布自定义 MCP 工具

编辑自定义快捷指令，勾选「提供给 AI 使用」，填写英文名和功能描述，添加大写参数名。支持文本、整数、布尔和枚举，均为必填。新工具默认收纳到 `custom`，使用 `action` 传工具名，`params` 传业务参数。勾选「独立暴露给 AI」后以 `user_` 前缀单独提供；旧配置仍独立。也可通过 `action` 的 `publish` 操作发布，`independent` 控制是否独立。客户端不自动刷新时请重连。取消勾选并保存可撤下工具。

例如工具名填 `show_mode`，添加枚举参数 `MODE`，选项填 `Debug,Release`。macOS 命令填 `echo "$DDTOOL_MODE"`，PowerShell 填 `Write-Output $env:DDTOOL_MODE`。向 AI 说“用 custom 的 show_mode 输出 Debug”。自定义工具通过环境变量传参，请勿将参数当作代码再次执行。桌面直接运行时没有这些参数。独立工具后台执行，最多等待 120 秒，返回退出码及最多 64 KiB 合并输出。普通 `action` 的 `run` 操作 沿用工作台的发起行为，不跟踪退出码。

### MCP 开发和验证

在 `mcp_tools.py` 中注册子操作，在 `mcp_routes.py` 中映射公开路径。默认直接调用，开启敏感操作确认后按工具检查授权，阻塞操作标记 worker，并通过 Qt 信号回传界面变更。客户端配置、网络传输和工作台权限分别在 `mcp_clients.py`、`mcp_transport.py`、`mcp_bridge.py`。测试使用临时配置和本机 SDK 客户端。设置 `DDTOOL_TEST_DEVICE=1` 后会额外查询已连接设备，要求至少一台已授权 Android 手机。

## 支持平台

| 能力 | Windows | macOS |
| --- | --- | --- |
| 托盘/菜单栏 | 支持 | 支持 |
| Android 镜像 | 自带 ADB 和 scrcpy，按需下载解码器 | 内置服务端，按需下载 ADB 和解码器 |
| ADB 与 MCP | 支持 | 支持 |
| gnirehtet 共享网络 | 支持 | 需要安装 macOS 版本 |
| 快捷命令 | CMD / PowerShell | zsh / Terminal |
| 开机启动 | 注册表启动项 | LaunchAgent |

macOS 支持 Apple Silicon。Intel Mac 可在 Intel runner 上使用同一构建配置生成对应架构的应用。

## 手机镜像

- 在「手机镜像」选择已授权 USB 调试的 Android 手机。托盘「手机镜像」可直接启动。首次使用需要联网，缺少 ADB 时 Mac 会从 Google 下载 Platform Tools，解码器从 PyPI 下载。下载包经过 SHA-256 校验后存入配置目录下的 `mirror-components`。解码器加载后需重启应用才能移除。Apple Silicon 内嵌解码要求 macOS 14 或更高。
- 无线调试先填配对地址和六位配对码，再填无线调试主页显示的连接地址，清空配对码，连接后启动镜像。记住上次输入的连接地址，不保存配对码。请勿同时通过 USB 和无线连接同一手机。
- 左键点击或拖动，右键返回。点击画面后可输入，中文建议用「粘贴到手机」。「复制到电脑」按需读取手机剪贴板。部分厂商需额外允许调试输入。单个文件可拖到镜像画面或点击「发送文件」，确认后发送至手机 Download 目录。
- 切换工作台页面不会断开。关闭小窗会收回画面，点「断开」结束。截图可复制或另存为 PNG，录屏保存为无声 MP4。「专注」可隐藏工具栏。Android 内嵌镜像可选流畅（960px / 24 fps）、均衡（默认 1280px / 30 fps）、高清（1920px / 30 fps），数值分别为最长边和帧率上限。顶部显示当前分辨率、每秒更新的画面数和计时。原有配置 `scrcpy_path` 和 `scrcpy_args` 适用于「备用窗口」，使用该窗口时 Mac 需要已安装 scrcpy。
- Mac「系统镜像」打开苹果自带的 iPhone 镜像应用。AirPlay 内嵌接收仍在测试。新版 Apple 芯片 Mac 发布流程将 UxPlay 和精简版 GStreamer 合并为单独的组件，内置后 DMG 和 PKG 均不超过 100,000,000 字节时保留内置组件，否则首次启用时从同版本 GitHub Release 下载。组件通过 SHA-256 校验后解压到用户缓存。Windows x64 正式版首次启动 AirPlay 时自动下载同版本投屏组件，校验后缓存，使用 Windows 自带的服务发现功能，无需单独安装 Bonjour。若防火墙弹窗，请仅在可信的专用网络允许访问。源码运行和没有组件清单的旧版本仍依赖系统安装的 UxPlay（支持 `-vrtp`）、Bonjour 和 GStreamer。在同一可信网络内选择「AirPlay 测试版」，再从 iPhone 控制中心的屏幕镜像选择「豆荚助手」。默认免码，同一网络的其他设备也能投屏。共享网络建议先勾选「要求输入配对码」。支持观看和本地标注，不支持反控。受保护画面可能无法显示。

### 投屏 UI 标注（Android / iPhone）

- 在主窗口或独立小窗开启「UI 标注」。默认快速模式：右键点选或拖框，输入意见后回车，Esc 取消输入。Android 左键仍可反控，iPhone AirPlay 只在电脑端标注，不反控手机。
- Android 自动识别控件，等识别完成后可选父级。也可直接保存，后台补齐控件信息；切换页面或识别失败时保留截图和位置。手动框选优先于控件边界。iPhone 无需控件树。
- 「连续标注」（小窗标注区的展开图标）冻结当前画面，不暂停手机。连续右键点选或拖框，回车逐条确认。双击标签编辑或删除，拖动调整标签位置。编号固定在目标旁，和说明、列表及 AI 收到的编号一致。支持仅看编号、撤销（画面聚焦时 Ctrl/Cmd+Z）。点「完成」保存整组并回到实时画面。不同冻结画面不会按页面名称合并。编号固定，撤销或取消后可能跳号。
- Android 标注时默认识别前台应用显示名，取不到名称时使用包名。可按应用单独设置项目别名，清空恢复自动；小窗点文件夹设置。AirPlay 不提供前台应用名，iPhone 可手填并记住项目，留空按 iPhone · AirPlay 归类。改名不影响历史记录。列表支持按项目和状态筛选、单条或批量修改状态、修改意见和追加反馈。
- 保存后可直接点「复制标注图」。连续模式下，截图按钮会包含已确认的草稿；完成并回到实时画面后，普通截图仍是手机原图。点击列表中的截图缩略图，查看、缩放、切换原图和标注图，复制标注图或保存 PNG。短意见优先放在目标附近；密集、长文字或空间不足时在右侧（横屏下方）扩展说明区。标注图按需生成，不修改原图。整组图片包含同一画面上的所有意见，不受状态筛选影响。
- 「复制给 AI」的两种格式都会要求 AI 将实际完成的条目回写为「待验证」并附修改说明，复制本身不改状态。默认仅当前项目的未处理项，勾选后仅复制选中项。精简模式提供编号、位置和 MCP 引用；完整布局含本机原图路径和可用的控件树。无 MCP 的客户端可另行粘贴标注图。原图和记录在配置目录 `annotations` 下，分享前请检查截图及布局中的隐私信息。

### Android 手机管理

- 多台设备在线时，在镜像页选择目标序列号。一次显示一台，切换会结束旧连接并重新连接目标设备。录屏、手势采集、回放和文件传输期间不能切换。备用窗口及原「手机工具」仍建议只连接一台设备。
- 「应用」按包名搜索主用户的第三方应用，支持安装 APK、启动有桌面入口的应用和确认卸载。卸载会删除该用户的应用数据。
- 「文件」从共享存储 /sdcard 开始浏览，可搜索当前目录、上传和下载单个文件。上传覆盖同名文件前会提示。Android 权限可能限制部分目录。
- 「设备信息」展示型号、系统版本、电量、数据分区和网络地址，点击刷新重新读取。
- 「操作回放」只采集镜像画面里的点击、滑动和间隔，最长 60 秒或 10000 个触控事件。回放前先恢复起始画面，可重复 1 到 10 次。点击停止或触碰镜像画面即可中止。切换设备、断开或分辨率改变会清空记录。手势仅保存在内存中，请勿录制密码或支付操作。

## 开发运行

需要 Python 3.11 或更高版本。

### Windows

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:PYTHONPATH = ".\src"
.\.venv\Scripts\python.exe -m ddtool
```

### macOS

如需备用 scrcpy 窗口、手动管理 ADB 或使用共享网络，可安装外部工具：

```bash
brew install --cask android-platform-tools
brew install scrcpy gnirehtet
```

然后运行：

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
PYTHONPATH=src .venv/bin/python -m ddtool
```

从 Finder 启动时，程序也会查找 `/opt/homebrew/bin` 和 `/usr/local/bin`。

## 配置位置

- Windows：`%APPDATA%\DDTool\config.json`
- macOS：`~/Library/Application Support/DDTool/config.json`
- 其他 Unix：`$XDG_CONFIG_HOME/ddtool/config.json` 或 `~/.ddtool/config.json`

默认配置：

```json
{
  "scrcpy_path": "scrcpy",
  "scrcpy_args": [],
  "gnirehtet_path": "gnirehtet",
  "forward_local_port": 19999,
  "forward_phone_port": 9999,
  "mcp_server_name": "phone-mcp"
}
```

自定义路径可以填写绝对路径。快捷操作保存在同一配置目录的 `quick_actions.json`。
工作台的主题、布局、分组排序和空分组保存在本机的 `workbench.ini`。JSON 导出包含实际操作及其分组路径，不包含空分组或本机偏好。

## 构建

Windows：

```powershell
.\scripts\build.ps1
```

产物为 `dist\DDTool-Windows-x64.zip`。解压完整目录后运行 `DDTool\DDTool.exe`，不要只拷贝 EXE。

macOS：

```bash
chmod +x scripts/build-macos.sh
./scripts/build-macos.sh
```

产物为 `dist/豆荚工具.app` 和 `dist/豆荚工具.dmg`。PyInstaller 不支持跨平台打包，因此 macOS 应用必须在 macOS 或项目自带的 GitHub Actions runner 上构建。

`main` 的 GitHub Actions 构建同时提供 Windows `DDTool-Windows-x64-Setup.exe`（当前用户安装，支持卸载）及 macOS `DDTool-macOS-arm64.pkg`（安装至 `/Applications`）。便携 ZIP 和 DMG 仍保留。Windows 安装包未签名，macOS 安装包未使用 Developer ID 签名或公证，两端系统都可能提示或阻止打开。

正式版默认在启动后检查 GitHub Release（优先公开发布页与 SHA256SUMS，避免未认证 API 403），可在设置关闭。也可在设置点「打开发布页」手动下载。应用内下载通过 SHA-256 校验后会自动打开安装器；若未弹出，可再点「打开安装器」。未打版本标签的 CI 测试包不参与正式版更新，避免误降级。

## 发布版本

推送符合 `v*` 的 Git Tag 后，GitHub Actions 会自动：

1. 在 Windows 和 Apple Silicon macOS 上运行测试并打包；
2. 生成 Windows EXE 安装包和 ZIP、macOS PKG 安装包和 DMG；
3. 计算 SHA-256 校验文件；
4. 创建 GitHub Release，并上传安装包和校验文件。

推荐使用发布脚本，它会检查版本格式、工作区和当前分支：

```powershell
# Windows
.\scripts\release.ps1 v1.0.0
```

```bash
# macOS
./scripts/release.sh v1.0.0
```

也可以手动执行 `git tag -a v1.0.0 -m "Release v1.0.0"`，再执行 `git push origin v1.0.0`。

## 测试

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
python -m compileall -q src
```

## 项目结构

```text
src/ddtool/
├── tray_app.py       # Qt 生命周期、单实例和托盘入口
├── workbench.py      # 连接 QML 和 Python 服务的应用状态与操作
├── shell_shortcuts.py # 系统入口配置和启动协议；平台注册在 *_shortcuts.py
├── qml/              # 自定义主题、组件与工作台页面
├── platform.py       # 平台检测及公共平台辅助函数
├── autostart.py      # Windows 注册表 / macOS LaunchAgent
├── system_lock.py    # 延迟锁屏
├── keep_awake.py     # 防睡眠与到期动作
├── phone_mirror.py   # scrcpy
├── phone_forward.py  # ADB 映射与 MCP 配置
├── phone_network.py  # gnirehtet 网络共享
├── quick_actions.py  # 快捷操作 / 系统命令管理和执行
└── config.py         # 配置读写
```

## 开源协议

[MIT](LICENSE)
