"""Stable tray identifiers, independent of editable tool names and groups."""

from ddtool.platform import IS_WINDOWS

PHONE = {
    "mirror": ("移动开发", "smartphone"),
    "screenshot": ("快捷截屏", "maximize-2"),
    "stop-mirror": ("停止移动开发", "x"),
    "mcp": ("安装手机 MCP", "wrench"),
    "stop-mcp": ("停止 MCP 端口映射", "x"),
    "network": ("启动网络共享", "globe"),
    "stop-network": ("停止网络共享", "x"),
}
POWER = {
    "power": ("防睡眠", "shield"),
    "postpone": ("推迟锁屏", "clock"),
    "lock": ("立即锁屏", "lock"),
}
TOOLS = {**PHONE, **POWER, "search": ("快速搜索", "search")}
if IS_WINDOWS:
    TOOLS["hotspot"] = ("移动热点", "wifi")
DEFAULTS = ["mirror", "screenshot", "power", "lock"]
