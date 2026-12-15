# coding=utf-8
"""
不卡影视 bukayingshi.com | TVBox Python 爬虫 
关键:
  - MacCMS 内核 + 自定义 buka 模板 (Vue 渲染 SSR)
  - 路由: 分类/分页 /buka/{tid}-{pg}.html · 详情 /ying/{id}.html
          播放 /shi/{vod}-{sid}-{nid}.html · 筛选 /vodshow/{12段}.html · 搜索 /vodsearch/{wd}--.html
  - 数量实时: pagecount 每次实时读分类页分页块(末页链接) = 网站实时页数, 零探测零快照
  - 播放: player_aaaa.url (ryplay*/share 播放器页) -> var main 相对路径 -> 真 m3u8 master -> 子清单直链 parse=0
  - 详情: 导演/演员/地区/语言/年份/备注(副标题)/概述 全字段与网站一致
  - 简介添加指定前缀
"""
import re
import sys
import json
import time
import gzip
import ssl
import urllib.parse

sys.path.append('..')

try:
    from base.spider import Spider
except ImportError:
    _USE_URLLIB = False
    try:
        import requests as _rq
        try:
            import urllib3
            urllib3.disable_warnings()
        except Exception:
            pass
    except Exception:
        _USE_URLLIB = True

    class _Rsp(object):
        """标准库响应包装(兼容 .text/.content/.headers)"""
        def __init__(self, data, headers):
            self.content = data
            self.text = data.decode("utf-8", "ignore")
            self.headers = headers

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

        def _uget(self, url, headers, timeout):
            import urllib.request as _ur
            req = _ur.Request(url, headers=headers or {})
            ctx = ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
            rsp = _ur.urlopen(req, timeout=timeout, context=ctx)
            data = rsp.read()
            if rsp.headers.get("Content-Encoding", "") == "gzip":
                try:
                    data = gzip.decompress(data)
                except Exception:
                    pass
            return _Rsp(data, dict(rsp.headers))

        def fetch(self, url, headers=None, **kw):
            timeout = kw.pop('timeout', 15)
            if _USE_URLLIB:
                return self._uget(url, headers, timeout)
            r = self._sess.get(url, headers=headers, timeout=timeout, **kw)
            r.encoding = 'utf-8'
            return r

        def log(self, *a, **kw):
            try:
                print("[buka]", *a)
            except Exception:
                pass

    Spider = _BaseSpider


HOST = "https://www.bukayingshi.com"
UA = ("Mozilla/5.0 (Linux; Android 13; M2012K11AC) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0.0.0 Mobile Safari/537.36")

INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"

CLASSES = [
    {"type_id": "1", "type_name": "电影"},
    {"type_id": "2", "type_name": "电视剧"},
    {"type_id": "3", "type_name": "综艺"},
    {"type_id": "4", "type_name": "动漫"},
    {"type_id": "5", "type_name": "短剧"},
]

# ===================== 筛选表(逐字抄网站 /buka/{tid}.html 筛选面板) =====================
_CLASSES_MAP = {
    "1": ["全部", "喜剧", "爱情", "恐怖", "动作", "科幻", "剧情", "战争", "警匪",
          "犯罪", "动画", "奇幻", "武侠", "冒险", "枪战", "悬疑", "惊悚", "经典",
          "青春", "文艺", "微电影", "古装", "历史", "运动", "农村", "儿童", "网络电影"],
    "2": ["全部", "古装", "战争", "青春偶像", "喜剧", "家庭", "犯罪", "动作",
          "奇幻", "剧情", "历史", "经典", "乡村", "情景", "商战", "网剧", "其他"],
    "3": ["全部", "选秀", "情感", "访谈", "播报", "旅游", "音乐", "美食", "纪实",
          "曲艺", "生活", "游戏互动", "财经", "求职"],
    "4": ["全部", "情感", "科幻", "热血", "推理", "搞笑", "冒险", "萝莉", "校园",
          "动作", "机战", "运动", "战争", "少年", "少女", "社会", "原创", "亲子",
          "益智", "励志", "其他"],
    "5": ["全部"],
}
_AREAS_MAP = {
    "1": ["全部", "大陆", "香港", "台湾", "美国", "法国", "英国", "日本", "韩国",
          "德国", "泰国", "印度", "意大利", "西班牙", "加拿大", "其他"],
    "2": ["全部", "内地", "韩国", "香港", "台湾", "日本", "美国", "泰国", "英国",
          "新加坡", "其他"],
    "3": ["全部", "内地", "港台", "日韩", "欧美"],
    "4": ["全部", "国产", "日本", "欧美", "其他"],
    "5": ["全部"],
}
_LANGS_MAP = {
    "1": ["全部", "国语", "英语", "粤语", "闽南语", "韩语", "日语", "法语", "德语", "其它"],
    "2": ["全部", "国语", "英语", "粤语", "闽南语", "韩语", "日语", "其它"],
    "3": ["全部", "国语", "英语", "粤语", "闽南语", "韩语", "日语", "其它"],
    "4": ["全部", "国语", "英语", "粤语", "闽南语", "韩语", "日语", "其它"],
    "5": ["全部"],
}
_YEARS_MAP = {
    "1": ["全部", "2018", "2017", "2016", "2015", "2014", "2013", "2012", "2011", "2010"],
    "2": ["全部", "2018", "2017", "2016", "2015", "2014", "2013", "2012", "2011",
          "2010", "2009", "2008", "2006", "2005", "2004"],
    "3": ["全部", "2018", "2017", "2016", "2015", "2014", "2013", "2012", "2011",
          "2010", "2009", "2008", "2007", "2006", "2005", "2004"],
    "4": ["全部", "2018", "2017", "2016", "2015", "2014", "2013", "2012", "2011",
          "2010", "2009", "2008", "2007", "2006", "2005", "2004"],
    "5": ["全部"],
}
# 排序: 网站 vodshow/1--time---------.html => by=time/hits/score
_SORTS = [{"n": "最新", "v": "time"}, {"n": "热门", "v": "hits"}, {"n": "评分", "v": "score"}]

FILTERS = {}
for _c in CLASSES:
    _tid = _c["type_id"]
    FILTERS[_tid] = [
        {"key": "class", "name": "类型",
         "value": [{"n": x, "v": "" if x == "全部" else x}
                   for x in _CLASSES_MAP.get(_tid, ["全部"])]},
        {"key": "area", "name": "地区",
         "value": [{"n": x, "v": "" if x == "全部" else x}
                   for x in _AREAS_MAP.get(_tid, ["全部"])]},
        {"key": "lang", "name": "语言",
         "value": [{"n": x, "v": "" if x == "全部" else x}
                   for x in _LANGS_MAP.get(_tid, ["全部"])]},
        {"key": "year", "name": "年份",
         "value": [{"n": x, "v": "" if x == "全部" else x}
                   for x in _YEARS_MAP.get(_tid, ["全部"])]},
        {"key": "by", "name": "排序", "value": _SORTS},
    ]


# ===================== 正则 =====================
# 卡片: <a href="/ying/{id}.html" ... video-item ...><img ... src="..." alt="名" ...>
_RE_CARD = re.compile(
    r'<a[^>]*href="(/ying/\d+\.html)"[^>]*>'
    r'[\s\S]{0,800}?'
    r'<img[^>]*?(?:data-src|src)="([^"]*)"[^>]*?alt="([^"]*)"',
    re.S | re.I)

_RE_HREF = re.compile(r'href="(/ying/\d+\.html)"', re.I)
_RE_IMG = re.compile(
    r'<img[^>]*?(?:data-src|src)="([^"]*)"[^>]*?alt="([^"]*)"',
    re.S | re.I)

# 分页: /buka/{tid}-{pg}.html (末页链接即实时总页数)
_RE_PAGE = re.compile(r'/buka/\d+-(\d+)\.html', re.I)
# vodshow 分页: 路径第7段为页码
_RE_VS_LINK = re.compile(r'href="(/vodshow/[^"]+\.html)"', re.I)
_RE_PAGE_Q = re.compile(r'[?&](?:pg|page)=(\d+)', re.I)

_RE_H1 = re.compile(r'<h1[^>]*>([\s\S]{0,200}?)</h1>', re.I)
_RE_PIC = re.compile(
    r'video-detail-main[\s\S]{0,3000}?<img[^>]*(?:data-src|src)="([^"]+)"', re.I)

# 详情元信息行: 导演:/演员:/地区/语言/年份:/备注:/概述:
_RE_META_ROW = re.compile(
    r'video_appraise_title[^>]*>\s*([^<:：]{1,8})[:：]?\s*</span>\s*'
    r'<div class="video_appraise_list[^"]*"[^>]*>([\s\S]{0,4000}?)</div>',
    re.S | re.I)
_RE_A_TAG_TXT = re.compile(r'<a[^>]*>([^<]+)</a>', re.I)
_RE_PIC_ID = re.compile(r'/img/id/[A-Za-z0-9]+\.(?:jpg|png|webp)', re.I)

# 概述(简介): 完整版优先 > 短版 > meta description
_RE_DESC_FULL = re.compile(
    r'<span class="video-description-full"[^>]*>([\s\S]{0,6000}?)</span>', re.S | re.I)
_RE_DESC_SHORT = re.compile(
    r'<span class="video-description-short"[^>]*>([\s\S]{0,3000}?)</span>', re.S | re.I)
_RE_META_DESC = re.compile(
    r'<meta[^>]*name=["\']description["\'][^>]*content=["\']([^"\']*)["\']', re.I)

# 详情线路 tabs: <div class="...detail_line_ite..." data-source="1"><div>线路名</div>...
_RE_LINE_TAB = re.compile(
    r'<div[^>]*class="[^"]*detail_line_ite[^"]*"[^>]*data-source="(\d+)"[^>]*>'
    r'<div[^>]*>([^<]+)</div>', re.S | re.I)
# 详情剧集组: <div class="video_play_channel_list" data-source="N" ...> ... <a href="/shi/..." episode-item data-episode-name="第01集">
_RE_CH_LIST = re.compile(
    r'class="video_play_channel_list"[^>]*data-source="(\d+)"', re.I)
_RE_EPISODE = re.compile(
    r'<a[^>]*href="(/shi/\d+-\d+-\d+\.html)"[^>]*>', re.I)
_RE_EP_NAME = re.compile(r'data-episode-name="([^"]*)"', re.I)

# 播放页
_RE_PLAYER_AA = re.compile(r'var\s+player_aaaa\s*=\s*({[\s\S]*?})\s*</script>', re.I)
_RE_SHARE_MAIN = re.compile(r'var\s+main\s*=\s*"([^"]+)"', re.I)
_RE_M3U8_SUB = re.compile(r'#EXT-X-STREAM-INF[\s\S]{0,400}?\n([^\#\n][^\n]*)')

# CF 520 / 盾页特征
_RE_CF_ERR = re.compile(r'cf-error-details|Web server is returning|正在检测|cf_chl', re.I)


class Spider(Spider):

    def getName(self):
        return "不卡影视"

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
        self._play_cache = {}
        self.log("init: site=%s" % self.site_url)

    # ===================== 网络层(520 重试 + 无 requests 兜底) =====================
    def _raw_get(self, url, headers, timeout):
        """标准库 urllib GET 兜底(壳子/环境无 requests 时)"""
        req = urllib.request.Request(url, headers=headers)
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        rsp = urllib.request.urlopen(req, timeout=timeout, context=ctx)
        data = rsp.read()
        if rsp.headers.get("Content-Encoding", "") == "gzip":
            try:
                data = gzip.decompress(data)
            except Exception:
                pass
        return data.decode("utf-8", "ignore")

    def _fetch(self, url, timeout=30, headers=None, retries=3):
        # 本站 CF 偶发 520 且常连片出现(实测连续6次才通),
        # 策略: 多轮次 requests 重试 + urllib 兜底 + 终轮补射
        h = dict(self.headers)
        if headers:
            h.update(headers)
        text = ""
        sleeps = [1.0, 1.5, 2.0, 2.0, 2.0]
        for i in range(retries):
            try:
                rsp = self.fetch(url, headers=h, timeout=timeout)
                if hasattr(rsp, "text"):
                    text = rsp.text or ""
                elif hasattr(rsp, "content"):
                    text = rsp.content.decode("utf-8", "ignore")
                else:
                    text = str(rsp)
            except Exception as e:
                self.log("fetch FAIL(%d) %s -> %s" % (i + 1, url, e))
                text = ""
            if text and _RE_CF_ERR.search(text):
                self.log("fetch 520/盾(%d) %s" % (i + 1, url))
                text = ""
            if text:
                return text
            time.sleep(sleeps[i] if i < len(sleeps) else 2.0)
        # requests 通道全灭 -> 标准库兜底
        try:
            import urllib.request
            text = self._raw_get(url, h, timeout)
            if text and _RE_CF_ERR.search(text):
                self.log("urllib 520/盾 %s" % url)
                text = ""
        except Exception as e:
            self.log("urllib FAIL %s -> %s" % (url, e))
            text = ""
        if text:
            return text
        # 终轮补射: 520 连片结束后往往立即恢复, 再试一轮
        for i in range(2):
            time.sleep(2.0)
            try:
                rsp = self.fetch(url, headers=h, timeout=timeout)
                text = (rsp.text or "") if hasattr(rsp, "text") else \
                    (rsp.content.decode("utf-8", "ignore")
                     if hasattr(rsp, "content") else str(rsp))
            except Exception as e:
                self.log("final FAIL(%d) %s -> %s" % (i + 1, url, e))
                text = ""
            if text and _RE_CF_ERR.search(text):
                text = ""
            if text:
                return text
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
        s = re.sub(r"</p\s*>", "\n", s, flags=re.I)
        s = re.sub(r"<p[^>]*>", "\n", s, flags=re.I)
        s = re.sub(r"<[^>]+>", "", s)
        s = (s.replace("&nbsp;", " ").replace("\xa0", " ")
              .replace("&amp;", "&").replace("&quot;", '"')
              .replace("&#39;", "'").replace("&lt;", "<").replace("&gt;", ">")
              .replace("&ldquo;", "“").replace("&rdquo;", "”"))
        s = re.sub(r"[ \t\r\f\v]+", " ", s)
        s = re.sub(r" ?\n ?", "\n", s)
        s = re.sub(r"\n{2,}", "\n", s)
        return s.strip()

    # ===================== 卡片/分页提取 =====================
    def _extract_videos(self, html):
        videos = []
        seen = set()
        if not html:
            self.log("  HTML 为空")
            return videos
        matches = _RE_CARD.findall(html)
        self.log("  完整卡片: %d 条" % len(matches))
        for href, pic, alt in matches:
            href = href.replace("&amp;", "&")
            if href in seen:
                continue
            seen.add(href)
            videos.append({
                "vod_id": href,
                "vod_name": self._clean(alt)[:100] or href.split("/")[-1],
                "vod_pic": self._fix_url(pic),
                "vod_remarks": "",
            })
        if videos:
            return videos
        # 兜底: 分开抓 href + img
        hrefs = []
        for h in _RE_HREF.findall(html):
            if h not in seen:
                seen.add(h)
                hrefs.append(h)
        imgs = _RE_IMG.findall(html)
        self.log("  分开: href=%d img=%d" % (len(hrefs), len(imgs)))
        for i, href in enumerate(hrefs):
            alt, pic = "", ""
            if i < len(imgs):
                pic, alt = imgs[i]
            videos.append({
                "vod_id": href,
                "vod_name": self._clean(alt)[:100] or href.split("/")[-1],
                "vod_pic": self._fix_url(pic),
                "vod_remarks": "",
            })
        return videos

    def _page_count(self, html, tid=""):
        if not html:
            return 1
        # 分类页: /buka/{tid}-{pg}.html 末页链接 = 实时总页数
        if tid:
            pages = [int(p) for p in
                     re.findall(r'/buka/%s-(\d+)\.html' % tid, html, re.I)]
            if pages:
                return max(pages)
        pages = [int(p) for p in _RE_PAGE.findall(html)]
        if pages:
            return max(pages)
        # vodshow 页: 路径第9段为页码(权威12段格式)
        vsp = []
        for link in _RE_VS_LINK.findall(html):
            try:
                path = urllib.parse.unquote(link.split(".html")[0])
                segs = path.split("/")[-1].split("-")
                if len(segs) >= 9 and segs[8].isdigit():
                    vsp.append(int(segs[8]))
            except Exception:
                pass
        if vsp:
            return max(vsp)
        qs = _RE_PAGE_Q.findall(html)
        if qs:
            return max(int(p) for p in qs)
        return 1

    # ===================== vodshow 12 段筛选 URL (逐字照网站链接格式) =====================
    def _vodshow_url(self, tid, extend, pg):
        area = extend.get("area") or ""
        by = extend.get("by") or ""
        cls = extend.get("class") or ""
        lang = extend.get("lang") or ""
        year = extend.get("year") or ""
        # 12 段权威格式(网站自身翻页链接实测): {tid}-{area}-{by}-{class}-{lang}-
        # {letter}-{}-{}-{page}-{}-{}-{year}  即 page 第9段, year 第12段
        # (样本: 1--------1031---.html / 1---喜剧-----2---.html / 1--------33---2018.html)
        pg_seg = "" if pg <= 1 else str(pg)
        segs = [str(tid), area, by, cls, lang, "", "", "", pg_seg, "", "", year]
        path = "-".join(segs)
        return "%s/vodshow/%s.html" % (self.site_url,
                                       urllib.parse.quote(path, safe="-"))

    # ===================== TVBox 生命周期 =====================
    def homeContent(self, filter=False):
        return {"class": CLASSES, "filters": FILTERS}

    def homeVideoContent(self):
        html = self._fetch(self.site_url + "/")
        self.log("home HTML 长度: %d" % len(html))
        videos = self._extract_videos(html)
        return {"list": videos}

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

        if extend:
            url = self._vodshow_url(tid, extend, page)
        else:
            if page <= 1:
                url = "%s/buka/%s.html" % (self.site_url, tid)
            else:
                url = "%s/buka/%s-%d.html" % (self.site_url, tid, page)
        self.log("category: %s" % url)
        html = self._fetch(url)
        self.log("  HTML 长度: %d" % len(html))

        videos = self._extract_videos(html)
        pagecount = self._page_count(html, str(tid) if not extend else "")
        if pagecount < page:
            pagecount = page
        self.log("  最终: %d 条, 总页数: %d" % (len(videos), pagecount))
        return {
            "list": videos, "page": page, "pagecount": pagecount,
            "limit": 24, "total": pagecount * 24,
        }

    def searchContent(self, key, quick, pg="1"):
        page = int(pg) if pg else 1
        kw = urllib.parse.quote(key)
        # 网站 form: action=/vodsearch/-------------.html name=wd -> 标准路由第1段为关键词
        url = "%s/vodsearch/%s-------------.html" % (self.site_url, kw)
        self.log("search: %s" % url)
        html = self._fetch(url)
        # 兜底: 查询串式 (?wd=) 再试一次
        if not html and page <= 1:
            url2 = "%s/vodsearch/-------------.html?wd=%s" % (self.site_url, kw)
            self.log("search 兜底: %s" % url2)
            html = self._fetch(url2)
        self.log("  HTML 长度: %d" % len(html))
        videos = self._extract_videos(html)
        pagecount = self._page_count(html)
        return {
            "list": videos, "page": page, "pagecount": pagecount,
            "limit": 24, "total": pagecount * 24,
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

        # 标题
        name = ""
        try:
            m = _RE_H1.search(html)
            if m:
                name = self._clean(m.group(1))
        except Exception:
            pass
        if not name:
            try:
                m = re.search(r"<title>(.*?)</title>", html, re.S)
                if m:
                    name = self._clean(m.group(1).split("_")[0].split("》")[0].strip("《"))
            except Exception:
                pass
        name = name or vod_id

        # 封面
        pic = ""
        try:
            m = _RE_PIC.search(html)
            if m:
                pic = self._fix_url(m.group(1))
        except Exception:
            pass
        if not pic:
            try:
                m = _RE_PIC_ID.search(html)
                if m:
                    pic = self.site_url + m.group(0)
            except Exception:
                pass

        # 元信息: 导演/演员/地区/语言/年份/备注/概述
        metas = {}
        try:
            for mm in _RE_META_ROW.finditer(html):
                label = mm.group(1).strip()
                body = mm.group(2)
                if label in ("导演", "演员"):
                    names = [self._clean(x) for x in _RE_A_TAG_TXT.findall(body)]
                    names = [x for x in names if x]
                    metas[label] = ", ".join(names)
                else:
                    metas[label] = self._clean(body)
        except Exception:
            pass
        self.log("  元信息: %s" % metas)
        director = metas.get("导演", "")
        actor = metas.get("演员", "")
        vod_area = metas.get("地区", "")
        vod_lang = metas.get("语言", "")
        vod_year = metas.get("年份", "")
        remarks = metas.get("备注", "")

        # 类型: 标题尾部 (…热播XX电影/电视剧/综艺/动漫/短剧)
        vod_class = ""
        try:
            m = re.search(r'热播[^<]*?(电影|电视剧|综艺|动漫|短剧)高清在线观看',
                          html, re.I)
            if m:
                vod_class = m.group(1)
        except Exception:
            pass

        # 副标题 = 网站备注行(更新至第N集/HD中字等), 网站同源
        vod_sub = remarks

        # 概述(简介): 完整版 > 短版 > meta description
        content = ""
        try:
            m = _RE_DESC_FULL.search(html)
            if m:
                content = self._clean(m.group(1))
        except Exception:
            pass
        if not content:
            try:
                m = _RE_DESC_SHORT.search(html)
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

        # ===== 线路与剧集 (详情页全量: detail_line_ite tabs + video_play_channel_list) =====
        tabs = _RE_LINE_TAB.findall(html)
        self.log("  线路tab: %d 条" % len(tabs))
        if not tabs:
            return {"list": []}

        # 剧集按 data-source 分组
        groups = {}
        pos = [(int(m.group(1)), m.start()) for m in _RE_CH_LIST.finditer(html)]
        for i, (ds, start) in enumerate(pos):
            end = pos[i + 1][1] if i + 1 < len(pos) else len(html)
            seg = html[start:end]
            eps = []
            for em in _RE_EPISODE.finditer(seg):
                href = em.group(1).replace("&amp;", "&")
                nm = ""
                tag = em.group(0)
                mn = _RE_EP_NAME.search(tag)
                if mn:
                    nm = self._clean(mn.group(1))
                if not nm:
                    inner = seg[em.end():seg.find("</a>", em.end())]
                    nm = self._clean(inner)
                eps.append("%s$%s" % (nm or "第1集", href))
            groups[ds] = eps
        self.log("  剧集分组: %s" % {k: len(v) for k, v in groups.items()})

        play_from = []
        play_url = []
        for ds, label in tabs:
            eps = groups.get(int(ds)) or []
            if not eps:
                continue
            play_from.append(self._clean(label))
            play_url.append("#".join(eps))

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

        html = self._fetch(play_page)
        share_url = ""
        if html:
            m = _RE_PLAYER_AA.search(html)
            if m:
                try:
                    aa = json.loads(m.group(1))
                    share_url = aa.get("url") or ""
                except Exception:
                    mu = re.search(r'"url"\s*:\s*"([^"]+)"', m.group(1))
                    share_url = mu.group(1) if mu else ""
        self.log("  share_url: %s" % (share_url[:160] if share_url else "EMPTY"))

        real_m3u8 = ""
        if share_url:
            # 情况 A: player_aaaa.url 直接是 m3u8
            if ".m3u8" in share_url.lower() and share_url.startswith("http"):
                real_m3u8 = share_url
            else:
                real_m3u8 = self._resolve_share(share_url)

        if real_m3u8:
            res = {
                "parse": 0,
                "playUrl": "",
                "url": real_m3u8,
                "header": {
                    "User-Agent": UA,
                    "Referer": self.site_url + "/",
                },
            }
            self._play_cache[play_page] = (now, res)
            self.log("  => 直链: %s" % real_m3u8[:160])
            return res

        # 兜底: 交给 TVBox 嗅探 (失败结果不写缓存, 下次点击重新解析,
        # 避免偶发 520 把失败缓存 600s)
        res = {"parse": 1, "playUrl": "", "url": play_page,
               "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}
        return res

    def _resolve_share(self, share_url):
        """ryplay*/share 播放器页 -> var main 相对路径 -> 真 m3u8 (master -> 子清单)"""
        try:
            p = urllib.parse.urlsplit(share_url)
            origin = "%s://%s" % (p.scheme, p.netloc)
        except Exception:
            origin = ""
        share_html = self._fetch(share_url, timeout=20)
        if not share_html:
            return ""
        m = _RE_SHARE_MAIN.search(share_html)
        if not m:
            # 直接在页面里找 m3u8
            mu = re.search(r'(https?://[^\s"\'<>]+\.m3u8[^\s"\'<>]*)', share_html)
            return mu.group(1).replace("\\/", "/") if mu else ""
        main = m.group(1).replace("\\/", "/").replace("&amp;", "&")
        if main.startswith("http"):
            url1 = main
        elif main.startswith("/"):
            url1 = origin + main
        else:
            url1 = origin + "/" + main
        self.log("  m3u8 master: %s" % url1[:160])

        body = self._fetch(url1, timeout=20)
        if not body or "#EXTM3U" not in body:
            return url1
        m2 = _RE_M3U8_SUB.search(body)
        if not m2:
            return url1
        sub = m2.group(1).strip().split("#")[0].strip()
        if sub.startswith("http"):
            return sub
        return urllib.parse.urljoin(url1, sub)

    # ===================== 其他生命周期 =====================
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
