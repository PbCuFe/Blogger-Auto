"""어닝 '예상' 달력 시험판 (블로그와 무관, 미장시계 메인 화면 시험용).

1) 앞으로 8주(2027-01-04 ~ 2027-02-26) 동안 관심 종목의 예상 발표일
   = 작년 같은 분기 8-K(항목 2.02) 날짜 + 364일(같은 요일).
2) 맞는지 재기: 2026년 10~11월 실제 발표일을, 2025년 같은 분기 날짜로 예상했다면
   며칠 차이가 났는지 비교.
결과는 trial/result/*.json 으로 저장해요. SEC 공개 자료만 씁니다.
"""
import datetime as dt
import json
import os
import sys

from blogbot.sources.sec_earnings import Sec, _ticker_map, SUBMISSIONS
from blogbot.sources.sec_weekly import earnings_filings, accepted_from_headers, session_of

ROOT = os.path.dirname(os.path.abspath(__file__))


def dedupe(filings):
    """한 분기에 2.02 공시가 여러 개면(45일 안) 나중 것을 남겨요.
    실적 발표 전에 '잠정 수치'나 '부문 재분류'를 2.02로 먼저 내는 회사가 있어서예요."""
    out = []
    for f in sorted(filings, key=lambda x: x["date"]):
        if out and (f["date"] - out[-1]["date"]).days < 45:
            out[-1] = f
            continue
        out.append(f)
    return out


def main():
    cfg = json.load(open("config.json", encoding="utf-8"))
    tickers = cfg["earnings"]["watchlist"]
    sec = Sec(os.environ.get("SEC_CONTACT_EMAIL", ""), app_name="MijangSigyeCalendarTrial")
    tmap = _ticker_map(sec)
    start, end = dt.date(2027, 1, 4), dt.date(2027, 2, 26)
    bt_start, bt_end = dt.date(2026, 10, 1), dt.date(2026, 11, 30)
    cal, back, missing = [], [], []
    sess_cache = {}

    def sess(cik, f):
        k = f["accession"]
        if k not in sess_cache:
            et = accepted_from_headers(sec, cik, k)
            sess_cache[k] = (session_of(et), et.isoformat() if et else None)
        return sess_cache[k]

    for t in tickers:
        t = t.upper()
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
        # 은행처럼 공시가 아주 많은 회사는 최근 목록이 몇 주치뿐이라, 옛 목록 파일도 읽어요.
        need = dt.date(2025, 9, 1)
        for extra in sub.get("filings", {}).get("files", []):
            try:
                if dt.date.fromisoformat(extra["filingTo"]) < need:
                    continue
                more = sec.get_json("https://data.sec.gov/submissions/" + extra["name"])
                raw += earnings_filings({"filings": {"recent": more}})
            except Exception as e:
                print(f"{t} 옛 목록 실패: {e}")
        fl = dedupe(raw)
        # 1) 앞으로 8주 예상
        for f in fl:
            pred = f["date"] + dt.timedelta(days=364)
            if start <= pred <= end:
                s, et = sess(cik, f)
                cal.append({"ticker": t, "company": sub.get("name") or name, "pred_us": pred.isoformat(),
                            "session": s, "last_us": f["date"].isoformat(), "last_et": et,
                            "last_acc": f["accession"], "cik": cik})
        # 2) 맞는지 재기
        for a in fl:
            if not (bt_start <= a["date"] <= bt_end):
                continue
            base = [p for p in fl if abs((a["date"] - p["date"]).days - 364) <= 28]
            if not base:
                back.append({"ticker": t, "actual": a["date"].isoformat(), "pred": None})
                continue
            p = min(base, key=lambda p: abs((a["date"] - p["date"]).days - 364))
            pred = p["date"] + dt.timedelta(days=364)
            sa, _ = sess(cik, a)
            sp, _ = sess(cik, p)
            back.append({"ticker": t, "actual": a["date"].isoformat(), "pred": pred.isoformat(),
                         "diff_days": (a["date"] - pred).days, "session_actual": sa, "session_pred": sp})
        print(f"{t} 완료")
    os.makedirs(os.path.join(ROOT, "result"), exist_ok=True)
    json.dump({"made_at": dt.datetime.now(dt.timezone.utc).isoformat(), "window": [start.isoformat(), end.isoformat()],
               "items": cal, "missing": missing}, open(os.path.join(ROOT, "result", "calendar.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    json.dump({"window": [bt_start.isoformat(), bt_end.isoformat()], "rows": back},
              open(os.path.join(ROOT, "result", "backtest.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"예상 {len(cal)}건, 비교 {len(back)}건, 못 찾음 {missing}")


if __name__ == "__main__":
    sys.exit(main())
