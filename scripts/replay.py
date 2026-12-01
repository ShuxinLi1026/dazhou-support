"""Replay the fixed model cases against real HTTP/SSE and CLI processes."""

import argparse
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path

import requests

from fixed_model import FixedModelServer, KEY, MODEL, TICKET


ROOT = Path(__file__).resolve().parents[1]
REFERENCE_COMMIT = "9a7888023b5bc64b9bf0ca78ce9e94dc750aec42"
CASES = {
    "你们有什么产品？": ("product_inquiry", "knowledge"),
    "查询订单 ORD-001": ("order_query", "tool"),
    "ORD-001 到哪里了？": ("order_query", "tool"),
    "怎么退货？": ("general", "knowledge"),
    "我要投诉": ("complaint", "escalation"),
    "你好": ("general", "knowledge"),
    "查物流 ORD-003": ("order_query", "tool"),
    "TEST-UNKNOWN": ("unknown", "knowledge"),
    "TEST-NO-TOOLS": ("order_query", "tool"),
    "TEST-MULTI-TOOLS": ("order_query", "tool"),
}


@contextmanager
def fixed_model():
    with FixedModelServer() as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join()


@contextmanager
def backend_server(python, backend, env, http, logfile):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    with logfile.open("w", encoding="utf-8") as log:
        process = subprocess.Popen(
            [python, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
            cwd=backend, env=env, stdout=log, stderr=subprocess.STDOUT,
        )
        try:
            for _ in range(100):
                if process.poll() is not None:
                    break
                try:
                    if http.get(f"{base}/api/health", timeout=0.5).ok:
                        break
                except requests.RequestException:
                    pass
                time.sleep(0.1)
            else:
                raise RuntimeError(f"Backend did not become ready. See {logfile}")
            if process.poll() is not None:
                raise RuntimeError(f"Backend exited. See {logfile}")
            yield base
        finally:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=10)


def validate_ticket(ticket):
    assert re.fullmatch(r"TK-[0-9]{14}", ticket["ticket_id"]), ticket
    datetime.fromisoformat(ticket["timestamp"])
    assert {k: v for k, v in ticket.items() if k not in {"ticket_id", "timestamp"}} == TICKET


def http_cases(http, base, model):
    started_on = date.today()
    report = {"health": http.get(f"{base}/api/health", timeout=5).json(), "invalid": [], "cases": []}
    assert report["health"] == {"status": "ok"}
    for payload in [{}, {"message": ""}, {"message": "测" * 2001}]:
        for route in ("chat", "chat/stream"):
            reply = http.post(f"{base}/api/{route}", json=payload, timeout=10)
            assert reply.status_code == 422
            report["invalid"].append({"route": route, "status": reply.status_code, "error": reply.json()})

    for question, (intent, branch) in CASES.items():
        start = len(model.calls)
        reply = http.post(f"{base}/api/chat", json={"message": question, "conversation_id": "same-id"}, timeout=10)
        assert reply.status_code == 200, reply.text
        response = reply.json()
        assert set(response) == {"intent", "reply", "thought_chain", "escalation_ticket"}
        assert response["intent"] == intent
        calls = model.calls[start:]
        path = ["router", branch, "summary"]
        assert [call["operation"] for call in calls] == path
        assert [step["agent"] for step in response["thought_chain"]] == path
        assert all(step["status"] == "completed" for step in response["thought_chain"])
        assert calls[0]["request"]["messages"][1]["content"] == question
        summary = calls[2]["request"]["messages"][1]["content"]
        assert f"用户问题: {question}\n意图分类: {intent}" in summary
        assert response["reply"] == calls[2]["message"]["content"]
        if branch == "escalation":
            ticket = response["escalation_ticket"]
            validate_ticket(ticket)
            assert ticket["ticket_id"] in response["thought_chain"][1]["output"]
            assert "升级工单已生成: 包裹迟到" in summary and "TK-" not in summary
        else:
            assert response["escalation_ticket"] is None
        if question.startswith("查询订单"):
            assert "已发货" in response["reply"] and "299 元" in response["reply"]
        if question.startswith("ORD-001"):
            assert "顺丰" in response["reply"] and "SF1234567890" in response["reply"]
            expected_dates = {(day + timedelta(days=1)).strftime("%m月%d日") for day in (started_on, date.today())}
            estimated = re.search(r'"estimated": "([0-9]{2}月[0-9]{2}日)"', summary)
            assert estimated and estimated[1] in expected_dates
        if question == "怎么退货？":
            assert "支持7天无理由退货" in summary and "支持 7 天无理由退货" in response["reply"]
        if question == "查物流 ORD-003":
            assert '"found": false' in summary
        if question == "你好":
            assert all("我要投诉" not in str(call["request"]) and "包裹迟到" not in str(call["request"]) for call in calls)
        if question == "TEST-NO-TOOLS":
            assert "工具调用结果" not in summary
        if question == "TEST-MULTI-TOOLS":
            assert summary.index("调用 get_product_info") < summary.index("调用 check_return_policy")
            assert "299.0" in summary and "7天" in summary
        report["cases"].append({"question": question, "status": reply.status_code, "response": response, "model_calls": calls})
    return report


def read_stream(http, base, question):
    frames = []
    error = None
    with http.post(f"{base}/api/chat/stream", json={"message": question}, stream=True, timeout=10) as reply:
        assert reply.status_code == 200 and reply.headers["Content-Type"].startswith("text/event-stream")
        try:
            for line in reply.iter_lines(chunk_size=1):
                if line:
                    assert line.startswith(b"data: ")
                    frames.append(json.loads(line[6:]))
        except requests.exceptions.ChunkedEncodingError as exc:
            error = type(exc).__name__
    return {"question": question, "frames": frames, "transport_error": error}


def validate_stream(stream, branch):
    events = stream["frames"]
    assert events[0]["data"]["agent"] == "router" and events[0]["data"]["status"] == "running"
    if branch is None:
        assert len(events) == 1
        return
    expected = ["thought"] * 4 + ["message"] + (["ticket"] if branch == "escalation" else []) + ["done"]
    assert stream["transport_error"] is None and [frame["event"] for frame in events] == expected
    assert [frame["data"]["agent"] for frame in events[1:4]] == ["router", branch, "summary"]
    assert all(frame["data"]["status"] == "completed" for frame in events[1:4])
    assert events[4]["data"]["content"] and events[-1]["data"] == {}
    if branch == "escalation":
        ticket = events[-2]["data"]
        validate_ticket(ticket)
        assert ticket["ticket_id"] in events[2]["data"]["output"]


def cli_cases(python, backend, env, folder):
    normal = subprocess.run([python, "-m", "app.cli"], cwd=backend, env=env, encoding="utf-8",
                            input="/help\n\n查询订单 ORD-001\n我要投诉\n/quit\n", capture_output=True, timeout=15)
    (folder / "cli-normal.txt").write_text(normal.stdout + normal.stderr, encoding="utf-8")
    assert normal.returncode == 0, normal.stderr
    for item in ("可用命令", "299 元", "router → tool → summary", "router → escalation → summary",
                 "工单已生成", "类别: 物流", "摘要: 包裹迟到", "再见！"):
        assert item in normal.stdout, item
    assert re.search(r"编号: TK-[0-9]{14}", normal.stdout)
    failed = subprocess.run([python, "-m", "app.cli"], cwd=backend, env=env, encoding="utf-8",
                            input="TEST-INVALID-JSON\n", capture_output=True, timeout=15)
    (folder / "cli-error.txt").write_text(failed.stdout + failed.stderr, encoding="utf-8")
    assert failed.returncode != 0 and "JSONDecodeError" in failed.stderr
    return {"normal_exit": normal.returncode, "failure_exit": failed.returncode}


def replay(python, backend, folder, version):
    folder.mkdir(parents=True, exist_ok=True)
    with fixed_model() as model, requests.Session() as http:
        http.trust_env = False
        env = os.environ | {
            "LLM_API_KEY": KEY, "LLM_MODEL": MODEL, "LLM_BASE_URL": model.base_url,
            "DATA_PROVIDER": "demo", "NO_PROXY": "127.0.0.1,localhost,::1", "PYTHONUTF8": "1",
            "LANGSMITH_TRACING": "false", "LANGCHAIN_TRACING_V2": "false",
        }
        with backend_server(python, backend, env, http, folder / "backend.log") as base:
            report = http_cases(http, base, model)
            report["streams"] = []
            for question, branch in [("查询订单 ORD-001", "tool"), ("我要投诉", "escalation"), ("TEST-INVALID-JSON", None)]:
                stream = read_stream(http, base, question)
                validate_stream(stream, branch)
                report["streams"].append(stream)
            report["errors"] = []
            for question in ("TEST-FAILURE", "TEST-INVALID-JSON"):
                failed = http.post(f"{base}/api/chat", json={"message": question}, timeout=10)
                assert failed.status_code == 500 and failed.json()["detail"]
                report["errors"].append({"question": question, "status": failed.status_code, **failed.json()})
        report["cli"] = cli_cases(python, backend, env, folder)
    metadata = {"source": version, "model": MODEL, "mode": "fixed", "recorded_at": datetime.now().astimezone().isoformat()}
    (folder / "replay.json").write_text(json.dumps({"metadata": metadata, **report}, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def comparable(report):
    # Each turn has a wall-clock ticket number and timestamp. Both are tested separately.
    # Network error text contains the ephemeral URL of the model fixture.
    report = report | {"errors": [{"question": error["question"], "status": error["status"]} for error in report["errors"]]}
    encoded = json.dumps(report, ensure_ascii=False, sort_keys=True)
    encoded = re.sub(r'\bTK-[0-9]{14}\b', '<ticket>', encoded)
    encoded = re.sub(r'("timestamp"): "[^"]+"', r'\1: "<time>"', encoded)
    return re.sub(r'(\\"estimated\\": \\")[0-9]{2}月[0-9]{2}日', r'\1<delivery-date>', encoded)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference-backend", type=Path)
    parser.add_argument("--reference-python", type=Path)
    parser.add_argument("--output", type=Path, default=ROOT / ".local" / "replay")
    args = parser.parse_args()
    if args.reference_python and not args.reference_backend:
        parser.error("--reference-python requires --reference-backend")
    if args.reference_backend:
        original = replay(str(args.reference_python.resolve()) if args.reference_python else sys.executable,
                          args.reference_backend.resolve(), args.output / "reference", REFERENCE_COMMIT)
    replica = replay(sys.executable, ROOT / "backend", args.output / "repro", "working tree")
    if args.reference_backend:
        assert comparable(original) == comparable(replica), f"Replay difference. Inspect the JSON files in {args.output}"
        print(f"Both versions matched across {len(CASES)} chat cases, HTTP validation, SSE, and CLI.")
    else:
        print(f"Fixed replay passed {len(CASES)} chat cases, HTTP validation, SSE, and CLI.")


if __name__ == "__main__":
    main()
