# coding=utf-8
"""
映界 https://yingjietv.com/ | TVBox Python 爬虫
站点实测（2026-12-31）：
  - 站点：映界，MacCMS + 自研 yingjie 模板，HTML 直出；桌面/移动 Chrome UA 页面一致。
  - 主导航原序：电影1 / 连续剧2 / 综艺3 / 动漫4 / 短剧20 / 纪录片21 / 体育22 / 其他23；
    短剧 20 保持一级分类，不放进连续剧。
  - 分类页：/vodtype/{tid}.html；统一筛选/列表页：/vodshow/{tid}-{area}-{by}-{genre}------{page}---{year}.html
    （12 段 MacCMS 槽位；by=year 最新 / hits 最热 / score 评分，page 在槽位 8，year 在槽位 11）。
    24 卡/页；页头 .page_tip「共 N 条 · cur/M 页」，total/pagecount 全部现场读取，零硬编码、零缓存。
  - 筛选：严格对齐 /vodtype/{tid}.html 分类页筛选区，仅「分类=子类 chips（原序；伦理片 25 剔除）」+
    「排序=最新/最热/评分（year/hits/score）」；网站分类页无类型/地区/年份面板，不外露这些维度。
  - 搜索：/vodsearch/-------------.html?wd=关键词；第2页起 /vodsearch/{wd}----------{page}---.html；
    20 条/页，.search-item 结构；page_tip 同样现场读取。
  - 详情：/voddetail/{vid}.html；h1 片名、.detail-hero .cover img 封面、.score-lg 评分、
    .tag-row mini-tag（首项主类/类型，随后年份、地区、题材标签）、p.hint（状态 · 主演/导演）、
    .desc 简介；线路为 section-head h2 + episode-grid 的 a（/vodplay/{vid}-{sid}-{nid}.html），
    按 DOM 原序逐条保留线路名/选集名/链接；无语言字段；副标题取页面 JSON-LD alternateName（存在时）。
  - 播放：常规播放页 window.player_aaaa JSON（from/url/encrypt）；短剧播放页 window.YJ_SHORT JSON
    （sources[].urls[].u）。直链 m3u8/mp4 直接 parse=0；厂长网页/巨量播放器/狙击资源/西瓜资源/
    蘑菇分享/U酷云播等分享页按页面真实脚本解析（var playlist / var main / const url / share-boot）；
    金鹰云播 /play/{id} 补 /index.m3u8；巨量被墙域名自动切换 jimaoys96/95/97 同路径。
  - 成人/伦理合规：站点电影子类有 /vodtype/25.html 伦理片；本脚本内置全量 8247 个成人 vid 快照
    （压缩 varint），并在运行期每 180s 刷新伦理片第一页补新；列表/搜索/首页精确过滤 adult id，
    分类筛选不暴露伦理片 25；详情命中快照或面包屑伦理片时拒绝返回；正常影片不做关键词误杀。
    为满足「数量与网站完全一致」，total/pagecount 仍透出站点页头原始值（与站点完全一致），
    成人卡片的剔除属于合规过滤，不伪造数量。
  - 首屏：homeContent 纯本地 0 网络；homeVideoContent 冷调立即返回 list，后台 daemon 预热缓存。
"""
import base64
import copy
import html
import json
import re
import threading
import time
import urllib.parse
import zlib

try:
    from base.spider import Spider as _BaseSpider
except Exception:
    try:
        import urllib3
        urllib3.disable_warnings()
    except Exception:
        pass

    class _BaseSpider:
        def __init__(self):
            self._session = None

        def log(self, *args, **kwargs):
            try:
                print("[yingjie]", *args)
            except Exception:
                pass


HOST = "https://yingjietv.com"
NAME = "映界"
UA = ("Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/130.0.0.0 Mobile Safari/537.36")
DEFAULT_PIC = HOST + "/favicon.ico"
INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"

_SHOW_LIMIT = 24
_SEARCH_LIMIT = 20
_ADULT_TID = "25"

# 顶部主导航原序（短剧 20 为一级分类）
_CLASSES = [
    {"type_id": "1", "type_name": "电影"},
    {"type_id": "2", "type_name": "连续剧"},
    {"type_id": "3", "type_name": "综艺"},
    {"type_id": "4", "type_name": "动漫"},
    {"type_id": "20", "type_name": "短剧"},
    {"type_id": "21", "type_name": "纪录片"},
    {"type_id": "22", "type_name": "体育"},
    {"type_id": "23", "type_name": "其他"},
]
_CLASS_NAMES = {c["type_id"]: c["type_name"] for c in _CLASSES}
_TOP_IDS = [c["type_id"] for c in _CLASSES]

# /vodtype/{tid}.html 子类 chips 原序；伦理片 25 已剔除
_SUBS = {
    '1': [('动作片', '6'), ('喜剧片', '7'), ('爱情片', '8'), ('科幻片', '9'),
          ('恐怖片', '10'), ('剧情片', '11'), ('战争片', '12'), ('动画片', '24'),
          ('电影解说', '26'), ('预告片', '27')],
    '2': [('国产剧', '13'), ('港台剧', '14'), ('日韩剧', '15'), ('欧美剧', '16'),
          ('海外剧', '28'), ('泰国剧', '29')],
    '3': [('大陆综艺', '30'), ('港台综艺', '31'), ('日韩综艺', '32'), ('欧美综艺', '33'),
          ('演唱会', '34')],
    '4': [('国产动漫', '35'), ('日韩动漫', '36'), ('欧美动漫', '37'), ('港台动漫', '38'),
          ('海外动漫', '39')],
    '20': [('女频恋爱', '40'), ('反转爽剧', '41'), ('古装仙侠', '42'), ('年代穿越', '43'),
           ('都市脑洞', '44'), ('现代都市', '45'), ('甜宠', '50')],
    '21': [],
    '22': [('足球', '46'), ('篮球', '47'), ('斯诺克', '48')],
    '23': [],
}
_SUB_TO_BASE = {}
for _base, _items in _SUBS.items():
    for _nm, _stid in _items:
        _SUB_TO_BASE[_stid] = _base

# /vodshow/{tid} 类型/地区/年份 面板原序（按页面去重空项与重复项，顺序不变）
_GENRES = {
    '1': ['喜剧', '爱情', '恐怖', '动作', '科幻', '剧情', '战争', '警匪', '犯罪', '动画',
          '奇幻', '武侠', '冒险', '枪战', '悬疑', '惊悚', '经典', '青春', '文艺', '微电影',
          '古装', '历史', '运动', '农村', '儿童', '网络电影'],
    '2': ['古装', '战争', '青春偶像', '喜剧', '家庭', '犯罪', '动作', '奇幻', '剧情', '历史',
          '经典', '乡村', '情景', '商战', '网剧', '其他'],
    '3': ['选秀', '情感', '访谈', '播报', '旅游', '音乐', '美食', '纪实', '曲艺', '生活',
          '游戏互动', '财经', '求职'],
    '4': ['情感', '科幻', '热血', '推理', '搞笑', '冒险', '萝莉', '校园', '动作', '机战',
          '运动', '战争', '少年', '少女', '社会', '原创', '亲子', '益智', '励志', '其他'],
    '20': [], '21': [], '22': [], '23': [],
}
_AREAS = {
    '1': ['大陆', '香港', '台湾', '美国', '法国', '英国', '日本', '韩国', '德国', '泰国',
          '印度', '意大利', '西班牙', '加拿大', '其他'],
    '2': ['内地', '韩国', '香港', '台湾', '日本', '美国', '泰国', '英国', '新加坡', '其他'],
    '3': ['内地', '港台', '日韩', '欧美'],
    '4': ['国产', '日本', '欧美', '其他'],
    '20': [], '21': [], '22': [], '23': [],
}
_YEARS = {
    '1': ['2026', '2025', '2024', '2023', '2022', '2021', '2020', '2019', '2018', '2017',
          '2016', '2015', '2014', '2013', '2012', '2011', '2010'],
    '2': ['2026', '2025', '2024', '2023', '2022', '2021', '2020', '2019', '2018', '2017',
          '2016', '2015', '2014', '2013', '2012', '2011', '2010', '2009', '2008', '2006',
          '2005', '2004'],
    '3': ['2026', '2025', '2024', '2023', '2022', '2021', '2020', '2019', '2018', '2017',
          '2016', '2015', '2014', '2013', '2012', '2011', '2010', '2009', '2008', '2007',
          '2006', '2005', '2004'],
    '4': ['2026', '2025', '2024', '2023', '2022', '2021', '2020', '2019', '2018', '2017',
          '2016', '2015', '2014', '2013', '2012', '2011', '2010', '2009', '2008', '2007',
          '2006', '2005', '2004'],
    '20': ['2026', '2025', '2024', '2023', '2022'],
    '21': ['2026', '2025', '2024', '2023', '2022', '2021', '2020', '2019', '2018', '2017',
           '2016', '2015', '2014', '2013', '2012', '2011', '2010'],
    '22': ['2026', '2025', '2024', '2023', '2022', '2021', '2020'],
    '23': ['2026', '2025', '2024', '2023', '2022', '2021', '2020', '2019', '2018', '2017',
           '2016', '2015', '2014', '2013', '2012', '2011', '2010'],
}
_ORDER_NAMES = [("最新", "year"), ("最热", "hits"), ("评分", "score")]
_ORDER_VALS = {"year", "hits", "score"}


def _build_filters():
    """严格对齐 /vodtype/{tid}.html 分类页筛选区：只有「分类 chips（全部+子类，剔除伦理片25）」+「排序 最新/最热/评分」。
    网站分类页没有 类型/地区/年份 面板，故 filter 中不暴露这些维度，避免与网站筛选不一致。"""
    out = {}
    for tid in _TOP_IDS:
        groups = [{
            "key": "class", "name": "分类",
            "value": [{"n": "全部", "v": ""}] +
                     [{"n": nm, "v": v} for nm, v in _SUBS.get(tid, [])],
        }]
        groups.append({
            "key": "order", "name": "排序",
            "value": [{"n": nm, "v": v} for nm, v in _ORDER_NAMES],
        })
        out[tid] = groups
    return out


_STATIC_FILTERS = _build_filters()

# ===================== 成人/伦理片快照 =====================
# 由 /vodtype/25.html 全量 344 页抓取 8247 个 vid，排序后 delta-varint + zlib + base64。
_ADULT_B64 = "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"


def _decode_adult_ids(b64_text):
    out = set()
    try:
        raw = zlib.decompress(base64.b64decode((b64_text or "").strip()))
        cur = 0
        val = 0
        shift = 0
        for b in raw:
            val |= (b & 127) << shift
            if b & 128:
                shift += 7
            else:
                cur += val
                out.add(str(cur))
                val = 0
                shift = 0
    except Exception:
        return set()
    return out


_ADULT_IDS_BASE = _decode_adult_ids(_ADULT_B64)

_RE_POSTER_CARD = re.compile(
    r'<a\b([^>]*\bclass\s*=\s*["\'][^"\']*\bposter-card\b[^"\']*["\'][^>]*)>([\s\S]*?)</a>',
    re.I)
_RE_SEARCH_ITEM = re.compile(
    r'<a\b([^>]*\bclass\s*=\s*["\'][^"\']*\bsearch-item\b[^"\']*["\'][^>]*)>([\s\S]*?)</a>',
    re.I)
_RE_DETAIL_ID = re.compile(r'/voddetail/(\d+)\.html', re.I)
_RE_PLAY_PATH = re.compile(r'/vodplay/(\d+)-(\d+)-(\d+)\.html', re.I)
_RE_PAGE_TIP = re.compile(
    r'<div\b[^>]*class\s*=\s*["\'][^"\']*\bpage_tip\b[^"\']*["\'][^>]*>\s*'
    r'共\s*(\d+)\s*条\s*·\s*(\d+)\s*/\s*(\d+)\s*页\s*</div>',
    re.I)
_RE_PAGE_TIP_LOOSE = re.compile(r'共\s*(\d+)\s*条\s*·\s*(\d+)\s*/\s*(\d+)\s*页')
_RE_SECTION = re.compile(
    r'<div\b[^>]*class\s*=\s*["\'][^"\']*\bsection-head\b[^"\']*["\'][^>]*>\s*'
    r'<h2\b[^>]*>([\s\S]*?)</h2>\s*</div>\s*'
    r'<div\b[^>]*class\s*=\s*["\'][^"\']*\bepisode-grid\b[^"\']*["\'][^>]*>'
    r'([\s\S]*?)</div>', re.I)


def _attr(attrs, name):
    m = re.search(r'(?:^|\s)%s\s*=\s*["\']([^"\']*)["\']' % re.escape(name),
                  attrs or "", re.I)
    return m.group(1) if m else ""


def _strip_tags(s):
    return re.sub(r'<[^>]+>', '', s or '')


def _clean(s):
    if s is None:
        return ""
    s = str(s)
    try:
        s = html.unescape(s)
    except Exception:
        pass
    s = s.replace('&nbsp;', ' ').replace('\xa0', ' ')
    s = re.sub(r'[ \t\r\f\v]+', ' ', s)
    s = re.sub(r'\n\s*\n+', '\n', s)
    return s.strip()


def _clean_person(s):
    s = _clean(s)
    return re.sub(r'\s+', ' ', s).strip(' ,，/、')


def _abs_url(u, base):
    u = _clean(u).replace('\\/', '/')
    if not u:
        return ""
    if u.startswith('//'):
        return 'https:' + u
    if u.startswith('http://') or u.startswith('https://'):
        return u
    try:
        return urllib.parse.urljoin(base if base.endswith('/') else base + '/', u)
    except Exception:
        return base.rstrip('/') + '/' + u.lstrip('/')


def _extract_json_var(text, marker):
    """从脚本中按 JSONDecoder.raw_decode 取完整对象，兼容对象内嵌 { }。"""
    try:
        m = re.search(marker, text or "")
        if not m:
            return None
        obj, _ = json.JSONDecoder().raw_decode((text or "")[m.end():])
        return obj
    except Exception:
        return None


def _split_names(text, sep_pattern=r'[、]'):
    txt = _clean(text)
    if not txt:
        return ""
    if txt in ("未知", "未录入", "内详"):
        return txt
    parts = [_clean_person(x) for x in re.split(sep_pattern, txt)]
    parts = [x for x in parts if x]
    return ", ".join(parts)


class Spider(_BaseSpider):

    def __init__(self):
        try:
            super().__init__()
        except Exception:
            pass
        self.site_url = HOST
        self.headers = {
            'User-Agent': UA,
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
            'Accept-Language': 'zh-CN,zh;q=0.9',
            'Referer': HOST + '/',
            'Connection': 'keep-alive',
        }
        self._session = None
        self._play_cache = {}
        self._play_cache_lock = threading.Lock()
        self._cat_seen = {}
        self._cat_seen_lock = threading.Lock()
        self._home_cache = (0.0, None)
        self._home_warm_started = False
        self._adult_ids = set(_ADULT_IDS_BASE)
        self._adult_ts = 0.0
        self._adult_lock = threading.Lock()

    def getName(self):
        return NAME

    def init(self, extend=""):
        try:
            self.extend = json.loads(extend) if isinstance(extend, str) and extend else (extend or {})
        except Exception:
            self.extend = {}
        if not isinstance(self.extend, dict):
            self.extend = {}
        self.site_url = (self.extend.get("site") or HOST).rstrip('/')
        self.headers = {
            'User-Agent': UA,
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
            'Accept-Language': 'zh-CN,zh;q=0.9',
            'Referer': self.site_url + '/',
            'Connection': 'keep-alive',
        }
        self._session = None
        self._play_cache = {}
        self._cat_seen = {}
        self._cat_seen_lock = threading.Lock()
        self._home_cache = (0.0, None)
        self._home_warm_started = False
        self._adult_ids = set(_ADULT_IDS_BASE)
        self._adult_ts = 0.0
        self.log("init site=%s adult_snapshot=%d" % (self.site_url, len(self._adult_ids)))

    # ===================== 基础网络 =====================
    def _ensure(self):
        if self._session is None:
            import requests
            s = requests.Session()
            try:
                s.verify = False
            except Exception:
                pass
            try:
                import urllib3
                urllib3.disable_warnings()
            except Exception:
                pass
            ad = requests.adapters.HTTPAdapter(pool_connections=12, pool_maxsize=12, max_retries=0)
            s.mount('https://', ad)
            s.mount('http://', ad)
            self._session = s
        return self._session

    def _get(self, url, timeout=15, tries=3, headers=None):
        url = _abs_url(url, self.site_url)
        if not url:
            return None
        for attempt in range(max(1, int(tries))):
            try:
                h = dict(self.headers)
                if headers:
                    h.update(headers)
                r = self._ensure().get(url, headers=h, timeout=timeout,
                                       verify=False, allow_redirects=True)
                if r.status_code == 200 and r.content:
                    try:
                        r.encoding = 'utf-8'
                    except Exception:
                        pass
                    return r
                if r.status_code == 404:
                    return None
                if r.status_code in (403, 429, 500, 502, 503, 504):
                    time.sleep(0.25 * (attempt + 1))
            except Exception as e:
                if attempt >= 1:
                    self.log("GET ERR(%d) %s: %s" % (attempt + 1, url[:120], e))
                time.sleep(0.25 * (attempt + 1))
        return None

    def _get_html(self, url, timeout=15, tries=3, headers=None):
        # 站点前面有 CDN 页面缓存（实测 /vodtype/13.html 可能缓存 1~2 小时），
        # 每次站内 HTML 请求追加时间戳参数绕过 CDN 缓存，保证分类/详情/数量实时取自源站。
        u = _abs_url(url, self.site_url)
        if u and 'yingjietv.com' in u.lower():
            cb = '_yjcb=%d' % int(time.time() * 1000)
            u = u + ('&' if '?' in u else '?') + cb
        r = self._get(u, timeout=timeout, tries=tries, headers=headers)
        if r is not None and getattr(r, 'status_code', 0) == 200:
            return r.text or ''
        return ''

    def _get_external(self, url, timeout=10, tries=3):
        """第三方分享页/播放页：仅完整 UA，不发送站内 Referer。"""
        url = _clean(url).replace('\\/', '/')
        if not url:
            return ''
        if url.startswith('//'):
            url = 'https:' + url
        for attempt in range(max(1, int(tries))):
            try:
                r = self._ensure().get(
                    url, timeout=timeout, verify=False, allow_redirects=True,
                    headers={'User-Agent': UA, 'Accept': 'text/html,application/xhtml+xml,*/*;q=0.8',
                             'Accept-Language': 'zh-CN,zh;q=0.9'})
                if r.status_code == 200 and r.content:
                    try:
                        r.encoding = 'utf-8'
                    except Exception:
                        pass
                    return r.text or ''
                if r.status_code in (403, 404):
                    return ''
                if r.status_code in (429, 500, 502, 503, 504):
                    time.sleep(0.35 * (attempt + 1))
            except Exception as e:
                if attempt >= 1:
                    self.log("EXT GET ERR(%d) %s: %s" % (attempt + 1, url[:110], e))
                time.sleep(0.3 * (attempt + 1))
        return ''

    def _probe_stream(self, url, timeout=4, tries=1):
        """轻量探测直链是否返回 m3u8/mp4；成功返回最终 URL（跟随重定向），失败返回空。"""
        url = _clean(url).replace('\\/', '/')
        if not url:
            return ""
        if url.startswith('//'):
            url = 'https:' + url
        for attempt in range(max(1, int(tries))):
            r = None
            try:
                r = self._ensure().get(
                    url, timeout=timeout, verify=False, allow_redirects=True, stream=True,
                    headers={'User-Agent': UA, 'Accept': '*/*'})
                status = r.status_code
                ct = (r.headers.get('content-type', '') or '').lower()
                chunk = b''
                try:
                    chunk = next(r.iter_content(512), b'')
                except Exception:
                    pass
                final_url = r.url or url
                try:
                    r.close()
                except Exception:
                    pass
                low = (chunk or b'').lower()
                if status == 200 and (b'#extm3u' in low or 'mpegurl' in ct or
                                      '.mp4' in url.lower() or '.mp4' in final_url.lower()):
                    return final_url
            except Exception:
                try:
                    if r is not None:
                        r.close()
                except Exception:
                    pass
            if attempt + 1 < tries:
                time.sleep(0.25 * (attempt + 1))
        return ""

    # ===================== 成人/伦理过滤 =====================
    def _refresh_adult(self, force=False):
        """运行期补新：每 180s 只抓伦理片第一页，把最新 adult vid 加入快照。"""
        try:
            now = time.time()
            if not force and (now - getattr(self, '_adult_ts', 0.0)) < 180.0:
                return
            with self._adult_lock:
                now = time.time()
                if not force and (now - getattr(self, '_adult_ts', 0.0)) < 180.0:
                    return
                html_text = self._get_html(
                    self.site_url + "/vodtype/%s.html" % _ADULT_TID, timeout=8, tries=1)
                if html_text:
                    ids = re.findall(
                        r'<a\b[^>]*class\s*=\s*["\'][^"\']*\bposter-card\b[^"\']*["\'][^>]*'
                        r'href\s*=\s*["\']/voddetail/(\d+)\.html["\']', html_text, re.I)
                    if ids:
                        self._adult_ids.update(ids)
                self._adult_ts = now
        except Exception as e:
            self.log("refresh_adult ERR:", e)

    def _is_adult(self, vid):
        try:
            return str(vid) in getattr(self, '_adult_ids', _ADULT_IDS_BASE)
        except Exception:
            return False

    # ===================== 卡片/页数解析 =====================
    def _parse_poster_cards(self, html_text, drop_adult=False):
        out = []
        seen = set()
        for m in _RE_POSTER_CARD.finditer(html_text or ''):
            attrs, body = m.group(1), m.group(2)
            href = _attr(attrs, 'href')
            hm = _RE_DETAIL_ID.search(href or '')
            if not hm:
                continue
            vid = hm.group(1)
            if drop_adult and self._is_adult(vid):
                continue
            if vid in seen:
                continue
            seen.add(vid)
            tm = re.search(
                r'<div\b[^>]*class\s*=\s*["\'][^"\']*\bposter-title\b[^"\']*["\'][^>]*>'
                r'([\s\S]*?)</div>', body, re.I)
            title = _clean(_strip_tags(tm.group(1))) if tm else ""
            img = re.search(r'<img\b[^>]*>', body, re.I)
            pic = ""
            if img:
                tag = img.group(0)
                pic = (_attr(tag, 'data-original') or _attr(tag, 'data-src') or _attr(tag, 'src'))
                if not title:
                    title = _clean(_attr(tag, 'alt'))
            if not title:
                title = _clean(_attr(attrs, 'title'))
            if not pic or 'loading.gif' in pic.lower():
                pic = DEFAULT_PIC
            bm = re.search(
                r'<span\b[^>]*class\s*=\s*["\'][^"\']*\bbadge\b[^"\']*["\'][^>]*>'
                r'([\s\S]*?)</span>', body, re.I)
            remarks = _clean(_strip_tags(bm.group(1))) if bm else ""
            sm = re.search(
                r'<div\b[^>]*class\s*=\s*["\'][^"\']*\bposter-sub\b[^"\']*["\'][^>]*>'
                r'([\s\S]*?)</div>', body, re.I)
            subtitle = _clean(_strip_tags(sm.group(1))) if sm else ""
            out.append({
                'vod_id': vid,
                'vod_name': title[:120],
                'vod_pic': _abs_url(pic, self.site_url) or DEFAULT_PIC,
                'vod_remarks': remarks,
                'vod_subtitle': subtitle,
            })
        return out

    def _parse_search_cards(self, html_text, drop_adult=False):
        out = []
        seen = set()
        for m in _RE_SEARCH_ITEM.finditer(html_text or ''):
            attrs, body = m.group(1), m.group(2)
            href = _attr(attrs, 'href')
            hm = _RE_DETAIL_ID.search(href or '')
            if not hm:
                continue
            vid = hm.group(1)
            if drop_adult and self._is_adult(vid):
                continue
            if vid in seen:
                continue
            seen.add(vid)
            tm = re.search(r'<h3\b[^>]*>([\s\S]*?)</h3>', body, re.I)
            title = _clean(_strip_tags(tm.group(1))) if tm else ""
            img = re.search(r'<img\b[^>]*>', body, re.I)
            pic = ""
            if img:
                tag = img.group(0)
                pic = (_attr(tag, 'data-original') or _attr(tag, 'data-src') or _attr(tag, 'src'))
                if not title:
                    title = _clean(_attr(tag, 'alt'))
            ps = re.findall(r'<p\b[^>]*>([\s\S]*?)</p>', body, re.I)
            subtitle = _clean(_strip_tags(ps[0])) if ps else ""
            remarks = ""
            if len(ps) >= 2:
                line2 = _clean(_strip_tags(ps[1]))
                if ' · ' in line2:
                    remarks = _clean(line2.split(' · ', 1)[0])
                elif line2:
                    remarks = line2[:40]
            if not pic or 'loading.gif' in pic.lower():
                pic = DEFAULT_PIC
            out.append({
                'vod_id': vid,
                'vod_name': title[:120],
                'vod_pic': _abs_url(pic, self.site_url) or DEFAULT_PIC,
                'vod_remarks': remarks,
                'vod_subtitle': subtitle,
            })
        return out

    def _parse_page_info(self, html_text):
        """返回 dict(total,page,pagecount)；空结果返回 total=0/pagecount=1。"""
        h = html_text or ''
        m = _RE_PAGE_TIP.search(h) or _RE_PAGE_TIP_LOOSE.search(h)
        if m:
            total = max(0, int(m.group(1)))
            cur = max(1, int(m.group(2)))
            pc = max(1, int(m.group(3)))
            return {'total': total, 'page': cur, 'pagecount': pc}
        if ('class="empty"' in h or '没有找到匹配内容' in h):
            return {'total': 0, 'page': 1, 'pagecount': 1}
        return None

    # ===================== 契约: 首页 =====================
    def homeContent(self, filter=False):
        try:
            return {
                'class': copy.deepcopy(_CLASSES),
                'filters': copy.deepcopy(_STATIC_FILTERS),
            }
        except Exception as e:
            self.log("homeContent ERR:", e)
            return {'class': [], 'filters': {}}

    def _warm_home_cards(self):
        try:
            self._refresh_adult()
            html_text = self._get_html(self.site_url + '/', timeout=10, tries=2)
            cards = self._parse_poster_cards(html_text, drop_adult=True) if html_text else []
            if cards:
                self._home_cache = (time.time(), cards)
                self.log("home warm cards=%d" % len(cards))
        except Exception as e:
            self.log("home warm ERR:", e)
        finally:
            self._home_warm_started = False

    def homeVideoContent(self):
        try:
            now = time.time()
            ts, cards = self._home_cache
            if cards and now - ts < 30:
                return {'list': cards}
            if not self._home_warm_started:
                self._home_warm_started = True
                threading.Thread(target=self._warm_home_cards, daemon=True).start()
            return {'list': cards or []}
        except Exception as e:
            self.log("homeVideoContent ERR:", e)
            return {'list': []}

    # ===================== 契约: 分类/筛选 =====================
    def _norm_extend(self, extend):
        if isinstance(extend, str):
            try:
                extend = json.loads(extend)
            except Exception:
                extend = {}
        if not isinstance(extend, dict):
            extend = {}
        return extend

    def _val(self, ext, key):
        v = ext.get(key) if isinstance(ext, dict) else ""
        if v is None:
            return ""
        if isinstance(v, (list, tuple)):
            v = v[0] if v else ""
        return _clean(str(v))

    def _category_url(self, tid, page, extend=None):
        ext = self._norm_extend(extend)
        tid = _clean(str(tid))
        if tid == _ADULT_TID:
            return ""
        base_tid = _SUB_TO_BASE.get(tid, tid)
        if base_tid not in _CLASS_NAMES:
            return ""
        sel = self._val(ext, 'class')
        if sel and sel in _SUB_TO_BASE and _SUB_TO_BASE.get(sel) == base_tid:
            use_tid = sel
        elif tid in _SUB_TO_BASE:
            use_tid = tid
        else:
            use_tid = base_tid
        genre = self._val(ext, 'genre')
        area = self._val(ext, 'area')
        year = self._val(ext, 'year')
        order = self._val(ext, 'order')
        if genre not in set(_GENRES.get(base_tid, [])):
            genre = ""
        if area not in set(_AREAS.get(base_tid, [])):
            area = ""
        if year not in set(_YEARS.get(base_tid, [])):
            year = ""
        explicit_order = order in _ORDER_VALS
        if not explicit_order:
            order = 'year'
        try:
            pg = max(1, int(page or 1))
        except Exception:
            pg = 1
        # 网站分类页默认入口是 /vodtype/{tid}.html（分页 /vodtype/{tid}-{page}.html）；
        # 只有显式选择排序或带旧版附加筛选时才走 /vodshow/... 排序页，完全对齐站点真实 URL。
        if not explicit_order and not genre and not area and not year:
            if pg <= 1:
                return "%s/vodtype/%s.html" % (self.site_url, use_tid)
            return "%s/vodtype/%s-%d.html" % (self.site_url, use_tid, pg)
        parts = [
            use_tid, area, order, genre, '', '', '', '',
            str(pg) if pg > 1 else '', '', '', year,
        ]
        slug = '-'.join(urllib.parse.quote(x, safe='') for x in parts)
        return "%s/vodshow/%s.html" % (self.site_url, slug)

    def _cat_key(self, tid, extend=None):
        ext = self._norm_extend(extend)
        return (
            _clean(str(tid)),
            self._val(ext, 'class'),
            self._val(ext, 'order'),
            self._val(ext, 'genre'),
            self._val(ext, 'area'),
            self._val(ext, 'year'),
        )

    def categoryContent(self, tid, pg, filter=False, extend=None):
        page = 1
        try:
            page = max(1, int(pg or 1))
        except Exception:
            page = 1
        tid = _clean(str(tid))
        try:
            url = self._category_url(tid, page, extend)
            if not url:
                return {'list': [], 'page': page, 'pagecount': 1,
                        'limit': _SHOW_LIMIT, 'total': 0}
            self._refresh_adult()
            html_text = self._get_html(url, timeout=15, tries=3)
            if not html_text:
                self.log("category EMPTY tid=%s page=%s url=%s" % (tid, page, url[:170]))
                return {'list': [], 'page': page, 'pagecount': 1,
                        'limit': _SHOW_LIMIT, 'total': 0}
            all_cards = self._parse_poster_cards(html_text, drop_adult=False)
            cards = [c for c in all_cards if not self._is_adult(c['vod_id'])]
            raw_ids = set(c['vod_id'] for c in all_cards)
            # 站点列表在实时更新/翻页时，后一页可能重复前一页尾部卡片；
            # TVBox 连续滚动拼接多页时就会出现重复卡片。这里按本次浏览会话
            # 记住已出现过的 vid，仅过滤跨页重复卡，total/pagecount 仍用站点页头实时值。
            key = self._cat_key(tid, extend)
            dup_n = 0
            try:
                with self._cat_seen_lock:
                    now = time.time()
                    ent = self._cat_seen.get(key)
                    if page <= 1 or ent is None or now - ent.get('ts', 0.0) > 900:
                        ent = {'ts': now, 'pages': {}}
                        self._cat_seen[key] = ent
                    prev_ids = set()
                    for p, ids in ent.get('pages', {}).items():
                        if p < page:
                            prev_ids |= ids
                    if prev_ids:
                        before = len(cards)
                        cards = [c for c in cards if c['vod_id'] not in prev_ids]
                        dup_n = before - len(cards)
                    ent.setdefault('pages', {})[page] = raw_ids
                    if len(ent['pages']) > 30:
                        keep = sorted(ent['pages'])[-30:]
                        ent['pages'] = {p: ent['pages'][p] for p in keep}
            except Exception as e:
                self.log("category dedupe ERR:", e)
            info = self._parse_page_info(html_text)
            if info is None:
                if not cards:
                    info = {'total': 0, 'page': page, 'pagecount': 1}
                else:
                    # 极少见：页头缺失时按页面尾页链接精算，不伪造固定总数
                    last_pages = [int(x) for x in re.findall(
                        r'/vodshow/[^"\']*?-{4,}(\d+)-{3,}(?:\d*)\.html', html_text)]
                    pc = max(last_pages) if last_pages else page
                    total = (pc - 1) * _SHOW_LIMIT + len(cards) if page == pc else max(len(cards), (pc - 1) * _SHOW_LIMIT)
                    info = {'total': total, 'page': page, 'pagecount': max(1, pc)}
            total = max(0, int(info.get('total', 0)))
            pagecount = max(1, int(info.get('pagecount', 1)))
            self.log("category tid=%s page=%s cards=%d dup=%d total=%d pages=%d url=%s" % (
                tid, page, len(cards), dup_n, total, pagecount, url[:170]))
            return {'list': cards, 'page': page, 'pagecount': pagecount,
                    'limit': _SHOW_LIMIT, 'total': total}
        except Exception as e:
            self.log("categoryContent ERR:", e)
            return {'list': [], 'page': page, 'pagecount': 1,
                    'limit': _SHOW_LIMIT, 'total': 0}

    # ===================== 契约: 搜索 =====================
    def _search_url(self, kw, page):
        q = urllib.parse.quote(_clean(kw), safe='')
        if page <= 1:
            return self.site_url + "/vodsearch/-------------.html?wd=" + q
        return "%s/vodsearch/%s----------%d---.html" % (self.site_url, q, page)

    def searchContent(self, key, quick=False, pg="1"):
        page = 1
        try:
            page = max(1, int(pg or 1))
        except Exception:
            page = 1
        kw = _clean(key)
        try:
            if not kw:
                return {'list': [], 'page': 1, 'pagecount': 1,
                        'limit': _SEARCH_LIMIT, 'total': 0}
            self._refresh_adult()
            url = self._search_url(kw, page)
            html_text = self._get_html(url, timeout=15, tries=3)
            if not html_text:
                return {'list': [], 'page': page, 'pagecount': 1,
                        'limit': _SEARCH_LIMIT, 'total': 0}
            cards = self._parse_search_cards(html_text, drop_adult=True)
            info = self._parse_page_info(html_text)
            if info is None:
                info = {'total': 0, 'page': page, 'pagecount': 1} if not cards else \
                       {'total': len(cards), 'page': page, 'pagecount': 1}
            total = max(0, int(info.get('total', 0)))
            pagecount = max(1, int(info.get('pagecount', 1)))
            self.log("search kw=%s page=%s cards=%d total=%d pages=%d" % (
                kw, page, len(cards), total, pagecount))
            return {'list': cards, 'page': page, 'pagecount': pagecount,
                    'limit': _SEARCH_LIMIT, 'total': total}
        except Exception as e:
            self.log("searchContent ERR:", e)
            return {'list': [], 'page': page, 'pagecount': 1,
                    'limit': _SEARCH_LIMIT, 'total': 0}

    def searchContentPage(self, key, quick=False, pg="1"):
        try:
            return self.searchContent(key, quick, pg)
        except Exception:
            return {'list': [], 'page': 1, 'pagecount': 1,
                    'limit': _SEARCH_LIMIT, 'total': 0}

    # ===================== 契约: 详情 =====================
    def _detail_url(self, vid):
        raw = _clean(vid)
        if not raw:
            return ""
        m = _RE_DETAIL_ID.search(raw)
        if m:
            return self.site_url + "/voddetail/%s.html" % m.group(1)
        m = re.search(r'/vodplay/(\d+)-', raw)
        if m:
            return self.site_url + "/voddetail/%s.html" % m.group(1)
        m = re.match(r'^(\d+)$', str(raw))
        if m:
            return self.site_url + "/voddetail/%s.html" % m.group(1)
        m = re.search(r'(\d+)(?:\.html)?$', str(raw))
        if m:
            return self.site_url + "/voddetail/%s.html" % m.group(1)
        return ""

    def _parse_detail_lines(self, html_text):
        lines = []
        try:
            for sm in _RE_SECTION.finditer(html_text or ''):
                line_name = _clean(_strip_tags(sm.group(1))) or ("线路%d" % (len(lines) + 1))
                body = sm.group(2)
                eps = []
                seen = set()
                for am in re.finditer(r'<a\b([^>]*)>([\s\S]*?)</a>', body, re.I):
                    attrs, inner = am.groups()
                    href = _attr(attrs, 'href')
                    if not href or '/vodplay/' not in href:
                        continue
                    full = _abs_url(href, self.site_url).split('#')[0]
                    if not full or full in seen:
                        continue
                    seen.add(full)
                    label = _clean(_strip_tags(inner)) or "播放"
                    label = label.replace('$', ' ').replace('#', ' ').strip() or "播放"
                    eps.append("%s$%s" % (label, full))
                if eps:
                    lines.append((line_name, eps))
        except Exception as e:
            self.log("detail lines ERR:", e)
        return lines

    def _parse_alias(self, html_text):
        aliases = []
        try:
            for block in re.findall(
                    r'<script\b[^>]*type\s*=\s*["\']application/ld\+json["\'][^>]*>'
                    r'([\s\S]*?)</script>', html_text or '', re.I):
                try:
                    data = json.loads(block)
                except Exception:
                    continue
                items = data if isinstance(data, list) else [data]
                for item in items:
                    if not isinstance(item, dict):
                        continue
                    alt = item.get('alternateName')
                    if isinstance(alt, list):
                        for x in alt:
                            x = _clean(x)
                            if x and x not in aliases:
                                aliases.append(x)
                    elif isinstance(alt, str):
                        x = _clean(alt)
                        if x and x not in aliases:
                            aliases.append(x)
        except Exception:
            pass
        return " / ".join(aliases)

    def _parse_desc(self, html_text):
        desc = ""
        try:
            dm = re.search(
                r'<div\b[^>]*class\s*=\s*["\'][^"\']*\bdesc\b[^"\']*["\'][^>]*>'
                r'([\s\S]*?)</div>', html_text or '', re.I)
            raw = dm.group(1) if dm else ''
            if raw:
                raw = re.sub(r'<br\s*/?>', '\n', raw, flags=re.I)
                raw = re.sub(r'</p\s*>', '\n', raw, flags=re.I)
                raw = re.sub(r'<p\b[^>]*>', '', raw, flags=re.I)
                txt = _strip_tags(raw)
                try:
                    txt = html.unescape(txt)
                except Exception:
                    pass
                txt = txt.replace('\r\n', '\n').replace('\r', '\n')
                txt = re.sub(r'^\s*简介\s*[：:]?\s*', '', txt)
                lines = [ln.strip(' \t\r') for ln in txt.split('\n')]
                txt = '\n'.join(lines)
                txt = re.sub(r'\n{3,}', '\n\n', txt).strip(' \t\r\n')
                if (txt in ('暂无简介', '暂无剧情', '暂无', '无', 'N/A', 'null',
                            '暂无简介，敬请期待') or txt.startswith('暂无简介')):
                    txt = ''
                desc = txt
        except Exception as e:
            self.log("desc parse ERR:", e)
        return desc

    def _parse_detail(self, html_text, vid):
        h = html_text or ''
        tm = re.search(r'<h1\b[^>]*>([\s\S]*?)</h1>', h, re.I)
        title = _clean(_strip_tags(tm.group(1))) if tm else ""
        hp = h.find('detail-hero')
        hero = h[hp:hp + 26000] if hp >= 0 else h
        pic = ""
        cover = re.search(r'<div\b[^>]*class\s*=\s*["\'][^"\']*\bcover\b[^"\']*["\'][^>]*>'
                          r'([\s\S]*?)</div>', hero, re.I)
        if cover:
            im = re.search(r'<img\b[^>]*>', cover.group(1), re.I)
            if im:
                pic = _attr(im.group(0), 'src') or _attr(im.group(0), 'data-original')
        if not pic:
            og = re.search(r'<meta[^>]*property\s*=\s*["\']og:image["\'][^>]*>', h, re.I)
            if og:
                pic = _attr(og.group(0), 'content')
        pic = _abs_url(pic, self.site_url) or DEFAULT_PIC

        score = ""
        scm = re.search(r'<div\b[^>]*class\s*=\s*["\'][^"\']*\bscore-lg\b[^"\']*["\'][^>]*>'
                        r'([\s\S]*?)</div>', hero, re.I)
        if scm:
            score = _clean(_strip_tags(scm.group(1)))
            if score in ('0', '0.0', '0.00', '暂无', '-'):
                score = ""

        tags = []
        trm = re.search(r'<div\b[^>]*class\s*=\s*["\'][^"\']*\btag-row\b[^"\']*["\'][^>]*>'
                        r'([\s\S]*?)</div>', hero, re.I)
        if trm:
            tags = [_clean(_strip_tags(x)) for x in re.findall(
                r'<span\b[^>]*class\s*=\s*["\'][^"\']*\bmini-tag\b[^"\']*["\'][^>]*>'
                r'([\s\S]*?)</span>', trm.group(1), re.I)]
            tags = [x for x in tags if x]
        vod_year = ""
        vod_area = ""
        vod_class = ""
        yi = None
        for i, t in enumerate(tags):
            if re.match(r'^(19|20)\d{2}$', t):
                yi = i
                vod_year = t
                break
        class_parts = []
        if tags:
            if yi is not None:
                if yi + 1 < len(tags):
                    vod_area = tags[yi + 1]
                tail = tags[yi + 2:]
            else:
                vod_area = tags[2] if len(tags) > 2 else ""
                tail = tags[3:] if len(tags) > 3 else []
            if tags[0]:
                class_parts.append(tags[0])
            for x in list(tail):
                if x and x not in class_parts and x != vod_year and x != vod_area:
                    class_parts.append(x)
            vod_class = ", ".join(class_parts)

        remarks = ""
        actor = ""
        director = ""
        hints = re.findall(r'<p\b[^>]*class\s*=\s*["\'][^"\']*\bhint\b[^"\']*["\'][^>]*>'
                           r'([\s\S]*?)</p>', hero, re.I)
        for hint in hints:
            htxt = _clean(_strip_tags(hint))
            if not remarks and ('主演' in htxt or '·' in htxt):
                remarks = _clean(re.split(r'\s*·\s*', htxt, 1)[0])
            m_actor = re.search(r'主演\s*[：:]\s*([\s\S]*)$', hint)
            if m_actor and not actor:
                actor = _split_names(_strip_tags(m_actor.group(1)), r'[、]')
            m_dir = re.search(r'导演\s*[：:]\s*([\s\S]*)$', hint)
            if m_dir and not director:
                director = _split_names(_strip_tags(m_dir.group(1)), r'[,，、]')
        if not remarks:
            mt = re.search(r'<meta[^>]*name\s*=\s*["\']title["\'][^>]*content\s*=\s*["\']([^"\']*)["\']', h, re.I)
            if mt:
                head = _clean(mt.group(1))
                if title and head.startswith(title):
                    remarks = _clean(head[len(title):].lstrip('_ -'))

        desc = self._parse_desc(h)
        content = INTRO_PREFIX + ("\n" + desc if desc else "")
        subtitle = self._parse_alias(h)
        lines = self._parse_detail_lines(h)
        return {
            'title': title,
            'pic': pic,
            'score': score,
            'remarks': remarks,
            'actor': actor,
            'director': director,
            'content': content,
            'subtitle': subtitle,
            'class': vod_class,
            'year': vod_year,
            'area': vod_area,
            'lines': lines,
        }

    def detailContent(self, ids):
        try:
            if not ids:
                return {'list': []}
            raw_id = ids[0] if isinstance(ids, (list, tuple)) else ids
            if isinstance(raw_id, dict):
                raw_id = raw_id.get('vod_id') or raw_id.get('id') or ''
            url = self._detail_url(raw_id)
            if not url:
                return {'list': []}
            vid_m = _RE_DETAIL_ID.search(url)
            vid = vid_m.group(1) if vid_m else _clean(str(raw_id))
            if vid == _ADULT_TID or self._is_adult(vid):
                self.log("detail block adult vid=%s" % vid)
                return {'list': []}
            self._refresh_adult()
            if self._is_adult(vid):
                self.log("detail block adult(new) vid=%s" % vid)
                return {'list': []}
            html_text = self._get_html(url, timeout=15, tries=3)
            if not html_text:
                self.log("detail EMPTY url=%s" % url)
                return {'list': []}
            # 面包屑/详情命中伦理片也拒绝（防止快照后新增未及刷新）
            if re.search(r'href\s*=\s*["\'][^"\']*/vodtype/25\.html["\']', html_text, re.I) or \
                    re.search(r'<span\b[^>]*>\s*伦理片\s*</span>', html_text, re.I):
                self._adult_ids.add(vid)
                self.log("detail block adult(breadcrumb) vid=%s" % vid)
                return {'list': []}
            d = self._parse_detail(html_text, vid)
            if not d.get('title') and not d.get('lines'):
                self.log("detail invalid/empty vid=%s" % vid)
                return {'list': []}
            lines = d.get('lines') or []
            froms = [x[0] for x in lines]
            play_urls = ['#'.join(x[1]) for x in lines]
            vod = {
                'vod_id': vid,
                'vod_name': (d.get('title') or '')[:120],
                'vod_pic': d.get('pic') or DEFAULT_PIC,
                'vod_content': d.get('content') or INTRO_PREFIX,
                'vod_actor': d.get('actor') or '',
                'vod_director': d.get('director') or '',
                'vod_score': d.get('score') or '',
                'vod_remarks': d.get('remarks') or '',
                'vod_class': d.get('class') or '',
                'vod_year': d.get('year') or '',
                'vod_area': d.get('area') or '',
                'vod_lang': '',
                'vod_subtitle': d.get('subtitle') or '',
                'vod_play_from': "$$$".join(froms),
                'vod_play_url': "$$$".join(play_urls),
            }
            self.log("detail vid=%s name=%s remarks=%s class=%s area=%s year=%s lines=%d from=%s" % (
                vid, (d.get('title') or '')[:30], d.get('remarks') or '-',
                d.get('class') or '-', d.get('area') or '-', d.get('year') or '-',
                len(lines), "$$$".join(froms)))
            return {'list': [vod]}
        except Exception as e:
            self.log("detailContent ERR:", e)
            return {'list': []}

    # ===================== 契约: 播放解析 =====================
    def _fix_jimaoys(self, url):
        """jimaoys 部分子域返回 403 JSON；同路径切到 96/95/97 可用子域。"""
        u = _clean(url)
        m = re.match(r'^https?://(jimaoys\d+\.com)(/.*)$', u, re.I)
        if not m:
            return u
        path = m.group(2)
        if self._probe_stream(u, timeout=3, tries=1):
            return u
        for host in ('jimaoys96.com', 'jimaoys95.com', 'jimaoys97.com'):
            cand = 'https://' + host + path
            if self._probe_stream(cand, timeout=3, tries=1):
                return cand
        # 至少返回一个同路径可用候选（96 实测常通），避免返回已知 403 原域
        return 'https://jimaoys96.com' + path

    def _fix_wsy(self, url):
        """无声云 vN 子域偶发 503；同路径并发探测 vN/v4/v14/v1/v2，二次验证后取首个稳定可用。"""
        u = _clean(url)
        m = re.match(r'^https?://(v\d+\.wsyzym3u8\.com)(/.*)$', u, re.I)
        if not m:
            return u
        path = m.group(2)
        hosts = [m.group(1), 'v4.wsyzym3u8.com', 'v14.wsyzym3u8.com',
                 'v1.wsyzym3u8.com', 'v2.wsyzym3u8.com', 'v3.wsyzym3u8.com']
        seen = set()
        cands = []
        for h in hosts:
            if h.lower() not in seen:
                seen.add(h.lower())
                cands.append('https://' + h + path)
        first_ok = []
        for _round in range(3):
            ok_list = []
            lock = threading.Lock()
            done = threading.Event()

            def worker(cand):
                try:
                    got = self._probe_stream(cand, timeout=4, tries=1)
                    if got:
                        with lock:
                            ok_list.append(got)
                        done.set()
                except Exception:
                    pass

            for c in cands:
                try:
                    threading.Thread(target=worker, args=(c,), daemon=True).start()
                except Exception:
                    pass
            try:
                done.wait(4.5)
            except Exception:
                pass
            if ok_list:
                first_ok = list(ok_list)
                break
        if not first_ok:
            return u
        # 二次验证，避免并发探测刚好命中边缘节点、真正起播时又 503。
        for cand in first_ok:
            got = self._probe_stream(cand, timeout=4, tries=2)
            if got:
                return got
        return first_ok[0]

    def _fix_czzy(self, url):
        """厂长 svip 子域偶发 503；同路径切到 svip11 可用子域。"""
        u = _clean(url)
        m = re.match(r'^https?://([^.]+\.czzyplay\.com)(/.*)$', u, re.I)
        if not m:
            return u
        host, path = m.group(1), m.group(2)
        if self._probe_stream(u, timeout=2.5, tries=1):
            return u
        order = ['svip11.czzyplay.com', 'svip10.czzyplay.com', 'svip.czzyplay.com']
        if host.lower() == 'svip.czzyplay.com':
            order = ['svip11.czzyplay.com', 'svip10.czzyplay.com']
        for h2 in order:
            if h2.lower() == host.lower():
                continue
            cand = 'https://' + h2 + path
            got = self._probe_stream(cand, timeout=2.5, tries=1)
            if got:
                return got
        return u

    def _fix_xgplay(self, url):
        """西瓜 svip.xgplayN.com 偶发 503；同路径切到稳定镜像 svipN.dibgrt.com。"""
        u = _clean(url)
        m = re.match(r'^https?://svip\.xgplay(\d+)\.com(/.*)$', u, re.I)
        if not m:
            return u
        n, path = m.group(1), m.group(2)
        cand = 'https://svip%s.dibgrt.com%s' % (n, path)
        got = self._probe_stream(cand, timeout=4, tries=1)
        if got:
            return got
        if self._probe_stream(u, timeout=4, tries=1):
            return u
        return cand

    def _pick_media_candidate(self, candidates, base_url):
        """候选直链逐个轻量探测；返回首个可用，全部探测失败时返回首个候选兜底。"""
        fallback = ""
        for raw in candidates:
            cand = _abs_url(raw, base_url)
            if not cand:
                continue
            if 'jimaoys' in cand.lower():
                cand = self._fix_jimaoys(cand)
            if 'svip.xgplay' in cand.lower():
                cand = self._fix_xgplay(cand)
            if not fallback:
                fallback = cand
            if '.m3u8' not in cand.lower() and '.mp4' not in cand.lower():
                continue
            got = self._probe_stream(cand, timeout=4, tries=1)
            if got:
                return got
        return fallback

    def _resolve_share_page(self, url):
        """解析分享页：share-boot / var playlist / var main / const url。"""
        u = _clean(url).replace('\\/', '/')
        if not u:
            return ""
        # 厂长裸 svip 主域偶发全站 503，已知 svip11 同路径可用；直接优先尝试
        if re.match(r'^https?://svip\.czzyplay\.com(?:/|$)', u, re.I):
            u = re.sub(r'^https?://svip(\.czzyplay\.com)', r'https://svip11\1', u, flags=re.I)
        # 西瓜 svip.xgplayN 偶发 503，优先走同路径稳定镜像 svipN.dibgrt.com
        u_orig = u
        mx = re.match(r'^https?://svip\.xgplay(\d+)\.com(/.*)$', u, re.I)
        if mx:
            u = 'https://svip%s.dibgrt.com%s' % (mx.group(1), mx.group(2))
        html_text = self._get_external(u, timeout=10, tries=4)
        if not html_text and u_orig != u:
            html_text = self._get_external(u_orig, timeout=10, tries=2)
            if html_text:
                u = u_orig
        if not html_text and 'czzyplay.com' in u.lower():
            u2 = re.sub(r'^https?://[^.]+(\.czzyplay\.com)', r'https://svip11\1', u, flags=re.I)
            if u2 != u:
                html_text = self._get_external(u2, timeout=10, tries=3)
                if html_text:
                    u = u2
        if not html_text:
            return ""
        candidates = []

        # 1) jimaoys share-boot 内嵌 JSON sources
        sm = re.search(
            r'<script\b[^>]*id\s*=\s*["\']share-boot["\'][^>]*>([\s\S]*?)</script>',
            html_text, re.I)
        if sm:
            try:
                obj = json.loads(sm.group(1))
                for src in obj.get('sources') or []:
                    if isinstance(src, dict) and src.get('url'):
                        candidates.append(_abs_url(src.get('url'), u))
            except Exception as e:
                self.log("share-boot parse ERR:", e)

        # 2) mplayer 分享页 var playlist = '[{"url":"..."}]'
        pm = re.search(r'var\s+playlist\s*=\s*[\'"]([\s\S]*?)[\'"]\s*;', html_text, re.I)
        if pm:
            raw_pl = pm.group(1)
            try:
                pl = json.loads(raw_pl.replace('\\/', '/'))
                if isinstance(pl, list):
                    for item in pl:
                        if isinstance(item, dict) and item.get('url'):
                            candidates.append(_abs_url(item.get('url'), u))
            except Exception as e:
                self.log("playlist parse ERR:", e)

        # 3) mplayer/jiji/xigua 分享页 const url = "/.../index.m3u8?sign=..."
        for um in re.finditer(
                r'(?:const|let|var)\s+url\s*=\s*[\'"]([^\'"]+)[\'"]', html_text, re.I):
            val = _clean(um.group(1)).replace('\\/', '/')
            if val:
                candidates.append(_abs_url(val, u))

        # 4) mplayer var main = "/.../index.m3u8"
        for mm in re.finditer(r'(?:var|let|const)\s+main\s*=\s*[\'"]([^\'"]+)[\'"]',
                              html_text, re.I):
            val = _clean(mm.group(1)).replace('\\/', '/')
            if val:
                candidates.append(_abs_url(val, u))

        # 5) 兜底：脚本里明文 m3u8
        for jm in re.finditer(r'["\'](https?://[^"\']+?\.m3u8[^"\']*)["\']', html_text, re.I):
            val = _clean(jm.group(1)).replace('\\/', '/')
            if val:
                candidates.append(val)

        if not candidates:
            return ""
        picked = self._pick_media_candidate(candidates, u)
        return picked or ""

    def _decode_mac_url(self, u, encrypt):
        val = _clean(u).replace('\\/', '/')
        try:
            enc = int(encrypt or 0)
        except Exception:
            enc = 0
        if enc == 1:
            try:
                val = urllib.parse.unquote(val)
            except Exception:
                pass
        elif enc == 2:
            try:
                v1 = base64.b64decode(val).decode('utf-8', 'ignore')
                val = base64.b64decode(v1).decode('utf-8', 'ignore')
            except Exception:
                pass
        return val

    def _resolve_playback_url(self, flag, media_url):
        u = _clean(media_url).replace('\\/', '/')
        if not u:
            return ""
        u = _abs_url(u, self.site_url)
        low = u.lower()
        # 1) 直链 m3u8/mp4
        if '.m3u8' in low or '.mp4' in low:
            if 'jimaoys' in low:
                return self._fix_jimaoys(u)
            if 'wsyzym3u8.com' in low:
                return self._fix_wsy(u)
            if 'czzyplay.com' in low:
                return self._fix_czzy(u)
            if 'svip.xgplay' in low:
                return self._fix_xgplay(u)
            return u
        # 2) 金鹰云播 /play/{id} -> 与站点页面同一路径 + /index.m3u8
        if flag == 'jinyingyun' or 'kuktxu.com' in low:
            cand = u.rstrip('/') + '/index.m3u8'
            got = self._probe_stream(cand, timeout=4, tries=2)
            return got or cand
        # 3) 分享页/网页播放器
        cand = self._resolve_share_page(u)
        if cand:
            if 'jimaoys' in cand.lower():
                cand = self._fix_jimaoys(cand)
            return cand
        return ""

    def _extract_yj_short(self, html_text):
        obj = _extract_json_var(html_text, r'window\.YJ_SHORT\s*=\s*')
        if not isinstance(obj, dict):
            obj = _extract_json_var(html_text, r'YJ_SHORT\s*=\s*')
        return obj if isinstance(obj, dict) else None

    def playerContent(self, flag, id, vipFlags=None):
        play_url = ""
        try:
            raw = _clean(id)
            if not raw:
                return {'parse': 1, 'playUrl': '', 'url': '', 'header': {'User-Agent': UA}}
            play_url = raw if raw.startswith('http') else (
                self.site_url + raw if raw.startswith('/') else _abs_url(raw, self.site_url))
            now = time.time()
            with self._play_cache_lock:
                hit = self._play_cache.get(play_url)
            if hit and hit[1]:
                ttl = 12 if 'wsyzym3u8.com' in hit[1].lower() else 60
                if now - hit[0] < ttl:
                    return {'parse': 0, 'playUrl': '', 'url': hit[1], 'header': {'User-Agent': UA}}

            html_text = self._get_html(play_url, timeout=15, tries=3)
            if not html_text:
                return {'parse': 1, 'playUrl': '', 'url': play_url,
                        'header': {'User-Agent': UA}}

            media_url = ""
            play_from = _clean(flag)
            # 短剧专用模板
            short_obj = self._extract_yj_short(html_text)
            if short_obj:
                pm = _RE_PLAY_PATH.search(play_url)
                sid = pm.group(2) if pm else ""
                nid = pm.group(3) if pm else ""
                chosen = None
                for src in short_obj.get('sources') or []:
                    if not isinstance(src, dict):
                        continue
                    if sid and str(src.get('sid')) == str(sid):
                        chosen = src
                        break
                    if play_from and _clean(src.get('show')) == play_from:
                        chosen = src
                        break
                if chosen is None:
                    srcs = [x for x in (short_obj.get('sources') or []) if isinstance(x, dict)]
                    chosen = srcs[0] if srcs else None
                if chosen:
                    urls = chosen.get('urls') or []
                    if urls:
                        idx = 0
                        try:
                            if nid and int(nid) >= 1:
                                idx = int(nid) - 1
                        except Exception:
                            idx = 0
                        if idx < 0 or idx >= len(urls):
                            idx = 0
                        item = urls[idx]
                        if isinstance(item, dict):
                            media_url = _clean(item.get('u'))
                        elif isinstance(item, str):
                            media_url = _clean(item)
                    play_from = _clean(chosen.get('show')) or play_from
            else:
                # 常规播放页 window.player_aaaa JSON
                obj = _extract_json_var(html_text, r'(?:var\s+)?player_aaaa\s*=\s*')
                if isinstance(obj, dict):
                    media_url = self._decode_mac_url(obj.get('url') or '', obj.get('encrypt'))
                    play_from = _clean(obj.get('from')) or play_from

            if not media_url:
                self.log("player no media play=%s flag=%s" % (play_url[:120], flag or '-'))
                return {'parse': 1, 'playUrl': '', 'url': play_url,
                        'header': {'User-Agent': UA}}

            direct = self._resolve_playback_url(play_from, media_url)
            if direct:
                with self._play_cache_lock:
                    self._play_cache[play_url] = (now, direct)
                self.log("player direct flag=%s from=%s url=%s" % (
                    flag or '-', play_from or '-', direct[:160]))
                return {'parse': 0, 'playUrl': '', 'url': direct,
                        'header': {'User-Agent': UA}}

            self.log("player fallback parse1 play=%s flag=%s from=%s media=%s" % (
                play_url[:120], flag or '-', play_from or '-', media_url[:120]))
            return {'parse': 1, 'playUrl': '', 'url': play_url,
                    'header': {'User-Agent': UA}}
        except Exception as e:
            self.log("playerContent ERR:", e)
            try:
                u = _clean(id)
                if u and not u.startswith('http'):
                    u = self.site_url + u if u.startswith('/') else _abs_url(u, self.site_url)
            except Exception:
                u = _clean(id)
            return {'parse': 1, 'playUrl': '', 'url': u or play_url,
                    'header': {'User-Agent': UA}}

    # ===================== 其余契约 =====================
    def localProxy(self, param):
        try:
            return [200, 'image/gif', b'', '']
        except Exception:
            return [200, 'image/gif', b'', '']

    def isVideoFormat(self, url):
        try:
            u = str(url or '').lower()
            return '.m3u8' in u or '.mp4' in u or u.startswith('http')
        except Exception:
            return False

    def manualVideoCheck(self):
        return False

    def destroy(self):
        try:
            if self._session is not None:
                self._session.close()
        except Exception:
            pass
        self._session = None
        self._play_cache = {}

    def close(self):
        self.destroy()
