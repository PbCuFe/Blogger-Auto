"""올리기 전에 글 품질을 검사하는 부분.

가장 중요한 검사는 '글 속 숫자가 원문 자료에 실제로 있는지'예요.
AI가 숫자를 지어내면 글을 올리지 않습니다.
"""
import math
import re

from .textutil import numbers_in

BANNED = [
    "매수 추천", "매도 추천", "매수하세요", "매도하세요", "사세요", "파세요",
    "목표주가", "목표가", "수익 보장", "무조건 오", "반드시 오", "급등 예상",
    "지금 사야", "추천 종목", "리딩방",
]


def all_text(post):
    parts = [post.get("title", ""), post.get("summary", "")]
    for f in post.get("key_figures", []) or []:
        parts += [str(f.get("label", "")), str(f.get("value", "")), str(f.get("change", ""))]
    for s in post.get("sections", []) or []:
        parts.append(str(s.get("heading", "")))
        parts += [str(p) for p in s.get("paragraphs", []) or []]
    for qa in post.get("faq", []) or []:
        parts += [str(qa.get("q", "")), str(qa.get("a", ""))]
    return "\n".join(parts)


def _is_free_number(v, raw):
    # 순서·분기·개수 같은 작은 정수, 연도는 원문 대조 없이 허용
    if v.is_integer() and 0 <= v <= 12 and "." not in raw:
        return True
    if v.is_integer() and 1990 <= v <= 2100:
        return True
    return False


def _matches(g, source_vals, tol):
    if g == 0:
        return 0.0 in source_vals
    for s in source_vals:
        if s == 0:
            continue
        ratio = g / s
        k = round(math.log10(abs(ratio)))
        if -4 <= k <= 4 and abs(ratio / (10 ** k) - 1) <= tol:
            return True
    return False


def unverified_numbers(post, source_text, extra_allowed=(), tol=0.01):
    source_vals = {v for _, v in numbers_in(source_text)}
    source_vals |= {float(x) for x in extra_allowed}
    bad = []
    for raw, v in numbers_in(all_text(post)):
        if _is_free_number(v, raw):
            continue
        if not _matches(v, source_vals, tol):
            bad.append(raw)
    # 같은 숫자는 한 번만
    seen, out = set(), []
    for b in bad:
        if b not in seen:
            seen.add(b)
            out.append(b)
    return out


def check_post(post, source_text, *, min_chars, extra_allowed=()):
    problems = []
    title = (post.get("title") or "").strip()
    if not title:
        problems.append("제목이 없어요")
    elif len(title) > 80:
        problems.append("제목이 너무 길어요")
    if not post.get("sections"):
        problems.append("본문 단락이 없어요")
    text = all_text(post)
    body_len = len(re.sub(r"\s", "", text))
    if body_len < min_chars:
        problems.append(f"본문이 짧아요({body_len}자 < {min_chars}자)")
    for w in BANNED:
        if w in text:
            problems.append(f"투자 권유로 보일 수 있는 표현: {w}")
    bad = unverified_numbers(post, source_text, extra_allowed)
    if bad:
        problems.append("원문에서 확인 안 된 숫자: " + ", ".join(bad[:10]))
    return problems, bad
