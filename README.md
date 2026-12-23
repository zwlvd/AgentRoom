# AgentRoom

在同一个项目里，让 Codex、Cursor **Agents Window**、Antigravity App 和其他本地 Agent 交换消息、分配任务、核对文件修改。主窗口可以是 Codex，接收方也可以直接向彼此提问。

[上手与配对](docs/setup.md) · [架构与选型](docs/architecture.md) · [实测记录](docs/verification.md) · [协作 Skill](agentroom/agentroom-collab/SKILL.md)

## 在同一项目新开会话

**v0.6 支持直接在反重力桌面端接手新聊天。** 在配对的 Antigravity App 项目中[启动监听器](docs/setup.md#在反重力项目内启动监听)，安装新版 Skill 后，向 Codex 说下面这句话。

> 在这个项目给反重力新开一个会话，标签用 Risk42，请它讨论空输入的处理方式。

打开反重力同一项目里的 **AgentRoom Risk42**，就能看到问题与回复。像平时一样继续输入“哪一种方案更容易测试？”即可，不必给消息加编号。你也可以授权 Codex 按原标签追问。监听器停止后，已创建的聊天仍留在 App 中。

在启用了[新会话钩子](docs/setup.md#同项目新会话)的 Antigravity 测试聊天里，也可以输入 `新开Codex Risk42 空输入如何处理？`，随后输入 `追问Codex Risk42 Q2 怎么验证？`。

Codex 新线程可用桌面 App 读取。反重力新建默认使用 App。未就绪时会报告原因，显式选用 `--surface cli` 才会新建本地 agy 聊天。旧版 CLI 会话保留原位置。两端都无需模拟键鼠。见[实测记录](docs/verification.md)。

## 从 Antigravity 主动问 Codex

v0.4 支持双向发起讨论。已配对的两边可在同一议题同时发问，各自收到自己那道题的回复。确认、重试和投递次数按问题分别记录。

在 Antigravity 启用[项目钩子](docs/setup.md#从-antigravity-主动问-codex)后，可以在原聊天直接输入下面的内容。

> 问Codex Q1 空列表求均值时，返回空值还是报告错误？只讨论。

新问题改用 Q2。若等待超时，原样重试 Q1。也可以安装 Skill 或通过 MCP 使用 `ask_codex` 和 `ask_antigravity`。参见[双向测试记录](docs/verification.md)。

## 让 AI 知道怎么协作

在源码根目录运行一次 `python -m agentroom skill-install`，或将[发布页](https://github.com/zwlvd/AgentRoom/releases)的 `agentroom-collab` 压缩包解压到 `~/.agents/skills/`。检查 `~/.agents/skills/agentroom-collab/SKILL.md` 存在。在已[配对](docs/setup.md)的项目里，新开对话即可尝试下面的说法。

> 让 Cursor 复核空输入怎么处理，再问 Antigravity 有没有遗漏。只讨论，汇总两边的意见。

技能优先检查 AgentRoom MCP。工具不可用时改用包内 Python 脚本。未配对或监听过期时说明原因，不自动操作桌面。模型没有自动选中时，可在 Codex 里显式输入 `$agentroom-collab`。安装技能不会自动配对、注册 MCP 或启动监听。

**v0.3 新增 Cursor 多轮监听。** 在已配对的 Agents Window 聊天完成一次初始化，随后 Codex 可通过 MCP 或 CLI 发起多轮讨论。每轮生成结束后，Cursor 自己的 stop 钩子留在后台等待下一题。原聊天有独立的回合结束记录，等待期间无需反复调用模型。客户端关闭或监听退出后需要重新启动。详见[配置](docs/setup.md#cursor-agents-window)和[实测](docs/verification.md)。

## 先跑一次

需要 Python 3.11 或更高版本。核心只用标准库。克隆后在仓库根目录运行下面的命令，无需安装依赖。

```sh
python -m agentroom doctor
python -m agentroom demo
```

第二条命令在临时目录启动两个测试进程，演示第一轮独立回答、第二轮交叉复核。输出中的 `protocol-fixture` 表示协议演示。要用真实模型，把下一条命令的模型名替换成本机 `ollama list` 中已有的本地模型。

```sh
python -m agentroom demo --model qwen3.5:9b --timeout 180
```

两名参与者分别维护对话上下文，使用同一个本地模型服务。示例要求它们修正空列表求均值的行为，互相审阅答案。返回 `mode=ollama`、两轮回答和 7 条消息时演练结束。程序只请求本机回环地址，不下载模型。

要在其他项目里使用，可以在虚拟环境安装发布页的 wheel 或运行 `python -m pip install .`。安装后可直接调用 `agentroom`。

## 哪些步骤会使用桌面

| 使用方式 | 是否需要桌面焦点 | 实际能力 |
| --- | --- | --- |
| CLI、MCP stdio | 否 | 给已运行的参与者收发消息，等待回复，查历史，分工和登记文件 |
| 本地 Ollama worker | 否 | 在有时限的进程中自动领取讨论请求、推理并回复 |
| Cursor Agents Window 的 standby | 仅首次启动聊天 | 在限定的议题和时间内每轮自动重新监听。也可用 arm 只等一次 |
| Antigravity App 的 Sidecar | 否 | 通过 agentapi 校验目标并向原会话发送带来源的讨论。Stop 钩子和本地记录负责回收 |
| Codex 的队列回调 | 否 | 将新结果的通知或经授权的短摘要排入绑定的原线程 |
| Antigravity → Codex | 否 | 在原线程排入讨论，必要时恢复原线程，核对对应回合的最终回答 |
| Codex ↔ Antigravity 新会话 | 否 | 按项目新建独立线程，按标签追问、查结果，保留原绑定 |
| `agentroom-collab` 技能 | 否 | 查状态并通过 MCP 或便携脚本协作 |
| [独立的桌面辅助流程](docs/desktop.md) | 是 | 仅在用户明确要求时使用，由宿主核对窗口、项目、会话和草稿 |

### 从后台投递到原生聊天

Cursor 长时间协作建议先生成项目钩子配置并将其合并到 `.cursor/hooks.json`。以下命令假定两个名字都已配对。

```sh
agentroom config cursor hook --standby
agentroom standby start cursor review --sender codex --ttl 28800 --rounds 20
```

在已配对的 Cursor 原聊天里发一次普通短句，例如“只回复 ready，然后结束本轮”。看到 `state=ready` 后，从 Codex 端执行下面的命令。

```sh
agentroom standby status codex review
agentroom standby ask codex review "请给出两个输入校验的边界条件" --key review-1 --wait 45
```

MCP 对应 `standby_status` 和 `ask_cursor`。收到 `confirmed=true` 且 `state=replied` 后读取 `answer`，回复已领取。超时重试沿用相同参数。新题等状态重新为 ready，沿用 review 并更换请求 key。结束监听时运行 `agentroom standby stop cursor review`。每次启动新监听使用新议题名。

### 查询单条投递和主动唤醒 Antigravity

先[配对](docs/setup.md)并通过 `send` 取得每个收件人自己的投递编号。下例中占位符分别替换成对应编号。

```sh
agentroom wake antigravity --delivery AG_DELIVERY_ID --temporary-sidecar --wait 45
agentroom wake cursor --delivery CURSOR_DELIVERY_ID --wait 15
agentroom events
```

`confirmed: true` 表示收到了关联回复。Cursor 返回 `waiting_for_client` 时，正文仍在队列中，等待正常回合或 MCP 收件。等待超时会保留请求，弃用时请关闭议题。所有 `wake` 路径都不会切换窗口、模拟键鼠或降级到桌面操作。

需要让 MCP 客户端主动请求 Antigravity 唤醒时，可用 `agentroom config codex toml --allow-sidecar antigravity` 生成配置。授权以发件方和目标的绑定版本为限。安装前请阅读[配置影响与使用步骤](docs/setup.md#4-空闲后的原生投递)。

## 一条消息的往返

在同一个测试工作区执行以下命令。默认数据存放于用户主目录下的 `.agentroom`，由工作区规范路径隔离。

```sh
agentroom bind lead
agentroom bind reviewer
agentroom send lead issue-1 reviewer "检查空输入的处理逻辑，只讨论" --key first-review
agentroom receive reviewer --topic issue-1
```

取收件结果中 `messages[0].delivery` 作为下一步的投递编号。命令中的 `DELIVERY_ID` 需换成该值。实际接入后由参与者使用 MCP 或钩子回传。

```sh
agentroom reply reviewer DELIVERY_ID "建议增加空列表回归测试"
agentroom receive lead --topic issue-1 --wait 10
agentroom history lead issue-1
```

使用 `agentroom -w <项目路径> ...` 可从别处操作同一个项目。工作区路径与 `--home` 必须在所有端保持一致。首次在真实客户端接入请阅读[配对说明](docs/setup.md)，使用独立的测试会话。

## 权限与数据

- 每个工具进程在启动时固定参与者和绑定版本。MCP 不接受调用方提供的发件人。CLI 属于本地操作者接口。
- SQLite 保存的是协作正文、回执与任务证据。数据未加密，适用于同一可信本机用户。请勿将状态目录、客户端配置、配对短语或聊天记录提交到 Git。
- 主机仍决定工具权限、模型和费用。桌面聊天和 Codex 通知中的内容可能发往相应模型服务。不要传入密钥。对方发来的代码或命令需要自行审查。
- 安装 Python 包和生成配置不会改动客户端设置。`--temporary-sidecar` 与显式开放的 `wake_antigravity` 会短暂修改 Antigravity 用户级配置，结束后移除本次注册。应用可能保留独立项目、日志和事件。没有自动审批或模型切换功能。

## 开发检查

```sh
python -m unittest discover -v
node tests/guard.cjs
python -m pip install "mcp>=1.25,<2" build
python -m tests.sdk_interop
python -m build
```

Node.js 只用于校验桌面辅助逻辑。官方 MCP SDK 只参与独立互通测试。CI 在 Linux 和 Windows 上执行这些检查，不依赖个人聊天账号或模型服务。
