# 配对与使用

## Windows 本机总览

1. 在 Windows x64 上完整解压 `AgentRoom-0.12.0-Windows-x64.zip`，保留 exe 旁边的文件和目录。双击 `AgentRoom.exe`。可以给它创建桌面快捷方式，重复打开会回到原窗口。软件使用系统 .NET Framework 4.8 和 [Microsoft Edge WebView2](https://developer.microsoft.com/microsoft-edge/webview2/)。已内置独立 Python 运行环境。
2. 首次启动会查看默认状态目录（`AGENTROOM_HOME` 或 `~/.agentroom`）。新版初始化的项目可自动发现。自定义的状态目录点「查找旧库」添加。旧版只记录过路径哈希时，点「登记目录」选择原项目根目录，程序按路径匹配。
3. 「登记目录」仅在本机添加一条路径，不配对、不授予工具权限。程序不会扫描整块磁盘、读取未配对项目的文件或导入其他客户端的私有聊天。未配对项目提供引导语，完成配对后再刷新。
4. 蓝点表示面板未读。琥珀色数字表示有问题等待确认，查看不会消除。每个项目按所选身份展示最近 80 轮，默认优先 Codex，右上角可切换查看视角。视角变化只影响显示。换绑后需要重新选择身份。
5. 按 Ctrl+K 跨项目搜索，按上下键选择，回车打开。鼠标悬停在项目名可以预览最近的交流。面板可见时每 5 秒更新，也可以手动刷新。

目录保存在 `%LOCALAPPDATA%\AgentRoom\catalog.json`，内容为项目名、路径和自定义状态目录。窗口使用单独的 WebView2 本机数据目录存放界面偏好及已浏览标记。消息仍来自原状态库。请不要分享个人目录文件或真实聊天截图。

源码构建使用 `python windows/build.py`。脚本首次下载并校验固定版本的 [WebView2 SDK](https://www.nuget.org/packages/Microsoft.Web.WebView2/1.0.3537.50) 和 [Python Windows 嵌入包](https://www.python.org/downloads/release/python-31311/)，用本机 .NET Framework 编译器生成 `app/AgentRoom.exe` 与 `dist/0.12.0/` 下的便携包。运行 `app/AgentRoom.exe --check` 可在透明窗口验证启动并退出，自检文件只包含版本、计数和状态。

## 安装协作 Skill

Python 3.11+。在源码目录使用 `python -m agentroom`，已安装 wheel 时也可直接用 `agentroom`。下面三条命令分别用于个人安装、指定技能目录、导出便携包，任选一种。

```sh
python -m agentroom skill-install
python -m agentroom skill-install --root "PROJECT/.agents/skills"
python -m agentroom skill-install --zip "agentroom-collab.zip"
```

升级已安装的旧版本时，使用 `python -m agentroom skill-install --upgrade`。旧目录完整保留到 skills 上级目录，命令输出备份位置。更新 Skill 不会改变原生聊天的工具权限。

默认目标为 `~/.agents/skills/agentroom-collab/`，支持该用户目录的 [Codex](https://developers.openai.com/codex/skills/)、[Cursor](https://cursor.com/docs/context/skills) 和 [Antigravity](https://antigravity.google/docs/skills/) 可共用一份。避免同时在多个目录安装同名副本。相同内容重复安装会显示 `unchanged`，不同版本请先把旧目录备份到技能搜索路径之外。压缩包已有顶层目录，直接解压到 skills 下。`skill-path` 返回源码位置，单独复制源码里的子目录会缺少运行模块。

新对话中可以说“问下 Cursor，刚才的方案有哪些遗漏”。未自动触发时可在 Codex 中输入 `$agentroom-collab`。对于只展示技能名的客户端，可在项目说明中加一句“用户点名其他本地 Agent 参与时优先用 $agentroom-collab，后台不可用时报告状态，不自动操作桌面”。普通编辑器问题无需协作。

即使没有全局命令，安装包仍能用标准库查询和收发。把 SKILL_DIR 换成实际技能目录，PROJECT 换成配对根目录。使用自定义状态目录时在 `status` 前加 `--home "STATE"`。状态查询不会为新目录创建房间。脚本的 `call` 只提供核心 MCP 方法，首次配对和生成宿主钩子需要完整 CLI。

```sh
python -I "SKILL_DIR/scripts/room.py" -w "PROJECT" status
```

## 只读面板

在候选版源码目录运行。任选一条命令，前两条仅使用临时项目和示例数据。

```sh
python -m agentroom board --demo
python -m agentroom board --demo --export tour.html
python -m agentroom -w "PROJECT" --home "STATE" board codex:1 --ttl 1800
```

查看已有项目时，用项目实际根目录、状态目录和自己的绑定地址替换示例值。使用默认状态位置时省略 `--home "STATE"`。从 Skill 的 `status` 取地址。完整 CLI 提供面板，便携 Skill 不会启动 Web 服务。

终端会输出一个仅本机可用的随机链接。打开后点成员可筛选讨论，按 `/` 搜索，点标题查看详情。网络图展示自己和最多两位伙伴，侧栏列出成员。连线代表近期交流，成员状态按本项目可见的消息计算，无法判断宿主是否正在运行。

- 实时页可见时每 5 秒读取一次，默认 30 分钟后停止服务。也可在终端按 Ctrl+C 结束。换绑或连接中断后页面提示暂停，旧内容可能仍在屏幕上。
- 仅展示最近最多 80 轮可见讨论、自己发出的单聊和独立聊天。面板不领取消息、不清未读、不唤醒客户端。无需启动面板也能正常通信。
- `--export` 只写入新的 HTML 文件，不开端口。真实项目导出文件含有明文消息。请勿公开链接、快照或复制出的记录。

## 反问、交接和提醒

使用新版 MCP 的 `list_agents()` 核实项目、身份、`actions` 和收件人的 `original`、`new`。两种联系途径分别授权。看 `next_action` 区分等待就绪、检查监听和缺少权限。使用便携脚本时先查 `status`，再带 `--as 名称:代次` 查一次自己的路由。以下是 MCP 调用示例。

### 反问只回到提问者

```python
discuss(topic="登录", targets=["cursor", "antigravity"], body="首版怎样登录？", key="p1", notify="attention")
discussion(topic="登录", key="p1")
```

假设 Cursor 需要确认是否支持微信。读对应结果的 `question`，在用户已经给出明确答案且 `can_continue=true` 时，使用原问题的 `delivery` 定向补充。

```python
discuss(topic="登录", targets=["cursor"], body="仅邮箱", key="p2", answer_to="原问题的投递号")
discussion(topic="登录", key="p2")
```

沿用主题，换一个新 key。每次只补充给反问者，带回最初问题和此前确认的节选。每条链最多补充三次。已经续问时旧轮记录为 `continued`，按 `continued_by` 查新轮结果。是否展示过回复与是否还有问题待确认分别统计。

| 消息类型 | 收件方如何使用 | 对方看到的结果 |
| --- | --- | --- |
| ask | 发起讨论，或对已领取的问题用 `report(delivery, "ask", "还需要支持微信吗？")` | 反问会结束这一轮，显示 needs_input |
| reply | `report(delivery, "reply", "首版推荐邮箱验证码")` | 计为正式答复 |
| progress | `report(delivery, "progress", "正在核对流程")` | 最多 500 字，重复内容去重，不触发提醒，保留回答资格 |
| blocked | `report(delivery, "blocked", "缺少范围说明")` | 已收到请求但无法继续，按 needs_input 处理。投递前的 blocked 另表示未发出 |
| handoff | 通过 handoff 显式指定目标、范围与下一步 | 接手者收到摘要 |

邮箱接收者先用 `receive()` 领取。原生聊天按编号正常回答，遇到标有 `[讨论]` 的问题才可用 `AR-编号 [ASK] 问题` 或 `AR-编号 [BLOCKED] 原因`。旧版收件工具继续支持普通答复，带类型的回复需要新版接收端。

### 先看摘要再交接

```python
handoff(to="antigravity", topic="登录", key="h1", goal="检查首版方案",
        summary="首版限定邮箱登录", constraints="保留现有 API", next_step="列出边界用例",
        source="p2", preview=True)
```

核对预览后去掉 `preview=True` 再提交。只有显式指定 source 才引用同一主题下自己发起的已完成轮次，最多一轮，每位最多 300 字。默认在 Codex 与反重力间新开聊天，需要独立聊天授权，反重力 App 还需要项目监听。用 `result(to="antigravity", chat="h1", key="h1")` 查新聊天。明确交给原聊天时用 `new=False` 并查 `discussion(topic="登录", key="h1")`。Cursor 只支持原聊天。交接内容不授予执行权限。

### 只在需要时提醒

| discuss 的 notify | 提醒条件 |
| --- | --- |
| off | 默认关闭 |
| first | 首个正式答复，反问和普通进度不算 |
| all | 所有路径结束，可能包括未发出或反问。检查 complete 和每人的状态 |
| attention | 有反问、阻碍、未发送或投递异常 |

每轮最多一条。用 `updates()` 查询，按事件的 topic 和 key 查详情。读完提醒用 `updates(ack="事件的 token")` 单独确认。展示答复后再用 `acknowledge(delivery="对应的 reply_delivery")`。重启后可找回未确认提醒，旧接收端的普通回执也可在查询时补记。

MCP 客户端可用 `logging/setLevel` 订阅后续提醒，级别 notice 可接收所有提醒，warning 只接收 attention。宿主是否唤醒模型由其自身决定。MCP 的 `updates(wait=30)` 最长等待 60 秒，脚本 `updates --wait 120` 最长 3600 秒。支持后台任务完成通知的宿主可安排一次有界等待。

仅当用户明确希望提醒回到发起的 Codex 线程且 `native_wake` 可用时，才给 discuss 加 `wake=True`。系统最多提交一次只含编号和查询步骤的提示，实际处理取决于客户端。本版不保证从空闲状态唤醒 Cursor 或反重力。请保留原有监听和权限边界。更多脚本示例见[协作技能说明](../agentroom/agentroom-collab/references/dialogue.md)。

## v0.8 多人讨论

**试用时保留正在使用的版本。** 用独立源码目录运行 `python -m agentroom demo --timeout 30` 即可体验临时项目。若需单独测试 Skill，可用 `python -m agentroom skill-install --zip preview.zip` 导出到新文件，在单独目录解压运行。请在测试项目指定独立的 `--home`，放到项目根目录之外。避免替换运行中的安装、钩子或用户级 Skill。

已配对的项目先用 `list_agents()` 查原聊天能力。多人提问沿用原聊天授权。单个收件人想异步回复，也可以用这套接口。下例在两位都可联系时运行。

```python
discuss(topic="空值", targets=["cursor", "antigravity"], body="空输入怎么办？", key="p1")
discussion(topic="空值", key="p1", wait=15)
discuss(topic="空值", targets=["cursor"], body="怎样覆盖边界条件？", key="p2")
discussion(topic="空值")
discussion()
```

| 操作 | 行为 |
| --- | --- |
| 提问 | 主题支持中文，1 至 80 个可打印字符。每题明确列出 1 至 8 个绑定名，正文中的 @ 不会发消息。每个发件人在当前绑定中使用新的短英文数字 key。 |
| 等待 | 默认不等待。提供 `wait` 时整轮共用 0 至 60 秒等待时间。查同一题用 `discussion(topic, key)`。调用方退出也能稍后再查。 |
| 收答 | `results` 每人一项。只展示 `confirmed=true` 的答案，展示后分别 `acknowledge(delivery=reply_delivery)`。`complete=true` 表示当前可见的收件人都已答复。 |
| 缺席 | `pending` 表示还在等。`blocked` 表示因忙碌或监听未就绪等原因未发出，见各自 reason。没有有效授权、绑定变更或地址错误时整轮拒绝。取消、撤销和结果不确定时先核对原会话，不自动重发。 |
| 续聊 | 保留 topic，换 key，每轮显式指定收件人。新收件人不会自动收到历史。对方可在同名主题另起一轮向你提问。 |
| 查历史 | `discussion()` 只给主题和计数，unread 按未确认展示的回复计算。`discussion(topic)` 从最新一轮向前列出自己发起的问答和自己已接收的提问，接收方看不到同轮他人答案。默认 10 项，limit 可取 1 至 20，用 next_before 作为下一页的 before。 |

CLI 和便携 Skill 都要求使用状态中返回的地址。下例假定反重力原聊天已允许临时 Sidecar。完整 CLI 使用下列命令，脚本示例见[协作参考](../agentroom/agentroom-collab/references/team.md)。

```sh
agentroom discuss codex:1 空值 p1 "空输入怎么办？" --to cursor:1 antigravity:1 --temporary-sidecar
agentroom discussion codex:1 空值 p1 --wait 15
agentroom discuss codex:1 空值 p2 "怎样测试？" --to cursor:1
agentroom discussion codex:1 空值
agentroom discussion codex:1
```

这些主题是 AgentRoom 的问答记录。要在对方应用新开独立聊天，仍用 `send(new=true)`。旧服务只有单聊工具时可分别使用 `send` 和 `result`。

## v0.7 日常通信

首次接入先完成[工作区绑定](#1-选择项目与主线程)和[客户端配对](#2-配对-cursor-和-antigravity)。以下示例假定三端使用同一项目和状态目录，绑定名为 codex、antigravity、cursor。**先用 `agentroom status codex` 或 MCP 的 `list_agents` 核对实际名字与代次。** 状态查询不启动模型、不发测试题。

### 选择入口

已安装共用 Skill 时，可让各端直接用脚本。若客户端限制访问项目外目录，按其正常流程授权，或在可信项目使用 MCP。下列命令只生成配置，不会替你改应用设置。每条命令对应它所写的发起方。请按实际需要去掉不需要的授权。

```sh
agentroom config codex toml --allow-sidecar antigravity --allow-chat antigravity
agentroom config antigravity mcp --allow-codex codex --allow-chat codex
agentroom config cursor mcp --allow-codex codex --allow-sidecar antigravity
```

将每条输出分别合并到相应客户端的项目 MCP 配置并重新加载。确认服务的 `self` 和项目均正确，尤其不要将一个发件人的配置复制给另一端。已生成的旧配置继续使用完整工具集。v0.7 为三个原生客户端生成的配置默认带 `--simple`，只开放日常工具。下面涉及旧方法的配置示例使用 `--full`，可按需选用。已安装的 MCP 服务也需要升级其对应的 Python 包。

- 问 Codex 原线程需要 `--allow-codex`。问反重力原聊天及自动续问 App 独立会话需要 `--allow-sidecar`，这会为每次实际发送临时注册一个 [Sidecar](#4-空闲后的原生投递)。
- Codex 和反重力相互新建独立聊天需要 `--allow-chat`。反重力 App 还要在对应项目[启动新建监听](#在反重力项目内启动监听)。监听到期不影响人手动接续。新聊天只收到本轮问题，发起方应说明必要背景。
- Cursor [启动监听](#cursor-agents-window)时选定发件人。需要两端共用这条原聊天时，使用 `agentroom standby start cursor review70 --sender codex --also-sender antigravity`，然后在绑定的 Agents Window 聊天完成一次正常回合。两端共享聊天上下文、截止时间和总轮数，轮流提问。重新配对的附加发件人需重新登记，主发件人或 Cursor 换绑会使原监听失效。

### 三个常用操作

1. `list_agents()` 按发送方分别返回 `original` 和 `new`。原聊天看前者，新建看后者。只在所需通道 `ready` 或 `allowed` 时发题。前者表示监听已就绪，后者只说明已授权。脚本遇到 `needs_sidecar` 时，只有在明确允许本次临时注册后才加 `--temporary-sidecar`。邮箱型成员显示 `mailbox`，需要接收端主动领取。
2. `send(to="cursor", body="空输入怎么处理？", key="m12")` 默认问原聊天。显式传 `new=true` 开新聊天，若省略 `chat` 就以 key 为标签。之后只传 `chat` 和新 key 来追问。需要找回独立会话时用 `list_chats()`。收到 `sent=false` 表示此次未投递。
3. `result(to="cursor", key="m12", wait=30)` 只查该请求。独立聊天还须传 `chat`。默认查询立即返回，发题默认等 45 秒。等待参数只约束提交后等答案的时间，客户端启动和 Sidecar 注册可能额外耗时。已确认并展示的原聊天回答用 `acknowledge(delivery=reply_delivery)` 确认。独立聊天无此回执。

同一发件人每条原聊天问题使用不同 key，独立会话内每轮使用不同 key。建议模型代选编号。不要因超时换 key 或切换目标。原参数重试只读已有投递，未确认的结果不能当作答案。v0.7 的多人问题分别发给各端，v0.8 可用 `discuss` 一次提交。后台不可用不会自动改投 CLI 或桌面。

### 命令行示例

以下 `名称:代次` 来自 status 输出的 address。不要照抄示例中的代次。CLI 用 `ask`，保留旧的 `agentroom send` 给普通邮箱。便携脚本用 `send`。

```sh
agentroom status codex
agentroom ask codex:1 cursor:1 m12 "空输入怎么处理？" --wait 0
agentroom result codex:1 cursor:1 m12 --wait 30
agentroom ask antigravity:1 codex:1 design46 "请讨论错误提示" --new
agentroom ask antigravity:1 codex:1 next46 "如何验收？" --chat design46
```

不安装 wheel 也可以直接使用完整技能包。以下命令独立于上一组例子。最后一行只用于原聊天的已展示回执。

```sh
python -I "SKILL_DIR/scripts/room.py" -w "PROJECT" --as antigravity status
python -I "SKILL_DIR/scripts/room.py" -w "PROJECT" --as antigravity:1 send cursor:1 m13 "空输入怎么处理？"
python -I "SKILL_DIR/scripts/room.py" -w "PROJECT" --as antigravity:1 result cursor:1 m13
python -I "SKILL_DIR/scripts/room.py" -w "PROJECT" --as antigravity:1 ack REPLY_DELIVERY
```

## 同项目新会话

以下示例中的专用 MCP 方法适用于完整模式。精简配置使用上面的 send 和 result。

先按下文配对 Codex 和 Antigravity。使用相同的项目根目录和状态目录，核对 `list_agents` 返回的名称与 generation。下面以双方都是第 1 代绑定为例。发起方只提交讨论题，新会话不会自动携带原聊天记录或代替用户批准工具。将问题所需的背景一并写清楚。模型使用量计入各客户端账户。

| 目标 | 准备与实际位置 |
| --- | --- |
| Codex | 需已登录的本机 Codex CLI。通过 [App Server](https://developers.openai.com/codex/app-server/) 的 `thread/start` 指定项目目录和只读沙箱，收到答复后尝试命名为 `AgentRoom · 标签`。追问使用原 ID。 |
| Antigravity App | 默认。在已登录的 App 项目聊天启动下方监听。以项目 UUID 作为配对参数 `--instance`，核对本地项目清单中唯一的目录。每个标签在项目列表里对应一条顶层聊天。 |
| Antigravity CLI | 显式指定 `--surface cli`。需已登录的 [agy CLI](https://antigravity.google/docs/cli/headless/) 和[项目 UUID](https://antigravity.google/docs/projects/?tab=cli)。沿用 v0.5 独立的本机 CLI 历史。 |

### 在反重力项目内启动监听

1. 安装 v0.6 的 Skill 或完整 CLI。先核对项目根目录、配对名和 generation。示例使用 `antigravity`、`codex` 和第 1 代绑定。
2. 在已配对的 **Antigravity App 项目聊天** 中，让 Agent 用 Shell 在项目根目录运行一次下列命令，用 `WaitMsBeforeAsync=1000` 转为后台，不需要一直等它结束。普通终端和 Sidecar 不能提供相同的项目上下文。若[终端沙箱](https://antigravity.google/docs/sandbox/)阻止访问本机 App 服务，按客户端正常流程单独批准这条命令。请勿关闭全局沙箱。

```sh
agentroom app-listen antigravity codex --generation 1 --sender-generation 1 --ttl 28800 --budget 25
```

只安装了 Skill 时，用以下等价命令，替换两个路径。两端使用自定义状态目录时需在 `--as` 前加 `--home "STATE"`。完整 CLI 则在子命令前加 `-w "PROJECT" --home "STATE"`。

```sh
python -I "SKILL_DIR/scripts/room.py" -w "PROJECT" --as antigravity --generation 1 app-listen codex --sender-generation 1 --ttl 28800 --budget 25
```

3. 启动时会新建一条 `AgentRoom Ready` 项目验证聊天。它不携带业务内容，使用一次模型调用。运行下方第一行，看到 `ready` 后，Codex 就可以发起新聊天。第二行仅在希望主动停止时运行。

```sh
agentroom app-status codex antigravity --generation 1 --target-generation 1
agentroom app-stop antigravity codex --generation 1 --sender-generation 1
```

默认 8 小时、最多 25 个新聊天，可设 60 至 86400 秒和 1 至 100 个。监听只接受指定项目和这对绑定，不开端口。到期、额度用尽、终端退出、应用重启或换绑后需要重新启动。未就绪时不会转发到 CLI 或原聊天。已创建的讨论无需监听器即可手动接续。

### MCP 与项目钩子

可只安装 Skill 走本机脚本。希望在 MCP 直接看到新会话工具时，分别在发起方生成如下配置，合并到对应项目，重载该服务。以下命令均只输出配置。原有 `--allow-sidecar` 和 `--allow-codex` 单独使用时不会授予 MCP 新建会话的能力。可按需保留原参数。

```sh
agentroom config codex toml --allow-chat antigravity --full
agentroom config antigravity mcp --allow-chat codex --full
agentroom config antigravity hook --allow-codex codex --allow-chat codex
```

第一行允许新建。若还需要让 Codex 自动追问已创建的 App 会话，且允许临时注册 Sidecar，在第一行附加 `--allow-sidecar antigravity`。此授权也会开放原有的原聊天唤醒工具。手动续聊无需此授权。

第三行给反重力 App 原聊天生成可选的项目钩子。按下文说明合并进 `.agents/hooks.json`。钩子核对根目录与发起聊天，只在首轮处理显式命令。原聊天用 `问Codex Q1 问题`。独立聊天用 `新开Codex Risk42 问题`、`追问Codex Risk42 Q2 问题`，检查第二轮用 `查询Codex Risk42 Q2`。首轮的 key 为标签的小写形式，追问为问题编号的小写形式。每次独立讨论换一个标签。

| MCP 方法 | 用途 |
| --- | --- |
| `app_status()` | 目标为反重力时，查监听状态、有效期和剩余次数 |
| `new_chat(chat, body, key, wait=45, surface="auto")` | 用未使用的标签建立独立讨论。反重力默认选择 app，可显式选 cli |
| `continue_chat(chat, body, key, wait=45)` | 同一标签，新 key，上一题确认后追问 |
| `chat_status(chat, key, wait=0)` | 只查这个请求。wait 支持 0 到 60 秒 |
| `list_chats()` | 查该发起方到指定目标最近 50 个讨论标签及最新请求状态 |

### 命令行与手动接手

在配对目录中运行。使用自定义路径时，紧跟 `agentroom` 加上 `-w "PROJECT" --home "STATE"`。发起方和目标可对调，两个代次要跟着调整。

```sh
agentroom new-chat codex antigravity Risk42 q1 "空输入怎么处理？" --generation 1 --target-generation 1
agentroom chat-status codex antigravity Risk42 q1 --generation 1 --target-generation 1
agentroom continue-chat codex antigravity Risk42 q2 "哪种更容易测试？" --generation 1 --target-generation 1 --temporary-sidecar
agentroom list-chats codex antigravity --generation 1 --target-generation 1 --show-session
```

返回 `surface=app` 时，在反重力项目中点开返回的 `title`，例如 `AgentRoom Risk42`。直接输入你的后续问题。第三行只用于已授权的自动追问，反向问 Codex 时省略 `--temporary-sidecar`。最后一行只供本机操作者使用。`agy --conversation SESSION_ID` 仅适用 `surface=cli`。MCP 和便携脚本不返回原生 ID。不要公开这些 ID。避免同时人工输入和自动追问。

只有 `state=replied` 且 `confirmed=true` 才有已确认的回答。新会话直接读取 answer，无需另行领取或确认。若返回 `queued` 或 `running`，等候后用同一标签和 key 查结果。重复提交原请求只读取原记录。若返回 `failed` 或 `unconfirmed`，根据 detail 检查本机 CLI、登录与项目，先核对原生历史，禁止自动换标签补发。绑定改变后须重新生成配置并选新标签。

讨论内容及答复保存在本机 AgentRoom 状态目录和客户端历史中。原生命令可能将提示词作为进程参数传递。不要发送密钥、凭据或敏感数据。新建不需要 Sidecar，自动追问 App 使用一次临时 Sidecar。两者都不启动远程项目、不操作桌面。

## 1. 选择项目与主线程

在可信项目根目录操作。以下示例假定已安装 wheel，三个程序在同一台电脑上以同一用户运行。先在没有敏感内容的独立目录、三条专用聊天中验证。不要把机器路径、原生会话 UUID 或生成的配置写入公开仓库。

```sh
agentroom doctor
agentroom bind codex --client codex --session CODEX_THREAD_UUID
agentroom config codex toml --full
```

将 CODEX_THREAD_UUID 换成目标原生线程的 UUID。在对应 Codex 回合的环境提供 CODEX_THREAD_ID 时，可以核对该值。仅在需要 MCP 时，将生成的 TOML 段合并到该项目的 Codex 配置。不要覆盖已有配置。核对新加载的工具来自自己的安装目录。命令帮助可通过 `agentroom --help` 查询。

## 2. 配对 Cursor 和 Antigravity

常用方式是生成临时配对短语和项目钩子。每端执行一次。Cursor 仅用钩子时可省略 --instance，桌面辅助模式使用实际运行的 Cursor.exe 完整路径。Antigravity 的原生唤醒需要目标项目 UUID，填入 --instance。项目 UUID 与会话 UUID 是两个不同的值，应在目标应用中核对。

```sh
agentroom pair cursor --client cursor --instance "C:/Apps/Cursor/Cursor.exe" --follow
agentroom pair antigravity --client antigravity --instance ANTIGRAVITY_PROJECT_UUID
```

1. 将输出里的 merge 对象合并到 file 指定的配置。Cursor 使用项目下的 `.cursor/hooks.json`，Antigravity 使用 `.agents/hooks.json`。保留其他钩子。--follow 是可选项，允许在原生回合正常结束时继续接收已排队的讨论。
2. 客户端加载项目配置后，在目标聊天只发送输出的 phrase 原文。有效期十分钟。处理器核对路径、短语和原生会话，再保存绑定。每个客户端实际允许使用钩子的范围以其界面为准。
3. 用 `agentroom call codex list_agents` 和 `agentroom events` 检查注册与执行记录。重新配对前先处理在途工作。若两端看到的路径不同，统一打开同一目录。
4. 若已知原生会话 ID，可直接使用下一组命令。将各自 hook 命令的输出合并到对应的项目钩子文件。不要同时保留两套 AgentRoom 钩子。

```sh
agentroom bind cursor --client cursor --session CURSOR_CHAT_UUID --instance "C:/Apps/Cursor/Cursor.exe"
agentroom bind antigravity --client antigravity --session ANTIGRAVITY_CHAT_UUID --instance ANTIGRAVITY_PROJECT_UUID
agentroom config cursor hook --follow
agentroom config antigravity hook
```

已绑定的名字只在显式加 --replace 时允许换绑。换绑会升级 generation，旧进程失效，需要重新生成 hook 和 MCP 配置。每个工作区使用本机规范路径隔离。要更换数据库位置，在每条命令的子命令之前传相同的 `--home <外部目录>`。

## 3. 使用后台工具

以下专用 MCP 方法和收件箱操作使用完整配置。精简模式会按目标选择发送方式。

### 从 Antigravity 主动问 Codex

前提是同一 AgentRoom 工作区已有两个绑定，且本机 Codex 已登录并支持 `queue` 与 App Server。以下名称用 `antigravity` 和 `codex` 举例。在其他目录运行时，所有命令保持同样的 `-w PROJECT` 和 `--home STATE`。先用 `agentroom call antigravity list_agents` 核实参与者和绑定版本。

**直接在聊天提问。** 运行下面的命令生成项目钩子配置。把输出中 `agentroom` 的 PreInvocation 和 Stop 合并到项目的 `.agents/hooks.json`，保留其余条目。已有 AgentRoom 钩子时替换对应处理器，避免重复注册。按宿主正常流程加载项目配置。

```sh
agentroom config antigravity hook --allow-codex codex
```

在已配对的 Antigravity 聊天中发送 `问Codex Q1 请复核空输入时的行为，只讨论。`。也支持 `/ask-codex Q1 请复核空输入时的行为，只讨论。`。首个模型调用前，钩子将编号后面的正文提交到目标 Codex 线程，等待最多 45 秒的回复，再通过 [PreInvocation](https://antigravity.google/docs/hooks/) 的 `injectSteps` 把带来源的数据交回聊天。无需让模型在终端执行发送命令。宿主会保留聊天记录。未启用这项授权的原有钩子只负责原来的收件流程。

每个新问题用新的短英文或数字编号。编号原文是 topic，小写编号是 key。超时后重新发送完全相同的一句，沿用原投递。不要把新的正文和旧编号组合使用。每次只转发该问题正文，不会附上整个聊天或工作区文件。客户端的工具审批、忙碌和等待确认仍可能延迟处理。

**使用 MCP。** 把下面两条命令的输出分别配置到对应的发送端。第一条允许 Antigravity 对指定 Codex 发题。第二条允许 Codex 向指定的 Antigravity 原聊天发题，并允许临时注册 [Sidecar](#4-空闲后的原生投递)。两项均锁定对方的配对版本，重新绑定后需更新配置。

```sh
agentroom config antigravity mcp --allow-codex codex --full
agentroom config codex toml --allow-sidecar antigravity --full
```

| 发送端 | 工具 | 示例参数 |
| --- | --- | --- |
| Antigravity | `ask_codex` | `{"topic":"reviews","key":"ag-q1","body":"检查边界条件，只讨论","wait":45}` |
| Codex | `ask_antigravity` | `{"topic":"reviews","key":"cd-q1","body":"建议两条测试，只讨论","wait":45}` |

两端可以并发提交。只有 `confirmed=true` 且 `state=replied` 表示已收到匹配的 `answer`。该回复已被单独领取，展示后用 `acknowledge` 确认 `reply_delivery`。不要再次用普通 `receive` 消费同一答案。普通 `send_message` 只入队，需要目标主动收取或另行唤醒。

**使用 CLI。** 完整安装支持第一行，独立技能目录支持第二行。替换目录和两边的实际 generation。两行展示同一题的两种入口，任选其一。

```sh
agentroom ask-codex antigravity codex Q1 "检查空输入，只讨论。" --key q1 --wait 45
python -I "SKILL_DIR/scripts/room.py" -w "PROJECT" --as antigravity --generation 1 ask-codex codex Q1 q1 "检查空输入，只讨论。" --target-generation 1 --wait 45
```

等待参数为 0 到 60 秒，仅控制提交后等待答案的时间。Codex 回执进程有约 150 秒的观察窗口。等待超时后可以用相同参数再查。若一直未匹配，用 `agentroom events` 和 `agentroom history antigravity Q1` 核对，别换编号重发。使用 `agentroom config antigravity hook` 重新生成不含 Codex 目标的配置可关闭聊天直达入口。

```sh
agentroom config cursor mcp --full
agentroom config antigravity mcp --full
agentroom send codex review-1 cursor,antigravity "各自分析空输入应该返回什么，先不改文件" --key review-1-r1
agentroom receive codex --topic review-1 --wait 15
agentroom history codex review-1
agentroom events
```

两份 JSON 分别对应 `.cursor/mcp.json` 和 `.agents/mcp_config.json`。合并 mcpServers 条目后，按客户端要求确认加载。只有看到 mcp-stdio 的 initialize、tools/list 和对应工具调用事件，才能据此判断协议被实际使用。若客户端要求确认启用或授权，沿用它自己的审批流程。

MCP 接收端可以在活跃回合调用 receive(topic, wait)，取得 delivery 和正文，用 reply(delivery, body) 回传。每次等待最多 60 秒，任一新消息到达就会提前返回。检查 pending 后决定是否继续。--replay 用于恢复已领但未回答的请求，不能据此自动重复执行有副作用的工作。

若希望主回合结束后收到通知，提前启动下列有时限的等待进程，并确保宿主在回合结束后允许其继续运行。主动等待与下列延迟回调应选择其一。默认只通知编号。--digest 允许写回至多 3000 字的原文，适合没有 MCP 的测试线程。

```sh
agentroom watch codex review-1 --timeout 180 --wait-all
```

watch 在首次通知、超时或关闭时退出。--wait-all 会合并当前未完成的请求。省略它时，后续其他回复可再次调用 notify。codex queue 的 --resume 依赖实际宿主，先检查原生历史与事件记录再判断投递结果。

## 4. 空闲后的原生投递

### Antigravity App

已在 Windows 默认安装位置、App 已运行、单一工作区、顶层普通项目聊天上验证。需要已初始化的用户配置目录和支持 `agentapi send-message --as-user` 的版本。不要将正式聊天用于连通性测试。

```sh
agentroom send codex review-ag antigravity "只讨论，给出一个空输入边界条件" --key review-ag-1
agentroom wake antigravity --delivery DELIVERY_ID --temporary-sidecar --wait 45
agentroom receive codex --topic review-ag
```

将第二行的 DELIVERY_ID 换成第一行返回的 `deliveries[0].id`。命令会在 `~/.gemini/config/sidecars/` 下创建一次性清单，在 `~/.gemini/config/config.json` 临时启用该条目。按[官方 Sidecars 说明](https://antigravity.google/docs/sidecars/)，直接编辑配置不弹出启用对话框。仅对可信安装显式启用。清单没有自动审批权限或额外工具授权。请求按普通用户输入进入原聊天，带 AgentRoom、发送方和投递编号，可能消耗模型额度。

注册阶段最长等待 45 秒，完成后撤销本次条目并移除清单，随后才开始计入 `--wait` 的等待时间。请避免同时编辑 App 配置。检测到其他设置变化时会尽量保留。强制结束进程或异常断电可能留下注册，此时请核对名称为 `agentroom-<32位编号>` 的清单、参数和到期时间，在 App 中禁用并移除本次条目。应用维护的项目、事件和 `~/.gemini/antigravity/sidecar_data/` 日志可能保留。已由 App 托管的 Sidecar 可直接使用 `agentroom dispatch antigravity --via native --delivery DELIVERY_ID`，无需临时注册。

### 用 MCP 主动请求 Antigravity 唤醒

默认 MCP 只提供协作工具。若信任客户端及能访问该 MCP 配置的会话，可在**发送端**选择以下一种格式生成配置。

```sh
agentroom config codex toml --allow-sidecar antigravity --full
agentroom config lead mcp --allow-sidecar antigravity --full
```

第二条中的 lead 代表任一已绑定的发件方。生成的启动参数固定收发双方及绑定版本。换绑之后需要重新生成。将配置安装到目标客户端并检查工具列表。先调 `send_message`，再调 `wake_antigravity`，仅传入自己的讨论请求的 `{"delivery":"DELIVERY_ID"}`。此调用会临时注册上面的 Sidecar。用 `receive` 等待关联回复。发件方不能借该工具发送其他参与者的消息、改写目标或唤醒文件任务。去掉授权参数并重新加载即可撤回工具。勿在不可信的共享配置中启用。

### Cursor Agents Window

#### 初始化一次，连续讨论

在同一项目、同一个原生聊天中使用。先完成第二节的绑定。在可信项目生成以下配置，合并 `hooks` 条目到项目的 `.cursor/hooks.json`，保留其他工具已有的条目。若已有旧版 AgentRoom 钩子，替换对应的条目以避免重复执行。更新包后须确保钩子的 Python 解释器指向更新后的安装。

```sh
agentroom config cursor hook --standby
agentroom standby start cursor review-long --sender codex --ttl 28800 --rounds 20
```

第一行只打印配置，不会自动安装。它包含 beforeSubmitPrompt、afterAgentResponse、stop。stop 的超时和循环上限为长监听预留空间。仅在本机显式启动 standby 后才延长等待。若使用配对短语，请在配对完成后换成上述固定版本的配置。

在目标聊天发一次“仅回复 ready 并结束，不使用工具”。随后使用下面的流程，发送端可使用完整模式 MCP。精简模式直接用 send 提问和 result 查询。默认时限为 8 小时、20 次讨论请求。最长可指定 24 小时、100 次。可用 `--window` 指定每次空闲等待的秒数，默认等到剩余总时限为零。客户端对超时和跟进次数可能另有限制。实际测过的时长和轮数见[实测记录](verification.md)。

| 操作 | CLI | MCP |
| --- | --- | --- |
| 查看状态 | `agentroom standby status codex review-long` | `standby_status({"topic":"review-long"})` |
| 就绪后提问并等待 | `agentroom standby ask codex review-long "检查边界条件" --key q1 --wait 45` | `ask_cursor({"topic":"review-long","body":"检查边界条件","key":"q1","wait":45})` |
| 结束监听 | `agentroom standby stop cursor review-long` | `close_discussion({"topic":"review-long","conclusion":"已完成"})` |

`ask_cursor` 等待 0 到 60 秒。`confirmed=true` 且 `state=replied` 时，`answer` 就是关联回复，已领取。展示后可用 `reply_delivery` 调用 `acknowledge`。也可分开调用 `send_message` 和 `receive` 并自行核对 sender 和 parent，两种收件方式任选一种。下一题等状态恢复 ready 后沿用议题、改用新 key。重试同一题沿用原 key 和参数。监听议题只接受绑定发件人的讨论请求，不派发文件任务。每个 Cursor 绑定一次仅支持一个此类议题。

| 状态 | 含义 |
| --- | --- |
| waiting_for_listener | 未收到监听心跳或已失效。核对项目钩子是否启用，在该聊天正常完成一次回合 |
| waiting_for_idle | 等待当前回合结束并留出 2 秒间隔 |
| ready | 已配对的钩子正在等待，可发一题 |
| queued、signaled、reserved、received | 已入队、已通知、已预留、已接收。此时均需继续等答复 |
| complete、closed、expired、revoked | 已达轮数、已关闭、已到期、绑定失效。继续时应检查旧消息并启动新议题 |

客户端必须保持运行。关闭客户端、重载钩子、手动中止、长时间休眠或进程崩溃可能使监听离线。若只丢失心跳且当前议题仍有效，可在原聊天正常完成一个回合恢复。已有在途编号时先核对实际历史。AgentRoom 不会靠发送空消息来维持会话。

#### 只等待一次

配对时启用 `--follow`，或合并 `agentroom config cursor hook --follow` 的配置。每次正常结束时检查待处理讨论，连续自动跟进最多两条。希望在回合末尾等待稍后才到的消息时，在当前回合结束前执行第一行。

```sh
agentroom arm cursor --seconds 4 --ttl 120
agentroom call codex list_agents
agentroom send codex review-cu cursor "只讨论，复核空输入处理" --key review-cu-1
agentroom wake cursor --delivery DELIVERY_ID --wait 30
```

`stop_armed` 表示已预约下一次正常结束。处于等待期间时 `listener_active` 为真。上例预约在 120 秒后过期，进入钩子后最多额外等待 4 秒。新生成的 stop 配置设置了 40 秒超时。旧配置保留原有超时，需要预留进程启动和回传时间。完全空闲且没有监听时，`arm` 不会创建回合。`wake cursor` 只观察已有投递，超时也不会打开界面。已经不需要的排队请求应及时关闭议题，避免下次活动时被领取。

实验性终端路径可以用 `agentroom config cursor listener` 生成一次性监听命令。必须由已配对的聊天自己启动后台任务，外部运行命令不能注册为该聊天的后台任务。默认 300 秒超时，只输出队列信号，不领取正文。任务结束或超时可能产生一次模型调用。是否自动恢复由宿主决定，本版本没有通过该路径验证完全空闲唤醒。详情见[实测记录](verification.md)。

### 可选的前台操作

协作技能和后台命令都没有前台回退。用户明确要求用界面投递时，另见[独立桌面流程](desktop.md)。

## 5. 共同开发

`agentroom call <name> <tool> '<JSON>'` 可调用与 MCP 相同的工具。Windows 命令行转义困难时，用 `-` 从标准输入读取 UTF-8 JSON。下面的输入示例假定已创建 review-1 议题。每个操作由相应参与者发起。

| 工具 | 参数示例 |
| --- | --- |
| assign_task | `{"topic":"review-1","assignee":"cursor","body":"补测试","scope":["tests/test_mean.py"]}` |
| update_task | `{"task":"TASK_ID","status":"running"}` |
| claim_file | `{"task":"TASK_ID","path":"tests/test_mean.py","ttl":600}` |
| release_file | `{"task":"TASK_ID","path":"tests/test_mean.py"}` |
| update_task | `{"task":"TASK_ID","status":"review","evidence":"python -m unittest 通过"}` |
| reply | `{"delivery":"DELIVERY_ID","body":"变更和结果"}` |
| update_task | `{"task":"TASK_ID","status":"done"}` |
| get_history | `{"topic":"review-1","after":0,"limit":50}` |
| close_discussion | `{"topic":"review-1","conclusion":"已核验，停止派发"}` |

## 6. 恢复与退出

- `reserved` 表示外部投递已预留，不能推断已送达。先查原生历史和 `events`。仅在确定未发送时运行 `agentroom unreserve <目标> <投递编号> --verified-unsent`。
- 收件方已领取但进程中断时，先核对实际差异和测试证据，随后使用 --replay。执行中的任务收到停止要求后，先安全停止再调用 confirm_stopped。
- 要移除接入，请从对应项目的配置中移除 AgentRoom 条目，重载客户端并等待 watch 或 worker 正常退出。数据库默认留在用户主目录的 .agentroom 下。保留或清除历史由本机用户决定。
