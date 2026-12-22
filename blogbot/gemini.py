"""제미나이(Gemini) API로 글 초안을 만드는 부분.

모델 이름은 자주 바뀌어서 config.json의 목록을 차례로 시도하고,
모두 없으면 지금 쓸 수 있는 Flash 계열 모델을 찾아서 씁니다.
"""
import json

from . import http

API = "https://generativelanguage.googleapis.com/v1beta"


def _call(model, api_key, system_text, user_text, temperature):
    url = f"{API}/models/{model}:generateContent"
    body = {
        "systemInstruction": {"parts": [{"text": system_text}]},
        "contents": [{"role": "user", "parts": [{"text": user_text}]}],
        "generationConfig": {
            "temperature": temperature,
            "responseMimeType": "application/json",
            "maxOutputTokens": 8192,
        },
    }
    data = http.post_json(url, headers={"x-goog-api-key": api_key}, data=body, timeout=180)
    try:
        parts = data["candidates"][0]["content"]["parts"]
    except (KeyError, IndexError):
        raise RuntimeError("AI 응답이 비어 있어요: " + json.dumps(data, ensure_ascii=False)[:300])
    return "".join(p.get("text", "") for p in parts)


def _discover(api_key):
    data = http.get_json(f"{API}/models?pageSize=200", headers={"x-goog-api-key": api_key})
    names = []
    for m in data.get("models", []):
        if "generateContent" not in m.get("supportedGenerationMethods", []):
            continue
        name = m.get("name", "").replace("models/", "")
        low = name.lower()
        if "flash" in low and not any(x in low for x in ("tts", "image", "live", "audio", "embed")):
            names.append(name)
    # 'lite'를 먼저(무료 한도가 넉넉한 편), 그다음 일반 flash
    names.sort(key=lambda n: (0 if "lite" in n.lower() else 1, "preview" in n.lower(), n))
    return names


def generate_json(api_key, models, system_text, user_text, temperature=0.4):
    """JSON 글 초안을 돌려줍니다. (사용한 모델 이름, dict)"""
    tried = []
    candidates = list(models)
    discovered = False
    i = 0
    while i < len(candidates):
        model = candidates[i]
        i += 1
        if model in tried:
            continue
        tried.append(model)
        try:
            text = _call(model, api_key, system_text, user_text, temperature)
            return model, parse_json(text)
        except http.HttpError as e:
            if e.status in (400, 404, 429, 500, 503):
                if e.status == 400 and "API key" in e.body:
                    raise RuntimeError("제미나이 API 키가 맞지 않아요.") from e
                if i >= len(candidates) and not discovered:
                    discovered = True
                    candidates.extend(_discover(api_key))
                continue
            raise
        except ValueError:
            continue
    raise RuntimeError("쓸 수 있는 제미나이 모델을 찾지 못했어요. 시도한 모델: " + ", ".join(tried))


def parse_json(text):
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.lower().startswith("json"):
            text = text[4:]
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end < 0:
        raise ValueError("JSON이 아니에요")
    return json.loads(text[start:end + 1])
