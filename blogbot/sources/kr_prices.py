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


def daily(key, code, begin, end, rows=1000):
    """code: 6자리 종목코드, begin/end: 'YYYYMMDD'. 날짜 오름차순 [{date,o,h,l,c,v,name}]."""
    key = key.strip()
    if "%" in key:  # 'Encoding' 키를 넣었으면 한 번 풀어서 써요
        key = urllib.parse.unquote(key)
    out = []
    for page in range(1, 6):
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
