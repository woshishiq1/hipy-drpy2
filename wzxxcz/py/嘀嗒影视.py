# coding=utf-8
"""
嘀嗒影视 didahd.xyz | TVBox Python 爬虫 
关键:
  - 苹果CMS V10 mytheme 模板, 12段路由 /show/{tid}-{area}-{by}-{class}-{lang}-{letter}----{page}---{year}.html
  - 分类数量实时: 每次现抓 "尾页" 页码 + 末页零头, 网站更新立即同步, 零写死
  - 详情/副标题(又名)/简介/线路顺序与网站完全一致
  - 播放: player_aaaa encrypt=3 hex密文 -> artplayer 页 playPageUrl
          -> smartplay API (signature=md5(t)) 解出直链, 网站同款链路
  - 简介添加指定前缀
"""
import re
import sys
import json
import time
import hashlib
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
                print("[dida]", *a)
            except Exception:
                pass

    Spider = _BaseSpider


HOST = "https://www.didahd.xyz"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")

INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"

CLASSES = [
    {"type_id": "1", "type_name": "电影"},
    {"type_id": "2", "type_name": "电视剧"},
    {"type_id": "3", "type_name": "纪录片"},
    {"type_id": "4", "type_name": "动漫"},
    {"type_id": "5", "type_name": "综艺"},
]

# 子分类(tid) —— 与网站筛选区"类型"行 href 完全一致(全部=主tid)
_SUB_TIDS = {
    "1": [("全部", "1"), ("动作", "6"), ("喜剧", "7"), ("爱情", "8"),
          ("科幻", "9"), ("恐怖", "10"), ("剧情", "11"), ("战争", "12")],
    "2": [("全部", "2"), ("国产剧", "13"), ("港台剧", "14"),
          ("日韩剧", "15"), ("海外剧", "16")],
    "4": [("全部", "4"), ("国产动漫", "24"), ("日韩动漫", "25"),
          ("港台动漫", "26"), ("欧美动漫", "27")],
    "5": [("全部", "5"), ("大陆综艺", "17"), ("港台综艺", "18"),
          ("日韩综艺", "20"), ("欧美综艺", "21")],
}

# 类型(class)维度 —— 与网站筛选 href 逐项一致
_CLASSES_MAP = {
    "1": ["爱情", "奇幻", "喜剧", "动作", "科幻", "武侠", "冒险", "惊悚",
          "恐怖", "犯罪", "动画", "剧情", "悬疑", "战争", "家庭", "运动",
          "灾难", "传记", "历史", "短片", "西部", "纪录片", "歌舞", "古装",
          "音乐", "剧情片", "儿童", "真人秀"],
    "2": ["喜剧", "科幻", "悬疑", "欧美", "剧情", "奇幻", "古装", "动作",
          "犯罪", "冒险", "惊悚", "恐怖", "历史", "爱情", "音乐", "家庭",
          "国产", "运动", "动画", "西部", "战争", "传记", "灾难", "纪录片",
          "短片", "海外", "真人秀"],
    "3": ["科幻", "纪录片", "欧美", "犯罪", "记录", "喜剧", "真人秀", "音乐",
          "歌舞", "动画", "历史", "传记", "悬疑", "运动", "短片", "剧情",
          "家庭", "冒险", "灾难"],
    "4": ["动画", "日韩动漫", "喜剧", "剧情", "科幻", "家庭", "奇幻", "冒险",
          "欧美动漫", "动作", "悬疑", "犯罪", "爱情", "惊悚", "灾难", "音乐",
          "恐怖", "战争", "运动", "歌舞", "古装", "历史", "短片", "国产动漫",
          "战斗"],
    "5": ["大陆综艺", "欧美综艺", "港台综艺", "日韩综艺", "真人秀", "脱口秀",
          "音乐", "歌舞", "综艺", "相声", "历史", "爱情", "冒险", "喜剧",
          "运动", "晚会", "家庭"],
}

# 地区(area)维度
_AREAS_MAP = {
    "1": ["大陆", "香港", "台湾", "日本", "美国", "英国", "韩国", "西班牙",
          "泰国", "法国", "丹麦", "智利", "土耳其", "德国", "瑞典", "印度",
          "新西兰", "爱尔兰", "比利时", "希腊", "澳大利亚", "芬兰", "巴西",
          "俄罗斯", "加拿大", "意大利", "其它"],
    "2": ["美国", "韩国", "英国", "日本", "大陆", "台湾", "德国", "哥伦比亚",
          "意大利", "西班牙", "丹麦", "挪威", "法国", "香港", "泰国", "其它"],
    "3": ["大陆", "英国", "日本", "韩国", "美国", "其它"],
    "4": ["大陆", "日本", "美国", "韩国", "西班牙", "其它"],
}

# 年份(year)维度
_YEARS_MAP = {
    "1": [str(y) for y in range(2026, 2010, -1)],
    "2": [str(y) for y in range(2026, 2010, -1)],
    "3": [str(y) for y in range(2026, 2009, -1)],
    "4": [str(y) for y in range(2026, 2010, -1)],
    "5": [str(y) for y in range(2026, 2010, -1)],
}

# 语言(lang)维度
_LANGS_MAP = {
    "1": ["国语", "粤语", "日语", "英语", "韩语", "夏威夷语", "法语", "德语",
          "丹麦语", "西班牙语", "耳其语", "印地语", "芬兰语", "四川乐山话",
          "俄语", "意大利语", "汉语普通话", "闽南语", "其它"],
    "2": ["英语", "韩语", "日语", "国语", "德语", "西班牙语", "意大利语",
          "那不勒", "挪威语", "其它"],
    "3": ["国语", "英语", "粤语", "闽南语", "韩语", "日语", "其它"],
    "4": ["日语", "英语", "国语", "韩语", "其它"],
}

# 字母(letter)维度
_LETTERS = ["A", "B", "C", "D", "E", "F", "G", "H", "I", "J", "K", "L", "M",
            "N", "O", "P", "Q", "R", "S", "T", "U", "V", "W", "X", "Y", "Z",
            "0-9"]

# 排序(by)维度 —— 网站只有 时间/人气/评分 三项, 无"全部"
_SORTS = [("时间", "time"), ("人气", "hits"), ("评分", "score")]


def _dim(name, key, values, encode=False):
    return {"key": key, "name": name,
            "value": [{"n": n, "v": v} for n, v in values]}


FILTERS = {}
for _c in CLASSES:
    _tid = _c["type_id"]
    _fs = []
    # 1. 分类(子tid) —— 纪录片无此维度
    if _tid in _SUB_TIDS:
        _fs.append(_dim("类型", "class", _SUB_TIDS[_tid]))
    # 2. 剧情(class文本) —— 网站"剧情"行, class 位置(12段f[3])
    if _tid in _CLASSES_MAP:
        # 分类选了子tid后, 类型维度改为按主tid+文本class (网站 href: /show/1---爱情--------.html)
        _fs.append(_dim("剧情", "cls",
                        [("全部", "")] + [(x, x) for x in _CLASSES_MAP[_tid]]))
    # 3. 地区
    if _tid in _AREAS_MAP:
        _fs.append(_dim("地区", "area",
                        [("全部", "")] + [(x, x) for x in _AREAS_MAP[_tid]]))
    # 4. 年份
    _fs.append(_dim("年份", "year",
                    [("全部", "")] + [(x, x) for x in _YEARS_MAP[_tid]]))
    # 5. 语言
    if _tid in _LANGS_MAP:
        _fs.append(_dim("语言", "lang",
                        [("全部", "")] + [(x, x) for x in _LANGS_MAP[_tid]]))
    # 6. 字母
    _fs.append(_dim("字母", "letter",
                    [("全部", "")] + [(x, x) for x in _LETTERS]))
    # 7. 排序
    _fs.append(_dim("排序", "by", _SORTS))
    FILTERS[_tid] = _fs


# ===================== 正则 =====================
_RE_CARD = re.compile(
    r'<a class="myui-vodlist__thumb[^"]*"[^>]*?'
    r'href="(/detail/\d+\.html)"[^>]*?'
    r'title="([^"]*)"[^>]*?'
    r'data-original="([^"]+)"'
    r'([\s\S]{0,600}?)</a>', re.I)
_RE_PIC_TEXT = re.compile(r'<span class="pic-text[^"]*"[^>]*>([^<]*)</span>', re.I)
_RE_PIC_TAG = re.compile(r'<span class="pic-tag[^"]*"[^>]*>([\d.]+)分</span>', re.I)

_RE_PAGE_NUM = re.compile(
    r'<a class="btn btn-(?:default|warm)" href="(/(?:show|search)/[^"]+?\.html)">尾页</a>',
    re.I)
_RE_PAGE_RATIO = re.compile(r'btn btn-warm">(\d+)/(\d+)</a>', re.I)


def _pagecount_from_href(href):
    """从 尾页 链接解析真实页码: show 12段@第9段, search 14段@第11段"""
    try:
        body = href.split('/', 1)[1].split('.html')[0]
        fields = body.split('-')
        idx = 10 if '/search/' in href else 8
        if len(fields) > idx and fields[idx].isdigit():
            return int(fields[idx])
    except Exception:
        pass
    return 1

_RE_H1 = re.compile(r'<h1[^>]*>([\s\S]*?)</h1>', re.I)
_RE_SCORE = re.compile(r'<span class="branch">([\d.]+)</span>', re.I)
_RE_META_ITEM = re.compile(
    r'<span class="text-muted[^"]*">([^<：]{1,6})[：:]</span>\s*'
    r'(?:<a[^>]*>([^<]*)</a>|<span[^>]*>([\s\S]*?)</span>)', re.I)
_RE_ACTOR_BLOCK = re.compile(
    r'<span class="text-muted">主演：</span>([\s\S]*?)</p>', re.I)
_RE_DIRECTOR_BLOCK = re.compile(
    r'<span class="text-muted">导演：</span>([\s\S]*?)</p>', re.I)
_RE_A_IN = re.compile(r'<a[^>]*>([^<]+)</a>', re.I)
_RE_INTRO = re.compile(
    r'<span class="text-muted">剧情简介：</span>([\s\S]*?)</p>', re.I)
_RE_META_DESC = re.compile(
    r'<meta[^>]*name="description"[^>]*content="([^"]*)"', re.I)
# 集数行: "集数: 共16集"
_RE_EPISODE_TOTAL = re.compile(r'集数[：:]\s*共\s*(\d+)\s*集', re.I)

# 播放页: player_aaaa (encrypt=3, url 为 hex 或明文网盘链)
_RE_PLAYER_AA = re.compile(
    r'var\s+player_aaaa\s*=\s*(\{[\s\S]*?\})\s*</script>', re.I)

# artplayer 页常量
_RE_PLAYPAGE_URL = re.compile(r'const\s+playPageUrl\s*=\s*"([^"]+)"', re.I)
_RE_SEED = re.compile(r'const\s+secretKeySeed\s*=\s*"([^"]*)"', re.I)
_RE_TS = re.compile(r'const\s+timestamp\s*=\s*"([^"]*)"', re.I)

try:
    from Crypto.Cipher import AES as _AES
except ImportError:
    try:
        from Cryptodome.Cipher import AES as _AES
    except ImportError:
        _AES = None

# smartplay API
SMART_API = "https://hd.ticktockwow.com/smartplay-cache/api/webvideo_ty.php"

# artplayer 页解密常量(混淆串表内固定值, 实测三轮采样稳定):
#   key/iv = md5(页面timestamp + X)  => key=后16位ASCII字节, iv=前16位ASCII字节
#   明文 = AES-128-CBC/PKCS7 解 base64(API响应url) => 视频直链(mp4/m3u8)
_SMART_X = "RY7e48naFXPsLJC"

# 筛选实时抓取缓存 {(来源): (ts, filters)}
_FILTERS_CACHE = {"data": None, "ts": 0}


def _parse_screen_rows(html):
    """解析网站筛选区: label 行(text-muted btn 无href) + 选项行(href)
    限定在 slideDown-box 筛选区内, 避免混入分页等其它链接
    """
    rows, cur = [], None
    start = html.find("slideDown-box")
    scope = html[start:] if start >= 0 else html
    end = scope.find("myui-page")
    if end > 0:
        scope = scope[:end]
    for li in re.finditer(r'<li[^>]*>\s*<a([^>]*)>([^<]+)</a>\s*</li>', scope):
        attrs, name = li.group(1), li.group(2).strip()
        if "text-muted" in attrs and "href" not in attrs:
            cur = name
            rows.append({"label": cur, "opts": []})
        elif "href" in attrs and cur:
            hm = re.search(r'href="([^"]*)"', attrs)
            if hm:
                rows[-1]["opts"].append((name, hm.group(1)))
    return rows


# 网站筛选行 label -> (TVBox 维度 key, 12段路由字段下标)
_SCREEN_LABEL_MAP = [
    ("类型", "class", 0),
    ("剧情", "cls", 3),
    ("地区", "area", 1),
    ("年份", "year", 11),
    ("语言", "lang", 4),
    ("字母", "letter", 5),
    ("排序", "by", 2),
]


def _opt_value(label, href):
    """从筛选选项 href 解出 12 段路由中对应字段值
    特例: 字母行 "0-9" 含 '-', 不能按段拆分, 用正则取 letter 段整体
    """
    try:
        body = href.split('/', 3)[-1].replace('.html', '')
        if label == "字母":
            m = re.match(r'^[^-]+-{5}(.+?)-{6}$', body)
            if m:
                return "letter", urllib.parse.unquote(m.group(1))
        f = body.split('-')
        for lb, key, idx in _SCREEN_LABEL_MAP:
            if lb == label:
                v = f[idx] if len(f) > idx else ""
                return key, urllib.parse.unquote(v)
    except Exception:
        pass
    return None, ""
_PLAY_CACHE = {}
# 末页零头缓存 {(urlkey): (ts, 零头数)}
_TAIL_CACHE = {}


class Spider(Spider):

    def getName(self):
        return "嘀嗒影视"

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
        self.log("init: site=%s" % self.site_url)

    def _fetch(self, url, timeout=20, headers=None):
        try:
            h = dict(self.headers)
            if headers:
                h.update(headers)
            rsp = self.fetch(url, headers=h, timeout=timeout)
            text = ""
            if hasattr(rsp, "text"):
                text = rsp.text or ""
            elif hasattr(rsp, "content"):
                text = rsp.content.decode("utf-8", "ignore")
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

    # -------- 卡片提取 --------
    def _extract_videos(self, html):
        videos = []
        seen = set()
        if not html:
            return videos
        for m in _RE_CARD.finditer(html):
            href, name, pic, inner = m.groups()
            if href in seen:
                continue
            seen.add(href)
            rm = ""
            mt = _RE_PIC_TEXT.search(inner)
            if mt:
                rm = self._clean(mt.group(1))
            videos.append({
                "vod_id": href,
                "vod_name": self._clean(name)[:100],
                "vod_pic": self._fix_url(pic),
                "vod_remarks": rm,
            })
        return videos

    def _cards_count(self, html):
        if not html:
            return 0
        return len(_RE_CARD.findall(html))

    # -------- 分页/总数(实时: 尾页 + 末页零头) --------
    def _get_pagecount(self, html):
        """pagecount 取"尾页"链接第9段; 兜底 "1/22" 角标"""
        pm = _RE_PAGE_NUM.search(html)
        if pm:
            return _pagecount_from_href(pm.group(1))
        pr = _RE_PAGE_RATIO.search(html)
        if pr:
            try:
                return int(pr.group(2))
            except Exception:
                return 1
        return 1

    def _tail_count(self, url_for_last):
        """末页零头(带缓存, 避免重复抓)"""
        now = int(time.time())
        if url_for_last in _TAIL_CACHE:
            ts, v = _TAIL_CACHE[url_for_last]
            if now - ts < 120:
                return v
        tail = self._cards_count(self._fetch(url_for_last, timeout=15))
        _TAIL_CACHE[url_for_last] = (now, tail)
        return tail

    def _page_total(self, html, url_for_last, current_cards):
        """total=(pagecount-1)*每页 + 末页零头, 全部实时现抓"""
        pagecount = self._get_pagecount(html)
        if pagecount <= 1:
            return current_cards, max(pagecount, 1)
        tail = self._tail_count(url_for_last)
        per = current_cards if current_cards else tail
        if per <= 0:
            per = tail
        total = (pagecount - 1) * per + tail
        return total, pagecount

    # ===================== 生命周期 =====================
    def _build_filters_live(self):
        """实时从网站 /type/{tid}.html 筛选区解析筛选维度
        网站改筛选(增删选项/调顺序)我们自动同步, 缓存600s
        """
        now = int(time.time())
        if _FILTERS_CACHE["data"] and now - _FILTERS_CACHE["ts"] < 600:
            return _FILTERS_CACHE["data"]
        result = {}
        for c in CLASSES:
            tid = c["type_id"]
            html = self._fetch("%s/type/%s.html" % (self.site_url, tid),
                               timeout=15)
            if not html:
                return None
            dims = []
            for row in _parse_screen_rows(html):
                label = row["label"]
                key, idx = None, None
                for lb, k, i in _SCREEN_LABEL_MAP:
                    if lb == label:
                        key, idx = k, i
                        break
                if key is None or not row["opts"]:
                    continue
                values = []
                for name, href in row["opts"]:
                    _, v = _opt_value(label, href)
                    values.append({"n": name, "v": v})
                dims.append({"key": key, "name": label, "value": values})
            if len(dims) < 3:
                return None  # 解析异常, 走内置兜底
            result[tid] = dims
        _FILTERS_CACHE["data"] = result
        _FILTERS_CACHE["ts"] = now
        self.log("filters: 实时同步完成(%d个分类)" % len(result))
        return result

    def homeContent(self, filter=False):
        fl = None
        try:
            fl = self._build_filters_live()
        except Exception:
            fl = None
        return {"class": CLASSES, "filters": fl or FILTERS}

    def homeVideoContent(self):
        html = self._fetch(self.site_url + "/")
        videos = self._extract_videos(html)
        return {"list": videos}

    def _build_show_url(self, tid, area="", by="", cls="", lang="",
                        letter="", pg=1, year=""):
        # 12段: [tid, area, by, class, lang, letter, '', '', page, '', '', year]
        f = [""] * 12
        f[0] = str(tid)
        f[1] = urllib.parse.quote(str(area)) if area else ""
        f[2] = str(by) if by else ""
        f[3] = urllib.parse.quote(str(cls)) if cls else ""
        f[4] = urllib.parse.quote(str(lang)) if lang else ""
        f[5] = str(letter) if letter else ""
        f[8] = str(pg)
        f[11] = str(year) if year else ""
        return "%s/show/%s.html" % (self.site_url, "-".join(f))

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
                extend.pop(k, None)

        tid = str(tid)
        # "类型"维度 -> 子tid; "剧情"维度 -> 主tid+文本class
        real_tid = tid
        cls = ""
        sub = extend.get("class", "")
        if sub and sub != tid:
            real_tid = str(sub)
        else:
            cls = extend.get("cls", "")

        url = self._build_show_url(
            real_tid,
            area=extend.get("area", ""),
            by=extend.get("by", ""),
            cls=cls,
            lang=extend.get("lang", ""),
            letter=extend.get("letter", ""),
            pg=page,
            year=extend.get("year", ""),
        )
        self.log("category: %s" % url)
        html = self._fetch(url)
        videos = self._extract_videos(html)
        self.log("  cards=%d" % len(videos))

        # pagecount 与末页URL: 直接用网站"尾页"链接(超出页码会404)
        pagecount = self._get_pagecount(html)
        tail_href = ""
        pm = _RE_PAGE_NUM.search(html)
        if pm:
            tail_href = pm.group(1)
        total = len(videos)
        if pagecount > 1 and tail_href:
            tail = self._tail_count(self._fix_url(tail_href))
            per = len(videos) if len(videos) else tail
            total = (pagecount - 1) * per + tail

        return {
            "list": videos, "page": page, "pagecount": max(pagecount, 1),
            "limit": len(videos) or 48, "total": total,
        }

    def searchContent(self, key, quick, pg="1"):
        return self.searchContentPage(key, quick, pg)

    def searchContentPage(self, key, quick, pg="1"):
        page = int(pg) if pg else 1
        wd = urllib.parse.quote(str(key))
        # 搜索是14段路由: /search/{1}-{wd}-...-{page@pos11}---.html (与网站分页链接一致)
        f = [""] * 14
        f[0] = "1"
        f[1] = wd
        f[10] = str(page)
        url = "%s/search/%s.html" % (self.site_url, "-".join(f))
        self.log("search: %s" % url)
        html = self._fetch(url)
        videos = self._extract_videos(html)
        pagecount = self._get_pagecount(html)
        total = len(videos)
        if pagecount > 1:
            tail_href = ""
            pm = _RE_PAGE_NUM.search(html)
            if pm:
                tail_href = pm.group(1)
            if tail_href:
                tail = self._tail_count(self._fix_url(tail_href))
                per = len(videos) or tail
                total = (pagecount - 1) * per + tail
            else:
                per = len(videos) or 36
                total = pagecount * per
        return {
            "list": videos, "page": page, "pagecount": max(pagecount, 1),
            "limit": len(videos) or 36, "total": total,
        }

    def detailContent(self, ids):
        if not ids:
            return {"list": []}
        vod_id = str(ids[0])
        url = vod_id if vod_id.startswith("http") else self._fix_url(vod_id)
        self.log("detail: %s" % url)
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
                name = self._clean(m.group(1).split("_")[0])
        name = re.sub(r"\s*\(\d{4}\)\s*$", "", name).strip() or vod_id

        # 封面
        pic = ""
        m = re.search(
            r'myui-content__thumb[\s\S]{0,300}?data-original="([^"]+)"', html)
        if m:
            pic = self._fix_url(m.group(1))

        # 评分
        score = ""
        sm = _RE_SCORE.search(html)
        if sm:
            score = sm.group(1)

        # 元信息: 分类/地区/语言/年份/又名/总集数
        vod_type = vod_area = vod_lang = vod_year = vod_alias = ""
        ep_total = 0
        for mm in _RE_META_ITEM.finditer(html):
            label = self._clean(mm.group(1))
            val = self._clean(mm.group(2) or mm.group(3) or "")
            if label == "分类":
                vod_type = val
            elif label == "地区":
                vod_area = val
            elif label == "语言":
                vod_lang = val
            elif label == "年份":
                vod_year = val
            elif label == "又名":
                vod_alias = val
            elif label == "集数":
                em = _RE_EPISODE_TOTAL.search(val)
                if em:
                    try:
                        ep_total = int(em.group(1))
                    except Exception:
                        ep_total = 0

        # 主演/导演
        actor = ""
        am = _RE_ACTOR_BLOCK.search(html)
        if am:
            actor = ", ".join(
                t.strip() for t in _RE_A_IN.findall(am.group(1)) if t.strip())
        director = ""
        dm = _RE_DIRECTOR_BLOCK.search(html)
        if dm:
            director = ", ".join(
                t.strip() for t in _RE_A_IN.findall(dm.group(1)) if t.strip())

        # 简介(正文完整版, meta 仅兜底)
        content = ""
        im = _RE_INTRO.search(html)
        if im:
            content = self._clean(im.group(1))
        if not content:
            md = _RE_META_DESC.search(html)
            if md:
                content = self._clean(md.group(1))
        if content:
            # 网站为连贯段落: 压掉标签残留的多余空白行
            content = re.sub(r"\s*\n\s*", "\n", content)
            content = re.sub(r"^\s*[，,]\s*$", "", content, flags=re.M)
            content = re.sub(r"\n{2,}", "\n", content)
            content = re.sub(r"[ \t]{2,}", " ", content).strip()
        content = (INTRO_PREFIX + "\n" + content) if content else INTRO_PREFIX

        # 线路: 与网站 tab 顺序完全一致 (nav-tabs -> #playlistN div)
        tabs = []
        tm = re.search(
            r'<ul class="nav nav-tabs[^"]*">([\s\S]*?)</ul>', html)
        if tm:
            for am2 in re.finditer(
                    r'<a href="#(playlist\d+)"[^>]*>([^<]+)</a>', tm.group(1)):
                tabs.append((am2.group(1), self._clean(am2.group(2))))
        panes = {}
        for pm2 in re.finditer(
                r'<div id="(playlist\d+)"[^>]*>([\s\S]*?)(?=<div id="playlist\d+"|</div>\s*</div>\s*<!--|\Z)',
                html):
            panes[pm2.group(1)] = pm2.group(2)
        if not tabs:
            # 无 tab 时直接按 div 顺序
            tabs = [("playlist%d" % i, "线路%d" % (i + 1))
                    for i in range(len(panes))]

        play_from = []
        play_url = []
        last_ep_no = 0
        for pid, label in tabs:
            seg = panes.get(pid, "")
            if not seg:
                continue
            eps, seen = [], set()
            for em in re.finditer(
                    r'<a class="btn btn-default" href="(/play/[^"]+)"[^>]*>([^<]+)</a>',
                    seg):
                href, ep_name = em.group(1), self._clean(em.group(2))
                if href in seen:
                    continue
                seen.add(href)
                eps.append("%s$%s" % (ep_name or "正片", self._fix_url(href)))
                # 集数只认 "第N集" 或纯数字(排除 1080P/合集 等)
                nm = re.match(r"^(?:第(\d+)集|(\d+))$", ep_name or "")
                if nm:
                    try:
                        last_ep_no = max(
                            last_ep_no, int(nm.group(1) or nm.group(2)))
                    except Exception:
                        pass
            if eps:
                play_from.append(label or "默认线路")
                play_url.append("#".join(eps))

        if not play_from:
            return {"list": []}

        # 副标题/角标: 优先"更新至第N集", 其次"共N集", 单集=正片
        remark = ""
        if last_ep_no > 1:
            remark = "更新至第%d集" % last_ep_no
        elif ep_total > 0:
            remark = "共%d集" % ep_total
        elif play_url and play_url[0].count("#") == 0:
            remark = "正片"
        # 副标题: 又名 -> 角标(更新至第N集/共N集/正片) -> 地区·年份·类型组合
        vod_sub = vod_alias or remark
        if not vod_sub:
            parts = [x for x in (vod_area, vod_year, vod_type) if x]
            vod_sub = " · ".join(parts)

        vod = {
            "vod_id": vod_id,
            "vod_name": name,
            "vod_pic": pic,
            "vod_content": content,
            "vod_actor": actor,
            "vod_director": director,
            "vod_score": score,
            "vod_year": vod_year,
            "vod_area": vod_area,
            "vod_type": vod_type,
            "vod_lang": vod_lang,
            "vod_alias": vod_alias,
            "vod_class": vod_type,
            "vod_sub": vod_sub,
            "vod_remarks": remark or vod_alias,
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url),
        }
        return {"list": [vod]}

    # -------- 播放 --------
    def playerContent(self, flag, id, vipFlags):
        play_page = id if id.startswith("http") else self._fix_url(id)
        self.log("player: %s" % play_page)

        now = int(time.time())
        if play_page in _PLAY_CACHE:
            ts, res = _PLAY_CACHE[play_page]
            if now - ts < 600:
                return res

        html = self._fetch(play_page)
        res = None
        if html:
            pm = _RE_PLAYER_AA.search(html)
            if pm:
                try:
                    data = json.loads(pm.group(1))
                except Exception:
                    data = {}
                raw_url = str(data.get("url", "") or "")
                encrypt = str(data.get("encrypt", "0"))

                if encrypt == "2":
                    try:
                        import base64
                        raw_url = urllib.parse.unescape(
                            base64.b64decode(raw_url).decode("utf-8", "ignore"))
                    except Exception:
                        pass
                elif encrypt == "1":
                    try:
                        raw_url = urllib.parse.unescape(raw_url)
                    except Exception:
                        pass

                # 网盘直链(夸克/百度): 网站也只是给出链接, 交嗅探
                if raw_url.startswith("http") and ".m3u8" not in raw_url \
                        and ".mp4" not in raw_url:
                    self.log("  网盘线路: %s" % raw_url[:80])
                    res = {"parse": 1, "playUrl": "", "url": raw_url,
                           "header": {"User-Agent": UA}}
                elif raw_url.startswith("http"):
                    res = {"parse": 0, "playUrl": "", "url": raw_url,
                           "header": self._play_header()}
                elif raw_url:
                    # encrypt=3: hex 密文 -> artplayer 页 -> smartplay API
                    real = self._smartplay_resolve(raw_url)
                    if real:
                        res = {"parse": 0, "playUrl": "", "url": real,
                               "header": self._play_header()}

        if res is None:
            res = {"parse": 1, "playUrl": "", "url": play_page,
                   "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}

        _PLAY_CACHE[play_page] = (now, res)
        return res

    def _play_header(self):
        return {"User-Agent": UA, "Referer": self.site_url + "/"}

    def _smartplay_resolve(self, hex_url):
        """复刻网站播放链路:
        art 页 (?url=hex) -> playPageUrl + timestamp
        -> POST smartplay {vkey, code=seed, t, signature=md5(t)}
        -> 响应 {code:200, url:<AES密文>} -> AES-128-CBC 解密 -> 视频直链
        API 间歇 502(网站自己也会挂), 重试 4 轮
        """
        try:
            art_url = "%s/static/player/artplayer/?url=%s" % (
                self.site_url, urllib.parse.quote(hex_url, safe=""))
            art_html = self._fetch(art_url, timeout=20)
            if not art_html:
                return ""
            vm = _RE_PLAYPAGE_URL.search(art_html)
            if not vm:
                self.log("  art 页无 playPageUrl")
                return ""
            vkey = vm.group(1)
            sm = _RE_SEED.search(art_html)
            seed = sm.group(1) if sm else ""
            tm = _RE_TS.search(art_html)
            ts_page = tm.group(1) if tm else ""

            raw = ""
            for attempt in range(4):
                t = int(time.time())
                body = {
                    "vkey": vkey,
                    "code": seed,
                    "t": t,
                    "signature": hashlib.md5(str(t).encode()).hexdigest(),
                }
                headers = {
                    "User-Agent": UA,
                    "Content-Type": "application/json",
                    "Referer": self.site_url + "/",
                    "Origin": self.site_url,
                }
                try:
                    rsp = self.fetch(SMART_API, headers=headers,
                                     data=json.dumps(body).encode("utf-8"),
                                     timeout=20)
                    if hasattr(rsp, "text"):
                        raw = rsp.text or ""
                except TypeError:
                    rsp = self._sess.post(SMART_API, headers=headers,
                                          data=json.dumps(body), timeout=20)
                    raw = rsp.text or ""
                except Exception as e:
                    self.log("  smartplay POST fail: %s" % e)
                    raw = ""
                if raw and not raw.startswith("<"):
                    break
                self.log("  smartplay 第%d次 502/异常, 3s 后重试" % (attempt + 1))
                time.sleep(3)

            if not raw or raw.startswith("<"):
                self.log("  smartplay 多次重试仍失败(网站此时同样播不了)")
                return ""
            self.log("  smartplay resp %d bytes" % len(raw))

            real = self._extract_stream_url(raw)
            if real:
                return self._resolve_master(real)
            # 响应为 {"code":200,"url":"<AES密文>"} -> AES 解密出直链
            real = self._decrypt_smartplay(raw, ts_page)
            if real:
                return real
            return ""
        except Exception as e:
            self.log("  smartplay ERR: %s" % e)
            return ""

    def _decrypt_smartplay(self, resp_text, ts_page):
        """AES-128-CBC/PKCS7 解密 smartplay 响应密文:
        key = md5(页面timestamp + _SMART_X)[16:] 的 ASCII 字节
        iv  = md5(页面timestamp + _SMART_X)[:16] 的 ASCII 字节
        明文为视频直链(mp4/m3u8, 与网站 artplayer 播放器完全一致)
        """
        if not _AES:
            self.log("  无 AES 库, 跳过密文解密")
            return ""
        try:
            data = json.loads(resp_text)
            ct = str(data.get("url", "") or "")
            if not ct or ct.startswith("http"):
                return ct if ct.startswith("http") else ""
            if not ts_page:
                return ""
            h = hashlib.md5((ts_page + _SMART_X).encode()).hexdigest()
            cipher = _AES.new(h[16:].encode("utf-8"), _AES.MODE_CBC,
                              h[:16].encode("utf-8"))
            import base64 as _b64
            pt = cipher.decrypt(_b64.b64decode(ct))
            pad = pt[-1]
            if 1 <= pad <= 16 and pt[-pad:] == bytes([pad]) * pad:
                pt = pt[:-pad]
            plain = pt.decode("utf-8", "ignore").strip()
            self.log("  AES 解密: %s" % plain[:90])
            if plain.startswith("http"):
                return plain
            # 明文非 http 时按直链提取兜底
            return self._extract_stream_url(plain)
        except Exception as e:
            self.log("  AES 解密失败: %s" % e)
            return ""

    def _extract_stream_url(self, text):
        """从响应中稳健提取 m3u8/mp4 直链(JSON 递归 + 正则兜底)"""
        if not text:
            return ""
        pat = re.compile(r'https?://[^\s"\'<>\\]+?\.(?:m3u8|mp4)(?:\?[^\s"\'<>\\]*)?')
        m = pat.search(text)
        if m:
            return m.group(0)
        try:
            data = json.loads(text)
        except Exception:
            return ""

        def walk(o, depth=0):
            if depth > 6:
                return ""
            if isinstance(o, str):
                mm = pat.search(o)
                if mm:
                    return mm.group(0)
                return ""
            if isinstance(o, dict):
                for v in o.values():
                    r = walk(v, depth + 1)
                    if r:
                        return r
                return ""
            if isinstance(o, list):
                for v in o:
                    r = walk(v, depth + 1)
                    if r:
                        return r
                return ""
            return ""
        return walk(data)

    def _resolve_master(self, url):
        """master m3u8 -> 解析第一个子流(与网站 hls.js 行为一致)"""
        if not url or ".m3u8" not in url.lower():
            return url
        try:
            txt = self._fetch(url, timeout=15, headers={
                "User-Agent": UA, "Referer": self.site_url + "/"})
            if "#EXT-X-STREAM-INF" in txt:
                lines = [ln.strip() for ln in txt.split("\n") if ln.strip()]
                for i, ln in enumerate(lines):
                    if ln.startswith("#EXT-X-STREAM-INF") and i + 1 < len(lines):
                        sub = lines[i + 1]
                        if sub.startswith("#"):
                            continue
                        return self._fix_url_of_stream(url, sub)
        except Exception as e:
            self.log("  master resolve fail: %s" % e)
        return url

    def _fix_url_of_stream(self, base_url, sub):
        if sub.startswith("http"):
            return sub
        if sub.startswith("//"):
            return "https:" + sub
        if sub.startswith("/"):
            p = urllib.parse.urlparse(base_url)
            return "%s://%s%s" % (p.scheme, p.netloc, sub)
        return urllib.parse.urljoin(base_url, sub)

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
            rsp = self.fetch(url, headers={"User-Agent": UA}, timeout=15)
            content = rsp.content
            ctype = rsp.headers.get("Content-Type", "image/jpeg")
            if not ctype.startswith("image/"):
                ctype = "image/jpeg"
            return [200, ctype, content, ""]
        except Exception:
            return [200, "image/jpeg", b"", ""]

    def isVideoFormat(self, url):
        return ".m3u8" in url or ".mp4" in url

    def manualVideoCheck(self):
        return False

    def destroy(self):
        pass

    def close(self):
        self.destroy()
