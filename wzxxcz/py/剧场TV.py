# coding=utf-8
"""
剧场TV juchangtv.cc | TVBox Python 爬虫 
关键机关:
  1. ewave/naifei 模板变体(与蛙视界同族) — 无 PoW 无验证盾, 明文请求直通
  2. 一级7分类(照站点导航): 电影1 / 电视剧2 / 综艺3 / 动漫4 / 纪录片20 / 短剧36 / 体育38
  3. 路由:
     - 分类无筛选: /t/{tid}/ 或 /t/{tid}/?page=N
     - 分类带筛选: /t/{tid}/s/?class=X&area=Y&year=Z&by=W&page=N  (class/area/year 为中文原文urlencode)
     - 详情: /v/{slug}.html   播放页: /p/{vod}-{sid}-{nid}.html
     - 搜索: /search?wd={kw}&page=N (站点表单 action=/search, 输入框 name=wd)
  4. 数量实时(用户最关心): 每页响应自带明文总数 <span class="ewave-total">N</span>
     → 每次请求实时读, 网站一更新数字立即同步, 零探测零快照。pagecount=ceil(total/24)
     (站点统一限制只预生成前500页, 501+ 返回"未找到相关数据" — PY行为与网站逐字一致)
  5. 播放 BOSS 破译(播放页 player_aaaa 不存在!):
     播放页内嵌 <script data-play-catalog> JSON → lines[{line_id,play_from,episodes[{url_id,episode_no}]}]
     → POST /api/v2/vods/{vod}/play/ticket  body={vod_id,line_id,url_id,source_vod_id}
       ⚠️ 必须带 Origin + Referer 头, 否则 20003 origin_denied; token 绑定 UA hash → ticket/resolve 用同一 UA
     → {code:0,data:{token}} → POST /api/v2/play/resolve body={token}
     → {code:0,data:{play_url}} 即真实 m3u8(裸请求 302 → media playlist, ts 相对路径播放器自动拼)
  6. 线路顺序: 详情页 .playlist-tab-item 的 data-label 按 DOM 顺序 = 网站显示顺序;
     每个 tab data-target="#ewave-playlist-panel-N" 对应剧集 panel(N 与 sid 一致)
  7. 图片: 卡片 data-original(多CDN兜底链在 style background-image 里); m3u8 严禁带 Referer
  8. 简介添加指定前缀; 副标题=列表状态角标(高清/更新至X集), 详情"状态"字段
"""
import re
import sys
import json
import time
import math
import threading
import urllib.parse

sys.path.append('..')

try:
    from base.spider import Spider
except ImportError:
    # 沙箱/真机无 base 模块 → 自建基类; requests 不可用(真机只有标准库) → urllib 兜底
    try:
        import requests as _rq
        try:
            import urllib3
            urllib3.disable_warnings()
        except Exception:
            pass
    except Exception:
        _rq = None

    class _BaseSpider:
        def __init__(self):
            self._session = None

        def _urllib_get(self, url, headers=None, timeout=15):
            """纯标准库 GET(不验证证书, gzip 解包)。"""
            import gzip
            import ssl
            import urllib.request
            ctx = ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
            h = {"User-Agent": UA, "Accept-Encoding": "gzip"}
            if headers:
                h.update(headers)
            req = urllib.request.Request(url, headers=h, method="GET")
            with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
                data = r.read()
                if (r.headers.get("Content-Encoding") or "") == "gzip":
                    data = gzip.decompress(data)
                return data.decode("utf-8", "ignore")

        def fetch(self, url, headers=None, **kw):
            timeout = kw.pop('timeout', 15)
            if _rq is not None:
                if self._session is None:
                    self._session = _rq.Session()
                    self._session.verify = False
                    adapter = _rq.adapters.HTTPAdapter(
                        pool_connections=10, pool_maxsize=10, max_retries=0)
                    self._session.mount('https://', adapter)
                    self._session.mount('http://', adapter)
                r = self._session.get(url, headers=headers, timeout=timeout, **kw)
                r.encoding = 'utf-8'
                return r
            # 纯标准库通道: 返回带 text/content/headers 的轻量对象
            class _R:
                pass
            obj = _R()
            obj.text = self._urllib_get(url, headers, timeout)
            obj.content = obj.text.encode("utf-8", "ignore")
            obj.headers = {}
            return obj

        def log(self, *a, **kw):
            try:
                print("[juchang]", *a)
            except Exception:
                pass

    Spider = _BaseSpider


HOST = "https://www.juchangtv.cc"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")

INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"

# ===================== 分类（照站点导航"频道"行, 线上实证） =====================
CLASSES = [
    {"type_id": "1",  "type_name": "电影"},
    {"type_id": "2",  "type_name": "电视剧"},
    {"type_id": "3",  "type_name": "综艺"},
    {"type_id": "4",  "type_name": "动漫"},
    {"type_id": "20", "type_name": "纪录片"},
    {"type_id": "36", "type_name": "短剧"},
    {"type_id": "38", "type_name": "体育"},
]

# 筛选面板快照(逐字抄网站 filter-list, 与网站逐项一致):
# 类型行逐分类不同 / 地区9 / 年份8 / 排序2(时间,人气) 全分类相同
_TYPES_MAP = {
    "1":  ["喜剧", "爱情", "恐怖", "动作", "科幻", "剧情", "战争", "警匪", "犯罪", "动画",
           "奇幻", "武侠", "冒险", "枪战", "悬疑", "惊悚", "经典", "青春", "文艺", "微电影",
           "古装", "历史", "运动", "农村", "儿童", "网络电影"],
    "2":  ["古装", "言情", "家庭", "犯罪", "科幻", "武侠", "战争", "喜剧", "悬疑", "都市",
           "历史", "谍战", "军旅", "奇幻", "偶像", "律政"],
    "3":  ["真人秀", "脱口秀", "选秀", "晚会", "访谈", "美食", "旅游", "音乐", "文化"],
    "4":  ["热血", "搞笑", "恋爱", "机战", "校园", "魔法", "冒险", "竞技", "治愈", "推理",
           "科幻", "奇幻"],
    "20": ["历史", "自然", "社会", "军事", "科技", "人文", "探案", "美食"],
    "36": ["古装", "重生", "甜宠", "逆袭", "穿越", "战神", "神豪", "都市", "玄幻", "搞笑",
           "反转爽文"],
    "38": ["足球", "篮球", "网球", "台球", "乒乓球", "F1", "综合", "其他"],
}
_AREAS = ["大陆", "香港", "台湾", "美国", "韩国", "日本", "英国", "泰国"]
_YEARS = ["2026", "2025", "2024", "2023", "2022", "2021", "2020"]
_SORTS = [("时间", "time"), ("人气", "hits")]

FILTERS = {}
for _c in CLASSES:
    _tid = _c["type_id"]
    FILTERS[_tid] = [
        {"key": "class", "name": "类型",
         "value": [{"n": "全部", "v": ""}] +
                  [{"n": x, "v": x} for x in _TYPES_MAP.get(_tid, [])]},
        {"key": "area", "name": "地区",
         "value": [{"n": "全部", "v": ""}] +
                  [{"n": x, "v": x} for x in _AREAS]},
        {"key": "year", "name": "年份",
         "value": [{"n": "全部", "v": ""}] +
                  [{"n": x, "v": x} for x in _YEARS]},
        {"key": "by", "name": "排序",
         "value": [{"n": n, "v": v} for n, v in _SORTS]},
    ]


# ===================== 正则 =====================
# 主列表卡片: cover a(title) + ewave-img-wrapper(data-original) + 状态badge
_RE_CARD = re.compile(
    r'<a href="(/v/[^"]+?\.html)" title="([^"]*)">\s*'
    r'<div class="ewave-img-wrapper[^"]*"[^>]*?data-original="([^"]*)"([^>]*)>'
    r'(?:(?!vod-item-title)[\s\S]){0,800}?'
    r'<span class="vod-item-status[^"]*"[^>]*>([^<]*)</span>',
    re.S | re.I)
# 搜索卡片 search-item
_RE_SEARCH_CARD = re.compile(
    r'<a class="search-item-cover" href="(/v/[^"]+?\.html)" title="([^"]*)">\s*'
    r'<div class="ewave-img-wrapper[^"]*"[^>]*?data-original="([^"]*)"([^>]*)>',
    re.S | re.I)
_RE_SEARCH_YEAR = re.compile(
    r'<h3 class="search-item-title[^"]*">\s*<a href="(/v/[^"]+?\.html)" title="[^"]*">[^<]*</a>\s*'
    r'<small class="hidden-xs hidden-sm">([^<]*)</small>',
    re.I)
# 明文总数(实时): 共<span class="ewave-total">89,573</span>个视频
_RE_TOTAL = re.compile(r'ewave-total">([\d,]+)<', re.I)
# 空列表标志
_RE_EMPTY = re.compile(r'ewave-empty', re.I)

# 详情页
_RE_H1 = re.compile(r'<h1[^>]*>([\s\S]{0,200}?)</h1>', re.I)
_RE_OG_PIC = re.compile(r'property="og:image" content="([^"]+)"', re.I)
_RE_PIC_BEFORE_H1 = re.compile(
    r'(?:data-original|src)="(https?://[^"]+)"[^>]*>\s*</a>\s*</div>\s*'
    r'[\s\S]{0,600}?<h1', re.I)
# 元信息 li
_RE_META_LI = re.compile(
    r'<span class="detail-meta-label">([^<]+)</span>\s*'
    r'<span class="detail-meta-value">([\s\S]{0,300}?)</span>', re.S | re.I)
# 简介多重兜底
_RE_INTRO = re.compile(
    r'<em>简介：</em>([\s\S]{0,4000}?)</p>', re.S | re.I)
_RE_META_DESC = re.compile(
    r'<meta[^>]*name=["\']description["\'][^>]*content=["\']([^"\']*)["\']', re.I)
# 类型 tags(h1 后 class 链接)
_RE_TAGS = re.compile(
    r'href="/t/\d+/s/\?class=([^"]+)"', re.I)
# 副标题(标题正下方 detail-en, 网站同源)
_RE_SUB = re.compile(r'<p class="detail-en">([\s\S]{0,200}?)</p>', re.I)

# 线路 tab + 剧集 panel
_RE_TAB = re.compile(
    r'data-target="#(ewave-playlist-panel-\d+)"[^>]*data-label="([^"]+)"'
    r'[^>]*data-play-from="([^"]+)"', re.S | re.I)
_RE_EP = re.compile(
    r'<a[^>]*href="(/p/[^"]+?\.html)"[^>]*title="([^"]*)"[^>]*>', re.I)

# 播放页 catalog
_RE_CATALOG = re.compile(
    r'<script type="application/json" data-play-catalog>([\s\S]*?)</script>', re.I)
_RE_SHELL = re.compile(
    r'id="player-shell"[^>]*data-vod="(\d+)"[^>]*data-sid="(\d+)"[^>]*data-nid="(\d+)"',
    re.S | re.I)


# ===================== 首页抢跑(首屏铁律: homeVideoContent 缓存优先, 后台预热) =====================
_MODULE_DATA = {"home": None, "ts": 0.0}
_WARM_LOCK = threading.Lock()
_WARM_EVENT = threading.Event()


def _module_warm():
    """后台线程预抓首页推荐; 失败静默重试, 全程不阻塞 exec。"""
    for _ in range(3):
        try:
            sp = Spider()
            sp.init("")
            html = sp._fetch(sp.site_url + "/", timeout=30)
            vids = sp._extract_cards(html)
            if vids:
                _MODULE_DATA["home"] = vids
                _MODULE_DATA["ts"] = time.time()
                break
        except Exception:
            pass
        time.sleep(2)
    _WARM_EVENT.set()


class Spider(Spider):

    def getName(self):
        return "剧场TV"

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
        }
        self._play_cache = {}
        self._cat_cache = {}   # vod -> (ts, lines) TTL 300s, 减重复 catalog 请求
        self.log("init: site=%s" % self.site_url)

    def _fetch(self, url, timeout=30, headers=None, retries=2):
        h = dict(self.headers)
        if headers:
            h.update(headers)
        last = ""
        for i in range(retries + 1):
            try:
                rsp = self.fetch(url, headers=h, timeout=timeout)
                if hasattr(rsp, "text"):
                    last = rsp.text or ""
                elif hasattr(rsp, "content"):
                    last = rsp.content.decode("utf-8", "ignore")
                else:
                    last = str(rsp)
                if last:
                    return last
            except Exception as e:
                self.log("fetch FAIL %s -> %s" % (url, e))
            if i < retries:
                time.sleep(0.8)
        return last

    def _post_json(self, url, payload, referer):
        """带 Origin/Referer 的 JSON POST(播放取流专用, token 绑定 UA+IP)。
        真机基类 fetch 可能不支持 POST → 标准库 urllib 兜底(不验证证书)。"""
        h = {
            "User-Agent": UA,
            "Content-Type": "application/json",
            "Origin": self.site_url,
            "Referer": referer,
            "Accept": "application/json, text/plain, */*",
            "X-Requested-With": "XMLHttpRequest",
        }
        body = json.dumps(payload).encode("utf-8")

        def _parse(text):
            try:
                return json.loads(text)
            except Exception:
                return {}

        # 通道1: 壳子 fetch(带 data; 注意壳子 fetch 可能是 GET — 只有 code==0 才采纳)
        try:
            rsp = self.fetch(url, headers=h, timeout=15, data=body)
            text = ""
            if hasattr(rsp, "text"):
                text = rsp.text or ""
            elif hasattr(rsp, "content"):
                text = rsp.content.decode("utf-8", "ignore")
            else:
                text = str(rsp)
            j = _parse(text)
            if j.get("code") == 0:
                return j
            self.log("post#1 code=%s msg=%s → 改走 urllib POST" % (
                j.get("code"), j.get("msg")))
        except Exception as e:
            self.log("post#1 FAIL %s -> %s" % (url, e))

        # 通道2: 标准库 urllib(真机可用)
        try:
            import ssl
            import urllib.request
            ctx = ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
            req = urllib.request.Request(url, data=body, headers=h, method="POST")
            with urllib.request.urlopen(req, timeout=15, context=ctx) as r:
                text = r.read().decode("utf-8", "ignore")
            if text:
                return _parse(text)
        except Exception as e:
            self.log("post#2 FAIL %s -> %s" % (url, e))
        return {}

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

    def _pic_fallback(self, block):
        """data-original 为空时, 从 style background-image 多CDN兜底链提取首个 http URL。"""
        try:
            m = re.search(r'url\(&quot;(https?://[^&]+)&quot;\)', block)
            if m:
                return m.group(1)
            m = re.search(r'url\((https?://[^)]+)\)', block)
            if m:
                return m.group(1)
        except Exception:
            pass
        return ""

    def _extract_cards(self, html):
        """主列表卡片(cover+title+图+状态角标)。首页/分类页同构。"""
        videos = []
        seen = set()
        if not html:
            self.log("  HTML 为空")
            return videos
        matches = _RE_CARD.findall(html)
        self.log("  完整卡片: %d 条" % len(matches))
        for href, title, pic, style, status in matches:
            href = href.replace("&amp;", "&")
            if href in seen:
                continue
            seen.add(href)
            pic = pic.replace("&amp;", "&") or self._pic_fallback(style)
            videos.append({
                "vod_id":      href,
                "vod_name":    self._clean(title)[:100],
                "vod_pic":     self._fix_url(pic),
                "vod_remarks": self._clean(status),
            })
        return videos

    def _extract_search_cards(self, html):
        """搜索结果卡片(search-item 结构, 年份在 title small)。"""
        videos = []
        seen = set()
        if not html:
            return videos
        matches = _RE_SEARCH_CARD.findall(html)
        years = dict(_RE_SEARCH_YEAR.findall(html))
        self.log("  搜索卡片: %d 条" % len(matches))
        for href, title, pic, style in matches:
            href = href.replace("&amp;", "&")
            if href in seen:
                continue
            seen.add(href)
            y = years.get(href, "")
            pic = pic.replace("&amp;", "&") or self._pic_fallback(style)
            videos.append({
                "vod_id":      href,
                "vod_name":    self._clean(title)[:100],
                "vod_pic":     self._fix_url(pic),
                "vod_remarks": y if y else "",
            })
        return videos

    def _page_count(self, total):
        """pagecount = ceil(total/24), 与网站分页大小一致。"""
        try:
            return max(1, int(math.ceil(int(total) / 24.0)))
        except Exception:
            return 1

    # ===================== 首屏 =====================
    def homeContent(self, filter=False):
        return {"class": CLASSES, "filters": FILTERS}

    def homeVideoContent(self):
        # 0) 抢跑/缓存数据(60s 内直接秒回)
        mv = _MODULE_DATA.get("home")
        if mv and (time.time() - _MODULE_DATA.get("ts", 0)) < 60:
            self.log("home 使用缓存 %d 条" % len(mv))
            return {"list": mv}
        # 0.5) 抢跑未就绪: 0.2s 短轮询等(最多 4s, 数据一到立即放行)
        if not _WARM_EVENT.is_set():
            for _ in range(20):
                d = _MODULE_DATA.get("home")
                if d:
                    return {"list": d}
                if _WARM_EVENT.is_set():
                    break
                time.sleep(0.2)
        # 1) 现场抓取
        html = self._fetch(self.site_url + "/", timeout=25)
        self.log("home HTML 长度: %d" % len(html))
        videos = self._extract_cards(html)
        if videos:
            with _WARM_LOCK:
                _MODULE_DATA["home"] = videos
                _MODULE_DATA["ts"] = time.time()
        self.log("  首页最终: %d 条" % len(videos))
        return {"list": videos}

    # ===================== 分类 =====================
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

        q = urllib.parse.quote
        has_filter = any(extend.get(k) for k in ("class", "area", "year", "by"))
        if has_filter:
            # 组合筛选: /t/{tid}/s/?class=X&area=Y&year=Z&by=W&page=N (顺序照站点 href)
            params = []
            if extend.get("class"):
                params.append("class=" + q(str(extend["class"])))
            if extend.get("area"):
                params.append("area=" + q(str(extend["area"])))
            if extend.get("year"):
                params.append("year=" + q(str(extend["year"])))
            if extend.get("by"):
                params.append("by=" + q(str(extend["by"])))
            params.append("page=%d" % page)
            url = "%s/t/%s/s/?%s" % (self.site_url, tid, "&".join(params))
        else:
            # 无筛选: /t/{tid}/ 或 /t/{tid}/?page=N
            url = "%s/t/%s/%s" % (self.site_url, tid,
                                  ("?page=%d" % page) if page > 1 else "")
        self.log("category: %s" % url)
        html = self._fetch(url)
        self.log("  HTML 长度: %d" % len(html))

        videos = self._extract_cards(html)
        if not videos and page > 1 and _RE_EMPTY.search(html):
            self.log("  站点空页(未找到相关数据), 与网站行为一致")

        # 明文总数实时读 — 网站一更新这里立即同步
        m = _RE_TOTAL.search(html)
        total = int(m.group(1).replace(",", "")) if m else len(videos)
        pagecount = self._page_count(total)
        self.log("  最终: %d 条, total=%s, pagecount=%d" % (len(videos), total, pagecount))

        return {
            "list": videos, "page": page, "pagecount": pagecount,
            "limit": 24, "total": total,
        }

    # ===================== 搜索 =====================
    def searchContent(self, key, quick, pg="1"):
        page = int(pg) if pg else 1
        keyword = urllib.parse.quote(key)
        url = "%s/search?wd=%s&page=%d" % (self.site_url, keyword, page)
        self.log("search: %s" % url)
        html = self._fetch(url)
        self.log("  HTML 长度: %d" % len(html))
        videos = self._extract_search_cards(html)

        m = _RE_TOTAL.search(html)
        total = int(m.group(1).replace(",", "")) if m else len(videos)
        pagecount = self._page_count(total)
        return {
            "list": videos, "page": page, "pagecount": pagecount,
            "limit": 24, "total": total,
        }

    def searchContentPage(self, key, quick, pg="1"):
        return self.searchContent(key, quick, pg)

    # ===================== 详情 =====================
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

        # 标题: H1 = 片名（2026·电视剧） → 去括号尾巴
        name = ""
        try:
            m = _RE_H1.search(html)
            if m:
                name = self._clean(m.group(1))
        except Exception:
            pass
        if not name:
            try:
                m = re.search(r"<title>([^<]*)</title>", html)
                if m:
                    name = self._clean(m.group(1).split("_")[0].split("-")[0])
            except Exception:
                pass
        name = re.sub(r"[（(][^）)]*[）)]\s*$", "", name).strip() or vod_id

        # 封面: og:image 兜底 h1 前最近图
        pic = ""
        try:
            m = _RE_OG_PIC.search(html)
            if m:
                pic = m.group(1)
        except Exception:
            pass
        if not pic:
            try:
                m = _RE_PIC_BEFORE_H1.search(html)
                if m:
                    pic = m.group(1)
            except Exception:
                pass

        # 类型 tags (h1 后 class 链接)
        vod_class = ""
        try:
            tags = [urllib.parse.unquote(t) for t in _RE_TAGS.findall(html)]
            if tags:
                vod_class = ",".join(tags)
        except Exception:
            pass

        # 元信息: 主演/状态/地区/上映时间/语言
        metas = {}
        try:
            for mm in _RE_META_LI.finditer(html):
                metas[mm.group(1).strip()] = self._clean(mm.group(2))
        except Exception:
            pass
        actor = metas.get("主演", "")
        director = metas.get("导演", "")
        remarks = metas.get("状态", "")
        vod_area = metas.get("地区", "")
        vod_year = metas.get("上映时间", "")
        vod_lang = metas.get("语言", "")

        # 副标题: 网站 h1 正下方 detail-en(别名行, 网站同源); 空时兜底状态
        vod_sub = ""
        try:
            m = _RE_SUB.search(html)
            if m:
                vod_sub = self._clean(m.group(1))
        except Exception:
            pass
        if not vod_sub:
            vod_sub = remarks

        # 简介
        content = ""
        try:
            m = _RE_INTRO.search(html)
            if m:
                content = self._clean(m.group(1))
        except Exception:
            pass
        if not content:
            try:
                m = _RE_META_DESC.search(html)
                if m:
                    content = self._clean(m.group(1))
            except Exception:
                pass
        content = (INTRO_PREFIX + "\n" + content) if content else INTRO_PREFIX

        # ===== 线路与剧集 =====
        # 线路名: 详情页 tabs data-label 按 DOM 顺序 = 网站显示顺序;
        # 剧集: 其他 panel 是懒加载(HTML 里空) → 必须调 API catalog 全量拿:
        #   GET /api/v2/vods/{vod}/play → {code:0,data:{lines:[{line_id,play_from,episodes[]}]}},
        #   lines 数组顺序 = tab 顺序(sid = index+1, 已实测逐项对齐)
        tabs = _RE_TAB.findall(html)
        self.log("  线路tab: %d 条" % len(tabs))
        if not tabs:
            return {"list": []}

        vm = re.search(r'data-vod="(\d+)"', html)
        if not vm:
            vm = re.search(r'data-vod-rating="(\d+)"', html)
        if not vm:
            vm = re.match(r'[^\d]*(\d+)', vod_id.split("/v/")[-1])
        vod = vm.group(1) if vm else ""
        lines = self._get_catalog(vod) if vod else []
        self.log("  catalog: vod=%s 线路%d 条" % (vod, len(lines)))

        play_from = []
        play_url = []
        for i, (panel_id, label, pfrom) in enumerate(tabs):
            sid = i + 1
            ln = lines[sid - 1] if sid <= len(lines) else None
            eps = []
            if ln:
                # API catalog: episode_no 即 nid, 链接 /p/{vod}-{sid}-{nid}.html
                for e in (ln.get("episodes") or []):
                    try:
                        nid = int(e.get("episode_no") or 0)
                    except Exception:
                        continue
                    if nid < 1:
                        continue
                    ename = self._clean(e.get("episode_name") or "") or ("第%02d集" % nid)
                    eps.append("%s$/p/%s-%d-%d.html" % (ename, vod, sid, nid))
            else:
                # catalog 缺该线路 → 回退解析 HTML panel(panel-1 常有实体链接)
                pi = html.find('id="%s"' % panel_id)
                if pi >= 0:
                    nxt = html.find('id="ewave-playlist-panel-', pi + 10)
                    seg = html[pi:nxt] if nxt > pi else html[pi:pi + 60000]
                    seen = set()
                    for ehref, etitle in _RE_EP.findall(seg):
                        ehref = ehref.replace("&amp;", "&")
                        if ehref in seen:
                            continue
                        seen.add(ehref)
                        eps.append("%s$%s" % (self._clean(etitle) or "第1集", ehref))
            if not eps:
                continue
            play_from.append(self._clean(label) or pfrom)
            play_url.append("#".join(eps))
        self.log("  线路: %s" % play_from)
        self.log("  各线路集数: %s" % [u.count("#") + 1 for u in play_url])

        if not play_from:
            return {"list": []}

        return {"list": [{
            "vod_id": vod_id,
            "vod_name": name,
            "vod_pic": pic,
            "vod_content": content,
            "vod_actor": actor,
            "vod_director": director,
            "vod_sub": vod_sub,
            "vod_alias": vod_sub,
            "vod_remarks": remarks or ("%d条线路" % len(play_from)),
            "vod_area": vod_area,
            "vod_year": vod_year,
            "vod_lang": vod_lang,
            "type_name": vod_class,
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url":  "$$$".join(play_url),
        }]}

    # ===================== 播放 =====================
    def playerContent(self, flag, id, vipFlags):
        play_page = id if id.startswith("http") else self._fix_url(id)
        self.log("player: %s (flag=%s)" % (play_page, flag))

        now = int(time.time())
        if play_page in self._play_cache:
            ts, res = self._play_cache[play_page]
            if now - ts < 600:
                return res

        header = {"User-Agent": UA}   # m3u8 裸请求可达(302→playlist), 严禁 Referer
        res = self._resolve_play(play_page, header)
        self._play_cache[play_page] = (now, res)
        return res

    def _get_catalog(self, vod):
        """全线路剧集 catalog(TTL 300s): GET /api/v2/vods/{vod}/play。
        失败兜底: 播放页内嵌 data-play-catalog。"""
        if not vod:
            return []
        now = time.time()
        try:
            ts, lines = self._cat_cache.get(vod, (0, []))
            if lines and now - ts < 300:
                return lines
        except Exception:
            pass
        # 通道1: catalog API
        try:
            r = self._fetch("%s/api/v2/vods/%s/play" % (self.site_url, vod),
                            timeout=15, retries=1)
            j = json.loads(r)
            if j.get("code") == 0:
                lines = (j.get("data") or {}).get("lines") or []
                if lines:
                    self._cat_cache[vod] = (now, lines)
                    return lines
        except Exception as e:
            self.log("catalog API FAIL %s" % e)
        # 通道2: 播放页内嵌 catalog(第一集播放页)
        try:
            html = self._fetch("%s/p/%s-1-1.html" % (self.site_url, vod),
                               timeout=15, retries=1)
            cm = _RE_CATALOG.search(html)
            if cm:
                cat = json.loads(cm.group(1))
                lines = cat.get("lines") or []
                if lines:
                    self._cat_cache[vod] = (now, lines)
                    return lines
        except Exception as e:
            self.log("catalog HTML FAIL %s" % e)
        return []

    def _resolve_play(self, play_page, header):
        """播放 BOSS 链: URL 提取 vod/sid/nid → catalog(url_id) →
        ticket(Origin!) → resolve → play_url。失败兜底 parse=1 嗅探。"""
        pm = re.search(r'/p/(\d+)-(\d+)-(\d+)\.html', play_page)
        if pm:
            vod, sid, nid = pm.group(1), max(1, int(pm.group(2))), max(1, int(pm.group(3)))
            lines = self._get_catalog(vod)
            line = lines[sid - 1] if sid <= len(lines) else None
            if line is None and lines:
                # sid 越界兜底: 按 line_id 匹配, 再退首线路
                for ln in lines:
                    try:
                        if int(ln.get("line_id") or 0) == sid:
                            line = ln
                            break
                    except Exception:
                        pass
                if line is None:
                    line = lines[0]
            if line:
                ep = None
                for e in (line.get("episodes") or []):
                    try:
                        if int(e.get("episode_no") or 0) == nid:
                            ep = e
                            break
                    except Exception:
                        pass
                if ep is None and (line.get("episodes") or []):
                    ep = line["episodes"][0]
                if ep and int(ep.get("url_id") or 0) > 0:
                    url_id = int(ep["url_id"])
                    line_id = int(line.get("line_id") or 0)
                    src_vod = int(line.get("source_vod_id") or vod)
                    self.log("  ticket: vod=%s line=%s url=%s" % (vod, line_id, url_id))
                    tj = self._post_json(
                        "%s/api/v2/vods/%s/play/ticket" % (self.site_url, vod),
                        {"vod_id": int(vod), "line_id": line_id,
                         "url_id": url_id, "source_vod_id": src_vod},
                        play_page)
                    if tj.get("code") == 0 and tj.get("data", {}).get("token"):
                        token = tj["data"]["token"]
                        rj = self._post_json(
                            "%s/api/v2/play/resolve" % self.site_url,
                            {"token": token}, play_page)
                        if rj.get("code") == 0 and rj.get("data", {}).get("play_url"):
                            pu = rj["data"]["play_url"].replace("\\/", "/")
                            self.log("  => 播放直链: %s" % pu[:160])
                            return {"parse": 0, "playUrl": "", "url": pu,
                                    "header": header}
                        self.log("  resolve 失败: %s" % str(rj.get("msg")))
                    else:
                        self.log("  ticket 失败: %s" % str(tj.get("msg")))
                else:
                    self.log("  该线路无此集(url_id 无)")
            else:
                self.log("  catalog 无线路")

        # 兜底: 交 TVBox 嗅探
        self.log("  => parse=1 嗅探兜底")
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
            content = getattr(rsp, "content", None)
            if content is None:
                content = str(rsp).encode("utf-8", "ignore")
            try:
                ctype = rsp.headers.get("Content-Type", "") or ""
            except Exception:
                ctype = ""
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


# ===================== exec 抢跑启动（放在类定义之后, 保证 Spider 已就绪） =====================
try:
    _t = threading.Thread(target=_module_warm)
    _t.setDaemon(True)
    _t.start()
except Exception:
    _WARM_EVENT.set()
