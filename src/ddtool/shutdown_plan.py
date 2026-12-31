from dataclasses import dataclass
from datetime import datetime, timedelta
from math import ceil

from ddtool.cron import CronExpression


@dataclass(frozen=True)
class ShutdownPlan:
    due: float
    repeat: str
    label: str

    @classmethod
    def create(cls, mode: str, value: str, now: datetime):
        if mode == "timer":
            if not value.isdecimal() or not 1 <= int(value) <= 43200:
                raise ValueError("倒计时请输入 1–43200 分钟")
            return cls(now.timestamp() + int(value) * 60, "", f"倒计时 {value} 分钟")
        try:
            clock = datetime.strptime(value, "%H:%M")
        except ValueError:
            raise ValueError("时间请用 24 小时制，例如 23:30") from None
        if mode == "once":
            due = now.replace(hour=clock.hour, minute=clock.minute, second=0, microsecond=0)
            if due <= now:
                due += timedelta(days=1)
            return cls(due.timestamp(), "", "单次")
        rules = {"daily": ("每天", "*"), "weekdays": ("周一至周五", "1-5"),
                 "weekend": ("周末", "0,6")}
        for day, name in enumerate("一二三四五六日", 1):
            rules[str(day)] = ("每周" + name, str(day))
        if mode not in rules:
            raise ValueError("请选择关机周期")
        label, days = rules[mode]
        rule = f"{clock.minute} {clock.hour} * * {days}"
        return cls(CronExpression.parse(rule).next_after(now).timestamp(), rule, label)

    def following(self, now: datetime):
        if self.repeat:
            due = CronExpression.parse(self.repeat).next_after(now)
            if due:
                return ShutdownPlan(due.timestamp(), self.repeat, self.label)
        return None

    def countdown(self, now: datetime):
        hours, rest = divmod(max(0, ceil(self.due - now.timestamp())), 3600)
        return f"{hours:02}:{rest // 60:02}:{rest % 60:02}"
