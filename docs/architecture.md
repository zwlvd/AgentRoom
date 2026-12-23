# 架构与技术选型

## 设计决定

开发主工具选用 Codex，负责分解需求、协调和最终复核。Cursor 使用 Agents Window，Antigravity 使用独立 App。每个参与者沿用原生工具权限和模型设置。角色只描述当次分工。

Python 3.11 提供 CLI、客户端钩子、可选后台进程和 MCP stdio 服务。SQLite 的短事务负责本机并发协调。Node.js 用于测试 Windows 桌面识别逻辑。模型服务只在显式启动 Ollama worker 时用到。

```mermaid
flowchart LR
    C[Codex 原线程] <-->|MCP / CLI| R[AgentRoom 协作操作]
    R <--> DB[(按工作区隔离的 SQLite)]
    X[Cursor Agents Window] <-->|MCP 或项目钩子| R
    R -->|CLI 或获授权的 MCP 工具| S[一次性 Sidecar]
    R -->|新建与追问| D[单轮后台进程]
    D -->|thread/start 或 thread/resume| T[Codex 新线程]
    D -->|指定项目或会话 ID| G[Antigravity 本机 CLI]
    S -->|agentapi| A[Antigravity App]
    A -->|项目钩子与原聊天回执| R
    W[本地 worker] <--> R
    R --> N[有时限的 watch]
    N -->|codex queue| C
    C -.明确授权的前台投递.-> X
    C -.明确授权的前台投递.-> A
```

首版把协调逻辑放进共享库。各 MCP 进程、钩子和 CLI 直接访问同一用户下的本地数据库，启用 WAL 和外键约束。写操作在 BEGIN IMMEDIATE 内完成。有界等待在事务外休眠。这样不必先安装常驻服务、开放 HTTP 端口或管理服务凭据。跨机器协作、网络文件系统上的并发数据库和多用户权限隔离不在此版本的支持范围内。

## 代码入口

| 文件 | 责任 |
| --- | --- |
| `store.py`、`schema.sql` | 工作区、绑定版本、事务、文件指纹、事件与数据库结构 |
| `room.py` | 议题、独立投递、回执、历史、任务和文件登记 |
| `mcp.py`、`launch.py` | 固定身份的换行 JSON-RPC 服务、工具白名单和参数检查 |
| `native.py`、`pairing.py` | 项目钩子、短语配对、投递预留、原生命令和回调 |
| `background.py`、`listener.py` | 无界面投递状态查询、限时等待与 Cursor 结束钩子 |
| `standby.py` | 绑定原聊天的多轮监听、时限、轮数、心跳与单次通知 |
| `antigravity.py`、`sidecar.py` | App 项目与会话核对、官方 agentapi、临时注册及清理 |
| `codex.py`、`codex_observer.py` | Codex App Server、按投递号限时回收原生回答、Antigravity 明确提问入口 |
| `chats.py`、`chat_worker.py`、`chat_hosts.py` | 新会话标签与请求记录、单次工作进程、两个客户端的创建与恢复 |
| `app_chats.py` | Antigravity App 项目监听、原生顶层聊天、人工接续与编号核对 |
| `workers.py` | 有期限的本地模型参与者和隔离演示 |
| `skill.py`、`agentroom-collab/` | 共用协作技能和打包入口。脚本从已配对项目读取状态，复用 MCP 核心方法 |
| `desktop/guard.js` | 单独的桌面窗口校验函数，独立于协作技能 |
| `cli.py` | 本机操作者命令、配置生成和等待策略 |

### 独立新会话

`--allow-chat` 单独指定 MCP 目标。新建接收标签、请求 key、正文、等待时间和客户端选择。工作目录来自配对项目，接收方不接受外部指定的原生会话 ID。两端的配置各自生效。

首次使用时在工作区数据库内建立 `native_chats` 与 `chat_turns`，便携 Skill 也能直接使用旧房间。前者在发起者与标签下固定双方绑定代次、目标和原生 ID。后者用唯一 key 和轮次避免并发重复提交。两张表和原聊天的消息队列分开。重新配对后旧标签失效。项目路径相同并不意味着新会话能读取原聊天内容。

短事务登记请求，处理进程取得一次执行权后退出事务，再调用客户端。等待上限只限制调用者，后台仍可写回最终结果。Codex 校验线程、目录、回合、完整问题和最终回复。显式选择的反重力 CLI 模式使用 `agy --project`，后续附带 `--conversation`。只有确认上一轮后才能追问。无法确定是否投递时，原 key 只返回状态。

### Antigravity App 的创建与接手

App 内的项目终端可以在原项目中使用 `agentapi new-conversation`。本机实测的 [Sidecar](https://antigravity.google/docs/sidecars/) 会被分配到单独项目，故只用于向已核验的会话续发消息。两个入口使用相同的命令程序，项目来源不同。

1. 项目监听进程继承 App 的终端环境。检查当前目录、配对和原会话，再通过一条无业务内容的 Ready 聊天核对实际创建位置。只接纳顶层、本地单根、项目 ID 与工作目录均一致的会话。
2. `app_listeners` 保存代次、心跳、有效期与剩余次数。`app_chats` 把标签固定到 App，保留标题和启动批次。新请求扣除一次额度，同 key 重试只读已有状态。20 秒没有心跳即拒绝新请求。最多并行处理三个新建请求。
3. 监听进程只用固定命令创建会话，核对新 ID 和工作区，再从该聊天的本地记录匹配编号与最终回答。手动接手产生的后续回合不作为 AgentRoom 回执。新建不写入原聊天收件箱，不复制 App 服务凭据。
4. 自动追问需额外授权。一次性 Sidecar 核对固定目标、会话 ID 和绑定版本，用 `send-message --as-user` 提交，按一次性任务号回收结果。手动输入和查看历史不依赖监听进程。

### 原聊天双向讨论

两端分别持有自己的 MCP 身份。配置显式开放目标后，`ask_codex` 和 `ask_antigravity` 先核对同一工作区内的两端绑定版本。请求通过发件人、绑定代次和 key 去重。一次只领取目标回答对应的 delivery，通过原请求序号关联回复，保留相反方向的问题。不同收件人可同时工作，同一原生聊天仍受宿主回合和已有投递的限制。

对于 Codex 原聊天，`codex queue --thread ... --resume` 是唯一写入问题的步骤。官方 CLI 在恢复失败时也可能成功退出。观察程序使用独立的有限期进程，通过 App Server 的 `thread/read` 核对线程，用 `thread/turns/list` 检查最近六个回合。队列出现警告、没有匹配回合且没有在途回合时才调用 `thread/resume`。恢复操作不提交第二个问题。只采纳包含完整原始请求、投递编号匹配并已完成的最终回答。中间输出、未匹配的文本和其他线程的回答不入库。进程不代批工具调用。

每份投递的回执进程有独立租期。观察窗口结束或宿主退出后可通过同一 key 再检查。原生聊天插入其他回合过多、宿主无法恢复、模型未按编号回复或模型权限受限时，可能需要人工核对。参见 [Codex CLI](https://learn.chatgpt.com/docs/developer-commands?surface=cli#cli-codex-queue) 和 [App Server](https://developers.openai.com/codex/app-server/)。

## 投递语义

1. 发件人、绑定版本与可选 key 标识一次请求。重试参数不一致会报错。每个目标独立记录投递 ID，任一目标未绑定则整次群发回滚。
2. 普通工具直接从 queued 领取。外部唤醒先转为 reserved。原生钩子核验会话 UUID、工作区和编号后转为 received。接收者只能为自己的请求提交一次答复，重复提交相同内容会得到原答复编号。
3. 回复是一条新消息，指向原消息序号。它本身无需回复。receive 占用收件状态，history 不会改变已读位置。只有明确调用 acknowledge 才记录展示时间。崩溃后用 history 核对，未完成的请求可通过 receive --replay 检查。
4. 关闭议题会取消排队工作，将尝试过投递的请求标记为 stopping。执行者在安全点用 confirm_stopped 确认。迟到答案只在历史中显示，不触发新一轮。协调库不能终止其他客户端已开始的工具操作。
5. watch 对每个回复序号预留一次回调。调用失败或超时的实际投递结果可能未知，程序不盲目重发。需要比对原生历史与 events。选择摘要回调时，原始结果在 receive 中仍可核对，应在确认已展示后按编号登记，避免二次展示。应用推送和本地读取消费不能跨客户端形成原子事务。

## 原生后台路径

- Antigravity 启用一次性 Sidecar 后由 App 提供 agentapi 运行环境。先按会话 UUID 查询元数据，匹配项目 UUID、唯一的工作区和顶层会话，再预留编号并用 `send-message --as-user` 发送讨论。Windows 使用默认安装目录的原生程序和 pythonw，避免经命令解释器拼接正文。空闲测试中，App 将请求记录为普通聊天输入。返回 recipientId 只能证明接口接受了调用。收到对应的原会话回答后才标为 replied。
- 各工作区共用同一状态目录时，文件锁串行保护注册阶段。更新前比对原配置字节，用同目录临时文件替换。清理时只移除本次注册，尽量保留其他改动。应用不持有 AgentRoom 文件锁，仍应避免并行手动写入。临时清单带到期时间，启动过期的清单不会投递。
- Cursor 依赖原会话主动调用 MCP 或触发钩子。已配置 `--follow` 的正常 stop 可以消费一次性 arm 预约，短暂等待消息。监听不占用写事务，开始和结束均写入事件。只有匹配工作区、会话和版本的钩子才可返回 followup_message。监听进程存在、会话启动、收到回答分别核验。
- MCP 的 `wake_antigravity` 默认不提供。显式授权固定一个收件方，工具输入只有 delivery。它验证消息归属、双方版本和讨论类型。任务、其他目标和代发请求会被拒绝。客户端要用 receive 等待实际回答。

## Cursor 的回合间监听

`standby start` 在单个工作区创建专用议题，固定发送者、Cursor 绑定和双方版本。每次原聊天停止生成后，宿主调用 stop。项目钩子核验路径、聊天 UUID、绑定版本与完成状态。接下来仅保留本机钩子进程等待 SQLite 消息。在实测客户端中，此时原生聊天记录已经有成功的 turn_ended，下一条回答仍通过同一个原生聊天生成。

```mermaid
sequenceDiagram
    participant C as Codex
    participant R as AgentRoom
    participant H as Cursor stop 钩子
    participant X as 原聊天
    X->>H: 正常回合结束
    H->>R: 登记监听和心跳
    loop 到达上限或关闭议题为止
        C->>R: standby_status 返回 ready 后发送
        H->>R: 按议题确认唯一投递
        H->>X: followup_message
        X->>R: beforeSubmitPrompt 和 afterAgentResponse
        R->>C: receive 返回对应编号的回答
        X->>H: 新回合结束
        H->>R: 重新监听
    end
```

每次 stop 都是一次独立的有时限调用。没有额外的常驻网络服务。心跳间隔约 2 秒，超过 8 秒未更新的监听者不计为在线。等待时短暂读取本机 SQLite，在事务外休眠。每份投递仅有一条 cursor_signals 记录，普通收件、桌面预留和其他议题的 stop 不能抢走它。通知与原生回复分别核查。发件方可复用幂等 key 查询同一题。

停止生成、结束监听和退出客户端是三种不同状态。客户端关闭或钩子超时后，外部 CLI 无法独立重建原会话的回调。只有再次完成一次原生回合，才会产生新的 stop 机会。不得将空闲时保留着钩子的测试描述为进程全部退出后的冷启动。

## 任务与编辑

议题拥有者可分配任务，给出相对文件路径列表、前置任务和可选 Unix 截止时间。执行者进入 running 前要检查前置任务。claim_file 登记精确路径、持有人、租期和 SHA-256 基线，首次创建的文件用 missing。修改前传 expected 再检查。路径越界和不在范围内的修改登记会失败。租期到期后要重新核对实际文件。

修改完成后释放登记，附测试证据进入 review，议题拥有者核验后标为 done。调用 reply 传消息不会改变任务完成状态。软锁只提示遵循协议的客户端，不阻止外部编辑。开发前仍应检查 Git 分支、未提交内容与本次实际差异。

## 信任边界

绑定版本用于阻止旧适配器继续领取任务。工作区共享的 MCP 配置无法单独证明是哪个原生聊天发起了工具调用。需要强核对原生会话时应依赖项目钩子和原生 ID。CLI、能读取本地数据库的进程和同一用户下可执行代码的其他客户端均属于本机信任范围。不要在不受信任的项目中加载钩子或启动来自该项目的程序。

工具不会执行消息正文。原生桥使用固定命令和独立参数。事件表限最近 2000 条，只记录通道、操作名、结果和时间。正文保存在本机协作时间线。Antigravity 回收只处理已配对会话的约定 transcript 路径中最后一条带匹配编号的公开模型输出。
