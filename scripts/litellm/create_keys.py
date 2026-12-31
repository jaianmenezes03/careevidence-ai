"""Create one proxy key for each approved budget. Runs in the proxy image, with the stdlib only.

A key that exists is compared and never changed, so a new limit needs a person (ADR-011).
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

PROXY = os.environ["LLM_PROXY_URL"]
ADMIN = os.environ["LITELLM_MASTER_KEY"]
# In USD, approved by the owner on 2026-12-30. The budgets never reset.
BUDGETS = {"careevidence-h5": ("LLM_H5_KEY", 15.0), "careevidence-h6": ("LLM_H6_KEY", 25.0)}
ROUTES = ["careevidence-local", "careevidence-reference"]


def call(method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    request = urllib.request.Request(
        PROXY + path,
        method=method,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {ADMIN}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        answer: dict[str, Any] = json.load(response)
        return answer


def existing(key: str) -> dict[str, Any] | None:
    try:
        info: dict[str, Any] = call("GET", "/key/info?key=" + urllib.parse.quote(key))["info"]
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise
    return info


def main() -> int:
    for alias, (variable, limit) in BUDGETS.items():
        key = os.environ[variable]
        wanted = {
            "key_alias": alias,
            "models": ROUTES,
            "max_budget": limit,
            "budget_duration": None,
            "allowed_routes": ["/v1/chat/completions"],
        }
        found = existing(key)
        if found is None:
            call("POST", "/key/generate", {"key": key, **wanted})
            print(f"{alias}: created with USD {limit}")
        elif any(found.get(name) != value for name, value in wanted.items()):
            print(f"{alias}: differs from the approved budget or routes", file=sys.stderr)
            return 1
        else:
            print(f"{alias}: unchanged")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except urllib.error.HTTPError as error:
        # Never the body: it can repeat the key.
        sys.exit(f"The proxy refused the request with status {error.code}.")
