import unittest
import xml.dom.minidom

from blogbot import real_cases


def fake_rows():
    rows = []
    price = 100.0
    for i in range(600):
        # 내렸다가(0~300) 올라가는(300~) 흐름 → 골든크로스가 한 번 생겨요
        price *= 0.998 if i < 300 else 1.004
        rows.append({"date": f"2021{(i // 28) % 12 + 1:02d}{i % 28 + 1:02d}", "name": "예시전자",
                     "o": price * 0.995, "h": price * 1.01, "l": price * 0.99, "c": price, "v": 1000 + (i % 7) * 50})
    return rows


class RealCaseTest(unittest.TestCase):
    def test_golden_cross_found_and_drawn(self):
        rows = fake_rows()
        ev = real_cases.find_events(rows, "golden_cross")
        self.assertTrue(ev)
        html, good = real_cases.figure(rows, ev[0], "golden_cross")
        self.assertTrue(good)
        svg = html[html.index("<svg"):html.index("</svg>") + 6]
        xml.dom.minidom.parseString(svg)
        self.assertIn("공공누리", html)
        self.assertIn("권유가 아니에요", html)
        self.assertNotIn("가상의 예시", html)

    def test_split_like_jump_is_skipped(self):
        rows = fake_rows()
        for r in rows[400:]:
            for k in ("o", "h", "l", "c"):
                r[k] /= 5   # 액면분할처럼 하루에 크게 바뀐 구간
        self.assertFalse(real_cases._clean(rows, 380, 420))


if __name__ == "__main__":
    unittest.main()


class SectionTest(unittest.TestCase):
    def test_success_first_with_headings(self):
        items = [{"html": "<p>b</p>", "good": False, "name": "삼성SDI", "date": "20210805"},
                 {"html": "<p>a</p>", "good": True, "name": "한국전력", "date": "20250421"}]
        h = real_cases.section(items)
        self.assertLess(h.index("성공사례 - 한국전력 25년 4월"), h.index("실패사례 - 삼성SDI 21년 8월"))
