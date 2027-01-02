"""자동 블로그 프로그램의 시작점.

사용법:
  python -m blogbot.main run      # 글 찾기 → AI 글쓰기 → 검사 → Blogger에 올리기
  python -m blogbot.main check    # 연결 확인만(글은 올리지 않음)
  python -m blogbot.main preview  # 올리지 않고 out/ 폴더에 HTML로 저장
  python -m blogbot.main addfig   # 만들어 둔 차트 글에 예시 그림 넣기
  python -m blogbot.main preview --fixture   # 인터넷 없이 예시 자료로 시험
"""
import datetime as dt
import json
import os
import re
import time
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


DONE = ("draft", "published")


def slots_for(cfg, gen_date):
    """이 날(한국 날짜) 미리 만들어 둘 글 목록. 각 글은 언제 올릴 글인지(for_date)를 가져요."""
    out = []
    for s in cfg.get("schedule", {}).get(str(gen_date.weekday()), []):
        for_date = gen_date + dt.timedelta(days=s.get("days_ahead", 1))
        out.append({"kind": s["kind"], "label": s["label"], "for_date": for_date.isoformat(),
                    "fallback_label": s.get("fallback_label"),
                    "key": f"{for_date.isoformat()}:{s['label']}"})
    return out


def done_slots(history):
    return {p["slot"] for p in history["posts"] if p.get("slot") and p.get("status") in DONE}


def real_cases_html(cfg, topic_id, fixture=False):
    """차트 글이면 한국 주식 실제 과거 사례 그림을 붙여요. 실패해도 글은 그대로 만들어요."""
    rc = cfg.get("real_cases") or {}
    key = "" if fixture else env("DATA_GO_KR_KEY", required=False)
    if not (rc.get("enabled") and key):
        return ""
    try:
        from . import real_cases
        kind = (rc.get("topics") or {}).get(topic_id)
        if kind:
            seed = sum(ord(ch) for ch in topic_id)
            return real_cases.section(real_cases.cases_for(rc, key, kind, seed=seed))
        picked = (rc.get("picked") or {}).get(topic_id) or []
        return real_cases.section(real_cases.picked_figures(key, picked)) if picked else ""
    except Exception as e:
        print(f"[실제 사례] 만들지 못했어요(글은 그대로 올려요): {str(e)[:200]}")
        return ""


def pending_slots(cfg, history, now, live=True):
    """지금 만들어야 할 글 목록. live가 아니면(미리보기) 오늘 몫, 없으면 금요일 몫을 보여 줘요."""
    today = now.date().isoformat()
    gen_days = [now.date() - dt.timedelta(days=1), now.date()]
    if not live:
        gen_days = [now.date()] if slots_for(cfg, now.date()) else [now.date() + dt.timedelta(days=(4 - now.weekday()) % 7)]
    done = done_slots(history)
    todo = []
    for g in gen_days:
        for sl in slots_for(cfg, g):
            if sl["key"] in done or any(x["key"] == sl["key"] for x in todo):
                continue
            if live and sl["for_date"] < today:
                continue  # 올릴 날이 이미 지난 글은 만들지 않아요
            todo.append(sl)
    return todo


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
                if any("투자 권유" in x for x in last[1]):
                    hint += (" 투자 권유로 보이는 표현은 '흔한 오해'를 소개할 때도 그대로 쓰지 말고,"
                             " '항상 오르는 건 아니에요'처럼 다른 말로 바꾸세요.")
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
    publish = cfg.get("publish_mode") == "publish"

    if mode == "check":
        return check(cfg)
    if mode == "addfig":
        return add_figures(cfg, history, hist_path)
    if mode == "fixfig":
        return fix_figures(cfg, history, hist_path)
    if mode == "textfix":
        # state/textfix.json: {"글 id 끝부분": [["바꿀 글", "새 글"], ...]} — 정확히 한 번 나오는 것만 바꿔요
        fixes = load_json(os.path.join(BASE, "state", "textfix.json"), {})
        token = blogger.access_token(env("BLOGGER_CLIENT_ID"), env("BLOGGER_CLIENT_SECRET"), env("BLOGGER_REFRESH_TOKEN"))
        for p in history["posts"]:
            pairs = next((v for k, v in fixes.items() if p["id"].endswith(k)), None)
            if not pairs or not p.get("blogger_id"):
                continue
            post = blogger.get_post(token, env("BLOGGER_BLOG_ID"), p["blogger_id"])
            if post.get("status") == "LIVE":
                print(f"[문장] 공개된 글이라 건너뜀: {post.get('title')}")
                continue
            html = post.get("content", "")
            done = 0
            for old, new in pairs:
                c = html.count(old)
                if c == 1:
                    html = html.replace(old, new)
                    done += 1
                else:
                    print(f"[문장] {c}번 나와서 건너뜀: {old[:40]}")
            if done:
                res = blogger.patch_content(token, env("BLOGGER_BLOG_ID"), p["blogger_id"], html)
                print(f"[문장] {post.get('title')}: {done}곳 고침 (상태 {res.get('status')})")
        return 0
    if mode in ("weeklyredo", "delold"):
        token = blogger.access_token(env("BLOGGER_CLIENT_ID"), env("BLOGGER_CLIENT_SECRET"), env("BLOGGER_REFRESH_TOKEN"))
        bid = env("BLOGGER_BLOG_ID")
        if mode == "delold":
            # 검수에서 날짜가 틀린 것으로 확인된 옛 어닝 임시저장 글만 지워요(사용자 허락 2027-01-02)
            for p in history["posts"]:
                if p["id"] == "weekly:2027-01-04" and p.get("status") == "withdrawn" and p.get("blogger_id"):
                    post = blogger.get_post(token, bid, p["blogger_id"])
                    if post.get("status") == "DRAFT" and "주요 기업 실적 발표 예상 일정" in (post.get("title") or ""):
                        blogger.delete_post(token, bid, p["blogger_id"])
                        p["status"] = "deleted"
                        print(f"[삭제] {post.get('title')} 지움")
                    else:
                        print(f"[삭제] 조건이 맞지 않아 안 지움: {post.get('title')} {post.get('status')}")
            save_json(hist_path, history)
            return 0
        # 예약해 둔 주간 어닝 글을 새 기준으로 다시 만들어 내용·제목만 바꿔요(예약 시각 그대로)
        p = next(x for x in history["posts"] if x["id"] == "weekly:2027-01-04" and x.get("status") == "draft")
        post = blogger.get_post(token, bid, p["blogger_id"])
        old = post.get("content", "")
        print(f"[다시] 지금 글: {post.get('title')} 상태 {post.get('status')} 예약 {post.get('published')} 길이 {len(old)}")
        expect = os.environ.get("REDO_EXPECT_LEN")
        if expect and abs(len(old) - int(expect)) > 40:
            print("[다시] 글이 손으로 고쳐진 것 같아 바꾸지 않았어요")
            return 1
        for_dt = dt.datetime.fromisoformat("2027-01-02").replace(hour=12, tzinfo=KST)
        wcfg = cfg["weekly_earnings"]
        wl = weekly_watchlist(cfg) + (sec_extra_tickers(for_dt) if wcfg.get("include_sec_listed") else [])
        week, items = sec_weekly.find_week({"watchlist": sorted(set(wl)), "confirmed": wcfg.get("confirmed") or {}},
                                           env("SEC_CONTACT_EMAIL"), for_dt)
        title, html = sec_weekly.build_post(week, items, dict(cfg, sp500=weekly_watchlist(cfg)))
        html = thumb_html(cfg, p["label"], title) + html
        from .charts import as_img
        html = as_img(html)
        res = blogger.patch_fields(token, bid, p["blogger_id"], title=title, content=html)
        print(f"[다시] {len(items)}곳으로 바꿈: {res.get('title')} 상태 {res.get('status')} 예약 {res.get('published')} 길이 {len(res.get('content') or '')}")
        print("[다시] 회사: " + " ".join(f"{it['ticker']}({it['kst_date']})" for it in items))
        p["title"] = title
        save_json(hist_path, history)
        return 0
    if mode == "eftstest":
        from .sources import sec_earnings
        sec = sec_earnings.Sec(env("SEC_CONTACT_EMAIL"))
        week = sec_weekly.target_week(dt.datetime(2027, 1, 1, 9, 0, tzinfo=KST))
        ciks = sec_weekly.last_year_reporters(sec, week)
        lm = sec_weekly.listed_map(sec)
        listed = sorted(lm[c][0] for c in ciks if c in lm)
        print(f"[EFTS] 작년 같은 주 2.02 공시 회사 {len(ciks)}곳, 그중 상장 {len(listed)}곳: {' '.join(listed)}")
        week2, items = sec_weekly.find_week({"watchlist": sorted(set(listed) | set(weekly_watchlist(cfg))), "confirmed": cfg["weekly_earnings"].get("confirmed") or {}},
                                            env("SEC_CONTACT_EMAIL"), dt.datetime(2027, 1, 1, 9, 0, tzinfo=KST))
        for it in items:
            kd, desc = sec_weekly.kst_slot(it["us_date"], it["session"])
            r = it["rows"][0] if it["rows"] else None
            print(f"   {it['ticker']} {it['company']} 최근분기 {r['end'] if r else '-'} 미국 {it['us_date']} → {kd} {desc} 확정 {it.get('confirmed')} 분기 {len(it['rows'])}")
        return 0
    if mode == "weeklytest":
        # 주간 어닝 예상을 글 없이 기록에만 보여 줘요(몇 주 치)
        from .sources import sec_earnings
        wl = weekly_watchlist(cfg)
        for k in range(int(os.environ.get("TEST_WEEKS", "1"))):
            fake_now = dt.datetime(2027, 1, 1, 9, 0, tzinfo=KST) + dt.timedelta(days=7 * k)
            week, items = sec_weekly.find_week({"watchlist": wl}, env("SEC_CONTACT_EMAIL"), fake_now)
            print(f"[시험] {week[0]}~{week[-1]}: {len(items)}곳")
            for it in items:
                kd, desc = sec_weekly.kst_slot(it["us_date"], it["session"])
                r = it["rows"][0] if it["rows"] else None
                print(f"   {it['ticker']} 미국 {it['us_date']} → 한국 {kd} {desc} / 작년 {it['last_date']} {it['last_kst']} / "
                      f"최근분기 {r['end'] if r else '-'} 매출 {r['revenue'] if r else '-'} EPS {r['eps'] if r else '-'} (분기 {len(it['rows'])}개)")
        sec = sec_earnings.Sec(env("SEC_CONTACT_EMAIL"))
        tmap = sec_earnings._ticker_map(sec)
        for t in ("TSLA", "ABBV", "GS", "NVDA", "JPM"):
            cik = tmap[t][0]
            rows = sec_weekly.past_quarters(sec.get_json(sec_weekly.FACTS.format(cik=cik)))
            print(f"[실적] {t}: " + "; ".join(f"{r['end']} 매출 {r['revenue']/1e8:,.1f}억{'*' if r['revenue_derived'] else ''} EPS {r['eps']}" for r in rows))
        return 0
    if mode == "dump":
        # 글 내용을 기록에 보여 줘요(글은 안 바꿔요). DUMP_POSTS에 글 id 끝부분(예: 2027-01-04)
        token = blogger.access_token(env("BLOGGER_CLIENT_ID"), env("BLOGGER_CLIENT_SECRET"), env("BLOGGER_REFRESH_TOKEN"))
        want = [x for x in os.environ.get("DUMP_POSTS", "").split(",") if x]
        for p in history["posts"]:
            if p.get("blogger_id") and p.get("status") not in ("deleted", "withdrawn") and any(p["id"].endswith(w) for w in want):
                post = blogger.get_post(token, env("BLOGGER_BLOG_ID"), p["blogger_id"])
                print(f"[내용] {post.get('title')} 상태 {post.get('status')} 예약 {post.get('published')} 라벨 {post.get('labels')}")
                html = post.get("content", "")
                for k in range(0, len(html), 3000):
                    print("[HTML] " + html[k:k + 3000].replace("\n", " "))
        return 0
    if mode == "addthumb":
        return add_thumbs(cfg, history, hist_path)
    if mode in ("pngfig", "pngmake", "addthumb", "dump", "weeklytest", "textfix", "eftstest", "weeklyredo", "delold"):
        return png_figures(cfg, history, hist_path, patch=(mode == "pngfig"))
    if mode == "inspect":
        # 차트 글 안의 그림이 Blogger에서 어떻게 저장돼 있는지 살펴봐요(글은 안 바꿔요)
        import re
        token = blogger.access_token(env("BLOGGER_CLIENT_ID"), env("BLOGGER_CLIENT_SECRET"), env("BLOGGER_REFRESH_TOKEN"))
        for p in history["posts"]:
            if p.get("label") != guides.CHART_LABEL or not p.get("blogger_id"):
                continue
            post = blogger.get_post(token, env("BLOGGER_BLOG_ID"), p["blogger_id"])
            html = post.get("content", "")
            print(f"[검사] {post.get('title')} ({post.get('status')}) 길이 {len(html)}")
            for k, m in enumerate(re.finditer(r"<svg[^>]*>", html)):
                body = html[m.end():m.end() + 30000]
                end = body.find("</svg>")
                inner = body[:end if end >= 0 else 0]
                print(f"  그림{k}: 여는태그 {m.group(0)[:260]}")
                print(f"     안쪽 길이 {len(inner)}, rect {inner.count('<rect')}, text {inner.count('<text')}, line {inner.count('<line')}")
        return 0
    if mode == "addcases":
        return add_cases(cfg, history, hist_path)
    if mode == "krsync":
        # 한국 시세 저장본 채우기: 한 번에 12분까지만 받고, 다음 실행이 이어서 받아요
        import time
        from .sources import kr_prices
        key = env("DATA_GO_KR_KEY")
        until = (now.date() - dt.timedelta(days=1)).strftime("%Y%m%d")
        deadline = time.time() + 12 * 60
        done = 0
        for code in (cfg.get("real_cases") or {}).get("universe", []):
            try:
                ok = kr_prices.sync(key, code, until, deadline=deadline)
            except Exception as e:
                print(f"[저장] {code} 받다가 멈춤(다음에 이어서): {str(e)[:120]}", flush=True)
                continue
            d = kr_prices.load_cache(code)
            print(f"[저장] {code} {d['name']} {len(d['rows'])}일치 (~{d['synced_to']})", flush=True)
            if not ok:
                break
            done += 1
        print(f"[저장] 다 채운 종목 {done}개")
        return 0
    if mode == "cupscan":
        from . import real_cases
        uni = (cfg.get("real_cases") or {}).get("universe", [])
        part = os.environ.get("SCAN_PART", "")
        codes = uni[: len(uni) // 2] if part == "1" else uni[len(uni) // 2:] if part == "2" else uni
        cands = real_cases.scan_cups(cfg.get("real_cases") or {}, env("DATA_GO_KR_KEY"), codes=codes)
        print(f"[후보] 컵앤핸들 후보 {len(cands)}개")
        for c in cands:
            print(f"=====CUP {c['code']} {c['name']} {c['date']} {c['after40']}=====")
            print("METRICS " + json.dumps(c["metrics"], ensure_ascii=False))
            print(c["svg"])
            print("=====END=====")
        return 0
    if mode == "casepreview":
        # 실제 사례 그림 미리보기: 로그에 그림을 찍기만 하고 글은 올리지 않아요
        rc = cfg.get("real_cases") or {}
        only = os.environ.get("CASE_TOPIC", "")
        tids = [(t, "picked") for t in (rc.get("picked") or {})] + list((rc.get("topics") or {}).items())
        for tid, kind in tids:
            if only and tid != only:
                continue
            html = real_cases_html(cfg, tid)
            print(f"=====CASE {tid} {kind} {'있음' if html else '없음'}=====")
            if html:
                print(html)
                print("=====END=====")
        return 0

    # 올릴 날 하루 전에 미리 만들어요(config.json의 schedule).
    # GitHub 예약 실행은 몇 시간씩 밀려 자정을 넘기기도 해서, 어제 몫이 빠졌으면 같이 만들어요.
    # 공휴일과 상관없이 schedule대로 만들어요.
    todo = pending_slots(cfg, history, now, live=(mode == "run" and not fixture))
    if not todo:
        print(f"오늘({today})은 미리 만들 글이 없거나 이미 다 만들었어요.")
        return 0

    api_key = "" if fixture else env("GEMINI_API_KEY")
    materials = []
    taken = set(ids)
    for sl in todo:
        m = None
        if sl["kind"] == "weekly":
            wcfg = cfg.get("weekly_earnings", {})
            for_dt = dt.datetime.fromisoformat(sl["for_date"]).replace(hour=12, tzinfo=KST)
            week_id = "weekly:" + sec_weekly.target_week(for_dt)[0].isoformat()
            if wcfg.get("enabled") and not fixture and week_id not in taken:
                try:
                    wl = weekly_watchlist(cfg)
                    if wcfg.get("include_sec_listed"):
                        wl = wl + sec_extra_tickers(for_dt)
                    week, items = sec_weekly.find_week({"watchlist": wl, "confirmed": wcfg.get("confirmed") or {}},
                                                       env("SEC_CONTACT_EMAIL"), for_dt)
                    if len(items) >= max(1, wcfg.get("min_companies", 1)):
                        title, html = sec_weekly.build_post(week, items, dict(cfg, sp500=weekly_watchlist(cfg)))
                        m = {"id": week_id, "type": "weekly", "label": sl["label"],
                             "prebuilt_title": title, "prebuilt_html": html, "text": ""}
                    else:
                        print(f"[주간] 다음 주 예상 기업이 없어서 {sl.get('fallback_label')} 글로 대신해요.")
                except Exception as e:
                    print(f"[주간] 어닝 일정을 만들지 못했어요: {e}")
            if m is None and sl.get("fallback_label"):
                sl = dict(sl, kind="guide", guide_label=sl["fallback_label"])
        if m is None and sl["kind"] == "guide" and cfg["guides"].get("enabled"):
            label = sl.get("guide_label") or sl["label"]
            gcfg = dict(cfg["guides"], only_label=label)
            found = guides.find_items(gcfg, taken, BASE, limit=1)
            if found:
                m = guides.build_material(found[0], history)
                m["real_cases_html"] = real_cases_html(cfg, found[0]["topic"]["id"], fixture)
            else:
                print(f"[해설] '{label}' 분류에 남은 주제가 없어요. topics/guides.json에 주제를 더해 주세요.")
        if m:
            m["slot"] = sl["key"]
            m["for_date"] = sl["for_date"]
            taken.add(m["id"])
            materials.append(m)

    if not materials:
        print("오늘 올릴 글감이 없어요.")
        return 0

    token = None
    for material in materials:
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
        html = thumb_html(cfg, material["label"], title) + html
        if material["label"] not in labels:
            labels.insert(0, material["label"])
        if problems:
            labels.append("검토필요")
        print(f"[글] {material.get('for_date')}에 올릴 글: {title} / 모델 {model} / 문제 {problems or '없음'}")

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
                  "label": material.get("label"), "slot": material.get("slot"),
                  "for_date": material.get("for_date")}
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


def add_figures(cfg, history, hist_path):
    """이미 만든 차트 글(임시저장·예약)에 예시 그림을 넣어요. 사용자가 고친 내용은 그대로 두고 그림만 끼워 넣어요."""
    from . import charts
    token = blogger.access_token(env("BLOGGER_CLIENT_ID"), env("BLOGGER_CLIENT_SECRET"), env("BLOGGER_REFRESH_TOKEN"))
    blog_id = env("BLOGGER_BLOG_ID")
    n = 0
    for p in history["posts"]:
        if p.get("label") != guides.CHART_LABEL or p.get("figure") or not p.get("blogger_id"):
            continue
        fig = charts.as_img(charts.figure_for(p["id"].split(":", 1)[1]))
        if not fig:
            continue
        post = blogger.get_post(token, blog_id, p["blogger_id"])
        if post.get("status") == "LIVE":
            print(f"[그림] 이미 공개된 글이라 건드리지 않아요: {post.get('title')}")
            continue
        html = post.get("content", "")
        if "<svg" in html or "data:image/svg+xml" in html:
            p["figure"] = True
            continue
        i = html.find("<h2")
        html = html[:i] + fig + "\n" + html[i:] if i >= 0 else fig + "\n" + html
        res = blogger.patch_content(token, blog_id, p["blogger_id"], html)
        kept = "<svg" in (res.get("content") or "")
        print(f"[그림] {post.get('title')} ({post.get('status')}) 그림 넣음 / Blogger가 그림을 그대로 받았나: {'예' if kept else '아니요'}")
        p["figure"] = kept
        n += 1
    save_json(hist_path, history)
    print(f"[그림] {n}개 글에 그림을 넣었어요.")
    return 0


def add_cases(cfg, history, hist_path):
    """이미 만든 차트 글(임시저장·예약)에 실제 과거 사례를 넣어요. 사용자가 고친 내용은 그대로 두고,
    '자주 묻는 질문' 앞(없으면 맨 아래 안내 앞)에 끼워 넣어요."""
    token = blogger.access_token(env("BLOGGER_CLIENT_ID"), env("BLOGGER_CLIENT_SECRET"), env("BLOGGER_REFRESH_TOKEN"))
    blog_id = env("BLOGGER_BLOG_ID")
    n = 0
    for p in history["posts"]:
        if p.get("label") != guides.CHART_LABEL or p.get("real_cases") or not p.get("blogger_id"):
            continue
        from . import charts
        sec = charts.as_img(real_cases_html(cfg, p["id"].split(":", 1)[1]))
        if not sec:
            continue
        post = blogger.get_post(token, blog_id, p["blogger_id"])
        if post.get("status") == "LIVE":
            print(f"[사례] 이미 공개된 글이라 건드리지 않아요: {post.get('title')}")
            continue
        html = post.get("content", "")
        if "실제 과거 사례로 보기" in html:
            p["real_cases"] = True
            continue
        for marker in ("<h2>자주 묻는 질문", "<hr>"):
            k = html.find(marker)
            if k >= 0:
                html = html[:k] + sec + "\n" + html[k:]
                break
        else:
            html = html + "\n" + sec
        res = blogger.patch_content(token, blog_id, p["blogger_id"], html)
        kept = "실제 과거 사례로 보기" in (res.get("content") or "")
        print(f"[사례] {post.get('title')} ({post.get('status')}) 실제 사례 넣음 / 그대로 받았나: {'예' if kept else '아니요'}")
        p["real_cases"] = kept
        n += 1
    save_json(hist_path, history)
    print(f"[사례] {n}개 글에 실제 사례를 넣었어요.")
    return 0


def fix_figures(cfg, history, hist_path):
    """이미 넣은 SVG 그림(편집기에서 깨질 수 있음)을 <img> 그림으로 바꿔요. 사용자가 고친 글은 그대로 둬요."""
    import re
    from . import charts
    token = blogger.access_token(env("BLOGGER_CLIENT_ID"), env("BLOGGER_CLIENT_SECRET"), env("BLOGGER_REFRESH_TOKEN"))
    blog_id = env("BLOGGER_BLOG_ID")
    for p in history["posts"]:
        if p.get("label") != guides.CHART_LABEL or not p.get("blogger_id"):
            continue
        post = blogger.get_post(token, blog_id, p["blogger_id"])
        if post.get("status") == "LIVE":
            print(f"[고침] 이미 공개된 글이라 건드리지 않아요: {post.get('title')}")
            continue
        html = post.get("content", "")
        if "<svg" not in html.lower():
            continue
        tid = p["id"].split(":", 1)[1]
        before = len(html)
        # 1) 가상 예시 그림: 첫 SVG가 있는 <figure> 덩어리를 새 그림으로
        first = html.lower().find("<svg")
        cap_end = html.find("실제 종목의 차트가 아니에요", first)
        real_at = html.find("실제 과거 사례로 보기")
        if cap_end >= 0 and (real_at < 0 or cap_end < real_at):
            start = html.rfind("<figure", 0, first)
            start = start if start >= 0 and first - start < 400 else first
            end = html.find("</figure>", cap_end)
            end = end + len("</figure>") if end >= 0 else cap_end + len("실제 종목의 차트가 아니에요")
            html = html[:start] + charts.as_img(charts.figure_for(tid)) + html[end:]
        # 2) 실제 사례 부분: 새로 만든 <img> 판으로 바꿔요
        k = html.find("<h2>실제 과거 사례로 보기")
        if k >= 0:
            stop = [x for x in (html.find("<h2>자주 묻는 질문", k), html.find("<hr", k)) if x >= 0]
            e = min(stop) if stop else len(html)
            sec = charts.as_img(real_cases_html(cfg, tid))
            if sec:
                html = html[:k] + sec + "\n" + html[e:]
        res = blogger.patch_content(token, blog_id, p["blogger_id"], html)
        got = res.get("content") or ""
        print(f"[고침] {post.get('title')}: 길이 {before}→{len(got)}, 남은 svg {got.lower().count('<svg')}, img 그림 {got.count('data:image/svg+xml')}")
        p["figure"] = "data:image/svg+xml" in got
    save_json(hist_path, history)
    return 0


RAW_BASE = "https://raw.githubusercontent.com/PbCuFe/Blogger-Auto/main/images/"


def sec_extra_tickers(for_dt):
    """작년 같은 주에 실적 공시(항목 2.02)를 낸 상장사(S&P 500 밖 포함)."""
    from .sources import sec_earnings
    try:
        sec = sec_earnings.Sec(env("SEC_CONTACT_EMAIL"))
        week = sec_weekly.target_week(for_dt)
        ciks = sec_weekly.last_year_reporters(sec, week)
        lm = sec_weekly.listed_map(sec)
        return sorted({lm[c][0] for c in ciks if c in lm})
    except Exception as e:
        print(f"[주간] S&P 500 밖 회사 찾기 실패(S&P 500만 써요): {e}")
        return []


def weekly_watchlist(cfg):
    wcfg = cfg.get("weekly_earnings", {})
    if wcfg.get("watchlist_file"):
        return load_json(os.path.join(BASE, wcfg["watchlist_file"]))["tickers"]
    return wcfg.get("watchlist") or cfg["earnings"]["watchlist"]


def thumb_html(cfg, label, title):
    """분류별 대표 그림(사용자가 준 그림). Blogger가 첫 그림을 썸네일로 써요."""
    path = (cfg.get("thumbnails") or {}).get(label)
    if not path:
        return ""
    alt = str(title or label).replace('"', "'")
    return (f"<div style='text-align:center;margin:0 0 16px'><img src=\"{RAW_BASE}{path}\" alt=\"{alt}\" "
            "style=\"width:100%;max-width:640px;height:auto;border-radius:8px\"></div>\n")


def add_thumbs(cfg, history, hist_path):
    """이미 만들어 둔 임시저장 글 맨 위에 대표 그림을 넣어요. 공개된 글과 이미 넣은 글은 건너뛰고, 다른 내용은 그대로 둬요."""
    token = blogger.access_token(env("BLOGGER_CLIENT_ID"), env("BLOGGER_CLIENT_SECRET"), env("BLOGGER_REFRESH_TOKEN"))
    blog_id = env("BLOGGER_BLOG_ID")
    for p in history["posts"]:
        if not p.get("blogger_id") or p.get("status") in ("deleted", "withdrawn") or p.get("label") not in (cfg.get("thumbnails") or {}):
            continue
        post = blogger.get_post(token, blog_id, p["blogger_id"])
        if post.get("status") == "LIVE":
            print(f"[대표그림] 공개된 글이라 건너뜀: {post.get('title')}")
            continue
        html = post.get("content", "")
        if (cfg["thumbnails"][p["label"]]) in html:
            print(f"[대표그림] 이미 있음: {post.get('title')}")
            continue
        res = blogger.patch_content(token, blog_id, p["blogger_id"], thumb_html(cfg, p["label"], post.get("title")) + html)
        print(f"[대표그림] 넣음: {post.get('title')} (상태 {res.get('status')}, 예약 {res.get('published')})")
    return 0


def svg_to_png(svg, path):
    """SVG 그림을 PNG 파일로 만들어요(글자는 나눔고딕으로)."""
    import cairosvg
    m = re.search(r"viewBox=['\"]\s*[\d.]+\s+[\d.]+\s+([\d.]+)\s+([\d.]+)", svg)
    w, h = (float(m.group(1)), float(m.group(2))) if m else (640.0, 380.0)
    head_end = svg.find(">")
    head = re.sub(r"\s(width|height|style)=['\"][^'\"]*['\"]", "", svg[:head_end])
    head += f" width='{int(w)}' height='{int(h)}'"
    svg = head + svg[head_end:]
    svg = svg.replace("font-family='Malgun Gothic", "font-family='NanumGothic, Malgun Gothic")
    if "<rect width='100%' height='100%'" not in svg:
        svg = svg.replace(">", f"><rect width='100%' height='100%' fill='#ffffff'/>", 1)
    cairosvg.svg2png(bytestring=svg.encode("utf-8"), write_to=path, output_width=int(w) * 2, output_height=int(h) * 2)


def png_figures(cfg, history, hist_path, patch=True):
    """글 속 data 주소 그림을 인터넷 주소가 있는 PNG 파일로 바꿔요. Blogger가 썸네일로 쓸 수 있게요.
    글의 다른 부분(사용자가 고친 문장, 예약 상태)은 그대로 둬요."""
    import base64, hashlib, subprocess
    only = [x for x in os.environ.get("PNG_POSTS", "").split(",") if x.strip()]
    token = blogger.access_token(env("BLOGGER_CLIENT_ID"), env("BLOGGER_CLIENT_SECRET"), env("BLOGGER_REFRESH_TOKEN"))
    blog_id = env("BLOGGER_BLOG_ID")
    img_dir = os.path.join(BASE, "images")
    os.makedirs(img_dir, exist_ok=True)
    pat = re.compile(r"data:image/svg\+xml;base64,([A-Za-z0-9+/=]+)")
    jobs = []
    for p in history["posts"]:
        if not p.get("blogger_id") or p.get("status") in ("deleted", "withdrawn") or (only and p["id"].split(":", 1)[-1] not in only):
            continue
        post = blogger.get_post(token, blog_id, p["blogger_id"])
        if post.get("status") == "LIVE":
            print(f"[PNG] 이미 공개된 글이라 건드리지 않아요: {post.get('title')}")
            continue
        html = post.get("content", "")
        names = {}
        for b64 in dict.fromkeys(pat.findall(html)):
            svg = base64.b64decode(b64).decode("utf-8")
            name = hashlib.sha1(svg.encode("utf-8")).hexdigest()[:16] + ".png"
            path = os.path.join(img_dir, name)
            if not os.path.exists(path):
                svg_to_png(svg, path)
            names[b64] = name
        if names:
            jobs.append((p, post, html, names))
            print(f"[PNG] {post.get('title')} ({post.get('status')}): 그림 {len(names)}개 파일로 만듦")
    if not jobs:
        print("[PNG] 바꿀 그림이 없어요")
        return 0
    # 파일을 먼저 저장소에 올려야 주소가 열려요
    subprocess.run(["git", "config", "user.name", "github-actions[bot]"], check=True)
    subprocess.run(["git", "config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com"], check=True)
    subprocess.run(["git", "add", "images"], check=True)
    subprocess.run(["git", "commit", "-q", "-m", "글 그림 PNG 파일"], check=False)
    for _ in range(3):
        if subprocess.run(["git", "pull", "--rebase", "-q"]).returncode == 0 and subprocess.run(["git", "push", "-q"]).returncode == 0:
            break
        time.sleep(5)
    else:
        print("[PNG] 그림 파일을 저장소에 못 올려서 글은 안 바꿨어요")
        return 1
    if not patch:
        for _, post, _, names in jobs:
            print(f"[PNG] 만든 파일({post.get('title')}): " + ", ".join(names.values()))
        return 0
    from . import http as _http
    for p, post, html, names in jobs:
        url0 = RAW_BASE + next(iter(names.values()))
        for i in range(12):
            try:
                _http.request("GET", url0)
                break
            except Exception:
                time.sleep(10)
        new = html
        for b64, name in names.items():
            new = new.replace("data:image/svg+xml;base64," + b64, RAW_BASE + name)
        res = blogger.patch_content(token, blog_id, p["blogger_id"], new)
        got = res.get("content") or ""
        print(f"[PNG] {post.get('title')}: 상태 {post.get('status')}→{res.get('status')}, "
              f"주소 그림 {got.count(RAW_BASE)}, 남은 data 그림 {got.count('data:image/svg+xml')}, "
              f"예약 시각 {res.get('published')}")
        p["figure_png"] = got.count(RAW_BASE)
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
    kr_key = env("DATA_GO_KR_KEY", required=False)
    if kr_key:
        # 한국 시세는 차트 실제 사례용(아직 필수 아님)이라, 실패해도 전체 확인을 실패로 치지 않아요.
        try:
            from .sources import kr_prices
            rows = kr_prices.daily(kr_key, "005930", "20240102", "20240110")
            if rows:
                print(f"[확인] 공공데이터포털 주식시세 연결 성공: 시험 종목 {len(rows)}일치 받음")
            else:
                print("[확인] 공공데이터포털 주식시세: 연결은 됐지만 자료가 비어 있어요(키가 아직 준비 중일 수 있어요).")
        except Exception as e:
            body = getattr(e, "body", "") or str(e)
            print(f"[확인] 공공데이터포털 주식시세 연결 실패({getattr(e, 'status', '')}): {body[:400]}")
    else:
        print("[확인] 공공데이터포털 키(DATA_GO_KR_KEY)가 아직 없어요.")
    from .sources import dart
    name, _k = dart.key()
    if name:
        try:
            r = dart.call("company.json", corp_code="00126380")  # 시험: 삼성전자 기업 개황
            if r.get("status") == "000":
                print(f"[확인] DART 연결 성공(키 이름 {name}): 시험 회사 {r.get('corp_name')}")
            else:
                print(f"[확인] DART 응답 오류(키 이름 {name}): {r.get('status')} {r.get('message')}")
        except Exception as e:
            print(f"[확인] DART 연결 실패(키 이름 {name}): {str(getattr(e, 'body', '') or e)[:200]}")
    else:
        print("[확인] DART 키가 보이지 않아요. Secrets 이름: " + ", ".join(dart.KEY_NAMES) + " 중 하나로 넣어 주세요.")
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
    if mode not in ("run", "check", "preview", "addfig", "casepreview", "cupscan", "krsync", "addcases", "inspect", "fixfig", "pngfig", "pngmake", "addthumb", "dump", "weeklytest", "textfix", "eftstest", "weeklyredo", "delold"):
        print(__doc__)
        sys.exit(2)
    try:
        sys.exit(run(mode, fixture="--fixture" in args))
    except Exception as e:
        print(f"오류: {e}")
        sys.exit(1)
