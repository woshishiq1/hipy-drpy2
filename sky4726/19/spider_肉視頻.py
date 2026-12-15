"""
@header({
  searchable: 1,
  filterable: 1,
  quickSearch: 1,
  title: '肉視頻v3',
  lang: 'hipy',
})
"""

import sys
import re
import json
import zlib
import threading
import time
import http.server
import socketserver

sys.path.append('..')
from base.spider import Spider as BaseSpider
import requests

try:
    requests.packages.urllib3.disable_warnings()
except Exception:
    pass

UA = 'Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Mobile Safari/537.36'
RELEASE_URL = 'https://rou.pub/dizhi'
FALLBACK_HOSTS = ['https://rou.video', 'https://rouvb2.xyz']
PAGE_SIZE = 26

SECTIONS = [
    ('國產AV', 'dailyHotCNAV', '國產AV'),
    ('探花', 'dailyHot91', '探花'),
    ('自拍流出', 'dailyHotSelfie', '自拍流出'),
    ('OnlyFans', 'dailyOnlyFans', 'OnlyFans'),
    ('日本', 'dailyJV', '日本'),
    ('最新視頻', 'latestVideos', ''),
    ('國產AV精選', 'hotCNAV', '國產AV'),
    ('自拍流出精選', 'hotSelfie', '自拍流出'),
    ('探花精選', 'hot91', '探花'),
]

ORDERS = [('最新發布', 'createdAt'), ('最多觀看', 'viewCount'), ('最多點讚', 'likeCount')]
TAGS = [('cnav', '國產AV'), ('tanhua', '探花'), ('selfie', '自拍流出'), ('onlyfans', 'OnlyFans'), ('jv', '日本')]
TAG_MAP = dict(TAGS)
TAG_NAMES = dict((n, k) for k, n in TAGS)


class _JsParser(object):
    __slots__ = ('s', 'i', 'n', 'R')

    def __init__(self, s):
        self.s = s
        self.i = 0
        self.n = len(s)
        self.R = []

    def ws(self):
        s, n = self.s, self.n
        while self.i < n and s[self.i] in ' \t\r\n':
            self.i += 1

    def peek(self):
        self.ws()
        return self.s[self.i] if self.i < self.n else ''

    def string(self):
        s = self.s
        q = s[self.i]
        self.i += 1
        out = []
        while self.i < self.n:
            c = s[self.i]
            if c == '\\':
                self.i += 1
                if self.i >= self.n:
                    break
                e = s[self.i]
                if e == 'u':
                    out.append(chr(int(s[self.i + 1:self.i + 5], 16)))
                    self.i += 5
                elif e == 'x':
                    out.append(chr(int(s[self.i + 1:self.i + 3], 16)))
                    self.i += 3
                else:
                    out.append({'n': '\n', 't': '\t', 'r': '\r', 'b': '\b', 'f': '\f', '0': '\0'}.get(e, e))
                    self.i += 1
            elif c == q:
                self.i += 1
                return ''.join(out)
            else:
                out.append(c)
                self.i += 1
        return ''.join(out)

    def number(self):
        m = re.match(r'-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?', self.s[self.i:])
        if not m:
            raise ValueError('number')
        self.i += m.end()
        t = m.group(0)
        return float(t) if ('.' in t or 'e' in t or 'E' in t) else int(t)

    def ident(self):
        m = re.match(r'[A-Za-z_$][\w$]*', self.s[self.i:])
        if not m:
            raise ValueError('ident')
        self.i += m.end()
        return m.group(0)

    def value(self):
        c = self.peek()
        if c == '{':
            return self.obj()
        if c == '[':
            return self.arr()
        if c in '"\'':
            return self.string()
        if c in '-0123456789':
            return self.number()
        if c == '$':
            self.i += 2
            if self.peek() != '[':
                raise ValueError('ref')
            self.i += 1
            idx = self.number()
            if self.peek() != ']':
                raise ValueError('ref2')
            self.i += 1
            if self.peek() == '=':
                self.i += 1
                v = self.value()
                while len(self.R) <= idx:
                    self.R.append(None)
                self.R[idx] = v
                return v
            return self.R[idx] if idx < len(self.R) else None
        if c == '!':
            self.i += 1
            return not self.value()
        w = self.ident()
        if w in ('null', 'undefined', 'NaN'):
            return None
        if w == 'true':
            return True
        if w == 'false':
            return False
        return w

    def obj(self):
        self.i += 1
        out = {}
        while True:
            c = self.peek()
            if c == '}':
                self.i += 1
                return out
            k = self.string() if c in '"\'' else self.ident()
            if self.peek() != ':':
                raise ValueError('obj')
            self.i += 1
            out[k] = self.value()
            c = self.peek()
            if c == ',':
                self.i += 1
                continue
            if c == '}':
                self.i += 1
                return out
            raise ValueError('obj2')

    def arr(self):
        self.i += 1
        out = []
        while True:
            c = self.peek()
            if c == ']':
                self.i += 1
                return out
            out.append(self.value())
            c = self.peek()
            if c == ',':
                self.i += 1
                continue
            if c == ']':
                self.i += 1
                return out
            raise ValueError('arr')


PART_RE = re.compile(r'<script[^>]*data-tsr-stream-part[^>]*>([\s\S]*?)</script>', re.I)


def parse_tsr(html):
    out = {}
    parts = PART_RE.findall(html)
    if not parts:
        raise ValueError('no stream part')
    for body in parts:
        start = body.find('($R=>')
        end = body.rfind(')($R["tsr"])')
        if start < 0 or end <= start:
            continue
        core = body[start + 5:end]
        try:
            p = _JsParser(core)
            p.ws()
            val = p.value()
        except Exception:
            continue
        nodes = []
        if isinstance(val, dict):
            nodes.append(val)
        nodes.extend([x for x in p.R if isinstance(x, dict)])
        for node in nodes:
            ms = node.get('matches')
            if not isinstance(ms, list):
                continue
            for it in ms:
                if isinstance(it, dict) and isinstance(it.get('l'), dict):
                    out.update(it['l'])
    if not out:
        raise ValueError('tsr parse failed')
    return out


def decode_png(buf):
    if not buf or len(buf) < 16:
        return None
    if not (buf[0] == 137 and buf[1] == 80 and buf[2] == 78 and buf[3] == 71):
        return buf
    pos = 8
    n = len(buf)
    while pos + 8 <= n:
        ln = int.from_bytes(buf[pos:pos + 4], 'big')
        if ln < 0 or pos + 8 + ln + 4 > n:
            break
        typ = buf[pos + 4:pos + 8]
        if typ == b'roUd':
            if ln < 1:
                break
            flag = buf[pos + 8]
            payload = buf[pos + 9:pos + 8 + ln]
            if not payload:
                break
            if (flag & 1) == 0:
                return payload
            for nowrap in (False, True):
                try:
                    d = zlib.decompressobj(-zlib.MAX_WBITS if nowrap else zlib.MAX_WBITS)
                    out = d.decompress(payload)
                    out += d.flush()
                    if out:
                        return out
                except Exception:
                    continue
            raise ValueError('inflate failed')
        pos = pos + 8 + ln + 4
    raise ValueError('no roUd')


def parse_ev(ev):
    if not ev or not ev.get('d'):
        return ''
    alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/'
    src = re.sub(r'[^A-Za-z0-9+/=]', '', str(ev.get('d')))
    out = []
    i = 0
    while i < len(src):
        c1 = alphabet.find(src[i:i + 1])
        c2 = alphabet.find(src[i + 1:i + 2])
        c3c = src[i + 2:i + 3]
        c4c = src[i + 3:i + 4]
        c3 = -1 if c3c == '=' else alphabet.find(c3c)
        c4 = -1 if c4c == '=' else alphabet.find(c4c)
        i += 4
        if c1 < 0 or c2 < 0:
            break
        out.append((c1 << 2) | (c2 >> 4))
        if c3 >= 0:
            out.append(((c2 & 15) << 4) | (c3 >> 2))
        if c4 >= 0:
            out.append(((c3 & 3) << 6) | c4)
    shift = int(ev.get('k') or 0)
    plain = ''.join(chr((b - shift + 256) % 256) for b in out)
    try:
        return json.loads(plain).get('videoUrl') or ''
    except Exception:
        return ''


class _Srv(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True

    def server_bind(self):
        socketserver.TCPServer.server_bind(self)
        self.server_name = '127.0.0.1'
        self.server_port = self.server_address[1]


class _RelayHandler(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def do_GET(self):
        self._serve(False)

    def do_HEAD(self):
        self._serve(True)

    def _serve(self, head):
        try:
            if self.path.startswith('/health'):
                self._send(b'ok', 'text/plain', head)
                return
            m = re.match(r'^/p/([^.]+)\.m3u8', self.path)
            if m:
                body = RELAY.m3u8_for(m.group(1)).encode('utf-8', 'ignore')
                self._send(body, 'application/vnd.apple.mpegurl', head)
                return
            m = re.match(r'^/s/([^/]+)/(\d+)', self.path)
            if m:
                data = RELAY.segment(m.group(1), int(m.group(2)))
                self._send(data, 'video/mp2t', head)
                return
            self.send_error(404)
        except Exception:
            try:
                self.send_error(500)
            except Exception:
                pass

    def _send(self, data, ctype, head):
        start = 0
        end = len(data) - 1
        code = 200
        rng = self.headers.get('Range')
        if rng:
            mm = re.match(r'bytes=(\d*)-(\d*)', rng)
            if mm:
                if mm.group(1):
                    start = int(mm.group(1))
                if mm.group(2):
                    end = min(int(mm.group(2)), len(data) - 1)
                if start <= end:
                    code = 206
        body = data[start:end + 1]
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Accept-Ranges', 'bytes')
        self.send_header('Access-Control-Allow-Origin', '*')
        if code == 206:
            self.send_header('Content-Range', 'bytes %d-%d/%d' % (start, end, len(data)))
        self.end_headers()
        if not head:
            self.wfile.write(body)

    def log_message(self, *a):
        pass


class _Relay(object):
    def __init__(self):
        self.lock = threading.Lock()
        self.srv = None
        self.port = 0
        self.spider = None
        self.plays = {}
        self.seg_cache = {}
        self.seg_order = []
        self.seg_max = 16
        self.seg_lock = threading.Lock()

    def ensure(self, spider):
        self.spider = spider
        if self.srv:
            return self.port
        with self.lock:
            if self.srv:
                return self.port
            last = None
            for addr in ('127.0.0.1', '0.0.0.0', 'localhost'):
                try:
                    srv = _Srv((addr, 0), _RelayHandler)
                    self.port = srv.server_address[1]
                    self.srv = srv
                    threading.Thread(target=srv.serve_forever, daemon=True).start()
                    return self.port
                except Exception as e:
                    last = e
            raise last
        return self.port

    def prepare(self, vid):
        with self.lock:
            info = self.plays.get(vid)
        if info and info.get('segs'):
            return info
        info = self.spider.build_play(vid, self.port)
        with self.lock:
            self.plays[vid] = info
        return info

    def m3u8_for(self, vid):
        info = self.prepare(vid)
        return info['m3u8']

    def segment(self, vid, idx):
        key = (vid, idx)
        with self.seg_lock:
            hit = self.seg_cache.get(key)
        if hit is not None:
            return hit
        info = self.prepare(vid)
        segs = info.get('segs') or []
        if idx >= len(segs):
            raise ValueError('seg idx')
        try:
            data = self.spider.fetch_segment(segs[idx])
        except Exception:
            with self.lock:
                self.plays.pop(vid, None)
            info = self.prepare(vid)
            segs = info.get('segs') or []
            if idx >= len(segs):
                raise ValueError('seg idx')
            data = self.spider.fetch_segment(segs[idx])
        with self.seg_lock:
            if key not in self.seg_cache:
                self.seg_order.append(key)
                self.seg_cache[key] = data
                while len(self.seg_order) > self.seg_max:
                    old = self.seg_order.pop(0)
                    self.seg_cache.pop(old, None)
            else:
                data = self.seg_cache[key]
        return data


RELAY = _Relay()


class Spider(BaseSpider):
    def init(self, extend=''):
        self.host = ''
        self.host_ts = 0
        self.session = requests.Session()
        self.session.headers.update({'User-Agent': UA, 'Accept-Language': 'zh-CN,zh;q=0.9'})
        self.session.verify = False

    def getName(self):
        return '肉視頻v3'

    def _get_text(self, url, referer=None, params=None):
        h = {'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8'}
        if referer:
            h['Referer'] = referer
        r = self.session.get(url, headers=h, params=params, timeout=20)
        r.encoding = 'utf-8'
        return r.text

    def _get_bytes(self, url, referer=None):
        h = {'Accept': '*/*'}
        if referer:
            h['Referer'] = referer
        r = self.session.get(url, headers=h, timeout=30)
        return r.content

    def _norm_host(self, url):
        m = re.match(r'^(https?://[^/?#]+)', str(url or '').replace('&amp;', '&'))
        return m.group(1) if m else ''

    def _check_host(self, host):
        try:
            html = self._get_text(host + '/v', params={'order': 'createdAt', 'page': 1})
            return 'data-tsr-stream-part' in html and '"videos"' in html
        except Exception:
            return False

    def _resolve_host(self):
        if self.host and time.time() - self.host_ts < 3600:
            return self.host
        cand = []
        try:
            html = self._get_text(RELEASE_URL)
            sec = re.search(r'<h2[^>]*>\s*肉[視视][頻频][^<]*</h2>[\s\S]*?</section>', html, re.I)
            block = sec.group(0) if sec else html
            for m in re.finditer(r'<a[^>]+href="([^"]+)"[^>]*>\s*(永久地址|科學地址|科学地址)\s*</a>', block):
                h = self._norm_host(m.group(1))
                if h:
                    cand.append(h)
        except Exception:
            pass
        for h in FALLBACK_HOSTS:
            if h not in cand:
                cand.append(h)
        for h in cand:
            if self._check_host(h):
                self.host = h
                self.host_ts = time.time()
                return h
        if not self.host:
            self.host = cand[0] if cand else FALLBACK_HOSTS[0]
        return self.host

    def _page_data(self, path, params=None):
        host = self._resolve_host()
        return parse_tsr(self._get_text(host + path, host + '/', params))

    def _err_item(self, e):
        return {'vod_id': '', 'vod_name': '【ERR】%s: %s' % (type(e).__name__, e),
                'vod_pic': '', 'vod_remarks': 'cat-error', 'vod_content': ''}

    def _diag_item(self, msg):
        return {'vod_id': '', 'vod_name': '【DIAG】' + str(msg)[:150],
                'vod_pic': '', 'vod_remarks': 'diag', 'vod_content': ''}

    def _relay_probe(self, vid):
        if getattr(self, '_probe_done', False):
            return ''
        self._probe_done = True
        try:
            port = RELAY.ensure(self)
            r = requests.get('http://127.0.0.1:%d/health' % port, timeout=8)
            return 'OK :%d health=%d' % (port, r.status_code)
        except Exception as e:
            return 'FAIL %s: %s' % (type(e).__name__, e)

    def _video_item(self, v, prefix=''):
        vid = v.get('id')
        if not vid:
            return None
        name = v.get('nameZh') or v.get('name') or '未命名'
        res = 0
        for s in (v.get('sources') or []):
            try:
                res = max(res, int(s.get('resolution') or 0))
            except Exception:
                pass
        dur = int(v.get('duration') or 0)
        views = v.get('viewCount') or 0
        remark = ''
        if res:
            remark += str(res) + 'P · '
        if dur:
            remark += '%d:%02d · ' % (dur // 60, dur % 60)
        remark += str(views) + '次觀看'
        return {
            'vod_id': vid,
            'vod_name': (prefix + name) if prefix else name,
            'vod_pic': v.get('coverImageUrl') or '',
            'vod_remarks': remark,
        }

    def homeContent(self, filter=None):
        cats = [{'type_id': k, 'type_name': n} for k, n in TAGS]
        cats.append({'type_id': 'latest', 'type_name': '最新視頻'})
        filters = {}
        if filter is not None:
            for t in [c['type_id'] for c in cats]:
                filters[t] = [{'key': 'order', 'name': '排序', 'init': 'createdAt',
                               'value': [{'n': n, 'v': v} for n, v in ORDERS]}]
        return {'class': cats, 'filters': filters}

    def homeVideoContent(self):
        try:
            data = self._page_data('/home')
        except Exception:
            return {'list': []}
        out = []
        for title, key, tag in SECTIONS:
            for v in (data.get(key) or [])[:6]:
                it = self._video_item(v, '[' + title + ']')
                if it:
                    out.append(it)
        return {'list': out}

    def _order(self, filter, extend):
        order = 'createdAt'
        for src in (extend, filter):
            if isinstance(src, dict) and src.get('order'):
                order = str(src.get('order'))
            elif isinstance(src, str) and src in ('createdAt', 'viewCount', 'likeCount'):
                order = src
        return order

    def categoryContent(self, tid, pg, filter=None, extend=None):
        try:
            page = max(1, int(pg or 1))
        except Exception:
            page = 1
        order = self._order(filter, extend)
        tid = str(tid or '')
        tag = TAG_MAP.get(tid) or (tid if tid in TAG_NAMES else '')
        path = ('/t/' + tag) if tag else '/v'
        html = ''
        try:
            host = self._resolve_host()
            html = self._get_text(host + path, host + '/', {'order': order, 'page': page})
            data = parse_tsr(html)
        except Exception as e:
            return {'page': page, 'pagecount': page, 'limit': PAGE_SIZE,
                    'total': 0, 'list': [self._err_item(e)], 'hasMore': False}
        lst = []
        for v in (data.get('videos') or []):
            it = self._video_item(v)
            if it:
                lst.append(it)
        if not lst:
            t = re.search(r'<title[^>]*>([^<]{0,60})', html or '')
            return {'page': page, 'pagecount': page, 'limit': PAGE_SIZE, 'total': 0,
                    'list': [self._diag_item('%s tid=%s len=%d title=%s' % (path, tid, len(html or ''), t.group(1) if t else '?'))],
                    'hasMore': False}
        total = int(data.get('totalVideoNum') or len(lst))
        pagecount = int(data.get('totalPage') or max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE))
        return {'page': page, 'pagecount': pagecount, 'limit': PAGE_SIZE,
                'total': total, 'list': lst, 'hasMore': page < pagecount}

    def detailContent(self, ids):
        vid = str((ids or [''])[0])
        vid = vid.split('#')[0].split('$')[-1]
        try:
            data = self._page_data('/v/' + vid)
        except Exception:
            return {'list': []}
        v = data.get('video') or {}
        name = v.get('nameZh') or v.get('name') or vid
        tags = v.get('tagsZh') or v.get('tags') or []
        dur = int(v.get('duration') or 0)
        vod = {
            'vod_id': vid,
            'vod_name': name,
            'vod_pic': v.get('coverImageUrl') or '',
            'vod_remarks': '%d:%02d · %s次觀看' % (dur // 60, dur % 60, v.get('viewCount') or 0),
            'type_name': ' · '.join([str(t) for t in tags[:4]]),
            'vod_content': v.get('description') or name,
            'vod_year': str(v.get('createdAt') or '')[:4],
        }
        vod['vod_play_from'] = '肉視頻'
        vod['vod_play_url'] = '正片$' + vid
        vod['vod_content'] = (vod.get('vod_content') or '') + '\n\n[relay] ' + self._relay_probe(vid)
        return {'list': [vod]}

    def searchContent(self, key, quick, pg='1'):
        try:
            page = max(1, int(pg or 1))
        except Exception:
            page = 1
        try:
            data = self._page_data('/search', {'q': str(key or ''), 't': '', 'sort': '', 'page': page})
        except Exception as e:
            return {'page': page, 'pagecount': page, 'limit': PAGE_SIZE,
                    'total': 0, 'list': [self._err_item(e)], 'hasMore': False}
        lst = []
        for v in (data.get('videos') or []):
            it = self._video_item(v)
            if it:
                lst.append(it)
        total = int(data.get('totalVideoNum') or len(lst))
        pagecount = int(data.get('totalPage') or max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE))
        return {'page': page, 'pagecount': pagecount, 'limit': PAGE_SIZE,
                'total': total, 'list': lst, 'hasMore': page < pagecount}

    def build_play(self, vid, port):
        host = self._resolve_host()
        data = self._page_data('/v/' + vid)
        vu = parse_ev(data.get('ev'))
        if not vu:
            raise ValueError('no videoUrl')
        if not vu.startswith('http'):
            vu = host + (vu if vu.startswith('/') else '/' + vu)
        raw = self._get_bytes(vu, host + '/v/' + vid)
        m3u8 = decode_png(raw).decode('utf-8', 'ignore')
        if '#EXTM3U' not in m3u8:
            raise ValueError('not m3u8')
        segs = []
        lines = []
        for line in m3u8.splitlines():
            t = line.strip()
            if t and not t.startswith('#'):
                segs.append(t)
                lines.append('http://127.0.0.1:%d/s/%s/%d' % (port, vid, len(segs) - 1))
            else:
                lines.append(line)
        return {'m3u8': '\n'.join(lines), 'segs': segs}

    def fetch_segment(self, url):
        r = self.session.get(url, headers={'Accept': '*/*', 'Referer': self.host + '/'}, timeout=30)
        if r.status_code != 200 or not r.content:
            raise ValueError('seg http %d' % r.status_code)
        data = decode_png(r.content)
        if not data:
            raise ValueError('seg empty')
        return data

    def playerContent(self, flag, id, vipFlags):
        vid = str(id or '').split('#')[0]
        vid = vid.split('$')[-1].strip()
        try:
            port = RELAY.ensure(self)
        except Exception as e:
            return {'parse': 0, 'url': '', 'header': {}, 'msg': 'relay bind failed: %s' % e}
        try:
            RELAY.prepare(vid)
        except Exception as e:
            return {'parse': 0, 'url': '', 'playUrl': '', 'header': {}, 'msg': str(e)}
        u = 'http://127.0.0.1:%d/p/%s.m3u8' % (port, vid)
        return {'parse': 0, 'url': u, 'playUrl': u,
                'header': {'User-Agent': UA, 'Referer': self.host + '/'}}
