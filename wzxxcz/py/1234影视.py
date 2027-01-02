# coding=utf-8
"""
1234影视 m.aotanajeans.com | TVBox Python 爬虫 
关键:
  - MACCMS V10 移动端模板: /html/{tid}.html 分类, /htmlshow/{tid}-----------.html 筛选
    /htmlsearch/...-------------.html 搜索与条件跳转, /vod/{id}.html 详情
    /paly/{id}-{sid}-{nid}.html 播放
  - 筛选面板与分页 100% 从当页 HTML 现抓真实链接解析, 不硬编码段位/总数/快照
  - 线路名与分集按网站页面出现顺序原样输出, 播放直出真实 m3u8 (parse:0)
  - 简介添加指定前缀
  - 成人/伦理三层剔除(强成人词精确黑名单 + 白名单防误杀, 不误伤纪录片等正常片)
"""
import re
import sys
import json
import time
import threading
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
                print("[aotanajeans]", *a)
            except Exception:
                pass

    Spider = _BaseSpider


try:
    import requests as _REQ
except ImportError:
    _REQ = None
try:
    import urllib.request as _URLIB
    import ssl as _SSL
except ImportError:
    _URLIB = None
    _SSL = None

HOST = "https://m.aotanajeans.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
UA_MOBILE = ("Mozilla/5.0 (Linux; Android 12; Pixel 6) AppleWebKit/537.36 "
             "(KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36")
DEFAULT_PIC = HOST + "/statics/img/load.gif"

INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"

# 分类兜底(homeContent 现抓首页导航覆盖, 网站增删分类即时跟随)
CLASSES = [
    {"type_id": "1", "type_name": "电影"},
    {"type_id": "2", "type_name": "电视剧"},
    {"type_id": "3", "type_name": "综艺"},
    {"type_id": "4", "type_name": "动漫"},
    {"type_id": "26", "type_name": "短剧"},
]

# 成人/伦理精确剔除 + 白名单防误杀
_ADULT_WORDS = (
    "情色", "色情", "三级片", "艳情", "情欲", "性爱", "性欲", "裸体", "全裸",
    "乱伦", "人妻", "巨乳", "艳照", "裸聊", "限制级", "18禁", "十八禁",
    "成人电影", "成人视频", "成人动画", "成人向", "伦理片", "伦理电影",
    "伦理剧", "不伦", "作爱", "做爱", "射精", "嫖娼", "妓女", "娼妓",
    "春药", "性交易", "AV女优", "未删减版",
)
_WHITE_WORDS = (
    "成长记", "成人礼", "伦理学", "青春期", "性教育", "纪录片", "妓疗师",
)

# ===================== 正则 =====================
_RE_NAV = re.compile(
    r'<a[^>]*href=["\'](?:/html/(\d+)\.html|' + re.escape(HOST) + r'/html/(\d+)\.html)["\'][^>]*>([^<]*)</a>',
    re.I)
_RE_VOD_BLOCK = re.compile(r'<li[^>]*>([\s\S]*?)</li>', re.I)
_RE_VOD_HREF = re.compile(r'<a[^>]*href=["\']([^"\']*?/vod/(\d+)\.html)["\'][^>]*>', re.I)
_RE_VOD_TITLE = re.compile(r'title=["\']([^"\']+)["\']', re.I)
_RE_H4 = re.compile(r'<h[234][^>]*>([\s\S]*?)</h[234]>', re.I)
_RE_PALY_HREF = re.compile(r'<a[^>]*href=["\']([^"\']*?/paly/(\d+)-(\d+)-(\d+)\.html)["\'][^>]*>([\s\S]*?)</a>', re.I)
_RE_PALY_ANY = re.compile(r'/paly/(\d+)-(\d+)-(\d+)\.html', re.I)
# 站点懒加载写法不固定: 真实海报可能落在 img/div/a 的任意 data-* 或 CSS background 中
# 因此不限定 <img> 标签, 按属性优先级在整个卡片 HTML 内现扫
_IMG_ATTRS = (
    "data-original", "data-src", "data-echo", "data-lazy-src", "data-lazy",
    "lay-src", "data-url", "data-img", "data-pic", "data-bg",
    "data-background", "data-thumb", "original", "src", "_src", "data-file",
)
_RE_IMG_ATTR = {}
for _img_attr_name in _IMG_ATTRS:
    _RE_IMG_ATTR[_img_attr_name] = re.compile(
        r'\b' + _img_attr_name + r'\s*=\s*["\']([^"\']+)["\']', re.I)
_RE_BG_IMG = re.compile(
    r'background(?:-image)?\s*:\s*url\(\s*["\']?([^)"\']+)', re.I)
_RE_REL_IMG = re.compile(
    r'(?:^|["\'(=, >])(/[^\s"\'<>\\()]+?\.(?:jpg|jpeg|png|webp)(?:\?[^\s"\'<>\\()]*)?)',
    re.I)
_RE_ANY_IMG = re.compile(
    r'https?://[^\s"\'<>\\\]]+?\.(?:jpg|jpeg|png|webp)(?:\?[^\s"\'<>\\\]]*)?', re.I)
_PLACEHOLDER_HINTS = (
    "load.gif", "load.jpg", "load.png", "loading.gif", "loading.png",
    "placeholder", "shoutou", "nopic", "noimg", "blank.gif",
    "default.gif", "default.jpg", "default.png", "/statics/icon/",
    "icon_", "logo.",
)
_PAGE_TEXT_SKIP = frozenset((
    "首页", "上一页", "下一页", "下页", "尾页", "末页", "第一页", "最后一页",
))
_RE_REMARKS_SPAN = re.compile(
    r'<(?:span|em|b|i|strong)[^>]*>\s*(HD中字|HD国语|HD|TC中字|全\d+集|完结|已完结|更新至[^<\s]{1,20})\s*</',
    re.I)
_RE_SHOW_LINK = re.compile(
    r'<a[^>]*href=["\']([^"\']*/htmlshow/[^"\']+\.html)["\'][^>]*>([\s\S]*?)</a>',
    re.I)
_RE_SHOW_PATH = re.compile(r'/htmlshow/([^\s"\']+\.html)', re.I)
_RE_FILTER_START = re.compile(
    r'(?:按)?(?:类型|剧情|地区|年份|语言|字母|排序|时间|人气|评分|分类|状态)\s*[：:]')
_RE_FILTER_LABEL = re.compile(
    r'(?:按)?(类型|地区|年份|排序|字母|语言|剧情|分类|状态)\s*[：:]')
_RE_FILTER_END = re.compile(
    r'<ul\b|<div[^>]*class=["\'][^"\']*(?:list|vodlist|paging|page|hot|recommend)',
    re.I)
_SORT_WORDS = ("按时间", "按人气", "按评分")
_RE_PAGE_HREF = re.compile(r'href=["\']([^"\']+)["\'][^>]*>([\s\S]*?)</a>', re.I)
_RE_PAGE_NUM = re.compile(r'共\s*(\d+)\s*页|/(\d+)\s*页|总页数[：:]\s*(\d+)')
_RE_TOTAL_NUM = re.compile(r'共\s*(\d+)\s*(?:条|部|个|部影片|个结果)|找到\s*(\d+)\s*个')
_RE_H1 = re.compile(r'<h1[^>]*>([\s\S]*?)</h1>', re.I)
_RE_TITLE = re.compile(r'<title[^>]*>([\s\S]*?)</title>', re.I)
_RE_ACTOR = re.compile(
    r'主演[：:]\s*([\s\S]*?)(?=导演[：:]|类型[：:]|地区[：:]|年份[：:]|时间[：:]|简介[：:]|</|$)')
_RE_DIRECTOR = re.compile(
    r'导演[：:]\s*([\s\S]*?)(?=类型[：:]|地区[：:]|年份[：:]|时间[：:]|简介[：:]|</|$)')
# 纯文本版: 站点把字段值包在 <span>/<a>/<i> 等标签里时, HTML 匹配会被第一个 "</" 截断成空,
# 故先去标签再匹配(标签已剥离, 不再用 "</" 作边界), 保证「未知」也能取到
_ACTOR_STOPS = r"(?:导演|类型|地区|年份|时间|简介|语言|更新|状态|别名|上映|集数|播放)"
_RE_ACTOR_T = re.compile(
    r'主演[：:][ \t]*([^\n]*?)(?=\s*' + _ACTOR_STOPS + r'[：:]|\n|$)')
_RE_DIRECTOR_T = re.compile(
    r'导演[：:][ \t]*([^\n]*?)(?=\s*' + _ACTOR_STOPS + r'[：:]|\n|$)')
_RE_META_T = re.compile(
    r'类型[：:]\s*([^\n|｜]*?)\s*[|｜]?\s*地区[：:]\s*([^\n|｜]*?)\s*[|｜]?\s*年份[：:]\s*(\d{4})')
_RE_TIME_T = re.compile(r'时间[：:]\s*(20\d{2}-\d{2}-\d{2}(?:\s+\d{2}:\d{2}:\d{2})?)')
_RE_META = re.compile(
    r'类型[：:]\s*([\s\S]*?)地区[：:]\s*([\s\S]*?)年份[：:]\s*(\d{4})')
_RE_TIME = re.compile(r'时间[：:]\s*(20\d{2}-\d{2}-\d{2}(?:\s+\d{2}:\d{2}:\d{2})?)')
_RE_INTRO = re.compile(r'简介[：:]\s*([\s\S]*?)(?=</div>|</p>|剧情简介|猜你喜欢|本周热门|$)', re.I)
_RE_INTRO_BLOCK = re.compile(
    r'剧情简介[\s\S]*?(?:</h[234]>|icon_30\.png[^>]*>)\s*([\s\S]*?)(?=icon_6\.png|猜你喜欢|本周热门|</section>|\[详情\]|$)',
    re.I)
_RE_GROUP_H3 = re.compile(r'<h[234][^>]*>([\s\S]*?)</h[234]>', re.I)
_RE_SCORE = re.compile(r'>\s*(\d{1,2}(?:\.\d)?)\s*<')
_RE_PLAYER_AAAA = re.compile(r'var\s+player_aaaa\s*=\s*(\{)', re.I)
_RE_M3U8 = re.compile(r'https?://[^\s"\'<>\\\]]+\.m3u8[^\s"\'<>\\\]]*', re.I)
_RE_URL_QUOTED = re.compile(r'["\'](?:url|src|playUrl|m3u8)["\']\s*:\s*["\']([^"\']+)["\']', re.I)
_RE_LOADSOURCE = re.compile(r'(?:loadSource|DPlayer|hls\.loadSource)\s*\((?:[^)]*?["\']([^"\']+)["\'])', re.I)
_RE_IFRAME_SRC = re.compile(r'<iframe[^>]*src=["\']([^"\']+)["\']', re.I)
_RE_VIDEO_SRC = re.compile(r'<(?:video|source)[^>]*src=["\']([^"\']+)["\']', re.I)
_RE_REL_M3U8 = re.compile(r'["\'](/(?:api|play|m3u8|vodplay)[^"\']+)["\']', re.I)

_SHOW_ROWS = (
    ("类型", ("动作片", "喜剧片", "爱情片", "科幻片", "恐怖片", "剧情片", "战争片",
              "纪录片", "美剧", "韩剧", "日剧", "泰剧", "港剧", "国产剧", "真人秀")),
    ("地区", ("中国大陆", "中国香港", "中国台湾", "美国", "日本", "韩国", "英国",
              "法国", "德国", "加拿大", "印度", "泰国", "内地", "港台", "欧美", "日韩")),
    ("年份", ("2026", "2025", "2024", "2023", "2022", "2021", "2020")),
    ("排序", ("最新", "最热", "热门", "好评", "评分", "时间", "热度")),
    ("字母", ("A", "B", "C", "D", "E", "F", "G", "H", "I", "J", "K", "L", "M",
              "N", "O", "P", "Q", "R", "S", "T", "U", "V", "W", "X", "Y", "Z", "0-9")),
)


def _looks_html(txt):
    # 响应是否可用页面: 放宽到 </body>/<div/<li 等, 避免站点未输出 </html> 时被
    # 判定失败而重复重试 3 次(翻页慢的常见原因); 是否为真实列表页由 /vod/ 校验兜底
    if not txt:
        return False
    if "#extm3u" in txt[:64].lower():
        return True
    low = txt.lower()
    if "</html>" in low or "</body>" in low:
        return True
    head = low[:600]
    return "<div" in head or "<li" in head or "<ul" in head


class Spider(Spider):

    def getName(self):
        return "1234影视"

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
        self._ua_flip = 0
        self.log("init: site=%s" % self.site_url)

    # -------- 网络层: 壳子 fetch -> requests -> urllib 三通道, 零缓存 --------
    def _raw_get(self, url, headers, timeout):
        try:
            r = self.fetch(url, headers=headers, timeout=timeout)
            if hasattr(r, "text"):
                return r.status_code if hasattr(r, "status_code") else 200, r.text or ""
            return 200, str(r)
        except Exception:
            pass
        if _REQ is not None:
            try:
                global _DIRECT_SESSION
                if _DIRECT_SESSION is None:
                    _DIRECT_SESSION = _REQ.Session()
                    _DIRECT_SESSION.verify = False
                r = _DIRECT_SESSION.get(url, headers=headers, timeout=timeout)
                r.encoding = "utf-8"
                return r.status_code, r.text or ""
            except Exception:
                pass
        if _URLIB is not None:
            try:
                req = _URLIB.Request(url, headers=headers)
                ctx = _SSL._create_unverified_context()
                resp = _URLIB.urlopen(req, timeout=timeout, context=ctx)
                return resp.getcode(), resp.read().decode("utf-8", "ignore")
            except Exception:
                pass
        return 0, ""

    def _fetch(self, url, timeout=15):
        if not url.startswith("http"):
            url = self._fix_url(url)
        h = dict(self.headers)
        delays = (0, 0.08, 0.22)
        for i in range(len(delays)):
            if delays[i]:
                time.sleep(delays[i])
            hh = dict(h)
            if i >= 1:
                hh["User-Agent"] = UA_MOBILE if (i + self._ua_flip) % 2 else UA
                hh["Connection"] = "close"
                hh["Accept"] = "*/*"
            code, txt = self._raw_get(url, hh, timeout)
            if code == 200 and _looks_html(txt):
                return txt
        self._ua_flip ^= 1
        return ""

    def _fetch_fast(self, url, timeout=12):
        # 单次尝试的轻量抓取: 供并发/补页请求使用, 不做 3 次重试与退避, 避免翻页被重试拖慢
        if "_fetch" in self.__dict__:
            return self._fetch(url, timeout)
        if not url.startswith("http"):
            url = self._fix_url(url)
        code, txt = self._raw_get(url, dict(self.headers), timeout)
        if code == 200 and _looks_html(txt):
            return txt
        return ""

    def _fetch_all(self, urls, timeout=14, workers=4):
        # 并发抓取互不依赖的页面(如各分类筛选面板 / 目标页与尾页), 把串行等待压成一批;
        # 线程不可用或有空结果时自动退回串行补抓, 保证结果与串行完全一致
        urls = list(urls)
        res = [""] * len(urls)
        if not urls:
            return res
        if len(urls) == 1 or workers <= 1:
            for i, u in enumerate(urls):
                res[i] = self._fetch_fast(u, timeout)
            return res
        try:
            lock = threading.Lock()
            cursor = [0]

            def worker():
                while True:
                    with lock:
                        i = cursor[0]
                        if i >= len(urls):
                            return
                        cursor[0] += 1
                    try:
                        res[i] = self._fetch_fast(urls[i], timeout)
                    except Exception:
                        res[i] = ""

            ths = []
            for _ in range(min(workers, len(urls))):
                t = threading.Thread(target=worker)
                t.daemon = True
                t.start()
                ths.append(t)
            for t in ths:
                t.join(timeout + 6)
        except Exception:
            pass
        for i, u in enumerate(urls):
            if not res[i]:
                res[i] = self._fetch(u, timeout)
        return res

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
        s = str(name or "")
        for w in _WHITE_WORDS:
            if w in s:
                return False
        for w in _ADULT_WORDS:
            if w in s:
                return True
        return False

    def _filter_videos(self, videos):
        return [v for v in videos if not self._is_adult(v.get("vod_name", ""))]

    # -------- 首页分类 --------
    def _live_classes(self, html):
        out = []
        seen = set()
        if html:
            for m in _RE_NAV.finditer(html):
                tid = m.group(1) or m.group(2)
                name = self._clean(m.group(3))
                if tid and name and tid not in seen:
                    seen.add(tid)
                    out.append({"type_id": tid, "type_name": name})
        return out or CLASSES

    # -------- 卡片解析 --------
    def _ok_pic(self, p):
        if not p:
            return False
        p = p.strip().replace("&amp;", "&")
        if not p or p.startswith("data:") or p.lower().endswith(".js"):
            return False
        low = p.lower()
        for hint in _PLACEHOLDER_HINTS:
            if hint in low:
                return False
        return True

    def _img_of(self, html):
        if not html:
            return self.default_pic
        # 1) 任意标签上的懒加载属性 (data-original / data-src / ...)
        for attr in _IMG_ATTRS:
            for ma in _RE_IMG_ATTR[attr].finditer(html):
                p = ma.group(1)
                if self._ok_pic(p):
                    return self._fix_url(p)
        # 2) CSS background-image: url(...)
        for mb in _RE_BG_IMG.finditer(html):
            p = mb.group(1)
            if self._ok_pic(p):
                return self._fix_url(p)
        # 3) 绝对图片 URL
        for mn in _RE_ANY_IMG.finditer(html):
            p = mn.group(0)
            if self._ok_pic(p):
                return self._fix_url(p)
        # 4) 相对路径图片
        for mr in _RE_REL_IMG.finditer(html):
            p = mr.group(1)
            if self._ok_pic(p):
                return self._fix_url(p)
        return self.default_pic

    def _parse_card(self, block):
        mv = _RE_VOD_HREF.search(block)
        if mv is None:
            return None
        href = mv.group(1).replace("&amp;", "&")
        vid = mv.group(2)
        name = ""
        mt = _RE_VOD_TITLE.search(mv.group(0))
        if mt:
            name = self._clean(mt.group(1))
        if not name:
            mh = _RE_H4.search(block)
            if mh:
                name = self._clean(mh.group(1))
        if not name:
            name = "vod" + vid

        pic = self._img_of(block)
        remarks = ""
        mp = _RE_PALY_HREF.search(block)
        if mp:
            remarks = self._clean(mp.group(5))
        if not remarks or remarks.lower() in ("立即播放", "播放"):
            ms = _RE_REMARKS_SPAN.search(block)
            if ms:
                remarks = self._clean(ms.group(1))
        return {
            "vod_id": href,
            "vod_name": name[:120],
            "vod_pic": pic,
            "vod_remarks": remarks,
        }

    def _parse_cards(self, html):
        videos = []
        seen = set()
        if not html:
            return videos
        for mb in _RE_VOD_BLOCK.finditer(html):
            v = self._parse_card(mb.group(1))
            if not v:
                continue
            key = v["vod_id"]
            if key in seen:
                continue
            seen.add(key)
            videos.append(v)
        if videos:
            return videos
        # 兜底: 无 <li> 包装时按 /vod/ 链接顺序逐卡取标题/海报/副标题
        matches = list(_RE_VOD_HREF.finditer(html))
        for i, m in enumerate(matches):
            href = m.group(1).replace("&amp;", "&")
            if href in seen:
                continue
            seen.add(href)
            mt = _RE_VOD_TITLE.search(m.group(0))
            chunk = html[max(0, m.start() - 800):
                         (matches[i + 1].start() if i + 1 < len(matches)
                          else min(len(html), m.end() + 400))]
            remarks = ""
            mp = _RE_PALY_HREF.search(chunk)
            if mp:
                remarks = self._clean(mp.group(5))
            if not remarks or remarks.lower() in ("立即播放", "播放"):
                ms = _RE_REMARKS_SPAN.search(chunk)
                if ms:
                    remarks = self._clean(ms.group(1))
            videos.append({
                "vod_id": href,
                "vod_name": self._clean(mt.group(1)) if mt else ("vod" + m.group(2)),
                "vod_pic": self._img_of(chunk),
                "vod_remarks": remarks,
            })
        return videos

    # -------- 筛选链接解析: 以网站真实链接为 value, 段位差异分组 --------
    def _show_base(self, tid):
        return "/htmlshow/%s-----------.html" % tid

    def _show_segments(self, path):
        m = _RE_SHOW_PATH.search(path)
        if not m:
            return None
        raw = m.group(1)
        if raw.endswith(".html"):
            raw = raw[:-5]
        return "htmlshow", raw.split("-")

    def _filter_zone(self, html):
        # 只取筛选面板片段, 排除正文演员/导演/热播榜/分页中的同类链接
        ms = _RE_FILTER_START.search(html)
        if ms is None:
            return html
        start = max(0, ms.start() - 220)
        tail = html[ms.start():]
        me = _RE_FILTER_END.search(tail)
        end = ms.start() + me.start() if me else min(len(html), ms.start() + 30000)
        return html[start:end]

    def _norm_segs(self, segs, target):
        # 站点 "0-9" 等含连字符的段值会被 split 多切一段, 按数字对合并回原段
        if len(segs) <= target:
            return segs
        merged = []
        i = 0
        while i < len(segs):
            cur = segs[i]
            while (i + 1 < len(segs) and len(merged) < target - 1
                   and re.fullmatch(r"\d+", cur)
                   and re.fullmatch(r"\d+", segs[i + 1])):
                i += 1
                cur = cur + "-" + segs[i]
            merged.append(cur)
            i += 1
        return merged

    def _seg_key(self, segs, base_segs):
        diffs = []
        for i in range(min(len(segs), len(base_segs))):
            if segs[i] != base_segs[i]:
                diffs.append((i, segs[i]))
        return diffs

    def _guess_row_name(self, label, values, idx):
        if label:
            return label
        txt = " ".join(values)
        if re.search(r"\d{4}", txt):
            return "年份"
        for name, kws in _SHOW_ROWS:
            hits = 0
            for kw in kws:
                if kw in txt:
                    hits += 1
            if hits >= 2:
                return name
        return "筛选%d" % (idx + 1)

    def _parse_filters_html(self, html, tid):
        zone = self._filter_zone(html)
        base = self._show_base(tid)
        kind, base_segs = self._show_segments(base)
        rows = {}
        row_order = []
        defaults = {}
        sort_default = ""
        for m in _RE_SHOW_LINK.finditer(zone):
            href = m.group(1).replace("&amp;", "&")
            label = self._clean(m.group(2))
            if (label in _PAGE_TEXT_SKIP or label.startswith("全部")
                    or re.search(r"(?:上一页|下一页|尾页|末页)", label)):
                continue
            k, segs = self._show_segments(href)
            if k != "htmlshow" or segs is None:
                continue
            segs = self._norm_segs(segs, len(base_segs))
            if len(segs) != len(base_segs):
                continue
            diff = self._seg_key(segs, base_segs)
            if not diff:
                if label in _SORT_WORDS:
                    sort_default = label
                elif label and label not in ("全部", "全部地区", "全部年份", "全部类型"):
                    prefix = zone[max(0, m.start() - 260):m.start()]
                    mlab = _RE_FILTER_LABEL.findall(prefix)
                    defaults[mlab[-1] if mlab else ""] = label
                continue
            # 纯数字页码排除; 4 位年份是网站真实筛选选项, 必须保留
            if re.fullmatch(r"\d+", label) and not re.fullmatch(r"(?:19|20)\d{2}", label):
                continue
            idx, val = diff[0]
            if any(sw in label for sw in _SORT_WORDS):
                idx = 900
            if idx not in rows:
                rows[idx] = {"label": "", "items": [], "urls": []}
                row_order.append(idx)
            if not rows[idx]["items"]:
                rows[idx]["items"].append({"n": "全部", "v": ""})
                rows[idx]["urls"].append("")
                prefix = zone[max(0, m.start() - 260):m.start()]
                mlab = _RE_FILTER_LABEL.findall(prefix)
                if mlab:
                    rows[idx]["label"] = mlab[-1]
                elif idx == 900:
                    rows[idx]["label"] = "排序"
            if val and val not in rows[idx]["urls"]:
                rows[idx]["urls"].append(val)
                rows[idx]["items"].append({"n": label or val, "v": href})
        # 行名推断: 优先取该行前最近的冒号标签, 再按选项值内容判定
        for idx in row_order:
            r = rows[idx]
            if not r["label"]:
                r["label"] = self._guess_row_name("", r["urls"], idx)
        result = []
        for idx in row_order:
            r = rows[idx]
            if len(r["items"]) > 1:
                lab = r["label"]
                dlab = defaults.get(lab)
                if idx == 900 and sort_default:
                    dlab = sort_default
                if dlab and dlab not in [x["n"] for x in r["items"]]:
                    r["items"].insert(1, {"n": dlab, "v": ""})
                result.append({"key": "seg%d" % idx, "name": lab, "value": r["items"]})
        # 网站单独给出的默认排序/条件行(所有选项均与基准同链)
        for lab, dlab in defaults.items():
            if lab and lab not in [x["name"] for x in result]:
                result.append({"key": "def_" + lab, "name": lab,
                               "value": [{"n": "全部", "v": ""}, {"n": dlab, "v": ""}]})
        if sort_default and 900 not in rows:
            result.append({"key": "def_排序", "name": "排序",
                           "value": [{"n": "全部", "v": ""}, {"n": sort_default, "v": ""}]})
        return result

    def _build_filter_url(self, tid, extend, page):
        base = self._show_base(tid)
        kind, base_segs = self._show_segments(base)
        segs = list(base_segs)
        # extend 值可能是完整相对链接(来自 _parse_filters_html), 或标准 key/value
        for k, v in (extend or {}).items():
            val = str(v or "").strip()
            if not val or val in ("全部", "all"):
                continue
            if val.startswith("/htmlshow/") or val.startswith("/htmlsearch/"):
                kk, vs = self._show_segments(val)
                vs = self._norm_segs(vs, len(segs)) if vs else vs
                if vs and len(vs) == len(segs):
                    for i in range(len(segs)):
                        if vs[i] != base_segs[i]:
                            segs[i] = vs[i]
                elif vs and len(vs) == len(segs) - 1 and vs[-1].isdigit():
                    # 网站真实分页链接少一段, 末段为页码
                    page = int(vs[-1])
                    for i in range(len(vs) - 1):
                        if vs[i] != base_segs[i]:
                            segs[i] = vs[i]
                continue
            if k.startswith("seg") and k[3:].isdigit():
                i = int(k[3:])
                if 0 <= i < len(segs):
                    segs[i] = urllib.parse.quote(val, safe="")
                continue
            if k == "page":
                continue
            # 仅接受真实段位 key(segN) 或网站原始 href; 壳子附带的未知键一律忽略,
            # 避免猜测段位拼出站点不存在的 URL 而回退到热播页导致分类内容错位
        # 网站真实分页 URL: 页码>1 时总段数少 1 (12 -> 11), 末段为页码
        if page > 1:
            parts = list(segs[:len(segs) - 1])
            parts[-1] = str(page)
            return "/htmlshow/" + "-".join(parts) + ".html"
        return "/htmlshow/" + "-".join(segs) + ".html"

    def _paging_zone(self, html):
        m = re.search(
            r'<(?:div|ul|nav|section)[^>]*class=["\'][^"\']*(?:paging|pagination|page-bar|page_box|pagebox|page-nav|pager)[^"\']*["\'][^>]*>',
            html, re.I)
        if m:
            tag = re.match(r'<(\w+)', m.group(0), re.I).group(1).lower()
            depth = 1
            pos = m.end()
            open_re = re.compile(r'<' + tag + r'(?:\s|>)', re.I)
            close_re = re.compile(r'</' + tag + r'\s*>', re.I)
            while pos < len(html) and depth > 0:
                mo = open_re.search(html, pos)
                mc = close_re.search(html, pos)
                if mc and (not mo or mc.start() < mo.start()):
                    depth -= 1
                    pos = mc.end()
                elif mo:
                    depth += 1
                    pos = mo.end()
                else:
                    break
            if depth == 0:
                return html[m.start():pos]
            return html[m.start():min(len(html), m.start() + 6000)]
        for kw in ("下一页", "尾页", "末页", "首页"):
            idx = html.find(kw)
            if idx >= 0:
                return html[max(0, idx - 1200):idx + 600]
        return ""

    def _parse_page_info(self, html, tid, page):
        pagecount = page
        has_next = "下一页" in html or "下页" in html
        # 优先站点明确声明的总页数文案
        mnum = _RE_PAGE_NUM.search(html)
        if mnum:
            for g in mnum.groups():
                if g:
                    pagecount = max(pagecount, int(g))
        # 只在分页容器内解析页码, 避免年份筛选链接混入
        zone = self._paging_zone(html)
        page_links = []
        for m in _RE_PAGE_HREF.finditer(zone):
            href = m.group(1).replace("&amp;", "&")
            txt = self._clean(m.group(2))
            if "/htmlshow/" not in href and "/html/" not in href and "page=" not in href:
                continue
            if re.fullmatch(r"\d+", txt):
                page_links.append(int(txt))
            seg_info = self._show_segments(href)
            if seg_info:
                k, segs = seg_info
                if k == "htmlshow" and segs and segs[-1].isdigit():
                    page_links.append(int(segs[-1]))
            mp = re.search(r"[?&]page=(\d+)", href)
            if mp:
                page_links.append(int(mp.group(1)))
        if page_links:
            pagecount = max(pagecount, max(page_links))
        if pagecount > page:
            has_next = True
        mt = _RE_TOTAL_NUM.search(html)
        total = 0
        if mt:
            for g in mt.groups():
                if g:
                    total = int(g)
                    break
        return pagecount, has_next, total

    def _page_url_from(self, html, page):
        # 从分页容器里的真实页码链接学习站点页码格式(不再额外发请求, 直接复用已抓页面)
        if not html:
            return ""
        zone = self._paging_zone(html)
        links = {}
        fmt_segs = None
        for m in _RE_PAGE_HREF.finditer(zone):
            href = m.group(1).replace("&amp;", "&")
            txt = self._clean(m.group(2))
            if txt in _PAGE_TEXT_SKIP:
                continue
            n = 0
            info = self._show_segments(href)
            if info and info[1] and info[1][-1].isdigit():
                n = int(info[1][-1])
                if n > 1 and fmt_segs is None:
                    fmt_segs = info[1]
            elif re.fullmatch(r"\d+", txt):
                n = int(txt)
                mp = re.search(r"[?&]page=(\d+)", href)
                if mp:
                    n = int(mp.group(1))
            if n > 0:
                links[n] = href
        if page in links:
            return self._fix_url(links[page])
        if fmt_segs:
            segs = list(fmt_segs)
            segs[-1] = str(page)
            return self._fix_url("/htmlshow/" + "-".join(segs) + ".html")
        for n, href in links.items():
            if str(n) in href:
                return self._fix_url(href.replace(str(n), str(page), 1))
        return ""

    def _last_page_url(self, html, pagecount):
        # 尾页地址: 优先站点真实「尾页/末页」链接, 其次按真实页码段位替换, 避免自建页码拼错
        if not html or pagecount <= 1:
            return ""
        zone = self._paging_zone(html)
        fmt_segs = None
        best_href = ""
        best_n = 0
        for m in _RE_PAGE_HREF.finditer(zone):
            href = m.group(1).replace("&amp;", "&")
            txt = self._clean(m.group(2))
            if txt in ("尾页", "末页", "最后一页", "尾 页"):
                return self._fix_url(href)
            n = 0
            info = self._show_segments(href)
            if info and info[1] and info[1][-1].isdigit():
                n = int(info[1][-1])
                if n > 1 and fmt_segs is None:
                    fmt_segs = info[1]
            elif re.fullmatch(r"\d+", txt):
                n = int(txt)
            if n > best_n:
                best_n = n
                best_href = href
        if best_href and best_n == pagecount:
            return self._fix_url(best_href)
        if fmt_segs:
            segs = list(fmt_segs)
            segs[-1] = str(pagecount)
            return self._fix_url("/htmlshow/" + "-".join(segs) + ".html")
        if best_href and str(best_n) in best_href:
            return self._fix_url(best_href.replace(str(best_n), str(pagecount), 1))
        return ""

    def _category_bundle(self, tid, page, extend):
        # 深页: 一次抓基准页, 从它的分页区学习真实页码格式并拿到总页数(不重复抓)
        base_html = ""
        if page > 1:
            base_html = self._fetch_fast(
                self._fix_url(self._build_filter_url(tid, extend, 1)), timeout=14)
        target = self._page_url_from(base_html, page) if base_html else ""
        if not target:
            target = self._build_filter_url(tid, extend, page)
        # 目标页与尾页(仅用于精确 total 的零头)并发抓取: 翻页只有 2 次串行等待
        tail_url = ""
        if base_html:
            pc_base, _, total_base = self._parse_page_info(base_html, tid, 1)
            if total_base <= 0 and pc_base > 1:
                tail_url = self._last_page_url(base_html, pc_base)
        if tail_url and tail_url != target:
            got = self._fetch_all([target, tail_url], timeout=16)
            html, tail_html = got[0], got[1]
        else:
            html, tail_html = self._fetch_fast(target, timeout=16), ""
        if not html or "/vod/" not in html:
            u = self._build_filter_url(tid, extend, page)
            if u != target:
                h = self._fetch(u, timeout=18)
                if h and "/vod/" in h:
                    html = h
        if not html or "/vod/" not in html:
            # 兜底: 仅当 /htmlshow/ 确实不可达时回退 /html/{tid}.html
            alt = "%s/html/%s-%d.html" % (self.site_url, tid, page) if page > 1 else "%s/html/%s.html" % (self.site_url, tid)
            h2 = self._fetch(alt, timeout=18)
            if h2 and "/vod/" in h2:
                html = h2
        return html, base_html, tail_html

    # -------- 生命周期 --------
    def homeContent(self, filter=False):
        html = self._fetch(self.site_url + "/", timeout=18)
        classes = self._live_classes(html)
        filters = {}
        if filter:
            tids = [c["type_id"] for c in classes]
            # 各分类筛选面板互不依赖, 并发抓取(原来逐个串行, 分类多时要等十几秒)
            urls = ["%s/html/%s.html" % (self.site_url, tid) for tid in tids]
            pages = self._fetch_all(urls, timeout=14, workers=6)
            # 以网站分类入口页 /html/{tid}.html 的筛选面板为准, 与用户点击分类所见完全一致;
            # 该页没有筛选面板时才回退 /htmlshow/{tid}-----------.html
            need = [i for i, tid in enumerate(tids)
                    if not pages[i] or (_RE_FILTER_START.search(pages[i]) is None)]
            if need:
                surls = [self._fix_url(self._show_base(tids[i])) for i in need]
                spages = self._fetch_all(surls, timeout=14, workers=6)
                for j, i in enumerate(need):
                    if spages[j]:
                        pages[i] = spages[j]
            for i, tid in enumerate(tids):
                ch = pages[i] or html
                filters[tid] = self._parse_filters_html(ch, tid)
        return {"class": classes, "filters": filters}

    def homeVideoContent(self):
        html = self._fetch(self.site_url + "/", timeout=18)
        return {"list": self._filter_videos(self._parse_cards(html))}

    def categoryContent(self, tid, pg, filter, extend):
        if isinstance(extend, str):
            try:
                extend = json.loads(extend)
            except Exception:
                extend = {}
        if not isinstance(extend, dict):
            extend = {}
        page = int(pg) if pg else 1
        if page < 1:
            page = 1
        html, base_html, tail_html = self._category_bundle(tid, page, extend)
        cards = self._parse_cards(html)
        pagecount, has_next, total = self._parse_page_info(html, tid, page)
        # 每页条数取满页张数(第 1 页/基准页), 末页零头不能当 limit, 否则 total 会少算
        limit = len(cards) or 30
        if page > 1 and base_html:
            bcards = self._parse_cards(base_html)
            if bcards and len(bcards) >= len(cards):
                limit = len(bcards)
        # 尾页零头: 优先用并发抓到的结果, 缺失才单抓, 保证 total 与网站真实结果数一致
        if total <= 0 and pagecount > 1:
            total = (pagecount - 1) * limit
            last = None
            if tail_html:
                last = self._parse_cards(tail_html)
            if last is None and page == pagecount:
                last = cards  # 当前就是末页, 零头即本页张数, 不再重复抓一次
            if last is None:
                lu = self._last_page_url(html, pagecount)
                if not lu and base_html:
                    lu = self._last_page_url(base_html, pagecount)
                if not lu:
                    lu = self._build_filter_url(tid, extend, pagecount)
                lh = self._fetch_fast(lu, timeout=12)
                if lh:
                    last = self._parse_cards(lh)
            if last is not None:
                total += len(last)
                if not last:
                    pagecount = max(page, pagecount - 1)
                    total = (pagecount - 1) * limit + (len(cards) if pagecount == page else 0)
        elif total <= 0:
            total = len(cards)
        self.log("category tid=%s pg=%d list=%d pagecount=%d total=%d" % (
            tid, page, len(cards), pagecount, total))
        return {
            "list": self._filter_videos(cards),
            "page": page,
            "pagecount": pagecount,
            "limit": limit,
            "total": total,
        }

    def searchContent(self, key, quick, pg="1"):
        page = int(pg) if pg else 1
        kw = urllib.parse.quote(str(key or ""))
        base = urllib.parse.quote(str(key or ""), safe="")
        cands = []
        if page > 1:
            cands.append("%s/htmlsearch/-------------%s-%d.html" % (self.site_url, base, page))
        cands.append("%s/htmlsearch/-------------%s.html" % (self.site_url, base))
        cands.append("%s/search/?wd=%s&page=%d" % (self.site_url, kw, page))
        cands.append("%s/htmlsearch/%s.html" % (self.site_url, base))
        cands.append("%s/s?wd=%s&page=%d" % (self.site_url, kw, page))
        for u in cands:
            html = self._fetch(u, timeout=15)
            if html:
                cards = self._parse_cards(html)
                if cards:
                    _, _, total = self._parse_page_info(html, "", page)
                    return {
                        "list": self._filter_videos(cards),
                        "page": page,
                        "pagecount": page + (1 if "下一页" in html else 0),
                        "limit": len(cards),
                        "total": total or len(cards),
                    }
        return {"list": [], "page": page, "pagecount": page, "limit": 0, "total": 0}

    def searchContentPage(self, key, quick, pg="1"):
        return self.searchContent(key, quick, pg)

    def _detail_intro(self, html):
        # 严格以详情页信息区「简介：」原文为准, 绝不回抓播放页, 保证与网站详情页一致
        content = ""
        m = _RE_INTRO.search(html)
        if m:
            content = self._clean(m.group(1))
        if content:
            # 站点模板简介区偶有同段重复输出, 仅保留单段原文
            half = len(content) // 2
            if half > 12 and content[:half] == content[half:]:
                content = content[:half]
            return INTRO_PREFIX + "\n" + content
        return INTRO_PREFIX

    def detailContent(self, ids):
        if not ids:
            return {"list": []}
        vod_id = str(ids[0])
        url = vod_id if vod_id.startswith("http") else self._fix_url(vod_id)
        html = self._fetch(url, timeout=18)
        if not html:
            return {"list": []}

        name = ""
        mh = _RE_H1.search(html)
        if mh:
            name = self._clean(mh.group(1))
        if not name:
            mt = _RE_TITLE.search(html)
            if mt:
                name = self._clean(mt.group(1).split("_")[0].split("-")[0])
        name = re.sub(r"\s*\(\d{4}\)\s*$", "", name).strip() or vod_id

        # 详情信息区: 本片海报所在位置起至首个线路标题, 杜绝侧栏"本周热门"的海报/评分/演员混入
        info_start = max(0, html.find(mh.group(0)) - 1500) if mh else 0
        cut = len(html)
        for mcut in _RE_GROUP_H3.finditer(html, info_start):
            htxt = self._clean(mcut.group(1))
            if any(w in htxt for w in ("路线", "播放", "线路")):
                cut = mcut.start()
                break
        info_zone = html[info_start:cut]

        pic = self._img_of(info_zone)
        if pic == self.default_pic:
            pic = self._img_of(html)

        # 副标题: 顶部首条 /paly/ 标签
        remarks = ""
        mp = _RE_PALY_HREF.search(info_zone)
        if mp is None:
            mp = _RE_PALY_HREF.search(html)
        if mp:
            t = self._clean(mp.group(5))
            if t and t not in ("立即播放", "播放"):
                remarks = t

        # 主演/导演: 站点模板常把值包在 <span>/<a> 里, 直接在 HTML 上匹配会被 "</" 截断成空;
        # 改以信息区去标签后的纯文本为主、HTML 匹配兜底; 站点写「未知」原样输出「未知」,
        # 站点缺行也补「未知」, 确保 TVBox 详情页与网站一样恒定显示这两行。
        plain = self._clean(info_zone)
        ma = _RE_ACTOR_T.search(plain) or _RE_ACTOR.search(info_zone)
        actor = self._clean(ma.group(1)) if ma else ""
        actor = re.sub(r"\s*,\s*", ", ", actor).strip(" |｜/、-")
        md = _RE_DIRECTOR_T.search(plain) or _RE_DIRECTOR.search(info_zone)
        director = self._clean(md.group(1)) if md else ""
        director = re.sub(r"\s*,\s*", ", ", director).strip(" |｜/、-")
        if not actor:
            actor = "未知"
        if not director:
            director = "未知"
        mm = _RE_META.search(info_zone) or _RE_META_T.search(plain)
        meta_type, meta_area, meta_year = "", "", ""
        if mm:
            meta_type = self._clean(mm.group(1)).strip(" |｜/、-")
            meta_area = self._clean(mm.group(2)).strip(" |｜/、-")
            meta_year = self._clean(mm.group(3))
        mtm = _RE_TIME.search(info_zone) or _RE_TIME_T.search(plain)
        meta_time = self._clean(mtm.group(1)) if mtm else ""

        content = self._detail_intro(info_zone)

        # 线路与分集: 只取线路标题之后的 /paly/ 链接, 按页面顺序
        groups = []
        cur_head = ""
        cur_eps = []
        pos = 0
        heads = list(_RE_GROUP_H3.finditer(html))
        if heads:
            for hi, mh3 in enumerate(heads):
                head = self._clean(mh3.group(1))
                if "剧情" in head or "影评" in head or "猜你喜欢" in head or "热门" in head or "更新" == head:
                    break
                end = heads[hi + 1].start() if hi + 1 < len(heads) else len(html)
                seg = html[mh3.end():end]
                eps = []
                for me in _RE_PALY_HREF.finditer(seg):
                    ep_name = self._clean(me.group(5))
                    if not ep_name or ep_name in ("立即播放", "播放"):
                        continue
                    eps.append((ep_name, self._fix_url(me.group(1).replace("&amp;", "&"))))
                if eps:
                    if cur_eps:
                        groups.append((cur_head, cur_eps))
                    cur_head = head or ("线路%d" % (len(groups) + 1))
                    cur_eps = eps
            if cur_eps:
                groups.append((cur_head, cur_eps))
        if not groups:
            for me in _RE_PALY_HREF.finditer(html):
                ep_name = self._clean(me.group(5))
                if not ep_name or ep_name in ("立即播放", "播放"):
                    continue
                sid = me.group(3)
                found = False
                for g in groups:
                    if g[0] == sid:
                        g[1].append((ep_name, self._fix_url(me.group(1).replace("&amp;", "&"))))
                        found = True
                        break
                if not found:
                    groups.append((sid, [(ep_name, self._fix_url(me.group(1).replace("&amp;", "&")))]))

        # 评分: 只在本片信息区识别, 不取侧栏"本周热门"评分
        score = ""
        mscore = _RE_SCORE.search(info_zone)
        if mscore:
            score = mscore.group(1)

        common = {
            "vod_id": vod_id, "vod_name": name, "vod_pic": pic,
            "vod_content": content, "vod_actor": actor, "vod_director": director,
            "vod_type": meta_type, "vod_area": meta_area, "vod_year": meta_year,
            "vod_time": meta_time, "vod_remarks": remarks, "vod_score": score,
        }
        if not groups:
            common["vod_play_from"] = ""
            common["vod_play_url"] = ""
            return {"list": [common]}

        play_from = []
        play_url = []
        for head, eps in groups:
            play_from.append(head or "线路%d" % (len(play_from) + 1))
            play_url.append("#".join("%s$%s" % (n, h) for n, h in eps))
        common["vod_remarks"] = remarks or (meta_type + " " + meta_area + " " + meta_year).strip()
        common["vod_play_from"] = "$$$".join(play_from)
        common["vod_play_url"] = "$$$".join(play_url)
        return {"list": [common]}

    # -------- 播放链 --------
    def _extract_json_brace(self, html, start):
        depth = 0
        in_str = False
        esc = False
        for i in range(start, min(len(html), start + 20000)):
            c = html[i]
            if in_str:
                if esc:
                    esc = False
                elif c == "\\":
                    esc = True
                elif c == '"':
                    in_str = False
                continue
            if c == '"':
                in_str = True
            elif c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    return html[start:i + 1]
        return ""

    def _media_values(self, obj, out):
        if isinstance(obj, str):
            if obj.strip():
                out.append(obj.strip())
        elif isinstance(obj, (list, tuple)):
            for x in obj:
                self._media_values(x, out)
        elif isinstance(obj, dict):
            for key in ("url", "playUrl", "m3u8", "src"):
                if key in obj:
                    self._media_values(obj[key], out)
            if not any(k in obj for k in ("url", "playUrl", "m3u8", "src")):
                for v in obj.values():
                    if isinstance(v, str) and (".m3u8" in v or ".mp4" in v):
                        out.append(v.strip())

    def _extract_media(self, html, base_url):
        cands = []
        m = _RE_PLAYER_AAAA.search(html)
        if m:
            raw = self._extract_json_brace(html, m.start(1))
            if raw:
                try:
                    aa = json.loads(raw)
                    self._media_values(aa, cands)
                except Exception:
                    mu = _RE_URL_QUOTED.search(raw)
                    if mu:
                        cands.append(mu.group(1))
        for mu in _RE_M3U8.finditer(html):
            cands.append(mu.group(0))
        for mu in _RE_LOADSOURCE.finditer(html):
            cands.append(mu.group(1))
        for mu in _RE_URL_QUOTED.finditer(html):
            cands.append(mu.group(1))
        for mu in _RE_VIDEO_SRC.finditer(html):
            cands.append(mu.group(1))
        for mu in _RE_REL_M3U8.finditer(html):
            cands.append(mu.group(1))
        for mu in _RE_IFRAME_SRC.finditer(html):
            cands.append(mu.group(1))
        for raw in cands:
            for part in re.split(r"[|]", str(raw)):
                u = part.replace("\\/", "/").replace("&amp;", "&").strip()
                if not u or u.startswith("javascript:") or u.startswith("data:"):
                    continue
                if u.startswith("//"):
                    u = "https:" + u
                elif u.startswith("/"):
                    u = self.site_url + u
                elif not u.startswith("http"):
                    u = urllib.parse.urljoin(base_url, u)
                if ".m3u8" in u.lower() or ".mp4" in u.lower():
                    return u
                # 站内跳转播放页/接口, 再抓一次
                if self.site_url in u and u != base_url and ("paly" in u or "api" in u or "play" in u):
                    sub = self._fetch(u, timeout=12)
                    if sub:
                        ms = _RE_M3U8.search(sub)
                        if ms:
                            return ms.group(0)
                        mq = _RE_URL_QUOTED.search(sub)
                        if mq and ".m3u8" in mq.group(1).lower():
                            return self._fix_url(mq.group(1))
        return ""

    def playerContent(self, flag, id, vipFlags):
        play_page = self._fix_url(id)
        self.log("player: %s" % play_page)
        # 零缓存: 每次点播现抓播放页
        html = self._fetch(play_page, timeout=18)
        media = self._extract_media(html, play_page) if html else ""
        if media:
            return {
                "parse": 0, "playUrl": "", "url": media,
                "header": {"User-Agent": UA},
            }
        return {
            "parse": 1, "playUrl": "", "url": play_page,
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
            if _REQ is not None:
                r = _REQ.get(url, headers={
                    "User-Agent": UA, "Referer": self.site_url + "/"}, timeout=15, verify=False)
                content = r.content
                ctype = r.headers.get("Content-Type", "image/jpeg")
                if not ctype.startswith("image/"):
                    ctype = "image/jpeg"
                return [200, ctype, content, ""]
            code, txt = self._raw_get(url, {"User-Agent": UA}, 15)
            return [200, "image/jpeg", txt.encode("utf-8", "ignore"), ""]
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
