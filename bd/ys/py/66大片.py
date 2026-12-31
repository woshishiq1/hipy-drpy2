# -*- coding: utf-8 -*-
# 66大片网 https://www.66dpw.vip
# 影视仓 / FongMi / 映匣 通用 BaseSpider 单文件源
# 苹果CMS mxpro 模板；平台类线路经内置解析器播放，直链 m3u8/mp4 原样返回

import re
import json
import base64
import html as html_mod
from urllib.parse import quote, unquote, urljoin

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

    def __init__(self):
        super().__init__()
        self.host = "https://www.66dpw.vip"
        self.sourceName = "66大片"
        self.parse_api = "https://svip.qlplayer.cyou/?url="
        self.parse_ps = {"qq", "qiyi", "youku", "mgtv", "bilibili"}
        self.timeout = 15
        self.headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                          "AppleWebKit/537.36 (KHTML, like Gecko) "
                          "Chrome/120.0.0.0 Safari/537.36",
            "Referer": self.host + "/",
        }
        self.session = requests.Session() if requests else None
        if self.session:
            self.session.verify = False
            self.session.headers.update(self.headers)

    # ---------- 基础 ----------

    def init(self, extend=""):
        if extend:
            try:
                cfg = extend if isinstance(extend, dict) else json.loads(str(extend))
                if isinstance(cfg, dict):
                    host = cfg.get("host") or cfg.get("HOST")
                    if host:
                        self.host = host.rstrip("/")
            except Exception:
                pass
        return self

    def getName(self):
        return self.sourceName

    def getDependence(self):
        return []

    def _fetch(self, url, referer=None):
        if not self.session:
            return ""
        headers = dict(self.headers)
        if referer:
            headers["Referer"] = referer
        try:
            r = self.session.get(url, headers=headers, timeout=self.timeout)
            if r.status_code == 200:
                r.encoding = r.apparent_encoding or "utf-8"
                return r.text
        except Exception:
            pass
        return ""

    @staticmethod
    def _clean(text):
        if not text:
            return ""
        text = re.sub(r"<[^>]+>", "", text)
        text = html_mod.unescape(unquote(text))
        return re.sub(r"\s+", " ", text).strip()

    def _abs(self, url):
        if not url:
            return ""
        if url.startswith("//"):
            return "https:" + url
        if url.startswith("http"):
            return url
        return urljoin(self.host, url)

    @staticmethod
    def _page(pg):
        try:
            v = int(str(pg or "").strip())
            return v if v > 0 else 1
        except Exception:
            return 1

    # ---------- 卡片列表 ----------

    def _parse_cards(self, html):
        items = []
        seen = set()

        # 分类 / 首页海报卡片
        for m in re.finditer(
            r'<a[^>]*href="/voddetail/(\d+)\.html"[^>]*title="([^"]*)"[^>]*>(.*?)</a>',
            html, re.S,
        ):
            vid, name, block = m.group(1), m.group(2), m.group(3)
            if vid in seen:
                continue
            seen.add(vid)
            pic = re.search(r'data-original="([^"]*)"', block)
            note = re.search(r'module-item-note">([^<]*)<', block)
            items.append({
                "vod_id": vid,
                "vod_name": self._clean(name),
                "vod_pic": self._abs(pic.group(1)) if pic else "",
                "vod_remarks": self._clean(note.group(1)) if note else "",
            })

        # 搜索结果卡片（标题在 img alt）
        for m in re.finditer(
            r'<a[^>]*href="/voddetail/(\d+)\.html"[^>]*class="module-card-item-poster"(.*?)</a>',
            html, re.S,
        ):
            vid, block = m.group(1), m.group(2)
            if vid in seen:
                continue
            seen.add(vid)
            pic = re.search(r'data-original="([^"]*)"', block)
            alt = re.search(r'alt="([^"]*)"', block)
            note = re.search(r'module-item-note">([^<]*)<', block)
            items.append({
                "vod_id": vid,
                "vod_name": self._clean(alt.group(1)) if alt else "",
                "vod_pic": self._abs(pic.group(1)) if pic else "",
                "vod_remarks": self._clean(note.group(1)) if note else "",
            })

        return items

    # ---------- 首页 ----------

    def homeContent(self, filter):
        return {
            "class": [
                {"type_id": "1", "type_name": "电影"},
                {"type_id": "2", "type_name": "动漫"},
                {"type_id": "3", "type_name": "剧集"},
                {"type_id": "4", "type_name": "短剧"},
                {"type_id": "5", "type_name": "综艺"},
            ],
            "filters": {},
        }

    def homeVideoContent(self):
        return self.categoryContent("1", "1", False, {})

    # ---------- 分类 ----------

    def categoryContent(self, tid, pg, filter, extend):
        page = self._page(pg)
        result = {"list": [], "page": page, "pagecount": 100, "limit": 24, "total": 0}
        if page == 1:
            url = "%s/vodtype/%s.html" % (self.host, tid)
        else:
            url = "%s/vodtype/%s-%s.html" % (self.host, tid, page)
        html = self._fetch(url)
        if not html:
            return result

        items = self._parse_cards(html)
        result["list"] = items
        result["total"] = len(items)

        pages = re.findall(r'/vodtype/' + re.escape(str(tid)) + r'-(\d+)\.html', html)
        if pages:
            result["pagecount"] = max(int(p) for p in pages)
        return result

    # ---------- 详情 ----------

    def detailContent(self, ids):
        raw = ids if isinstance(ids, (list, tuple)) else [ids]
        vid = str(raw[0] if raw else "").strip()
        if not vid:
            return {"list": []}

        html = self._fetch("%s/voddetail/%s.html" % (self.host, vid))
        if not html:
            return {"list": []}

        tm = re.search(r"<h1[^>]*>([^<]+)</h1>", html)
        name = self._clean(tm.group(1)) if tm else ""

        pm = re.search(r'module-info-poster[^>]*data-original="([^"]*)"', html, re.S)
        if not pm:
            pm = re.search(r'data-original="([^"]*)"', html)
        pic = self._abs(pm.group(1)) if pm else ""

        source_names = re.findall(r'data-dropdown-value="([^"]*)"', html)
        if not source_names:
            source_names = re.findall(r'module-tab-name[^>]*>([^<]+)<', html)

        panels = re.split(r'id="panel\d+"', html)[1:]
        if not panels:
            panels = [html]

        play_from, play_url = [], []
        for idx, panel in enumerate(panels):
            source = source_names[idx].strip() if idx < len(source_names) else "线路%d" % (idx + 1)
            eps = re.findall(
                r'href="/vodplay/' + re.escape(vid) + r'-(\d+)-(\d+)\.html"[^>]*>\s*<span>([^<]*)</span>',
                panel, re.S,
            )
            if not eps:
                continue
            episodes = []
            for sid, nid, ep_name in eps:
                episodes.append("%s$%s-%s-%s" % (self._clean(ep_name), vid, sid, nid))
            play_from.append(source)
            play_url.append("#".join(episodes))

        return {
            "list": [{
                "vod_id": vid,
                "vod_name": name,
                "vod_pic": pic,
                "vod_play_from": "$$$".join(play_from),
                "vod_play_url": "$$$".join(play_url),
            }]
        }

    # ---------- 搜索 ----------

    def searchContent(self, key, quick, pg="1"):
        page = self._page(pg)
        result = {"list": [], "page": page, "pagecount": 1, "limit": 24, "total": 0}
        if not key:
            return result

        kw = quote(key)
        if page == 1:
            urls = [
                "%s/vodsearch/%s-------------.html" % (self.host, kw),
                "%s/vodsearch/-------------.html?wd=%s" % (self.host, kw),
            ]
        else:
            urls = [
                "%s/vodsearch/%s-------------.html?pg=%s" % (self.host, kw, page),
            ]

        for url in urls:
            html = self._fetch(url)
            if not html:
                continue
            items = self._parse_cards(html)
            if items:
                result["list"] = items
                result["total"] = len(items)
                break
        return result

    # ---------- 播放 ----------

    @staticmethod
    def _decrypt(url, encrypt):
        if not url:
            return ""
        try:
            if str(encrypt) == "2":
                return unquote(base64.b64decode(url).decode("utf-8", "ignore"))
            if str(encrypt) == "1":
                return unquote(url)
        except Exception:
            return url
        return url

    def playerContent(self, flag, id, vipFlags=None):
        result = {"parse": 0, "playUrl": "", "url": "", "header": {}}
        pid = str(id or "").strip()
        if not pid:
            return result

        if re.search(r"\.(m3u8|mp4|m4v|flv|webm|ts)(\?|$)", pid, re.I):
            result["url"] = pid
            result["header"] = {
                "User-Agent": self.headers["User-Agent"],
                "Referer": self.host + "/",
            }
            return result

        html = self._fetch("%s/vodplay/%s.html" % (self.host, pid))
        if not html:
            return result

        m = re.search(r"var player_aaaa=(\{.*?\})\s*;?\s*</script>", html, re.S)
        if not m:
            return result

        try:
            data = json.loads(m.group(1))
        except Exception:
            return result

        url = self._decrypt(data.get("url", ""), data.get("encrypt", "0"))
        frm = data.get("from", "")

        if frm in self.parse_ps and url:
            url = self.parse_api + quote(url, safe=":/?&=")

        result["url"] = url
        result["header"] = {
            "User-Agent": self.headers["User-Agent"],
            "Referer": self.host + "/",
        }
        return result
