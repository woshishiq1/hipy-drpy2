# coding=utf-8
"""
电影侠 dyx00.com | TVBox Python 爬虫 
关键:
  - 全站浏览器 UA 防盗链 (无 UA 返回 403)
  - 5 个一级分类 / 多维筛选栏均现抓网站页面解析, 零写死
  - 网站分页仅有「下一页」, 用实时并发指数定位+区间整段并发扫描探测尾页(当前页与探测并行), 总数 = (尾页-1)*每页真实条数 + 尾页真实条数
  - 搜索 token (t) 现抓首页隐藏域实时获取
  - 详情页线路 source-item-label 与 episode-list 按 DOM 原序逐块配对
  - 播放页 playSource.src 现抓直出 m3u8 直链, parse:0, 不缓存, 不换线路/不改顺序
  - 致命陷阱1: <script> 内 JS 字符串禁止 html.unescape, 否则 &timestamp= -> ×tamp= 签名 403
  - 致命陷阱2: 秒播 2130x 入口 302 -> 1130x 真流; 2130x 缓存 m3u8 的 ts 是 OK 占位导致卡顿
  - 播放器头严格对齐网站 xgplayer fetchOptions(referrer:no-referrer, Origin:''), 不带 Referer
  - 成人/伦理精准过滤: 仅按片名词表剔除, 不误杀正常影片, 不影响其余影片数量实时同步
  - 简介添加指定前缀
"""
import re
import sys
import json
import time
import html as _html
import hashlib
import urllib.parse
import concurrent.futures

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
                    pool_connections=16, pool_maxsize=16, max_retries=0)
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
                print('[dyx00]', *a)
            except Exception:
                pass

    Spider = _BaseSpider


HOST = "https://www.dyx00.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
DEFAULT_PIC = "https://vf.jzxjlj.com/vod_pc_static_dyxia/images/p/logo_placeholder_vertical.png?ver=2342423"
# 网站 LazyImageLoader 通过 resourceDomainChecker 把 /vod1/... 解析到资源 CDN
RES_HOSTS = ["https://vres.jzxjlj.com", "https://103.39.111.180:51050"]

INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"

# 一级分类: 与网站导航 /channel/{id}.html 逐项对应 (现抓校验)
CLASSES = [
    {"type_id": "1", "type_name": "电影"},
    {"type_id": "2", "type_name": "连续剧"},
    {"type_id": "3", "type_name": "动漫"},
    {"type_id": "4", "type_name": "综艺纪录"},
    {"type_id": "6", "type_name": "短剧"},
]

# 筛选行 key 与 /show/ 路由段位置:
#   /show/{tid}/{class}/{area}/{lang}/{year}/{sort}-{pg}.html
_FILTER_KEYS = [
    ("class", "类型", 1),
    ("area",  "地区", 2),
    ("lang",  "语言", 3),
    ("year",  "年份", 4),
    ("sort",  "排序", 5),
]

# ===================== 正则 =====================
_RE_NAV = re.compile(
    r'<li class="menu-item[^"]*">\s*<a href="/channel/(\d+)\.html">'
    r'[\s\S]{0,300}?<div class="menu-item-label">([^<]+)</div>', re.I)

_RE_FILTER_BOX = re.compile(r'<div class="filter-box[^"]*">([\s\S]*?)(?=<div id="units_top"|<div class="section-box")', re.I)
_RE_FILTER_ROW_SPLIT = re.compile(r'(?=<div class="filter-row">)', re.I)
_RE_FILTER_LABEL = re.compile(r'<strong>([^<]*?)\s*[:：]\s*</strong>', re.I)
_RE_FILTER_ITEM = re.compile(
    r'<a href="(/show/[^"]+)"[^>]*>\s*([^<]+?)\s*</a>', re.I)

_RE_MODULE_ITEM = re.compile(r'<div class="module-item">', re.I)
_RE_CARD = re.compile(
    r'<div class="module-item">\s*'
    r'<a href="(/detail/\d+\.html)"[^>]*>'
    r'([\s\S]*?)(?=<div class="module-item">|<div class="pagenation-box"|</body>)',
    re.I)
_RE_CARD_REMARK = re.compile(
    r'<div class="v-item-bottom">\s*<span>([\s\S]*?)</span>', re.I)
_RE_CARD_TITLE = re.compile(
    r'<div class="v-item-title">([\s\S]*?)</div>', re.I)
_RE_CARD_PIC = re.compile(
    r'data-original="([^"]+)"[^>]*>', re.I)

_RE_NEXT = re.compile(r'href="([^"]+)"\s*class="page-item-next"', re.I)

# 成人/伦理精准过滤词表(仅作用于片名, 不误杀正常影片, 与前44座同一口径)
_ADULT_WORDS = (
    "成人", "伦理片", "伦理电影", "伦理剧", "情色", "色情", "三级片", "艳情", "情欲",
    "性爱", "性欲", "裸体", "全裸", "乱伦", "人妻", "巨乳", "艳照",
    "裸聊", "限制级", "18禁", "十八禁", "成人向", "未删减", "淫", "奸", "嫖", "猥",
)

# 详情
_RE_DETAIL_TITLE = re.compile(
    r'<div class="detail-title">([\s\S]*?)</div>', re.I)
_RE_STRONG = re.compile(r'<strong>([\s\S]*?)</strong>', re.I)
_RE_DETAIL_PIC = re.compile(
    r'<div class="detail-pic">\s*<img[^>]*data-original="([^"]+)"', re.I)
_RE_DETAIL_DESC = re.compile(
    r'<div class="detail-desc">([\s\S]*?)</div>', re.I)
_RE_DETAIL_TAGS = re.compile(
    r'<div class="detail-tags[^"]*">([\s\S]*?)</div>', re.I)
_RE_TAG_ITEM = re.compile(
    r'<a href="[^"]*"[^>]*class="detail-tags-item">([\s\S]*?)</a>', re.I)
_RE_INFO_ROW = re.compile(
    r'<div class="detail-info-row">\s*'
    r'<div class="detail-info-row-side">([\s\S]*?)</div>\s*'
    r'<div class="detail-info-row-main">([\s\S]*?)</div>\s*</div>', re.I)
_RE_SOURCE_ITEM = re.compile(
    r'<a href="#" class="source-item[^"]*">\s*'
    r'<span class="source-item-label">([\s\S]*?)</span>', re.I)
_RE_EPISODE_LIST = re.compile(
    r'<div class="episode-list"[^>]*>([\s\S]*?)</div>', re.I)
_RE_EPISODE_ITEM = re.compile(
    r'<a href="(/play/[^"]+)"[^>]*class="episode-item"[^>]*>([\s\S]*?)</a>', re.I)

# 播放: 兼容 const/let/var + 单/双引号, 以及 playSource 内换行/空格
_RE_PLAY_SOURCE = re.compile(
    r'(?:const|let|var)\s+playSource\s*=\s*\{[\s\S]{0,200}?src\s*:\s*'
    r'(["\'])(https?:[^"\']+)\1', re.I)
_RE_ANY_VIDEO_SRC = re.compile(
    r'["\'](https?:[^"\']+\.(?:m3u8|mp4)(?:\?[^"\']*)?)["\']', re.I)

# 搜索
_RE_SEARCH_TOKEN = re.compile(r'name="t"\s+value="([^"]+)"', re.I)
_RE_SEARCH_COUNT = re.compile(
    r'找到<span class="highlight-text">\s*(\d+)\s*</span>部影片', re.I)
_RE_SEARCH_ITEM = re.compile(
    r'<a href="(/detail/\d+\.html)"\s+class="search-result-item">'
    r'([\s\S]*?)(?=<a href="/detail/\d+\.html"\s+class="search-result-item">|'
    r'<div class="pagenation-box"|</body>)', re.I)
_RE_SEARCH_TITLE = re.compile(r'<div class="title">([\s\S]*?)</div>', re.I)
_RE_SEARCH_PIC = re.compile(
    r'data-original="([^"]+)"[^>]*alt="[^"]*"[^>]*title="[^"]*"', re.I)


class Spider(Spider):

    def getName(self):
        return "电影侠"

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
            "Cache-Control": "no-cache",
            "Pragma": "no-cache",
            "Referer": self.site_url + "/",
            "Upgrade-Insecure-Requests": "1",
        }
        self.default_pic = DEFAULT_PIC
        self.log("init: site=%s" % self.site_url)

    # ---------- 网络层: 零缓存 + 三层防御 + 完整HTML校验 ----------
    def _single(self, url, timeout=18, headers=None):
        try:
            h = dict(self.headers)
            if headers:
                h.update(headers)
            rsp = self.fetch(url, headers=h, timeout=timeout)
            text = ""
            if hasattr(rsp, "text"):
                text = rsp.text or ""
            elif hasattr(rsp, "content"):
                text = rsp.content.decode("utf-8", "ignore")
            else:
                text = str(rsp)
            if "</html>" not in text.lower() or len(text) < 20000:
                return ""
            return text
        except Exception as e:
            self.log("single fail %s -> %s" % (url, e))
            return ""

    def _urllib_get(self, url, timeout=18):
        try:
            import urllib.request
            req = urllib.request.Request(url, headers=self.headers)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = r.read().decode("utf-8", "ignore")
            return data if ("</html>" in data.lower() and len(data) >= 20000) else ""
        except Exception:
            return ""

    def _fetch(self, url, timeout=18, headers=None):
        # 第一层: 单发直连
        text = self._single(url, timeout, headers)
        if text:
            return text
        # 第二层: 8发并发抢答 + 众数校验 (防偶发 403/截断/脏缓存/抖动)
        try:
            with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
                good = [t for t in ex.map(
                    lambda _: self._single(url, timeout, headers), range(8)) if t]
            if good:
                try:
                    from collections import Counter
                    return Counter(good).most_common(1)[0][0]
                except Exception:
                    return good[0]
        except Exception:
            pass
        # 第三层: 梯度退避 + urllib 换通道
        for delay in (0.3, 0.8, 1.5, 2.5):
            time.sleep(delay)
            t = self._urllib_get(url, timeout)
            if t:
                return t
        self.log("fetch FAIL %s" % url)
        return ""

    def _clean(self, s):
        if not s:
            return ""
        s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
        s = re.sub(r"<[^>]+>", "", s)
        s = (_html.unescape(s).replace("\xa0", " ")
             .replace("&nbsp;", " "))
        s = re.sub(r"[ \t\r\f\v]+", " ", s)
        s = re.sub(r"\n{2,}", "\n", s)
        return s.strip()

    def _clean_desc(self, s):
        """简介: 网站正文里 &lt;br&gt; 是字面文本, 需保留与网页可见文本一致"""
        if not s:
            return ""
        s = re.sub(r"^\s*<p[^>]*>|</p>\s*$", "", s.strip(), flags=re.I)
        return _html.unescape(s).replace("\xa0", " ").strip()

    def _fix_url(self, url):
        if not url:
            return ""
        url = url.strip()
        if url.startswith("//"):
            return "https:" + url
        if url.startswith("http"):
            return url
        if url.startswith("/"):
            if url.startswith("/vod1/"):
                return RES_HOSTS[0] + url
            return self.site_url + url
        return urllib.parse.urljoin(self.site_url + "/", url)

    def _seg_val(self, url, idx):
        """取 /show/{tid}-{class}-{area}-{lang}-{year}-{sort}-{pg}.html 第 idx 段"""
        m = re.search(r"/show/([^.?#]*)", url)
        if not m:
            return ""
        parts = m.group(1).split("-")
        if idx >= len(parts):
            return ""
        v = parts[idx]
        if idx == 5:
            v = v.rsplit("-", 1)[0]
        return urllib.parse.unquote(v)

    # ---------- 现抓实时分类/筛选 ----------
    def _live_catalog(self):
        urls = [self.site_url + "/show/%s------.html" % c["type_id"] for c in CLASSES]
        pages = []
        try:
            with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
                pages = list(ex.map(self._fetch, urls))
        except Exception:
            pages = [self._fetch(u) for u in urls]

        # 实时一级分类: 以导航为准, 抓不到时用 CLASSES 骨架
        home = self._fetch(self.site_url + "/")
        nav = []
        for cid, name in _RE_NAV.findall(home):
            nav.append({"type_id": cid, "type_name": self._clean(name)})
        classes = nav or CLASSES

        filters = {}
        for cls, h in zip(CLASSES, pages):
            tid = cls["type_id"]
            bm = _RE_FILTER_BOX.search(h)
            chunks = _RE_FILTER_ROW_SPLIT.split(bm.group(1)) if bm else []
            fl = []
            for block in chunks:
                lab = _RE_FILTER_LABEL.search(block)
                label = self._clean(lab.group(1)) if lab else ""
                links = _RE_FILTER_ITEM.findall(block)
                if not label or not links:
                    continue
                # 找出此行链接之间唯一发生变化的 URL 段 -> 识别真实维度 key
                dim_key, dim_vals = None, None
                for key, _, idx in _FILTER_KEYS:
                    vals = set(self._seg_val(href, idx) for href, _ in links)
                    if len(vals) > 1:
                        dim_key, dim_vals = key, idx
                        break
                if dim_key is None:
                    continue
                items = []
                seen = set()
                for href, name in links:
                    val = self._seg_val(href, dim_vals)
                    if val in seen:
                        continue
                    seen.add(val)
                    items.append({"n": self._clean(name), "v": val})
                fl.append({"key": dim_key, "name": label, "value": items})
            filters[tid] = fl
        return classes, filters

    def homeContent(self, filter=False):
        classes, filters = self._live_catalog()
        return {"class": classes, "filters": filters}

    def homeVideoContent(self):
        h = self._fetch(self.site_url + "/")
        return {"list": self._parse_cards(h)}

    def _is_adult(self, name):
        """成人/伦理精准过滤: 命中词表即剔除, 短词 AV 仅作独立词判定防误杀"""
        if not name:
            return False
        low = name.lower()
        for w in _ADULT_WORDS:
            if w.lower() in low:
                return True
        # "AV" 仅作非字母邻接判定, 避免误杀 ARGONAVIS/AVR.io 等正常英文片名
        if re.search(r"(?<![a-z0-9])av(?![a-z])", low):
            return True
        return False

    def _parse_cards(self, h):
        videos = []
        seen = set()
        for href, block in _RE_CARD.findall(h):
            if href in seen:
                continue
            seen.add(href)
            titles = [self._clean(x) for x in _RE_CARD_TITLE.findall(block)]
            # 网站有隐藏广告标题 style="display: none", 取可见标题
            name = titles[-1] if titles else ""
            for t in titles:
                if t and ("kekys" not in t.lower()) and ("可可影视" not in t):
                    name = t
                    break
            # 成人/伦理精准过滤(实时: 网站上成人片即剔除, 正常影片数量不受影响)
            if self._is_adult(name):
                self.log("  过滤成人/伦理: %s" % name)
                continue
            rm = _RE_CARD_REMARK.search(block)
            pic = ""
            for p in _RE_CARD_PIC.findall(block):
                if "placeholder" not in p and p.strip():
                    pic = p.strip()
                    break
            videos.append({
                "vod_id": href,
                "vod_name": name or href,
                "vod_pic": self._fix_url(pic) or self.default_pic,
                "vod_remarks": self._clean(rm.group(1)) if rm else "",
            })
        return videos

    # ---------- 实时总数: 现抓尾页, 零缓存 ----------
    def _cat_url(self, tid, class_v="", area_v="", lang_v="", year_v="", sort_v="3", pg=1):
        parts = [
            str(tid),
            urllib.parse.quote(class_v or "", safe=""),
            urllib.parse.quote(area_v or "", safe=""),
            urllib.parse.quote(lang_v or "", safe=""),
            urllib.parse.quote(year_v or "", safe=""),
            "%s-%d" % (sort_v or "3", int(pg)),
        ]
        return "%s/show/%s.html" % (self.site_url, "-".join(parts))

    def _page_items(self, builder, pg):
        h = self._fetch(builder(pg))
        return h, len(_RE_MODULE_ITEM.findall(h)), h

    def _find_last_page(self, builder):
        """并发指数定位区间 + 区间整段并发扫描, 返回 (最后页码, 各页HTML), 完全实时零缓存.
        旧版逐个二分需 5+ 个串行来回(真机翻页卡顿主因), 现压成 2 波并发抢答"""
        def grab(pg):
            return pg, self._fetch(builder(pg))

        pages = {}

        def run(batch):
            with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
                for pg, h in ex.map(grab, batch):
                    pages[pg] = h

        def has(pg):
            return bool(_RE_MODULE_ITEM.search(pages.get(pg, "")))

        run([2, 4, 8, 16, 32, 64])
        if all(has(p) for p in (2, 4, 8, 16, 32, 64)):
            more = [128, 256, 512, 1024, 2048, 4096]
            run(more)
            if all(has(p) for p in more):
                return 4096, pages
        trues = [p for p in sorted(pages) if has(p)]
        lo = max(trues) if trues else 1
        hi = min([p for p in sorted(pages) if not has(p)] or [lo + 1])
        interior = list(range(lo + 1, hi))
        if interior:
            if len(interior) <= 16:
                # 区间整段并发扫一遍, 代替逐个串行二分
                run(interior)
                found = [p for p in interior if has(p)]
                if found:
                    lo = max(found)
            else:
                while lo + 1 < hi:
                    mid = (lo + hi) // 2
                    h = self._fetch(builder(mid))
                    pages[mid] = h
                    if _RE_MODULE_ITEM.search(h):
                        lo = mid
                    else:
                        hi = mid
        return lo, pages

    def categoryContent(self, tid, pg, filter, extend):
        page = int(pg) if pg else 1
        if isinstance(extend, str):
            try:
                extend = json.loads(extend)
            except Exception:
                extend = {}
        extend = extend or {}
        for k in list(extend.keys()):
            if extend[k] in ("", None, "全部"):
                del extend[k]

        class_v = extend.get("class", "")
        area_v = extend.get("area", "")
        lang_v = extend.get("lang", "")
        year_v = extend.get("year", "")
        sort_v = extend.get("sort", "3")

        builder = lambda p: self._cat_url(tid, class_v, area_v, lang_v, year_v, sort_v, p)
        # 当前页抓取与尾页探测并行, 省一个串行来回
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
            f_page = ex.submit(self._page_items, builder, page)
            f_last = ex.submit(self._find_last_page, builder)
            h, n, _ = f_page.result()
            last, pages = f_last.result()
        videos = self._parse_cards(h)

        if page == last:
            tail_n = n if n else (len(_RE_MODULE_ITEM.findall(pages.get(last, ""))) or 18)
        else:
            # 尾页 HTML 复用探测时已抓内容, 不再额外发枪
            tail_h = pages.get(last, "") or self._fetch(builder(last))
            tail_n = len(_RE_MODULE_ITEM.findall(tail_h)) or len(self._parse_cards(tail_h)) or 18
        if page > last:
            videos = []
        page_size = n if n else (tail_n or 18)
        total = (last - 1) * page_size + tail_n
        return {
            "list": videos, "page": page, "pagecount": last,
            "limit": page_size, "total": total,
        }

    # ---------- 搜索 ----------
    def _search_token(self):
        h = self._fetch(self.site_url + "/")
        m = _RE_SEARCH_TOKEN.search(h)
        return m.group(1) if m else ""

    def searchContent(self, key, quick, pg="1"):
        page = int(pg) if pg else 1
        tk = self._search_token()
        url = "%s/search?k=%s&page=%d&t=%s" % (
            self.site_url, urllib.parse.quote(key), page, urllib.parse.quote(tk))
        self.log("search: %s" % url)
        h = self._fetch(url)
        m = _RE_SEARCH_COUNT.search(h)
        total = int(m.group(1)) if m else 0
        videos = []
        seen = set()
        for href, block in _RE_SEARCH_ITEM.findall(h):
            if href in seen:
                continue
            seen.add(href)
            tm = _RE_SEARCH_TITLE.search(block)
            pm = _RE_SEARCH_PIC.search(block)
            name = self._clean(tm.group(1)) if tm else ""
            # 成人/伦理精准过滤(搜索结果同步过滤)
            if self._is_adult(name):
                self.log("  过滤成人/伦理: %s" % name)
                continue
            videos.append({
                "vod_id": href,
                "vod_name": name,
                "vod_pic": self._fix_url(pm.group(1)) if pm else self.default_pic,
                "vod_remarks": "",
            })
        pagecount = max(1, (total + 17) // 18) if total else (1 if videos else 0)
        return {"list": videos, "page": page, "pagecount": pagecount,
                "limit": 18, "total": total}

    def searchContentPage(self, key, quick, pg="1"):
        return self.searchContent(key, quick, pg)

    # ---------- 详情 ----------
    def detailContent(self, ids):
        if not ids:
            return {"list": []}
        vod_id = str(ids[0])
        url = vod_id if vod_id.startswith("http") else self._fix_url(vod_id)
        h = self._fetch(url)
        if not h:
            return {"list": []}

        # 片名: detail-title 偶数 strong (奇数隐藏广告)
        name = ""
        tm = _RE_DETAIL_TITLE.search(h)
        if tm:
            strongs = [self._clean(x) for x in _RE_STRONG.findall(tm.group(1))]
            if len(strongs) >= 2:
                name = strongs[1]
            elif strongs:
                name = strongs[0]
        if not name:
            m = re.search(r"<title>([^<]+)</title>", h, re.I)
            if m:
                name = self._clean(m.group(1)).split("-")[0].strip()

        pm = _RE_DETAIL_PIC.search(h)
        pic = self._fix_url(pm.group(1)) if pm else self.default_pic

        dm = _RE_DETAIL_DESC.search(h)
        desc = self._clean_desc(dm.group(1)) if dm else ""
        content = INTRO_PREFIX + ("\n" + desc if desc else "")

        # 标签: 年份 / 地区 / 类型
        years, areas, genres = [], [], []
        tags_block = _RE_DETAIL_TAGS.search(h)
        if tags_block:
            for x in _RE_TAG_ITEM.findall(tags_block.group(1)):
                t = self._clean(x)
                if re.fullmatch(r"(?:19|20)\d{2}", t):
                    years.append(t)
                elif t in ("中国大陆", "中国香港", "中国台湾") or (
                    t and not re.fullmatch(r"(?:19|20)\d{2}", t) and len(areas) < 1 and
                    t in ("大陆", "香港", "台湾", "美国", "日本", "韩国", "英国", "法国",
                          "德国", "印度", "泰国", "丹麦", "瑞典", "巴西", "加拿大",
                          "俄罗斯", "意大利", "比利时", "爱尔兰", "西班牙", "澳大利亚", "其他",
                          "波兰", "其他")):
                    areas.append(t)
                elif t:
                    genres.append(t)

        # 元信息行
        meta = {}
        for k, v in _RE_INFO_ROW.findall(h):
            k = self._clean(k).rstrip(":：")
            v_clean = self._clean(v)
            if k in ("演员", "主演", "导演"):
                # 网站多值行以空白/斜杠排版, 只归一换行与多余空白, 保留原分隔符
                v_clean = re.sub(r"\s*\n\s*", " ", v_clean)
                v_clean = re.sub(r"[ \t]+", " ", v_clean).strip()
            if k and v_clean:
                meta[k] = v_clean
        director = meta.get("导演", "")
        actor = meta.get("演员", "") or meta.get("主演", "")
        _y = meta.get("首映", "")
        year = (_y[:4] if re.fullmatch(r"(?:19|20)\d{2}.*", _y) else "") or (years[0] if years else "")
        remark = meta.get("备注", "")
        sub = " ".join(x for x in [year, (areas[0] if areas else ""), ", ".join(genres[:2])] if x)

        # 线路 + 选集 (DOM 原序一一对应)
        play_from = [self._clean(x) for x in _RE_SOURCE_ITEM.findall(h)]
        ep_blocks = [m.group(1) for m in _RE_EPISODE_LIST.finditer(h)]
        play_url = []
        for i in range(len(play_from)):
            block = ep_blocks[i] if i < len(ep_blocks) else ""
            eps = []
            for href, label in _RE_EPISODE_ITEM.findall(block):
                ep_name = self._clean(label) or ("第%d集" % (len(eps) + 1))
                eps.append("%s$%s" % (ep_name, href.replace("&amp;", "&")))
            play_url.append("#".join(eps))

        return {"list": [{
            "vod_id": vod_id,
            "vod_name": name,
            "vod_pic": pic,
            "vod_content": content,
            "vod_actor": actor,
            "vod_director": director,
            "vod_year": year,
            "vod_area": areas[0] if areas else "",
            "vod_remarks": remark or sub or ("%d条线路" % len(play_from)),
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url),
        }]}

    # ---------- 播放 ----------
    def _play_header(self):
        """严格对齐网站 xgplayer 的 fetchOptions:
            mode:'cors', headers:{Origin:''}, referrer:'no-referrer'
        即播放器请求 m3u8/ts 一律不带 Referer / 非空 Origin (URL 里 ref=0 与之配套)。
        注意: 抓取播放页 HTML 仍需站点 Referer 防盗链, 两者头必须分开。"""
        return {"User-Agent": UA}

    def _resolve_play_redirect(self, src, page_h):
        """网站秒播入口 21302 会 302 跳转到 11302 真流节点;
        21302 直接缓存返回的 m3u8 其 ts 分片是 3 字节 OK 占位, 造成能播但卡顿。
        与浏览器一致跟随 302, 直接把真流地址交给播放器。"""
        try:
            rsp = self.fetch(src, headers=page_h, timeout=10, allow_redirects=False)
            if getattr(rsp, "status_code", 200) in (301, 302, 303, 307, 308):
                loc = (rsp.headers.get("Location")
                       or rsp.headers.get("location") or "").strip()
                if loc.startswith("//"):
                    loc = "https:" + loc
                elif loc.startswith("/"):
                    loc = urllib.parse.urljoin(src, loc)
                if loc.startswith("http"):
                    return loc
        except Exception:
            pass
        return src

    def playerContent(self, flag, id, vipFlags):
        """与网站 gogogo() 完全一致: 现抓播放页 -> 直接返回 playSource.src, parse:0"""
        id = str(id or "").strip()
        # 兼容部分壳子把 "集名$地址" 整串透传的情况
        if "$" in id:
            id = id.rsplit("$", 1)[-1].strip()
        if "#" in id and not id.startswith("http"):
            id = id.split("#", 1)[0].strip()
        play_page = id if id.startswith("http") else self._fix_url(id)
        # 抓播放页 HTML 用站点头 (防盗链); 返回播放器的头用网站 fetchOptions (无 Referer)
        page_h = dict(self.headers)
        page_h["Referer"] = play_page
        player_h = self._play_header()
        # 单发直连优先, 避免 8 发并发抢答在真机触发站点限流; 失败才走多层防御
        h = self._single(play_page, 18, page_h) or self._fetch(play_page, 18, page_h)
        src = ""
        for _ in range(3):
            if not h:
                break
            m = _RE_PLAY_SOURCE.search(h) or _RE_ANY_VIDEO_SRC.search(h)
            if m:
                raw = m.group(2) if m.lastindex and m.lastindex >= 2 else m.group(1)
                # 关键!: <script> 内 JS 字符串不是 HTML 文本, 绝不能 html.unescape
                # 否则 &timestamp= 会被 &times -> × 破坏成 ×tamp=, 导致动态签名 403
                # 只还原 JS 转义斜杠与必要的 &amp;
                src = raw.replace("\\/", "/").replace("&amp;", "&").strip()
            if src:
                # 秒播签名直链(2130x)现解 302 到真流节点(1130x), 与网站浏览器一致
                if ":2130" in src and "sign=" in src:
                    src = self._resolve_play_redirect(src, page_h)
                return {
                    "parse": 0, "playUrl": "", "url": src,
                    "header": player_h,
                }
            # 该线路网站自身 src 为空或页面异常时, 现抓一次刷新 (不换线路/不改顺序)
            h = self._single(play_page, 18, page_h)
        # 网站自身无源的线路, 与网站一致回退播放页
        return {
            "parse": 1, "playUrl": "", "url": play_page,
            "header": player_h,
        }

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
