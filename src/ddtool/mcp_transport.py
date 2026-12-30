"""Streamable HTTP on a dedicated event loop. One session pool per credential."""

import asyncio
import base64
from contextlib import AsyncExitStack
import json
import secrets
import weakref

import anyio
import uvicorn
from mcp import types
from mcp.server.lowlevel import Server, NotificationOptions
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from starlette.requests import Request
from starlette.responses import PlainTextResponse

from .mcp_schema import ImageContext


class ToolServer(Server):
    def create_initialization_options(self, **kwargs):
        return super().create_initialization_options(
            notification_options=NotificationOptions(tools_changed=True)
        )


class Transport:
    def __init__(self, bridge, tokens):
        self.loop = asyncio.get_running_loop()
        self.sessions = weakref.WeakSet()
        self.bridge = bridge
        self.streams = {}
        self.clients = {token: client for client, token in tokens.items()}
        self.managers = {
            token: self.manager(client) for client, token in tokens.items()
        }
        self.server = uvicorn.Server(
            uvicorn.Config(
                self,
                host="127.0.0.1",
                port=bridge.data["port"],
                log_config=None,
                access_log=False,
                loop="asyncio",
                http="h11",
                ws="none",
                lifespan="on",
                interface="asgi3",
                timeout_graceful_shutdown=1,
                proxy_headers=False,
            )
        )

    def manager(self, client):
        api = ToolServer("ddtool")

        @api.list_tools()
        async def listing():
            self.sessions.add(api.request_context.session)
            tools = await self.bridge.dispatch(client, None, {})
            return [
                types.Tool(name=t.name, description=t.description, inputSchema=t.schema)
                for t in tools
            ]

        def text(data):
            return types.TextContent(
                type="text",
                text=json.dumps(data, ensure_ascii=False, separators=(",", ":")),
            )

        def image(png):
            return types.ImageContent(
                type="image", mimeType="image/png", data=base64.b64encode(png).decode()
            )

        @api.call_tool(validate_input=False)
        async def call(name, arguments):
            result = await self.bridge.dispatch(client, name, arguments)
            if isinstance(result, ImageContext):
                return [text(result.summary), image(result.png)]
            return [image(result) if isinstance(result, bytes) else text(result)]

        return StreamableHTTPSessionManager(
            api, json_response=True, max_request_body_size=131072
        )

    async def notify(self):
        await asyncio.gather(
            *(s.send_tool_list_changed() for s in list(self.sessions)),
            return_exceptions=True,
        )

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan":
            async with AsyncExitStack() as stack:
                await receive()
                for manager in self.managers.values():
                    await stack.enter_async_context(manager.run())
                await send({"type": "lifespan.startup.complete"})
                await receive()
            await send({"type": "lifespan.shutdown.complete"})
            return
        headers = Request(scope).headers
        if (
            scope["path"] != "/mcp"
            or headers.get("host") != f"127.0.0.1:{self.server.config.port}"
            or "origin" in headers
        ):
            return await PlainTextResponse("Forbidden", 403)(scope, receive, send)
        auth = headers.get("authorization", "").encode()
        for token, manager in self.managers.items():
            if secrets.compare_digest(auth, ("Bearer " + token).encode()):
                client = self.clients[token]
                key = (client, headers.get("mcp-session-id"))
                if scope["method"] == "DELETE" and key in self.streams:
                    # Close the notification stream before the SDK tears down its queues.
                    cancel, done = self.streams[key]
                    cancel.cancel()
                    with anyio.move_on_after(1):
                        await done.wait()
                if scope["method"] == "GET" and key[1] and key not in self.streams:
                    streaming = False

                    async def send_stream(event):
                        nonlocal streaming
                        if event["type"] == "http.response.start":
                            streaming = event["status"] == 200
                        elif event["type"] == "http.response.body" and not event.get(
                            "more_body"
                        ):
                            streaming = False
                        await send(event)

                    with anyio.CancelScope() as cancel:
                        done = anyio.Event()
                        self.streams[key] = (cancel, done)
                        self.bridge.connections.emit(
                            sorted({k[0] for k in self.streams})
                        )
                        try:
                            await manager.handle_request(scope, receive, send_stream)
                        finally:
                            self.streams.pop(key, None)
                            self.bridge.connections.emit(
                                sorted({k[0] for k in self.streams})
                            )
                            done.set()
                    if cancel.cancel_called and streaming:
                        await send({"type": "http.response.body", "body": b""})
                    return
                return await manager.handle_request(scope, receive, send)
        await PlainTextResponse("Unauthorized", 401)(scope, receive, send)
