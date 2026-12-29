"""자동 블로그 프로그램의 시작점.

사용법:
  python -m blogbot.main run      # 글 찾기 → AI 글쓰기 → 검사 → Blogger에 올리기
  python -m blogbot.main check    # 연결 확인만(글은 올리지 않음)
  python -m blogbot.main preview  # 올리지 않고 out/ 폴더에 HTML로 저장
  python -m blogbot.main preview --fixture   # 인터넷 없이 예시 자료로 시험
"""
import datetime as dt
import json
import os
import sys

from . import blogger, checks, gemini, render
from .sources import guides, sec_earnings, sec_weekly

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KST = dt.timezone(dt.timedelta(hours=9))


def load_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def save_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def env(name, required=True):
    v = os.environ.get(name, "").strip()
    if required and not v:
        raise RuntimeError(f"{name} 값이 비어 있어요. GitHub 저장소 Settings → Secrets에 넣어 주세요.")
    return v


def today_count(history, today):
    return sum(1 for p in history["posts"] if p.get("kst_date") == today and p.get("status") in ("draft", "published"))


def write_post(cfg, material, api_key, fixture=False):
    """AI 글쓰기 + 검사. 문제가 있으면 두 번까지 다시 쓰고, 가장 나은 글을 씁니다."""
    if material["type"] == "earnings":
        system, user = sec_earnings.prompt(material)
        min_chars = cfg["earnings"].get("min_chars", 1200)
        extra = [int(x) for x in material.get("filing_date", "").split("-") if x.isdigit()]
    else:
        system, user = guides.prompt(material)
        min_chars = cfg["guides"].get("min_chars", 1300)
        extra = []
    last = None
    best = None
    models = list(cfg["gemini_models"])
    for attempt in range(3):
        if fixture:
            model = "fixture"
            post = load_json(os.path.join(BASE, "tests", "fixtures", f"ai_{material['type']}.json"))
        else:
            hint = ""
            use_models = models
            if attempt > 0:
                hint = "\n\n주의: 지난번 글에 문제가 있었어요: " + "; ".join(last[1]) + "."
                if any("짧아요" in x for x in last[1]):
                    hint += (f" 이번에는 띄어쓰기를 빼고 {min_chars + 500}자 이상이 되게 훨씬 길게 쓰세요."
                             " 소제목마다 단락 3개, 단락마다 4문장 이상 쓰고, 사실 목록 안의 내용을 더 자세히 풀어 주세요.")
                    # 다시 쓸 때는 더 길게 잘 쓰는 일반 flash 모델을 먼저 써 봐요
                    use_models = sorted(models, key=lambda n: "lite" in n.lower())
                if any("숫자" in x for x in last[1]):
                    hint += " 원문에 있는 숫자만 쓰고 직접 계산하지 마세요."
            model, post = gemini.generate_json(api_key, use_models, system, user + hint)
        problems, bad = checks.check_post(post, material["text"], min_chars=min_chars, extra_allowed=extra)
        last = (post, problems, model)
        score = (len(problems), -len(checks.all_text(post)))
        if best is None or score < best[0]:
            best = (score, last)
        if not problems or fixture:
            break
    return best[1]


def run(mode, fixture=False):
    cfg = load_json(os.path.join(BASE, "config.json"))
    hist_path = os.path.join(BASE, "state", "history.json")
    history = load_json(hist_path, {"posts": []})
    ids = {p["id"] for p in history["posts"] if p.get("status") in ("draft", "published", "skipped")}
    now = dt.datetime.now(KST)
    today = now.date().isoformat()
    # GitHub 예약 실행은 몇 시간씩 밀려 자정을 넘기기도 해요. 새벽 6시 전에 돈 실행은,
    # 어제가 글 올리는 날인데 어제 글이 없으면 어제 몫으로 셉니다.
    late = cfg.get("late_run_until_hour_kst", 6)
    if mode == "run" and not fixture and now.hour < late:
        y = now - dt.timedelta(days=1)
        y_day = y.date().isoformat()
        y_ok = not (cfg.get("skip_sunday", True) and y.weekday() == 6) and y_day not in set(cfg.get("holidays_kr", []))
        if y_ok and today_count(history, y_day) == 0:
            print(f"새벽 실행이라 어제({y_day}) 몫으로 처리해요.")
            now = y.replace(hour=23, minute=59)
            today = y_day
    publish = cfg.get("publish_mode") == "publish"

    if mode == "check":
        return check(cfg)

    if mode == "run" and not fixture:
        if cfg.get("skip_sunday", True) and now.weekday() == 6:
            print(f"오늘({today})은 일요일이라 쉽니다.")
            return 0
        if today in set(cfg.get("holidays_kr", [])):
            print(f"오늘({today})은 공휴일이라 쉽니다.")
            return 0

    if mode == "run" and today_count(history, today) >= cfg.get("max_posts_per_day", 1):
        print(f"오늘({today}) 이미 {cfg.get('max_posts_per_day', 1)}편을 올려서 쉽니다.")
        return 0

    api_key = "" if fixture else env("GEMINI_API_KEY")
    materials = []

    # 0) 3번 분류: 금·토요일(한국)에 다음 주 어닝 예상 일정 (가장 먼저)
    wcfg = cfg.get("weekly_earnings", {})
    if wcfg.get("enabled") and not fixture and (mode == "preview" or now.weekday() in wcfg.get("weekdays_kst", [4, 5])):
        week_id = "weekly:" + sec_weekly.target_week(now)[0].isoformat()
        if week_id not in ids:
            try:
                wl = wcfg.get("watchlist") or cfg["earnings"]["watchlist"]
                week, items = sec_weekly.find_week({"watchlist": wl}, env("SEC_CONTACT_EMAIL"), now)
                if len(items) >= max(1, wcfg.get("min_companies", 1)):
                    title, html = sec_weekly.build_post(week, items, cfg)
                    materials.append({"id": week_id, "type": "weekly", "label": wcfg.get("label", "주간 어닝 일정"),
                                      "prebuilt_title": title, "prebuilt_html": html, "text": ""})
                else:
                    print(f"[주간] 다음 주 예상 기업이 {len(items)}곳뿐이라 이번 주는 건너뛰어요.")
            except Exception as e:
                print(f"[주간] 어닝 일정을 만들지 못했어요: {e}")

    # 1) 실적 정리 글
    if not materials and cfg["earnings"].get("enabled"):
        if fixture:
            m = load_json(os.path.join(BASE, "tests", "fixtures", "material_earnings.json"))
            materials.append(m)
        else:
            try:
                items, sec = sec_earnings.find_items(cfg["earnings"], ids, env("SEC_CONTACT_EMAIL"), now=now, limit=1)
                for it in items:
                    materials.append(sec_earnings.build_material(it, sec))
            except Exception as e:
                print(f"[실적] 공시를 가져오지 못했어요: {e}")

    # 2) 실적 글이 없고 오늘(한국 날짜) 아직 한 편도 없으면 기초 해설 글
    #    (GitHub 예약 실행은 몇 시간씩 늦게 돌 때가 있어서 시각으로 거르지 않아요)
    if (not materials or fixture) and cfg["guides"].get("enabled"):
        if fixture or mode == "preview" or today_count(history, today) == 0:
            gcfg = dict(cfg["guides"], order=cfg.get("guide_order", []))
            for it in guides.find_items(gcfg, ids, BASE, limit=1):
                materials.append(guides.build_material(it, history))
            if not any(m["type"] == "guide" for m in materials):
                print("[해설] 남은 주제가 없어요. topics/guides.json에 주제를 더해 주세요.")

    if not materials:
        print("오늘 올릴 글감이 없어요.")
        return 0

    token = None
    for material in materials[:1]:  # 하루 1편
        if material.get("prebuilt_html"):
            post, problems, model = {}, [], "none"
            html = material["prebuilt_html"]
            title = material["prebuilt_title"]
            labels = []
        else:
            post, problems, model = write_post(cfg, material, api_key, fixture=fixture)
            html = render.to_html(post, material, cfg, warnings=problems or None)
            title = post.get("title") or material.get("topic_title") or material.get("company")
            labels = [str(x)[:40] for x in (post.get("labels") or [])][:5]
        if material["label"] not in labels:
            labels.insert(0, material["label"])
        if problems:
            labels.append("검토필요")
        print(f"[글] {title} / 모델 {model} / 문제 {problems or '없음'}")

        if mode == "preview":
            out = os.path.join(BASE, "out")
            os.makedirs(out, exist_ok=True)
            fn = os.path.join(out, material["id"].replace(":", "_") + ".html")
            with open(fn, "w", encoding="utf-8") as f:
                f.write(f"<!doctype html><meta charset='utf-8'><title>{title}</title><h1>{title}</h1>\n{html}")
            print(f"미리보기 저장: {fn}")
            continue

        record = {"id": material["id"], "type": material["type"], "title": title,
                  "kst_date": today, "model": model, "problems": problems,
                  "label": material.get("label")}
        if material.get("style"):
            record["style"] = material["style"]
        if problems and publish:
            record["status"] = "skipped"
            print("문제가 있어서 공개 글로 올리지 않았어요.")
        else:
            if token is None:
                token = blogger.access_token(env("BLOGGER_CLIENT_ID"), env("BLOGGER_CLIENT_SECRET"),
                                             env("BLOGGER_REFRESH_TOKEN"))
            is_draft = (not publish) or bool(problems)
            res = blogger.insert_post(token, env("BLOGGER_BLOG_ID"), title, html, labels, is_draft)
            record.update({"status": "draft" if is_draft else "published",
                           "blogger_id": res.get("id"), "url": res.get("url", "")})
            print(f"올림: {'임시저장' if is_draft else '공개'} {res.get('url', '')}")
        history["posts"].append(record)
        save_json(hist_path, history)
    return 0


def check(cfg):
    ok = True
    try:
        token = blogger.access_token(env("BLOGGER_CLIENT_ID"), env("BLOGGER_CLIENT_SECRET"), env("BLOGGER_REFRESH_TOKEN"))
        b = blogger.get_blog(token, env("BLOGGER_BLOG_ID"))
        print(f"[확인] Blogger 연결 성공: {b.get('name')} ({b.get('url')})")
    except Exception as e:
        ok = False
        print(f"[확인] Blogger 연결 실패: {e}")
    try:
        model, data = gemini.generate_json(env("GEMINI_API_KEY"), cfg["gemini_models"],
                                           "JSON으로만 답하세요.", '{"ok": true} 를 그대로 돌려주세요.')
        print(f"[확인] 제미나이 연결 성공: 모델 {model}")
    except Exception as e:
        ok = False
        print(f"[확인] 제미나이 연결 실패: {e}")
    if cfg["earnings"].get("enabled"):
        try:
            sec = sec_earnings.Sec(env("SEC_CONTACT_EMAIL"))
            n = len(sec_earnings._ticker_map(sec))
            print(f"[확인] SEC 연결 성공: 종목 {n}개")
        except Exception as e:
            ok = False
            print(f"[확인] SEC 연결 실패: {e}")
    return 0 if ok else 1


if __name__ == "__main__":
    args = sys.argv[1:]
    mode = args[0] if args else "run"
    if mode not in ("run", "check", "preview"):
        print(__doc__)
        sys.exit(2)
    try:
        sys.exit(run(mode, fixture="--fixture" in args))
    except Exception as e:
        print(f"오류: {e}")
        sys.exit(1)
