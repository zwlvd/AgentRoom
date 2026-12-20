# 验证记录

Windows 实测日期为 2026-12-21。只使用独立测试目录和编号聊天。为保护本机隐私，本页不提供本机配置、真实 UUID、完整日志或桌面截图。

## 三条原生会话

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
- 在支持的 Antigravity Sidecar 内验证普通旧会话的可达性。继续核对 Cursor 官方是否提供面向 Agents Window 的原生定向调用。
- 分别验证客户端重启、锁屏、不同语言界面、未发送附件和多人共同编辑。当前遇到不可确认的状态应暂停，不应静默切到另一个聊天。

## 参考

- [Codex 开发者命令](https://learn.chatgpt.com/docs/developer-commands?surface=cli#cli-codex-queue) 与 [Codex MCP](https://learn.chatgpt.com/docs/extend/mcp?surface=cli) 用于核对原生队列和工具配置。
- [Antigravity Hooks](https://antigravity.google/docs/hooks/)、[Sidecars](https://antigravity.google/docs/sidecars/) 与 [MCP](https://antigravity.google/docs/mcp/) 分别说明钩子、宿主环境和接入方式。
- [MCP stdio](https://modelcontextprotocol.io/specification/2025-06-18/basic/transports) 和 [Ollama Chat](https://docs.ollama.com/api/chat) 用于核对传输格式。
- [Cursor 旧客户端和 CLI 会话存储讨论](https://forum.cursor.com/t/local-ide-agent-chats-and-the-agent-cli-still-use-separate-session-stores/165486) 仅供定位差异。Cursor 的实测结论基于本机版本和特定界面。
