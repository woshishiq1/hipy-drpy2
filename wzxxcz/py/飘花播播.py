# coding=utf-8
"""
飘花播播 7itv.com | TVBox Python 爬虫 
站点: https://www.7itv.com/ (MacCMS V10 + mxtheme 模板)
备域: kan.7itv.com (域名被屏蔽时切换)
关键:
  - 数量实时: vodshow 分页块尾页链接每次实时读 (零快照)
  - 12段筛选路由: /vodshow/{tid}-{area}-{by}-{class}-{lang}-{letter}-{}-{}-{page}-{}-{}-{year}.html
  - 播放 player_aaaa.url = base64(百分号编码m3u8), b64decode->unquote 得直链
  - 线路名取详情 data-dropdown-value tab(DOM顺序), 剧集取 panel 按 sid 顺序
  - 简介添加指定前缀
"""
import re
import sys
import json
import time
import base64
import urllib.parse

sys.path.append('..')

try:
    from base.spider import Spider
except ImportError:
    try:
        import requests as _rq
        try:
            import urllib3
            urllib3.disable_warnings()
        except Exception:
            pass

        class _BaseSpider:
            def __init__(self):
                self._session = None

            @property
            def _sess(self):
                if self._session is None:
                    self._session = _rq.Session()
                    self._session.verify = False
                    adapter = _rq.adapters.HTTPAdapter(
                        pool_connections=10, pool_maxsize=10, max_retries=0)
                    self._session.mount('https://', adapter)
                    self._session.mount('http://', adapter)
                return self._session

            def fetch(self, url, headers=None, **kw):
                timeout = kw.pop('timeout', 15)
                r = self._sess.get(url, headers=headers, timeout=timeout, **kw)
                r.encoding = 'utf-8'
                return r

            def log(self, *a, **kw):
                try:
                    print("[7itv]", *a)
                except Exception:
                    pass

        Spider = _BaseSpider
    except ImportError:
        import gzip as _gz
        import ssl as _ssl
        import urllib.request as _uq

        class _Rsp:
            def __init__(self, data, headers):
                self.content = data
                self.text = data.decode("utf-8", "ignore")
                self.headers = headers

            def get(self, k, d=""):
                try:
                    return self.headers.get(k, d)
                except Exception:
                    return d

        class _BaseSpider:
            def __init__(self):
                pass

            def fetch(self, url, headers=None, **kw):
                timeout = kw.pop('timeout', 15)
                req = _uq.Request(url, headers=headers or {})
                ctx = _ssl._create_unverified_context()
                rsp = _uq.urlopen(req, timeout=timeout, context=ctx)
                data = rsp.read()
                rsp.close()
                hdr = dict(rsp.headers.items()) if hasattr(rsp, "headers") else {}
                if hdr.get("Content-Encoding", "") == "gzip":
                    try:
                        data = _gz.decompress(data)
                    except Exception:
                        pass
                return _Rsp(data, hdr)

            def log(self, *a, **kw):
                try:
                    print("[7itv]", *a)
                except Exception:
                    pass

        Spider = _BaseSpider


HOST = "https://www.7itv.com"
BACKUP_HOSTS = ["https://kan.7itv.com", "https://7itv.com"]
UA = ("Mozilla/5.0 (Linux; Android 13; M2012K11AC) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0.0.0 Mobile Safari/537.36")
DEFAULT_PIC = HOST + "/mxtheme/images/load.gif"

INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"

# 导航逐字: 电影/剧集/综艺/动漫/短剧
CLASSES = [
    {"type_id": "1", "type_name": "电影"},
    {"type_id": "2", "type_name": "剧集"},
    {"type_id": "3", "type_name": "综艺"},
    {"type_id": "4", "type_name": "动漫"},
    {"type_id": "5", "type_name": "短剧"},
]

# 筛选面板逐字抄自 /vodshow/{tid}-----------.html (类型维度=tid切换)
_TYPE_MAP = {
    "1": [("全部", "1"), ("动作片", "6"), ("喜剧片", "7"), ("爱情片", "8"),
          ("科幻片", "9"), ("恐怖片", "10"), ("剧情片", "11"),
          ("战争片", "12"), ("纪录片", "21"), ("其他片", "22")],
    "2": [("全部", "2"), ("国产剧", "13"), ("港台剧", "14"), ("日韩剧", "15"),
          ("欧美剧", "16"), ("海外剧", "20")],
}
_YEARS = [("全部", "")] + [(str(y), str(y)) for y in range(2026, 2018, -1)]
_LETTERS = [("全部", "")] + [(c, c) for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"] + [("0-9", "0-9")]
_SORTS = [("按时间排序", "time"), ("按人气排序", "hits"), ("按评分排序", "score")]

FILTERS = {}
for c in CLASSES:
    tid = c["type_id"]
    fl = []
    if tid in _TYPE_MAP:
        fl.append({"key": "class", "name": "类型",
                   "value": [{"n": n, "v": v} for n, v in _TYPE_MAP[tid]]})
    fl.append({"key": "year", "name": "年份",
               "value": [{"n": n, "v": v} for n, v in _YEARS]})
    fl.append({"key": "letter", "name": "字母",
               "value": [{"n": n, "v": v} for n, v in _LETTERS]})
    fl.append({"key": "by", "name": "排序",
               "value": [{"n": n, "v": v} for n, v in _SORTS]})
    FILTERS[tid] = fl


# ===================== 正则 =====================
_RE_CARD = re.compile(
    r'<a[^>]*href="(/voddetail/\d+\.html)"[^>]*title="([^"]*)"'
    r'[\s\S]{0,500}?data-original="([^"]*)"', re.S | re.I)
# 卡片整块: 抓 备注(module-item-note 副标题) + 图 + 名, 兼容分类页/搜索页
_RE_CARD_BLOCK = re.compile(
    r'<a\b(?=[^>]*\bhref="/voddetail/\d+\.html")[^>]*>([\s\S]{0,2000}?)</a>',
    re.S | re.I)
_RE_B_HREF = re.compile(r'href="(/voddetail/\d+\.html)"', re.I)
_RE_B_TITLE_ATTR = re.compile(r'\btitle="([^"]*)"', re.I)
_RE_B_NOTE = re.compile(r'module-item-note">([\s\S]*?)</div>', re.I)
_RE_B_PIC = re.compile(r'data-original="([^"]+)"', re.I)
_RE_B_NAME = re.compile(r'module-poster-item-title">([\s\S]*?)</div>', re.I)
_RE_B_ALT = re.compile(r'\balt="([^"]*)"', re.I)
_RE_B_STRONG = re.compile(r'<strong[^>]*>([\s\S]*?)</strong>', re.I)
_RE_HREF = re.compile(r'href="(/voddetail/\d+\.html)"', re.I)
_RE_IMG_ALT = re.compile(r'data-original="([^"]+)"[^>]*alt="([^"]*)"', re.I)
_RE_IMG_ALT2 = re.compile(r'alt="([^"]*)"[^>]*data-original="([^"]+)"', re.I)
_RE_H1 = re.compile(r'<h1[^>]*>([\s\S]*?)</h1>', re.I)
_RE_TAGS = re.compile(r'<div class="module-info-tag-link"[^>]*>[\s\S]*?'
                      r'(?:title="([^"]*)"[^>]*>)?[^>]*>([^<]+)</a>', re.I)
_RE_INFO_ITEM = re.compile(
    r'<span class="module-info-item-title">([^<：]+)：</span>'
    r'<div class="module-info-item-content">([\s\S]*?)</div>', re.I)
_RE_INTRO = re.compile(
    r'<div class="module-info-introduction-content">([\s\S]*?)</div>', re.I)
_RE_PLAYER_AA = re.compile(r'var player_aaaa\s*=\s*(\{[\s\S]*?\})\s*</script>', re.I)
_RE_VODSHOW_LINK = re.compile(r'href="(/vodshow/[^"]+\.html)"', re.I)
_RE_CF_ERR = re.compile(r'cf-error-details|Web server is returning|正在检测', re.I)
_RE_TAIL = re.compile(r'href="/vodshow/[^"]*?-(\d+)---[^"]*"[^>]*title="尾页"', re.I)


class Spider(Spider):

    def getName(self):
        return "飘花播播"

    def init(self, extend=""):
        try:
            self.extend = json.loads(extend) if extend else {}
        except Exception:
            self.extend = {}
        self.site_url = (self.extend.get("site") or HOST).rstrip("/")
        self.hosts = [self.site_url] + [h for h in BACKUP_HOSTS if h != self.site_url]
        self._host_idx = 0
        self.headers = {
            "User-Agent": UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            "Referer": self.site_url + "/",
        }
        self.default_pic = DEFAULT_PIC
        self._play_cache = {}
        self.log("init: site=%s hosts=%s" % (self.site_url, self.hosts))

    def _raw_get(self, url, headers, timeout):
        import urllib.request
        import ssl
        import gzip
        req = urllib.request.Request(url, headers=headers)
        ctx = ssl._create_unverified_context()
        rsp = urllib.request.urlopen(req, timeout=timeout, context=ctx)
        data = rsp.read()
        hdr = dict(rsp.headers.items()) if hasattr(rsp, "headers") else {}
        rsp.close()
        if hdr.get("Content-Encoding", "") == "gzip":
            try:
                data = gzip.decompress(data)
            except Exception:
                pass
        return data.decode("utf-8", "ignore")

    def _fetch(self, url, timeout=25, headers=None):
        # URL 用当前host; 失败则切备域重试(域名被屏蔽容灾)
        h = dict(self.headers)
        if headers:
            h.update(headers)
        path = ""
        try:
            p = urllib.parse.urlparse(url)
            path = p.path + (("?" + p.query) if p.query else "")
        except Exception:
            path = url
        urls = [self.hosts[self._host_idx] + path]
        for bh in self.hosts:
            if bh not in urls:
                urls.append(bh + path)
        sleeps = [1.0, 1.5, 2.0, 2.0, 2.0]
        tries = 0
        for attempt in range(5):
            for u in urls:
                tries += 1
                try:
                    rsp = self.fetch(u, headers=h, timeout=timeout)
                    if hasattr(rsp, "text"):
                        text = rsp.text or ""
                    elif hasattr(rsp, "content"):
                        text = rsp.content.decode("utf-8", "ignore")
                    else:
                        text = str(rsp)
                except Exception as e:
                    self.log("fetch FAIL(%d) %s -> %s" % (tries, u, e))
                    text = ""
                if text and _RE_CF_ERR.search(text):
                    text = ""
                if text and "voddetail" not in text and "module" not in text and \
                        "searchbar" not in text and "播放器" not in text and len(text) < 2000:
                    text = ""
                if text:
                    return text
            time.sleep(sleeps[attempt] if attempt < len(sleeps) else 2.0)
        # urllib 兜底轮
        for u in urls:
            try:
                text = self._raw_get(u, h, timeout)
                if text and not _RE_CF_ERR.search(text):
                    return text
            except Exception as e:
                self.log("urllib FAIL %s -> %s" % (u, e))
        return ""

    def _fix_url(self, url):
        if not url:
            return ""
        url = url.strip()
        if url.startswith("//"):
            return "https:" + url
        if url.startswith("http"):
            return url
        if url.startswith("/"):
            return self.site_url + url
        return urllib.parse.urljoin(self.site_url + "/", url)

    def _clean(self, s):
        if not s:
            return ""
        s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
        s = re.sub(r"<[^>]+>", " ", s)
        s = (s.replace("&nbsp;", " ").replace("\xa0", " ")
              .replace("&amp;", "&").replace("&quot;", '"')
              .replace("&#39;", "'").replace("&lt;", "<").replace("&gt;", ">"))
        s = re.sub(r"[ \t\r\f\v]+", " ", s)
        s = re.sub(r"\n{2,}", "\n", s)
        return s.strip()

    def _extract_videos(self, html):
        videos = []
        seen = set()
        if not html:
            return videos
        # 主通道: 卡片整块, 副标题取 module-item-note (更新至第X集 / 完结 / 评分等)
        for m in _RE_CARD_BLOCK.finditer(html):
            block = m.group(1)
            hm = _RE_B_HREF.search(m.group(0))
            if not hm:
                continue
            href = hm.group(1)
            if href in seen:
                continue
            seen.add(href)
            # 标题: a title -> 卡片标题 -> img alt -> strong
            name = ""
            tm = _RE_B_TITLE_ATTR.search(m.group(0))
            if tm:
                name = self._clean(tm.group(1))
            if not name:
                nm = _RE_B_NAME.search(block)
                if nm:
                    name = self._clean(nm.group(1))
            if not name:
                am = _RE_B_ALT.search(block)
                if am:
                    name = self._clean(am.group(1))
            if not name:
                sm = _RE_B_STRONG.search(block)
                if sm:
                    name = self._clean(sm.group(1))
            pic = ""
            pm = _RE_B_PIC.search(block)
            if pm:
                pic = self._fix_url(pm.group(1))
            # 副标题(备注)
            note = ""
            nt = _RE_B_NOTE.search(block)
            if nt:
                note = self._clean(nt.group(1))
            videos.append({
                "vod_id": href,
                "vod_name": name[:100] or href.split("/")[-1].split(".")[0],
                "vod_pic": pic or self.default_pic,
                "vod_remarks": note,
            })
        if not videos:
            # 搜索页卡片: <a href="/voddetail/N.html" class="module-card-item-poster">
            #   ...data-original="pic" alt="片名"... <strong>片名</strong>
            for m in re.finditer(
                    r'href="(/voddetail/\d+\.html)"[^>]*class="module-card-item-poster"'
                    r'[\s\S]{0,500}?data-original="([^"]+)"[^>]*alt="([^"]*)"', html, re.I):
                href, pic, alt = m.group(1), m.group(2), m.group(3)
                if href in seen:
                    continue
                seen.add(href)
                videos.append({
                    "vod_id": href,
                    "vod_name": self._clean(alt)[:100] or href.split("/")[-1].split(".")[0],
                    "vod_pic": self._fix_url(pic) or self.default_pic,
                    "vod_remarks": "",
                })
        if not videos:
            hrefs = _RE_HREF.findall(html)
            for href in hrefs:
                if href in seen:
                    continue
                seen.add(href)
                videos.append({
                    "vod_id": href,
                    "vod_name": href.split("/")[-1].split(".")[0],
                    "vod_pic": self.default_pic,
                    "vod_remarks": "",
                })
        return videos

    def _page_count(self, html):
        if not html:
            return 1
        tails = [int(x) for x in _RE_TAIL.findall(html)]
        if tails:
            return max(tails)
        # 兜底: 扫所有 vodshow 链接第9段
        segs = []
        for link in _RE_VODSHOW_LINK.findall(html):
            try:
                parts = urllib.parse.unquote(link.split(".html")[0]).split("/")[-1].split("-")
                if len(parts) >= 9 and parts[8].isdigit():
                    segs.append(int(parts[8]))
            except Exception:
                pass
        return max(segs) if segs else 1

    def _vodshow_url(self, tid, extend, pg):
        # 12段: {tid}-{area}-{by}-{class}-{lang}-{letter}-{}-{}-{page}-{}-{}-{year}
        area = extend.get("area") or ""
        by = extend.get("by") or ""
        cls = extend.get("class") or ""
        lang = extend.get("lang") or ""
        letter = extend.get("letter") or ""
        year = extend.get("year") or ""
        page = "" if pg <= 1 else str(pg)
        segs = [str(tid), area, by, cls, lang, letter, "", "", page, "", "", year]
        path = "-".join(segs)
        return "%s/vodshow/%s.html" % (self.site_url,
                                       urllib.parse.quote(path, safe="-"))

    # ===================== TVBox 生命周期 =====================
    def homeContent(self, filter=False):
        return {"class": CLASSES, "filters": FILTERS}

    def homeVideoContent(self):
        html = self._fetch(self.site_url + "/")
        self.log("home HTML 长度: %d" % len(html))
        return {"list": self._extract_videos(html)}

    def categoryContent(self, tid, pg, filter, extend):
        page = int(pg) if pg else 1
        if isinstance(extend, str):
            try:
                extend = json.loads(extend)
            except Exception:
                extend = {}
        if not extend:
            extend = {}
        for k in list(extend.keys()):
            if extend[k] in ("", None, "全部"):
                del extend[k]
        # 类型维度是换 tid(子分类), 需把 tid 替换为子分类 id
        real_tid = str(tid)
        cls = extend.get("class")
        if cls and str(cls).isdigit():
            real_tid = str(cls)
            extend = dict(extend)
            extend.pop("class", None)
        url = self._vodshow_url(real_tid, extend, page)
        self.log("category: %s" % url)
        html = self._fetch(url)
        videos = self._extract_videos(html)
        pagecount = self._page_count(html)
        if pagecount < page:
            pagecount = page
        self.log("  最终: %d 条, 总页数: %d" % (len(videos), pagecount))
        return {
            "list": videos, "page": page, "pagecount": pagecount,
            "limit": 40, "total": pagecount * 40,
        }

    def searchContent(self, key, quick, pg="1"):
        page = int(pg) if pg else 1
        keyword = urllib.parse.quote(key)
        url = "%s/vodsearch/-------------.html?wd=%s" % (self.site_url, keyword)
        self.log("search: %s" % url)
        html = self._fetch(url)
        videos = self._extract_videos(html)
        return {"list": videos, "page": page, "pagecount": 1,
                "limit": 40, "total": len(videos)}

    def searchContentPage(self, key, quick, pg="1"):
        return self.searchContent(key, quick, pg)

    def detailContent(self, ids):
        if not ids:
            return {"list": []}
        vod_id = str(ids[0])
        url = vod_id if vod_id.startswith("http") else self._fix_url(vod_id)
        self.log("detail: %s" % url)
        html = self._fetch(url)
        if not html:
            return {"list": []}
        # 标题
        name = ""
        m = _RE_H1.search(html)
        if m:
            name = self._clean(m.group(1))
        if not name:
            m = re.search(r"<title>(.*?)</title>", html, re.S)
            if m:
                name = self._clean(m.group(1).split("_")[0])
        # 封面
        pic = self.default_pic
        m = re.search(r'data-original="([^"]+)"[^>]*alt="', html)
        if m:
            pic = self._fix_url(m.group(1))
        # 标签(年份/地区/类型) -> 副标题与元信息
        tag_area, tag_year, tag_types = "", "", []
        mtag = re.search(r'<div class="module-info-tag">([\s\S]*?)</div></div>', html)
        if mtag:
            tags = re.findall(r'<a[^>]*href="/vodshow/[^"]*"[^>]*>([^<]+)</a>', mtag.group(1))
            # 形如 2026 / 大陆 / 国产剧 / ...
            for t in tags:
                t = self._clean(t)
                if not t:
                    continue
                if re.match(r"^\d{4}$", t):
                    tag_year = t
                elif not tag_area and ("剧" not in t and "片" not in t and "漫" not in t):
                    tag_area = t
                else:
                    tag_types.append(t)
        # 信息行
        infos = {}
        for m in _RE_INFO_ITEM.finditer(html):
            k = self._clean(m.group(1))
            v = re.sub(r'<[^>]+>', ' ', m.group(2))
            v = re.sub(r'\s*/\s*', ', ', self._clean(v)).strip(' ,/')
            infos[k] = v
        director = infos.get("导演", "")
        if director == "暂无":
            director = ""
        actor = infos.get("主演", "")
        if actor == "暂无":
            actor = ""
        # 副标题 = 连载/集数(备注行)
        sub = infos.get("连载") or infos.get("集数") or ""
        if sub == "暂无":
            sub = ""
        # 类型
        type_name = " ".join(tag_types) if tag_types else (infos.get("类型", ""))
        # 简介
        content = ""
        m = _RE_INTRO.search(html)
        if m:
            content = self._clean(m.group(1))
        if not content:
            m = re.search(r'<meta[^>]*name="description"[^>]*content="([^"]*)"', html, re.I)
            if m:
                content = self._clean(m.group(1))
        content = INTRO_PREFIX + ("\n" + content if content else "")

        # 线路 tab (data-dropdown-value, DOM顺序) + panel 剧集
        # 关键: tab 顺序 == panel DOM 顺序 (非 sid 排序!)
        # 实测 谷雨 tab[0]量子云=panel1(sid3); 斗破 tab[0]量子云=panel1(sid2)
        names = re.findall(r'data-dropdown-value="([^"]+)"', html)
        panels = re.findall(r'<div class="module-play-list-content[^"]*">([\s\S]*?)</div>', html)
        play_from, play_url = [], []
        for i, p in enumerate(panels):
            eps = re.findall(r'href="(/vodplay/\d+-(\d+)-\d+\.html)"[^>]*title="([^"]*)"', p)
            fname = names[i] if i < len(names) else ("线路%d" % (i + 1))
            play_from.append(fname)
            eps_str = []
            for href, _, title in eps:
                epname = self._clean(title)
                epname = re.sub(r"^播放[^第]*", "", epname)
                eps_str.append("%s$%s" % (epname, href))
            play_url.append("#".join(eps_str))
        self.log("  线路: %s | 剧集: %s" %
                 (play_from, [len(u.split("#")) for u in play_url]))
        if not play_from:
            return {"list": []}

        vod = {
            "vod_id": vod_id,
            "vod_name": name,
            "vod_pic": pic,
            "vod_content": content,
            "vod_actor": actor,
            "vod_director": director,
            "vod_sub": sub,
            "vod_area": tag_area,
            "vod_year": tag_year,
            "vod_lang": "",
            "type_name": type_name,
            "vod_remarks": sub or ("%d条线路" % len(play_from)),
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url),
        }
        return {"list": [vod]}

    # ===================== 播放 =====================
    def playerContent(self, flag, id, vipFlags):
        play_page = id if id.startswith("http") else self._fix_url(id)
        self.log("player: %s" % play_page)
        now = int(time.time())
        if play_page in self._play_cache:
            ts, res = self._play_cache[play_page]
            if now - ts < 600:
                return res
        html = self._fetch(play_page)
        api_url = ""
        m = _RE_PLAYER_AA.search(html) if html else None
        if m:
            try:
                aa = json.loads(m.group(1))
                api_url = aa.get("url", "")
            except Exception:
                mu = re.search(r'"url"\s*:\s*"([^"]+)"', m.group(1))
                api_url = mu.group(1) if mu else ""
        self.log("  api_url: %s" % (api_url[:100] if api_url else "EMPTY"))
        real_m3u8 = ""
        if api_url:
            # base64 -> unquote -> m3u8
            try:
                dec = base64.b64decode(api_url + "=" * (-len(api_url) % 4))
                dec = dec.decode("utf-8", "ignore")
                dec = urllib.parse.unquote(dec)
                if dec.startswith("http") and ".m3u8" in dec.lower():
                    real_m3u8 = dec
            except Exception as e:
                self.log("  decode FAIL: %s" % e)
            if not real_m3u8 and api_url.startswith("http") and ".m3u8" in api_url.lower():
                real_m3u8 = api_url
        if real_m3u8:
            # master -> 子清单
            if "#EXT" not in real_m3u8:
                real_m3u8 = self._resolve_master(real_m3u8)
            res = {
                "parse": 0, "playUrl": "", "url": real_m3u8,
                "header": {"User-Agent": UA, "Referer": self.site_url + "/"},
            }
            self._play_cache[play_page] = (now, res)
            self.log("  => 直链: %s" % real_m3u8[:160])
            return res
        # 兜底嗅探(失败不写缓存)
        return {"parse": 1, "playUrl": "", "url": play_page,
                "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}

    def _resolve_master(self, url):
        try:
            h = dict(self.headers)
            h["Referer"] = url
            text = self._raw_get(url, h, 20)
        except Exception as e:
            self.log("  master fetch FAIL: %s" % e)
            return url
        if "#EXT-X-STREAM-INF" not in text:
            return url
        lines = [x.strip() for x in text.split("\n") if x.strip()]
        best = ""
        for i, line in enumerate(lines):
            if line.startswith("#EXT-X-STREAM-INF") and i + 1 < len(lines):
                sub = lines[i + 1].strip()
                if sub.startswith("http"):
                    best = sub
                elif sub.startswith("/"):
                    best = urllib.parse.urljoin(url, sub)
                else:
                    best = url.rsplit("/", 1)[0] + "/" + sub
                bw = re.search(r"BANDWIDTH=(\d+)", line)
                if bw and int(bw.group(1)) >= 1500000:
                    break
        return best or url

    def localProxy(self, param):
        try:
            url = ""
            if isinstance(param, dict):
                url = param.get("url", "")
            else:
                for pair in str(param).split("&"):
                    if "=" in pair:
                        k, v = pair.split("=", 1)
                        if k == "url":
                            url = v
            if not url:
                return [200, "image/jpeg", b"", ""]
            url = urllib.parse.unquote(url) if "%" in url else url
            url = self._fix_url(url)
            h = dict(self.headers)
            h["Referer"] = self.site_url + "/"
            text = self._raw_get(url, h, 15)
            return [200, "image/jpeg", text.encode("utf-8", "ignore"), ""]
        except Exception:
            return [200, "image/jpeg", b"", ""]

    def isVideoFormat(self, url):
        return ".m3u8" in url or ".mp4" in url or url.startswith("http")

    def manualVideoCheck(self):
        return False

    def destroy(self):
        pass

    def close(self):
        self.destroy()
