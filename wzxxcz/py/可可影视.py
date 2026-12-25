# coding=utf-8
"""
可可影视 www.kkdy1.cc | TVBox Python 爬虫 
关键:
  - 8段路由 /vod/{pg}/{tid}/{class}/{year}/0/0/0/0, 每页48条
  - 实时总数取自网站 hl-total, 页数取自实时尾页链接; 零缓存零快照
  - 筛选两维(分类子tid + 年代)逐字抄网站面板
  - 线路按 .module-tab-item DOM 原序与 .module-player-list 区块逐块配对
  - 播放页 temPlayRenderCode 内嵌 dxfbk 解析器的 ?url= 真实 m3u8, 带 Referer parse:0
  - 简介添加指定前缀; 成人/伦理精准过滤且不影响 total
"""
import re
import sys
import json
import time
import random
import urllib.parse
import urllib.request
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
                print("[kkdy1]", *a)
            except Exception:
                pass

    Spider = _BaseSpider


HOST = "https://www.kkdy1.cc"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
DEFAULT_PIC = HOST + "/static/image/loadingpic.jpg"

INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"

CLASSES = [
    {"type_id": "1", "type_name": "电影"},
    {"type_id": "2", "type_name": "电视剧"},
    {"type_id": "3", "type_name": "综艺"},
    {"type_id": "4", "type_name": "动漫"},
    {"type_id": "5", "type_name": "短剧"},
]

# 分类行: 网站 /vod/1/{tid}/{class}/0/0/0/0/0 的 seg2; 时间行: seg3
_YEARS = [
    {"n": "全部时间", "v": "0"},
    {"n": "20年代", "v": "2"},
    {"n": "10年代", "v": "3"},
    {"n": "00年代", "v": "4"},
    {"n": "90年代", "v": "5"},
    {"n": "80年代", "v": "6"},
    {"n": "70年代", "v": "7"},
]
_CLASSES_MAP = {
    "1": [
        ("全部分类", "0"), ("动作片", "9"), ("喜剧片", "10"), ("爱情片", "11"),
        ("恐怖片", "12"), ("剧情片", "13"), ("科幻片", "14"), ("惊悚片", "15"),
        ("奇幻片", "16"), ("悬疑片", "18"), ("冒险片", "19"), ("纪录片", "20"),
        ("战争片", "21"), ("4K电影", "210"), ("Netflix电影", "211"),
        ("邵氏电影", "212"), ("预告片", "225"),
    ],
    "2": [
        ("全部分类", "0"), ("国产剧", "22"), ("香港剧", "23"), ("台湾剧", "24"),
        ("欧美剧", "25"), ("日本剧", "26"), ("韩国剧", "27"), ("泰国剧", "28"),
        ("海外剧", "29"), ("Netflix自制剧", "213"), ("女频恋爱", "214"),
        ("反转爽剧", "215"), ("古装仙侠", "216"), ("年代穿越", "217"),
        ("脑洞悬疑", "218"), ("现代都市", "219"),
    ],
    "3": [
        ("全部分类", "0"), ("大陆综艺", "30"), ("港台综艺", "31"), ("日韩综艺", "32"),
        ("欧美综艺", "33"), ("海外综艺", "34"), ("影视解说", "220"),
        ("足球", "221"), ("篮球", "222"), ("演唱会", "223"),
        ("斯诺克", "224"), ("网球", "306"),
    ],
    "4": [
        ("全部分类", "0"), ("国产动漫", "35"), ("日本动漫", "36"), ("欧美动漫", "37"),
        ("海外动漫", "38"), ("港台动漫", "226"), ("有声动漫", "227"), ("动画片", "273"),
    ],
}

# 短剧题材行: 网站 tid=2 分类行的 214~219 六项短剧题材 + 307 短剧大全(默认全集)
_SHORT_CLASSES = [
    ("全部分类", "307"), ("女频恋爱", "214"), ("反转爽剧", "215"),
    ("古装仙侠", "216"), ("年代穿越", "217"), ("脑洞悬疑", "218"),
    ("现代都市", "219"),
]

FILTERS = {}
for _c in CLASSES:
    _tid = _c["type_id"]
    if _tid == "5":
        FILTERS[_tid] = [
            {"key": "class", "name": "分类",
             "value": [{"n": n, "v": v} for n, v in _SHORT_CLASSES]},
            {"key": "year", "name": "时间", "value": _YEARS},
        ]
    else:
        FILTERS[_tid] = [
            {"key": "class", "name": "分类",
             "value": [{"n": n, "v": v} for n, v in _CLASSES_MAP.get(_tid, [("全部分类", "0")])]},
            {"key": "year", "name": "时间", "value": _YEARS},
        ]

PAGE_SIZE = 48
SEARCH_PAGE_SIZE = 48

# 成人/伦理精准过滤词表(仅作用于片名, 不影响 total, 不误杀正常影片)
_ADULT_WORDS = (
    "成人", "伦理片", "伦理电影", "伦理剧", "情色", "色情", "三级片", "艳情", "情欲",
    "性爱", "性欲", "裸体", "全裸", "乱伦", "人妻", "巨乳", "艳照",
    "裸聊", "限制级", "18禁", "十八禁", "成人向", "未删减", "淫", "奸", "嫖", "猥",
)

# ===================== 正则 =====================
_RE_CARD_BLOCK = re.compile(r'<div class="module-item">([\s\S]*?)</div>\s*</div>\s*</div>', re.S)
_RE_CARD_TITLE = re.compile(
    r'<a href="(/v/\d+/\d+)"[^>]*class="module-item-title"[^>]*title="([^"]*)"', re.I)
_RE_CARD_PIC = re.compile(r'(?:data-src|src)="(https?://[^"]+)"', re.I)
_RE_SEARCH_BLOCK = re.compile(r'<div class="module-search-item">([\s\S]*?)(?=<div class="module-search-item">|<div id="page"|</body>)', re.S)
_RE_SEARCH_VID = re.compile(r'href="(/v/\d+/\d+)"[^>]*title="([^"]*)"', re.I)
_RE_SEARCH_PLAY = re.compile(r'href="(/p/\d+/\d+/\d+)"', re.I)

_RE_HL_TOTAL = re.compile(r'<span[^>]*class="[^"]*hl-total[^"]*"[^>]*>\s*(\d+)\s*</span>', re.I)
_RE_TAIL_PAGE = re.compile(r'href="/vod/(\d+)/[^"]*"[^>]*title="尾页"', re.I)
_RE_SEARCH_FOUND = re.compile(r'找到\s*(\d+)\s*部', re.I)
_RE_SEARCH_TAIL = re.compile(r'href="([^"]*keyword=[^"]*&page=(\d+))"[^>]*title="尾页"', re.I)

_RE_FILTER_CLASS = re.compile(r'href="/vod/1/\d+/(\d+)/0/0/0/0/0"[^>]*>([^<]+)<', re.I)
_RE_FILTER_YEAR = re.compile(r'href="/vod/1/\d+/0/(\d+)/0/0/0/0"[^>]*>([^<]+)<', re.I)

_RE_H1 = re.compile(r'<h1 class="page-title">([\s\S]*?)</h1>', re.I)
_RE_DETAIL_PIC = re.compile(r'<img[^>]*data-src="([^"]+)"[^>]*alt="([^"]*)"', re.I)
_RE_AUX = re.compile(
    r'<div class="video-info-aux[^"]*">([\s\S]*?)(?=<a[^>]*class="btn-important|<div class="video-info-main")', re.I)
_RE_FIELD = re.compile(
    r'<span class="video-info-itemtitle">\s*([^<：:]+)[：:]\s*</span>\s*'
    r'<div class="video-info-item[^"]*"[^>]*>([\s\S]*?)</div>', re.I)
_RE_LINE_TABS = re.compile(r'<div class="module-tab-item tab-item" data-dropdown-value="([^"]*)"', re.I)
_RE_PLAYER_LIST = re.compile(r'<div class="module-list module-player-list[^"]*"[^>]*>', re.I)
_RE_PLAY_EP = re.compile(
    r'<a href="(/p/\d+/\d+/\d+)"[^>]*title="([^"]*)"[^>]*>\s*([\s\S]{0,120}?)\s*</a>', re.I)

_RE_RENDER_CODE = re.compile(r'var\s+temPlayRenderCode\s*=\s*"([^"]*)"', re.I)
_RE_JSON_PLAY_ADDR = re.compile(r'var\s+temJsonPlayAddr\s*=\s*"([^"]*)"', re.I)
_RE_CUR_FILE = re.compile(r'var\s+temCurVodFile\s*=\s*"([^"]*)"', re.I)
_RE_PLAYER_AA = re.compile(r'var\s+player_aaaa\s*=\s*(\{.*?\})', re.S | re.I)
_RE_URL_PARAM = re.compile(r'[?&]url=([^&\'"\s<>]+)', re.I)


class Spider(Spider):

    def getName(self):
        return "可可影视"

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
            "Cache-Control": "no-cache",
            "Pragma": "no-cache",
            "Referer": self.site_url + "/",
            "Upgrade-Insecure-Requests": "1",
        }
        self.default_pic = DEFAULT_PIC
        self.log("init: site=%s" % self.site_url)

    # -------- 三层网络防御：单发直连 → 8发并发抢答 → 梯度退避+urllib --------
    def _good_html(self, text, ajax=False):
        if not text:
            return False
        if ajax:
            return ("module-search-item" in text or "search-content" in text
                    or "找到" in text)
        return "</html>" in text.lower() and "<body" in text.lower()

    def _fetch_once(self, url, h, timeout):
        try:
            rsp = self.fetch(url, headers=h, timeout=timeout)
            text = ""
            if hasattr(rsp, "text"):
                text = rsp.text or ""
            elif hasattr(rsp, "content"):
                text = rsp.content.decode("utf-8", "ignore")
            else:
                text = str(rsp)
            return text if self._good_html(text, ajax=("/public/auto/" in url)) else ""
        except Exception as e:
            self.log("fetch FAIL %s -> %s" % (url, e))
            return ""

    def _fetch_urllib(self, url, h, timeout):
        try:
            req = urllib.request.Request(url, headers=h)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                text = r.read().decode("utf-8", "ignore")
            return text if self._good_html(text, ajax=("/public/auto/" in url)) else ""
        except Exception:
            return ""

    def _fetch(self, url, timeout=20, headers=None):
        h = dict(self.headers)
        if headers:
            h.update(headers)
        # ①真机单发直连，零额外开销
        text = self._fetch_once(url, h, timeout)
        if text:
            return text
        # ②失败则 8 发并发抢答
        def worker(_):
            return self._fetch_once(url, h, min(timeout, 15))
        try:
            with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
                for res in ex.map(worker, range(8)):
                    if res:
                        return res
        except Exception:
            pass
        # ③梯度退避 + urllib 换通道
        for delay in (0.4, 1.0, 2.0):
            time.sleep(delay + random.random() * 0.2)
            res = self._fetch_urllib(url, h, timeout)
            if res:
                return res
            res = self._fetch_once(url, h, timeout)
            if res:
                return res
        self.log("  fetch 全部失败: %s" % url)
        return ""

    def _fix_url(self, url):
        if not url:
            return ""
        url = url.strip().replace("&amp;", "&")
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

    def _is_adult(self, name):
        if not name:
            return False
        low = name.lower()
        for w in _ADULT_WORDS:
            if w.lower() in low:
                return True
        # "AV" 仅作独立词/编号判定, 避免误杀 ARGONAVIS 等正常英文片名
        if re.search(r"(?:^|[\s\-_/（(\[.])av(?=$|[\s\-_/）)\]\d])", low):
            return True
        return False

    def _build_cat_url(self, tid, pg, extend=None):
        ext = extend or {}
        if isinstance(ext, str):
            try:
                ext = json.loads(ext)
            except Exception:
                ext = {}
        cls = str(ext.get("class") or "0")
        yr = str(ext.get("year") or "0")
        if cls == "全部" or yr in ("全部", "全部时间"):
            cls = "0" if cls == "全部" else cls
            yr = "0" if yr in ("全部", "全部时间") else yr
        # 短剧一级分类(type_id=5): 默认=网站「短剧大全」2/307; 题材选项=214~219
        site_tid = str(tid)
        if site_tid == "5":
            site_tid = "2"
            if cls in ("0", "全部", "307"):
                cls = "307"
        return "%s/vod/%d/%s/%s/%s/0/0/0/0" % (
            self.site_url, max(1, int(pg) if pg else 1), site_tid, cls, yr)

    def _build_search_url(self, key, pg=1):
        return "%s/public/auto/search1.html?keyword=%s&page=%d" % (
            self.site_url, urllib.parse.quote(key), max(1, int(pg) if pg else 1))

    # -------- 卡片解析 --------
    def _extract_videos(self, html, ajax=False):
        videos = []
        seen = set()
        if not html:
            return videos
        if ajax:
            for bm in _RE_SEARCH_BLOCK.finditer(html):
                seg = bm.group(1)
                m = _RE_SEARCH_VID.search(seg)
                if not m:
                    m = _RE_SEARCH_PLAY.search(seg)
                if not m:
                    continue
                href, name = m.group(1), self._clean(m.group(2)) if m.lastindex >= 2 else ""
                if href in seen:
                    continue
                seen.add(href)
                if self._is_adult(name):
                    self.log("  过滤成人/伦理: %s" % name)
                    continue
                pm = _RE_CARD_PIC.search(seg)
                videos.append({
                    "vod_id": href,
                    "vod_name": name[:100] or href,
                    "vod_pic": self._fix_url(pm.group(1)) if pm else self.default_pic,
                    "vod_remarks": "",
                })
            return videos

        # 常规卡片: 先按 module-item-title 锚点, 再回退全量 /v/ 链接
        for m in _RE_CARD_TITLE.finditer(html):
            href, title = m.group(1), self._clean(m.group(2))
            if href in seen:
                continue
            seen.add(href)
            if self._is_adult(title):
                self.log("  过滤成人/伦理: %s" % title)
                continue
            # 就近取同卡片的封面
            back = html[max(0, m.start() - 1400):m.start()]
            pm = None
            for cm in reversed(list(_RE_CARD_PIC.finditer(back))):
                pm = cm
                break
            videos.append({
                "vod_id": href,
                "vod_name": title[:100] or href,
                "vod_pic": self._fix_url(pm.group(1)) if pm else self.default_pic,
                "vod_remarks": "",
            })
        if videos:
            return videos

        for m in re.finditer(r'href="(/v/\d+/\d+)"[^>]*title="([^"]*?)"', html):
            href, title = m.group(1), self._clean(m.group(2))
            if href in seen or title.endswith("在线看") or "播放" in title[:2]:
                continue
            seen.add(href)
            if self._is_adult(title):
                continue
            videos.append({
                "vod_id": href, "vod_name": title[:100],
                "vod_pic": self.default_pic, "vod_remarks": "",
            })
        return videos

    def _real_total(self, html, url_tpl, pagecount, page_size):
        """网站 hl-total 为权威实时精确总数; 缺失时现抓尾页复算, 零缓存零快照"""
        m = _RE_HL_TOTAL.search(html or "")
        if m:
            return int(m.group(1))
        if not pagecount:
            return 0
        tail = self._fetch(url_tpl(pagecount))
        n = len(self._extract_videos(tail))
        return (pagecount - 1) * page_size + n if n else int(m.group(1)) if m else 0

    def homeContent(self, filter=False):
        return {"class": CLASSES, "filters": FILTERS}

    def homeVideoContent(self):
        html = self._fetch(self.site_url + "/")
        return {"list": self._extract_videos(html)}

    def categoryContent(self, tid, pg, filter, extend):
        page = int(pg) if pg else 1
        url = self._build_cat_url(str(tid), page, extend)
        self.log("category: %s" % url)
        html = self._fetch(url)
        videos = self._extract_videos(html)
        tm = _RE_TAIL_PAGE.search(html or "")
        pagecount = int(tm.group(1)) if tm else page
        total = self._real_total(html, lambda p: self._build_cat_url(str(tid), p, extend),
                                 pagecount, PAGE_SIZE)
        self.log("  => %d 条, pagecount=%d, total=%d" % (len(videos), pagecount, total))
        return {
            "list": videos, "page": page, "pagecount": pagecount,
            "limit": PAGE_SIZE, "total": total,
        }

    def searchContent(self, key, quick, pg="1"):
        page = int(pg) if pg else 1
        url = self._build_search_url(key, page)
        self.log("search: %s" % url)
        html = self._fetch(url)
        videos = self._extract_videos(html, ajax=True)
        fm = _RE_SEARCH_FOUND.search(html or "")
        tm = _RE_SEARCH_TAIL.search(html or "")
        total = int(fm.group(1)) if fm else len(videos)
        pagecount = int(tm.group(2)) if tm else max(1, (total + SEARCH_PAGE_SIZE - 1) // SEARCH_PAGE_SIZE)
        self.log("  => %d 条, pagecount=%d, total=%d" % (len(videos), pagecount, total))
        return {
            "list": videos, "page": page, "pagecount": pagecount,
            "limit": SEARCH_PAGE_SIZE, "total": total,
        }

    def searchContentPage(self, key, quick, pg="1"):
        return self.searchContent(key, quick, pg)

    # -------- 详情 --------
    def detailContent(self, ids):
        if not ids:
            return {"list": []}
        vod_id = str(ids[0])
        url = vod_id if vod_id.startswith("http") else self._fix_url(vod_id)
        self.log("detail: %s" % url)
        html = self._fetch(url)
        if not html:
            return {"list": []}

        m = _RE_H1.search(html)
        name = self._clean(m.group(1)) if m else ""
        if not name:
            t = re.search(r"<title>(.*?)</title>", html, re.S | re.I)
            if t:
                name = self._clean(t.group(1).split("-")[0].lstrip("《"))
        name = name or vod_id

        pic = self.default_pic
        for u, alt in _RE_DETAIL_PIC.findall(html):
            if self._clean(alt) == name and "loadingpic" not in u:
                pic = self._fix_url(u)
                break
        if pic == self.default_pic:
            pm = _RE_CARD_PIC.search(html)
            if pm and "loadingpic" not in pm.group(1):
                pic = self._fix_url(pm.group(1))

        am = _RE_AUX.search(html)
        aux_html = am.group(1) if am else ""
        big_class = ""
        sub_class = ""
        aux_years = []
        aux_areas = []
        cm = re.search(r'class="tag-link"[^>]*title="([^"]*)"', aux_html)
        if cm:
            big_class = self._clean(cm.group(1))
        sm = re.search(r'<div class="tag-link">[\s\S]*?<a>([^<]+)</a>', aux_html)
        if sm:
            sub_class = self._clean(sm.group(1))
        for x in re.findall(r'<span class="tag-link">([\s\S]*?)</span>', aux_html):
            t = self._clean(x)
            if re.fullmatch(r"(?:19|20)\d{2}", t):
                aux_years.append(t)
            elif t and t != "/":
                aux_areas.append(t)

        meta = {}
        for label, raw in _RE_FIELD.findall(html):
            k = self._clean(label).rstrip("：:")
            v = self._clean(raw).lstrip("/").strip()
            v = re.sub(r"\s*/\s*", " ", v)
            v = re.sub(r"\s+", " ", v).strip()
            if k and v:
                meta[k] = v

        content = meta.get("剧情", "")
        content = INTRO_PREFIX + ("\n" + content if content else "")

        # 线路按 DOM 原序, 与播放器区块逐块配对
        tabs = [self._clean(x) for x in _RE_LINE_TABS.findall(html)]
        starts = [m.start() for m in _RE_PLAYER_LIST.finditer(html)]
        play_from = []
        play_url = []
        for i, line_name in enumerate(tabs):
            if i < len(starts):
                s = starts[i]
                e = starts[i + 1] if i + 1 < len(starts) else len(html)
                block = html[s:e]
            else:
                block = ""
            eps = []
            for href, title, inner in _RE_PLAY_EP.findall(block):
                ep_name = self._clean(inner)
                if not ep_name:
                    ep_name = self._clean(title).replace(name, "").strip(" -")
                eps.append("%s$%s" % (ep_name or "HD", self._fix_url(href)))
            if eps:
                play_from.append(line_name)
                play_url.append("#".join(eps))
        if not play_from:
            # 兜底: 全页所有 /p/ 链接顺序输出
            eps = []
            for href, title, inner in _RE_PLAY_EP.findall(html):
                eps.append("%s$%s" % (self._clean(inner) or "HD", self._fix_url(href)))
            if eps:
                play_from.append("默认线路")
                play_url.append("#".join(eps))

        vod_year = meta.get("上映", "").replace("年", "").strip() or (aux_years[0] if aux_years else "")
        vod_area = meta.get("地区", "").strip() or (aux_areas[0] if aux_areas else "")
        vod_class = sub_class or big_class or meta.get("分类", "")
        subtitle = meta.get("备注", "")
        if not subtitle:
            subtitle = " ".join(x for x in [vod_year, vod_class, vod_area] if x)

        return {"list": [{
            "vod_id": vod_id,
            "vod_name": name,
            "vod_pic": pic,
            "vod_content": content,
            "vod_actor": meta.get("主演", ""),
            "vod_director": meta.get("导演", ""),
            "vod_year": vod_year,
            "vod_area": vod_area,
            "vod_class": vod_class,
            "vod_lang": meta.get("语言", ""),
            "vod_score": meta.get("评分", ""),
            "vod_remarks": subtitle or ("%d条线路" % len(play_from)),
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url),
        }]}

    # -------- 播放 --------
    def playerContent(self, flag, id, vipFlags):
        play_page = id if id.startswith("http") else self._fix_url(id)
        self.log("player: %s" % play_page)
        html = self._fetch(play_page)
        if html:
            rc = _RE_RENDER_CODE.search(html)
            if rc:
                raw = (rc.group(1).replace("\\u003c", "<").replace("\\u003e", ">")
                       .replace("\\u0026", "&").replace("\\/", "/").replace("&amp;", "&"))
                um = _RE_URL_PARAM.search(raw)
                if um:
                    real = urllib.parse.unquote(um.group(1)).replace("&amp;", "&")
                    if real.startswith("http") and ".m3u8" in real.lower():
                        self.log("  => 直链 m3u8: %s" % real[:140])
                        return {"parse": 0, "playUrl": "", "url": real,
                                "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}
                    # 保留网站自身解析器地址作兜底
                    parser = raw[raw.find("src=") + 5:raw.find("'", raw.find("src=") + 5)] if "src=" in raw else ""
                    if parser.startswith("http"):
                        return {"parse": 1, "playUrl": "", "url": parser,
                                "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}
            ja = _RE_JSON_PLAY_ADDR.search(html)
            if ja and ja.group(1).startswith("http"):
                return {"parse": 0, "playUrl": "", "url": ja.group(1),
                        "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}
            cf = _RE_CUR_FILE.search(html)
            if cf and ".m3u8" in cf.group(1).lower():
                u = self._fix_url(cf.group(1))
                return {"parse": 0, "playUrl": "", "url": u,
                        "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}
            aa = _RE_PLAYER_AA.search(html)
            if aa:
                try:
                    u = (json.loads(aa.group(1)).get("url") or "").replace("\\/", "/")
                    if u.startswith("http"):
                        return {"parse": 0, "playUrl": "", "url": u,
                                "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}
                except Exception:
                    pass
        return {"parse": 1, "playUrl": "", "url": play_page,
                "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}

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
