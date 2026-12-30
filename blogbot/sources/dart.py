"""OpenDART(금융감독원 전자공시) API.

키는 GitHub Secrets에 넣어 둔 것을 씁니다. 사용자가 어떤 이름으로 넣었는지 몰라서 흔한 이름을 차례로 봐요.
"""
import os
import urllib.parse

from .. import http

API = "https://opendart.fss.or.kr/api"
KEY_NAMES = ["DART_API_KEY", "OPENDART_API_KEY", "DART_KEY", "OPEN_DART_KEY"]


def key():
    for n in KEY_NAMES:
        v = os.environ.get(n, "").strip()
        if v:
            return n, v
    return None, ""


def call(path, **params):
    _, k = key()
    q = dict(params, crtfc_key=k)
    return http.get_json(f"{API}/{path}?" + urllib.parse.urlencode(q), timeout=60)
