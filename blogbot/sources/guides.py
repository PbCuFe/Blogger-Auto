"""기초 해설 글: topics/guides.json의 주제를 차례로 씁니다."""
import json
import os

from .. import charts

DEFAULT_LABEL = "주식시장 기본 상식"
CHART_LABEL = "쉽게 이해하는 차트"

SYSTEM = """당신은 미국 주식을 처음 시작하는 한국 사람에게 개념을 쉽게 설명하는 금융 해설가입니다.
반드시 지킬 것:
- 주어진 '사실' 목록에 있는 내용과 숫자만 사실로 씁니다. 목록에 없는 숫자, 날짜, 제도, 회사 정보는 쓰지 않습니다.
- 사실을 바탕으로 쉬운 예시를 들어 풀어 쓰되, 예시에는 숫자를 새로 만들지 말고 말로 설명합니다.
- 비유는 글 전체에서 한 번만 씁니다. 같은 내용을 다른 말로 되풀이하지 말고, 문장은 짧게 씁니다. '안녕하세요' 같은 인사로 시작하지 않습니다.
- 특정 종목 매수·매도 권유, 주가 전망, 수익 약속을 쓰지 않습니다.
- '무조건', '반드시 오른다', '확실한 수익' 같은 단정적인 말은 오해를 설명할 때도 그대로 옮겨 쓰지 않습니다.
- 사실 목록에 세금·법 내용이 있을 때만 '정확한 내용은 국세청이나 전문가에게 확인'하라고 덧붙입니다. 세금·법과 관계없는 주제(차트 등)에는 이 문장과 관련 질문을 넣지 않습니다.
- 결과는 JSON 하나로만 답합니다.

모든 글에 다음 세 가지를 꼭 넣습니다.
1. 개념 설명: 이 개념이 무엇인지 쉬운 말로 설명합니다.
2. 따라 해 보는 방법: 독자가 차트나 증권 앱, 공시 화면에서 직접 확인해 볼 수 있는 순서를 '1단계, 2단계'처럼 씁니다. 사실 목록에 없는 앱 메뉴 이름은 지어내지 않고, 사고파는 행동이 아니라 '찾아보고 확인하는' 연습만 씁니다.
3. 지금 알아야 하는 이유: 이걸 모르면 생기는 실수나, 알면 투자 판단이 어떻게 달라지는지 씁니다. 특정 종목이나 시장 전망은 쓰지 않습니다."""

# 같은 분류 안에서 글 틀을 차례로 돌려 씁니다. 어떤 틀로 썼는지는 state/history.json에 남겨요.
STYLES = [
    {"id": "explain", "name": "설명형",
     "guide": "개념을 처음부터 차근차근 풀어 주는 글입니다. 소제목 순서: 개념 설명 → 왜 중요한지 → 따라 해 보는 방법 → 지금 알아야 하는 이유 → 한 줄 정리."},
    {"id": "case", "name": "실제 사례형",
     "guide": "투자자가 흔히 겪는 상황 하나로 시작하는 글입니다. 실제 회사 이름, 날짜, 숫자는 사실 목록에 없으면 만들지 말고 '어떤 투자자가 ~했다'처럼 말로만 그립니다. 소제목 순서: 이런 상황 겪어 보셨나요 → 개념 설명 → 그 상황에서 따라 해 보는 방법 → 지금 알아야 하는 이유 → 한 줄 정리."},
    {"id": "myth", "name": "흔한 오해형",
     "guide": "이 개념에 대해 사람들이 흔히 잘못 아는 점 2~3개를 바로잡는 글입니다. 오해 내용도 사실 목록과 어긋나지 않게 씁니다. 소제목 순서: 흔한 오해 → 실제로는(개념 설명) → 제대로 확인하는 방법(따라 해 보기) → 지금 알아야 하는 이유 → 한 줄 정리."},
]


def pick_style(history, label):
    """같은 분류에서 마지막으로 쓴 틀 다음 틀을 고릅니다."""
    last = None
    for p in history.get("posts", []):
        if p.get("type") == "guide" and (p.get("label") or DEFAULT_LABEL) == label and p.get("style"):
            last = p["style"]
    ids = [x["id"] for x in STYLES]
    i = (ids.index(last) + 1) % len(STYLES) if last in ids else 0
    return STYLES[i]

FORMAT = """다음 형식의 JSON으로 답하세요.
{
  "title": "검색하는 사람이 알아보기 쉬운 제목 (60자 이내, 한국어)",
  "summary": "이 글에서 알 수 있는 것 2~3문장",
  "sections": [
    {"heading": "소제목", "paragraphs": ["단락", "단락"]}
  ],
  "faq": [{"q": "자주 묻는 질문", "a": "짧은 답"}],
  "labels": ["관련 단어", "관련 단어"]
}
소제목은 5~6개로 합니다. 소제목마다 단락을 2~3개 쓰고, 단락마다 3~4문장을 씁니다.
본문 전체는 띄어쓰기를 빼고 세어도 한국어 1,800자 이상이 되게 충분히 길게 씁니다. 짧게 줄이지 마세요.
길이를 채울 때는 같은 말을 되풀이하지 말고, 사실 목록 안에서 '왜 그런지', '헷갈리기 쉬운 점', '확인하는 순서'를 더 자세히 풀어 씁니다.
마지막 소제목은 '한 줄 정리'로 합니다."""


def load_topics(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)["topics"]


def find_items(cfg, history_ids, base_dir, limit=1):
    topics = load_topics(os.path.join(base_dir, cfg.get("file", "topics/guides.json")))
    order = cfg.get("order") or []
    rank = {name: i for i, name in enumerate(order)}
    # 분류 순서(guide_order)대로, 같은 분류 안에서는 파일 순서대로
    topics = sorted(enumerate(topics), key=lambda x: (rank.get(x[1].get("label") or DEFAULT_LABEL, len(rank)), x[0]))
    topics = [t for _, t in topics]
    only = cfg.get("only_label")
    out = []
    for t in topics:
        if only and (t.get("label") or DEFAULT_LABEL) != only:
            continue
        item_id = f"guide:{t['id']}"
        if item_id in history_ids:
            continue
        out.append({"id": item_id, "type": "guide", "topic": t})
        if len(out) >= limit:
            break
    return out


def _table_text(table):
    if not table:
        return ""
    return "\n" + " ".join(table["headers"]) + "\n" + "\n".join(" ".join(r) for r in table["rows"])


def build_material(item, history=None):
    t = item["topic"]
    label = t.get("label") or DEFAULT_LABEL
    style = pick_style(history or {}, label)
    return {
        "style": style["id"],
        "style_name": style["name"],
        "style_guide": style["guide"],
        "id": item["id"],
        "type": "guide",
        "label": label,
        "figure_html": charts.figure_for(t["id"]) if label == CHART_LABEL else "",
        "topic_title": t["title"],
        "facts": t["facts"],
        "table": t.get("table"),
        "text": t["title"] + "\n" + "\n".join(t["facts"]) + _table_text(t.get("table")),
    }


def prompt(material):
    facts = "\n".join(f"- {x}" for x in material["facts"])
    style = ""
    if material.get("table"):
        style += ("이 글의 요약 바로 아래에 프로그램이 만든 표('" + material["table"]["caption"] + "')가 들어가요. "
                  "본문에서 '위 표처럼' 하고 표를 가리켜도 좋고, 표의 내용과 다른 숫자는 쓰지 마세요.\n\n")
    if material.get("figure_html"):
        style += ("이 글의 요약 바로 아래에 개념을 보여 주는 예시 차트 그림이 들어가요. "
                  "본문에서 '위 그림처럼', '그림에서 보듯이'처럼 그림을 가리키며 어디를 보면 되는지 한두 번 짚어 주세요. "
                  "그림은 실제 종목이 아니라 가상의 예시예요.\n\n")
    if material.get("style_guide"):
        style += f"이번 글의 틀: {material['style_name']}\n{material['style_guide']}\n\n"
    return SYSTEM, (f"주제: {material['topic_title']}\n\n{style}사실 목록:\n{facts}\n\n" + FORMAT)
