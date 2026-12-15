"""
@header({
  searchable: 1,
  filterable: 1,
  quickSearch: 1,
  title: 'spider_花都影视',
  lang: 'hipy',
})
"""

# -*- coding: utf-8 -*-
import gzip
import html as _html
import json
import re
import sys
import urllib.request
from base64 import b64decode
from urllib.parse import quote, unquote

try:
    from base.spider import Spider as BaseSpider
except Exception:
    class BaseSpider(object):
        pass

SITE_NAME = "花都影视"
MIRRORS = ("https://rb.huaduys.org", "https://huaduys.vip", "https://www.huaduys.vip")
UA = ("Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0.0.0 Mobile Safari/537.36")
TIMEOUT = 15
PAGE_SIZE = 40
CLASSES = ({"type_id": "0", "type_name": "最新"},
           {"type_id": "guochan", "type_name": "国产"},
           {"type_id": "oumei", "type_name": "欧美"},
           {"type_id": "dongman", "type_name": "动漫"},
           {"type_id": "zhongwenzimu", "type_name": "中文字幕"},
           {"type_id": "wuzimu", "type_name": "无字幕"})
FIELDS = ('演员', '分类', '导演', '地区', '语言', '年份', '日期', '时长', '简介', '剧情')
THUMB = '<a class="stui-vodlist__thumb'
ABS_RE = re.compile(r'^(?:https?|rtmp|rtsp)://')
ESC_RE = re.compile(r'%[0-9A-Fa-f]{2}')
CARD_RE = re.compile(r'href="/voddetail(\d+)\.html"[^>]*title="([^"]*)"')
ANY_CARD_RE = re.compile(r'<a[^>]+href="[^"]*?/voddetail(\d+)\.html"[^>]*title="([^"]*)"', re.S)
PIC_RE = re.compile(r'data-original="([^"]+)"')
SRC_RE = re.compile(r'src="(https?://[^"]+)"')
NOTE_RE = re.compile(r'<span class="pic-text[^"]*">([^<]*)</span>')
DUR_RE = re.compile(r'>(\d{1,2}:\d{2}(?::\d{2})?)<')
PAGE_RE = re.compile(r'/vodshow/[^"]*?-(\d+)-{3}\.html')
PLAY_LINK_RE = re.compile(r'/vodplay/(\d+)-(\d+)-(\d+)\.html')
PDATA_RES = (re.compile(r'player_data\s*=\s*(\{[\s\S]*?\})\s*<[\/]script>'),
             re.compile(r'player_(?:data|aaaa|json)\s*=\s*(\{[\s\S]{5,8000}?\})\s*[;\n<]'))
URL_IN_JS = re.compile(r'"(?:url|playUrl|play_url|link|video|src)"\s*:\s*"([^"]{6,600})"')
IFRAME_RE = re.compile(r'<iframe[^>]+src=["\']([^"\']+)["\']', re.I)
SRC_TAG_RE = re.compile(r'<(?:source|video)[^>]+src=["\']([^"\']+)["\']', re.I)
RAW_URL_RE = re.compile(r'(https?://[^\s"\'<>\\]+?\.(?:m3u8|mp4)[^\s"\'<>\\]*)')
NAME_RES = (
    re.compile(r'<title>\s*《([^》]{1,200})》'),
    re.compile(r'名称[：:]\s*(?:</[^>]+>\s*)*(?:<[^>]+>\s*)*([^<\n]{1,300})'),
    re.compile(r'<h1[^>]*>\s*([^<]{1,300})\s*</h1>'),
    re.compile(r'<meta[^>]+property=["\']og:title["\'][^>]+content=["\']([^"\']{2,200})', re.I),
    re.compile(r'<meta[^>]+name=["\']keywords["\'][^>]+content=["\']([^,"\']{2,120})', re.I),
)
SITE_SUFFIX_RE = re.compile(r'([-_|/]\s*(?:花都影视|花都资源)[^《》]*)$')
SUBNAME_RE = re.compile(r'标题[：:]\s*(?:</[^>]+>\s*)*(?:<[^>]+>\s*)*([^<\n]{1,300})')
TEXT_RE = re.compile(r'/vodsearch/[^"]*"[^>]*>\s*([^<]{1,40}?)\s*</a>')
INTRO_RE = re.compile(r'class="[^"]*(?:introduction|intro|desc|plot|summary)[^"]*"[^>]*>'
                      r'([\s\S]{1,4000}?)</(?:div|p|span)>', re.I)
META_RE = re.compile(r'(导演|地区|语言|年份|片长|更新)[：:]\s*(?:</[^>]+>\s*)*([^<\n]{1,120})')
DATE_RE = re.compile(r'日期[：:][\s\S]{0,60}?(\d{4}[-/年]\d{1,2}[-/月]\d{1,2})')
LEN_RE = re.compile(r'时长[：:][\s\S]{0,60}?(\d{1,3}\s*(?:分钟|小时)|\d{1,2}:\d{2}(?::\d{2})?)')


def _clean(s):
    s = re.sub(r'<[^>]+>', ' ', str(s or ''))
    return re.sub(r'\s+', ' ', _html.unescape(_html.unescape(s))).strip()


def _b64d(s):
    s = re.sub(r'[^A-Za-z0-9+/=]', '', str(s or ''))
    if not s:
        return ''
    try:
        return b64decode(s + '=' * (-len(s) % 4)).decode('latin-1')
    except Exception:
        return ''


def _jsesc(s):
    s = str(s or '')
    s = re.sub(r'%u([0-9a-fA-F]{4})', lambda m: chr(int(m.group(1), 16)), s)
    s = re.sub(r'%([0-9a-fA-F]{2})', lambda m: chr(int(m.group(1), 16)), s)
    return s


def _int(v, d=1):
    try:
        return max(1, int(v or d))
    except (TypeError, ValueError):
        return d


def _page(pg, pc=1, vods=None, more=False):
    return {"page": pg, "pagecount": pc, "limit": PAGE_SIZE, "total": 0,
            "list": vods or [], "hasMore": more}


class Spider(BaseSpider):

    def __init__(self):
        self.host = MIRRORS[0]
        self._name = {}

    def getName(self):
        return SITE_NAME

    def init(self, extend=""):
        if isinstance(extend, str) and extend.startswith("http"):
            self.host = extend.strip().rstrip("/")
        for h in (self.host,) + MIRRORS:
            try:
                if 'voddetail' in self._raw(h + "/"):
                    self.host = h
                    break
            except Exception:
                continue
        return ""

    def _hosts(self):
        return (self.host,) + tuple(h for h in MIRRORS if h != self.host)

    @staticmethod
    def _score(t):
        head = (t or '')[:6000]
        return sum(1 for c in head if '\u4e00' <= c <= '\u9fff') - head.count('\ufffd') * 20

    @classmethod
    def _decode(cls, body):
        best, bs = '', -1
        for enc in ('utf-8', 'gb18030', 'big5'):
            try:
                t = body.decode(enc)
            except (UnicodeDecodeError, LookupError):
                try:
                    t = body.decode(enc, 'ignore')
                except Exception:
                    continue
            s = cls._score(t)
            if s > bs:
                best, bs = t, s
            if s > 0 and '\ufffd' not in t[:3000]:
                break
        return best or body.decode('utf-8', 'ignore')

    def _raw(self, url):
        req = urllib.request.Request(url, headers={
            "User-Agent": UA, "Referer": self.host + "/",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9"})
        resp = urllib.request.urlopen(req, timeout=TIMEOUT)
        body = resp.read()
        if body[:2] == b'\x1f\x8b':
            try:
                body = gzip.decompress(body)
            except Exception:
                pass
        m = re.search(r'charset=["\']?([\w\-]+)', resp.headers.get('Content-Type') or '', re.I)
        if m:
            try:
                t = body.decode(m.group(1))
                if self._score(t) >= 0:
                    return t
            except Exception:
                pass
        return self._decode(body)

    def _get(self, path):
        for h in self._hosts():
            try:
                txt = self._raw(path if path.startswith("http") else h + path)
                if txt and len(txt) > 200:
                    self.host = h
                    return txt
            except Exception:
                continue
        return ""

    @staticmethod
    def _pdec(s):
        s = str(s or '')
        try:
            t = unquote(s, encoding='utf-8', errors='replace')
        except Exception:
            t = s
        if '%' in t:
            t = re.sub(r'%u([0-9a-fA-F]{4})', lambda m: chr(int(m.group(1), 16)), t)
            t = re.sub(r'%([0-9a-fA-F]{2})', lambda m: chr(int(m.group(1), 16)), t)
        return t

    @staticmethod
    def _url_like(u):
        u = str(u or '').strip()
        if not u or ESC_RE.search(u[:60]):
            return False
        return bool(ABS_RE.match(u)) or (u.startswith('/') and u.endswith(('.m3u8', '.mp4')))

    @classmethod
    def _candidates(cls, raw):
        out = []

        def add(x):
            x = str(x or '').strip()
            if x and x not in out:
                out.append(x)

        add(raw)
        add(cls._pdec(raw))
        cur = str(raw or '')
        for _ in range(2):
            dec = None
            for alt in (None, b'-_'):
                try:
                    dec = b64decode(cur + '=' * (-len(cur) % 4), altchars=alt).decode('utf-8', 'ignore')
                    break
                except Exception:
                    continue
            if not dec or dec == cur:
                break
            cur = dec
            add(cur)
            add(cls._pdec(cur))
            if any(cls._url_like(x) for x in out[-2:]):
                break
        return out

    def _fix_url(self, u):
        u = re.sub(r'\s+', '', str(u or '')).replace('\\/', '/')
        if u.startswith('//'):
            return 'https:' + u
        return self.host + u if u.startswith('/') else u

    def _from_obj(self, obj):
        if isinstance(obj, list):
            for it in obj:
                u = self._from_obj(it)
                if u:
                    return u
            return ''
        if not isinstance(obj, dict):
            return ''
        for key in ('url', 'playUrl', 'play_url', 'link', 'video', 'src', 'url_next'):
            raw = obj.get(key)
            if not raw:
                continue
            tail = ''
            for c in self._candidates(str(raw)):
                u = self._fix_url(c)
                if not self._url_like(u):
                    continue
                if ABS_RE.match(u):
                    return u
                tail = tail or u
            if tail:
                return tail
        return ''

    def _extract_play(self, html):
        html = html or ''
        u = self._play_by_rule(html)
        if u:
            return u
        for rx in PDATA_RES:
            for m in rx.finditer(html):
                try:
                    obj = json.loads(m.group(1).replace('\\/', '/'))
                except Exception:
                    continue
                u = self._from_obj(obj)
                if u:
                    return u
        for m in URL_IN_JS.finditer(html):
            for c in self._candidates(m.group(1)):
                u = self._fix_url(c)
                if self._url_like(u):
                    return u
        for rx in (SRC_TAG_RE, IFRAME_RE):
            m = rx.search(html)
            if m:
                u = self._fix_url(m.group(1))
                if self._url_like(u):
                    return u
        m = RAW_URL_RE.search(html)
        return self._fix_url(m.group(1)) if m else ''

    def _play_by_rule(self, html):
        m = PDATA_RES[0].search(html or '')
        if not m:
            return ''
        try:
            obj = json.loads(m.group(1).replace('\\/', '/'))
        except Exception:
            return ''
        if not isinstance(obj, dict) or not obj.get('url'):
            return ''
        u = str(obj['url'])
        if not u.startswith('http'):
            dec = _b64d(u)
            if dec:
                real = self._pdec(dec)
                if real.startswith('http'):
                    u = real
                else:
                    real2 = self._pdec(_jsesc(dec))
                    if real2.startswith('http'):
                        u = real2
        u = re.sub(r'\s+', '', u)
        mm = re.search(r'https?://[^\s"\'<>]+\.m3u8[^\s"\'<>]*', u)
        if mm:
            u = mm[0]
        return u if re.match(r'^https?://[^/]+/', u) else ''

    def _pick_m3u8(self, url):
        if not url or '.m3u8' not in url:
            return url
        try:
            txt = self._raw(url)
        except Exception:
            return url
        if not txt.startswith('#EXTM3U') or '#EXTINF' in txt:
            return url
        m = re.search(r'(?m)^(?!#)([^\r\n]+\.m3u8[^\r\n]*)', txt)
        if not m:
            return url
        sub = re.sub(r'\s+', '', m.group(1))
        if not sub:
            return url
        return sub if sub.startswith('http') else url[:url.rfind('/') + 1] + sub

    def _vod(self, vid, name, pic='', note=''):
        name = _clean(name)
        if vid and name:
            self._name[str(vid)] = name
        return {"vod_id": str(vid), "vod_name": name,
                "vod_pic": pic, "vod_remarks": _clean(note)}

    def _list(self, html):
        out, seen = [], set()
        src = html or ''
        if THUMB in src:
            for blk in src.split(THUMB)[1:]:
                blk = blk[:900]
                m = CARD_RE.search(blk)
                if not m:
                    continue
                vid, title = m.group(1), m.group(2)
                if vid in seen or not _clean(title):
                    continue
                pm = PIC_RE.search(blk) or SRC_RE.search(blk)
                if not pm:
                    continue
                nm = NOTE_RE.search(blk)
                seen.add(vid)
                out.append(self._vod(vid, title, pm.group(1), nm.group(1) if nm else ''))
            if out:
                return out
        for m in ANY_CARD_RE.finditer(src):
            vid, title = m.group(1), m.group(2)
            if vid in seen:
                continue
            blk = src[m.start():m.start() + 900]
            pm = PIC_RE.search(blk) or SRC_RE.search(blk)
            if not pm:
                continue
            dm = DUR_RE.search(blk)
            seen.add(vid)
            out.append(self._vod(vid, title, pm.group(1), dm.group(1) if dm else ''))
        return out

    @staticmethod
    def _seg(html, start, ends):
        i = html.find(start)
        if i < 0:
            return ''
        i += len(start)
        j = len(html)
        for kw in ends:
            k = html.find(kw, i)
            if 0 <= k < j:
                j = k
        return html[i:j]

    @staticmethod
    def _links(seg):
        return [x for x in dict.fromkeys(_clean(t) for t in TEXT_RE.findall(seg or '')) if x]

    @staticmethod
    def _pages(html, pg):
        try:
            return max(int(pg), max(int(n) for n in PAGE_RE.findall(html or '')))
        except (ValueError, TypeError):
            return int(pg) + 1

    def homeContent(self, filter=False):
        try:
            return {"class": list(CLASSES), "filters": {c["type_id"]: [] for c in CLASSES},
                    "list": self.homeVideoContent().get("list", [])}
        except Exception:
            return {"class": list(CLASSES), "filters": {}, "list": []}

    def homeVideoContent(self):
        try:
            return {"list": self._list(self._get("/"))}
        except Exception:
            return {"list": []}

    def categoryContent(self, tid, pg, filter=False, extend=None):
        pg = _int(pg)
        try:
            tid = str(tid or '')
            cat = "" if tid in ("", "0", "latest") else tid
            if cat:
                path = "/vodshow/%s--------%s---.html" % (cat, pg if pg > 1 else "")
            else:
                path = "/" if pg <= 1 else "/vodshow/--------%d---.html" % pg
            html = self._get(path)
            if not html:
                return _page(pg)
            vods = self._list(html)
            pc = self._pages(html, pg)
            r = _page(pg, pc, vods, bool(vods) and pg < pc)
            r["total"] = pc * PAGE_SIZE if pc > pg else (pg - 1) * PAGE_SIZE + len(vods)
            return r
        except Exception:
            return _page(pg)

    def detailContent(self, ids):
        try:
            vid = str((ids[0] if isinstance(ids, (list, tuple)) else ids) or '').strip()
            m = re.search(r'(\d{3,})', vid)
            vid = m.group(1) if m else vid
            if not vid:
                return {"list": []}
            html = self._get("/voddetail%s.html" % vid)
            if not html:
                return {"list": []}
            hz = _html.unescape(html)

            name = ""
            for rx in NAME_RES:
                m = rx.search(hz)
                if m:
                    c = SITE_SUFFIX_RE.sub('', _clean(m.group(1))).strip()
                    if c and c not in (SITE_NAME, '花都资源', '影片'):
                        name = c
                        break
            name = name or self._name.get(vid, "")

            m = PIC_RE.search(html)
            pic = m.group(1) if m else ""
            m = SUBNAME_RE.search(hz)
            subname = _clean(m.group(1)) if m else ""
            m = DATE_RE.search(hz)
            date = m.group(1) if m else ""
            m = LEN_RE.search(hz)
            length = m.group(1) if m else ""

            tags = self._links(self._seg(hz, '类别', FIELDS))[:20]
            actors = self._links(self._seg(hz, '演员', FIELDS[1:]))[:12]
            cat = self._links(self._seg(hz, '分类', FIELDS[2:]))[:6]
            if not tags:
                tags = [x for x in self._links(hz) if x not in actors and x != name][:20]

            meta = {}
            for k, v in META_RE.findall(hz):
                v = _clean(v)
                if v and k not in meta:
                    meta[k] = v

            desc = ''
            m = INTRO_RE.search(hz)
            if m:
                desc = _clean(m.group(1))
            if not desc:
                desc = _clean(self._seg(hz, '简介', ['猜你喜欢', '相关推荐', '评论', '下载', '播放列表']))[:800]
            if not desc:
                for kw in ('剧情简介', '内容简介', '剧情介绍'):
                    d = _clean(self._seg(hz, kw, ['猜你喜欢', '相关推荐', '评论']))
                    if d:
                        desc = d[:800]
                        break

            blocks = ["%s%s" % (lb, val) for lb, val in
                      (("标题：", subname), ("类别：", " / ".join(tags)), ("演员：", " / ".join(actors)),
                       ("分类：", " / ".join(cat)),
                       ("", "  ".join(x for x in (meta.get('地区'), meta.get('语言'),
                                                  meta.get('年份'), date, length) if x)),
                       ("简介：", desc)) if val]
            return {"list": [{
                "vod_id": vid,
                "vod_name": name or ("影片 %s" % vid),
                "vod_pic": pic,
                "vod_year": meta.get('年份') or (date or "")[:4],
                "vod_remarks": ' · '.join(x for x in (length, date, meta.get('更新')) if x),
                "vod_actor": " / ".join(actors),
                "vod_director": meta.get('导演', ''),
                "vod_area": meta.get('地区', ''),
                "vod_tag": ",".join(tags),
                "vod_content": "\n".join(blocks) or (name or ""),
                "vod_play_from": SITE_NAME,
                "vod_play_url": "正片$%s" % vid,
            }]}
        except Exception:
            return {"list": []}

    def searchContent(self, key, quick=False, pg="1"):
        pg = _int(pg)
        try:
            kw = str(key or '').strip()
            if not kw:
                return {"list": [], "page": pg, "pagecount": pg}
            q = quote(kw)
            path = ("/vodsearch/%s----------%d---.html" % (q, pg) if pg > 1
                    else "/vodsearch/%s-------------.html" % q)
            html = self._get(path)
            if not html:
                return {"list": [], "page": pg, "pagecount": pg}
            vods = self._list(html)
            return {"list": vods, "page": pg, "pagecount": self._pages(html, pg),
                    "hasMore": bool(vods)}
        except Exception:
            return {"list": [], "page": pg, "pagecount": pg}

    def playerContent(self, flag, id, vipFlags=None):
        try:
            raw = str(id or '').strip()
            if raw.startswith("正片$"):
                raw = raw.split("$", 1)[1]
            url = ''
            if ABS_RE.match(raw):
                url = raw
            else:
                m = re.search(r'(\d{3,})', raw)
                if m:
                    vid = m.group(1)
                    hh = self._get("/vodplay/%s-1-1.html" % vid)
                    if not hh or 'player_data' not in hh:
                        pl = PLAY_LINK_RE.search(self._get("/voddetail%s.html" % vid) or '')
                        if pl:
                            hh = self._get("/vodplay/%s-%s-%s.html" % pl.groups())
                    url = (self._extract_play(hh)
                           or self._extract_play(self._get("/voddetail%s.html" % vid)))
            if url:
                url = re.sub(r'\s+', '', self._pick_m3u8(url))
            return {"parse": 0, "playUrl": url or raw, "url": url or raw,
                    "header": {"User-Agent": UA, "Referer": self.host + "/"}}
        except Exception:
            return {"parse": 0, "playUrl": str(id or ""), "url": str(id or ""), "header": {}}


if __name__ == "__main__":
    sp = Spider()
    sp.init()
    a = sys.argv[1:]
    c = a[0] if a else "home"
    arg = a[1] if len(a) > 1 else ""
    print("入口:", sp.host)
    if c == "home":
        h = sp.homeContent(True)
        print("分类: %d | 推荐: %d" % (len(h["class"]), len(h["list"])))
        for v in h["list"][:5]:
            print("   %-10s %s" % (v["vod_id"], v["vod_name"][:34]))
    elif c == "cat":
        r = sp.categoryContent(arg or "oumei", a[2] if len(a) > 2 else "1")
        print("条数=%d pagecount=%s hasMore=%s" % (len(r["list"]), r["pagecount"], r["hasMore"]))
        for v in r["list"][:5]:
            print("   %-10s %s" % (v["vod_id"], v["vod_name"][:34]))
    elif c == "search":
        r = sp.searchContent(arg or "MarcDorcel")
        print("命中: %d" % len(r["list"]))
        for v in r["list"][:5]:
            print("   %-10s %s" % (v["vod_id"], v["vod_name"][:34]))
    elif c == "detail":
        print(json.dumps((sp.detailContent([arg or "31717"])["list"] or [{}])[0],
                         ensure_ascii=False, indent=1)[:900])
    elif c == "play":
        print("播放地址:", sp.playerContent("", arg or "31717").get("playUrl"))
    elif c == "dump":
        v = arg or "31717"
        for tag, p in (("play", "/vodplay/%s-1-1.html" % v), ("detail", "/voddetail%s.html" % v)):
            try:
                open("/sdcard/%s_%s.html" % (tag, v), "w", encoding="utf-8").write(sp._get(p))
                print("已导出 /sdcard/%s_%s.html" % (tag, v))
            except Exception as e:
                print("%s 导出失败: %s" % (tag, e))
