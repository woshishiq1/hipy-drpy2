# coding=utf-8
"""
网飞猫影视 www.allurespabeauty.com | TVBox Python 爬虫
站点实测：
  - 站点：网飞猫影视，MacCMS + MIP 模板（<html mip> / mip-img / mip-vd-tabs / mip-iframe），HTML 直出。
  - UA：完整移动 Chrome 130 UA 正常 200（桌面 UA 未作为主用；本脚本固定移动 UA）。
  - 导航主类原序：电视剧 2 / 电影 1 / 综艺 3 / 动漫 4；按用户要求短剧 29 提升为一级分类
    （排在 4 个主类之后），不再放进电视剧子类筛选；短剧保留地区/年份/排序三组筛选。
  - 列表：/all/{tid}.html、/all/{tid}-{page}.html，36 卡/页；页头 .stui-page .num 当前/总页。
  - 筛选/统一列表：/search.php?page=N&searchtype=5&tid=T[&area=..][&year=..][&order=..]。
    分类 class 选项来自 /all 页面子类（电影 5~12、电视剧 13~16/25~29、综艺 30~33、动漫 34~38）；
    地区 大陆/香港/台湾/日本/韩国/欧美/泰国/其他；年份 2026..2012/2010/more；
    排序 时间(time)/人气(hit)/推荐(commend)。筛选值全部按站点页面原序，不造子类。
  - 搜索：/search.php?searchword=关键词，翻页 ?page=N&searchword=...，36 卡/页。
  - search.php 盾：返回约 733B「请稍候」页，含 document.cookie="idc_search_browser=<32hex>" 与
    _idc_pass 重放；本脚本解析 token，显式 Cookie: idc_search_browser=...，追加 _idc_pass 重放；
    快速请求另会出现约 1449B「提示信息」小页，识别后退避 2.0s 重试，不把限流页当空结果。
  - 详情：/uty/{vid}.html；h3.title 片名，.stui-content__thumb mip-img 封面，
    .stui-content__detail p.data 解析类型/地区/年份/主演/导演；
    状态在 <meta name="title" content="片名+状态_在线播放..."> 中反推（详情封面本身无 pic-text）；
    无评分/语言/副标题字段，保持空串不编造；完整简介在 #desc .stui-content__desc，原样保留 @ 噪声文本。
  - 线路：详情 mip-vd-tabs 内首个 ul 是线路名 tab，随后各 ul.stui-content__playlist 按 DOM 原序配对；
    每个 li a 的 href=/play/{vid}-{sid}-{nid}.html，选集按 DOM 原序，不按 sid 数字排序。
  - 播放：播放页 mip-iframe src="/js/player/dmplayer/player/index.php?url=<m3u8>"；
    url 参数为直链 m3u8；master m3u8 取最高 BANDWIDTH 子流；直链 header 仅完整移动 Chrome UA。
  - 数量：所有分类/筛选/搜索 total 现场抓页，以页头「总页数 + 末页实际卡数」精算，零硬编码、零总数缓存；
    站点动漫父类 4 有 18146 条而 5 个可见子类合计 13751 条，差 4395 条为站方未暴露子类「动漫」，
    本脚本保留父类总量且不凭空添加站点未显示的子类选项（照站点实际面板）。
  - 首屏：homeContent 纯本地 0 网络毫秒级；homeVideoContent 缓存 + 后台 daemon 预热立即返回。
"""
import copy
import html
import json
import random
import re
import threading
import time
import urllib.parse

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
                print("[allure]", *args)
            except Exception:
                pass

    Spider = _BaseSpider


HOST = "https://www.allurespabeauty.com"
NAME = "网飞猫影视"
UA = ("Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/130.0.0.0 Mobile Safari/537.36")
DEFAULT_PIC = HOST + "/favicon.ico"
INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"

_SHOW_LIMIT = 36
_SEARCH_LIMIT = 36

# 首页导航主类原序（站点顶部导航：电视剧 / 电影 / 综艺 / 动漫）
_CLASSES = [
    {"type_id": "2", "type_name": "电视剧"},
    {"type_id": "1", "type_name": "电影"},
    {"type_id": "3", "type_name": "综艺"},
    {"type_id": "4", "type_name": "动漫"},
    {"type_id": "29", "type_name": "短剧"},
]
_CLASS_NAMES = {c["type_id"]: c["type_name"] for c in _CLASSES}

# 分类筛选里的子类（按站点 /all/{父} 页面筛选面板原序；短剧 29 属于电视剧）
_SUBS = {
    "1": [("动作片", "5"), ("喜剧片", "6"), ("爱情片", "7"), ("科幻片", "8"),
          ("恐怖片", "9"), ("剧情片", "10"), ("战争片", "11"), ("纪录片", "12")],
    "2": [("国产剧", "13"), ("香港剧", "14"), ("台湾剧", "15"), ("欧美剧", "16"),
          ("韩国剧", "25"), ("日本剧", "26"), ("泰国剧", "27"), ("海外剧", "28")],
    "3": [("大陆综艺", "30"), ("港台综艺", "31"), ("日韩综艺", "32"), ("欧美综艺", "33")],
    "4": [("大陆动漫", "34"), ("日本动漫", "35"), ("欧美动漫", "36"),
          ("海外动漫", "37"), ("动画片", "38")],
}
_SUB_TO_BASE = {}
for _base, _items in _SUBS.items():
    for _nm, _tid in _items:
        _SUB_TO_BASE[_tid] = _base

# 站点筛选面板原序（地区 8 项；年份 2026..2012、2010、more，站点本身没有 2011）
_AREA_VALS = ["大陆", "香港", "台湾", "日本", "韩国", "欧美", "泰国", "其他"]
_YEAR_VALS = ["2026", "2025", "2024", "2023", "2022", "2021", "2020", "2019",
              "2018", "2017", "2016", "2015", "2014", "2013", "2012", "2010", "more"]
_ORDER_VALS = ["time", "hit", "commend"]
_ORDER_NAMES = [("时间", "time"), ("人气", "hit"), ("推荐", "commend")]

_ALLOWED = {
    "area": set(_AREA_VALS),
    "year": set(_YEAR_VALS),
    "order": set(_ORDER_VALS),
}


def _build_filters():
    out = {}
    for p in ("1", "2", "3", "4", "29"):
        groups = []
        # 短剧 29 已提升为一级分类：站点 /all/29 的「按分类」实际是电视剧兄弟子类，
        # 不再放进短剧筛选，避免把电视剧分类挂到短剧下面；短剧只保留地区/年份/排序。
        if _SUBS.get(p):
            groups.append(
                {"key": "class", "name": "分类",
                 "value": [{"n": "全部", "v": ""}] +
                          [{"n": nm, "v": tid} for nm, tid in _SUBS[p]]})
        groups.extend([
            {"key": "area", "name": "地区",
             "value": [{"n": "全部", "v": ""}] +
                      [{"n": a, "v": a} for a in _AREA_VALS]},
            {"key": "year", "name": "年份",
             "value": [{"n": "全部", "v": ""}] +
                      [{"n": y, "v": y} for y in _YEAR_VALS]},
            {"key": "order", "name": "排序",
             "value": [{"n": nm, "v": v} for nm, v in _ORDER_NAMES]},
        ])
        out[p] = groups
    return out


_STATIC_FILTERS = _build_filters()

_RE_CARD = re.compile(
    r'<a\b([^>]*\bclass\s*=\s*["\'][^"\']*stui-vodlist__thumb[^"\']*["\'][^>]*)>([\s\S]*?)</a>',
    re.I,
)
_RE_DETAIL_ID = re.compile(r'/uty/(\d+)\.html', re.I)
_RE_PLAY_PATH = re.compile(r'/play/(\d+)-(\d+)-(\d+)\.html', re.I)
_RE_NUM = re.compile(
    r'<span[^>]*class=["\'][^"\']*\bnum\b[^"\']*["\'][^>]*>\s*(\d+)\s*/\s*(\d+)\s*</span>',
    re.I,
)
_RE_PEOPLE = re.compile(r'<a\b[^>]*>([\s\S]*?)</a>', re.I)


def _attr(attrs, name):
    m = re.search(r'(?:^|\s)%s\s*=\s*["\']([^"\']*)["\']' % re.escape(name), attrs or "", re.I)
    return m.group(1) if m else ""


def _strip_tags(s):
    return re.sub(r'<[^>]+>', '', s or '')


def _clean(s):
    if s is None:
        return ""
    s = str(s)
    # 按浏览器可见文本还原 HTML 实体（含无分号 &lt@ 等；站点 115285 简介实测）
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
    s = s.replace('&nbsp;', ' ')
    return re.sub(r'\s+', ' ', s).strip(' ,，/、')


def _abs_url(u, base):
    u = _clean(u)
    if not u:
        return ""
    if u.startswith('//'):
        return 'https:' + u
    if u.startswith('http://') or u.startswith('https://'):
        return u
    if u.startswith('/'):
        return base.rstrip('/') + u
    return urllib.parse.urljoin(base.rstrip('/') + '/', u)


def _unquote_once(u):
    try:
        return urllib.parse.unquote(u or '')
    except Exception:
        return u or ''


class Spider(_BaseSpider):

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
        self._home_cache = (0.0, None)
        self._home_warm_started = False
        self._guard_cookie = ""
        self.log("init site=%s" % self.site_url)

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
            ad = requests.adapters.HTTPAdapter(pool_connections=10, pool_maxsize=10, max_retries=0)
            s.mount('https://', ad)
            s.mount('http://', ad)
            self._session = s
        return self._session

    def _get(self, url, timeout=15, tries=3, headers=None):
        url = _abs_url(url, self.site_url)
        if not url:
            return None
        last = None
        for attempt in range(max(1, int(tries))):
            try:
                h = dict(self.headers)
                if headers:
                    h.update(headers)
                r = self._ensure().get(url, headers=h, timeout=timeout,
                                       verify=False, allow_redirects=True)
                last = r
                if r.status_code == 200 and r.content:
                    try:
                        r.encoding = 'utf-8'
                    except Exception:
                        pass
                    return r
                if r.status_code in (403, 429, 500, 502, 503, 504):
                    time.sleep(0.28 * (attempt + 1))
            except Exception as e:
                last = e
                if attempt >= 1:
                    self.log("GET ERR(%d) %s: %s" % (attempt + 1, url[:120], e))
                time.sleep(0.25 * (attempt + 1))
        return None

    def _get_html(self, url, timeout=15, tries=3, headers=None):
        r = self._get(url, timeout=timeout, tries=tries, headers=headers)
        if r is not None and getattr(r, 'status_code', 0) == 200:
            return r.text or ''
        return ''

    def _is_guard_page(self, text):
        t = text or ''
        return ('idc_search_browser=' in t[:4000]) or ('_idc_pass' in t[:4000] and len(t) < 3000)

    def _is_block_page(self, text):
        t = text or ''
        if not t:
            return True
        if len(t) < 3000 and ('提示信息' in t or '请稍候' in t or
                              '访问过于频繁' in t or '系统提示' in t):
            return True
        return False

    def _with_pass(self, url):
        try:
            parts = urllib.parse.urlsplit(url)
            q = urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
            q = [(k, v) for k, v in q if k != '_idc_pass']
            q.append(('_idc_pass', ''.join(
                random.choice('abcdefghijklmnopqrstuvwxyz0123456789') for _ in range(12))))
            return urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path,
                                            urllib.parse.urlencode(q), parts.fragment))
        except Exception:
            sep = '&' if '?' in url else '?'
            return url + sep + '_idc_pass=' + ''.join(
                random.choice('abcdefghijklmnopqrstuvwxyz0123456789') for _ in range(12))

    def _fetch_guarded(self, url, timeout=15, tries=6):
        """search.php 专用：过 idc_search_browser 盾 + 识别「提示信息」限流小页。"""
        url = _abs_url(url, self.site_url)
        if not url:
            return ''
        for attempt in range(max(1, int(tries))):
            h = dict(self.headers)
            if self._guard_cookie:
                h['Cookie'] = self._guard_cookie
            try:
                r = self._ensure().get(url, headers=h, timeout=timeout,
                                       verify=False, allow_redirects=True)
                try:
                    r.encoding = 'utf-8'
                except Exception:
                    pass
                txt = r.text or ''
            except Exception as e:
                self.log("GUARD GET ERR(%d) %s: %s" % (attempt + 1, url[:120], e))
                time.sleep(0.5 + 0.4 * attempt)
                continue

            if self._is_guard_page(txt):
                m = re.search(r'idc_search_browser=([0-9a-fA-F]{16,64})', txt)
                if m:
                    token = m.group(1)
                    self._guard_cookie = "idc_search_browser=" + token
                    try:
                        host = urllib.parse.urlparse(url).hostname or ''
                        if host:
                            self._ensure().cookies.set('idc_search_browser', token,
                                                       domain=host, path='/')
                    except Exception:
                        pass
                    u2 = self._with_pass(url)
                    h2 = dict(self.headers)
                    h2['Cookie'] = self._guard_cookie
                    try:
                        r2 = self._ensure().get(u2, headers=h2, timeout=timeout,
                                                verify=False, allow_redirects=True)
                        try:
                            r2.encoding = 'utf-8'
                        except Exception:
                            pass
                        t2 = r2.text or ''
                    except Exception as e:
                        self.log("GUARD REPLAY ERR %s: %s" % (attempt + 1, e))
                        time.sleep(0.5 + 0.4 * attempt)
                        continue
                    if not self._is_guard_page(t2) and not self._is_block_page(t2):
                        return t2
                    txt = t2
                if self._is_guard_page(txt):
                    time.sleep(0.45 + 0.35 * attempt)
                    continue

            if self._is_block_page(txt):
                self.log("search/limit small page, wait 2.0s (attempt=%d)" % (attempt + 1))
                time.sleep(2.0)
                continue
            return txt
        return ''

    def _fetch_list(self, url, timeout=12, tries=2):
        """分类列表 /all 直连；带 search.php 筛选走盾处理。"""
        if '/search.php' in (url or ''):
            return self._fetch_guarded(url, timeout=timeout, tries=5)
        return self._get_html(url, timeout=timeout, tries=tries)

    # ===================== 卡片/页数解析 =====================
    def _parse_cards(self, html_text, scoped=False):
        out = []
        seen = set()
        region = html_text or ''
        for m in _RE_CARD.finditer(region):
            attrs, body = m.group(1), m.group(2)
            href = _attr(attrs, 'href')
            hm = _RE_DETAIL_ID.search(href)
            if not hm:
                continue
            vid = hm.group(1)
            if vid in seen:
                continue
            seen.add(vid)
            title = _clean(_attr(attrs, 'title'))
            if not title:
                title = _clean(_strip_tags(body))
            pic = (_attr(attrs, 'data-original') or _attr(attrs, 'data-src')
                   or _attr(attrs, 'src'))
            if not pic:
                im = re.search(r'<mip-img\b[^>]*>|<img\b[^>]*>', body, re.I)
                if im:
                    tag = im.group(0)
                    pic = (_attr(tag, 'src') or _attr(tag, 'data-original')
                           or _attr(tag, 'data-src'))
                    if not title:
                        title = _clean(_attr(tag, 'alt'))
            else:
                im = re.search(r'<mip-img\b[^>]*>|<img\b[^>]*>', body, re.I)
                if im and not _attr(attrs, 'title'):
                    title = _clean(_attr(im.group(0), 'alt'))
            rem = ""
            rm = re.search(r'<span[^>]*class=["\'][^"\']*pic-text[^"\']*["\'][^>]*>([\s\S]*?)</span>',
                           body, re.I)
            if rm:
                rem = _clean(_strip_tags(rm.group(1)))
            out.append({
                'vod_id': vid,
                'vod_name': title[:100],
                'vod_pic': _abs_url(pic, self.site_url) or DEFAULT_PIC,
                'vod_remarks': rem,
            })
        return out

    def _parse_page_info(self, html_text):
        """返回 (当前页, 总页数)。站点页头 <span class="num">1/1747</span>。"""
        h = html_text or ''
        m = _RE_NUM.search(h)
        if m:
            return int(m.group(1)), max(1, int(m.group(2)))
        pages = [int(x) for x in re.findall(r'/all/\d+-(\d+)\.html', h)]
        if pages:
            return 1, max(pages)
        if '/search.php' in h:
            pages = [int(x) for x in re.findall(r'[?&]page=(\d+)', h)]
            if pages:
                return 1, max(pages)
        return 1, 1

    def _exact_total(self, fetch_last_html, page, pagecount, cards):
        """以页头总页数 + 末页实际卡数精算 total；不使用固定每页数估计。"""
        if pagecount <= 1:
            return len(cards)
        if page == pagecount:
            return (pagecount - 1) * _SHOW_LIMIT + len(cards)
        try:
            last_html = fetch_last_html()
            if last_html:
                last_cards = self._parse_cards(last_html)
                return (pagecount - 1) * _SHOW_LIMIT + len(last_cards)
        except Exception as e:
            self.log("last page ERR:", e)
        # 极端网络失败兜底：不伪造总数，按已知总页数下限记录并写日志，正常流程不会走到这里
        self.log("WARN last page empty, pagecount=%d" % pagecount)
        return max(0, (pagecount - 1) * _SHOW_LIMIT)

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
            html = self._get_html(self.site_url + '/', timeout=10, tries=2)
            cards = self._parse_cards(html) if html else []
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
            if cards and now - ts < 180:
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

        area = self._val(ext, 'area')
        year = self._val(ext, 'year')
        order = self._val(ext, 'order')
        if area not in _ALLOWED['area']:
            area = ""
        if year not in _ALLOWED['year']:
            year = ""
        if order not in _ALLOWED['order']:
            order = ""
        pg = max(1, int(page or 1))

        # 默认/纯时间排序：走 /all 直出分页（无盾，和网站 /all 一致）
        if not area and not year and (not order or order == 'time'):
            if pg <= 1:
                return "%s/all/%s.html" % (self.site_url, use_tid)
            return "%s/all/%s-%d.html" % (self.site_url, use_tid, pg)

        params = [('page', str(pg)), ('searchtype', '5'), ('tid', use_tid)]
        if area:
            params.append(('area', area))
        if year:
            params.append(('year', year))
        if order:
            params.append(('order', order))
        return "%s/search.php?%s" % (self.site_url, urllib.parse.urlencode(params))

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
            html = self._fetch_list(url, timeout=12, tries=2)
            if not html:
                self.log("category EMPTY tid=%s page=%s url=%s" % (tid, page, url[:160]))
                return {'list': [], 'page': page, 'pagecount': 1,
                        'limit': _SHOW_LIMIT, 'total': 0}
            cards = self._parse_cards(html)
            cur, pagecount = self._parse_page_info(html)
            if pagecount < 1:
                pagecount = 1

            def _last_html():
                u = self._category_url(tid, pagecount, extend)
                return self._fetch_list(u, timeout=10, tries=2)

            total = self._exact_total(_last_html, page, pagecount, cards)
            self.log("category tid=%s page=%s cards=%d total=%d pages=%d url=%s" % (
                tid, page, len(cards), total, pagecount, url[:160]))
            return {'list': cards, 'page': page, 'pagecount': pagecount,
                    'limit': _SHOW_LIMIT, 'total': int(total)}
        except Exception as e:
            self.log("categoryContent ERR:", e)
            return {'list': [], 'page': page, 'pagecount': 1,
                    'limit': _SHOW_LIMIT, 'total': 0}

    # ===================== 契约: 搜索 =====================
    def _search_url(self, kw, page):
        if page <= 1:
            return self.site_url + "/search.php?searchword=" + urllib.parse.quote(kw)
        return "%s/search.php?page=%d&searchword=%s" % (
            self.site_url, page, urllib.parse.quote(kw))

    def _search_html(self, kw, page):
        url = self._search_url(kw, page)
        return self._fetch_guarded(url, timeout=15, tries=5)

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
            html = self._search_html(kw, page)
            if not html:
                return {'list': [], 'page': page, 'pagecount': 1,
                        'limit': _SEARCH_LIMIT, 'total': 0}
            cards = self._parse_cards(html)
            cur, pagecount = self._parse_page_info(html)
            if pagecount < 1:
                pagecount = 1

            def _last_html():
                return self._search_html(kw, pagecount)

            total = self._exact_total(_last_html, page, pagecount, cards)
            if page == 1 and not cards and pagecount <= 1:
                total = 0
            self.log("search kw=%s page=%s cards=%d total=%d pages=%d" % (
                kw, page, len(cards), total, pagecount))
            return {'list': cards, 'page': page, 'pagecount': pagecount,
                    'limit': _SEARCH_LIMIT, 'total': int(total)}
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
            return self.site_url + "/uty/%s.html" % m.group(1)
        m = re.search(r'/play/(\d+)-', raw)
        if m:
            return self.site_url + "/uty/%s.html" % m.group(1)
        m = re.match(r'^(\d+)$', raw)
        if m:
            return self.site_url + "/uty/%s.html" % m.group(1)
        return ""

    def _parse_people(self, phtml, label):
        anchors = [_clean_person(_strip_tags(x)) for x in _RE_PEOPLE.findall(phtml or '')]
        anchors = [x for x in anchors if x]
        if anchors:
            return ", ".join(anchors)
        text = _clean(_strip_tags(phtml))
        text = re.sub(r'^\s*%s\s*[：:]\s*' % re.escape(label), '', text)
        return _clean_person(text)

    def _field_in_pdata(self, phtml, label):
        m = re.search(r'>\s*%s\s*[：:]\s*</span>([^<]*)' % re.escape(label), phtml or '')
        if not m:
            m = re.search(r'%s\s*[：:]\s*([^<]*)' % re.escape(label), phtml or '')
        return _clean(m.group(1)) if m else ""

    def _parse_detail_lines(self, html_text):
        lines = []
        try:
            tm = re.search(r'<mip-vd-tabs\b[^>]*>([\s\S]*?)</mip-vd-tabs>', html_text or '', re.I)
            region = tm.group(1) if tm else (html_text or '')
            uls = re.findall(r'<ul\b([^>]*)>([\s\S]*?)</ul>', region, re.I)
            if not uls:
                return []
            names = []
            if 'stui-content__playlist' not in (uls[0][0] or ''):
                for nm in re.findall(r'<li\b[^>]*>([\s\S]*?)</li>', uls[0][1], re.I):
                    n = _clean(_strip_tags(nm))
                    if n:
                        names.append(n)
                play_blocks = [body for attrs, body in uls[1:]
                               if 'stui-content__playlist' in (attrs or '')]
            else:
                play_blocks = [body for attrs, body in uls
                               if 'stui-content__playlist' in (attrs or '')]
            for idx, body in enumerate(play_blocks):
                line_name = names[idx] if idx < len(names) and names[idx] else ("线路%d" % (idx + 1))
                eps = []
                seen = set()
                for am in re.finditer(r'<a\b([^>]*)>([\s\S]*?)</a>', body, re.I):
                    attrs, inner = am.groups()
                    href = _attr(attrs, 'href')
                    pm = _RE_PLAY_PATH.search(href or '')
                    if not pm:
                        continue
                    if href in seen:
                        continue
                    seen.add(href)
                    epname = _clean(_attr(attrs, 'title')) or _clean(_strip_tags(inner))
                    if not epname:
                        epname = "第%s集" % pm.group(3)
                    eps.append("%s$%s" % (epname, _abs_url(href, self.site_url)))
                if eps:
                    lines.append((line_name, eps))
        except Exception as e:
            self.log("detail lines ERR:", e)
        return lines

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
            html = self._get_html(url, timeout=15, tries=2)
            if not html:
                self.log("detail EMPTY url=%s" % url)
                return {'list': []}
            vid_m = _RE_DETAIL_ID.search(url)
            vid = vid_m.group(1) if vid_m else str(raw_id)

            # 详情主块：标题、封面、数据行
            pos = html.find('stui-content__detail')
            detail_block = html[pos:pos + 26000] if pos >= 0 else html

            tm = re.search(r'<h3[^>]*class=["\'][^"\']*\btitle\b[^"\']*["\'][^>]*>([\s\S]*?)</h3>',
                           detail_block, re.I)
            title = _clean(_strip_tags(tm.group(1))) if tm else ""

            # 封面：thumb 块内 mip-img/img 的 src
            pic = ""
            tp = html.find('stui-content__thumb')
            if tp >= 0 and pos > tp:
                thumb_block = html[tp:pos]
                im = re.search(r'<mip-img\b[^>]*>|<img\b[^>]*>', thumb_block, re.I)
                if im:
                    tag = im.group(0)
                    pic = (_attr(tag, 'src') or _attr(tag, 'data-original')
                           or _attr(tag, 'data-src'))
            if not pic:
                im = re.search(r'<mip-img\b[^>]*>|<img\b[^>]*>', detail_block, re.I)
                if im:
                    tag = im.group(0)
                    pic = (_attr(tag, 'src') or _attr(tag, 'data-original')
                           or _attr(tag, 'data-src'))

            # 状态：meta title = 片名 + 状态 + _在线播放...
            remarks = ""
            mt = re.search(r'<meta[^>]*name=["\']title["\'][^>]*content=["\']([^"\']*)["\']', html, re.I)
            if not mt:
                mt = re.search(r'<meta[^>]*content=["\']([^"\']*)["\'][^>]*name=["\']title["\']', html, re.I)
            if mt:
                head = _clean(mt.group(1))
                hm = re.match(r'^(.+?)_在线播放', head, re.I)
                if hm:
                    head = hm.group(1).strip()
                if title and head.startswith(title):
                    remarks = _clean(head[len(title):])
                elif head and head != title:
                    remarks = head

            # 类型/地区/年份/主演/导演：p.data 原序
            vod_class = ""
            vod_area = ""
            vod_year = ""
            actor, director = "", ""
            data_blocks = re.findall(
                r'<p[^>]*class=["\'][^"\']*\bdata\b[^"\']*["\'][^>]*>([\s\S]*?)</p>',
                detail_block, re.I)
            for phtml in data_blocks:
                ptxt = _strip_tags(phtml)
                if '类型' in ptxt and not vod_class:
                    vod_class = self._field_in_pdata(phtml, '类型')
                if '地区' in ptxt and not vod_area:
                    vod_area = self._field_in_pdata(phtml, '地区')
                if '年份' in ptxt and not vod_year:
                    vod_year = self._field_in_pdata(phtml, '年份')
                if '主演' in ptxt and not actor:
                    actor = self._parse_people(phtml, '主演')
                if '导演' in ptxt and not director:
                    director = self._parse_people(phtml, '导演')

            # 简介全文：优先 #desc 内 .stui-content__desc；兜底 p.desc 预览
            desc = ""
            dm = re.search(
                r'<div[^>]*class=["\'][^"\']*stui-content__desc[^"\']*["\'][^>]*>([\s\S]*?)</div>',
                html, re.I)
            if dm:
                desc = _clean(_strip_tags(dm.group(1)))
            if not desc:
                pm = re.search(
                    r'<p[^>]*class=["\'][^"\']*\bdesc\b[^"\']*["\'][^>]*>([\s\S]*?)</p>',
                    html, re.I)
                if pm:
                    d = _clean(_strip_tags(pm.group(1)))
                    d = re.sub(r'^\s*简介\s*[：:]\s*', '', d)
                    d = re.sub(r'\s*详细\s*>\s*$', '', d)
                    desc = _clean(d)
            if desc in ('暂无简介', '暂无剧情', '暂无', '无', 'N/A', 'null'):
                desc = ""
            content = INTRO_PREFIX + ("\n" + desc if desc else "")

            lines = self._parse_detail_lines(html)
            if not title and not lines:
                self.log("detail invalid/empty vid=%s" % vid)
                return {'list': []}
            froms = [x[0] for x in lines]
            play_urls = ["#".join(x[1]) for x in lines]

            vod = {
                'vod_id': vid,
                'vod_name': title[:100],
                'vod_pic': _abs_url(pic, self.site_url) or DEFAULT_PIC,
                'vod_content': content,
                'vod_actor': actor,
                'vod_director': director,
                'vod_score': "",
                'vod_remarks': remarks,
                'vod_class': vod_class,
                'vod_year': vod_year,
                'vod_area': vod_area,
                'vod_lang': "",
                'vod_subtitle': "",
                'vod_play_from': "$$$".join(froms),
                'vod_play_url': "$$$".join(play_urls),
            }
            self.log("detail vid=%s name=%s remarks=%s class=%s area=%s year=%s lines=%d from=%s" % (
                vid, title[:30], remarks or '-', vod_class or '-', vod_area or '-',
                vod_year or '-', len(lines), "$$$".join(froms)))
            return {'list': [vod]}
        except Exception as e:
            self.log("detailContent ERR:", e)
            return {'list': []}

    # ===================== 契约: 播放 =====================
    def _extract_direct(self, html_text):
        h = html_text or ''
        # 1) mip-iframe src 内 url= 参数（本站播放页形态）
        for im in re.finditer(r'<mip-iframe\b[^>]*>', h, re.I):
            tag = im.group(0)
            src = _clean(_attr(tag, 'src') or _attr(tag, 'data-src'))
            if not src:
                continue
            if '.m3u8' in src and 'url=' not in src:
                return src
            if 'url=' in src:
                try:
                    q = urllib.parse.parse_qs(urllib.parse.urlparse(src).query)
                    if q.get('url'):
                        val = q['url'][0]
                        return _unquote_once(val)
                except Exception:
                    pass
                m = re.search(r'[?&]url=([^&"\']+)', src)
                if m:
                    val = _clean(m.group(1))
                    if val.startswith('http') or val.startswith('//'):
                        return _unquote_once(val)
            if src.startswith('http') and '.m3u8' in src:
                return src
        # 2) 兜底：iFrame/播放配置里的明文 url
        for pat in (
            r'(?:var\s+now|player_aaaa\s*=\s*\{[^}]*?"url")\s*[:=]\s*["\']([^"\']+)["\']',
            r'"url"\s*:\s*"([^"]+)"',
            r'[?&]url=(https?%3A%2F%2F[^&"\']+\.m3u8[^&"\']*)',
            r'[?&]url=(https?://[^&"\']+\.m3u8[^&"\']*)',
        ):
            m = re.search(pat, h, re.I)
            if m:
                val = _clean(m.group(1)).replace('\\/', '/')
                return _unquote_once(val)
        return ""

    def _resolve_master_m3u8(self, url):
        """master m3u8 取最高 BANDWIDTH 子流；单次 1.2s 探测，失败原样返回 master。
        不再二次探测子流（子流不可达时 master 本身也不可达），避免 CDN 抖动拖慢壳子。"""
        try:
            u = _clean(url)
            if '.m3u8' not in u.lower():
                return u
            try:
                r = self._ensure().get(u, headers={'User-Agent': UA}, timeout=1.2,
                                       verify=False, allow_redirects=True)
            except Exception:
                return u
            if r.status_code != 200 or not r.content:
                return u
            try:
                r.encoding = 'utf-8'
            except Exception:
                pass
            text = r.text or ''
            if '#EXT-X-STREAM-INF' not in text:
                return u
            lines = text.splitlines()
            variants = []
            for i, line in enumerate(lines):
                if line.startswith('#EXT-X-STREAM-INF'):
                    bw = re.search(r'BANDWIDTH=(\d+)', line)
                    bwv = int(bw.group(1)) if bw else 0
                    nxt = ''
                    for k in range(i + 1, len(lines)):
                        x = lines[k].strip()
                        if x and not x.startswith('#'):
                            nxt = x
                            break
                    if nxt:
                        variants.append((bwv, urllib.parse.urljoin(u, nxt)))
            if not variants:
                return u
            variants.sort(key=lambda x: x[0], reverse=True)
            return variants[0][1]
        except Exception:
            return url

    def playerContent(self, flag, id, vipFlags=None):
        try:
            raw = _clean(id)
            if not raw:
                return {'parse': 1, 'playUrl': '', 'url': '', 'header': {'User-Agent': UA}}
            play_url = raw if raw.startswith('http') else (
                self.site_url + raw if raw.startswith('/') else _abs_url(raw, self.site_url))
            key = play_url
            now = time.time()
            hit = self._play_cache.get(key)
            if hit and now - hit[0] < 60 and hit[1]:
                return {'parse': 0, 'playUrl': '', 'url': hit[1], 'header': {'User-Agent': UA}}
            html = self._get_html(play_url, timeout=12, tries=2)
            if not html:
                return {'parse': 1, 'playUrl': '', 'url': play_url, 'header': {'User-Agent': UA}}
            direct = self._extract_direct(html)
            if direct and (direct.startswith('//') or direct.startswith('http')):
                direct = _abs_url(direct, self.site_url)
                direct = self._resolve_master_m3u8(direct)
                self._play_cache[key] = (now, direct)
                self.log("player direct from=%s url=%s" % (flag or '-', direct[:140]))
                return {'parse': 0, 'playUrl': '', 'url': direct,
                        'header': {'User-Agent': UA}}
            self.log("player fallback parse1 url=%s" % play_url[:140])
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
            return {'parse': 1, 'playUrl': '', 'url': u,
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
        self._guard_cookie = ""

    def close(self):
        self.destroy()
