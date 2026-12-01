"""Checks for fixed model responses and the data passed between nodes."""

import json
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch

import requests

from app.agents import escalation_agent, knowledge_agent, llm_client
from app.agents import router_agent, summary_agent, tool_agent


def tool_call(name, **arguments):
    return {"function": {"name": name, "arguments": json.dumps(arguments)}}


class ModelClientTests(unittest.TestCase):
    def test_request_payload_and_message_envelope(self):
        settings = SimpleNamespace(
            llm_base_url="http://127.0.0.1:9000/v1/",
            llm_api_key="test-only",
            llm_model="fixed",
        )
        answer = {"content": "你好"}
        messages = [{"role": "user", "content": "你好"}]
        with (
            patch.object(llm_client, "settings", settings),
            patch.object(llm_client, "_session", None),
            patch.object(requests.Session, "post", autospec=True) as post,
        ):
            post.return_value.json.return_value = {"choices": [{"message": answer}]}
            actual = llm_client.call_llm(
                messages,
                temperature=0.2,
                response_format={"type": "json_object"},
                tools=[],
            )
            self.assertEqual(actual, answer)
            session = post.call_args.args[0]
            self.assertEqual(session.headers["Authorization"], "Bearer test-only")
            self.assertEqual(session.headers["Content-Type"], "application/json")
            post.assert_called_once_with(
                session,
                "http://127.0.0.1:9000/v1/chat/completions",
                json={
                    "model": "fixed",
                    "messages": messages,
                    "temperature": 0.2,
                    "max_tokens": 1024,
                    "response_format": {"type": "json_object"},
                    "tools": [],
                },
                timeout=60,
            )
            post.return_value.raise_for_status.assert_called_once()

    def test_transport_errors(self):
        with patch.object(llm_client, "_get_session") as get_session:
            for error, expected in [
                (requests.exceptions.Timeout(), "LLM 请求超时"),
                (requests.exceptions.HTTPError("503"), "LLM 请求失败: 503"),
            ]:
                with self.subTest(error=error):
                    get_session.return_value.post.side_effect = error
                    with self.assertRaisesRegex(RuntimeError, expected):
                        llm_client.call_llm([])


class NodeTests(unittest.TestCase):
    def test_a4_router_branches_and_thought_record(self):
        for intent, branch in [
            ("product_inquiry", "knowledge"),
            ("general", "knowledge"),
            ("order_query", "tool"),
            ("complaint", "escalation"),
            ("unexpected", "knowledge"),
        ]:
            state = {"user_message": "测试", "thought_chain": []}
            fields = json.dumps({"intent": intent, "reason": "固定理由"})
            with self.subTest(intent=intent), patch.object(
                router_agent, "call_llm", return_value={"content": fields}
            ) as call:
                result = router_agent.router_node(state)
                self.assertEqual(result["intent"], intent)
                self.assertEqual(router_agent.route_decision(result), branch)
                self.assertEqual(result["thought_chain"], [{
                    "agent": "router", "status": "completed", "input": "测试",
                    "output": intent, "detail": "固定理由",
                }])
                self.assertEqual(state["thought_chain"], [])
                self.assertEqual(call.call_args.kwargs["response_format"], {"type": "json_object"})

    def test_a5_individual_tool_lookups(self):
        def execute(name, **args):
            return json.loads(tool_agent._execute_tool(name, args))

        order = execute("query_order", order_id="ORD-001")["order"]
        self.assertEqual((order["status"], order["amount"]), ("shipped", 299))
        earliest = datetime.now() + timedelta(days=1)
        shipment = execute("track_shipment", order_id="ORD-001")["shipment"]
        latest = datetime.now() + timedelta(days=1)
        self.assertEqual(shipment["carrier"], "顺丰快递")
        self.assertEqual(shipment["tracking_no"], "SF1234567890")
        self.assertIn(shipment["estimated"], {day.strftime("%m月%d日") for day in (earliest, latest)})
        product = execute("get_product_info", product_id="P001")["product"]
        self.assertEqual((product["name"], product["price"]), ("智能蓝牙耳机 Pro", 299))
        self.assertIn("7天", execute("check_return_policy", category="electronics")["policy"])
        self.assertEqual(execute("check_return_policy"), execute("check_return_policy", category="electronics"))
        for name, args in [
            ("query_order", {"order_id": "ORD-999"}),
            ("track_shipment", {"order_id": "ORD-003"}),
            ("get_product_info", {"product_id": "P999"}),
        ]:
            with self.subTest(name=name):
                self.assertFalse(execute(name, **args)["found"])
        self.assertEqual(
            execute("check_return_policy", category="unknown"),
            {"category": "unknown", "policy": "暂未找到该类别的退换货政策"},
        )

    def test_a5_tool_calls_preserve_order_and_handle_no_call(self):
        state = {"user_message": "查询订单", "thought_chain": [{"agent": "router"}]}
        calls = [
            tool_call("query_order", order_id="ORD-001"),
            tool_call("track_shipment", order_id="ORD-003"),
        ]
        for count in range(3):
            response = {"tool_calls": calls[:count], "content": "请提供订单号"}
            with self.subTest(count=count), patch.object(
                tool_agent, "call_llm", return_value=response
            ) as call:
                update = tool_agent.tool_node(state)
                results = update["tool_results"]
                self.assertEqual(
                    [(entry["name"], entry["args"]) for entry in results],
                    [(obj["function"]["name"], json.loads(obj["function"]["arguments"]))
                     for obj in calls[:count]],
                )
                self.assertEqual([json.loads(entry["result"])["found"] for entry in results], [True, False][:count])
                self.assertEqual(call.call_args.kwargs["tool_choice"], "auto")
                self.assertEqual(len(call.call_args.kwargs["tools"]), 4)
                self.assertEqual(update["thought_chain"][0], {"agent": "router"})
                self.assertEqual(
                    update["thought_chain"][-1]["output"],
                    f"执行了 {count} 个工具调用" if count else "请提供订单号",
                )

    def test_a6_knowledge_documents_reach_model_and_summary(self):
        for question in ("怎么退货？", "你好"):
            with self.subTest(question=question), patch.object(
                knowledge_agent, "call_llm", return_value={"content": "固定知识节点答案"}
            ) as knowledge_model, patch.object(
                summary_agent, "call_llm", return_value={"content": "固定汇总答案"}
            ) as summary_model:
                state = {"user_message": question, "intent": "general", "thought_chain": []}
                result = knowledge_agent.knowledge_node(state)
                documents = result["retrieved_docs"]
                self.assertEqual(len(documents), 3)
                knowledge_prompt = knowledge_model.call_args.kwargs["messages"][-1]["content"]
                for number, document in enumerate(documents, start=1):
                    self.assertIn(f"[文档{number}] {document}", knowledge_prompt)
                self.assertEqual(result["thought_chain"][-1]["output"], "固定知识节点答案")
                final = summary_agent.summary_node(state | result)
                summary_prompt = summary_model.call_args.kwargs["messages"][-1]["content"]
                for document in documents:
                    self.assertIn(f"- {document[:100]}...", summary_prompt)
                self.assertNotIn("固定知识节点答案", summary_prompt)
                self.assertEqual(final["final_response"], "固定汇总答案")

    def test_a7_escalation_ticket_and_summary_context(self):
        fields = {
            "ticket_summary": "配送延迟",
            "issue_category": "物流",
            "detail": "未按预期日期送达",
            "urgency": "medium",
            "suggested_action": "核对物流",
        }
        with patch.object(
            escalation_agent, "call_llm", return_value={"content": json.dumps(fields)}
        ) as call:
            result = escalation_agent.escalation_node({"user_message": "我要投诉"})
            self.assertEqual(call.call_args.kwargs["response_format"], {"type": "json_object"})
        ticket = result["escalation_ticket"]
        self.assertEqual(set(ticket), set(fields) | {"ticket_id", "timestamp"})
        self.assertEqual({key: ticket[key] for key in fields}, fields)
        self.assertRegex(ticket["ticket_id"], r"^TK-[0-9]{14}$")
        datetime.fromisoformat(ticket["timestamp"])
        self.assertIn(ticket["ticket_id"], result["thought_chain"][0]["output"])
        with patch.object(summary_agent, "call_llm", return_value={"content": "客服回复"}) as call:
            summary_agent.summary_node({"user_message": "我要投诉", "intent": "complaint"} | result)
            summary_prompt = call.call_args.kwargs["messages"][-1]["content"]
            self.assertIn("升级工单已生成: 配送延迟", summary_prompt)
            self.assertNotIn(ticket["ticket_id"], summary_prompt)
            self.assertNotIn(ticket["detail"], summary_prompt)


if __name__ == "__main__":
    unittest.main()
