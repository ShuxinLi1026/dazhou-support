"""Classify each incoming message and select its workflow branch."""

import json

from app.agents.llm_client import call_llm

ROUTER_SYSTEM_PROMPT = """你是一个电商智能客服的意图分类器。根据用户的消息，判断其属于以下哪一类：

- order_query: 用户查询订单状态、物流、配送时间等
- product_inquiry: 用户询问产品信息、功能介绍、价格等
- complaint: 用户投诉、表达不满、要求售后等
- general: 其他一般性问题（问候、闲聊等）

只返回 JSON 格式：{"intent": "<分类>", "reason": "<简短理由>"}
"""


def router_node(state):
    question = state["user_message"]
    response = call_llm(
        messages=[
            {"role": "system", "content": ROUTER_SYSTEM_PROMPT},
            {"role": "user", "content": question},
        ],
        temperature=0.1,
        response_format={"type": "json_object"},
    )
    classification = json.loads(response["content"])
    intent = classification.get("intent", "general")
    record = {
        "agent": "router",
        "status": "completed",
        "input": question,
        "output": intent,
        "detail": classification.get("reason", ""),
    }
    return {"intent": intent, "thought_chain": [*state.get("thought_chain", []), record]}


def route_decision(state):
    branches = {"order_query": "tool", "complaint": "escalation"}
    return branches.get(state.get("intent"), "knowledge")
