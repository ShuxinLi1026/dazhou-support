"""Run A12 against one configured Chat Completions model and capture both traces."""

import argparse
import json
import os
import secrets
import subprocess
import sys
import threading
from contextlib import contextmanager
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import requests
from dotenv import dotenv_values

from replay import REFERENCE_COMMIT, ROOT, backend_server

QUESTIONS = (
    "你们有什么产品？",
    "查询订单 ORD-001",
    "ORD-001 到哪里了？",
    "怎么退货？",
    "我要投诉",
    "你好",
)


def redact(value, secret):
    if isinstance(value, str):
        return value.replace(secret, "[redacted]")
    if isinstance(value, list):
        return [redact(item, secret) for item in value]
    if isinstance(value, dict):
        return {redact(key, secret): redact(item, secret) for key, item in value.items()}
    return value


class Recorder(ThreadingHTTPServer):
    def __init__(self, upstream, api_key):
        super().__init__(("127.0.0.1", 0), CompletionHandler)
        self.upstream = upstream
        self.api_key = api_key
        self.local_key = secrets.token_urlsafe(24)
        self.calls = []

    @property
    def base_url(self):
        return f"http://127.0.0.1:{self.server_port}/v1"

    def forward(self, payload):
        record = {"request": payload, "upstream_status": None}
        self.calls.append(record)
        try:
            response = requests.post(
                self.upstream,
                headers={"Authorization": f"Bearer {self.api_key}"},
                json=payload,
                timeout=(5, 50),
                allow_redirects=False,
            )
        except requests.RequestException as exc:
            record["transport_error"] = type(exc).__name__
            return 502, {"error": "Chat Completions transport error"}

        record["upstream_status"] = response.status_code
        try:
            record["response"] = response.json()
        except ValueError:
            record["invalid_json"] = True
            status = response.status_code if response.status_code >= 400 else 502
            return status, {"error": "Chat Completions returned a response that could not be parsed as JSON"}

        if 300 <= response.status_code < 400:
            return 502, {"error": "Use the final Chat Completions URL without a redirect"}
        return response.status_code, record["response"]


class CompletionHandler(BaseHTTPRequestHandler):
    def do_POST(self):
        if self.path != "/v1/chat/completions":
            self.send_error(404)
            return
        if self.headers.get("Authorization") != f"Bearer {self.server.local_key}":
            self.send_error(401)
            return
        try:
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        except (TypeError, ValueError):
            self.send_error(400)
            return
        status, response = self.server.forward(payload)
        body = json.dumps(response).encode("utf-8")
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except ConnectionError:
            pass

    def log_message(self, format, *args):
        pass


@contextmanager
def record_completions(upstream, api_key):
    with Recorder(upstream, api_key) as recorder:
        worker = threading.Thread(target=recorder.serve_forever, daemon=True)
        worker.start()
        try:
            yield recorder
        finally:
            recorder.shutdown()
            worker.join()


def git_commit(backend):
    repo = backend.parent.as_posix()
    try:
        output = subprocess.run(
            ["git", "-c", f"safe.directory={repo}", "-C", repo, "rev-parse", "HEAD"],
            capture_output=True, text=True, timeout=5, check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return output.stdout.strip()


def record_turn(http, base, question, recorder):
    start = len(recorder.calls)
    turn = {"question": question, "status": None, "response": None}
    try:
        response = http.post(f"{base}/api/chat", json={"message": question}, timeout=190)
        turn["status"] = response.status_code
        try:
            turn["response"] = response.json()
        except ValueError:
            turn["invalid_json"] = True
    except requests.RequestException as exc:
        turn["transport_error"] = type(exc).__name__
    turn["model_calls"] = recorder.calls[start:]
    return turn


def observe(turn):
    response = turn["response"]
    api = response if isinstance(response, dict) else {}
    thought_chain = api.get("thought_chain") or []
    ticket = api.get("escalation_ticket") or {}
    tools = []
    business_evidence = None
    for call in turn["model_calls"]:
        request = call["request"]
        if "tools" in request:
            try:
                selections = call["response"]["choices"][0]["message"]["tool_calls"]
            except (KeyError, IndexError, TypeError):
                selections = None
            if isinstance(selections, list):
                for selection in selections:
                    if not isinstance(selection, dict) or not isinstance(selection.get("function"), dict):
                        continue
                    function = selection["function"]
                    arguments = function.get("arguments")
                    try:
                        arguments = json.loads(arguments)
                    except (TypeError, ValueError):
                        pass
                    tools.append({"name": function.get("name"), "arguments": arguments})
        context = request["messages"][-1]["content"]
        if context.startswith("请根据以下上下文生成回复："):
            business_evidence = {
                "summary_context": context,
                "source_excerpt": "\n".join(context.splitlines()[4:]).strip(),
            }
    return {
        "intent": api.get("intent"),
        "path": [step.get("agent") for step in thought_chain],
        "tools": tools,
        "business_evidence": business_evidence,
        "ticket_fields": {key: value for key, value in ticket.items() if key not in {"ticket_id", "timestamp"}},
        "reply": api.get("reply"),
    }


def compare(reference, repro, questions):
    comparisons = []
    reference_cases = {turn["question"]: turn for turn in reference["cases"]}
    repro_cases = {turn["question"]: turn for turn in repro["cases"]}
    for question in questions:
        original, replica = reference_cases.get(question), repro_cases.get(question)
        if not original or not replica or not all(turn_succeeded(turn) for turn in (original, replica)):
            differences = ["request_failed"]
        else:
            before, after = original["observation"], replica["observation"]
            differences = [
                label for label, fields in [
                    ("routing", ("intent", "path")),
                    ("tool_selection", ("tools",)),
                    ("ticket_content", ("ticket_fields",)),
                    ("reply_text", ("reply",)),
                ]
                if any(before[field] != after[field] for field in fields)
            ]
            evidence_before = (before["business_evidence"] or {}).get("source_excerpt")
            evidence_after = (after["business_evidence"] or {}).get("source_excerpt")
            if evidence_before != evidence_after:
                differences.append("business_evidence")
        comparisons.append({"question": question, "differences": differences})
    return comparisons


def turn_succeeded(turn):
    return turn["status"] == 200 and len(turn["observation"]["path"]) == 3


def write_report(folder, report):
    temporary = folder / "report.tmp"
    temporary.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        errors="backslashreplace",
    )
    temporary.replace(folder / "report.json")


def run_version(python, backend, folder, version, upstream, model, api_key, questions, checkpoint):
    with record_completions(upstream, api_key) as recorder, requests.Session() as http:
        http.trust_env = False
        env = os.environ | {
            "LLM_API_KEY": recorder.local_key,
            "LLM_MODEL": model,
            "LLM_BASE_URL": recorder.base_url,
            "DATA_PROVIDER": "demo",
            "NO_PROXY": "127.0.0.1,localhost,::1",
            "PYTHONUTF8": "1",
            "LANGSMITH_TRACING": "false",
            "LANGCHAIN_TRACING_V2": "false",
        }
        with backend_server(python, backend, env, http, folder / f"{version}.log") as base:
            for question in questions:
                turn = record_turn(http, base, question, recorder)
                turn["observation"] = observe(turn)
                checkpoint(turn)
                if turn.get("transport_error"):
                    break


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference-backend", required=True, type=Path)
    parser.add_argument("--reference-python", type=Path, default=Path(sys.executable))
    parser.add_argument("--repro-backend", type=Path, default=ROOT / "backend")
    parser.add_argument("--repro-python", type=Path, default=Path(sys.executable))
    parser.add_argument("--env-file", type=Path, help="Fallback configuration, defaulting to the reproduction backend's .env")
    parser.add_argument("--output", type=Path, help="Report directory under .local/replay-real by default.")
    parser.add_argument("--question", choices=QUESTIONS, help="Retry one plan question with both backends.")
    args = parser.parse_args()
    questions = (args.question,) if args.question else QUESTIONS

    config_path = args.env_file or args.repro_backend / ".env"
    if args.env_file and not config_path.is_file():
        parser.error("The specified --env-file does not exist.")
    defaults = dotenv_values(config_path, interpolate=False) if config_path.is_file() else {}

    def setting(name):
        return (os.environ.get(name, defaults.get(name)) or "").strip()

    api_key = setting("LLM_API_KEY")
    base_url = setting("LLM_BASE_URL").rstrip("/")
    model = setting("LLM_MODEL")
    if not all((api_key, base_url, model)):
        parser.error("Set LLM_API_KEY, LLM_BASE_URL and LLM_MODEL in the environment or .env file.")
    try:
        address = urlsplit(base_url)
        if (
            address.scheme not in {"https", "http"}
            or not address.hostname
            or "@" in address.netloc
            or address.query
            or address.fragment
        ):
            raise ValueError
    except ValueError:
        parser.error("LLM_BASE_URL must be an HTTP(S) API base without credentials, query or fragment.")

    versions = {
        "reference": (args.reference_python.resolve(), args.reference_backend.resolve()),
        "repro": (args.repro_python.resolve(), args.repro_backend.resolve()),
    }
    for version, (python, backend) in versions.items():
        if not python.is_file() or not (backend / "app" / "main.py").is_file():
            parser.error(f"Check the {version} Python and backend paths.")

    folder = args.output or ROOT / ".local" / "replay-real"
    if args.question and not args.output:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        folder /= f"retry-{stamp}"
    folder = folder.resolve()
    folder.mkdir(parents=True, exist_ok=True)
    report = {
        "metadata": {
            "mode": "live_chat_completions",
            "model": model,
            "base_url": base_url,
            "recorded_at": datetime.now().astimezone().isoformat(),
            "expected_reference_commit": REFERENCE_COMMIT,
            "fact_review": "Compare each reply's claims against the recorded knowledge or tool evidence.",
        },
        **{version: {"commit": git_commit(backend), "cases": []} for version, (_, backend) in versions.items()},
    }
    if report["reference"]["commit"] not in {None, REFERENCE_COMMIT}:
        parser.error("The reference backend Git HEAD differs from the plan's pinned commit.")
    write_report(folder, redact(report, api_key))

    for version, (python, backend) in versions.items():
        def checkpoint(turn):
            report[version]["cases"].append(turn)
            write_report(folder, redact(report, api_key))

        try:
            run_version(python, backend, folder, version, base_url + "/chat/completions", model, api_key, questions, checkpoint)
        except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
            report[version]["run_error"] = type(exc).__name__
            write_report(folder, redact(report, api_key))

    report["comparison"] = compare(report["reference"], report["repro"], questions)
    success_count = sum(
        turn_succeeded(turn)
        for version in versions
        for turn in report[version]["cases"]
    )
    expected_count = len(versions) * len(questions)
    report["successful_turns"] = success_count
    report["expected_turns"] = expected_count
    write_report(folder, redact(report, api_key))
    print(f"Captured {success_count}/{expected_count} successful turns. Report: {folder / 'report.json'}")
    return int(success_count != expected_count)


if __name__ == "__main__":
    sys.exit(main())
