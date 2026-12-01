"""Compose the final answer from the current turn's evidence."""

from app.agents.llm_client import call_llm

SUMMARY_SYSTEM_PROMPT = """你是一个电商智能客服的回复汇总助手。根据用户的问题和所有 Agent 的处理结果，生成最终回复。

规则：
1. 回复要友好、专业，带称呼
2. 如果问题已解决，给出清晰的答案
3. 如果生成了工单，告知用户已转接人工客服，并给出工单编号
4. 回复末尾询问是否还有其他问题
5. 控制在 200 字以内"""


def summary_node(state):
    documents = state.get("retrieved_docs", [])
    results = state.get("tool_results", [])
    ticket = state.get("escalation_ticket")
    context = [f"用户问题: {state['user_message']}", f"意图分类: {state.get('intent', 'general')}"]
    if documents:
        context.append("\n知识库检索结果:")
        context.extend(f"- {document[:100]}..." for document in documents)
    if results:
        context.append("\n工具调用结果:")
        context.extend(f"- 调用 {result['name']}: {result['result'][:200]}" for result in results)
    if ticket:
        context.append(f"\n升级工单已生成: {ticket.get('ticket_summary', '')}")
    user_prompt = "请根据以下上下文生成回复：\n\n" + "\n".join(context)
    response = call_llm(
        messages=[
            {"role": "system", "content": SUMMARY_SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0.3,
    )

    answer = response["content"]
    sources = f"整合 {len(documents)} 条知识库文档 + {len(results)} 个工具结果"
    if ticket:
        sources += " + 1 个工单"
    record = {
        "agent": "summary",
        "status": "completed",
        "input": sources,
        "output": answer,
        "detail": "已整合所有 Agent 输出生成最终回复",
    }
    return {
        "final_response": answer,
        "thought_chain": [*state.get("thought_chain", []), record],
    }
