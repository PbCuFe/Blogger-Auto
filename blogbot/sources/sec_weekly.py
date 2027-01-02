"""3번 분류: 다음 주 미국 주요 기업 실적 발표 '예상' 일정 (SEC 공시만 사용).

- 발표일: 작년 같은 분기에 낸 8-K(항목 2.02) 날짜에서 364일(같은 요일)을 더해 예상해요.
- 장 전/장 마감 후: 작년 공시 접수 시각으로 나눠요.
- 지난 실적: SEC XBRL(companyfacts)의 분기 매출과 희석 EPS.
- 모두 SEC 공개 자료라 공개 블로그에 써도 돼요. 확정 일정이 아니라 '예상'이라고 꼭 밝혀요.
"""
import datetime as dt
import re

from ..textutil import esc
from .sec_earnings import Sec, _ticker_map, SUBMISSIONS

FACTS = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"
KST = dt.timezone(dt.timedelta(hours=9))
WEEKDAY_KO = "월화수목금토일"
REV_TAGS = ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet",
            "RevenueFromContractWithCustomerIncludingAssessedTax", "RevenuesNetOfInterestExpense"]
EPS_TAG = "EarningsPerShareDiluted"


def _et_zone():
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo("America/New_York")
    except Exception:
        return dt.timezone(dt.timedelta(hours=-5))


def target_week(now_kst):
    """다음 주 월~금(미국 날짜)."""
    d = now_kst.date()
    monday = d + dt.timedelta(days=7 - d.weekday())
    return [monday + dt.timedelta(days=i) for i in range(5)]


def earnings_filings(sub):
    r = sub.get("filings", {}).get("recent", {})
    out = []
    forms = r.get("form", [])
    for i, form in enumerate(forms):
        if form not in ("8-K", "8-K/A"):
            continue
        items = (r.get("items") or [""] * len(forms))[i] or ""
        if "2.02" not in items:
            continue
        out.append({
            "date": dt.date.fromisoformat(r["filingDate"][i]),
            "accepted": (r.get("acceptanceDateTime") or [""] * len(forms))[i] or "",
            "accession": r["accessionNumber"][i],
        })
    return out


def parse_accepted_et(s):
    """'YYYY-MM-DDTHH:MM:SS' 또는 'YYYYMMDDHHMMSS'(미국 동부시간) → 시간대가 붙은 시각."""
    if not s:
        return None
    try:
        if s[:14].isdigit():
            naive = dt.datetime.strptime(s[:14], "%Y%m%d%H%M%S")
        else:
            naive = dt.datetime.fromisoformat(s[:19])
    except ValueError:
        return None
    return naive.replace(tzinfo=_et_zone())


HEADERS = "https://www.sec.gov/Archives/edgar/data/{cik}/{acc_nodash}/{acc}-index-headers.html"
ACC_RE = re.compile(r"ACCEPTANCE-DATETIME(?:>|&gt;)\s*(\d{14})")


def accepted_from_headers(sec, cik, acc):
    """공시 머리말(SGML)의 접수 시각은 미국 동부시간이에요. JSON의 시각은 시간대가 섞여 있어서 이것을 써요."""
    try:
        text = sec.get_text(HEADERS.format(cik=cik, acc_nodash=acc.replace("-", ""), acc=acc))
    except Exception:
        return None
    m = ACC_RE.search(text)
    return parse_accepted_et(m.group(1)) if m else None


def session_of(et_time):
    if et_time is None:
        return "unknown"
    hm = et_time.hour * 60 + et_time.minute
    if hm < 9 * 60 + 30:
        return "pre"
    if hm >= 16 * 60:
        return "post"
    return "mid"


def dedupe(filings, gap_days=45):
    """한 분기(45일 안)에 항목 2.02 공시가 여러 개면 나중 것만 남겨요.
    실적 전에 내는 인도량·잠정 수치·부문 재분류 공시를 실제 실적 발표로 잘못 보지 않게요."""
    out = []
    for f in sorted(filings, key=lambda x: x["date"]):
        if out and (f["date"] - out[-1]["date"]).days < gap_days:
            out[-1] = f
            continue
        out.append(f)
    return out


def predict(filings, week_days, min_gap_days=45):
    """작년 같은 분기 발표일 + 364일이 다음 주에 들어오면 (작년 공시, 예상 미국 날짜)."""
    monday = week_days[0]
    if any(0 <= (monday - f["date"]).days < min_gap_days for f in filings):
        return None  # 이번 분기 실적을 이미 냈어요
    days = set(week_days)
    best = None
    for f in filings:
        for shift in (364, 363, 365, 362, 366, 361, 367):
            cand = f["date"] + dt.timedelta(days=shift)
            if cand in days:
                if best is None or abs(shift - 364) < abs(best[2] - 364):
                    best = (f, cand, shift)
                break
    if not best:
        return None
    return best[0], best[1]


def kst_slot(us_date, session):
    """미국 날짜·장 구분 → (한국 날짜, 설명)."""
    if session == "post":
        return us_date + dt.timedelta(days=1), "아침(미국 장 마감 후)"
    if session == "pre":
        return us_date, "밤(미국 장 시작 전)"
    if session == "mid":
        return us_date + dt.timedelta(days=1), "새벽(미국 장중)"
    return us_date + dt.timedelta(days=1), "시간 미정"


def _quarters(entries):
    q = {}
    for e in entries:
        try:
            s = dt.date.fromisoformat(e["start"])
            en = dt.date.fromisoformat(e["end"])
        except (KeyError, ValueError):
            continue
        dur = (en - s).days
        if 80 <= dur <= 100:
            key = en
            if key not in q or e.get("filed", "") > q[key].get("filed", ""):
                q[key] = dict(e, _start=s, _end=en)
    return q


def _annuals(entries):
    a = {}
    for e in entries:
        try:
            s = dt.date.fromisoformat(e["start"])
            en = dt.date.fromisoformat(e["end"])
        except (KeyError, ValueError):
            continue
        if 350 <= (en - s).days <= 380:
            if en not in a or e.get("filed", "") > a[en].get("filed", ""):
                a[en] = dict(e, _start=s, _end=en)
    return a


def past_quarters(facts, n=4):
    """최근 분기 매출(달러)과 희석 EPS. 4분기 매출은 연간에서 1~3분기를 빼서 구해요."""
    g = facts.get("facts", {}).get("us-gaap", {})
    # 회사마다 쓰는 매출 항목이 달라요(은행은 Revenues 등). 가장 최근 분기까지 있는 항목을 골라요.
    rev_entries, best_end = [], None
    for tag in REV_TAGS:
        ent = g.get(tag, {}).get("units", {}).get("USD", [])
        q = _quarters(ent)
        last = max(q) if q else None
        if last and (best_end is None or last > best_end):
            rev_entries, best_end = ent, last
    eps_entries = []
    for tag in (EPS_TAG, "EarningsPerShareBasicAndDiluted", "IncomeLossFromContinuingOperationsPerDilutedShare"):
        eps_entries = g.get(tag, {}).get("units", {}).get("USD/shares", [])
        if _quarters(eps_entries):
            break
    rq, ra = _quarters(rev_entries), _annuals(rev_entries)
    derived = set()
    for end, ann in ra.items():
        if end in rq:
            continue
        inside = [v for k, v in rq.items() if v["_start"] >= ann["_start"] and k <= end]
        if len(inside) == 3:
            rq[end] = {"val": ann["val"] - sum(v["val"] for v in inside), "_end": end,
                       "_start": max(v["_end"] for v in inside) + dt.timedelta(days=1)}
            derived.add(end)
    eq = _quarters(eps_entries)
    rows = []
    for end in sorted(rq, reverse=True)[:n]:
        rows.append({
            "end": end,
            "revenue": rq[end]["val"],
            "revenue_derived": end in derived,
            "eps": eq[end]["val"] if end in eq else None,
        })
    return rows


def period_ends(facts):
    """회사가 SEC에 낸 분기·연간 숫자의 기간 끝 날짜들(회사마다 회계 분기가 달라요)."""
    g = facts.get("facts", {}).get("us-gaap", {})
    ends = set()
    for tag in ["NetIncomeLoss", EPS_TAG] + REV_TAGS:
        for unit in g.get(tag, {}).get("units", {}).values():
            for e in unit:
                try:
                    s_, en = dt.date.fromisoformat(e["start"]), dt.date.fromisoformat(e["end"])
                except (KeyError, ValueError):
                    continue
                if 80 <= (en - s_).days <= 100 or 350 <= (en - s_).days <= 380:
                    ends.add(en)
    if ends:
        last = max(ends)
        ends |= {last + dt.timedelta(days=91 * k) for k in (1, 2, 3)}
    return sorted(ends)


def dedupe_by_quarter(filings, ends):
    """같은 분기를 다룬 항목 2.02 공시가 여러 개면 나중 것만 남겨요.
    (예: 1월 초 잠정 실적·사업 현황 발표 뒤 2~3월에 정식 실적 발표를 하는 회사)"""
    def covered(d):
        prev = [e for e in ends if e <= d - dt.timedelta(days=3)]
        return prev[-1] if prev else None
    best = {}
    for f in sorted(filings, key=lambda x: x["date"]):
        best[covered(f["date"])] = f
    return dedupe(list(best.values()))


def find_week(cfg, contact_email, now_kst):
    week = target_week(now_kst)
    sec = Sec(contact_email)
    tmap = _ticker_map(sec)
    items = []
    for ticker in cfg["watchlist"]:
        t = ticker.upper()
        if t not in tmap:
            continue
        cik, name = tmap[t]
        try:
            sub = sec.get_json(SUBMISSIONS.format(cik=cik))
        except Exception as e:
            print(f"[주간] {t} 공시 목록 실패: {e}")
            continue
        fl = dedupe(earnings_filings(sub))
        p = predict(fl, week)
        conf = (cfg.get("confirmed") or {}).get(t)
        if conf:
            # 회사가 직접 발표한 날짜가 있으면 그걸 써요(예상보다 우선)
            us_date = dt.date.fromisoformat(conf["us_date"])
            if us_date not in week:
                continue
            last = p[0] if p else next((f for f in sorted(fl, key=lambda x: x["date"], reverse=True)
                                        if 330 <= (us_date - f["date"]).days <= 400), None)
        elif p:
            last, us_date = p
        else:
            continue
        try:
            facts = sec.get_json(FACTS.format(cik=cik))
        except Exception as e:
            print(f"[주간] {t} 실적 자료 실패: {e}")
            facts = {}
        if not conf:
            ends = period_ends(facts)
            p2 = predict(dedupe_by_quarter(fl, ends), week) if ends else None
            if not p2:
                print(f"[주간] {t}: 작년 이맘때 공시는 잠정 발표로 보여 뺐어요")
                continue
            last, us_date = p2
        et = accepted_from_headers(sec, cik, last["accession"]) if last else None
        sess = conf["session"] if conf else session_of(et)
        try:
            rows = past_quarters(facts) if facts else []
        except Exception as e:
            print(f"[주간] {t} 실적 정리 실패: {e}")
            rows = []
        if not conf:
            if not rows or (us_date - rows[0]["end"]).days > 200:
                print(f"[주간] {t}: 최근 분기 실적 자료가 없어 뺐어요")
                continue
            gap = (us_date - (rows[0]["end"] + dt.timedelta(days=91))).days
            if gap < 12:
                print(f"[주간] {t}: 분기가 끝난 지 {gap}일 뒤라 정식 실적보다는 잠정 발표로 보여 뺐어요")
                continue
        items.append({
            "ticker": t, "company": sub.get("name") or name, "cik": cik,
            "us_date": us_date, "session": sess,
            "last_date": last["date"] if last else None,
            "last_kst": et.astimezone(KST) if et else None,
            "last_url": (f"https://www.sec.gov/Archives/edgar/data/{cik}/{last['accession'].replace('-', '')}/{last['accession']}-index.htm"
                         if last else None),
            "confirmed": bool(conf),
            "confirmed_note": (conf or {}).get("note", ""),
            "call_kst": (conf or {}).get("call_kst", ""),
            "rows": rows,
        })
    return week, items


EFTS = "https://efts.sec.gov/LATEST/search-index"
EXCH_URL = "https://www.sec.gov/files/company_tickers_exchange.json"


def listed_map(sec):
    """SEC에 등록된 상장사(뉴욕증권거래소·나스닥) 티커 목록: cik → (티커, 이름, 거래소)."""
    d = sec.get_json(EXCH_URL)
    out = {}
    for cik, name, ticker, exch in d["data"]:
        if exch in ("NYSE", "Nasdaq") and cik not in out:
            out[int(cik)] = (ticker.upper(), name, exch)
    return out


def last_year_reporters(sec, week, pad=5):
    """작년 같은 주(±pad일)에 항목 2.02(실적) 8-K를 낸 회사 CIK 목록(SEC 전문 검색)."""
    a = week[0] - dt.timedelta(days=364 + pad)
    b = week[-1] - dt.timedelta(days=364 - pad)
    ciks, start = set(), 0
    while True:
        url = (f"{EFTS}?q=%22Results%20of%20Operations%20and%20Financial%20Condition%22&forms=8-K"
               f"&dateRange=custom&startdt={a}&enddt={b}&from={start}")
        d = sec.get_json(url)
        hits = d.get("hits", {}).get("hits", [])
        for h in hits:
            src = h.get("_source", {})
            if "2.02" in (src.get("items") or []):
                for c in src.get("ciks") or []:
                    ciks.add(int(c))
        start += len(hits)
        if not hits or start >= d.get("hits", {}).get("total", {}).get("value", 0) or start >= 2000:
            break
    return ciks


# ---------- 글 만들기 ----------

def _d(d):
    return f"{d.month}월 {d.day}일({WEEKDAY_KO[d.weekday()]})"


def _money(v):
    if v is None:
        return "-"
    return f"{v / 1e8:,.1f}억 달러"


def _eps(v):
    return "-" if v is None else f"{v:.2f}달러"


def build_post(week, items, cfg):
    monday, friday = week[0], week[-1]
    allc = items and all(it.get("confirmed") for it in items)
    sp = set(cfg.get("sp500") or [])
    only_sp = sp and all(it["ticker"] in sp for it in items)
    who = "S&P 500 기업" if only_sp else "기업"
    title = (f"다음 주({monday.month}월 {monday.day}일~{friday.month}월 {friday.day}일) 미국 {who} 실적 발표 "
             + ("일정" if allc else "예상 일정"))
    n_sp = sum(1 for it in items if it["ticker"] in sp)
    for it in items:
        it["kst_date"], it["kst_desc"] = kst_slot(it["us_date"], it["session"])
        it["anchor"] = "e-" + it["ticker"].lower().replace(".", "-")
    items.sort(key=lambda x: (x["kst_date"], x["ticker"] not in set(cfg.get("sp500") or []), x["ticker"]))
    days = [monday + dt.timedelta(days=i) for i in range(6)]  # 한국 날짜 월~토
    td = "padding:6px;border:1px solid #d0d7de;vertical-align:top;font-size:14px"
    cells = []
    for d in days:
        names = [(f"<b><a href='#{it['anchor']}'>{esc(it['ticker'])}</a></b>" if it["ticker"] in sp else
                  f"<a href='#{it['anchor']}'>{esc(it['ticker'])}</a>") + f"<br><span style='font-size:12px;color:#57606a'>{esc(it['kst_desc'])}"
                 f" · {'확정' if it.get('confirmed') else '예상'}</span>"
                 for it in items if it["kst_date"] == d]
        cells.append(f"<td style='{td}'>" + ("<br>".join(names) or "-") + "</td>")
    head = "".join(f"<th style='{td};background:#f6f8fa'>{_d(d)}</th>" for d in days)
    parts = [
        (f"<p><b>다음 주 실적을 발표하는 미국 S&P 500 기업 {len(items)}곳을 한국시간 기준 달력으로 정리했어요.</b> " if only_sp else
         f"<p><b>다음 주 실적을 발표하는 미국 상장 기업 {len(items)}곳(그중 S&P 500 기업 {n_sp}곳)을 한국시간 기준 달력으로 정리했어요.</b> "
         "S&P 500 기업은 굵게 표시했어요. ")
        + 
        "회사 이름을 누르면 지난 실적으로 바로 내려가요.</p>",
        "<p style='font-size:13px;color:#57606a'>'확정'은 회사가 직접 발표한 날짜예요. '예상'은 회사가 작년 같은 분기에 실적을 낸 날을 바탕으로 계산한 날짜라서 "
        "실제와 다를 수 있으니, 각 회사 IR 공지에서 꼭 확인하세요.</p>",
        "<div style='overflow-x:auto'><table style='border-collapse:collapse;width:100%;min-width:560px'>"
        f"<tr>{head}</tr><tr>{''.join(cells)}</tr></table></div>",
        "<h2>기업별 지난 실적</h2>",
    ]
    for it in items:
        last_kst = it["last_kst"].strftime("%Y년 %m월 %d일 %H:%M") if it["last_kst"] else "알 수 없음"
        kind = "발표 일정(회사 확정)" if it.get("confirmed") else "예상 발표"
        call = f"<br>실적 설명회(컨퍼런스콜): 한국시간 {esc(it['call_kst'])}" if it.get("call_kst") else ""
        last_line = (f"<br>작년 같은 분기: 한국시간 {esc(last_kst)} 공시 (<a href='{esc(it['last_url'])}' rel='nofollow'>SEC 원문</a>)"
                     if it.get("last_url") else "")
        rows = "".join(
            f"<tr><td style='{td}'>{r['end'].year}년 {r['end'].month}월 끝난 분기</td>"
            f"<td style='{td}'>{_money(r['revenue'])}{' *' if r['revenue_derived'] else ''}</td>"
            f"<td style='{td}'>{_eps(r['eps'])}</td></tr>" for r in it["rows"])
        table = ("<table style='border-collapse:collapse;width:100%'>"
                 f"<tr><th style='{td}'>분기</th><th style='{td}'>매출</th><th style='{td}'>희석 EPS</th></tr>{rows}</table>"
                 if rows else "<p>지난 분기 숫자를 SEC 자료에서 찾지 못했어요.</p>")
        notes = []
        if any(r["revenue_derived"] for r in it["rows"]):
            notes.append("* 표시는 연간 매출에서 나머지 세 분기를 빼서 구한 분기 매출이에요.")
        if any(r["eps"] is None for r in it["rows"]):
            notes.append("EPS가 '-'인 칸은 SEC 자료에서 그 분기 희석 EPS를 따로 찾지 못한 곳이에요.")
        note = f"<p style='font-size:12px;color:#57606a'>{' '.join(notes)}</p>" if notes else ""
        parts.append(
            f"<h3 id='{it['anchor']}'>{esc(it['ticker'])} · {esc(it['company'])}{' (S&amp;P 500)' if it['ticker'] in sp else ''}</h3>"
            f"<p>{kind}: <b>한국시간 {_d(it['kst_date'])} {esc(it['kst_desc'])}</b>{call}{last_line}</p>"
            + table + note)
    site = cfg.get("site_link") or {}
    if site.get("url"):
        parts.append(f"<p>미국장 시간·휴장일·환율은 <a href='{esc(site['url'])}'>{esc(site.get('name') or site['url'])}</a>에서 한국시간으로 볼 수 있어요.</p>")
    parts.append("<hr><p style='font-size:13px;color:#57606a'>자료: 미국 SEC EDGAR 공시(8-K 항목 2.02, XBRL 재무 자료). "
                 "숫자는 회사가 SEC에 낸 자료를 프로그램이 그대로 옮겼고, 확정일은 각 회사 발표를, 예상일은 프로그램 계산을 따랐어요. "
                 "애널리스트 예상치와 주가 흐름은 공개 블로그에 쓸 수 있는 무료 자료가 없어 넣지 않았어요. "
                 "정보 제공용이며 투자 권유가 아닙니다.</p>")
    return title, "\n".join(parts)
