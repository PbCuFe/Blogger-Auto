"""미국 대형주 실적 발표 '예상' 달력 (사용자 혼자 보는 화면용, 블로그·미장시계와 별개).

- 기간: 오늘(한국시간) 7일 전 ~ 8주 뒤.
- 예상일 = 작년 같은 분기 8-K(항목 2.02) 날짜 + 364일(같은 요일).
- 이미 발표한 곳은 실제 날짜·시각을 함께 보여 줘요(같은 8-K 항목 2.02).
- 정확도: 최근 150일 동안의 실제 발표를, 1년 전 날짜로 예상했다면 며칠 차이였는지.
결과: earnings_cal/result/data.json, earnings_cal/result/index.html (SEC 공개 자료만 씀)
"""
import datetime as dt
import html
import json
import os
from zoneinfo import ZoneInfo

from blogbot.sources.sec_earnings import Sec, _ticker_map, SUBMISSIONS
from blogbot.sources.sec_weekly import earnings_filings, accepted_from_headers, session_of

HERE = os.path.dirname(os.path.abspath(__file__))
ET, KST = ZoneInfo("America/New_York"), ZoneInfo("Asia/Seoul")
KO = {'JPM':'JP모건','BAC':'뱅크오브아메리카','WFC':'웰스파고','C':'씨티그룹','GS':'골드만삭스','MS':'모건스탠리','NFLX':'넷플릭스',
      'JNJ':'존슨앤드존슨','PG':'P&G','INTC':'인텔','GE':'GE 에어로스페이스','UNH':'유나이티드헬스','TXN':'텍사스인스트루먼트','BA':'보잉',
      'MSFT':'마이크로소프트','META':'메타','TSLA':'테슬라','IBM':'IBM','NOW':'서비스나우','LRCX':'램리서치','SBUX':'스타벅스','T':'AT&T',
      'AAPL':'애플','V':'비자','MA':'마스터카드','KLAC':'KLA','CAT':'캐터필러','TMO':'써모피셔','VZ':'버라이즌','PLTR':'팔란티어','DIS':'디즈니',
      'AMD':'AMD','PEP':'펩시코','PFE':'화이자','MRK':'머크','PYPL':'페이팔','SMCI':'슈퍼마이크로','GOOGL':'알파벳(구글)','LLY':'일라이릴리',
      'ABBV':'애브비','QCOM':'퀄컴','UBER':'우버','AMZN':'아마존','KO':'코카콜라','CSCO':'시스코','MCD':'맥도날드','AMAT':'어플라이드머티어리얼즈',
      'ABNB':'에어비앤비','COIN':'코인베이스','ANET':'아리스타','PANW':'팔로알토','BKNG':'부킹홀딩스','WMT':'월마트','HD':'홈디포','NVDA':'엔비디아',
      'CRM':'세일즈포스','SNOW':'스노우플레이크','LOW':'로우스','INTU':'인튜이트','DELL':'델','ISRG':'인튜이티브서지컬','ORCL':'오라클',
      'ADBE':'어도비','AVGO':'브로드컴','COST':'코스트코','MU':'마이크론','NKE':'나이키','MRVL':'마벨','CRWD':'크라우드스트라이크','XOM':'엑슨모빌'}
LABEL = {"pre": "장 시작 전", "post": "장 마감 후", "mid": "장중 공시"}


def dedupe(filings):
    """한 분기(45일 안)에 2.02 공시가 여러 개면 나중 것(잠정 수치·재분류 공시를 거름)."""
    out = []
    for f in sorted(filings, key=lambda x: x["date"]):
        if out and (f["date"] - out[-1]["date"]).days < 45:
            out[-1] = f
            continue
        out.append(f)
    return out


def to_kst(day, et_time):
    """미국 날짜 + 동부시간 시각 → 한국 날짜·시각 문자열."""
    if et_time is None:
        return (day + dt.timedelta(days=1)).isoformat(), ""
    t = dt.datetime(day.year, day.month, day.day, et_time.hour, et_time.minute, tzinfo=ET).astimezone(KST)
    return t.date().isoformat(), t.strftime("%H:%M")


def collect(today):
    cfg = json.load(open("config.json", encoding="utf-8"))
    tickers = cfg["earnings"]["watchlist"]
    sec = Sec(os.environ.get("SEC_CONTACT_EMAIL", ""), app_name="EarningsCalendarPrivate")
    tmap = _ticker_map(sec)
    start, end = today - dt.timedelta(days=7), today + dt.timedelta(days=56)
    need = today - dt.timedelta(days=150 + 400)
    cache = {}

    def et_of(cik, f):
        if f["accession"] not in cache:
            cache[f["accession"]] = accepted_from_headers(sec, cik, f["accession"])
        return cache[f["accession"]]

    items, back, missing = [], [], []
    for t in [x.upper() for x in tickers]:
        if t not in tmap:
            missing.append(t)
            continue
        cik, name = tmap[t]
        try:
            sub = sec.get_json(SUBMISSIONS.format(cik=cik))
        except Exception as e:
            print(f"{t} 실패: {e}")
            missing.append(t)
            continue
        raw = earnings_filings(sub)
        for extra in sub.get("filings", {}).get("files", []):
            try:
                if dt.date.fromisoformat(extra["filingTo"]) < need:
                    continue
                more = sec.get_json("https://data.sec.gov/submissions/" + extra["name"])
                raw += earnings_filings({"filings": {"recent": more}})
            except Exception as e:
                print(f"{t} 옛 목록 실패: {e}")
        fl = dedupe(raw)
        for f in fl:  # 예상
            pred = f["date"] + dt.timedelta(days=364)
            if not (start <= pred <= end):
                continue
            et = et_of(cik, f)
            d, h = to_kst(pred, et)
            row = {"t": t, "n": KO.get(t, sub.get("name") or name), "d": d, "h": h,
                   "s": session_of(et), "pred_us": pred.isoformat(), "done": False}
            act = [a for a in fl if a["date"] > f["date"] and abs((a["date"] - pred).days) <= 30]
            if act:
                a = act[0]
                aet = et_of(cik, a)
                ad, ah = to_kst(a["date"], aet)
                row.update({"done": True, "d": ad, "h": ah, "s": session_of(aet), "diff": (a["date"] - pred).days})
            row["l"] = LABEL.get(row["s"], "시간 미정")
            items.append(row)
        for a in fl:  # 정확도
            if not (today - dt.timedelta(days=150) <= a["date"] <= today):
                continue
            base = [p for p in fl if abs((a["date"] - p["date"]).days - 364) <= 28]
            if base:
                p = min(base, key=lambda p: abs((a["date"] - p["date"]).days - 364))
                back.append({"t": t, "diff": (a["date"] - p["date"] - dt.timedelta(days=364)).days})
        print(f"{t} 완료")
    return {"made_kst": dt.datetime.now(KST).strftime("%Y-%m-%d %H:%M"), "window": [start.isoformat(), end.isoformat()],
            "items": items, "back": back, "missing": missing, "watch": len(tickers)}


def render(data):
    tpl = open(os.path.join(HERE, "template.html"), encoding="utf-8").read()
    b = data["back"]
    n = len(b) or 1
    stats = {
        "total": len(b),
        "exact": sum(1 for r in b if r["diff"] == 0),
        "near": sum(1 for r in b if abs(r["diff"]) <= 2),
        "week": sum(1 for r in b if 3 <= abs(r["diff"]) <= 7),
        "far": sum(1 for r in b if abs(r["diff"]) > 7),
    }
    stats["near_pct"] = round(stats["near"] * 100 / n)
    big = sorted([r for r in b if abs(r["diff"]) >= 5], key=lambda r: -abs(r["diff"]))[:6]
    stats["big"] = [f"{KO.get(r['t'], r['t'])} {abs(r['diff'])}일 {'일찍' if r['diff'] < 0 else '늦게'}" for r in big]
    names = {x["t"] for x in data["items"]}
    stats["outside"] = [KO.get(t, t) for t in KO if t not in names and t not in data["missing"]]
    payload = json.dumps({"items": data["items"], "stats": stats, "made": data["made_kst"]}, ensure_ascii=False)
    payload = payload.replace("<", "\\u003c")
    return tpl.replace("__DATA__", payload).replace("__MADE__", html.escape(data["made_kst"]))


def main():
    today = dt.datetime.now(KST).date()
    data = collect(today)
    os.makedirs(os.path.join(HERE, "result"), exist_ok=True)
    json.dump(data, open(os.path.join(HERE, "result", "data.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    open(os.path.join(HERE, "result", "index.html"), "w", encoding="utf-8").write(render(data))
    print(f"예상 {len(data['items'])}건, 정확도 비교 {len(data['back'])}건, 못 찾음 {data['missing']}")


if __name__ == "__main__":
    main()
