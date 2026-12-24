# coding=utf-8
"""
看看鸭 kankanya.me | TVBox Python 爬虫 
站点形态: mxprocms / mx001 主题, HTML 直出 + 人机验证 JS 盾(robot.php) + kkyplayer 加密播放 API。

反爬盾(已实证):
  裸 GET 返回「人机验证」页, 页内 encrypt() 使用 staticchars(62 字符):
    每字符在 staticchars 中则换成 staticchars[(idx+3)%62], 前后各插一个随机 staticchar, 最后 base64;
    POST https://www.kankanya.me/robot.php 表单 value=encrypt(完整请求url)&token=encrypt(页面token),
    同 Session 等约 1.2s 再 GET 原 URL 即 200。脚本动态读取页面 staticchars/token, 不写死 token。

分类(对齐站点顶部导航原序, 共四类; 今日更新/热榜为栏目页, 不入点播分类墙):
  电影 dianying / 剧集 juji / 综艺 zongyi / 动漫 dongman。

路由(12 段连字符槽位):
  首页     /
  分类/筛选 /show/<slug>-<area>-<sort>-<class>-<lang>-<letter>---<page>---<year>.html
            12 段: 0 slug / 1 地区 / 2 排序 / 3 剧情类型 / 4 语言 /
                  5 字母 / 6-7 空 / 8 页码 / 9-10 空 / 11 年份
  搜索     /search/<kw>----------<page>---.html
            14 段: 0 关键词 / 10 页码 (首/末其余空; 站点热门搜索链接实证)
  详情     /detail/<slug>.html
  播放     /play/<slug>-<sid>-<nid>.html

筛选面板(四分类均在库页实测, 顺序与选项文字逐字对齐站点):
  剧情(class seg3) -> 地区(area seg1) -> 语言(lang seg4) -> 年份(year seg11)
  -> 字母(letter seg5; 首项「字母」value="", 「0-9」value="0-9」) -> 排序(sort seg2)。
  站点「恐怖」在电影剧情中出现两次, 面板原样保留; 地区/语言等首项为「全部」;
  某些组合站点真实返回 0 卡(如电影大陆/香港、剧集内地、综艺内地、动漫国产), 实时透传不补假数据。

卡片:
  海报墙(首页/库页/筛选页) <a class="module-poster-item module-item" href="/detail/.." title="片名">
    note=.module-item-note 备注, img[data-original] 封面, 片名 .module-poster-item-title。
  搜索页 <div class="module-card-item module-item">:
    内 a.module-card-item-poster[href], 片名 .module-card-item-title strong,
    第二 .module-info-item-content 主演串 -> 副标题, .module-item-note 备注。
  首页 80 个海报锚点按 href 去重后 65 卡, DOM 原序输出。

详情:
  h1 片名; 封面 .module-info-poster img[data-original] 兜底 og:image/default;
  tag 链: 第1个=年份, 第2个=地区, 第3个=题材标签多个(<a> 以 / 分隔) -> vod_class 逗号拼接;
  info-item 标签↔内容: 导演/编剧/主演/上映/片长/更新/集数/豆瓣;
    a 链文本按逗号+空格拼接; 导演/主演去重, 编剧/上映/片长/更新/集数/豆瓣无独立 TVBox 键,
    原样保留入 vod_subtitle(以 · 分隔); 备注 vod_remarks=集数 否则 片长;
  简介 .module-info-introduction-content 去标签原文, 前缀固定注入, 空简介只回前缀。

线路:
  tab .module-tab-item.tab-item[data-dropdown-value] 名顺序 ↔ .module-list.sort-list.tab-list.his-tab-list
  panel DOM 顺序一一配对(panel id 站方全重复 panel1, 不能按 id 取); 盒内
  a.module-play-list-link href=/play/<vid>-<sid>-<nid>.html span 选集名; 保持 DOM 原序去重;
  站方线路顺序原样不重排不删减。

播放链(已用真实多线路 + 两种 urlmode 实证):
  1) 播放页内嵌 player_aaaa = {encrypt:0, url:<kkyplayer vid token>, sid, nid, ...}
  2) POST https://www.kankanya.me/kkyplayer/api.php 表单 vid=<player_aaaa.url 原样>,
     Referer=播放页 (必须 iframe 同源来源, 顶层直接打开反代 404; 这里直接请求同源 API),
     返回 data={url, type, player, urlmode, unique, poster}
  3) urlmode=1 -> Decode1 (base64 -> md5('test') 循环异或 -> 再 base64 解码得到 A/B/base64密文,
       按 A/B 映射表还原字母); urlmode=2 -> Decode2 (base64 后取索引 1,4,7.. 步长3, 字符在
       staticchars 中则替换为 (idx+59)%62, 否则原样)。两种模式解出同一 mp4/m3u8 直链, 中文保留 UTF-8。
  4) parse:0 直接返回; 直链 header 只带完整 Chrome UA(不可带 Referer: ffzy/zshtys 等带站内
     Referer 会 503, 仅 UA 实测 200; 部分 CDN 返回二进制流即可播)。m3u8 原样交出由壳播放器解析。
  5) 任何异常/API失败 -> parse:1 回播放页交壳子嗅探, 永不把异常抛给 Java 侧。

数量实时:
  分类页每页 40 卡; 每次 categoryContent 实时抓当前页 + 尾页(尾页锚 title="尾页"),
  total = (尾页-1)*40 + 尾页卡数, pagecount=尾页; 无分页单页 total=当页卡数; 0 卡 total=0。
  搜索页每页 16 卡, 同法实时算尾页/总数; 搜索频繁会出「系统提示」限流页 -> 退避重试。
  不缓存页面/总数, 网站更新即同步。

多域名自动优选:
  候选域名 6 个: www.kankanya.pro[推荐] / .fun / .me / .tv / .la / .art;
  首次请求前并发探测各域名首页(含人机验证页也算可达), 选延迟最低的可用域名;
  站点请求超时/5xx/连续挑战失败时自动切换下一可用域名并重建 Session(盾 Cookie 按域名隔离);
  每 300s 重新优选; 也可在 extend JSON 传 "host" 或 "hosts":[...] 手动指定优先域名。

脚本文件名: spider_kankanya.py (交付 api 链接须含 .py 后缀, 满足壳子 isPy 判定)。
"""
import re
import sys
import json
import time
import base64
import random
import hashlib
import urllib.parse
import html as _html

sys.path.append('..')

try:
    from base.spider import Spider as _BaseSpider
except ImportError:
    try:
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
                    print("[kankanya]", *a)
                except Exception:
                    pass

        Spider = _BaseSpider
    except Exception:
        class _BaseSpider:
            def fetch(self, *a, **kw):
                return None

            def log(self, *a, **kw):
                pass

        Spider = _BaseSpider


HOST = "https://www.kankanya.me"
HOSTS = [
    "https://www.kankanya.pro",   # 推荐
    "https://www.kankanya.fun",
    "https://www.kankanya.me",
    "https://www.kankanya.tv",
    "https://www.kankanya.la",
    "https://www.kankanya.art",
]
_HOST_TTL = 300.0
NAME = "看看鸭"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")
DEFAULT_PIC = HOST + "/mxtheme/images/load.gif"

INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"

# ===================== 分类（对齐站点顶部导航原序） =====================
CLASSES = [
    {"type_id": "dianying", "type_name": "电影"},
    {"type_id": "juji", "type_name": "剧集"},
    {"type_id": "zongyi", "type_name": "综艺"},
    {"type_id": "dongman", "type_name": "动漫"},
]

LETTERS = ["A", "B", "C", "D", "E", "F", "G", "H", "I", "J", "K", "L", "M",
           "N", "O", "P", "Q", "R", "S", "T", "U", "V", "W", "X", "Y", "Z", "0-9"]
YEARS_2010 = [str(y) for y in range(2026, 2009, -1)]
YEARS_2004 = [str(y) for y in range(2026, 2003, -1)]
YEARS_JUJI = ["2026", "2025", "2024", "2023", "2022", "2021", "2020", "2019", "2018",
              "2017", "2016", "2015", "2014", "2013", "2012", "2011", "2010", "2009",
              "2008", "2006", "2005", "2004"]
_SORTS = [
    {"n": "时间排序", "v": "time"},
    {"n": "人气排序", "v": "hits"},
    {"n": "评分排序", "v": "score"},
]

# 逐分类筛选面板（2026-12-23 站点库页实测; 顺序/重复项原样; 首项由 _build_filters 补）
_FILTER_TABLE = {
    "dianying": {
        "class": ["喜剧", "爱情", "恐怖", "动作", "科幻", "剧情", "战争", "警匪",
                  "犯罪", "动画", "奇幻", "武侠", "冒险", "枪战", "恐怖", "悬疑",
                  "惊悚", "经典", "青春", "文艺", "微电影", "古装", "历史", "运动",
                  "农村", "儿童", "网络电影"],
        "area": ["大陆", "香港", "台湾", "美国", "法国", "英国", "日本", "韩国",
                 "德国", "泰国", "印度", "意大利", "西班牙", "加拿大", "其他"],
        "lang": ["国语", "英语", "粤语", "闽南语", "韩语", "日语", "法语", "德语", "其它"],
        "year": YEARS_2010,
    },
    "juji": {
        "class": ["古装", "战争", "青春偶像", "喜剧", "家庭", "犯罪", "动作", "奇幻",
                  "剧情", "历史", "经典", "乡村", "情景", "商战", "网剧", "其他"],
        "area": ["内地", "韩国", "香港", "台湾", "日本", "美国", "泰国", "英国",
                 "新加坡", "其他"],
        "lang": ["国语", "英语", "粤语", "闽南语", "韩语", "日语", "其它"],
        "year": YEARS_JUJI,
    },
    "zongyi": {
        "class": ["选秀", "情感", "访谈", "播报", "旅游", "音乐", "美食", "纪实",
                  "曲艺", "生活", "游戏互动", "财经", "求职"],
        "area": ["内地", "港台", "日韩", "欧美"],
        "lang": ["国语", "英语", "粤语", "闽南语", "韩语", "日语", "其它"],
        "year": YEARS_2004,
    },
    "dongman": {
        "class": ["情感", "科幻", "热血", "推理", "搞笑", "冒险", "萝莉", "校园",
                  "动作", "机战", "运动", "战争", "少年", "少女", "社会", "原创",
                  "亲子", "益智", "励志", "其他"],
        "area": ["国产", "日本", "欧美", "其他"],
        "lang": ["国语", "英语", "粤语", "闽南语", "韩语", "日语", "其它"],
        "year": YEARS_2004,
    },
}


def _opts_all(values, first_name="全部"):
    out = [{"n": first_name, "v": ""}]
    for v in values:
        out.append({"n": v, "v": v})
    return out


def _build_filters():
    filters = {}
    for c in CLASSES:
        tid = c["type_id"]
        tab = _FILTER_TABLE[tid]
        filters[tid] = [
            {"key": "class", "name": "剧情", "value": _opts_all(tab["class"])},
            {"key": "area", "name": "地区", "value": _opts_all(tab["area"])},
            {"key": "lang", "name": "语言", "value": _opts_all(tab["lang"])},
            {"key": "year", "name": "年份", "value": _opts_all(tab["year"])},
            {"key": "letter", "name": "字母", "value": _opts_all(LETTERS, "字母")},
            {"key": "sort", "name": "排序", "value": [dict(x) for x in _SORTS]},
        ]
    return filters


FILTERS = _build_filters()

SHOW_LIMIT = 40
SEARCH_LIMIT = 16

STATIC_CHARS_FALLBACK = "PXhw7UT1B0a9kQDKZsjIASmOezxYG4CHo5Jyfg2b8FLpEvRr3WtVnlqMidu6cN"

# ===================== 正则 =====================
_RE_POSTER_A = re.compile(
    r'<a\b([^>]*\bclass="[^"]*\bmodule-poster-item\b[^"]*"[^>]*)>([\s\S]*?)</a>', re.I)
_RE_POSTER_TITLE = re.compile(
    r'<div[^>]*class="[^"]*module-poster-item-title[^"]*"[^>]*>([\s\S]*?)</div>', re.I)
_RE_ATTR_TITLE = re.compile(r'\btitle="([^"]*)"', re.I)
_RE_IMG_PIC = re.compile(r'<img\b[^>]*?(?:data-original|data-src)="([^"]*)"', re.I)
_RE_IMG_PIC_FALLBACK = re.compile(r'<img\b[^>]*?\bsrc="([^"]*)"', re.I)
_RE_NOTE = re.compile(
    r'<div[^>]*class="[^"]*module-item-note[^"]*"[^>]*>([\s\S]*?)</div>', re.I)
_RE_DETAIL_HREF = re.compile(r'href="([^"]*?/detail/[^"]+\.html)"', re.I)
_RE_ANY_HREF = re.compile(r'\bhref="([^"]+)"', re.I)

_RE_CARD_START = re.compile(r'<div\b[^>]*class="module-card-item module-item"[^>]*>', re.I)
_RE_CARD_TITLE = re.compile(
    r'<div[^>]*class="[^"]*module-card-item-title[^"]*"[^>]*>[\s\S]*?<strong[^>]*>([\s\S]*?)</strong>', re.I)
_RE_CARD_INFO = re.compile(
    r'<div[^>]*class="[^"]*module-info-item-content[^"]*"[^>]*>([\s\S]*?)</div>', re.I)

_RE_H1 = re.compile(r'<h1[^>]*>([\s\S]*?)</h1>', re.I)
_RE_TITLE = re.compile(r"<title[^>]*>([\s\S]*?)</title>", re.I)
_RE_DETAIL_PIC = re.compile(
    r'<div[^>]*class="[^"]*module-info-poster[^"]*"[^>]*>[\s\S]*?<img\b[^>]*?(?:data-original|data-src)="([^"]*)"', re.I)
_RE_OG_IMG = re.compile(
    r'<meta[^>]*property=["\']og:image["\'][^>]*content=["\']([^"\']*)', re.I)
_RE_TAG_BLOCK = re.compile(
    r'<div[^>]*class="module-info-tag"[^>]*>([\s\S]*?)<div[^>]*class="module-mobile-play"', re.I)
_RE_TAG_BLOCK_FB = re.compile(
    r'<div[^>]*class="module-info-tag"[^>]*>([\s\S]*?)<div[^>]*class="module-info-content"', re.I)
_RE_TAG_LINK = re.compile(
    r'<div[^>]*class="module-info-tag-link"[^>]*>([\s\S]*?)</div>', re.I)
_RE_A_TEXT = re.compile(r'<a\b[^>]*>([\s\S]*?)</a>', re.I)
_RE_INFO_ITEM = re.compile(
    r'<div[^>]*class="module-info-item"[^>]*>\s*'
    r'<span[^>]*class="module-info-item-title"[^>]*>([^<]+)</span>([\s\S]*?)</div>', re.I)
_RE_INTRO = re.compile(
    r'<div[^>]*class="module-info-introduction-content"[^>]*>([\s\S]*?)</div>', re.I)

_RE_TAB = re.compile(
    r'<[a-zA-Z]+[^>]*class="module-tab-item tab-item[^"]*"[^>]*data-dropdown-value="([^"]+)"', re.I)
_RE_TAB_FB = re.compile(
    r'<[a-zA-Z]+[^>]*data-dropdown-value="([^"]+)"[^>]*class="module-tab-item tab-item[^"]*"', re.I)
_RE_PANEL = re.compile(
    r'<div[^>]*class="module-list sort-list tab-list his-tab-list[^"]*"[^>]*>', re.I)
_RE_PANEL_FB = re.compile(
    r'<div[^>]*class="module-list sort-list tab-list[^"]*"[^>]*>', re.I)
_RE_PLAY_A = re.compile(
    r'<a\b([^>]*class="[^"]*\bmodule-play-list-link\b[^"]*"[^>]*)>([\s\S]*?)</a>', re.I)
_RE_SPAN = re.compile(r'<span[^>]*>([\s\S]*?)</span>', re.I)

_RE_PLAYER = re.compile(r'player_aaaa\s*=\s*(\{)', re.I)
_RE_CHALLENGE_TOKEN = re.compile(
    r'\btoken\s*=\s*encrypt\(\s*["\']([^"\']+)["\']\s*\)', re.I)
_RE_STATIC_CHARS = re.compile(r'\bstaticchars\s*=\s*["\']([^"\']+)["\']', re.I)
_RE_PAGE_LAST = re.compile(r'title="尾页"', re.I)
_RE_PAGE_NUM = re.compile(r'-(\d+)---(?:\d{4})?\.html(?:[?#].*)?$', re.I)

# ===================== 纯函数 =====================
def _pad_b64(s):
    s = str(s or "")
    return s + "=" * ((4 - len(s) % 4) % 4)


def _decode2(s):
    """urlmode=2: base64 原始字节 -> 取索引 1,4,7.. -> 在 staticchars 则 (idx+0x3b)%62 -> UTF-8。"""
    raw = base64.b64decode(_pad_b64(s))
    out = bytearray()
    i = 1
    n = len(raw)
    static = STATIC_CHARS_FALLBACK
    while i < n:
        ch = chr(raw[i])
        idx = static.find(ch)
        if idx == -1:
            out.extend(ch.encode('latin-1'))
        else:
            out.extend(static[(idx + 0x3b) % 0x3e].encode('latin-1'))
        i += 3
    try:
        return out.decode('utf-8')
    except Exception:
        return out.decode('latin-1', 'ignore')


def _custom_str_decode(s):
    """Decode1 第一步: base64解码 -> 与 md5('test') 循环异或 -> 异或结果再 base64 解码。"""
    raw = base64.b64decode(_pad_b64(s)).decode('latin-1')
    key = hashlib.md5(b'test').hexdigest()
    out = ''
    for i, ch in enumerate(raw):
        out += chr(ord(ch) ^ ord(key[i % len(key)]))
    try:
        return base64.b64decode(out.encode('latin-1')).decode('latin-1')
    except Exception:
        return ''


def _decode1(s):
    """urlmode=1: A/B 映射表 + base64 密文还原 URL (保留 UTF-8 中文路径)。"""
    cs = _custom_str_decode(s)
    if not cs:
        return ''
    parts = cs.split('/', 2)
    if len(parts) < 3:
        return ''
    try:
        A = json.loads(base64.b64decode(_pad_b64(parts[0])).decode('utf-8'))
        B = json.loads(base64.b64decode(_pad_b64(parts[1])).decode('utf-8'))
    except Exception:
        return ''
    try:
        enc = base64.b64decode(_pad_b64(parts[2])).decode('utf-8', 'ignore')
    except Exception:
        return ''
    out = []
    for ch in enc:
        if ch in A:
            try:
                out.append(A[B.index(ch)])
                continue
            except Exception:
                pass
        out.append(ch)
    return ''.join(out)


def _decode_media_url(enc_url, mode):
    enc_url = str(enc_url or '')
    if not enc_url:
        return ''
    if enc_url.startswith('http://') or enc_url.startswith('https://'):
        return enc_url
    mode = str(mode or '')
    candidates = []
    if mode == '1':
        candidates = [_decode1, _decode2]
    elif mode == '2':
        candidates = [_decode2, _decode1]
    else:
        candidates = [_decode1, _decode2]
    for fn in candidates:
        try:
            out = fn(enc_url)
            if out and (out.startswith('http://') or out.startswith('https://')):
                return out
        except Exception:
            pass
    return ''


def _clean(s):
    if s is None:
        return ''
    s = str(s)
    s = re.sub(r'<br\s*/?>', '\n', s, flags=re.I)
    s = re.sub(r'<[^>]+>', '', s)
    try:
        s = _html.unescape(s)
    except Exception:
        s = (s.replace('&nbsp;', ' ').replace('&amp;', '&').replace('&quot;', '"')
             .replace('&#39;', "'").replace('&lt;', '<').replace('&gt;', '>'))
    s = s.replace('\xa0', ' ')
    s = re.sub(r'[ \t\r\f\v]+', ' ', s)
    s = re.sub(r'\n\s*\n+', '\n', s)
    return s.strip()


def _clean_intro(s):
    s = str(s or '')
    s = re.sub(r'<!--[\s\S]*?-->', '', s)
    s = re.sub(r'<(script|style)\b[^>]*>[\s\S]*?</\1\s*>', '', s, flags=re.I)
    s = re.sub(r'<br\s*/?>', '\n', s, flags=re.I)
    s = re.sub(r'</p\s*>\s*<p\b[^>]*>', '\n', s, flags=re.I)
    s = re.sub(r'<[^>]+>', '', s)
    try:
        s = _html.unescape(s)
    except Exception:
        pass
    s = s.replace('\xa0', ' ').replace('\u3000', ' ')
    s = re.sub(r'[ \t\r\f\v]+', ' ', s)
    s = re.sub(r' *\n *', '\n', s)
    s = re.sub(r'\n{3,}', '\n\n', s)
    return s.strip()


def _join_names(v):
    try:
        parts = [x.strip() for x in re.split(r'[，,/、;；]+', str(v or '')) if x.strip()]
        out = []
        for p in parts:
            if p not in out:
                out.append(p)
        return ', '.join(out)
    except Exception:
        return ''


class Spider(_BaseSpider):

    def getName(self):
        return NAME

    # ---------------- 生命周期 ----------------
    def init(self, extend=""):
        try:
            self.extend = json.loads(extend) if extend else {}
        except Exception:
            self.extend = {}
        self._kk_hosts = self._init_hosts()
        self.site_url = self._kk_hosts[0]
        self._kk_host_order = list(self._kk_hosts)
        self._kk_host_idx = 0
        self._kk_host_checked = 0.0
        self._kk_bad_hosts = {}
        self._kk_sess_obj = None
        self._kk_sess_host = ""
        self._last_search_ts = 0.0
        self.log("init: hosts=%d default=%s ua=Chrome126" % (len(self._kk_hosts), self.site_url))

    def destroy(self):
        try:
            if getattr(self, '_kk_sess_obj', None) is not None:
                try:
                    self._kk_sess_obj.close()
                except Exception:
                    pass
            self._kk_sess_obj = None
        except Exception:
            pass

    def close(self):
        self.destroy()

    def localProxy(self, param):
        return [200, "image/jpeg", b"", ""]

    def isVideoFormat(self, url):
        try:
            u = str(url or "").lower()
            return (".m3u8" in u or ".mp4" in u or ".flv" in u)
        except Exception:
            return False

    def manualVideoCheck(self):
        return False

    def log(self, *a, **kw):
        try:
            print("[kankanya]", *a)
        except Exception:
            pass

    def _ensure(self):
        if not hasattr(self, '_kk_sess_obj'):
            self.init("")

    # ---------------- 网络层（多域名自动优选 + 同源 Session + 人机验证盾闭环） ----------------
    def _init_hosts(self):
        cands = []
        ex = self.extend if isinstance(self.extend, dict) else {}
        raw = ex.get("hosts")
        if isinstance(raw, str):
            raw = [x.strip() for x in raw.split(",") if x.strip()]
        if isinstance(raw, (list, tuple)):
            for h in raw:
                h = str(h or "").strip().rstrip('/')
                if h.startswith("http://") or h.startswith("https://"):
                    cands.append(h)
        h1 = str(ex.get("host") or "").strip().rstrip('/')
        if h1.startswith("http://") or h1.startswith("https://"):
            cands.insert(0, h1)
        for h in HOSTS:
            if h not in cands:
                cands.append(h)
        out = []
        for h in cands:
            if h not in out:
                out.append(h)
        return out

    def _is_own_host(self, host):
        try:
            h = (str(host or '').split(':')[0]).lower()
            for x in HOSTS:
                if h == urllib.parse.urlsplit(x).netloc.lower():
                    return True
            return bool(re.match(r'^(?:www\.)?kankanya\.(?:pro|fun|me|tv|la|art)$', h))
        except Exception:
            return False

    def _set_site_url(self, host):
        host = str(host or "").strip().rstrip('/')
        if not host:
            return
        if host != getattr(self, 'site_url', ''):
            self.log("switch host -> %s" % host)
            self.site_url = host
            self._reset_session()

    def _probe_one_host(self, host):
        t0 = time.time()
        try:
            import requests as _rq_local
            s = _rq_local.Session()
            try:
                s.headers.update({
                    "User-Agent": UA,
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                    "Accept-Language": "zh-CN,zh;q=0.9",
                })
                r = s.get(host + "/", timeout=(2.0, 3.2), allow_redirects=True)
                html = r.text or ''
                if getattr(r, 'status_code', 0) == 200 and len(html) >= 1500:
                    if ('看看鸭' in html or '人机验证' in html or 'robot.php' in html
                            or 'module-poster-item' in html or 'maccms' in html.lower()):
                        return (host, time.time() - t0)
            finally:
                try:
                    s.close()
                except Exception:
                    pass
        except Exception:
            return None
        return None

    def _probe_hosts(self):
        hosts_all = list(getattr(self, '_kk_hosts', HOSTS) or HOSTS)
        bad = getattr(self, '_kk_bad_hosts', {}) or {}
        now0 = time.time()
        hosts = [h for h in hosts_all if not (h in bad and (now0 - bad[h]) < 1800)]
        if not hosts:
            hosts = hosts_all
        results = []
        try:
            import threading
            lock = threading.Lock()

            def worker(h):
                res = self._probe_one_host(h)
                if res:
                    try:
                        with lock:
                            results.append(res)
                    except Exception:
                        results.append(res)

            ths = []
            for h in hosts:
                t = threading.Thread(target=worker, args=(h,))
                try:
                    t.daemon = True
                except Exception:
                    pass
                t.start()
                ths.append(t)
            deadline = time.time() + 5.5
            for t in ths:
                left = deadline - time.time()
                if left <= 0:
                    break
                t.join(left)
        except Exception as e:
            self.log("parallel probe FAIL -> sequential:", e)
            results = []
            for h in hosts:
                res = self._probe_one_host(h)
                if res:
                    results.append(res)
        if results:
            order_idx = {h: i for i, h in enumerate(hosts)}
            results.sort(key=lambda x: (round(x[1], 2), order_idx.get(x[0], 99)))
            self.log("host probe: " + ", ".join("%s=%.2fs" % (h, dt) for h, dt in results))
        return results

    def _select_best_host(self, force=False):
        now = time.time()
        if (not force and getattr(self, '_kk_host_checked', 0.0)
                and (now - self._kk_host_checked) < _HOST_TTL):
            return self.site_url
        ranked = self._probe_hosts()
        if ranked:
            order = [h for h, _ in ranked]
            for h in self._kk_hosts:
                if h not in order:
                    order.append(h)
            self._kk_host_order = order
            self._kk_host_idx = 0
            self._set_site_url(order[0])
        else:
            self.log("host probe none reachable; keep %s" % self.site_url)
        self._kk_host_checked = now
        return self.site_url

    def _is_wrong_site(self, html):
        try:
            h = str(html or '')
            # www.kankanya.pro 当前实测指向「蛋蛋鸭」(clone/misbrand, 首页 74 卡/全分类 84843),
            # 与目标站点「看看鸭」数据不一致, 必须识别并跳过, 绝不拿错站数据充数。
            if '蛋蛋鸭' in h:
                return True
            mt = re.search(r'<title[^>]*>(.*?)</title>', h[:20000], re.I | re.S)
            if mt:
                title = _clean(mt.group(1))
                if title and ('看看鸭' not in title) and ('蛋蛋鸭' in title):
                    return True
        except Exception:
            pass
        return False

    def _ban_host(self, host):
        try:
            if not hasattr(self, '_kk_bad_hosts') or not isinstance(self._kk_bad_hosts, dict):
                self._kk_bad_hosts = {}
            self._kk_bad_hosts[host] = time.time()
            order = [h for h in getattr(self, '_kk_host_order', []) if h != host]
            if not order:
                order = [h for h in getattr(self, '_kk_hosts', HOSTS) if h != host]
            self._kk_host_order = order or list(getattr(self, '_kk_hosts', HOSTS))
            if getattr(self, 'site_url', '') == host and self._kk_host_order:
                self._set_site_url(self._kk_host_order[0])
                self._kk_host_idx = 0
            self.log("ban invalid mirror host=%s -> next=%s" % (host, self.site_url))
        except Exception as e:
            self.log("ban host ERR:", e)

    def _rotate_host(self, failed=None):
        order = list(getattr(self, '_kk_host_order', []) or getattr(self, '_kk_hosts', HOSTS))
        if len(order) <= 1:
            return False
        cur = getattr(self, 'site_url', '')
        idx = order.index(cur) if cur in order else -1
        for step in range(1, len(order)):
            cand = order[(idx + step) % len(order)]
            if cand != cur:
                self._kit_host_note = failed
                self._set_site_url(cand)
                self._kk_host_idx = (idx + step) % len(order)
                self.log("rotate host (failed=%s) -> %s" % (failed or cur, cand))
                return True
        return False

    def _get_session(self):
        self._ensure()
        cur_host = getattr(self, 'site_url', HOST)
        old = getattr(self, '_kk_sess_obj', None)
        if old is not None and getattr(self, '_kk_sess_host', '') == cur_host:
            return old
        if old is not None:
            try:
                old.close()
            except Exception:
                pass
            self._kk_sess_obj = None
            self._kk_sess_host = ""
        try:
            import requests
        except Exception as e:
            self.log("requests import FAIL:", e)
            return None
        try:
            s = requests.Session()
            s.headers.update({
                "User-Agent": UA,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "zh-CN,zh;q=0.9",
                "Referer": cur_host + "/",
                "Connection": "keep-alive",
            })
            adapter = requests.adapters.HTTPAdapter(
                pool_connections=8, pool_maxsize=8, max_retries=0)
            s.mount('http://', adapter)
            s.mount('https://', adapter)
            self._kk_sess_obj = s
            self._kk_sess_host = cur_host
        except Exception as e:
            self.log("session init FAIL:", e)
            self._kk_sess_obj = None
            self._kk_sess_host = ""
        return self._kk_sess_obj

    def _reset_session(self):
        s = getattr(self, '_kk_sess_obj', None)
        if s is not None:
            try:
                s.close()
            except Exception:
                pass
        self._kk_sess_obj = None
        self._kk_sess_host = ""

    def _default_pic(self):
        return self.site_url + "/mxtheme/images/load.gif"

    def _abs_url(self, url):
        u = str(url or "").strip()
        if not u:
            return ""
        if u.startswith("//"):
            u = "https:" + u
        if u.startswith("http://") or u.startswith("https://"):
            try:
                sp = urllib.parse.urlsplit(u)
                if self._is_own_host(sp.netloc):
                    # 任何本站旧/备用域名都路由到当前最优域名
                    return (self.site_url + (sp.path or "/")
                            + (("?" + sp.query) if sp.query else "")
                            + (("#" + sp.fragment) if sp.fragment else ""))
            except Exception:
                pass
            return u
        if u.startswith("/"):
            return self.site_url + u
        return urllib.parse.urljoin(self.site_url + "/", u)

    def _fix_pic(self, url):
        u = _clean(url)
        if not u:
            return ""
        if u.startswith("data:"):
            return ""
        return self._abs_url(u)

    def _is_challenge(self, html):
        if not html:
            return False
        if '人机验证' in html:
            return True
        if 'robot.php' in html and 'var token' in html and 'encrypt(' in html:
            return True
        return False

    def _is_search_throttle(self, html):
        if not html:
            return False
        if '系统提示' in html and 'module-card-item' not in html and 'module-poster-item' not in html:
            return True
        return False

    def _encrypt_js(self, text, staticchars):
        out = []
        n = len(staticchars) or 62
        for ch in str(text):
            idx = staticchars.find(ch)
            code = staticchars[(idx + 3) % n] if idx != -1 else ch
            out.append(staticchars[random.randrange(n)] + code + staticchars[random.randrange(n)])
        return base64.b64encode(''.join(out).encode('utf-8')).decode('ascii')

    def _solve_challenge(self, s, url, html, timeout=20):
        mt = _RE_CHALLENGE_TOKEN.search(html)
        if not mt:
            return False
        ms = _RE_STATIC_CHARS.search(html)
        static = ms.group(1) if ms else STATIC_CHARS_FALLBACK
        token = mt.group(1)
        try:
            value = self._encrypt_js(url, static)
            tok = self._encrypt_js(token, static)
        except Exception as e:
            self.log("encrypt FAIL:", e)
            return False
        data = ('value=' + urllib.parse.quote(value, safe='') +
                '&token=' + urllib.parse.quote(tok, safe=''))
        try:
            r = s.post(self.site_url + '/robot.php', data=data, timeout=timeout, headers={
                "User-Agent": UA,
                "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
                "Referer": url,
                "Origin": self.site_url,
                "Accept": "*/*",
            })
            self.log("robot.php -> %s len=%d" % (getattr(r, 'status_code', 0), len(r.text or '')))
        except Exception as e:
            self.log("robot.php FAIL:", e)
            return False
        # 站方 JS POST 成功后 setTimeout 才刷新; 约 1.2s 后同 Session GET 即放行
        time.sleep(1.2)
        return True

    def _get_html(self, url, referer=None, timeout=20, tries=5, search_mode=False):
        self._ensure()
        self._select_best_host()
        url = self._abs_url(url)
        if not url:
            return ""
        max_attempts = max(1, tries)
        if len(getattr(self, '_kk_hosts', [])) > 1:
            max_attempts = max(max_attempts, min(12, len(self._kk_hosts) * 2))
        same_fail = 0
        chal_count = 0
        for attempt in range(max_attempts):
            url = self._abs_url(url)
            ref_now = self._abs_url(referer) if referer else (self.site_url + "/")
            host_now = self.site_url
            s = self._get_session()
            if s is None:
                return ""
            headers = {"Referer": ref_now or (self.site_url + "/")}
            try:
                r = s.get(url, headers=headers, timeout=timeout)
                html = r.text or ''
                if self._is_challenge(html):
                    self.log("challenge hit attempt=%d host=%s url=%s" % (
                        attempt, host_now, url[:120]))
                    solved = self._solve_challenge(s, url, html, timeout=timeout)
                    if solved:
                        chal_count += 1
                        if chal_count <= 2:
                            continue
                    # 挑战持续/求解失败：换域名重试
                    chal_count = 0
                    same_fail = 0
                    self._rotate_host(host_now)
                    continue
                if getattr(r, 'status_code', 0) == 200 and html.strip():
                    if self._is_wrong_site(html):
                        self.log("WRONG SITE identity host=%s url=%s -> reject" % (host_now, url[:100]))
                        self._ban_host(host_now)
                        same_fail = 0
                        chal_count = 0
                        continue
                    if search_mode and self._is_search_throttle(html):
                        wait = min(7.0, 2.0 + 1.5 * attempt)
                        self.log("search throttle attempt=%d wait=%.1fs" % (attempt, wait))
                        time.sleep(wait)
                        # 换新 Session 可清掉搜索限流计数
                        self._reset_session()
                        continue
                    return html
                same_fail += 1
                if getattr(r, 'status_code', 0) in (403, 429, 500, 502, 503):
                    time.sleep(1.0 + 0.8 * attempt)
                else:
                    time.sleep(0.5 + 0.4 * attempt)
            except Exception as e:
                same_fail += 1
                self.log("GET FAIL attempt=%d host=%s url=%s -> %s" % (
                    attempt, host_now, url[:100], e))
                time.sleep(0.8 + 0.6 * attempt)
            if same_fail >= 2:
                self._rotate_host(host_now)
                same_fail = 0
        return ""

    def _post_kky_api(self, vid, play_url):
        self._ensure()
        for attempt in range(5):
            play_now = self._abs_url(play_url)
            host_now = self.site_url
            s = self._get_session()
            if s is None:
                return {}
            try:
                r = s.post(host_now + '/kkyplayer/api.php', data={"vid": vid}, timeout=20, headers={
                    "User-Agent": UA,
                    "Referer": play_now,
                    "Origin": host_now,
                    "X-Requested-With": "XMLHttpRequest",
                    "Accept": "application/json, text/javascript, */*; q=0.01",
                    "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
                })
                text = r.text or ''
                if self._is_challenge(text):
                    self._get_html(play_now, tries=2)
                    continue
                try:
                    j = json.loads(text)
                    if isinstance(j, dict) and isinstance(j.get('data'), dict):
                        return j
                except Exception:
                    self.log("api non-json attempt=%d host=%s status=%s len=%d head=%s" % (
                        attempt, host_now, getattr(r, 'status_code', 0), len(text),
                        text[:80].replace('\n', ' ')))
            except Exception as e:
                self.log("api FAIL attempt=%d host=%s -> %s" % (attempt, host_now, e))
            try:
                self._get_html(play_now, tries=2)
            except Exception:
                pass
            if attempt >= 1 and self.site_url == host_now:
                self._rotate_host(host_now)
            time.sleep(0.6 + 0.5 * attempt)
        return {}

    # ---------------- 卡片/列表解析 ----------------
    def _card_pic(self, body):
        m = _RE_IMG_PIC.search(body)
        if m:
            pic = self._fix_pic(m.group(1))
            if pic:
                return pic
        m = _RE_IMG_PIC_FALLBACK.search(body)
        if m:
            pic = self._fix_pic(m.group(1))
            if pic and 'load.gif' not in pic and 'loading' not in pic.lower():
                return pic
        return ""

    def _extract_poster_videos(self, html):
        videos = []
        seen = set()
        if not html:
            return videos
        for m in _RE_POSTER_A.finditer(html):
            attrs, body = m.group(1), m.group(2)
            hm = _RE_DETAIL_HREF.search(attrs) or _RE_DETAIL_HREF.search(body)
            if not hm:
                continue
            href = hm.group(1)
            if href.startswith(self.site_url):
                href = href[len(self.site_url):]
            if not href.startswith('/detail/'):
                href = '/detail/' + href.rsplit('/detail/', 1)[-1]
            if href in seen:
                continue
            seen.add(href)
            title = ""
            tm = _RE_POSTER_TITLE.search(body)
            if tm:
                title = _clean(tm.group(1))
            if not title:
                ta = _RE_ATTR_TITLE.search(attrs)
                if ta:
                    title = _clean(ta.group(1))
            pic = self._card_pic(body) or self._default_pic()
            nm = _RE_NOTE.search(body)
            note = _clean(nm.group(1)) if nm else ""
            videos.append({
                "vod_id": href,
                "vod_name": (title[:120] or href),
                "vod_pic": pic,
                "vod_remarks": note,
                "vod_subtitle": "",
            })
        return videos

    def _extract_search_videos(self, html):
        videos = []
        seen = set()
        if not html:
            return videos
        starts = [m.start() for m in _RE_CARD_START.finditer(html)]
        for i, st in enumerate(starts):
            en = starts[i + 1] if i + 1 < len(starts) else len(html)
            blk = html[st:en]
            hm = _RE_DETAIL_HREF.search(blk)
            if not hm:
                continue
            href = hm.group(1)
            if href.startswith(self.site_url):
                href = href[len(self.site_url):]
            if href in seen:
                continue
            seen.add(href)
            tm = _RE_CARD_TITLE.search(blk)
            title = _clean(tm.group(1)) if tm else ""
            if not title:
                ta = _RE_ATTR_TITLE.search(blk)
                if ta:
                    title = _clean(ta.group(1))
            pic = self._card_pic(blk) or self._default_pic()
            nm = _RE_NOTE.search(blk)
            note = _clean(nm.group(1)) if nm else ""
            infos = _RE_CARD_INFO.findall(blk)
            actor = ""
            if len(infos) > 1:
                actor = _clean(infos[1])
            videos.append({
                "vod_id": href,
                "vod_name": (title[:120] or href),
                "vod_pic": pic,
                "vod_remarks": note,
                "vod_subtitle": actor,
            })
        return videos

    # ---------------- 数量/分页 ----------------
    def _last_page_href(self, html):
        if not html:
            return ""
        # 限制在 #page 容器内, 取 title=尾页 的 href
        m = re.search(r'<div[^>]*id="page"[^>]*>([\s\S]*?)</div>', html, re.I)
        nav = m.group(1) if m else html
        for am in re.finditer(r'<a\b([^>]*)>([\s\S]*?)</a>', nav, re.I):
            attrs, txt = am.group(1), _clean(am.group(2))
            if '尾页' in txt or '尾页' in attrs:
                hm = _RE_ANY_HREF.search(attrs)
                if hm:
                    return hm.group(1)
        return ""

    def _page_num_from_href(self, href):
        if not href:
            return 0
        try:
            u = urllib.parse.unquote(str(href))
            m = _RE_PAGE_NUM.search(u)
            if m:
                return int(m.group(1))
            # fallback: 库页路径 12 段 tokens[8]
            tail = u.split('?')[0].split('#')[0].rstrip('/').rsplit('/', 1)[-1]
            if tail.endswith('.html'):
                tail = tail[:-5]
            toks = tail.split('-')
            if len(toks) >= 12 and toks[8].isdigit():
                return int(toks[8])
            # 搜索路径: kw----------N--- tokens? 取末段数字
            m2 = re.search(r'-(\d+)---$', tail)
            if m2:
                return int(m2.group(1))
        except Exception:
            pass
        return 0

    # ---------------- 路由构造 ----------------
    def _build_show(self, tid, extend, page):
        # seg0 slug / seg1 area / seg2 sort / seg3 class / seg4 lang / seg5 letter /
        # seg6-7 空 / seg8 page / seg9-10 空 / seg11 year
        area = str(extend.get("area") or "")
        sort = str(extend.get("sort") or "")
        cls = str(extend.get("class") or "")
        lang = str(extend.get("lang") or "")
        letter = str(extend.get("letter") or "")
        year = str(extend.get("year") or "")
        q = lambda x: urllib.parse.quote(str(x), safe='')
        # 注意 letter=0-9 原值自带连字符, 必须原样作为单段插入; 不可先 join 再拆
        segs = [tid, q(area), q(sort), q(cls), q(lang), q(letter),
                "", "", str(page), "", "", q(year)]
        return self.site_url + "/show/" + "-".join(segs) + ".html"

    def _build_search(self, keyword, page):
        kw = urllib.parse.quote_plus(str(keyword or "").strip())
        # 14 段: seg0 kw / seg10 page
        segs = [kw, "", "", "", "", "", "", "", "", "", str(page), "", "", ""]
        return self.site_url + "/search/" + "-".join(segs) + ".html"

    # ---------------- homeContent / homeVideoContent ----------------
    def homeContent(self, filter=False):
        try:
            return {"class": [dict(c) for c in CLASSES], "filters": dict(FILTERS)}
        except Exception as e:
            self.log("homeContent ERR:", e)
            return {"class": [], "filters": {}}

    def homeVideoContent(self):
        try:
            html = self._get_html(self.site_url + "/")
            videos = self._extract_poster_videos(html)
            self.log("home HTML len=%d cards=%d" % (len(html), len(videos)))
            if not videos:
                # 兜底：首页被瞬时拦截时用电影库页首屏，不硬编码
                html2 = self._get_html(self._build_show("dianying", {}, 1))
                videos = self._extract_poster_videos(html2)
                self.log("home fallback cards=%d" % len(videos))
            return {"list": videos}
        except Exception as e:
            self.log("homeVideoContent ERR:", e)
            return {"list": []}

    # ---------------- categoryContent ----------------
    def categoryContent(self, tid, pg, filter=False, extend=None):
        try:
            self._ensure()
            page = int(pg) if str(pg).isdigit() else 1
            if page < 1:
                page = 1
            if isinstance(extend, str):
                try:
                    extend = json.loads(extend)
                except Exception:
                    extend = {}
            if not isinstance(extend, dict):
                extend = {}
            clean_ext = {}
            for k, v in extend.items():
                if v in ("", None, "全部", "字母"):
                    continue
                clean_ext[k] = v
            slug = str(tid or "").strip()
            if slug.startswith('/show/'):
                slug = slug.split('/show/', 1)[1].split('-', 1)[0].split('.', 1)[0]
            url = self._build_show(slug, clean_ext, page)
            self.log("category tid=%s page=%s extend=%s url=%s" % (slug, page, clean_ext, url))
            html = self._get_html(url)
            videos = self._extract_poster_videos(html)
            if not videos:
                self.log("  cards=0 total=0")
                return {"list": [], "page": page, "pagecount": 1,
                        "limit": SHOW_LIMIT, "total": 0}

            # 实时总数：尾页锚 -> 尾页卡数；每次现抓不缓存
            last_href = self._last_page_href(html)
            last_page = self._page_num_from_href(last_href)
            total = 0
            pagecount = 1
            if last_page and last_page >= 1:
                if last_page == page:
                    tail_count = len(videos)
                else:
                    tail_html = self._get_html(self._abs_url(last_href))
                    tail_cards = self._extract_poster_videos(tail_html)
                    tail_count = len(tail_cards)
                    if not tail_html or (not tail_cards and tail_count == 0):
                        # 尾页抓取失败/瞬时被拦：至少用当前页数据推算，不返回 0
                        total = (last_page - 1) * SHOW_LIMIT + len(videos)
                        tail_count = len(videos)
                    else:
                        total = (last_page - 1) * SHOW_LIMIT + tail_count
                if total == 0:
                    total = (last_page - 1) * SHOW_LIMIT + tail_count
                pagecount = last_page
            else:
                # 无分页：单页结果
                pagecount = 1
                total = len(videos) if page == 1 else (page - 1) * SHOW_LIMIT + len(videos)
            self.log("  cards=%d pagecount=%d total=%d last_page=%s" % (
                len(videos), pagecount, total, last_page))
            return {"list": videos, "page": page, "pagecount": pagecount,
                    "limit": SHOW_LIMIT, "total": total}
        except Exception as e:
            self.log("categoryContent ERR:", e)
            return {"list": [], "page": 1, "pagecount": 1,
                    "limit": SHOW_LIMIT, "total": 0}

    # ---------------- searchContent ----------------
    def _search_fetch(self, kw, page):
        # 同一进程内搜索间隔 >= 1.2s，降低站方系统提示限流
        now = time.time()
        gap = 1.2 - (now - getattr(self, '_last_search_ts', 0.0))
        if gap > 0:
            time.sleep(gap)
        self._last_search_ts = time.time()
        url = self._build_search(kw, page)
        self.log("search: %s" % url)
        html = self._get_html(url, timeout=25, tries=6, search_mode=True)
        return html, self._extract_search_videos(html)

    def searchContent(self, key, quick=False, pg="1"):
        try:
            self._ensure()
            page = int(pg) if str(pg).isdigit() else 1
            if page < 1:
                page = 1
            kw = str(key or "").strip()
            if not kw:
                return {"list": [], "page": 1, "pagecount": 1,
                        "limit": SEARCH_LIMIT, "total": 0}
            html, videos = self._search_fetch(kw, page)
            if not videos:
                return {"list": [], "page": page, "pagecount": 1,
                        "limit": SEARCH_LIMIT, "total": 0}
            last_href = self._last_page_href(html)
            last_page = self._page_num_from_href(last_href)
            total = 0
            pagecount = 1
            if last_page and last_page >= 1:
                if last_page == page:
                    tail_count = len(videos)
                else:
                    # 搜索限流明显，等 1.5s 再取尾页
                    time.sleep(1.5)
                    tail_html = self._get_html(self._abs_url(last_href),
                                               timeout=25, tries=6, search_mode=True)
                    self._last_search_ts = time.time()
                    tail_cards = self._extract_search_videos(tail_html)
                    tail_count = len(tail_cards)
                    if not tail_html or not tail_cards:
                        # 尾页限流时按当前页满/未满保守估算，不返回 0
                        tail_count = len(videos)
                total = (last_page - 1) * SEARCH_LIMIT + tail_count
                pagecount = last_page
            else:
                total = len(videos) if page == 1 else (page - 1) * SEARCH_LIMIT + len(videos)
                pagecount = 1
            self.log("  cards=%d pagecount=%d total=%d" % (len(videos), pagecount, total))
            return {"list": videos, "page": page, "pagecount": pagecount,
                    "limit": SEARCH_LIMIT, "total": total}
        except Exception as e:
            self.log("searchContent ERR:", e)
            return {"list": [], "page": 1, "pagecount": 1,
                    "limit": SEARCH_LIMIT, "total": 0}

    def searchContentPage(self, key, quick=False, pg="1"):
        return self.searchContent(key, quick, pg)

    # ---------------- 详情解析 ----------------
    def _extract_tags(self, html):
        year, area, vclass = "", "", ""
        mb = _RE_TAG_BLOCK.search(html) or _RE_TAG_BLOCK_FB.search(html)
        if not mb:
            return year, area, vclass
        links = _RE_TAG_LINK.findall(mb.group(1))
        if not links:
            return year, area, vclass
        blocks = []
        for blk in links:
            texts = [_clean(t) for t in _RE_A_TEXT.findall(blk)]
            texts = [t for t in texts if t]
            if not texts:
                t = _clean(blk)
                if t:
                    texts = [t.strip('/ ')]
            blocks.append([t.strip('/ ') for t in texts if t.strip('/ ')])
        if len(blocks) > 0 and blocks[0]:
            year = blocks[0][0]
        if len(blocks) > 1 and blocks[1]:
            area = ",".join(blocks[1])
        if len(blocks) > 2:
            cls_list = []
            for b in blocks[2:]:
                for t in b:
                    if t and t not in cls_list:
                        cls_list.append(t)
            vclass = ",".join(cls_list)
        return year, area, vclass

    def _extract_meta(self, html):
        meta = {}
        for lab, val in _RE_INFO_ITEM.findall(html):
            lab = _clean(lab).rstrip('：:').strip()
            if not lab:
                continue
            links = _RE_A_TEXT.findall(val)
            vals = [_clean(x) for x in links]
            vals = [x for x in vals if x]
            if vals:
                txt = ", ".join(vals)
            else:
                txt = _clean(val)
            if txt:
                meta[lab] = txt
        return meta

    def _extract_lines(self, html):
        tabs = []
        seen_tab = set()
        for rx in (_RE_TAB, _RE_TAB_FB):
            for m in rx.finditer(html):
                nm = _clean(m.group(1))
                if nm:
                    tabs.append(nm)
            if tabs:
                break
        starts = [m.start() for m in _RE_PANEL.finditer(html)]
        if not starts:
            starts = [m.start() for m in _RE_PANEL_FB.finditer(html)]
        panels = []
        for idx, st in enumerate(starts):
            en = starts[idx + 1] if idx + 1 < len(starts) else len(html)
            seg = html[st:en]
            eps = []
            seen_ep = set()
            for am in _RE_PLAY_A.finditer(seg):
                attrs, body = am.group(1), am.group(2)
                hm = _RE_ANY_HREF.search(attrs)
                if not hm:
                    continue
                href = hm.group(1)
                u = self._abs_url(href)
                if not u or u in seen_ep:
                    continue
                seen_ep.add(u)
                sm = _RE_SPAN.search(body)
                nm = _clean(sm.group(1)) if sm else ""
                if not nm:
                    nm = "第%d集" % (len(eps) + 1)
                eps.append((nm, u))
            panels.append(eps)
        play_from, play_url = [], []
        for i, eps in enumerate(panels):
            if not eps:
                continue
            line_name = tabs[i] if i < len(tabs) and tabs[i] else ("线路%d" % (i + 1))
            play_from.append(line_name)
            play_url.append("#".join("%s$%s" % (nm, u) for nm, u in eps))
        return play_from, play_url

    def detailContent(self, ids):
        try:
            self._ensure()
            raw = ""
            if isinstance(ids, (list, tuple)) and ids:
                raw = str(ids[0])
            elif ids:
                raw = str(ids)
            if not raw:
                return {"list": []}
            m = re.search(r'/detail/([^/?#]+?)(?:\.html)?(?:[?#].*)?$', raw)
            if m:
                slug = m.group(1)
                detail_url = self.site_url + "/detail/" + slug + ".html"
            elif raw.startswith('/detail/'):
                detail_url = self._abs_url(raw)
            else:
                detail_url = self._abs_url(raw)
            self.log("detail: %s" % detail_url)
            html = self._get_html(detail_url)
            if not html:
                return {"list": []}

            # 片名
            name = ""
            mh = _RE_H1.search(html)
            if mh:
                name = _clean(mh.group(1))
            if not name:
                mt = _RE_TITLE.search(html)
                if mt:
                    name = _clean(mt.group(1))
                    name = re.split(r'\s*[-_]\s*', name)[0].strip()
            name = re.sub(r'\s*[（(]\d{4}[)）]\s*$', '', name).strip() or raw

            # 封面
            pic = ""
            mp = _RE_DETAIL_PIC.search(html)
            if mp:
                pic = self._fix_pic(mp.group(1))
            if not pic:
                mo = _RE_OG_IMG.search(html)
                if mo:
                    pic = self._fix_pic(mo.group(1))
            if not pic:
                pic = self._default_pic()

            year, area, vclass = self._extract_tags(html)
            meta = self._extract_meta(html)

            director = _join_names(meta.get("导演", ""))
            actor = _join_names(meta.get("主演", ""))
            writer = _join_names(meta.get("编剧", ""))
            release = meta.get("上映", "")
            duration = meta.get("片长", "")
            update_at = meta.get("更新", "")
            episodes = meta.get("集数", "")
            serial = meta.get("连载", "")
            remark_note = meta.get("备注", "")
            douban = meta.get("豆瓣", "")

            # 备注：站点列表卡片角标来自详情中的 备注/集数/连载/片长(电影备注角标=片长)
            remarks = remark_note or episodes or serial or duration or update_at

            # 副标题：站点无独立别名键，把站点详情其余信息原样保留入 vod_subtitle
            sub_parts = []
            if writer:
                sub_parts.append("编剧：" + writer)
            if release:
                sub_parts.append("上映：" + release)
            if duration:
                sub_parts.append("片长：" + duration)
            if update_at:
                sub_parts.append("更新：" + update_at)
            if episodes:
                sub_parts.append("集数：" + episodes)
            if serial:
                sub_parts.append("连载：" + serial)
            if remark_note:
                sub_parts.append("备注：" + remark_note)
            if douban:
                sub_parts.append("豆瓣：" + douban)
            known_labs = {"导演", "编剧", "主演", "上映", "片长", "更新", "集数",
                          "连载", "备注", "豆瓣"}
            for lab, val in meta.items():
                if lab not in known_labs and val:
                    sub_parts.append(lab + "：" + val)
            subtitle = " · ".join(sub_parts)

            # 简介：站点正文去标签原文；固定前缀；空简介只回前缀
            intro = ""
            mi = _RE_INTRO.search(html)
            if mi:
                intro = _clean_intro(mi.group(1))
            if intro in ("暂无简介", "暂无介绍", "暂无"):
                intro = ""
            content = INTRO_PREFIX + ("\n" + intro if intro else "")

            # 线路与选集（tab 名顺序 ↔ panel DOM 顺序）
            play_from, play_url = self._extract_lines(html)
            if not play_from:
                self.log("detail no play lines: %s" % detail_url)
                return {"list": []}
            if not remarks:
                remarks = "%d条线路" % len(play_from)

            vod_id = raw
            if not str(vod_id).startswith('/detail/'):
                vod_id = '/detail/' + (raw.rsplit('/detail/', 1)[-1] if '/detail/' in raw else raw)
            return {"list": [{
                "vod_id": vod_id,
                "vod_name": name,
                "vod_pic": pic,
                "vod_content": content,
                "vod_actor": actor,
                "vod_director": director,
                "vod_year": year,
                "vod_area": area,
                "vod_class": vclass,
                "vod_lang": "",
                "vod_score": "",
                "vod_subtitle": subtitle,
                "vod_remarks": remarks,
                "vod_play_from": "$$$".join(play_from),
                "vod_play_url": "$$$".join(play_url),
            }]}
        except Exception as e:
            self.log("detailContent ERR:", e)
            return {"list": []}

    # ---------------- 播放解析 ----------------
    def _extract_player(self, html):
        m = _RE_PLAYER.search(html or "")
        if not m:
            return {}
        i = m.start(1)
        depth, in_str, esc = 0, False, False
        for j in range(i, len(html)):
            c = html[j]
            if in_str:
                if esc:
                    esc = False
                elif c == "\\":
                    esc = True
                elif c == '"':
                    in_str = False
                continue
            if c == '"':
                in_str = True
            elif c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    raw = html[i:j + 1]
                    try:
                        return json.loads(raw)
                    except Exception as e:
                        self.log("player JSON parse FAIL:", e)
                        return {}
        return {}

    def playerContent(self, flag, id, vipFlags=None):
        play_url = ""
        try:
            self._ensure()
            if isinstance(id, dict):
                id = id.get('url') or id.get('playUrl') or ''
            play_url = self._abs_url(str(id or ''))
            if not play_url:
                return {"parse": 1, "playUrl": "", "url": "", "header": {"User-Agent": UA}}
            self.log("player: %s" % play_url)
            html = self._get_html(play_url)
            conf = self._extract_player(html)
            raw_vid = str(conf.get("url") or "").strip() if conf else ""
            if not raw_vid:
                # 极端兜底：直接从播放页取 iframe srcdoc/vid 参数? 保持普通回退
                self.log("  player_aaaa/url missing")
                return {"parse": 1, "playUrl": "", "url": play_url,
                        "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}

            j = self._post_kky_api(raw_vid, play_url)
            d = j.get("data") if isinstance(j, dict) else None
            if not isinstance(d, dict):
                self.log("  api empty/fail -> parse:1")
                return {"parse": 1, "playUrl": "", "url": play_url,
                        "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}
            enc_url = str(d.get("url") or "")
            mode = str(d.get("urlmode") or "")
            media = _decode_media_url(enc_url, mode)
            if media:
                # 直链 header 只回 UA：实测 ffzy / zshtys 等带站内 Referer 会 503/403
                self.log("  => parse:0 mode=%s type=%s url=%s" % (
                    mode, d.get("type"), media[:150]))
                return {"parse": 0, "playUrl": "", "url": media,
                        "header": {"User-Agent": UA}}
            self.log("  decode FAIL mode=%s enc_len=%d" % (mode, len(enc_url)))
            return {"parse": 1, "playUrl": "", "url": play_url,
                    "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}
        except Exception as e:
            self.log("playerContent ERR:", e)
            try:
                return {"parse": 1, "playUrl": "", "url": play_url,
                        "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}
            except Exception:
                return {"parse": 1, "playUrl": "", "url": "", "header": {"User-Agent": UA}}
