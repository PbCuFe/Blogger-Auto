import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from blogbot import checks, gemini, render  # noqa: E402
from blogbot.textutil import html_to_text  # noqa: E402

SRC = "Revenue was $65.6 billion, up 16%. EPS $3.72 compared with $3.30. Cloud revenue 1,234.5 million."


class T(unittest.TestCase):
    def post(self, text):
        return {"title": "제목", "summary": text, "sections": [{"heading": "h", "paragraphs": ["x" * 50]}]}

    def test_same_and_converted_numbers_pass(self):
        p = self.post("매출 656억 달러, 16% 증가, EPS 3.72달러(전년 3.30달러), 클라우드 12억 3,450만")
        self.assertNotIn("656", checks.unverified_numbers(p, SRC))
        self.assertNotIn("3.72", checks.unverified_numbers(p, SRC))

    def test_invented_number_fails(self):
        p = self.post("매출이 12.7% 늘었고 주가는 250달러")
        bad = checks.unverified_numbers(p, SRC)
        self.assertIn("12.7", bad)
        self.assertIn("250", bad)

    def test_small_ints_and_years_free(self):
        p = self.post("2026년 4분기, 3가지 포인트")
        self.assertEqual(checks.unverified_numbers(p, SRC), [])

    def test_banned_phrase(self):
        p = self.post("지금 매수 추천합니다 " + "가" * 2000)
        problems, _ = checks.check_post(p, SRC, min_chars=100)
        self.assertTrue(any("권유" in x for x in problems))

    def test_render_escapes(self):
        p = {"title": "t", "summary": "<script>alert(1)</script>", "sections": []}
        html = render.to_html(p, {"type": "guide"}, {})
        self.assertNotIn("<script>", html)

    def test_parse_json_fenced(self):
        self.assertEqual(gemini.parse_json('```json\n{"a": 1}\n```'), {"a": 1})

    def test_html_to_text_table(self):
        t = html_to_text("<table><tr><td>Revenue</td><td>$1,234</td></tr></table><script>x=9</script>")
        self.assertIn("Revenue | $1,234", t)
        self.assertNotIn("x=9", t)


if __name__ == "__main__":
    unittest.main()
