"""HTML을 글자로 바꾸고, 숫자를 뽑는 도우미."""
import html
import re
from html.parser import HTMLParser

NUM_RE = re.compile(r"(?<![\w.])\d[\d,]*(?:\.\d+)?")


class _TextExtractor(HTMLParser):
    BLOCK = {"p", "div", "br", "tr", "li", "h1", "h2", "h3", "h4", "h5", "h6", "table", "section"}
    SKIP = {"script", "style", "head", "title"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        elif tag in ("td", "th"):
            self.out.append(" | ")
        elif tag in self.BLOCK:
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip:
            self.skip -= 1
        elif tag in self.BLOCK:
            self.out.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)


def html_to_text(raw_html):
    p = _TextExtractor()
    p.feed(raw_html)
    text = "".join(p.out).replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"( \| )+", " | ", text)
    text = re.sub(r"\n\s*\n+", "\n", text)
    return text.strip()


def numbers_in(text):
    vals = []
    for m in NUM_RE.finditer(text or ""):
        s = m.group(0).rstrip(",").replace(",", "")
        try:
            vals.append((m.group(0), float(s)))
        except ValueError:
            pass
    return vals


def esc(s):
    return html.escape(str(s or ""), quote=True)
