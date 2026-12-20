# coding=utf-8
"""
一起影视 yiqiys.com | TVBox Python 爬虫 
关键:
  - MacCMS pathinfo 段位: 段0=类型 段1=地区 段8=页码 段11=年份
  - 详情线路顺序按页面 <h4> 原序 (红牛4/天堂2/暴风1/索尼7/量子3/无尽6/闪电8/优酷5)
  - 播放 var player_data.url 即真实 m3u8 直链, 少数 master 自动选最高码率子 m3u8
  - 简介前置 INTRO_PREFIX (一字不改)
  - 影片数量实时同步: 分类/筛选页分页控件 <a>当前/总页</a> 每次请求现读
  - 兼容真机 fetch(url) / fetch(url,headers=..) / fetch(url,headers=..,timeout=..)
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
                print("[yiqi]", *a)
            except Exception:
                pass

    Spider = _BaseSpider


HOST = "https://www.yiqiys.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
DEFAULT_PIC = HOST + "/statics/images/default.jpg"

INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"

# 主分类 (与网站导航一致)
CLASSES = [
    {"type_id": "1",  "type_name": "电影"},
    {"type_id": "2",  "type_name": "电视剧"},
    {"type_id": "3",  "type_name": "综艺"},
    {"type_id": "4",  "type_name": "动漫"},
    {"type_id": "21", "type_name": "短剧"},
]

# 各频道"类型"筛选 -> pathinfo 段0 的子类型ID (与网站筛选链接完全一致)
_TYPE_SUB = {
    "1": [("全部", ""), ("动作片", "5"), ("喜剧片", "6"), ("爱情片", "7"),
          ("科幻片", "8"), ("恐怖片", "9"), ("剧情片", "10"), ("战争片", "11")],
    "2": [("全部", ""), ("国产剧", "12"), ("港台剧", "13"), ("欧美剧", "14"),
          ("日韩剧", "15"), ("海外剧", "16")],
    "3": [("全部", "")],
    "4": [("全部", "")],
    "21": [("全部", ""), ("现代剧", "22"), ("反转剧", "23"), ("古装剧", "24"),
           ("民国剧", "25"), ("恋爱剧", "26"), ("穿越剧", "27"), ("总裁剧", "28"),
           ("悬疑剧", "29"), ("AI漫剧", "30")],
}

# 地区: 电影/电视剧 16项, 综艺/动漫/短剧 7项 (与网站逐分类一致, 实测 2026-12-18)
_AREAS_FULL = [("全部", ""), ("大陆", "大陆"), ("香港", "香港"), ("台湾", "台湾"),
               ("美国", "美国"), ("法国", "法国"), ("英国", "英国"), ("日本", "日本"),
               ("韩国", "韩国"), ("泰国", "泰国"), ("印度", "印度"), ("西班牙", "西班牙"),
               ("加拿大", "加拿大"), ("俄罗斯", "俄罗斯"), ("新加坡", "新加坡"), ("其它", "其它")]
_AREAS_SHORT = [("全部", ""), ("大陆", "大陆"), ("香港", "香港"), ("美国", "美国"),
                ("台湾", "台湾"), ("韩国", "韩国"), ("日本", "日本")]
# 年份: 网站 2010-2026 (实测)
_YEARS = [("全部", "")] + [(str(y), str(y)) for y in range(2026, 2009, -1)]
# 语言: 电影/电视剧 9项, 综艺/动漫/短剧 6项 (段4)
_LANGS_FULL = [("全部", ""), ("国语", "国语"), ("英语", "英语"), ("粤语", "粤语"),
               ("韩语", "韩语"), ("日语", "日语"), ("法语", "法语"), ("德语", "德语"),
               ("其它", "其它")]
_LANGS_SHORT = [("全部", ""), ("国语", "国语"), ("英语", "英语"), ("粤语", "粤语"),
                ("韩语", "韩语"), ("日语", "日语")]
# 排序 (段2): time=最新 hits=热门, 默认空=最新
_SORTS = [("最新", "time"), ("热门", "hits")]

FILTERS = {}
# 显示名 -> 段值 映射: TVBox 壳子有时回传显示名(n)而非值(v), 需反查
_NAME2VAL = {}
for _tid, _pairs in _TYPE_SUB.items():
    for _n, _v in _pairs:
        if _v:
            _NAME2VAL.setdefault("class:" + _n, _v)
for _n, _v in _SORTS:
    _NAME2VAL["by:" + _n] = _v
# 地区/语言的显示名与段值相同, 无需映射; 排序中文名也做通用兜底
_SORT_NAME2VAL = {"最新": "time", "热门": "hits"}
for _c in CLASSES:
    _tid = _c["type_id"]
    _areas = _AREAS_FULL if _tid in ("1", "2") else _AREAS_SHORT
    _langs = _LANGS_FULL if _tid in ("1", "2") else _LANGS_SHORT
    FILTERS[_tid] = [
        {"key": "class", "name": "类型",
         "value": [{"n": n, "v": v} for n, v in _TYPE_SUB.get(_tid, [("全部", "")])]},
        {"key": "area", "name": "地区",
         "value": [{"n": n, "v": v} for n, v in _areas]},
        {"key": "year", "name": "年份",
         "value": [{"n": n, "v": v} for n, v in _YEARS]},
        {"key": "lang", "name": "语言",
         "value": [{"n": n, "v": v} for n, v in _langs]},
        {"key": "by", "name": "排序",
         "value": [{"n": n, "v": v} for n, v in _SORTS]},
    ]

# ===================== 正则 =====================
# 卡片: href/title/data-original + 副标题 pic-text
_RE_CARD = re.compile(
    r'<a[^>]*class="[^"]*stui-vodlist__thumb[^"]*"[^>]*'
    r'href="(/detail/\d+\.html)"[^>]*title="([^"]*)"[^>]*'
    r'data-original="([^"]*)"[^>]*>([\s\S]*?)</a>',
    re.S | re.I)
_RE_PIC_TEXT = re.compile(r'pic-text[^>]*>([^<]+)</span>', re.I)

# 详情: 标题 / 状态 / 导演 / 主演 / 简介(完整优先) / 封面
_RE_H1 = re.compile(r'<h1[^>]*class="[^"]*title[^"]*"[^>]*>([\s\S]*?)</h1>', re.I)
_RE_STATUS = re.compile(r'状态：</span>\s*<span[^>]*>([^<]+)</span>', re.I)
# 元信息: <span class="data2">标签：</span>值  (值可能是纯文本或 <a>)
_RE_META_TEXT = lambda label: re.compile(
    label + r'：</span>\s*(?:<[^>]*>)?\s*([^<]+)', re.I)
_RE_YEAR = _RE_META_TEXT('年份')
_RE_TYPE = _RE_META_TEXT('类型')
_RE_AREA = _RE_META_TEXT('国家')
_RE_UPDATE = _RE_META_TEXT('更新')
_RE_DIRECTOR = re.compile(r'导演：</span>\s*<a[^>]*>([^<]*)</a>', re.I)
_RE_ACTOR = re.compile(r'主演：</span>\s*<span[^>]*class="[^"]*data5[^"]*"[^>]*>([\s\S]*?)</span>', re.I)
_RE_CONTENT_FULL = re.compile(r'<span class="detail-content"[^>]*>([\s\S]*?)</span>', re.I)
_RE_CONTENT_SKETCH = re.compile(r'<span class="detail-sketch"[^>]*>([\s\S]*?)</span>', re.I)
_RE_PIC = re.compile(r'<img[^>]*class="[^"]*qrcode[^"]*"[^>]*data-original="([^"]*)"', re.I)
_RE_PIC_ANY = re.compile(r'(?:data-original|src)="([^"]*upload/vod/[^"]*)"', re.I)

# 线路块: <h4>线路名</h4> + <ul class=...playlist> 剧集
_RE_LINE_BLOCK = re.compile(
    r'<h4><i class="iconfont icon-iconfontplay2"></i>&nbsp;([^<]+)</h4>\s*'
    r'<ul class="stui-content__playlist[^"]*">([\s\S]*?)</ul>', re.I)
_RE_EP = re.compile(
    r'<a href="(/play/(\d+)-(\d+)-(\d+)\.html)"[^>]*>([^<]+)</a>', re.I)

# 分页控件 <a>当前/总页</a>
_RE_PAGE = re.compile(r'<li class="[^"]*active num[^"]*"><a>(\d+)/(\d+)</a>', re.I)

# 播放页 player_data
_RE_PLAYER_DATA = re.compile(r'var\s+player_data\s*=\s*(\{.*?\});\s*</script>', re.S | re.I)

# 线路顺序兜底 (页面 h4 缺失时按此顺序)
_LINE_ORDER = ["红牛云播", "天堂云播", "暴风云播", "索尼云播",
               "量子云播", "无尽云播", "闪电云播", "优酷云播"]

BOX_UA = UA


class Spider(Spider):

    def getName(self):
        return "一起影视"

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
            "Upgrade-Insecure-Requests": "1",
        }
        self.default_pic = DEFAULT_PIC
        self._play_cache = {}
        self._warmed = False
        self._totals_cache = {}     # (tid,class,area,year) -> pagecount
        self.log("init site=%s" % self.site_url)

    # ---------- fetch 兼容层 ----------
    def _call_fetch(self, url, headers=None, timeout=None):
        """兼容真机 fetch 的三种签名, 返回字符串 HTML。"""
        tries = []
        if headers is not None and timeout is not None:
            tries.append(lambda: self.fetch(url, headers=headers, timeout=timeout))
        if headers is not None:
            tries.append(lambda: self.fetch(url, headers=headers))
        tries.append(lambda: self.fetch(url))
        last = ""
        for fn in tries:
            try:
                rsp = fn()
                if rsp is None:
                    last = ""
                    continue
                if hasattr(rsp, "text"):
                    text = rsp.text or ""
                elif hasattr(rsp, "content"):
                    text = rsp.content.decode("utf-8", "ignore")
                else:
                    text = str(rsp) if not isinstance(rsp, bytes) else rsp.decode("utf-8", "ignore")
                return text
            except TypeError:
                continue
            except Exception as e:
                last = str(e)
                continue
        if last:
            self.log("fetch fail %s -> %s" % (url[:90], last))
        return ""

    def _fetch(self, url, timeout=20, headers=None):
        h = dict(self.headers)
        if headers:
            h.update(headers)
        return self._call_fetch(url, headers=h, timeout=timeout)

    def _warm_up(self):
        if self._warmed:
            return
        self._fetch(self.site_url + "/", timeout=15)
        self._warmed = True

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

    # ---------- URL 构造 ----------
    def _build_show_url(self, type_id, page=1, sub_type="", area="", year="",
                        lang="", order=""):
        """
        MacCMS pathinfo 12 段 (实测 2026-12-18):
          段0=类型(主类ID或子类型ID) 段1=地区 段2=排序(time最新/hits热门)
          段4=语言 段8=页码 段11=年份
        """
        parts = [""] * 12
        parts[0] = str(sub_type) if sub_type else str(type_id)
        if area:
            parts[1] = urllib.parse.quote(str(area))
        if order:
            parts[2] = str(order)
        if lang:
            parts[4] = urllib.parse.quote(str(lang))
        parts[8] = str(max(1, int(page)))
        if year:
            parts[11] = str(year)
        return self.site_url + "/show/" + "-".join(parts) + ".html"

    def _extract_videos(self, html):
        videos = []
        seen = set()
        if not html:
            self.log("  HTML 空")
            return videos
        for m in _RE_CARD.finditer(html):
            href, title, pic, inner = m.group(1), m.group(2), m.group(3), m.group(4)
            if href in seen:
                continue
            seen.add(href)
            pt = _RE_PIC_TEXT.search(inner)
            remarks = self._clean(pt.group(1)) if pt else ""
            videos.append({
                "vod_id": href,
                "vod_name": self._clean(title)[:100] or href,
                "vod_pic": self._fix_url(pic) or self.default_pic,
                "vod_remarks": remarks,
            })
        if not videos:
            # 兜底: 宽松匹配
            for m in re.finditer(
                    r'href="(/detail/\d+\.html)"[^>]*title="([^"]*)"[^>]*'
                    r'(?:data-original|src)="([^"]*)"', html, re.S | re.I):
                href, title, pic = m.group(1), m.group(2), m.group(3)
                if href in seen:
                    continue
                seen.add(href)
                videos.append({
                    "vod_id": href,
                    "vod_name": self._clean(title)[:100] or href,
                    "vod_pic": self._fix_url(pic) or self.default_pic,
                    "vod_remarks": "",
                })
        return videos

    def _page_info(self, html):
        """从分页控件现读 (当前页, 总页数)。无控件则按卡片数兜底。"""
        if not html:
            return 1, 1
        m = _RE_PAGE.search(html)
        if m:
            try:
                return int(m.group(1)), int(m.group(2))
            except Exception:
                pass
        return 1, 1

    @staticmethod
    def _norm_filter(kind, val):
        """把壳子回传的筛选值规范成网站段值。

        TVBox 壳子常见行为: 选项值为空串时会回传显示名(如"全部"),
        或直接回传中文显示名(如"动作片"/"热门"), 需统一清洗。
        清洗不掉就会把 URL 拼成 /show/全部-全部... -> 网站返回 0 条,
        表现为"筛选出的影片比网站少很多"。
        """
        v = str(val or "").strip()
        if v in ("", "全部", "全部全部", "-1", "0", "None", "null"):
            return ""
        # 类型: 中文名 -> ID
        if kind == "class":
            mapped = _NAME2VAL.get("class:" + v)
            if mapped:
                return mapped
        # 排序: 中文名 / 常见英文 -> time/hits
        if kind == "by":
            if v in _SORT_NAME2VAL:
                return _SORT_NAME2VAL[v]
            low = v.lower()
            if low in ("time", "new", "latest", "最新"):
                return "time"
            if low in ("hits", "hot", "热门"):
                return "hits"
        # 年份: 只保留 4 位数字, 其它丢弃
        if kind == "year" and not re.fullmatch(r"(19|20)\d{2}", v):
            return ""
        return v

    # ---------- 生命周期 ----------
    def homeContent(self, filter=False):
        return {"class": CLASSES, "filters": FILTERS}

    def homeVideoContent(self):
        self._warm_up()
        html = self._fetch(self.site_url + "/", timeout=20)
        self.log("home len=%d" % len(html))
        return {"list": self._extract_videos(html)}

    def categoryContent(self, tid, pg, filter, extend):
        self._warm_up()
        page = int(pg) if pg else 1
        if isinstance(extend, str):
            try:
                extend = json.loads(extend)
            except Exception:
                extend = {}
        extend = extend or {}
        # 排序 key 兼容 by / sort / order 三种写法
        raw_order = extend.get("by") or extend.get("sort") or extend.get("order") or ""
        # 逐维度规范化: 清掉"全部"/空/中文名污染, 避免 URL 被拼坏导致 0 条
        sub = self._norm_filter("class", extend.get("class") or "")
        area = self._norm_filter("area", extend.get("area") or "")
        year = self._norm_filter("year", extend.get("year") or "")
        lang = self._norm_filter("lang", extend.get("lang") or "")
        order = self._norm_filter("by", raw_order)
        url = self._build_show_url(tid, page, sub, area, year, lang, order)
        self.log("category: %s" % url)
        html = self._fetch(url, timeout=20)
        videos = self._extract_videos(html)
        cur, total = self._page_info(html)
        if total < 1:
            total = cur
        # 写回缓存: 供首屏快照参考, 每次请求都以网站现值为准
        key = (str(tid), str(sub or ""), str(area or ""), str(year or ""),
               str(lang or ""), str(order or ""))
        self._totals_cache[key] = total
        self.log("  cards=%d page=%d/%d" % (len(videos), cur, total))
        return {
            "list": videos, "page": page, "pagecount": total,
            "limit": 24, "total": total * 24,
        }

    def searchContent(self, key, quick, pg="1"):
        self._warm_up()
        page = int(pg) if pg else 1
        kw = urllib.parse.quote(str(key))
        # 段0=关键词, 后跟 13 个横杠 (与网站搜索链接一致)
        url = self.site_url + "/search/" + kw + "-------------.html"
        if page > 1:
            url = self.site_url + "/search/" + kw + "--------" + str(page) + "----.html"
        self.log("search: %s" % url)
        html = self._fetch(url, timeout=20)
        videos = self._extract_videos(html)
        return {
            "list": videos, "page": page,
            "pagecount": self._page_info(html)[1] or 1,
            "limit": 24, "total": 999,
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
        html = self._fetch(url, timeout=20)
        if not html:
            return {"list": []}

        name = ""
        try:
            m = _RE_H1.search(html)
            if m:
                name = self._clean(m.group(1))
        except Exception:
            pass
        if not name:
            m = re.search(r"<title>(.*?)</title>", html, re.S)
            if m:
                name = self._clean(m.group(1).split("_")[0].split("-")[0])
        name = re.sub(r"\s*\(\d{4}\)\s*$", "", name).strip() or vod_id

        # 副标题 = 状态 (全30集/更新至XX集)
        status = ""
        try:
            m = _RE_STATUS.search(html)
            if m:
                status = self._clean(m.group(1))
        except Exception:
            pass

        # 封面
        pic = self.default_pic
        try:
            m = _RE_PIC_ANY.search(html)
            if m:
                pic = self._fix_url(m.group(1))
        except Exception:
            pass

        # 简介: detail-content 完整版优先, 其次 sketch, 再 meta description
        content = ""
        for rx in (_RE_CONTENT_FULL, _RE_CONTENT_SKETCH):
            try:
                m = rx.search(html)
                if m:
                    c = self._clean(m.group(1))
                    if len(c) > len(content):
                        content = c
            except Exception:
                pass
        if not content:
            m = re.search(r'<meta[^>]*name="description"[^>]*content="([^"]*)"', html, re.I)
            if m:
                content = self._clean(m.group(1))
        content = (INTRO_PREFIX + "\n" + content) if content else INTRO_PREFIX

        # 导演/主演
        director = ""
        try:
            m = _RE_DIRECTOR.search(html)
            if m:
                director = self._clean(m.group(1))
        except Exception:
            pass
        actor = ""
        try:
            m = _RE_ACTOR.search(html)
            if m:
                actor = re.sub(r"\s+", " ", self._clean(m.group(1)))
        except Exception:
            pass

        # 元信息(与网站详情逐字段一致): 年份/类型/国家/更新
        def _meta(rx):
            try:
                m = rx.search(html)
                return self._clean(m.group(1)) if m else ""
            except Exception:
                return ""
        year = _meta(_RE_YEAR)
        vod_type = _meta(_RE_TYPE)
        area = _meta(_RE_AREA)
        update = _meta(_RE_UPDATE)

        # 线路 + 剧集 (按页面 h4 原序)
        groups = []   # [(线路名, [(集名, playhref), ...]), ...]
        try:
            for blk in _RE_LINE_BLOCK.finditer(html):
                line_name = self._clean(blk.group(1))
                eps = []
                for em in _RE_EP.finditer(blk.group(2)):
                    href, ep_name = em.group(1), self._clean(em.group(5))
                    eps.append((ep_name or "集", href))
                if eps:
                    groups.append((line_name, eps))
        except Exception as e:
            self.log("  线路解析失败: %s" % e)
        self.log("  线路: %s" % [(n, len(e)) for n, e in groups])

        if not groups:
            return {"list": [{
                "vod_id": vod_id, "vod_name": name, "vod_pic": pic,
                "vod_content": content, "vod_actor": actor,
                "vod_director": director,
                "vod_sub": status, "vod_year": year, "vod_area": area,
                "vod_type": vod_type, "vod_class": vod_type,
                "vod_remarks": status or "暂无播放线路",
                "vod_play_from": "", "vod_play_url": "",
            }]}

        play_from, play_url = [], []
        for line_name, eps in groups:
            play_from.append(line_name)
            play_url.append("#".join("%s$%s" % (n, h) for n, h in eps))

        return {"list": [{
            "vod_id": vod_id,
            "vod_name": name,
            "vod_pic": pic,
            "vod_content": content,
            "vod_actor": actor,
            "vod_director": director,
            "vod_sub": status,
            "vod_year": year,
            "vod_area": area,
            "vod_type": vod_type,
            "vod_class": vod_type,
            "vod_remarks": status or ("%d条线路" % len(groups)),
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url":  "$$$".join(play_url),
        }]}

    # ---------- 播放 ----------
    def playerContent(self, flag, id, vipFlags):
        play_page = id if id.startswith("http") else self._fix_url(id)
        self.log("player: %s" % play_page)
        now = int(time.time())
        if play_page in self._play_cache:
            ts, res = self._play_cache[play_page]
            if now - ts < 600:
                return res

        html = self._fetch(play_page, timeout=20)
        api_url = ""
        if html:
            m = _RE_PLAYER_DATA.search(html)
            if m:
                try:
                    d = json.loads(m.group(1))
                    api_url = d.get("url", "")
                except Exception:
                    m2 = re.search(r'"url"\s*:\s*"([^"]+)"', m.group(1))
                    if m2:
                        api_url = m2.group(1)
        if not api_url:
            m2 = re.search(r'var\s+player_data[\s\S]{0,2000}?"url"\s*:\s*"([^"]+)"', html)
            if m2:
                api_url = m2.group(1)
        self.log("  api_url: %s" % (api_url[:160] if api_url else "EMPTY"))

        if api_url:
            api_url = api_url.replace("\\/", "/").replace("&amp;", "&")
            if api_url.startswith("//"):
                api_url = "https:" + api_url
            if api_url.lower().endswith(".m3u8") or ".m3u8?" in api_url.lower():
                # 直链 m3u8: 若是 master, 取最高码率子 m3u8
                real = self._pick_best_variant(api_url, referer=play_page) or api_url
                res = {
                    "parse": 0, "playUrl": "", "url": real,
                    "header": {"User-Agent": UA, "Referer": self.site_url + "/"},
                }
                self._play_cache[play_page] = (now, res)
                return res

        # 兜底交壳子嗅探
        res = {"parse": 1, "playUrl": "", "url": play_page,
               "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}
        self._play_cache[play_page] = (now, res)
        return res

    def _pick_best_variant(self, m3u8_url, referer=None):
        """master m3u8 -> 最高码率子 m3u8; 普通 m3u8 直接返回原 URL。"""
        try:
            try:
                rsp = self.fetch(m3u8_url, headers={
                    "User-Agent": UA, "Referer": referer or (self.site_url + "/")},
                    timeout=15)
            except TypeError:
                rsp = self.fetch(m3u8_url)
            text = ""
            if hasattr(rsp, "text"):
                text = rsp.text or ""
            elif hasattr(rsp, "content"):
                text = rsp.content.decode("utf-8", "ignore")
            else:
                text = str(rsp)
            if "#EXTM3U" not in text:
                return m3u8_url
            if "#EXT-X-STREAM-INF" not in text:
                return m3u8_url
            lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
            best_bw, best_url = -1, ""
            for i, ln in enumerate(lines):
                if ln.startswith("#EXT-X-STREAM-INF"):
                    m = re.search(r"BANDWIDTH=(\d+)", ln)
                    bw = int(m.group(1)) if m else 0
                    if i + 1 < len(lines) and bw > best_bw:
                        sub = lines[i + 1]
                        best_bw = bw
                        if sub.startswith("http"):
                            best_url = sub
                        elif sub.startswith("/"):
                            best_url = urllib.parse.urljoin(m3u8_url, sub)
                        else:
                            best_url = m3u8_url.rsplit("/", 1)[0] + "/" + sub
            return best_url or m3u8_url
        except Exception as e:
            self.log("  variant pick fail: %s" % e)
            return m3u8_url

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
            if "%" in url:
                url = urllib.parse.unquote(url)
            url = self._fix_url(url)
            try:
                rsp = self.fetch(url, headers={"User-Agent": UA,
                                               "Referer": self.site_url + "/"}, timeout=15)
            except TypeError:
                rsp = self.fetch(url)
            content = rsp.content if hasattr(rsp, "content") else b""
            ctype = "image/jpeg"
            if hasattr(rsp, "headers"):
                ctype = rsp.headers.get("Content-Type", "image/jpeg")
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
