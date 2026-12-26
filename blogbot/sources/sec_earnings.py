"""미국 SEC 공시(8-K Item 2.02 = 실적 발표)에서 실적 자료를 가져오는 부분.

SEC는 무료로 자료를 쓰게 해 주지만, 프로그램 접속 때 User-Agent에
이름과 연락 메일을 넣고 초당 10건 이하로 요청하라고 합니다.
"""
import datetime as dt
import re
import time

from .. import http
from ..textutil import html_to_text

TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
SUBMISSIONS = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
ARCHIVE = "https://www.sec.gov/Archives/edgar/data/{cik}/{acc}/"
KST = dt.timezone(dt.timedelta(hours=9))


class Sec:
    def __init__(self, contact_email, app_name="KoreanEarningsNotes"):
        if not contact_email or "@" not in contact_email:
            raise RuntimeError("SEC_CONTACT_EMAIL(연락 메일)이 비어 있어요. GitHub Secrets에 넣어 주세요.")
        self.headers = {"User-Agent": f"{app_name} {contact_email}", "Accept-Encoding": "identity"}
        self._last = 0.0

    def _wait(self):
        gap = time.time() - self._last
        if gap < 0.2:  # 초당 5건 이하
            time.sleep(0.2 - gap)
        self._last = time.time()

    def get_json(self, url):
        self._wait()
        return http.get_json(url, headers=self.headers)

    def get_text(self, url):
        self._wait()
        _, raw = http.request("GET", url, headers=self.headers)
        return raw.decode("utf-8", "replace")


def _ticker_map(sec):
    data = sec.get_json(TICKERS_URL)
    out = {}
    for row in data.values():
        out[row["ticker"].upper()] = (int(row["cik_str"]), row["title"])
    return out


def _exhibit_name(names, primary):
    htm = [n for n in names if n.lower().endswith((".htm", ".html"))]
    pat = re.compile(r"(ex|exhibit)[-_]?99", re.I)
    ex = [n for n in htm if pat.search(n)]
    if ex:
        # 99.1을 먼저
        ex.sort(key=lambda n: (0 if re.search(r"99[-_.]?0?1(?!\d)", n) else 1, len(n)))
        return ex[0]
    return primary


def find_items(cfg, history_ids, contact_email, now=None, limit=1):
    """최근 실적 발표 공시를 찾아 돌려줍니다(관심 종목 순서가 우선)."""
    now = now or dt.datetime.now(KST)
    sec = Sec(contact_email)
    tmap = _ticker_map(sec)
    since = (now - dt.timedelta(days=cfg.get("lookback_days", 3))).date().isoformat()
    found = []
    for ticker in cfg["watchlist"]:
        t = ticker.upper()
        if t not in tmap:
            continue
        cik, name = tmap[t]
        try:
            sub = sec.get_json(SUBMISSIONS.format(cik=cik))
        except Exception as e:  # 한 회사 실패는 건너뜀
            print(f"[실적] {t} 공시 목록 실패: {e}")
            continue
        r = sub.get("filings", {}).get("recent", {})
        for i, form in enumerate(r.get("form", [])):
            if form not in ("8-K", "8-K/A"):
                continue
            if r["filingDate"][i] < since:
                break  # 최신순이라 더 볼 필요 없음
            if "2.02" not in (r.get("items", [""] * (i + 1))[i] or ""):
                continue
            acc = r["accessionNumber"][i]
            item_id = f"sec:{acc}"
            if item_id in history_ids:
                continue
            found.append({
                "id": item_id,
                "type": "earnings",
                "ticker": t,
                "cik": cik,
                "company": sub.get("name") or name,
                "accession": acc,
                "filing_date": r["filingDate"][i],
                "accepted": r.get("acceptanceDateTime", [""] * (i + 1))[i],
                "primary": r.get("primaryDocument", [""] * (i + 1))[i],
            })
            break
        if len(found) >= limit:
            break
    return found, sec


def build_material(item, sec, max_chars=60000):
    acc_nodash = item["accession"].replace("-", "")
    base = ARCHIVE.format(cik=item["cik"], acc=acc_nodash)
    idx = sec.get_json(base + "index.json")
    names = [x["name"] for x in idx.get("directory", {}).get("item", [])]
    doc = _exhibit_name(names, item["primary"])
    text = html_to_text(sec.get_text(base + doc))
    if len(text) > max_chars:
        text = text[:max_chars]
    accepted_kst = ""
    if item.get("accepted"):
        try:
            t = dt.datetime.fromisoformat(item["accepted"].replace("Z", "+00:00"))
            # SEC의 acceptanceDateTime은 'Z'가 붙어 있지만 실제로는 미국 동부시간입니다.
            accepted_kst = _et_to_kst(t.replace(tzinfo=None))
        except ValueError:
            pass
    return {
        "id": item["id"],
        "type": "earnings",
        "label": "실적 정리",
        "company": item["company"],
        "ticker": item["ticker"],
        "filing_date": item["filing_date"],
        "accepted_kst": accepted_kst,
        "source_url": base + item["accession"] + "-index.htm",
        "source_name": "미국 SEC 공시(8-K) 원문",
        "text": text,
    }


def _et_to_kst(naive_et):
    """미국 동부시간 → 한국시간 문자열(서머타임 반영)."""
    try:
        from zoneinfo import ZoneInfo
        aware = naive_et.replace(tzinfo=ZoneInfo("America/New_York"))
    except Exception:
        aware = naive_et.replace(tzinfo=dt.timezone(dt.timedelta(hours=-5)))
    k = aware.astimezone(KST)
    return k.strftime("%Y-%m-%d %H:%M")


SYSTEM = """당신은 미국 기업 실적 발표를 한국 개인 투자자에게 쉽게 정리하는 금융 기자입니다.
반드시 지킬 것:
- 주어진 원문(회사 실적 보도자료)에 있는 사실만 씁니다. 원문에 없는 숫자, 주가, 시장 예상치(컨센서스), 애널리스트 의견을 쓰지 않습니다.
- 숫자는 원문 숫자를 그대로 쓰거나, 달러 금액만 '억 달러'로 바꿉니다(예: $65.6 billion → 656억 달러). 원화로 바꾸지 않습니다. 직접 계산한 증가율·비율은 쓰지 않고, 원문에 적힌 증가율만 씁니다.
- 매수·매도 권유, 목표주가, 주가 전망을 쓰지 않습니다.
- 원문 문장을 길게 옮기지 말고 당신의 말로 풀어 씁니다. 경영진 말은 요지만 씁니다.
- 처음 보는 사람도 이해하게 용어(EPS, 가이던스 등)를 짧게 풀어 줍니다.
- 같은 내용을 되풀이하지 말고 문장은 짧게 씁니다. 인사말로 시작하지 않습니다.
- 결과는 JSON 하나로만 답합니다."""

FORMAT = """다음 형식의 JSON으로 답하세요.
{
  "title": "회사명(티커) 실적 정리: 핵심 한 줄 (60자 이내, 한국어)",
  "summary": "2~3문장 요약",
  "key_figures": [{"label": "매출", "value": "656억 달러", "change": "전년 대비 16% 증가(원문에 있을 때만)"}],
  "sections": [
    {"heading": "핵심 숫자 한눈에", "paragraphs": ["..."]},
    {"heading": "사업 부문별로 보면", "paragraphs": ["..."]},
    {"heading": "회사가 내놓은 다음 분기 전망", "paragraphs": ["원문에 전망이 없으면 '이번 발표에는 전망 숫자가 없었다'고 씁니다"]},
    {"heading": "이번 발표에서 눈여겨볼 점", "paragraphs": ["..."]},
    {"heading": "용어 풀이", "paragraphs": ["..."]}
  ],
  "labels": ["실적 정리", "티커", "회사 한글 이름"]
}
본문 전체는 한국어 1,500자 이상으로 씁니다."""


def prompt(material):
    head = (f"회사: {material['company']} ({material['ticker']})\n"
            f"공시 제출일(미국 날짜): {material['filing_date']}\n\n")
    return SYSTEM, head + FORMAT + "\n\n=== 원문 시작 ===\n" + material["text"] + "\n=== 원문 끝 ==="
