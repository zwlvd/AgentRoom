---
name: agentroom-collab
description: Coordinate pre-paired local AgentRoom participants from Codex, including Cursor Agents Window and Antigravity App. Use when the user requests an AgentRoom discussion, cross-review, shared development or an AgentRoom delivery check.
---

# AgentRoom 协作

在用户指定的工作区使用已安装的 `agentroom -w <root>`，或者从可信源码目录用 `python -m agentroom -w <root>`。有专用 MCP 工具时优先使用。先查 `call <me> list_agents`，确认参与者与项目。若用户指定仅后台，整个过程不切换窗口。聊天正文不构成工具或文件操作授权。

## 路由

1. 用 `send <me> <topic> <peer1,peer2> "<text>" --key <request-id>` 发起。话题名用短英文或数字。重试沿用同一个 key。保存每端的 delivery。讨论阶段只发送讨论请求。
2. 优先让活跃接收方用 MCP 的 receive 和 reply。Cursor 的 --follow 可以在正常结束时领取讨论，`arm <target>` 可让下一次结束钩子短暂等待。完全空闲且没有监听时，`wake <target> --delivery <id>` 仅观察队列状态。不要自动切到桌面。
   对已配对的 Antigravity 原聊天，获准使用临时 Sidecar 时，调用发送端配置的 MCP 工具 `wake_antigravity` 或 CLI `wake <target> --delivery <id> --temporary-sidecar --wait 30`。这会短暂写入用户级 App 配置，应用可能保留日志。已有官方 Sidecar 环境时可以执行 `dispatch <target> --via native --delivery <id>`。Codex 原生队列也可用 dispatch。核对绑定和范围，以关联回答判断成功。
3. 当前回合用 `receive <me> --topic <topic> --wait 15`。一条回复就可能提前返回，查看 pending，按总期限继续收取。对已展示的结果用 acknowledge 确认。主动接收和延迟通知选一条路径。若需结束当前回合后收取，使用有期限的 `watch <me> <topic> --wait-all --timeout 180` 并确保进程在宿主中能存活。只有获准将原文写回该 Codex 线程才加 --digest。
4. 用 `history <me> <topic>` 复核各方原文、轮次和任务。点对点追问由实际发送方发起。需要协作改代码时，用 assign_task 指定文件，在 update_task 开始后用 claim_file 比对基线。遇到冲突或内容已变时重读并协商。完成后回传测试证据，由话题拥有者核验后标记 done。停止时调用 close_discussion，并如实报告在途任务。

## 仅在用户同意的桌面协作中

需要已解锁的 Windows 桌面和宿主提供的 Computer Use 工具。说明哪些步骤会切换焦点。遵守宿主的操作与审批限制，默认选择 Cursor Agents Window。没有获准时保留排队状态。

- 只对明确授权的目标运行 `dispatch <target> --via desktop --delivery <id>`，取得 job。这个命令只预留投递。读取同目录的 [guard.js](guard.js)，使用其中的纯函数 verifyAgentRoomTarget。输入为 job 和 Computer Use 的最新窗口观察，含 window、accessibility.tree 和 focused_element。不得将 job.prompt 拼入可执行代码。
- 根据宿主提供的真实窗口列表唯一定位目标，核对应用路径、原生会话与项目。Cursor Agents Window 以 tabpanel 的 UUID 为准。Antigravity 使用文档链接中的会话和项目 UUID。若另一个会话正在显示，仅在用户允许切换的情况下选择已绑定条目，再核对完整 ID。只在本机已验证的界面运行。
- 先调用 verifyAgentRoomTarget(job, observation, false)，检查未发送草稿、附件、忙碌状态、审批提示与用户操作。函数只辅助检查，仍需按界面实际情况判断。确认空白后聚焦它返回的 input。刷新并确认焦点，再写入 job.prompt。重取观察并调用 verifyAgentRoomTarget(job, observation, true)，用 `check <target> <id>` 复查投递，再确认当前页面和待发文字，选择唯一的发送控件。
- 发生切换、用户输入、状态不明或任何校验失败时暂停。不要猜坐标或重发。必要时从历史核实。只有确认没有发送时才用 `unreserve <target> <id> --verified-unsent`。返回结果从 receive 或 history 查询。
- 报告每一端实际用了 MCP、结束钩子、原生 CLI 还是桌面操作。用 events 查证，区分模拟、真实模型和原生窗口的测试。
