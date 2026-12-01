"""Expose the supported read-only store lookups to the model."""

import json
from dataclasses import asdict

from app.agents.llm_client import call_llm
from app.data.config import get_data_provider

TOOL_SYSTEM_PROMPT = "你是电商客服系统的工具调用助手。根据用户的问题，选择合适的工具来获取信息。"


def _define_tool(name, description, parameter, parameter_description):
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": {
                    parameter: {"type": "string", "description": parameter_description},
                },
                "required": [parameter],
            },
        },
    }


TOOLS = [
    _define_tool("query_order", "查询订单状态", "order_id", "订单编号"),
    _define_tool("track_shipment", "查询物流信息", "order_id", "订单编号"),
    _define_tool(
        "check_return_policy",
        "查询退换货政策",
        "category",
        "商品类别（electronics/clothing/books）",
    ),
    _define_tool("get_product_info", "获取产品详细信息", "product_id", "产品编号"),
]


def _lookup_result(key, item, missing_message):
    if item:
        return json.dumps({"found": True, key: asdict(item)}, ensure_ascii=False)
    return json.dumps({"found": False, "message": missing_message})


def _execute_tool(name: str, args: dict) -> str:
    provider = get_data_provider()
    if name == "query_order":
        order_id = args.get("order_id", "")
        return _lookup_result("order", provider.get_order(order_id), f"未找到订单 {order_id}")
    if name == "track_shipment":
        order_id = args.get("order_id", "")
        return _lookup_result(
            "shipment",
            provider.get_shipment(order_id),
            f"未找到订单 {order_id} 的物流信息",
        )
    if name == "check_return_policy":
        category = args.get("category", "electronics")
        policy = provider.get_return_policy(category)
        return json.dumps(
            {"category": category, "policy": policy.policy if policy else "暂未找到该类别的退换货政策"},
            ensure_ascii=not policy,
        )
    if name == "get_product_info":
        product_id = args.get("product_id", "")
        return _lookup_result(
            "product", provider.get_product(product_id), f"未找到产品 {product_id}"
        )
    return json.dumps({"error": f"未知工具: {name}"})


def tool_node(state):
    question = state["user_message"]
    response = call_llm(
        messages=[
            {"role": "system", "content": TOOL_SYSTEM_PROMPT},
            {"role": "user", "content": question},
        ],
        tools=TOOLS,
        tool_choice="auto",
        temperature=0.1,
    )

    results = []
    details = []
    for call in response.get("tool_calls") or []:
        function = call["function"]
        name = function["name"]
        args = json.loads(function["arguments"])
        result = _execute_tool(name, args)
        results.append({"name": name, "args": args, "result": result})
        arguments = json.dumps(args, ensure_ascii=False)
        details.append(f"调用 {name}({arguments}) -> {result[:80]}...")

    if results:
        output = f"执行了 {len(results)} 个工具调用"
        detail = "\n".join(details)
    else:
        output = response.get("content") or "无需调用工具"
        detail = "未触发工具调用，由 LLM 直接回复"
    record = {
        "agent": "tool",
        "status": "completed",
        "input": question,
        "output": output,
        "detail": detail,
    }
    return {
        "tool_results": results,
        "thought_chain": [*state.get("thought_chain", []), record],
    }
