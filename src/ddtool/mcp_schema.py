"""MCP contracts and publication validation, independent of the desktop catalog."""
from dataclasses import dataclass
from functools import partial
import re
from typing import Callable


TEXT = {"type": "string", "maxLength": 8192}
KEY = dict(TEXT, minLength=1)
BOOL = {"type": "boolean"}


def schema(fields, required=()):
    return dict(
        type="object",
        properties=fields,
        required=list(required),
        additionalProperties=False,
    )


@dataclass
class Tool:
    name: str
    description: str
    group: str
    schema: dict
    run: Callable
    sensitive: bool
    background: bool
    version: Callable
    snapshot: Callable | None = None

    def bind(self, args):
        """Freeze GUI-owned inputs at approval, before dispatch to a worker."""
        return partial(self.run, self.snapshot(args) if self.snapshot else args)

    def handler(self, args):
        return self.bind(args)()


@dataclass
class ImageContext:
    summary: dict
    png: bytes


def publication(config):
    name = config["name"]
    if len(config["params"]) > 32:
        raise ValueError("最多支持 32 个参数")
    if (
        not re.fullmatch("[a-zA-Z][a-zA-Z0-9_]{0,55}", name)
        or not config["description"].strip()
    ):
        raise ValueError("请填写英文工具名和功能描述")
    props = {}
    for param in config["params"]:
        key = param["key"]
        if not re.fullmatch("[A-Z][A-Z0-9_]{0,40}", key) or key in props:
            raise ValueError("参数名须为不重复的大写英文、数字或下划线，以字母开头")
        kind = param["kind"]
        if kind not in ("string", "integer", "boolean", "enum"):
            raise ValueError("参数类型无效")
        field = {"type": kind, "description": param.get("hint", "")}
        if kind in ("string", "enum"):
            field.update(TEXT)
        if kind == "enum":
            values = list(
                dict.fromkeys(
                    v.strip() for v in param["options"].split(",") if v.strip()
                )
            )
            if not values:
                raise ValueError("枚举至少需要一个选项")
            field["enum"] = values
        props[key] = field
    return "user_" + name, schema(props, props)
