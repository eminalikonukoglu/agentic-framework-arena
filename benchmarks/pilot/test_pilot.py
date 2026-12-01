"""Acceptance checks for the real SDK adapters and publication bundle."""

import json
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from unittest.mock import patch

from benchmarks.pilot.harness import FRAMEWORKS, TASK_IDS, campaign, evaluate, load_task
from benchmarks.pilot.reporting import html_report, markdown_cell, markdown_report


class PilotTest(unittest.TestCase):
    def test_both_sdks_run_every_public_fixture(self):
        result = campaign(list(TASK_IDS), repetitions=2, live=False)
        self.assertEqual(result["execution"], "native_sdk")
        self.assertEqual(result["model_mode"], "scripted_mock")
        self.assertEqual(len(result["runs"]), 12)
        for task in result["tasks"]:
            self.assertEqual(task["sha256"], load_task(task["id"]).sha256)
            rows = [row for row in result["runs"] if row["task_id"] == task["id"]]
            self.assertEqual(tuple(row["framework"] for row in rows), FRAMEWORKS + FRAMEWORKS[::-1])
            for row in rows:
                self.assertTrue(row["passed"], row)
                self.assertIsNone(row["usage"])
                self.assertEqual(row["usage_source"], "mock_no_provider")
                self.assertEqual(row["output"], load_task(task["id"]).data["expected"])
                self.assertEqual(
                    any(event["type"] == "tool.completed" for event in row["trace"]),
                    task["id"] == "order-lookup",
                )
        self.assertIn("scripted mock", markdown_report(result))
        self.assertIn("runs.json", html_report(result))
        self.assertEqual(json.loads(json.dumps(result)), result)

    def test_scoring_requires_exact_keys_types_and_tool(self):
        checks = evaluate({"value": True, "extra": 0}, {"value": 1}, tool_used=False)
        self.assertEqual(
            checks, {"exact_fields": False, "tool_policy": False, "field_value": False}
        )
        self.assertNotIn("<script>", markdown_cell("<script>|test"))

    def test_live_transport_uses_shared_gateway_and_reports_provider_tokens(self):
        requests = []
        fixture = load_task("order-lookup").data

        class CompletionEndpoint(BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                pass

            def do_POST(self):  # noqa: N802 - standard library HTTP handler interface
                request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                payload = json.loads(request["messages"][1]["content"])
                requests.append((request["model"], payload))
                if payload["step"] == "pilot_select_tool":
                    answer = {"tool": "lookup_order", "order_id": "AFA-103"}
                else:
                    answer = fixture["expected"]
                response = {
                    "model": request["model"],
                    "choices": [
                        {"message": {"content": json.dumps(answer)}, "finish_reason": "stop"}
                    ],
                    "usage": {"prompt_tokens": 12, "completion_tokens": 3},
                }
                body = json.dumps(response).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        with ThreadingHTTPServer(("127.0.0.1", 0), CompletionEndpoint) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            port = server.server_address[1]
            try:
                with patch.dict("os.environ", {
                    "ARENA_PROVIDER_API_KEY": "test-fixture",
                    "ARENA_PROVIDER_MODEL": "fixture-endpoint",
                    "ARENA_PROVIDER_TRANSPORT": "openai",
                    "ARENA_PROVIDER_BASE_URL": f"http://127.0.0.1:{port}/v1",
                    "ARENA_USAGE_LEDGER": "",
                }), patch("arena_gateway.runtime._GATEWAY", None):
                    result = campaign(["order-lookup"], repetitions=1, live=True)
            finally:
                server.shutdown()
                thread.join(timeout=5)

        self.assertEqual(result["model_mode"], "live_provider")
        self.assertEqual(result["model"], "fixture-endpoint")
        self.assertEqual([model for model, _ in requests], ["fixture-endpoint"] * 4)
        half = len(requests) // 2
        self.assertEqual(requests[:half], requests[half:])
        for row in result["runs"]:
            self.assertTrue(row["passed"], row)
            self.assertEqual(row["usage"]["requests_count"], 2)
            self.assertEqual(row["usage"]["total_tokens"], 30)
            self.assertEqual(row["usage_source"], "provider_reported")
