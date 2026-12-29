"""Publish the tools of one gateway over local HTTP.

The low-level server is used on purpose: it publishes our schemas as they are and checks no
arguments, so the gateway stays the only validator.
"""

from __future__ import annotations

import json
from typing import Any

import mcp_types as types
from anyio.to_thread import run_sync
from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser
from mcp.server.auth.settings import AuthSettings
from mcp.server.context import ServerRequestContext
from mcp.server.lowlevel.server import Server
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import AnyHttpUrl
from starlette.applications import Starlette

from careevidence.agents.policy.gateway import ToolGateway
from careevidence.agents.policy.ports import DenialCode, Subject, ToolDeniedError
from careevidence.agents.tools.definition import ToolDefinition
from careevidence.mcp.auth import SignedTokenVerifier, TokenRules

HOST = "127.0.0.1"
PATH = "/mcp"
MAX_BODY_BYTES = 65_536


def server_url(port: int) -> str:
    """The audience that a token for this server must carry."""
    return f"http://{HOST}:{port}{PATH}"


def build_app(
    gateway: ToolGateway, *, tenant_id: str, port: int, issuer: str, public_key_pem: bytes
) -> Starlette:
    """Build the HTTP app. It has no switch to turn authentication or the host check off."""
    url = server_url(port)
    return _build_server(gateway, tenant_id).streamable_http_app(
        streamable_http_path=PATH,
        json_response=True,
        stateless_http=True,
        max_request_body_size=MAX_BODY_BYTES,
        # No browser is a client of this server, so any Origin is refused.
        transport_security=TransportSecuritySettings(
            allowed_hosts=[f"{HOST}:{port}"], allowed_origins=[]
        ),
        auth=AuthSettings(
            issuer_url=AnyHttpUrl(issuer),
            resource_server_url=AnyHttpUrl(url),
            validate_token_resource=True,
        ),
        token_verifier=SignedTokenVerifier(TokenRules(issuer, url, public_key_pem)),
    )


def _build_server(gateway: ToolGateway, tenant_id: str) -> Server[Any]:
    async def list_tools(
        _context: ServerRequestContext[Any], _params: types.PaginatedRequestParams | None
    ) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[_published(d) for d in gateway.definitions])

    async def call_tool(
        context: ServerRequestContext[Any], params: types.CallToolRequestParams
    ) -> types.CallToolResult:
        try:
            subject = Subject(tenant_id, _actor_id(context))
            # The gateway blocks on its sources, so it must not run on the event loop.
            result = await run_sync(gateway.call, subject, params.name, params.arguments or {})
        except ToolDeniedError as denied:
            return _denial(denied.code)
        except Exception:
            return _denial(DenialCode.UNAVAILABLE.value)
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=result.content)],
            structured_content=json.loads(result.content),
        )

    server: Server[Any] = Server(
        "careevidence", version="1", on_list_tools=list_tools, on_call_tool=call_tool
    )
    # The default tracing writes the tool name sent by the model into spans, without redaction.
    server.middleware.clear()
    return server


def _actor_id(context: ServerRequestContext[Any]) -> str:
    """Read the caller from the request that is being answered, never from the message."""
    user = None if context.request is None else context.request.scope.get("user")
    if not isinstance(user, AuthenticatedUser) or user.access_token.subject is None:
        raise ToolDeniedError(DenialCode.TOOL_NOT_ALLOWED)
    return user.access_token.subject


def _published(definition: ToolDefinition) -> types.Tool:
    return types.Tool(
        name=definition.name,
        description=definition.description,
        input_schema=definition.input_schema,
        output_schema=definition.output_schema,
        annotations=types.ToolAnnotations(read_only_hint=True, open_world_hint=False),
    )


def _denial(code: str) -> types.CallToolResult:
    text = json.dumps({"code": code})
    return types.CallToolResult(content=[types.TextContent(type="text", text=text)], is_error=True)
