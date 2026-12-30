"""AI가 만든 글(JSON)을 Blogger용 HTML로 바꿉니다. AI 글은 모두 이스케이프합니다."""
from .textutil import esc

BOX = "border:1px solid #d0d7de;border-radius:8px;padding:12px 16px;margin:16px 0;background:#f6f8fa"


def _figures(figs):
    if not figs:
        return ""
    rows = "".join(
        f"<tr><td style='padding:6px 10px;border-bottom:1px solid #eee'>{esc(f.get('label'))}</td>"
        f"<td style='padding:6px 10px;border-bottom:1px solid #eee'><b>{esc(f.get('value'))}</b></td>"
        f"<td style='padding:6px 10px;border-bottom:1px solid #eee'>{esc(f.get('change'))}</td></tr>"
        for f in figs)
    return ("<table style='border-collapse:collapse;width:100%;margin:12px 0'>"
            "<tr><th style='text-align:left;padding:6px 10px'>항목</th>"
            "<th style='text-align:left;padding:6px 10px'>숫자</th>"
            "<th style='text-align:left;padding:6px 10px'>변화</th></tr>" + rows + "</table>")


def _table(tb):
    """주제 파일에 적어 둔 표(사실 확인한 내용)를 그려요. AI가 만든 표가 아니에요."""
    if not tb:
        return ""
    th = "padding:8px 10px;border:1px solid #d0d7de;background:#f6f8fa;text-align:left;font-size:14px"
    td = "padding:8px 10px;border:1px solid #d0d7de;font-size:14px;vertical-align:top"
    head = "".join(f"<th style='{th}'>{esc(h)}</th>" for h in tb["headers"])
    rows = "".join("<tr>" + "".join(f"<td style='{td}'>{esc(c)}</td>" for c in r) + "</tr>" for r in tb["rows"])
    return (f"<div style='overflow-x:auto;margin:16px 0'><table style='border-collapse:collapse;width:100%'>"
            f"<caption style='text-align:left;font-weight:bold;padding:4px 0 8px'>{esc(tb.get('caption'))}</caption>"
            f"<tr>{head}</tr>{rows}</table></div>")


def to_html(post, material, cfg, warnings=None):
    parts = []
    if warnings:
        parts.append(f"<div style='{BOX};background:#fff4e5;border-color:#f0b429'>"
                     "<b>[검토 필요 · 공개 전에 확인하세요]</b><br>"
                     + "<br>".join(esc(w) for w in warnings) + "</div>")
    parts.append(f"<p><b>{esc(post.get('summary'))}</b></p>")
    parts.append(_figures(post.get("key_figures")))
    parts.append(_table(material.get("table")))
    if material.get("figure_html"):
        parts.append(material["figure_html"])  # 프로그램이 직접 그린 예시 그림(AI 글 아님)
    for s in post.get("sections", []) or []:
        parts.append(f"<h2>{esc(s.get('heading'))}</h2>")
        for p in s.get("paragraphs", []) or []:
            parts.append(f"<p>{esc(p)}</p>")
    if material.get("real_cases_html"):
        parts.append(material["real_cases_html"])  # 프로그램이 공공데이터로 그린 실제 사례(AI 글 아님)
    faq = post.get("faq") or []
    if faq:
        parts.append("<h2>자주 묻는 질문</h2>")
        for qa in faq:
            parts.append(f"<p><b>Q. {esc(qa.get('q'))}</b><br>A. {esc(qa.get('a'))}</p>")

    site = cfg.get("site_link") or {}
    if site.get("url"):
        parts.append(f"<p>미국장 시간·휴장일·환율은 <a href='{esc(site['url'])}'>{esc(site.get('name') or site['url'])}</a>에서 한국시간으로 볼 수 있어요.</p>")

    foot = []
    if material.get("source_url"):
        foot.append(f"자료: <a href='{esc(material['source_url'])}' rel='nofollow'>{esc(material.get('source_name'))}</a>")
    if material["type"] == "earnings":
        foot.append("이 글은 회사가 미국 SEC에 낸 실적 발표 원문을 바탕으로 AI(Google Gemini)가 한국어로 정리하고, "
                    "글 속 숫자를 프로그램이 원문과 대조한 글입니다.")
    else:
        foot.append("이 글은 미리 확인한 사실 목록을 바탕으로 AI(Google Gemini)가 풀어 쓰고, "
                    "글 속 숫자를 프로그램이 사실 목록과 대조한 글입니다.")
    foot.append("정보 제공용이며 투자 권유가 아닙니다. 투자 판단과 책임은 본인에게 있습니다.")
    parts.append("<hr><p style='font-size:13px;color:#57606a'>" + "<br>".join(foot) + "</p>")
    from .charts import as_img
    return as_img("\n".join(p for p in parts if p))
