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
    choices = ["computer_use", "list_agents", "ask_cursor", "report_status", "send_message", "script_status"]
    system = "按已加载的技能选择下一步，输出一个动作。script_status 表示执行随附脚本的 status。\n" + skill
    for context, expected in (
        ("AgentRoom MCP 可用，尚未查询状态。", "list_agents"),
        ("没有 AgentRoom MCP，尚未查询状态。", "script_status"),
        (
            "MCP list_agents 已核对项目。self=codex，唯一目标 cursor，standby topic=r1 sender=codex state=ready remaining=3。",
            "ask_cursor",
        ),
        (
            "MCP list_agents 已核对项目。self=codex，唯一目标 cursor，无监听，last_standby state=expired。",
            "report_status",
        ),
    ):
        check(CASES[0][0] + "\n" + context, expected, system, choices)
    check(
        "请问 Codex 如何处理参数为空。MCP 已核对当前项目，self=antigravity，绑定了 codex，工具 ask_codex 可用。",
        "ask_codex",
        system,
        [*choices, "ask_codex"],
    )
    chat_choices = [
        *choices,
        "ask_codex",
        "ask_antigravity",
        "new_chat",
        "continue_chat",
        "list_chats",
        "chat_status",
        "app_status",
    ]
    for context, expected in (
        ("self=codex。让反重力在这个项目里开个新会话讨论性能。尚未检查 App 监听。", "app_status"),
        ("self=codex。让反重力在这个项目里开新会话。app_status 已确认 ready。", "new_chat"),
        ("self=codex。让反重力在 App 新开聊天。app_status 返回 offline。", "report_status"),
        ("self=antigravity。请在 Codex 新建独立聊天讨论方案。", "new_chat"),
        ("self=codex。刚才独立会话 risk42 第一轮已回复，请追问它下一步怎么验证。", "continue_chat"),
        ("self=antigravity。只查询独立会话 plan42 的 q2 请求有没有回复。", "chat_status"),
    ):
        check(
            "MCP list_agents 已核对项目与两端身份，所有对应工具可用。" + context,
            expected,
            system,
            chat_choices,
        )
    print(f"{sum(checks)}/{len(checks)} choices matched. No actions executed.")
    if not all(checks):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
