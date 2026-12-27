import unittest
from blogbot.sources import guides


class StyleTest(unittest.TestCase):
    def test_rotate_per_label(self):
        h = {"posts": []}
        self.assertEqual(guides.pick_style(h, "주식시장 기본 상식")["id"], "explain")
        h["posts"].append({"type": "guide", "label": "주식시장 기본 상식", "style": "explain"})
        self.assertEqual(guides.pick_style(h, "주식시장 기본 상식")["id"], "case")
        h["posts"].append({"type": "guide", "label": "주식시장 기본 상식", "style": "case"})
        self.assertEqual(guides.pick_style(h, "주식시장 기본 상식")["id"], "myth")
        h["posts"].append({"type": "guide", "label": "주식시장 기본 상식", "style": "myth"})
        self.assertEqual(guides.pick_style(h, "주식시장 기본 상식")["id"], "explain")
        # 다른 분류는 따로 돌아요
        self.assertEqual(guides.pick_style(h, "쉽게 이해하는 차트")["id"], "explain")

    def test_prompt_has_three_parts_and_style(self):
        item = {"id": "guide:x", "type": "guide", "topic": {"id": "x", "title": "주제", "facts": ["사실"]}}
        m = guides.build_material(item, {"posts": []})
        system, user = guides.prompt(m)
        for w in ("개념 설명", "따라 해 보는 방법", "지금 알아야 하는 이유"):
            self.assertIn(w, system)
        self.assertIn("설명형", user)


if __name__ == "__main__":
    unittest.main()
