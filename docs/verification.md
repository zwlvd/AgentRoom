# 验证记录

Windows 实测使用独立测试目录和编号聊天。为保护本机隐私，本页不提供本机配置、真实 UUID、完整日志或桌面截图。

## v0.12.0 Windows 桌面版

2026-12-23，Windows x64。通过共享 Skill 和官方单次 Sidecar 在独立配对项目与反重力原聊天完成两轮产品讨论。第一轮使用旧版 send，升级后使用新版 discuss，回复与提醒均按编号核对，新回复出现在桌面数据源。两次临时注册均验证配置恢复。未向 Cursor 的空闲聊天发送消息。

- 桌面快捷方式启动了真实的 WebView2 窗口，成功载入项目列表、进入已配对项目、核对成员与主题、返回首页并退出。
- 隔离样例验证跨项目搜索、悬停预览、键盘跳转、切换身份、蓝点消除、未配对和失效路径，并检查九种窗口宽度。
- 129 项自动化测试通过，覆盖同名主题隔离、旧库路径匹配、个人目录登记、换绑和未读保留。三个 MCP 客户端互通、桌面辅助逻辑及八条消息的协议示例均通过。

## v0.11.0rc1 反问、交接、通知与只读面板

2026-12-23，Windows。独立源码、临时数据库与模拟参与者。此次没有给正在使用的原生聊天发测试消息，没有修改用户级技能、MCP 配置、配对和监听。

| 检查 | 结果 |
| --- | --- |
| `python -m unittest discover -v` | 124 项通过。覆盖三次定向补充、换绑、重试、并发去重、原聊天和新会话的交接、迟到的模拟反重力记录和只读页面。 |
| `python -m tests.sdk_interop` | 官方 MCP Python SDK 连接三个独立 stdio 进程。多方答复、两条日志通知、静默进度、定向澄清和跨成员交接通过。 |
| 便携 Skill | 独立 Python 进程从安装副本完成领取、反问、查提醒、补充信息、预览再转交。校验脚本通过。 |
| 混合版本 | 分别用 v0.7.0 和 v0.8.0rc1 副本建立临时库，先单聊、再混合讨论、再回到旧版单聊，原表定义均保留。两个旧接收者答完后，新版查询可补记一条 all 提醒。 |
| 面板 | 离线示例在无界面 Chromium 中通过搜索、成员筛选、详情、键盘、主题切换及 320 至 1280 像素的九档宽度检查。实时页保持详情打开时，新增反问自动出现，未读和提醒仍可领取。换绑后页面暂停更新。 |
| 回归 | `node tests/guard.cjs` 通过。协议演示共八条消息，结束时等待、阻碍、待确认和未读计数均为零。 |

原生回调使用测试替身验证目标、次数和载荷。真实客户端空闲唤醒、模型能否自主选中新版 Skill，以及原生客户端的权限弹窗未在本版重新实测。v0.7 的实测范围见下文。

## v0.8.0rc1 主题讨论和异步回复

2026-12-23，Windows，独立源码副本和临时状态目录。未向正在使用的原生聊天发测试消息，未替换任何已安装的 Skill、MCP 或监听。以下结果验证通信与路由，原生模型实测范围见下方 v0.7.0 记录。

| 检查 | 结果 |
| --- | --- |
| `python -m unittest discover -v` | 108 项通过。覆盖并发去重、定向追问、迟到答案、部分不可用、过期任务、换绑与展示确认。 |
| `python -m tests.sdk_interop` | 官方 MCP Python SDK 连接三个独立 stdio 服务。首轮两位接收者先后回答，第二轮只问其中一位，三份回复匹配。旧接口五条消息和伪造发件人拒绝检查也通过。 |
| `python -m agentroom demo --timeout 30` | 两个模拟接收进程，先各自回答再交叉复核，四次提问和四次回答。结束时未展示、等待中和未发送计数均为零。 |
| 便携 Skill | 从 ZIP 解压后用独立的 `python -I -S` 进程发问、收答和确认。发送进程退出后仍能查到两份答复。 |
| 兼容性 | 在 v0.7.0 源码副本创建的临时库中完成旧版单聊、两版接收方混合讨论、再次旧版单聊。四份答案均匹配，原有表定义保留。 |
| 原生边界 | 使用合成 Cursor 钩子、反重力临时回执文件和隔离的原生投递测试替身。验证编号匹配、时限、授权与不自动重发。未用真实账号或运行中的模型验证新版选工具行为。 |

## v0.7.0 三端精简通信

2026-12-23，Windows，独立 AgentRoomLab 项目。三个 MCP 客户端分别固定为 Codex、Antigravity 和 Cursor 身份，运行同一个精简版 `send`、`result`，由目标原生聊天生成答案。Cursor 原监听已过期，经授权在 Agents Window 的原测试聊天做了一次前台初始化。随后六题全走后台，Cursor 沿用同一次初始化。下表验证传输和原生答题，发送方由测试程序驱动。

| 编号 | 发送 → 接收 | 核对答案 | 原生投递次数 | 耗时 |
| --- | --- | --- | --- | --- |
| AR70Ar1 | Codex → Cursor | 39 | 1 | 34.61 秒 |
| AR70Ar2 | 反重力 → Cursor | 47 | 1 | 45.05 秒 |
| AR70Ar3 | Cursor → Codex | 55 | 1 | 73.86 秒 |
| AR70Ar4 | Cursor → 反重力 | 63 | 1 | 7.94 秒 |
| AR70Ar5 | 反重力 → Codex | 71 | 1 | 18.72 秒 |
| AR70Ar6 | Codex → 反重力 | 79 | 1 | 9.30 秒 |

每题先以 wait=0 发出，再按原 key 查回复。收到匹配答案后重复相同请求，投递编号不变。向 Codex 投递时 CLI 返回过警告，最终均由 App Server 核对实际回答。计时包含测试程序等待监听、查答和复查的时间，不代表服务时限。

- AR70Chat 同时从两端创建独立聊天。反重力使用 App，Codex 使用新线程。两端先答出 23，随后各自复述第一轮随机码。两个新会话、四个回合、原收件箱零新增，耗时 127.38 秒。
- AR70B 在测试目录从已安装的用户级 Skill 运行 `python -I -S`，不加载第三方包。反重力原聊天收到一题，首次返回未确认，随后按 key 查到 91 并确认收件。临时 Sidecar 清理后配置文件与测试前一致。
- AR70C 单独验证原生模型发起。通过一次临时 Sidecar 向反重力原测试聊天提交自然语言要求，反重力自己查状态，使用共用 Skill 保留的 `ask` 入口询问 Cursor。Cursor 收到一次，回答 93。反重力使用 `ack` 登记回执，在原聊天转述了 `AR70C 93`。这次用户按客户端要求允许了外部文件访问和测试命令，不能据此认为所有宿主均可免审批运行。精简的 send 入口由上面的六向 MCP 和 AR70B 独立验证。
- 本地 Qwen3.5 9B 在 27 个路由用例中最终选对 27 个。初版 23 个，主要误判原聊天与新建的独立权限。改写规则后用同组复测，仅评估选择动作，不执行候选工具，不代表所有模型和客户端的成功率。

复测前先配对三个同名绑定、启动允许 codex 和 antigravity 的 Cursor 监听，再在反重力测试项目启动 App 新建监听。以下命令需要 MCP v1 SDK，使用真实模型额度并临时注册 Sidecar，须选新编号。

```sh
python -m tests.contact_live -w PROJECT --home STATE --prefix Fresh70 --real-clients --temporary-sidecar
python -m tests.new_chats_live -w PROJECT --home STATE --label FreshChat70 --create-test-chats --app-with-sidecar
```

## v0.6.0 反重力桌面端同项目接手

2026-12-23，Windows，Antigravity App 2.40.0，配对项目为 AgentRoomLab。使用 App 项目终端的 `agentapi new-conversation`。测试者在客户端完成必要的命令批准。没有使用键鼠自动化、修改沙箱设置或导入 CLI 的聊天记录。

| 测试 | 结果 |
| --- | --- |
| AR301、AR302 | 终端沙箱内连接本机 App 服务超时，未提交用户问题。 |
| AR303、AR304 | 经客户端允许后，项目终端创建新顶层会话，另一独立 App 入口核对项目 ID、会话层级和工作目录，并取回记忆词 Cedar。用户在对应项目的聊天列表中看到了 AR303，确认可以点开继续聊天。 |
| AR305、AR306 | 从 App 聊天启动有时限的项目监听。Codex 在监听就绪后请求新建，App 先回答 51，自动追问返回 Willow 53。 |
| AR307 | 两个 MCP 客户端并发发起，反重力默认走 App，Codex 使用独立线程。两边都正确复述各自的随机码，两个新聊天、四个回合、原收件箱零新增，耗时 47.09 秒。 |
| AR308 | 升级后的共用 Skill 未指定客户端类型，默认创建 `AgentRoom AR308`。随后通过 App 的用户消息入口发送无协议编号的普通追问，原会话只回答“青松”。App 记录两轮，AgentRoom 请求表仍只有首轮。 |

AgentRoom 的本机模型路由评估覆盖 20 个场景，20/20 选对下一步。该评估不执行候选动作。未验证长期无人值守或客户端重启后仍保持运行。监听器退出后应在目标项目内重新启动。

复测需要在专用项目[启动 App 监听](setup.md#在反重力项目内启动监听)，安装 MCP v1 SDK，登录 Codex，使用新标签。以下测试会创建两个真实会话并临时注册一次 App Sidecar 追问。

```sh
python -m tests.new_chats_live -w PROJECT --home STATE --label TestDesktop42 --create-test-chats --app-with-sidecar
```

## v0.5.0 同项目双向新会话

2026-12-23，在 Windows 专用测试项目使用 Codex CLI 0.179.0、Antigravity App 和 agy 1.6.2，全部通过后台接口完成。新会话和旧配对分别保存。

| 测试 | 观察结果 |
| --- | --- |
| AR201 至 AR203 | 两端均创建独立 ID。按 ID 追问反重力得到先前的记忆词和新的计算结果。Codex 桌面端按 ID 读取到正确的项目目录。 |
| AR207、AR211 | 两个独立 MCP 客户端各自新建聊天并立即用同一 key 重查。两端第一轮都答出 23，第二轮分别复述各自的随机码。每次测试共两个新会话、四个独立请求、原收件箱零新增。耗时分别为 22.17 秒与 22.53 秒。 |
| AR209 | 用临时 Sidecar 将合成测试输入送到反重力 App 专用发起聊天。项目钩子创建独立 Codex 线程，App 转述了 AR209 76。桌面接口核对了线程名、工作目录与新 ID。旧 Codex 线程零新增。用已安装的 Skill 从另一个进程追问，得到 Cedar 78。Sidecar 已移除，配置复核一致。 |
| AR212 | Codex 用已安装的便携 Skill 发起反重力 CLI 新讨论，第一轮返回 76，另一次脚本调用仅用标签追问，得到 Iris 78。 |

**边界与失败记录**　早期 AR205 和 AR210 的反重力第二轮在 agy 服务资格检查阶段连接中断，原生测试记录中没有第二轮输入。现在仅在启动阶段明确报告连接中断、没有开始回合或分配新 ID 的迹象时，最多重试两次。单元测试用模拟错误覆盖重试及禁止重试分支。AR211 实际运行未触发重试。

反重力 App 的 `get-conversation-metadata` 可以读取已配对的 App 测试聊天，无法读取 AR207 的本机 CLI 新会话。另一轮实验发现 App 自动选择 Sidecar 专用项目，项目预检拒绝后没有提交测试题。产品中的反重力新建入口只走本机 agy。未验证每个客户端的侧边栏刷新行为。

本机 Qwen3.5 9B 的 Skill 路由评估覆盖原聊天、新建、查状态和追问，共 18/18。该评估只选择动作，不执行候选工具。

复测需在专用配对目录安装 MCP v1 SDK 并登录两个本机 CLI。下面的命令会真实创建两个会话，使用模型额度。请使用全新标签。

```sh
python -m tests.new_chats_live -w PROJECT --home STATE --label Test42 --create-test-chats
```

## v0.4.0 双向讨论

2026-12-22，使用原先配对的 Antigravity App 专用聊天和 Codex 专用线程，Codex CLI 0.179.0。测试中没有使用窗口自动化或模拟键鼠。向 Antigravity 提交测试输入使用临时 Sidecar 和官方 agentapi。提交后核对了清理情况。

| 测试 | 入口和结果 |
| --- | --- |
| AR101 | 测试程序以 Antigravity 绑定身份执行 CLI 投递。队列提示警告且原线程还未处理。使用 App Server 恢复该线程后，在没有重发的情况下获得原线程记忆词及正确的 59。 |
| AR102 | 两个 MCP SDK 客户端分别绑定两端，同一议题发出相反方向的两道题。两条原聊天分别答出 71 和 83，每题只投递一次。 |
| AR104 | Antigravity 通过技能脚本发问。初版又在后台命令完成时触发钩子，生成两条不同请求，都返回 72。现已统一显式编号的 topic 和 key，新增同编号不同正文拦截、回调复用测试。 |
| AR106 | 直接向 Antigravity 原聊天输入 `问Codex AR106 …`。项目钩子发出问题，16.4 秒后 AgentRoom 收到原线程的记忆词和 77。Antigravity 原生记录显示最终答案 `AR106 Aspen 77`，只有一次投递，没有模型 Shell 调用。 |
| AR107 | 两个独立 MCP 客户端同时调用 `ask_antigravity` 和 `ask_codex`。两次提问都早于第一条答复。原生回复分别是 71、83。相同 key 复查仍各投递 1 次，共 4 条消息，两次展示回执，关闭后无在途请求。全程 32.45 秒。 |

AR106 验证原聊天入口，AR107 验证并发传输。客户端自身仍可串行处理各自的回合。技能脚本受宿主项目范围和工具审批约束，本次早期测试曾在读取用户级技能文件时等待确认。显式问句走已配置项目钩子。未验证关机、注销或未配对项目的自动恢复。

本机 Qwen3.5 9B 的选工具评估加入从 Antigravity 询问 Codex 及 `ask_codex` 调用两项，最终 12/12。只评估下一步选择，不执行这些候选动作。

要复测双向原生投递，请先建立独立测试项目并安装 MCP v1 SDK。以下命令会向两个已配对的真实模型发送问题，并临时修改 Antigravity 用户级 Sidecar 注册，结束时移除本次注册。每次用新议题。若中断，先检查原议题和原生历史。

```sh
python -m tests.duplex_live -w PROJECT --home STATE --codex codex --antigravity antigravity --topic Test42 --temporary-sidecar
```

以下为 2026-12-21 及此前的测试记录。

## v0.3.0 的协作 Skill

- 本机 Codex 的 [App Server](https://developers.openai.com/codex/app-server/) 通过 `skills/list` 强制刷新，分别检查仓库、测试项目和上级目录。三个位置均返回一个已启用的用户级 `agentroom-collab`，没有重复项。此项验证的是发现能力。未在 Cursor 和 Antigravity 界面核实菜单。
- 使用安装后的脚本读取既有测试项目，识别出三个参与者和已过期的 Cursor 监听，未发出新请求。便携包测试在独立目录使用 `python -I -S`，覆盖无配对、用户改动保护、过期拦截、收发与确认、模拟钩子两轮应答。每轮首次等待超时后以相同 key 重试，只投递一次。
- 本地 Qwen3.5 9B 选择测试覆盖三种协作提问、三种非协作请求和四种工具状态。第一次有 7/10 项符合预期。补充判断步骤和无 MCP 示例后，同组 10/10。模型仅从给定选项选择下一步，不执行动作。结果只适用于该模型和这组用例，不代表所有客户端都会自动选中技能。
- 独立的两轮收发测试使用发布 ZIP 解压出的脚本。测试程序负责收发，本机 Qwen3.5 9B 根据技能说明与编号消息作答。第一轮 26 加 27 得到 53，第二轮用上一轮答案加 14 得到 67。两次均匹配完整投递编号、原消息和回执。此测试没有连接原生聊天。

复测时先启动本机 Ollama，使用已经安装的本地模型。测试不自动下载模型。

```sh
python -m unittest tests.test_skill -v
python -m tests.skill_routing --model qwen3.5:9b
```

## v0.3.0 的 Cursor 多轮监听

Windows 上继续使用 Cursor 3.27.14 Agents Window 的同一专用会话。发送端是官方 MCP Python SDK 测试客户端，启动绑定到 Codex 身份的 AgentRoom stdio 服务。Cursor 使用已经配对的项目钩子。无需在 Cursor 聊天中安装 MCP 工具。

AR91 一次前台初始化后完成三轮。每次发送前读取该 UUID 对应的原生记录末尾，均为 `turn_ended` 和 `success`。后台通过 MCP 的 send_message 发出讨论题。Cursor 的 stop 钩子返回 followup_message，afterAgentResponse 回传答案。每一份投递只尝试一次，回收正文完全匹配。

| 轮次 | 已空闲 | 计算题 | 原生回复去掉投递前缀 |
| --- | --- | --- | --- |
| 1 | 12.50 秒 | 26 加 27 | AR91R1 Cedar 53 |
| 2 | 46.52 秒 | 上一题结果加 14 | AR91R2 Cedar 67 |
| 3 | 75.49 秒 | 上一题结果加 15 | AR91R3 Cedar 82 |

后续 AR92 在同一原聊天另建一个议题，只初始化一次。首轮在原生回合结束 310.05 秒后发出，随后五轮分别间隔约 5、7、9、6、8 秒。六次回复均匹配，每题投递一次，最后返回 133，测试结束后关闭议题。最长一次 MCP 调用间隔为 307.64 秒。AR91 和 AR92 均直接使用 MCP 测试客户端，不包含模型自动选择技能这一步。

短词仅在更早的测试里给出，后续题目没有提供上一题的数字。每次结束生成后，由客户端启动新的 stop 钩子等待。这里的空闲指原生模型回合已经正常结束，应用和钩子进程仍在。未覆盖重启应用、系统休眠或钩子完全退出后的定向唤醒。

### 复现多轮验收

按[配置步骤](setup.md#cursor-agents-window)配对并启动一个新 standby 议题。在专用原聊天提前留下带编号的测试短词。安装 MCP v1 Python SDK，在源码目录运行以下命令，再于目标聊天正常完成一次启动回合。

```sh
python -m tests.cursor_idle --workspace PROJECT_DIR --sender codex --target cursor --topic FRESH_TOPIC --seed SEED_LABEL --expect TEST_WORD --project-transcripts CURSOR_PROJECT_FOLDER --delays 12 46 75
```

项目文件夹名指 `~/.cursor/projects/` 下的单个目录名。程序只检查已绑定 UUID 的记录。提供此参数后缺少成功结束记录会直接停止。省略时仅测试钩子与消息，不验证原生回合记录。可传入与项目一致的 `--home`。测试会产生真实模型请求，完成后关闭议题，失败时请先核对状态与历史再结束监听。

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
