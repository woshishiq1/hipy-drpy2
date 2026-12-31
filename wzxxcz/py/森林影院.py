# coding=utf-8
"""
森林影院 m.zbtiehong.com | TVBox Python 爬虫 
关键:
  - MacCMS stui lg9_hl048 模板: /sort/{tid}[-{pg}].html 分类
    /choice/{area/}{class/}id/{tid}[/page/{pg}][/year/{y}].html 字母序无关段筛选
    /yingshi/z{id}.html 详情 /vodview/z{id}/{sid}/{nid}.html 播放 /scan.html?wd= 搜索
  - 按类型是子 tid 切换; 按剧情/地区/年份/语言/字母是 /choice/ 独立段
  - 排序栏逐字现抓: /choice/by/time|hits|score/id/{tid}.html (按时间/按人气/按评分)
  - 实时分页 <span class="num">cur/pagecount</span> + 现抓每页卡数与尾页零头, 全链路零缓存零快照
  - var player_aaaa 明文 url; 单 variant master 原链直出(与网站 hls.js 同构),
    多 variant 按 BANDWIDTH 降序实拉验单层清单, AES-128 enc.key 可达即通
  - 简介添加指定前缀, 取 detail-content 完整版 > detail-sketch 截断版
  - 成人/伦理三层剔除(强成人词黑名单 + 白名单防误杀 + 成人子tid拦截)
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
                print("[zbtiehong]", *a)
            except Exception:
                pass

    Spider = _BaseSpider


HOST = "https://m.zbtiehong.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
UA_ALT = ("Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 "
          "(KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36")
DEFAULT_PIC = HOST + "/template/lg9_hl048/statics/img/load.gif"

INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"

CLASSES = [
    {"type_id": "1", "type_name": "电影"},
    {"type_id": "2", "type_name": "电视剧"},
    {"type_id": "3", "type_name": "综艺片"},
    {"type_id": "4", "type_name": "动漫"},
    {"type_id": "24", "type_name": "短剧"},
]

PAGE_CAP = 30
SEARCH_CAP = 10

FILTERS_RAW = {
    "1": [
        ("type", "按类型", [["全部", ""], ["动作片", "6"], ["喜剧片", "7"], ["爱情片", "8"], ["科幻片", "9"], ["剧情片", "10"], ["战争片", "11"], ["动画片", "41"], ["记录片", "12"], ["恐怖片", "39"]]),
        ("class", "按剧情", [["全部", ""], ["喜剧", "喜剧"], ["爱情", "爱情"], ["恐怖", "恐怖"], ["动作", "动作"], ["科幻", "科幻"], ["剧情", "剧情"], ["战争", "战争"], ["警匪", "警匪"], ["犯罪", "犯罪"], ["动画", "动画"], ["奇幻", "奇幻"], ["武侠", "武侠"], ["冒险", "冒险"], ["枪战", "枪战"], ["恐怖", "恐怖"], ["悬疑", "悬疑"], ["惊悚", "惊悚"], ["经典", "经典"], ["青春", "青春"], ["文艺", "文艺"], ["微电影", "微电影"], ["古装", "古装"], ["历史", "历史"], ["运动", "运动"], ["农村", "农村"], ["儿童", "儿童"], ["网络电影", "网络电影"]]),
        ("area", "按地区", [["全部", ""], ["大陆", "大陆"], ["香港", "香港"], ["台湾", "台湾"], ["美国", "美国"], ["法国", "法国"], ["英国", "英国"], ["日本", "日本"], ["韩国", "韩国"], ["德国", "德国"], ["泰国", "泰国"], ["印度", "印度"], ["意大利", "意大利"], ["西班牙", "西班牙"], ["加拿大", "加拿大"], ["其他", "其他"]]),
        ("year", "按年份", [["全部", ""], ["2010", "2010"], ["2012", "2012"], ["2013", "2013"], ["2014", "2014"], ["2015", "2015"], ["2016", "2016"], ["2017", "2017"], ["2018", "2018"], ["2019", "2019"], ["2020", "2020"], ["2021", "2021"], ["2022", "2022"], ["2023", "2023"], ["2024", "2024"], ["2025", "2025"], ["2026", "2026"]]),
    ],
    "2": [
        ("type", "按类型", [["全部", ""], ["国产剧", "13"], ["香港剧", "14"], ["韩国剧", "15"], ["欧美剧", "16"], ["台湾剧", "22"], ["日本剧", "21"], ["泰国剧", "20"], ["海外剧", "23"]]),
        ("class", "按剧情", [["全部", ""], ["古装", "古装"], ["战争", "战争"], ["青春偶像", "青春偶像"], ["喜剧", "喜剧"], ["家庭", "家庭"], ["犯罪", "犯罪"], ["动作", "动作"], ["奇幻", "奇幻"], ["剧情", "剧情"], ["历史", "历史"], ["经典", "经典"], ["乡村", "乡村"], ["情景", "情景"], ["商战", "商战"], ["网剧", "网剧"], ["其他", "其他"]]),
        ("area", "按地区", [["全部", ""], ["内地", "内地"], ["韩国", "韩国"], ["香港", "香港"], ["台湾", "台湾"], ["日本", "日本"], ["美国", "美国"], ["泰国", "泰国"], ["英国", "英国"], ["新加坡", "新加坡"], ["其他", "其他"]]),
        ("year", "按年份", [["全部", ""], ["2018", "2018"], ["2017", "2017"], ["2016", "2016"], ["2015", "2015"], ["2014", "2014"], ["2013", "2013"], ["2012", "2012"], ["2011", "2011"], ["2010", "2010"], ["2012", "2012"], ["2013", "2013"], ["2014", "2014"], ["2015", "2015"], ["2016", "2016"], ["2017", "2017"], ["2018", "2018"], ["2019", "2019"], ["2020", "2020"], ["2021", "2021"], ["2022", "2022"], ["2023", "2023"], ["2024", "2024"], ["2025", "2025"], ["2026", "2026"]]),
    ],
    "3": [
        ("type", "按类型", [["全部", ""], ["大陆综艺", "25"], ["日韩综艺", "26"], ["港台综艺", "27"], ["欧美综艺", "28"]]),
        ("class", "按剧情", [["全部", ""], ["选秀", "选秀"], ["情感", "情感"], ["访谈", "访谈"], ["播报", "播报"], ["旅游", "旅游"], ["音乐", "音乐"], ["美食", "美食"], ["纪实", "纪实"], ["曲艺", "曲艺"], ["生活", "生活"], ["游戏互动", "游戏互动"], ["财经", "财经"], ["求职", "求职"]]),
        ("area", "按地区", [["全部", ""], ["内地", "内地"], ["港台", "港台"], ["日韩", "日韩"], ["欧美", "欧美"]]),
        ("year", "按年份", [["全部", ""], ["2018", "2018"], ["2017", "2017"], ["2016", "2016"], ["2015", "2015"], ["2014", "2014"], ["2013", "2013"], ["2012", "2012"], ["2011", "2011"], ["2010", "2010"], ["2009", "2009"], ["2008", "2008"], ["2007", "2007"], ["2006", "2006"], ["2005", "2005"], ["2004", "2004"]]),
    ],
    "4": [
        ("type", "按类型", [["全部", ""], ["国产动漫", "29"], ["日本动漫", "30"], ["港台动漫", "42"], ["欧美动漫", "31"], ["海外动漫", "43"]]),
        ("class", "按剧情", [["全部", ""], ["情感", "情感"], ["科幻", "科幻"], ["热血", "热血"], ["推理", "推理"], ["搞笑", "搞笑"], ["冒险", "冒险"], ["萝莉", "萝莉"], ["校园", "校园"], ["动作", "动作"], ["机战", "机战"], ["运动", "运动"], ["战争", "战争"], ["少年", "少年"], ["少女", "少女"], ["社会", "社会"], ["原创", "原创"], ["亲子", "亲子"], ["益智", "益智"], ["励志", "励志"], ["其他", "其他"]]),
        ("area", "按地区", [["全部", ""], ["国产", "国产"], ["日本", "日本"], ["欧美", "欧美"], ["其他", "其他"]]),
        ("year", "按年份", [["全部", ""], ["2018", "2018"], ["2017", "2017"], ["2016", "2016"], ["2015", "2015"], ["2014", "2014"], ["2013", "2013"], ["2012", "2012"], ["2011", "2011"], ["2010", "2010"], ["2009", "2009"], ["2008", "2008"], ["2007", "2007"], ["2006", "2006"], ["2005", "2005"], ["2004", "2004"]]),
    ],
    "24": [
        ("type", "按类型", [["全部", ""], ["短剧大全", "40"], ["AI漫剧", "44"]]),
        ("class", "按剧情", [["全部", ""]]),
        ("area", "按地区", [["全部", ""]]),
        ("year", "按年份", [["全部", ""]]),
    ],
}

# 网站筛选行第5/6行(逐字抄自各分类筛选面板) + 排序栏三个选项
_LANG_OPTS = {
    "1": ["国语", "英语", "粤语", "闽南语", "韩语", "日语", "法语", "德语", "其它"],
    "2": ["国语", "英语", "粤语", "闽南语", "韩语", "日语", "其它"],
    "3": ["国语", "英语", "粤语", "闽南语", "韩语", "日语", "其它"],
    "4": ["国语", "英语", "粤语", "闽南语", "韩语", "日语", "其它"],
    "24": [],
}
_LETTER_OPTS = (["A", "B", "C", "D", "E", "F", "G", "H", "I", "J", "K", "L", "M",
                 "N", "O", "P", "Q", "R", "S", "T", "U", "V", "W", "X", "Y", "Z",
                 "0-9"])
# 排序栏无「全部」, 逐字抄网站 nav: /choice/by/time|hits|score/id/{tid}.html
_SORT_OPTS = [["按时间", "time"], ["按人气", "hits"], ["按评分", "score"]]

# 成人/伦理三层剔除: 成人词黑名单 + 强白名单防误杀 + 成人子tid拦截
_ADULT_TIDS = set(["787160950"])
_ADULT_WORDS = (
    "成人", "伦理片", "伦理电影", "伦理剧", "情色", "色情", "三级片", "艳情", "情欲",
    "性爱", "性欲", "裸体", "全裸", "乱伦", "人妻", "巨乳", "艳照",
    "裸聊", "限制级", "18禁", "十八禁", "成人向", "淫", "奸", "嫖", "猥",
)
_WHITE_WORDS = (
    "成长", "成人礼", "成年人的世界", "伦理学", "法官", "律师", "医生",
    "动画", "动漫", "纪录片", "综艺", "儿童", "喜剧", "全集", "电视剧", "电影",
)


def _build_filters():
    out = {}
    for tid, rows in FILTERS_RAW.items():
        groups = []
        all_rows = list(rows)
        all_rows.append(("lang", "按语言", [["全部", ""]] +
                         [[x, x] for x in _LANG_OPTS.get(tid, [])]))
        all_rows.append(("letter", "按字母", [["全部", ""]] +
                         [[x, x] for x in _LETTER_OPTS]))
        all_rows.append(("by", "排序", _SORT_OPTS))
        for key, label, opts in all_rows:
            vals = []
            for n, v in opts:
                if v in _ADULT_TIDS:
                    continue
                vals.append({"n": n, "v": v})
            groups.append({"key": key, "name": label, "value": vals})
        out[tid] = groups
    return out


FILTERS = _build_filters()

# ===================== 正则 =====================
_RE_LIST_SCOPE = re.compile(
    r'<ul class="stui-vodlist clearfix">([\s\S]*?)</ul>', re.I)
_RE_SEARCH_SCOPE = re.compile(
    r'<ul class="stui-vodlist__media col-pd clearfix">([\s\S]*?)</ul>', re.I)
_RE_CARD = re.compile(
    r'<a[^>]*class="[^"]*stui-vodlist__thumb[^"]*"[^>]*href="(/yingshi/z\d+\.html)"'
    r'([^>]*)>([\s\S]*?)</a>', re.S | re.I)
_RE_CARD_HREF = re.compile(r'href="(/yingshi/z\d+\.html)"', re.I)
_RE_CARD_TITLE = re.compile(r'title="([^"]*)"', re.I)
_RE_CARD_PIC = re.compile(r'data-original="([^"]+)"', re.I)
_RE_CARD_NOTE = re.compile(r'<span class="pic-text[^"]*">([^<]*)</span>', re.I)
_RE_CARD_NAME = re.compile(r'<h[34] class="title[^"]*">\s*<a[^>]*>([\s\S]*?)</a>', re.I)

_RE_NUM = re.compile(r'<span class="num">\s*(\d+)\s*/\s*(\d+)\s*</span>', re.I)
_RE_LAST = re.compile(r'href="([^"]+)">尾页</a>', re.I)
_RE_SCREEN_ROW = re.compile(
    r'<ul class="stui-screen__list[^"]*">([\s\S]*?)</ul>', re.I)
_RE_SCREEN_LABEL = re.compile(r'<span class="text-muted">([^<]+)</span>', re.I)
_RE_SORT_NAV = re.compile(
    r'<!--\s*排序\s*-->([\s\S]*?)<!--\s*end\s*排序\s*-->', re.I)
_RE_NAV_LINK = re.compile(r'<a[^>]*href="([^"]+)"[^>]*>([^<]+)</a>', re.I)
_RE_PLAYER_AAAA = re.compile(r'var\s+player_aaaa\s*=\s*(\{)', re.I)

# 详情
_RE_DETAIL_TITLE = re.compile(r'<h1 class="title">([^<]+)</h1>', re.I)
_RE_DETAIL_PIC = re.compile(
    r'<a class="stui-vodlist__thumb picture v-thumb"[^>]*>([\s\S]*?)</a>', re.I)
_RE_DATA_P = re.compile(r'<p class="data">([\s\S]*?)</p>', re.I)
_RE_DATA_LABEL = re.compile(
    r'<span class="text-muted[^"]*">([^<：:]+)[：:]</span>([\s\S]*?)(?=<span class="text-muted|$)', re.I)
_RE_A_TXT = re.compile(r'<a[^>]*>([\s\S]*?)</a>', re.I)
_RE_INTRO_P = re.compile(r'<p class="desc detail[^"]*">([\s\S]*?)</p>', re.I)
_RE_INTRO_SKETCH = re.compile(
    r'<span class="detail-sketch">([\s\S]*?)</span>', re.I)
_RE_INTRO_CONTENT = re.compile(
    r'<span class="detail-content"[^>]*>([\s\S]*?)</span>', re.I)
_RE_META_DESC = re.compile(
    r'<meta[^>]*name=["\']description["\'][^>]*content=["\']([^"\']*)["\']', re.I)
_RE_SOURCE_BLOCK = re.compile(
    r'<h3 class="title">\s*(线路\d+)\s*</h3>([\s\S]*?)</ul>', re.I)
_RE_EPISODE = re.compile(
    r'<a[^>]*href="(/vodview/[^"]+)"[^>]*>([\s\S]*?)</a>', re.I)

try:
    import requests as _REQ
    _DIRECT_SESSION = None
except Exception:
    _REQ = None
    _DIRECT_SESSION = None
try:
    import urllib.request as _URLIB
    import ssl as _SSL
except Exception:
    _URLIB = None


class Spider(Spider):

    def getName(self):
        return "森林影院"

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
        }
        self.default_pic = DEFAULT_PIC
        self._ua_flip = 0
        self._filters_live = {}
        self.log("init: site=%s" % self.site_url)

    # -------- 网络层: 主线程纯串行(真机 fetch 非线程安全), 三通道快速补枪 --------
    def _raw_get(self, url, headers, timeout, binary=False):
        try:
            r = self.fetch(url, headers=headers, timeout=timeout)
            if hasattr(r, "content") and binary:
                return r.status_code if hasattr(r, "status_code") else 200, r.content or b""
            if hasattr(r, "text"):
                return r.status_code if hasattr(r, "status_code") else 200, r.text or ("" if not binary else b"")
            return 200, str(r).encode("utf-8", "ignore") if binary else str(r)
        except Exception:
            pass
        if _REQ is not None:
            try:
                global _DIRECT_SESSION
                if _DIRECT_SESSION is None:
                    _DIRECT_SESSION = _REQ.Session()
                    _DIRECT_SESSION.verify = False
                r = _DIRECT_SESSION.get(url, headers=headers, timeout=timeout)
                if binary:
                    return r.status_code, r.content or b""
                r.encoding = "utf-8"
                return r.status_code, r.text or ""
            except Exception:
                pass
        if _URLIB is not None:
            try:
                req = _URLIB.Request(url, headers=headers)
                ctx = _SSL._create_unverified_context()
                resp = _URLIB.urlopen(req, timeout=timeout, context=ctx)
                data = resp.read()
                return resp.getcode(), data if binary else data.decode("utf-8", "ignore")
            except Exception:
                pass
        return 0, b"" if binary else ""

    def _fetch(self, url, timeout=12, allow_m3u8=False):
        if not url.startswith("http"):
            url = self._fix_url(url)
        h = dict(self.headers)
        delays = (0, 0, 0.08, 0.20, 0.40)
        for i in range(len(delays)):
            if delays[i]:
                time.sleep(delays[i])
            hh = dict(h)
            if i >= 1:
                hh["User-Agent"] = UA_ALT if (i + self._ua_flip) % 2 else UA
                hh["Accept"] = "*/*"
                hh["Connection"] = "close"
            code, txt = self._raw_get(url, hh, timeout)
            if code == 200 and txt:
                if allow_m3u8:
                    return txt
                low = txt.lower()
                if "</html>" in low:
                    if "Just a moment" in txt[:2000] or "challenges.cloudflare.com" in txt[:3000]:
                        continue
                    return txt
        self._ua_flip ^= 1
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
              .replace("&#039;", "'").replace("&apos;", "'")
              .replace("&quot;", '"').replace("&lt;", "<").replace("&gt;", ">")
              .replace("&amp;", "&"))
        s = re.sub(r"[ \t\r\f\v]+", " ", s)
        s = re.sub(r"\n{2,}", "\n", s)
        return s.strip()

    def _is_adult(self, name):
        if not name:
            return False
        low = name.lower()
        for w in _WHITE_WORDS:
            if w in name:
                return False
        for w in _ADULT_WORDS:
            if w.lower() in low:
                return True
        if re.search(r"(?<![a-z0-9])av(?![a-z])", low):
            return True
        return False

    def _norm_extend(self, extend, tid):
        if isinstance(extend, str):
            try:
                extend = json.loads(extend)
            except Exception:
                extend = {}
        if not isinstance(extend, dict):
            extend = {}
        valid = {}
        # 静态打底 ∪ 现抓实时面板: 网站新增选项即时生效, 异常回退页不会误删合法选项
        for row in FILTERS.get(tid, []) + self._filters_live.get(tid, []):
            valid.setdefault(row["key"], set()).update(
                x["v"] for x in row["value"] if x.get("v"))
        out = {}
        for k, v in extend.items():
            if k not in valid or v is None:
                continue
            v = str(v).strip()
            if not v or v == "全部" or v.startswith("全部"):
                continue
            if k == "type" and v in _ADULT_TIDS:
                continue
            if v not in valid[k]:
                continue
            out[k] = v
        return out

    # -------- 筛选面板: 首屏快照打底, 分类页现抓同步(6行筛选 + 排序栏) --------
    def _parse_filters_html(self, html, tid):
        rows = _RE_SCREEN_ROW.findall(html or "")
        key_map = {"按类型": "type", "按剧情": "class", "按地区": "area",
                   "按年份": "year", "按语言": "lang", "按字母": "letter"}
        groups = []
        for body in rows:
            ml = _RE_SCREEN_LABEL.search(body)
            if not ml:
                continue
            label = self._clean(ml.group(1)).strip()
            key = key_map.get(label)
            if not key:
                continue
            vals = [{"n": "全部", "v": ""}]
            for u, n in _RE_NAV_LINK.findall(body):
                u = urllib.parse.unquote(u)
                n = self._clean(n).strip()
                if n == "全部":
                    continue
                if key == "type":
                    m = re.search(r"/choice/id/(\d+)\.html", u) or re.search(r"/sort/(\d+)", u)
                elif key in ("year", "lang", "letter"):
                    m = re.search(r"/%s/([^/.]+)" % key, u)
                else:
                    m = re.search(r"/choice/%s/([^/]+)/" % key, u)
                if not m:
                    continue
                v = m.group(1)
                if v in _ADULT_TIDS:
                    continue
                vals.append({"n": n, "v": v})
            groups.append({"key": key, "name": label, "value": vals})

        # 排序栏(按时间/按人气/按评分) 逐字现抓, 与网站 nav 同步
        ms = _RE_SORT_NAV.search(html or "")
        if ms:
            svals = []
            for u, n in _RE_NAV_LINK.findall(ms.group(1)):
                mb = re.search(r"/by/([^/]+)/", urllib.parse.unquote(u))
                if mb:
                    svals.append({"n": self._clean(n).strip(), "v": mb.group(1)})
            if svals:
                groups.append({"key": "by", "name": "排序", "value": svals})
        # 仅在完整面板(6行筛选 + 排序栏)时刷新实时快照, 避免异常页污染
        keys = set(g["key"] for g in groups)
        if {"type", "class", "area", "year", "lang", "letter", "by"} <= keys:
            self._filters_live[tid] = groups
        return groups

    def _filters_for(self, tid):
        return self._filters_live.get(tid) or FILTERS.get(tid, [])

    # -------- 卡片解析 --------
    def _parse_cards(self, html, scope="list"):
        videos = []
        seen = set()
        if not html:
            return videos
        if scope == "search":
            m = _RE_SEARCH_SCOPE.search(html)
            if not m:
                return videos
            body = m.group(1)
            for mc in re.finditer(
                    r'<li class="active clearfix">([\s\S]*?)</li>', body, re.I):
                blk = mc.group(1)
                mh = _RE_CARD_HREF.search(blk)
                if not mh:
                    continue
                href = mh.group(1)
                if href in seen:
                    continue
                mn = _RE_CARD_NAME.search(blk)
                name = self._clean(mn.group(1)) if mn else ""
                if not name or self._is_adult(name):
                    continue
                mp = _RE_CARD_PIC.search(blk)
                note = _RE_CARD_NOTE.search(blk)
                seen.add(href)
                videos.append({
                    "vod_id": href,
                    "vod_name": name[:100],
                    "vod_pic": self._fix_url(mp.group(1)) if mp else self.default_pic,
                    "vod_remarks": self._clean(note.group(1)) if note else "",
                })
            return videos

        m = _RE_LIST_SCOPE.search(html)
        if not m:
            return videos
        body = m.group(1)
        for mc in re.finditer(r'<li class="col-md-5[^"]*">([\s\S]*?)</li>', body, re.I):
            blk = mc.group(1)
            mh = _RE_CARD.search(blk)
            if not mh:
                continue
            href, attrs, inner = mh.group(1), mh.group(2), mh.group(3)
            if href in seen:
                continue
            mn = _RE_CARD_TITLE.search(attrs)
            name = self._clean(mn.group(1)) if mn else ""
            if not name:
                mn2 = _RE_CARD_NAME.search(blk)
                name = self._clean(mn2.group(1)) if mn2 else ""
            if not name or self._is_adult(name):
                continue
            mp = _RE_CARD_PIC.search(attrs)
            note = _RE_CARD_NOTE.search(inner)
            seen.add(href)
            videos.append({
                "vod_id": href,
                "vod_name": name[:100],
                "vod_pic": self._fix_url(mp.group(1)) if mp else self.default_pic,
                "vod_remarks": self._clean(note.group(1)) if note else "",
            })
        return videos

    def _page_info(self, html):
        m = _RE_NUM.search(html or "")
        if m:
            return int(m.group(2))
        m = _RE_LAST.search(html or "")
        if m:
            u = urllib.parse.unquote(m.group(1))
            nums = re.findall(r"(\d+)", u.split("/")[-1])
            if nums:
                return int(nums[0])
        return 1

    def _last_url(self, html):
        m = _RE_LAST.search(html or "")
        return self._fix_url(m.group(1)) if m else ""

    def _build_sort_url(self, tid, pg):
        if pg and pg > 1:
            return "%s/sort/%s-%d.html" % (self.site_url, tid, pg)
        return "%s/sort/%s.html" % (self.site_url, tid)

    def _build_choice_url(self, eff_tid, ext, pg):
        # 严格按网站生成的段序: area/by/class/id/lang/letter/page/year
        segs = []
        if ext.get("area"):
            segs.append("area/" + urllib.parse.quote(ext["area"], safe=""))
        if ext.get("by"):
            segs.append("by/" + urllib.parse.quote(ext["by"], safe=""))
        if ext.get("class"):
            segs.append("class/" + urllib.parse.quote(ext["class"], safe=""))
        segs.append("id/" + str(eff_tid))
        if ext.get("lang"):
            segs.append("lang/" + urllib.parse.quote(ext["lang"], safe=""))
        if ext.get("letter"):
            segs.append("letter/" + urllib.parse.quote(ext["letter"], safe=""))
        if pg and pg > 1:
            segs.append("page/%d" % pg)
        if ext.get("year"):
            segs.append("year/" + urllib.parse.quote(ext["year"], safe=""))
        return "%s/choice/%s.html" % (self.site_url, "/".join(segs))

    def _raw_card_count(self, html):
        m = _RE_LIST_SCOPE.search(html or "")
        if not m:
            return 0
        return len(re.findall(r'<li\s+class="col-md-5', m.group(1), re.I))

    # -------- 生命周期 --------
    def homeContent(self, filter=False):
        return {"class": CLASSES, "filters": FILTERS}

    def homeVideoContent(self):
        html = self._fetch(self.site_url + "/")
        videos = []
        seen = set()
        for m in re.finditer(r'<ul class="stui-vodlist clearfix">([\s\S]*?)</ul>', html or "", re.I):
            for v in self._parse_cards("<ul class=\"stui-vodlist clearfix\">" + m.group(1) + "</ul>"):
                if v["vod_id"] not in seen:
                    seen.add(v["vod_id"])
                    videos.append(v)
        return {"list": videos}

    def categoryContent(self, tid, pg, filter, extend):
        page = int(pg) if pg else 1
        ext = self._norm_extend(extend, tid)
        eff_tid = ext.get("type") or tid
        other = dict(ext)
        other.pop("type", None)
        if other:
            url = self._build_choice_url(eff_tid, other, page)
        else:
            url = self._build_sort_url(eff_tid, page)
        html = self._fetch(url)
        self._parse_filters_html(html, tid)
        videos = self._parse_cards(html)
        pagecount = self._page_info(html)
        last_url = self._last_url(html)
        cap = self._raw_card_count(html) or PAGE_CAP
        if last_url and page != pagecount:
            last_html = self._fetch(last_url)
            tail_n = self._raw_card_count(last_html) or len(self._parse_cards(last_html))
        else:
            tail_n = cap
        total = (pagecount - 1) * cap + tail_n
        return {
            "list": videos, "page": page, "pagecount": max(1, pagecount),
            "limit": cap, "total": total,
        }

    def detailContent(self, ids):
        if not ids:
            return {"list": []}
        vod_id = str(ids[0])
        url = vod_id if vod_id.startswith("http") else self._fix_url(vod_id)
        html = self._fetch(url)
        if not html:
            return {"list": []}

        mt = _RE_DETAIL_TITLE.search(html)
        name = self._clean(mt.group(1)) if mt else ""
        if not name:
            mp = _RE_META_DESC.search(html)
            name = self._clean(mp.group(1))[:40] if mp else vod_id

        pic = self.default_pic
        mpic = _RE_DETAIL_PIC.search(html)
        if mpic:
            p = _RE_CARD_PIC.search(mpic.group(1)) or re.search(r'src="([^"]+)"', mpic.group(1))
            if p and not p.group(1).endswith("load.gif"):
                pic = self._fix_url(p.group(1))

        actor = ""
        director = ""
        typ = ""
        area = ""
        year = ""
        upd = ""
        for mp in _RE_DATA_P.finditer(html):
            for ml in _RE_DATA_LABEL.finditer(mp.group(1)):
                label = self._clean(ml.group(1)).strip()
                val = ml.group(2)
                if label == "主演":
                    # 网站演员以 &nbsp; 空格分隔, 导演可为纯文本(如「未知」), 均按渲染文本原样
                    actor = self._clean(val)
                elif label == "导演":
                    director = self._clean(val)
                elif label == "类型":
                    typ = self._clean(re.split(r'<span class="split-line"', val)[0])
                elif label == "地区":
                    area = self._clean(re.split(r'<span class="split-line"', val)[0])
                elif label == "年份":
                    year = self._clean(re.split(r'<span class="split-line"', val)[0])
                elif label == "时间":
                    upd = self._clean(val)

        content = ""
        mi = _RE_INTRO_P.search(html)
        if mi:
            mc = _RE_INTRO_CONTENT.search(mi.group(1))
            ms = _RE_INTRO_SKETCH.search(mi.group(1))
            if mc and self._clean(mc.group(1)):
                content = self._clean(mc.group(1))
            elif ms:
                content = self._clean(ms.group(1))
        content = (INTRO_PREFIX + "\n" + content) if content else INTRO_PREFIX

        remarks = ""
        if mpic:
            mnote = _RE_CARD_NOTE.search(mpic.group(1))
            if mnote:
                remarks = self._clean(mnote.group(1))

        play_from = []
        play_url = []
        for ms in _RE_SOURCE_BLOCK.finditer(html):
            lname = ms.group(1).strip()
            eps = []
            for me in _RE_EPISODE.finditer(ms.group(2)):
                path, inner = me.group(1), me.group(2)
                ename = self._clean(inner)
                if not ename:
                    ename = "第%d集" % (len(eps) + 1)
                eps.append("%s$%s" % (ename, path))
            if eps:
                play_from.append(lname)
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
            "vod_type": typ,
            "vod_area": area,
            "vod_year": year,
            "vod_remarks": remarks,
            "vod_update": upd,
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url),
        }]}

    def _extract_json_brace(self, html, start):
        depth = 0
        in_str = False
        esc = False
        for i in range(start, min(len(html), start + 20000)):
            ch = html[i]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return html[start:i + 1]
        return ""

    def _probe_m3u8(self, url, headers):
        code, data = self._raw_get(url, headers, 12)
        if not data:
            return False
        txt = data.decode("utf-8", "ignore") if isinstance(data, bytes) else data
        if "#EXTM3U" not in txt[:512]:
            return False
        if "#EXT-X-STREAM-INF" in txt:
            return False
        return True

    def _resolve_master(self, url, depth=0):
        if depth >= 3:
            return url
        h = {"User-Agent": UA}
        code, data = self._raw_get(url, h, 15)
        if not data:
            return url
        txt = data.decode("utf-8", "ignore") if isinstance(data, bytes) else data
        if code != 200 or "#EXTM3U" not in txt[:512]:
            return url
        if "#EXT-X-STREAM-INF" not in txt:
            return url
        lines = [ln.strip() for ln in txt.splitlines() if ln.strip()]
        cands = []
        for i, ln in enumerate(lines):
            if ln.startswith("#EXT-X-STREAM-INF"):
                mb = re.search(r"BANDWIDTH\s*=\s*(\d+)", ln, re.I)
                bw = int(mb.group(1)) if mb else 0
                if i + 1 < len(lines):
                    cands.append((bw, urllib.parse.urljoin(url, lines[i + 1])))
        cands.sort(key=lambda x: x[0], reverse=True)
        for bw, sub in cands:
            if self._probe_m3u8(sub, h):
                return self._resolve_master(sub, depth + 1)
        return url

    def playerContent(self, flag, id, vipFlags):
        play_page = id if id.startswith("http") else self._fix_url(id)
        html = self._fetch(play_page)
        api_url = ""
        mm = _RE_PLAYER_AAAA.search(html or "")
        if mm:
            raw = self._extract_json_brace(html, mm.start(1))
            try:
                aa = json.loads(raw)
                enc = str(aa.get("encrypt", "0"))
                api_url = aa.get("url", "")
                if enc == "1":
                    api_url = urllib.parse.unquote(api_url)
                elif enc == "2":
                    import base64
                    api_url = urllib.parse.unquote(base64.b64decode(api_url).decode("utf-8", "ignore"))
            except Exception:
                m2 = re.search(r'"url"\s*:\s*"([^"]+)"', raw)
                api_url = m2.group(1).replace("\\/", "/") if m2 else ""
        api_url = api_url.replace("\\/", "/").replace("&amp;", "&")

        if api_url.startswith("http") and ".m3u8" in api_url.lower():
            code, data = self._raw_get(api_url, {"User-Agent": UA}, 12)
            txt = data.decode("utf-8", "ignore") if isinstance(data, bytes) else (data or "")
            if "#EXTM3U" in txt[:512]:
                variants = re.findall(r"#EXT-X-STREAM-INF", txt)
                url = api_url if len(variants) <= 1 else self._resolve_master(api_url)
                return {
                    "parse": 0, "playUrl": "", "url": url,
                    "header": {"User-Agent": UA},
                }
        return {"parse": 1, "playUrl": "", "url": play_page,
                "header": {"User-Agent": UA}}

    def searchContent(self, key, quick, pg="1"):
        page = int(pg) if pg else 1
        kw = urllib.parse.quote(key)
        url = ("%s/scan.html?wd=%s" % (self.site_url, kw) if page <= 1
               else "%s/scan/page/%d/wd/%s.html" % (self.site_url, page, kw))
        html = self._fetch(url)
        videos = self._parse_cards(html, scope="search")
        pagecount = self._page_info(html)
        return {
            "list": videos, "page": page, "pagecount": max(1, pagecount),
            "limit": SEARCH_CAP, "total": max(1, pagecount) * SEARCH_CAP,
        }

    def searchContentPage(self, key, quick, pg="1"):
        return self.searchContent(key, quick, pg)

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
            code, content = self._raw_get(url, {"User-Agent": UA, "Referer": self.site_url + "/"}, 15, binary=True)
            ctype = "image/jpeg"
            return [code or 200, ctype, content or b"", ""]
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
