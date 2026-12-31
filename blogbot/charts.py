"""차트 해설 글에 넣는 예시 그림(SVG)을 만듭니다.

실제 종목 차트나 남의 그림을 쓰지 않고, 개념마다 정해 둔 모양으로 가상의 주가를 그려요.
외부 프로그램이나 인터넷 없이 파이썬만으로 그리니 무료이고 실행 시간도 거의 안 들어요.
빨간 봉은 오른 날, 파란 봉은 내린 날이에요(한국 증권 앱과 같은 색).
"""
import base64
import random
import re

from .textutil import esc

_SVG_RE = re.compile(r"<svg\b.*?</svg>", re.S)


def as_img(html):
    """글 속 SVG 그림을 <img>(data 주소)로 바꿔요. Blogger 편집기에서 글을 고쳐 저장해도 그림이 깨지지 않아요."""
    def one(m):
        svg = m.group(0)
        label = re.search(r"aria-label='([^']*)'", svg)
        alt = label.group(1) if label else "예시 차트"
        b64 = base64.b64encode(svg.encode("utf-8")).decode("ascii")
        return (f"<img src=\"data:image/svg+xml;base64,{b64}\" alt=\"{alt}\" "
                f"style=\"width:100%;max-width:{W}px;height:auto;display:block;margin:0 auto\">")
    return _SVG_RE.sub(one, html)

W, H = 640, 380
PX0, PX1 = 46, 624          # 그림 가로 범위
PY0, PY1 = 24, 250          # 주가 영역
VY0, VY1 = 272, 340         # 거래량 영역
UP, DOWN = "#d1242f", "#0969da"
INK, MUTED, ACC = "#1f2328", "#57606a", "#bf8700"


# ---------------------------------------------------------------- 가상 주가 만들기
def _series(keys, n=90, seed=1, noise=0.012):
    """keys: [(t, 가격) 또는 (t, 가격, 흔들림)] t는 0~1. 직선으로 잇고 조금씩 흔들어요."""
    rnd = random.Random(seed)
    closes = []
    for i in range(n):
        t = i / (n - 1)
        for j in range(len(keys) - 1):
            a, b = keys[j], keys[j + 1]
            if a[0] <= t <= b[0]:
                f = 0 if b[0] == a[0] else (t - a[0]) / (b[0] - a[0])
                base = a[1] + (b[1] - a[1]) * f
                vol = a[2] if len(a) > 2 else noise
                break
        else:
            base, vol = keys[-1][1], noise
        closes.append(base * (1 + rnd.uniform(-vol, vol)))
    bars = []
    prev = closes[0]
    for i, c in enumerate(closes):
        o = prev
        span = abs(c - o) + c * rnd.uniform(0.003, 0.012)
        hi = max(o, c) + span * rnd.uniform(0.1, 0.5)
        lo = min(o, c) - span * rnd.uniform(0.1, 0.5)
        bars.append({"o": o, "h": hi, "l": lo, "c": c})
        prev = c
    return bars


def _volume(bars, keys=None, seed=2, spikes=()):
    rnd = random.Random(seed)
    n = len(bars)
    out = []
    for i, b in enumerate(bars):
        t = i / (n - 1)
        lvl = 1.0
        if keys:
            for j in range(len(keys) - 1):
                if keys[j][0] <= t <= keys[j + 1][0]:
                    f = (t - keys[j][0]) / max(1e-9, keys[j + 1][0] - keys[j][0])
                    lvl = keys[j][1] + (keys[j + 1][1] - keys[j][1]) * f
                    break
        v = lvl * rnd.uniform(0.6, 1.2) * (1.15 if b["c"] >= b["o"] else 0.9)
        out.append(v)
    for t, mult in spikes:
        i = round(t * (n - 1))
        for k in (i - 1, i, i + 1):
            if 0 <= k < n:
                out[k] *= mult if k == i else 1 + (mult - 1) * 0.35
    return out


def _ma(bars, p):
    cl = [b["c"] for b in bars]
    pre = [cl[0]] * p
    full = pre + cl
    return [sum(full[i + 1:i + 1 + p]) / p for i in range(len(cl))]


# ---------------------------------------------------------------- 그리기
class _Canvas:
    def __init__(self, bars, vols, title):
        self.bars, self.vols, self.title = bars, vols, title
        lo = min(b["l"] for b in bars)
        hi = max(b["h"] for b in bars)
        pad = (hi - lo) * 0.12
        self.lo, self.hi = lo - pad, hi + pad
        self.n = len(bars)
        self.out = []

    def x(self, t):
        return PX0 + (PX1 - PX0) * t

    def xi(self, i):
        return self.x((i + 0.5) / self.n)

    def y(self, price):
        return PY1 - (price - self.lo) / (self.hi - self.lo) * (PY1 - PY0)

    def price_at(self, t):
        i = min(self.n - 1, max(0, round(t * (self.n - 1))))
        return self.bars[i]["c"]

    def draw_base(self):
        o = self.out
        o.append(f"<rect x='0' y='0' width='{W}' height='{H}' fill='#ffffff'/>")
        for k in range(5):
            yy = PY0 + (PY1 - PY0) * k / 4
            o.append(f"<line x1='{PX0}' y1='{yy:.1f}' x2='{PX1}' y2='{yy:.1f}' stroke='#eaeef2'/>")
        o.append(f"<line x1='{PX0}' y1='{VY1}' x2='{PX1}' y2='{VY1}' stroke='#d0d7de'/>")
        o.append(f"<text x='{PX0}' y='16' font-size='13' fill='{INK}' font-weight='bold'>{esc(self.title)}</text>")
        o.append(f"<text x='{PX1}' y='16' font-size='11' fill='{MUTED}' text-anchor='end'>가상의 예시 차트</text>")
        o.append(f"<text x='{PX0 - 6}' y='{(PY0 + PY1) / 2:.0f}' font-size='11' fill='{MUTED}' text-anchor='middle' "
                 f"transform='rotate(-90 {PX0 - 30} {(PY0 + PY1) / 2:.0f})'>주가</text>")
        o.append(f"<text x='{PX0 - 4}' y='{VY1 - 4}' font-size='11' fill='{MUTED}' text-anchor='end'>거래량</text>")
        o.append(f"<text x='{PX1}' y='{H - 18}' font-size='11' fill='{MUTED}' text-anchor='end'>시간 →</text>")

    def draw_candles(self):
        w = (PX1 - PX0) / self.n * 0.62
        vmax = max(self.vols)
        for i, b in enumerate(self.bars):
            col = UP if b["c"] >= b["o"] else DOWN
            cx = self.xi(i)
            self.out.append(f"<line x1='{cx:.1f}' y1='{self.y(b['h']):.1f}' x2='{cx:.1f}' y2='{self.y(b['l']):.1f}' stroke='{col}'/>")
            top, bot = self.y(max(b["o"], b["c"])), self.y(min(b["o"], b["c"]))
            self.out.append(f"<rect x='{cx - w / 2:.1f}' y='{top:.1f}' width='{w:.1f}' height='{max(1, bot - top):.1f}' fill='{col}'/>")
            vh = (VY1 - VY0) * self.vols[i] / vmax
            self.out.append(f"<rect x='{cx - w / 2:.1f}' y='{VY1 - vh:.1f}' width='{w:.1f}' height='{vh:.1f}' fill='{col}' opacity='0.45'/>")

    def line(self, values, color, label, dash=False, width=2):
        pts = " ".join(f"{self.xi(i):.1f},{self.y(v):.1f}" for i, v in enumerate(values))
        d = " stroke-dasharray='6 4'" if dash else ""
        self.out.append(f"<polyline points='{pts}' fill='none' stroke='{color}' stroke-width='{width}'{d}/>")
        k = getattr(self, "_legend", 0)
        self._legend = k + 1
        ly = PY0 + 14 + k * 16
        self.out.append(f"<line x1='{PX0 + 6}' y1='{ly - 4}' x2='{PX0 + 30}' y2='{ly - 4}' stroke='{color}' stroke-width='{width}'{d}/>"
                        f"<text x='{PX0 + 36}' y='{ly}' font-size='12' fill='{color}' font-weight='bold'>{esc(label)}</text>")

    def hline(self, price, t0, t1, text, color=ACC):
        y = self.y(price)
        self.out.append(f"<line x1='{self.x(t0):.1f}' y1='{y:.1f}' x2='{self.x(t1):.1f}' y2='{y:.1f}' stroke='{color}' stroke-width='1.6' stroke-dasharray='6 4'/>")
        self.out.append(f"<text x='{self.x(t0):.1f}' y='{y - 5:.1f}' font-size='12' fill='{color}' font-weight='bold'>{esc(text)}</text>")

    def seg(self, t0, p0, t1, p1, text, color=ACC):
        self.out.append(f"<line x1='{self.x(t0):.1f}' y1='{self.y(p0):.1f}' x2='{self.x(t1):.1f}' y2='{self.y(p1):.1f}' stroke='{color}' stroke-width='1.8'/>")
        if text:
            self.out.append(f"<text x='{self.x(t1):.1f}' y='{self.y(p1) - 6:.1f}' font-size='12' fill='{color}' font-weight='bold' text-anchor='end'>{esc(text)}</text>")

    def note(self, t, text, where="above", dy=28, color=INK):
        """t 지점 봉을 가리키는 글씨."""
        i = min(self.n - 1, max(0, round(t * (self.n - 1))))
        b = self.bars[i]
        cx = self.xi(i)
        if where == "above":
            y0 = self.y(b["h"]) - 4
            y1 = max(PY0 + 12, y0 - dy)
        else:
            y0 = self.y(b["l"]) + 4
            y1 = min(PY1 + 8, y0 + dy)
        anchor = "middle"
        if cx < PX0 + 70:
            anchor = "start"
        elif cx > PX1 - 70:
            anchor = "end"
        self.out.append(f"<line x1='{cx:.1f}' y1='{y0:.1f}' x2='{cx:.1f}' y2='{y1 + (4 if where == 'above' else -4):.1f}' stroke='{color}' stroke-width='1'/>")
        ty = y1 - 2 if where == "above" else y1 + 12
        self.out.append(f"<text x='{cx:.1f}' y='{ty:.1f}' font-size='12' fill='{color}' text-anchor='{anchor}' font-weight='bold'>{esc(text)}</text>")

    def span(self, t0, t1, text, color="#8250df"):
        """위쪽에 구간 괄호."""
        y = PY0 + 4
        self.out.append(f"<path d='M{self.x(t0):.1f} {y + 6} V{y} H{self.x(t1):.1f} V{y + 6}' fill='none' stroke='{color}' stroke-width='1.4'/>")
        self.out.append(f"<text x='{(self.x(t0) + self.x(t1)) / 2:.1f}' y='{y + 18}' font-size='12' fill='{color}' text-anchor='middle' font-weight='bold'>{esc(text)}</text>")

    def vnote(self, t, text, color=ACC):
        i = min(self.n - 1, max(0, round(t * (self.n - 1))))
        cx = self.xi(i)
        anchor = "end" if cx > PX1 - 90 else ("start" if cx < PX0 + 90 else "middle")
        self.out.append(f"<text x='{cx:.1f}' y='{VY0 - 4}' font-size='11' fill='{color}' text-anchor='{anchor}' font-weight='bold'>{esc(text)}</text>")

    def svg(self, caption):
        body = "".join(self.out)
        return (f"<figure style='margin:18px 0;text-align:center'>"
                f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 {W} {H}' width='100%' style='max-width:{W}px;height:auto' "
                f"role='img' aria-label='{esc(caption)}' font-family='Malgun Gothic, Apple SD Gothic Neo, Noto Sans KR, NanumGothic, sans-serif'>{body}</svg>"
                f"<figcaption style='font-size:13px;color:{MUTED};margin-top:6px'>{esc(caption)}"
                f"<br>※ 이해를 돕기 위해 직접 그린 가상의 예시예요. 실제 종목의 차트가 아니에요.</figcaption></figure>")


# ---------------------------------------------------------------- 개념별 모양
def _cup(depth=0.3, handle=True, seed=3):
    top = 100
    bottom = top * (1 - depth)
    keys = [(0, 72), (0.16, top, 0.01), (0.3, bottom + (top - bottom) * 0.35), (0.42, bottom, 0.012),
            (0.55, bottom + (top - bottom) * 0.45), (0.68, top * 0.985, 0.008)]
    if handle:
        keys += [(0.76, top * 0.93, 0.005), (0.84, top * 0.975, 0.004), (0.88, top * 1.005, 0.006), (1.0, top * 1.12)]
    else:
        keys += [(0.76, top * 1.01, 0.006), (1.0, top * 1.12)]
    return keys


def _fig(spec):
    bars = _series(spec["keys"], seed=spec.get("seed", 7), noise=spec.get("noise", 0.012))
    vols = _volume(bars, spec.get("vkeys"), seed=spec.get("seed", 7) + 1, spikes=spec.get("spikes", ()))
    c = _Canvas(bars, vols, spec["title"])
    c.draw_base()
    c.draw_candles()
    lines = []
    for m in spec.get("mas", []):
        vals = _ma(bars, m[0])
        lines.append(vals)
        c.line(vals, m[1], m[2], dash=m[3] if len(m) > 3 else False)
    for keys, color, label in spec.get("compare", []):
        other = [b["c"] for b in _series(keys, seed=spec.get("seed", 7) + 5, noise=0.006)]
        k = bars[0]["c"] / other[0]   # 같은 출발점에서 비교
        other = [v * k for v in other]
        c.line(other, color, label, dash=True)
    if spec.get("cross_note") and len(lines) >= 2:
        a, b = lines[0], lines[1]
        for i in range(len(a) // 3, len(a)):
            if a[i - 1] <= b[i - 1] and a[i] > b[i]:
                c.note(i / (len(a) - 1), spec["cross_note"], "above", dy=40)
                break
    for f in spec.get("draw", []):
        f(c)
    return c.svg(spec["caption"])


def _pivot(c, t0=0.68, t1=1.0, text="매수 지점(피벗)"):
    p = max(b["h"] for b in c.bars[round(0.74 * (c.n - 1)):round(0.86 * (c.n - 1))])
    c.hline(p, t0, t1, text)


SPECS = {}


def _add(ids, **spec):
    for i in ids.split():
        SPECS[i] = spec


_add("g-c-cup-handle g-c-pivot g-c-symmetry g-c-base-checklist",
     title="컵앤핸들(손잡이 달린 컵) 예시", keys=_cup(0.3), vkeys=[(0, 1), (0.42, 0.9), (0.76, 0.55), (0.86, 0.5), (1, 1)],
     spikes=[(0.9, 2.8)], caption="둥근 컵 모양으로 쉬었다가, 오른쪽 위에서 작은 손잡이를 만든 뒤 거래량과 함께 위로 뚫고 나가는 모습",
     draw=[lambda c: c.span(0.16, 0.68, "컵"), lambda c: c.span(0.7, 0.86, "손잡이", "#1a7f37"), _pivot,
           lambda c: c.vnote(0.9, "돌파하는 날 거래량 증가")])
_add("g-c-handle-traits",
     title="좋은 손잡이의 모습", keys=_cup(0.3), vkeys=[(0, 1), (0.7, 0.8), (0.78, 0.4), (0.86, 0.4), (1, 1)],
     spikes=[(0.9, 2.6)], caption="손잡이가 컵 위쪽 절반에서 짧고 얕게 생기고, 그동안 거래량이 줄어드는 모습",
     draw=[lambda c: c.span(0.7, 0.86, "얕고 짧은 손잡이", "#1a7f37"), _pivot,
           lambda c: c.vnote(0.8, "손잡이 동안 거래량 줄어듦", "#1a7f37")])
_add("g-c-deep-cup",
     title="너무 깊은 컵 예시", keys=_cup(0.55, seed=4), seed=11,
     caption="고점에서 너무 많이 빠진 컵은 다시 올라오는 길에 팔려는 사람이 많아 힘이 빠지기 쉬워요",
     draw=[lambda c: c.span(0.16, 0.68, "컵"), lambda c: c.note(0.42, "너무 깊은 하락", "below")])
_add("g-c-double-bottom",
     title="이중바닥(W자) 예시", seed=12,
     keys=[(0, 75), (0.14, 100, 0.01), (0.3, 80), (0.42, 92), (0.56, 78.5), (0.7, 94), (0.8, 96), (1, 110)],
     spikes=[(0.84, 2.6)], caption="두 번 바닥을 찍어 W자를 만들고, 두 번째 바닥이 첫 바닥보다 조금 아래까지 내려간 뒤 올라가는 모습",
     draw=[lambda c: c.note(0.3, "첫 바닥", "below"), lambda c: c.note(0.56, "두 번째 바닥", "below"),
           lambda c: c.hline(c.price_at(0.42) * 1.01, 0.42, 1.0, "가운데 고점 = 매수 지점")])
_add("g-c-double-bottom-handle",
     title="손잡이 달린 이중바닥 예시", seed=13,
     keys=[(0, 75), (0.12, 100, 0.01), (0.27, 80), (0.38, 92), (0.5, 78.5), (0.64, 97), (0.72, 92, 0.005), (0.8, 96.5, 0.004),
           (0.86, 98), (1, 110)], spikes=[(0.88, 2.6)],
     caption="W자 이중바닥의 오른쪽 위에 작은 손잡이가 붙은 모습",
     draw=[lambda c: c.span(0.12, 0.64, "W자 이중바닥"), lambda c: c.span(0.66, 0.82, "손잡이", "#1a7f37"),
           lambda c: c.hline(c.price_at(0.8) * 1.02, 0.66, 1.0, "매수 지점")])
_add("g-c-flat-base g-c-breakout-volume",
     title="플랫 베이스(평평한 바닥)와 돌파", seed=14,
     keys=[(0, 70), (0.3, 100, 0.01), (0.36, 93, 0.006), (0.5, 99, 0.006), (0.62, 92, 0.006), (0.76, 99, 0.006), (0.84, 101), (1, 112)],
     vkeys=[(0, 1), (0.3, 0.8), (0.8, 0.5), (1, 1)], spikes=[(0.85, 3.0)],
     caption="좁은 폭에서 옆으로 쉬다가, 거래량이 크게 늘면서 위쪽 선을 뚫는 모습",
     draw=[lambda c: c.span(0.32, 0.8, "좁은 폭에서 쉬는 구간"), lambda c: c.hline(101, 0.32, 1.0, "위쪽 선(매수 지점)"),
           lambda c: c.vnote(0.85, "돌파하는 날 거래량 크게 늘어남")])
_add("g-c-ascending-base",
     title="상승 베이스 예시", seed=15,
     keys=[(0, 70), (0.12, 84), (0.22, 76), (0.36, 92), (0.46, 84), (0.6, 100), (0.7, 91), (0.82, 104), (1, 116)],
     caption="세 번 쉬어 가는데, 쉴 때마다 낮은 곳이 이전보다 높아지는 모습",
     draw=[lambda c: c.note(0.22, "1", "below"), lambda c: c.note(0.46, "2", "below"), lambda c: c.note(0.7, "3", "below"),
           lambda c: c.seg(0.22, c.price_at(0.22) * 0.98, 0.7, c.price_at(0.7) * 0.98, "낮은 곳이 점점 높아짐")])
_add("g-c-base-on-base",
     title="베이스 위의 베이스", seed=16,
     keys=[(0, 70), (0.12, 90), (0.2, 82, 0.008), (0.34, 89, 0.008), (0.42, 92), (0.5, 98, 0.006), (0.62, 93, 0.006), (0.76, 99, 0.006),
           (0.82, 100), (1, 112)],
     caption="첫 번째로 쉰 자리 바로 위에서 한 번 더 쉬었다가 올라가는 모습",
     draw=[lambda c: c.span(0.12, 0.38, "첫 번째 쉼"), lambda c: c.span(0.46, 0.8, "두 번째 쉼", "#1a7f37")])
_add("g-c-high-tight-flag",
     title="하이 타이트 플래그 예시", seed=17,
     keys=[(0, 40, 0.01), (0.12, 42), (0.52, 98, 0.015), (0.6, 90, 0.006), (0.72, 92, 0.005), (0.8, 97, 0.005), (1, 120)],
     vkeys=[(0, 0.6), (0.5, 1.6), (0.58, 0.8), (0.8, 0.5), (1, 1.2)], spikes=[(0.82, 2.5)],
     caption="아주 짧은 기간에 크게 오른 뒤, 조금만 쉬면서 깃발처럼 좁게 옆으로 가는 모습",
     draw=[lambda c: c.seg(0.12, c.price_at(0.12), 0.52, c.price_at(0.52), "짧은 기간 큰 상승"),
           lambda c: c.span(0.54, 0.8, "좁은 깃발", "#1a7f37")])
_add("g-c-pullback-retest",
     title="돌파 뒤 되돌림 예시", seed=18,
     keys=[(0, 75), (0.3, 100, 0.01), (0.5, 94, 0.006), (0.6, 100.5), (0.7, 108), (0.8, 101.5, 0.006), (1, 116)],
     spikes=[(0.6, 2.6)], caption="위쪽 선을 뚫고 오른 뒤 다시 그 선 근처까지 내려왔다가 다시 오르는 모습",
     draw=[lambda c: c.hline(100.5, 0.3, 1.0, "돌파했던 선"), lambda c: c.note(0.8, "되돌림", "below")])
_add("g-c-shakeout",
     title="쉐이크아웃 예시", seed=19,
     keys=[(0, 75), (0.2, 100), (0.38, 88), (0.5, 96), (0.62, 85), (0.7, 95), (0.8, 99), (1, 110)],
     caption="앞선 낮은 곳 아래로 잠깐 빠져 겁먹은 사람들이 판 뒤, 다시 빠르게 올라오는 모습",
     draw=[lambda c: c.hline(c.price_at(0.38), 0.3, 0.75, "앞선 낮은 곳", "#57606a"),
           lambda c: c.note(0.62, "잠깐 아래로 빠짐", "below")])
_add("g-c-early-entry",
     title="이른 매수 지점 예시", keys=_cup(0.3), seed=20,
     caption="정석 매수 지점보다 먼저, 컵 오른쪽을 올라오다 잠깐 쉬는 자리를 찾는 모습",
     draw=[lambda c: c.span(0.16, 0.68, "컵"), _pivot, lambda c: c.note(0.6, "이른 매수 지점 후보", "below")])
_add("g-c-breakaway-gap",
     title="브레이크어웨이 갭 예시", seed=21,
     keys=[(0, 80), (0.3, 96, 0.008), (0.6, 97, 0.008), (0.62, 99), (0.63, 109), (1, 118)],
     vkeys=[(0, 1), (0.6, 0.6), (1, 1.1)], spikes=[(0.63, 3.0)],
     caption="쉬던 구간 위로 하루 만에 가격이 뛰어서 빈칸(갭)을 남기고 출발하는 모습",
     draw=[lambda c: c.note(0.63, "갭(빈칸)", "below"), lambda c: c.vnote(0.63, "거래량 크게 늘어남")])
_add("g-c-daily-weekly",
     title="일봉과 주봉 비교", seed=22,
     keys=[(0, 70), (0.25, 90, 0.02), (0.4, 84, 0.02), (0.65, 100, 0.02), (0.75, 95, 0.02), (1, 112)],
     mas=[(5, "#8250df", "주봉처럼 묶어 본 흐름")], caption="하루 단위(일봉)는 들쭉날쭉해도, 일주일 단위로 묶으면 큰 흐름이 더 잘 보여요")
_add("g-c-10week g-c-50day",
     title="이동평균선을 따라 오르는 예시", seed=23,
     keys=[(0, 60), (0.3, 80), (0.4, 76), (0.6, 92), (0.7, 88), (1, 110)],
     mas=[(14, "#bf8700", "이동평균선")],
     caption="상승 중인 주식이 쉬어 갈 때 이동평균선 근처에서 받쳐지는 모습",
     draw=[lambda c: c.note(0.4, "선 근처에서 받침", "below"), lambda c: c.note(0.7, "다시 받침", "below")])
_add("g-c-200day",
     title="골든크로스와 데드크로스 예시", seed=24,
     keys=[(0, 100), (0.35, 72), (0.5, 78), (1, 112)], n=90,
     mas=[(10, "#bf8700", "짧은 이동평균선(예: 50일선)"), (30, "#8250df", "긴 이동평균선(예: 200일선)", True)],
     cross_note="골든크로스",
     caption="짧은 선이 긴 선을 위로 뚫으면 골든크로스, 아래로 뚫으면 데드크로스라고 불러요")
_add("g-c-three-weeks-tight g-c-tight-action",
     title="좁게 움직이는 구간 예시", seed=25,
     keys=[(0, 70), (0.4, 95, 0.012), (0.5, 100, 0.012), (0.62, 99, 0.002), (0.82, 99.5, 0.002), (0.86, 101), (1, 112)],
     vkeys=[(0, 1), (0.55, 0.7), (0.82, 0.35), (1, 1)], spikes=[(0.88, 2.6)],
     caption="오른 뒤 몇 주 동안 거의 같은 가격에서 좁게 움직이다가 다시 출발하는 모습",
     draw=[lambda c: c.span(0.6, 0.84, "아주 좁은 움직임"), lambda c: c.vnote(0.72, "거래량도 조용함", "#1a7f37")])
_add("g-c-volume-dryup g-c-accumulation",
     title="거래량으로 보는 수요 예시", seed=26,
     keys=[(0, 70), (0.25, 100), (0.45, 86), (0.7, 98, 0.006), (0.8, 99), (1, 112)],
     vkeys=[(0, 1), (0.25, 1.2), (0.45, 0.9), (0.75, 0.35), (1, 1.2)], spikes=[(0.84, 2.8)],
     caption="쉬는 동안 거래량이 말라 가다가(파는 사람이 줄어듦), 오를 때 거래량이 크게 붙는 모습",
     draw=[lambda c: c.vnote(0.7, "거래량 마름", "#1a7f37"), lambda c: c.vnote(0.86, "오를 때 거래량 증가")])
_add("g-c-base-count",
     title="몇 번째 바닥인가", seed=27,
     keys=[(0, 40), (0.1, 52), (0.16, 48, 0.005), (0.24, 60), (0.32, 55, 0.005), (0.46, 74), (0.54, 68, 0.005), (0.7, 90),
           (0.8, 82, 0.005), (1, 104)],
     caption="오르는 동안 쉬어 간 자리를 차례로 세어 보면, 뒤로 갈수록 실패하기 쉬워요",
     draw=[lambda c: c.note(0.16, "1번째", "below"), lambda c: c.note(0.32, "2번째", "below"),
           lambda c: c.note(0.54, "3번째", "below"), lambda c: c.note(0.8, "4번째", "below")])
_add("g-c-follow-through",
     title="팔로스루 데이 예시(시장 지수)", seed=28,
     keys=[(0, 100), (0.45, 78), (0.5, 76), (0.55, 79, 0.004), (0.62, 80, 0.004), (0.64, 84), (1, 98)],
     vkeys=[(0, 1), (0.6, 0.9), (1, 1)], spikes=[(0.64, 2.4)],
     caption="지수가 크게 빠진 뒤 반등을 시작하고, 며칠 뒤 거래량이 늘며 크게 오르는 날이 나오는 모습",
     draw=[lambda c: c.note(0.5, "반등 시작", "below"), lambda c: c.note(0.64, "팔로스루 데이", "above")])
_add("g-c-distribution-days g-c-market-direction",
     title="분산일이 쌓이는 예시(시장 지수)", seed=29,
     keys=[(0, 80), (0.5, 100), (0.62, 101, 0.01), (0.75, 99, 0.012), (1, 86)],
     spikes=[(0.56, 2.0), (0.64, 2.2), (0.7, 2.1), (0.76, 2.3)],
     caption="지수가 높은 곳에서 거래량이 늘며 내리는 날(분산일)이 여러 번 쌓인 뒤 흐름이 꺾이는 모습",
     draw=[lambda c: c.span(0.54, 0.78, "분산일이 쌓이는 구간", "#cf222e")])
_add("g-c-failed-breakout g-c-cut-loss",
     title="실패한 돌파 예시", seed=30,
     keys=[(0, 75), (0.3, 100, 0.01), (0.55, 95, 0.006), (0.62, 101), (0.68, 104), (0.78, 96), (1, 86)],
     spikes=[(0.62, 1.4)],
     caption="위쪽 선을 뚫었지만 힘이 약해 다시 선 아래로 내려오는 모습. 미리 정한 손절 기준을 지키는 게 중요해요",
     draw=[lambda c: c.hline(101, 0.3, 1.0, "돌파했던 선"), lambda c: c.hline(93, 0.5, 1.0, "미리 정한 손절 기준", "#cf222e"),
           lambda c: c.note(0.95, "선 아래로 다시 내려옴", "below", dy=20)])
_add("g-c-take-profit g-c-climax-top",
     title="급하게 오르는 막바지 예시", seed=31,
     keys=[(0, 60), (0.4, 80), (0.7, 100), (0.84, 130, 0.02), (0.88, 128), (1, 108)],
     vkeys=[(0, 0.8), (0.7, 1), (0.86, 2.0), (1, 1.3)],
     caption="한참 오른 뒤 갑자기 더 가파르게 오르고 거래량이 몰리다가 꺾이는 모습",
     draw=[lambda c: c.note(0.85, "가장 가파른 상승", "above"), lambda c: c.vnote(0.86, "거래량 몰림")])
_add("g-c-relative-strength g-c-group-leaders g-c-sympathy",
     title="강한 주식과 시장 비교", seed=32,
     keys=[(0, 70), (0.3, 82), (0.45, 78), (0.7, 96), (0.8, 92), (1, 112)],
     compare=[([(0, 50), (0.3, 54), (0.45, 50), (0.7, 58), (0.8, 55), (1, 62)], "#8250df", "시장 지수(비교용)")],
     caption="시장보다 더 많이 오르고 덜 빠지는 주식이 '상대적으로 강한' 주식이에요",
     draw=[])
_add("g-c-support-resistance",
     title="지지선과 저항선 예시", seed=33,
     keys=[(0, 90), (0.12, 100, 0.006), (0.24, 90, 0.006), (0.38, 100, 0.006), (0.52, 90.5, 0.006), (0.66, 99.5, 0.006),
           (0.8, 91, 0.006), (0.9, 98), (1, 103)],
     caption="여러 번 막히는 위쪽 가격이 저항선, 여러 번 받쳐 주는 아래쪽 가격이 지지선이에요",
     draw=[lambda c: c.hline(100.5, 0.02, 1.0, "저항선", "#cf222e"), lambda c: c.hline(89.5, 0.02, 1.0, "지지선", "#1a7f37")])
_add("g-c-new-high",
     title="신고가 돌파 예시", seed=34,
     keys=[(0, 100), (0.2, 80), (0.45, 92), (0.6, 88), (0.8, 99), (0.85, 101), (1, 114)],
     spikes=[(0.86, 2.6)],
     caption="예전에 가장 높았던 가격을 넘어서면 그 위에는 손해 본 채 기다리던 사람이 없어서 오르기 쉬워요",
     draw=[lambda c: c.hline(c.bars[0]["h"], 0.0, 1.0, "예전 최고가"), lambda c: c.note(0.86, "신고가 돌파", "above")])
_add("g-c-trendline",
     title="추세선 예시", seed=35,
     keys=[(0, 70), (0.15, 82), (0.25, 77), (0.45, 92), (0.55, 86), (0.75, 102), (0.85, 96), (1, 110)],
     caption="오르는 흐름에서 낮은 곳끼리 이으면 상승 추세선이 돼요",
     draw=[lambda c: _trend(c, 0.25, 0.85, "상승 추세선")])


def _trend(c, ta, tb, text):
    ia, ib = round(ta * (c.n - 1)), round(tb * (c.n - 1))
    la = min(b["l"] for b in c.bars[ia - 3:ia + 4])
    lb = min(b["l"] for b in c.bars[ib - 3:ib + 4])
    slope = (lb - la) / (tb - ta)
    t0, t1 = ta - 0.08, 1.0
    p0, p1 = la + slope * (t0 - ta), la + slope * (t1 - ta)
    c.out.append(f"<line x1='{c.x(t0):.1f}' y1='{c.y(p0):.1f}' x2='{c.x(t1):.1f}' y2='{c.y(p1):.1f}' stroke='{ACC}' stroke-width='1.8'/>")
    c.out.append(f"<text x='{c.x(t0) + 4:.1f}' y='{c.y(p0) + 16:.1f}' font-size='12' fill='{ACC}' font-weight='bold'>{esc(text)}</text>")


def _candle_anatomy():
    o = [f"<rect x='0' y='0' width='{W}' height='300' fill='#ffffff'/>",
         f"<text x='{PX0}' y='22' font-size='13' fill='{INK}' font-weight='bold'>캔들(봉) 하나 읽는 법</text>"]

    def candle(cx, up):
        col = UP if up else DOWN
        top, bot = (90, 200) if up else (90, 200)
        o.append(f"<line x1='{cx}' y1='50' x2='{cx}' y2='250' stroke='{col}' stroke-width='3'/>")
        o.append(f"<rect x='{cx - 30}' y='{top}' width='60' height='{bot - top}' fill='{col}'/>")
        labels = [(50, "고가(가장 높았던 가격)"), (top, "종가(끝난 가격)" if up else "시가(시작한 가격)"),
                  (bot, "시가(시작한 가격)" if up else "종가(끝난 가격)"), (250, "저가(가장 낮았던 가격)")]
        for y, t in labels:
            o.append(f"<line x1='{cx + 34}' y1='{y}' x2='{cx + 60}' y2='{y}' stroke='{MUTED}'/>")
            o.append(f"<text x='{cx + 64}' y='{y + 4}' font-size='12' fill='{INK}'>{esc(t)}</text>")
        o.append(f"<text x='{cx}' y='280' font-size='13' fill='{col}' text-anchor='middle' font-weight='bold'>"
                 f"{'오른 날(빨간 봉)' if up else '내린 날(파란 봉)'}</text>")
    candle(110, True)
    candle(410, False)
    cap = "몸통은 시작한 가격과 끝난 가격, 위아래 꼬리는 그날 가장 높고 낮았던 가격을 보여 줘요"
    return (f"<figure style='margin:18px 0;text-align:center'><svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 {W} 300' "
            f"width='100%' style='max-width:{W}px;height:auto' role='img' aria-label='{esc(cap)}' font-family='Malgun Gothic, Apple SD Gothic Neo, Noto Sans KR, NanumGothic, sans-serif'>"
            + "".join(o) + f"</svg><figcaption style='font-size:13px;color:{MUTED};margin-top:6px'>{esc(cap)}"
            "<br>※ 이해를 돕기 위해 직접 그린 그림이에요.</figcaption></figure>")


def figure_for(topic_id):
    """주제에 맞는 예시 그림(HTML). 없으면 빈 문자열."""
    if topic_id == "g-c-candle":
        return _candle_anatomy()
    spec = SPECS.get(topic_id)
    return _fig(spec) if spec else ""
