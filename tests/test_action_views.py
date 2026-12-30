import unittest

from ddtool.action_hierarchy import ActionHierarchy
from ddtool.action_views import action_items, action_tree, shell_targets
from ddtool.quick_actions import QuickAction


class ActionViewTests(unittest.TestCase):
    def test_nested_groups_keep_order_and_empty_groups(self):
        custom = QuickAction("custom", "导出", "echo ok", menu_path="开发/工具")
        preset = QuickAction("preset-keep-awake", "防睡眠", "changed")
        hierarchy = ActionHierarchy([custom], groups=["空组"], order=["g:开发", "g:空组"])
        items = action_items([preset, custom])
        rows = action_tree(items, hierarchy)
        self.assertEqual(
            [(row["treeKey"], row["parentKey"], row["depth"]) for row in rows],
            [
                ("u:", "", 0),
                ("g:开发", "u:", 1),
                ("g:开发/工具", "g:开发", 2),
                ("a:custom", "g:开发/工具", 3),
                ("g:空组", "u:", 1),
                ("b:", "", 0),
                ("b:电源与锁屏", "b:", 1),
                ("a:preset-keep-awake", "b:电源与锁屏", 2),
            ],
        )
        self.assertEqual(rows[3]["location"], "开发/工具/导出")
        self.assertFalse(rows[-1]["direct"])
        self.assertNotIn("treeKey", items[0])

    def test_shell_targets_preserve_builtins_and_custom_labels(self):
        custom = QuickAction("x", "测试", "echo ok")
        self.assertEqual(shell_targets([custom], {"open": ("打开", "目录")}), [
            {"key": "open", "label": "打开", "detail": "目录"},
            {"key": "action:x", "label": "测试", "detail": "自定义操作"},
        ])
