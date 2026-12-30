import datetime as dt
import json
import os
import unittest

from blogbot import main

KST = main.KST
with open(os.path.join(main.BASE, "config.json"), encoding="utf-8") as _f:
    CFG = json.load(_f)


def at(day, hour):
    return dt.datetime.fromisoformat(day).replace(hour=hour, tzinfo=KST)


def simulate(history, start, days):
    """매일 08시·22시 실행을 흉내 내서 (만든 날, 올릴 날, 분류) 목록을 돌려줘요."""
    made = []
    d = dt.date.fromisoformat(start)
    for _ in range(days):
        for h in (8, 22):
            for sl in main.pending_slots(CFG, history, at(d.isoformat(), h)):
                history["posts"].append({"slot": sl["key"], "status": "draft"})
                made.append((d.isoformat(), sl["for_date"], sl["label"]))
        d += dt.timedelta(days=1)
    return made


class ScheduleTest(unittest.TestCase):
    def test_this_week_transition(self):
        # 12-30 바꿀 때의 기록: 수요일 글과 다음 월요일 글은 이미 있었어요
        history = {"posts": [{"slot": "2026-12-30:주식시장 기본 상식", "status": "draft"},
                             {"slot": "2027-01-04:주식시장 기본 상식", "status": "draft"}]}
        made = simulate(history, "2026-12-30", 8)
        self.assertEqual(made, [
            ("2026-12-30", "2026-12-31", "쉽게 이해하는 차트"),
            ("2026-12-31", "2027-01-01", "쉽게 이해하는 차트"),
            ("2027-01-01", "2027-01-02", "주간 어닝 일정"),       # 신정에도 만들어요
            ("2027-01-04", "2027-01-05", "주식시장 기본 상식"),   # 1/4 월요일 글은 이미 있어요
            ("2027-01-05", "2027-01-06", "주식시장 기본 상식"),
            ("2027-01-06", "2027-01-07", "쉽게 이해하는 차트"),
        ])

    def test_full_week_publishes_mon_to_sat(self):
        made = simulate({"posts": []}, "2027-01-11", 7)   # 월요일부터 한 주
        pub = sorted((dt.date.fromisoformat(f).weekday(), lab) for _, f, lab in made)
        self.assertEqual(pub, [(0, "주식시장 기본 상식"), (1, "주식시장 기본 상식"), (2, "주식시장 기본 상식"),
                               (3, "쉽게 이해하는 차트"), (4, "쉽게 이해하는 차트"), (5, "주간 어닝 일정")])

    def test_late_run_after_midnight_catches_up(self):
        # 수요일 밤 실행이 목요일 새벽 3시로 밀려도 목요일 차트 글을 만들어요
        made = [s["key"] for s in main.pending_slots(CFG, {"posts": []}, at("2027-01-07", 3))]
        self.assertIn("2027-01-07:쉽게 이해하는 차트", made)


if __name__ == "__main__":
    unittest.main()
