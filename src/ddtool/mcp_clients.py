"""Local DDTool client entries, independent of phone-mcp."""

import json
import os
import tempfile
import socket
from pathlib import Path

from .phone_forward import JSON_MCP_TARGETS, CODEX_MCP_CONFIG


def free_port():
    with socket.socket() as sock:
        try:
            sock.bind(("127.0.0.1", 19765))
        except OSError:
            sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def address(port):
    return f"http://127.0.0.1:{port}/mcp"


CLIENTS = {t.label: t.path for t in JSON_MCP_TARGETS} | {"Codex": CODEX_MCP_CONFIG}


def write_private(path: Path, data: str):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=path.parent, delete=False
    ) as f:
        temp = Path(f.name)
        try:
            f.write(data)
            f.close()
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


def configure(client, token, install=None, *, port=19765):
    path = CLIENTS[client].resolve()
    original = path.read_text(encoding="utf-8") if path.exists() else ""
    codex = client == "Codex"
    if codex:
        import tomlkit

        doc = tomlkit.parse(original)
    else:
        doc = json.loads(original or "{}")
    key = "mcp_servers" if codex else "mcpServers"
    servers = doc.get(key, {})
    headers = {"Authorization": "Bearer " + token}
    entry = {"url": address(port), "http_headers" if codex else "headers": headers}
    if client == "Claude Code":
        entry["type"] = "http"
    old = servers.get("ddtool")
    if old is not None and old != entry:
        raise ValueError("已有不同的 ddtool 配置，请先手动检查")
    if install is None or install == (old is not None):
        return old is not None
    if install:
        if key not in doc:
            doc[key] = {}
        doc[key]["ddtool"] = entry
    else:
        del servers["ddtool"]
    data = (
        tomlkit.dumps(doc) if codex else json.dumps(doc, indent=2, ensure_ascii=False)
    )
    if path.exists() and path.read_text(encoding="utf-8") != original:
        raise ValueError("客户端配置已变更，请重试")
    write_private(path, data)
    return install
