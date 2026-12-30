# coding=utf-8
"""
西瓜影院 (www.bzzdyy.com) TVBox Python 爬虫
====================================================
站点形态: MacCMS + jiandan/stui 模板 HTML 直出
路由: 分类/筛选 /index.php/vod/show/[by/<by>/]id/<tid>[/page/<N>].html
      详情 /index.php/vod/detail/id/<vid>.html
      播放 /index.php/vod/play/id/<vid>/sid/<sid>/nid/<nid>.html
      搜索 /index.php/vod/search/page/<N>/wd/<kw>.html
分类: 电影(20) / 连续剧(37) / 动漫(43) / 综艺(45) / B站(47) / 海外大片(60)
筛选: 逐分类实读站点筛选区：类型(子分类) + 排序(时间/人气/评分)；无地区/年份/语言筛选项，不硬塞。
数量: 分类/筛选/搜索的 total 与 pagecount 均现场读页面；分类页读“共检索到N条结果”和页头 N/M，
      搜索页读页头 N/M 并拉末页按 12 卡/页精算 total；无片量硬编码、无总数缓存，网站更新即同步。
详情: 标题/封面/类型/地区/年份/语言/状态/导演/主演/更新/简介；简介前固定加 INTRO_PREFIX 一字不改。
线路: 严格按详情页 tab (nav-tabs dpplay) 原序和对应 playlist 盒选集原序。
播放: 页面内嵌 player_aaaa，动态读取 /static/js/playerconfig.js 的 parse 前缀；
      对 ps=1 的线路实时请求“解析页 → apiToken → api/resolve.php”拿 m3u8/mp4 直链；
      解析站地址变了会跟随 playerconfig.js 变化，不写死解析域名。
      解析失败时回 parse:1 播放解析页，与网站播放路径一致。
"""
import re
import sys
import json
import time
import base64
import urllib.parse
import html as _html

sys.path.append('..')

try:
    from base.spider import Spider as _BaseSpider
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

            def fetch(self, url, headers=None, **kw):
                timeout = kw.pop('timeout', 20)
                if self._session is None:
                    self._session = _rq.Session()
                    self._session.verify = False
                r = self._session.get(url, headers=headers, timeout=timeout, **kw)
                r.encoding = 'utf-8'
                return r

            def log(self, *a, **kw):
                try:
                    print("[bzzdyy]", *a)
                except Exception:
                    pass
    except Exception:
        class _BaseSpider:
            def __init__(self):
                pass

            def log(self, *a, **kw):
                pass

HOST = "https://www.bzzdyy.com"
# 站点发布页/备用地址池（按当前可用性轮换；探测为真实列表页，永久发布页 xiguadh.com
# 目前只是公告导航页，会自动探测失败并跳过；若它以后恢复影片页会自动入选）
MIRROR_URLS = [
    "https://www.bzzdyy.com",   # 备用地址（当前主站）
    "http://www.bzzdyy.com",
    "http://www.xiguazx.cc",    # 备用地址2（当前 HTTPS 503、HTTP 200）
    "https://www.xiguazx.cc",
    "https://www.xiguadh.com",  # 永久发布页（公告导航页，探测非影片站自动跳过）
    "http://www.xiguadh.com",
]
_SITE_HOSTS = {
    "www.bzzdyy.com", "bzzdyy.com",
    "www.xiguazx.cc", "xiguazx.cc",
    "www.xiguadh.com", "xiguadh.com",
}
NAME = "西瓜影院"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
DEFAULT_PIC = HOST + "/template/jiandan/statics/img/load.gif"

INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"

# 站点顶部主导航原序（6 个可见主类）
CLASSES = [
    ("20", "电影"),
    ("37", "连续剧"),
    ("43", "动漫"),
    ("45", "综艺"),
    ("47", "B站"),
    ("60", "海外大片"),
]

_CLASS_NAMES = dict(CLASSES)

# 主类 -> 站点“按类型”筛选(子分类)原序；逐页实读，只保留页面真实有链接的选项
_ALLOWED_SUBS = {
    "20": ["21", "22", "23", "24", "25", "26", "27", "28", "29", "30", "31", "32", "33", "34", "35", "36"],
    "37": ["38", "39", "40", "41", "42"],
    "43": ["44"],
    "45": ["46"],
    "47": ["48", "49", "50", "51"],
    "60": ["61", "62", "63", "64", "66"],
}
_SUB_TO_BASE = {}
for _b, _arr in _ALLOWED_SUBS.items():
    for _s in _arr:
        _SUB_TO_BASE[_s] = _b

# 站点筛选区逐分类实读：只有“类型”（子分类）与“排序”两组；
# “按剧情/按地区/按年份/按语言”在站点页面为空占位，不暴露不硬塞。
_SORT_VALUES = [{"n": "时间", "v": "time"}, {"n": "人气", "v": "hits"}, {"n": "评分", "v": "score"}]
_TYPE_OPTIONS = {
    "20": [("全部", ""), ("动作片", "21"), ("喜剧片", "22"), ("爱情片", "23"), ("科幻片", "24"),
           ("恐怖片", "25"), ("剧情片", "26"), ("战争片", "27"), ("惊悚片", "28"), ("犯罪片", "29"),
           ("冒险篇", "30"), ("动画片", "31"), ("悬疑片", "32"), ("武侠片", "33"), ("奇幻片", "34"),
           ("纪录片", "35"), ("其他片", "36")],
    "37": [("全部", ""), ("国产剧", "38"), ("港台剧", "39"), ("欧美剧", "40"), ("日韩剧", "41"), ("其他剧", "42")],
    "43": [("全部", ""), ("动漫", "44")],
    "45": [("全部", ""), ("综艺", "46")],
    "47": [("全部", ""), ("番剧（B站）", "48"), ("国创（B站）", "49"), ("电影（B站）", "50"), ("电视剧（B站）", "51")],
    "60": [("全部", ""), ("连续剧", "61"), ("电影", "62"), ("动漫", "63"), ("综艺", "64"), ("纪录片", "66")],
}

_STATIC_FILTERS = {}
for _tid, _opts in _TYPE_OPTIONS.items():
    _STATIC_FILTERS[_tid] = [
        {"key": "type", "name": "类型", "value": [{"n": n, "v": v} for n, v in _opts]},
        {"key": "by", "name": "排序", "value": [dict(x) for x in _SORT_VALUES]},
    ]

_DEFAULT_PARSE_BASE = "https://hls.xiguadh.com/?url="
_SHOW_LIMIT = 12
_SEARCH_LIMIT = 12

_RE_PLAY = re.compile(r'/vod/play/id/(\d+)/sid/(\d+)/nid/(\d+)\.html', re.I)
_RE_DETAIL = re.compile(r'/vod/detail/id/(\d+)\.html', re.I)


def _clean(s):
    if s is None:
        return ""
    s = str(s).replace("\xa0", " ").replace("\u200b", "").replace("\ufeff", "")
    s = _html.unescape(s)
    s = re.sub(r"\s+", " ", s)
    return s.strip()


def _strip_tags(s):
    if s is None:
        return ""
    s = re.sub(r"(?i)<br\s*/?>", "\n", str(s))
    s = re.sub(r"(?i)</p\s*>", "\n", s)
    s = re.sub(r"<[^>]+>", "", s)
    s = _html.unescape(s).replace("\xa0", " ").replace("\u200b", "").replace("\ufeff", "")
    lines = [re.sub(r"[ \t]+", " ", x).strip() for x in s.replace("\r", "\n").split("\n")]
    return "\n".join([x for x in lines if x]).strip()


def _attr(tag, name):
    if not tag:
        return ""
    m = re.search(r'\b' + re.escape(name) + r'\s*=\s*"([^"]*)"', tag, re.I)
    if not m:
        m = re.search(r"\b" + re.escape(name) + r"\s*=\s*'([^']*)'", tag, re.I)
    if not m:
        m = re.search(r'\b' + re.escape(name) + r'\s*=\s*([^\s>]+)', tag, re.I)
    return _clean(_html.unescape(m.group(1))) if m else ""


def _is_site_url(u):
    try:
        host = (urllib.parse.urlparse(str(u or "")).hostname or "").lower()
        return host in _SITE_HOSTS
    except Exception:
        return False


def _replace_origin(u, base):
    try:
        p = urllib.parse.urlparse(str(u or ""))
        b = urllib.parse.urlparse(str(base or HOST))
        return "%s://%s%s%s" % (b.scheme, b.netloc, p.path or "/", ("?" + p.query) if p.query else "")
    except Exception:
        return str(u or "")


def _abs_url(u, base=None):
    u = str(u or "").strip().strip('"\'')
    u = _html.unescape(u).replace("\\/", "/")
    if not u:
        return ""
    if u.startswith("//"):
        return "https:" + u
    if u.startswith("http://") or u.startswith("https://"):
        return u
    b = base or (HOST + "/")
    if not b.endswith("/"):
        b = b + "/"
    if u.startswith("/"):
        pr = urllib.parse.urlparse(b)
        return "%s://%s%s" % (pr.scheme or "https", pr.netloc, u)
    return urllib.parse.urljoin(b, u)


def _extract_json_var(html_text, var_name):
    """从 <script> 中按 JSONDecoder.raw_decode 取完整对象，兼容嵌套 { }。"""
    try:
        m = re.search(r'\bvar\s+' + re.escape(var_name) + r'\s*=\s*', html_text or "")
        if not m:
            m = re.search(r'\b' + re.escape(var_name) + r'\s*=\s*', html_text or "")
        if not m:
            return None
        obj, _ = json.JSONDecoder().raw_decode((html_text or "")[m.end():])
        return obj
    except Exception:
        return None


def _join_names(text):
    text = _clean(text)
    if not text:
        return ""
    if text in ("未知", "未录入", "内详"):
        return text
    parts = [x for x in re.split(r"[\s,，、/]+", text) if x]
    return ", ".join(parts)


class Spider(_BaseSpider):
    def __init__(self):
        try:
            super().__init__()
        except Exception:
            pass
        self._inited = False

    def getName(self):
        return NAME

    def _init_state(self):
        self.site_url = HOST
        self.extend = {}
        self._bzz_sess_obj = None
        self._player_cfg_cache = (0.0, None)
        self._player_cache = {}
        self._home_cache = (0.0, None)
        self._home_warm_started = False
        self._active_base = ""
        self._mirror_checked_at = 0.0
        self._mirror_bad = {}
        self._inited = True

    def init(self, extend=""):
        try:
            self._init_state()
            if extend:
                try:
                    self.extend = json.loads(extend)
                except Exception:
                    self.extend = {}
        except Exception as e:
            self.log("init ERR:", e)

    def destroy(self):
        try:
            if getattr(self, "_bzz_sess_obj", None) is not None:
                try:
                    self._bzz_sess_obj.close()
                except Exception:
                    pass
            self._bzz_sess_obj = None
            self._player_cache = {}
            self._player_cfg_cache = (0.0, None)
        except Exception:
            pass

    def close(self):
        self.destroy()

    def log(self, *a, **kw):
        try:
            print("[bzzdyy]", *a)
        except Exception:
            pass

    def manualVideoCheck(self):
        return False

    def isVideoFormat(self, url):
        try:
            u = str(url or "").strip().lower()
            if u.startswith("http://") or u.startswith("https://"):
                return True
            return (".m3u8" in u or ".m3u" in u or ".mp4" in u or ".flv" in u)
        except Exception:
            return False

    def localProxy(self, param):
        try:
            u = ""
            if isinstance(param, dict):
                u = param.get("url") or param.get("path") or ""
            else:
                q = urllib.parse.parse_qs(str(param or "").lstrip("?"))
                u = (q.get("url") or q.get("path") or [""])[0]
            u = _abs_url(u, self.site_url)
            if not u:
                return [200, "image/jpeg", b"", ""]
            r = self._raw_get(u, timeout=12, tries=2)
            if r is not None and r.status_code == 200 and r.content:
                ctype = r.headers.get("Content-Type") or "image/jpeg"
                return [200, ctype.split(";")[0].strip(), r.content, ""]
        except Exception as e:
            self.log("localProxy ERR:", e)
        return [200, "image/jpeg", b"", ""]

    # ===================== 网络 =====================
    def _ensure(self):
        if not getattr(self, "_inited", False):
            self._init_state()
        if getattr(self, "_bzz_sess_obj", None) is None:
            import requests
            try:
                import urllib3
                urllib3.disable_warnings()
            except Exception:
                pass
            s = requests.Session()
            s.verify = False
            s.headers.update({
                "User-Agent": UA,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            })
            try:
                adapter = requests.adapters.HTTPAdapter(pool_connections=10, pool_maxsize=10, max_retries=0)
                s.mount("https://", adapter)
                s.mount("http://", adapter)
            except Exception:
                pass
            self._bzz_sess_obj = s
        return self._bzz_sess_obj

    def _probe_mirror(self, base, timeout=3.5):
        """快速探测一个镜像是否真的提供影片列表（公告页/404/503 会失败）。"""
        try:
            s = self._ensure()
            url = base.rstrip("/") + "/index.php/vod/show/id/20.html"
            r = s.get(url, headers={"User-Agent": UA, "Referer": base.rstrip("/") + "/"},
                      timeout=timeout, verify=False, allow_redirects=True)
            if r.status_code != 200:
                return False
            t = r.text or ""
            return ("stui-vodlist__thumb" in t) and ("共检索到" in t or "stui-vodlist__box" in t)
        except Exception:
            return False

    def _get_active_base(self):
        """返回当前可用站点 base；首次/过期时按地址池现场快速探测，失败镜像 60s 内跳过。"""
        try:
            now = time.time()
            if self._active_base and (now - self._mirror_checked_at) < 300:
                return self._active_base
            bad = getattr(self, "_mirror_bad", {})
            for base in MIRROR_URLS:
                if now - float(bad.get(base, 0) or 0) < 60:
                    continue
                if self._probe_mirror(base):
                    self._active_base = base
                    self._mirror_checked_at = now
                    self.site_url = base
                    self.log("mirror selected: %s" % base)
                    return base
            # 全部失败：尝试池中第一个（保持请求继续，下次再探测）
            for base in MIRROR_URLS:
                if now - float(bad.get(base, 0) or 0) >= 60:
                    self._active_base = base
                    self._mirror_checked_at = 0.0
                    self.site_url = base
                    return base
            self._mirror_bad = {}
            self._active_base = MIRROR_URLS[0]
            self._mirror_checked_at = 0.0
            self.site_url = MIRROR_URLS[0]
            return self._active_base
        except Exception:
            return self._active_base or HOST

    def _mark_mirror_bad(self, base):
        try:
            self._mirror_bad[base] = time.time()
            if self._active_base == base:
                self._active_base = ""
                self._mirror_checked_at = 0.0
        except Exception:
            pass

    def _raw_get(self, url, timeout=20, tries=4, headers=None):
        url = _abs_url(url, self.site_url)
        site_req = _is_site_url(url)
        for attempt in range(max(1, int(tries))):
            base = ""
            try:
                s = self._ensure()
                h = {"User-Agent": UA}
                if headers:
                    h.update(headers)
                target = url
                if site_req:
                    base = self._get_active_base()
                    target = _replace_origin(url, base)
                    h.setdefault("Referer", base.rstrip("/") + "/")
                r = s.get(target, headers=h, timeout=timeout, verify=False, allow_redirects=True)
                if r.status_code == 200 and r.content:
                    if site_req and base:
                        self.site_url = base
                    return r
                if site_req and base and r.status_code in (403, 429, 500, 502, 503, 504):
                    self._mark_mirror_bad(base)
            except Exception as e:
                if site_req and base:
                    self._mark_mirror_bad(base)
                if attempt >= 2:
                    self.log("_raw_get ERR(%d) %s: %s" % (attempt + 1, url[:100], e))
            time.sleep(0.3 * (attempt + 1))
        return None

    def _get_html(self, url, tries=4, timeout=22, headers=None):
        url = _abs_url(url, self.site_url)
        site_req = _is_site_url(url)
        for attempt in range(max(1, int(tries))):
            base = ""
            target = url
            try:
                s = self._ensure()
                h = {"Referer": self.site_url + "/"}
                if headers:
                    h.update(headers)
                if site_req:
                    base = self._get_active_base()
                    target = _replace_origin(url, base)
                    h["Referer"] = base.rstrip("/") + "/"
                r = s.get(target, headers=h, timeout=timeout, verify=False, allow_redirects=True)
                text = r.text or ""
                if r.status_code == 200 and text:
                    if "搜索时间间隔" in text or "请不要频繁操作" in text:
                        self.log("search flood-control, wait 3.3s retry")
                        time.sleep(3.3)
                        continue
                    if site_req and base:
                        self.site_url = base
                    return text
                if site_req and base and r.status_code in (403, 429, 500, 502, 503, 504):
                    self._mark_mirror_bad(base)
                if r.status_code in (403, 429, 500, 502, 503, 504):
                    time.sleep(0.35 * (attempt + 1))
            except Exception as e:
                if site_req and base:
                    self._mark_mirror_bad(base)
                if attempt >= 2:
                    self.log("_get_html ERR(%d) %s: %s" % (attempt + 1, target[:120], e))
                time.sleep(0.3 * (attempt + 1))
        self.log("_get_html FAIL url=%s" % url[:160])
        return ""

    # ===================== 解析 =====================
    def _parse_total(self, html_text):
        try:
            m = re.search(r'共检索到\s*[“"]([0-9]+)[”"]\s*条结果', html_text or "")
            if m:
                return int(m.group(1))
        except Exception:
            pass
        return None

    def _parse_pagecount(self, html_text):
        try:
            m = re.search(r'<li[^>]*class="[^"]*\bactive num\b[^"]*"[^>]*>\s*<a[^>]*>\s*\d+\s*/\s*(\d+)\s*</a>', html_text or "", re.I)
            if m:
                return int(m.group(1))
            m = re.search(r'<li[^>]*class="[^"]*\bnum\b[^"]*"[^>]*>\s*<a[^>]*>\s*\d+\s*/\s*(\d+)\s*</a>', html_text or "", re.I)
            if m:
                return int(m.group(1))
            # 尾页锚兜底
            m = re.search(r'<a[^>]*href="[^"]*(?:page/|/page/)(\d+)[^"]*"[^>]*>\s*尾页', html_text or "", re.I)
            if m:
                return int(m.group(1))
        except Exception:
            pass
        return None

    def _parse_cards(self, html_text):
        cards = []
        seen = set()
        try:
            for m in re.finditer(
                    r'<a\b([^>]*class\s*=\s*["\'][^"\']*\bstui-vodlist__thumb\b[^"\']*["\'][^>]*)>([\s\S]*?)</a>',
                    html_text or "", re.I):
                attrs = m.group(1)
                body = m.group(2)
                href = _attr(attrs, "href")
                mm = _RE_DETAIL.search(href)
                if not mm:
                    continue
                vid = mm.group(1)
                if vid in seen:
                    continue
                seen.add(vid)
                title = _attr(attrs, "title")
                if not title:
                    # 兜底从卡片标题 h4 取
                    tail = (html_text or "")[m.end():m.end() + 600]
                    tm = re.search(r'<h4[^>]*class="[^"]*\btitle\b[^"]*"[^>]*>([\s\S]*?)</h4>', tail, re.I)
                    if tm:
                        title = _clean(_strip_tags(tm.group(1)))
                if not title:
                    continue
                pic = _attr(attrs, "data-original") or _attr(attrs, "data-src")
                if not pic:
                    im = re.search(r'<img\b[^>]*>', body, re.I)
                    if im:
                        pic = _attr(im.group(0), "data-original") or _attr(im.group(0), "data-src") or _attr(im.group(0), "src")
                if not pic:
                    style = _attr(attrs, "style")
                    bm = re.search(r'url\(\s*["\']?([^"\')]+)["\']?\s*\)', style or "", re.I)
                    if bm:
                        pic = bm.group(1)
                pic = _abs_url(pic, self.site_url)
                if not pic or "load.gif" in pic:
                    pic = DEFAULT_PIC
                remark = ""
                rm = re.search(r'<span[^>]*class="[^"]*\bpic-text\b[^"]*"[^>]*>([\s\S]*?)</span>', body, re.I)
                if rm:
                    remark = _clean(_strip_tags(rm.group(1)))
                cards.append({
                    "vod_id": vid,
                    "vod_name": _clean(title),
                    "vod_pic": pic,
                    "vod_remarks": remark,
                    "vod_subtitle": "",
                })
        except Exception as e:
            self.log("_parse_cards ERR:", e)
        return cards

    # ===================== 契约: 首页 =====================
    def homeContent(self, filter=False):
        """首屏分类/筛选：纯本地静态数据，零网络、零 requests 导入，毫秒返回。
        壳子会把 homeContent+homeVideoContent 一起等首屏，任何同步网络都会拖空分类栏。"""
        try:
            classes = [{"type_id": tid, "type_name": name} for tid, name in CLASSES]
            filters = {}
            for tid, groups in _STATIC_FILTERS.items():
                filters[tid] = [
                    {"key": g["key"], "name": g["name"],
                     "value": [{"n": x["n"], "v": x["v"]} for x in g["value"]]}
                    for g in groups
                ]
            return {"class": classes, "filters": filters}
        except Exception as e:
            self.log("homeContent ERR:", e)
            try:
                return {"class": [{"type_id": tid, "type_name": name} for tid, name in CLASSES], "filters": {}}
            except Exception:
                return {"class": [], "filters": {}}

    def _warm_home_cards(self):
        """后台预热首页卡片；子线程在部分壳子 fetch 非线程安全，失败静默无妨，不影响分类。"""
        try:
            html = self._get_html(self.site_url + "/", tries=2, timeout=8)
            if html:
                cards = self._parse_cards(html)
                if cards:
                    self._home_cache = (time.time(), cards)
                    self.log("homeVideo warm cards=%d" % len(cards))
        except Exception as e:
            self.log("homeVideo warm ERR:", e)

    def homeVideoContent(self):
        """首屏推荐：命中缓存秒回；未命中只起后台预热并立刻返回空 list，绝不阻塞分类栏。"""
        try:
            now = time.time()
            hc = getattr(self, "_home_cache", (0.0, None))
            if hc[1]:
                # 过期也先用旧数据秒回，过期时后台刷新一次
                if now - hc[0] >= 60 and not getattr(self, "_home_warm_started", False):
                    self._home_warm_started = True
                    try:
                        import threading
                        threading.Thread(target=self._warm_home_cards, daemon=True).start()
                    except Exception:
                        self._home_warm_started = False
                return {"list": hc[1]}
            if not getattr(self, "_home_warm_started", False):
                self._home_warm_started = True
                try:
                    import threading
                    threading.Thread(target=self._warm_home_cards, daemon=True).start()
                except Exception:
                    self._home_warm_started = False
            return {"list": []}
        except Exception as e:
            self.log("homeVideoContent ERR:", e)
            return {"list": []}

    # ===================== 契约: 分类/筛选 =====================
    def _category_url(self, tid, by, page):
        if by:
            base = "/index.php/vod/show/by/%s/id/%s" % (by, tid)
        else:
            base = "/index.php/vod/show/id/%s" % tid
        if page and page > 1:
            return self.site_url + base + "/page/%d.html" % page
        return self.site_url + base + ".html"

    def categoryContent(self, tid, pg, filter, extend):
        page = 1
        try:
            page = int(pg or 1)
            if page < 1:
                page = 1
        except Exception:
            page = 1
        tid = _clean(tid)
        ext = extend if isinstance(extend, dict) else {}
        try:
            self._ensure()
            if tid in _SUB_TO_BASE:
                base = _SUB_TO_BASE[tid]
                default_tid = tid
            elif tid in _CLASS_NAMES:
                base = tid
                default_tid = tid
            else:
                self.log("category unknown tid=%s" % tid)
                return {"list": [], "page": page, "pagecount": 1, "limit": _SHOW_LIMIT, "total": 0}

            sel = _clean(ext.get("type") or ext.get("tid") or ext.get("type_id") or "")
            if sel and sel not in _ALLOWED_SUBS.get(base, []) and sel != base:
                sel = ""
            use_tid = sel or default_tid
            if use_tid not in _ALLOWED_SUBS.get(base, []) and use_tid != base:
                use_tid = base

            by = _clean(ext.get("by") or "").lower()
            if by not in ("time", "hits", "score"):
                by = ""

            url = self._category_url(use_tid, by, page)
            html = self._get_html(url, tries=2, timeout=6)
            if not html:
                self.log("category EMPTY tid=%s page=%s url=%s" % (use_tid, page, url[:150]))
                return {"list": [], "page": page, "pagecount": 1, "limit": _SHOW_LIMIT, "total": 0}

            cards = self._parse_cards(html)
            # 列表页头“共检索到N条结果”是站点当前页实时显示值；直接透出，只发 1 个请求，
            # 避免再抓深页末页（实测 show/id/20/page/2334.html 单页 11s）拖垮壳子分类超时。
            total = self._parse_total(html)
            pagecount = self._parse_pagecount(html)
            if total is None:
                total = len(cards) if page == 1 else 0
            if pagecount is None or pagecount < 1:
                pagecount = max(1, (int(total) + _SHOW_LIMIT - 1) // _SHOW_LIMIT) if total else 1
            self.log("category tid=%s by=%s page=%s cards=%d total=%s pagecount=%s url=%s" % (
                use_tid, by or "-", page, len(cards), total, pagecount, url[:150]))
            return {
                "list": cards,
                "page": page,
                "pagecount": int(pagecount),
                "limit": _SHOW_LIMIT,
                "total": int(total),
            }
        except Exception as e:
            self.log("categoryContent ERR:", e)
            return {"list": [], "page": page, "pagecount": 1, "limit": _SHOW_LIMIT, "total": 0}

    # ===================== 契约: 搜索 =====================
    def _search_url(self, kw, page):
        q = urllib.parse.quote(kw, safe="")
        return self.site_url + "/index.php/vod/search/page/%d/wd/%s.html" % (page, q)

    def searchContent(self, key, quick=False, pg="1"):
        page = 1
        try:
            page = int(pg or 1)
            if page < 1:
                page = 1
        except Exception:
            page = 1
        kw = _clean(key)
        try:
            self._ensure()
            if not kw:
                return {"list": [], "page": 1, "pagecount": 1, "limit": _SEARCH_LIMIT, "total": 0}
            url = self._search_url(kw, page)
            html = self._get_html(url, tries=4, timeout=22)
            if not html:
                return {"list": [], "page": page, "pagecount": 1, "limit": _SEARCH_LIMIT, "total": 0}
            cards = self._parse_cards(html)
            pagecount = self._parse_pagecount(html)
            if pagecount is None or pagecount < 1:
                pagecount = 1
            total = len(cards)
            if pagecount > 1:
                try:
                    last_html = self._get_html(self._search_url(kw, pagecount), tries=1, timeout=8)
                    last_cards = self._parse_cards(last_html) if last_html else []
                    total = (pagecount - 1) * _SEARCH_LIMIT + len(last_cards)
                except Exception as e:
                    self.log("search total ERR:", e)
            elif page == 1 and not cards:
                total = 0
            self.log("search kw=%s page=%s cards=%d total=%s pagecount=%s" % (
                kw, page, len(cards), total, pagecount))
            return {
                "list": cards,
                "page": page,
                "pagecount": int(pagecount),
                "limit": _SEARCH_LIMIT,
                "total": int(total),
            }
        except Exception as e:
            self.log("searchContent ERR:", e)
            return {"list": [], "page": page, "pagecount": 1, "limit": _SEARCH_LIMIT, "total": 0}

    def searchContentPage(self, key, quick=False, pg="1"):
        try:
            return self.searchContent(key, quick, pg)
        except Exception as e:
            self.log("searchContentPage ERR:", e)
            try:
                p = int(pg or 1)
            except Exception:
                p = 1
            return {"list": [], "page": p, "pagecount": 1, "limit": _SEARCH_LIMIT, "total": 0}

    # ===================== 契约: 详情 =====================
    def _detail_url(self, vid):
        raw = _clean(vid)
        if not raw:
            return ""
        m = _RE_DETAIL.search(raw) or _RE_PLAY.search(raw)
        if m:
            return self.site_url + "/index.php/vod/detail/id/%s.html" % m.group(1)
        m = re.match(r'^(\d+)$', raw)
        if m:
            return self.site_url + "/index.php/vod/detail/id/%s.html" % m.group(1)
        return ""

    def _parse_detail_lines(self, html_text):
        lines = []
        try:
            # tab 顺序严格按页面 nav-tabs 原序
            tabs = []
            tm = re.search(r'<ul\b[^>]*class\s*=\s*["\'][^"\']*\bnav-tabs\b[^"\']*\bdpplay\b[^"\']*["\'][^>]*>([\s\S]*?)</ul>',
                           html_text or "", re.I)
            if not tm:
                tm = re.search(r'<ul\b[^>]*class\s*=\s*["\'][^"\']*\bdpplay\b[^"\']*["\'][^>]*>([\s\S]*?)</ul>',
                               html_text or "", re.I)
            if tm:
                for am in re.finditer(r'<a\b[^>]*href\s*=\s*["\']#playlist(\d+)["\'][^>]*>([\s\S]*?)</a>',
                                      tm.group(1), re.I):
                    name = _clean(_strip_tags(am.group(2)))
                    if not name:
                        name = "播放%s" % am.group(1)
                    tabs.append((am.group(1), name))

            pane_eps = {}
            for pm in re.finditer(r'<div\b[^>]*id\s*=\s*["\']playlist(\d+)["\'][^>]*>([\s\S]*?)</div>',
                                  html_text or "", re.I):
                sid = pm.group(1)
                body = pm.group(2)
                eps = []
                seen = set()
                for am in re.finditer(r'<a\b([^>]*href\s*=\s*["\']([^"\']*/vod/play/[^"\']+)["\'][^>]*)>([\s\S]*?)</a>',
                                      body, re.I):
                    full = _abs_url(am.group(2), self.site_url).split("#")[0]
                    if not full or full in seen:
                        continue
                    seen.add(full)
                    label = _clean(_strip_tags(am.group(3))) or "第1集"
                    label = label.replace("$", " ").replace("#", " ").strip()
                    eps.append((label, full))
                if eps:
                    pane_eps[sid] = eps

            # 某些页面 tab 可能缺失：按 pane 出现顺序兜底
            if not tabs and pane_eps:
                for i, sid in enumerate(pane_eps.keys()):
                    tabs.append((sid, "播放%d" % (i + 1)))

            for sid, name in tabs:
                eps = pane_eps.get(sid, [])
                if not eps:
                    continue
                lines.append((name, eps))
        except Exception as e:
            self.log("_parse_detail_lines ERR:", e)
        return lines

    def detailContent(self, ids):
        try:
            self._ensure()
            vid = ""
            if isinstance(ids, dict):
                vid = ids.get("vod_id") or ids.get("id") or ""
            elif isinstance(ids, (list, tuple)):
                if ids:
                    first = ids[0]
                    if isinstance(first, dict):
                        vid = first.get("vod_id") or first.get("id") or ""
                    else:
                        vid = first
            else:
                vid = ids
            vid = _clean(vid)
            if not vid:
                return {"list": []}
            m = _RE_DETAIL.search(vid) or _RE_PLAY.search(vid)
            if m:
                vid = m.group(1)
            url = self._detail_url(vid)
            if not url:
                return {"list": []}
            html = self._get_html(url, tries=4, timeout=22)
            if not html:
                return {"list": []}
            if re.search(r'<title>\s*404\b|404\s*Not\s*Found', html, re.I):
                self.log("detail 404 vid=%s" % vid)
                return {"list": []}

            title = ""
            hm = re.search(r'<h1\b[^>]*>([\s\S]*?)</h1>', html, re.I)
            if hm:
                title = _clean(_strip_tags(hm.group(1)))
            if not title:
                return {"list": []}

            pic = ""
            thumb_m = re.search(r'<div\b[^>]*class\s*=\s*["\'][^"\']*\bstui-content__thumb\b[^"\']*["\'][^>]*>([\s\S]*?)</div>',
                                html, re.I)
            if thumb_m:
                img_m = re.search(r'<img\b[^>]*>', thumb_m.group(1), re.I)
                if img_m:
                    tag = img_m.group(0)
                    pic = _attr(tag, "data-original") or _attr(tag, "data-src") or _attr(tag, "src")
            if not pic:
                og = re.search(r'<meta[^>]*property\s*=\s*["\']og:image["\'][^>]*>', html, re.I)
                if og:
                    pic = _attr(og.group(0), "content")
            pic = _abs_url(pic, self.site_url)
            if not pic or "load.gif" in pic:
                pic = DEFAULT_PIC

            fields = {}
            for pm in re.finditer(r'<p\b[^>]*class\s*=\s*["\'][^"\']*\bdata\b[^"\']*["\'][^>]*>([\s\S]*?)</p>', html, re.I):
                txt = _clean(_strip_tags(pm.group(1)))
                if not txt:
                    continue
                if " / " in txt or "/" in txt and ("类型：" in txt or "地区：" in txt):
                    for part in re.split(r'\s*/\s*', txt):
                        mm = re.match(r'^([\u4e00-\u9fff]{2,6})\s*[：:]\s*(.*)$', part.strip())
                        if mm:
                            fields[mm.group(1)] = _clean(mm.group(2))
                else:
                    mm = re.match(r'^([\u4e00-\u9fff]{2,6})\s*[：:]\s*(.*)$', txt)
                    if mm:
                        fields[mm.group(1)] = _clean(mm.group(2))

            desc = ""
            for cls in ("detail-content", "detail-sketch"):
                dm = re.search(r'<span\b[^>]*class\s*=\s*["\'][^"\']*\b' + cls + r'\b[^"\']*["\'][^>]*>([\s\S]*?)</span>',
                               html, re.I)
                if dm:
                    desc = _strip_tags(dm.group(1))
                    if desc:
                        break
            content = INTRO_PREFIX + ("\n" + desc if desc else "")

            lines = self._parse_detail_lines(html)
            play_from = "$$$".join([x[0] for x in lines])
            play_url = "$$$".join(["#".join(["%s$%s" % (ep[0], ep[1]) for ep in x[1]]) for x in lines])

            update = fields.get("更新", "")
            subtitle = ("更新：" + update) if update else ""
            actor = _join_names(fields.get("主演", ""))
            director = _join_names(fields.get("导演", ""))

            item = {
                "vod_id": vid,
                "vod_name": title,
                "vod_pic": pic,
                "vod_content": content,
                "vod_actor": actor,
                "vod_director": director,
                "vod_score": "",
                "vod_remarks": fields.get("状态", ""),
                "vod_play_from": play_from,
                "vod_play_url": play_url,
                "vod_class": fields.get("类型", ""),
                "vod_year": fields.get("年份", ""),
                "vod_area": fields.get("地区", ""),
                "vod_lang": fields.get("语言", ""),
                "vod_subtitle": subtitle,
            }
            self.log("detail vid=%s lines=%d from=%s subtitle=%s" % (vid, len(lines), play_from, subtitle))
            return {"list": [item]}
        except Exception as e:
            self.log("detailContent ERR:", e)
            return {"list": []}

    # ===================== 契约: 播放 =====================
    def _player_list(self):
        now = time.time()
        cache = getattr(self, "_player_cfg_cache", (0.0, None))
        if cache[1] and now - cache[0] < 60:
            return cache[1]
        data = {}
        try:
            r = self._raw_get(self.site_url + "/static/js/playerconfig.js", timeout=12, tries=3,
                              headers={"Referer": self.site_url + "/"})
            text = r.text if r is not None else ""
            m = re.search(r'MacPlayerConfig\s*\.\s*player_list\s*=\s*', text)
            if m:
                obj, _ = json.JSONDecoder().raw_decode(text[m.end():])
                if isinstance(obj, dict):
                    data = obj
            if data:
                self._player_cfg_cache = (now, data)
        except Exception as e:
            self.log("playerconfig ERR:", e)
        return data

    def _resolve_master_m3u8(self, url):
        try:
            if ".m3u8" not in url.lower():
                return url
            r = self._raw_get(url, timeout=8, tries=1, headers={"User-Agent": UA})
            if r is None:
                return url
            txt = r.text or ""
            if "#EXT-X-STREAM-INF" not in txt:
                return url
            best_bw = -1
            best_url = ""
            lines = txt.splitlines()
            for i, line in enumerate(lines):
                if "#EXT-X-STREAM-INF" not in line:
                    continue
                bm = re.search(r'BANDWIDTH\s*=\s*(\d+)', line)
                bw = int(bm.group(1)) if bm else 0
                nxt = ""
                for j in range(i + 1, len(lines)):
                    s = lines[j].strip()
                    if s and not s.startswith("#"):
                        nxt = s
                        break
                if nxt and bw > best_bw:
                    best_bw = bw
                    best_url = _abs_url(nxt, url)
            if best_url:
                return best_url
        except Exception as e:
            self.log("master ERR:", e)
        return url

    def _resolve_parse(self, parse_base, original_url, play_url):
        """调解析站：解析页拿 apiToken -> api/resolve.php -> code 200 url。
        每次现场重新取 token（旧 token 会 403 失效）；404/403 等失败换新 token 重试最多 3 轮。"""
        if not parse_base:
            return "", ""
        last_parse_url = ""
        for attempt in range(3):
            try:
                if parse_base.endswith("=") or parse_base.endswith("/"):
                    parse_url = parse_base + urllib.parse.quote(original_url, safe="")
                elif "?" in parse_base:
                    parse_url = parse_base + urllib.parse.quote(original_url, safe="")
                else:
                    parse_url = parse_base + "?url=" + urllib.parse.quote(original_url, safe="")
                last_parse_url = parse_url
                r = self._raw_get(parse_url, timeout=18, tries=2,
                                  headers={"Referer": play_url or (self.site_url + "/")})
                if r is not None:
                    text = r.text or ""
                    tm = re.search(r'apiToken\s*:\s*["\']([^"\']+)["\']', text)
                    if not tm:
                        tm = re.search(r'apiToken\s*=\s*["\']([^"\']+)["\']', text)
                    if tm:
                        token = tm.group(1)
                        resolve_url = urllib.parse.urljoin(parse_url, "api/resolve.php") + "?token=" + urllib.parse.quote(token, safe="")
                        rr = self._raw_get(resolve_url, timeout=18, tries=2,
                                           headers={"Referer": parse_url})
                        if rr is not None:
                            try:
                                data = rr.json()
                            except Exception:
                                try:
                                    data = json.loads(rr.text or "{}")
                                except Exception:
                                    data = {}
                            if isinstance(data, dict) and int(data.get("code") or 0) == 200:
                                u = _clean(data.get("url") or "")
                                if u:
                                    return u, parse_url
                            self.log("resolve fail try=%d code=%s msg=%s" % (
                                attempt + 1,
                                data.get("code") if isinstance(data, dict) else "?",
                                str(data)[:120]))
                        else:
                            self.log("resolve no response try=%d" % (attempt + 1))
                    else:
                        self.log("parse no token try=%d url=%s len=%d" % (attempt + 1, parse_url[:120], len(text)))
                else:
                    self.log("parse no html try=%d url=%s" % (attempt + 1, parse_url[:120]))
            except Exception as e:
                self.log("resolve ERR try=%d: %s" % (attempt + 1, e))
            if attempt < 2:
                time.sleep(0.65 * (attempt + 1))
        return "", last_parse_url

    def playerContent(self, flag, id, vipFlags=None):
        try:
            self._ensure()
            raw_id = _clean(id)
            m = _RE_PLAY.search(raw_id)
            if not m:
                return {"parse": 1, "playUrl": "", "url": raw_id, "header": {"User-Agent": UA}}
            vid, sid, nid = m.group(1), m.group(2), m.group(3)
            play_url = self.site_url + "/index.php/vod/play/id/%s/sid/%s/nid/%s.html" % (vid, sid, nid)

            # 成功直链短缓存
            now = time.time()
            ck = "p|%s|%s|%s" % (vid, sid, nid)
            cache = getattr(self, "_player_cache", {})
            ent = cache.get(ck)
            if ent and now - ent[0] < 60 and ent[1]:
                return dict(ent[1])

            html = self._get_html(play_url, tries=4, timeout=22)
            if not html:
                return {"parse": 1, "playUrl": "", "url": play_url,
                        "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}
            pj = _extract_json_var(html, "player_aaaa")
            if not isinstance(pj, dict):
                self.log("player no player_aaaa vid=%s sid=%s nid=%s" % (vid, sid, nid))
                return {"parse": 1, "playUrl": "", "url": play_url,
                        "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}

            from_flag = _clean(pj.get("from") or "")
            u = _clean(pj.get("url") or "")
            try:
                enc = int(pj.get("encrypt") or 0)
            except Exception:
                enc = 0
            if enc == 1:
                u = urllib.parse.unquote(u)
            elif enc == 2:
                try:
                    u = base64.b64decode(u + "===").decode("utf-8", "ignore")
                except Exception:
                    pass
            if not u:
                return {"parse": 1, "playUrl": "", "url": play_url,
                        "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}

            plist = self._player_list()
            info = plist.get(from_flag, {}) if isinstance(plist, dict) else {}
            ps = _clean(info.get("ps") or "")
            parse_base = _clean(info.get("parse") or "")
            if not parse_base and (ps == "1" or from_flag not in ("dplayer", "videojs", "iva", "iframe", "link", "swf", "flv")):
                parse_base = _DEFAULT_PARSE_BASE

            direct = ""
            parse_url = ""
            if ps == "1" or parse_base:
                if parse_base:
                    direct, parse_url = self._resolve_parse(parse_base, u, play_url)
            elif re.search(r'\.(m3u8|mp4|flv)(\?|$)', u, re.I):
                direct = u

            if direct:
                direct = _abs_url(direct, self.site_url)
                if ".m3u8" in direct.lower():
                    direct = self._resolve_master_m3u8(direct)
                res = {
                    "parse": 0,
                    "playUrl": "",
                    "url": direct,
                    "header": {"User-Agent": UA},
                }
                self._player_cache[ck] = (now, res)
                self.log("player direct from=%s url=%s" % (from_flag, direct[:140]))
                return dict(res)

            # 解析失败：回站点解析页交壳子 WebView 嗅探（和网站播放路径相同）
            fallback = parse_url or play_url
            self.log("player fallback from=%s ps=%s fallback=%s" % (from_flag, ps, fallback[:140]))
            return {"parse": 1, "playUrl": "", "url": fallback,
                    "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}
        except Exception as e:
            self.log("playerContent ERR:", e)
            try:
                m = _RE_PLAY.search(_clean(id))
                fallback_url = ("https://www.bzzdyy.com/index.php/vod/play/id/%s/sid/%s/nid/%s.html" % (m.group(1), m.group(2), m.group(3))) if m else _clean(id)
            except Exception:
                fallback_url = _clean(id)
            return {"parse": 1, "playUrl": "", "url": fallback_url,
                    "header": {"User-Agent": UA, "Referer": HOST + "/"}}
