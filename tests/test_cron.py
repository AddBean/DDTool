from __future__ import annotations

import unittest
from datetime import datetime

from ddtool import cron


class CronTests(unittest.TestCase):
    def test_next_runs_for_common_shapes(self) -> None:
        start = datetime(2026, 12, 21, 10, 14, 30)  # Monday
        self.assertEqual(cron.next_runs("*/15 * * * *", 2, start), [datetime(2026, 12, 21, 10, 15), datetime(2026, 12, 21, 10, 30)])
        self.assertEqual(cron.next_runs("0 9 * * *", 1, start), [datetime(2026, 12, 22, 9, 0)])
        self.assertEqual(cron.next_runs("30 8 * * 0,6", 1, start), [datetime(2026, 12, 26, 8, 30)])
        self.assertEqual(cron.next_runs("0 0 1 * *", 1, start), [datetime(2027, 1, 1, 0, 0)])
        self.assertEqual(cron.next_runs("0 12 * * 7", 1, start), [datetime(2026, 12, 27, 12, 0)])

    def test_day_of_month_or_weekday_when_both_restricted(self) -> None:
        expression = cron.CronExpression.parse("0 9 1 * 1")
        self.assertTrue(expression.matches(datetime(2026, 12, 21, 9, 0)))  # Monday
        self.assertTrue(expression.matches(datetime(2027, 1, 1, 9, 0)))  # 1st
        self.assertFalse(expression.matches(datetime(2026, 12, 22, 9, 0)))

    def test_names_ranges_and_steps(self) -> None:
        expression = cron.CronExpression.parse("0-30/10 9-17 * jan-mar mon-fri")
        self.assertEqual(sorted(expression.minutes), [0, 10, 20, 30])
        self.assertEqual(sorted(expression.weekdays), [1, 2, 3, 4, 5])

    def test_invalid_expressions(self) -> None:
        for expression in ("", "* * * *", "60 * * * *", "*/0 * * * *", "a * * * *", "5-1 * * * *"):
            with self.assertRaises(ValueError):
                cron.validate(expression)

    def test_describe(self) -> None:
        self.assertEqual(cron.describe("*/5 * * * *"), "每 5 分钟")
        self.assertEqual(cron.describe("0 9 * * *"), "每天 09:00")
        self.assertEqual(cron.describe("30 8 * * 1,5"), "每周一、周五 08:30")
        self.assertEqual(cron.describe("0 0 1 * *"), "每月 1 日 00:00")
        self.assertEqual(cron.describe("0 9 1-7 * *"), "Cron：0 9 1-7 * *")


if __name__ == "__main__":
    unittest.main()
