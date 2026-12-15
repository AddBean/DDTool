# 全局热键与手机快捷截屏

## 目标

1. 快捷操作与内置工具可在「操作详情」绑定全局快捷键，后台也能触发。
2. 手机工具支持一键截屏，并将 PNG 复制到系统剪贴板。

## 方案

- 在 `QuickAction` 增加可选字段 `hotkey`（规范化字符串，如 `Ctrl+Shift+S` / `Meta+Shift+1`）。
- 操作详情提供录制 / 清除；预设仅可改热键，不可改命令。
- 启动与动作变更时由 `HotkeyService` 向系统注册：Windows `RegisterHotKey`，macOS Carbon `RegisterEventHotKey`。
- 冲突（同一组合绑到两个动作，或系统拒绝）时保存失败并提示。
- 新增内置动作 `preset-phone-screenshot`（`ddtool:phone-screenshot`），手机工具页与托盘均可触发；`adb exec-out screencap -p` 取图后写入剪贴板。

## 非目标

- 不为镜像 / MCP / 网络共享单独做热键 UI（需要时也可绑同类内置动作，本期不做）。
- 不引入 QHotkey / pynput 等第三方热键库。
