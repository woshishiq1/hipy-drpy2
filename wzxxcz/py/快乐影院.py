# coding=utf-8
"""
快乐影院 tspnd.cc | TVBox Python 爬虫 
关键:
  - MacCMS 定制 stui/H5 模板：/tspnbdtype/{tid}-{pg}.html、/tspnbdshow/{12段}.html
  - 筛选契约标准对象数组 + 全部行，零缓存实时数量（末页现抓零头）
  - 详情页线路按 DOM 原序配对（线路名跳号，严禁排序）
  - player_aaaa 明文 JSON 实为 master m3u8，递归跟随至单层可播清单 parse:0
  - 成人动漫网站(105)与成人词三层剔除，白名单防误杀
  - 兼容真机 TLS RST 双通道
"""
import re
import sys
import json
import time
import ssl as _ssl
import html as _html
import urllib.parse
import urllib.request as _uq
try:
    import threading as _threading
except ImportError:
    _threading = None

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
            return self._sess.get(url, headers=headers, timeout=timeout, **kw)

        def log(self, *a, **kw):
            try:
                print("[tspnd]", *a)
            except Exception:
                pass

    Spider = _BaseSpider


HOST = "https://tspnd.cc"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
DEFAULT_PIC = HOST + "/style/26/static/images/load7.png"

INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"

# 一级分类：与网站导航逐字一致，剔除成人动漫网站(105)
CLASSES = [
    {"type_id": "1", "type_name": "电影"},
    {"type_id": "2", "type_name": "电视剧"},
    {"type_id": "4", "type_name": "动漫"},
    {"type_id": "3", "type_name": "综艺"},
    {"type_id": "9", "type_name": "短视频"},
    {"type_id": "51", "type_name": "即将上映"},
]

# 逐分类逐字抄自网站筛选面板：分类(子tid) / 字母 / 年份
FILTERS_RAW = {
    "1": [
        ("class", "分类", [("全部", ""), ("喜剧片", "35"), ("动作片", "36"),
                         ("爱情片", "37"), ("科幻片", "38"), ("恐怖片", "39"),
                         ("剧情片", "40"), ("战争片", "41")]),
        ("letter", "字母", [("全部", "")] + [(c, c) for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"]),
        ("year", "年份", [("全部", "")] + [(str(y), str(y)) for y in range(2026, 2015, -1)]),
    ],
    "2": [
        ("class", "分类", [("全部", ""), ("国产剧", "42"), ("港台剧", "43"),
                         ("日韩剧", "44"), ("欧美剧", "45")]),
        ("letter", "字母", [("全部", "")] + [(c, c) for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"]),
        ("year", "年份", [("全部", "")] + [(str(y), str(y)) for y in range(2026, 2015, -1)]),
    ],
    "4": [
        ("class", "分类", [("全部", ""), ("国内动漫", "48"), ("海外动漫", "49")]),
        ("letter", "字母", [("全部", "")] + [(c, c) for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"]),
        ("year", "年份", [("全部", "")] + [(str(y), str(y)) for y in range(2026, 2015, -1)]),
    ],
    "3": [
        ("class", "分类", [("全部", ""), ("国内综艺", "46"), ("海外综艺", "47")]),
        ("letter", "字母", [("全部", "")] + [(c, c) for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"]),
        ("year", "年份", [("全部", "")] + [(str(y), str(y)) for y in range(2026, 2015, -1)]),
    ],
    "9": [
        ("class", "分类", [("全部", ""), ("动画短片", "57"), ("短剧", "58")]),
        ("letter", "字母", [("全部", "")] + [(c, c) for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"]),
        ("year", "年份", [("全部", "")] + [(str(y), str(y)) for y in range(2026, 2015, -1)]),
    ],
    "51": [
        ("letter", "字母", [("全部", "")] + [(c, c) for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"]),
        ("year", "年份", [("全部", "")] + [(str(y), str(y)) for y in range(2026, 2015, -1)]),
    ],
}


def _build_filters():
    out = {}
    for tid, rows in FILTERS_RAW.items():
        groups = []
        for key, name, opts in rows:
            groups.append({
                "key": key,
                "name": name,
                "value": [{"n": n, "v": v} for n, v in opts],
            })
        out[tid] = groups
    return out


FILTERS = _build_filters()
_CLASS_NAME_TO_VALUE = {}
for _tid, _rows in FILTERS_RAW.items():
    for _key, _name, _opts in _rows:
        if _key == "class":
            for _n, _v in _opts:
                if _v:
                    _CLASS_NAME_TO_VALUE[_n] = _v

_ADULT_WORDS = [
    "成人动漫", "成人片", "伦理片", "三级片", "色情", "淫", "裸体", "性爱",
    "做爱", "AV", "成人小说", "成人电影", "情色", "18禁", "限制级",
]
_WHITE_WORDS = [
    "成长", "成人礼", "成年", "成才", "成人记", "成人教育", "成人高考",
    "剧情", "喜剧", "动作", "爱情", "科幻", "动画",
]

# ===================== 正则 =====================
_RE_LIST_AREA = re.compile(r'<div class="ysList6"[^>]*>([\s\S]*?)(?=<div class="list-name23"|<!--分页-->|<div class="pager2"|\Z)', re.I)
_RE_CARD = re.compile(
    r'<a\s+href="(/tspnbd/(\d+)\.html)"[^>]*>[\s\S]{0,400}?'
    r'data-src="([^"]*)"[^>]*alt="([^"]*)"', re.I | re.S)
_RE_CARD_ALT = re.compile(
    r'<a\s+href="(/tspnbd/(\d+)\.html)"[^>]*>[\s\S]{0,400}?'
    r'alt="([^"]*)"[^>]*data-src="([^"]*)"', re.I | re.S)
_RE_CARD_NAME = re.compile(r'<div class="ys-name6">([\s\S]*?)</div>', re.I)
_RE_PAGER = re.compile(r'<span class="now">(\d+)</span>\s*/\s*<span class="total">(\d+)</span>', re.I)

_RE_NAME18 = re.compile(r'<div class="ys-name18">([\s\S]*?)</div>', re.I)
_RE_SUB9 = re.compile(r'<div class="ys-subName9">([\s\S]*?)</div>', re.I)
_RE_YEAR1 = re.compile(r'<div class="year1">([\s\S]*?)</div>', re.I)
_RE_POSTER = re.compile(r'class="poster5"[^>]*>[\s\S]{0,400}?data-src="([^"]+)"', re.I)
_RE_DIRECTOR = re.compile(r'<div class="director1">([\s\S]*?)</div>', re.I)
_RE_ACTORS = re.compile(r'<div class="main-actors2">([\s\S]*?)</div>', re.I)
_RE_STYLE8 = re.compile(r'<div class="ys-style8">([\s\S]*?)</div>', re.I)
_RE_LINE_NAME = re.compile(r'<div class="name17">([\s\S]*?)</div>', re.I)
_RE_EP_BLOCK = re.compile(r'<div class="list-number1"[^>]*>([\s\S]*?)</div>\s*(?=<div class="list-name23"|<div class="link"|<div class="list-component6"|\Z)', re.I | re.S)
_RE_EP_A = re.compile(r'<a\s+href="([^"]+)"[^>]*>\s*<div>([\s\S]*?)</div>', re.I | re.S)
_RE_INTRO = re.compile(r'<div class="Synopsis-word"[^>]*>([\s\S]*?)</div>\s*</div>', re.I | re.S)
_RE_META_DESC = re.compile(r'<meta[^>]*name=["\']description["\'][^>]*content=["\']([^"\']*)["\']', re.I)
_RE_PLAYER_AA = re.compile(r'var\s+player_aaaa\s*=\s*(\{[\s\S]*?\})\s*</script>', re.I)


class Spider(Spider):

    def getName(self):
        return "快乐影院"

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
        # 筛选秒开：按 (分类,筛选) 记 pagecount，按 (分类,筛选,pagecount) 记末页实抓零头
        # pagecount 一变即自动失效重抓，总数始终精确；后台轻量预热不干扰前台
        self._tail_cache = {}
        self._filter_pc = {}
        self._warm_tids = set()
        self._warm_lock = _threading.Lock() if _threading else None
        self.log("init: site=%s" % self.site_url)

    # ---------- 网络 ----------
    def _raw_get(self, url, headers=None, timeout=15):
        """标准库备用通道：真机 TLS 指纹被 RST 时补枪"""
        try:
            try:
                ctx = _ssl._create_unverified_context()
            except Exception:
                ctx = None
            h = {"User-Agent": UA}
            if headers:
                h.update(headers)
            req = _uq.Request(url, headers=h)
            if ctx is not None:
                rsp = _uq.urlopen(req, timeout=timeout, context=ctx)
            else:
                rsp = _uq.urlopen(req, timeout=timeout)
            return rsp.read().decode("utf-8", "ignore")
        except Exception:
            return ""

    def _fetch(self, url, timeout=18, headers=None, retry=2, check_html=True):
        """实时现抓，零缓存：网站加片/删片/换源立即跟随"""
        if not url:
            return ""
        h = dict(self.headers)
        if headers:
            h.update(headers)
        last = ""
        for attempt in range(retry + 1):
            try:
                rsp = self.fetch(url, headers=h, timeout=timeout)
                if hasattr(rsp, "text"):
                    text = rsp.text or ""
                elif hasattr(rsp, "content"):
                    text = rsp.content.decode("utf-8", "ignore")
                else:
                    text = str(rsp)
                if not text or (check_html and "<html" not in text.lower() and len(text) < 200):
                    alt = self._raw_get(url, h, timeout)
                    if alt and (not check_html or "<html" in alt.lower() or len(alt) >= 200):
                        text = alt
                    else:
                        last = text
                        time.sleep(0.3)
                        continue
                return text
            except Exception as e:
                alt = self._raw_get(url, h, timeout)
                if alt and (not check_html or "<html" in alt.lower() or len(alt) >= 200):
                    return alt
                last = ""
                self.log("fetch FAIL(%d) %s -> %s" % (attempt, url, e))
                time.sleep(0.3)
        return last

    def _fix_url(self, url):
        if not url:
            return ""
        url = url.strip().replace("\\/", "/")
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
        s = _html.unescape(s)
        s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
        s = re.sub(r"</p\s*>", "\n", s, flags=re.I)
        s = re.sub(r"<[^>]+>", "", s)
        s = (s.replace("&nbsp;", " ").replace("\xa0", " ")
              .replace("&amp;", "&").replace("&quot;", '"')
              .replace("&#39;", "'").replace("&lt;", "<").replace("&gt;", ">"))
        s = re.sub(r"[ \t\r\f\v]+", " ", s)
        s = re.sub(r"\n{2,}", "\n", s)
        return s.strip()

    # ---------- 成人/伦理三层剔除 ----------
    def _is_adult_name(self, name):
        if not name:
            return False
        for w in _WHITE_WORDS:
            if w in name:
                return False
        for w in _ADULT_WORDS:
            if w in name:
                return True
        return False

    def _is_blocked(self, vod_id, name="", extra=""):
        m = re.search(r'/tspnbd/(\d+)\.html', str(vod_id))
        if m and m.group(1) == "105":
            return True
        return self._is_adult_name(name) or self._is_adult_name(extra)

    # ---------- 工具 ----------
    def _norm_filter(self, key, val):
        if val is None:
            return ""
        v = str(val).strip()
        if not v or v == "全部" or v.startswith("全部"):
            return ""
        if key == "class":
            return _CLASS_NAME_TO_VALUE.get(v, v if re.match(r"^\d+$", v) else "")
        if key == "year":
            return v if re.match(r"^\d{4}$", v) else ""
        if key == "letter":
            return v.upper() if re.match(r"^[A-Za-z]$", v) else ""
        return ""

    def _build_list_url(self, tid, ext, page=1):
        segs = [""] * 12
        segs[0] = str(ext.get("class") or tid)
        segs[4] = ext.get("year", "")
        segs[5] = ext.get("letter", "")
        if page > 1:
            segs[11] = str(page)
        return "%s/tspnbdshow/%s.html" % (
            self.site_url, "-".join(urllib.parse.quote(str(x), safe="") for x in segs))

    def _extract_videos(self, html):
        """严格按 DOM 卡片原序解析，混合属性序（data-src/alt）亦不错乱"""
        videos = []
        if not html:
            return videos
        m = _RE_LIST_AREA.search(html)
        scope = m.group(1) if m else html[:60000]
        seen = set()
        for mm in re.finditer(r'<a\s+href="(/tspnbd/(\d+)\.html)"[^>]*>([\s\S]*?)</a>', scope, re.I | re.S):
            href, vid, body = mm.group(1), mm.group(2), mm.group(3)
            if vid in seen:
                continue
            seen.add(vid)
            mn = _RE_CARD_NAME.search(body)
            mp = re.search(r'data-src="([^"]*)"', body, re.I)
            mp2 = re.search(r'alt="([^"]*)"', body, re.I)
            name = self._clean(mn.group(1)) if mn else ""
            if not name:
                name = self._clean(mp2.group(1)) if mp2 else vid
            pic = mp.group(1) if mp else ""
            if not pic and mp2:
                pic = mp2.group(1)
            if self._is_blocked(href, name):
                continue
            videos.append({
                "vod_id": href,
                "vod_name": name,
                "vod_pic": self._fix_url(pic) or self.default_pic,
                "vod_remarks": "",
            })
        return videos

    def _page_count(self, html):
        m = _RE_PAGER.search(html or "")
        if m:
            try:
                return max(1, int(m.group(2)))
            except Exception:
                pass
        return 1

    def _fkey(self, tid, norm):
        return (str(tid), tuple(sorted(norm.items())))

    def _count_cards(self, html):
        if not html:
            return 0
        m = _RE_LIST_AREA.search(html)
        scope = m.group(1) if m else html[:60000]
        return len(re.findall(r'<div class="ys-name6">', scope))

    def _tail_url(self, tid, norm, pc):
        segs = self._build_list_url(tid, norm, 1).split("/tspnbdshow/")[-1]
        segs = segs.replace(".html", "").split("-")
        segs[11] = str(pc)
        return "%s/tspnbdshow/%s.html" % (self.site_url, "-".join(segs))

    def _tail_count(self, tail_url):
        """现抓尾页真实卡片数（失败绝不缓存，单页限时避免拖慢首次进入）"""
        h = self._fetch(tail_url, timeout=12, retry=0, check_html=True)
        return self._count_cards(h)

    def _fetch_pair(self, url, tail_url):
        """当前页与尾页并发抓取，总耗时约等于单次请求"""
        out = ["", ""]
        def job(i, u):
            try:
                out[i] = self._fetch(u, timeout=10, retry=0)
            except Exception:
                pass
        if not _threading:
            job(0, url)
            job(1, tail_url)
            return out[0], out[1]
        t1 = _threading.Thread(target=job, args=(0, url))
        t2 = _threading.Thread(target=job, args=(1, tail_url))
        t1.daemon = True
        t2.daemon = True
        t1.start()
        t2.start()
        t1.join(10)
        t2.join(10)
        return out[0], out[1]

    def _warm_one(self, tid, norm):
        """后台预热单个筛选组合的 pagecount 与末页零头（独立通道，不干扰前台）"""
        k = self._fkey(tid, norm)
        if k in self._filter_pc or tid == "105" or norm.get("class") == "105":
            return
        try:
            h = self._fetch(self._build_list_url(tid, norm, 1), timeout=8, retry=0)
            pc = self._page_count(h)
            if not h or pc < 1:
                return
            if self._warm_lock:
                with self._warm_lock:
                    self._filter_pc[k] = pc
            else:
                self._filter_pc[k] = pc
            if pc > 1:
                th = self._fetch(self._tail_url(tid, norm, pc), timeout=8, retry=0)
                tn = self._count_cards(th)
                if tn:
                    tkey = (k[0], k[1], pc)
                    if self._warm_lock:
                        with self._warm_lock:
                            self._tail_cache[tkey] = tn
                    else:
                        self._tail_cache[tkey] = tn
        except Exception:
            pass

    def _warm_batch(self, tasks):
        for tid, norm in tasks:
            try:
                self._warm_one(tid, norm)
                time.sleep(0.15)
            except Exception:
                pass

    def _schedule_warm(self, tid, norm):
        """轻量预热：首次进分类预热各筛选组前2项；点选后预热同组相邻项"""
        if not _threading:
            return
        tid = str(tid)
        groups = FILTERS.get(tid, [])
        tasks = []
        if tid not in self._warm_tids:
            self._warm_tids.add(tid)
            tasks.append((tid, {}))
            for g in groups:
                opts = [x.get("v", "") for x in g.get("value", []) if x.get("v", "")]
                for v in opts[:2]:
                    tasks.append((tid, {g["key"]: v}))
        for key, val in norm.items():
            for g in groups:
                if g.get("key") != key:
                    continue
                opts = [x.get("v", "") for x in g.get("value", []) if x.get("v", "")]
                picks = opts[:3]
                if val in opts:
                    idx = opts.index(val)
                    picks = opts[max(0, idx - 1): idx + 3]
                for v in picks:
                    if v != val:
                        ext = dict(norm)
                        ext[key] = v
                        tasks.append((tid, ext))
                break
        uniq = []
        seen = set()
        for t in tasks:
            k = self._fkey(t[0], t[1])
            if k in seen or k in self._filter_pc:
                continue
            seen.add(k)
            uniq.append(t)
            if len(uniq) >= 10:
                break
        if uniq:
            th = _threading.Thread(target=self._warm_batch, args=(uniq,))
            th.daemon = True
            th.start()

    # ---------- 生命周期 ----------
    def homeContent(self, filter=False):
        return {"class": CLASSES, "filters": FILTERS}

    def homeVideoContent(self):
        h = self._fetch(self.site_url + "/")
        return {"list": self._extract_videos(h)}

    def categoryContent(self, tid, pg, filter, extend):
        page = int(pg) if pg else 1
        if isinstance(extend, str):
            try:
                extend = json.loads(extend)
            except Exception:
                extend = {}
        if not isinstance(extend, dict):
            extend = {}
        norm = {}
        for k in ("class", "letter", "year"):
            if k in extend:
                norm[k] = self._norm_filter(k, extend[k])
        tid = str(tid)
        if tid == "105" or norm.get("class") == "105":
            return {"list": [], "page": page, "pagecount": 1, "limit": 27, "total": 0}

        url = self._build_list_url(tid, norm, page)
        self.log("category: %s" % url)
        cache = getattr(self, "_tail_cache", None)
        if cache is None:
            cache = self._tail_cache = {}
        pcmap = getattr(self, "_filter_pc", None)
        if pcmap is None:
            pcmap = self._filter_pc = {}
        k = self._fkey(tid, norm)
        pc_hint = pcmap.get(k)
        tkey_hint = (k[0], k[1], pc_hint) if pc_hint else None
        pre_tail = ""
        # 已预热过页数且末页零头未就绪：当前页与尾页并发抓，一轮返回，切换筛选不转圈
        if page == 1 and pc_hint and pc_hint > 1 and tkey_hint not in cache:
            h, pre_tail = self._fetch_pair(url, self._tail_url(tid, norm, pc_hint))
        else:
            h = self._fetch(url)
        videos = self._extract_videos(h)
        pagecount = self._page_count(h)
        if pagecount < page:
            pagecount = page
        # 有尾页：末页零头按 (分类,筛选,pagecount) 绑定缓存，同条件翻页仅 1 次请求秒开；
        # pagecount 一变即重抓，翻到末页时以本页实抓数校正，实时性不打折
        if pagecount > 1:
            tkey = (k[0], k[1], pagecount)
            if page == pagecount:
                tail_n = len(videos)
                cache[tkey] = tail_n
            elif tkey in cache:
                tail_n = cache[tkey]
            elif pre_tail and pc_hint == pagecount:
                tail_n = self._count_cards(pre_tail)
                if tail_n:
                    cache[tkey] = tail_n
                else:
                    tail_n = self._tail_count(self._tail_url(tid, norm, pagecount))
            else:
                tail_n = self._tail_count(self._tail_url(tid, norm, pagecount))
                if tail_n:
                    cache[tkey] = tail_n
            total = (pagecount - 1) * 27 + tail_n
            pcmap[k] = pagecount
        else:
            total = len(videos)
            pcmap[k] = 1
        self._schedule_warm(tid, norm)
        return {
            "list": videos,
            "page": page,
            "pagecount": pagecount,
            "limit": 27,
            "total": total,
        }

    def searchContent(self, key, quick, pg="1"):
        page = int(pg) if pg else 1
        kw = urllib.parse.quote(key)
        url = "%s/search/%s-------------.html" % (self.site_url, kw)
        if page > 1:
            url = "%s?page=%d" % (url, page)
        h = self._fetch(url)
        videos = self._extract_videos(h)
        return {
            "list": videos, "page": page,
            "pagecount": 1 if videos else 0,
            "limit": 27, "total": len(videos),
        }

    def searchContentPage(self, key, quick, pg="1"):
        return self.searchContent(key, quick, pg)

    def _meta_intro(self, html):
        md = _RE_META_DESC.search(html)
        if not md:
            return ""
        txt = self._clean(md.group(1))
        ix = txt.find("剧情介绍：")
        return txt[ix + 5:].strip() if ix >= 0 else txt

    _SEO_MARKS = ("如果你正在犹豫", "不容错过的作品", "绝对不能错过", "赶紧冲",
                  "<img", "☁。", ":D。", ":-)。", "由杰拉德", "由康博导演")

    def _extract_intro(self, html):
        """取剧情介绍正文：剔除前置SEO营销段与后置网友评论/相关搜索块；无正文回退 meta"""
        i = html.find('<div class="Synopsis-word"')
        if i < 0:
            return self._meta_intro(html)
        j = html.find("相关搜索", i)
        seg = html[i:j if j > i else i + 20000]
        # 网站在正文后塞入带 style 的网友评论块，按首个评论起点截断
        cut = len(seg)
        for cm in re.finditer(
                r'<p\b[^>]*style\s*=|<div\b[^>]*style\s*=[^>]*background|网友评论', seg, re.I):
            cut = cm.start()
            break
        body = seg[:cut]
        body = re.sub(r'^<div class="Synopsis-word"[^>]*>', "", body, flags=re.I)
        body = re.sub(r"<!--[\s\S]*?-->", "", body)
        body = re.sub(r"<(script|style)[\s\S]*?</\1>", "", body, flags=re.I)
        # 首个 <p> 若为 SEO 推荐语（含配图/营销话术），整段剥离，其后才是真剧情
        mp = re.match(r"\s*<p\b[^>]*>([\s\S]*?)</p>\s*(?:</?br\s*/?>\s*)*", body, re.I | re.S)
        if mp and any(k in mp.group(1) for k in self._SEO_MARKS):
            body = body[mp.end():]
        body = re.sub(r"^\s*(?:</?br\s*/?>\s*)+", "", body, flags=re.I)
        # 网站用大段 &nbsp; + 全角空格做段落缩进，还原为分段以贴合浏览器渲染
        body = re.sub(r"(?:&nbsp;|\xa0|　| ){5,}", "\n", body)
        body = re.sub(r"</?p\b[^>]*>|<br\s*/?>|</?br\s*/?>", "\n", body, flags=re.I)
        body = _html.unescape(body)
        lines = [re.sub(r"[ \t\r]+", " ", x).strip() for x in body.split("\n")]
        txt = "\n".join(x for x in lines if x)
        return txt or self._meta_intro(html)

    def detailContent(self, ids):
        if not ids:
            return {"list": []}
        vod_id = str(ids[0])
        url = vod_id if vod_id.startswith("http") else self._fix_url(vod_id)
        h = self._fetch(url)
        if not h:
            return {"list": []}
        if self._is_blocked(vod_id):
            return {"list": []}

        mn = _RE_NAME18.search(h)
        name = self._clean(mn.group(1)) if mn else ""
        if not name:
            return {"list": []}
        msub = _RE_SUB9.search(h) or _RE_YEAR1.search(h)
        sub = self._clean(msub.group(1)) if msub else ""
        mp = _RE_POSTER.search(h)
        pic = self._fix_url(mp.group(1)) if mp else self.default_pic

        info = {}
        md = _RE_DIRECTOR.search(h)
        if md:
            info["导演"] = self._clean(md.group(1)).replace("导演：", "", 1).strip()
        ma = _RE_ACTORS.search(h)
        if ma:
            info["主演"] = self._clean(ma.group(1)).replace("主演：", "", 1).strip()
        styles = {}
        for ms in _RE_STYLE8.finditer(h):
            txt = self._clean(ms.group(1))
            if "：" in txt:
                k, v = txt.split("：", 1)
                styles[k.strip()] = v.strip()
        intro = self._extract_intro(h)
        if self._is_adult_name(name) or self._is_adult_name(styles.get("类型", "")):
            return {"list": []}
        content = INTRO_PREFIX + ("\n" + intro if intro else "")

        # 线路与剧集：按 DOM 原序逐一配对，严禁按线路数字排序
        names = [self._clean(m.group(1)) for m in _RE_LINE_NAME.finditer(h)]
        names = [n for n in names if n.startswith("线路")]
        blocks = _RE_EP_BLOCK.findall(h)
        play_from = []
        play_url = []
        for i, line_name in enumerate(names):
            if i >= len(blocks):
                break
            eps = []
            for me in _RE_EP_A.finditer(blocks[i]):
                href = _html.unescape(me.group(1).replace("&amp;", "&"))
                ep_name = self._clean(me.group(2)) or ("第%d集" % (len(eps) + 1))
                eps.append("%s$%s" % (ep_name, self._fix_url(href)))
            if eps:
                play_from.append(line_name)
                play_url.append("#".join(eps))

        return {"list": [{
            "vod_id": vod_id,
            "vod_name": name,
            "vod_pic": pic,
            "vod_content": content,
            "vod_actor": info.get("主演", ""),
            "vod_director": info.get("导演", ""),
            "vod_type": styles.get("类型", ""),
            "vod_area": styles.get("地区", ""),
            "vod_lang": "",
            "vod_year": "",
            "vod_score": "",
            "vod_sub": sub,
            "vod_remarks": sub,
            "vod_update": sub,
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url),
        }]}

    # ---------- 播放 ----------
    def _extract_player_url(self, html):
        if not html:
            return ""
        m = _RE_PLAYER_AA.search(html)
        if m:
            raw = m.group(1).replace("\\/", "/")
            try:
                d = json.loads(raw)
                u = d.get("url", "")
                if u:
                    return u.replace("\\/", "/")
            except Exception:
                mu = re.search(r'"url"\s*:\s*"([^"]+)"', raw)
                if mu:
                    return mu.group(1).replace("\\/", "/")
        mu = re.search(r'https?://[^"\'\s<>]+\.m3u8[^"\'\s<>]*', html)
        return mu.group(0).replace("\\/", "/") if mu else ""

    def _get_m3u8(self, url, timeout=15):
        """双通道实时现抓 m3u8（零缓存：换源/改清晰度立即跟随）"""
        for fn in (lambda: self.fetch(url, headers={"User-Agent": UA}, timeout=timeout),
                   lambda: self._raw_get(url, {"User-Agent": UA}, timeout)):
            try:
                rsp = fn()
                text = rsp.text if hasattr(rsp, "text") else (
                    rsp if isinstance(rsp, str) else str(rsp))
                if text and "#EXTM3U" in text:
                    return text
            except Exception:
                pass
            time.sleep(0.2)
        return ""

    def _probe_m3u8(self, url, timeout=12):
        """Range 头部探测单层可播清单；无法确定返回 None 由调用方回退"""
        hd = {"User-Agent": UA, "Range": "bytes=0-2047"}
        for fn in (lambda: self.fetch(url, headers=hd, timeout=timeout),
                   lambda: self._raw_get(url, hd, timeout)):
            try:
                rsp = fn()
                text = rsp.text if hasattr(rsp, "text") else (
                    rsp if isinstance(rsp, str) else str(rsp))
                if text and "#EXTM3U" in text:
                    return "#EXT-X-STREAM-INF" not in text
            except Exception:
                pass
        return None

    def _resolve_master(self, url, depth=0):
        """递归跟随 master m3u8（<=3层），按 BANDWIDTH 降序逐流实拉验证"""
        if not url or depth > 3:
            return url
        url = self._fix_url(url)
        text = self._get_m3u8(url)
        if not text or "#EXT-X-STREAM-INF" not in text:
            return url
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        cands = []
        for i, line in enumerate(lines):
            if line.startswith("#EXT-X-STREAM-INF") and i + 1 < len(lines):
                mb = re.search(r"BANDWIDTH=(\d+)", line)
                cands.append((int(mb.group(1)) if mb else 0, lines[i + 1].strip()))
        cands.sort(key=lambda x: x[0], reverse=True)
        for bw, sub in cands:
            sub_url = urllib.parse.urljoin(url, sub)
            final = self._resolve_master(sub_url, depth + 1)
            ok = self._probe_m3u8(final)
            if ok is None:
                ok = bool(self._get_m3u8(final))
            if ok and "#EXT-X-STREAM-INF" not in final:
                return final
        return urllib.parse.urljoin(url, cands[0][1]) if cands else url

    def playerContent(self, flag, id, vipFlags):
        play_page = id if id.startswith("http") else self._fix_url(id)
        h = self._fetch(play_page, check_html=True)
        api_url = self._extract_player_url(h)
        if api_url:
            real = self._resolve_master(api_url)
            return {
                "parse": 0,
                "playUrl": "",
                "url": real,
                "header": {"User-Agent": UA},
            }
        return {"parse": 1, "playUrl": "", "url": play_page,
                "header": {"User-Agent": UA}}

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
