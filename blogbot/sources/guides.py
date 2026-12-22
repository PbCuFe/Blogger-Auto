"""기초 해설 글: topics/guides.json의 주제를 차례로 씁니다."""
import json
import os

SYSTEM = """당신은 미국 주식을 처음 시작하는 한국 사람에게 개념을 쉽게 설명하는 금융 해설가입니다.
반드시 지킬 것:
- 주어진 '사실' 목록에 있는 내용과 숫자만 사실로 씁니다. 목록에 없는 숫자, 날짜, 제도, 회사 정보는 쓰지 않습니다.
- 사실을 바탕으로 쉬운 예시와 비유를 들어 풀어 쓰되, 예시에는 숫자를 새로 만들지 말고 말로 설명합니다.
- 특정 종목 매수·매도 권유, 주가 전망, 수익 약속을 쓰지 않습니다.
- 세금·법 내용은 '정확한 내용은 국세청이나 전문가에게 확인'하라고 덧붙입니다.
- 결과는 JSON 하나로만 답합니다."""

FORMAT = """다음 형식의 JSON으로 답하세요.
{
  "title": "검색하는 사람이 알아보기 쉬운 제목 (60자 이내, 한국어)",
  "summary": "이 글에서 알 수 있는 것 2~3문장",
  "sections": [
    {"heading": "소제목", "paragraphs": ["단락", "단락"]}
  ],
  "faq": [{"q": "자주 묻는 질문", "a": "짧은 답"}],
  "labels": ["기초 해설", "관련 단어"]
}
소제목은 4~6개, 본문 전체는 한국어 1,800자 이상으로 씁니다. 마지막 소제목은 '한 줄 정리'로 합니다."""


def load_topics(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)["topics"]


def find_items(cfg, history_ids, base_dir, limit=1):
    topics = load_topics(os.path.join(base_dir, cfg.get("file", "topics/guides.json")))
    out = []
    for t in topics:
        item_id = f"guide:{t['id']}"
        if item_id in history_ids:
            continue
        out.append({"id": item_id, "type": "guide", "topic": t})
        if len(out) >= limit:
            break
    return out


def build_material(item):
    t = item["topic"]
    return {
        "id": item["id"],
        "type": "guide",
        "label": "기초 해설",
        "topic_title": t["title"],
        "facts": t["facts"],
        "text": t["title"] + "\n" + "\n".join(t["facts"]),
    }


def prompt(material):
    facts = "\n".join(f"- {x}" for x in material["facts"])
    return SYSTEM, (f"주제: {material['topic_title']}\n\n사실 목록:\n{facts}\n\n" + FORMAT)
