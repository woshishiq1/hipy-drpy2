from base.spider import Spider
import base64
import html as _html
import json
import re
import urllib.parse
import requests
from bs4 import BeautifulSoup

class Spider(Spider):
    PLAY_RE = re.compile(r'(?:/vodplay/|/index\.php/vod/play/id/|/vod/play/|/play/|/player/|/bofang/|/\d+/\d+-\d+-\d+\.html)', re.I)

    def __init__(self):
        type(self)._HOST_CACHE = getattr(type(self), '_HOST_CACHE', {})
        self.siteUrl = 'https://www.6799kk.com'
        self.name = '免VIP抢先观看最新好看的电影和电视剧-海量高清'
        self.timeout = 10
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Linux; Android 13; SM-S918B) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36',
            'Accept-Language': 'zh-CN,zh;q=0.9',
        })
        self.headers = self.session.headers
        self.CATALOG = [{'type_id': '1', 'type_name': '电影'}, {'type_id': '2', 'type_name': '连续剧'}, {'type_id': '3', 'type_name': '动漫'}, {'type_id': '4', 'type_name': '综艺'}, {'type_id': '5', 'type_name': '短剧'}, {'type_id': '25', 'type_name': '伦理片'}]
        self.CATALOG_URLS = {'1': 'https://www.6799kk.com/list/1.html', '2': 'https://www.6799kk.com/list/2.html', '3': 'https://www.6799kk.com/list/3.html', '4': 'https://www.6799kk.com/list/4.html', '5': 'https://www.6799kk.com/list/5.html', '25': 'https://www.6799kk.com/list/25.html'}
        self.SUBCATS = {}
        self.FILTERS = {}
        self.FILTER_BASE = ''
        self.PAGE_TPL = ''
        self.HINTS = {'cms': 'maccms_v10', 'detail_pattern': '/type/{id}.html', 'selectors': {'list_item': '.stui-vodlist__box a[href]', 'title': '.stui-vodlist__box a[href], .stui-vodlist__box h2, .stui-vodlist__box h3', 'pic': '.stui-vodlist__box img[src], .stui-vodlist__box img[data-src], .stui-vodlist__box img[data-original]', 'link': '.stui-vodlist__box a[href]'}, 'api_candidates': ['https://www.6799kk.com/list/3.html', 'https://www.6799kk.com/list/1.html', 'https://www.6799kk.com/list/25.html', 'https://www.6799kk.com/list/2.html', 'https://www.6799kk.com/list/5.html'], 'detail_url': 'https://www.6799kk.com/api.php/provide/vod/?ac=detail&ids=1', 'search': {}}

    def init(self, extend=''):
        try:
            cfg = json.loads(extend) if isinstance(extend, str) and extend else {}
        except Exception:
            cfg = {}
        proxy = cfg.get('proxy') or ''
        if proxy:
            self.session.proxies.update({'http': proxy, 'https': proxy})
        if cfg.get('siteUrl'):
            self.siteUrl = cfg['siteUrl'].rstrip('/')

    def getDependence(self):
        return []

    def getName(self):
        return self.name

    def _req(self, url, **kwargs):
        return self.session.get(url, timeout=self.timeout, proxies=self.session.proxies or None, **kwargs)

    def _norm(self, item):
        _pf = item.get('vod_play_from') or item.get('vod_play_from') or item.get('play_from') or ''
        if isinstance(_pf, list):
            _pf = '$$$'.join(str(x) for x in _pf if x not in (None, ''))
        _pu = item.get('vod_play_url')
        if isinstance(_pu, list):
            _rows = []
            for _x in _pu:
                if isinstance(_x, dict):
                    _rows.append(str(_x.get('name') or _x.get('title') or ('第' + str(len(_rows) + 1) + '集')) + '$' + str(_x.get('url') or _x.get('play_url') or _x.get('link') or ''))
                elif _x not in (None, ''):
                    _rows.append(str(_x))
            _pu = '#'.join(_rows)
        _pu = str(_pu or '')
        _pf = str(_pf or '')
        if not _pf and '$$$' in _pu:
            _pf = '$$$'.join('线路' + str(_i + 1) for _i in range(len(_pu.split('$$$'))))
        return {
            'vod_id': str(item.get('vod_id', '')),
            'vod_name': str(item.get('vod_name', '')).strip(),
            'vod_pic': str(item.get('vod_pic', '')),
            'vod_content': str(item.get('vod_content') or item.get('description') or ''),
            'type_name': str(item.get('type_name', '')),
            'vod_play_from': _pf or 'main',
            'vod_play_url': _pu,
        }

    def _auto_catalog(self, html):
        if not html:
            return
        try:
            soup = BeautifulSoup(html, 'lxml')
        except Exception:
            return
        scopes = []
        for _sel in ('nav a[href]', 'header a[href]', '.nav a[href]', '.nav-menu a[href]', '.menu a[href]', '.navbar a[href]', '.head a[href]', '.top-nav a[href]', '.header a[href]'):
            try:
                scopes += soup.select(_sel)
            except Exception:
                pass
        if not scopes:
            scopes = soup.select('a[href]')
        if not self.PAGE_TPL:
            if re.search(r'/vodshow/\d+[-0-9]*\.html', html, re.I):
                self.PAGE_TPL = self.siteUrl.rstrip('/') + '/vodshow/{tid}--------{pg}---.html'
        have = set(str(x.get('type_id')) for x in self.CATALOG)
        found = {}
        for a in scopes:
            href = (a.get('href') or '').strip()
            if not href:
                continue
            name = re.sub(r'\s+', ' ', a.get_text(' ', strip=True)).strip()[:12]
            if not name or len(name) > 12:
                continue
            mv = re.search(r'/vodshow/(\d+)-*\.html', href, re.I)
            m = (mv
                 or re.search(r'/(?:vodtype|qq)/(?:index)?(\d+)\.html', href, re.I)
                 or re.search(r'[?&](?:type|tid)=(\d+)', href, re.I))
            if not m:
                continue
            tid = m.group(1)
            if tid == '0' or re.search(r'搜索|排行|专题|演员|明星|求片|登录|注册|留言|首页|APP', name, re.I):
                continue
            url = urllib.parse.urljoin(self.siteUrl + '/', href)
            if not url.startswith('http'):
                continue
            pri = 2 if mv else 1
            old = found.get(tid)
            if old and old[0] >= pri:
                continue
            found[tid] = (pri, name, url)
        for tid, (_pri, name, url) in found.items():
            if tid in have:
                continue
            have.add(tid)
            self.CATALOG.append({'type_id': tid, 'type_name': name})
            self.CATALOG_URLS[tid] = url
        if self.PAGE_TPL:
            for it in self.CATALOG:
                _tid = str(it.get('type_id'))
                if _tid in self.CATALOG_URLS and '/vodtype/' in self.CATALOG_URLS[_tid]:
                    self.CATALOG_URLS[_tid] = self.PAGE_TPL.replace('{tid}', _tid).replace('{pg}', '')
    def homeContent(self, filter=None):
        body = ''
        try:
            r = self._req(self.siteUrl)
            body = self._decode(r) if r.ok else ''
        except Exception:
            body = ''
        self._auto_catalog(body)
        items = self._parse_html_list(body) if body else []
        return {'class': self.CATALOG, 'filters': self.FILTERS or {}, 'list': items[:24]}

    def homeVideoContent(self):
        return {'list': self.homeContent({}).get('list', [])}

    def _page_url(self, url, pg):
        pg = str(pg)
        if '{pg}' in url:
            return url.replace('{pg}', pg)
        if getattr(self, 'PAGE_TPL', ''):
            _mm = re.search(r'/(?:vodtype|vodshow|qq|type|list)/(?:index)?(\d+)', url)
            if _mm:
                return self.PAGE_TPL.replace('{tid}', _mm.group(1)).replace('{pg}', '' if pg == '1' else pg)
        if pg == '1':
            return url
        m = re.match(r'^(.*?/vodshow/\d+)-+[0-9]*-*\.html$', url, re.I)
        if m:
            return m.group(1) + '--------' + pg + '---.html'
        m = re.match(r'^(.*?/(?:vodtype|type)/(?:index)?\d+)(?:-\d+)?\.html$', url, re.I)
        if m:
            return m.group(1) + '-' + pg + '.html'
        if re.search(r'/page/\d+', url):
            return re.sub(r'/page/\d+', '/page/' + pg, url, count=1)
        if re.search(r'-\d+\.html(?:$|[?#])', url):
            return re.sub(r'-\d+(\.html)(?=$|[?#])', '-' + pg + r'\1', url, count=1)
        if '?' not in url and re.search(r'\.html$', url):
            return re.sub(r'\.html$', '-' + pg + '.html', url, count=1)
        if re.search(r'([?&])page=\d+', url):
            return re.sub(r'([?&])page=\d+', lambda m: m.group(1) + 'page=' + pg, url, count=1)
        sep = '&' if '?' in url else '?'
        return url + sep + 'page=' + pg

    def _apply_filter(self, url, f):
        if not f:
            return url
        pairs = []
        if isinstance(f, dict):
            pairs = [str(k) + '=' + urllib.parse.quote(str(v)) for k, v in f.items() if v]
        elif isinstance(f, str):
            pairs = [p for p in f.split('&') if p]
        if not pairs:
            return url
        sep = '&' if '?' in url else '?'
        return url + sep + '&'.join(pairs)

    def categoryContent(self, tid, pg=1, filter=None, extend=None):
        subs = self.SUBCATS.get(str(tid), [])
        if subs:
            folder = [{'vod_id': str(x['tid']), 'vod_name': x['name'], 'vod_tag': 'folder',
                       'vod_pic': '', 'vod_play_from': '', 'vod_play_url': ''} for x in subs]
            return {'list': folder, 'page': 1, 'pagecount': 1, 'limit': 20, 'total': len(folder)}
        raw = self.CATALOG_URLS.get(str(tid), '')
        if not raw:
            raw = re.sub(r'/list/(?:index)?\d+(?:-\d+)?\.html', '/list/index' + str(tid) + '.html', 'https://www.6799kk.com/list/1.html', count=1)
        flt = {}
        if isinstance(filter, dict):
            flt.update(filter)
        elif isinstance(filter, str) and filter.strip().startswith('{'):
            try:
                flt.update(json.loads(filter))
            except Exception:
                flt = flt or {}
        if isinstance(extend, dict):
            flt.update(extend)
        elif isinstance(extend, str) and extend.strip().startswith('{'):
            try:
                flt.update(json.loads(extend))
            except Exception:
                flt = flt or {}
        if flt and self.FILTER_BASE:
            raw = self.FILTER_BASE.replace('{tid}', str(tid))
        url = self._apply_filter(self._page_url(raw, pg), flt)
        try:
            r = self._req(url)
            items, pagecount = self._parse_any_list(r) if r.ok else ([], 1)
            if items and int(pagecount) <= 1 and int(pg) > 1:
                pagecount = int(pg)
        except Exception:
            items, pagecount = [], 1
        return {'list': items, 'page': int(pg), 'pagecount': max(1, min(int(pagecount), 999)), 'limit': 20, 'total': max(1, min(int(pagecount), 999)) * 20}

    def detailContent(self, ids):
        vid = str(ids[0]) if ids else ''
        url = vid if vid.startswith('http') else 'https://www.6799kk.com/api.php/provide/vod/?ac=detail&ids=1' + urllib.parse.quote(vid)
        try:
            r = self._req(url)
            text = self._decode(r) if r.ok else ''
        except Exception:
            text = ''
        try:
            data = json.loads(text)
        except Exception:
            data = None
        if isinstance(data, dict):
            d = data.get('vod') or data.get('data') or data
            if isinstance(d, list) and d:
                d = d[0]
            if isinstance(d, dict):
                return {'list': [self._norm(d)]}
        soup = BeautifulSoup(text, 'lxml')
        og_title = re.search(r'<meta[^>]+property=["\']og:title["\'][^>]+content=["\']([^"\']+)', text, re.I)
        _h1 = soup.select_one('h1') if soup else None
        _h1t = re.sub(r'\s+', ' ', _h1.get_text(' ', strip=True)).strip() if _h1 else ''
        _h1t = re.sub(r'\s*第\s*\d+\s*集.*$', '', _h1t).strip()
        title = re.search(r'<title[^>]*>(.*?)</title>', text, re.S | re.I)
        name = (og_title.group(1) if og_title else (_h1t or (re.sub(r'\s+', ' ', title.group(1)).strip() if title else '')))
        name = re.sub(r'(?:手机免费观看|在线观看|免费观看).*$', '', name.split('-')[0]).strip() or name
        og_pic = re.search(r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)', text, re.I)
        pic = _html.unescape(og_pic.group(1)) if og_pic else ''
        if not pic:
            for _psel in ('.myui-content__thumb img', '.myui-content__thumb', '.module-item-pic img', '.stui-content__thumb img', '.vod-pic img', '.poster img', 'img[class*=cover]', 'img[class*=poster]', '.detail-pic img', '.pic img'):
                try:
                    _nd = soup.select_one(_psel)
                except Exception:
                    _nd = None
                if not _nd:
                    continue
                _pv = self._pick_img_attr(_nd)
                if not _pv and getattr(_nd, 'find', None):
                    _im = _nd.find('img')
                    _pv = self._pick_img_attr(_im) if _im else ''
                if _pv:
                    pic = _pv
                    break
        if not pic:
            for _el in soup.find_all(['img', 'div', 'a', 'span', 'li']):
                _p = self._pick_img_attr(_el)
                if _p and not re.search(r'logo|icon|avatar|banner|/ad[/_.-]', _p, re.I):
                    pic = _p
                    break
        desc = re.search(r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']+)', text, re.I)
        _desc = desc.group(1)[:400] if desc else ''
        if not _desc:
            for _dp in soup.select('.tab-content p, .module-info-introduction, .vod_content, .detail-content, .myui-panel .text-muted'):
                _dt = re.sub(r'\s+', ' ', _dp.get_text(' ', strip=True)).strip()
                if len(_dt) > 20:
                    _desc = _dt[:400]
                    break
        media = re.findall(r'https?://[^\s"<>]+\.(?:m3u8|mp4)[^\s"<>]*', text, re.I)
        media = list(dict.fromkeys([m.rstrip("',);") for m in media]))
        plays = ['正片$' + urllib.parse.urljoin(url, m) for m in media[:60]]
        groups = []
        # 1) 脚本内嵌的多线路数据（vod_play_from / vod_play_url）
        _m_pf = re.search(r'["\']vod_play_from["\']\s*:\s*["\']([^"\']*\$\$\$[^"\']*)["\']', text)
        _m_pu = re.search(r'["\']vod_play_url["\']\s*:\s*["\']([^"\']+)["\']', text)
        if _m_pf and _m_pu:
            _pfs = [x.strip() for x in _m_pf.group(1).split('$$$')]
            _pus = _m_pu.group(1).split('$$$')
            for _i, _f in enumerate(_pfs):
                if _i < len(_pus) and _pus[_i].strip():
                    groups.append(((_f or ('线路' + str(_i + 1))).replace('$', '')[:20], _pus[_i][:4000]))
        tabs = []
        if not groups:
            for _tsel in ('a[href^="#playlist"]', '.module-tab-item', '.film-tab-item', '.playlist-tab', '[data-dropdown-value]', '.myui-panel .nav-tabs li a', '.nav-tabs li a', '.play-source a', '.source-list a', '[data-tab]', '[data-source]', '.tab-item'):
                try:
                    _tn = soup.select(_tsel)
                except Exception:
                    _tn = []
                _tabs = [re.sub(r'\s+', ' ', t.get_text(' ', strip=True))[:20] for t in _tn if re.sub(r'\s+', '', t.get_text(' ', strip=True))]
                if _tabs:
                    tabs = _tabs
                    if len(tabs) >= 2:
                        break
            panels = []
            for _psel in ('.module-player-list', '.stui-content__playlist', '.module-play-list', '.myui-content__list', '.playlist', '.film-play-list', '.tab-pane[id^="playlist"]', '.play-list', '.episode-list', '.anthology', '[data-playlist]', '.playlist-content'):
                try:
                    _pn = soup.select(_psel)
                except Exception:
                    _pn = []
                if _pn:
                    panels = _pn
                    break
            if not panels:
                panels = [soup]
            _gi = 0
            for _panel in panels:
                _buckets = []
                _bmap = {}
                for _a in _panel.select('a[href], a[data-href], a[data-url], a[data-play]'):
                    _raw = _a.get('href') or _a.get('data-href') or _a.get('data-url') or _a.get('data-play') or ''
                    if not _raw or _raw.startswith(('javascript:', '#')):
                        continue
                    _h = urllib.parse.urljoin(url, _raw)
                    if not self.PLAY_RE.search(_h):
                        continue
                    _fk = str(_a.get('data-from') or _a.get('data-source') or _a.get('data-line') or _a.get('data-flag') or '').strip()[:20]
                    if _fk not in _bmap:
                        _bmap[_fk] = []
                        _buckets.append((_fk, _bmap[_fk]))
                    _bmap[_fk].append((_a, _h))
                for _fk, _arr in _buckets:
                    _eps = {}
                    for _a, _h in _arr:
                        _ep = re.sub(r'\s+', ' ', _a.get_text(' ', strip=True))[:30]
                        _ep = re.sub(r'^(立即播放|播放|立即观看|在线播放)$', '', _ep)
                        if _h not in _eps or (_ep and _ep not in ('立即播放', '播放', '预告') and _eps[_h] in ('', '立即播放', '播放', '预告')):
                            _eps[_h] = (_ep or ('第' + str(len(_eps) + 1) + '集')).replace('$', '').replace('#', '')
                    if not _eps:
                        continue
                    _nm = _fk or (tabs[_gi] if _gi < len(tabs) and tabs[_gi] else ('线路' + str(len(groups) + 1)))
                    _nm = _nm.replace('$', '').strip()[:20] or ('线路' + str(len(groups) + 1))
                    _used = [g[0] for g in groups]
                    if _nm in _used:
                        _nm = _nm + '-' + str(len(groups) + 1)
                    groups.append((_nm, '#'.join([v + '$' + k for k, v in _eps.items()])[:4000]))
                    _gi += 1
        if groups:
            play_from = '$$$'.join(g[0] for g in groups)
            play_url = '$$$'.join(g[1] for g in groups)
        else:
            play_from = 'main'
            play_url = '#'.join(plays) if plays else '正片$' + vid

        return {'list': [{
            'vod_id': vid,
            'vod_name': name[:80],
            'vod_pic': urllib.parse.urljoin(url, pic) if pic else '',
            'vod_content': _desc,
            'vod_play_from': play_from,
            'vod_play_url': play_url,
        }]}

    def searchContent(self, key, quick=False, pg='1'):
        q = urllib.parse.quote(key)
        sf = self.HINTS.get('search') or {}
        items, pagecount = [], 1
        if str(sf.get('method', 'GET')).upper() == 'POST' and sf.get('action'):
            try:
                data = {sf.get('param', 'wd'): key}
                data.update(sf.get('extra') or {})
                r = self.session.post(sf['action'], data=data, timeout=self.timeout, proxies=self.session.proxies or None)
                if r.ok:
                    items, pagecount = self._parse_any_list(r)
            except Exception:
                items, pagecount = [], 1
        if items:
            return {'list': items, 'page': int(pg), 'pagecount': max(1, min(int(pagecount), 999))}
        primary = 'https://www.6799kk.com/vodsearch/' + q + '-------------.html'
        fallbacks = [
            self.siteUrl + '/vodsearch/-------------.html?wd=' + q + '&page=' + str(pg),
            self.siteUrl + '/api.php/provide/vod/?ac=detail&wd=' + q + '&page=' + str(pg),
            self.siteUrl + '/search?keyword=' + q + '&page=' + str(pg),
            self.siteUrl + '/search?wd=' + q + '&page=' + str(pg),
            self.siteUrl + '/search/' + q + '/',
            self.siteUrl + '/search/' + q + '/' + str(pg) + '/',
        ]
        _form_u = ''
        if sf.get('action'):
            _sep = '&' if '?' in str(sf.get('action')) else '?'
            _form_u = str(sf.get('action')) + _sep + str(sf.get('param') or 'wd') + '=' + q
            for _fk, _fv in (sf.get('extra') or {}).items():
                _form_u += '&' + str(_fk) + '=' + str(_fv)
        for u in list(dict.fromkeys([_u for _u in ([_form_u, primary] + fallbacks) if _u])):
            try:
                r = self._req(u)
                if not r.ok:
                    continue
                items, pagecount = self._parse_any_list(r)
                if items:
                    break
            except Exception:
                continue
        return {'list': items, 'page': int(pg), 'pagecount': max(1, min(int(pagecount), 999))}


    _IRRELEVANT_IFRAME = re.compile(
        r'googletagmanager|google-analytics|doubleclick|googlesyndication|'
        r'hm\.baidu|cnzz|51\.la|facebook\.net|twitter\.com|'
        r'weifile|flyjj|analytics|ads?\.', re.I)

    @staticmethod
    def _unescape_js(s):
        """还原 JS/JSON 里的 \\uXXXX 与 \\/ 转义（如 DPlayer 的 https\\u003A\\/\\/...m3u8）。"""
        s = str(s or '')
        s = re.sub(r'\\u([0-9a-fA-F]{4})', lambda m: chr(int(m.group(1), 16)), s)
        return s.replace('\\/', '/')

    def _decode_player_url(self, u, encrypt=0):
        u = str(u or '').strip()
        if not u:
            return ''
        if u.startswith('//'):
            u = 'https:' + u
        if re.match(r'^https?://', u, re.I):
            return u
        cands = []
        _b = None
        try:
            _b = u.replace('-', '+').replace('_', '/')
            _b += '=' * (-len(_b) % 4)
            _s = base64.b64decode(_b).decode('utf-8', 'ignore')
        except Exception:
            _s = ''
        # encrypt=2（MacCMS v10 / 独播库等）：base64 + URL 双层编码，必须先解 base64 再 unquote
        if str(encrypt) in ('2', '3') and _s:
            cands.append(urllib.parse.unquote(_s))
            cands.append(_s)
        try:
            cands.append(urllib.parse.unquote(u))
        except Exception:
            pass
        try:
            cands.append(urllib.parse.unquote(urllib.parse.unquote(u)))
        except Exception:
            pass
        if _s:
            cands.append(urllib.parse.unquote(_s))
            cands.append(_s)
        for c in cands:
            c = str(c or '').strip()
            if c.startswith('//'):
                c = 'https:' + c
            if re.match(r'^https?://', c, re.I):
                return c
        return ''

    def _extract_player(self, html):
        if not html:
            return ''
        _clean = self._unescape_js(html)
        # 隐藏容器（display:none）里的iframe通常是统计/广告，不是播放器
        _visible = re.sub(r'<div[^>]+display\s*:\s*none[^>]*>.*?</div>', ' ', _clean, flags=re.S | re.I)
        # MacCMS v10 播放器变量：player_data / player_aaaa，按 encrypt 解码
        for _var in (r'var\s+player_data\s*=', r'player_data\s*=', r'player_aaaa\s*='):
            _m = re.search(_var + r'\s*(\{)', _clean, re.S)
            if not _m:
                continue
            try:
                _d, _ = json.JSONDecoder().raw_decode(_clean[_m.start(1):])
            except Exception:
                continue
            if isinstance(_d, dict):
                _u = self._decode_player_url(_d.get('url') or '', _d.get('encrypt') or 0)
                if _u and not self._IRRELEVANT_IFRAME.search(_u):
                    return _u
        _pats = [
            r'"(?:url|playUrl|play_url|video_url)"\s*:\s*"([^"]+)"',
            r'(?<![A-Za-z0-9_$])(?:url|playUrl|play_url|video_url)\s*:\s*"([^"]+)"',
            r'var\s+(?:now|url|vid_url|playurl)\s*=\s*["\']([^"\']+)["\']',
            r"url\s*:\s*'([^']+)'",
            r"unescape\(\s*'([^']+)'\s*\)",
            r'<iframe[^>]+src="([^"]+)"',
        ]
        for _pat in _pats:
            _src = _visible if 'iframe' in _pat else _clean
            for _mm in re.finditer(_pat, _src, re.I):
                _raw = _mm.group(1).strip()
                if self._IRRELEVANT_IFRAME.search(_raw):
                    continue
                _cand = self._decode_player_url(_raw)
                if _cand and not self._IRRELEVANT_IFRAME.search(_cand):
                    return _cand
        _media = re.findall(r'https?://[^\s"\'<>\\]+\.(?:m3u8|mp4)(?:\?[^\s"\'<>\\]*)?', _clean, re.I)
        if _media:
            return _media[0]
        return ''

    def playerContent(self, flag, ids, vipFlags=None):
        url = str(ids or '').strip()
        _hdr = {'User-Agent': self.headers['User-Agent'], 'Referer': self.siteUrl}
        if self.isVideoFormat(url):
            return {'parse': 0, 'jx': 0, 'playUrl': '', 'url': url, 'header': _hdr}
        if not url.startswith('http'):
            return {'parse': 1, 'jx': 0, 'playUrl': '', 'url': url, 'header': _hdr}
        cur = url
        for _ in range(3):
            try:
                r = self._req(cur)
                body = self._decode(r) if r.ok else ''
            except Exception:
                body = ''
            if self._detect_shield(body):
                return {'parse': 1, 'jx': 0, 'playUrl': '', 'url': cur, 'header': _hdr}
            real = self._extract_player(body)
            if not real:
                break
            if self.isVideoFormat(real):
                return {'parse': 0, 'jx': 0, 'playUrl': '', 'url': real, 'header': _hdr}
            try:
                _qs = urllib.parse.parse_qs(urllib.parse.urlparse(real).query)
                _nested = (_qs.get('url') or _qs.get('v') or [''])[0]
                if _nested.startswith('http') and self.isVideoFormat(_nested):
                    return {'parse': 0, 'jx': 0, 'playUrl': '', 'url': _nested, 'header': _hdr}
            except Exception:
                pass
            if urllib.parse.urlparse(real).netloc == urllib.parse.urlparse(self.siteUrl).netloc and real != cur:
                cur = real
                continue
            return {'parse': 1, 'jx': 0, 'playUrl': '', 'url': real, 'header': _hdr}
        return {'parse': 1, 'jx': 0, 'playUrl': '', 'url': cur, 'header': _hdr}

    def localProxy(self, param):
        try:
            if isinstance(param, str):
                param = dict(urllib.parse.parse_qsl(param))
            url = self.d64(param.get('url', '')) if param.get('url') else ''
            if not url.startswith('http'):
                url = param.get('url', '')
            if not url.startswith('http'):
                return [400, 'text/plain', '', '']
            r = self._req(url, stream=True)
            data = r.content
            if param.get('type') == 'img':
                if not self._is_image(data):
                    return [404, 'text/plain', '', '']
                mime = self._image_mime(data)
                if data.startswith(b'\xff\xd8'):
                    eoi = data.rfind(b'\xff\xd9')
                    if eoi > 0:
                        data = data[:eoi + 2]
            else:
                mime = r.headers.get('Content-Type', 'application/octet-stream')
            return [r.status_code, mime, data, {'Content-Type': mime, 'Referer': self.siteUrl}]
        except Exception:
            return [404, 'text/plain', '', '']

    def isVideoFormat(self, url):
        return bool(re.search(r'\.(?:m3u8|mp4|mkv|flv|ts)(?:\?|$)', url, re.I))

    def manualVideoCheck(self):
        return False

    def _decode(self, r):
        ct = r.headers.get('Content-Type', '')
        m = re.search(r'charset=([A-Za-z0-9_-]+)', ct, re.I)
        enc = m.group(1) if m else ''
        if not enc:
            m = re.search(r'charset=["\']?([A-Za-z0-9_-]+)', r.content[:4096].decode('ascii', 'ignore'), re.I)
            enc = m.group(1) if m else (r.apparent_encoding or 'utf-8')
        enc = enc.lower()
        if enc in ('gb2312', 'gbk'):
            enc = 'gb18030'
        try:
            return r.content.decode(enc, errors='replace')
        except LookupError:
            return r.content.decode('utf-8', errors='replace')

    def _pick_json_list(self, data):
        if isinstance(data, list):
            return [x for x in data if isinstance(x, dict)]
        if not isinstance(data, dict):
            return []
        for key in ('list', 'data', 'items', 'rows', 'results', 'videos', 'videoList', 'records', 'content'):
            val = data.get(key)
            if isinstance(val, list) and val and isinstance(val[0], dict):
                return val
            if isinstance(val, dict):
                for k2 in ('list', 'items', 'records'):
                    if isinstance(val.get(k2), list) and val[k2] and isinstance(val[k2][0], dict):
                        return val[k2]
        return []

    def _parse_any_list(self, r):
        pagecount = 1
        try:
            data = r.json()
            rows = self._pick_json_list(data)
            if rows:
                if isinstance(data, dict):
                    pagecount = int(data.get('pagecount') or data.get('total_page') or 1)
                return [self._norm(x) for x in rows], pagecount
        except Exception:
            items, pagecount = [], 1  # JSON 解析失败时降级为 HTML 列表解析
        body = self._decode(r)
        items = self._parse_html_list(body, r.url)
        pages = []
        for _pat in (r'/vodshow/\d+-+(\d+)-+\.html', r'/vodtype/(?:index)?\d+-(\d+)\.html', r'/[a-z]+/\d+-(\d+)\.html', r'/page/(\d+)', r'-\d+-(\d+)\.html', r'index\d+-(\d+)\.html', r'[?&]page=(\d+)'):
            pages += [int(x) for x in re.findall(_pat, body) if 1 <= int(x) < 9999]
        if pages:
            pagecount = max(pages)
        return items, pagecount

    def _pick_img_attr(self, img):
        if not img or not getattr(img, 'attrs', None):
            return ''
        _keys = ('data-original', 'data-src', 'data-echo', 'data-lazy-src', 'data-lazy', 'data-bg', 'data-background', 'data-setbg', 'data-url', 'data-img', 'data-image', 'data-origin', 'lazy-src', 'data-srcset', 'srcset', 'src')
        _vals = [img.get(_k) for _k in _keys if isinstance(img.get(_k), str)]
        for _k2, _v2 in (img.attrs or {}).items():
            if isinstance(_v2, str) and _k2 not in ('style', 'class', 'alt', 'title', 'id', 'name', 'href'):
                _vals.append(_v2)
        for _v in _vals:
            _v = _html.unescape(_v or '').strip()
            _v = _v.strip(chr(34) + chr(39) + ' ')
            if not _v or _v.startswith(('data:', 'javascript:', '#')):
                continue
            if 'url(' in _v.lower() or ';' in _v or '{' in _v:
                continue
            if ' ' in _v:
                _v = _v.split(',')[0].strip().split(' ')[0]
            _l = _v.lower()
            if re.search(r'\.(?:html?|php|aspx?|js|css|json)(?:[?#]|$)', _l):
                continue
            if any(x in _l for x in ('loading', 'blank', 'spacer', 'placeholder', 'nopic', 'no_pic', 'no-pic', 'load.gif', 'load.svg', 'load.png', 'pixel', 'transparent', 'base64', 'default.')):
                continue
            if re.search(r'\.(?:jpe?g|png|webp|gif|bmp|avif)(?:[?#]|$)', _l) or re.search(r'/(?:upload|uploads|pic|pics|cover|poster|img|image)/', _l):
                return _v
        return ''

    def _parse_html_list(self, html, base=None):
        base = base or self.siteUrl
        if not html:
            return []
        try:
            soup = BeautifulSoup(html, 'lxml')
        except Exception:
            return []
        pat = self.HINTS.get('detail_pattern') or ''
        detail_re = None
        if pat:
            try:
                detail_re = re.compile(pat.replace('{id}', r'\d+').replace('{slug}', r'[A-Za-z0-9_-]+'), re.I)
            except Exception:
                detail_re = None
        if detail_re is None:
            detail_re = re.compile(r'(?:/voddetail/|/index\.php/vod/detail/id/|/vod/detail/id/|/detail/|/video/detail/|/vod/\d+\.html)', re.I)
        skip_text = re.compile(r'^(首页|更多|登录|注册|排行|全部|电影|电视剧|综艺|动漫|短剧|专题|求片|搜索)$')
        skip_urls = set(self.CATALOG_URLS.values())
        bad_url = re.compile(r'/vodsearch/|/vodtype/|/vodshow/|/vodplay/|/vod/list|/vod/show|/vod/type|/search(?:/|[?#.]|$)|/page/|[?&](?:wd|keyword|kw|page|pg|tid|type)=', re.I)
        anchors = []
        for a in soup.find_all('a', href=True):
            href = (a.get('href') or '').strip()
            if not href or href.startswith(('javascript:', '#')):
                continue
            _skip = False
            for _par in a.parents:
                _nm = getattr(_par, 'name', '') or ''
                if _nm in ('header', 'footer', 'nav', 'head'):
                    _skip = True
                    break
                if _nm in ('body', 'html'):
                    break
                _pc = ' '.join(_par.get('class') or []) + ' ' + str(_par.get('id') or '')
                if re.search(r'search-(?:dropdown|hot|box|word)|search_dropdown|dropdown-box|autocomplete|wordlist|hotword|topbar|type-hot', _pc, re.I):
                    _skip = True
                    break
            if _skip:
                continue
            full = urllib.parse.urljoin(base, href)
            if not full.startswith('http') or full in skip_urls or not detail_re.search(full) or bad_url.search(full):
                continue
            anchors.append((a, full))
        if not anchors:
            for sel in (self.HINTS.get('selectors', {}).get('list_item', ''), '.module-item', '.module-poster-item', '.module-card-item', '.film-card', '.item', '.card', 'li'):
                if not sel:
                    continue
                try:
                    nodes = soup.select(sel)
                except Exception:
                    continue
                for nd in nodes:
                    a = nd if nd.name == 'a' else nd.find('a', href=True)
                    if not a or not a.get('href'):
                        continue
                    full = urllib.parse.urljoin(base, a['href'].strip())
                    if full.startswith('http') and full not in skip_urls and not bad_url.search(full):
                        anchors.append((a, full))
                if anchors:
                    break
        out, by_id = [], {}
        for a, full in anchors:
            box = a
            for _ in range(4):
                par = box.parent
                if par is None or getattr(par, 'name', None) in (None, '[document]', 'body', 'html'):
                    break
                try:
                    links = set()
                    for y in par.select('a[href]'):
                        h = urllib.parse.urljoin(base, (y.get('href') or '').strip())
                        if detail_re.search(h):
                            links.add(h)
                except Exception:
                    break
                if len(links) > 1:
                    break
                box = par
            title = ''
            for _tsel in ('.module-item-title', '.module-card-item-title', '.module-poster-item-title', '.film-name', '.film-title', '.vod-title', '.title', 'h3', 'h2', '.name'):
                try:
                    for _n in box.select(_tsel):
                        _t = re.sub(r'\s+', ' ', _n.get_text(' ', strip=True)).strip()
                        if _t:
                            title = _t[:80]
                            break
                except Exception:
                    pass
                if title:
                    break
            if not title:
                title = re.sub(r'\s+', ' ', (a.get('title') or a.get_text(' ', strip=True) or '')).strip()[:80]
            img = None
            pic = ''
            for _im in (box.find_all('img') or []):
                _p = self._pick_img_attr(_im)
                if _p:
                    img = _im
                    pic = urllib.parse.urljoin(base, _p)
                    break
            if not pic:
                for _el in box.find_all(True):
                    _p = self._pick_img_attr(_el)
                    if _p:
                        pic = urllib.parse.urljoin(base, _p)
                        break
            if not pic:
                _m = re.search(r'background(?:-image)?\s*:\s*url\(\s*["\']?([^)"\']+)', _html.unescape(str(box)), re.I)
                if _m:
                    pic = urllib.parse.urljoin(base, _m.group(1).strip(chr(34) + chr(39) + ' '))
            if not pic:
                for _c in re.findall(r'(?:https?:)?//[^\s<>]+?\.(?:jpe?g|png|webp)(?:\?[^\s<>]*)?', _html.unescape(str(box)), re.I):
                    _c = _c.strip(chr(34) + chr(39))
                    if re.search(r'logo|icon|avatar|loading|blank|default|sprite', _c, re.I):
                        continue
                    pic = urllib.parse.urljoin(base, _c)
                    break
            if not title and img is not None:
                title = re.sub(r'\s+', ' ', (img.get('alt') or '')).strip()[:80]
            if not title or len(title) > 70 or skip_text.search(title):
                continue
            remark = ''
            for _rsel in ('.module-item-note', '.module-item-status', '.pic-text', '.note', '.tag'):
                try:
                    _rn = box.select_one(_rsel)
                except Exception:
                    _rn = None
                if _rn:
                    _r = re.sub(r'\s+', ' ', _rn.get_text(' ', strip=True)).strip()
                    if _r:
                        remark = _r[:20]
                        break
            if full in by_id:
                old = by_id[full]
                if not old.get('vod_pic') and pic:
                    old['vod_pic'] = pic
                if not old.get('vod_name') and title:
                    old['vod_name'] = title
                if not old.get('vod_remarks') and remark:
                    old['vod_remarks'] = remark
                continue
            item = {'vod_id': full, 'vod_name': title, 'vod_pic': pic, 'vod_remarks': remark,
                    'vod_play_from': 'main', 'vod_play_url': '正片$' + full}
            by_id[full] = item
            out.append(item)
        return out

    def e64(self, s):
        return base64.b64encode(str(s).encode('utf-8')).decode('ascii')

    def d64(self, s):
        try:
            return base64.b64decode(str(s) + '===').decode('utf-8', 'replace')
        except Exception:
            return ''

    def getProxyUrl(self):
        return self.siteUrl.rstrip('/') + '/localProxy?'

    def _detect_shield(self, html):
        return bool(re.search(r'Just a moment|challenge-platform|__cf_chl_opt|滑动验证|slideBox|GoCaptcha|/_waf/|安全验证|人机验证', html or '', re.I))

    def _image_mime(self, data):
        if data.startswith(b'\xff\xd8\xff'):
            return 'image/jpeg'
        if data.startswith(b'\x89PNG'):
            return 'image/png'
        if data[:6] in (b'GIF87a', b'GIF89a'):
            return 'image/gif'
        if len(data) > 12 and data[:4] == b'RIFF' and data[8:12] == b'WEBP':
            return 'image/webp'
        return ''

    def _is_image(self, data):
        return bool(data and len(data) > 100 and self._image_mime(data))

    def _true_media(self, url):
        if not re.search(r'\.(?:m3u8|mp4)(?:\?|$)', url, re.I):
            return False
        try:
            r = self.session.get(url, headers={'Range': 'bytes=0-4095'}, timeout=self.timeout,
                                 proxies=self.session.proxies or None)
            head = r.content[:4096]
            if b'#EXTM3U' in head or b'ftyp' in head[:64]:
                return True
        except Exception:
            return False  # Range 探测不可用时保守返回非直链