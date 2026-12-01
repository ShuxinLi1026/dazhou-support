from app.agents.graph import run_turn
from app.config import APP_NAME


BANNER = f"{APP_NAME}  v1.0\nLangGraph 多 Agent 智能客服\n输入 /help 查看命令，输入 /quit 退出"
HELP = """  ── 可用命令 ──
  /quit         退出程序
  /help         显示帮助
  ── 使用提示 ──
  直接输入问题即可开始对话
  示例: "查询订单 ORD-001"
  示例: "你们有什么产品？"
  示例: "我要投诉"
"""


def main() -> None:
    print(f"\n{BANNER}\n")
    while True:
        try:
            message = input("  You: ").strip()
        except (EOFError, KeyboardInterrupt):
            break

        if not message:
            continue
        if message == "/quit":
            break
        if message == "/help":
            print(HELP)
            continue

        result = run_turn(message)
        print(f"\n  Agent: {result.get('final_response', '')}\n")

        if ticket := result.get("escalation_ticket"):
            print("  ┌─ 工单已生成 ─────────────────────")
            print(f"  │ 编号: {ticket['ticket_id']}")
            print(f"  │ 类别: {ticket.get('issue_category', '')}")
            print(f"  │ 摘要: {ticket.get('ticket_summary', '')}")
            print("  └──────────────────────────────────\n")

        if thoughts := result.get("thought_chain"):
            path = " → ".join(thought["agent"] for thought in thoughts)
            print(f"  [处理过程] {path}")
            for thought in thoughts:
                output = thought.get("output", "")
                if output and len(str(output)) > 5:
                    print(f"    ▸ {thought['agent']}: {output[:100]}")
            print()

    print("\n  再见！")


if __name__ == "__main__":
    main()
