# -*- coding: utf-8 -*-
"""落雪TV（tv.lxyy.club）—— OK影视 / TVBox 标准 py 源插件

配置示例：
{"key":"py_lxyy","name":"📱落雪TVᵖʸ｜Add","type":3,
 "api":"./py/lxyy.py","searchable":1,"changeable":1,"quickSearch":1,
 "filterable":1,"playerType":2}

结构（TVBox / CatVod / OK影视 通用 Python 爬虫规范）：
- Spider(BaseSpider) 导出类，实现 init(extend) / getName / homeContent(filter) /
  homeVideoContent / categoryContent(tid, pg, filter, extend) / detailContent(ids) /
  searchContent(key, quick, pg) / playerContent(flag, id, vipFlags) /
  isVideoFormat(url) / manualVideoCheck() / destroy()。
- 所有方法返回可直接 json 序列化的 dict（playerContent 的 header 为 JSON 字符串）。
- 模块导入阶段不做任何网络请求；init 只做本地状态初始化，可被重复调用。

说明：
- 首页/分类使用本站 TMDB 代理，搜索使用本站采集聚合接口。
- 详情自动匹配采集源；官采线路通过本站播放会话、授权票据和解析接口取直链。
- 非官采线路若已是直链（m3u8/mp4 等）直接播放，否则返回站点配置的外部解析地址。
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
# sys.path 上。把脚本所在目录和上一级目录补进去，保证 `from base.spider import Spider`
# 和 `base.*` 依赖都能找到（标准 py 源例子里常见的 sys.path.append('..') 写法）。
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

# 站点证书某些环境下不完整，requests 每次请求都会刷 InsecureRequestWarning，静音。
try:
    if requests is not None:
        requests.packages.urllib3.disable_warnings()
except Exception:
    pass


class _BaseSpider(object):
    """base.spider 缺失或导入失败时的兜底基类。

    方法名和签名与 CatVod / TVBox / OK影视 的 base.spider.Spider 一致，
    保证导出的 Spider 永远是一个"完整"的爬虫类（缺 getDependence 等会被宿主直接判加载失败）。
    """

    def __init__(self):
        self.extend = ''

    def init(self, extend=''):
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

SITE_URL = 'https://tv.lxyy.club'
SITE_NAME = '洛雪TV'
UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
      'AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36')
IMAGE_BASE = 'https://image.tmdb.org/t/p/w342'
VIDEO_RE = re.compile(r'(?i)\.(?:m3u8|mp4|m4v|flv|mpd|mkv)(?:$|[?#])')
try:
    CTX = ssl._create_unverified_context()
except Exception:
    CTX = None
_COOKIE_JAR = http.cookiejar.CookieJar()
_OPENER = None
CATEGORIES = [
    {'type_id': 'movie', 'type_name': '电影'},
    {'type_id': 'series', 'type_name': '剧集'},
    {'type_id': 'anime', 'type_name': '动漫'},
    {'type_id': 'top250', 'type_name': '豆瓣Top250'},
]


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
    """播放 header：TVBox / CatVod 规范要求是 JSON 字符串（OK影视 字符串/对象都认）。"""
    headers = {'User-Agent': UA}
    if referer:
        headers['Referer'] = referer
    return json.dumps(headers, ensure_ascii=False)


def _clean(value):
    value = html.unescape(str(value or ''))
    value = re.sub(r'<[^>]+>', ' ', value)
    return re.sub(r'\s+', ' ', value).strip()


def _media_format(url):
    u = str(url or '').lower()
    if '.m3u8' in u:
        return 'application/x-mpegURL'
    if '.mpd' in u:
        return 'application/dash+xml'
    if '.mp4' in u or '.m4s' in u:
        return 'video/mp4'
    return ''


def _poster(path):
    if not path:
        return ''
    if str(path).startswith(('http://', 'https://')):
        return path
    return IMAGE_BASE + '/' + str(path).lstrip('/')


class Spider(BaseSpider):
    def __init__(self):
        # 宿主通过 cls() 创建实例（OK影视 的基类是单例 __new__，cls() 可能被多次调用）。
        try:
            super(Spider, self).__init__()
        except Exception:
            pass
        if not getattr(self, '_ready', False):
            self._reset_state('')

    def getName(self):
        return SITE_NAME

    def getDependence(self):
        return []

    def _reset_state(self, extend=''):
        """只初始化本地状态，不发任何网络请求；任何异常输入都回落到默认站点。"""
        self.extend = extend if isinstance(extend, str) else ''
        base = SITE_URL
        if isinstance(extend, dict):
            base = extend.get('site_url') or extend.get('url') or SITE_URL
        elif isinstance(extend, str) and extend.strip():
            text = extend.strip()
            if text.startswith('{'):
                try:
                    cfg = json.loads(text)
                    base = cfg.get('site_url') or cfg.get('url') or SITE_URL
                except Exception:
                    pass
            elif text.startswith(('http://', 'https://')):
                base = text
        self.base = str(base or SITE_URL).rstrip('/')
        self.headers = {'User-Agent': UA, 'Accept': 'application/json,text/html,*/*',
                        'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.7',
                        'Referer': self.base + '/'}
        self._session = None
        if requests is not None:
            try:
                self._session = requests.Session()
                self._session.headers.update(self.headers)
            except Exception:
                self._session = None
        self._cache = {}
        self._config = None
        self._playback_session = None
        self._last_error = ''
        self._ready = True

    def _ensure_init(self):
        if not getattr(self, '_ready', False) or not getattr(self, 'base', None):
            try:
                self.init('')
            except Exception:
                self._reset_state('')

    def init(self, extend=''):
        # OK影视 / TVBox 在加载站点时调用；重复调用安全。
        self._reset_state(extend)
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

    def _urllib_request(self, url, params, body, headers, timeout):
        if params:
            url += ('&' if '?' in url else '?') + urllib.parse.urlencode(params, doseq=True)
        data = json.dumps(body).encode('utf-8') if body is not None else None
        h = dict(headers)
        if data is not None:
            h['Content-Type'] = 'application/json'
        req = urllib.request.Request(url, data=data, headers=h,
                                     method='POST' if data is not None else 'GET')
        try:
            r = _opener().open(req, timeout=timeout)
            code, final_url, raw = getattr(r, 'status', 200), r.geturl(), r.read()
        except urllib.error.HTTPError as e:
            code, final_url, raw = e.code, e.geturl(), e.read()
        text = raw.decode('utf-8', 'replace') if isinstance(raw, bytes) else str(raw or '')
        return code, final_url, text

    def _request(self, path, params=None, body=None, timeout=20, cache=0):
        self._ensure_init()
        url = path if str(path).startswith(('http://', 'https://')) else self.base + path
        key = url + '?' + urllib.parse.urlencode(params or {}, doseq=True)
        if body is None and cache:
            old = self._cache.get(key)
            if old and time.time() - old[0] < cache:
                # 缓存命中也要返回完整的 (code, final_url, text)，原文件只回字符串，_json 解包会抛 ValueError
                return 200, url, old[1]
        headers = dict(self.headers)
        try:
            if self._session is not None:
                try:
                    r = self._session.request('POST' if body is not None else 'GET', url,
                                              params=params, json=body, headers=headers,
                                              timeout=timeout, verify=False)
                    raw = r.content
                    code, final_url = r.status_code, r.url
                    text = raw.decode('utf-8', 'replace') if isinstance(raw, bytes) else str(raw or '')
                except Exception as e:
                    # requests 在个别 ROM / 证书环境下握手失败时，自动回退 urllib 再试一次。
                    self._last_error = str(e)
                    code, final_url, text = self._urllib_request(url, params, body, headers, timeout)
            else:
                code, final_url, text = self._urllib_request(url, params, body, headers, timeout)
            if body is None and cache and code == 200 and text:
                self._cache[key] = (time.time(), text)
            return code, final_url, text
        except Exception as e:
            self._last_error = str(e)
            return 0, url, ''

    def _json(self, path, params=None, body=None, timeout=20, cache=0):
        code, _, text = self._request(path, params=params, body=body, timeout=timeout, cache=cache)
        if code != 200 or not text:
            return {}
        try:
            return json.loads(text)
        except Exception:
            return {}

    def _get_config(self):
        if self._config is None:
            self._config = self._json('/api/proxy.php', {'action': 'config'}, cache=300) or {}
        return self._config

    def _ensure_playback(self):
        if self._playback_session and time.time() < self._playback_session.get('_until', 0):
            return self._playback_session
        data = self._json('/api/playback-session.php', body={}, timeout=10)
        if data.get('success'):
            data['_until'] = time.time() + max(60, int(data.get('expires_at', 0)) - int(time.time()) - 30)
            self._playback_session = data
        return data

    def _tmdb(self, endpoint, params=None, page=1):
        query = {'language': 'zh-CN', 'page': str(page)}
        query.update(params or {})
        return self._json('/api/tmdb.php', dict({'path': endpoint}, **query), timeout=20, cache=120)

    def _tmdb_cards(self, data, media_type):
        cards = []
        for item in data.get('results', data.get('items', [])) or []:
            if item.get('media_type') and item.get('media_type') not in ('movie', 'tv'):
                continue
            typ = item.get('media_type') or media_type
            title = _clean(item.get('title') or item.get('name') or item.get('original_title') or item.get('original_name'))
            if not title:
                continue
            tmdb_id = item.get('id')
            vid = 'tmdb:%s:%s::%s' % (typ, tmdb_id, title)
            cards.append({'vod_id': vid, 'vod_name': title,
                          'vod_pic': _poster(item.get('poster_path')),
                          'vod_remarks': _clean(item.get('remark') or item.get('episode') or ''),
                          'vod_year': str(item.get('release_date') or item.get('first_air_date') or '')[:4],
                          'vod_content': _clean(item.get('overview') or '')})
        return cards

    def _ranking_cards(self):
        data = self._json('/api/ranking.php', cache=120)
        cards = []
        for item in data.get('items', []) or []:
            title = _clean(item.get('title'))
            if not title:
                continue
            media_type = 'tv' if item.get('mediaType') == 'tv' else 'movie'
            tmdb_id = item.get('tmdbId')
            cards.append({'vod_id': 'tmdb:%s:%s::%s' % (media_type, tmdb_id, title),
                          'vod_name': title, 'vod_pic': _poster(item.get('posterPath')),
                          'vod_remarks': '', 'vod_year': '', 'vod_content': ''})
        return cards

    def homeContent(self, filter):
        return {'class': [dict(x) for x in CATEGORIES], 'filters': {}, 'list': self._ranking_cards()}

    def homeVideoContent(self):
        return {'list': self._ranking_cards()}

    def categoryContent(self, tid, pg, filter, extend):
        page = _to_page(pg)
        if tid == 'movie':
            data = self._tmdb('discover/movie', {
                'with_original_language': 'zh', 'with_origin_country': 'CN', 'region': 'CN',
                'sort_by': 'primary_release_date.desc', 'primary_release_date.lte': time.strftime('%Y-%m-%d'),
                'include_adult': 'false', 'include_video': 'false'}, page)
            media_type = 'movie'
        elif tid == 'series':
            data = self._tmdb('discover/tv', {
                'with_original_language': 'zh', 'with_origin_country': 'CN',
                'sort_by': 'first_air_date.desc', 'first_air_date.lte': time.strftime('%Y-%m-%d'),
                'include_null_first_air_dates': 'false'}, page)
            media_type = 'tv'
        elif tid == 'anime':
            data = self._tmdb('discover/tv', {
                'with_genres': '16', 'with_original_language': 'ja',
                'sort_by': 'first_air_date.desc', 'first_air_date.lte': time.strftime('%Y-%m-%d'),
                'include_null_first_air_dates': 'false'}, page)
            media_type = 'tv'
        elif tid == 'top250':
            data = self._tmdb('list/8647023', page=page)
            media_type = 'movie'
        else:
            return {'list': [], 'page': page, 'pagecount': 0, 'limit': 20, 'total': 0}
        cards = self._tmdb_cards(data, media_type)
        return {'list': cards, 'page': page,
                'pagecount': min(500, _to_int(data.get('total_pages'), 1 if cards else 0) or (1 if cards else 0)),
                'limit': len(cards) or 20, 'total': _to_int(data.get('total_results'), len(cards)) or len(cards)}

    def _collect_search(self, keyword, page=1):
        return self._json('/api/proxy.php', {'action': 'search', 'wd': keyword, 'page': str(page)},
                          timeout=25, cache=60)

    def _fill_posters(self, rows):
        missing = [{'source': x.get('source'), 'id': x.get('id')} for x in rows
                   if x.get('source') and x.get('id') and not x.get('pic')][:40]
        if not missing:
            return
        data = self._json('/api/proxy.php', {'action': 'posters',
                         'items': json.dumps(missing, ensure_ascii=False, separators=(',', ':'))},
                         timeout=20)
        mapping = {(x.get('source'), str(x.get('id'))): x.get('pic', '') for x in data.get('items', [])}
        for row in rows:
            if not row.get('pic'):
                row['pic'] = mapping.get((row.get('source'), str(row.get('id'))), '')

    def _collect_cards(self, rows, fill=True):
        rows = rows or []
        if fill:
            self._fill_posters(rows)
        order = (self._get_config().get('sources') or {})
        def rank(row):
            return order.get(row.get('source'), {}).get('order', 99)
        cards = []
        for row in sorted(rows, key=rank):
            title = _clean(row.get('name') or row.get('title'))
            if not title or not row.get('source') or row.get('id') is None:
                continue
            cards.append({'vod_id': '%s|%s' % (row.get('source'), row.get('id')),
                          'vod_name': title, 'vod_pic': row.get('pic') or '',
                          'vod_remarks': _clean(row.get('remarks') or ''),
                          'vod_year': str(row.get('year') or ''),
                          'vod_area': _clean(row.get('area') or ''),
                          'type_name': _clean(row.get('type') or '')})
        return cards

    def searchContent(self, key, quick, pg='1'):
        page = _to_page(pg)
        keyword = _clean(key)
        if not keyword:
            return {'list': [], 'page': page, 'pagecount': 0, 'limit': 0, 'total': 0}
        data = self._collect_search(keyword, page)
        rows = data.get('results', []) or []
        cards = self._collect_cards(rows)
        return {'list': cards, 'page': page, 'pagecount': page + 1 if len(cards) >= 20 else page,
                'limit': len(cards), 'total': len(cards)}

    def _parse_vid(self, vid):
        text = str(vid or '')
        if text.startswith('{'):
            try:
                return json.loads(text)
            except Exception:
                return {}
        if text.startswith('tmdb:'):
            parts = text.split('::', 1)
            bits = parts[0].split(':')
            return {'tmdb_type': bits[1] if len(bits) > 1 else 'movie',
                    'tmdb_id': bits[2] if len(bits) > 2 else '',
                    'title': parts[1] if len(parts) > 1 else ''}
        if '|' in text:
            source, ident = text.split('|', 1)
            return {'source': source, 'id': ident}
        return {}

    def _find_collect_row(self, title, media_type='movie'):
        data = self._collect_search(title, 1)
        rows = data.get('results', []) or []
        config = self._get_config().get('sources') or {}
        def rank(row):
            source = row.get('source')
            official = 0 if source in ('qilin', 'fy') else 1
            return (official, config.get(source, {}).get('order', 99))
        rows = sorted(rows, key=rank)
        if not rows:
            return {}
        # 名称规范化后优先完全匹配，避免季集或同名综艺抢占。
        def norm(s):
            return re.sub(r'[\s:：·\-—_()（）\[\]【】]', '', _clean(s)).lower()
        exact = [x for x in rows if norm(x.get('name') or x.get('title')) == norm(title)]
        return (exact or rows)[0]

    def _detail_one(self, vid):
        ref = self._parse_vid(vid)
        self._ensure_playback()
        if ref.get('tmdb_id'):
            row = self._find_collect_row(ref.get('title'), ref.get('tmdb_type', 'movie'))
            if not row:
                return {'vod_id': str(vid), 'vod_name': ref.get('title') or SITE_NAME,
                        'vod_pic': '', 'vod_play_from': '', 'vod_play_url': ''}
            source, ident = row.get('source'), row.get('id')
        else:
            source, ident = ref.get('source'), ref.get('id')
        if not source or ident is None:
            return {'vod_id': str(vid), 'vod_name': '', 'vod_play_from': '', 'vod_play_url': ''}
        data = self._json('/api/proxy.php', {'action': 'detail', 'source': source, 'id': str(ident)},
                          timeout=25, cache=30)
        details = data.get('details') or []
        if not details:
            return {'vod_id': '%s|%s' % (source, ident), 'vod_name': ref.get('title') or '',
                    'vod_play_from': '', 'vod_play_url': ''}
        detail = details[0]
        groups = []
        for group in detail.get('episodes', []) or []:
            episodes = []
            for ep in group.get('episodes', []) or []:
                url = ep.get('url') or ''
                if not url:
                    continue
                token = '%s|%s|%s' % (source, ident, url)
                episodes.append((_clean(ep.get('name') or '正片'), token))
            if episodes:
                groups.append((_clean(group.get('group') or (self._get_config().get('sources', {}).get(source, {}).get('name')) or source), episodes))
        pic = detail.get('pic') or ''
        if not pic:
            data2 = self._json('/api/proxy.php', {'action': 'posters',
                             'items': json.dumps([{'source': source, 'id': str(ident)}])}, timeout=15)
            for item in data2.get('items', []):
                if str(item.get('id')) == str(ident):
                    pic = item.get('pic') or ''
                    break
        return {'vod_id': '%s|%s' % (source, ident),
                'vod_name': _clean(detail.get('name') or ref.get('title')),
                'vod_pic': pic, 'vod_content': _clean(detail.get('content')),
                'vod_actor': _clean(detail.get('actor')), 'vod_director': _clean(detail.get('director')),
                'vod_area': _clean(detail.get('area')), 'vod_year': str(detail.get('year') or ''),
                'vod_remarks': _clean(detail.get('remarks')), 'type_name': _clean(detail.get('type')),
                'vod_play_from': '$$$'.join(x[0] for x in groups),
                'vod_play_url': '$$$'.join('#'.join('%s$%s' % (n, u) for n, u in x[1]) for x in groups)}

    def detailContent(self, ids):
        self._ensure_init()
        if not isinstance(ids, (list, tuple)):
            ids = [ids]
        return {'list': [self._detail_one(x) for x in ids]}

    def _direct_result(self, url, referer):
        result = {'parse': 0, 'url': url, 'header': _header_json(referer)}
        fmt = _media_format(url)
        if fmt:
            result['format'] = fmt
        return result

    def _external_result(self, url, referer):
        return {'parse': 1, 'jx': 1, 'url': url, 'header': _header_json(referer)}

    def playerContent(self, flag, id, vipFlags):
        self._ensure_init()
        raw = str(id or '').strip()
        if not raw:
            return {'parse': 0, 'url': '', 'header': _header_json(self.base + '/')}
        try:
            return self._player(raw)
        except Exception as e:
            self._last_error = str(e)
            parts = raw.split('|', 2)
            fallback = parts[2] if len(parts) == 3 else raw
            return self._external_result(fallback, self.base + '/')

    def _player(self, raw):
        # 1) 整串本身就是可直链播放的地址（m3u8/mp4/mpd...）
        if not raw.startswith('http') and '|' not in raw and VIDEO_RE.search(raw):
            return self._direct_result(raw, self.base + '/')
        # 2) 详情页生成的线路 token：source|id|episode_url
        parts = raw.split('|', 2)
        if len(parts) == 3 and not parts[0].startswith(('http://', 'https://')):
            return self._play_token(parts[0], parts[1], parts[2])
        if VIDEO_RE.search(raw):
            return self._direct_result(raw, self.base + '/')
        return self._external_result(raw, self.base + '/')

    def _play_token(self, source, ident, episode_url):
        config = self._get_config()
        # 采集线路给出的地址本身已是媒体直链（如 mj 的 .m3u8），直接播放。
        # 注意：必须先拆 token 再判断直链，否则 "source|id|https://x.m3u8" 整串会被当成 URL。
        if VIDEO_RE.search(episode_url):
            return self._direct_result(episode_url, self.base + '/')
        if source not in ('qilin', 'fy'):
            source_cfg = (config.get('sources') or {}).get(source) or {}
            api = source_cfg.get('player_api') or (config.get('player_api') if isinstance(config.get('player_api'), str) else '')
            if api:
                target = api
                if '[url]' in target:
                    target = target.replace('[url]', urllib.parse.quote(episode_url, safe=''))
                elif re.search(r'(?i)[?&]url=$', target):
                    target += urllib.parse.quote(episode_url, safe='')
                else:
                    target += urllib.parse.quote(episode_url, safe='')
                return self._external_result(target, self.base + '/')
            return self._external_result(episode_url, self.base + '/')
        session = self._ensure_playback()
        if not session.get('success'):
            return self._external_result(episode_url, self.base + '/')
        detail = self._json('/api/proxy.php', {'action': 'detail', 'source': source, 'id': ident},
                            timeout=25)
        grant = ''
        for group in (detail.get('details') or [{}])[0].get('episodes', []) or []:
            for ep in group.get('episodes', []) or []:
                if ep.get('url') == episode_url:
                    grant = ep.get('playback_grant') or ''
                    break
            if grant:
                break
        if not grant:
            return self._external_result(episode_url, self.base + '/')
        routes = config.get('official_routes') or []
        preferred = sorted((x for x in routes if x.get('official_only')),
                           key=lambda x: 0 if x.get('id') == 'official_musbpyqz' else 1)
        # 单条官采线路可能不兼容默认解析器，依次尝试前三条官采线路。
        for route in preferred[:3]:
            route_id = route.get('id')
            code, _, page = self._request('/json-player.php', {'route': route_id, 'url': episode_url,
                                                               'source': source, 'grant': grant}, timeout=20)
            m = re.search(r'data-authorization="([^"]+)"', page or '')
            if code != 200 or not m:
                continue
            authorization = html.unescape(m.group(1))
            parsed = self._json('/api/json-parse.php', body={'route': route_id, 'url': episode_url,
                                                             'source': source, 'authorization': authorization}, timeout=35)
            if parsed.get('success') and parsed.get('url'):
                return self._direct_result(parsed['url'], self.base + '/')
        return self._external_result(episode_url, self.base + '/')

    def action(self, action):
        # 可选接口，OK影视 / TVBox 预留动作回调，这里不做任何事。
        return {}

    def isVideoFormat(self, url):
        return bool(VIDEO_RE.search(str(url or '')))

    def manualVideoCheck(self):
        return False

    def localProxy(self, param):
        # OK影视 / FongMi 的 proxy 约定：[状态码, MIME, 内容]（第 4 位 header 可选）。
        return [404, 'text/plain', '']

    def proxy(self, params):
        return [404, 'text/plain', '']
