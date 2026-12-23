# 讨论、通知与交接

按当前 MCP 的工具和 list_agents 返回能力执行。若缺少某项功能，说明所需版本，保留已有会话。

## 问题与进度

- 每轮指定成员。对收到的邮箱问题先 receive。已领取的讨论可用 `report(delivery,kind,body)`，普通进度 progress 只记录，答复 reply、反问 ask 或受阻 blocked 结束本轮。原生编号题只在聊天中按编号回答。
- 收到 needs_input 按原问题的 delivery 续问，回复的 reply_delivery 仅用于展示回执。例 `discuss(topic="登录",targets=["cursor"],key="p2",body="只支持邮箱登录",answer_to="原投递号")`。同主题、原收件人、新 key。只在 can_continue 且已有明确答案时补充。每条链最多补充 3 次，仍无结论就报告。blocked 未发送不能用 answer_to。
- 新收件人不会自动收到前面成员的答复。交叉复核时只传用户授权的必要摘要。

## 提醒

用户需要时在 discuss 指定 notify。first 为首个有效答复，all 为全部路径结束，attention 为遇到反问、阻碍或未发出。默认 off。每轮最多一条。只在用户明确希望回到本 Codex 线程并且 native_wake 可用时添加 wake=true。

收到提醒后 `updates()` 找回 topic 和 key，再查 `discussion(topic,key)`。摘要读完用 `updates(ack="通知token")` 清除提醒。展示答复后另用 acknowledge。MCP 日志提示不能保证唤醒模型。其他宿主可用一次有界的脚本等待，宿主需要支持后台任务完成提示。不要无限轮询或在结果不明时重发。

## 有限上下文交接

用户明确要求交接时，确定接手者、目标、已有结论、约束和下一步。默认在 Codex 和反重力间开新聊天，只有明确交给原聊天时用 new=false。Cursor 仅支持原聊天。工作交接只传资料，接收者自行核实操作权限。

```python
handoff(
    to="antigravity",
    topic="登录",
    key="login3",
    goal="验证登录边界",
    summary="已确定只支持邮箱",
    constraints="保持旧接口",
    next_step="列三个测试",
    preview=True,
)
```

先核对预览，只在用户要求引用已完成问答时加 source="该轮key"。确认范围后用同样参数去掉 preview。新聊天用 result(to,key,chat=key)，原聊天交接用 discussion(topic,key)。不自动重发。

## 便携脚本

以下使用替换后的实际地址。在脚本里仅已允许的反重力原聊天发送才加 --temporary-sidecar。

```sh
python -I "SKILL_DIR/scripts/room.py" -w "PROJECT" --as codex:1 discuss 登录 p1 "分析输入校验" --to cursor:1 --notify attention
python -I "SKILL_DIR/scripts/room.py" -w "PROJECT" --as codex:1 updates --wait 120
python -I "SKILL_DIR/scripts/room.py" -w "PROJECT" --as codex:1 discuss 登录 p2 "仅邮箱" --to cursor:1 --answer-to DELIVERY
python -I "SKILL_DIR/scripts/room.py" -w "PROJECT" --as codex:1 handoff antigravity:1 登录 login3 "验证登录" "列出测试" --preview
```
