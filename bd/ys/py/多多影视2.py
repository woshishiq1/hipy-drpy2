# -*- coding: utf-8 -*-
"""多多影视（DDTV，https://duoduozhuiju.com/）UI9 Python 爬虫

主域名 MAIN_HOST 优先，失败冷却 60 秒后按序切 BACKUP_HOSTS 并自动回切；
维护线路显示「（维护中）」，恢复后自动去掉。可编辑 MAINTENANCE_LINES 增补。

UI9 配置：{"key": "ddtv_py", "name": "多多影视", "type": 3, "api": "./py/ddtv.py",
          "searchable": 1, "quickSearch": 1, "filterable": 0}
"""
import hashlib
import json
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request

try:
    import requests as _rq
    try:
        import urllib3
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
    except Exception:
        pass
    _SESS = _rq.Session()
except Exception:
    _SESS = None

try:
    from base.spider import Spider as BaseSpider
except Exception:
    class BaseSpider(object):
        pass

MAIN_HOST = 'https://323433ssdfd.top'
BACKUP_HOSTS = [
    'https://duoduosdf12223234334.top',
    'https://xds2435u23422342342u.top',
    'https://dduotv01.top',
]
HOSTS = [MAIN_HOST] + BACKUP_HOSTS
F = 'WF-2c064bc5b3400788f31b848849bc3a60f835423ba2dfe69d7ea93974c216e4f2'
SK = 'WEB-50a8e9c84a1dc05669a692ded99a2dac46527229e607a7be15db88dbc59059d1'
ID = 'com.web.player'
W = 'ddtvf65f3a83d8d9ad6f'
XC = '8f3d2a1c7b6e5d4c9a0b1f2e3d4c5b6a'
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126.0 Safari/537.36'
CATEGORIES = [{'type_id': '1', 'type_name': '电影'}, {'type_id': '2', 'type_name': '剧集'}, {'type_id': '3', 'type_name': '动漫'}, {'type_id': '4', 'type_name': '综艺'}]
DROP = {'CO4K'}
MAINTENANCE_LINES = {'PO蓝光', 'ZJ4K'}  # 线路显示名或 from 键，恢复后自动摘除
MAINT_SUFFIX = '（维护中）'
MAINT_RECHECK = 180
MAINT_FAIL_LIMIT = 2
MAINT_REASON = re.compile(r'(?i)(维护|停用|暂停|下线|关闭|不可用|无可用套餐|无套餐|稍后再试|maintenance|disabled|forbidden|http错误:\s*(40[34]|5\d\d))')
SITE_FROM = {'腾讯': 'qq', '奇艺': 'qiyi', '爱奇艺': 'qiyi', '优酷': 'youku', '芒果': 'mgtv', '芒果TV': 'mgtv', 'bilibili': 'bilibili', '哔哩哔哩': 'bilibili'}
CTX = ssl._create_unverified_context()


def _vint(n):
    out = b''
    while True:
        b = n & 0x7f
        n >>= 7
        if n:
            out += bytes([b | 0x80])
        else:
            return out + bytes([b])


def _pb(token, from_key, ts):
    sig = hashlib.sha256(('finger=%s&id=%s&nonce=%s&sk=%s&time=%s&v=1' % (F, ID, '0' * 32, SK, ts)).encode()).hexdigest().upper()
    return (b'\x0a' + _vint(len(token)) + token.encode()
            + b'\x12' + _vint(len(from_key)) + from_key.encode()
            + b'\x18' + _vint(ts)
            + b'\x22' + _vint(32) + b'0' * 32
            + b'\x2a' + _vint(64) + sig.encode()
            + b'\x32' + _vint(14) + ID.encode()
            + b'\x38\x01')


def _varint(data, i):
    v, s = 0, 0
    while True:
        x = data[i]
        i += 1
        v |= (x & 0x7f) << s
        if not x & 0x80:
            return v, i
        s += 7


def _parse_pb(data):
    i, fields = 0, {}
    while i < len(data):
        tag = data[i]
        i += 1
        f, w = tag >> 3, tag & 7
        if w == 0:
            fields[f], i = _varint(data, i)
        elif w == 2:
            ln, i = _varint(data, i)
            fields[f] = data[i:i + ln].decode('utf-8', 'replace')
            i += ln
        elif w == 5:
            i += 4
    return fields


class Spider(BaseSpider):
    def getName(self):
        return "多多影视"

    def init(self, extend=""):
        ua = UA
        if isinstance(extend, dict):
            ua = extend.get('ua') or UA
        elif isinstance(extend, str) and extend.strip().startswith('{'):
            try:
                ua = json.loads(extend).get('ua') or UA
            except Exception:
                pass
        self.ua = ua
        self.h = {'web-sign': W, 'X-Client': XC, 'User-Agent': ua}
        self._ok_host = None
        self._bad_nodes = {}
        self._url_cache = {}
        self._detail_cache = {}
        self._home_cache = (0, {})
        self._line_health = {}

    def _mark_ok(self, host):
        self._bad_nodes.pop(host, None)
        if host != MAIN_HOST:
            self._ok_host = host

    def _mark_fail(self, host):
        self._bad_nodes[host] = time.time() + 60

    def _host_order(self):
        now = time.time()
        alive = [h for h in HOSTS if self._bad_nodes.get(h, 0) < now]
        if not alive:
            self._bad_nodes.clear()
            return HOSTS[:]
        backups = [h for h in alive if h != MAIN_HOST]
        if self._ok_host in backups:
            backups.remove(self._ok_host)
            backups.insert(0, self._ok_host)
        return ([MAIN_HOST] if MAIN_HOST in alive else []) + backups

    def _req(self, url, data=None, headers=None, timeout=6):
        headers = headers or {}
        if _SESS is not None:
            fn = _SESS.post if data is not None else _SESS.get
            r = fn(url, data=data, headers=headers, timeout=timeout, verify=False)
            return r.status_code, (b'' if r.status_code >= 400 else r.content)
        req = urllib.request.Request(url, data=data, headers=headers)
        try:
            resp = urllib.request.urlopen(req, timeout=timeout, context=CTX)
        except urllib.error.HTTPError as e:
            return e.code, b''
        return getattr(resp, 'status', 200) or 200, resp.read()

    def _get(self, path, params=None):
        q = ''
        if params:
            q = '?' + '&'.join('%s=%s' % (k, urllib.parse.quote(str(v))) for k, v in params.items())
        for _ in range(2):
            for host in self._host_order():
                try:
                    code, raw = self._req(host + path + q, headers=self.h)
                    if code == 200:
                        j = json.loads(raw)
                        if j.get('code') == 200:
                            self._mark_ok(host)
                            return j
                    self._mark_fail(host)
                except Exception:
                    self._mark_fail(host)
            time.sleep(0.3)
        return {}

    def _decode_ex(self, token, from_key):
        # 不做播放前预校验，避免触发壳子「加载慢自动换线」
        h = dict(self.h, **{'Content-Type': 'application/x-protobuf', 'Accept': 'application/x-protobuf'})
        body = _pb(str(token), str(from_key), int(time.time() * 1000))
        err = ''
        for host in self._host_order():
            try:
                code, raw = self._req(host + '/api.php/web/decode/url', data=body, headers=h, timeout=4)
                if code == 200:
                    fields = _parse_pb(raw)
                    if fields.get(1) == 1 and fields.get(3):
                        self._mark_ok(host)
                        return fields[3], ''
                    # 节点正常响应但线路不可用：只记线路故障，不拉黑域名
                    return '', str(fields.get(2) or '解码失败')
                err = 'HTTP %s' % code
            except Exception as e:
                err = str(e)
            self._mark_fail(host)
        return '', err

    @staticmethod
    def _line_key(line):
        return '%s|%s|%s' % (line['from'], line['show'], 'ext' if line['ext'] else '')

    def _is_maint(self, line):
        st = self._line_health.get(self._line_key(line))
        if st and st['fails'] == 0:
            return False
        return bool(st and st['maint']) or line['show'] in MAINTENANCE_LINES or line['from'] in MAINTENANCE_LINES

    def _set_line_result(self, line, url, reason=''):
        key = self._line_key(line)
        if url:
            self._line_health[key] = {'fails': 0, 'maint': False, 'ts': time.time()}
            return
        st = self._line_health.get(key) or {'fails': 0, 'maint': False, 'ts': 0}
        st['fails'] += 1
        st['ts'] = time.time()
        st['maint'] = st['maint'] or bool(MAINT_REASON.search(str(reason))) or st['fails'] >= MAINT_FAIL_LIMIT
        self._line_health[key] = st

    def _check_maint(self, line):
        if not self._is_maint(line) or not line.get('eps'):
            return
        st = self._line_health.get(self._line_key(line))
        if st and time.time() - st['ts'] < MAINT_RECHECK:
            return
        ep = line['eps'][0]
        url, reason = self._probe_url(ep['token']) if line['ext'] else self._decode_ex(ep['token'], line['from'])
        self._set_line_result(line, url, reason)

    def _probe_url(self, url):
        try:
            code, _ = self._req(url, headers={'User-Agent': self.ua, 'Range': 'bytes=0-0'}, timeout=3)
            return (url, '') if code in (200, 206) else ('', 'HTTP %s' % code)
        except Exception as e:
            return '', str(e)

    def _find_line(self, flag):
        show = str(flag or '').replace(MAINT_SUFFIX, '').strip()
        for _, _, lines in list(self._detail_cache.values()):
            for line in lines:
                if line['show'] == show or line['from'] == show:
                    return line
        return None

    @staticmethod
    def _video_item(item):
        return {
            'vod_id': item.get('vod_id', ''),
            'vod_name': item.get('vod_name', ''),
            'vod_pic': item.get('vod_pic', ''),
            'vod_remarks': item.get('vod_remarks', '')
        }

    def isVideoFormat(self, url):
        return bool(re.search(r"(?i)\.(m3u8|mp4|mkv|ts|flv)(\?|$)", str(url)))

    def manualVideoCheck(self):
        return False

    def _home(self):
        ts, data = self._home_cache
        if data and time.time() - ts < 120:
            return data
        data = self._get('/api.php/web/index/home').get('data') or {}
        self._home_cache = (time.time(), data)
        return data

    def homeContent(self, filter):
        cats, vids = [], []
        for c in self._home().get('categories') or []:
            cats.append({'type_id': str(c.get('type_id')), 'type_name': c.get('type_name')})
            vids.extend(self._video_item(v) for v in c.get('videos') or [])
        return {'class': cats or CATEGORIES, 'list': vids}

    def homeVideoContent(self):
        return {'list': [self._video_item(v) for c in self._home().get('categories') or [] for v in c.get('videos') or []]}

    def categoryContent(self, tid, pg, filter, extend):
        name = next((c['type_name'] for c in CATEGORIES if c['type_id'] == str(tid)), '电影')
        j = self._get('/api.php/web/filter/vod', {'type_name': name, 'page': pg, 'sort': 'time'})
        return {'list': [self._video_item(v) for v in j.get('data') or []], 'page': pg, 'pagecount': 9999, 'limit': 18, 'total': 9999}

    def _parse_lines(self, j):
        v = (j.get('data') or [{}])[0]
        players = {p.get('from'): p for p in j.get('vodplayer') or []}
        froms = str(v.get('vod_play_from') or '').split('$$$')
        urls = str(v.get('vod_play_url') or '').split('$$$')
        lines = []
        for i, fkey in enumerate(froms):
            fkey = fkey.strip()
            if not fkey or i >= len(urls) or fkey.upper() in DROP:
                continue
            eps = []
            for seg in str(urls[i] or '').split('#'):
                parts = seg.split('$')
                if len(parts) >= 2 and parts[0].strip() and parts[1].strip():
                    eps.append({'name': parts[0].strip(), 'token': parts[1].strip()})
            if eps:
                lines.append({'from': fkey, 'show': str(players.get(fkey, {}).get('show') or fkey), 'eps': eps, 'ext': False})
        return lines

    def _ext_lines(self, vid, vod_name):
        data = self._get('/api.php/web/internal/search_aggregate', {'vod_id': vid}).get('data') or []
        if not data:
            data = self._get('/api.php/web/internal/search_aggregate', {'name': vod_name}).get('data') or []
        lines = []
        for x in data:
            sn = str(x.get('site_name') or '')
            eps = []
            for group in str(x.get('vod_play_url') or '').split('$$$'):
                for seg in group.split('#'):
                    parts = seg.split('$')
                    nm = (parts[0] if len(parts) >= 2 else '').strip()
                    u = (parts[1] if len(parts) >= 2 else parts[0]).strip()
                    if nm and u:
                        eps.append({'name': nm, 'token': u})
            if not eps:
                continue
            if sn.startswith('站外'):
                name = sn.replace('站外-', '', 1)
                lines.append({'from': name, 'show': name, 'eps': eps, 'ext': True})
                continue
            toks = [e['token'] for e in eps]
            if all('_' in t and not t.startswith('http') for t in toks):
                fk = toks[0].split('_', 1)[0]
            elif sn in SITE_FROM and all(t.startswith('http') for t in toks):
                fk = SITE_FROM[sn]
            else:
                continue
            lines.append({'from': fk, 'show': sn, 'eps': eps, 'ext': False})
        return lines

    @staticmethod
    def _tier(line):
        key = (line['show'] + ' ' + line['from']).upper()
        if '4K' in key or 'H.265' in key or 'HEVC' in key:
            return 0
        if 'PO' in key or 'PAN1' in key:
            return 1
        return 2 if not line['ext'] else 3

    def detailContent(self, ids):
        vid = str(ids[0])
        cached = self._detail_cache.get(vid)
        if cached and time.time() - cached[0] < 600:
            v, lines = cached[1], cached[2]
        else:
            j = self._get('/api.php/web/vod/get_detail', {'vod_id': vid})
            d = (j.get('data') or [{}])[0]
            lines = self._parse_lines(j)
            try:
                lines += self._ext_lines(vid, str(d.get('vod_name') or ''))
            except Exception:
                pass
            lines.sort(key=self._tier)
            v = {k: d.get(k) for k in ('vod_id', 'vod_name', 'vod_pic', 'type_name', 'vod_year', 'vod_area', 'vod_remarks', 'vod_actor', 'vod_director', 'vod_content')}
            self._detail_cache[vid] = (time.time(), v, lines)
            if len(self._detail_cache) > 50:
                self._detail_cache.clear()
        shows = []
        for l in lines:
            self._check_maint(l)
            shows.append(l['show'] + (MAINT_SUFFIX if self._is_maint(l) else ''))
        v['vod_play_from'] = '$$$'.join(shows)
        v['vod_play_url'] = '$$$'.join('#'.join('%s$%s' % (e['name'], e['token'] if l['ext'] else e['token'] + '|' + l['from']) for e in l['eps']) for l in lines)
        return {'list': [v]}

    def searchContent(self, key, quick, pg=1):
        j = self._get('/api.php/web/search/index', {'wd': key, 'page': pg, 'limit': 15})
        vids = [self._video_item(v) for v in j.get('data') or []]
        return {'list': vids, 'page': int(pg or 1), 'pagecount': 1, 'limit': 15, 'total': len(vids)}

    def playerContent(self, flag, id, vipFlags):
        id = str(id)
        line = self._find_line(flag)
        if id.startswith('http') and '|' not in id:
            if line:
                st = self._line_health.get(self._line_key(line))
                if not (st and time.time() - st['ts'] < MAINT_RECHECK):
                    self._set_line_result(line, *self._probe_url(id))
            return {'parse': 0, 'url': id}
        if '|' in id:
            token, _, from_key = id.rpartition('|')
            cached = self._url_cache.get(token)
            if cached and time.time() - cached[0] < 120:
                if line:
                    self._set_line_result(line, cached[1])
                return {'parse': 0, 'url': cached[1]}
            u, reason = self._decode_ex(token, from_key)
            if line:
                self._set_line_result(line, u, reason)
            if u:
                self._url_cache[token] = (time.time(), u)
                if len(self._url_cache) > 300:
                    self._url_cache.clear()
                return {'parse': 0, 'url': u}
        return {}
