"""Stable tray identifiers, independent of editable tool names and groups."""

PHONE = {
    "mirror": ("手机镜像", "smartphone"),
    "screenshot": ("快捷截屏", "maximize-2"),
    "stop-mirror": ("停止手机镜像", "x"),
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
DEFAULTS = ["mirror", "screenshot", "power", "lock"]
