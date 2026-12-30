"""한국 주식 하루 시세(공공데이터포털 금융위원회_주식시세정보).

이용허락: 공공누리 제1유형(출처표시) — 글에 '출처: 금융위원회(공공데이터포털)'를 적어요.
2020년 1월 2일 거래분부터 있고, 다음 영업일 오후 1시 이후에 갱신돼요.
"""
import urllib.parse

from .. import http

# 서비스 주소가 바뀔 때가 있어서 새 주소(V3)부터 차례로 시도해요.
APIS = [
    "https://apis.data.go.kr/1160100/GetStockSecuritiesInfoService_V3/getStockPriceInfo_V3",  # 2026-12 확인한 주소
    "https://apis.data.go.kr/1160100/GetStockSecuritiesInfoService_V3/getStockPriceInfo",
    "https://apis.data.go.kr/1160100/GetStockSecuritiesInfoService/getStockPriceInfo",
    "https://apis.data.go.kr/1160100/service/GetStockSecuritiesInfoService/getStockPriceInfo",
    "http://apis.data.go.kr/1160100/service/GetStockSecuritiesInfoService/getStockPriceInfo",
]
SOURCE = "금융위원회 주식시세정보(공공데이터포털)"


def _num(v):
    try:
        return float(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return None


_good_api = []


def _page(key, code, begin, end, page, rows):
    q = {"serviceKey": key, "resultType": "json", "numOfRows": rows, "pageNo": page,
         "likeSrtnCd": code, "beginBasDt": begin, "endBasDt": end}
    last = None
    for api in (_good_api or APIS):
        try:
            data = http.get_json(api + "?" + urllib.parse.urlencode(q), timeout=60)
            if not _good_api:
                _good_api.append(api)
            return data
        except http.HttpError as e:
            last = e
            if "NO_OPENAPI_SERVICE" in (e.body or ""):
                continue
            raise
    raise last


def daily(key, code, begin, end, rows=500):
    """code: 6자리 종목코드, begin/end: 'YYYYMMDD'. 날짜 오름차순 [{date,o,h,l,c,v,name}]."""
    key = key.strip()
    if "%" in key:  # 'Encoding' 키를 넣었으면 한 번 풀어서 써요
        key = urllib.parse.unquote(key)
    out = []
    for page in range(1, 9):
        data = _page(key, code, begin, end, page, rows)
        body = data.get("response", {}).get("body", {})
        items = (body.get("items") or {}).get("item") or []
        if isinstance(items, dict):
            items = [items]
        for it in items:
            if it.get("srtnCd") != code:
                continue
            out.append({"date": it.get("basDt"), "name": it.get("itmsNm"),
                        "o": _num(it.get("mkp")), "h": _num(it.get("hipr")), "l": _num(it.get("lopr")),
                        "c": _num(it.get("clpr")), "v": _num(it.get("trqu"))})
        total = int(body.get("totalCount") or 0)
        if page * rows >= total or not items:
            break
    out = [r for r in out if r["c"] and r["o"] and r["h"] and r["l"]]
    out.sort(key=lambda x: x["date"])
    return out


# ---------------------------------------------------------------- 저장해 두고 쓰기
# 공공데이터포털이 느릴 때가 많아서, 받은 시세를 state/kr_prices/종목코드.json에 저장해 두고 씁니다.
# (공공누리 제1유형: 출처를 적으면 다시 써도 되는 자료예요.)
import datetime as _dt
import json as _json
import os as _os
import time as _time

CACHE_DIR = _os.path.join(_os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))), "state", "kr_prices")
FIRST = "20200102"


def _path(code):
    return _os.path.join(CACHE_DIR, f"{code}.json")


def load_cache(code):
    try:
        with open(_path(code), encoding="utf-8") as f:
            d = _json.load(f)
    except FileNotFoundError:
        return {"code": code, "name": "", "rows": [], "synced_to": ""}
    return d


def save_cache(d):
    _os.makedirs(CACHE_DIR, exist_ok=True)
    with open(_path(d["code"]), "w", encoding="utf-8") as f:
        _json.dump(d, f, ensure_ascii=False, separators=(",", ":"))


def sync(key, code, until, deadline=None, log=print):
    """저장본을 until(YYYYMMDD)까지 채워요. 한 번에 반년씩 받아요. 다 채우면 True."""
    d = load_cache(code)
    start = d["synced_to"] or FIRST
    cur = _dt.datetime.strptime(start, "%Y%m%d").date()
    if d["synced_to"]:
        cur += _dt.timedelta(days=1)
    end = _dt.datetime.strptime(until, "%Y%m%d").date()
    have = {r[0] for r in d["rows"]}
    while cur <= end:
        if deadline and _time.time() > deadline:
            save_cache(d)
            return False
        stop = min(end, cur + _dt.timedelta(days=182))
        rows = daily(key, code, cur.strftime("%Y%m%d"), stop.strftime("%Y%m%d"), rows=200)
        for r in rows:
            if r["date"] not in have:
                d["rows"].append([r["date"], r["o"], r["h"], r["l"], r["c"], r["v"]])
                have.add(r["date"])
            d["name"] = r["name"] or d["name"]
        d["rows"].sort()
        d["synced_to"] = stop.strftime("%Y%m%d")
        cur = stop + _dt.timedelta(days=1)
    save_cache(d)
    return True


def cached(code, begin, end):
    d = load_cache(code)
    return [{"date": r[0], "name": d["name"], "o": r[1], "h": r[2], "l": r[3], "c": r[4], "v": r[5]}
            for r in d["rows"] if begin <= r[0] <= end]
