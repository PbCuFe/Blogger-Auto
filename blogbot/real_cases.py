"""차트 글에 넣는 '한국 주식 실제 과거 사례' 그림.

- 자료: 금융위원회 주식시세정보(공공데이터포털, 공공누리 제1유형 — 출처를 꼭 적어요).
- 추천처럼 보이지 않게: 6개월 이상 지난 구간만, 지금 가격은 안 보여 줘요.
  잘된 사례와 안 된 사례를 같이 싣고, 매수·매도 권유가 아니라고 적어요.
- 규칙이 분명한 신호(골든크로스, 신고가 돌파, 갭 상승, 거래량 급증)는 프로그램이 찾고,
  모양을 봐야 하는 패턴은 config.json의 real_cases.picked에 미리 골라 둔 사례만 써요.
- 주가는 수정주가가 아니라서, 하루 30% 넘게 움직인 구간(분할·병합 등)은 건너뛰어요.
"""
import datetime as dt
import random

from . import charts
from .sources import kr_prices
from .textutil import esc

DISCLAIM = "과거 사례이며 매수·매도 권유가 아니에요. 같은 신호도 결과는 종목과 시기마다 달라요."
CREDIT = f"자료: {kr_prices.SOURCE}, 공공누리 제1유형"


def _ma(cl, p, i):
    if i + 1 < p:
        return None
    return sum(cl[i + 1 - p:i + 1]) / p


def _clean(rows, i0, i1):
    for i in range(max(1, i0), min(len(rows), i1)):
        if abs(rows[i]["c"] / rows[i - 1]["c"] - 1) > 0.3:
            return False
    return True


# ---------------------------------------------------------------- 신호 찾기
def get_rows(key, code, begin, end):
    """저장본이 있으면 저장본을, 없으면 바로 받아요."""
    rows = kr_prices.cached(code, begin, end)
    if len(rows) >= 120:
        return rows
    return kr_prices.daily(key, code, begin, end)


def find_events(rows, kind):
    cl = [r["c"] for r in rows]
    vol = [r["v"] or 0 for r in rows]
    out = []
    for i in range(260, len(rows) - 61):
        avgv = sum(vol[i - 50:i]) / 50 or 1
        if kind == "golden_cross":
            a0, b0, a1, b1 = _ma(cl, 50, i - 1), _ma(cl, 200, i - 1), _ma(cl, 50, i), _ma(cl, 200, i)
            hit = a0 is not None and b0 is not None and a0 <= b0 and a1 > b1
        elif kind == "new_high":
            hit = cl[i] > max(r["h"] for r in rows[i - 250:i]) and vol[i] >= 1.5 * avgv \
                and cl[i - 1] <= max(r["h"] for r in rows[i - 251:i - 1])
        elif kind == "gap_up":
            hit = rows[i]["l"] > rows[i - 1]["h"] * 1.03 and vol[i] >= 2 * avgv
        elif kind == "volume_spike":
            hit = vol[i] >= 3 * avgv and cl[i] > cl[i - 1] * 1.02
        else:
            hit = False
        if hit and _clean(rows, i - 80, i + 61):
            out.append(i)
    # 같은 신호가 몰려 나오면 첫 번째만
    keep = []
    for i in out:
        if not keep or i - keep[-1] > 40:
            keep.append(i)
    return keep


def outcome(rows, i, days=40):
    return rows[min(len(rows) - 1, i + days)]["c"] / rows[i]["c"] - 1


# ---------------------------------------------------------------- 그리기
LABEL = {"golden_cross": "골든크로스", "new_high": "1년 신고가 돌파", "gap_up": "갭 상승", "volume_spike": "거래량 급증"}


def _bars(rows):
    return [{"o": r["o"], "h": r["h"], "l": r["l"], "c": r["c"]} for r in rows]


def render(rows, i, kind, before=80, after=40, title=None, note=None, mark_t=None, where="above"):
    w = rows[max(0, i - before):i + after + 1]
    j = i - max(0, i - before)
    c = charts._Canvas(_bars(w), [r["v"] or 0 for r in w], title or "")
    c.draw_base()
    c.draw_candles()
    full_cl = [r["c"] for r in rows]
    start = max(0, i - before)
    if kind == "golden_cross":
        for p, col, lab in ((50, "#bf8700", "50일 이동평균선"), (200, "#8250df", "200일 이동평균선")):
            vals = [_ma(full_cl, p, start + k) or full_cl[start + k] for k in range(len(w))]
            c.line(vals, col, lab, dash=(p == 200))
    c.note(j / (len(w) - 1) if mark_t is None else mark_t, note or LABEL.get(kind, ""), where, dy=34)
    d0, d1 = w[0]["date"], w[-1]["date"]
    span = f"{d0[:4]}.{d0[4:6]}~{d1[:4]}.{d1[4:6]}"
    c.out.append(f"<text x='{charts.PX0}' y='{charts.H - 18}' font-size='11' fill='{charts.MUTED}'>기간: {esc(span)}</text>")
    return c


def _finish(c, rows, i, label, after_days=40):
    name = rows[i]["name"]
    d = rows[i]["date"]
    r = outcome(rows, i, after_days)
    if abs(r) < 0.02:
        res = "거의 제자리였어요"
    else:
        res = f"{abs(r) * 100:.0f}% {'올랐어요' if r > 0 else '내렸어요'}"
    cap = f"{name}, {d[:4]}년 {int(d[4:6])}월 {int(d[6:])}일 {label}. 그 뒤 약 두 달(40거래일) 동안 종가 기준 {res}."
    html = c.svg(cap)
    html = html.replace("가상의 예시 차트", "실제 과거 차트")
    html = html.replace("※ 이해를 돕기 위해 직접 그린 가상의 예시예요. 실제 종목의 차트가 아니에요.",
                        f"※ {DISCLAIM}<br>{CREDIT}")
    return html, r > 0


def figure(rows, i, kind, after_days=40):
    name = rows[i]["name"]
    d = rows[i]["date"]
    title = f"{name} {d[:4]}년 {int(d[4:6])}월 {LABEL[kind]}"
    c = render(rows, i, kind, title=title)
    return _finish(c, rows, i, LABEL[kind], after_days)


def cases_for(cfg, key, kind, today=None, seed=0, need=("good", "bad"), log=print):
    """잘된 사례 1개, 안 된 사례 1개를 찾아 그림 HTML 목록을 돌려줘요."""
    today = today or dt.date.today()
    end = (today - dt.timedelta(days=183 + 70)).strftime("%Y%m%d")   # 신호+두 달이 6개월 전에 끝나게
    universe = list(cfg.get("universe", []))
    random.Random(seed).shuffle(universe)
    found = {}
    for code in universe[: cfg.get("max_stocks", 12)]:
        try:
            rows = get_rows(key, code, "20200102", end)
        except Exception as e:
            log(f"[실제 사례] {code} 시세를 못 받았어요: {str(e)[:120]}")
            continue
        if len(rows) < 330:
            continue
        for i in reversed(find_events(rows, kind)):
            html, good = figure(rows, i, kind)
            k = "good" if good else "bad"
            if k in need and k not in found:
                found[k] = {"html": html, "good": good, "name": rows[i]["name"], "date": rows[i]["date"]}
        if all(k in found for k in need):
            break
    return [found[k] for k in need if k in found]


def section(items):
    """본문 아래에 '성공사례 - 종목 25년 4월', '실패사례 - 종목 21년 8월'처럼 나눠서 넣어요(성공 먼저)."""
    if not items:
        return ""
    items = sorted(items, key=lambda x: not x["good"])
    parts = ["<h2>실제 과거 사례로 보기</h2>",
             "<p>아래는 한국 주식에서 실제로 나왔던 같은 모양(신호)이에요. 잘된 경우와 그렇지 않은 경우를 함께 보면, "
             "모양 하나만 믿기보다 거래량과 위쪽 예전 고점, 시장 흐름을 같이 봐야 한다는 걸 알 수 있어요.</p>"]
    for it in items:
        d = it["date"]
        word = it.get("head") or ('성공사례' if it['good'] else '실패사례')
        head = f"{word} - {it['name']} {d[2:4]}년 {int(d[4:6])}월"
        parts.append(f"<h3>{esc(head)}</h3>" + it["html"])
    return "".join(parts)


def picked_figures(key, picked):
    """사람이 골라 둔 사례: [{"code","date"(신호 날짜 YYYYMMDD),"kind"}]. kind가 cup이면 컵·손잡이를 표시해요."""
    out = []
    for p in picked:
        d = dt.datetime.strptime(p["date"], "%Y%m%d").date()
        rows = get_rows(key, p["code"], "20200102", (d + dt.timedelta(days=100)).strftime("%Y%m%d"))
        idx = [k for k, r in enumerate(rows) if r["date"] >= p["date"]]
        if not idx:
            continue
        h = idx[0]
        if p["kind"] == "deepcup":
            cand = [x for x in deep_candidates(rows) if x[3] == h]
            if not cand:
                continue
            good = p.get("role", "good") == "good"
            title = f"{rows[h]['name']} {p['date'][:4]}년 {int(p['date'][4:6])}월 깊은 컵"
            html, _ = _finish(cup_figure(rows, cand[0], title), rows, h, "컵 고점 돌파")
            html += deep_reason(cup_metrics(rows, cand[0]), good)
            out.append({"html": html, "good": good, "name": rows[h]["name"], "date": rows[h]["date"]})
            continue
        if p["kind"] == "handle":
            cand = [x for x in cup_candidates(rows, loose=True) if x[3] == h]
            if not cand:
                continue
            good = p.get("role", "good") == "good"
            title = f"{rows[h]['name']} {p['date'][:4]}년 {int(p['date'][4:6])}월 {'좋은' if good else '나쁜'} 손잡이"
            html, _ = _finish(cup_figure(rows, cand[0], title), rows, h, "손잡이 고점 돌파")
            html += handle_reason(cup_metrics(rows, cand[0]), good)
            out.append({"html": html, "good": good, "name": rows[h]["name"], "date": rows[h]["date"],
                        "head": "좋은 손잡이 사례" if good else "나쁜 손잡이 사례"})
            continue
        if p["kind"] == "cup":
            cand = [x for x in cup_candidates(rows) if x[3] == h]
            if not cand:
                continue
            title = f"{rows[h]['name']} {p['date'][:4]}년 {int(p['date'][4:6])}월 컵앤핸들"
            html, good = _finish(cup_figure(rows, cand[0], title), rows, h, "손잡이 고점 돌파")
            if p.get("role"):
                good = p["role"] == "good"
            html += cup_reason(cup_metrics(rows, cand[0]), good)
        else:
            html, good = figure(rows, h, p["kind"])
        out.append({"html": html, "good": good, "name": rows[h]["name"], "date": rows[h]["date"]})
    return out


def deep_candidates(rows):
    """고점에서 38~65% 빠졌다가 다시 고점 근처까지 올라와 뚫은 '깊은 컵' 후보(사람이 골라요)."""
    cl = [r["c"] for r in rows]
    vol = [r["v"] or 0 for r in rows]
    n, i, found = len(rows), 20, []
    while i < n - 61:
        if cl[i] != max(cl[max(0, i - 15):i + 16]):
            i += 1
            continue
        left, best = cl[i], None
        for j in range(i + 30, min(n - 70, i + 260)):
            bottom = min(cl[i:j])
            if not (0.38 <= 1 - bottom / left <= 0.65) or cl[j] < left * 0.93 or cl[j] > left * 1.02:
                continue
            kb = i + cl[i:j].index(bottom)
            if not (i + 10 < kb < j - 10):
                continue
            for h in range(j + 5, j + 31):
                hhigh = max(r["h"] for r in rows[j:h])
                avgv = sum(vol[max(0, h - 50):h]) / 50 or 1
                if cl[h] > hhigh and vol[h] >= 1.2 * avgv and _clean(rows, max(0, i - 20), h + 41):
                    best = (i, kb, j, h)
                    break
            if best:
                break
        if best:
            found.append(best)
            i = best[3] + 40
        else:
            i += 1
    return found


def deep_reason(m, good):
    """깊은 컵 사례 설명. 숫자는 모두 주가에서 계산한 값이고, 원인을 단정하지 않아요."""
    pts = [f"왼쪽 고점에서 바닥까지 약 {m['cup_depth']:.0f}% 빠졌어요. 보통 조심해서 보는 깊이예요.",
           f"컵이 만들어지는 데 약 {m['cup_weeks']:.0f}주가 걸렸어요.",
           f"고점을 다시 뚫은 날 거래량은 그전 50일 평균의 약 {m['breakout_vol']:.1f}배였어요."]
    if good:
        pts.append(f"뚫은 뒤 두 달 안에 가장 높을 때는 약 {m['max_gain']:.0f}%까지 올랐고, 40거래일 뒤에는 약 {m['result']:+.0f}%였어요.")
        if m["cup_weeks"] <= 30:
            pts.append("깊게 빠졌다가 반년이 안 되는 사이에 고점까지 되돌아왔어요. 떨어진 이유가 이 종목만의 문제가 아니었을 수도 있다는 신호로 볼 수 있어요.")
        head = "깊었지만 잘된 경우로 볼 수 있는 점(차트에서 보이는 것)"
    else:
        pts.append(f"뚫은 뒤 가장 높을 때도 약 {m['max_gain']:.0f}%에 그쳤고, 40거래일 뒤에는 약 {m['result']:+.0f}%였어요.")
        if m["cup_weeks"] > 30:
            pts.append(f"컵이 약 {m['cup_weeks']:.0f}주 동안 길게 이어졌어요. 그동안 비싸게 산 사람이 많아 고점 근처에서 팔려는 물량이 많았을 수 있어요.")
        head = "깊어서 잘 안 된 경우로 볼 수 있는 점(차트에서 보이는 것)"
    tail = "2020년 봄처럼 시장 전체가 크게 흔들린 때인지는 지수와 함께 따로 확인해 보세요. 이 그림만으로 알 수 없는 원인도 있을 수 있어요."
    return ("<div style='border:1px solid #d0d7de;border-radius:8px;padding:10px 14px;margin:6px 0 18px;background:#f6f8fa'>"
            f"<b>{esc(head)}</b><ul style='margin:6px 0'>" + "".join(f"<li>{esc(p)}</li>" for p in pts)
            + f"</ul><span style='font-size:13px;color:{charts.MUTED}'>{esc(tail)}</span></div>")


def handle_reason(m, good):
    """손잡이 모양에 맞춘 설명. 숫자는 모두 주가에서 계산한 값이고, 원인을 단정하지 않아요."""
    pts = [f"손잡이는 약 {m['handle_days']}거래일 동안 만들어졌고, 가장 깊을 때 약 {m['handle_depth']:.0f}% 빠졌어요.",
           "손잡이가 " + ("컵의 위쪽 절반에서 생겼어요." if m["handle_upper"] else "컵의 아래쪽 절반까지 내려갔어요."),
           f"손잡이 동안 하루 거래량은 그 전 50일 평균의 약 {m['handle_vol']:.1f}배였어요. "
           + ("팔려는 사람이 줄어들며 조용히 쉬었다고 볼 수 있어요." if m["handle_vol"] < 1.0
              else "쉬는 구간인데도 거래가 많았다는 뜻이에요. 팔려는 물량이 많았을 수 있어요.")]
    if good:
        pts.append(f"손잡이 고점을 뚫은 뒤 두 달 안에 가장 높을 때는 약 {m['max_gain']:.0f}%까지 올랐고, "
                   f"40거래일 뒤에는 약 {m['result']:+.0f}%였어요.")
        head = "좋은 손잡이로 볼 수 있는 점(차트에서 보이는 것)"
    else:
        pts.append(f"손잡이 고점을 뚫은 뒤 가장 높을 때도 약 {m['max_gain']:.0f}%에 그쳤고, "
                   f"40거래일 뒤에는 약 {m['result']:+.0f}%였어요.")
        head = "나쁜 손잡이로 볼 수 있는 점(차트에서 보이는 것)"
    tail = "시장 전체 흐름이나 회사 소식처럼 이 그림만으로 알 수 없는 원인도 있을 수 있어요."
    return ("<div style='border:1px solid #d0d7de;border-radius:8px;padding:10px 14px;margin:6px 0 18px;background:#f6f8fa'>"
            f"<b>{esc(head)}</b><ul style='margin:6px 0'>" + "".join(f"<li>{esc(p)}</li>" for p in pts)
            + f"</ul><span style='font-size:13px;color:{charts.MUTED}'>{esc(tail)}</span></div>")


# ---------------------------------------------------------------- 컵앤핸들 후보 찾기(사람이 확인할 후보)
def cup_candidates(rows, loose=False):
    """대략적인 규칙으로 컵앤핸들 '후보'를 찾아요. 사람이 그림을 보고 골라야 해요.
    앞서 30% 넘게 오름 → 왼쪽 고점에서 15~35% 하락 → 7~30주 안에 고점 5% 안쪽까지 회복
    → 손잡이(1~4주, 12% 안쪽으로 살짝 빠짐, 컵 위쪽 절반) → 손잡이 고점을 거래량과 함께 돌파."""
    cl = [r["c"] for r in rows]
    vol = [r["v"] or 0 for r in rows]
    found = []
    n = len(rows)
    i = 200
    while i < n - 61:
        # i: 왼쪽 고점 후보 (앞뒤 15일 중 최고)
        if cl[i] != max(cl[i - 15:i + 16]) or cl[i] < min(cl[i - 120:i]) * (1.25 if loose else 1.3):
            i += 1
            continue
        left = cl[i]
        best = None
        for j in range(i + 35, min(n - 70, i + 150)):     # 컵 오른쪽 끝
            bottom = min(cl[i:j])
            depth = 1 - bottom / left
            if not (0.15 <= depth <= (0.40 if loose else 0.35)) or cl[j] < left * (0.93 if loose else 0.95) or cl[j] > left * 1.02:
                continue
            kb = i + cl[i:j].index(bottom)
            if not (i + 10 < kb < j - 10):
                continue
            # 손잡이: j 뒤 5~20일
            # 넓게 찾기(loose): 손잡이 모양이 나빠도 후보로 둬요(나쁜 손잡이 사례용)
            for h in range(j + 5, j + (31 if loose else 21)):
                hlow = min(cl[j:h])
                hhigh = max(r["h"] for r in rows[j:h])
                if not loose and (hlow < left * 0.88 or hlow < bottom + (left - bottom) / 2):
                    break
                avgv = sum(vol[h - 50:h]) / 50 or 1
                if cl[h] > hhigh and vol[h] >= (1.2 if loose else 1.4) * avgv and _clean(rows, i - 20, h + 41):
                    best = (i, kb, j, h)
                    break
            if best:
                break
        if best:
            found.append(best)
            i = best[3] + 40
        else:
            i += 1
    return found


def cup_figure(rows, cand, title=None):
    i, kb, j, h = cand
    before = h - i + 25
    c = render(rows, h, "cup", before=before, after=40, title=title or "", note="손잡이 고점 돌파", where="below")
    s0 = max(0, h - before)
    tot = len(rows[s0:h + 41]) - 1
    c.span((i - s0) / tot, (j - s0) / tot, "컵")
    c.span((j - s0) / tot, (h - s0) / tot, "손잡이", "#1a7f37")
    return c


def scan_cups(cfg, key, today=None, log=print, codes=None):
    from concurrent.futures import ThreadPoolExecutor
    today = today or dt.date.today()
    end = (today - dt.timedelta(days=183 + 70)).strftime("%Y%m%d")

    def one(code):
        try:
            rows = kr_prices.cached(code, "20200102", end)
            if len(rows) < 300:
                log(f"[후보] {code} 저장된 시세가 아직 없어요", flush=True)
                return []
        except Exception as e:
            log(f"[후보] {code} 실패: {str(e)[:100]}", flush=True)
            return []
        res = []
        for cand in cup_candidates(rows):
            h = cand[3]
            r = outcome(rows, h)
            d = rows[h]["date"]
            mt = cup_metrics(rows, cand)
            res.append({"code": code, "name": rows[h]["name"], "date": d, "after40": round(r * 100, 1),
                        "metrics": {k: (round(v, 1) if isinstance(v, float) else v) for k, v in mt.items()},
                        "svg": cup_figure(rows, cand, f"{rows[h]['name']} {d[:4]}.{d[4:6]} 컵앤핸들 후보").svg(
                            f"{rows[h]['name']} 후보 {d}, 40거래일 뒤 {r * 100:+.0f}%")})
        log(f"[후보] {code} {len(rows)}일치, 후보 {len(res)}개", flush=True)
        return res

    out = []
    with ThreadPoolExecutor(max_workers=6) as ex:
        for res in ex.map(one, codes or cfg.get("universe", [])):
            out.extend(res)
    return out


# ---------------------------------------------------------------- 성공·실패 이유(차트에서 보이는 것만)
def cup_metrics(rows, cand):
    i, kb, j, h = cand
    cl = [r["c"] for r in rows]
    vol = [r["v"] or 0 for r in rows]
    left, bottom = cl[i], cl[kb]
    hlow = min(cl[j:h])
    avgv = sum(vol[h - 50:h]) / 50 or 1
    after = cl[h:h + 41]
    hhigh = max(r["h"] for r in rows[j:h])
    return {
        "cup_depth": (1 - bottom / left) * 100,
        "cup_weeks": (j - i) / 5,
        "handle_days": h - j,
        "handle_depth": (1 - hlow / max(cl[j:h])) * 100,
        "handle_upper": hlow >= bottom + (left - bottom) / 2,
        "breakout_vol": vol[h] / avgv,
        # 손잡이 동안 하루 평균 거래량 ÷ 손잡이 직전 50일 평균
        "handle_vol": (sum(vol[j:h]) / max(1, h - j)) / (sum(vol[max(0, j - 50):j]) / max(1, min(50, j)) or 1),
        "max_gain": (max(after) / cl[h] - 1) * 100,
        "max_drop": (1 - min(after) / cl[h]) * 100,
        "fell_below_handle": min(after[:15]) < hhigh * 0.97,
        "vol_after": (sum(vol[h + 1:h + 11]) / 10) / avgv,
        "result": (after[-1] / cl[h] - 1) * 100,
        # 뚫은 가격 위에 1년 안의 더 높은 예전 고점이 있었는지(위에서 팔려는 물량)
        "overhead": (max(r["h"] for r in rows[max(0, h - 250):i]) / cl[h] - 1) * 100 if i > max(0, h - 250) else 0.0,
    }


def cup_reason(m, good):
    """숫자는 모두 프로그램이 주가에서 계산한 값이에요. 원인을 단정하지 않아요."""
    pts = [f"컵 깊이는 왼쪽 고점에서 약 {m['cup_depth']:.0f}%, 컵이 만들어지는 데 약 {m['cup_weeks']:.0f}주가 걸렸어요.",
           f"손잡이는 약 {m['handle_days']}거래일 동안 {m['handle_depth']:.0f}% 정도 살짝 빠졌고, "
           + ("컵의 위쪽 절반에서 생겼어요." if m["handle_upper"] else "컵의 아래쪽까지 내려갔어요."),
           f"뚫은 날 거래량은 그전 50일 평균의 약 {m['breakout_vol']:.1f}배였어요."]
    if good:
        pts.append(f"뚫은 뒤 두 달 안에 가장 높을 때는 약 {m['max_gain']:.0f}%까지 올랐고, "
                   + ("손잡이 고점 아래로 크게 밀리지 않고 버텼어요." if not m["fell_below_handle"] else "중간에 한 번 손잡이 고점 아래로 밀렸다가 다시 올라왔어요."))
        if m["overhead"] <= 3:
            pts.append("뚫은 가격 위에 1년 안의 더 높은 예전 고점이 거의 없었어요. 위에서 기다리던 팔 사람이 적은 자리였다고 볼 수 있어요.")
        if m["vol_after"] >= 1.2:
            pts.append(f"뚫은 뒤 열흘 동안도 거래량이 평균보다 많았어요(약 {m['vol_after']:.1f}배). 사려는 사람이 이어졌다는 신호로 볼 수 있어요.")
        head = "잘된 이유로 볼 수 있는 점(차트에서 보이는 것)"
    else:
        pts.append(f"뚫은 뒤 가장 높을 때도 약 {m['max_gain']:.0f}% 오르는 데 그쳤고, "
                   + ("보름 안에 손잡이 고점 아래로 다시 내려왔어요. 돌파가 실패했다는 신호예요." if m["fell_below_handle"] else "그 뒤 점점 밀려 내려갔어요."))
        if m["overhead"] > 3:
            pts.append(f"뚫은 가격보다 약 {m['overhead']:.0f}% 위에 1년 안의 예전 고점이 남아 있었어요. "
                       "그 근처에서 본전에 팔려는 사람이 많았을 수 있어요.")
        if m["cup_depth"] > 33:
            pts.append("컵이 깊은 편이라, 다시 올라오는 길에 예전 고점 근처에서 팔려는 물량이 많았을 수 있어요.")
        if m["vol_after"] < 1.0:
            pts.append(f"뚫은 뒤 열흘 동안 거래량은 평균보다 적었어요(약 {m['vol_after']:.1f}배). 따라 사려는 힘이 약했다고 볼 수 있어요.")
        head = "잘 안 된 이유로 볼 수 있는 점(차트에서 보이는 것)"
    tail = "시장 전체 흐름이나 회사 소식처럼 이 그림만으로 알 수 없는 원인도 있을 수 있어요."
    return ("<div style='border:1px solid #d0d7de;border-radius:8px;padding:10px 14px;margin:6px 0 18px;background:#f6f8fa'>"
            f"<b>{esc(head)}</b><ul style='margin:6px 0'>" + "".join(f"<li>{esc(p)}</li>" for p in pts)
            + f"</ul><span style='font-size:13px;color:{charts.MUTED}'>{esc(tail)}</span></div>")
