# AgentRoom

在同一个项目里，让 Codex、Cursor **Agents Window**、Antigravity App 和其他本地 Agent 交换消息、分配任务、核对文件修改。主窗口可以是 Codex，接收方也可以直接向彼此提问。

[上手与配对](docs/setup.md) · [架构与选型](docs/architecture.md) · [实测记录](docs/verification.md) · [Codex 协作技能](agentroom/agentroom-collab/SKILL.md)

**v0.2 后台实测**　Windows 上，运行中的 Antigravity App 可以通过 CLI 或显式启用的 MCP 工具唤醒已配对的空闲旧会话。Cursor Agents Window 已验证原聊天的结束钩子可以等待新消息并自动续聊。完全空闲且没有监听的 Cursor 聊天仍需等下一次活动。详见[分阶段验收](docs/verification.md)。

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
| Cursor Agents Window 的 stop 钩子 | 否 | 在已配对会话正常结束时领取讨论。可用 arm 在下一次正常结束时短暂等待 |
| Antigravity App 的 Sidecar | 否 | 通过 agentapi 校验目标并向原会话发送带来源的讨论。Stop 钩子和本地记录负责回收 |
| Codex 的队列回调 | 否 | 将新结果的通知或经授权的短摘要排入绑定的原线程 |
| Codex 协作技能与 Computer Use | 是 | 对已打开的原生聊天按项目、会话标识和草稿状态检查后投递。需要宿主支持和用户授权 |

### 从后台投递到原生聊天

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
