# -*- coding: utf-8 -*-
"""电影人生（dyplay.cc 系镜像域名）—— OK影视 / TVBox 标准 py 源插件

配置示例：
{"key":"py_dyplay","name":"📱dyplayᵖʸ｜Add","type":3,
 "api":"./py/dyplay.py","searchable":1,"changeable":1,"quickSearch":1,
 "filterable":1,"playerType":2}

站点结构（Tailwind 自研模板，非 MacCMS）：
- 首页：/ ，卡片 <div class="group relative flex flex-col h-full">，详情链接
  /movie/{hash}-{id}.html（电影）/tv/{hash}-{id}.html（剧集、综艺、动漫、短剧）
- 分类：/dianying.html /dianshiju.html /zongyi.html /dongman.html /duanju.html
  每页 24 条，分页 ?page=N（0 基），筛选 ?class=&area=&year=&sort_field=
- 搜索：/s.html?name={关键词}&page={N}&sort_field=_id（0 基，每页 24 条）
- 详情：/movie|tv/{hash}-{id}.html ，线路 tab（data-origin）+ 剧集锚点
  /{movie|tv}/{hash}/{play_id}.html?origin=xx&p=N ，另有 box_data.url
- 播放页：window.playcovers = JSON.parse("...") 给出该线路每一集的
  /api/m3u8?origin=..&url={m3u8_id}
- 解析：https://box.dyrs.com.de/api/super?id={m3u8_id}[&origin=..] 是 master
  playlist，其中的 /api/m3u8?id=..&raw=1 或 /api/direct?id=..&origin=vip1
  最终落到 CDN 直链 m3u8（真 TS 分片）；/api/ts?... 代理分片会 302 到
  gimg*.baidu.com 返回 PNG 壳，所以不走代理分片。

多域名：dyplay.cc / dyrs*.cc / dyrs*.vip / dyvip*.cc 等为同一套数据的镜像，
脚本对多个域名并发探测、谁先返回 200 用谁，并记住可用域名。
模块导入阶段不发任何网络请求；init 只做本地状态初始化，可被重复调用。
"""
import html
import http.cookiejar
import json
import os
import re
import ssl
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

try:
    import queue
except Exception:  # pragma: no cover
    import Queue as queue  # type: ignore

try:
    _HERE = os.path.dirname(os.path.abspath(__file__))
    for _p in (_HERE, os.path.dirname(_HERE)):
        if _p and _p not in sys.path:
            sys.path.append(_p)
except Exception:
    pass

try:
    import requests
except Exception:
    requests = None

try:
    if requests is not None:
        requests.packages.urllib3.disable_warnings()
except Exception:
    pass


class _BaseSpider(object):
    """base.spider 缺失或导入失败时的兜底基类（接口与 CatVod/TVBox 一致）。"""

    def __init__(self):
        self.extend = ''

    def init(self, *args, **kwargs):
        pass

    def getName(self):
        return ''

    def getDependence(self):
        return []

    def homeContent(self, filter):
        return {'class': [], 'list': []}

    def homeVideoContent(self):
        return {'list': []}

    def categoryContent(self, tid, pg, filter, extend):
        return {'list': []}

    def detailContent(self, ids):
        return {'list': []}

    def searchContent(self, key, quick, pg='1'):
        return {'list': []}

    def playerContent(self, flag, id, vipFlags):
        return {}

    def liveContent(self, url):
        return ''

    def proxy(self, params):
        return [404, 'text/plain', '']

    def localProxy(self, param):
        return [404, 'text/plain', '']

    def isVideoFormat(self, url):
        return False

    def manualVideoCheck(self):
        return False

    def action(self, action):
        return {}

    def destroy(self):
        pass


try:
    from base.spider import Spider as BaseSpider
except Exception:
    BaseSpider = _BaseSpider

SITE_NAME = '电影人生'
SITE_URL = 'https://dyplay.cc'
# 同一套数据的不同镜像域名（首页/详情/播放页同模板），并发探测取第一个成功的。
HOSTS = [
    'https://dyplay.cc',
    'https://dyrsvip.net',
    'https://dyrs1.cc',
    'https://dyrs1.vip',
    'https://dyrs2.cc',
    'https://dyrs3.cc',
    'https://dyrs7.vip',
    'https://dyrsgo.cc',
    'https://dyvip1.cc',
    'https://dyvip2.cc',
    'https://gddyrs.cc',
    'https://viprs1.cc',
]
# 图片走站内 /img/id/{hash}.jpg，站方的图片加速域（preurls 里的第一个）。
IMG_HOST = 'https://pic2.tupian.click'
# 播放解析用的 box 接口域；详情/播放页里的 box_data.url 若不同会覆盖它。
BOX_HOST = 'https://box.dyrs.com.de'
UA = ('Mozilla/5.0 (Linux; Android 14; MEIZU 20) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36')
VIDEO_RE = re.compile(r'(?i)\.(?:m3u8|mp4|m4v|flv|mpd|mkv)(?:$|[?#])')
M3U8_RE = re.compile(r'^[0-9a-f]{16,40}$', re.I)

CATEGORIES = [
    {'type_id': 'dianying', 'type_name': '电影'},
    {'type_id': 'dianshiju', 'type_name': '电视剧'},
    {'type_id': 'zongyi', 'type_name': '综艺'},
    {'type_id': 'dongman', 'type_name': '动漫'},
    {'type_id': 'duanju', 'type_name': '短剧'},
]
SLUGS = [c['type_id'] for c in CATEGORIES]

# 各频道「类型」筛选（站内导航，首页解析失败时用这份兜底）
DEFAULT_CLASSES = {
    'dianying': ['剧情', '喜剧', '动作', '爱情', '惊悚', '犯罪', '恐怖', '悬疑',
                 '冒险', '奇幻', '科幻', '院线', '家庭', '历史', '战争', '纪录片',
                 '古装', '音乐', '动画', '传记', '武侠', '运动', '西部', '短片'],
    'dianshiju': ['剧情', '喜剧', '爱情', '犯罪', '悬疑', '家庭', '古装', '惊悚',
                  '动作', '奇幻', '科幻', '都市', '历史', '战争', '冒险', '武侠',
                  '恐怖', '青春', '传记', '谍战', '情感', '纪录', '军旅', '时装'],
    'zongyi': ['真人秀', '脱口秀', '国产综艺', '喜剧', '晚会', '综艺', '音乐', '纪录',
               '游戏', '生活', '港台综艺', '日韩综艺', '剧情', '文化', '相声', '情感',
               '悬疑', '欧美综艺', '美食', '竞技', '爱情', '犯罪', '家庭', '历史'],
    'dongman': ['动画', '冒险', '喜剧', '奇幻', '剧情', '科幻', '动作', '儿童',
                '悬疑', '都市', '家庭', '国漫', '日常', '爱情', '玄幻', '日漫',
                '音乐', '治愈', '短片', '古风', '犯罪', '武侠', '运动', '校园'],
    'duanju': ['AI漫剧', '短剧', '剧情', '爱情', '爽文', '古装', '短片', '悬疑',
               '喜剧', '奇幻', '都市', '玄幻', '犯罪', '家庭', '穿越', '惊悚',
               '武侠', '科幻', '动作', '冒险', '恐怖', '青春', '历史', '动画', '战争'],
}
AREAS = ['中国大陆', '美国', '日本', '英国', '中国香港', '法国', '韩国', '加拿大',
         '印度', '德国', '意大利', '中国台湾', '西班牙', '泰国', '俄罗斯', '澳大利亚',
         '比利时', '菲律宾', '墨西哥', '丹麦', '波兰', '印度尼西亚', '土耳其', '巴西']
YEARS = ['2026', '2025', '2024', '2023', '2022', '2021', '2020', '2019', '2018',
         '2017', '2016', '2015', '2014', '2013', '2012', '2011', '2010', '2009',
         '2008', '2007', '2006', '2005', '2004', '2003', '2002', '2001', '2000']
SORTS = [('默认', ''), ('热度', 'play_hot'), ('豆瓣评分', 'group_douban')]

_CARD_SEP = '<div class="group relative flex flex-col h-full">'

try:
    CTX = ssl._create_unverified_context()
except Exception:
    CTX = None
_COOKIE_JAR = http.cookiejar.CookieJar()
_OPENER = None


def _opener():
    global _OPENER
    if _OPENER is None:
        handlers = [urllib.request.HTTPCookieProcessor(_COOKIE_JAR)]
        if CTX is not None:
            handlers.append(urllib.request.HTTPSHandler(context=CTX))
        _OPENER = urllib.request.build_opener(*handlers)
    return _OPENER


def _to_page(pg):
    try:
        return max(1, int(pg))
    except Exception:
        return 1


def _to_int(value, default=0):
    try:
        return int(value)
    except Exception:
        return default


def _header_json(referer=None):
    """播放 header：TVBox / CatVod 规范要求是 JSON 字符串。"""
    headers = {'User-Agent': UA, 'Accept': '*/*'}
    if referer:
        headers['Referer'] = referer
    return json.dumps(headers, ensure_ascii=False)


def _clean(value):
    value = html.unescape(str(value or ''))
    value = re.sub(r'<[^>]+>', ' ', value)
    return re.sub(r'\s+', ' ', value).strip()


def _attr(tag, name):
    m = re.search(r'(?:^|\s)' + name + r'\s*=\s*"([^"]*)"', tag)
    if not m:
        m = re.search(r"(?:^|\s)" + name + r"\s*=\s*'([^']*)'", tag)
    return html.unescape(m.group(1)).strip() if m else ''


def _pic_url(url):
    url = html.unescape(str(url or '')).strip()
    if not url:
        return ''
    if url.startswith('//'):
        return 'https:' + url
    if url.startswith(('http://', 'https://')):
        return url
    if url.startswith('/'):
        return IMG_HOST + url
    return IMG_HOST + '/' + url


def _parse_cards(text):
    """解析列表页卡片（首页 / 分类 / 搜索共用一套模板）。"""
    items = []
    seen = set()
    if not text:
        return items
    for chunk in text.split(_CARD_SEP)[1:]:
        chunk = chunk.split(_CARD_SEP, 1)[0]
        m = re.search(r'<a\s[^>]*href="(/(?:movie|tv)/[^"]+?-\d+\.html)"', chunk)
        if not m:
            continue
        path = m.group(1)
        if path in seen:
            continue
        tm = re.search(r'<h3[^>]*\stitle="([^"]*)"', chunk)
        if not tm:
            tm = re.search(r'<a\s[^>]*\stitle="([^"]*)"', chunk)
        name = html.unescape(tm.group(1)).strip() if tm else ''
        if not name:
            continue
        im = re.search(r'data-src="([^"]+)"', chunk)
        if not im:
            im = re.search(r'data-original="([^"]+)"', chunk)
        if not im:
            im = re.search(r'\ssrc="(https?://[^"]+)"', chunk)
        pic = _pic_url(im.group(1)) if im else ''
        rm = re.search(r'<div class="absolute top-2 right-2[^"]*">\s*(.*?)\s*</div>', chunk, re.S)
        remark = _clean(rm.group(1)) if rm else ''
        ym = re.search(r'<span>\s*((?:19|20)\d{2})\s*</span>', chunk)
        year = ym.group(1) if ym else ''
        gm = re.search(r'<span class="text-\[#409EFF\][^"]*">\s*([^<]*?)\s*</span>', chunk)
        tname = _clean(gm.group(1)) if gm else ''
        item = {
            'vod_id': path,
            'vod_name': name,
            'vod_pic': pic,
            'vod_remarks': remark,
        }
        if year:
            item['vod_year'] = year
        if tname:
            item['type_name'] = tname
        seen.add(path)
        items.append(item)
    return items


def _page_count(text):
    """分页是 0 基 page=N，取页面里最大的 page 值 +1 作为总页数。"""
    if not text:
        return 1
    pages = [int(x) for x in re.findall(r'[?&](?:amp;)?page=(\d+)', text)]
    if not pages:
        return 1
    return max(pages) + 1


def _parse_nav_classes(text):
    """从首页侧栏解析各频道的「类型」选项（id 形如 dianying-cats）。"""
    out = {}
    if not text:
        return out
    t = text.replace('&amp;', '&')
    for slug in SLUGS:
        i = t.find('id="%s-cats"' % slug)
        if i < 0:
            continue
        j = t.find('id="', i + 10)
        seg = t[i:j if j > i else i + 40000]
        names = []
        for m in re.finditer(r'<a\s[^>]*href="/' + slug + r'\.html\?class=([^"]+)"[^>]*>(.*?)</a>', seg, re.S):
            n = _clean(m.group(2))
            if n and n not in names:
                names.append(n)
        if names:
            out[slug] = names
    return out


def _parse_covers(text):
    """解析播放页 window.playcovers = JSON.parse("...")。"""
    if not text:
        return []
    m = re.search(r'window\.playcovers\s*=\s*JSON\.parse\(\s*("(?:[^"\\]|\\.)*")\s*\)', text)
    if not m:
        return []
    try:
        arr = json.loads(json.loads(m.group(1)))
    except Exception:
        return []
    if not isinstance(arr, list):
        return []
    out = []
    for row in arr:
        if not isinstance(row, dict):
            continue
        out.append({
            'title': str(row.get('title') or '').strip(),
            'url': html.unescape(str(row.get('url') or '')).strip(),
            'origin': str(row.get('origin') or '').strip(),
        })
    return out


def _parse_episodes(text):
    """解析详情页「选集播放」区（默认线路）的剧集锚点。"""
    eps = []
    if not text:
        return eps
    i = text.find('id="episodeContent"')
    seg = text[i:] if i >= 0 else text
    seen = set()
    for m in re.finditer(r'<a\b[^>]*>', seg):
        tag = m.group(0)
        if 'data-origin=' not in tag or 'data-title=' not in tag:
            continue
        href = _attr(tag, 'href')
        if not href or not re.search(r'/(?:movie|tv)/[0-9a-f]+/\d+\.html', href):
            continue
        if href in seen:
            continue
        seen.add(href)
        title = _attr(tag, 'data-title')
        origin = _attr(tag, 'data-origin')
        q = urllib.parse.parse_qs(urllib.parse.urlparse(href).query)
        p = _to_int((q.get('p') or ['0'])[0], 0)
        eps.append({'href': href, 'title': title, 'origin': origin, 'p': p})
    if eps:
        eps.sort(key=lambda e: e['p'])
    return eps


def _parse_origins(text):
    if not text:
        return []
    i = text.find('id="originTabs"')
    if i < 0:
        return []
    j = text.find('id="episodeContent"', i)
    seg = text[i:j if j > i else i + 60000]
    out = []
    for m in re.finditer(r'data-origin="([^"]+)"', seg):
        name = html.unescape(m.group(1)).strip()
        if name and name not in out:
            out.append(name)
    return out


def _parse_detail(text):
    info = {'meta': {}, 'tags': []}
    if not text:
        return info
    m = re.search(r'<h1[^>]*>(.*?)</h1>', text, re.S)
    info['name'] = _clean(m.group(1)) if m else ''
    m = re.search(r'<meta[^>]+property="og:image"[^>]+content="([^"]*)"', text)
    if not m:
        m = re.search(r'<meta[^>]+content="([^"]*)"[^>]+property="og:image"', text)
    info['pic'] = _pic_url(m.group(1)) if m else ''
    for label, val in re.findall(
            r'<span class="text-xs text-gray-400 mb-1">([^<]+)</span>\s*'
            r'<span[^>]*class="[^"]*text-sm[^"]*"[^>]*>([^<]*)</span>', text):
        info['meta'][label.strip()] = _clean(val)
    info['tags'] = [_clean(x) for x in re.findall(
        r'<span class="text-sm text-gray-500 bg-gray-100 px-2 py-0\.5 rounded">(.*?)</span>',
        text, re.S)]
    info['directors'] = [_clean(x) for x in re.findall(
        r'<a\s[^>]*href="[^"]*\?director=[^"]*"[^>]*>(.*?)</a>', text, re.S)]
    info['actors'] = [_clean(x) for x in re.findall(
        r'<a\s[^>]*href="[^"]*\?actor=[^"]*"[^>]*>(.*?)</a>', text, re.S)]
    m = re.search(r'剧情简介\s*</h3>\s*<div[^>]*>(.*?)</div>', text, re.S)
    info['content'] = _clean(m.group(1)) if m else ''
    if not info['content']:
        m = re.search(r'<meta[^>]+name="description"[^>]+content="([^"]*)"', text)
        info['content'] = _clean(m.group(1)) if m else ''
    m = re.search(r'box_data\s*=\s*\{[^}]*url\s*:\s*"([^"]+)"', text)
    info['box'] = m.group(1).strip().rstrip('/') if m else ''
    info['origins'] = _parse_origins(text)
    info['episodes'] = _parse_episodes(text)
    return info


def _split_m3u8(value):
    """从 /api/m3u8?origin=..&url={m3u8_id} 或裸 id 里取出 (m3u8_id, origin)。"""
    s = html.unescape(str(value or '')).strip()
    if not s:
        return '', ''
    if s.startswith('//'):
        s = 'https:' + s
    try:
        q = urllib.parse.parse_qs(urllib.parse.urlparse(s).query)
    except Exception:
        q = {}
    mid = (q.get('url') or q.get('id') or [''])[0].strip()
    origin = (q.get('origin') or [''])[0].strip()
    if not mid and M3U8_RE.match(s):
        mid = s
    m = re.search(r'/([0-9a-f]{16,40})$', mid or '')
    if m:
        mid = m.group(1)
    return mid, origin


def _is_media_playlist(text, direct=False):
    """判断是不是可直接播放的媒体级 m3u8（不是 master playlist、不是空分片）。"""
    if not text or '#EXTM3U' not in text or '#EXT-X-STREAM-INF' in text:
        return False
    segs = [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.strip().startswith('#')]
    if not segs:
        return False
    if direct:
        return all(s.startswith('http') for s in segs)
    return True


class Spider(BaseSpider):
    def __init__(self):
        try:
            super(Spider, self).__init__()
        except Exception:
            pass
        if not getattr(self, '_ready', False):
            self._reset_state(None, '')

    def getName(self):
        return SITE_NAME

    def getDependence(self):
        return []

    def _pick_base(self, value):
        base = None
        ext = ''
        if isinstance(value, dict):
            base = value.get('site_url') or value.get('base_url') or value.get('url')
            ext = value
        elif isinstance(value, str):
            text = value.strip()
            if text.startswith('{'):
                try:
                    cfg = json.loads(text)
                    base = cfg.get('site_url') or cfg.get('base_url') or cfg.get('url')
                    ext = cfg
                except Exception:
                    ext = text
            elif text.startswith(('http://', 'https://')):
                base = text
                ext = text
            else:
                ext = text
        base = str(base or SITE_URL).strip().rstrip('/')
        if not base.startswith(('http://', 'https://')):
            base = SITE_URL
        return base, ext

    def _reset_state(self, base_url=None, extend=''):
        base = None
        ext = extend
        if isinstance(base_url, str) and base_url.strip().startswith(('http://', 'https://')):
            base = base_url.strip().rstrip('/')
        ext_base, ext_val = self._pick_base(extend)
        if isinstance(extend, (dict, str)) and (
                isinstance(extend, dict) or
                (isinstance(extend, str) and extend.strip().startswith(('{', 'http://', 'https://')))):
            if ext_base and ext_base != SITE_URL:
                base = ext_base
        if not base:
            base = ext_base or SITE_URL
        self.base = base
        self.base_url = base
        self.extend = ext if isinstance(ext, str) else json.dumps(ext, ensure_ascii=False)
        self.headers = {
            'User-Agent': UA,
            'Accept': 'text/html,application/xhtml+xml,*/*;q=0.8',
            'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.7',
        }
        self._box = BOX_HOST
        self._classes = None
        self._good = ''
        self._cache = {}
        self._last_error = ''
        self._ready = True

    def _ensure_init(self):
        if not getattr(self, '_ready', False) or not getattr(self, 'base', None):
            try:
                self._reset_state(None, '')
            except Exception:
                self.base = SITE_URL
                self._ready = True

    def init(self, *args, **kwargs):
        # 兼容宿主两种调用：init(extend) 与 init(base_url, bid, ext)；重复调用安全。
        base = None
        extend = ''
        args = list(args)
        if 'base_url' in kwargs:
            base = kwargs.get('base_url')
        if 'ext' in kwargs:
            extend = kwargs.get('ext')
        elif 'extend' in kwargs:
            extend = kwargs.get('extend')
        elif len(args) >= 3:
            if isinstance(args[0], str) and args[0].strip().startswith(('http://', 'https://')):
                base = args[0]
            extend = args[2] if args[2] is not None else ''
        elif len(args) == 2:
            if isinstance(args[0], str) and args[0].strip().startswith(('http://', 'https://')):
                base = args[0]
                extend = args[1]
            else:
                extend = args[1] if args[0] in (None, '') else args[0]
        elif len(args) == 1:
            extend = args[0] if args[0] is not None else ''
        self._reset_state(base, extend)
        return None

    def destroy(self):
        try:
            cache = getattr(self, '_cache', None)
            if cache:
                cache.clear()
        except Exception:
            pass
        self._ready = False

    # ------------------------------------------------------------------ 网络

    def _candidate_hosts(self):
        hosts = []
        if getattr(self, '_good', ''):
            hosts.append(self._good)
        if getattr(self, 'base', ''):
            hosts.append(self.base)
        for h in HOSTS:
            if h not in hosts:
                hosts.append(h)
        return hosts

    def _urllib_get(self, url, timeout):
        req = urllib.request.Request(url, headers=dict(getattr(self, 'headers', {'User-Agent': UA})))
        try:
            r = _opener().open(req, timeout=timeout)
            raw = r.read()
            code = getattr(r, 'status', 200)
        except urllib.error.HTTPError as e:
            code, raw = e.code, e.read()
        except Exception as e:
            self._last_error = str(e)
            return 0, ''
        try:
            text = raw.decode('utf-8', 'replace')
        except Exception:
            text = ''
        return (code, text) if code == 200 else (code, '')

    def _race_hosts(self, hosts, path, timeout):
        """并发探测多个镜像域名，谁先 200 用谁（单域超时 8~10s，串行太慢）。"""
        q = queue.Queue()
        stop = threading.Event()
        headers = dict(getattr(self, 'headers', {'User-Agent': UA}))

        def worker(h):
            if stop.is_set():
                return
            try:
                r = requests.get(h + path, headers=headers, timeout=timeout, verify=False)
                if r.status_code == 200 and r.text and len(r.text) > 400:
                    q.put((h, r.text))
            except Exception:
                pass

        for h in hosts:
            try:
                t = threading.Thread(target=worker, args=(h,))
                t.daemon = True
                t.start()
            except Exception:
                break
        deadline = time.time() + timeout + 3
        got = (None, '')
        while time.time() < deadline:
            try:
                got = q.get(timeout=max(0.05, deadline - time.time()))
                if got and got[1]:
                    break
            except Exception:
                got = (None, '')
                break
        stop.set()
        return (got[0] or '', got[1] or '')

    def _get(self, path, params=None, timeout=8, cache=0):
        """相对路径请求：多域名并发，返回 (code, text)。"""
        self._ensure_init()
        path = str(path or '')
        suffix = ''
        if params:
            suffix = ('&' if '?' in path else '?') + urllib.parse.urlencode(params)
        key = path + suffix
        now = time.time()
        if cache:
            hit = self._cache.get(key)
            if hit and now - hit[0] < cache:
                return 200, hit[1]
        text = ''
        host = ''
        if requests is not None:
            try:
                host, text = self._race_hosts(self._candidate_hosts(), key, timeout)
            except Exception as e:
                self._last_error = str(e)
                text = ''
        if not text:
            for h in self._candidate_hosts()[:4]:
                code, t = self._urllib_get(h + key, timeout)
                if code == 200 and t:
                    host, text = h, t
                    break
        if text:
            if host:
                self._good = host
            if cache:
                self._cache[key] = (now, text)
            return 200, text
        return 0, ''

    def _get_abs(self, url, timeout=8, allow_redirects=True, retries=2):
        """绝对地址请求（box 接口等），返回 (status, headers_lower, text)。"""
        last = (0, {}, '')
        for _ in range(max(1, retries)):
            try:
                if requests is not None:
                    r = requests.get(url, headers={'User-Agent': UA, 'Accept': '*/*'},
                                     timeout=timeout, verify=False, allow_redirects=allow_redirects)
                    return r.status_code, dict((k.lower(), v) for k, v in r.headers.items()), r.text or ''
                req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': '*/*'})
                r = _opener().open(req, timeout=timeout)
                text = r.read().decode('utf-8', 'replace')
                return getattr(r, 'status', 200), {}, text
            except urllib.error.HTTPError as e:
                return e.code, dict((k.lower(), v) for k, v in e.headers.items()), ''
            except Exception as e:
                self._last_error = str(e)
                last = (0, {}, '')
        return last

    # ------------------------------------------------------------------ 列表接口

    def _filters(self):
        classes = getattr(self, '_classes', None) or DEFAULT_CLASSES
        area_opts = [{'n': '全部', 'v': ''}] + [{'n': a, 'v': a} for a in AREAS]
        year_opts = [{'n': '全部', 'v': ''}] + [{'n': y, 'v': y} for y in YEARS]
        sort_opts = [{'n': n, 'v': v} for n, v in SORTS]
        out = {}
        for c in CATEGORIES:
            tid = c['type_id']
            cls = classes.get(tid) or DEFAULT_CLASSES.get(tid) or []
            out[tid] = [
                {'key': 'class', 'name': '类型', 'value': [{'n': '全部', 'v': ''}] + [{'n': x, 'v': x} for x in cls]},
                {'key': 'area', 'name': '地区', 'value': area_opts},
                {'key': 'year', 'name': '年份', 'value': year_opts},
                {'key': 'sort_field', 'name': '排序', 'value': sort_opts},
            ]
        return out

    def homeContent(self, filter):
        items = []
        try:
            code, text = self._get('/', timeout=8, cache=300)
            if code == 200 and text:
                items = _parse_cards(text)[:60]
                nav = _parse_nav_classes(text)
                if nav:
                    self._classes = nav
        except Exception as e:
            self._last_error = str(e)
            items = []
        return {'class': [dict(c) for c in CATEGORIES], 'filters': self._filters(), 'list': items}

    def homeVideoContent(self):
        try:
            return {'list': self.homeContent(False).get('list', [])}
        except Exception:
            return {'list': []}

    def categoryContent(self, tid, pg, filter, extend):
        page = _to_page(pg)
        slug = str(tid or '').strip().strip('/')
        if slug not in SLUGS:
            slug = 'dianying'
        params = {}
        if isinstance(extend, dict):
            for key in ('class', 'area', 'year'):
                v = extend.get(key)
                if isinstance(v, str) and v.strip():
                    params[key] = v.strip()
            sf = extend.get('sort_field') or extend.get('sort') or ''
            if isinstance(sf, str) and sf.strip():
                params['sort_field'] = sf.strip()
        if 'year' in params and not re.match(r'^(\d{4}|[\d]{2}年代|.{2,3})$', params['year']):
            params.pop('year', None)
        params['page'] = page - 1  # 站内分页 0 基
        code, text = self._get('/' + slug + '.html', params=params, timeout=8)
        items = _parse_cards(text) if code == 200 else []
        pagecount = _page_count(text) if text else 1
        if pagecount < page:
            pagecount = page
        return {
            'list': items,
            'page': page,
            'pagecount': pagecount,
            'limit': len(items),
            'total': pagecount * 24 if items else 0,
        }

    def searchContent(self, key, quick, pg='1'):
        page = _to_page(pg)
        keyword = str(key or '').strip()
        if not keyword:
            return {'list': [], 'page': page, 'pagecount': 0, 'limit': 0, 'total': 0}
        params = {'name': keyword, 'page': page - 1, 'sort_field': '_id'}
        code, text = self._get('/s.html', params=params, timeout=8)
        items = _parse_cards(text) if code == 200 else []
        pagecount = _page_count(text) if text else 1
        if pagecount < 1:
            pagecount = 1
        if pagecount < page:
            pagecount = page
        return {
            'list': items,
            'page': page,
            'pagecount': pagecount,
            'limit': len(items),
            'total': pagecount * 24 if items else 0,
        }

    # ------------------------------------------------------------------ 详情

    def _detail_path(self, ids):
        vid = ''
        if isinstance(ids, (list, tuple)):
            vid = str(ids[0]) if ids else ''
        else:
            vid = str(ids or '')
        vid = vid.strip()
        if vid.startswith(('http://', 'https://')):
            try:
                vid = urllib.parse.urlparse(vid).path
            except Exception:
                pass
        m = re.search(r'/(?:movie|tv)/[0-9a-fA-F]+-\d+\.html', vid)
        if m:
            return m.group(0)
        return ''

    def detailContent(self, ids):
        path = self._detail_path(ids)
        if not path:
            return {'list': []}
        code, text = self._get(path, timeout=8, cache=180)
        if code != 200 or not text:
            return {'list': []}
        d = _parse_detail(text)
        if d.get('box'):
            self._box = d['box']
        tags = d.get('tags') or []
        meta = d.get('meta') or {}
        year = meta.get('年份') or (tags[1] if len(tags) > 1 else '')
        area = meta.get('地区') or (tags[2] if len(tags) > 2 else '')
        tname = tags[0] if tags else ''
        eps = d.get('episodes') or []
        origin = (eps[0]['origin'] if eps else (d.get('origins') or [''])[0]) or '超级线路'
        # 拿第一集播放页的 playcovers，换成带 m3u8_id 的直连 id（省掉播放时再抓 400KB 的播放页）
        pairs = []
        if eps:
            pc, pt = self._get(eps[0]['href'], timeout=8, cache=120)
            covers = _parse_covers(pt) if pc == 200 else []
            if covers and len(covers) == len(eps):
                for c, e in zip(covers, eps):
                    title = c['title'] or e['title'] or '正片'
                    pairs.append((title, c['url']))
            elif covers and len(covers) == 1 and len(eps) == 1:
                c = covers[0]
                pairs.append((c['title'] or eps[0]['title'] or '正片', c['url']))
            else:
                for e in eps:
                    pairs.append((e['title'] or '正片', e['href']))
        remarks = ''
        if eps:
            remarks = eps[-1]['title'] if len(eps) > 1 else (eps[0]['title'] or '')
        play_url = '#'.join('{0}${1}'.format(t.replace('$', ' '), u) for t, u in pairs if u)
        video = {
            'vod_id': path,
            'vod_name': d.get('name') or '影片',
            'type_name': tname,
            'vod_pic': d.get('pic') or '',
            'vod_remarks': remarks,
            'vod_year': year,
            'vod_area': area,
            'vod_actor': ' / '.join([a for a in (d.get('actors') or []) if a]),
            'vod_director': ' / '.join([x for x in (d.get('directors') or []) if x]),
            'vod_content': d.get('content') or '',
        }
        if play_url:
            video['vod_play_from'] = origin
            video['vod_play_url'] = play_url
        return {'list': [video]}

    # ------------------------------------------------------------------ 播放

    def _resolve_play_url(self, mid, origin):
        """m3u8_id -> 直链 m3u8（box super -> raw=1 / direct -> CDN）。"""
        box = (getattr(self, '_box', '') or BOX_HOST).rstrip('/')
        q = 'id=' + urllib.parse.quote(mid, safe='')
        if origin:
            q += '&origin=' + urllib.parse.quote(origin, safe='')
        super_url = box + '/api/super?' + q
        st, _, text = self._get_abs(super_url, timeout=8)
        if st == 200 and text and '#EXT-X-STREAM-INF' in text:
            variants = []
            for ln in text.splitlines():
                ln = ln.strip()
                if ln and not ln.startswith('#'):
                    variants.append(urllib.parse.urljoin(super_url, ln))
            # 1) raw=1 变体：直接是 CDN 直链分片的媒体级 m3u8
            for v in variants:
                if 'raw=1' in v:
                    _, _, t2 = self._get_abs(v, timeout=8, retries=1)
                    if _is_media_playlist(t2, direct=True):
                        return v
            # 2) direct 变体：302 到 CDN 直链 m3u8（vip1.wzzym3u8.cc 等）
            for v in variants:
                if '/api/direct' in v:
                    st2, hdr, _ = self._get_abs(v, timeout=8, allow_redirects=False, retries=2)
                    loc = (hdr or {}).get('location') or ''
                    if st2 in (301, 302, 303, 307, 308) and loc.lower().startswith('http'):
                        return loc
            # 3) 普通 /api/m3u8 变体（代理分片，作为兜底）
            for v in variants:
                if '/api/m3u8' in v:
                    _, _, t3 = self._get_abs(v, timeout=8, retries=1)
                    if t3 and '#EXTM3U' in t3:
                        return v
        # super 不可用时直接试 raw=1
        raw_url = box + '/api/m3u8?' + q + '&raw=1'
        _, _, t = self._get_abs(raw_url, timeout=8, retries=1)
        if _is_media_playlist(t, direct=True):
            return raw_url
        if origin:
            return box + '/api/m3u8?' + q
        return super_url

    def playerContent(self, flag, id, vipFlags):
        header = _header_json((getattr(self, '_box', '') or BOX_HOST) + '/')
        pid = str(id or '').strip()
        if not pid:
            return {'parse': 0, 'playUrl': '', 'url': '', 'flag': flag or '', 'header': header}
        mid = ''
        origin = ''
        if '.html' in pid and re.search(r'/(?:movie|tv)/', pid):
            path = pid if pid.startswith('/') else '/' + pid
            path = path.split('#', 1)[0]
            code, text = self._get(path, timeout=8)
            if code == 200 and text:
                if not getattr(self, '_box', ''):
                    m = re.search(r'box_data\s*=\s*\{[^}]*url\s*:\s*"([^"]+)"', text)
                    if m:
                        self._box = m.group(1).strip().rstrip('/')
                covers = _parse_covers(text)
                if covers:
                    q = urllib.parse.parse_qs(urllib.parse.urlparse(path).query)
                    idx = _to_int((q.get('p') or ['0'])[0], 0)
                    if idx < 0 or idx >= len(covers):
                        idx = 0
                    mid, origin = _split_m3u8(covers[idx]['url'])
        else:
            mid, origin = _split_m3u8(pid)
        if not mid:
            return {'parse': 0, 'playUrl': '', 'url': '', 'flag': flag or '', 'header': header}
        try:
            url = self._resolve_play_url(mid, origin)
        except Exception as e:
            self._last_error = str(e)
            url = ''
        if not url:
            url = (getattr(self, '_box', '') or BOX_HOST) + '/api/super?id=' + urllib.parse.quote(mid, safe='')
        return {
            'parse': 0,
            'playUrl': '',
            'url': url,
            'flag': flag or '',
            'header': header,
        }

    # ------------------------------------------------------------------ 其它

    def action(self, action):
        return {}

    def isVideoFormat(self, url):
        return bool(VIDEO_RE.search(str(url or '')))

    def manualVideoCheck(self):
        return False

    def localProxy(self, param):
        # OK影视 / FongMi 的 proxy 约定：[状态码, MIME, 内容]（3 项）。
        return [404, 'text/plain', '']

    def proxy(self, params):
        return [404, 'text/plain', '']
