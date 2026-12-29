"""A real MCP server on a loopback port, with a signing key that exists only during the test."""

from __future__ import annotations

import json
import socket
import threading
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from functools import cache
from typing import Any

import anyio
import httpx2
import jwt
import mcp_types as types
import uvicorn
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from mcp.client.client import Client
from mcp.client.streamable_http import streamable_http_client
from starlette.applications import Starlette

from careevidence.mcp.server import HOST, build_app, server_url
from tests.agents.tool_support import BINDING, SUBJECT, Setup

ISSUER = "https://issuer.example"


@cache
def signing_key(name: str = "server") -> ec.EllipticCurvePrivateKey:
    return ec.generate_private_key(ec.SECP256R1())


def public_pem(key: Any = None) -> bytes:
    pem: bytes = (
        (key or signing_key())
        .public_key()
        .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    )
    return pem


def token(port: int, *, key: Any = None, algorithm: str = "ES256", **changes: Any) -> str:
    """A valid token, except for the changes. A claim changed to None is left out."""
    now = int(time.time())
    claims = {
        "iss": ISSUER,
        "aud": server_url(port),
        "sub": SUBJECT.actor_id,
        "iat": now,
        "exp": now + 300,
        **changes,
    }
    claims = {name: value for name, value in claims.items() if value is not None}
    return jwt.encode(claims, signing_key() if key is None else key, algorithm=algorithm)


@contextmanager
def running(setup: Setup) -> Iterator[int]:
    """Serve the gateway of ``setup`` and give its port."""

    def build(port: int) -> Starlette:
        return build_app(
            setup.gateway,
            tenant_id=BINDING.tenant_id,
            port=port,
            issuer=ISSUER,
            public_key_pem=public_pem(),
        )

    with serving(build) as port:
        yield port


@contextmanager
def serving(build: Callable[[int], Starlette]) -> Iterator[int]:
    """Serve the app that ``build`` makes for a free port, and give the port."""
    with socket.socket() as listener:
        listener.bind((HOST, 0))
        port: int = listener.getsockname()[1]
        app = build(port)
        server = uvicorn.Server(uvicorn.Config(app, log_level="critical", access_log=False))
        thread = threading.Thread(target=server.run, args=([listener],), daemon=True)
        thread.start()
        deadline = time.monotonic() + 20
        while not server.started:
            assert thread.is_alive(), "the server stopped"
            assert time.monotonic() < deadline, "the server did not start"
            time.sleep(0.01)
        try:
            yield port
        finally:
            server.should_exit = True
            thread.join(20)
            assert not thread.is_alive()


def call(port: int, bearer: str, name: str, arguments: Mapping[str, Any]) -> types.CallToolResult:
    """Call a tool with the client of the SDK."""

    async def go(client: Client) -> types.CallToolResult:
        return await client.call_tool(name, dict(arguments))

    result: types.CallToolResult = with_client(port, bearer, go)
    return result


def with_client(port: int, bearer: str, act: Any, mode: Any = "auto") -> Any:
    async def session() -> Any:
        headers = {"Authorization": f"Bearer {bearer}"}
        async with (
            httpx2.AsyncClient(headers=headers) as http,
            Client(streamable_http_client(server_url(port), http_client=http), mode=mode) as client,
        ):
            return await act(client)

    return anyio.run(session)


def post(port: int, name: str, arguments: Any, **headers: str) -> httpx2.Response:
    """Send one raw call, to control every header."""
    body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": name, "arguments": arguments},
    }
    return httpx2.post(
        server_url(port),
        content=json.dumps(body),
        headers={
            "content-type": "application/json",
            "accept": "application/json, text/event-stream",
            "mcp-protocol-version": "2025-11-25",
            **headers,
        },
    )


def code_of(result: types.CallToolResult) -> str:
    assert result.is_error
    assert result.structured_content is None
    (block,) = result.content
    assert isinstance(block, types.TextContent)
    content = json.loads(block.text)
    assert set(content) == {"code"}
    return str(content["code"])
