# coding=utf-8
"""
美丽影视 www.meili51.cn | TVBox Python 爬虫 

站点形态:
  MacCMS + HDZ8 / Nightfall 静态模板, 全部页面 HTML 直出, 无验证码/JS盾/签名接口。
  - 首页       /                                                              (43 张去重卡片)
  - 分类       /vodtype/<tid>.html, 第N页 /vodtype/<tid>-<N>.html            (24 卡/页)
  - 筛选       /vodshow/<12段>.html (首屏入口), 翻页 canonical:
               /vodtype/<tid>-<page>/area/<area>/lang/<lang>/year/<year>.html
               12 段槽位 = [tid, area, '', '', lang, '', '', '', '', '', '', year]
               分类行 /vodtype/<subtid>... 把 tid 换成子类 tid
  - 题材聚合   /genre/<slug>.html, 第N页 /genre/<slug>-<N>.html               (36 卡/页, 独立总数)
  - 搜索       /vodsearch/<urlencode(kw)>----------<page>---.html             (14 段, 24 卡/页)
  - 详情       /voddetail/<vid>.html
  - 播放       /vodplay/<vid>-<sid>-<nid>.html

分类（站点导航 + /vod/index.html 官方分类索引原序, 共 7 类）:
  电影 2 / 电视剧 3 / 动漫 5 / 综艺 4 / 短剧 1 / 体育赛事 19 / AI制作 20
  (顶部导航 6 类 + 首页 AI制作 板块及分类索引中的 AI制作)

筛选面板（每类 5 行, 站点 DOM 原序）:
  分类(class) / 地区(area) / 年份(year) / 题材(genre) / 语言(lang)
  选项文字、slug、顺序均取自各分类页 section.filters; 折叠 details.chip-more 内选项一并读取。
  分类行站点 DOM 把「全部」排最后; TVBox 筛选默认选中首项, 为避免首屏误筛成第一个子类,
  仅把「全部」value="" 提到首位, 其余子类顺序不变。题材行为站内全局 /genre 路由, 选中时
  与站点点击行为一致跳题材聚合页, 数量取该页真实显示总数。

卡片:
  article.film-card -> a.poster[href=/voddetail/<vid>.html] + img[src] + .film-status 角标
  + h3>a 片名; 全站列表/搜索/首页共用, 按 vod_id 去重保序。

详情:
  h1 片名; .detail-poster img 封面; .detail-subtitle 别名; .nf-dateupdate 更新时间;
  .score-badge 豆瓣评分; 第一个 .chip-nav 为 分类/年份/地区/语言/状态(span.accent);
  SAME TAG 板块的 .chip-nav 为题材标签; dl.credits 逐项读 导演/演员/语言;
  section.story p 为完整简介, 空只回固定前缀; 简介强制 INTRO_PREFIX。
  副标题 = 别名 + 更新时间 (TVBox 无独立更新时间键, 按契约并入 vod_subtitle)。
  vod_class = 主分类 + 同题材标签去重逗号拼接 (完整保留详情页展示信息)。

线路与播放:
  详情页 nav.line-tabs 按 DOM 原序给线路名(span.line-tab-name)与 sid;
  详情页只渲染当前线路选集, 其余线路页 /vodplay/<vid>-<sid>-1.html 与详情同模板,
  逐线路读取 a.episode 原序全集, 线路名/顺序不重排不删减。
  播放页内联 var player_aaaa={...}:
    sid1 智能线路 from=jlm3u8 -> url = jimaoys**.com/public/playback/<hash>/smart.m3u8
    sid2 高速播放器 from=jlplayer -> url = jimaoys**/s/<hash> 或 juliang.live/s/<hash>
  外链 /s/<hash> 返回 HTML, 内嵌 script#share-boot JSON 的 sources[] 依次为
    smart -> jimaoys**.com/.../smart.m3u8, line1 -> jimaoys83.com/.../line1.m3u8, ...
  按 sources 原序探测可用直链; 直链可能是媒体 m3u8 或 master m3u8; master 解析首条子流
  并绝对化 (如 lzv34.com/.../2000k/hls/index.m3u8)。AES-128 的 KEY 由内核自行处理。
  实测教训: jimaoys CDN 只认 Chrome UA, 带站内 Referer 会 403 access_denied; 94 等单节点会
  临时 403/503, 78-99 节点互为镜像, 失败自动轮换同 path 其它节点(不把坏节点当死链);
  外链 /s/<hash> 同样轮换; 直链 header 只回 {"User-Agent": UA}。
  任何一步异常 -> parse:1 回播放页交壳子嗅探, 绝不冒泡到 Java 侧。

数量实时:
  每次 categoryContent/searchContent 都现抓当前页, 不缓存页面/计数。
  分类/题材页若标题带站点显示总数(共N部 / （N部）) -> total 直接取站点显示数;
  筛选页/搜索页无显示总数 -> pagecount 取分页条「第 x / N 页」, 尾页现抓卡片数,
  total=(pagecount-1)*每页数+尾页数。网站更新后页数/尾页/显示数均实时同步。

脚本文件名: spider_meili51.py (交付 api 链接须含 .py 后缀, 满足壳子 isPy 判定)
"""
import re
import sys
import json
import time
import base64
import threading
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
                timeout = kw.pop('timeout', 20)
                r = self._sess.get(url, headers=headers, timeout=timeout, **kw)
                r.encoding = 'utf-8'
                return r

            def log(self, *a, **kw):
                try:
                    print("[meili51]", *a)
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


HOST = "https://www.meili51.cn"
NAME = "美丽影视"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")
DEFAULT_PIC = HOST + "/template/hdz8/assets/mark.svg"

INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"

SHOW_LIMIT = 24
SEARCH_LIMIT = 24
GENRE_LIMIT = 36

# ===================== 分类（站点导航 + 官方分类索引原序, 共 7 类） =====================
CLASSES = [
    {"type_id": "2", "type_name": "电影"},
    {"type_id": "3", "type_name": "电视剧"},
    {"type_id": "5", "type_name": "动漫"},
    {"type_id": "4", "type_name": "综艺"},
    {"type_id": "1", "type_name": "短剧"},
    {"type_id": "19", "type_name": "体育赛事"},
    {"type_id": "20", "type_name": "AI制作"},
]

# 站点各主分类筛选面板 2026-12-25 实测原序（分类行「全部」已按壳子契约置首）
_CLASS_OPTIONS = {
    "2": [
        ("全部", ""),
        ("动作片", "13"), ("喜剧片", "14"), ("爱情片", "15"), ("科幻片", "16"),
        ("恐怖片", "21"), ("剧情片", "22"), ("悬疑片", "23"), ("惊悚片", "24"),
        ("犯罪片", "25"), ("奇幻片", "26"), ("冒险片", "27"), ("战争片", "28"),
        ("历史片", "29"), ("灾难片", "30"), ("纪录片", "31"), ("动画片", "32"),
        ("家庭片", "33"), ("音乐片", "34"), ("西部片", "35"), ("电视电影", "36"),
        ("影视解说", "37"), ("预告片", "38"), ("伦理片", "39"), ("写真热舞", "40"),
        ("4K电影", "41"), ("其他电影", "42"),
    ],
    "3": [
        ("全部", ""),
        ("内地剧", "43"), ("香港剧", "44"), ("台湾剧", "45"), ("韩剧", "46"),
        ("日剧", "47"), ("欧美剧", "48"), ("东南亚剧", "49"), ("纪录剧集", "50"),
        ("其他剧集", "51"),
    ],
    "5": [
        ("全部", ""),
        ("中国动漫", "17"), ("日本动漫", "18"), ("欧美动漫", "52"), ("韩国动漫", "53"),
        ("少儿动漫", "54"), ("动画电影", "55"), ("漫剧", "56"), ("其他动漫", "57"),
    ],
    "4": [
        ("全部", ""),
        ("大陆综艺", "58"), ("香港综艺", "59"), ("台湾综艺", "60"), ("韩国综艺", "61"),
        ("日本综艺", "62"), ("欧美综艺", "63"), ("演唱会", "64"), ("其他综艺", "65"),
    ],
    "1": [
        ("全部", ""),
        ("古装仙侠短剧", "6"), ("年代穿越短剧", "7"), ("脑洞悬疑短剧", "8"),
        ("现代都市短剧", "9"), ("女频恋爱短剧", "10"), ("反转爽剧", "11"),
        ("其他短剧", "12"), ("擦边短剧", "66"),
    ],
    "19": [
        ("全部", ""),
        ("足球", "67"), ("篮球", "68"), ("台球", "69"), ("其他赛事", "70"), ("网球", "71"),
    ],
    "20": [
        ("全部", ""),
        ("AI漫剧", "72"),
    ],
}

_AREA_OPTIONS = [
    ("全部", ""), ("中国大陆", "zhongguodalu"), ("美国", "meiguo"), ("日本", "riben"),
    ("中国香港", "zhongguoxianggang"), ("英国", "yingguo"), ("韩国", "hanguo"),
    ("法国", "faguo"), ("中国台湾", "zhongguotaiwan"), ("加拿大", "jianada"),
    ("德国", "deguo"), ("印度", "yindu"), ("意大利", "yidali"), ("泰国", "taiguo"),
    ("西班牙", "xibanya"), ("澳大利亚", "aodaliya"), ("俄罗斯", "eluosi"),
    ("菲律宾", "feilvbin"), ("新加坡", "xinjiapo"), ("印度尼西亚", "yindunixiya"),
    ("马来西亚", "malaixiya"), ("越南", "yuenan"),
]

_YEAR_OPTIONS = [("全部", "")] + [(str(y), str(y)) for y in range(2026, 2014, -1)]

_GENRE_OPTIONS = [
    ("全部题材 ↗", ""), ("剧情", "juqing"), ("喜剧", "xiju"), ("足球", "zuqiu"),
    ("影视解说", "yingshijieshuo"), ("爱情", "aiqing"), ("动作", "dongzuo"),
    ("篮球", "lanqiu"), ("现代都市短剧", "xiandaidushiduanju"), ("惊悚", "jingsong"),
    ("动画", "donghua"), ("恐怖", "kongbu"), ("犯罪", "fanzui"),
    ("古装仙侠短剧", "guzhuangxianxiaduanju"), ("悬疑", "xuanyi"),
]

_LANG_OPTIONS = [
    ("全部", ""), ("普通话", "putonghua"), ("英语", "yingyu"), ("日语", "riyu"),
    ("粤语", "yueyu"), ("韩语", "hanyu"), ("法语", "fayu"), ("西班牙语", "xibanyayu"),
    ("德语", "deyu"), ("泰语", "taiyu"), ("意大利语", "yidaliyu"), ("俄语", "eyu"),
    ("印地语", "yindiyu"), ("菲律宾语", "feilvbinyu"), ("葡萄牙语", "putaoyayu"),
    ("阿拉伯语", "alaboyu"), ("波兰语", "bolanyu"), ("瑞典语", "ruidianyu"),
    ("印度尼西亚语", "yindunixiyayu"), ("土耳其语", "tuerqiyu"), ("丹麦语", "danmaiyu"),
    ("泰米尔语", "taimieryu"), ("荷兰语", "helanyu"), ("泰卢固语", "tailuguyu"),
    ("挪威语", "nuoweiyu"), ("越南语", "yuenanyu"), ("波斯语", "bosiyu"),
    ("无对白", "wuduibai"),
]


def _opts(pairs):
    return [{"n": n, "v": v} for n, v in pairs]


def _fallback_filters():
    out = {}
    for c in CLASSES:
        tid = c["type_id"]
        out[tid] = [
            {"key": "class", "name": "分类", "value": _opts(_CLASS_OPTIONS.get(tid, [("全部", "")]))},
            {"key": "area", "name": "地区", "value": _opts(_AREA_OPTIONS)},
            {"key": "year", "name": "年份", "value": _opts(_YEAR_OPTIONS)},
            {"key": "genre", "name": "题材", "value": _opts(_GENRE_OPTIONS)},
            {"key": "lang", "name": "语言", "value": _opts(_LANG_OPTIONS)},
        ]
    return out


# ===================== 通用清洗 / 解析工具 =====================
def _clean(s):
    try:
        s = _html.unescape(str(s or ""))
        s = re.sub(r'\s+', ' ', s).strip()
        return s
    except Exception:
        return ""


def _strip_tags(s):
    try:
        s = str(s or "")
        s = re.sub(r'<br\s*/?>', ' ', s, flags=re.I)
        s = re.sub(r'<[^>]+>', '', s)
        return _html.unescape(s)
    except Exception:
        return ""


def _clean_text(s):
    return _clean(_strip_tags(s))


def _int(s, default=0):
    try:
        m = re.search(r'-?\d+', str(s or '').replace(',', ''))
        return int(m.group(0)) if m else default
    except Exception:
        return default


def _attr(attrs, name):
    try:
        m = re.search(r'\b' + re.escape(name) + r'\s*=\s*["\']([^"\']*)["\']',
                      str(attrs or ''), re.I)
        return _html.unescape(m.group(1)) if m else ""
    except Exception:
        return ""


def _has_class(attrs, cls):
    try:
        return bool(re.search(r'class\s*=\s*["\'][^"\']*\b' + re.escape(cls) + r'\b',
                              str(attrs or ''), re.I))
    except Exception:
        return False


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


def _unescape_js(s):
    try:
        s = str(s or '')
        def _u(m):
            try:
                return chr(int(m.group(1), 16))
            except Exception:
                return m.group(0)
        s = re.sub(r'%u([0-9a-fA-F]{4})', _u, s)
        return urllib.parse.unquote(s)
    except Exception:
        return str(s or '')


def _decode_player_url(raw, encrypt):
    s = str(raw or "").strip()
    enc = str(encrypt if encrypt is not None else "0").strip()
    try:
        if enc == "1":
            return _unescape_js(s)
        if enc == "2":
            pad = '=' * ((4 - len(s) % 4) % 4)
            try:
                dec = base64.b64decode(s + pad).decode('utf-8', 'ignore')
            except Exception:
                dec = base64.b64decode(s + pad).decode('latin-1', 'ignore')
            return _unescape_js(dec)
    except Exception:
        pass
    return s


# 卡片
_RE_CARD = re.compile(
    r'<article\b[^>]*class\s*=\s*["\'][^"\']*\bfilm-card\b[^"\']*["\'][^>]*>([\s\S]*?)</article>',
    re.I)
_RE_IMG_TAG = re.compile(r'<img\b([^>]*)>', re.I)
_RE_H3_A = re.compile(r'<h3\b[^>]*>[\s\S]*?<a\b[^>]*>([\s\S]*?)</a>', re.I)
_RE_STATUS = re.compile(
    r'<span\b[^>]*class\s*=\s*["\'][^"\']*\bfilm-status\b[^"\']*["\'][^>]*>([\s\S]*?)</span>',
    re.I)
_RE_DETAIL_ID = re.compile(r'/voddetail/(\d+)\.html', re.I)
_RE_PAGE_COUNT = re.compile(r'第\s*\d+\s*/\s*(\d+)\s*页')
_RE_TITLE = re.compile(r'<title\b[^>]*>([\s\S]*?)</title>', re.I)
_RE_LAST_HREF = re.compile(r'<a\b([^>]*)>\s*末页\s*</a>', re.I)
_RE_VODPLAY = re.compile(r'/vodplay/(\d+)-(\d+)-(\d+)\.html', re.I)


class Spider(_BaseSpider):

    def getName(self):
        return NAME

    # ===================== 生命周期 =====================
    def init(self, extend=""):
        try:
            self.extend = json.loads(extend) if extend else {}
        except Exception:
            self.extend = {}
        self.site_url = HOST
        self._m51_sess = None
        self._filters_cache = None
        self._filters_warm_started = False
        self._filters_lock = threading.Lock()
        self._player_cache = {}
        self._last_search_ts = 0.0
        self.log("init: host=%s ua=Chrome126" % self.site_url)

    def destroy(self):
        try:
            if getattr(self, '_m51_sess', None) is not None:
                try:
                    self._m51_sess.close()
                except Exception:
                    pass
            self._m51_sess = None
            self._player_cache = {}
        except Exception:
            pass

    def close(self):
        self.destroy()

    def localProxy(self, param):
        return [200, "image/jpeg", b"", ""]

    def isVideoFormat(self, url):
        try:
            u = str(url or "").lower()
            return (".m3u8" in u or ".m3u" in u or ".mp4" in u or ".flv" in u)
        except Exception:
            return False

    def manualVideoCheck(self):
        return False

    def log(self, *a, **kw):
        try:
            print("[meili51]", *a)
        except Exception:
            pass

    def _ensure(self):
        if not hasattr(self, '_m51_sess'):
            self.init("")

    # ===================== 网络层 =====================
    def _get_session(self):
        self._ensure()
        if getattr(self, '_m51_sess', None) is not None:
            return self._m51_sess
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
                "Connection": "keep-alive",
            })
            adapter = requests.adapters.HTTPAdapter(
                pool_connections=8, pool_maxsize=8, max_retries=0)
            s.mount('http://', adapter)
            s.mount('https://', adapter)
            self._m51_sess = s
        except Exception as e:
            self.log("session init FAIL:", e)
            self._m51_sess = None
        return self._m51_sess

    def _reset_session(self):
        try:
            if getattr(self, '_m51_sess', None) is not None:
                self._m51_sess.close()
        except Exception:
            pass
        self._m51_sess = None

    def _abs_url(self, url):
        u = str(url or "").strip()
        if not u:
            return ""
        if u.startswith("//"):
            u = "https:" + u
        if u.startswith("http://") or u.startswith("https://"):
            return u
        if u.startswith("/"):
            return self.site_url + u
        return urllib.parse.urljoin(self.site_url + "/", u)

    def _get_html(self, url, tries=4, timeout=20):
        """站内页面 GET（无 Referer；失败重试，绝不抛异常）"""
        self._ensure()
        full = self._abs_url(url)
        last_err = ""
        for attempt in range(max(1, tries)):
            s = self._get_session()
            if s is None:
                return ""
            try:
                r = s.get(full, timeout=timeout, allow_redirects=True)
                try:
                    r.encoding = 'utf-8'
                except Exception:
                    pass
                text = r.text or ''
                code = getattr(r, 'status_code', 0)
                if code == 200 and text.strip():
                    return text
                last_err = "status=%s len=%d" % (code, len(text))
                if code in (403, 404, 408, 429, 500, 502, 503, 504):
                    # 站内搜索页/冷门页偶发瞬时 404「页面走丢了」, 重试可恢复, 不能当死链直接返回
                    time.sleep(0.9 + 0.8 * attempt)
                else:
                    time.sleep(0.4 + 0.4 * attempt)
            except Exception as e:
                last_err = "%s: %s" % (type(e).__name__, str(e)[:100])
                time.sleep(0.6 + 0.6 * attempt)
        self.log("GET FAIL %s -> %s" % (full[:120], last_err))
        return ""

    def _mirror_urls(self, url):
        """jimaoys 节点互为镜像(78-99 可用, 个别节点会被 WAF 临时 403/503),
        失败时按节点轮换同 path 的其它镜像, 不改写 path/query。"""
        try:
            p = urllib.parse.urlsplit(url)
            m = re.match(r'^jimaoys(\d+)\.com$', p.hostname or '', re.I)
            if not m:
                return [url]
            orig = int(m.group(1))
            order = [95, 96, 97, 98, 99, 78, 83, 82, 81, 80, 79, 84, 85, 86, 87, 88, 89, 90, 91, 92, 93, 94]
            nums = [orig] + [n for n in order if n != orig]
            return [urllib.parse.urlunsplit((p.scheme, 'jimaoys%d.com' % n, p.path, p.query, p.fragment)) for n in nums]
        except Exception:
            return [url]

    def _stream_get(self, url, tries=4, timeout=25):
        """CDN 直链/外链播放器 GET: 仅 Chrome UA, 绝不带 Referer;
        对 jimaoys 镜像节点 403/503 自动换节点重试(不把 94 等坏节点当死链)。"""
        self._ensure()
        full = self._abs_url(url)
        mirrors = self._mirror_urls(full)
        max_attempts = max(1, tries)
        if len(mirrors) > 1:
            max_attempts = max(max_attempts, min(len(mirrors), 6))
        last_err = ""
        try:
            import requests as _requests
        except Exception:
            _requests = None
        for attempt in range(max_attempts):
            target = mirrors[attempt % len(mirrors)] if mirrors else full
            if _requests is None:
                s = self._get_session()
                if s is None:
                    return None
                getter = lambda: s.get(target, headers={"User-Agent": UA}, timeout=timeout, allow_redirects=True)
            else:
                getter = lambda: _requests.get(target, headers={"User-Agent": UA}, timeout=timeout, allow_redirects=True)
            try:
                r = getter()
                try:
                    r.encoding = 'utf-8'
                except Exception:
                    pass
                text = r.text or ''
                code = getattr(r, 'status_code', 0)
                if code == 200 and text:
                    low = text[:300].lower()
                    if 'access_denied' in low and len(text) < 500:
                        last_err = "access_denied body"
                    else:
                        return r
                else:
                    last_err = "status=%s len=%d" % (code, len(text))
                if code in (403, 408, 429, 500, 502, 503, 504):
                    time.sleep(0.45 + 0.35 * attempt)
                else:
                    time.sleep(0.3 + 0.3 * attempt)
            except Exception as e:
                last_err = "%s: %s" % (type(e).__name__, str(e)[:100])
                time.sleep(0.5 + 0.4 * attempt)
        self.log("STREAM GET FAIL %s -> %s" % (full[:120], last_err))
        return None

    # ===================== 首页筛选面板（运行时解析 + 静态兜底 + 缓存） =====================
    def _filter_value(self, key, href, text):
        try:
            href = _html.unescape(str(href or ""))
            text = _clean_text(text)
            if key in ("area", "year", "lang"):
                if text == "全部" or not href:
                    return ""
                path = urllib.parse.urlsplit(self._abs_url(href)).path
                if '/vodshow/' in path:
                    tail = path.split('/vodshow/', 1)[1]
                    tail = tail.split('.html')[0]
                    tokens = tail.split('-')
                    idx = {'area': 1, 'lang': 4, 'year': 11}.get(key, -1)
                    if 0 <= idx < len(tokens) and tokens[idx]:
                        return urllib.parse.unquote(tokens[idx]).strip()
                if '/vodtype/' in path:
                    tail = path.split('/vodtype/', 1)[1].split('.html')[0]
                    tokens = tail.split('-')
                    # 兼容 /vodtype/2-1/area/x 已被上面 /vodshow 处理; 此处仅兜底
                    if key == 'year':
                        m = re.search(r'year/([^/]+)', path)
                        if m:
                            return urllib.parse.unquote(m.group(1))
                    if key == 'area':
                        m = re.search(r'area/([^/]+)', path)
                        if m:
                            return urllib.parse.unquote(m.group(1))
                    if key == 'lang':
                        m = re.search(r'lang/([^/]+)', path)
                        if m:
                            return urllib.parse.unquote(m.group(1))
                if key == 'year':
                    m = re.search(r'([0-9]{4})\.html$', path)
                    if m:
                        return m.group(1)
                return ""
            if key == "class":
                if text == "全部" or not href:
                    return ""
                m = re.search(r'/vodshow/(\d+)-', href) or re.search(r'/vodtype/(\d+)\.html', href)
                return m.group(1) if m else ""
            if key == "genre":
                if not href or text.startswith("全部"):
                    return ""
                path = urllib.parse.urlsplit(self._abs_url(href)).path
                if path == '/genre.html' or '/genre/' not in path:
                    return ""
                slug = path.split('/genre/', 1)[1].split('.html')[0].strip('/')
                return urllib.parse.unquote(slug)
        except Exception:
            return ""
        return ""

    def _parse_filter_rows(self, html):
        try:
            ms = re.search(
                r'<section\b[^>]*class\s*=\s*["\'][^"\']*\bfilters\b[^"\']*["\'][^>]*>([\s\S]*?)</section>',
                html or '', re.I)
            if not ms:
                return None
            sec = ms.group(1)
            starts = [m.start() for m in re.finditer(
                r'<div\b[^>]*class\s*=\s*["\'][^"\']*\bfilter-row\b[^"\']*["\'][^>]*>', sec, re.I)]
            if not starts:
                return None
            rows = []
            for i, st in enumerate(starts):
                en = starts[i + 1] if i + 1 < len(starts) else len(sec)
                block = sec[st:en]
                mname = re.search(r'<strong\b[^>]*>([\s\S]*?)</strong>', block, re.I)
                if not mname:
                    continue
                row_name = _clean_text(mname.group(1))
                key = {"分类": "class", "地区": "area", "年份": "year",
                       "题材": "genre", "语言": "lang"}.get(row_name)
                if not key:
                    continue
                opts = []
                seen = set()
                for am in re.finditer(r'<a\b([^>]*)>([\s\S]*?)</a>', block, re.I):
                    attrs, inner = am.group(1), am.group(2)
                    href = _attr(attrs, "href")
                    if not href:
                        continue
                    name = _clean_text(inner)
                    if not name:
                        continue
                    val = self._filter_value(key, href, name)
                    nkey = (name, val)
                    if nkey in seen:
                        continue
                    seen.add(nkey)
                    opts.append({"n": name, "v": val})
                if not opts:
                    continue
                if key == "class":
                    # TVBox 首项默认选中: 将站点排在最后的「全部」提到首位, 其余子类原序不变
                    all_items = [x for x in opts if x["v"] == "" and x["n"] == "全部"]
                    rest = [x for x in opts if not (x["v"] == "" and x["n"] == "全部")]
                    opts = (all_items[:1] or [{"n": "全部", "v": ""}]) + rest
                rows.append({"key": key, "name": row_name, "value": opts})
            return rows if rows else None
        except Exception as e:
            self.log("parse filter rows ERR:", e)
            return None

    def _warm_filters_async(self):
        if getattr(self, '_filters_warm_started', False):
            return
        self._filters_warm_started = True

        def worker():
            out = {}
            try:
                import requests as _rq
                for c in CLASSES:
                    tid = c["type_id"]
                    try:
                        s = _rq.Session()
                        s.headers.update({"User-Agent": UA, "Accept-Language": "zh-CN,zh;q=0.9"})
                        r = s.get(HOST + "/vodtype/" + tid + ".html",
                                  timeout=(4.0, 8.0), allow_redirects=True)
                        try:
                            r.encoding = 'utf-8'
                        except Exception:
                            pass
                        groups = self._parse_filter_rows(r.text or '')
                        if groups:
                            out[tid] = groups
                        s.close()
                    except Exception as e:
                        self.log("warm filters tid=%s ERR: %s" % (tid, str(e)[:80]))
            except Exception as e:
                self.log("warm filters import ERR:", e)
            try:
                if out:
                    merged = _fallback_filters()
                    for tid, groups in out.items():
                        merged[tid] = groups
                    with self._filters_lock:
                        self._filters_cache = merged
                    self.log("filters refreshed tids=%s" % ",".join(sorted(out.keys())))
            except Exception as e:
                self.log("warm filters merge ERR:", e)

        try:
            t = threading.Thread(target=worker)
            t.daemon = True
            t.start()
        except Exception as e:
            self.log("warm filters thread ERR:", e)

    # ===================== 卡片解析 =====================
    def _extract_cards(self, html):
        videos = []
        seen = set()
        if not html:
            return videos
        for m in _RE_CARD.finditer(html):
            blk = m.group(1)
            hm = _RE_DETAIL_ID.search(blk)
            if not hm:
                continue
            vid = hm.group(1)
            if vid in seen:
                continue
            seen.add(vid)
            tm = _RE_H3_A.search(blk)
            name = _clean_text(tm.group(1)) if tm else ""
            pic = ""
            im = _RE_IMG_TAG.search(blk)
            if im:
                attrs = im.group(1)
                pic = _attr(attrs, "src") or _attr(attrs, "data-original") or _attr(attrs, "data-src")
            if not name:
                ma = re.search(r'<img\b[^>]*alt\s*=\s*["\']([^"\']*)["\']', blk, re.I)
                name = _clean(_attr(ma.group(0), "alt")) if ma else ""
            if not name:
                name = "影片" + vid
            if not pic:
                pic = DEFAULT_PIC
            elif pic.startswith("//"):
                pic = "https:" + pic
            elif pic.startswith("/"):
                pic = HOST + pic
            rm = _RE_STATUS.search(blk)
            remark = _clean_text(rm.group(1)) if rm else ""
            videos.append({
                "vod_id": vid,
                "vod_name": name[:120],
                "vod_pic": pic,
                "vod_remarks": remark,
                "vod_subtitle": "",
            })
        return videos

    # ===================== 分页/总数 =====================
    def _pagecount(self, html):
        try:
            if not html:
                return 1
            m = _RE_PAGE_COUNT.search(html)
            if m:
                n = _int(m.group(1), 1)
                return n if n >= 1 else 1
            lm = _RE_LAST_HREF.search(html)
            if lm:
                href = _attr(lm.group(1), "href")
                m2 = re.search(r'-(\d+)\.html(?:\?|$)', href) or re.search(r'/(\d+)/?$', href)
                if m2:
                    n = _int(m2.group(1), 1)
                    return n if n >= 1 else 1
            return 1
        except Exception:
            return 1

    def _display_total(self, html):
        """站点标题里明确显示的总数: 共N部 / （N部）"""
        try:
            mt = _RE_TITLE.search(html or "")
            if not mt:
                return None
            title = _clean_text(mt.group(1))
            m = re.search(r'共\s*([\d,]+)\s*部', title)
            if not m:
                m = re.search(r'[（(]\s*([\d,]+)\s*部\s*[）)]', title)
            if m:
                return _int(m.group(1), 0)
        except Exception:
            pass
        return None

    def _extract_last_page_digits(self, html):
        try:
            m = _RE_PAGE_COUNT.search(html or '')
            if m:
                return _int(m.group(1), 1)
            lm = _RE_LAST_HREF.search(html or '')
            if lm:
                href = _attr(lm.group(1), "href")
                mm = re.search(r'-(\d+)\.html', href)
                if mm:
                    return _int(mm.group(1), 1)
        except Exception:
            pass
        return 1

    # ===================== 分类/筛选 URL 构造 =====================
    def _norm_ext(self, extend):
        if isinstance(extend, str):
            try:
                extend = json.loads(extend)
            except Exception:
                extend = {}
        if not isinstance(extend, dict):
            extend = {}
        out = {}
        for k, v in extend.items():
            sv = str(v if v is not None else "").strip()
            if sv in ("", "全部", "全部题材 ↗", "全部题材"):
                continue
            out[str(k)] = sv
        return out

    def _build_category_url(self, tid, ext, page):
        ext = ext or {}
        page = max(1, _int(page, 1))
        genre = str(ext.get("genre") or "").strip()
        if genre:
            slug = urllib.parse.quote(genre, safe='')
            if page <= 1:
                return self.site_url + "/genre/" + slug + ".html"
            return self.site_url + "/genre/" + slug + "-" + str(page) + ".html"
        base_tid = str(ext.get("class") or tid or "").strip()
        if not re.match(r'^\d+$', base_tid):
            m = re.search(r'(\d+)', str(tid or ''))
            base_tid = m.group(1) if m else "1"
        area = str(ext.get("area") or "").strip()
        lang = str(ext.get("lang") or "").strip()
        year = str(ext.get("year") or "").strip()
        if not area and not lang and not year:
            if page <= 1:
                return self.site_url + "/vodtype/" + base_tid + ".html"
            return self.site_url + "/vodtype/" + base_tid + "-" + str(page) + ".html"
        url = self.site_url + "/vodtype/" + base_tid + "-" + str(page)
        if area:
            url += "/area/" + urllib.parse.quote(area, safe='')
        if lang:
            url += "/lang/" + urllib.parse.quote(lang, safe='')
        if year:
            url += "/year/" + urllib.parse.quote(year, safe='')
        return url + ".html"

    def _build_search_url(self, keyword, page):
        kw = urllib.parse.quote(str(keyword or "").strip(), safe='')
        return self.site_url + "/vodsearch/" + kw + "----------" + str(page) + "---.html"

    # ===================== 契约方法: 首页 =====================
    def homeContent(self, filter=False):
        try:
            # 首屏零网络：立即返回实测静态筛选面板，同时后台线程拉取线上面板刷新
            self._ensure()
            self._warm_filters_async()
            filters = None
            try:
                with self._filters_lock:
                    filters = self._filters_cache
            except Exception:
                filters = None
            if not isinstance(filters, dict) or not filters:
                filters = _fallback_filters()
            return {"class": [dict(c) for c in CLASSES], "filters": filters}
        except Exception as e:
            self.log("homeContent ERR:", e)
            return {"class": [dict(c) for c in CLASSES], "filters": _fallback_filters()}

    def homeVideoContent(self):
        try:
            self._ensure()
            html = self._get_html(self.site_url + "/", tries=4, timeout=25)
            videos = self._extract_cards(html)
            if not videos:
                html2 = self._get_html(self.site_url + "/vod/index.html", tries=3, timeout=25)
                videos = self._extract_cards(html2)
            self.log("home cards=%d" % len(videos))
            return {"list": videos}
        except Exception as e:
            self.log("homeVideoContent ERR:", e)
            return {"list": []}

    # ===================== 契约方法: 分类/筛选 =====================
    def categoryContent(self, tid, pg, filter=False, extend=None):
        try:
            self._ensure()
            page = max(1, _int(pg, 1))
            ext = self._norm_ext(extend)
            genre = str(ext.get("genre") or "").strip()
            limit = GENRE_LIMIT if genre else SHOW_LIMIT
            url = self._build_category_url(tid, ext, page)
            self.log("category tid=%s page=%s ext=%s url=%s" % (tid, page, ext, url))
            html = self._get_html(url, tries=4, timeout=25)
            videos = self._extract_cards(html)
            pagecount = self._pagecount(html) if html else 1
            if pagecount < 1:
                pagecount = 1

            shown_total = self._display_total(html) if html else None
            total = None
            if shown_total is not None and shown_total > 0:
                total = shown_total
            elif videos:
                if pagecount <= 1:
                    total = len(videos) if page == 1 else (page - 1) * limit + len(videos)
                elif page == pagecount:
                    total = (pagecount - 1) * limit + len(videos)
                else:
                    tail_url = self._build_category_url(tid, ext, pagecount)
                    tail_html = self._get_html(tail_url, tries=3, timeout=25)
                    if tail_html:
                        tail_cards = self._extract_cards(tail_html)
                        tail_n = len(tail_cards)
                    else:
                        tail_n = len(videos)
                        self.log("  tail fetch FAIL page=%s, fallback tail_n=%d" % (pagecount, tail_n))
                    total = (pagecount - 1) * limit + tail_n
            else:
                total = 0

            # 若筛选页/尾页当前为空但标题有显示总数(例如翻过末页), total 保留显示数; 否则空页给 0/既有总数
            if total is None:
                total = 0
            self.log("  cards=%d pagecount=%d total=%s limit=%d" % (
                len(videos), pagecount, total, limit))
            return {"list": videos, "page": page, "pagecount": pagecount,
                    "limit": limit, "total": total}
        except Exception as e:
            self.log("categoryContent ERR:", e)
            return {"list": [], "page": 1, "pagecount": 1,
                    "limit": SHOW_LIMIT, "total": 0}

    # ===================== 契约方法: 搜索 =====================
    def _search_fetch(self, kw, page):
        now = time.time()
        gap = 0.5 - (now - getattr(self, '_last_search_ts', 0.0))
        if gap > 0:
            time.sleep(gap)
        self._last_search_ts = time.time()
        url = self._build_search_url(kw, page)
        html = self._get_html(url, tries=5, timeout=28)
        return html, self._extract_cards(html)

    def _search_once(self, key, pg):
        page = max(1, _int(pg, 1))
        kw = str(key or "").strip()
        if not kw:
            return {"list": [], "page": 1, "pagecount": 1,
                    "limit": SEARCH_LIMIT, "total": 0}
        html, videos = self._search_fetch(kw, page)
        pagecount = self._pagecount(html) if html else 1
        if pagecount < 1:
            pagecount = 1
        if not videos:
            return {"list": [], "page": page, "pagecount": pagecount,
                    "limit": SEARCH_LIMIT, "total": 0}
        if pagecount <= 1:
            total = len(videos) if page == 1 else (page - 1) * SEARCH_LIMIT + len(videos)
        elif page == pagecount:
            total = (pagecount - 1) * SEARCH_LIMIT + len(videos)
        else:
            tail_url = self._build_search_url(kw, pagecount)
            tail_html = self._get_html(tail_url, tries=4, timeout=28)
            if tail_html:
                tail_n = len(self._extract_cards(tail_html))
            else:
                tail_n = len(videos)
                self.log("  search tail FAIL page=%s fallback tail_n=%d" % (pagecount, tail_n))
            total = (pagecount - 1) * SEARCH_LIMIT + tail_n
        self.log("search kw=%s page=%s cards=%d pagecount=%d total=%d" % (
            kw, page, len(videos), pagecount, total))
        return {"list": videos, "page": page, "pagecount": pagecount,
                "limit": SEARCH_LIMIT, "total": total}

    def searchContent(self, key, quick=False, pg="1"):
        try:
            self._ensure()
            return self._search_once(key, pg)
        except Exception as e:
            self.log("searchContent ERR:", e)
            return {"list": [], "page": 1, "pagecount": 1,
                    "limit": SEARCH_LIMIT, "total": 0}

    def searchContentPage(self, key, quick=False, pg="1"):
        return self.searchContent(key, quick, pg)

    # ===================== 详情解析工具 =====================
    def _parse_chip_nav(self, block):
        out = []
        for am in re.finditer(r'<a\b([^>]*)>([\s\S]*?)</a>', block or '', re.I):
            attrs, inner = am.group(1), am.group(2)
            if not _has_class(attrs, "chip"):
                continue
            out.append({"href": _attr(attrs, "href"), "text": _clean_text(inner)})
        return out

    def _parse_credits(self, html):
        meta = {}
        m = re.search(
            r'<dl\b[^>]*class\s*=\s*["\'][^"\']*\bcredits\b[^"\']*["\'][^>]*>([\s\S]*?)</dl>',
            html or '', re.I)
        if not m:
            return meta
        blk = m.group(1)
        for dm in re.finditer(r'<div\b[^>]*>(.*?)</div>', blk, re.I | re.S):
            inner = dm.group(1)
            lm = re.search(r'<dt\b[^>]*>([\s\S]*?)</dt>', inner, re.I)
            vm = re.search(r'<dd\b[^>]*>([\s\S]*?)</dd>', inner, re.I)
            if not lm or not vm:
                continue
            label = _clean_text(lm.group(1)).rstrip("：:")
            rawval = vm.group(1)
            anchors = [_clean_text(x) for x in re.findall(r'<a\b[^>]*>([\s\S]*?)</a>', rawval, re.I)]
            anchors = [x for x in anchors if x]
            if anchors:
                val = ", ".join(anchors)
            else:
                val = _clean_text(rawval)
            if label in ("导演", "演员", "主演"):
                val = _join_names(val)
            if label and val:
                meta[label] = val
        return meta

    def _parse_line_tabs(self, html):
        out = []
        if not html:
            return out
        mb = re.search(
            r'<nav\b[^>]*class\s*=\s*["\'][^"\']*\bline-tabs\b[^"\']*["\'][^>]*>([\s\S]*?)</nav>',
            html, re.I)
        scan = mb.group(1) if mb else html
        seen_sid = set()
        for am in re.finditer(r'<a\b([^>]*)>([\s\S]*?)</a>', scan, re.I):
            attrs, inner = am.group(1), am.group(2)
            if not _has_class(attrs, "line-tab"):
                continue
            href = _attr(attrs, "href")
            hm = _RE_VODPLAY.search(href)
            if not hm:
                continue
            vid, sid, nid = hm.group(1), hm.group(2), hm.group(3)
            if sid in seen_sid:
                continue
            seen_sid.add(sid)
            nm = re.search(
                r'<span\b[^>]*class\s*=\s*["\'][^"\']*\bline-tab-name\b[^"\']*["\'][^>]*>([\s\S]*?)</span>',
                inner, re.I)
            if nm:
                name = _clean_text(nm.group(1))
            else:
                name = _clean_text(inner)
                name = re.sub(r'\s*\d+\s*$', '', name).strip()
            cm = re.search(
                r'<span\b[^>]*class\s*=\s*["\'][^"\']*\bline-tab-count\b[^"\']*["\'][^>]*>([\s\S]*?)</span>',
                inner, re.I)
            count = _int(_clean_text(cm.group(1)), 0) if cm else 0
            active = bool(re.search(r'class\s*=\s*["\'][^"\']*\bactive\b', attrs, re.I))
            out.append({
                "name": name or ("线路" + sid),
                "sid": sid,
                "vid": vid,
                "href": "/vodplay/%s-%s-1.html" % (vid, sid),
                "count": count,
                "active": active,
            })
        return out

    def _parse_episodes(self, html, sid_filter=None):
        out = []
        seen = set()
        if not html:
            return out
        for am in re.finditer(r'<a\b([^>]*)>([\s\S]*?)</a>', html, re.I):
            attrs, inner = am.group(1), am.group(2)
            if not _has_class(attrs, "episode"):
                continue
            href = _attr(attrs, "href")
            hm = _RE_VODPLAY.search(href)
            if not hm:
                continue
            vid, sid, nid = hm.group(1), hm.group(2), hm.group(3)
            if sid_filter is not None and str(sid) != str(sid_filter):
                continue
            label = _clean_text(inner)
            if not label:
                continue
            key = (sid, nid)
            if key in seen:
                continue
            seen.add(key)
            out.append({
                "label": label,
                "href": "/vodplay/%s-%s-%s.html" % (vid, sid, nid),
                "vid": vid,
                "sid": sid,
                "nid": nid,
            })
        return out

    def _fetch_line_episodes(self, vid, tab, active_sid, detail_eps):
        sid = tab["sid"]
        if str(sid) == str(active_sid) and detail_eps:
            return detail_eps
        url = self._abs_url(tab["href"])
        for attempt in range(2):
            page = self._get_html(url, tries=3, timeout=25)
            eps = self._parse_episodes(page, sid)
            if not eps:
                eps = self._parse_episodes(page)
            if eps:
                return eps
            time.sleep(0.5 + attempt * 0.5)
        # 线路页偶发失败时, 用站点 line-tab-count 与当前线路选集一一换 sid 兜底
        cnt = _int(tab.get("count"), 0)
        if cnt and detail_eps and cnt == len(detail_eps):
            out = []
            for ep in detail_eps:
                out.append({
                    "label": ep["label"],
                    "href": "/vodplay/%s-%s-%s.html" % (vid, sid, ep["nid"]),
                    "vid": vid,
                    "sid": sid,
                    "nid": ep["nid"],
                })
            return out
        return []

    # ===================== 契约方法: 详情 =====================
    def detailContent(self, ids):
        try:
            self._ensure()
            raw = ""
            if isinstance(ids, (list, tuple)) and ids:
                raw = str(ids[0])
            elif ids:
                raw = str(ids)
            raw = raw.strip()
            if not raw:
                return {"list": []}
            vm = re.search(r'/voddetail/(\d+)\.html', raw)
            if vm:
                vid = vm.group(1)
            else:
                vm2 = re.search(r'(\d+)', raw)
                vid = vm2.group(1) if vm2 else raw
            detail_url = self.site_url + "/voddetail/" + vid + ".html"
            self.log("detail: %s" % detail_url)
            html = self._get_html(detail_url, tries=4, timeout=25)
            if not html:
                return {"list": []}

            # 片名
            name = ""
            mh = re.search(r'<h1\b[^>]*>([\s\S]*?)</h1>', html, re.I)
            if mh:
                name = _clean_text(mh.group(1))
            if not name:
                mt = _RE_TITLE.search(html)
                if mt:
                    name = _clean_text(mt.group(1)).split('免费')[0].strip('《》 ')
            name = name or vid

            # 封面
            pic = ""
            mp = re.search(
                r'<div\b[^>]*class\s*=\s*["\'][^"\']*\bdetail-poster\b[^"\']*["\'][^>]*>([\s\S]*?)</div>',
                html, re.I)
            if mp:
                im = _RE_IMG_TAG.search(mp.group(1))
                if im:
                    pic = _attr(im.group(1), "src") or _attr(im.group(1), "data-original") or _attr(im.group(1), "data-src")
            if not pic:
                mo = re.search(r'<meta\b[^>]*property\s*=\s*["\']og:image["\'][^>]*content\s*=\s*["\']([^"\']+)["\']', html, re.I)
                if not mo:
                    mo = re.search(r'<meta\b[^>]*content\s*=\s*["\']([^"\']+)["\'][^>]*property\s*=\s*["\']og:image["\']', html, re.I)
                if mo:
                    pic = mo.group(1)
            if not pic:
                pic = DEFAULT_PIC
            elif pic.startswith("//"):
                pic = "https:" + pic
            elif pic.startswith("/"):
                pic = self.site_url + pic

            # 别名 + 更新时间 -> vod_subtitle
            alt = ""
            ma = re.search(
                r'<p\b[^>]*class\s*=\s*["\'][^"\']*\bdetail-subtitle\b[^"\']*["\'][^>]*>([\s\S]*?)</p>',
                html, re.I)
            if ma:
                alt = _clean_text(ma.group(1))
            update_at = ""
            mu = re.search(
                r'<p\b[^>]*class\s*=\s*["\'][^"\']*\bnf-dateupdate\b[^"\']*["\'][^>]*>([\s\S]*?)</p>',
                html, re.I)
            if mu:
                update_at = _clean_text(mu.group(1))
            if not update_at:
                mm = re.search(r'<meta\b[^>]*name\s*=\s*["\']dateUpdate["\'][^>]*content\s*=\s*["\']([^"\']+)["\']', html, re.I)
                if mm:
                    update_at = "更新时间：" + mm.group(1)
            sub_parts = []
            if alt:
                sub_parts.append(alt)
            if update_at:
                sub_parts.append(update_at)
            subtitle = " · ".join(sub_parts)

            # 评分
            score = ""
            ms = re.search(
                r'<span\b[^>]*class\s*=\s*["\'][^"\']*\bscore-badge\b[^"\']*["\'][^>]*>\s*([0-9]+(?:\.[0-9]+)?)',
                html, re.I)
            if ms:
                score = ms.group(1)
            if not score:
                ms2 = re.search(r'"ratingValue"\s*:\s*"([0-9]+(?:\.[0-9]+)?)"', html)
                if ms2:
                    score = ms2.group(1)
            if score in ("0", "0.0"):
                score = ""

            # chip-nav: 分类/年份/地区/语言/状态 + 同题材标签
            category_name, year, area, lang_chip, remarks = "", "", "", "", ""
            tags = []
            mc = re.search(
                r'<div\b[^>]*class\s*=\s*["\'][^"\']*\bchip-nav\b[^"\']*["\'][^>]*>([\s\S]*?)</div>',
                html, re.I)
            if mc:
                main_chip_block = mc.group(1)
                for chip in self._parse_chip_nav(main_chip_block):
                    href, text = chip["href"], chip["text"]
                    if '/vodtype/' in href:
                        if not category_name:
                            category_name = text
                    elif '/vodshow/' in href:
                        path = urllib.parse.urlsplit(self._abs_url(href)).path
                        tail = path.split('/vodshow/', 1)[1].split('.html')[0]
                        tokens = tail.split('-')
                        if len(tokens) >= 12:
                            if tokens[11] and not year:
                                year = text if re.fullmatch(r'\d{4}', text) else urllib.parse.unquote(tokens[11])
                            elif tokens[1] and not area:
                                area = text or urllib.parse.unquote(tokens[1])
                            elif tokens[4] and not lang_chip:
                                lang_chip = text or urllib.parse.unquote(tokens[4])
                        if not year and re.fullmatch(r'\d{4}', text):
                            year = text
                ma2 = re.search(
                    r'<span\b[^>]*class\s*=\s*["\'][^"\']*\baccent\b[^"\']*["\'][^>]*>([\s\S]*?)</span>',
                    main_chip_block, re.I)
                if ma2:
                    remarks = _clean_text(ma2.group(1))
            # SAME TAG 板块的题材标签（按真实 section 块定位, 避免跨 section 误取主 chip-nav）
            tags = []
            for sm in re.finditer(r'<section\b[^>]*>([\s\S]*?)</section>', html, re.I):
                sec_inner = sm.group(1)
                if ('SAME TAG' not in sec_inner and '同题材' not in sec_inner):
                    continue
                tb = re.search(
                    r'<div\b[^>]*class\s*=\s*["\'][^"\']*\bchip-nav\b[^"\']*["\'][^>]*>([\s\S]*?)</div>',
                    sec_inner, re.I)
                if tb:
                    for sm2 in re.finditer(
                            r'<span\b[^>]*class\s*=\s*["\'][^"\']*\bchip\b[^"\']*["\'][^>]*>([\s\S]*?)</span>',
                            tb.group(1), re.I):
                        t = _clean_text(sm2.group(1))
                        if t:
                            tags.append(t)
                break

            credits = self._parse_credits(html)
            director = credits.get("导演", "")
            actor = credits.get("演员", "") or credits.get("主演", "")
            lang_credit = credits.get("语言", "")
            if not lang_chip:
                lang_chip = lang_credit
            if not year:
                me = re.search(r'THE\s+STORY\s*/\s*(\d{4})', html, re.I)
                if me:
                    year = me.group(1)
            if not area:
                area = ""

            # 简介：section.story p 全文优先，detail-summary 兜底
            intro = ""
            ms2 = re.search(
                r'<section\b[^>]*class\s*=\s*["\'][^"\']*\bstory\b[^"\']*["\'][^>]*>([\s\S]*?)</section>',
                html, re.I)
            if ms2:
                paras = re.findall(r'<p\b[^>]*>([\s\S]*?)</p>', ms2.group(1), re.I)
                if paras:
                    intro = _clean(" ".join(_strip_tags(p) for p in paras))
                else:
                    intro = _clean(_strip_tags(ms2.group(1)))
            if not intro:
                ms3 = re.search(
                    r'<p\b[^>]*class\s*=\s*["\'][^"\']*\bdetail-summary\b[^"\']*["\'][^>]*>([\s\S]*?)</p>',
                    html, re.I)
                if ms3:
                    intro = _clean(_strip_tags(ms3.group(1)))
            if intro in ("暂无简介", "暂无介绍", "暂无"):
                intro = ""
            content = INTRO_PREFIX + ("\n" + intro if intro else "")

            # 线路与选集
            tabs = self._parse_line_tabs(html)
            active_sid = ""
            for t in tabs:
                if t.get("active"):
                    active_sid = t["sid"]
                    break
            if not active_sid and tabs:
                active_sid = tabs[0]["sid"]
            detail_eps = self._parse_episodes(html, active_sid) if active_sid else []
            if not detail_eps and tabs:
                detail_eps = self._parse_episodes(html)

            play_from = []
            play_urls = []
            if tabs:
                for t in tabs:
                    eps = self._fetch_line_episodes(vid, t, active_sid, detail_eps)
                    if not eps:
                        self.log("  line %s sid=%s episodes empty" % (t.get("name"), t.get("sid")))
                        continue
                    ep_strs = []
                    used = set()
                    for ep in eps:
                        token = ep["href"]
                        if token in used:
                            continue
                        used.add(token)
                        ep_strs.append("%s$%s" % (ep["label"], token))
                    play_from.append(t["name"])
                    play_urls.append("#".join(ep_strs))
            else:
                # 极端兜底：无 line-tabs 时按详情页 episode 链默认单线
                all_eps = self._parse_episodes(html)
                if all_eps:
                    play_from.append("默认线路")
                    play_urls.append("#".join("%s$%s" % (e["label"], e["href"]) for e in all_eps))

            if not play_from:
                self.log("  detail no play lines: %s" % detail_url)
                # 仍返回详情元信息? 按契约详情 list 可无 play; 交壳子嗅探无意义; 给空
                return {"list": []}

            if not remarks:
                remarks = "%d条线路" % len(play_from)

            vclass_items = []
            if category_name:
                vclass_items.append(category_name)
            for t in tags:
                if t not in vclass_items:
                    vclass_items.append(t)
            vclass = ",".join(vclass_items)

            return {"list": [{
                "vod_id": vid,
                "vod_name": name,
                "vod_pic": pic,
                "vod_content": content,
                "vod_actor": actor,
                "vod_director": director,
                "vod_year": year,
                "vod_area": area,
                "vod_class": vclass,
                "vod_lang": lang_chip,
                "vod_score": score,
                "vod_subtitle": subtitle,
                "vod_remarks": remarks,
                "vod_play_from": "$$$".join(play_from),
                "vod_play_url": "$$$".join(play_urls),
            }]}
        except Exception as e:
            self.log("detailContent ERR:", e)
            return {"list": []}

    # ===================== 播放解析 =====================
    def _extract_player(self, html):
        try:
            m = re.search(r'player_aaaa\s*=\s*', html or '')
            if not m:
                return {}
            i = html.find('{', m.end())
            if i < 0:
                return {}
            depth, in_str, esc = 0, False, False
            for j in range(i, len(html)):
                c = html[j]
                if in_str:
                    if esc:
                        esc = False
                    elif c == '\\':
                        esc = True
                    elif c == '"':
                        in_str = False
                    continue
                if c == '"':
                    in_str = True
                elif c == '{':
                    depth += 1
                elif c == '}':
                    depth -= 1
                    if depth == 0:
                        raw = html[i:j + 1]
                        try:
                            return json.loads(raw)
                        except Exception as e:
                            self.log("player JSON parse FAIL:", e)
                            return {}
        except Exception as e:
            self.log("extract_player ERR:", e)
        return {}

    def _extract_boot_sources(self, page_html):
        try:
            if not page_html:
                return []
            m = re.search(
                r'<script\b[^>]*id\s*=\s*["\']share-boot["\'][^>]*>([\s\S]*?)</script>',
                page_html, re.I)
            if not m:
                m = re.search(
                    r'<script\b[^>]*share-boot[^>]*>([\s\S]*?)</script>',
                    page_html, re.I)
            if not m:
                return []
            raw = _html.unescape(m.group(1)).strip()
            try:
                boot = json.loads(raw)
            except Exception:
                raw2 = raw.replace('\\/', '/')
                boot = json.loads(raw2)
            srcs = boot.get("sources") if isinstance(boot, dict) else None
            out = []
            if isinstance(srcs, list):
                for x in srcs:
                    if isinstance(x, dict):
                        u = str(x.get("url") or "").strip()
                        if u:
                            out.append(u)
            return out
        except Exception as e:
            self.log("boot sources ERR:", e)
            return []

    def _resolve_m3u8(self, candidate_url):
        """探测候选直链: 媒体/母带 m3u8 均返回可播绝对 URL; 失败返回空"""
        try:
            r = self._stream_get(candidate_url, tries=4, timeout=25)
            if r is None:
                return ""
            text = (r.text or '').strip()
            final_url = getattr(r, 'url', '') or candidate_url
            ctype = (r.headers.get('content-type') or '').lower()
            if not text:
                return ""
            if '#EXTM3U' not in text[:200].upper():
                # 可能不是 m3u8(HTML/JSON); 若页面内嵌 share-boot 交 caller 不处理
                return ""
            if '#EXT-X-STREAM-INF' in text:
                # 母带: 按契约解析首条子流并绝对化; 优先探测首条可访问子流
                lines = [x.strip() for x in text.splitlines() if x.strip()]
                child_lines = []
                for ln in lines:
                    if ln.startswith('#') or ln.startswith('//'):
                        if ln.startswith('//'):
                            child_lines.append('https:' + ln)
                        continue
                    child_lines.append(ln)
                if not child_lines:
                    return ""
                first_ok = ""
                for child in child_lines[:4]:
                    abs_child = urllib.parse.urljoin(final_url, child)
                    cr = self._stream_get(abs_child, tries=2, timeout=20)
                    if cr is not None and '#EXTM3U' in (cr.text or '')[:200].upper():
                        return getattr(cr, 'url', '') or abs_child
                    if not first_ok:
                        first_ok = abs_child
                    time.sleep(0.2)
                return first_ok
            # 媒体 m3u8: 直接返回最终 URL (保持 UA-only)
            return final_url
        except Exception as e:
            self.log("resolve m3u8 ERR %s -> %s" % (str(candidate_url)[:100], str(e)[:100]))
            return ""

    def _resolve_media(self, raw_url, from_flag=""):
        try:
            raw_url = self._abs_url(raw_url)
            if not raw_url:
                return ""
            lower = urllib.parse.urlsplit(raw_url).path.lower()
            from_low = str(from_flag or '').lower()
            candidates = []
            # 外链播放器页: jlplayer / /s/<hash> 或非媒体页面 -> 取 share-boot sources 原序
            if ('/s/' in lower or from_low in ('jlplayer',) or
                    not any(lower.endswith(ext) for ext in ('.m3u8', '.m3u', '.mp4', '.flv'))):
                sr = self._stream_get(raw_url, tries=4, timeout=25)
                page = (sr.text or '') if sr is not None else ''
                srcs = self._extract_boot_sources(page)
                if srcs:
                    candidates.extend(srcs)
                    self.log("  boot sources=%d" % len(srcs))
                # 若页面本身其实是 m3u8 或直链, 也加入候选
                if not candidates:
                    candidates.append(raw_url)
            else:
                candidates.append(raw_url)
            # 去重保序
            uniq = []
            for u in candidates:
                au = self._abs_url(u)
                if au and au not in uniq:
                    uniq.append(au)
            for cand in uniq:
                media = self._resolve_m3u8(cand)
                if media:
                    self.log("  media=%s" % media[:160])
                    return media
            # 兜底: smart 线路全部镜像都抽风时, 同 hash 的 line1/line2 仍可播
            mh = re.search(r'/public/playback/([0-9a-fA-F]+)/smart\.m3u8', raw_url)
            if mh:
                hsh = mh.group(1)
                for ln in ('line1', 'line2'):
                    bu = 'https://jimaoys83.com/public/playback/%s/lines/%s.m3u8' % (hsh, ln)
                    media = self._resolve_m3u8(bu)
                    if media:
                        self.log("  smart fallback %s -> %s" % (ln, media[:160]))
                        return media
            return ""
        except Exception as e:
            self.log("resolve media ERR:", e)
            return ""

    def playerContent(self, flag, id, vipFlags=None):
        play_page_url = ""
        try:
            self._ensure()
            if isinstance(id, dict):
                id = id.get('url') or id.get('playUrl') or ''
            raw = str(id or '').strip()
            if not raw:
                return {"parse": 1, "playUrl": "", "url": "",
                        "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}
            # 直链标识直接按播放页 URL 处理
            if '/vodplay/' in raw:
                pm = _RE_VODPLAY.search(raw)
                play_page_url = self._abs_url(raw if raw.startswith('http') else '/vodplay/' + raw.split('/vodplay/', 1)[1])
            elif re.match(r'^\d+-\d+-\d+\.html$', raw):
                play_page_url = self.site_url + "/vodplay/" + raw
            elif raw.startswith('http://') or raw.startswith('https://'):
                # 兼容外部直接传已解析 URL
                play_page_url = raw
            else:
                play_page_url = self._abs_url(raw)

            # 检查播放缓存
            cache_key = (str(flag or ''), raw)
            now = time.time()
            cache = getattr(self, '_player_cache', {}) or {}
            hit = cache.get(cache_key)
            if hit and (now - hit[0]) < 600:
                return {"parse": 0, "playUrl": "", "url": hit[1],
                        "header": {"User-Agent": UA}}

            if '/vodplay/' not in play_page_url:
                # 不是播放页(可能收到了已解析直链), 尝试直接探测
                media = self._resolve_media(play_page_url, flag)
                if media:
                    return {"parse": 0, "playUrl": "", "url": media,
                            "header": {"User-Agent": UA}}
                return {"parse": 1, "playUrl": "", "url": play_page_url,
                        "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}

            self.log("player: %s flag=%s" % (play_page_url, flag))
            html = self._get_html(play_page_url, tries=4, timeout=25)
            conf = self._extract_player(html)
            if not conf:
                self.log("  player_aaaa missing")
                return {"parse": 1, "playUrl": "", "url": play_page_url,
                        "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}
            enc = conf.get("encrypt", 0)
            raw_play = _decode_player_url(conf.get("url", ""), enc)
            from_flag = str(conf.get("from") or "").strip()
            if not raw_play:
                self.log("  player url empty")
                return {"parse": 1, "playUrl": "", "url": play_page_url,
                        "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}
            media = self._resolve_media(raw_play, from_flag)
            if media:
                try:
                    if not hasattr(self, '_player_cache') or not isinstance(self._player_cache, dict):
                        self._player_cache = {}
                    self._player_cache[cache_key] = (time.time(), media)
                except Exception:
                    pass
                self.log("  => parse:0 from=%s url=%s" % (from_flag, media[:160]))
                return {"parse": 0, "playUrl": "", "url": media,
                        "header": {"User-Agent": UA}}
            self.log("  no media resolved, fallback parse:1")
            return {"parse": 1, "playUrl": "", "url": play_page_url,
                    "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}
        except Exception as e:
            self.log("playerContent ERR:", e)
            try:
                return {"parse": 1, "playUrl": "", "url": play_page_url,
                        "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}
            except Exception:
                return {"parse": 1, "playUrl": "", "url": "",
                        "header": {"User-Agent": UA}}
