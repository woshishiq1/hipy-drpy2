# coding=utf-8
"""
塔萌影视 tamonavi.com | TVBox Python 爬虫 
关键:
  - MacCMS stui 模板, 无 PoW, 直连即可
  - 分类路由 /video/{slug}/[class/{v}/][area/{v}/][year/{v}/][lang/{v}/][by/{v}/][page/{n}/]
  - 详情 /tamonavidy/{id}/  播放 /tamonaviplay/{id}-{sid}-{nid}/
  - 播放页 player_aaaa.url 直链 m3u8 (encrypt=0); 金鹰云/量子云线路为 /play/ /share/ 页,
    需二次提取 var main 的 m3u8
  - 线路顺序 = 播放页 tab-top 与 play-item 顺序一一对应 (与网站完全一致)
  - 简介添加指定前缀
  - 影片数量/筛选数量/线路播放顺序实时跟随网站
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
                print("[tamo]", *a)
            except Exception:
                pass

    Spider = _BaseSpider


HOST = "https://tamonavi.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
DEFAULT_PIC = "https://img.tamonavi.com/vod/default.jpg"

INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"

# ===================== 分类 =====================
CLASSES = [
    {"type_id": "dianying", "type_name": "电影"},
    {"type_id": "lianxuju", "type_name": "连续剧"},
    {"type_id": "zongyi",   "type_name": "综艺"},
    {"type_id": "dongman",  "type_name": "动漫"},
    {"type_id": "duanju",   "type_name": "短剧"},
]

# 子分类（"按类型"组, 与网站筛选区一致）
_SUB_TYPES = {
    "dianying": [("全部", ""), ("剧情片", "juqingpian"), ("动作片", "dongzuopian"),
                 ("爱情片", "aiqingpian"), ("科幻片", "kehuanpian"), ("喜剧片", "xijupian"),
                 ("恐怖片", "kongbupian"), ("战争片", "zhanzhengpian"), ("悬疑片", "xuanyipian"),
                 ("犯罪片", "fanzuipian"), ("邵氏片", "shaoshipian"), ("古装片", "guzhuangpian"),
                 ("灾难片", "zainanpian"), ("记录片", "jilupian"), ("历史片", "lishipian")],
    "lianxuju": [("全部", ""), ("国产剧", "guochanju"), ("港台剧", "gangtaiju"),
                 ("日韩剧", "rihanju"), ("欧美剧", "oumeiju"), ("马泰剧", "mataiju"),
                 ("海外剧", "haiwaiju"), ("穿越剧", "chuanyueju"), ("都市剧", "dushiju")],
    "zongyi":   [("全部", ""), ("大陆综艺", "daluzongyi"), ("日韩综艺", "rihanzongyi"),
                 ("港台综艺", "gangtaizongyi"), ("海外综艺", "haiwaizongyi"),
                 ("综合综艺", "zonghezongyi")],
    "dongman":  [("全部", ""), ("国产动漫", "guochandongman"), ("港台动漫", "gangtaidongman"),
                 ("日韩动漫", "rihandongman"), ("欧美动漫", "oumeidongman"),
                 ("动漫电影", "dongmandianying"), ("海外动漫", "haiwaidongman"),
                 ("综合动漫", "zonghedongman")],
    "duanju":   [("全部", ""), ("爽文短剧", "shuangwenduanju"), ("影视解说", "yingshijieshuo")],
}

_YEARS = [{"n": "全部", "v": ""}] + \
         [{"n": str(y), "v": str(y)} for y in range(2025, 2009, -1)]

_SORTS = [{"n": "时间", "v": "time"}, {"n": "人气", "v": "hits"}, {"n": "评分", "v": "score"}]


def _mk(vals):
    return [{"n": n, "v": v} for n, v in vals]


# 筛选值（照抄网站 href 原文, 含 dianying 特有的 "+" 前缀怪癖）
_FILTER_MAP = {
    "dianying": {
        "class": [("动作", "动作"), ("喜剧", "+喜剧"), ("爱情", "+爱情"), ("科幻", "+科幻"),
                  ("恐怖", "+恐怖"), ("剧情", "+剧情")],
        "area":  [("中国", "中国"), ("美国", "+美国"), ("韩国", "+韩国"), ("日本", "+日本"),
                  ("英国", "+英国"), ("法国", "+法国")],
        "lang":  [("国语", "国语"), ("英语", "+英语"), ("韩语", "+韩语"), ("日语", "+日语"),
                  ("法语", "+法语")],
    },
    "lianxuju": {
        "class": [("家庭", "家庭"), ("情感", "情感"), ("都市", "都市"), ("青春", "青春"),
                  ("成长", "成长"), ("犯罪", "犯罪"), ("励志", "励志"),
                  ("历史", "历史"), ("文艺", "文艺"), ("悬疑", "悬疑"), ("现实", "现实"),
                  ("职场", "职场"), ("法庭", "法庭"), ("教育", "教育"), ("女性", "女性"),
                  ("社会", "社会"), ("灾难", "灾难"), ("传记", "传记"), ("农村", "农村"),
                  ("军旅", "军旅"), ("抗战", "抗战"), ("改革", "改革"), ("年代", "年代"),
                  ("官场", "官场"), ("黑帮", "黑帮")],
        "area":  [("中国", "中国"), ("美国", "美国"), ("韩国", "韩国"), ("日本", "日本"),
                  ("法国", "法国"), ("德国", "德国"), ("印度", "印度"), ("泰国", "泰国"),
                  ("英国", "英国"), ("澳大利亚", "澳大利亚"), ("加拿大", "加拿大"),
                  ("俄罗斯", "俄罗斯"), ("西班牙", "西班牙"), ("意大利", "意大利")],
        "lang":  [("日语", "日语"), ("韩语", "韩语"), ("普通话", "普通话")],
    },
    "zongyi": {
        "class": [("真人秀", "真人秀"), ("歌唱", "歌唱"), ("舞蹈", "舞蹈"), ("脱口秀", "脱口秀"),
                  ("竞技", "竞技"), ("选秀", "选秀"), ("访谈", "访谈"), ("游戏", "游戏"),
                  ("喜剧", "喜剧"), ("亲子", "亲子"), ("生活", "生活"), ("旅行", "旅行"),
                  ("料理", "料理"), ("情感", "情感"), ("悬疑", "悬疑"), ("才艺", "才艺"),
                  ("文艺", "文艺"), ("挑战", "挑战")],
        "area":  [("大陆", "大陆")],
        "lang":  [("国语", "国语"), ("粤语", "粤语"), ("英语", "英语"), ("日语", "日语"),
                  ("韩语", "韩语"), ("法语", "法语"), ("其他", "其他")],
    },
    "dongman": {
        "class": [("动作", "动作"), ("喜剧", "喜剧"), ("爱情", "爱情"), ("科幻", "科幻"),
                  ("剧情", "剧情"), ("战争", "战争"), ("悬疑", "悬疑"), ("犯罪", "犯罪"),
                  ("恐怖", "恐怖"), ("动画", "动画"), ("奇幻", "奇幻"), ("冒险", "冒险"),
                  ("古装", "古装"), ("灾难", "灾难"), ("纪录", "纪录"), ("音乐", "音乐"),
                  ("青春", "青春"), ("文艺", "文艺")],
        "area":  [("日本", "日本"), ("中国大陆", "中国大陆"), ("美国", "美国"),
                  ("欧洲", "欧洲"), ("其他", "其他")],
        "lang":  [("普通话", "普通话"), ("英语", "英语"), ("粤语", "粤语"), ("日语", "日语"),
                  ("韩语", "韩语"), ("法语", "法语"), ("德语", "德语"), ("西班牙语", "西班牙语"),
                  ("意大利语", "意大利语"), ("俄语", "俄语"), ("葡萄牙语", "葡萄牙语"),
                  ("阿拉伯语", "阿拉伯语")],
    },
    "duanju": {
        "class": [("热血", "热血"), ("武侠", "武侠"), ("冒险", "冒险"), ("枪战", "枪战"),
                  ("格斗", "格斗"), ("犯罪", "犯罪"), ("特工", "特工"), ("战争", "战争"),
                  ("科幻", "科幻"), ("灾难", "灾难"), ("复仇", "复仇"), ("警匪", "警匪"),
                  ("英雄", "英雄"), ("谍战", "谍战"), ("硬汉", "硬汉")],
        "area":  [("日本", "日本"), ("中国大陆", "中国大陆"), ("美国", "美国"),
                  ("欧洲", "欧洲"), ("其他", "其他")],
        "lang":  [("国语", "国语"), ("粤语", "粤语"), ("韩语", "韩语"), ("日语", "日语"),
                  ("英语", "英语"), ("其他", "其他")],
    },
}


def _build_filters():
    filters = {}
    for c in CLASSES:
        tid = c["type_id"]
        fm = _FILTER_MAP.get(tid, {})
        # 每组首位补"全部" (与网站一致; 排序组网站无"全部"故不加)
        fl = [
            {"key": "type", "name": "类型", "value": _mk(_SUB_TYPES.get(tid, []))},
            {"key": "class", "name": "剧情",
             "value": [{"n": "全部", "v": ""}] +
                      [{"n": n, "v": v} for n, v in fm.get("class", [])]},
            {"key": "area", "name": "地区",
             "value": [{"n": "全部", "v": ""}] +
                      [{"n": n, "v": v} for n, v in fm.get("area", [])]},
            {"key": "year", "name": "年份", "value": _YEARS},
            {"key": "lang", "name": "语言",
             "value": [{"n": "全部", "v": ""}] +
                      [{"n": n, "v": v} for n, v in fm.get("lang", [])]},
            {"key": "by", "name": "排序", "value": _SORTS},
        ]
        filters[tid] = fl
    return filters


FILTERS = _build_filters()


# ===================== 正则 =====================
_RE_CARD = re.compile(
    r'<a class="stui-vodlist__thumb[^"]*"\s+href="(/tamonaviplay/(\d+)-\d+-\d+/)"\s+'
    r'title="([^"]*)"\s+data-original="([^"]*)"', re.S | re.I)
_RE_CARD_TEXT = re.compile(
    r'<a class="stui-vodlist__thumb[^"]*"\s+href="(/tamonaviplay/(\d+)-\d+-\d+/)"\s+'
    r'title="([^"]*)"\s+data-original="([^"]*)"[^>]*>[\s\S]{0,200}?'
    r'class="pic-text[^"]*">([^<]*)</span>', re.S | re.I)

_RE_PAGE_TOTAL = re.compile(r'共检索到[“"]?(\d+)[”"]?条')
_RE_LAST_PAGE = re.compile(r'href="/(?:video|tag)/[^"]*page/(\d+)/[^"]*"[^>]*>\s*尾页')
_RE_LAST_PAGE_TAG = re.compile(r'href="/tag/page/(\d+)/wd/[^"]*"[^>]*>\s*尾页')

_RE_H1 = re.compile(r'<h1 class="title">([^<]+)</h1>', re.I)
_RE_PIC = re.compile(r'stui-content__thumb[\s\S]{0,300}?data-original="([^"]+)"', re.I)
_RE_DETAIL_CONTENT = re.compile(
    r'<span class="detail-content"[^>]*>([\s\S]*?)</span>', re.I)
_RE_DATAS = re.compile(r'<p class="data">([\s\S]*?)</p>', re.I)
_RE_TYPE_YEAR = re.compile(r'类型：([\s\S]*?)\s*/\s*地区：([\s\S]*?)\s*/\s*年份：([\d]{4})')
_RE_ACTOR = re.compile(r'主演：([\s\S]*?)(?:</p>|$)')
_RE_DIRECTOR = re.compile(r'导演：([\s\S]*?)(?:</p>|$)')
_RE_UPDATE = re.compile(r'更新：([\d\-]+)')
_RE_PLAY_NOW = re.compile(r'class="play-btn"><a href="(/tamonaviplay/[^"]+)"')

# 播放页
_RE_PLAYER = re.compile(r'var player_aaaa\s*=\s*(\{.*?\})\s*</script>', re.S)
_RE_TAB_GROUP = re.compile(
    r'<ul class="tab-top play-tab[^"]*">([\s\S]*?)</ul>', re.I)
_RE_TAB_LI = re.compile(r'<li[^>]*><a href="javascript:;">([^<]+)</a></li>')
_RE_PLAY_GROUP = re.compile(
    r'<div class="play-item[^"]*">\s*<ul class="stui-play__list[^"]*">([\s\S]*?)</ul>', re.I)
_RE_EP = re.compile(r'<li[^>]*><a href="(/tamonaviplay/[^"]+)">([^<]*)</a></li>')

# 二级 m3u8 提取 (金鹰云 /play/xx  量子云 /share/xx)
_RE_ANY_M3U8 = re.compile(r'[\'"]([^\'"]*\.m3u8[^\'"]*)[\'"]')

# ===== 敏感内容剔除 =====
# 网站唯一的伦理/成人类入口: 连续剧"按剧情"的"伦理"值 (影片共个位数)
# 实时拉取该筛选页的影片 id 作为黑名单, 缓存 6h, 列表/搜索输出时剔除
_ETHIC_URL = "/video/lianxuju/class/%E4%BC%A6%E7%90%86/"
_ETHIC_FALLBACK = {"105625", "105631", "228422", "228973", "67607", "6927"}


class Spider(Spider):

    def getName(self):
        return "塔萌影视"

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
        self._detail_cache = {}
        self._master_cache = {}   # master m3u8 -> 单层清单 (缓存 1h)
        self._ethic_ids = set()
        self._ethic_ts = 0
        self._search_ts = 0.0   # 网站搜索频控: 间隔5秒
        self.log("init: site=%s" % self.site_url)

    def _ethic_block(self):
        """伦理/成人影片黑名单 (实时跟随网站, 缓存 6h)"""
        now = int(time.time())
        if self._ethic_ids and now - self._ethic_ts < 21600:
            return self._ethic_ids
        html = self._fetch(self.site_url + _ETHIC_URL, timeout=15)
        ids = set(re.findall(r'/tamonavidy/(\d+)/', html)) if html else set()
        if ids:
            self._ethic_ids = ids
            self._ethic_ts = now
            self.log("伦理黑名单: %d 部" % len(ids))
        else:
            # 拉取失败用已知名单兜底, 避免漏剔
            if not self._ethic_ids:
                self._ethic_ids = set(_ETHIC_FALLBACK)
            self._ethic_ts = now - 21600 + 1800  # 30min 后重试
        return self._ethic_ids

    def _fetch(self, url, timeout=25, headers=None, referer=None):
        try:
            h = dict(self.headers)
            if referer:
                h["Referer"] = referer
            if headers:
                h.update(headers)
            rsp = self.fetch(url, headers=h, timeout=timeout)
            if hasattr(rsp, "text"):
                text = rsp.text or ""
            elif hasattr(rsp, "content"):
                text = rsp.content.decode("utf-8", "ignore")
            else:
                text = str(rsp)
            # CDN 偶发空响应 (ikun等CDN实测会瞬时空响应): 间隔重试一次
            if not text:
                time.sleep(0.8)
                rsp = self.fetch(url, headers=h, timeout=timeout)
                if hasattr(rsp, "text"):
                    text = rsp.text or ""
                elif hasattr(rsp, "content"):
                    text = rsp.content.decode("utf-8", "ignore")
                else:
                    text = str(rsp)
            # 网站频控拦截页 ("搜索时间间隔为5秒"): 等足间隔后重试一次
            if "请不要频繁操作" in text or "mac_msg_jump" in text:
                self.log("频控拦截, 等待 5.5s 重试")
                time.sleep(5.5)
                rsp = self.fetch(url, headers=h, timeout=timeout)
                if hasattr(rsp, "text"):
                    text = rsp.text or ""
                elif hasattr(rsp, "content"):
                    text = rsp.content.decode("utf-8", "ignore")
                else:
                    text = str(rsp)
            return text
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

    def _seg(self, v):
        """筛选值 -> URL path 段 (保留 dianying 特有的 '+' 前缀)"""
        return urllib.parse.quote(str(v).strip(), safe="+")

    def _extract_videos(self, html):
        videos = []
        seen = set()
        if not html:
            return videos
        block = self._ethic_block()
        matches = _RE_CARD_TEXT.findall(html)
        for href, vid, title, pic, note in matches:
            if vid in seen or vid in block:
                continue
            seen.add(vid)
            videos.append({
                "vod_id": "/tamonavidy/%s/" % vid,
                "vod_name": self._clean(title)[:100],
                "vod_pic": self._fix_url(pic) or self.default_pic,
                "vod_remarks": self._clean(note),
            })
        if videos:
            return videos
        for href, vid, title, pic in _RE_CARD.findall(html):
            if vid in seen or vid in block:
                continue
            seen.add(vid)
            videos.append({
                "vod_id": "/tamonavidy/%s/" % vid,
                "vod_name": self._clean(title)[:100],
                "vod_pic": self._fix_url(pic) or self.default_pic,
                "vod_remarks": "",
            })
        return videos

    def _page_count(self, html):
        m = _RE_LAST_PAGE.search(html)
        if m:
            return int(m.group(1))
        return 1 if self._extract_videos(html) else 0

    # ================= TVBox 接口 =================
    def homeContent(self, filter=False):
        return {"class": CLASSES, "filters": FILTERS}

    def homeVideoContent(self):
        html = self._fetch(self.site_url + "/")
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

        slug = (extend.get("type") or tid).strip()
        if not slug:
            slug = tid

        segs = []
        if extend.get("class"):
            segs.append("class/" + self._seg(extend["class"]))
        if extend.get("area"):
            segs.append("area/" + self._seg(extend["area"]))
        if extend.get("year"):
            segs.append("year/" + self._seg(extend["year"]))
        if extend.get("lang"):
            segs.append("lang/" + self._seg(extend["lang"]))
        if extend.get("by"):
            segs.append("by/" + self._seg(extend["by"]))
        segs.append("page/%d/" % page)

        url = "%s/video/%s/%s" % (self.site_url, slug, "/".join(segs))
        self.log("category: %s" % url)
        html = self._fetch(url)
        videos = self._extract_videos(html)
        pagecount = self._page_count(html)
        self.log("  %d 条, 尾页 %d" % (len(videos), pagecount))

        return {
            "list": videos, "page": page, "pagecount": pagecount,
            "limit": 12, "total": pagecount * 12,
        }

    def searchContent(self, key, quick, pg="1"):
        # 网站规则: 搜索间隔须 >= 5 秒, 主动遵守避免被拦
        now = time.time()
        wait = 5.5 - (now - self._search_ts)
        if wait > 0:
            time.sleep(wait)
        self._search_ts = time.time()

        page = int(pg) if pg else 1
        kw = urllib.parse.quote(str(key).strip(), safe="")
        if page <= 1:
            url = "%s/tag/wd/%s/" % (self.site_url, kw)
        else:
            url = "%s/tag/page/%d/wd/%s/" % (self.site_url, page, kw)
        self.log("search: %s" % url)
        html = self._fetch(url)
        videos = self._extract_videos(html)
        m = _RE_LAST_PAGE_TAG.search(html)
        pagecount = int(m.group(1)) if m else (1 if videos else 0)
        return {
            "list": videos, "page": page, "pagecount": pagecount,
            "limit": 12, "total": pagecount * 12,
        }

    def searchContentPage(self, key, quick, pg="1"):
        return self.searchContent(key, quick, pg)

    def detailContent(self, ids):
        if not ids:
            return {"list": []}
        vod_id = str(ids[0])
        url = vod_id if vod_id.startswith("http") else self._fix_url(vod_id)
        self.log("detail: %s" % url)

        # 敏感内容拦截
        mblk = re.search(r'/tamonavidy/(\d+)/', url)
        if mblk and mblk.group(1) in self._ethic_block():
            return {"list": []}

        cached = self._detail_cache.get(url)
        if cached and int(time.time()) - cached[0] < 600:
            return cached[1]

        html = self._fetch(url)
        if not html:
            return {"list": []}

        # 标题
        name = ""
        m = _RE_H1.search(html)
        if m:
            name = self._clean(m.group(1))
        if not name:
            m = re.search(r"<title>(.*?)</title>", html, re.S)
            if m:
                name = self._clean(m.group(1).split("_")[0].split("-")[0])
        name = name or vod_id

        # 封面
        pic = self.default_pic
        m = _RE_PIC.search(html)
        if m:
            pic = self._fix_url(m.group(1))

        # 简介 (完整版 detail-content)
        content = ""
        m = _RE_DETAIL_CONTENT.search(html)
        if m:
            content = self._clean(m.group(1))
        if content:
            content = INTRO_PREFIX + "\n" + content
        else:
            content = INTRO_PREFIX

        # 元信息 (每个 p.data 独立判断: 类型行/主演行/导演行/更新行)
        vtype, area, year = "", "", ""
        actor, director, update = "", "", ""
        for dm in _RE_DATAS.finditer(html):
            seg = dm.group(1)
            if "类型：" in seg:
                tm = _RE_TYPE_YEAR.search(seg)
                if tm:
                    vtype = self._clean(tm.group(1))
                    area = self._clean(tm.group(2) or "")
                    year = self._clean(tm.group(3) or "")
                else:
                    ym = re.search(r'年份：([\d]{4})', seg)
                    if ym:
                        year = ym.group(1)
            if "主演：" in seg:
                am = _RE_ACTOR.search(seg)
                if am:
                    actor = self._clean(am.group(1))
            if "导演：" in seg:
                dm2 = _RE_DIRECTOR.search(seg)
                if dm2:
                    director = self._clean(dm2.group(1))
            if "更新：" in seg:
                um = _RE_UPDATE.search(seg)
                if um:
                    update = um.group(1)

        # 副标题: 更新时间 (与网站列表"更新HD/第03集"口径一致, 详情页用更新日期)
        remarks = update or ""

        # ===== 剧集与线路 (来自首个播放页, 与网站 tab 顺序一致) =====
        play_from, play_url = [], []
        m = _RE_PLAY_NOW.search(html)
        if m:
            first_play = self._fix_url(m.group(1))
            lines = self._parse_play_page(first_play)
            for lname, eps in lines:
                play_from.append(lname)
                play_url.append("#".join("%s$%s" % (n, h) for n, h in eps))
        if not play_from:
            play_from, play_url = ["默认"], ["第1集$%s" % url]

        res = {"list": [{
            "vod_id": vod_id,
            "vod_name": name,
            "vod_pic": pic,
            "type_name": vtype,
            "vod_area": area,
            "vod_year": year,
            "vod_actor": actor,
            "vod_director": director,
            "vod_remarks": remarks,
            "vod_content": content,
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url),
        }]}
        self._detail_cache[url] = (int(time.time()), res)
        return res

    # -------- 播放页解析: 线路 tab 与剧集组顺序一一对应 --------
    def _parse_play_page(self, play_url):
        html = self._fetch(play_url)
        if not html:
            return []
        tab_m = _RE_TAB_GROUP.search(html)
        tabs = _RE_TAB_LI.findall(tab_m.group(1)) if tab_m else []
        groups = []
        for gm in _RE_PLAY_GROUP.finditer(html):
            eps = [(self._clean(n), h.replace("&amp;", "&"))
                   for h, n in _RE_EP.findall(gm.group(1))]
            if eps:
                groups.append(eps)
        lines = []
        for i, eps in enumerate(groups):
            lname = tabs[i] if i < len(tabs) else ("线路%d" % (i + 1))
            lines.append((lname, eps))
        return lines

    # -------- 播放 --------
    def playerContent(self, flag, id, vipFlags):
        play_page = id if id.startswith("http") else self._fix_url(id)
        self.log("player: %s" % play_page)

        now = int(time.time())
        if play_page in self._play_cache:
            ts, res = self._play_cache[play_page]
            if now - ts < 600:
                return res
        html = self._fetch(play_page)
        real_url = ""
        if html:
            m = _RE_PLAYER.search(html)
            if m:
                try:
                    d = json.loads(m.group(1))
                    raw = (d.get("url") or "").replace("\\/", "/")
                    real_url = self._resolve_play_url(raw)
                except Exception as e:
                    self.log("player_aaaa 解析失败: %s" % e)

        if real_url:
            # ikun CDN (bfikuncdn) 偶发空响应率实测 40% (9字节空壳200):
            # 壳子拉清单单发不重试必转圈, 清单走 localProxy 带重试, ts 分片保持直链
            if "bfikuncdn.com" in real_url:
                real_url = "proxy://do=py&type=m3u8&url=" + urllib.parse.quote(real_url, safe="")
            res = {
                "parse": 0,
                "playUrl": "",
                "url": real_url,
                "header": {
                    "User-Agent": UA,
                    "Referer": self.site_url + "/",
                },
            }
            self._play_cache[play_page] = (now, res)
        else:
            # 兜底: 交给壳子嗅探 (极少发生)
            # 注意: 失败结果绝不写缓存, 否则重进详情的 600s 内永远复现失败
            res = {
                "parse": 1,
                "playUrl": "",
                "url": play_page,
                "header": {"User-Agent": UA, "Referer": self.site_url + "/"},
            }
        return res

    def _resolve_master(self, url, depth=0):
        """master m3u8 (含 EXT-X-STREAM-INF) 跟随到单层可播清单 (陷阱155)

        壳子不跟随 master: wjm3u8 直链与 liangzi 提取链都是 master
        (liangzi 甚至两层: index.m3u8 -> 3375kb/hls/index.m3u8), 必须递归跟完。
        结果缓存 1h: master->子流是静态映射, 重复播放省请求。
        """
        if not url or ".m3u8" not in url.lower() or depth >= 3:
            return url
        now = int(time.time())
        cached = self._master_cache.get(url)
        if cached and now - cached[0] < 3600:
            return cached[1]
        body = self._fetch(url, timeout=15)
        if not body or "#EXT-X-STREAM-INF" not in body:
            if not body:
                # 播放链关键请求: 再补一轮重试 (防CDN偶发空响应让master漏跟随)
                time.sleep(1)
                body = self._fetch(url, timeout=15)
        if not body or "#EXT-X-STREAM-INF" not in body:
            self._master_cache[url] = (now, url)
            return url
        # 取 BANDWIDTH 最高的子流
        best_bw, best_sub = -1, ""
        lines = body.split("\n")
        for i, ln in enumerate(lines):
            if "#EXT-X-STREAM-INF" not in ln:
                continue
            mb = re.search(r"BANDWIDTH=(\d+)", ln)
            bw = int(mb.group(1)) if mb else 0
            for j in range(i + 1, len(lines)):
                s = lines[j].strip()
                if not s:
                    continue
                if s.startswith("#"):
                    break
                if bw > best_bw:
                    best_bw, best_sub = bw, s
                break
        if not best_sub:
            self._master_cache[url] = (now, url)
            return url
        sub = urllib.parse.urljoin(url, best_sub.replace("\\/", "/"))
        sub = self._resolve_master(sub, depth + 1)
        self._master_cache[url] = (now, sub)
        self.log("  master跟随: -> %s" % sub[:110])
        return sub

    def _resolve_play_url(self, raw):
        """player_aaaa.url -> 可播 m3u8 直链 (master 跟随到单层)"""
        if not raw:
            return ""
        if ".m3u8" in raw.lower():
            return self._resolve_master(self._fix_url(raw))
        # 金鹰云 /play/xxx 量子云 /share/xxx: 拉页面提取 m3u8
        page_url = self._fix_url(raw)
        sub = self._fetch(page_url, timeout=15, referer=self.site_url + "/")
        if sub:
            mm = re.search(r'var\s+main\s*=\s*[\'"]([^\'"]+)[\'"]', sub)
            cand = mm.group(1) if mm else ""
            if not cand:
                m2 = _RE_ANY_M3U8.search(sub)
                cand = m2.group(1) if m2 else ""
            if cand:
                cand = cand.replace("\\/", "/")
                if cand.startswith("//"):
                    cand = "https:" + cand
                if ".m3u8" in cand.lower():
                    # 相对路径拼二级页面自己的域名, 不能拼本站域名
                    host = urllib.parse.urlparse(page_url)
                    if cand.startswith("/"):
                        cand = "%s://%s%s" % (host.scheme, host.netloc, cand)
                    elif not cand.startswith("http"):
                        cand = "%s://%s/%s" % (host.scheme, host.netloc, cand)
                    self.log("  二级提取: %s" % cand[:120])
                    return self._resolve_master(cand)
        self.log("  二级提取失败, 保留原地址: %s" % page_url[:120])
        return ""

    def localProxy(self, param):
        try:
            url, typ = "", ""
            if isinstance(param, dict):
                url = param.get("url", "")
                typ = param.get("type", "")
            else:
                for pair in str(param).split("&"):
                    if "=" in pair:
                        k, v = pair.split("=", 1)
                        if k == "url":
                            url = v
                        elif k == "type":
                            typ = v
            if not url:
                return [200, "image/jpeg", b"", ""]
            url = urllib.parse.unquote(url) if "%" in url else url
            if typ == "m3u8":
                return self._proxy_m3u8(url)
            if typ == "ts":
                return self._proxy_ts(url)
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

    def _proxy_m3u8(self, url):
        """ikun CDN 清单代理: 重试拉到非空(空响应率40%), ts也套代理(失败率17%)"""
        body = ""
        for i in range(5):
            body = self._fetch(url, timeout=15)
            if body and "#EXTM3U" in body and len(body) > 100:
                break
            self.log("  m3u8代理: 第%d次空响应, 重试" % (i + 1))
            time.sleep(1)
        if not (body and "#EXTM3U" in body):
            return [404, "text/plain", b"", ""]
        out = []
        for ln in body.split("\n"):
            s = ln.strip()
            if s and not s.startswith("#"):
                if not s.lower().startswith("http"):
                    s = urllib.parse.urljoin(url, s)
                # ikun ts: bfikuncdn 失败率17% + kkzycdn.com:65 非标端口(壳子穿透不稳)
                # 全部走代理重试, 其他 CDN 不经此路径不受影响
                if not s.startswith("proxy://"):
                    s = "proxy://do=py&type=ts&url=" + urllib.parse.quote(s, safe="")
                ln = ln.replace(ln.strip(), s, 1)
            out.append(ln)
        return [200, "application/vnd.apple.mpegurl",
                "\n".join(out).encode("utf-8"), ""]

    def _proxy_ts(self, url):
        """ikun ts 分片代理: 重试拉到真实分片"""
        for i in range(4):
            try:
                rsp = self.fetch(url, headers={"User-Agent": UA,
                                               "Referer": self.site_url + "/"},
                                 timeout=20)
                content = rsp.content if hasattr(rsp, "content") else b""
                if content and len(content) > 1000:
                    return [200, "video/mp2t", content, ""]
                self.log("  ts代理: 第%d次空响应(len=%s), 重试" % (i + 1, len(content)))
            except Exception as e:
                self.log("  ts代理: 第%d次失败(%s)" % (i + 1, e))
            time.sleep(1)
        return [404, "text/plain", b"", ""]

    def isVideoFormat(self, url):
        return ".m3u8" in url or ".mp4" in url or url.startswith("http")

    def manualVideoCheck(self):
        return False

    def destroy(self):
        pass

    def close(self):
        self.destroy()
