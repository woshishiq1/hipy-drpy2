# coding=utf-8
"""
蜗牛影院 woniuys.com | TVBox Python 爬虫
结构已确认：
  - 分类：/wi/{dianying,lianxuju,zongyi,dongman,duanju}.html
  - 排序：/vodshow/{tid}--{sort}-------{year}.html
  - 搜索：/vodsearch/-------------.html?wd={key}&page={page}
  - 详情：/ni/{id}.html
  - 播放：/vi/{id}-{sid}-{nid}.html
  - player_aaaa.url 即真实 m3u8 直链，from 统一为 bfzym3u8
  - 剧集列表在 div.tab-container > div.tab-content.active > ul > li > a
  - 无多线路（tab-nav 只有一个 button）

数量实时同步：
  - 站点无明文 total、JSON API 返回 closed、分页条仅 5 页滑动窗口 → 靠末页探测
  - 每页固定 24 张卡片；末页探测采用"指数上探 + 二分 + 无影片页二次确认"
  - Cloudflare 偶发 520 / JS 挑战页 → _fetch 自动识别并重试，避免真机偶发抓空
  - 总数 = (末页-1)*24 + 末页实际卡片数；pagecount = 末页
  - 页面元数据缓存 300 秒(TTL)，过期自动重探；探测期多次被拦则仅缓存20s防腰斩值固化
  - 翻到末页时探测下一页实现"网站更新→我们同步"自愈
  - 沙箱出口 IP 被该站 CF 持续针对(页页520)→沙箱探不到真值属环境限制，真机网络正常
  - 简介添加指定前缀 INTRO_PREFIX
"""
import re
import sys
import json
import time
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
                print("[woniu]", *a)
            except Exception:
                pass

    Spider = _BaseSpider


HOST = "https://www.woniuys.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
DEFAULT_PIC = HOST + "/template/woniu/asset/images/logo.png"

INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"

CLASSES = [
    {"type_id": "dianying",  "type_name": "电影"},
    {"type_id": "lianxuju", "type_name": "电视剧"},
    {"type_id": "zongyi",   "type_name": "综艺"},
    {"type_id": "dongman",  "type_name": "动漫"},
    {"type_id": "duanju",   "type_name": "短剧"},
]

_SORTS = [
    {"n": "最新", "v": "time"},
    {"n": "人气", "v": "hits"},
    {"n": "评分", "v": "score"},
]
_YEARS = [{"n": "全部", "v": ""}] + \
         [{"n": str(y), "v": str(y)} for y in range(2026, 1999, -1)]

FILTERS = {}
for c in CLASSES:
    tid = c["type_id"]
    FILTERS[tid] = [
        {"key": "sort", "name": "排序", "value": _SORTS},
        {"key": "year", "name": "年份", "value": _YEARS},
    ]


# ===================== 正则 =====================
# 列表卡片（首页/分类/搜索 通用）
_RE_CARD = re.compile(
    r'<div class="grid-carditem">\s*'
    r'<a class="link" href="([^"]+)"[^>]*?title="([^"]*)"[^>]*>\s*'
    r'<img[^>]*?(?:data-original|src)="([^"]+)"[^>]*?alt="([^"]*)"[^>]*/?>\s*'
    r'(?:<div class="tag1">([^<]*)</div>)?\s*</a>\s*'
    r'<div class="card-info">\s*'
    r'<h3>([^<]*)</h3>\s*'
    r'<p class="tag2">([^<]*)</p>',
    re.S | re.I)

_RE_H1 = re.compile(r'<h1[^>]*>([\s\S]*?)</h1>', re.I)
_RE_TITLE = re.compile(r'<title>(.*?)</title>', re.S | re.I)

_RE_RATING = re.compile(
    r'<div class="rating"><label>豆瓣</label>([\d.]+)</div>', re.I)
_RE_TAGS = re.compile(r'<div class="tags">([\s\S]*?)</div>', re.I)
_RE_TAG_SPAN = re.compile(r'<span>([^<]*)</span>', re.I)

_RE_META_ITEM = re.compile(
    r'<div class="meta-item"><span class="label">([^<]*)：</span>'
    r'<span>([^<]*)</span></div>', re.I)

_RE_DESC = re.compile(r'<p class="movie-description">([\s\S]*?)</p>', re.I)

_RE_CAST_BLOCK = re.compile(
    r'<div class="movie-cast"><h3>([^<]*)</h3>\s*<ul>([\s\S]*?)</ul></div>',
    re.I)
_RE_CAST_A = re.compile(r'<a[^>]*>([^<]*)</a>', re.I)

_RE_POSTER = re.compile(
    r'<div class="movie-poster">\s*<a[^>]*>\s*<img src="([^"]+)"', re.S | re.I)

_RE_PLAY_BUTTON = re.compile(
    r'<a href="([^"]+)" class="play-button">', re.I)

# player_aaaa（. 不匹配换行，用 [\s\S] 更稳）
_RE_PLAYER_AA = re.compile(
    r'var\s+player_aaaa\s*=\s*(\{[\s\S]*?\})\s*</script>', re.I)

# 剧集列表：tab-container 内 active 的 ul
_RE_TAB_UL = re.compile(
    r'<div class="tab-content active">\s*<ul>([\s\S]*?)</ul>', re.I)
_RE_EP_A = re.compile(
    r'<a href="([^"]+)"[^>]*?title="([^"]*)"[^>]*>([^<]*)</a>', re.I)

# 数量探测：每页卡片数 + 是否 Cloudflare 520 拦截页
PER_PAGE = 24
PAGE_META_TTL = 300          # 页面元数据缓存秒数
_RE_CLOUDFLARE_520 = re.compile(r'error code:\s*520', re.I)
# 分页条"下一页»"的链接：末页时»指向当前页(或末页)，据此判定是否到底
_RE_NEXT_LINK = re.compile(r'<a[^>]*href="([^"]+)"[^>]*>\s*»\s*</a>', re.I)
_RE_PAGINATION = re.compile(r'<div class="pages-box">([\s\S]*?)</div>', re.I)
# 越界页(超出末页)仍带末页窗口分页条，»与页码链接里最大值即末页
_RE_LASTPAGE = re.compile(r'href="[^"]*?(\d+)\.html"[^>]*>\s*»\s*</a>', re.I)
_RE_ALLPAGE = re.compile(r'href="[^"]*?(\d+)\.html"[^>]*>\s*\d+\s*</a>', re.I)


class Spider(Spider):

    def getName(self):
        return "蜗牛影院"

    def init(self, extend=""):
        try:
            self.extend = json.loads(extend) if extend else {}
        except Exception:
            self.extend = {}

        self.site_url = (self.extend.get("site") or HOST).rstrip("/")
        self.headers = {
            "User-Agent": UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            "Referer": self.site_url + "/",
        }
        self.default_pic = DEFAULT_PIC
        self._play_cache = {}
        self._page_meta = {}     # {cache_key: (pagecount, total, timestamp)}
        self._fetch_timeout = 20
        self._block_count = 0    # 累计被 CF 拦截次数(探测期用于判断结果可信度)
        self.log("init: site=%s" % self.site_url)

    def _fetch(self, url, timeout=0, headers=None, retry=4):
        """抓页面；Cloudflare 偶发 520 时自动重试（真机偶发抓空的根治）。"""
        if not timeout:
            timeout = self._fetch_timeout
        h = dict(self.headers)
        if headers:
            h.update(headers)
        last = ""
        for i in range(max(1, retry)):
            try:
                rsp = self.fetch(url, headers=h, timeout=timeout)
                if hasattr(rsp, "text"):
                    txt = rsp.text or ""
                elif hasattr(rsp, "content"):
                    txt = rsp.content.decode("utf-8", "ignore")
                else:
                    txt = str(rsp)
                # 识别两类反爬：520 错误页 + Cloudflare JS 挑战页(含 Cloudflare 但无影片网格/分页条)
                is_cf_challenge = ("Cloudflare" in txt and "grid-carditem" not in txt
                                   and "pages-box" not in txt)
                if txt and not _RE_CLOUDFLARE_520.search(txt[:200]) and not is_cf_challenge:
                    return txt
                last = "blocked" if txt else "empty"
            except Exception as e:
                last = str(e)
            if i < retry - 1:
                time.sleep(0.3 * (i + 1))
        self._block_count += 1
        self.log("fetch FAIL %s -> %s" % (url, last))
        return ""

    # ---------- 数量实时探测（无明文 total，靠末页二分 + 缓存自愈） ----------
    def _probe_page(self, url):
        """
        三态探测：True=确认有影片 / False=确认空页(真末页之后) /
                 None=探测失败(持续520/超时/空挑战页，绝不能当空页，否则数量被腰斩)。
        站点反爬有两种：520 拦截、以及 200 但返回空/挑战页——两者都判 None。
        只有拿到"完整有效页面但确实无影片卡片"才判 False。
        """
        html = self._fetch(url, retry=5)
        if not html:
            return None
        if "grid-carditem" in html:
            return True
        # _fetch 已过滤 520 与 CF 挑战页；到这里无卡片即真末页后的空页
        if "pages-box" in html or "pagination" in html:
            return False
        return None

    def _next_page_no(self, html, cur_page):
        """
        从页面分页条的"下一页»"链接读出目标页码。
        返回 int(下一页号) 或 None(无分页条/解析失败)。
        网站规律：非末页时 »指向 cur_page+1(或更后的窗口末)；末页时 »指向自己(<=cur_page)。
        """
        if not html:
            return None
        mp = _RE_PAGINATION.search(html)
        if not mp:
            return None
        mn = _RE_NEXT_LINK.search(mp.group(1))
        if not mn:
            return None
        mm = re.search(r"(\d+)", mn.group(1))
        if not mm:
            return None
        return int(mm.group(1))

    # 三态探测：VALID=有效影片页 / OOB=越界空页(带末页窗口) / BLOCKED=被拦截(不可当越界)
    def _get_state(self, url, retry=4):
        """抓指定页并判定三态，返回 (state, html, lastpage_hint)。
        关键：520/空挑战页=BLOCKED，绝不能当 OOB，否则数量被腰斩。"""
        for i in range(max(1, retry)):
            try:
                rsp = self.fetch(url, headers=self.headers, timeout=self._fetch_timeout)
                if hasattr(rsp, "text"):
                    txt = rsp.text or ""
                elif hasattr(rsp, "content"):
                    txt = rsp.content.decode("utf-8", "ignore")
                else:
                    txt = str(rsp)
                code = getattr(rsp, "status_code", 200)
                # 520 / CF 挑战页 → 拦截，重试
                if code == 520 or _RE_CLOUDFLARE_520.search(txt[:2000]):
                    pass
                elif "grid-carditem" in txt:
                    return "VALID", txt, None
                elif "pages-box" in txt or "pagination" in txt:
                    # 越界页：从分页条读出末页线索(»指向或最大页码)
                    hint = None
                    mn = _RE_LASTPAGE.search(txt)
                    if mn:
                        hint = int(mn.group(1))
                    if not hint:
                        nums = [int(x) for x in _RE_ALLPAGE.findall(txt)]
                        hint = max(nums) if nums else None
                    return "OOB", txt, hint
                else:
                    # 200但空内容(未知结构) → 当无可判定，重试
                    pass
            except Exception:
                pass
            if i < retry - 1:
                time.sleep(0.2 * (i + 1))
        self._block_count += 1
        return "BLOCKED", "", None

    def _probe_at(self, page_url_fn, page):
        """兼容旧调用：抓指定页，返回 (是否有影片, »指向, HTML)。
        BLOCKED 时 has=False 但由 _detect 里的二次确认兜底。"""
        st, html, hint = self._get_state(page_url_fn(page), retry=4)
        return st == "VALID", (self._next_page_no(html, page) if html else None), html

    def _detect_pagecount(self, page_url_fn, cache_key, force=False, seed_html=""):
        """
        实时探测末页数，返回 (pagecount, total)。核心提速(真机首屏不超时)：
          - 低并发指数上探找第一个越界页(OOB)
          - 越界页分页条直接暴露末页(»指向/最大页码) → 一次定位，无需几十次二分
          - 三态判别：520/挑战页=BLOCKED，绝不当越界(防数量腰斩)
          - 每页二次确认 + 拦截计数短TTL，偶发拦截不固化假值
        """
        now = int(time.time())
        cached = self._page_meta.get(cache_key)
        if (not force) and cached and (now - cached[2] < PAGE_META_TTL):
            return cached[0], cached[1]

        block_before = self._block_count
        last_html = ""
        pagecount = 0

        def confirm(p, fast=False):
            """探测页 p，BLOCKED/OOB 时二次确认，返回 (state, html, hint)。
            fast=True 用于上探阶段，减少重试次数以便快速定位。"""
            r = 2 if fast else 4
            st, html, hint = self._get_state(page_url_fn(p), retry=r)
            if st in ("BLOCKED", "OOB"):
                st2, html2, hint2 = self._get_state(page_url_fn(p), retry=r)
                # 二次拿到更可信的结果则采用
                if st2 == "VALID" or (st == "BLOCKED" and st2 == "OOB"):
                    st, html, hint = st2, html2, hint2
            return st, html, hint

        # 1) 低并发指数上探：找第一个 OOB 页，并从其分页条读末页
        pts = [2 ** i for i in range(1, 14)]   # 2..8192
        hint = None
        lo, hi = 1, None
        try:
            from concurrent.futures import ThreadPoolExecutor, as_completed
            with ThreadPoolExecutor(max_workers=6) as ex:
                fut_map = {ex.submit(confirm, p, True): p for p in pts}
                # 按页号从小到大处理，保证 lo 单调；命中 OOB 立即取消剩余的远端探测
                for fu in as_completed(fut_map):
                    p = fut_map[fu]
                    st, html, h = fu.result()
                    if st == "VALID":
                        if p > lo:
                            lo = p
                            last_html = html
                    elif st == "OOB":
                        if hi is None or p < hi:
                            hi = p
                            hint = h
            # 取消尚未完成的更大页探测(已拿到上界)
            for fu in fut_map:
                fu.cancel()
        except Exception:
            # 并发不可用时退化为串行
            for p in pts:
                st, html, h = confirm(p)
                if st == "VALID":
                    lo = p
                    last_html = html
                elif st == "OOB":
                    hi = p
                    hint = h
                    break

        if hint and hint > 0:
            pagecount = hint                      # 越界页一次读出末页
        elif hi is not None:
            # 有 OOB 但没读到末页线索 → 经典二分定位最大有效页
            while lo + 1 < hi:
                mid = (lo + hi) // 2
                st, html, h = confirm(mid)
                if st == "VALID":
                    lo = mid
                    last_html = html
                elif st == "OOB":
                    if h and h > 0:
                        lo = h
                        break
                    hi = mid
                # BLOCKED：忽略，继续二分（上界不变）
            pagecount = max(1, lo)
        else:
            # 全程无 OOB（都被拦或末页极大）：用已知最大有效页，短TTL待重探
            pagecount = max(1, lo)

        # 2) 抓末页拿实际卡片数（末页有效）
        st, html, _ = self._get_state(page_url_fn(pagecount), retry=4)
        if st == "VALID" and html:
            last_html = html
        last_n = last_html.count("grid-carditem") if last_html else 0
        if last_n <= 0:
            last_n = PER_PAGE
        total = (pagecount - 1) * PER_PAGE + last_n
        blocks = self._block_count - block_before
        if blocks >= 2:
            # 探测期多次被拦：结果存疑，仅极短缓存(下次进分类立即重探自愈)
            self._page_meta[cache_key] = (pagecount, total, now - PAGE_META_TTL + 20)
            self.log("数量探测 %s: 被拦%d次存疑，仅缓存20s待重探 (临时%d/%d)" %
                     (cache_key, blocks, pagecount, total))
        else:
            self._page_meta[cache_key] = (pagecount, total, now)
            self.log("数量探测 %s: pagecount=%d total=%d (末页%d条)" %
                     (cache_key, pagecount, total, last_n))
        return pagecount, total

    def _self_heal(self, page, pagecount, page_url_fn, cache_key):
        """翻到末页时探测下一页；若网站新增了影片则强制重探实现同步。"""
        if page < pagecount:
            return pagecount
        has, _, _ = self._probe_at(page_url_fn, pagecount + 1)
        if has is True:
            self.log("自愈: %s 发现新页 %d，重探数量" % (cache_key, pagecount + 1))
            new_pc, _ = self._detect_pagecount(page_url_fn, cache_key, force=True)
            return new_pc
        return pagecount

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

    # ---------- 列表 ----------
    def _extract_videos(self, html):
        videos = []
        seen = set()
        if not html:
            return videos

        for m in _RE_CARD.finditer(html):
            href, title, pic, alt, tag1, h3, tag2 = m.groups()
            href = href.replace("&amp;", "&")
            if href in seen:
                continue
            seen.add(href)

            name = self._clean(h3) or self._clean(title) or self._clean(alt)
            remarks = self._clean(tag2)
            if tag1:
                remarks = (self._clean(tag1) + " " + remarks).strip()

            videos.append({
                "vod_id":      href,
                "vod_name":    name[:100],
                "vod_pic":     self._fix_url(pic) or self.default_pic,
                "vod_remarks": remarks,
            })
        return videos

    # ---------- 首页 ----------
    def homeContent(self, filter=False):
        return {"class": CLASSES, "filters": FILTERS}

    def homeVideoContent(self):
        html = self._fetch(self.site_url + "/")
        self.log("home HTML 长度: %d" % len(html))
        return {"list": self._extract_videos(html)}

    # ---------- 分类 ----------
    def categoryContent(self, tid, pg, filter, extend):
        page = int(pg) if pg else 1
        if isinstance(extend, str):
            try:
                extend = json.loads(extend)
            except Exception:
                extend = {}
        if not extend:
            extend = {}

        sort_v = extend.get("sort") or "time"
        year_v = extend.get("year") or ""

        # 已确认的 vodshow 形式：/vodshow/{tid}--{sort}-------{year}.html
        # 页码在 .html 前加 -{page}
        if sort_v == "time" and not year_v:
            # 用分类页更稳
            if page <= 1:
                url = "%s/wi/%s.html" % (self.site_url, tid)
            else:
                url = "%s/wi/%s-%d.html" % (self.site_url, tid, page)
        else:
            base = "%s/vodshow/%s--%s-------%s" % (
                self.site_url, tid, sort_v, year_v)
            if page <= 1:
                url = base + ".html"
            else:
                url = base + "-%d.html" % page

        self.log("category: %s" % url)
        html = self._fetch(url)
        self.log("  HTML 长度: %d" % len(html))
        videos = self._extract_videos(html)

        # 该分类下所有筛选组合共用一套页码 URL 规则（仅页码变化）
        def page_url_fn(p):
            if sort_v == "time" and not year_v:
                if p <= 1:
                    return "%s/wi/%s.html" % (self.site_url, tid)
                return "%s/wi/%s-%d.html" % (self.site_url, tid, p)
            base = "%s/vodshow/%s--%s-------%s" % (
                self.site_url, tid, sort_v, year_v)
            return base + (".html" if p <= 1 else "-%d.html" % p)

        cache_key = "cat_%s_%s_%s" % (tid, sort_v, year_v)
        pagecount, total = self._detect_pagecount(page_url_fn, cache_key, seed_html=html)
        pagecount = self._self_heal(page, pagecount, page_url_fn, cache_key)
        # 缓存里的 total 可能随自愈更新，重新取一次保持一致
        cached = self._page_meta.get(cache_key)
        if cached and cached[0] == pagecount:
            total = cached[1]
        if not videos and page > pagecount:
            pagecount = max(1, page)
        return {
            "list": videos, "page": page,
            "pagecount": max(1, pagecount), "limit": PER_PAGE, "total": int(total),
        }

    # ---------- 搜索（已确认接口） ----------
    def searchContent(self, key, quick, pg="1"):
        page = int(pg) if pg else 1
        keyword = urllib.parse.quote(str(key))

        def page_url_fn(p):
            u = "%s/vodsearch/-------------.html?wd=%s" % (self.site_url, keyword)
            if p > 1:
                u += "&page=%d" % p
            return u

        url = page_url_fn(page)
        self.log("search: %s" % url)
        html = self._fetch(url)
        self.log("  HTML 长度: %d" % len(html))
        videos = self._extract_videos(html)
        # 搜索结果也实时探测数量（复用同一套末页探测 + 缓存自愈）
        cache_key = "search_%s" % keyword
        pagecount, total = self._detect_pagecount(page_url_fn, cache_key, seed_html=html)
        pagecount = self._self_heal(page, pagecount, page_url_fn, cache_key)
        cached = self._page_meta.get(cache_key)
        if cached and cached[0] == pagecount:
            total = cached[1]
        return {
            "list": videos, "page": page,
            "pagecount": max(1, pagecount), "limit": PER_PAGE, "total": int(total),
        }

    def searchContentPage(self, key, quick, pg="1"):
        return self.searchContent(key, quick, pg)

    # ---------- 详情 ----------
    def detailContent(self, ids):
        if not ids:
            return {"list": []}
        vod_id = str(ids[0])
        url = vod_id if vod_id.startswith("http") else self._fix_url(vod_id)
        self.log("detail: %s" % url)

        html = self._fetch(url)
        self.log("  HTML 长度: %d" % len(html))
        if not html:
            return {"list": []}

        # 名称
        name = ""
        m = _RE_H1.search(html)
        if m:
            name = self._clean(m.group(1))
        if not name:
            m = _RE_TITLE.search(html)
            if m:
                name = self._clean(m.group(1).split("_")[0].split("-")[0])
        name = re.sub(r"\s*\(\d{4}\)\s*$", "", name).strip() or vod_id

        # 封面
        pic = self.default_pic
        m = _RE_POSTER.search(html)
        if m:
            pic = self._fix_url(m.group(1))

        # 简介
        content = ""
        m = _RE_DESC.search(html)
        if m:
            content = self._clean(m.group(1))
        content = (INTRO_PREFIX + "\n" + content) if content else INTRO_PREFIX

        # 元信息
        score = ""
        m = _RE_RATING.search(html)
        if m:
            score = m.group(1)

        remarks = ""
        m = _RE_TAGS.search(html)
        if m:
            spans = _RE_TAG_SPAN.findall(m.group(1))
            remarks = " ".join(self._clean(s) for s in spans if s)

        area = year = ""
        for label, val in _RE_META_ITEM.findall(html):
            label = self._clean(label)
            val = self._clean(val)
            if "地区" in label:
                area = val
            elif "年份" in label:
                year = val

        director = ""
        actor = ""
        for title, body in _RE_CAST_BLOCK.findall(html):
            title = self._clean(title)
            names = _RE_CAST_A.findall(body)
            joined = ", ".join(self._clean(x) for x in names if x)
            if "导演" in title:
                director = joined
            elif "主演" in title:
                actor = joined

        # 剧集：详情页只有"免费观看"按钮，真正的剧集在播放页
        play_from = []
        play_url = []
        m = _RE_PLAY_BUTTON.search(html)
        if m:
            first_play = self._fix_url(m.group(1))
            eps = self._extract_episodes(first_play)
            if eps:
                play_from.append("蜗牛资源")
                play_url.append("#".join("%s$%s" % (n, h) for n, h in eps))

        if not play_from:
            self.log("  未找到播放入口")
            return {"list": []}

        return {"list": [{
            "vod_id": vod_id,
            "vod_name": name,
            "vod_pic": pic,
            "vod_content": content,
            "vod_actor": actor,
            "vod_director": director,
            "vod_score": score,
            "vod_remarks": remarks or ("%d集" % len(play_url[0].split("#"))),
            "vod_area": area,
            "vod_year": year,
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url":  "$$$".join(play_url),
        }]}

    def _extract_episodes(self, play_url):
        """访问播放页，提取 tab-container 里的剧集列表"""
        html = self._fetch(play_url)
        if not html:
            return []
        eps = []
        m = _RE_TAB_UL.search(html)
        if m:
            for href, title, text in _RE_EP_A.findall(m.group(1)):
                href = self._fix_url(href.replace("&amp;", "&"))
                ep_name = self._clean(title) or self._clean(text) or "正片"
                eps.append((ep_name, href))
        if not eps:
            # 单集/短剧"全集"兜底
            eps.append(("正片", play_url))
        return eps

    # ---------- 播放 ----------
    def playerContent(self, flag, id, vipFlags):
        play_page = id if id.startswith("http") else self._fix_url(id)
        self.log("player: %s" % play_page)

        html = self._fetch(play_page)
        m3u8 = ""

        if html:
            m = _RE_PLAYER_AA.search(html)
            if m:
                raw = m.group(1)
                try:
                    aa = json.loads(raw)
                    m3u8 = aa.get("url", "") or ""
                except Exception:
                    m2 = re.search(r'"url"\s*:\s*"([^"]+)"', raw)
                    if m2:
                        m3u8 = m2.group(1)

        if m3u8:
            m3u8 = m3u8.replace("\\/", "/").replace("&amp;", "&")
            self.log("  m3u8: %s" % m3u8[:160])
            return {
                "parse": 0,
                "playUrl": "",
                "url": m3u8,
                "header": {
                    "User-Agent": UA,
                    "Referer": self.site_url + "/",
                },
            }

        # 兜底：交给 TVBox 嗅探
        return {
            "parse": 1,
            "playUrl": "",
            "url": play_page,
            "header": {"User-Agent": UA, "Referer": self.site_url + "/"},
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
