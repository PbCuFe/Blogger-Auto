import json
import os
import unittest
import xml.dom.minidom

from blogbot import charts, main, render
from blogbot.sources import guides


class ChartTest(unittest.TestCase):
    def test_every_chart_topic_has_valid_figure(self):
        with open(os.path.join(main.BASE, "topics", "guides.json"), encoding="utf-8") as f:
            topics = json.load(f)["topics"]
        for t in topics:
            if t.get("label") != guides.CHART_LABEL:
                continue
            html = charts.figure_for(t["id"])
            self.assertIn("<svg", html, t["id"])
            svg = html[html.index("<svg"):html.index("</svg>") + 6]
            xml.dom.minidom.parseString(svg)   # 깨진 그림이 없는지

    def test_figure_goes_into_chart_post_only(self):
        chart = {"id": "guide:g-c-cup-handle", "type": "guide",
                 "topic": {"id": "g-c-cup-handle", "title": "컵", "facts": ["사실"], "label": guides.CHART_LABEL}}
        basic = {"id": "guide:g-x", "type": "guide", "topic": {"id": "g-x", "title": "기본", "facts": ["사실"]}}
        m1, m2 = guides.build_material(chart), guides.build_material(basic)
        post = {"title": "t", "summary": "s", "sections": [{"heading": "h", "paragraphs": ["p"]}]}
        h1 = render.to_html(post, m1, {})
        # 편집기에서 깨지지 않게 <img>(data 주소)로 들어가요
        self.assertNotIn("<svg", h1)
        self.assertLess(h1.index("data:image/svg+xml;base64,"), h1.index("<h2>"))
        import base64, re
        b64 = re.search(r"base64,([A-Za-z0-9+/=]+)", h1).group(1)
        xml.dom.minidom.parseString(base64.b64decode(b64).decode("utf-8"))
        self.assertNotIn("data:image", render.to_html(post, m2, {}))
        self.assertIn("위 그림처럼", guides.prompt(m1)[1])


if __name__ == "__main__":
    unittest.main()


class TableTest(unittest.TestCase):
    def test_table_rendered_and_numbers_allowed(self):
        from blogbot import checks
        with open(os.path.join(main.BASE, "topics", "guides.json"), encoding="utf-8") as f:
            t = [x for x in json.load(f)["topics"] if x["id"] == "g-circuit-breaker"][0]
        m = guides.build_material({"id": "guide:" + t["id"], "type": "guide", "topic": t})
        post = {"title": "t", "summary": "s", "sections": [{"heading": "h", "paragraphs": ["1단계는 7%, 3단계는 20%예요."]}]}
        html = render.to_html(post, m, {})
        self.assertIn("<table", html)
        self.assertLess(html.index("<table"), html.index("<h2>"))
        self.assertEqual(checks.unverified_numbers(post, m["text"], ()), [])
        self.assertIn("위 표처럼", guides.prompt(m)[1])
