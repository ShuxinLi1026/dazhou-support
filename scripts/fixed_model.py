"""Local Chat Completions fixture used by the demo and the replay."""

import argparse
import json
import re
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


MODEL = "local-test-model"
KEY = "local-test-only"
TICKET = {
    "ticket_summary": "包裹迟到",
    "issue_category": "物流",
    "detail": "顾客反馈包裹未按时送达",
    "urgency": "medium",
    "suggested_action": "核对物流后联系顾客",
}


def tool_call(name, **kwargs):
    return {"type": "function", "function": {"name": name, "arguments": json.dumps(kwargs)}}


def completion(body):
    system, user = (entry["content"] for entry in body["messages"])
    if "意图分类器" in system:
        assert body["response_format"] == {"type": "json_object"}
        if user == "TEST-INVALID-JSON":
            return "router", {"content": "invalid JSON"}
        if user == "TEST-FAILURE":
            return "router", None
        intent = "general"
        if user == "TEST-UNKNOWN":
            intent = "unknown"
        elif "投诉" in user:
            intent = "complaint"
        elif "ORD-" in user or user in {"TEST-NO-TOOLS", "TEST-MULTI-TOOLS"}:
            intent = "order_query"
        elif "耳机" in user or "产品" in user:
            intent = "product_inquiry"
        return "router", {"content": json.dumps({"intent": intent, "reason": "固定用例"})}

    if "tools" in body:
        assert body["tool_choice"] == "auto"
        assert [tool["function"]["name"] for tool in body["tools"]] == [
            "query_order", "track_shipment", "check_return_policy", "get_product_info",
        ]
        if user == "TEST-NO-TOOLS":
            return "tool", {"content": "本轮无需工具"}
        if user == "TEST-MULTI-TOOLS":
            calls = [tool_call("get_product_info", product_id="P001"),
                     tool_call("check_return_policy", category="electronics")]
        else:
            order = re.search(r"ORD-\d+", user)
            name = "track_shipment" if "物流" in user or "到哪里" in user else "query_order"
            calls = [tool_call(name, order_id=order[0] if order else "")]
        return "tool", {"content": None, "tool_calls": calls}

    if "工单信息" in system:
        assert body["response_format"] == {"type": "json_object"}
        return "escalation", {"content": json.dumps(TICKET, ensure_ascii=False)}

    if "知识库问答助手" in system:
        assert "[文档1]" in user
        return "knowledge", {"content": "已检索知识文档。"}

    assert "回复汇总助手" in system
    if '"status": "shipped"' in user and '"amount": 299.0' in user:
        reply = "订单 ORD-001 已发货，金额 299 元。"
    elif "顺丰快递" in user and "SF1234567890" in user:
        reply = "订单 ORD-001 由顺丰承运，运单号 SF1234567890。"
    elif '"found": false' in user:
        reply = "这次没有查询到记录。"
    elif "升级工单已生成: 包裹迟到" in user:
        reply = "已登记您的投诉，客服将核对物流。"
    elif "怎么退货" in user and "支持7天无理由退货" in user:
        reply = "支持 7 天无理由退货，商品需保持原状、包装完整。"
    elif "智能蓝牙耳机 Pro" in user:
        reply = "知识库中有智能蓝牙耳机 Pro 的介绍。"
    else:
        reply = "您好，有什么可以帮您？"
    return "summary", {"content": reply}


class FixedModelServer(ThreadingHTTPServer):
    def __init__(self, port=0, delay=0):
        super().__init__(("127.0.0.1", port), Handler)
        self.delay = delay
        self.calls = []

    @property
    def base_url(self):
        return f"http://127.0.0.1:{self.server_port}/v1"


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        if self.path != "/v1/chat/completions":
            self.send_error(404)
            return
        if self.headers.get("Authorization") != f"Bearer {KEY}":
            self.send_error(401)
            return

        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if body.get("model") != MODEL:
            self.send_error(400, "Set LLM_MODEL to local-test-model")
            return
        operation, message = completion(body)
        self.server.calls.append({"operation": operation, "request": body, "message": message})
        if operation == "router" and self.server.delay:
            time.sleep(self.server.delay)
        if message is None:
            self.send_error(503)
            return

        payload = json.dumps({"choices": [{"message": message}]}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, format, *args):
        pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=18080)
    parser.add_argument("--delay", type=float, default=0.0, help="Router delay in seconds")
    args = parser.parse_args()
    with FixedModelServer(args.port, args.delay) as server:
        print(f"{server.base_url} | LLM_MODEL={MODEL} | LLM_API_KEY={KEY}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
