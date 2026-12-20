# 验证记录

Windows 实测日期为 2026-12-21。只使用独立测试目录和编号聊天。为保护本机隐私，本页不提供本机配置、真实 UUID、完整日志或桌面截图。

## v0.2.0 的原会话后台测试

本组使用同一批已配对的原生聊天。AR41 预先在两端分别留下测试短词，后续题目不包含对应短词。成功条件包括同一原生聊天、匹配的投递编号、新回复和正确上下文。宿主进程保持运行。

| 测试 | 路径 | 实际结果 |
| --- | --- | --- |
| AR81 | Antigravity App 2.40.0，官方 Sidecar 的默认 send-message | 空闲原聊天回答 `AR81 Maple 66`。默认输入被记为系统消息，最初漏收，核对相邻消息及编号后回收。发布功能只使用 --as-user |
| AR82 | CLI → 临时 Sidecar → 原聊天 → Codex 队列 | 原生记录新增普通输入和 `AR82 Maple 69`。原 Codex 测试线程完成了对应汇总。再次查询同一投递仍只有一次发送 |
| AR83 | Cursor 3.27.14 Agents Window，完全空闲、无监听 | 等待 16 秒仍为 queued，发送次数 0。原聊天无新增，随后关闭该测试议题。**没有实现此状态下的自动唤醒** |
| AR85 | 官方 MCP Python SDK 收发，CLI 调用 Sidecar | 原 Antigravity 聊天回复 `AR85 Maple 83`，MCP 领取、确认并关闭议题 |
| AR86 | 官方 MCP Python SDK → wake_antigravity → 官方 Sidecar | 返回 `AR86 Maple 83`。再次调用同一编号，发送次数仍为 1。已核对 MCP、原生接口、钩子和回收事件 |
| AR84 | 已开始的 Cursor 回合 → stop 等待 → CLI 入队 → followup_message | 经授权在 Agents Window 前台发了一次不含题目、不调用工具的 ready 启动句。结束钩子开始等待 1.01 秒后，后台将 AR86 的 83 交给 Cursor 加 8。原聊天回答首行是 `AR84 Cedar 91`。后台回传到原 Codex 线程，发送次数 1 |
| AR87 | MCP → 空闲 Antigravity 原聊天 | 取 Cursor 回传的 91 作为输入，加 9 得到 `AR87 Maple 100`。同一编号重复请求仍仅发送一次 |

AR84 的模型另加了一段说明，指出它无法独立核对另一条聊天。严格的整段文本相等检查失败。随后按原生记录、首行、编号和发送次数单独复核通过，未重发。题目由协调端转交，两个原生聊天各自保留自己的历史。**Cursor 这次测试覆盖了回合结束时的自动续聊，包含一次前台启动。** 没有把测得的续聊能力计为空闲唤醒。

AR86 和 AR87 的发送端是独立的 SDK 测试程序，使用与 Codex 测试绑定相同的 MCP 配置。没有据此认定任一桌面聊天已经加载 MCP 插件。Antigravity 通过 App 自己启动的 Sidecar 收到原生消息。临时注册与清单已核对清除，应用自身的运行日志仍保留。

### 复现

先按[配对说明](setup.md)建立只含合成内容的测试聊天，启动 App。在原聊天里提前发送一条带编号及测试短词的记忆请求。装好 MCP v1 Python SDK 后，在源码根目录运行以下命令，替换项目路径、发件人、接收方、原编号和短词。每次使用新议题。

```sh
python -m tests.native_roundtrip --workspace PROJECT_DIR --sender codex --target antigravity --topic probe1 --seed SEED_LABEL --expect TEST_WORD --temporary-sidecar --mcp-wake
```

可另传 `--home STATE_DIR`。去掉 `--mcp-wake` 可测试 MCP 收发加 CLI 唤醒。该程序会在指定的聊天发出一次真实请求，可能产生费用。失败后先核对 events、历史和在途编号。Cursor 可用 `arm` 复现 AR84，在目标 stop 钩子已开始等待时再发送请求。实验性 `listen` 的信号退出已通过本地进程逻辑测试，尚未核实该客户端收到后台终端完成通知后是否会自动恢复。

## v0.1.0 的三条原生会话

| 客户端 | 观察到的行为 | 证据与边界 |
| --- | --- | --- |
| Cursor 3.27.14，VS Code 基线 1.128.0 | Agents Window 和编辑器能看到同一测试聊天。Agents Window 的活动标签面板带有与项目钩子一致的会话 UUID | AR60 从前台启动。该回合报告没有 AgentRoom MCP 工具。AR61 由命令行入队，stop 钩子自动跟进，afterAgentResponse 回传 Cedar。此次没有 MCP 收件事件 |
| Antigravity App 2.40.0 | PreInvocation 上报项目和会话。Stop 实验自动续了一轮。原生聊天保留 Maple | 普通命令行运行 agentapi 的无效测试 ID 元数据查询，报告缺少 Sidecar 运行环境。AR71 由已配对会话的 transcript 最后一条公开结果回收 |
| Codex 桌面端和 CLI 0.178.0-alpha.5 | 专用线程结束上一回合后通过 queue 收到新回合，保留 Aspen | 首次带 --resume 出现守护进程警告，但桌面端原线程实际生成了回答。后续使用已加载线程，核实新回合和可见回答 |

### 两次群发

1. AR51 在 Cursor 编辑器和 Antigravity 测试聊天中分别通过前台提交。消息不包含短词。两端分别返回 Cedar 和 Maple。两次执行通知只排入一条 Codex 汇总。
2. AR71 在 **Cursor Agents Window** 与 Antigravity 完全空闲后进行。CLI 创建请求和两份独立的投递，Codex 的 Computer Use 读取项目和会话 ID、确认空白草稿并分别发送。Antigravity 一度显示另一条会话，校验失败后停止输入，回到测试会话并再次校验才投递。
3. Cursor 回传 `AR71 Cedar 42`，Antigravity 回传 `AR71 Maple 42`。后台 watch 等到两份回复后用 codex queue 排入一条汇总。再次读取原测试线程，确认已完成，包含两项结果。没有手动复制回答。

这证明了宿主辅助前台投递、自动回收和延迟通知的组合。**未证明两款客户端完全空闲后可以仅靠 MCP 在后台启动旧聊天。** 原线程证据来自三条专用测试聊天，未向正式项目聊天发送测试内容。

## 独立后台检查

| 验证 | 方法与结果 |
| --- | --- |
| 协议 | 官方 MCP Python SDK 1.30.0 建立三个独立 stdio 连接。群发、并发回复、直接追问、回执、历史和拒绝冒名发送均通过，产生 5 条消息 |
| 真实本地推理 | 两个进程分开维护上下文，调用同一 Ollama qwen3.5:9b。第一轮给出补丁及测试，第二轮交叉复核，7 条消息，均识别空列表应产生 ValueError |
| 工作区 | 三个受控参与者并发登记与写入三个文件，再运行实际测试。另测重叠登记与基线变化。真实桌面三端共同开发仍待验收 |
| 故障 | 回归测试涵盖并发领取、重启恢复、重复请求、错误会话、停止、迟到回答、失效绑定、超时及回调去重 |
| 界面 | Node.js 用构造的观察数据测试会话标识、草稿、审批弹窗和发送内容变化。与上面的真实前台实测分开统计 |

## 继续验证的方向

- 按每个客户端的正常审批流程确认项目 MCP 是否加载，核对 initialize、tools/list、receive 和 reply 的独立记录。
- 继续核对 Cursor 是否提供面向空闲 Agents Window 原生聊天的本地定向入口。避免把 CLI 的独立会话当成相同聊天。
- 分别验证客户端重启、锁屏、不同语言界面、未发送附件和多人共同编辑。当前遇到不可确认的状态应暂停，不应静默切到另一个聊天。

## 参考

- [Codex 开发者命令](https://learn.chatgpt.com/docs/developer-commands?surface=cli#cli-codex-queue) 与 [Codex MCP](https://learn.chatgpt.com/docs/extend/mcp?surface=cli) 用于核对原生队列和工具配置。
- [Antigravity Hooks](https://antigravity.google/docs/hooks/)、[Sidecars](https://antigravity.google/docs/sidecars/) 与 [MCP](https://antigravity.google/docs/mcp/) 分别说明钩子、宿主环境和接入方式。
- [MCP stdio](https://modelcontextprotocol.io/specification/2025-06-18/basic/transports) 和 [Ollama Chat](https://docs.ollama.com/api/chat) 用于核对传输格式。
- [Cursor 旧客户端和 CLI 会话存储讨论](https://forum.cursor.com/t/local-ide-agent-chats-and-the-agent-cli-still-use-separate-session-stores/165486) 仅供定位差异。Cursor 的实测结论基于本机版本和特定界面。
- [Agents Window 钩子](https://docs.grok.com/build/agents-window/hooks) 与[后台终端结束通知的讨论](https://forum.cursor.com/t/foreground-shell-commands-trigger-an-automatic-extra-agent-request-after-the-main-turn-finishes/172103) 分别说明自动跟进和另一条待测路径。
