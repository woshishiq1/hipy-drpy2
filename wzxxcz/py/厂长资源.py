# coding=utf-8
"""
厂长资源 czzytv77.com | TVBox Python 爬虫 
关键:
  - MacCMS 定制 cdkvod 路由族: /cdvodshow/12段参数式、/cdvodsearch/14段参数式
  - 零缓存 / 零快照: 每次现抓当前页 + 尾页, total=(pagecount-1)*36+尾页实抓条数
  - 线路严格按详情页 DOM 原序输出, 忽略 HTML 注释中的影藏剧集
  - 播放页 var player_aaaa 明文 JSON, master m3u8 自动选最高带宽子清单, parse:0
  - 简介添加指定前缀; 成人/伦理片精准过滤且不影响网站实时总数
"""
import re
import sys
import json
import time
import hashlib
import urllib.parse
import urllib.request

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
                print("[czzytv77]", *a)
            except Exception:
                pass

    Spider = _BaseSpider


HOST = "https://czzytv77.com"
SION_ID = ""
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
DEFAULT_PIC = HOST + "/template/mb13/statics/img/load.gif"

INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"

PAGE_SIZE = 36          # 分类页每页 36 条
SEARCH_PAGE_SIZE = 12   # 搜索页每页 12 条
SHOW_SEGS = 12          # /cdvodshow/ 参数段数
SEARCH_SEGS = 14        # /cdvodsearch/ 参数段数

# 一级分类严格与网站导航栏一致（电影/电视剧/综艺/动漫大全/豆瓣电影Top250）
CLASSES = [
    {"type_id": "1",  "type_name": "电影"},
    {"type_id": "2",  "type_name": "电视剧"},
    {"type_id": "3",  "type_name": "综艺"},
    {"type_id": "4",  "type_name": "动漫大全"},
    {"type_id": "40", "type_name": "豆瓣电影Top250"},
]

# 分组段位: type=0(独立子tid), area=1, by=2, class=3, lang=4, letter=5, pg=8, year=11
SEG_IDX = {"type": 0, "area": 1, "by": 2, "class": 3,
           "lang": 4, "letter": 5, "pg": 8, "year": 11}

# 逐字对应网站筛选面板（每组选项名称/值均来自真实 HTML 解析）
_FILTER_TABLE = {
    "1": {
        "type":   [("全部",""),("动作电影","6"),("喜剧电影","7"),("爱情片","8"),("科幻电影","9"),
                   ("恐怖电影","10"),("剧情片","11"),("战争片","12"),("记录片","20"),
                   ("犯罪片","29"),("动漫片","39")],
        "area":   [("全部",""),("大陆","大陆"),("香港","香港"),("台湾","台湾"),("美国","美国"),
                   ("法国","法国"),("英国","英国"),("日本","日本"),("韩国","韩国"),("德国","德国"),
                   ("泰国","泰国"),("印度","印度"),("意大利","意大利"),("西班牙","西班牙"),
                   ("加拿大","加拿大"),("其他","其他")],
        "by":     [("按时间","time"),("按人气","hits"),("按评分","score")],
        "class":  [("全部",""),("喜剧","喜剧"),("爱情","爱情"),("恐怖","恐怖"),("动作","动作"),
                   ("科幻","科幻"),("剧情","剧情"),("战争","战争"),("警匪","警匪"),("犯罪","犯罪"),
                   ("动画","动画"),("奇幻","奇幻"),("武侠","武侠"),("冒险","冒险"),("枪战","枪战"),
                   ("恐怖","恐怖"),("悬疑","悬疑"),("惊悚","惊悚"),("经典","经典"),("青春","青春"),
                   ("文艺","文艺"),("微电影","微电影"),("古装","古装"),("历史","历史"),
                   ("运动","运动"),("农村","农村"),("儿童","儿童"),("网络电影","网络电影")],
        "lang":   [("全部",""),("国语","国语"),("英语","英语"),("粤语","粤语"),("闽南语","闽南语"),
                   ("韩语","韩语"),("日语","日语"),("法语","法语"),("德语","德语"),("其它","其它")],
        "letter": [("全部","")] + [(c, c) for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"] + [("0-9","0")],
        "year":   [("全部",""),("2023","2023"),("2022","2022"),("2020","2020"),("2019","2019"),
                   ("2018","2018"),("2017","2017"),("2016","2016"),("2015","2015")],
    },
    "2": {
        "type":   [("全部",""),("电视剧","13"),("港台剧","14"),("日韩剧","15"),("欧美剧","16"),
                   ("泰剧","21"),("海外剧","35")],
        "area":   [("全部",""),("内地","内地"),("韩国","韩国"),("香港","香港"),("台湾","台湾"),
                   ("日本","日本"),("美国","美国"),("泰国","泰国"),("英国","英国"),
                   ("新加坡","新加坡"),("其他","其他")],
        "by":     [("按时间","time"),("按人气","hits"),("按评分","score")],
        "class":  [("全部",""),("古装","古装"),("战争","战争"),("青春偶像","青春偶像"),("喜剧","喜剧"),
                   ("家庭","家庭"),("犯罪","犯罪"),("动作","动作"),("奇幻","奇幻"),("剧情","剧情"),
                   ("历史","历史"),("经典","经典"),("乡村","乡村"),("情景","情景"),("商战","商战"),
                   ("网剧","网剧"),("其他","其他")],
        "lang":   [("全部",""),("国语","国语"),("英语","英语"),("粤语","粤语"),("闽南语","闽南语"),
                   ("韩语","韩语"),("日语","日语"),("其它","其它")],
        "letter": [("全部","")] + [(c, c) for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"] + [("0-9","0")],
        "year":   [("全部",""),("2022","2022"),("2021","2021"),("2020","2020"),("2019","2019"),
                   ("2018","2018"),("2017","2017"),("2016","2016"),("2015","2015"),("2014","2014")],
    },
    "3": {
        "type":   [("全部",""),("内地综艺","22"),("港台综艺","23"),("日韩综艺","24"),("欧美综艺","25")],
        "area":   [("全部",""),("内地","内地"),("港台","港台"),("日韩","日韩"),("欧美","欧美")],
        "by":     [("按时间","time"),("按人气","hits"),("按评分","score")],
        "class":  [("全部",""),("选秀","选秀"),("情感","情感"),("访谈","访谈"),("播报","播报"),
                   ("旅游","旅游"),("音乐","音乐"),("美食","美食"),("纪实","纪实"),("曲艺","曲艺"),
                   ("生活","生活"),("游戏互动","游戏互动"),("财经","财经"),("求职","求职")],
        "lang":   [("全部",""),("国语","国语"),("英语","英语"),("粤语","粤语"),("闽南语","闽南语"),
                   ("韩语","韩语"),("日语","日语"),("其它","其它")],
        "letter": [("全部","")] + [(c, c) for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"] + [("0-9","0")],
        "year":   [("全部","")] + [(str(y), str(y)) for y in range(2023, 2009, -1)],
    },
    "4": {
        "type":   [("全部",""),("国漫","26"),("日韩樱花动漫","27"),("欧美动漫","28"),("海外动漫","34")],
        "area":   [("全部",""),("国产","国产"),("日本","日本"),("欧美","欧美"),("其他","其他")],
        "by":     [("按时间","time"),("按人气","hits"),("按评分","score")],
        "class":  [("全部",""),("情感","情感"),("科幻","科幻"),("热血","热血"),("推理","推理"),
                   ("搞笑","搞笑"),("冒险","冒险"),("萝莉","萝莉"),("校园","校园"),("动作","动作"),
                   ("机战","机战"),("运动","运动"),("战争","战争"),("少年","少年"),("少女","少女"),
                   ("社会","社会"),("原创","原创"),("亲子","亲子"),("益智","益智"),("励志","励志"),
                   ("其他","其他")],
        "lang":   [("全部",""),("国语","国语"),("英语","英语"),("粤语","粤语"),("闽南语","闽南语"),
                   ("韩语","韩语"),("日语","日语"),("其它","其它")],
        "letter": [("全部","")] + [(c, c) for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"] + [("0-9","0")],
        "year":   [("全部","")] + [(str(y), str(y)) for y in range(2023, 2009, -1)],
    },
    "40": {
        "area":   [("全部",""),("大陆","大陆"),("香港","香港"),("台湾","台湾"),("美国","美国"),
                   ("法国","法国"),("英国","英国"),("日本","日本"),("韩国","韩国"),("德国","德国"),
                   ("泰国","泰国"),("印度","印度"),("意大利","意大利"),("西班牙","西班牙"),
                   ("加拿大","加拿大"),("其他","其他")],
        "by":     [("按时间","time"),("按人气","hits"),("按评分","score")],
        "class":  [("全部","")],
        "lang":   [("全部",""),("国语","国语"),("英语","英语"),("粤语","粤语"),("闽南语","闽南语"),
                   ("韩语","韩语"),("日语","日语"),("法语","法语"),("德语","德语"),("其它","其它")],
        "letter": [("全部","")] + [(c, c) for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"] + [("0-9","0")],
        "year":   [("全部",""),("2023","2023"),("2022","2022"),("2020","2020"),("2019","2019"),
                   ("2018","2018"),("2017","2017"),("2016","2016"),("2015","2015")],
    },
}

_GROUP_NAME = {"type": "类型", "area": "地区", "by": "排序", "class": "剧情",
               "lang": "语言", "letter": "字母", "year": "年份"}
_GROUP_ORDER = ["type", "class", "area", "year", "lang", "letter", "by"]

FILTERS = {}
for _tid, _groups in _FILTER_TABLE.items():
    FILTERS[_tid] = [
        {"key": _k, "name": _GROUP_NAME[_k],
         "value": [{"n": n, "v": v} for n, v in _groups[_k]]}
        for _k in _GROUP_ORDER if _k in _groups
    ]

# 成人/伦理精准过滤词表(仅作用于影片名称, 避免误杀正常剧情/爱情/家庭/青春类影片)
_ADULT_WORDS = (
    "成人", "伦理片", "伦理电影", "伦理剧", "情色", "色情", "三级片", "艳情", "情欲",
    "性爱", "性欲", "裸体", "全裸", "av", "AV", "乱伦", "人妻", "巨乳", "艳照",
    "裸聊", "限制级", "18禁", "十八禁", "成人向", "未删减", "淫", "奸", "嫖", "猥",
)


# ===================== 正则 =====================
_RE_CARD_TAG = re.compile(
    r'<a\b[^>]*class="[^"]*stui-vodlist__thumb[^"]*"[^>]*>', re.S | re.I)
_RE_ATTR = re.compile(r'([\w-]+)\s*=\s*"([^"]*)"', re.S | re.I)
_RE_PIC_TEXT = re.compile(
    r'<span[^>]*class="[^"]*pic-text[^"]*"[^>]*>([\s\S]*?)</span>', re.S | re.I)
_RE_PAGE_NUM = re.compile(r'<span class="num">\s*(\d+)\s*/\s*(\d+)\s*</span>', re.I)
_RE_TAIL_PAGE = re.compile(r'href="([^"]*(?:cdvodshow|cdvodsearch)/[^"]+)"[^>]*>尾页</a>', re.I)
_RE_COMMENT = re.compile(r'<!--[\s\S]*?-->')

_RE_H1 = re.compile(r'<h1[^>]*class="[^"]*title[^"]*"[^>]*>([\s\S]*?)</h1>', re.I)
_RE_DETAIL_PIC = re.compile(
    r'<a[^>]*class="[^"]*stui-vodlist__thumb[^"]*"[^>]*>([\s\S]*?)</a>', re.S | re.I)
_RE_DETAIL_DATA = re.compile(r'<p class="data[^"]*">([\s\S]*?)</p>', re.S | re.I)
_RE_DATA_LABEL = re.compile(
    r'<span[^>]*class="[^"]*text-muted[^"]*"[^>]*>\s*([^<:：]+)[:：]\s*</span>'
    r'([\s\S]*?)(?=<span[^>]*class="[^"]*text-muted[^"]*"|$)', re.S | re.I)
_RE_A_TEXT = re.compile(r'<a[^>]*>([\s\S]*?)</a>', re.S | re.I)
_RE_BRANCH = re.compile(r'<span[^>]*class="[^"]*branch[^"]*"[^>]*>\s*([\d.]+)\s*</span>', re.I)
_RE_DETAIL_CONTENT = re.compile(
    r'<span[^>]*class="[^"]*detail-content[^"]*"[^>]*>([\s\S]*?)</span>', re.S | re.I)
_RE_DETAIL_SKETCH = re.compile(
    r'<span[^>]*class="[^"]*detail-sketch[^"]*"[^>]*>([\s\S]*?)</span>', re.S | re.I)
_RE_DETAIL_P = re.compile(
    r'<div[^>]*class="[^"]*detail[^"]*"[^>]*>\s*<p>([\s\S]*?)</p>', re.S | re.I)
# 网站默认展示的简介段: <p><b style=red>简介: ...</p>
_RE_INTRO_P = re.compile(
    r'<p>\s*<b[^>]*>\s*简介\s*[:：]\s*</b>([\s\S]*?)</p>', re.S | re.I)
_RE_META_DESC = re.compile(
    r'<meta[^>]*name=["\']description["\'][^>]*content=["\']([^"\']*)["\']', re.I)

_PLAY_PANEL_SPLIT = '<div class="stui-pannel stui-pannel-bg clearfix">'
_RE_PANEL_TITLE = re.compile(r'<h3 class="title">([\s\S]*?)</h3>', re.S | re.I)
_RE_PLAYLIST = re.compile(
    r'<ul[^>]*class="[^"]*stui-content__playlist[^"]*"[^>]*>([\s\S]*?)</ul>', re.S | re.I)
_RE_PLAY_A = re.compile(r'<li[^>]*>\s*<a\s+href="([^"]+)"[^>]*>([\s\S]*?)</a>', re.S | re.I)
_RE_PLAYER_AA = re.compile(r'var\s+player_aaaa\s*=\s*(\{[\s\S]*?\})\s*</script>', re.I)
_RE_STREAM = re.compile(r'#EXT-X-STREAM-INF:([^\n]*)\n([^\n]+)', re.I)
_RE_BANDWIDTH = re.compile(r'BANDWIDTH\s*=\s*(\d+)', re.I)


class Spider(Spider):

    def getName(self):
        return "厂长资源"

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

    # -------- 网络层: 单发直连优先, 失败梯度退避 + urllib 换通道, 绝不写缓存 --------
    def _fetch(self, url, timeout=20, headers=None):
        h = dict(self.headers)
        if headers:
            h.update(headers)
        last_err = ""
        for attempt in range(3):
            try:
                if attempt < 2:
                    rsp = self.fetch(url, headers=h, timeout=timeout)
                    text = ""
                    if hasattr(rsp, "text"):
                        text = rsp.text or ""
                    elif hasattr(rsp, "content"):
                        text = rsp.content.decode("utf-8", "ignore")
                    else:
                        text = str(rsp)
                else:
                    req = urllib.request.Request(url, headers=h)
                    rsp = urllib.request.urlopen(req, timeout=timeout)
                    text = rsp.read().decode("utf-8", "ignore")
                if text and "<title>404错误页" not in text:
                    return text
                last_err = "empty/404"
            except Exception as e:
                last_err = str(e)
            if attempt < 2:
                time.sleep(0.6 * (attempt + 1))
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
        s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
        s = re.sub(r"<[^>]+>", "", s)
        s = (s.replace("&nbsp;", " ").replace("\xa0", " ")
              .replace("&amp;", "&").replace("&quot;", '"')
              .replace("&#39;", "'").replace("&lt;", "<").replace("&gt;", ">"))
        s = re.sub(r"[ \t\r\f\v]+", " ", s)
        s = re.sub(r"\n{2,}", "\n", s)
        return s.strip()

    def _clean_intro(self, s):
        """简介保真: 仅去标签与首尾空白, 保留网站原文换行/全角缩进"""
        if not s:
            return ""
        s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
        s = re.sub(r"<[^>]+>", "", s)
        s = (s.replace("&nbsp;", " ").replace("\xa0", " ")
              .replace("&amp;", "&").replace("&quot;", '"')
              .replace("&#39;", "'").replace("&lt;", "<").replace("&gt;", ">"))
        s = re.sub(r"^(?:简介|剧情)\s*[:：]\s*", "", s.strip())
        return s.strip()

    def _is_adult(self, name):
        low = (name or "").lower()
        for w in _ADULT_WORDS:
            if w in low:
                return True
        return False

    # -------- 路由构造 --------
    def _build_show_url(self, tid, pg=1, extend=None, nseg=SHOW_SEGS):
        segs = [""] * nseg
        segs[0] = str(tid or "1")
        ext = extend or {}
        if not isinstance(ext, dict):
            try:
                ext = json.loads(ext)
            except Exception:
                ext = {}
        # 类型维度是独立子 tid; 网站在子 tid 下仍可与剧情/地区/年份/语言/字母/排序叠加
        if ext.get("type"):
            segs[0] = str(ext.get("type"))
        for k in ("area", "by", "class", "lang", "letter", "year"):
            v = ext.get(k)
            if v in ("", None, "全部"):
                continue
            v = str(v)
            idx = SEG_IDX.get(k)
            if idx is None:
                continue
            if k == "letter" and v in ("0", "0-9"):
                # 网站 URL 将 "0-9" 作为单个段值, 不拆成两段
                segs[5] = "0-9"
            else:
                segs[idx] = urllib.parse.quote(v, safe="")
        # 网站第1页筛选 href 不写页码, 第2页起写页码, 逐字符保持一致
        pg = int(pg) if pg else 1
        segs[SEG_IDX["pg"]] = "" if pg <= 1 else str(pg)
        return "%s/cdvodshow/%s.html" % (self.site_url, "-".join(segs))

    def _build_search_url(self, key, pg=1):
        segs = [""] * SEARCH_SEGS
        segs[0] = urllib.parse.quote(key or "", safe="")
        segs[10] = str(int(pg) if pg else 1)
        return "%s/cdvodsearch/%s.html" % (self.site_url, "-".join(segs))

    # -------- 卡片解析(列表/搜索通用) --------
    def _extract_videos(self, html, apply_filter=True):
        videos = []
        seen = set()
        if not html:
            self.log("  HTML 为空")
            return videos
        clean_html = _RE_COMMENT.sub("", html)
        for m in _RE_CARD_TAG.finditer(clean_html):
            tag = m.group(0)
            attrs = dict(_RE_ATTR.findall(tag))
            href = attrs.get("href", "")
            if "/cdvoddetail/" not in href:
                continue
            href = href.replace("&amp;", "&")
            if href in seen:
                continue
            seen.add(href)
            # 备注(副标题)在同一卡片内
            tail = clean_html[m.end():m.end() + 400]
            pm = _RE_PIC_TEXT.search(tail)
            remarks = self._clean(pm.group(1)) if pm else ""
            name = self._clean(attrs.get("title", ""))
            pic = attrs.get("data-original") or attrs.get("src") or ""
            if apply_filter and self._is_adult(name):
                self.log("  过滤成人/伦理: %s" % name)
                continue
            videos.append({
                "vod_id": href,
                "vod_name": name[:120] or href,
                "vod_pic": self._fix_url(pic) or self.default_pic,
                "vod_remarks": remarks,
            })
        self.log("  卡片解析: %d 条" % len(videos))
        return videos

    def _page_count(self, html):
        if not html:
            return 0
        m = _RE_PAGE_NUM.search(html)
        if m:
            try:
                return max(1, int(m.group(2)))
            except Exception:
                pass
        for u in _RE_TAIL_PAGE.findall(html):
            segs = u.split("/")[-1].replace(".html", "").split("-")
            for idx in (8, 10):
                if idx < len(segs) and segs[idx].isdigit():
                    return max(1, int(segs[idx]))
        return 1

    def _real_total(self, url_tpl, pagecount, page_size):
        """现抓尾页尾条实有影片数, 零缓存零快照, 保证网站更新即同步"""
        if pagecount <= 0:
            return 0
        if pagecount == 1:
            h = self._fetch(url_tpl(1))
            return len(self._extract_videos(h, apply_filter=False))
        tail_html = self._fetch(url_tpl(pagecount))
        tail_n = len(self._extract_videos(tail_html, apply_filter=False))
        return (pagecount - 1) * page_size + tail_n

    # -------- TVBox 接口 --------
    def homeContent(self, filter=False):
        return {"class": CLASSES, "filters": FILTERS}

    def homeVideoContent(self):
        html = self._fetch(self.site_url + "/")
        self.log("home HTML 长度: %d" % len(html))
        return {"list": self._extract_videos(html)}

    def categoryContent(self, tid, pg, filter, extend):
        page = int(pg) if pg else 1
        ext = extend or {}
        if isinstance(ext, str):
            try:
                ext = json.loads(ext)
            except Exception:
                ext = {}
        tpl = lambda p: self._build_show_url(tid, p, ext)
        url = tpl(page)
        self.log("category: %s" % url)
        html = self._fetch(url)
        self.log("  HTML 长度: %d" % len(html))
        videos = self._extract_videos(html)
        pagecount = self._page_count(html) if html and "404错误页" not in html else 0
        total = self._real_total(tpl, pagecount, PAGE_SIZE) if pagecount else 0
        self.log("  最终: %d 条, 总页数: %d, 实时总数: %d" % (len(videos), pagecount, total))
        return {
            "list": videos, "page": page, "pagecount": pagecount,
            "limit": PAGE_SIZE, "total": total,
        }

    def searchContent(self, key, quick, pg="1"):
        page = int(pg) if pg else 1
        tpl = lambda p: self._build_search_url(key, p)
        url = tpl(page)
        self.log("search: %s" % url)
        html = self._fetch(url)
        self.log("  HTML 长度: %d" % len(html))
        videos = self._extract_videos(html)
        pagecount = self._page_count(html) if html and "404错误页" not in html else 0
        total = self._real_total(tpl, pagecount, SEARCH_PAGE_SIZE) if pagecount else 0
        return {
            "list": videos, "page": page, "pagecount": pagecount,
            "limit": SEARCH_PAGE_SIZE, "total": total,
        }

    def searchContentPage(self, key, quick, pg="1"):
        return self.searchContent(key, quick, pg)

    # -------- 详情 --------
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
        m = _RE_H1.search(html)
        if m:
            name = self._clean(m.group(1))
        if not name:
            m = re.search(r"<title>(.*?)</title>", html, re.S)
            if m:
                name = self._clean(m.group(1).split("_")[0].split("-")[0])
        name = name.strip() or vod_id

        # 封面 + 副标题(pic-text, 如 全8集 / HD国语)
        pic = self.default_pic
        remarks = ""
        m = _RE_DETAIL_PIC.search(html)
        if m:
            attrs = dict(_RE_ATTR.findall(m.group(1)))
            pic = self._fix_url(attrs.get("data-original") or attrs.get("src") or "") or self.default_pic
            pm = _RE_PIC_TEXT.search(m.group(1))
            if pm:
                remarks = self._clean(pm.group(1))

        # 元信息: 类型/地区/年份/语言/主演/导演/更新
        meta = {}
        for p in _RE_DETAIL_DATA.findall(html):
            for lm in _RE_DATA_LABEL.finditer(p):
                label = self._clean(lm.group(1)).rstrip("：:")
                body = lm.group(2)
                links = [self._clean(x) for x in _RE_A_TEXT.findall(body)]
                vals = [x for x in links if x] if links else [self._clean(body)]
                # 网站原样以空格分隔各链接文本, 不额外加逗号
                meta[label] = " ".join(vals)

        # 简介: 与网站默认展示一致 —— 优先可见的 <p>简介: 段, 其次 detail-sketch,
        # 最后才兜底隐藏的 detail-content(点"详情"才展开, 常含多余花絮段), 保留原文换行/缩进
        content = ""
        for pat in (_RE_INTRO_P, _RE_DETAIL_P, _RE_DETAIL_SKETCH, _RE_DETAIL_CONTENT):
            m = pat.search(html)
            if m:
                content = self._clean_intro(m.group(1))
                if content:
                    break
        # 网站无剧情介绍时仅输出前缀, 不拿 meta 模板文字充数
        content = INTRO_PREFIX + ("\n" + content if content else "")

        score = ""
        m = _RE_BRANCH.search(html)
        if m:
            score = m.group(1)

        # ===== 线路与剧集: 严格按详情 DOM 原序 =====
        body = _RE_COMMENT.sub("", html)
        play_from = []
        play_url = []
        seen_line = {}
        for panel in body.split(_PLAY_PANEL_SPLIT)[1:]:
            ul = _RE_PLAYLIST.search(panel)
            if not ul:
                continue
            eps = []
            for a in _RE_PLAY_A.finditer(ul.group(1)):
                href = a.group(1).replace("&amp;", "&")
                if "/cdvodplay/" not in href:
                    continue
                ep_name = self._clean(a.group(2))
                if not ep_name:
                    continue
                eps.append("%s$%s" % (ep_name, self._fix_url(href)))
            if not eps:
                continue
            tm = _RE_PANEL_TITLE.search(panel)
            line = self._clean(tm.group(1)) if tm else ("线路%d" % (len(play_from) + 1))
            line = re.sub(r"\s+", "", line) or ("线路%d" % (len(play_from) + 1))
            seen_line[line] = seen_line.get(line, 0) + 1
            if seen_line[line] > 1:
                line = "%s(%d)" % (line, seen_line[line])
            play_from.append(line)
            play_url.append("#".join(eps))
            self.log("  线路 %s: %d 集" % (line, len(eps)))

        if not play_from:
            return {"list": []}

        return {"list": [{
            "vod_id": vod_id,
            "vod_name": name,
            "vod_pic": pic,
            "vod_content": content,
            "vod_remarks": remarks,
            "vod_score": score,
            "vod_actor": meta.get("主演", ""),
            "vod_director": meta.get("导演", ""),
            "vod_class": meta.get("类型", ""),
            "vod_area": meta.get("地区", ""),
            "vod_year": meta.get("年份", ""),
            "vod_lang": meta.get("语言", ""),
            "vod_update": meta.get("更新", ""),
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url),
        }]}

    # -------- 播放 --------
    def playerContent(self, flag, id, vipFlags):
        play_page = id if id.startswith("http") else self._fix_url(id)
        self.log("player: %s" % play_page)
        html = self._fetch(play_page, headers={"Referer": self.site_url + "/"})
        if not html:
            return {"parse": 1, "playUrl": "", "url": play_page,
                    "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}

        m = _RE_PLAYER_AA.search(html)
        if not m:
            m2 = re.search(r'"url"\s*:\s*"([^"]+\.m3u8[^"]*)"', html, re.I)
            api_url = m2.group(1).replace("\\/", "/") if m2 else ""
        else:
            try:
                aa = json.loads(m.group(1))
                api_url = aa.get("url", "")
            except Exception:
                m2 = re.search(r'"url"\s*:\s*"([^"]+)"', m.group(1))
                api_url = m2.group(1) if m2 else ""
            api_url = api_url.replace("\\/", "/").replace("&amp;", "&")

        self.log("  api_url: %s" % (api_url[:200] if api_url else "EMPTY"))
        if api_url:
            if api_url.startswith("//"):
                api_url = "https:" + api_url
            elif api_url.startswith("/"):
                api_url = self.site_url + api_url
            real = self._resolve_master(api_url)
            return {
                "parse": 0,
                "playUrl": "",
                "url": real,
                "header": {"User-Agent": UA, "Referer": self.site_url + "/"},
            }
        return {"parse": 1, "playUrl": "", "url": play_page,
                "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}

    def _resolve_master(self, url):
        """master m3u8 自动选最高带宽子清单; 普通 m3u8 原样返回"""
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": UA, "Referer": self.site_url + "/"})
            rsp = urllib.request.urlopen(req, timeout=15)
            text = rsp.read().decode("utf-8", "ignore")
        except Exception as e:
            self.log("  master probe fail: %s" % e)
            return url
        if "#EXT-X-STREAM-INF" not in text:
            return url
        best = None
        best_bw = -1
        for m in _RE_STREAM.finditer(text):
            bw = _RE_BANDWIDTH.search(m.group(1))
            val = int(bw.group(1)) if bw else 0
            if val > best_bw:
                best_bw = val
                best = m.group(2).strip()
        if not best:
            return url
        return urllib.parse.urljoin(url, best.replace("&amp;", "&"))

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
