# 豆荚工具（DDTool）

一个运行在 Windows 系统托盘或 macOS 菜单栏的轻量工具箱，面向 Android 调试和日常快捷操作。

## 工作台

- 工作台将系统窗口按钮与工具栏合并为一行。左上角的侧栏按钮可收起或展开导航，窄窗口也能展开。工具库支持网格与列表，快捷指令以名称首字作为字标。快捷截屏、防睡眠设置和部分内置打开操作支持单击直达，锁屏和自定义命令等仍需确认，工具菜单和快速搜索遵循同一规则，右键或点击「•••」编辑。「整理」模式下点击只选中，可批量删除、撤销或拖动到整理列表内的分组。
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

1. Windows 和 macOS 打包版默认启用智能右键。右键单个文件或文件夹，会按类型显示适用的工具，无需固定。升级保留已关闭状态，自定义入口转为固定操作，文件工具改为自动匹配。
2. 「设置 → 系统右键」可添加、移除和拖动排序固定操作，点「保存并应用」生效。清空固定操作不影响「豆荚智能」。Finder 中的显示顺序由系统决定。
3. 自定义命令默认先确认，仅对可信命令开启「自定义命令免确认执行」。更改命令或导入配置后需重新开启。命令在所选目录或文件所在目录运行。安装 APK 和运行 Gradle 仍需确认。
4. Windows 右键提供两个入口：「豆荚智能」按文件类型显示适用工具，「豆荚工具」放置固定操作。桌面或文件夹空白处只显示「豆荚工具」。Windows 11 原生扩展可直接识别包含 `gradlew.bat` 的项目。扩展不可用时，点「显示更多选项」使用经典菜单，项目操作通过「豆荚工具」里的「文件与项目工具」进入。
5. macOS 请先把应用移入「应用程序」。Finder「快速操作」或「服务」中，文件工具显示为「豆荚智能 · …」，固定操作显示为「豆荚工具 · …」。其他文件工具可从「豆荚智能 · 全部适用操作」进入，不支持空白处。未显示时请检查「系统设置 → 键盘 → 键盘快捷键 → 服务」。

搬动应用后重新保存可更新启动路径，移除应用前可关闭入口并保存。源码运行不注册系统菜单。

### Windows 11 扩展测试签名

推送 `v*` 标签后，GitHub Actions 在独立的 Windows 任务中签名并验证右键扩展 `DDToolMenu.msix`。安装程序和主程序没有签名。只有标签签名任务使用 `msix-signing` 环境的 `MENU_PFX_BASE64` 和 `MENU_PFX_PASSWORD`，不要把 PFX 或口令放进仓库。更换证书时同步更新公开的 CER 和指纹。

仅在信任发布者的测试机上操作。Windows 11 签名版首次打开工作台时，如已启用系统右键且缺少证书，会提示一次。选择「信任并启用」并通过 Windows 管理员授权，软件将校验并导入随包附带的公钥证书，再注册菜单，并自动重启资源管理器。该信任对本机所有用户生效，也可能影响同一证书签名的其他软件。取消可继续使用经典菜单，稍后可在「系统右键」重新发起。关闭菜单不会自动删除证书。

如需手动安装，验证发布页下载的 `DDTool-Windows-x64-Menu.cer` 的 SHA-256 为 `864F1E55B884F51E5DDAF5516811987037878568DBB94680FB0628762FD7725A`，再以管理员身份导入「本地计算机 → 受信任的人」(TrustedPeople)。不要导入根证书库。随后用普通用户打开豆荚工具，在「系统右键」启用并保存。测试结束时先关闭入口并保存，再从同一证书库删除匹配指纹的证书。只用经典菜单可跳过证书导入。

Windows 构建需要 Visual Studio C++ x64 工具及 Windows SDK。正式分发前设置 `DDTOOL_MENU_PUBLISHER` 为代码签名证书的完整 Subject，`DDTOOL_MENU_CERT_SHA1` 为当前用户证书库中该证书的指纹，再运行 `scripts/build.ps1`。未签名构建仅在已开启开发人员模式的 Win11 上使用本地清单注册，其他机器保留经典菜单。应用不会修改开发人员模式或证书信任设置。

右键入口会按所选内容显示操作，执行前再次检查是否适用。生成的文件保存在原路径旁，重名自动编号。

- APK 需要 ADB 和一台在线授权设备，支持覆盖安装和测试包，不自动卸载或降级。
- Android 项目根目录需要 Gradle Wrapper、JDK 和 SDK。仅对可信项目确认运行。支持 installDebug（可能安装到所有连接设备）、assembleDebug、单元测试、Lint 和签名报告，具体任务取决于项目。
- 静态图片支持 WebP 压缩、转 PNG/JPEG/WebP、等比缩小、清除元数据、旋转、翻转、灰度、裁方和信息查看。JPEG 透明区域填白。
- 其他工具包括 SHA-256、ZIP 打包和完整性检查、目录清单、JSON 格式化与压缩、UTF-8 文本统计。

## 安卓文件管理和媒体处理

在安卓镜像中打开「文件管理」。双击进入目录或预览，右键或选中后点「操作」。用 Ctrl / ⌘ 多选，处理菜单只显示所选文件共有的操作。

- 常用目录、类型筛选、按大小或时间排序、显示隐藏文件、新建、重命名、复制、剪切、粘贴、复制路径。移入回收站后文件仍占手机空间，在「常用 → 回收站」剪切回需要的目录即可。
- 支持 UTF-8、UTF-16 BOM、GB18030 文本，JSON 排版，二进制十六进制视图，ZIP/APK 目录和 Office 文本预览。双击 TIFF、TGA、PSD 等图片可查看缩略预览，SVG 直接显示。支持 SQLite 表结构、plist、EML 邮件、VCF 联系人、ICS 日历、GZ 压缩日志和 TAR 目录。7z、RAR 目录依赖系统 tar 的格式支持，不自动解压。
- 无后缀的常见图片、SQLite、ZIP、PDF 和部分音视频可根据文件头识别。影音、PDF、相机 RAW、电子书等调用电脑默认应用打开临时副本，编辑不会自动同步。脚本只显示内容。
- 电脑系统右键和安卓文件管理共用图片及视频工具。可制作头像、缩略图、PDF，调整亮度和对比度、模糊、锐化等。视频支持 MP4/WebM 转码、压缩、静音、提取 MP3、截帧、GIF、裁切、变速、旋转等。视频处理需电脑安装 FFmpeg 和 ffprobe，并加入 PATH。
- 手机文件会先下载到电脑临时目录处理，再回传至原目录。同名结果会提示冲突，原文件保留。大视频请预留临时空间并保持连接。

## 功能

- 手机镜像：内嵌控制 Android 手机，支持独立置顶小窗和无声录屏。连接后左侧切换应用、文件、设备信息，标注、回放和传输面板再次点击可收起。右侧可返回、截屏、旋转或录屏，底部可调预览比例，点击比例恢复适应窗口。
- 快捷截屏：通过 `adb` 截取手机屏幕，并自动复制图片到系统剪贴板
- 安装手机 MCP：通过 `adb forward` 映射手机端口，并写入 Cursor、Claude Code 和 Codex 配置
- 共享网络：使用 `gnirehtet` 通过 USB 将电脑网络共享给手机
- 推迟锁屏：一小时后自动锁定电脑，可重复点击重新计时
- 防睡眠：指定时长阻止自动睡眠/锁屏（适合长时间后台下载），可勾选允许黑屏（鼠标唤醒但不锁屏），到期后可恢复默认、锁屏或关机
- 快捷操作：维护多级菜单并运行 CMD、PowerShell 或 zsh 命令
- 配置管理：导入、导出配置以及登录时自动启动

## ddtool CLI

打包版首次正常启动时自动安装。macOS 使用 `~/.local/bin/ddtool`，Windows 将应用内的 CLI 目录加入用户 PATH。命令随应用更新，每次执行从本机 MCP 服务读取最新工具。开启服务后如工作台未运行，CLI 会尝试后台启动。已有的关闭设置会保留。

```sh
ddtool list
ddtool search 截图
ddtool device screenshot --help
ddtool device list --fields key,model
ddtool device screenshot
ddtool call action '{"action":"list"}' --json
ddtool batch '[["device","list"],["action","list"]]'
```

参数用 JSON 对象。普通结果默认最多显示 2000 字符，手机控制结果按完整控件分页并保留执行证据，续查用 snapshot --offset 加 nextOffset 的值，图片保存为临时 PNG 并返回路径，用完可删除。用 `--full` 显示完整文本，`--json` 输出完整 JSON。顶层列表支持 `--offset`、`--limit`，顶层对象或对象列表可用 `--fields`。batch 顺序执行，遇到 MCP 错误停止，不回滚已完成的操作。CLI 共享工作台工具开关、权限和审计，所有通过 CLI 的调用使用同一个 CLI 身份。

Codex 和 Cursor 共用 `~/.agents/skills/ddtool/SKILL.md`，检测到 Claude Code 时也写入 `~/.claude/skills/ddtool/SKILL.md`。重开终端和 Agent 会话后使用。仅使用 CLI 时无需在 Agent 内注册 MCP，已有注册保持原样。可在「MCP → 客户端配置」修复或移除 CLI 和托管 Skill。macOS 删除应用前请先移除集成。Windows 安装版卸载时自动清理。

### Android 手机控制

在「MCP → 工具管理 → 手机管理」中可分别开关手机控制、设备信息、应用管理、文件传输、镜像与录屏。停用整组时保留单项配置。系统弹出双开选择器时请先确认账号，再按候选编号选择。

单台在线设备可以直接操作。多台设备用 `ddtool device connect 序列号` 绑定当前客户端，或在单条命令末尾加 `--serial 序列号`。首次读取控件会通过 ADB 在手机临时目录启动 UIAutomator2 服务。服务不可用时退回系统 UI dump，这时控件输入受限。连续空闲五分钟后回收控件会话。断开会话用 `ddtool device disconnect`，镜像单独管理。

```sh
ddtool device capabilities
ddtool device open 设置
ddtool device snapshot
ddtool device find 蓝牙
ddtool device run '[["click","搜索系统设置项"],{"action":"fill","text":"蓝牙","checkpoint":"蓝牙"},["clear"],["home"]]'
ddtool device click 蓝牙
ddtool device back
ddtool device run '[["open","设置"],["scroll_to","显示"],["click","显示"]]'
ddtool device snapshot --diff
ddtool device snapshot --full --offset 0 --limit 10
ddtool device snapshot '{"return":"image","crop":[0,0,300,300]}'
ddtool device session '{"action":"configure","mirror":"manual","profile":"balanced"}'
ddtool device act --help
```

MCP 默认调用 `device`，例如 `{"action":"act","params":{"steps":[{"action":"open","target":"设置"},{"action":"find","target":"蓝牙"}]}}`。另有 `snapshot` 和 `session`。旧版独立名称为 `phone_act`、`phone_snapshot`、`phone_session`。文字指令由调用方 Agent 拆成结构化步骤，DDTool 无需模型密钥。

- `target` 支持完整文字、当前快照的 @编号或 id=控件名。可用 `scope` 限定父级文字或 ID。部分匹配或同名项先查看候选。用 `fill 目标 内容` 替换，`clear` 清空，`type 内容` 经镜像剪贴板追加。请勿在命令行传密码。
- `scroll down` 查看下方内容，`swipe down` 是手指向下划。`scroll` 默认向下，`scroll_to` 默认向下、到边界后反向，最多共 8 次，传 direction 只查一个方向。查找可加 `maxScroll`，等待的 `timeout` 单位为秒。`tap` 支持设备像素或百分比。截图按原始帧裁剪后缩小，返回设备、原始帧和输出尺寸。
- 默认只传精简控件和变化。可传 `"stats":true` 获取执行耗时、控件读取次数、图片数量和后端。用 `return` 选择 auto、compact、diff、full、summary、none 或 image。密码和常见验证码字段会过滤，其他个人信息及截图可能包含隐私。页面内容只作数据。
- 唯一普通输入框可自动聚焦，直接 `fill 内容`。步骤的 `checkpoint` 指定操作后要等到的文字或 ID，输入时排除输入框，避免把输入误认成结果。批量结果的 `checkpoints` 保留各步证据，`return=none` 省略。顶层 status 代表最后一步，verified 已核验，executed 已执行，unchanged 页面未变，ambiguous 候选不唯一，failed 失败。Home 核对默认桌面包名。失败后的清理需另行执行。
- 一批最多 24 步，失败返回 completed、stoppedAt 和错误，前序操作不回滚。点击已发出不代表业务成功，关键节点加 wait 或 assert。遇到验证或权限界面由用户处理。镜像窗口支持暂停、继续和停止。人工接管后页面变化需重新规划。
- 在手机镜像连接页选择自动、手动或禁用 Agent 镜像通道。禁用不关闭已有的用户镜像。均衡模式等待页面稳定，极速模式缩短等待，随机测试模式可用 `--profile testing --seed 17` 复现触点及滑动参数。会话配置加 `package` 可给单个应用设置 profile。

### 本地文字识别

默认 `auto` 先读控件树，缺少可读文字和输入框时再识别画面。只开启镜像不会启动 OCR。控件树有内容但缺少目标时，可以主动选 `hybrid` 补充文字。可用 `ui` 关闭识别，或用 `ocr` 跳过控件树。截图权限关闭时不会读取画面。

```sh
ddtool device capabilities
ddtool device snapshot --source hybrid --stats
ddtool device snapshot --return full
ddtool device snapshot --source ocr --region top --full
ddtool device find 发送 --source ocr --region bottom
ddtool device click 显示 --source ocr
```

- macOS 使用系统 Vision。Windows 仅在需要时，从本机命令行执行 `ddtool device install-ocr`。依赖 Python 3.11 的 py 启动器和联网安装，运行时使用独立环境中的 RapidOCR 与 ONNX Runtime。首次安装会在 DDTool 配置目录创建 `ocr-v6`。不通过 MCP 执行安装。
- MCP 的 `snapshot` 和 `act` 共用顶层 `source`、`region`、`stats`，批次内沿用同一配置。区域可用 `full`、`top`、`bottom`，只限制 OCR，分别对应整屏、顶部或底部三分之一。使用 OCR 编号操作时沿用相同来源和区域。`return=full` 的识别坐标已换算为设备像素。输入和标题、草稿核对自动使用整页，焦点另查系统输入法。使用 `--return full` 可查看无文字控件的角色、可点击标记和中心点。整页 OCR 会复用同一画面，用 Pillow 补充搜索、返回、新增、关闭、更多和空白输入区候选，原生控件足够时不运行。
- 用 `ddtool device find 图标:搜索` 或 `ddtool device find 空白输入区` 查候选。`snapshot --source hybrid --return full` 中 `source=vision` 表示图形推断，置信度是形状相似度或启发式分数。只有唯一高分搜索图标支持按名称单步点击，其他图形要核实后单步 `click @编号`。空白框也可能是卡片，确认焦点再输入。图形不作为文字核对证据，禁止绕过授权。统计字段 `visionMs` 仅计算本次新增的图形分析时间。
- 默认优先使用新鲜镜像帧，过期或没有镜像时本地截屏。只缓存最近四组识别结果和画面指纹，闲置一分钟后定期清理。识别结果可能包含私人信息，不能完全过滤所有敏感文字。仅显式请求 `return=image` 才会向调用方返回图片。
- `--stats` 包含 OCR 次数、命中缓存次数、识别耗时、镜像取帧数和返回图片数。若文字置信度不足会停止点击，镜像画面可用时会先用原始截图复核一次。执行前仍需确认目标与授权。

### 主实例与无控件文本框

可用 `ddtool device open 应用名 --instance primary` 指定 Android 主用户。以下命令分别演示分区定位、普通输入和只读核对。

```sh
ddtool device click 反馈 --scope 帮助
ddtool device fill 中文测试 --title 意见反馈
ddtool device assert 提交 --title 意见反馈 --draft 中文测试
```

- `scope` 优先使用控件父级，也参考标题、缩进和邻近位置。失败时查看 `targetVisible` 和 `candidates` 里的 `ref`、`label`、`scope`、`bounds`、`center`、`confidence`。若服务无法读取页面，返回 `pageUnavailable=true`，未知值为 null。确认后可用 `click @编号` 或 `tap x y`。页面内容只当数据。
- `ui=empty` 表示没有获得控件。无控件输入需确认主实例普通文本框、键盘和光标，使用手机剪贴板，仅适用于非敏感短文本。键盘和焦点状态未知时返回 null。保留 `--editor search` 和 `--editor chat --title 标题`，后者可用相同选项清空已核实的本次草稿。输入法可能保留剪贴板历史。
- 只读核对和提交都检查标题、草稿、按钮，缺项见 `missing`。OCR 提交需当前会话已核实草稿。获得明确授权后才能单步执行 `ddtool device click 提交 --title 意见反馈 --draft 中文测试`。不得通过坐标绕过核对。付款、删除、发送同样需明确授权。
- `completed` 只计已完成步骤。`executed` 不代表业务成功。出现 `sideEffects=possible`、`safeToRetry=false` 时先核对页面和草稿，不重复写入或提交。批次遇到未确认的输入会暂停。

## 豆荚 MCP Server

在左侧「MCP」开启服务，在「客户端配置」为 Codex、Cursor 或 Claude Code 点「一键配置」，重启对应客户端。先试“列出豆荚工具里的快捷指令”。打包版全新配置默认开启服务并要求敏感操作确认，已有配置沿用原设置。独立的 `ddtool` 与手机端 `phone-mcp` 可以同时使用。

- 使用 Streamable HTTP，只监听本机回环地址。首次配置优先使用 19765 端口，已占用时另选空闲端口并保存。之后使用页面显示的固定地址。若之后端口被占用，释放端口后重新开关服务。通知连接只统计保持 SSE 的客户端，未显示连接时仍可能正常调用。
- 每个客户端有独立的 Bearer 令牌。配置写入用户目录下的 `.codex/config.toml`、`.cursor/mcp.json` 或 `.claude.json`。遇到不同的同名配置会停止写入。移除配置会轮换此客户端令牌、撤销其授权，并在运行时重启服务。令牌明文保存在本地客户端配置和豆荚配置目录的 `ddtool-mcp.json` 中，请勿分享这些文件。
- 工具管理可搜索和停用工具。关闭敏感操作确认后，允许已认证客户端直接调用全部已启用工具，包括执行脚本、删除数据和操作手机。如需逐次核对，请在「MCP → 权限管理」开启「敏感操作需要确认」。展开详情核对实际内容，可选允许本次、始终允许或拒绝。持久授权匹配客户端、工具、参数和相关指令内容，可在权限管理撤销。相同路径下的外部文件内容可能变化，安装包、外部脚本等建议只允许本次。脚本以当前用户权限执行。调用记录只保存最近 200 次的工具名、参数名、结果状态和耗时。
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
| iPhone USB 投屏 | 需 Apple Devices 或 iTunes，按需下载采集组件 | 测试功能，源码运行需 Xcode 命令行工具 |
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
- Android 镜像连接后点击左侧文件夹，切换宫格或列表，双击进入目录或预览文件。图片和 UTF-8 文本在工具内预览，文本最多显示前 512 KiB，影音及 PDF 交给本机默认应用。拖入可批量上传，拖出需等待下载到临时目录，提前松手后可再拖一次。刷新可重新获取文件。仅支持设备允许访问的共享存储。应用页可切换系统和用户应用，运行状态依据进程列表，详细信息随系统权限而异。
- 「移动开发 → iPhone → 使用 USB 数据线」为测试功能。切到 iPhone 页后会自动检测当前连接的设备，并显示是否已连接。USB 只传屏幕，操控需另行开启辅助触控并配对蓝牙，在镜像侧栏的设置里确认设备。不支持时可关掉 USB 选项使用 AirPlay。
- Mac 上解锁并信任电脑后启动投屏，按系统提示允许采集。源码运行需安装 Xcode 命令行工具。
- Windows 上需先安装 Microsoft Store 的「Apple Devices」并打开一次，或安装 Apple 官网的 iTunes。确认能看到手机信息后再启动投屏。首次检测到在线手机后会按需下载约 11.3 MB 的 libusb-win32 采集组件，以及现有的 PyAV 解码器；组件经 SHA-256 校验后缓存。首次采集会请求管理员权限，仅为这台 iPhone 安装 USB 过滤驱动，不会替换苹果官方驱动。请保持手机解锁。libusb-win32 按 LGPL 发布，仅在启用 Windows USB 投屏时下载。
- Mac「系统镜像」打开苹果自带的 iPhone 镜像应用。AirPlay 内嵌接收仍在测试。Apple 芯片 Mac 和 Windows x64 首次启动 AirPlay 时按需下载投屏组件，校验后保存在用户目录。应用升级时继续使用相同版本的组件，只有组件更新、文件损坏或手动移除后才需要重新下载。Windows 使用系统自带的服务发现功能，无需单独安装 Bonjour。若防火墙弹窗，请仅在可信的专用网络允许访问。源码运行和没有组件清单的旧版本仍依赖系统安装的 UxPlay（支持 `-vrtp`）、Bonjour 和 GStreamer。在同一可信网络内选择「AirPlay 测试版」，再从 iPhone 控制中心的屏幕镜像选择「豆荚助手」。默认免码，同一网络的其他设备也能投屏。共享网络建议先勾选「要求输入配对码」。支持观看、本地标注，以及通过蓝牙 HID 反控。受保护画面可能无法显示。
- iPhone 反控需要在 iPhone 打开「设置 → 辅助功能 → 触控 → 辅助触控」，再从「辅助触控 → 设备 → 蓝牙设备」配对。Mac 广播名为「豆荚工具」；Windows 使用这台电脑的蓝牙名称，并要求蓝牙适配器支持外设模式。配对后请在主界面确认蓝牙设备是投屏手机，点击「确认控制」。投屏和蓝牙身份无法自动匹配，反控只锁定首台完成键鼠订阅的设备，断线重连需再次确认。换手机时先断开旧手机蓝牙，再重新连接反控。支持左键点击或拖动、滚轮、主页和英文键盘输入。粘贴会模拟逐键输入（含回车），每次最多 512 个字符，含不支持的字符时整段不发送。中文请用手机拼音输入法输入拼音。若电脑无法作为蓝牙外设，仍可观看和标注。

### 投屏 UI 标注（Android / iPhone）

- 在主窗口或独立小窗开启「UI 标注」。默认快速模式：右键点选或拖框，输入意见后回车，Esc 取消输入。Android 与已配对反控的 iPhone 左键仍可操作手机。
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

正式版默认在启动后检查 GitHub Release，也可在设置关闭自动检查或点「检查更新」。发现新版后可选「稍后再说」或「立即更新」。确认后自动下载、校验 SHA-256、准备安装，随后退出并重启应用，期间会中断投屏。下载阶段可以取消。开发版及未打版本标签的 CI 包不检查更新。

Windows 安装版静默运行 Setup，便携版使用 ZIP 原地更新并保留额外文件。macOS 两种版本均使用 DMG 替换原位置的应用，系统可能要求授权。从只读映像启动时，请先把应用复制到可写目录。更新失败可在设置中打开发布页手动安装。退出后发生的安装错误会提示安装包和日志位置，未确认启动时保留可用备份。首次升级到包含此功能的版本仍沿用旧版安装流程。

## 屏幕边缘菜单

在「设置 → 边缘菜单」选择一条边，鼠标在任意显示器的这条边中央短暂停留即可展开，移开自动隐藏。上下为横排，左右为竖排。Windows 默认上方，macOS 默认刘海，菜单栏里可切换远程模式。默认使用纯黑的「墨曜」，也可选松绿或珍珠白，或随时关闭菜单。

在「默认停留」选择「常用」或「快捷」，下次触发时会直接打开对应页面。四边模式会尽量让入口对准触发点，不移动系统鼠标。macOS 刘海模式保留固定位置。

「指令」按收藏、最近使用和其他操作排列。滚动查看更多，点放大镜打开全局搜索。Mac 的阅读缩放和指定窗口切换需要辅助功能权限，缩放效果取决于前台应用是否支持相应快捷键。

在边缘菜单的「快捷」页，可按推荐（收藏优先）、最近使用、名称或手动顺序排列，选择会自动保存。点右上角的放大镜可直接搜索指令名称和分组。拖动整条指令可调整顺序。鼠标移到指令上，点右侧图钉可置顶或取消置顶，不影响工作台收藏。置顶指令可单独拖动排序。点「展开全部」可以多看几行，剩余指令可滚动查看。

## 发布版本

推送符合 `v*` 的 Git Tag 后，GitHub Actions 会自动：

1. 在 Windows 和 Apple Silicon macOS 上运行测试并打包；
2. 生成 Windows EXE 安装包和 ZIP、macOS PKG 安装包和 DMG；
3. 计算 SHA-256 校验文件；
4. 创建 GitHub Release，并上传安装包和校验文件。

正式版复用 `scripts/pinned_airplay.py` 指定的 AirPlay 组件。更新组件时同步修改来源版本和两个平台的 SHA-256。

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
