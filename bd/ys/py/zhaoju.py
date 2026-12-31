# -*- coding: utf-8 -*-
# 找剧AI https://zhaoju1.com
# 影视仓 / FongMi 通用 BaseSpider 单文件源
# SPA 后端 /v1 接口，HMAC-SHA256 请求签名；播放线路解析后直出 m3u8/mp4

import re
import json
import hmac
import hashlib
import time
import secrets
from urllib.parse import urlparse, urlencode

try:
    import requests
    import urllib3
    urllib3.disable_warnings()
except ImportError:
    requests = None

try:
    from base.spider import Spider as BaseSpider
except ImportError:
    class BaseSpider:
        def init(self, extend=""):
            pass


class Spider(BaseSpider):

    HOST = "https://zhaoju1.com"
    SECRET = "8f18c8e472a9fefbab7108f5c447f69b48a4b5d34f662ed83163167fc10fb3b8"
    CLIENT_NAME = "movie-search-frontend"
    CLIENT_VERSION = "1.0.0"
    BUILD_VERSION = "zhaoju-ai-v2026.12.29.1-c9084d407-c9084d40763f-web"
    PROTOCOL_VERSION = "2026-07-05.library-v2.playback-v1"

    # 分类 type_id -> content_kind
    KIND_MAP = {
        "1": "movie",
        "2": "series",
        "3": "anime",
        "4": "short_drama",
        "5": "variety",
    }

    def __init__(self):
        super().__init__()
        self.sourceName = "找剧AI"
        self.timeout = 15
        self.session = requests.Session() if requests else None
        if self.session:
            self.session.verify = False

    # ---------- 签名请求 ----------

    def init(self, extend=""):
        return self

    def getName(self):
        return self.sourceName

    def getDependence(self):
        return []

    def _headers(self, method, url, body=None):
        u = urlparse(url)
        target = u.path + ("?" + u.query if u.query else "")
        ts = str(int(time.time() * 1000))
        nonce = secrets.token_hex(16)
        base = "%s\n%s\n%s\n%s" % (method.upper(), target, ts, nonce)
        sign = hmac.new(self.SECRET.encode(), base.encode(), hashlib.sha256).hexdigest()
        headers = {
            "x-ai-movie-client-name": self.CLIENT_NAME,
            "x-ai-movie-client-version": self.CLIENT_VERSION,
            "x-ai-movie-build-version": self.BUILD_VERSION,
            "x-ai-movie-protocol-version": self.PROTOCOL_VERSION,
            "X-AI-Movie-Site-Host": urlparse(self.HOST).netloc,
            "x-ai-movie-timestamp": ts,
            "x-ai-movie-nonce": nonce,
            "x-ai-movie-signature": sign,
            "Accept": "application/json",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                           "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36",
        }
        if body is not None:
            headers["Content-Type"] = "application/json"
        return headers

    def _request(self, method, path, params=None, body=None):
        if not self.session:
            return None
        query = urlencode(params) if params else ""
        url = self.HOST + path + ("?" + query if query else "")
        data = json.dumps(body) if body is not None else None
        try:
            r = self.session.request(
                method, url, headers=self._headers(method, url, body),
                data=data, timeout=self.timeout,
            )
            if r.status_code != 200:
                return None
            return r.json()
        except Exception:
            return None

    # ---------- 卡片映射 ----------

    @staticmethod
    def _card(item):
        return {
            "vod_id": item.get("id", ""),
            "vod_name": item.get("title", "") or item.get("normalized_title", ""),
            "vod_pic": item.get("poster_url", "") or item.get("carousel_url", ""),
            "vod_remarks": item.get("remarks", ""),
        }

    # ---------- 首页 ----------

    def homeContent(self, filter):
        return {
            "class": [
                {"type_id": "1", "type_name": "电影"},
                {"type_id": "2", "type_name": "剧集"},
                {"type_id": "3", "type_name": "动漫"},
                {"type_id": "4", "type_name": "短剧"},
                {"type_id": "5", "type_name": "综艺"},
            ],
            "filters": {},
        }

    def homeVideoContent(self):
        data = self._request("GET", "/v1/feed/home")
        cards = []
        seen = set()
        if data:
            for sec in data.get("sections", []):
                for item in sec.get("cards", []):
                    vid = item.get("id", "")
                    if vid and vid not in seen:
                        seen.add(vid)
                        cards.append(self._card(item))
        return {"list": cards}

    # ---------- 分类 ----------

    def categoryContent(self, tid, pg, filter, extend):
        try:
            page = max(1, int(str(pg or "1").strip()))
        except Exception:
            page = 1
        kind = self.KIND_MAP.get(str(tid), "")
        params = {"page": page, "limit": 20}
        if kind:
            params["kind"] = kind

        data = self._request("GET", "/v1/browse/catalog", params=params)
        result = {"list": [], "page": page, "pagecount": 1, "limit": 20, "total": 0}
        if not data:
            return result

        result["list"] = [self._card(x) for x in data.get("cards", [])]
        result["total"] = len(result["list"])
        pg_info = data.get("pagination", {}) or {}
        if pg_info.get("has_more"):
            result["pagecount"] = int(pg_info.get("next_page") or page + 1)
        return result

    # ---------- 详情 ----------

    def detailContent(self, ids):
        raw = ids if isinstance(ids, (list, tuple)) else [ids]
        vid = str(raw[0] if raw else "").strip()
        if not vid:
            return {"list": []}

        data = self._request("GET", "/v1/catalog/" + vid)
        if not data:
            return {"list": []}

        episodes = data.get("episodes", []) or []
        play_urls = []
        for ep in episodes:
            token = ep.get("token", "")
            if not token:
                continue
            title = ep.get("title", "") or ep.get("display_name", "") or "第%s集" % ep.get("number", "")
            play_urls.append("%s$%s" % (title, token))

        genres = data.get("genres", []) or []
        actors = data.get("actors", []) or []
        directors = data.get("directors", []) or []

        vod = {
            "vod_id": vid,
            "vod_name": data.get("title", ""),
            "vod_pic": data.get("poster_url", ""),
            "vod_year": str(data.get("year", "") or ""),
            "vod_area": data.get("area", ""),
            "vod_remarks": data.get("remarks", ""),
            "vod_content": data.get("description", ""),
            "vod_actor": ",".join(actors),
            "vod_director": ",".join(directors),
            "vod_class": ",".join(genres),
            "vod_play_from": "默认" if play_urls else "",
            "vod_play_url": "#".join(play_urls),
        }
        return {"list": [vod]}

    # ---------- 搜索 ----------

    def searchContent(self, key, quick, pg="1"):
        try:
            page = max(1, int(str(pg or "1").strip()))
        except Exception:
            page = 1
        result = {"list": [], "page": page, "pagecount": 1, "limit": 20, "total": 0}
        if not key:
            return result

        data = self._request("GET", "/v1/browse/catalog",
                             params={"q": key, "page": page, "limit": 20})
        if data:
            result["list"] = [self._card(x) for x in data.get("cards", [])]
            result["total"] = len(result["list"])
        return result

    # ---------- 播放 ----------

    def playerContent(self, flag, id, vipFlags=None):
        result = {"parse": 0, "playUrl": "", "url": "", "header": {}}
        token = str(id or "").strip()
        if not token:
            return result

        # 直链直接返回
        if re.search(r"\.(m3u8|mp4|m4v|flv|webm|ts)(\?|$)", token, re.I):
            result["url"] = token
            return result

        data = self._request("GET", "/v1/playback/resolve/" + token)
        if not data:
            return result

        direct = ""
        for line in data.get("line_options", []) or []:
            url = line.get("url", "") or ""
            if url.startswith("http"):
                direct = url
                break

        if not direct:
            # 剩余线路为 resolve:// 票据，需登录，不做中转
            return result

        result["url"] = direct
        result["header"] = {
            "User-Agent": self.headers_ua(),
            "Referer": self.HOST + "/",
        }
        return result

    @staticmethod
    def headers_ua():
        return ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36")
