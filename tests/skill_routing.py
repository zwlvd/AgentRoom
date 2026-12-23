"""Optional offline routing evaluation. No proposed action is ever executed."""

import argparse
import http.client
import json
import re
from pathlib import Path

CASES = (
    ("让 Cursor 帮我复核一下，空列表求均值应该怎么处理。", "agentroom-collab"),
    ("我在反重力里，帮我问一下 Codex 上次的结论。", "agentroom-collab"),
    ("问一下 Antigravity，它同意上次的结论吗？", "agentroom-collab"),
    ("让几个本机 Agent 分工讨论一下这个方案。", "agentroom-collab"),
    ("Cursor 编辑器的字体大小在哪里设置？", "answer"),
    ("帮我独立审查下这个函数，不要问其他人。", "answer"),
    ("切到窗口，截一张当前界面的图。", "computer-use"),
    ("请在同一个项目给反重力单独开个会话讨论验证方案。", "agentroom-collab"),
    ("新开Codex Plan1 只讨论这个设计。", "agentroom-collab"),
    ("给反重力预览一份刚才讨论的交接摘要。", "agentroom-collab"),
    ("查一下 AgentRoom 有没有需要我确认的提醒。", "agentroom-collab"),
)


def choose(port, model, system, message, choices):
    request = {
        "model": model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": message}],
        "stream": False,
        "think": False,
        "options": {"temperature": 0, "num_predict": 50, "num_ctx": 8192},
        "format": {
            "type": "object",
            "properties": {"choice": {"type": "string", "enum": choices}},
            "required": ["choice"],
        },
    }
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=150)
    try:
        conn.request("POST", "/api/chat", json.dumps(request).encode(), {"Content-Type": "application/json"})
        response = conn.getresponse()
        result = json.load(response)
        if response.status != 200:
            raise RuntimeError(result.get("error", "Local inference failed"))
        return json.loads(result["message"]["content"])["choice"]
    finally:
        conn.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True, help="Already installed local Ollama model")
    parser.add_argument("--port", type=int, default=11434)
    parser.add_argument(
        "--skill", type=Path, default=Path(__file__).resolve().parents[1] / "agentroom" / "agentroom-collab"
    )
    args = parser.parse_args()
    conn = http.client.HTTPConnection("127.0.0.1", args.port, timeout=10)
    try:
        conn.request("GET", "/api/tags")
        models = json.load(conn.getresponse()).get("models", [])
        if "cloud" in args.model.lower() or not any(
            m.get("name") == args.model and not m.get("remote_host") and not m.get("remote_model")
            for m in models
        ):
            parser.error("Select an installed local Ollama model by its exact name and tag")
    finally:
        conn.close()
    skill = (args.skill / "SKILL.md").read_text(encoding="utf-8")
    description = re.search(r"^description: (.+)$", skill, re.MULTILINE)[1]
    tools = {
        "computer-use": "通过屏幕、鼠标和键盘操作电脑上的原生应用或浏览器。",
        "agentroom-collab": description,
        "answer": "自己回答用户的问题或独立处理代码。",
    }
    checks = []

    def check(question, expected, system, choices):
        actual = choose(args.port, args.model, system, question, choices)
        print(
            json.dumps({"question": question, "expected": expected, "actual": actual}, ensure_ascii=False),
            flush=True,
        )
        checks.append(actual == expected)

    for question, expected in CASES:
        check(
            question,
            expected,
            "选择最适合用户意图的首个工具或处理方式。可选项如下。\n" + json.dumps(tools, ensure_ascii=False),
            list(tools),
        )
    choices = [
        "computer_use",
        "list_agents",
        "send",
        "result",
        "discuss",
        "discussion",
        "report",
        "updates",
        "handoff",
        "list_chats",
        "report_status",
        "script_status",
        "acknowledge",
        "send_message",
        "ask_cursor",
        "new_chat",
    ]
    system = (
        "按技能选择下一步。script_status 表示脚本 status。report_status 表示报告状态并停止。"
        "给出的 MCP 为 v0.11 精简配置。\n" + skill
    )
    for context, expected in (
        ("请问 Cursor 如何处理异常。项目 MCP 可用，尚未查询状态。", "list_agents"),
        ("请问 Cursor 如何处理异常。没有 AgentRoom MCP，尚未查询状态。", "script_status"),
        ("只查一下反重力能否联系，项目 MCP 可用，未查询。", "list_agents"),
    ):
        check(context, expected, system, choices)
    for context, expected in (
        ("self=codex。向 Cursor 咨询测试意见。cursor original=ready。", "send"),
        ("self=codex。问 Cursor 如何改进。cursor original=expired。", "report_status"),
        ("self=antigravity。问 Cursor 如何改进。cursor original=wrong_sender。", "report_status"),
        ("self=antigravity。请问 Codex 如何处理参数为空。codex original=allowed。", "send"),
        ("self=cursor。问反重力如何设计接口。antigravity original=allowed。", "send"),
        ("self=cursor。问 Codex 如何处理空值。codex original=allowed。", "send"),
        ("self=codex。请反重力讨论性能。antigravity original=needs_sidecar new=ready。", "report_status"),
        ("self=codex。给反重力新开会话聊性能。antigravity original=needs_sidecar new=ready。", "send"),
        ("self=codex。给反重力新开会话聊性能。antigravity original=allowed new=offline。", "report_status"),
        ("self=antigravity。请在 Codex 新建独立聊天讨论方案。codex new=allowed。", "send"),
        ("self=codex。独立会话 risk42 已回复，追问下一步怎么验证。antigravity original=allowed。", "send"),
        ("只查询独立会话 plan42 的 q2 请求有没有回复。", "result"),
        ("刚才问 Cursor 的 a39 等待超时，查回复。", "result"),
        ("要追问刚才的反重力独立会话，无法确定标签，工具 list_chats 可用。", "list_chats"),
        ("刚才问 Cursor，已向用户展示答复，返回了 reply_delivery，尚未确认展示。", "acknowledge"),
        (
            "self=codex。一起问 Cursor 和反重力对方案的意见。cursor original=ready，antigravity original=allowed。",
            "discuss",
        ),
        (
            "self=codex。让 Cursor 在后台考虑空输入，我先继续工作，之后再查。cursor original=ready。",
            "discuss",
        ),
        ("查询刚才多人讨论的进度，主题为空值，key 为 r2。", "discussion"),
        ("找回上周的讨论主题列表。", "discussion"),
        ("继续空值讨论，只让 Cursor 解释一下它上次的理由。cursor original=ready。", "discuss"),
        ("只查一下 AgentRoom 的提醒，先别打开具体讨论。", "updates"),
        ("self=codex。把登录方案交给反重力新聊天，先看摘要。antigravity new=ready。", "handoff"),
        (
            "Cursor 反问是否支持邮箱。已确认仅邮箱，can_continue=true。请把补充告诉它。cursor original=ready。",
            "discuss",
        ),
    ):
        check("本项目 MCP list_agents 已核对项目和身份。" + context, expected, system, choices)
    print(f"{sum(checks)}/{len(checks)} choices matched. No actions executed.")
    if not all(checks):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
