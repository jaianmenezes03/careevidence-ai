"""A simulated OpenRouter for the live proxy tests. Every answer says that it is simulated.

It runs in the proxy image, with the stdlib only. The user message chooses the answer:
``status 429`` fails with that status, ``slow`` answers late, and ``provider X`` names X as the
provider. ``GET /calls`` lists the requests, without any credential, and ``DELETE`` clears them.
"""

from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

PORT = 4010
CALLS: list[dict[str, Any]] = []
LOCK = threading.Lock()


class Provider(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        with LOCK:
            self._send(200, {"calls": list(CALLS)})

    def do_DELETE(self) -> None:
        with LOCK:
            CALLS.clear()
        self._send(200, {})

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        with LOCK:
            CALLS.append({"path": self.path, "body": body})
        order = str(body["messages"][-1]["content"])
        if order.startswith("status "):
            status = int(order.split()[1])
            kind = "content_policy_violation" if status == 403 else "simulated"
            error = {
                "code": status,
                "message": "Simulated failure",
                "metadata": {"reasons": [kind]},
            }
            self._send(status, {"error": error})
            return
        if order == "slow":
            time.sleep(8)
        provider = order.removeprefix("provider ") if order.startswith("provider ") else "Anthropic"
        self._send(
            200,
            {
                "id": "gen-simulated",
                "object": "chat.completion",
                "created": 1,
                "model": body["model"],
                "provider": provider,
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "stop",
                        "message": {"role": "assistant", "content": "SIMULATED"},
                    }
                ],
                "usage": {
                    "prompt_tokens": 100,
                    "completion_tokens": 10,
                    "total_tokens": 110,
                    "cost": 0.0123,
                },
            },
        )

    def _send(self, status: int, body: dict[str, Any]) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format: str, *args: object) -> None:
        """Stay silent."""


if __name__ == "__main__":
    ThreadingHTTPServer(("", PORT), Provider).serve_forever()
