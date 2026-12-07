# coding=utf-8
"""
蛙视界 wasvod.com | TVBox Python 爬虫
骨架编写，与网站结构逐字段一致：
  - MacCMS V10 + naifei(耐飞) 模板；路由 /vodtype /vodshow /voddetail /vodplay /vodsearch
  - 分类/筛选/翻页无验证码；总数由服务端明文写入 $(".ewave-total").text(N)，精确且秒出
  - 详情页线路 swiper tab + ewave-playlist-N 剧集，线路名/顺序/集名与网站 DOM 一致
  - player_aaaa.url 即 m3u8 直链
  - 剔除午夜场及成人子分类，仅保留电影/电视剧/综艺/动漫/纪录片
  - 简介统一添加 INTRO_PREFIX 前缀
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
                print("[wasvod]", *a)
            except Exception:
                pass

    Spider = _BaseSpider


HOST = "https://www.wasvod.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
DEFAULT_PIC = HOST + "/template/naifei/images/load.gif"

INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"

# 主分类（剔除午夜场 tid=91 及其成人子分类）
# 短剧 tid=132 为网站导航入口（含 133/134/135/136/137/139 子分类），
# 与网站一致予以保留；注意网站短剧页当前无数据（内容以"AI漫剧"形式混在国产剧里）。
CLASSES = [
    {"type_id": "20", "type_name": "电影"},
    {"type_id": "21", "type_name": "电视剧"},
    {"type_id": "22", "type_name": "综艺"},
    {"type_id": "23", "type_name": "动漫"},
    {"type_id": "24", "type_name": "纪录片"},
    {"type_id": "132", "type_name": "短剧"},
]

# 筛选维度 —— 与网站 show 页筛选区一致
_AREAS = [
    {"n": "全部", "v": ""},
    {"n": "大陆", "v": "大陆"}, {"n": "香港", "v": "香港"},
    {"n": "台湾", "v": "台湾"}, {"n": "美国", "v": "美国"},
    {"n": "韩国", "v": "韩国"}, {"n": "日本", "v": "日本"},
    {"n": "泰国", "v": "泰国"}, {"n": "新加坡", "v": "新加坡"},
    {"n": "印度", "v": "印度"}, {"n": "英国", "v": "英国"},
    {"n": "法国", "v": "法国"}, {"n": "加拿大", "v": "加拿大"},
    {"n": "西班牙", "v": "西班牙"}, {"n": "俄罗斯", "v": "俄罗斯"},
    {"n": "马来西亚", "v": "马来西亚"}, {"n": "其它", "v": "其它"},
]
# 年份 17 项，含网站三个区间项（源码 /vodshow/{tid}.html 筛选区）
_YEARS = ([{"n": "全部", "v": ""}] +
          [{"n": str(y), "v": str(y)} for y in range(2026, 2013, -1)] +
          [{"n": x, "v": x} for x in ("2000-2013", "1980-1999", "1895-1979")])
_SORTS = [{"n": "按最新", "v": "time"},
          {"n": "按最热", "v": "hits"},
          {"n": "按评分", "v": "score"}]
# 语言 14 项，严格按网站顺序（注意是"西班牙/意大利"而非"西班牙语/意大利语"）
_LANGS = [
    {"n": "全部", "v": ""},
    {"n": "国语", "v": "国语"}, {"n": "英语", "v": "英语"},
    {"n": "粤语", "v": "粤语"}, {"n": "闽南语", "v": "闽南语"},
    {"n": "韩语", "v": "韩语"}, {"n": "日语", "v": "日语"},
    {"n": "法语", "v": "法语"}, {"n": "德语", "v": "德语"},
    {"n": "西班牙", "v": "西班牙"}, {"n": "意大利", "v": "意大利"},
    {"n": "越南语", "v": "越南语"}, {"n": "泰国语", "v": "泰国语"},
    {"n": "其它", "v": "其它"},
]

# 各分类剧情(class)选项 —— 逐字取自网站各 show 页 <dt>剧情</dt> 源码（已剔除"全部"）
_CLASS_MAP = {
    "20": ["喜剧", "爱情", "恐怖", "动作", "科幻", "剧情", "战争", "警匪", "犯罪",
           "动画", "奇幻", "武侠", "冒险", "枪战", "悬疑", "惊悚", "经典", "青春",
           "文艺", "微电影", "古装", "历史", "运动", "农村", "儿童", "网络电影"],
    "21": ["偶像", "爱情", "古装", "玄幻", "谍战", "都市", "科幻", "军旅", "喜剧",
           "武侠", "罪案", "青春", "家庭", "战争", "悬疑", "穿越", "宫廷", "神话",
           "商战", "警匪", "动作"],
    "22": ["真人秀", "选秀", "网综", "脱口秀", "搞笑", "竞技", "情感", "访谈",
           "演唱会", "晚会", "其它"],
    "23": ["热血", "格斗", "机战", "少女", "竞技", "科幻", "魔幻", "爆笑", "推理",
           "冒险", "恋爱", "校园", "治愈", "泡面", "穿越", "灵异", "耽美",
           "动画电影", "其它"],
    "24": ["文化", "探索", "军事", "解密", "科技", "历史", "人物", "自然", "其它"],
    "132": ["偶像", "爱情", "古装", "玄幻", "谍战", "都市", "科幻", "军旅", "喜剧",
            "武侠", "罪案", "青春", "家庭", "战争", "悬疑", "穿越", "宫廷", "神话",
            "商战", "警匪", "动作"],
}

# 电视剧/短剧的"分类"子维度（网站是独立 vodtype，非 class 参数）
# key=subtype，值=子分类 tid，categoryContent 里据此替换请求 tid。
_SUBTYPE_MAP = {
    "20": [{"n": "爱情片", "v": "38"}, {"n": "动作片", "v": "29"},
           {"n": "喜剧片", "v": "26"}, {"n": "科幻片", "v": "40"},
           {"n": "恐怖片", "v": "33"}, {"n": "战争片", "v": "42"},
           {"n": "剧情片", "v": "28"}, {"n": "网络电影", "v": "43"}],
    "21": [{"n": "国产剧", "v": "44"}, {"n": "港剧", "v": "45"},
           {"n": "台剧", "v": "46"}, {"n": "日剧", "v": "47"},
           {"n": "韩剧", "v": "48"}, {"n": "泰剧", "v": "49"},
           {"n": "欧美剧", "v": "50"}, {"n": "其他剧", "v": "52"},
           {"n": "逆袭短剧", "v": "134"}, {"n": "强者短剧", "v": "133"},
           {"n": "神豪短剧", "v": "135"}, {"n": "重生短剧", "v": "136"},
           {"n": "甜宠短剧", "v": "139"}, {"n": "复仇短剧", "v": "137"}],
    "22": [{"n": "国产综艺", "v": "53"}, {"n": "港台综艺", "v": "54"},
           {"n": "日本综艺", "v": "56"}, {"n": "韩国综艺", "v": "57"},
           {"n": "欧美综艺", "v": "58"}, {"n": "其他综艺", "v": "61"}],
    "23": [{"n": "国产动漫", "v": "62"}, {"n": "日本动漫", "v": "65"},
           {"n": "港台动漫", "v": "63"}, {"n": "欧美动漫", "v": "68"},
           {"n": "韩国动漫", "v": "66"}, {"n": "其他动漫", "v": "70"},
           {"n": "动画电影", "v": "30"}],
    # tid=132 网站分类区与电视剧 21 完全一致（含短剧入口）
    "132": [{"n": "国产剧", "v": "44"}, {"n": "港剧", "v": "45"},
            {"n": "台剧", "v": "46"}, {"n": "日剧", "v": "47"},
            {"n": "韩剧", "v": "48"}, {"n": "泰剧", "v": "49"},
            {"n": "欧美剧", "v": "50"}, {"n": "其他剧", "v": "52"},
            {"n": "逆袭短剧", "v": "134"}, {"n": "强者短剧", "v": "133"},
            {"n": "神豪短剧", "v": "135"}, {"n": "重生短剧", "v": "136"},
            {"n": "甜宠短剧", "v": "139"}, {"n": "复仇短剧", "v": "137"}],
}
# 纪录片(24)无"分类"维度，网站源码中不存在该行。

FILTERS = {}
for _c in CLASSES:
    _tid = _c["type_id"]
    _class_opts = [{"n": "全部", "v": ""}] + \
                  [{"n": x, "v": x} for x in _CLASS_MAP.get(_tid, [])]
    FILTERS[_tid] = []
    # 网站 show 页 <dt> 顺序：分类 > 地区 > 剧情 > 语言 > 年份 > 排序
    if _tid in _SUBTYPE_MAP:
        FILTERS[_tid].append(
            {"key": "subtype", "name": "分类",
             "value": [{"n": "全部", "v": ""}] + _SUBTYPE_MAP[_tid]})
    FILTERS[_tid] += [
        {"key": "area", "name": "地区", "value": _AREAS},
        {"key": "class", "name": "剧情", "value": _class_opts},
        {"key": "lang", "name": "语言", "value": _LANGS},
        {"key": "year", "name": "年份", "value": _YEARS},
        {"key": "by", "name": "排序", "value": _SORTS},
    ]

# ===================== 正则 =====================
# 影片卡片（按 <li> 分块后逐块提取）
_RE_CARD_LI = re.compile(r'<li class="col-xs-4', re.I)
_RE_CARD_ID = re.compile(r'/voddetail/(\d+)\.html"[^>]*title="([^"]*)"', re.S | re.I)
_RE_CARD_PIC = re.compile(r'data-original="([^"]+)"', re.I)
_RE_CARD_STATUS = re.compile(r'item-status[^>]*>\s*(.*?)</p>', re.S | re.I)

# 精确总数：$(".ewave-total").text(N)
_RE_TOTAL = re.compile(r'ewave-total"[^)]*\)\.text\((\d+)\)', re.S)

# 详情：标题取 <title>《片名》高清在线观看 - ...
_RE_TITLE = re.compile(r'<title>《([^》]+)》', re.S)
_RE_DETAIL_PIC = re.compile(r'data-original="([^"]+)"', re.I)
_RE_DIRECTOR = re.compile(r'导演：([\s\S]*?)</span>', re.S)
_RE_ACTOR = re.compile(r'主演：([\s\S]*?)</span>', re.S)
_RE_LINK_TEXT = re.compile(r'>([^<]+)</a>', re.S)
_RE_STATUS = re.compile(r'状态：([^<]+)</span>', re.S)
_RE_INTRO = re.compile(r'<div class="text text-row text-row-2">简介：([\s\S]*?)</div>', re.S)
_RE_INTRO_ALT = re.compile(r'<h2>内容简介</h2>[\s\S]{0,200}?<p[^>]*>([\s\S]*?)</p>', re.S)

# 线路 tab：<li class="swiper-slide ..." data-target="#ewave-playlist-N">线路名<em>
_RE_LINE = re.compile(
    r'class="swiper-slide[^"]*"[^>]*data-target="#ewave-playlist-(\d+)"[^>]*>([^<]+)<', re.S)
# 剧集：<a ... href="/vodplay/..." >集名</a>
_RE_EP = re.compile(r'href="(/vodplay/[^"]+)"[^>]*>([^<]+)</a>', re.S)

# 播放直链：var player_aaaa={...}
_RE_PLAYER_POS = re.compile(r'var\s+player_aaaa\s*=\s*\{', re.S)


class Spider(Spider):

    def getName(self):
        return "蛙视界"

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
        self.log("init: site=%s" % self.site_url)

    # ---------- 基础工具 ----------
    def _call_fetch(self, url, headers=None, timeout=None):
        """兼容三种 fetch 签名（真机精简引擎可能只收 url）。"""
        h = dict(self.headers)
        if headers:
            h.update(headers)
        last = None
        for _try in (
            lambda: self.fetch(url, headers=h, timeout=timeout or 15),
            lambda: self.fetch(url, headers=h),
            lambda: self.fetch(url),
        ):
            try:
                return _try()
            except TypeError as _te:
                last = _te
        raise last if last else Exception("fetch all signatures failed")

    def _fetch(self, url, timeout=15, headers=None):
        try:
            rsp = self._call_fetch(url, headers=headers, timeout=timeout)
            if hasattr(rsp, "text"):
                return rsp.text or ""
            if hasattr(rsp, "content"):
                return rsp.content.decode("utf-8", "ignore")
            return str(rsp)
        except Exception as e:
            self.log("fetch FAIL %s -> %s" % (url, e))
            return ""

    def _fix_url(self, url):
        if not url:
            return self.default_pic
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
        s = s.replace("&amp;nbsp;", " ").replace("&nbsp;", " ").replace("\xa0", " ")
        s = (s.replace("&amp;", "&").replace("&quot;", '"')
              .replace("&#39;", "'").replace("&lt;", "<").replace("&gt;", ">"))
        s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
        s = re.sub(r"<[^>]+>", "", s)
        s = re.sub(r"[ \t\r\f\v]+", " ", s)
        s = re.sub(r"\n{2,}", "\n", s)
        return s.strip()

    # ---------- 列表解析 ----------
    def _extract_videos(self, html):
        videos = []
        if not html:
            return videos
        # 只取影片列表容器，跳过热门搜索/猜你喜欢
        # 容器有三种：分类页 video-list-for-blank、搜索页 searchResultList、首页其它
        start = html.find("video-list-for-blank")
        if start < 0:
            start = html.find('id="searchResultList"')
        if start < 0:
            start = html.find('class="vod-list"')
        seg = html[start:] if start >= 0 else html
        # 兜底去掉热门搜索区（hot-search-list），避免把热搜词当结果
        hs = seg.find("hot-search-list")
        if hs >= 0:
            seg = seg[hs + 20:]
        blocks = _RE_CARD_LI.split(seg)
        seen = set()
        for b in blocks:
            m = _RE_CARD_ID.search(b)
            if not m:
                continue
            vid, name = m.group(1), self._clean(m.group(2))[:100]
            if vid in seen:
                continue
            seen.add(vid)
            pm = _RE_CARD_PIC.search(b)
            pic = self._fix_url(pm.group(1)) if pm else self.default_pic
            sm = _RE_CARD_STATUS.search(b)
            remark = self._clean(sm.group(1)) if sm else ""
            videos.append({
                "vod_id": vid,
                "vod_name": name or vid,
                "vod_pic": pic,
                "vod_remarks": remark,
            })
        return videos

    def _extract_total(self, html):
        m = _RE_TOTAL.search(html or "")
        if m:
            return int(m.group(1))
        # 空数据页无 JS 注入，服务端直接写静态 <span class="ewave-total">0</span>
        ms = re.search(r'class="ewave-total">(\d+)</span>', html or "")
        return int(ms.group(1)) if ms else 0

    # ---------- 首页 ----------
    def homeContent(self, filter=False):
        return {"class": CLASSES, "filters": FILTERS}

    def homeVideoContent(self):
        html = self._fetch(self.site_url + "/")
        return {"list": self._extract_videos(html)}

    # ---------- 分类 / 筛选 / 翻页 ----------
    def _build_show_url(self, tid, page, extend):
        """网站 show 路由（源码实测）：
        /vodshow/{tid}/[area/x/][class/x/][lang/x/][year/x/][by/x/][page/N].html
        组合筛选时参数顺序固定为 area > class > lang > year > by。"""
        e = extend or {}
        parts = [self.site_url, "/vodshow/", str(tid)]
        for k in ("area", "class", "lang", "year"):
            v = e.get(k, "")
            if v:
                parts += ["/%s/" % k, urllib.parse.quote(str(v))]
        if e.get("by"):
            parts += ["/by/", urllib.parse.quote(str(e["by"]))]
        if page and page > 1:
            parts += ["/page/", str(page)]
        parts.append(".html")
        return "".join(parts)

    def categoryContent(self, tid, pg, filter, extend):
        page = int(pg) if str(pg).isdigit() else 1
        if isinstance(extend, str):
            try:
                extend = json.loads(extend)
            except Exception:
                extend = {}
        extend = {k: v for k, v in (extend or {}).items()
                  if v and v not in ("全部", "全部剧集")}
        # "分类"子维度（含短剧）是独立 vodtype，用其值替换请求 tid
        subtype = extend.pop("subtype", "")
        if subtype and str(subtype).isdigit():
            tid = str(subtype)
        url = self._build_show_url(tid, page, extend)
        html = self._fetch(url)
        videos = self._extract_videos(html)
        total = self._extract_total(html)
        # 总数服务端精确给出；若异常则用已出片数兜底，绝不空手回
        if total <= 0:
            total = len(videos) * max(1, page)
        pagecount = max(1, (total + 35) // 36) if total else 1
        self.log("category: tid=%s pg=%s total=%s videos=%d" % (tid, page, total, len(videos)))
        return {
            "list": videos, "page": page, "pagecount": pagecount,
            "limit": 36, "total": int(total),
        }

    # ---------- 搜索 ----------
    def searchContent(self, key, quick, pg="1"):
        page = int(pg) if str(pg).isdigit() else 1
        kw = urllib.parse.quote(str(key))
        # 网站搜索表单 action=/vodsearch.html，走 GET query（wd）。
        # 注意：路径式 /vodsearch/{kw}.html 不会真正执行搜索，会返回默认推荐流。
        url = "%s/vodsearch.html?wd=%s" % (self.site_url, kw)
        if page > 1:
            url += "&page=%d" % page
        html = self._fetch(url)
        videos = self._extract_videos(html)
        total = self._extract_total(html)
        if total <= 0:
            total = len(videos)
        return {"list": videos, "page": page, "pagecount": 1, "limit": 36, "total": int(total)}

    def searchContentPage(self, key, quick, pg="1"):
        return self.searchContent(key, quick, pg)

    # ---------- 详情 ----------
    def detailContent(self, ids):
        if not ids:
            return {"list": []}
        vid = str(ids[0])
        url = vid if vid.startswith("http") else self._fix_url("/voddetail/%s.html" % vid)
        html = self._fetch(url)
        if not html:
            return {"list": []}

        # 片名
        m = _RE_TITLE.search(html)
        name = m.group(1).strip() if m else ""
        if not name:
            mt = re.search(r"<title>([^<\-]+)", html)
            name = self._clean(mt.group(1)) if mt else vid

        # 封面（取详情主图）
        pic = self.default_pic
        pm = _RE_DETAIL_PIC.search(html)
        if pm:
            pic = self._fix_url(pm.group(1))

        # 导演 / 演员（取 span 内全部 <a> 文本，与网站多位导演/主演一致）
        def _links(pat):
            mm = pat.search(html)
            if not mm:
                return ""
            return ", ".join(self._clean(x) for x in _RE_LINK_TEXT.findall(mm.group(1)) if self._clean(x))

        director = _links(_RE_DIRECTOR)
        actor = _links(_RE_ACTOR)

        # 状态（仅用于副标题 vod_remarks，不进简介）
        status = ""
        ms = _RE_STATUS.search(html)
        if ms:
            status = self._clean(ms.group(1))

        # 简介优先完整版（内容简介 > 顶部截断简介）
        # 按用户要求：只保留 INTRO_PREFIX + 网站剧情正文，
        # 不拼接"分类 / 地区 / 年份 / 状态"元信息行。
        content = ""
        mi = _RE_INTRO_ALT.search(html)
        if mi:
            content = self._clean(mi.group(1))
        if not content:
            mi = _RE_INTRO.search(html)
            if mi:
                content = self._clean(mi.group(1))
        content = INTRO_PREFIX + ("\n" + content if content else "")

        # 线路 + 剧集（按 DOM 顺序，与网站一致）
        lines = _RE_LINE.findall(html)
        play_from = []
        play_url = []
        for sid, line_name in lines:
            ul = re.search(r'id="ewave-playlist-%s"[^>]*>([\s\S]*?)</ul>' % sid, html)
            if not ul:
                continue
            eps = _RE_EP.findall(ul.group(1))
            if not eps:
                continue
            play_from.append(self._clean(line_name))
            play_url.append("#".join("%s$%s" % (self._clean(n), self._fix_url(h)) for h, n in eps))

        return {"list": [{
            "vod_id": vid,
            "vod_name": name,
            "vod_pic": pic,
            "vod_content": content,
            "vod_actor": actor,
            "vod_director": director,
            "vod_remarks": status or ("%d条线路" % len(play_from)),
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
        api_url = self._extract_player_url(html)
        res = None
        if api_url:
            if api_url.startswith("//"):
                api_url = "https:" + api_url
            elif api_url.startswith("/"):
                api_url = self.site_url + api_url
            if api_url.startswith("http"):
                # master m3u8（含 #EXT-X-STREAM-INF）需解析出真实子清单，否则真机可能不播
                final_url = self._resolve_master(api_url, play_page) or api_url
                res = {
                    "parse": 0, "playUrl": "", "url": final_url,
                    "header": {"User-Agent": UA, "Referer": self.site_url + "/"},
                }
        if res is None:
            # 兜底：交给 TVBox 嗅探播放页
            res = {"parse": 1, "playUrl": "", "url": play_page,
                   "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}
        self._play_cache[play_page] = (now, res)
        return res

    def _resolve_master(self, m3u8_url, referer=None):
        """若 m3u8 是 master（带 #EXT-X-STREAM-INF），取最高带宽子清单转绝对 URL；
        已是媒体清单则原样返回。带缓存避免重复请求。"""
        try:
            html = self._fetch(m3u8_url, timeout=15,
                               headers={"Referer": referer or self.site_url + "/"})
            if not html or "#EXT-X-STREAM-INF" not in html:
                return m3u8_url
            lines = [ln.strip() for ln in html.split("\n") if ln.strip()]
            best_bw, best_sub = -1, ""
            for i, line in enumerate(lines):
                if line.startswith("#EXT-X-STREAM-INF") and i + 1 < len(lines):
                    bw = 0
                    mb = re.search(r"BANDWIDTH=(\d+)", line)
                    if mb:
                        bw = int(mb.group(1))
                    if bw > best_bw:
                        best_bw = bw
                        best_sub = lines[i + 1].strip()
            if not best_sub:
                return m3u8_url
            return urllib.parse.urljoin(m3u8_url, best_sub)
        except Exception as e:
            self.log("resolve_master fail: %s" % e)
            return m3u8_url

    def _extract_player_url(self, html):
        if not html:
            return ""
        m = _RE_PLAYER_POS.search(html)
        if not m:
            return ""
        start = html.find("{", m.start())
        depth = 0
        end = None
        for j in range(start, len(html)):
            if html[j] == "{":
                depth += 1
            elif html[j] == "}":
                depth -= 1
                if depth == 0:
                    end = j + 1
                    break
        if not end:
            return ""
        try:
            d = json.loads(html[start:end])
            return d.get("url", "") or ""
        except Exception:
            mu = re.search(r'"url"\s*:\s*"([^"]+)"', html[start:end])
            if mu:
                return mu.group(1).replace("\\/", "/")
        return ""

    # ---------- 标准生命周期 ----------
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
            rsp = self._call_fetch(url, {"Referer": self.site_url + "/"}, 15)
            content = rsp.content if hasattr(rsp, "content") else b""
            ctype = rsp.headers.get("Content-Type", "image/jpeg") if hasattr(rsp, "headers") else "image/jpeg"
            if not str(ctype).startswith("image/"):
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
