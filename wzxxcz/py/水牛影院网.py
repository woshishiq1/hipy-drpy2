# coding=utf-8
"""
水牛影院网 imageworksdigital.com | TVBox Python 爬虫 
关键:
  - MacCMS10 + mytheme 模板, 自定义混淆路由: 分类 /uwpvmd/{tid}[-page].html,
    影片 /woqctn/{id}.html, 播放 /play/{id}-{from}-{part}.html
  - search.php 有 JS Cookie 验证 (idc_search_browser + _idc_pass), Python 侧种 Cookie 绕过
  - 筛选走 search.php?searchtype=5&tid=X&area/year/yuyan/order (5维, 类型=子分类tid跳转)
  - 详情播放页 var now="<明文直链>" 直接 parse:0 播放, 跨多CDN裸UA
  - 简介添加 INTRO_PREFIX; 短剧 tid=29 提升为一级分类 (不放电视剧下)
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
                print("[iw]", *a)
            except Exception:
                pass

    Spider = _BaseSpider


HOST = "https://imageworksdigital.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
DEFAULT_PIC = HOST + "/templets/default/images/img/load.png"

INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"

# JS Cookie 验证: 挑战页 document.cookie="idc_search_browser=<值>; Max-Age=1800; Path=/; SameSite=Lax"
# 固定字面量 (挑战页源码), 带上即验证通过; _idc_pass 随机时间戳
_SEARCH_COOKIE = "idc_search_browser=1720ff75a7ee8f730048ac31c3970246"

# 一级分类: 短剧 tid=29 / AI漫剧 tid=39 独立一级, 不塞电视剧下
CLASSES = [
    {"type_id": "1",  "type_name": "电影"},
    {"type_id": "2",  "type_name": "电视剧"},
    {"type_id": "29", "type_name": "短剧"},
    {"type_id": "39", "type_name": "AI漫剧"},
    {"type_id": "3",  "type_name": "综艺"},
    {"type_id": "4",  "type_name": "动漫"},
]

# 分类 tid 的中文名 (用于筛选参数透传与类型映射)
_TID_NAME = {
    "1": "电影", "2": "电视剧", "3": "综艺", "4": "动漫",
    "5": "动作片", "6": "喜剧片", "7": "爱情片", "8": "科幻片",
    "9": "恐怖片", "10": "剧情片", "11": "战争片", "12": "纪录片",
    "13": "国产剧", "14": "香港剧", "15": "台湾剧", "16": "欧美剧",
    "25": "韩国剧", "26": "日本剧", "27": "泰国剧", "28": "海外剧",
    "29": "短剧", "30": "大陆综艺", "31": "港台综艺", "32": "日韩综艺",
    "33": "欧美综艺", "34": "大陆动漫", "35": "日本动漫", "36": "欧美动漫",
    "37": "海外动漫", "38": "动画片", "39": "AI漫剧",
}

# 类型筛选: 每个一级分类的"类型"行 = 子分类 tid 跳转 (按网站真实顺序)
_TYPE_SUBTIDS = {
    "1":  [("5", "动作片"), ("6", "喜剧片"), ("7", "爱情片"), ("8", "科幻片"),
           ("9", "恐怖片"), ("10", "剧情片"), ("11", "战争片"), ("12", "纪录片")],
    "2":  [("13", "国产剧"), ("14", "香港剧"), ("15", "台湾剧"), ("16", "欧美剧"),
           ("25", "韩国剧"), ("26", "日本剧"), ("27", "泰国剧"), ("28", "海外剧"),
           ("29", "短剧"), ("39", "AI漫剧")],
    "3":  [("30", "大陆综艺"), ("31", "港台综艺"), ("32", "日韩综艺"), ("33", "欧美综艺")],
    "4":  [("34", "大陆动漫"), ("35", "日本动漫"), ("36", "欧美动漫"),
           ("37", "海外动漫"), ("38", "动画片")],
    "29": [("39", "AI漫剧"), ("13", "国产剧"), ("14", "香港剧"), ("15", "台湾剧"),
           ("16", "欧美剧"), ("25", "韩国剧"), ("26", "日本剧"), ("27", "泰国剧"),
           ("28", "海外剧"), ("29", "短剧")],
    "39": [("39", "AI漫剧"), ("13", "国产剧"), ("14", "香港剧"), ("15", "台湾剧"),
           ("16", "欧美剧"), ("25", "韩国剧"), ("26", "日本剧"), ("27", "泰国剧"),
           ("28", "海外剧"), ("29", "短剧")],
}

_AREAS = [("大陆", "大陆"), ("香港", "香港"), ("台湾", "台湾"), ("日本", "日本"),
          ("韩国", "韩国"), ("欧美", "欧美"), ("泰国", "泰国"), ("其他", "其他")]
_YEARS = [(str(y), str(y)) for y in range(2026, 2011, -1)] + [("2010", "2010")]
_YUYAN = [("国语", "国语"), ("粤语", "粤语"), ("英语", "英语"), ("日语", "日语"),
          ("韩语", "韩语"), ("泰语", "泰语"), ("法语", "法语")]
_SORTS = [("time", "时间"), ("hit", "人气"), ("commend", "评分")]

# 筛选面板: 顺序=类型→地区→年份→语言→排序 (与网站逐行一致)
FILTERS = {}
for c in CLASSES:
    tid = c["type_id"]
    FILTERS[tid] = [
        {"key": "class", "name": "类型",
         "value": [{"n": "全部", "v": tid}] +
                  [{"n": n, "v": v} for v, n in _TYPE_SUBTIDS.get(tid, []) if v != tid]},
        {"key": "area", "name": "地区",
         "value": [{"n": "全部", "v": ""}] + [{"n": n, "v": v} for v, n in _AREAS]},
        {"key": "year", "name": "年份",
         "value": [{"n": "全部", "v": ""}] + [{"n": n, "v": v} for v, n in _YEARS]},
        {"key": "yuyan", "name": "语言",
         "value": [{"n": "全部", "v": ""}] + [{"n": n, "v": v} for v, n in _YUYAN]},
        {"key": "order", "name": "排序",
         "value": [{"n": n, "v": v} for v, n in _SORTS]},
    ]


# ===================== 正则 =====================
_RE_CARD = re.compile(
    r'<a class="myui-vodlist__thumb[^"]*"[^>]*href="(/woqctn/\d+\.html)"[^>]*'
    r'title="([^"]+)"[^>]*data-original="([^"]+)"', re.S | re.I)
_RE_CARD2 = re.compile(
    r'href="(/woqctn/\d+\.html)"[^>]*title="([^"]+)"', re.I)
_RE_PIC = re.compile(r'data-original="([^"]+)"', re.I)
_RE_REMARK = re.compile(r'class="pic-text[^"]*"[^>]*>([^<]+)', re.I)
_RE_TAIL = re.compile(r'/uwpvmd/\d+-([0-9]+)\.html">尾页')
_RE_SEARCH_TAIL = re.compile(r'page=([0-9]+)[^"]*"[^>]*>尾页|>([0-9]+)</a></li>\s*</ul>')

_RE_H1 = re.compile(r'<h1 class="title[^"]*">([\s\S]*?)</h1>', re.I)
_RE_PIC_ID = re.compile(r'/upload/vod/[^\s"\']+\.(?:jpg|png|webp)', re.I)
_RE_INTRO = re.compile(
    r'<p class="desc text-collapse[^"]*">\s*<span class="left text-muted">简介：</span>\s*'
    r'<span class="sketch[^"]*">([\s\S]*?)<', re.S | re.I)
_RE_JQ = re.compile(
    r'<h3 class="title">剧情介绍</h3>[\s\S]*?<div class="tab-content myui-panel_bd">([\s\S]*?)</div>',
    re.S | re.I)
_RE_META_DESC = re.compile(
    r'<meta[^>]*name="description"[^>]*content="([^"]*)"', re.I)
# 字段值区: 从"字段：</span>"后到下一个字段标签或</p>为止 (主演/导演是多个<a>并列)
_RE_FIELD = re.compile(
    r'<span class="text-muted[^"]*">(导演|主演|更新|类型|地区|年份|语言)：?</span>'
    r'([\s\S]*?)(?=<span class="text-muted|</p>)', re.I)
_RE_UPD_EP = re.compile(r'<font[^>]*>\s*(更新至第?\d+集|全\d+集|HD[^<]*|完结)\s*</font>', re.I)
_RE_BRANCH = re.compile(r'id="rating"[\s\S]{0,600}?class="branch">\s*([\d.]+)\s*<', re.I)
_RE_PIC_TAG = re.compile(r'class="pic-tag[^"]*"[^>]*>\s*([\d.]+)\s*<', re.I)
_RE_SCORE = re.compile(r'<span class="left text-muted">评分：</span>', re.I)

_RE_TABS = re.compile(r'<li><a href="#playlist\d+"[^>]*>([^<]+)</a></li>', re.I)
# 每个线路 pane: <div id="playlistN" ...> ... <ul class="myui-content__list sort-list ..."> ... </ul>
_RE_PANE = re.compile(
    r'<div id="playlist(\d+)"[^>]*>([\s\S]*?)</ul>', re.I | re.S)
_RE_EP = re.compile(
    r'<a title="([^"]*)" href="/play/(\d+)-(\d+)-(\d+)\.html"', re.I)
_RE_NOW = re.compile(r'var now="([^"]+)"', re.I)
_RE_PN = re.compile(r'var pn="([^"]+)"', re.I)
_RE_CHALLENGE = re.compile(r'idc_search_browser=([a-f0-9]+)')

# ===== 成人/伦理片精准过滤 (用户铁律①: 过滤但绝不误杀正常片) =====
# 精准成人词: 大样本868片名验证过, 只命中真成人片
_ADULT_WORDS = [
    "女优", "人妻", "啪啪", "做爱", "性爱", "成人", "偷拍", "自慰", "口交",
    "肛交", "调教", "痴女", "熟女", "巨乳", "美乳", "翘臀", "制服诱惑",
    "内衣", "裸体", "全裸", "艳星", "淫", "av女", "成人向",
]
# 弱词单独出现不算 (伦理/奸/姐/妹/母 会误杀正常剧, 只在与强成人词共现时才过滤)
_ADULT_STRICT = re.compile("|".join(re.escape(w) for w in _ADULT_WORDS), re.I)
# 白名单: 明确正常内容, 即使含弱词也保留 (防误杀)
_ADULT_WHITELIST = re.compile(r"动态漫|动画|动漫|全集|第\d+集|纪录片|综艺|卡通|儿童|动漫|电视剧", re.I)


class Spider(Spider):

    def getName(self):
        return "水牛影院"

    def init(self, extend=""):
        try:
            self.extend = json.loads(extend) if extend else {}
        except Exception:
            self.extend = {}
        self.site_url = (self.extend.get("site") or HOST).rstrip("/")
        self.headers = {
            "User-Agent": UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9",
            "Referer": self.site_url + "/",
        }
        self.search_cookie = self.extend.get("search_cookie") or _SEARCH_COOKIE
        self._play_cache = {}
        self.log("init site=%s" % self.site_url)

    # ---------- 网络 ----------
    def _fetch(self, url, timeout=20, use_search_cookie=False):
        h = dict(self.headers)
        if use_search_cookie or "search.php" in url:
            h["Cookie"] = self.search_cookie
        sep = "&" if "?" in url else "?"
        # 首次请求带 _idc_pass 时间戳, 一步过 JS Cookie 验证
        u = url + sep + "_idc_pass=" + str(int(time.time() * 1000))
        try:
            rsp = self.fetch(u, headers=h, timeout=timeout)
            text = rsp.text if hasattr(rsp, "text") else \
                (rsp.content.decode("utf-8", "ignore") if hasattr(rsp, "content") else str(rsp))
            # 仍挑战: 从挑战页提取 cookie 值重试 (最多2次, 放宽识别兼容真机文本差异)
            for _ in range(2):
                if not any(k in text for k in ("请稍候", "正在验证", "idc_search_browser", "启用 JavaScript")):
                    break
                mc = _RE_CHALLENGE.search(text)
                if not mc:
                    break
                self.search_cookie = "idc_search_browser=" + mc.group(1)
                h["Cookie"] = self.search_cookie
                self.log("更新验证Cookie: %s" % self.search_cookie[:40])
                rsp2 = self.fetch(u, headers=h, timeout=timeout)
                text = rsp2.text if hasattr(rsp2, "text") else \
                    (rsp2.content.decode("utf-8", "ignore") if hasattr(rsp2, "content") else str(rsp2))
            return text
        except Exception as e:
            self.log("fetch FAIL %s -> %s" % (url[:80], e))
            return ""

    def _fix_url(self, u):
        if not u:
            return ""
        u = u.strip().replace("&amp;", "&")
        if u.startswith("//"):
            return "https:" + u
        if u.startswith("http"):
            return u
        if u.startswith("/"):
            return self.site_url + u
        return urllib.parse.urljoin(self.site_url + "/", u)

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

    @staticmethod
    def _uniq(seq):
        seen, out = set(), []
        for x in seq:
            if x not in seen:
                seen.add(x)
                out.append(x)
        return out

    def _extract_videos(self, html):
        videos = []
        if not html:
            return videos
        cards = _RE_CARD.findall(html)
        if cards:
            # 卡片: href,title,pic; remark 按相同顺序近似对应
            remarks = [self._clean(x) for x in _RE_REMARK.findall(html)]
            for i, (href, title, pic) in enumerate(cards):
                videos.append({
                    "vod_id": href,
                    "vod_name": self._clean(title)[:100],
                    "vod_pic": self._fix_url(pic) or DEFAULT_PIC,
                    "vod_remarks": remarks[i] if i < len(remarks) else "",
                })
            return self._uniq_by_id(videos)
        # 兜底: href+title 分离
        raw = _RE_CARD2.findall(html)
        pics = _RE_PIC.findall(html)
        vids = []
        for i, (href, title) in enumerate(raw):
            vids.append({
                "vod_id": href,
                "vod_name": self._clean(title)[:100],
                "vod_pic": self._fix_url(pics[i]) if i < len(pics) else DEFAULT_PIC,
                "vod_remarks": "",
            })
        return self._uniq_by_id(vids)

    @staticmethod
    def _uniq_by_id(videos):
        seen, out = set(), []
        for v in videos:
            if v["vod_id"] in seen:
                continue
            seen.add(v["vod_id"])
            out.append(v)
        return out

    def _filter_adult(self, videos):
        """铁律①: 过滤成人/伦理片, 绝不误杀正常片。
        精准黑名单含强成人词才过滤; 白名单(动画/剧集/综艺等)豁免防误杀。"""
        if not self.extend.get("filter_adult", True):
            return videos
        kept = []
        for v in videos:
            nm = v.get("vod_name", "")
            if _ADULT_STRICT.search(nm) and not _ADULT_WHITELIST.search(nm):
                self.log("  过滤成人片: %s" % nm[:30])
                continue
            kept.append(v)
        return kept

    def _tail_page(self, html, is_search=False):
        if not html:
            return 1
        ms = _RE_TAIL.findall(html)
        if ms:
            try:
                return max(int(x) for x in ms)
            except Exception:
                pass
        # 搜索页: 优先取"尾页"链接的 page 值 (真尾页, 数字页码只显示前几页)
        if is_search:
            tail = re.findall(r'href="[^"]*[?&]page=(\d+)[^"]*"[^>]*>尾页', html)
            if tail:
                return max(int(x) for x in tail)
            pages = re.findall(r'href="[^"]*[?&]page=(\d+)[^"]*"[^>]*>\d+</a>', html)
            if pages:
                return max(int(x) for x in pages)
        return 1

    # ---------- TVBox 接口 ----------
    def homeContent(self, filter=False):
        return {"class": CLASSES, "filters": FILTERS}

    def homeVideoContent(self):
        html = self._fetch(self.site_url + "/")
        return {"list": self._filter_adult(self._extract_videos(html))}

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

        tname = _TID_NAME.get(str(tid), "")
        cls = extend.get("class")
        # 类型筛选 = 子分类tid跳转: class=v 是子分类tid, 直接改 tid
        eff_tid = str(cls) if cls and str(cls).isdigit() else str(tid)
        has_filter = any(extend.get(k) for k in ("area", "year", "yuyan", "order"))
        if not has_filter:
            # 无筛选: 走原生分类页 /uwpvmd/{tid}[-page].html, 无Cookie验证, 真机秒开不卡
            url = "%s/uwpvmd/%s%s.html" % (
                self.site_url, eff_tid, ("" if page <= 1 else "-%d" % page))
            is_search = False
        else:
            # 仅筛选走 search.php (带JS Cookie验证绕过)
            params = {"searchtype": "5", "tid": eff_tid, "page": str(page)}
            for k in ("area", "year", "yuyan", "order"):
                if extend.get(k):
                    params[k] = extend[k]
            url = "%s/search.php?%s" % (self.site_url, urllib.parse.urlencode(params))
            is_search = True
        self.log("category tid=%s pg=%s f=%s -> %s" % (tid, page, extend, url))
        html = self._fetch(url)
        videos = self._filter_adult(self._extract_videos(html))
        pagecount = self._tail_page(html, is_search=is_search)
        if not pagecount:
            pagecount = page
        # 数量实时同步: 尾页实时透传, 每页固定48条, 末页按实际修正
        limit = 48
        total = pagecount * limit
        if len(videos) < limit and page == pagecount:
            total = (pagecount - 1) * limit + len(videos)
        self.log("  -> %d条 尾页=%d total=%d" % (len(videos), pagecount, total))
        return {"list": videos, "page": page, "pagecount": pagecount,
                "limit": limit, "total": total}

    def searchContent(self, key, quick, pg="1"):
        page = int(pg) if pg else 1
        params = {"searchword": urllib.parse.unquote(key), "page": str(page)}
        url = "%s/search.php?%s" % (self.site_url, urllib.parse.urlencode(params))
        html = self._fetch(url)
        videos = self._filter_adult(self._extract_videos(html))
        return {"list": videos, "page": page,
                "pagecount": self._tail_page(html, is_search=True) or 1,
                "limit": 48, "total": 9999}

    def searchContentPage(self, key, quick, pg="1"):
        return self.searchContent(key, quick, pg)

    def detailContent(self, ids):
        if not ids:
            return {"list": []}
        vid = str(ids[0])
        url = vid if vid.startswith("http") else self._fix_url(vid)
        m = re.search(r"/woqctn/(\d+)\.html", url)
        vmid = m.group(1) if m else vid
        html = self._fetch(url)
        if not html:
            return {"list": []}

        # 标题 + 副标题(更新至第X集/全X集, 网站h1的font标签)
        name, subtitle = "", ""
        m = _RE_H1.search(html)
        if m:
            name = self._clean(m.group(1))
        if not name:
            m = re.search(r"<title>(.*?)</title>", html, re.S)
            if m:
                name = self._clean(m.group(1).split("_")[0].split("-")[0])
        mu = _RE_UPD_EP.search(html)
        if mu:
            subtitle = self._clean(mu.group(1))
        name = re.sub(r"\s*(更新至第?\d+集|全\d+集)\s*$", "", name).strip() or vmid

        # 封面
        pic = DEFAULT_PIC
        m = _RE_PIC_ID.search(html)
        if m:
            pic = self.site_url + m.group(0)

        # 简介: 优先剧情介绍正文, 再 desc 摘要, 再 meta
        content = ""
        m = _RE_JQ.search(html)
        if m:
            content = self._clean(m.group(1))
        if not content or len(content) < 10:
            m = _RE_INTRO.search(html)
            if m:
                content = self._clean(m.group(1))
        if not content or len(content) < 10:
            m = _RE_META_DESC.search(html)
            if m:
                content = self._clean(m.group(1))
        # 清洗广告注入 (如 @日本阿v免费观看视频@ @kbs2直播@)
        content = re.sub(r"@[^@]{2,30}@", "", content)
        content = INTRO_PREFIX + ("\n" + content if content else "")

        # 元信息
        fields = {}
        for m in _RE_FIELD.finditer(html):
            k = m.group(1)
            if k not in fields:
                raw = m.group(2)
                # 主演/导演是多个<a>并列: 全部提取, 用", "连接 (与网站多演员一致)
                anchors = re.findall(r'<a[^>]*>\s*([^<]+?)\s*</a>', raw, re.S)
                if anchors:
                    val = ", ".join(self._clean(a) for a in anchors if self._clean(a))
                else:
                    val = self._clean(raw)
                fields[k] = val
        director = fields.get("导演", "")
        actor = fields.get("主演", "")
        area = fields.get("地区", "")
        year = fields.get("年份", "")
        lang = fields.get("语言", "")
        typ = fields.get("类型", "")

        # 线路 tab 与剧集: pane 顺序 = 网站tab原序; 剧集链接 from 编号 = pane号
        tabs = _RE_TABS.findall(html)
        panes = _RE_PANE.findall(html)
        play_from, play_url = [], []
        for idx, (pane_no, pane_html) in enumerate(panes):
            eps = _RE_EP.findall(pane_html)
            if not eps:
                continue
            show = tabs[idx] if idx < len(tabs) else ("线路%d" % (idx + 1))
            seg = []
            for epname, vid2, frm, part in eps:
                # 打包: 播放页URL (from 编号来自链接, 与pane一致)
                pp = "%s/play/%s-%s-%s.html" % (self.site_url, vid2, frm, part)
                seg.append("%s$%s" % (self._clean(epname) or "第%s集" % part, pp))
            if seg:
                play_from.append(show)
                play_url.append("#".join(seg))

        if not play_url:
            self.log("detail 无剧集: %s" % vmid)
            return {"list": []}

        score = ""
        m = _RE_BRANCH.search(html)
        if m:
            score = m.group(1)
        else:
            m = _RE_PIC_TAG.search(html)
            if m:
                score = m.group(1)
        # 副标题铁律: 网站 h1 的"更新至第X集"/"全X集"优先, 否则线路数
        remarks = subtitle or ("%d条线路" % len(play_from))

        self.log("detail %s | %s | 线路=%s" % (vmid, name[:18], play_from))
        return {"list": [{
            "vod_id": vid,
            "vod_name": name,
            "vod_pic": pic,
            "vod_content": content,
            "vod_actor": actor,
            "vod_director": director,
            "vod_score": score,
            "vod_area": area,
            "vod_year": year,
            "vod_class": typ,
            "vod_remarks": remarks,
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url),
        }]}

    # ---------- 播放 ----------
    def playerContent(self, flag, id, vipFlags):
        play_page = id if id.startswith("http") else self._fix_url(id)
        now = int(time.time())
        if play_page in self._play_cache:
            ts, res = self._play_cache[play_page]
            if now - ts < 600:
                return res
        html = self._fetch(play_page)
        real = ""
        m = _RE_NOW.search(html) if html else None
        if m:
            real = m.group(1).replace("\\/", "/").replace("&amp;", "&")
        if real.startswith("//"):
            real = "https:" + real
        pn = _RE_PN.search(html).group(1) if html and _RE_PN.search(html) else ""

        if real.startswith("http") and (".m3u8" in real.lower() or ".mp4" in real.lower()):
            # 明文直链: parse:0, 裸UA (跨CDN, Referer 可能404)
            res = {"parse": 0, "playUrl": "", "url": real,
                   "header": {"User-Agent": UA}}
            self.log("player pn=%s -> %s" % (pn, real[:100]))
        else:
            # 兜底: 嗅探播放页
            res = {"parse": 1, "playUrl": "", "url": play_page,
                   "header": {"User-Agent": UA}}
        self._play_cache[play_page] = (now, res)
        return res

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
            rsp = self.fetch(url, headers={"User-Agent": UA, "Referer": self.site_url + "/"}, timeout=15)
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
