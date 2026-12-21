# 仅在用户明确要求的桌面协作中

需要已解锁的 Windows 桌面和宿主提供的 Computer Use 工具。说明哪些步骤会切换焦点。遵守宿主的操作与审批限制，默认选择 Cursor Agents Window。没有获准时保留排队状态。

- 只对明确授权的目标运行 `dispatch <target> --via desktop --delivery <id>`，取得 job。这个命令只预留投递。读取[guard.js](../agentroom/desktop/guard.js)，使用其中的纯函数 verifyAgentRoomTarget。输入为 job 和 Computer Use 的最新窗口观察，含 window、accessibility.tree 和 focused_element。不得将 job.prompt 拼入可执行代码。
- 根据宿主提供的真实窗口列表唯一定位目标，核对应用路径、原生会话与项目。Cursor Agents Window 以 tabpanel 的 UUID 为准。Antigravity 使用文档链接中的会话和项目 UUID。若另一个会话正在显示，仅在用户允许切换的情况下选择已绑定条目，再核对完整 ID。只在本机已验证的界面运行。
- 先调用 verifyAgentRoomTarget(job, observation, false)，检查未发送草稿、附件、忙碌状态、审批提示与用户操作。函数只辅助检查，仍需按界面实际情况判断。确认空白后聚焦它返回的 input。刷新并确认焦点，再写入 job.prompt。重取观察并调用 verifyAgentRoomTarget(job, observation, true)，用 `check <target> <id>` 复查投递，再确认当前页面和待发文字，选择唯一的发送控件。
- 发生切换、用户输入、状态不明或任何校验失败时暂停。不要猜坐标或重发。必要时从历史核实。只有确认没有发送时才用 `unreserve <target> <id> --verified-unsent`。返回结果从 receive 或 history 查询。
- 报告每一端实际用了 MCP、结束钩子、原生 CLI 还是桌面操作。用 events 查证，区分模拟、真实模型和原生窗口的测试。
