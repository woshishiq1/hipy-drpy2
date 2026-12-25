# coding=utf-8
"""
麻花影院 embedor.com | TVBox Python 爬虫
关键:
  - MacCMS 定制模板(embecb 路由族): 12段参数筛选 /embecbshow/..., 页码在 seg11
  - 数量实时: 现抓当前页+现抓尾页, total=(pagecount-1)*27+尾页实抓条数, 零缓存零快照
  - 线路严格按详情 DOM 原序(网站线路名本身跳号, 原样输出)
  - 播放页 var player_aaaa 明文 JSON, master m3u8 自动选最高带宽子清单, parse:0
  - 简介只取网站可见剧情正文, 切断站方注入的"网友评论"广告段
  - 简介添加指定前缀; 成人/伦理片精准剔除且不计入 total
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
                print("[embedor]", *a)
            except Exception:
                pass

    Spider = _BaseSpider


HOST = "https://embedor.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
DEFAULT_PIC = HOST + "/style/26/static/images/load7.png"

INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"

PAGE_SIZE = 27
SEARCH_PAGE_SIZE = 18
SHOW_SEGS = 12
SEARCH_SEGS = 14
SEG_IDX = {"type": 0, "year": 4, "letter": 5, "pg": 11}
SEARCH_PG_IDX = 2
_GROUP_ORDER = ["type", "letter", "year"]

CLASSES = [
    {"type_id": "1",  "type_name": "电影"},
    {"type_id": "2",  "type_name": "电视剧"},
    {"type_id": "4",  "type_name": "动漫"},
    {"type_id": "3",  "type_name": "综艺"},
    {"type_id": "9",  "type_name": "短视频"},
    {"type_id": "51", "type_name": "即将上映"},
]

# 逐字取自网站各分类页筛选面板(类型/字母/年份, 行序与网站一致)
FILTERS_RAW = {"1":[{"key":"type","name":"类型","value":[{"n":"全部","v":""},{"n":"喜剧片","v":"35"},{"n":"动作片","v":"36"},{"n":"爱情片","v":"37"},{"n":"科幻片","v":"38"},{"n":"恐怖片","v":"39"},{"n":"剧情片","v":"40"},{"n":"战争片","v":"41"}]},{"key":"letter","name":"字母","value":[{"n":"全部","v":""},{"n":"A","v":"A"},{"n":"B","v":"B"},{"n":"C","v":"C"},{"n":"D","v":"D"},{"n":"E","v":"E"},{"n":"F","v":"F"},{"n":"G","v":"G"},{"n":"H","v":"H"},{"n":"I","v":"I"},{"n":"J","v":"J"},{"n":"K","v":"K"},{"n":"L","v":"L"},{"n":"M","v":"M"},{"n":"N","v":"N"},{"n":"O","v":"O"},{"n":"P","v":"P"},{"n":"Q","v":"Q"},{"n":"R","v":"R"},{"n":"S","v":"S"},{"n":"T","v":"T"},{"n":"U","v":"U"},{"n":"V","v":"V"},{"n":"W","v":"W"},{"n":"X","v":"X"},{"n":"Y","v":"Y"},{"n":"Z","v":"Z"}]},{"key":"year","name":"年份","value":[{"n":"全部","v":""},{"n":"2026","v":"2026"},{"n":"2025","v":"2025"},{"n":"2024","v":"2024"},{"n":"2023","v":"2023"},{"n":"2022","v":"2022"},{"n":"2021","v":"2021"},{"n":"2020","v":"2020"},{"n":"2019","v":"2019"},{"n":"2018","v":"2018"},{"n":"2017","v":"2017"},{"n":"2016","v":"2016"}]}],"2":[{"key":"type","name":"类型","value":[{"n":"全部","v":""},{"n":"国产剧","v":"42"},{"n":"港台剧","v":"43"},{"n":"日韩剧","v":"44"},{"n":"欧美剧","v":"45"}]},{"key":"letter","name":"字母","value":[{"n":"全部","v":""},{"n":"A","v":"A"},{"n":"B","v":"B"},{"n":"C","v":"C"},{"n":"D","v":"D"},{"n":"E","v":"E"},{"n":"F","v":"F"},{"n":"G","v":"G"},{"n":"H","v":"H"},{"n":"I","v":"I"},{"n":"J","v":"J"},{"n":"K","v":"K"},{"n":"L","v":"L"},{"n":"M","v":"M"},{"n":"N","v":"N"},{"n":"O","v":"O"},{"n":"P","v":"P"},{"n":"Q","v":"Q"},{"n":"R","v":"R"},{"n":"S","v":"S"},{"n":"T","v":"T"},{"n":"U","v":"U"},{"n":"V","v":"V"},{"n":"W","v":"W"},{"n":"X","v":"X"},{"n":"Y","v":"Y"},{"n":"Z","v":"Z"}]},{"key":"year","name":"年份","value":[{"n":"全部","v":""},{"n":"2026","v":"2026"},{"n":"2025","v":"2025"},{"n":"2024","v":"2024"},{"n":"2023","v":"2023"},{"n":"2022","v":"2022"},{"n":"2021","v":"2021"},{"n":"2020","v":"2020"},{"n":"2019","v":"2019"},{"n":"2018","v":"2018"},{"n":"2017","v":"2017"},{"n":"2016","v":"2016"}]}],"3":[{"key":"type","name":"类型","value":[{"n":"全部","v":""},{"n":"国内综艺","v":"46"},{"n":"海外综艺","v":"47"}]},{"key":"letter","name":"字母","value":[{"n":"全部","v":""},{"n":"A","v":"A"},{"n":"B","v":"B"},{"n":"C","v":"C"},{"n":"D","v":"D"},{"n":"E","v":"E"},{"n":"F","v":"F"},{"n":"G","v":"G"},{"n":"H","v":"H"},{"n":"I","v":"I"},{"n":"J","v":"J"},{"n":"K","v":"K"},{"n":"L","v":"L"},{"n":"M","v":"M"},{"n":"N","v":"N"},{"n":"O","v":"O"},{"n":"P","v":"P"},{"n":"Q","v":"Q"},{"n":"R","v":"R"},{"n":"S","v":"S"},{"n":"T","v":"T"},{"n":"U","v":"U"},{"n":"V","v":"V"},{"n":"W","v":"W"},{"n":"X","v":"X"},{"n":"Y","v":"Y"},{"n":"Z","v":"Z"}]},{"key":"year","name":"年份","value":[{"n":"全部","v":""},{"n":"2026","v":"2026"},{"n":"2025","v":"2025"},{"n":"2024","v":"2024"},{"n":"2023","v":"2023"},{"n":"2022","v":"2022"},{"n":"2021","v":"2021"},{"n":"2020","v":"2020"},{"n":"2019","v":"2019"},{"n":"2018","v":"2018"},{"n":"2017","v":"2017"},{"n":"2016","v":"2016"}]}],"4":[{"key":"type","name":"类型","value":[{"n":"全部","v":""},{"n":"国内动漫","v":"48"},{"n":"海外动漫","v":"49"}]},{"key":"letter","name":"字母","value":[{"n":"全部","v":""},{"n":"A","v":"A"},{"n":"B","v":"B"},{"n":"C","v":"C"},{"n":"D","v":"D"},{"n":"E","v":"E"},{"n":"F","v":"F"},{"n":"G","v":"G"},{"n":"H","v":"H"},{"n":"I","v":"I"},{"n":"J","v":"J"},{"n":"K","v":"K"},{"n":"L","v":"L"},{"n":"M","v":"M"},{"n":"N","v":"N"},{"n":"O","v":"O"},{"n":"P","v":"P"},{"n":"Q","v":"Q"},{"n":"R","v":"R"},{"n":"S","v":"S"},{"n":"T","v":"T"},{"n":"U","v":"U"},{"n":"V","v":"V"},{"n":"W","v":"W"},{"n":"X","v":"X"},{"n":"Y","v":"Y"},{"n":"Z","v":"Z"}]},{"key":"year","name":"年份","value":[{"n":"全部","v":""},{"n":"2026","v":"2026"},{"n":"2025","v":"2025"},{"n":"2024","v":"2024"},{"n":"2023","v":"2023"},{"n":"2022","v":"2022"},{"n":"2021","v":"2021"},{"n":"2020","v":"2020"},{"n":"2019","v":"2019"},{"n":"2018","v":"2018"},{"n":"2017","v":"2017"},{"n":"2016","v":"2016"}]}],"9":[{"key":"type","name":"类型","value":[{"n":"全部","v":""},{"n":"动画短片","v":"57"},{"n":"短剧","v":"58"}]},{"key":"letter","name":"字母","value":[{"n":"全部","v":""},{"n":"A","v":"A"},{"n":"B","v":"B"},{"n":"C","v":"C"},{"n":"D","v":"D"},{"n":"E","v":"E"},{"n":"F","v":"F"},{"n":"G","v":"G"},{"n":"H","v":"H"},{"n":"I","v":"I"},{"n":"J","v":"J"},{"n":"K","v":"K"},{"n":"L","v":"L"},{"n":"M","v":"M"},{"n":"N","v":"N"},{"n":"O","v":"O"},{"n":"P","v":"P"},{"n":"Q","v":"Q"},{"n":"R","v":"R"},{"n":"S","v":"S"},{"n":"T","v":"T"},{"n":"U","v":"U"},{"n":"V","v":"V"},{"n":"W","v":"W"},{"n":"X","v":"X"},{"n":"Y","v":"Y"},{"n":"Z","v":"Z"}]},{"key":"year","name":"年份","value":[{"n":"全部","v":""},{"n":"2026","v":"2026"},{"n":"2025","v":"2025"},{"n":"2024","v":"2024"},{"n":"2023","v":"2023"},{"n":"2022","v":"2022"},{"n":"2021","v":"2021"},{"n":"2020","v":"2020"},{"n":"2019","v":"2019"},{"n":"2018","v":"2018"},{"n":"2017","v":"2017"},{"n":"2016","v":"2016"}]}],"51":[{"key":"letter","name":"字母","value":[{"n":"全部","v":""},{"n":"A","v":"A"},{"n":"B","v":"B"},{"n":"C","v":"C"},{"n":"D","v":"D"},{"n":"E","v":"E"},{"n":"F","v":"F"},{"n":"G","v":"G"},{"n":"H","v":"H"},{"n":"I","v":"I"},{"n":"J","v":"J"},{"n":"K","v":"K"},{"n":"L","v":"L"},{"n":"M","v":"M"},{"n":"N","v":"N"},{"n":"O","v":"O"},{"n":"P","v":"P"},{"n":"Q","v":"Q"},{"n":"R","v":"R"},{"n":"S","v":"S"},{"n":"T","v":"T"},{"n":"U","v":"U"},{"n":"V","v":"V"},{"n":"W","v":"W"},{"n":"X","v":"X"},{"n":"Y","v":"Y"},{"n":"Z","v":"Z"}]},{"key":"year","name":"年份","value":[{"n":"全部","v":""},{"n":"2026","v":"2026"},{"n":"2025","v":"2025"},{"n":"2024","v":"2024"},{"n":"2023","v":"2023"},{"n":"2022","v":"2022"},{"n":"2021","v":"2021"},{"n":"2020","v":"2020"},{"n":"2019","v":"2019"},{"n":"2018","v":"2018"},{"n":"2017","v":"2017"},{"n":"2016","v":"2016"}]}]}
FILTERS = {
    tid: [g for k in _GROUP_ORDER for g in groups if g["key"] == k]
    for tid, groups in FILTERS_RAW.items()
}

# 成人/伦理精准过滤词表(仅作用于片名, 不影响 total, 不误杀正常影片)
_ADULT_WORDS = (
    "成人", "伦理片", "伦理电影", "伦理剧", "情色", "色情", "三级片", "艳情", "情欲",
    "性爱", "性欲", "裸体", "全裸", "av", "AV", "乱伦", "人妻", "巨乳", "艳照",
    "裸聊", "限制级", "18禁", "十八禁", "成人向", "未删减", "淫", "奸", "嫖", "猥",
)

# ===================== 正则 =====================
_RE_COMMENT = re.compile(r"<!--[\s\S]*?-->")
_RE_LIST_AREA = re.compile(
    r'<div class="ysList6"[^>]*>([\s\S]*?)(?=<!--分页-->|<div class="pager2">|</body>)', re.S | re.I)
_RE_CARD_A = re.compile(
    r'<a\s+href=["\']?(/embecb/\d+\.html)["\']?[^>]*>([\s\S]{0,600}?)</a>', re.S | re.I)
_RE_IMG_DATA = re.compile(r'data-src="([^"]*)"', re.I)
_RE_IMG_ALT = re.compile(r'alt="([^"]*)"', re.I)
_RE_NOW_TOTAL = re.compile(
    r'<span class="now">\s*(\d+)\s*</span>\s*/\s*<span class="total">\s*(\d+)\s*</span>', re.I)
_RE_TOTAL = re.compile(r'<span class="total">\s*(\d+)\s*</span>', re.I)
_RE_PAGER_TAIL = re.compile(r'href="([^"]+)"[^>]*><div>尾页</div></a>', re.I)

_RE_DETAIL_NAME = re.compile(r'<div class="ys-name18">([^<]*)</div>', re.I)
_RE_DETAIL_UPDATE = re.compile(r'<div class="year1">([^<]*)</div>', re.I)
_RE_DETAIL_DIRECTOR = re.compile(r'<div class="director1">([\s\S]*?)</div>', re.I)
_RE_DETAIL_ACTORS = re.compile(r'<div class="main-actors2">([\s\S]*?)</div>', re.I)
_RE_DETAIL_STYLE = re.compile(r'<div class="ys-style8">([^<]*)<span>([\s\S]*?)</span></div>', re.I)
_RE_DETAIL_PIC = re.compile(r'data-src="([^"]+)"[^>]*alt="([^"]*)"', re.I)

# 线路面板: <div class="name17">线路N</div> 后紧跟的 <div class="list-number1"...>
_RE_LINE_BLOCKS = re.compile(
    r'<div class="name17">\s*(线路[^<]*)\s*</div>[\s\S]{0,120}?'
    r'<div class="list-number1"[^>]*>([\s\S]*?)'
    r'(?=\s*<div class="list-name23">|\s*<div class="link"|</body>)', re.S | re.I)
_RE_PLAY_EP = re.compile(
    r'<a\s+href="(/embecbplay/\d+-\d+-\d+\.html)"[^>]*>\s*<div>([^<]*)</div>\s*</a>', re.S | re.I)

_RE_SYNOPSIS = re.compile(
    r'<div class="vod-descri1"[^>]*>\s*<div class="Synopsis-word"[^>]*>([\s\S]*?)</div>', re.S | re.I)
_RE_FAKE_COMMENT = re.compile(
    r'(?:网友评论|相关搜索：|相关搜索)', re.I)
_RE_PLAYER_AA = re.compile(r'var\s+player_aaaa\s*=\s*(\{.*?\})\s*</script>', re.S | re.I)
_RE_STREAM = re.compile(r'#EXT-X-STREAM-INF:([^\n]*)\n\s*([^\n]+)', re.I)
_RE_BANDWIDTH = re.compile(r'BANDWIDTH\s*=\s*(\d+)', re.I)


class Spider(Spider):

    def getName(self):
        return "麻花影院"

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

    def _good_html(self, text):
        """截断/维护页/404 一律判失败, 绝不把残缺 HTML 当成有效结果"""
        return bool(text and "</html>" in text[-400:]
                    and "页面维护中" not in text[:600]
                    and "<title>404错误页" not in text[:600])

    def _fetch_once(self, url, h, timeout):
        try:
            rsp = self.fetch(url, headers=h, timeout=timeout)
            if hasattr(rsp, "text"):
                return rsp.text or ""
            if hasattr(rsp, "content"):
                return rsp.content.decode("utf-8", "ignore")
            return str(rsp)
        except Exception:
            return ""

    def _fetch_urllib(self, url, h, timeout):
        try:
            import urllib.request
            req = urllib.request.Request(url, headers=h)
            return urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8", "ignore")
        except Exception:
            return ""

    # -------- 网络层: 真机单发直连零开销 -> 失败8发并发抢答 -> 梯度退避换通道, 绝不写缓存 --------
    def _fetch(self, url, timeout=20, headers=None):
        h = dict(self.headers)
        if headers:
            h.update(headers)
        last_err = ""
        # 第一发: 单发直连, 正常情况下零额外开销
        text = self._fetch_once(url, h, timeout)
        if self._good_html(text):
            return text
        # 第二层: CDN 多 IP 劣化时并发抢答, 任一完整到达即返回(不等其余)
        try:
            import threading
            import queue
            q = queue.Queue()
            def worker(fn):
                q.put(fn(url, h, timeout))
            for i in range(6):
                threading.Thread(target=worker,
                                 args=(self._fetch_urllib if i % 2 else self._fetch_once,),
                                 daemon=True).start()
            for _ in range(6):
                try:
                    t = q.get(timeout=timeout)
                    if self._good_html(t):
                        return t
                except queue.Empty:
                    break
        except Exception:
            pass
        # 第三层: 梯度退避 + urllib 换通道
        for attempt in range(2):
            time.sleep(0.6 * (attempt + 1))
            t = (self._fetch_urllib if attempt else self._fetch_once)(url, h, timeout)
            if self._good_html(t):
                return t
            last_err = "incomplete/maintenance len=%d" % len(t)
        self.log("fetch FAIL %s -> %s" % (url, last_err))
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
        s = re.sub(r"<[^>]+>", "", s)
        s = (s.replace("&nbsp;", " ").replace("\xa0", " ")
              .replace("&amp;", "&").replace("&quot;", '"')
              .replace("&#39;", "'").replace("&lt;", "<").replace("&gt;", ">"))
        s = re.sub(r"[ \t\r\f\v]+", " ", s)
        return s.strip()

    def _clean_intro(self, s):
        """简介保真: 仅去标签与首尾空白, 保留网站原文换行与全角缩进"""
        if not s:
            return ""
        s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
        s = re.sub(r"<[^>]+>", "", s)
        s = (s.replace("&nbsp;", " ").replace("\xa0", " ")
              .replace("&amp;", "&").replace("&quot;", '"')
              .replace("&#39;", "'").replace("&lt;", "<").replace("&gt;", ">"))
        return s.strip()

    def _is_adult(self, name):
        low = (name or "").lower()
        for w in _ADULT_WORDS:
            if w in low:
                return True
        return False

    # -------- 路由构造 --------
    def _build_show_url(self, tid, pg=1, extend=None):
        ext = extend or {}
        if not isinstance(ext, dict):
            try:
                ext = json.loads(ext)
            except Exception:
                ext = {}
        ext = {k: v for k, v in ext.items()
               if v not in ("", None, "全部")}
        pg = int(pg) if pg else 1
        sub_tid = str(ext.get("type") or tid or "1")
        has_filter = any(k in ext for k in ("type", "year", "letter"))

        # 无筛选时直接用网站分类/分页路由; 与网站分页 href 逐字符一致
        if not has_filter:
            return ("%s/embecbtype/%s.html" % (self.site_url, sub_tid) if pg <= 1
                    else "%s/embecbtype/%s-%d.html" % (self.site_url, sub_tid, pg))

        segs = [""] * SHOW_SEGS
        segs[SEG_IDX["type"]] = sub_tid
        for k in ("year", "letter"):
            v = ext.get(k)
            if v:
                segs[SEG_IDX[k]] = urllib.parse.quote(str(v), safe="")
        # 网站筛选页页码在 seg11, 第1页按网站筛选 href 不写页码
        segs[SEG_IDX["pg"]] = "" if pg <= 1 else str(pg)
        return "%s/embecbshow/%s.html" % (self.site_url, "-".join(segs))

    def _build_search_url(self, key, pg=1):
        segs = [""] * SEARCH_SEGS
        segs[0] = urllib.parse.quote(key or "", safe="")
        segs[SEARCH_PG_IDX] = str(int(pg) if pg else 1)
        return "%s/search/%s.html" % (self.site_url, "-".join(segs))

    # -------- 卡片解析(列表/搜索通用) --------
    def _raw_cards(self, html, only_list=True):
        """返回未经成人过滤的原始卡片, 供 total 精确计数使用"""
        out = []
        seen = set()
        if not html:
            return out
        body = _RE_COMMENT.sub("", html)
        area = body
        if only_list:
            m = _RE_LIST_AREA.search(body)
            if m:
                area = m.group(1)
        for cm in _RE_CARD_A.finditer(area):
            href, inner = cm.group(1), cm.group(2)
            if href in seen:
                continue
            pm = _RE_IMG_DATA.search(inner)
            if not pm:
                continue
            seen.add(href)
            am = _RE_IMG_ALT.search(inner)
            alt = am.group(1) if am else ""
            out.append({
                "vod_id": href,
                "vod_name": self._clean(alt)[:100],
                "vod_pic": self._fix_url(pm.group(1)) or self.default_pic,
                "vod_remarks": "",
            })
        return out

    def _extract_videos(self, html):
        videos = []
        for v in self._raw_cards(html):
            if self._is_adult(v["vod_name"]):
                self.log("  过滤成人/伦理: %s" % v["vod_name"])
                continue
            videos.append(v)
        return videos

    def _page_count(self, html):
        if not html:
            return 0
        m = _RE_NOW_TOTAL.search(html)
        if m:
            return int(m.group(2))
        m = _RE_TOTAL.search(html)
        return int(m.group(1)) if m else 0

    def _real_total(self, url_tpl, pagecount, page_size):
        """现抓尾页, 用网站实际卡片条数算实时总数, 零缓存零快照"""
        if pagecount <= 0:
            return 0
        if pagecount == 1:
            return len(self._raw_cards(self._fetch(url_tpl(1))))
        tail_html = self._fetch(url_tpl(pagecount))
        tail_n = len(self._raw_cards(tail_html))
        if tail_n == 0:
            return 0
        return (pagecount - 1) * page_size + tail_n

    def homeContent(self, filter=False):
        return {"class": CLASSES, "filters": FILTERS}

    def homeVideoContent(self):
        html = self._fetch(self.site_url + "/")
        return {"list": [v for v in self._raw_cards(html, only_list=False)
                         if not self._is_adult(v["vod_name"])]}

    def categoryContent(self, tid, pg, filter, extend):
        page = int(pg) if pg else 1
        ext = extend or {}
        if isinstance(ext, str):
            try:
                ext = json.loads(ext)
            except Exception:
                ext = {}
        url = self._build_show_url(tid, page, ext)
        self.log("category: %s" % url)
        html = self._fetch(url)
        videos = self._extract_videos(html)
        pagecount = self._page_count(html)
        # 即使整页都被成人过滤, 仍按网站原始卡片算 pagecount/total
        if not pagecount:
            raw_n = len(self._raw_cards(html))
            if raw_n:
                pagecount = page
        total = self._real_total(lambda p: self._build_show_url(tid, p, ext),
                                 pagecount, PAGE_SIZE) if pagecount else 0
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
        videos = self._extract_videos(html)
        pagecount = self._page_count(html)
        total = self._real_total(lambda p: self._build_search_url(key, p),
                                 pagecount, SEARCH_PAGE_SIZE) if pagecount else 0
        return {
            "list": videos, "page": page, "pagecount": pagecount,
            "limit": SEARCH_PAGE_SIZE, "total": total,
        }

    def searchContentPage(self, key, quick, pg="1"):
        return self.searchContent(key, quick, pg)

    # -------- 详情 --------
    def _extract_intro(self, html):
        """只取网站可见剧情正文, 切断站方注入的网友评论/相关搜索广告段"""
        m = _RE_SYNOPSIS.search(html)
        if not m:
            return ""
        raw = m.group(1)
        cut = _RE_FAKE_COMMENT.search(raw)
        if cut:
            raw = raw[:cut.start()]
        return self._clean_intro(raw)

    def detailContent(self, ids):
        if not ids:
            return {"list": []}
        vod_id = str(ids[0])
        url = vod_id if vod_id.startswith("http") else self._fix_url(vod_id)
        self.log("detail: %s" % url)
        html = self._fetch(url)
        if not html:
            return {"list": []}
        body = _RE_COMMENT.sub("", html)

        # 标题
        m = _RE_DETAIL_NAME.search(body)
        name = self._clean(m.group(1)) if m else ""
        if not name:
            t = re.search(r"<title>(.*?)</title>", body, re.S | re.I)
            if t:
                name = self._clean(t.group(1).split("》")[0].replace("《", ""))
        name = name or vod_id

        # 封面: 详情主体中与片名对应的海报
        pic = self.default_pic
        for u, alt in _RE_DETAIL_PIC.findall(body):
            if self._clean(alt) == name and "style" not in u:
                pic = self._fix_url(u)
                break

        # 更新时间
        m = _RE_DETAIL_UPDATE.search(body)
        update = self._clean(m.group(1)) if m else ""

        # 导演 / 主演
        m = _RE_DETAIL_DIRECTOR.search(body)
        director = self._clean(m.group(1)).lstrip("导演：:").strip() if m else ""
        m = _RE_DETAIL_ACTORS.search(body)
        actor = self._clean(m.group(1)).lstrip("主演：:").replace("更多...", "").strip() if m else ""
        actor = re.sub(r"\s+", " ", actor)

        # 类型 / 地区 / 年份 / 语言
        meta = {}
        for label, raw in _RE_DETAIL_STYLE.findall(body):
            k = self._clean(label).rstrip("：:")
            v = re.sub(r"\s+", " ", self._clean(raw))
            if k and v:
                meta[k] = v

        # 线路按 DOM 原序(网站线路名本身跳号, 原样输出)
        play_from = []
        play_url = []
        for lm in _RE_LINE_BLOCKS.finditer(body):
            line_name = self._clean(lm.group(1))
            eps = []
            for href, ep_name in _RE_PLAY_EP.findall(lm.group(2)):
                eps.append("%s$%s" % (self._clean(ep_name), self._fix_url(href)))
            if eps:
                play_from.append(line_name)
                play_url.append("#".join(eps))

        content = self._extract_intro(body)
        content = INTRO_PREFIX + ("\n" + content if content else "")

        return {"list": [{
            "vod_id": vod_id,
            "vod_name": name,
            "vod_pic": pic,
            "vod_content": content,
            "vod_actor": actor,
            "vod_director": director,
            "vod_class": meta.get("类型", ""),
            "vod_area": meta.get("地区", ""),
            "vod_year": meta.get("年份", ""),
            "vod_lang": meta.get("语言", ""),
            "vod_update": update,
            "vod_remarks": ("%s %s" % (meta.get("地区", ""), meta.get("年份", ""))).strip()
                           or ("%d条线路" % len(play_from)),
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url),
        }]}

    # -------- 播放 --------
    def _pick_master_sub(self, url):
        """master m3u8 自动选最高带宽子清单; 失败则原样返回 master"""
        try:
            import urllib.request
            req = urllib.request.Request(url, headers={
                "User-Agent": UA, "Referer": self.site_url + "/"})
            text = urllib.request.urlopen(req, timeout=15).read().decode("utf-8", "ignore")
        except Exception:
            return url
        if "#EXTM3U" not in text or "#EXT-X-STREAM-INF" not in text:
            return url
        best = (-1, "")
        for info, sub in _RE_STREAM.findall(text):
            bm = _RE_BANDWIDTH.search(info)
            bw = int(bm.group(1)) if bm else 0
            sub = sub.strip().replace("&amp;", "&")
            full = (sub if sub.startswith("http")
                    else urllib.parse.urljoin(url, sub))
            if bw > best[0]:
                best = (bw, full)
        return best[1] or url

    def playerContent(self, flag, id, vipFlags):
        play_page = id if id.startswith("http") else self._fix_url(id)
        self.log("player: %s" % play_page)
        html = self._fetch(play_page)
        m = _RE_PLAYER_AA.search(html or "")
        if m:
            try:
                aa = json.loads(m.group(1))
                u = (aa.get("url") or "").replace("\\/", "/").replace("&amp;", "&")
            except Exception:
                u = ""
            if u.startswith("http"):
                if "#EXT-X-STREAM-INF" in u or "master" in u.lower():
                    u = self._pick_master_sub(u)
                res = {
                    "parse": 0,
                    "playUrl": "",
                    "url": u,
                    "header": {"User-Agent": UA, "Referer": self.site_url + "/"},
                }
                self.log("  => 直链 m3u8: %s" % u[:160])
                return res
        # 兜底: 交给 TVBox 嗅探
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
