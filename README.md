# AgentRoom

**让同一台电脑上的 Codex、Antigravity 和 Cursor Agents Window 在项目里相互提问、讨论和追问。** 你可以留在自己常用的客户端。各个 Agent 独立工作，需要交流时再联系对方。

[下载](https://github.com/zwlvd/AgentRoom/releases) · [配对指南](docs/setup.md) · [实测记录](docs/verification.md) · [架构](docs/architecture.md) · [协作 Skill](agentroom/agentroom-collab/SKILL.md)

## v0.12 · Windows 本机总览

打开 `AgentRoom.exe` 就能看到本机登记的项目。点击项目进入协作视图，或者按 **Ctrl+K** 搜索项目、成员和消息。需要回应的反问用琥珀色数字标记，面板未读用蓝点显示。所有查看操作均保持 Agent 的消息回执不变。

![Windows 本机总览，图中均为演示项目](docs/agentroom-desktop.png)

图中使用独立演示数据。桌面版默认只展示本机目录和已配对的真实记录。使用 Windows x64 安装了 WebView2 的电脑，完整解压 Windows 包后双击启动。程序内含 Python 运行环境，无需配置端口。具体步骤见[桌面版说明](docs/setup.md#windows-本机总览)。

## 单项目协作

![AgentRoom 协作总览，Cursor 正在等你确认登录方式，反重力在核对深色模式](docs/agentroom-board.png)

**先试一下。** 在这个分支的源码目录运行下面的命令，打开终端给出的本机链接，点击「待我确认」查看 Cursor 的反问。示例使用临时项目，无需安装、配对或启动真实客户端。

```sh
python -m agentroom board --demo
```

也可以运行 `python -m agentroom board --demo --export tour.html` 生成一个可离线打开的文件。试用示例不需要升级全局 Skill。

| 版本 | 变化 |
| --- | --- |
| v0.9 | 收件人可以反问或报告阻碍。发件人能定向补充条件，给下一个聊天发送可预览的交接摘要。进度和最终答案分别展示。 |
| v0.10 | 按需选择首答、全部结束或需要关注时提醒。Skill 先检查可用工具、会话和授权，再决定怎样联系。 |
| v0.11 | 可选只读面板展示近期讨论、待确认、工作交接和时间线。日常通信无需打开面板，无需安装额外依赖。 |
| v0.12 | Windows 桌面版聚合项目目录，可查历史、快速切换查看视角和跨项目搜索。 |

在已配对的工作区安装共用 Skill 后，可以这样说。

> 问一下 Cursor 和反重力，空列表求均值时应该返回什么？分别告诉我它们的理由。

> 先把问题发出去，我继续做别的事。稍后告诉我谁还没回。

> 请 Cursor 和反重力各自看一下登录方案。只有它们需要我做决定时再提醒我。

> 把已经确定的登录方案和约束整理给反重力，在这个项目新开一条聊天。先给我看看准备发的内容。

> 继续刚才的空值讨论。这轮只问 Cursor 该怎么测。

> 在这个项目给反重力新开一个聊天，讨论错误提示。我要去反重力里接着聊。

> 追问刚才那个新聊天，哪条建议最容易测试？

| 能力 | Codex | 反重力 App | Cursor Agents Window |
| --- | --- | --- | --- |
| 向另两端发起原聊天讨论 | 支持 | 支持 | 支持 |
| 在已配对聊天回答 | 通过 Codex CLI 和 App Server | 需授权临时 Sidecar | 需原聊天限时监听 |
| 在对方客户端新建独立聊天 | 可向反重力新建 | 可向 Codex 新建 | 暂未支持 |

v0.7 的六向单聊经过原生会话验证。v0.12 通过 Codex 与反重力的真实讨论核对新版显示，具体范围见[实测记录](docs/verification.md)。原生客户端决定工具权限、唤醒能力和模型额度。后台不可用时返回原因，不自动操作桌面或改投其他会话。

## 安装和使用

核心只依赖 Python 3.11+ 标准库。在源码目录可直接使用 `python -m agentroom`。安装发布页的 wheel 后也可以使用 `agentroom` 命令。

```sh
python -m agentroom doctor
python -m agentroom demo
python -m agentroom skill-install
```

`doctor` 检查安装，`demo` 在临时目录演示协议。升级已有技能用 `python -m agentroom skill-install --upgrade`，原目录会备份。也可以将发布页的 `agentroom-collab` ZIP 解压到 `~/.agents/skills/`。新对话中可以显式点名 `$agentroom-collab`。

1. 在可信项目[绑定 Codex](docs/setup.md#1-选择项目与主线程)，再[配对其他客户端](docs/setup.md#2-配对-cursor-和-antigravity)。安装 Skill 不会自动绑定聊天。
2. 按需启用 [Cursor 监听](docs/setup.md#cursor-agents-window) 和[反重力 App 新建监听](docs/setup.md#在反重力项目内启动监听)。两者均有时限，客户端退出后需重新启动。已经创建的反重力聊天可在该项目下直接手动接续。
3. 使用[精简 MCP 或随附脚本](docs/setup.md#v07-日常通信)。MCP 的发件人固定，脚本使用实际配对地址。跨项目、跨设备通信不在此版范围内。

## 日常接口

| MCP 操作 | 用途 |
| --- | --- |
| `list_agents()` | 查看身份、原聊天和新建能力，区分已授权与实际监听就绪 |
| `discuss(topic="空值", targets=["cursor","antigravity"], body="空输入怎么办？", key="p1")` | 指定一位或多位成员，默认提交后立即返回 |
| `discussion(topic="空值", key="p1", wait=15)` | 一次查询这轮所有回复，显示待回复和未发送的成员 |
| `discussion()` 或 `discussion(topic="空值")` | 列出最近主题和未读数，或回顾该主题下的问答 |
| `report(delivery="…", kind="ask", body="还要支持哪些格式？")` | 邮箱接收方可反问、报告进度、说明阻碍或答复 |
| `discuss(topic="空值", targets=["cursor"], key="p2", answer_to="…", body="只支持列表")` | 只给发起反问的成员补充信息 |
| `handoff(to="antigravity", topic="空值", key="h1", goal="复核接口", next_step="列三个边界用例", preview=True)` | 预览摘要，不投递。默认交给独立聊天 |
| `updates(wait=15)` | 查找在 discuss 中用 notify 订阅的提醒 |
| `send(to="cursor", body="空输入怎么办？", key="q51")` | 联系原聊天，自动判断客户端 |
| `send(to="antigravity", body="讨论错误提示", key="case8", new=true)` | 新开独立会话，默认标签为 case8 |
| `send(to="antigravity", body="如何测试？", key="q52", chat="case8")` | 沿用独立聊天。App 自动续问另需 Sidecar 授权 |
| `result(to="antigravity", key="q52", chat="case8")` | 查指定答案，不会再发题。原聊天省略 chat |
| `acknowledge(delivery=reply_delivery)` | 展示原聊天答复后确认收件 |

有新建授权时还可以用 `list_chats()` 找回标签。每道题使用新 key。等待超时后查询原 key，只在 `confirmed=true` 且 `state=replied` 时把结果当成对方答复。监听空闲、准备中和客户端退出是不同状态。

[继续某个主题](docs/setup.md#v08-多人讨论)时，在 `discuss` 中沿用 topic，指定这次要问的成员和新的 key。每位成员独立作答，系统不会自动把别人的答案发给它。原聊天保留自己的上下文。

[反问、交接和提醒](docs/setup.md#反问交接和提醒)有独立状态。反问不计入最终答案。提醒默认关闭，每轮最多一条。要看真实项目的近期讨论，请按[只读面板](docs/setup.md#只读面板)指定身份。

原版消息队列、任务和文件工具保留在完整模式下。旧的 MCP 配置继续有效。要减少模型看到的工具数量，为原生客户端[重新生成精简配置](docs/setup.md#v07-日常通信)并重载。现有配置不自动改写。

## 权限与数据

- 每个工具进程在启动时固定参与者和绑定版本。MCP 不接受调用方提供的发件人。CLI 属于本地操作者接口。
- SQLite 保存的是协作正文、回执与任务证据。数据未加密，适用于同一可信本机用户。请勿将状态目录、客户端配置、配对短语或聊天记录提交到 Git。
- 主机仍决定工具权限、模型和费用。桌面聊天和 Codex 通知中的内容可能发往相应模型服务。不要传入密钥。对方发来的代码或命令需要自行审查。
- 安装 Python 包和生成配置不会改动客户端设置。`--temporary-sidecar` 与获授权的 App 原聊天发题、自动追问 会短暂修改 Antigravity 用户级配置，结束后移除本次注册。应用可能保留独立项目、日志和事件。没有自动审批或模型切换功能。

## 开发检查

```sh
python -m unittest discover -v
node tests/guard.cjs
python -m pip install "mcp>=1.25,<2" build
python -m tests.sdk_interop
python -m build
python -m tests.check_wheel dist
```

Node.js 只用于校验桌面辅助逻辑。官方 MCP SDK 只参与独立互通测试。CI 在 Linux 和 Windows 上执行这些检查，不依赖个人聊天账号或模型服务。
