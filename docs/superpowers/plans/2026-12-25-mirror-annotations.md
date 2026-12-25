# AI 投屏标注 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans.

**Goal:** 一次标注，桌面和 MCP 使用相同的编号、文字、位置和图片。

**Architecture:** 每个冻结帧只保存一份原图，各条记录独立更新。`group` 缺省为 `key`，`platform` 缺省为 `android`，`project` 缺省为包名。`rect` 使用相对左上角的 x,y,w,h，优先于选中控件。渲染按需进行。

**Tech Stack:** Python, PySide6, QML, MCP

---

- [x] `tests/test_annotation_sessions.py` 先验证 `store.freeze(); store.begin(.5,.3); store.save('移动',0); store.complete()` 的冻结帧、组删除、撤销、项目、iPhone 不采集控件，再改 `src/ddtool/annotations.py`。
- [x] `src/ddtool/annotation_render.py`：先验证原图不变、短文字避让、长文字扩展和局部图，再实现 `render(image, rows)` 与 `crop(image, row)`。
- [x] `src/ddtool/qml/MirrorPage.qml`、`MirrorFloat.qml`、`AnnotationEditor.qml`：接入双平台输入、冻结、框选、草稿操作；在 `AnnotationList.qml` 中按组预览、修改、复制和导出。离屏模拟右键和回车。
- [x] `src/ddtool/mcp_tools.py`、`mcp_transport.py`：验证过滤和图文响应，接入 `get_annotation_context`，旧图像调用仍可取原图。更新 `README.md`。
- [x] 运行 `QT_QPA_PLATFORM=offscreen PYTHONPATH=src .venv/bin/python -m unittest discover -s tests` 验证回归，检查导出样图。
- [ ] 真机另测旋转、断连和触控。
