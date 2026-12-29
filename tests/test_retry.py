import unittest
from unittest import mock

from blogbot import main


def post(n):
    return {"title": "제목", "summary": "요약", "sections": [{"heading": "소제목", "paragraphs": ["가" * n]}]}


class RetryTest(unittest.TestCase):
    def test_short_post_is_rewritten_longer(self):
        cfg = {"gemini_models": ["gemini-flash-lite-latest", "gemini-flash-latest"], "guides": {"min_chars": 1300}}
        material = {"type": "guide", "topic_title": "주제", "facts": ["사실"], "text": "주제\n사실",
                    "style_name": "설명형", "style_guide": "틀"}
        calls = []

        def fake(api_key, models, system, user):
            calls.append((models[0], user))
            return models[0], post(900 if len(calls) == 1 else 1500)

        with mock.patch.object(main.gemini, "generate_json", side_effect=fake):
            p, problems, model = main.write_post(cfg, material, "key")
        self.assertEqual(problems, [])
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[1][0], "gemini-flash-latest")   # 다시 쓸 땐 일반 flash 먼저
        self.assertIn("훨씬 길게", calls[1][1])

    def test_keeps_best_when_all_short(self):
        cfg = {"gemini_models": ["m"], "guides": {"min_chars": 1300}}
        material = {"type": "guide", "topic_title": "주제", "facts": ["사실"], "text": "주제\n사실"}
        sizes = iter([1000, 600, 800])
        with mock.patch.object(main.gemini, "generate_json", side_effect=lambda *a: ("m", post(next(sizes)))):
            p, problems, model = main.write_post(cfg, material, "key")
        self.assertIn("(1007자", problems[0])


if __name__ == "__main__":
    unittest.main()
