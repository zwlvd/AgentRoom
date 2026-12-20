# 配对与使用

## 1. 选择项目与主线程

在可信项目根目录操作。以下示例假定已安装 wheel，三个程序在同一台电脑上以同一用户运行。先在没有敏感内容的独立目录、三条专用聊天中验证。不要把机器路径、原生会话 UUID 或生成的配置写入公开仓库。

```sh
agentroom doctor
agentroom bind codex --client codex --session CODEX_THREAD_UUID
agentroom config codex toml
```

将 CODEX_THREAD_UUID 换成目标原生线程的 UUID。在对应 Codex 回合的环境提供 CODEX_THREAD_ID 时，可以核对该值。仅在需要 MCP 时，将生成的 TOML 段合并到该项目的 Codex 配置。不要覆盖已有配置。核对新加载的工具来自自己的安装目录。命令帮助可通过 `agentroom --help` 查询。

## 2. 配对 Cursor 和 Antigravity

常用方式是生成临时配对短语和项目钩子。每端执行一次。桌面辅助模式的 Cursor 实例为实际运行的 Cursor.exe 完整路径，Antigravity 实例为目标项目 UUID。如不使用桌面辅助，省略 --instance 即可。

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

```sh
agentroom config cursor mcp
agentroom config antigravity mcp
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

- Cursor Agents Window 的结束钩子最多连续跟进两条讨论。没有活跃回合时不会触发。已配对的另一条同名聊天不能替代目标 UUID。
- Antigravity 的 --follow 仅在完全空闲的正常结束事件中继续一次。原生 Sidecar 可在其运行环境执行 `agentroom dispatch antigravity --via native --delivery DELIVERY_ID`。普通命令行缺少宿主环境时会拒绝。未验证 Sidecar 能访问所有普通项目会话。
- 需要使用前台的场景，可以从 `agentroom skill-path` 返回的目录加载 Codex 技能。也可以把整个 agentroom-collab 目录复制到自己的 Codex skills 目录后重新加载。在有 Computer Use 能力的宿主明确说明是否允许切换窗口。原生路径优先，未授权不动桌面。技能代码采用 Windows 中文系统及英文客户端界面的可访问性字段。字段发生变化时应暂停并重新核对。

例如可以在 Codex 中提出以下要求。

> 使用 $agentroom-collab 让已配对的 Cursor Agents Window 和 Antigravity 各自评审输入校验，再互相复核。只讨论，不改文件。只用后台通道。缺席时告诉我卡在哪一步。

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
