# -*- coding: utf-8 -*-
"""共青春影院（gqc2.top）—— OK影视 / TVBox 标准 py 源插件

配置示例：
{"key":"py_gqc2","name":"📱gqc2ᵖʸ｜Add","type":3,
 "api":"./py/gqc2.py","searchable":1,"changeable":1,"quickSearch":1,
 "filterable":1,"playerType":2}

站点结构（MacCMS v10 + vfed 模板）：
- 首页：/ ，列表项 <li class="fed-list-item">，详情链接 /neirong/{id}.html
- 分类：/vodshow/{tid}--------{page}---{year}.html（tid 为分类拼音，如 dianying）
- 详情：/neirong/{id}.html ，线路 tab + 剧集链接 /bofang/{id}-{sid}-{nid}.html
- 播放：/bofang/{id}-{sid}-{nid}.html ，iframe#fed-play-iframe 的 data-play 即 m3u8 直链，
  另有 window.__ecPlayUrls 同步给出直链；官方站外线路（腾讯/爱奇艺/优酷）data-play 为网页地址。
- 搜索：/ajax/suggest?mid=1&wd={关键词}（JSON，最多 20 条）。

模块导入阶段不发任何网络请求；init 只做本地状态初始化，可被重复调用。
"""
import html
import http.cookiejar
import json
import os
import re
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

# 老版本 OK影视 / TVBox 直接用 SourceFileLoader 加载单个文件时，base.spider 未必在
# sys.path 上；把脚本所在目录和上一级目录补进去。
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

SITE_URL = 'https://gqc2.top'
SITE_NAME = '共青春影院'
# 同一套 MacCMS 站点的镜像域名，主域名网络失败时按顺序回切。
BACKUP_HOSTS = [
    'https://gqc1.top',
    'https://gqc.ink',
    'https://gqc3.top',
    'https://gqc4.top',
    'https://gqc5.top',
    'https://gqc7.top',
    'https://gqc8.top',
]
UA = ('Mozilla/5.0 (Linux; Android 14; MEIZU 20) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36')
VIDEO_RE = re.compile(r'(?i)\.(?:m3u8|mp4|m4v|flv|mpd|mkv)(?:$|[?#])')

try:
    CTX = ssl._create_unverified_context()
except Exception:
    CTX = None
_COOKIE_JAR = http.cookiejar.CookieJar()
_OPENER = None

# 分类（tid 即站内 vodshow 路径里的拼音 slug）
CATEGORIES = [
    {'type_id': 'dianying', 'type_name': '电影'},
    {'type_id': 'lianxuju', 'type_name': '连续剧'},
    {'type_id': 'zongyi', 'type_name': '综艺'},
    {'type_id': 'dongman', 'type_name': '动漫'},
    {'type_id': 'duanju', 'type_name': '短剧'},
    {'type_id': 'jilupian', 'type_name': '纪录片'},
    {'type_id': 'dongzuo', 'type_name': '动作片'},
    {'type_id': 'xiju', 'type_name': '喜剧片'},
    {'type_id': 'juqing', 'type_name': '剧情片'},
    {'type_id': 'kehuan', 'type_name': '科幻片'},
    {'type_id': 'aiqing', 'type_name': '爱情片'},
    {'type_id': 'kongbu', 'type_name': '惊恐片'},
    {'type_id': 'zhanzheng', 'type_name': '战争片'},
    {'type_id': 'mainland', 'type_name': '大陆剧'},
    {'type_id': 'tvb', 'type_name': 'TVB'},
    {'type_id': 'hanju', 'type_name': '韩剧'},
    {'type_id': 'meiju', 'type_name': '美剧'},
    {'type_id': 'japan', 'type_name': '日剧'},
    {'type_id': 'taiwan', 'type_name': '台剧'},
    {'type_id': 'other', 'type_name': '海外剧'},
]
YEARS = ['2026', '2025', '2024', '2023', '2022', '2021', '2020', '2019',
         '2018', '2017', '2016', '2015', '2014', '2013', '2012', '2011',
         '2010']
# 官方外链线路关键字：这些线路的 data-play 是腾讯/爱奇艺/优酷网页，不是 m3u8。
OFFICIAL_KEYS = ('腾', '爱奇', '优视', '优酷', '腾讯', '奇艺', '芒果', '搜狐',
                 '乐视', '哔哩', 'bili', '官', '弹')


def _opener():
    """惰性创建基于 urllib 的 opener（requests 不可用时的回退通道）。"""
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


def _abs_pic(url):
    url = html.unescape(str(url or '')).strip()
    if not url:
        return ''
    if url.startswith('//'):
        return 'https:' + url
    if url.startswith(('http://', 'https://')):
        return url
    if url.startswith('/'):
        return SITE_URL + url
    return url


def _media_format(url):
    u = str(url or '').lower()
    if '.m3u8' in u:
        return 'application/x-mpegURL'
    if '.mpd' in u:
        return 'application/dash+xml'
    if '.mp4' in u or '.m4s' in u:
        return 'video/mp4'
    return ''


def _is_official(name):
    n = str(name or '')
    return any(k in n for k in OFFICIAL_KEYS)


def _parse_list(text):
    """解析 fed-list-item 列表，返回 TVBox 视频条目（按 id 去重，保持顺序）。"""
    items = []
    seen = set()
    if not text:
        return items
    chunks = re.split(r'<li[^>]+class="[^"]*fed-list-item', text)[1:]
    for chunk in chunks:
        chunk = chunk.split('</li>', 1)[0]
        m = re.search(r'/neirong/(\d+)\.html', chunk)
        if not m:
            continue
        vid = m.group(1)
        if vid in seen:
            continue
        tm = re.search(r'<a[^>]+class="[^"]*fed-list-title[^"]*"[^>]*>(.*?)</a>', chunk, re.S)
        if not tm:
            tm = re.search(r'<a[^>]+href="/neirong/' + vid + r'\.html"[^>]*>(.*?)</a>', chunk, re.S)
        name = _clean(tm.group(1)) if tm else ''
        if not name:
            continue
        pic = ''
        for pat in (r'data-original="([^"]+)"', r'data-src="([^"]+)"', r'src="([^"]+)"'):
            im = re.search(pat, chunk)
            if im and not im.group(1).startswith('data:'):
                pic = _abs_pic(im.group(1))
                break
        rm = re.search(r'class="[^"]*fed-list-remarks[^"]*"[^>]*>(.*?)</span>', chunk, re.S)
        remarks = _clean(rm.group(1)) if rm else ''
        ym = re.search(r'class="[^"]*fed-list-score[^"]*"[^>]*>(.*?)</span>', chunk, re.S)
        year = _clean(ym.group(1)) if ym else ''
        if year and not re.match(r'^(19|20)\d{2}$', year):
            year = ''
        dm = re.search(r'class="[^"]*fed-list-desc[^"]*"[^>]*>(.*?)</span>', chunk, re.S)
        desc = _clean(dm.group(1)) if dm else ''
        item = {
            'vod_id': vid,
            'vod_name': name,
            'vod_pic': pic,
            'vod_remarks': remarks,
        }
        if year:
            item['vod_year'] = year
        if desc:
            item['vod_actor'] = desc
        items.append(item)
        seen.add(vid)
    return items



def _decode_body(text):
    """站点在 Accept 带 application/json 等情况下会把整页 HTML 作为 JSON 字符串返回，
    这里统一解码成正常 HTML；普通响应原样返回。"""
    if not text:
        return ''
    t = text.lstrip('\ufeff \r\n\t')
    if len(t) > 2 and t[0] == '"' and t[-1] == '"':
        try:
            val = json.loads(t)
            if isinstance(val, str) and ('<' in val or '\n' in val):
                return val
        except Exception:
            pass
    return text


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

    def _bases(self):
        bases = [self.base]
        for h in BACKUP_HOSTS:
            if h not in bases:
                bases.append(h)
        return bases

    def _pick_base(self, value):
        """从 base_url / extend（字符串、JSON、dict）里解析站点地址。"""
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
        """只初始化本地状态，不发任何网络请求；任何异常输入都回落到默认站点。"""
        base = None
        ext = extend
        if isinstance(base_url, str) and base_url.strip().startswith(('http://', 'https://')):
            base = base_url.strip().rstrip('/')
        ext_base, ext_val = self._pick_base(extend)
        if isinstance(extend, (dict, str)) and (
                isinstance(extend, dict) or
                (isinstance(extend, str) and extend.strip().startswith(('{', 'http://', 'https://')))):
            # extend 里显式给了站点地址时优先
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
            'Referer': self.base + '/',
        }
        self._session = None
        if requests is not None:
            try:
                self._session = requests.Session()
                self._session.headers.update(self.headers)
            except Exception:
                self._session = None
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
            session = getattr(self, '_session', None)
            if session is not None:
                session.close()
        except Exception:
            pass
        try:
            cache = getattr(self, '_cache', None)
            if cache:
                cache.clear()
        except Exception:
            pass
        self._session = None
        self._ready = False

    def _urllib_request(self, url, timeout):
        req = urllib.request.Request(url, headers=dict(self.headers), method='GET')
        try:
            r = _opener().open(req, timeout=timeout)
            code, final_url, raw = getattr(r, 'status', 200), r.geturl(), r.read()
        except urllib.error.HTTPError as e:
            code, final_url, raw = e.code, e.geturl(), e.read()
        text = raw.decode('utf-8', 'replace') if isinstance(raw, bytes) else str(raw or '')
        return code, final_url, text

    def _request(self, path, params=None, timeout=15, cache=0):
        self._ensure_init()
        is_abs = str(path).startswith(('http://', 'https://'))
        suffix = ''
        if params:
            suffix = ('&' if '?' in str(path) else '?') + urllib.parse.urlencode(params, doseq=True)
        key = str(path) + suffix
        if cache:
            old = self._cache.get(key)
            if old and time.time() - old[0] < cache:
                return 200, self.base + ('' if is_abs else str(path)), old[1]
        urls = [str(path)] if is_abs else [b + str(path) for b in self._bases()]
        last = (0, urls[0] if urls else str(path), '')
        for url in urls:
            full = url + suffix
            headers = dict(self.headers)
            headers['Referer'] = self.base + '/'
            code, final_url, text = 0, full, ''
            try:
                if self._session is not None:
                    try:
                        r = self._session.get(full, headers=headers, timeout=timeout, verify=False)
                        raw = r.content
                        code, final_url = r.status_code, r.url
                        text = raw.decode('utf-8', 'replace') if isinstance(raw, bytes) else str(raw or '')
                    except Exception as e:
                        self._last_error = str(e)
                        code, final_url, text = 0, full, ''
                        if not is_abs:
                            code, final_url, text = self._urllib_request(full, timeout)
                else:
                    code, final_url, text = self._urllib_request(full, timeout)
            except Exception as e:
                self._last_error = str(e)
                code, final_url, text = 0, full, ''
            if code == 200 and text:
                text = _decode_body(text)
            last = (code, final_url, text)
            if code == 200 and text:
                if cache:
                    self._cache[key] = (time.time(), text)
                return code, final_url, text
            # 网络错误 / Cloudflare 限流 / 5xx 时换下一个镜像域名重试；404 等业务错误直接返回
            if not is_abs and (code == 0 or code in (403, 429) or code >= 500):
                continue
            break
        return last

    def _json(self, path, params=None, timeout=15, cache=0):
        code, _, text = self._request(path, params=params, timeout=timeout, cache=cache)
        if code != 200 or not text:
            return {}
        try:
            return json.loads(text)
        except Exception:
            return {}

    def _filters(self):
        year_opts = [{'n': '全部', 'v': ''}] + [{'n': y, 'v': y} for y in YEARS]
        out = {}
        for c in CATEGORIES:
            out[c['type_id']] = [{'key': 'year', 'name': '年份', 'value': year_opts}]
        return out

    def homeContent(self, filter):
        try:
            code, _, text = self._request('/', timeout=15, cache=300)
            items = _parse_list(text)[:60] if code == 200 else []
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
        tid = str(tid or '').strip().strip('/')
        year = ''
        if isinstance(extend, dict):
            year = str(extend.get('year') or extend.get('v') or '').strip()
        elif isinstance(extend, str):
            year = extend.strip()
        if not re.match(r'^\d{4}$', year):
            year = ''
        if not re.match(r'^[a-z0-9_]+$', tid):
            tid = 'dianying'
        # 列表页：/vodshow/{tid}--------{page}---.html（年份过滤拼在末尾）
        path = '/vodshow/{0}--------{1}---{2}.html'.format(tid, page, year)
        code, _, text = self._request(path, timeout=15)
        items = _parse_list(text) if code == 200 else []
        pagecount = 0
        if text:
            m = re.search(r'data-total="(\d+)"', text)
            if not m:
                m = re.search(r'\d+/(\d+)</a>', text)
            if m:
                pagecount = _to_int(m.group(1), 0)
        if pagecount < page:
            pagecount = page
        result = {
            'list': items,
            'page': page,
            'pagecount': pagecount,
            'limit': len(items),
            'total': pagecount * len(items) if pagecount and items else len(items),
        }
        return result

    def searchContent(self, key, quick, pg='1'):
        page = _to_page(pg)
        keyword = str(key or '').strip()
        if not keyword:
            return {'list': [], 'page': page, 'pagecount': 0, 'limit': 0, 'total': 0}
        # 站内搜索页 /sousuo/ 对脚本请求返回空结果，改用 MacCMS 的 ajax suggest 接口
        # （只返回第 1 页，最多 20 条）。
        if page > 1:
            return {'list': [], 'page': page, 'pagecount': 1, 'limit': 0, 'total': 0}
        data = self._json('/ajax/suggest', {'mid': '1', 'wd': keyword}, timeout=15, cache=120)
        rows = data.get('list') if isinstance(data, dict) else None
        items = []
        seen = set()
        if isinstance(rows, list):
            for row in rows:
                if not isinstance(row, dict):
                    continue
                vid = str(row.get('id') or '').strip()
                name = _clean(row.get('name'))
                if not vid or not name or vid in seen:
                    continue
                seen.add(vid)
                items.append({
                    'vod_id': vid,
                    'vod_name': name,
                    'vod_pic': _abs_pic(row.get('pic')),
                    'vod_remarks': '',
                })
        return {
            'list': items,
            'page': 1,
            'pagecount': 1,
            'limit': len(items),
            'total': _to_int(data.get('total'), len(items)) if isinstance(data, dict) else len(items),
        }

    def _detail_pairs(self, text, vid):
        """解析详情页：线路名 -> 剧集列表（按线路分组，官方外链线路排到后面）。"""
        # 1) 线路名与 sid 映射：取"播放列表"tab 区（fed-drop-tops）
        tab_names = {}
        tab_order = []
        i = text.find('fed-drop-tops')
        if i > 0:
            j = text.find('</ul>', i)
            tab_html = text[i:j if j > i else i + 20000]
            for m in re.finditer(
                    r'<a[^>]+href="[^"]*/bofang/\d+-(\d+)-1\.html"[^>]*>(.*?)</a>',
                    tab_html, re.S):
                sid = m.group(1)
                # 去掉线路名后面的集数角标 <span style="...">54</span>
                raw_name = re.sub(r'<span[^>]*>.*?</span>', '', m.group(2), flags=re.S)
                name = _clean(raw_name)
                if not name or name == '立即播放':
                    continue
                if sid not in tab_names:
                    tab_names[sid] = name
                    tab_order.append(sid)
        # 2) 每个 fed-play-item 块里的剧集链接
        groups = {}
        for part in re.split(r'<div class="fed-play-item', text)[1:]:
            for m in re.finditer(
                    r'<a[^>]+href="([^"]*/bofang/(\d+)-(\d+)-(\d+)\.html)"[^>]*>(.*?)</a>',
                    part, re.S):
                href, _vid, sid, nid, label = m.groups()
                label = _clean(label)
                if label == '立即播放':
                    continue
                if not label:
                    label = '第{0}集'.format(nid)
                eps = groups.setdefault(sid, [])
                if any(e[0] == nid for e in eps):
                    continue
                path = href[href.find('/bofang/'):]
                eps.append((nid, label + '$' + path))
        if not groups:
            return []
        # 3) 按 tab 顺序输出，未登记的 sid 追加在后
        sid_list = [s for s in tab_order if s in groups]
        for s in groups:
            if s not in sid_list:
                sid_list.append(s)
        pairs = []
        for s in sid_list:
            name = tab_names.get(s) or '线路{0}'.format(s)
            eps = groups.get(s) or []
            if not eps:
                continue
            pairs.append((name, '#'.join(e[1] for e in eps)))
        # 直链线路优先，官方外链（腾讯/爱奇/优视/弹幕）排后
        pairs.sort(key=lambda p: 1 if _is_official(p[0]) else 0)
        return pairs

    def detailContent(self, ids):
        vid = ''
        if isinstance(ids, (list, tuple)):
            vid = str(ids[0]) if ids else ''
        else:
            vid = str(ids or '')
        vid = vid.strip()
        m = re.search(r'/neirong/(\d+)\.html', vid)
        if m:
            vid = m.group(1)
        vid = re.sub(r'\D', '', vid)
        if not vid:
            return {'list': []}
        path = vid if vid.startswith(('http://', 'https://')) else '/neirong/{0}.html'.format(vid)
        code, _, text = self._request(path, timeout=15, cache=180)
        if code != 200 or not text:
            return {'list': []}
        tm = re.search(r'<h1[^>]*class="[^"]*pl-title[^"]*"[^>]*>\s*<a[^>]*>(.*?)</a>', text, re.S)
        if not tm:
            tm = re.search(r'<meta[^>]+property="og:title"[^>]+content="([^"]*)"', text)
        name = _clean(tm.group(1)) if tm else ''
        name = re.sub(r'[-_ ]*共青春影院.*$', '', name).strip()
        pic = ''
        pm = re.search(r'<dt[^>]*class="[^"]*fed-deta-images[^"]*"[^>]*>.*?data-original="([^"]+)"', text, re.S)
        if not pm:
            pm = re.search(r'<meta[^>]+property="og:image"[^>]+content="([^"]*)"', text)
        if pm:
            pic = _abs_pic(pm.group(1))
        rm = re.search(r'<span[^>]*class="[^"]*fed-list-remarks[^"]*"[^>]*>(.*?)</span>', text, re.S)
        remarks = _clean(rm.group(1)) if rm else ''
        info = {}
        for label in ('主演', '导演', '分类', '地区', '年份', '更新'):
            fm = re.search(
                r'<span[^>]*class="fed-text-muted"[^>]*>' + label + r'：</span>(.*?)</li>',
                text, re.S)
            info[label] = _clean(fm.group(1)) if fm else ''
        cm = re.search(r'<div[^>]*class="[^"]*fed-part-esan[^"]*"[^>]*>(.*?)</div>', text, re.S)
        content = _clean(cm.group(1)) if cm else ''
        content = re.sub(r'^简介[：:\s]*', '', content).strip()
        if not content:
            dm = re.search(r'<meta[^>]+name="description"[^>]+content="([^"]*)"', text)
            content = _clean(dm.group(1)) if dm else ''
        pairs = self._detail_pairs(text, vid)
        video = {
            'vod_id': vid,
            'vod_name': name or ('影片' + vid),
            'type_name': info.get('分类', ''),
            'vod_pic': pic,
            'vod_remarks': remarks,
            'vod_year': info.get('年份', ''),
            'vod_area': info.get('地区', ''),
            'vod_actor': info.get('主演', ''),
            'vod_director': info.get('导演', ''),
            'vod_content': content,
            'vod_play_from': '$$$'.join(p[0] for p in pairs),
            'vod_play_url': '$$$'.join(p[1] for p in pairs),
        }
        return {'list': [video]}

    @staticmethod
    def _attr(tag, name):
        m = re.search(name + r'\s*=\s*"([^"]*)"', tag)
        if not m:
            m = re.search(name + r"\s*=\s*'([^']*)'", tag)
        return html.unescape(m.group(1)).strip() if m else ''

    def playerContent(self, flag, id, vipFlags):
        pid = str(id or '').strip()
        if not pid:
            return {'parse': 0, 'playUrl': '', 'url': '', 'flag': flag or '',
                    'header': _header_json(self.base + '/')}
        if pid.startswith(('http://', 'https://')):
            path = pid
        elif pid.startswith('/'):
            path = pid
        elif re.match(r'^\d+-\d+-\d+$', pid):
            path = '/bofang/{0}.html'.format(pid)
        else:
            path = '/bofang/{0}.html'.format(pid)
        code, _, text = self._request(path, timeout=15)
        if code != 200 or not text:
            return {'parse': 1, 'playUrl': '', 'url': path, 'flag': flag or '',
                    'header': _header_json(self.base + '/')}
        data_play = ''
        data_pars = ''
        ifr = re.search(r'<iframe[^>]*id="fed-play-iframe"[^>]*>', text, re.S)
        if ifr:
            data_play = self._attr(ifr.group(0), 'data-play')
            data_pars = self._attr(ifr.group(0), 'data-pars')
        if not data_play:
            m = re.search(r'data-play\s*=\s*"([^"]+)"', text)
            if m:
                data_play = html.unescape(m.group(1)).strip()
        if not data_pars:
            m = re.search(r'data-pars\s*=\s*"([^"]+)"', text)
            if m:
                data_pars = html.unescape(m.group(1)).strip()
        ec_urls = []
        m = re.search(r'__ecPlayUrls\s*=\s*(\[.*?\])\s*;', text, re.S)
        if m:
            try:
                arr = json.loads(m.group(1))
                if isinstance(arr, list):
                    ec_urls = [str(u).strip() for u in arr if u]
            except Exception:
                ec_urls = []
        candidates = []
        for u in ec_urls + ([data_play] if data_play else []):
            u = html.unescape(str(u or '')).strip()
            if u and u not in candidates:
                candidates.append(u)
        direct = ''
        for u in candidates:
            if u.startswith('//'):
                u = 'https:' + u
            if _media_format(u) or '.m3u8' in u.lower() or 'm3u8' in u.lower():
                direct = u
                break
        if direct:
            return {
                'parse': 0,
                'playUrl': '',
                'url': direct,
                'flag': flag or '',
                'header': _header_json(self.base + '/'),
            }
        # 非直链（腾讯/爱奇艺/优酷等官方网页）：交给宿主解析/网页嗅探。
        target = data_play
        if not target:
            for u in ec_urls:
                if u.startswith(('http://', 'https://')):
                    target = u
                    break
        if target:
            if target.startswith('//'):
                target = 'https:' + target
            return {
                'parse': 1,
                'playUrl': '',
                'url': target,
                'flag': flag or '',
                'header': _header_json(self.base + '/'),
            }
        return {'parse': 0, 'playUrl': '', 'url': '', 'flag': flag or '',
                'header': _header_json(self.base + '/')}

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
