# coding=utf-8
"""
低端影视 ddys24.com | TVBox Python 爬虫 
关键:
  - MacCMS 自定义前缀路由 ddvodshow/ddvoddetail/ddvodplay/ddvodsearch
  - 12段筛选: [0]tid [1]地区 [2]排序 [3]剧情class [4]语言 [5-6]字母 [8]页码 [11]年份
  - 数量实时: 列表尾页链接 N + 尾页零头 (36条/页) -> 零快照
  - 播放: var player_aaaa = JSON (encrypt=0) -> url 即 m3u8 直链 (parse=0)
  - 线路按 DOM 顺序 (h3.title 线路名 + ul.cplaylist 剧集)
  - 副标题=卡片角标 pic-text (HD中字/更新至第X集/已完结); API(ac=detail)已关闭
  - 简介添加指定前缀; 零依赖兜底 (urllib)
"""
import re
import sys
import time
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
                print("[ddys]", *a)
            except Exception:
                pass

    Spider = _BaseSpider


HOST = "https://www.ddys24.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")

INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"

DEFAULT_PIC = HOST + "/template/mb13/statics/img/loading.png"

# 一级分类 (网站导航 + 抖音短剧按实测要求提到一级分类)
# 注意: tid=2 是"电视剧大类"(混入短剧), tid=13 才是纯电视剧; 用 13 保证短剧不混入电视剧
CLASSES = [
    {"type_id": "1",  "type_name": "电影"},
    {"type_id": "13", "type_name": "电视剧"},
    {"type_id": "43", "type_name": "抖音短剧"},
    {"type_id": "3",  "type_name": "综艺"},
    {"type_id": "4",  "type_name": "动漫"},
    {"type_id": "42", "type_name": "豆瓣电影Top250"},
]

# 筛选选项 (逐字抄各分类面板; 段位见 _build_show_url)
_SORTS = [{"n": "按时间", "v": "time"}, {"n": "按人气", "v": "hits"},
          {"n": "按评分", "v": "score"}]
_LETTERS = [{"n": "全部", "v": ""}] + \
           [{"n": c, "v": c} for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"] + \
           [{"n": "0-9", "v": "0"}]


def _opts(names):
    """把名称列表转成筛选项 ("全部" -> 空值)。"""
    return [{"n": x, "v": "" if x == "全部" else x} for x in names]


# 各分类真实筛选面板 (逐字抄站点 ddvodshow 各 tid 页; 2026-xx 实测)
# 注意: 每个分类的剧情/地区/年份/语言都不同, 严禁共用电影面板。
_PANELS = {
    # 电影 tid=1
    "1": {
        # 注意: 网站电影剧情面板"枪战"后有一个重复的"恐怖"(28项含2个恐怖), 逐字保留以完全一致
        "class": ["全部", "喜剧", "爱情", "恐怖", "动作", "科幻", "剧情", "战争", "警匪",
                  "犯罪", "动画", "奇幻", "武侠", "冒险", "枪战", "恐怖", "悬疑", "惊悚",
                  "经典", "青春", "文艺", "微电影", "古装", "历史", "运动", "农村", "儿童",
                  "网络电影"],
        "area": ["全部", "大陆", "香港", "台湾", "美国", "法国", "英国", "日本", "韩国",
                 "德国", "泰国", "印度", "意大利", "西班牙", "加拿大", "其他"],
        "year": ["全部", "2023", "2022", "2020", "2019", "2018", "2017", "2016", "2015"],
        "lang": ["全部", "国语", "英语", "粤语", "闽南语", "韩语", "日语", "法语", "德语",
                 "其它"],
    },
    # 电视剧 tid=13 (纯电视剧; tid=2 为混入短剧的大类, 已弃用)
    "13": {
        "class": ["全部", "古装", "战争", "青春偶像", "喜剧", "家庭", "犯罪", "动作", "奇幻",
                  "剧情", "历史", "经典", "乡村", "情景", "商战", "网剧", "其他"],
        "area": ["全部", "内地", "韩国", "香港", "台湾", "日本", "美国", "泰国", "英国",
                 "新加坡", "其他"],
        "year": ["全部", "2022", "2021", "2020", "2019", "2018", "2017", "2016", "2015",
                 "2014"],
        "lang": ["全部", "国语", "英语", "粤语", "闽南语", "韩语", "日语", "其它"],
    },
    # 综艺 tid=3
    "3": {
        "class": ["全部", "选秀", "情感", "访谈", "播报", "旅游", "音乐", "美食", "纪实",
                  "曲艺", "生活", "游戏互动", "财经", "求职"],
        "area": ["全部", "内地", "港台", "日韩", "欧美"],
        "year": ["全部", "2023", "2022", "2021", "2020", "2019", "2018", "2017", "2016",
                 "2015", "2014", "2013", "2012", "2011", "2010"],
        "lang": ["全部", "国语", "英语", "粤语", "闽南语", "韩语", "日语", "其它"],
    },
    # 动漫 tid=4
    "4": {
        "class": ["全部", "情感", "科幻", "热血", "推理", "搞笑", "冒险", "萝莉", "校园",
                  "动作", "机战", "运动", "战争", "少年", "少女", "社会", "原创", "亲子",
                  "益智", "励志", "其他"],
        "area": ["全部", "国产", "日本", "欧美", "其他"],
        "year": ["全部", "2023", "2022", "2021", "2020", "2019", "2018", "2017", "2016",
                 "2015", "2014", "2013", "2012", "2011", "2010"],
        "lang": ["全部", "国语", "英语", "粤语", "闽南语", "韩语", "日语", "其它"],
    },
    # 豆瓣电影Top250 tid=42
    "42": {
        "class": ["全部"],
        "area": ["全部", "大陆", "香港", "台湾", "美国", "法国", "英国", "日本", "韩国",
                 "德国", "泰国", "印度", "意大利", "西班牙", "加拿大", "其他"],
        "year": ["全部", "2023", "2022", "2020", "2019", "2018", "2017", "2016", "2015"],
        "lang": ["全部", "国语", "英语", "粤语", "闽南语", "韩语", "日语", "法语", "德语",
                 "其它"],
    },
}
# 抖音短剧 tid=43 面板与电视剧完全一致 (实测相同)
_PANELS["43"] = _PANELS["13"]

# 「按类型」行: 网站每个一级分类页首行, 每个选项即独立 tid (点击跳转该 tid 的 show 页)
# 逐字抄自各分类页按类型行; value = 对应子 tid (空串=全部/保持当前分类)
# 电视剧的按类型行取自 tid=2 大类页(含抖音短剧/电视剧/美剧...), 当前一级用 tid13 纯剧
_TYPES = {
    "1": [{"n": "全部", "v": ""}, {"n": "动作电影", "v": "6"}, {"n": "喜剧电影", "v": "7"},
          {"n": "爱情片", "v": "8"}, {"n": "科幻电影", "v": "9"}, {"n": "恐怖电影", "v": "10"},
          {"n": "剧情片", "v": "11"}, {"n": "战争片", "v": "12"}, {"n": "记录片", "v": "20"},
          {"n": "犯罪片", "v": "29"}, {"n": "动漫片", "v": "39"}],
    "13": [{"n": "全部", "v": ""}, {"n": "抖音短剧", "v": "43"}, {"n": "电视剧", "v": "13"},
           {"n": "美剧", "v": "16"}, {"n": "港剧", "v": "14"}, {"n": "韩剧", "v": "15"},
           {"n": "泰剧", "v": "21"}, {"n": "海外剧", "v": "35"}, {"n": "日剧", "v": "40"},
           {"n": "台剧", "v": "41"}],
    "3": [{"n": "全部", "v": ""}, {"n": "内地综艺", "v": "22"}, {"n": "港台综艺", "v": "23"},
          {"n": "日韩综艺", "v": "24"}, {"n": "欧美综艺", "v": "25"}],
    "4": [{"n": "全部", "v": ""}, {"n": "国漫", "v": "26"}, {"n": "日韩樱花动漫", "v": "27"},
          {"n": "欧美动漫", "v": "28"}, {"n": "海外动漫", "v": "34"}],
}
# 短剧 tid43 / Top250 tid42 页面本身无「按类型」行 -> 不给类型筛选
# (tid43 是 tid2 剧类下的子类页, 与 tid13 一样, 实测无按类型行)

FILTERS = {}
for _c in CLASSES:
    _tid = _c["type_id"]
    _p = _PANELS[_tid]
    _rows = []
    if _tid in _TYPES:
        _rows.append({"key": "type", "name": "类型", "value": _TYPES[_tid]})
    _rows += [
        {"key": "class", "name": "剧情", "value": _opts(_p["class"])},
        {"key": "area", "name": "地区", "value": _opts(_p["area"])},
        {"key": "year", "name": "年份", "value": _opts(_p["year"])},
        {"key": "lang", "name": "语言", "value": _opts(_p["lang"])},
        {"key": "letter", "name": "字母", "value": _LETTERS},
        {"key": "sort", "name": "排序", "value": _SORTS},
    ]
    FILTERS[_tid] = _rows

# ===================== 正则 =====================
# 卡片整块: <a class="...cthumb..." href="/ddvoddetail/N.html" title="X" data-original="IMG">
#       ... pic-text角标 -> vod_remarks(副标题) ... <p class="text">演员</p>
_RE_CARD = re.compile(
    r'<a[^>]*class="[^"]*cthumb[^"]*"[^>]*href="(/ddvoddetail/\d+\.html)"'
    r'[^>]*?(?:title="([^"]*)")?[^>]*?data-original="([^"]*)"[^>]*>'
    r'([\s\S]{0,600}?)</a>', re.S | re.I)
_RE_CARD_HREF = re.compile(r'href="(/ddvoddetail/\d+\.html)"', re.I)
_RE_CARD_TITLE = re.compile(r'title="([^"]*)"', re.I)
_RE_CARD_PIC = re.compile(r'data-original="([^"]*)"', re.I)
_RE_CARD_NOTE = re.compile(r'pic-text[^>]*>([\s\S]*?)</span>', re.I)

# 页内尾页链接: /ddvodshow/{tid}--------{N}---.html
_RE_LASTPAGE = re.compile(r'/ddvodshow/\d+--------(\d+)---\.html', re.I)

# 详情
_RE_H1 = re.compile(r'<h1[^>]*class="title"[^>]*>([\s\S]*?)</h1>', re.I)
_RE_DATA_ROW = re.compile(r'<p class="data[^"]*">([\s\S]*?)</p>', re.I)
_RE_PLAYER_AA = re.compile(r'var\s+player_aaaa\s*=\s*(\{.*?\})\s*</script>', re.S | re.I)
# 二级 master m3u8: 含 #EXT-X-STREAM-INF, 下一非注释行是子列表(常为相对路径)
_RE_MASTER_STREAM = re.compile(r'#EXT-X-STREAM-INF[^\n]*\n\s*([^\n#]+?)\s*(?:\r?\n|$)', re.I)
_RE_COVER = re.compile(
    r'<a[^>]*class="[^"]*cthumb[^"]*"[^>]*data-original="([^"]*)"', re.I)
_RE_DETAIL_INTRO = re.compile(
    r'<span class="detail-sketch">[\s\S]*?</span>\s*'
    r'<span class="detail-content"[^>]*>([\s\S]*?)</span>', re.I)
_RE_DETAIL_P = re.compile(
    r'<p><b[^>]*>\s*简介：\s*</b>([\s\S]*?)</p>', re.I)
# 线路块: h3.title + ul.cplaylist
_RE_PLAY_BLOCK = re.compile(
    r'<h3 class="title">\s*([\s\S]*?)\s*</h3>[\s\S]{0,600}?'
    r'<ul class="stui-content_ddy1102-cplaylist[^"]*">([\s\S]*?)</ul>', re.I)
_RE_EPISODE = re.compile(
    r'href="(/ddvodplay/[^"]+)"[^>]*>([^<]+)</a>', re.I)
# data 行内: 类型/地区/年份/语言/主演/导演/更新
_RE_LABEL = re.compile(
    r'<span[^>]*>\s*(类型|地区|年份|语言|主演|导演|更新)：\s*</span>([\s\S]*?)(?=<span|$)', re.I)

_LIMIT = 36


class Spider(Spider):

    def getName(self):
        return "低端影视"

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

    def _fetch(self, url, timeout=20, headers=None):
        # 零依赖兜底: 无 requests 时用标准库 urllib
        if "base.spider" not in sys.modules and not hasattr(self, "_urllib_ready"):
            pass
        try:
            h = dict(self.headers)
            if headers:
                h.update(headers)
            try:
                rsp = self.fetch(url, headers=h, timeout=timeout)
                text = (rsp.text or "") if hasattr(rsp, "text") else (
                    rsp.content.decode("utf-8", "ignore") if hasattr(rsp, "content") else str(rsp))
                return text
            except TypeError:
                rsp = self.fetch(url, headers=h, timeout=timeout)
                return rsp.text if hasattr(rsp, "text") else str(rsp)
        except Exception as e:
            self.log("fetch FAIL %s -> %s" % (url, e))
            # urllib 兜底
            try:
                import urllib.request, ssl, gzip
                req = urllib.request.Request(url, headers=h)
                r = urllib.request.urlopen(req, timeout=timeout,
                                           context=ssl._create_unverified_context())
                data = r.read()
                enc = dict(r.headers.items()).get("Content-Encoding", "")
                if enc == "gzip":
                    try:
                        data = gzip.decompress(data)
                    except Exception:
                        pass
                return data.decode("utf-8", "ignore")
            except Exception as e2:
                self.log("urllib FAIL -> %s" % e2)
                return ""

    def _fix_url(self, url):
        if not url:
            return self.default_pic
        url = url.strip().replace("\\/", "/")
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

    def _build_show_url(self, tid, pg, ext):
        # 12段: 0=tid 1=地区 2=排序 3=剧情 4=语言 5-6=字母 7=空 8=页码 9-10=空 11=年份
        seg = [""] * 12
        seg[0] = str(tid)
        if ext.get("area"):
            seg[1] = ext["area"]
        if ext.get("sort"):
            seg[2] = ext["sort"]
        if ext.get("class"):
            seg[3] = ext["class"]
        if ext.get("lang"):
            seg[4] = ext["lang"]
        letter = ext.get("letter", "")
        if letter:
            if letter == "0":
                seg[5], seg[6] = "0", "9"
            else:
                seg[5] = letter
        if pg and pg > 1:
            seg[8] = str(pg)
        if ext.get("year"):
            seg[11] = ext["year"]
        return "%s/ddvodshow/%s.html" % (self.site_url, "-".join(seg))

    def _extract_videos(self, html):
        videos = []
        seen = set()
        if not html:
            return videos
        for m in _RE_CARD.finditer(html):
            href, title, pic, inner = m.group(1), m.group(2), m.group(3), m.group(4)
            if href in seen:
                continue
            seen.add(href)
            nm = m.group(0)
            if not title:
                t = _RE_CARD_TITLE.search(nm)
                title = t.group(1) if t else ""
            if not pic:
                p = _RE_CARD_PIC.search(nm)
                pic = p.group(1) if p else ""
            note = _RE_CARD_NOTE.search(inner)
            remark = self._clean(note.group(1)) if note else ""
            videos.append({
                "vod_id": href,
                "vod_name": self._clean(title)[:100] or href.split("/")[-1].split(".")[0],
                "vod_pic": self._fix_url(pic),
                "vod_remarks": remark,
            })
        if not videos:
            # 兜底: 分开抓 href + pic
            hrefs = _RE_CARD_HREF.findall(html)
            pics = _RE_CARD_PIC.findall(html)
            for i, href in enumerate(hrefs):
                if href in seen:
                    continue
                seen.add(href)
                pic = pics[i] if i < len(pics) else ""
                videos.append({
                    "vod_id": href,
                    "vod_name": href.split("/")[-1].split(".")[0],
                    "vod_pic": self._fix_url(pic),
                    "vod_remarks": "",
                })
        return videos

    def _page_count(self, html):
        # 尾页链接实时读 N (零快照): 解析所有 show 链接的第8段(索引8)=页码
        # 兼容无筛选(1--------N---)与带筛选(1---喜剧-----N---), 年份段(索引11)不会被误判
        if not html:
            return 1
        pages = []
        for u in re.findall(r'/ddvodshow/([^"\x27\s<>]+?)\.html', html):
            seg = u.split("-")
            if len(seg) >= 9 and seg[8].isdigit():
                pages.append(int(seg[8]))
        return max(pages) if pages else 1

    def homeContent(self, filter=False):
        return {"class": CLASSES, "filters": FILTERS}

    def homeVideoContent(self):
        html = self._fetch(self.site_url + "/")
        return {"list": self._extract_videos(html)}

    def categoryContent(self, tid, pg, filter, extend):
        page = int(pg) if pg else 1
        if isinstance(extend, str):
            try:
                extend = json.loads(extend)
            except Exception:
                extend = {}
        extend = extend or {}
        ext = {k: v for k, v in extend.items()
               if v not in ("", None, "全部")}
        # 「类型」筛选项=独立子tid(网站点击即跳该tid的show页), 用它替换 tid
        # 面板仍用当前 tid 的(子tid页面板与父分类实测完全一致), 故只换 URL 里的 tid
        real_tid = tid
        if ext.get("type"):
            try:
                cand = str(ext["type"])
                if cand.isdigit():
                    real_tid = cand
            except Exception:
                pass
        url = self._build_show_url(real_tid, page, ext)
        self.log("category: tid=%s -> %s" % (real_tid, url))
        html = self._fetch(url)
        videos = self._extract_videos(html)
        pagecount = self._page_count(html)
        if pagecount < page:
            pagecount = page
        # 精确总数: (pagecount-1)*LIMIT + 尾页条数, 通过尾页实时读取
        total = pagecount * _LIMIT
        try:
            seg = [""] * 12
            seg[0] = str(real_tid)
            for k, idx in (("area", 1), ("sort", 2), ("class", 3), ("lang", 4), ("year", 11)):
                if ext.get(k):
                    seg[idx] = ext[k]
            if ext.get("letter"):
                if ext["letter"] == "0":
                    seg[5], seg[6] = "0", "9"
                else:
                    seg[5] = ext["letter"]
            if pagecount > 1:
                seg[8] = str(pagecount)
            last_url = "%s/ddvodshow/%s.html" % (self.site_url, "-".join(seg))
            last_html = self._fetch(last_url)
            last_n = len(self._extract_videos(last_html))
            if last_n > 0:
                total = (pagecount - 1) * _LIMIT + last_n
        except Exception as e:
            self.log("  total尾页探测失败: %s" % e)
        self.log("  共%d条 页数%d 首屏%d" % (total, pagecount, len(videos)))
        return {"list": videos, "page": page, "pagecount": pagecount,
                "limit": _LIMIT, "total": total}

    def searchContent(self, key, quick, pg="1"):
        page = int(pg) if pg else 1
        keyword = urllib.parse.quote(key)
        url = "%s/ddvodsearch/-------------.html?wd=%s" % (self.site_url, keyword)
        if page > 1:
            url += "&page=%d" % page
        self.log("search: %s" % url)
        html = self._fetch(url)
        videos = self._extract_videos(html)
        # 搜索页卡片结构可能不同, 兜底解析
        if not videos:
            for m in re.finditer(
                    r'href="(/ddvoddetail/\d+\.html)"[^>]*title="([^"]*)"'
                    r'[^>]*data-original="([^"]*)"', html, re.I):
                videos.append({"vod_id": m.group(1), "vod_name": self._clean(m.group(2)),
                               "vod_pic": self._fix_url(m.group(3)), "vod_remarks": ""})
        return {"list": videos, "page": page, "pagecount": 1,
                "limit": _LIMIT, "total": len(videos)}

    def searchContentPage(self, key, quick, pg="1"):
        return self.searchContent(key, quick, pg)

    def detailContent(self, ids):
        if not ids:
            return {"list": []}
        vod_id = str(ids[0])
        url = vod_id if vod_id.startswith("http") else self._fix_url(vod_id)
        self.log("detail: %s" % url)
        html = re.sub(r"<!--[\s\S]*?-->", "", self._fetch(url))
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
        name = re.sub(r"[《》]", "", name).strip() or vod_id

        # 封面 + 副标题角标
        pic = self.default_pic
        sub = ""
        m = _RE_COVER.search(html)
        if m:
            pic = self._fix_url(m.group(1))
        m = _RE_CARD_NOTE.search(html)
        if m:
            sub = self._clean(m.group(1))

        # data 行: 类型/地区/年份/语言/主演/导演/更新
        info = {}
        actor = director = ""
        for m in _RE_DATA_ROW.finditer(html):
            row = m.group(1)
            for lm in _RE_LABEL.finditer(row):
                key = lm.group(1)
                val = self._clean(re.sub(r"<[^>]+>", " ", lm.group(2)))
                val = re.sub(r"\s+", " ", val).strip()
                info[key] = val
        actor_raw = info.get("主演", "")
        # 演员在 data 行用 &nbsp; 分隔 -> _clean 后成空格; 统一规范成逗号
        actor = re.sub(r"[,\s]+,\s*", ",", re.sub(r"\s+", ",", actor_raw)).strip(",")
        director = info.get("导演", "")
        area = info.get("地区", "")
        year = info.get("年份", "")
        typ = info.get("类型", "")
        lang = info.get("语言", "")

        # 简介
        content = ""
        m = _RE_DETAIL_P.search(html)
        if m:
            content = self._clean(m.group(1))
        if not content:
            m = _RE_DETAIL_INTRO.search(html)
            if m:
                content = self._clean(m.group(1))
        if not content:
            m = re.search(r'<meta[^>]*name="description"[^>]*content="([^"]*)"', html, re.I)
            if m:
                content = self._clean(m.group(1))
        content = INTRO_PREFIX + ("\n" + content if content else "")

        # 线路 + 剧集 (DOM 顺序)
        play_from = []
        play_url = []
        seen_line = set()
        for bm in _RE_PLAY_BLOCK.finditer(html):
            line_name = self._clean(bm.group(1))
            if not line_name or line_name in seen_line:
                continue
            seen_line.add(line_name)
            eps = []
            for em in _RE_EPISODE.finditer(bm.group(2)):
                href = em.group(1).replace("&amp;", "&")
                ep_name = self._clean(em.group(2)) or ("第%d集" % (len(eps) + 1))
                eps.append("%s$%s" % (ep_name, href))
            if eps:
                play_from.append(line_name)
                play_url.append("#".join(eps))
        if not play_from:
            return {"list": []}

        remark = sub or ("%d条线路" % len(play_from))
        return {"list": [{
            "vod_id": vod_id,
            "vod_name": name,
            "vod_pic": pic,
            "vod_content": content,
            "vod_sub": sub,
            "vod_remarks": remark,
            "vod_year": year,
            "vod_area": area,
            "vod_lang": lang,
            "type_name": typ,
            "vod_actor": actor,
            "vod_director": director,
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url),
        }]}

    def _resolve_master_m3u8(self, url):
        """二级 master m3u8 自动跟到单层子列表。
        站点线路 W/F/高清 都返回 #EXT-X-STREAM-INF + 相对子列表(如 3000k/hls/mixed.m3u8),
        部分 TVBox 壳子不跟随二级列表 -> 卡住只有画面。这里主动解析并返回子列表绝对地址,
        保证每条线路都拿到可直接播的单层 m3u8 (与网站播放器行为一致)。
        """
        if not url or ".m3u8" not in url.lower():
            return url
        try:
            h = {"User-Agent": UA, "Referer": url.rsplit("/", 1)[0] + "/"}
            body = ""
            try:
                rsp = self.fetch(url, headers=h, timeout=12)
                body = (rsp.text or "") if hasattr(rsp, "text") else (
                    rsp.content.decode("utf-8", "ignore") if hasattr(rsp, "content") else "")
            except TypeError:
                body = self.fetch(url, headers=h, timeout=12).text
            if "#EXT-X-STREAM-INF" not in body:
                return url  # 已是单层直链
            sm = _RE_MASTER_STREAM.search(body)
            if not sm:
                return url
            sub = sm.group(1).strip()
            return urllib.parse.urljoin(url, sub)
        except Exception as e:
            self.log("  master解析失败, 返回原址: %s" % e)
            return url

    def playerContent(self, flag, id, vipFlags):
        play_page = id if id.startswith("http") else self._fix_url(id)
        self.log("player: %s" % play_page)
        now = int(time.time())
        if play_page in self._play_cache:
            ts, res = self._play_cache[play_page]
            if now - ts < 600:
                return res
        html = self._fetch(play_page)
        url = ""
        m = _RE_PLAYER_AA.search(html or "")
        if m:
            try:
                aa = json.loads(m.group(1))
                url = aa.get("url", "")
            except Exception:
                u = re.search(r'"url"\s*:\s*"([^"]+)"', m.group(1))
                url = u.group(1).replace("\\/", "/") if u else ""
        if url:
            url = url.replace("\\/", "/").replace("\\u0026", "&")
            url = self._resolve_master_m3u8(url)  # 二级列表跟到单层, 防卡住
            res = {"parse": 0, "playUrl": "", "url": url,
                   "header": {"User-Agent": UA, "Referer": url.rsplit("/", 1)[0] + "/"}}
            self._play_cache[play_page] = (now, res)
            return res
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
            try:
                rsp = self.fetch(url, headers={"User-Agent": UA,
                                               "Referer": self.site_url + "/"}, timeout=15)
                content, ctype = rsp.content, rsp.headers.get("Content-Type", "image/jpeg")
            except Exception:
                import urllib.request, ssl
                r = urllib.request.urlopen(
                    urllib.request.Request(url,
                                           headers={"User-Agent": UA,
                                                    "Referer": self.site_url + "/"}),
                    timeout=15, context=ssl._create_unverified_context())
                content, ctype = r.read(), r.headers.get("Content-Type", "image/jpeg")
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
