# coding=utf-8
"""
达达兔影视 www.wangsoso.com | TVBox Python 爬虫 
关键:
  - MacCMS10 + ewave 模板 (a_0013)
  - 12 段 vodshow 路由: /vodshow/{tid}-{area}-{by}-{class}-{lang}-{letter}-{level}-{order}-{page}-{state}-{tag}-{year}.html
    (seg0=类型ID seg2=排序time/hits/score seg8=页码 段位已实测破译)
  - 分类页 /vodtype/{tid}.html 为聚合页(不可翻页), 筛选列表走 /vodshow/
  - 搜索 /vodsearch/{wd}-------------.html (13横杠, 页码在 seg10)
  - 播放页 var player_aaaa 的 url 即真 m3u8 直链 (bfzym3u8 高清云播, 无防盗链)
  - 副标题: 卡片 video-duration (更新至HD/完结/更新至第X集) 与详情 状态 完全一致
  - 影片数量实时同步: 每次请求现读 <span class="num">1/1716</span> 与 $(".ewave-total").text(41166)
  - 简介添加指定前缀
"""
import re
import sys
import json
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
                print("[wangsoso]", *a)
            except Exception:
                pass

    Spider = _BaseSpider


HOST = "https://www.wangsoso.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
DEFAULT_PIC = "https://baofeng.60mhw.com/upload/site/20251124-1/935ea242d4739d5e0e1e3438e3ce4185.png"

INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"

# 站点导航六大类 (与网站完全一致)
CLASSES = [
    {"type_id": "1",  "type_name": "电影"},
    {"type_id": "2",  "type_name": "电视剧"},
    {"type_id": "3",  "type_name": "综艺"},
    {"type_id": "4",  "type_name": "动漫"},
    {"type_id": "35", "type_name": "动画片"},
    {"type_id": "36", "type_name": "短剧"},
]

# 网站列表页仅有一种筛选: 排序 (按更新/按人气/按评分), 与网站完全一致
_SORTS = [{"n": "按更新", "v": "time"},
          {"n": "按人气", "v": "hits"},
          {"n": "按评分", "v": "score"}]

FILTERS = {}
for c in CLASSES:
    FILTERS[c["type_id"]] = [
        {"key": "sort_field", "name": "排序",
         "value": [_SORTS[0]] + _SORTS[1:]},
    ]

_SORT_CN = {"按更新": "time", "最新": "time", "time": "time",
            "按人气": "hits", "热门": "hits", "人气": "hits", "hits": "hits",
            "按评分": "score", "评分": "score", "score": "score"}


# ===================== 正则 =====================
# 列表卡片 (grid + swiper 通用): /voddetail/N.html title + 图片 + 副标题
_RE_CARD = re.compile(
    r'<a class="video-link" href="(/voddetail/(\d+))\.html" title="([^"]*)"[\s\S]{0,400}?'
    r'(?:data-original|data-background)="([^"]+)"[\s\S]{0,200}?'
    r'video-duration">([^<]*)</div>',
    re.I)

# 搜索页卡片 (detail-search 结构)
_RE_SEARCH_CARD = re.compile(
    r'<a class="detail-img-link" href="(/voddetail/(\d+))\.html" title="([^"]*)"[\s\S]{0,400}?'
    r'(?:data-original|data-background)="([^"]+)"',
    re.I)

# 兜底: 详情链接 + 任意图片
_RE_HREF = re.compile(r'href="(/voddetail/\d+)\.html', re.I)
_RE_IMG = re.compile(
    r'(?:data-original|data-background)="(https?://[^"]+)"', re.I)

# 分页: <span class="num">1/1716</span> ; 总数: $(".ewave-total").text(41166);
_RE_NUM = re.compile(r'<span class="num">\s*\d+/(\d+)\s*</span>', re.I)
_RE_TOTAL = re.compile(r'ewave-total"\)\.text\((\d+)\)', re.I)

# 详情页
_RE_TITLE = re.compile(r'<h1 class="media-title[^>]*>([\s\S]*?)</h1>', re.I)
_RE_PIC = re.compile(
    r'<div class="detail-img"><img src="([^"]+)"', re.I)
_RE_INTRO = re.compile(
    r'<p class="detail-intro-txt[^"]*">([\s\S]*?)</p>', re.I)
_RE_INTRO_LI = re.compile(
    r'简介：</span>([\s\S]*?)</li>', re.I)
_RE_META_DESC = re.compile(
    r'<meta[^>]*name=["\']description["\'][^>]*content=["\']([^"\']*)["\']',
    re.I)
_RE_REMARK = re.compile(r'<span>状态：([^<]+)</span>', re.I)
_RE_YEAR = re.compile(r'年份：<span>([^<]+)', re.I)
_RE_AREA = re.compile(r'地区：<span>([^<]+)', re.I)
_RE_LANG = re.compile(r'语言：<span>([^<]+)', re.I)
_RE_TYPE = re.compile(r'类型：<span>\s*<a[^>]*>([^<]+)</a>', re.I)
_RE_DOUBAN = re.compile(r'豆瓣：([\d.]+)分', re.I)
_RE_ACTOR = re.compile(r'<span>主演：([\s\S]*?)</span>', re.I)
_RE_DIRECTOR = re.compile(r'<span>导演：([\s\S]*?)</span>', re.I)
_RE_A_TAG = re.compile(r'<a[^>]*>([^<]+)</a>', re.I)

# 详情页线路 tabs: <li class="swiper-slide ewave-tab active" data-target="#ewave-playlist-1">高清云播</li>
_RE_TABS = re.compile(
    r'ewave-tab[^>]*data-target="#ewave-playlist-(\d+)">([^<]+)</li>', re.I)
# 剧集: <a href="/vodplay/128271-1-1.html">TC</a>
_RE_EP = re.compile(r'<a href="(/vodplay/[^"]+)">([^<]+)</a>', re.I)

# 播放页 player_aaaa
_RE_PLAYER = re.compile(
    r'var\s+player_aaaa\s*=\s*(\{.*?\})\s*</script>', re.S | re.I)

# 线路别名兜底 (tab 名缺失时)
_LINE_ALIAS = {"bfzym3u8": "高清云播"}


class Spider(Spider):

    def getName(self):
        return "达达兔影视"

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
        self._play_cache = {}
        self.log("init: site=%s" % self.site_url)

    def _fetch(self, url, timeout=20, headers=None):
        try:
            h = dict(self.headers)
            if headers:
                h.update(headers)
            rsp = self.fetch(url, headers=h, timeout=timeout)
            if hasattr(rsp, "text"):
                return rsp.text or ""
            return rsp.content.decode("utf-8", "ignore")
        except Exception as e:
            self.log("fetch FAIL %s -> %s" % (url, e))
            return ""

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

    def _extract_videos(self, html, list_only=False):
        """列表卡片提取: vodshow/vodtype 页顶部有 12 部热播滑动块(跨页重复),
        list_only=True 时只取下方分页列表区, 保证翻页不混入重复影片"""
        videos = []
        seen = set()
        if not html:
            self.log("  HTML 为空")
            return videos
        target = html
        if list_only:
            i = html.find("list-order-wrap")
            if i >= 0:
                target = html[i:]
        matches = _RE_CARD.findall(target)
        for href, _vid, alt, pic, remark in matches:
            if href in seen:
                continue
            seen.add(href)
            videos.append({
                "vod_id":      href,
                "vod_name":    self._clean(alt)[:100],
                "vod_pic":     self._fix_url(pic) or self.default_pic,
                "vod_remarks": self._clean(remark)[:40],
            })
        if videos:
            self.log("  卡片: %d 条" % len(videos))
            return videos

        # 兜底: 分开抓 href + img
        hrefs = _RE_HREF.findall(html)
        imgs = _RE_IMG.findall(html)
        for i, href in enumerate(hrefs):
            if href in seen:
                continue
            seen.add(href)
            pic = imgs[i] if i < len(imgs) else ""
            videos.append({
                "vod_id":      href,
                "vod_name":    href.rsplit("/", 1)[-1],
                "vod_pic":     self._fix_url(pic) or self.default_pic,
                "vod_remarks": "",
            })
        return videos

    def _extract_search(self, html):
        videos = []
        seen = set()
        if not html:
            return videos
        matches = _RE_SEARCH_CARD.findall(html)
        for href, _vid, alt, pic in matches:
            if href in seen:
                continue
            seen.add(href)
            videos.append({
                "vod_id":      href,
                "vod_name":    self._clean(alt)[:100],
                "vod_pic":     self._fix_url(pic) or self.default_pic,
                "vod_remarks": "",
            })
        if not videos:
            return self._extract_videos(html)
        return videos

    def _page_info(self, html):
        """现读分页 num 1/1716 与 ewave-total, 保证影片数量与网站实时同步"""
        pagecount = 1
        m = _RE_NUM.search(html or "")
        if m:
            try:
                pagecount = max(1, int(m.group(1)))
            except Exception:
                pass
        total = None
        mt = re.search(r'ewave-total"\)\.text\((\d+)\)', html or "")
        if mt:
            try:
                total = int(mt.group(1))
            except Exception:
                total = None
        return pagecount, total

    def _norm_filter(self, kind, val):
        """筛选值清洗: 防 '全部'/中文/垃圾值污染 URL (陷阱161 同款修复)"""
        if val in (None, "", "全部", -1, "-1"):
            return ""
        val = str(val).strip()
        if kind == "sort":
            return _SORT_CN.get(val, "")
        return ""

    def _build_show_url(self, type_id, page, by=""):
        """12 段 vodshow 路由: seg0=tid seg2=by seg8=page, 其余留空"""
        segs = [str(type_id), "", by or "time", "", "", "",
                "", "", str(page), "", "", ""]
        return "%s/vodshow/%s.html" % (self.site_url, "-".join(segs))

    def _build_search_url(self, wd, page=1):
        """14 段 vodsearch 路由 (13 横杠): seg0=wd seg10=page, 与网站分页链接完全一致"""
        q = urllib.parse.quote(str(wd))
        segs = [q, "", "", "", "", "", "", "", "", "", str(page), "", "", ""]
        return "%s/vodsearch/%s.html" % (self.site_url, "-".join(segs))

    # ===================== 对外接口 =====================
    def homeContent(self, filter=False):
        return {"class": CLASSES, "filters": FILTERS}

    def homeVideoContent(self):
        html = self._fetch(self.site_url + "/")
        videos = self._extract_videos(html)
        return {"list": videos[:40]}

    def categoryContent(self, tid, pg, filter, extend):
        page = int(pg) if pg else 1
        if isinstance(extend, str):
            try:
                extend = json.loads(extend)
            except Exception:
                extend = {}
        if not extend:
            extend = {}

        # 筛选: 排序 (与网站 按更新/按人气/按评分 完全一致)
        by = self._norm_filter("sort", extend.get("sort_field")) or "time"

        url = self._build_show_url(tid, page, by)
        self.log("category: %s" % url)
        html = self._fetch(url)
        self.log("  HTML 长度: %d" % len(html))

        videos = self._extract_videos(html, list_only=True)
        pagecount, total = self._page_info(html)
        if total is None:
            total = pagecount * 24
        self.log("  最终: %d 条, 页 %d/%d, 总数 %d" %
                 (len(videos), page, pagecount, total))

        return {
            "list": videos, "page": page, "pagecount": pagecount,
            "limit": 24, "total": total,
        }

    def searchContent(self, key, quick, pg="1"):
        page = int(pg) if pg else 1
        url = self._build_search_url(key, page)
        self.log("search: %s" % url)
        html = self._fetch(url)
        self.log("  HTML 长度: %d" % len(html))
        videos = self._extract_search(html)
        pagecount, _total = self._page_info(html)
        self.log("  搜索: %d 条, 页 %d/%d" % (len(videos), page, pagecount))
        return {
            "list": videos, "page": page, "pagecount": pagecount,
            "limit": 10, "total": 999,
        }

    def searchContentPage(self, key, quick, pg="1"):
        return self.searchContent(key, quick, pg)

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

        # 标题
        name = ""
        m = _RE_TITLE.search(html)
        if m:
            name = self._clean(m.group(1))
        if not name:
            m = re.search(r"<title>(.*?)</title>", html, re.S)
            if m:
                name = self._clean(m.group(1).split("_")[0])
        if not name:
            name = vod_id

        # 封面
        pic = self.default_pic
        m = _RE_PIC.search(html)
        if m:
            pic = self._fix_url(m.group(1))
        else:
            m = re.search(r'data-original="([^"]+)"', html)
            if m:
                pic = self._fix_url(m.group(1))

        # 副标题(状态): 更新至HD / 完结 / 更新至第X集, 与网站完全一致
        remark = ""
        m = _RE_REMARK.search(html)
        if m:
            remark = self._clean(m.group(1))

        # 元信息
        year = self._re_meta(html, _RE_YEAR)
        area = self._re_meta(html, _RE_AREA)
        lang = self._re_meta(html, _RE_LANG)
        vtype = self._re_meta(html, _RE_TYPE)
        douban = self._re_meta(html, _RE_DOUBAN)

        director = ""
        m = _RE_DIRECTOR.search(html)
        if m:
            director = " ".join(_RE_A_TAG.findall(m.group(1))) or \
                self._clean(m.group(1))

        actor = ""
        m = _RE_ACTOR.search(html)
        if m:
            actor = " ".join(_RE_A_TAG.findall(m.group(1))) or \
                self._clean(m.group(1))

        # 简介多层兜底 + 前缀
        content = ""
        m = _RE_INTRO.search(html)
        if m:
            content = self._clean(m.group(1))
        if not content:
            m = _RE_INTRO_LI.search(html)
            if m:
                content = self._clean(m.group(1))
        if not content:
            m = _RE_META_DESC.search(html)
            if m:
                content = self._clean(m.group(1))
        content = INTRO_PREFIX + "\n" + content if content else INTRO_PREFIX

        # ===== 线路 + 剧集 =====
        tabs = _RE_TABS.findall(html)
        self.log("  线路: %s" % tabs)
        play_from = []
        play_url = []
        if tabs:
            for sid, tab_name in tabs:
                seg_html = ""
                mzone = re.search(
                    r'id="ewave-playlist-%s">([\s\S]{0,60000}?)</div>\s*</div>\s*</div>'
                    % re.escape(sid), html)
                if mzone:
                    seg_html = mzone.group(1)
                eps = []
                if seg_html:
                    for ep_url, ep_name in _RE_EP.findall(seg_html):
                        eps.append("%s$%s" % (self._clean(ep_name), ep_url))
                if not eps:
                    continue
                alias = self._clean(tab_name) or \
                    _LINE_ALIAS.get("bfzym3u8", "高清云播")
                play_from.append(alias)
                play_url.append("#".join(eps))
        if not play_from:
            self.log("  无剧集")
            return {"list": []}

        self.log("  线路数: %d, 各线路集数: %s" %
                 (len(play_from), [len(u.split("#")) for u in play_url]))

        return {"list": [{
            "vod_id": vod_id,
            "vod_name": name,
            "vod_pic": pic,
            "vod_content": content,
            "vod_actor": actor,
            "vod_director": director,
            "vod_year": year,
            "vod_area": area,
            "vod_language": lang,
            "vod_type": vtype,
            "vod_score": douban,
            "vod_remarks": remark or ("%d条线路" % len(play_from)),
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url),
        }]}

    def _re_meta(self, html, rex):
        try:
            m = rex.search(html)
            if m:
                return self._clean(m.group(1))
        except Exception:
            pass
        return ""

    # -------- 播放 --------
    def playerContent(self, flag, id, vipFlags):
        play_page = id if id.startswith("http") else self._fix_url(id)
        self.log("player: %s" % play_page)

        now = 0
        try:
            import time as _t
            now = int(_t.time())
        except Exception:
            pass
        if play_page in self._play_cache:
            ts, res = self._play_cache[play_page]
            if now - ts < 600:
                return res

        html = self._fetch(play_page)
        real_m3u8 = ""
        m = _RE_PLAYER.search(html) if html else None
        if m:
            try:
                raw = m.group(1)
                raw = (raw.replace("\\/", "/").replace('\\"', '"')
                          .replace("\\\\", "\\"))
                pj = json.loads(raw)
                real_m3u8 = (pj.get("url") or "").strip()
                self.log("  from=%s encrypt=%s url=%s" %
                         (pj.get("from"), pj.get("encrypt"), real_m3u8[:160]))
            except Exception:
                mu = re.search(r'"url"\s*:\s*"([^"]+)"', m.group(1))
                if mu:
                    real_m3u8 = mu.group(1).replace("\\/", "/")

        if real_m3u8.startswith("//"):
            real_m3u8 = "https:" + real_m3u8

        if real_m3u8.startswith("http") and ".m3u8" in real_m3u8.lower():
            res = {
                "parse": 0,
                "playUrl": "",
                "url": real_m3u8,
                "header": {"User-Agent": UA, "Referer": self.site_url + "/"},
            }
            self._play_cache[play_page] = (now, res)
            self.log("  => 直链 m3u8")
            return res

        # 兜底: 交给 TVBox 嗅探
        res = {"parse": 1, "playUrl": "", "url": play_page,
               "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}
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
