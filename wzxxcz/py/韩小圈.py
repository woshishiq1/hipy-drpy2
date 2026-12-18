# coding=utf-8
"""
韩小圈 jennyhow.com | TVBox Python 爬虫 
关键:
  - MacCMS 内核 + MXone 自定义路由: 分类 /hxq/{tid}-{page}.html、详情 /hanxiaoquan/{id}.html、播放 /play/{vid}-{sid}-{nid}.html
  - 筛选面板(与网站 library-box 逐字一致): 按类型/按时间(2025~2014合辑+more)/时间排序(时间/人气/评分)
    无筛选走 /hxq/{tid}[-{page}].html; 任一筛选走 search.php?searchtype=5 (带 Cookie 盾, 复用盾破解)
    「按类型」=真实子tid(网站点击即跳 /hxq/{tid}.html), 用 extend.type 替换 tid
  - 数量实时: 优先读网页 library-stat「共有N部影片」实时数字; 兜底 cap+尾页算法, 零写死
  - 播放页 var now=m3u8(可能二级 master) -> 自动跟随子列表返回单层可播地址
  - 搜索 /search.php?searchword= 有 idc_search_browser Cookie 盾 -> 盾感知多级重试攻克
  - 简介添加指定前缀
"""
import re
import sys
import json
import time
import random
import urllib.parse

sys.path.append('..')

try:
    from base.spider import Spider
except ImportError:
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
                print("[hanxiaoquan]", *a)
            except Exception:
                pass

    Spider = _BaseSpider


HOST = "https://www.jennyhow.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
DEFAULT_PIC = HOST + "/mxstatic/picture/logo.png"

INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"

# 分类 (网站导航实测: /hxq/{tid}.html, tid=1~4)
CLASSES = [
    {"type_id": "1", "type_name": "最新韩剧"},
    {"type_id": "2", "type_name": "韩国电影"},
    {"type_id": "3", "type_name": "韩国综艺"},
    {"type_id": "4", "type_name": "韩国动漫"},
]

# 网站分类页筛选面板 (逐字抄 library-box 三行, 四个分类面板选项一致)
# 按类型 -> extend.type (真实子tid, 网站点击跳 /hxq/{tid}.html)
# 按时间 -> extend.year (search.php?searchtype=5&tid=X&year=YYYY, 含 more)
# 时间排序 -> extend.order (search.php?searchtype=5&order=time|hit|commend)
_TYPES = [{"n": c["type_name"], "v": c["type_id"]} for c in CLASSES]
_YEARS = [{"n": "全部", "v": ""}] + \
    [{"n": "%d合辑" % y, "v": str(y)} for y in range(2025, 2013, -1)] + \
    [{"n": "more合辑", "v": "more"}]
_ORDERS = [{"n": "时间排序", "v": "time"},
           {"n": "人气排序", "v": "hit"},
           {"n": "评分排序", "v": "commend"}]
_FILTER_ROWS = [
    {"key": "type", "name": "按类型", "value": _TYPES},
    {"key": "year", "name": "按时间", "value": _YEARS},
    {"key": "order", "name": "时间排序", "value": _ORDERS},
]
FILTERS = {c["type_id"]: _FILTER_ROWS for c in CLASSES}


# ===================== 正则 =====================
# 列表卡片整块: href + title + 图 (module-item 区块, 分类页/搜索页: a 带 class)
_RE_CARD_BLOCK = re.compile(
    r'<div class="module-item">\s*<div class="module-item-cover">\s*'
    r'<a href="(/hanxiaoquan/\d+\.html)"[^>]*title="([^"]*)"[^>]*class="module-item-pic">'
    r'<img[^>]*?(?:data-src|src)="([^"]*)"',
    re.S | re.I)

# 首页卡片: a 无 class (module-item-pic div 内), 含 caption 年份/评分
_RE_HOME_CARD = re.compile(
    r'<div class="module-item(?: ovhidden)?">\s*<div class="module-item-cover">\s*'
    r'<div class="module-item-pic">\s*'
    r'<a href="(/hanxiaoquan/\d+\.html)" title="([^"]*)">[\s\S]{0,200}?'
    r'<img[^>]*?(?:data-src|src)="([^"]*)"[\s\S]{0,400}?'
    r'<div class="module-item-caption">([\s\S]*?)</div>',
    re.S | re.I)
_RE_CAP_SPAN = re.compile(r'<span>([^<]*)</span>')

# 兜底: 散抓
_RE_HREF = re.compile(r'href="(/hanxiaoquan/\d+\.html)"', re.I)
_RE_IMG = re.compile(
    r'<img[^>]*?alt="([^"]*)"[^>]*?(?:data-src|src)="([^"]*)"', re.S | re.I)

# 分页: /hxq/ 分类页 + search.php?searchtype=5 筛选页(相对 ?page=N 链接)
_RE_PAGE_CUR = re.compile(r'page-current[^>]*>\s*(\d+)\s*<', re.I)
_RE_PAGE_TAIL = re.compile(r'<a href="/hxq/(?:\d+)-(\d+)\.html"[^>]*title="尾页"', re.I)
_RE_PAGE_TAIL_SEARCH = re.compile(
    r'<a href="[^"]*?[?&]page=(\d+)[^"]*"[^>]*title="尾页"', re.I)
# 网页实时总数: <h2 class="library-stat">...共有<span class="important">2154</span>部影片</h2>
_RE_STAT = re.compile(r'library-stat[^>]*>([\s\S]*?)</h2>', re.I)

# 详情元信息
_RE_H1 = re.compile(r'<h1[^>]*class="page-title"[^>]*>([\s\S]*?)</h1>', re.I)
_RE_H1_ANY = re.compile(r'<h1[^>]*>([\s\S]*?)</h1>', re.I)
_RE_SUBTITLE = re.compile(r'<h2 class="video-subtitle">([\s\S]*?)</h2>', re.I)
_RE_PIC = re.compile(r'<div class="video-cover">[\s\S]{0,300}?<img[^>]*?(?:data-src|src)="([^"]*)"', re.I)
_RE_META_DESC = re.compile(r'<meta[^>]*name="description"[^>]*content="([^"]*)"', re.I)

# 元信息行: <div class="video-info-items"> <span class="video-info-itemtitle">导演：</span> <div class="video-info-item ...">...</div>
_RE_INFO_ITEMS = re.compile(
    r'<div class="video-info-items">\s*<span class="video-info-itemtitle[^"]*">([^<]{1,8}?)</span>\s*'
    r'<div class="video-info-item[^"]*">([\s\S]*?)</div>\s*</div>', re.S)

# 类型/年份/地区行 (video-info-aux: 类型链接 title + searchtype=5 的 year/area 参数)
_RE_AUX_TYPE = re.compile(r'<a href="/hxq/\d+\.html"[^>]*title="([^"]*)"[^>]*class="tag-link"', re.I)
_RE_AUX_YEAR = re.compile(r'[&?]year=([^"&\']+)', re.I)
_RE_AUX_AREA = re.compile(r'[&?]area=([^"&\']+)', re.I)

# 简介主体
_RE_INTRO = re.compile(
    r'<div class="video-info-content[^"]*"[^>]*>\s*(?:<span>)?([\s\S]*?)(?:</span>)?\s*</div>', re.S)

# 线路 tab: <a href="#playlistN" data-toggle="tab"><i ...></i> 线路名</a> <small>(N)</small>
_RE_LINE_TAB = re.compile(
    r'<a href="#playlist(\d+)"[^>]*>\s*<i[^>]*></i>\s*([^<]+?)</a>\s*<small>\((\d+)\)</small>', re.S | re.I)
_RE_EP_A = re.compile(
    r'<a[^>]*title="([^"]*)"[^>]*href="(/play/\d+-\d+-\d+\.html)"', re.I)

# 播放页
_RE_NOW = re.compile(r'var\s+now\s*=\s*"([^"]+)"', re.I)
_RE_PN = re.compile(r'var\s+pn\s*=\s*"([^"]*)"', re.I)
_RE_MASTER_STREAM = re.compile(r'#EXT-X-STREAM-INF[^\n]*\n+([^\s#][^\n]*)')

# 搜索 Cookie 盾
_RE_SHIELD_TOKEN = re.compile(r'idc_search_browser=([a-f0-9]{32})')


class Spider(Spider):

    def getName(self):
        return "韩小圈"

    def init(self, extend=""):
        try:
            self.extend = json.loads(extend) if extend else {}
        except Exception:
            self.extend = {}

        self.site_url = (self.extend.get("site") or HOST).rstrip("/")
        self.headers = {
            "User-Agent": UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            "Referer": self.site_url + "/",
            "Upgrade-Insecure-Requests": "1",
        }
        self.default_pic = DEFAULT_PIC
        self._play_cache = {}
        self.log("init: site=%s" % self.site_url)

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
        s = re.sub(r"<[^>]+>", "", s)
        s = (s.replace("&nbsp;", " ").replace("\xa0", " ")
              .replace("&amp;", "&").replace("&quot;", '"')
              .replace("&#39;", "'").replace("&lt;", "<").replace("&gt;", ">"))
        s = re.sub(r"[ \t\r\f\v]+", " ", s)
        s = re.sub(r"\n{2,}", "\n", s)
        return s.strip()

    def _fetch(self, url, timeout=20, headers=None):
        try:
            h = dict(self.headers)
            if headers:
                h.update(headers)
            rsp = self.fetch(url, headers=h, timeout=timeout)
            if hasattr(rsp, "text"):
                text = rsp.text or ""
            elif hasattr(rsp, "content"):
                text = rsp.content.decode("utf-8", "ignore")
            else:
                text = str(rsp)
            return text
        except Exception as e:
            self.log("fetch FAIL %s -> %s" % (url, e))
            return ""

    # -------- 搜索 Cookie 盾: 显式 Cookie 头 + base36 _idc_pass 重放 (jspottery 同族盾) --------
    def _b36(self, n):
        chars = "0123456789abcdefghijklmnopqrstuvwxyz"
        s = ""
        while n:
            s = chars[n % 36] + s
            n //= 36
        return s or "0"

    def _fetch_search(self, url, max_retry=6):
        h = dict(self.headers)
        host = self.site_url.split("//")[-1]
        cookie_val = ""
        backoff = [0.4, 0.6, 0.8, 1.0, 1.2, 1.5]
        for i in range(max_retry):
            try:
                hh = dict(h)
                if cookie_val:
                    hh["Cookie"] = "idc_search_browser=" + cookie_val
                rsp = self.fetch(url, headers=hh, timeout=20)
                text = rsp.text if hasattr(rsp, "text") else str(rsp)
            except Exception as e:
                self.log("search fetch FAIL #%d: %s" % (i, e))
                text = ""
            # 盾页: 取 token, 拼显式 Cookie + base36 _idc_pass 重放
            if ("请稍候" in text[:300]) or ("idc_search_browser=" in text[:2000]):
                m = _RE_SHIELD_TOKEN.search(text)
                if m:
                    cookie_val = m.group(1)
                    p = self._b36(int(time.time() * 1000)) + \
                        "".join(random.choice(
                            "0123456789abcdefghijklmnopqrstuvwxyz")
                            for _ in range(6))
                    sep = "&" if "?" in url else "?"
                    retry_url = url + sep + "_idc_pass=" + p
                    try:
                        hh = dict(h)
                        hh["Cookie"] = "idc_search_browser=" + cookie_val
                        rsp2 = self.fetch(retry_url, headers=hh, timeout=20)
                        text2 = rsp2.text if hasattr(rsp2, "text") else ""
                        if text2 and "请稍候" not in text2[:300] \
                                and not ("503" in text2[:120] and "nginx" in text2):
                            self.log("search 盾破解成功 #%d" % i)
                            return text2
                    except Exception as e:
                        self.log("search pass replay FAIL: %s" % e)
                self.log("search 盾页 #%d, 重试" % i)
                if i < len(backoff):
                    time.sleep(backoff[i])
                continue
            # 503 / 空: 重试
            if ("503" in text[:120] and "nginx" in text) or len(text) < 500:
                self.log("search 503/空 #%d, 退避重试" % i)
                if i < len(backoff):
                    time.sleep(backoff[i])
                continue
            return text
        return ""

    # -------- 列表卡片 --------
    def _extract_videos(self, html):
        videos = []
        seen = set()
        if not html:
            return videos
        # 分类页/搜索页卡片 (a 带 class, remarks 由调用方补日期)
        for m in _RE_CARD_BLOCK.finditer(html):
            href = m.group(1).replace("&amp;", "&")
            if href in seen:
                continue
            seen.add(href)
            videos.append({
                "vod_id": href,
                "vod_name": self._clean(m.group(2))[:100],
                "vod_pic": self._fix_url(m.group(3)) or self.default_pic,
                "vod_remarks": "",
            })
        if videos:
            return videos
        # 首页卡片 (a 无 class, caption 年份/评分 -> remarks)
        for m in _RE_HOME_CARD.finditer(html):
            href = m.group(1).replace("&amp;", "&")
            if href in seen:
                continue
            seen.add(href)
            caps = [self._clean(x) for x in _RE_CAP_SPAN.findall(m.group(4))]
            remark = ""
            for x in caps:
                if x and ("分" in x or re.match(r"^20\d\d$", x)):
                    remark = x
                    break
            videos.append({
                "vod_id": href,
                "vod_name": self._clean(m.group(2))[:100],
                "vod_pic": self._fix_url(m.group(3)) or self.default_pic,
                "vod_remarks": remark,
            })
        if videos:
            return videos
        hrefs = _RE_HREF.findall(html)
        imgs = _RE_IMG.findall(html)
        for i, href in enumerate(hrefs):
            if href in seen:
                continue
            seen.add(href)
            alt, pic = ("", "")
            if i < len(imgs):
                alt, pic = imgs[i]
            videos.append({
                "vod_id": href,
                "vod_name": self._clean(alt)[:100] or href,
                "vod_pic": self._fix_url(pic) or self.default_pic,
                "vod_remarks": "",
            })
        return videos

    # -------- 数量实时: 尾页锚点 + 卡片数现抓, 零写死 --------
    def _page_info(self, html, expect_tid):
        """返回 (pagecount, 每页容量=首页实抓卡片数)"""
        pages = set()
        tail = 1
        for pat in (_RE_PAGE_TAIL, _RE_PAGE_TAIL_SEARCH):
            for m in pat.finditer(html):
                tail = max(tail, int(m.group(1)))
        cur = 1
        m = _RE_PAGE_CUR.search(html)
        if m:
            cur = int(m.group(1))
        # 尾页锚点缺失时用所有页码链接兜底 (排除"下一页"隐藏链接不可靠, 尾页锚点为准)
        return max(tail, cur), cur

    def _read_stat_total(self, html):
        """网页 library-stat「共有N部影片」实时数字 (网站每页都渲染, 零写死)"""
        m = _RE_STAT.search(html or "")
        if m:
            txt = self._clean(m.group(1))
            mm = re.search(r"共有\s*(\d[\d,]*)\s*部", txt)
            if mm:
                return int(mm.group(1).replace(",", ""))
        return None

    def _build_url(self, tid, page, ext):
        """无筛选走 /hxq/{tid}[-{page}].html; 有 year/order 走带盾的 search.php?searchtype=5.
        返回 (url, need_shield)"""
        year = ext.get("year", "")
        order = ext.get("order", "")
        if not year and not order:
            if page <= 1:
                return "%s/hxq/%s.html" % (self.site_url, tid), False
            return "%s/hxq/%s-%d.html" % (self.site_url, tid, page), False
        params = [("page", str(page)), ("searchtype", "5")]
        if order:
            params.append(("order", order))
        params.append(("tid", str(tid)))
        if year:
            params.append(("year", year))
        return "%s/search.php?%s" % (self.site_url, urllib.parse.urlencode(params)), True

    def _total_of(self, tid, first_html, first_videos, ext=None, need_shield=False):
        """数量实时: 优先读网页实时统计行; 兜底 (尾页-1)*cap+尾页实抓零头.
        尾页页码只认 title="尾页" 锚点 (隐藏"下一页"是尾页+1, 网站对超界页钳制返回第1页, 绝不可信)"""
        pagecount, _ = self._page_info(first_html, tid)
        cap = len(first_videos)
        stat = self._read_stat_total(first_html)
        if stat is not None:
            return stat, pagecount, cap
        if pagecount <= 1:
            return len(first_videos), pagecount, cap
        ext = ext or {}
        tail_url, tail_shield = self._build_url(tid, pagecount, ext)
        tail_html = self._fetch_search(tail_url) if tail_shield else self._fetch(tail_url)
        tail_videos = self._extract_videos(tail_html)
        n_tail = len(tail_videos) if tail_videos else cap
        if n_tail > cap:
            n_tail = cap
        total = (pagecount - 1) * cap + n_tail
        return total, pagecount, cap

    # ================= TVBox 接口 =================
    def homeContent(self, filter=False):
        return {"class": CLASSES, "filters": FILTERS}

    def homeVideoContent(self):
        html = self._fetch(self.site_url + "/")
        videos = self._extract_videos(html)
        return {"list": videos}

    def categoryContent(self, tid, pg, filter, extend):
        page = int(pg) if pg else 1
        if page < 1:
            page = 1
        if isinstance(extend, str):
            try:
                extend = json.loads(extend)
            except Exception:
                extend = {}
        extend = extend or {}
        ext = {k: v for k, v in extend.items()
               if v not in ("", None, "全部")}
        # 「按类型」=真实子tid(网站点击即跳 /hxq/{tid}.html), 用它替换 URL 里的 tid
        real_tid = tid
        if ext.get("type"):
            cand = str(ext["type"])
            if cand.isdigit():
                real_tid = cand
        url, need_shield = self._build_url(real_tid, page, ext)
        self.log("category: tid=%s -> %s" % (real_tid, url))
        html = self._fetch_search(url) if need_shield else self._fetch(url)
        videos = self._extract_videos(html)
        # 列表卡片副标题 = 网站卡片日期行 module-item-text (与网站一致)
        remarks = {}
        for m in re.finditer(
                r'<a href="(/hanxiaoquan/\d+\.html)"[^>]*class="module-item-title"[^>]*>[^<]*</a>\s*'
                r'</div>\s*<div class="module-item-text">([^<]*)</div>', html, re.S):
            remarks[m.group(1)] = self._clean(m.group(2))
        for v in videos:
            v["vod_remarks"] = remarks.get(v["vod_id"], "")

        cache_key = (str(real_tid), str(ext.get("year", "")), str(ext.get("order", "")))
        cached = getattr(self, "_cat_cache", None)
        if cached and cached[0] == cache_key:
            _, pc_cached, cap_cached = cached
        else:
            pc_cached, cap_cached = 1, 0
        pagecount, _ = self._page_info(html, real_tid)
        if pagecount < page:
            pagecount = page
        cap = len(videos) if page == 1 and videos else (cap_cached or len(videos) or 36)
        if page == 1:
            self._cat_cache = (cache_key, pagecount, cap)

        stat = self._read_stat_total(html)
        if stat is not None:
            total = stat
        elif page == 1:
            total, pagecount, cap = self._total_of(real_tid, html, videos, ext, need_shield)
        else:
            total = pagecount * cap
        self.log("category tid=%s pg=%d: %d 条, pagecount=%d, total=%d, 筛选=%s"
                 % (real_tid, page, len(videos), pagecount, total, ext))
        return {
            "list": videos, "page": page, "pagecount": pagecount,
            "limit": cap, "total": total,
        }

    def searchContent(self, key, quick, pg="1"):
        page = int(pg) if pg else 1
        if page < 1:
            page = 1
        keyword = urllib.parse.quote(key)
        url = "%s/search.php?searchword=%s" % (self.site_url, keyword)
        self.log("search: %s" % url)
        html = self._fetch_search(url)
        videos = self._extract_videos(html)
        remarks = {}
        for m in re.finditer(
                r'<a href="(/hanxiaoquan/\d+\.html)"[^>]*class="module-item-title"[^>]*>[^<]*</a>\s*'
                r'</div>\s*<div class="module-item-text">([^<]*)</div>', html, re.S):
            remarks[m.group(1)] = self._clean(m.group(2))
        for v in videos:
            v["vod_remarks"] = remarks.get(v["vod_id"], "")
        self.log("search '%s': %d 条" % (key, len(videos)))
        return {
            "list": videos, "page": page,
            "pagecount": 1 if videos else 0,
            "limit": 36, "total": len(videos),
        }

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
        html_nc = re.sub(r"<!--[\s\S]*?-->", "", html)

        # 标题
        name = ""
        m = _RE_H1.search(html_nc) or _RE_H1_ANY.search(html_nc)
        if m:
            name = self._clean(m.group(1))
        if not name:
            m = re.search(r"<title>(.*?)</title>", html_nc, re.S)
            if m:
                name = self._clean(m.group(1).split("_")[0].split("-")[0])
        name = re.sub(r"[《》]", "", name).strip() or vod_id

        # 封面
        pic = self.default_pic
        m = _RE_PIC.search(html_nc)
        if m:
            pic = self._fix_url(m.group(1))

        # 副标题 (网站 h2.video-subtitle 原文, 与网站一致)
        sub = ""
        m = _RE_SUBTITLE.search(html_nc)
        if m:
            sub = self._clean(m.group(1))

        # 简介: video-info-content 优先, meta description 兜底
        content = ""
        m = _RE_INTRO.search(html_nc)
        if m:
            content = self._clean(m.group(1))
        if not content:
            m = _RE_META_DESC.search(html_nc)
            if m:
                content = self._clean(m.group(1))
                content = re.sub(r"^.*?(剧情介绍：|讲述的是)", "", content)
        if content:
            content = INTRO_PREFIX + "\n" + content
        else:
            content = INTRO_PREFIX

        # 元信息 (导演/主演/上映/更新/专辑)
        director = actor = year = update = album = ""
        for m in _RE_INFO_ITEMS.finditer(html_nc):
            label = self._clean(m.group(1))
            val = self._clean(m.group(2))
            if not val or val == "/":
                continue
            if label.startswith("导演"):
                director = re.sub(r"\s*/\s*$", "", val)
            elif label.startswith("主演"):
                actor = re.sub(r"\s*/\s*$", "", val)
            elif label.startswith("上映"):
                year = val
            elif label.startswith("更新"):
                update = val
            elif label.startswith("专辑"):
                album = val

        # 类型/年份/地区 (video-info-aux: 类型a title + searchtype=5 链接的 year/area 参数)
        vod_type = area = ""
        m = _RE_AUX_TYPE.search(html_nc)
        if m:
            vod_type = self._clean(m.group(1))
        m = _RE_AUX_YEAR.search(html_nc)
        if m:
            year = year or self._clean(m.group(1))
        m = _RE_AUX_AREA.search(html_nc)
        if m:
            area = self._clean(m.group(1))

        # ===== 线路与剧集 (tab href="#playlistN" 与 div#playlistN 对应, DOM 顺序) =====
        tabs = []  # (tabN, 线路名, 集数)
        for m in _RE_LINE_TAB.finditer(html_nc):
            tabs.append((m.group(1), self._clean(m.group(2)), m.group(3)))
        blocks = {}  # tabN -> [(ep, href)]
        for m in re.finditer(r'<div id="playlist(\d+)"[^>]*>([\s\S]*?)(?=<div id="playlist|\Z)', html_nc):
            eps = []
            for em in _RE_EP_A.finditer(m.group(2)):
                eps.append((self._clean(em.group(1)), em.group(2).replace("&amp;", "&")))
            blocks[m.group(1)] = eps

        play_from = []
        play_url = []
        for tab_n, line_name, cnt in tabs:
            eps = blocks.get(tab_n, [])
            if not eps:
                continue
            play_from.append(line_name)
            play_url.append("#".join("%s$%s" % (n, h) for n, h in eps))

        if not play_from:
            self.log("detail 无线路: %s" % url)
            return {"list": []}

        remarks = ""
        if len(play_from) > 1:
            remarks = "%d条线路" % len(play_from)
        elif play_url and "#" in play_url[0]:
            remarks = play_url[0].split("#")[-1].split("$")[0]

        return {"list": [{
            "vod_id": vod_id,
            "vod_name": name,
            "vod_pic": pic,
            "vod_sub": sub,
            "vod_remarks": remarks,
            "vod_year": year,
            "vod_area": area,
            "vod_type": vod_type,
            "vod_director": director,
            "vod_actor": actor,
            "vod_class": vod_type,
            "vod_content": content,
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url),
        }]}

    # -------- 播放: var now 直链, 二级 master 自动跟随 --------
    def playerContent(self, flag, id, vipFlags):
        play_page = id if id.startswith("http") else self._fix_url(id)
        self.log("player: %s" % play_page)

        now = int(time.time())
        if play_page in self._play_cache:
            ts, res = self._play_cache[play_page]
            if now - ts < 600:
                return res

        html = self._fetch(play_page)
        m = _RE_NOW.search(html or "")
        url = m.group(1).replace("\\/", "/") if m else ""

        if url and ".m3u8" in url.lower():
            real = self._resolve_master(url)
            res = {"parse": 0, "playUrl": "", "url": real,
                   "header": {"User-Agent": UA}}
            self._play_cache[play_page] = (now, res)
            self.log("  => 直链 m3u8: %s" % real[:150])
            return res

        # 兜底: 交壳子嗅探
        res = {"parse": 1, "playUrl": "", "url": play_page,
               "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}
        self._play_cache[play_page] = (now, res)
        return res

    def _resolve_master(self, url):
        """m3u8 若含 #EXT-X-STREAM-INF (二级 master), urljoin 跟到单层子列表"""
        try:
            headers = {"User-Agent": UA, "Referer": url.rsplit("/", 1)[0] + "/"}
            rsp = self.fetch(url, headers=headers, timeout=15)
            text = rsp.text if hasattr(rsp, "text") else ""
        except Exception as e:
            self.log("resolve fetch fail: %s" % e)
            return url
        if ("#EXTM3U" not in text) or ("#EXT-X-STREAM-INF" not in text):
            return url
        m = _RE_MASTER_STREAM.search(text)
        if not m:
            return url
        sub = m.group(1).strip()
        full = urllib.parse.urljoin(url, sub)
        self.log("  master -> 子列表: %s" % full[:150])
        # 递归跟随 (最多3层)
        depth = 1
        while depth < 3:
            try:
                rsp2 = self.fetch(full, headers=headers, timeout=15)
                t2 = rsp2.text if hasattr(rsp2, "text") else ""
            except Exception:
                return full
            if ("#EXTM3U" in t2) and ("#EXT-X-STREAM-INF" in t2):
                m2 = _RE_MASTER_STREAM.search(t2)
                if not m2:
                    return full
                full = urllib.parse.urljoin(full, m2.group(1).strip())
                self.log("  二级子列表: %s" % full[:150])
                depth += 1
            else:
                break
        return full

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
            rsp = self.fetch(url, headers={
                "User-Agent": UA, "Referer": self.site_url + "/"}, timeout=15)
            content = rsp.content
            ctype = rsp.headers.get("Content-Type", "image/jpeg")
            if not ctype.startswith("image/"):
                ctype = "image/jpeg"
            return [200, ctype, content, ""]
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
