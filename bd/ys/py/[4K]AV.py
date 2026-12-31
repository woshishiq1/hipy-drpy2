# -*- coding: utf-8 -*-
"""
4K-AV (https://4k-av.com/) — 影視 TV / FongMi Python 爬虫

遵循 https://fongmi.github.io/TV/spider/ 规范：
  - 继承 base.spider.Spider，类名固定为 Spider
  - 返回值全部为纯 Python JSON 类型
  - 网络请求优先走 App 的 self.net.req，失败/403 自动切 Python requests 并带浏览器头重试

站点特点（已实测）：
  1. 详情页 <source src> 内嵌 1080P 或 720P（H.264 TS 分片，免防盗链）；另有 vlc:// 链接
     可能是 4K（HEVC/fMP4）或 1080PHQ 高码，线路名按真实 URL 分辨率动态命名。
  2. 分页页码编号是反的：栏目根路径显示最新一页（如「页次 35/35」），page-1.html 最老；
     先取第 1 页拿到总页数后，可直接按 page-(total-pg+1).html 直跳任意页，无需逐页串联。
  3. 剧集选集在 <ul id="rtlist"> 中（含跨季 S01E01 / EP02 标签），并设置 vod_play_id
     精确选中当前点击集；海报兜底使用站方标准命名 <详情页>/poster_nail.jpg。
  4. 首页标签、年份均支持；搜索为 /s?u=关键词（注意 ?y= 会被 WAF 403），同样支持跳页。
  5. 网络层依次走 App net.req、requests、标准库 urllib（支持 gzip/deflate 与 SSL 兜底）。

ext 可选参数（JSON 字符串）：
  playerEngine   : "exo"（默认，自动切 ExoPlayer）/ "mpv" / "keep"（保持当前内核）
  quality        : "4k"（默认，4K HDR 线路在前）/ "1080"（1080P 高清线路在前）
  homeVideo      : true（默认，首页推荐位拉取最新视频列表）；false 则返回空列表秒开
"""

import gzip
import json
import re
import ssl
import threading
import time
import urllib.request
import zlib
from urllib.parse import quote, urlencode, urljoin, urlsplit

from base.spider import Spider as BaseSpider
from bs4 import BeautifulSoup

try:
    import requests
except Exception:
    requests = None

HOST = "https://4k-av.com"

UA = (
    "Mozilla/5.0 (Linux; Android 14; PHP110) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"
)

# 均取自首页真实标签链接，已验证存在
HOT_TAGS = [
    "动作", "剧情", "科幻", "喜剧", "国产剧", "韩剧",
    "动画", "犯罪", "恐怖", "冒险", "纪录片", "战争",
]

TAG_CLASSES = {
    "动作": "动作",
    "剧情": "剧情",
    "科幻": "科幻",
    "喜剧": "喜剧",
    "国产剧": "国产剧",
    "韩剧": "韩剧",
    "动画": "动画",
    "犯罪": "犯罪",
    "恐怖": "恐怖",
    "冒险": "冒险",
    "纪录片": "纪录片",
    "战争": "战争",
}


def _safe_entry(fn):
    fallbacks = {
        "init": None,
        "destroy": None,
        "homeContent": {"class": [{"type_id": "/tv/", "type_name": "电视剧"}, {"type_id": "/movie/", "type_name": "电影"}]},
        "homeVideoContent": {"list": []},
        "categoryContent": {"page": 1, "pagecount": 1, "limit": 24, "list": []},
        "searchContent": {"page": 1, "pagecount": 1, "limit": 24, "list": []},
        "detailContent": {"list": [], "msg": "详情加载失败，请稍后重试"},
        "playerContent": {"parse": 0, "jx": 0, "msg": "播放解析失败，请稍后重试"},
        "isVideoFormat": False,
        "manualVideoCheck": False,
    }
    name = fn.__name__

    def wrapper(self, *args, **kwargs):
        try:
            result = fn(self, *args, **kwargs)
        except BaseException:
            return fallbacks.get(name, {"list": []})
        if name in ("init", "destroy"):
            return result
        try:
            json.dumps(result, ensure_ascii=False, allow_nan=False)
        except BaseException:
            return fallbacks.get(name, {"list": []})
        return result

    wrapper.__name__ = fn.__name__
    return wrapper


class Spider(BaseSpider):

    @_safe_entry
    def init(self, extend=""):
        options = {}
        if extend:
            try:
                parsed = json.loads(extend) if isinstance(extend, str) else extend
                if isinstance(parsed, dict):
                    options = parsed
            except Exception:
                options = {}

        self.host = HOST
        self.ua = str(options.get("userAgent") or UA)
        pe = str(options.get("playerEngine") or "exo").strip().lower()
        self.player_engine_mode = pe if pe in ("exo", "mpv", "keep") else "exo"
        self.default_quality = str(options.get("quality") or "4k").strip().lower()
        self.load_home_video = options.get("homeVideo", True) is not False

        self._lock = threading.RLock()
        self._html_cache = {}   # url -> (monotonic_ts, html)
        self._nav_cache = {}    # qkey -> {"ts": monotonic, "steps": {pg: (items, next_url, total_pages)}}
        self._play_cache = {}   # page_url -> (wall_ts, {"1080": m3u8, "4k": m3u8, "pic": poster})
        self._last_error = ""
        self._session = None
        if requests is not None:
            try:
                self._session = requests.Session()
            except Exception:
                self._session = None

    @staticmethod
    def destroy():
        pass

    # ---------------- 基础工具与网络层 ----------------

    def _ensure_exo_engine(self):
        mode = getattr(self, "player_engine_mode", "exo")
        if mode not in ("exo", "mpv"):
            return
        target = 0 if mode == "exo" else 1
        try:
            from java import jclass
            ps = jclass("com.fongmi.android.tv.setting.PlayerSetting")
            if int(ps.getEngine()) != target:
                ps.putEngine(target)
        except BaseException:
            pass

    def _browser_headers(self, referer=""):
        h = {
            "User-Agent": self.ua,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            "Upgrade-Insecure-Requests": "1",
        }
        if referer:
            h["Referer"] = referer
        return h

    @staticmethod
    def _decode_body(content):
        if isinstance(content, bytes):
            return content.decode("utf-8", "ignore")
        if isinstance(content, (list, tuple)):
            try:
                return bytes(int(b) & 0xFF for b in content).decode("utf-8", "ignore")
            except Exception:
                return "".join(str(x) for x in content)
        return str(content or "")

    def _fetch_html(self, url, budget_ms=15000):
        now = time.monotonic()
        with self._lock:
            hit = self._html_cache.get(url)
            if hit and now - hit[0] < 180:
                return hit[1]

        t0 = time.monotonic()
        budget_ms = max(3000, min(22000, int(budget_ms)))
        net = getattr(self, "net", None)
        can_net = net is not None and callable(getattr(net, "req", None))
        can_py = self._session is not None or requests is not None

        last_err = ""
        # 最多 4 轮；net 与 requests 轮换，兼顾 WAF 偶发 403 与网络超时
        for attempt in range(4):
            rem_ms = budget_ms - (time.monotonic() - t0) * 1000.0
            if rem_ms < 1200:
                break
            order = []
            if can_net and attempt in (0, 2):
                order.append("net")
            if can_py:
                order.append("py")
            if not order and can_net:
                order = ["net"]

            for ch in order:
                rem_ms = budget_ms - (time.monotonic() - t0) * 1000.0
                if rem_ms < 1000:
                    break
                referer = self.host + "/" if url.rstrip("/") == self.host.rstrip("/") else url
                hdrs = self._browser_headers(referer=referer)
                try:
                    text = ""
                    if ch == "net":
                        call_ms = int(max(1500, min(6500, rem_ms - 600)))
                        res = net.req(url, {
                            "headers": hdrs,
                            "timeout": call_ms,
                            "callTimeout": int(call_ms + 800),
                        })
                        if isinstance(res, dict):
                            code = int(res.get("code") or 0)
                            content = self._decode_body(res.get("content"))
                            if self._is_good_html(code, content):
                                text = content
                            else:
                                last_err = "net HTTP %s (%dB)" % (code, len(content))
                        else:
                            last_err = "net 返回异常类型"
                    else:
                        call_ms = max(1500, min(7500, rem_ms - 600)) / 1000.0
                        py_hdrs = dict(hdrs)
                        py_hdrs["Connection"] = "close"
                        if requests is None:
                            raise RuntimeError("requests 不可用")
                        sess = self._session
                        if sess is not None:
                            resp = sess.get(url, headers=py_hdrs, timeout=(2.5, call_ms))
                        else:
                            resp = requests.get(url, headers=py_hdrs, timeout=(2.5, call_ms))
                        content = resp.text or ""
                        if self._is_good_html(resp.status_code, content):
                            text = content
                        else:
                            last_err = "py HTTP %s (%dB)" % (resp.status_code, len(content))
                except BaseException as e:
                    last_err = "%s %s: %s" % (ch, type(e).__name__, str(e)[:80])
                if text:
                    return self._cache_html(url, text)

            # 最后兜底：纯标准库 urllib（即使运行环境缺 requests / net 也能工作，支持 gzip/deflate）
            rem_ms = budget_ms - (time.monotonic() - t0) * 1000.0
            if rem_ms > 1500 and attempt in (1, 3):
                try:
                    u_hdrs = self._browser_headers(referer=url)
                    u_hdrs["Connection"] = "close"
                    status_code, content = self._fetch_via_urllib(url, u_hdrs, min(8.0, rem_ms / 1000.0 - 0.5))
                    if self._is_good_html(status_code, content):
                        return self._cache_html(url, content)
                    last_err = "urllib HTTP %s (%dB)" % (status_code, len(content))
                except BaseException as e:
                    last_err = "urllib %s: %s" % (type(e).__name__, str(e)[:80])

        raise RuntimeError("4K-AV 页面获取失败（%s）：%s" % (url[:80], last_err or "超时/403"))

    def _cache_html(self, url, text):
        with self._lock:
            self._html_cache[url] = (time.monotonic(), text)
            if len(self._html_cache) > 120:
                self._html_cache.clear()
        return text

    @staticmethod
    def _is_good_html(code, content):
        if not (200 <= int(code or 0) < 300) or not content or len(content) <= 1500:
            return False
        head = content[:1200]
        if "<h1>403 Forbidden</h1>" in head or "Just a moment" in head or "Attention Required" in head:
            return False
        return True

    @staticmethod
    def _fetch_via_urllib(url, headers, timeout_s):
        req = urllib.request.Request(url, headers=headers)
        try:
            ctx = ssl.create_default_context()
            opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=ctx))
            resp = opener.open(req, timeout=max(2.0, timeout_s))
        except ssl.SSLError:
            ctx = ssl._create_unverified_context()
            opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=ctx))
            resp = opener.open(req, timeout=max(2.0, timeout_s))
        try:
            raw = resp.read()
            final_url = resp.geturl()
            code = resp.getcode()
            resp_headers = {k.lower(): v for k, v in dict(resp.headers).items()}
        finally:
            try:
                resp.close()
            except BaseException:
                pass
        enc = str(resp_headers.get("content-encoding") or "").lower()
        if "gzip" in enc:
            try:
                raw = gzip.decompress(raw)
            except BaseException:
                pass
        elif "deflate" in enc:
            try:
                raw = zlib.decompress(raw)
            except BaseException:
                try:
                    raw = zlib.decompress(raw, -zlib.MAX_WBITS)
                except BaseException:
                    pass
        text = raw.decode("utf-8", "ignore")
        return int(code or 0), text

    @staticmethod
    def _soup(html):
        try:
            return BeautifulSoup(html, "lxml")
        except Exception:
            return BeautifulSoup(html, "html.parser")

    def _norm_page_url(self, href):
        u = urljoin(self.host + "/", str(href or "").strip())
        u = u.replace("https://www.4k-av.com/", self.host + "/")
        u = u.replace("http://www.4k-av.com/", self.host + "/")
        u = u.replace("http://4k-av.com/", self.host + "/")
        return u

    # ---------------- 列表解析与反向分页链路 ----------------

    def _parse_cards(self, soup):
        nodes = soup.select("div.NTMitem")
        if not nodes:
            nodes = soup.select("div.RTMitem")
        out = []
        seen = set()
        for node in nodes:
            try:
                a = node.select_one(".title a[href]") or node.find("a", href=re.compile(r"^/(movie|tv)/\d"))
                if not a:
                    continue
                page_url = self._norm_page_url(a.get("href"))
                if page_url in seen:
                    continue
                seen.add(page_url)

                h2 = node.select_one(".title h2")
                name = (h2.get_text(strip=True) if h2 else "") or a.get("title") or ""
                img = node.select_one(".poster img") or node.find("img")
                pic = ""
                if img:
                    for attr in ("data-src", "data-original", "data-lazy", "src"):
                        v = img.get(attr)
                        if v and not str(v).startswith("data:image"):
                            pic = str(v).strip()
                            break
                if not name and img:
                    name = re.sub(r"\s*(电影海报|海报)$", "", str(img.get("alt") or "")).strip()
                if not name:
                    continue
                if not pic:
                    # 站方海报固定命名 poster_nail.jpg，缺图时按详情页路径兜底（已实测 200）
                    pic = page_url.rstrip("/") + "/poster_nail.jpg"

                remarks = ""
                poster_box = node.select_one(".poster")
                if poster_box:
                    sp_badge = poster_box.find("span")
                    if sp_badge:
                        remarks = sp_badge.get_text(strip=True)
                if not remarks:
                    rl = node.select_one('.resyear label[title="分辨率"]')
                    if rl:
                        remarks = rl.get_text(strip=True).split("/")[0].strip()
                if len(remarks) > 18:
                    remarks = remarks[:18]

                out.append({
                    "vod_id": page_url,
                    "vod_name": name,
                    "vod_pic": pic,
                    "vod_remarks": remarks,
                    "vod_play_id": page_url,
                })
            except BaseException:
                continue
        return out

    @staticmethod
    def _find_next(soup, current_url):
        a = soup.select_one('#MainContent_header_nav a[title="下一页"]') or soup.find("a", attrs={"title": "下一页"})
        if a and a.get("href"):
            return urljoin(current_url, a.get("href"))
        return ""

    @staticmethod
    def _find_page_info(soup):
        el = soup.select_one(".page-number") or soup.select_one("#MainContent_header_nav")
        if el:
            m = re.search(r"页次\s*(\d+)\s*/\s*(\d+)", el.get_text(" ", strip=True))
            if m:
                try:
                    return int(m.group(1)), int(m.group(2))
                except Exception:
                    pass
        return 0, 0

    def _find_total_pages(self, soup):
        return self._find_page_info(soup)[1]

    @staticmethod
    def _direct_page_url(first_url, site_num):
        # 目录类分页为 page-N.html，搜索分页为 ?u=xxx&page=N
        sp = urlsplit(first_url)
        path = sp.path or "/"
        if not path.endswith("/"):
            return ""
        new_path = path.rstrip("/") + "/page-%d.html" % site_num
        if sp.query:
            return "%s://%s%s?%s" % (sp.scheme, sp.netloc, new_path, sp.query)
        return "%s://%s%s" % (sp.scheme, sp.netloc, new_path)

    def _dedupe_items(self, items, st, k):
        prev_ids = set()
        for pk, pv in st["steps"].items():
            if pk < k:
                for it in pv[0]:
                    prev_ids.add(it.get("vod_id"))
        if prev_ids and k > 1:
            items = [it for it in items if it.get("vod_id") not in prev_ids]
        return items

    def _list_page(self, qkey, first_url, pg):
        pg = max(1, int(pg or 1))
        now = time.monotonic()
        with self._lock:
            st = self._nav_cache.get(qkey)
            if st and now - st["ts"] < 900 and pg in st["steps"]:
                items, next_url, total_pages = st["steps"][pg]
                if not total_pages:
                    total_pages = pg + 1 if next_url else pg
                return items, total_pages, bool(next_url)
            if st is None or now - st["ts"] >= 900:
                st = {"ts": now, "steps": {}}
                self._nav_cache[qkey] = st

        # 先确保第 1 页（即站方最新页，URL 为栏目根路径，对应站方页码 total/total）已加载
        if 1 not in st["steps"]:
            try:
                html = self._fetch_html(first_url, budget_ms=11000)
                soup = self._soup(html)
                items = self._parse_cards(soup)
                next_url = self._find_next(soup, first_url)
                total_pages = self._find_total_pages(soup)
                st["steps"][1] = (items, next_url, total_pages)
            except BaseException:
                if pg == 1:
                    raise

        total_pages_known = st["steps"].get(1, (None, None, 0))[2] or 0
        if total_pages_known > 0 and pg > total_pages_known:
            return [], total_pages_known, False

        # 直接跳页（借鉴对方 page-N.html 直取思路，但按本站「根目录最新、page-1 最老」反序换算）：
        # 用户第 pg 页对应站方编号 site_num = total_pages - pg + 1，无需一页页串行爬过去。
        if pg > 1 and total_pages_known > 0 and pg not in st["steps"]:
            site_num = total_pages_known - pg + 1
            dir_url = self._direct_page_url(first_url, site_num)
            if dir_url:
                try:
                    html = self._fetch_html(dir_url, budget_ms=11000)
                    soup = self._soup(html)
                    cur_no, total_no = self._find_page_info(soup)
                    if cur_no == site_num and (not total_no or total_no == total_pages_known):
                        items = self._dedupe_items(self._parse_cards(soup), st, pg)
                        next_url = self._find_next(soup, dir_url)
                        st["steps"][pg] = (items, next_url, total_pages_known)
                        return items, total_pages_known, bool(next_url)
                except BaseException:
                    # 直跳失败则继续走下方「下一页」链路兜底
                    pass

        t0 = time.monotonic()
        fetches = 0
        k = 1
        while k <= pg and fetches < 8:
            if k in st["steps"]:
                k += 1
                continue
            if (time.monotonic() - t0) > 16.0:
                break
            if k == 1:
                url = first_url
            else:
                prev = st["steps"].get(k - 1)
                if not prev:
                    break
                if not prev[1]:
                    total_pages = prev[2] or (k - 1)
                    st["steps"][k] = (prev[0], "", total_pages)
                    return prev[0], total_pages, False
                url = prev[1]

            html = self._fetch_html(url, budget_ms=10000)
            soup = self._soup(html)
            items = self._dedupe_items(self._parse_cards(soup), st, k)
            next_url = self._find_next(soup, url)
            total_pages = self._find_total_pages(soup)
            st["steps"][k] = (items, next_url, total_pages)
            fetches += 1
            k += 1

        if pg in st["steps"]:
            items, next_url, total_pages = st["steps"][pg]
            if not total_pages:
                total_pages = pg + 1 if next_url else pg
            return items, total_pages, bool(next_url)

        keys = sorted(st["steps"].keys())
        if keys:
            far = st["steps"][keys[-1]]
            tp = far[2] or keys[-1]
            if pg > tp:
                return [], tp, False
            return far[0], max(tp, keys[-1]), bool(far[1])
        return [], max(1, pg), False

    # ---------------- FongMi 入口 ----------------

    @_safe_entry
    def homeContent(self, filter):
        classes = [
            {"type_id": "/tv/", "type_name": "电视剧"},
            {"type_id": "/movie/", "type_name": "电影"},
        ]
        for tag in HOT_TAGS:
            classes.append({
                "type_id": "/tag/" + quote(tag, safe="") + "/",
                "type_name": tag,
            })
        cur_year = time.localtime().tm_year
        for y in range(cur_year, cur_year - 10, -1):
            classes.append({"type_id": "/%d/" % y, "type_name": "%d年" % y})
        return {"class": classes}

    @_safe_entry
    def homeVideoContent(self):
        if not self.load_home_video:
            return {"list": []}
        try:
            html = self._fetch_html(self.host + "/", budget_ms=8000)
            items = self._parse_cards(self._soup(html))[:24]
            return {"list": items}
        except BaseException as e:
            self._last_error = str(e)
            return {"list": []}

    @_safe_entry
    def categoryContent(self, tid, pg, filter, extend):
        tid = str(tid or "/movie/")
        try:
            pg_i = max(1, int(str(pg or "1")))
        except Exception:
            pg_i = 1

        if tid in ("movie", "latest"):
            path = "/movie/"
        elif tid in ("tv", "teleplay"):
            path = "/tv/"
        elif tid.startswith("http"):
            sp_u = urlsplit(tid)
            path = sp_u.path or "/"
            if sp_u.query:
                path += "?" + sp_u.query
        elif tid.startswith("/"):
            path = tid
        else:
            path = "/" + tid.strip("/") + "/"

        first_url = urljoin(self.host + "/", path)
        qkey = "cat:" + path
        try:
            items, total_pages, more = self._list_page(qkey, first_url, pg_i)
            return {
                "page": pg_i,
                "pagecount": max(1, int(total_pages or 1)),
                "limit": len(items) or 24,
                "list": items,
            }
        except BaseException as e:
            self._last_error = str(e)
            err_url = self.host + "/__4kav_error__"
            return {
                "page": pg_i,
                "pagecount": 1,
                "limit": 1,
                "list": [{
                    "vod_id": err_url,
                    "vod_name": "加载失败，点击查看原因",
                    "vod_pic": "",
                    "vod_remarks": "网络/403",
                }],
            }

    @staticmethod
    def _classify_stream(url):
        low = (url or "").lower()
        seg = [s for s in low.split("/") if s]
        if any(s in ("4k", "2160", "2160p", "uhd") for s in seg) or "/4k/" in low:
            return "4k", "4K HDR"
        if "1080phq" in low:
            return "1080hq", "1080P高码"
        if any(s in ("1080", "1080p") for s in seg) or "/1080p/" in low:
            return "1080", "1080P高清"
        if any(s in ("720", "720p") for s in seg) or "/720p/" in low:
            return "720", "720P高清"
        return "other", "高清备选"

    def _extract_play_info(self, soup, page_url):
        """提取页面全部可用流并按真实分辨率命名（避免把 1080PHQ 叫成 4K、把 720P 叫成 1080P）。"""
        candidates = []  # [(prio, url)] prio: vlc 优先于 source，便于 4K/高码 排在前面

        for a in soup.find_all("a", href=re.compile(r"^vlc://", re.I)):
            u = "https://" + str(a["href"])[len("vlc://"):].lstrip("/")
            u = u.strip()
            if ".m3u8" in u.lower():
                candidates.append((0, u))

        src_tag = soup.select_one("video source[src]") or soup.find("source", src=True)
        if src_tag and src_tag.get("src"):
            u = urljoin(page_url, str(src_tag["src"]).strip())
            if ".m3u8" in u.lower():
                candidates.append((1, u))

        for m in re.finditer(r'https?://[^\s"\'<>\\]+?\.m3u8', str(soup)):
            candidates.append((2, m.group(0)))

        default_4k = str(getattr(self, "default_quality", "4k")) != "1080"
        rank_map = (
            {"4k": 0, "1080hq": 1, "1080": 1, "720": 3, "other": 4}
            if default_4k else
            {"4k": 2, "1080hq": 0, "1080": 1, "720": 3, "other": 4}
        )

        raw_lines = []
        seen_url = set()
        seen_label = set()
        for prio, u in candidates:
            if u in seen_url:
                continue
            seen_url.add(u)
            key, label = self._classify_stream(u)
            if label in seen_label:
                continue
            seen_label.add(label)
            raw_lines.append((rank_map.get(key, 4), prio, label, u))

        raw_lines.sort(key=lambda x: (x[0], x[1]))
        lines = [(label, u) for _, _, label, u in raw_lines]

        pic = ""
        pimg = soup.select_one('img[src*="/poster_nail"]') or soup.find("img", src=re.compile(r"poster"))
        if pimg and pimg.get("src"):
            pic = str(pimg.get("src"))
        if not pic:
            pic = page_url.rstrip("/") + "/poster_nail.jpg"
        return lines, pic

    @_safe_entry
    def detailContent(self, ids):
        self._ensure_exo_engine()
        if isinstance(ids, str):
            ids = [ids]
        if not isinstance(ids, list) or not ids:
            return {"list": []}

        out = []
        for raw_id in ids[:3]:
            raw = str(raw_id or "").strip()
            if raw == self.host + "/__4kav_error__":
                out.append({
                    "vod_id": raw,
                    "vod_name": "页面加载失败说明",
                    "vod_pic": "",
                    "type_name": "网络提示",
                    "vod_content": (
                        "无法拉取 4k-av.com 页面：\n%s\n\n"
                        "排查建议：\n"
                        "1. 4k-av.com 使用 Cloudflare 节点（104.21.x.x / 172.67.x.x），国内部分运营商直连会被阻断或 WAF 拦截。\n"
                        "2. 请开启代理/VPN，或在代理软件「分应用代理」里只勾选「影视TV」再重试。\n"
                        "3. 若开了代理仍报错，彻底划掉后台重开 App。"
                    ) % (self._last_error or "未知错误"),
                    "vod_play_from": "",
                    "vod_play_url": "",
                })
                continue

            page_url = self._norm_page_url(raw)
            try:
                html = self._fetch_html(page_url, budget_ms=16000)
            except BaseException as e:
                self._last_error = str(e)
                out.append({
                    "vod_id": page_url,
                    "vod_name": "详情获取失败（点下方按钮重试）",
                    "vod_pic": "",
                    "type_name": "网络异常",
                    "vod_content": "拉取详情失败：%s\n\n点播放按钮可重新尝试拉取该页。" % str(e)[:220],
                    "vod_play_from": "重试",
                    "vod_play_url": "重新加载页面$" + page_url,
                })
                continue

            soup = self._soup(html)
            h1 = soup.find("h1")
            title = h1.get_text(strip=True) if h1 else ""
            if not title and soup.title and soup.title.string:
                title = soup.title.string.strip().split(" - ")[0].strip()
            title = title or page_url.rstrip("/").split("/")[-1]

            play_lines, pic = self._extract_play_info(soup, page_url)
            now_wall = time.time()
            with self._lock:
                self._play_cache[page_url] = (now_wall, {"lines": play_lines, "pic": pic})
                if len(self._play_cache) > 600:
                    self._play_cache.clear()

            # 剧集选集列表：ul#rtlist（跨季标签 S01E02 或 EP02），当前集无 <a> 用当前页 URL
            eps = []
            ep_seen = set()
            for li in soup.select("ul#rtlist li"):
                sp_lbl = li.find("span")
                lbl = sp_lbl.get_text(strip=True) if sp_lbl else ""
                a = li.find("a", href=True)
                ep_url = self._norm_page_url(a["href"]) if a else page_url
                if not lbl and a:
                    lbl = a.get("title") or ("第%d集" % (len(eps) + 1))
                if not lbl:
                    lbl = "第%d集" % (len(eps) + 1)
                lbl = lbl.replace("$", " ").replace("#", " ")[:30]
                if ep_url in ep_seen:
                    continue
                ep_seen.add(ep_url)
                eps.append((lbl, ep_url))

            # 确保当前详情页在选集列表中，并用 vod_play_id 精确选中当前集（跨季合并时不会误跳第 1 季第 1 集）
            play_id = ""
            for _, u in eps:
                if u.rstrip("/") == page_url.rstrip("/"):
                    play_id = u
                    break
            if not eps:
                eps = [("正片", page_url)]
                play_id = page_url
            elif not play_id:
                eps.insert(0, ("当前集", page_url))
                play_id = page_url

            line_text = "#".join("%s$%s" % (lbl, u) for lbl, u in eps)
            if play_lines:
                lines = [lb for lb, _ in play_lines]
                urls = [line_text for _ in play_lines]
            else:
                # 本页暂未解析到 m3u8 时提供占位行，避免空 vod_play_url 报「找不到指定的播放项目」
                lines = ["点击重试"]
                urls = ["重新解析本片$" + page_url]

            desc_el = soup.find("meta", attrs={"name": "description"})
            desc = desc_el.get("content") if desc_el and desc_el.get("content") else ""
            info_bits = []
            apple_only_4k = False
            for sp_i in soup.select(".videodetail span"):
                t = sp_i.get_text(" ", strip=True)
                if t.startswith("*") and "4K" in t:
                    apple_only_4k = True
                    continue
                if t:
                    info_bits.append(t)
            tags = [a.get_text(strip=True) for a in soup.select("#MainContent_tags a, .tags a")]
            tags = [t for t in tags if t and len(t) < 12][:8]

            content_parts = []
            if desc:
                content_parts.append(desc)
            if info_bits:
                content_parts.append(" · ".join(info_bits[:4]))
            if tags:
                content_parts.append("标签：" + " #".join([""] + tags))
            if any("4K" in lb for lb in lines):
                alt_labels = [lb for lb in lines if "4K" not in lb]
                alt_txt = "或".join("「%s」" % lb for lb in alt_labels[:2]) if alt_labels else "其他非 4K 线路"
                if apple_only_4k:
                    content_parts.append("提示：站方标注「4K 仅苹果设备」（HEVC/fMP4 编码），安卓手机或电视若 4K 黑屏/卡顿/无声，请切换到%s。" % alt_txt)
                else:
                    content_parts.append("提示：若 4K 线路卡顿或解码异常，可切换 %s 观看。" % alt_txt)

            year_m = re.search(r"(19|20)\d{2}", "".join(info_bits)) or re.search(r"(19|20)\d{2}", desc)
            year = year_m.group(0) if year_m else ""
            is_tv = len(eps) > 1 or any(re.match(r"^(?:EP\d|S\d+E\d+)", e[0]) for e in eps)

            out.append({
                "vod_id": page_url,
                "vod_name": title,
                "vod_pic": pic,
                "type_name": "电视剧" if is_tv else "电影",
                "vod_year": year,
                "vod_actor": "",
                "vod_content": "\n".join(content_parts),
                "vod_play_from": "$$$".join(lines),
                "vod_play_url": "$$$".join(urls),
                "vod_play_id": play_id,
            })

        if out:
            return {"list": out}
        return {"list": [], "msg": "未获取到详情"}

    @_safe_entry
    def playerContent(self, flag, id, vipFlags):
        self._ensure_exo_engine()
        page_url = self._norm_page_url(id)
        now = time.time()
        info = None

        with self._lock:
            hit = self._play_cache.get(page_url)
            if hit and now - hit[0] < 6 * 3600:
                info = hit[1]

        if not info or not info.get("lines"):
            try:
                html = self._fetch_html(page_url, budget_ms=12000)
                soup = self._soup(html)
                play_lines, pic = self._extract_play_info(soup, page_url)
                info = {"lines": play_lines, "pic": pic}
                with self._lock:
                    self._play_cache[page_url] = (time.time(), info)
            except BaseException as e:
                return {
                    "parse": 0,
                    "jx": 0,
                    "msg": ("获取播放页失败（可重试或开代理）：" + str(e)[:110])[:150],
                }

        flag_s = str(flag or "").strip()
        p_lines = info.get("lines") or []
        m3u8 = ""
        # 优先精确/模糊匹配点击的线路名
        for lb, u in p_lines:
            if lb == flag_s:
                m3u8 = u
                break
        if not m3u8:
            for lb, u in p_lines:
                if flag_s and (flag_s in lb or lb in flag_s):
                    m3u8 = u
                    break
        if not m3u8:
            if "1080" in flag_s:
                m3u8 = next((u for lb, u in p_lines if "1080" in lb), "")
            elif "720" in flag_s:
                m3u8 = next((u for lb, u in p_lines if "720" in lb), "")
            elif "4k" in flag_s.lower():
                m3u8 = next((u for lb, u in p_lines if "4k" in lb.lower()), "")
        if not m3u8 and p_lines:
            m3u8 = p_lines[0][1]

        if not m3u8:
            return {"parse": 0, "jx": 0, "msg": "该集未找到可用 m3u8 地址，请重试"}

        return {
            "parse": 0,
            "jx": 0,
            "url": m3u8,
            "header": {
                "User-Agent": self.ua,
                "Referer": page_url,
            },
            "artwork": info.get("pic") or "",
            "format": "application/x-mpegURL",
        }

    @_safe_entry
    def searchContent(self, key, quick, pg="1"):
        key = str(key or "").strip()
        try:
            pg_i = max(1, int(str(pg or "1")))
        except Exception:
            pg_i = 1
        if not key:
            return {"page": 1, "pagecount": 1, "limit": 0, "list": []}

        first_url = "%s/s?%s" % (self.host, urlencode({"u": key}))
        qkey = "search:" + key
        try:
            items, total_pages, more = self._list_page(qkey, first_url, pg_i)
            pagecount = total_pages if total_pages > 0 else (pg_i + 1 if more else pg_i)
            return {
                "page": pg_i,
                "pagecount": max(1, int(pagecount)),
                "limit": len(items) or 24,
                "list": items,
            }
        except BaseException as e:
            self._last_error = str(e)
            return {"page": pg_i, "pagecount": 1, "limit": 0, "list": []}

    def isVideoFormat(self, url):
        u = str(url or "").lower().split("?", 1)[0]
        return u.endswith(".m3u8") or u.endswith(".mp4")

    def manualVideoCheck(self):
        return False
