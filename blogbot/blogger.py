"""Blogger API v3로 글을 올리는 부분."""
from . import http

TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://www.googleapis.com/blogger/v3"


def access_token(client_id, client_secret, refresh_token):
    data = http.post_json(TOKEN_URL, form={
        "client_id": client_id,
        "client_secret": client_secret,
        "refresh_token": refresh_token,
        "grant_type": "refresh_token",
    })
    if "access_token" not in data:
        raise RuntimeError("구글 로그인 토큰을 받지 못했어요: " + str(data)[:200])
    return data["access_token"]


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def get_blog(token, blog_id):
    return http.get_json(f"{API}/blogs/{blog_id}", headers=_auth(token))


def insert_post(token, blog_id, title, html, labels, is_draft):
    url = f"{API}/blogs/{blog_id}/posts?isDraft={'true' if is_draft else 'false'}"
    body = {"kind": "blogger#post", "title": title, "content": html}
    if labels:
        body["labels"] = labels
    return http.post_json(url, headers=_auth(token), data=body)
