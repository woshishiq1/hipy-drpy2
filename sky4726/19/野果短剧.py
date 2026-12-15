# -*- coding: utf-8 -*-
import re
import sys
import json
import time
from base64 import b64encode, b64decode
from urllib.parse import quote, unquote

try:
    import requests
except Exception:
    requests = None
import urllib.request

try:
    import urllib3
    urllib3.disable_warnings()
except Exception:
    pass
try:
    from Crypto.Cipher import AES as _AES
except Exception:
    try:
        from Cryptodome.Cipher import AES as _AES
    except Exception:
        _AES = None
try:
    from lxml import etree
except Exception:
    etree = None


# ---- 纯 Python AES-128-CBC（壳里没有加密库时用） ----
_AES_SBOX = bytes.fromhex(
    "637c777bf26b6fc53001672bfed7ab76ca82c97dfa5947f0add4a2af9ca472c0"
    "b7fd9326363ff7cc34a5e5f171d8311504c723c31896059a071280e2eb27b275"
    "09832c1a1b6e5aa0523bd6b329e32f8453d100ed20fcb15b6acbbe394a4c58cf"
    "d0efaafb434d338545f9027f503c9fa851a3408f929d38f5bcb6da2110fff3d2"
    "cd0c13ec5f974417c4a77e3d645d197360814fdc222a908846eeb814de5e0bdb"
    "e0323a0a4906245cc2d3ac629195e479e7c8376d8dd54ea96c56f4ea657aae08"
    "ba78252e1ca6b4c6e8dd741f4bbd8b8a703eb5664803f60e613557b986c11d9e"
    "e1f8981169d98e949b1e87e9ce5528df8ca1890dbfe6426841992d0fb054bb16")
_AES_ISBOX = bytes.fromhex(
    "52096ad53036a538bf40a39e81f3d7fb7ce339829b2fff87348e4344c4dee9cb"
    "547b9432a6c2233dee4c950b42fac34e082ea16628d924b2765ba2496d8bd125"
    "72f8f66486689816d4a45ccc5d65b6926c704850fdedb9da5e154657a78d9d84"
    "90d8ab008cbcd30af7e45805b8b34506d02c1e8fca3f0f02c1afbd0301138a6b"
    "3a9111414f67dcea97f2cfcef0b4e67396ac7422e7ad3585e2f937e81c75df6e"
    "47f11a711d29c5896fb7620eaa18be1bfc563e4bc6d279209adbc0fe78cd5af4"
    "1fdda8338807c731b11210592780ec5f60517fa919b54a0d2de57a9f93c99cef"
    "a0e03b4dae2af5b0c8ebbb3c83539961172b047eba77d626e169146355210c7d")
_AES_MULS = {}


def _aes_gmul(a, b):
    p = 0
    for _ in range(8):
        if b & 1:
            p ^= a
        hi = a & 0x80
        a = (a << 1) & 0xFF
        if hi:
            a ^= 0x1B
        b >>= 1
    return p & 0xFF


def _aes_tables():
    if _AES_MULS:
        return _AES_MULS
    for m in (9, 11, 13, 14):
        _AES_MULS[m] = bytes(_aes_gmul(i, m) for i in range(256))
    return _AES_MULS


def _aes_expand(key):
    w = [list(key[i:i + 4]) for i in range(0, 16, 4)]
    rcon = 1
    for i in range(4, 44):
        t = list(w[i - 1])
        if i % 4 == 0:
            t = t[1:] + t[:1]
            t = [_AES_SBOX[b] for b in t]
            t[0] ^= rcon
            rcon = _aes_gmul(rcon, 2)
        w.append([w[i - 4][j] ^ t[j] for j in range(4)])
    return [bytes(sum(w[4 * r:4 * r + 4], [])) for r in range(11)]


def _aes_dec_block(blk, rk, m9, m11, m13, m14):
    s = (int.from_bytes(blk, "big") ^ int.from_bytes(rk[10], "big")).to_bytes(16, "big")
    for r in range(9, 0, -1):
        s = bytes((s[0], s[13], s[10], s[7], s[4], s[1], s[14], s[11],
                   s[8], s[5], s[2], s[15], s[12], s[9], s[6], s[3])).translate(_AES_ISBOX)
        s = (int.from_bytes(s, "big") ^ int.from_bytes(rk[r], "big")).to_bytes(16, "big")
        o = bytearray(16)
        for c in (0, 4, 8, 12):
            a0 = s[c]; a1 = s[c + 1]; a2 = s[c + 2]; a3 = s[c + 3]
            o[c] = m14[a0] ^ m11[a1] ^ m13[a2] ^ m9[a3]
            o[c + 1] = m9[a0] ^ m14[a1] ^ m11[a2] ^ m13[a3]
            o[c + 2] = m13[a0] ^ m9[a1] ^ m14[a2] ^ m11[a3]
            o[c + 3] = m11[a0] ^ m13[a1] ^ m9[a2] ^ m14[a3]
        s = bytes(o)
    s = bytes((s[0], s[13], s[10], s[7], s[4], s[1], s[14], s[11],
               s[8], s[5], s[2], s[15], s[12], s[9], s[6], s[3])).translate(_AES_ISBOX)
    return (int.from_bytes(s, "big") ^ int.from_bytes(rk[0], "big")).to_bytes(16, "big")


def _aes_cbc_decrypt(data, key, iv):
    tb = _aes_tables()
    rk = _aes_expand(key)
    n = len(data) - len(data) % 16
    out = bytearray(n)
    prev = iv
    m9, m11, m13, m14 = tb[9], tb[11], tb[13], tb[14]
    for i in range(0, n, 16):
        blk = data[i:i + 16]
        dec = _aes_dec_block(blk, rk, m9, m11, m13, m14)
        out[i:i + 16] = (int.from_bytes(dec, "big") ^ int.from_bytes(prev, "big")).to_bytes(16, "big")
        prev = blk
    return bytes(out)


class Spider:
    """野果短剧五壳通用独立 Spider"""

    _TIMEOUT = 20

    def __init__(self):
        self.host = "https://ygdj99.xyz"
        self.ua = ("Mozilla/5.0 (Linux; Android 13; Pixel 7) "
                   "AppleWebKit/537.36 (KHTML, like Gecko) "
                   "Chrome/120.0.0.0 Mobile Safari/537.36")
        self.pics_direct = False
        self._proxy_url = ""
        self._session = None
        self._recommend_cache = None
        self._img_cache = dict()
        # 分类映射：type_id -> 站内 explore 路径段
        self._cate_map = {
            "all": "0",
            "7": "7",
            "8": "8",
            "9": "9",
            "10": "10",
            "11": "11",
            "47": "47",
            "50": "50",
            "54": "54",
        }
        # 榜单映射
        self._rank_map = {
            "RANK0": "/rank/drama",
            "RANK1": "/rank/drama/week",
            "RANK2": "/rank/drama/month",
        }
        # 时间上新映射
        self._time_map = {
            "TIME1": "0-0-0-1-0",
            "TIME2": "0-0-0-2-0",
            "TIME3": "0-0-0-3-0",
            "TIME4": "0-0-0-4-0",
        }

    def getName(self):
        return "🔞野果短剧"

    def getDependence(self):
        return []

    def init(self, extend=""):
        if isinstance(extend, str) and extend.strip().startswith("{"):
            try:
                extend = json.loads(extend)
            except Exception:
                extend = dict()
        if not isinstance(extend, dict):
            extend = dict()
        if extend.get("host"):
            self.host = str(extend["host"]).rstrip("/")
        ext = json.dumps(extend, ensure_ascii=False) if extend else str(extend)
        self.pics_direct = "direct=1" in ext
        self._build_cates()

    def _build_cates(self):
        """一级分类 + 筛选（对应 JSON 中的 class_name / area / sort / year）"""
        self.categories = [
            
           {"type_id": "0", "type_name": "全部短剧"},
            {"type_id": "7", "type_name": "野果原创"},
            {"type_id": "8", "type_name": "真人短剧"},
            {"type_id": "9", "type_name": "魔改漫剧"},
            {"type_id": "10", "type_name": "网红改编"},
            {"type_id": "11", "type_name": "PMV裸舞"},
            {"type_id": "47", "type_name": "成人综艺"},
            {"type_id": "50", "type_name": "精品里番"},
            {"type_id": "54", "type_name": "3D同人"},
            {"type_id": "RANK0", "type_name": "热播总榜"},
            {"type_id": "RANK1", "type_name": "人气周榜"},
            {"type_id": "RANK2", "type_name": "人气月榜"},
            {"type_id": "TIME1", "type_name": "近7天上新"},
            {"type_id": "TIME2", "type_name": "近14天上新"},
            {"type_id": "TIME3", "type_name": "近30天上新"},
            {"type_id": "TIME4", "type_name": "近90天上新"},
        ]
        # 筛选：主题(area) + 设定背景(year) + 排序(sort)
        area_vals = [
            {"n": "全部", "v": "0"},
            {"n": "禁忌伦理", "v": "23"},
            {"n": "职场反差", "v": "24"},
            {"n": "改造调教", "v": "25"},
            {"n": "出轨绿帽", "v": "26"},
            {"n": "高H剧情", "v": "27"},
            {"n": "后宫多人", "v": "28"},
            {"n": "逆袭系统", "v": "29"},
        ]
        year_vals = [
            {"n": "全部", "v": "0"},
            {"n": "校园", "v": "39"},
            {"n": "都市", "v": "40"},
            {"n": "年代", "v": "41"},
            {"n": "古代", "v": "43"},
            {"n": "玄幻", "v": "44"},
            {"n": "末世", "v": "45"},
            {"n": "灵异", "v": "46"},
        ]
        sort_vals = [
            {"n": "全部", "v": "0"},
            {"n": "最新", "v": "1"},
            {"n": "最热", "v": "2"},
        ]
        # 对非 HOME/非RANK/非TIME 的分类注入筛选
        self.filters = dict()
        for c in self.categories:
            tid = c["type_id"]
            if tid in ("HOME",) or tid.startswith("RANK") or tid.startswith("TIME"):
                continue
            self.filters[tid] = [
                {"key": "fyarea", "name": "主题", "value": area_vals},
                {"key": "fyyear", "name": "背景", "value": year_vals},
                {"key": "fysort", "name": "排序", "value": sort_vals},
            ]

    # ------------------------------------------------------------------
    # HTTP 层（与 hg 一致）
    # ------------------------------------------------------------------
    def _headers(self, referer=None):
        return {
            "User-Agent": self.ua,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7",
            "Accept-Language": "zh-CN,zh;q=0.9,en-US;q=0.8,en;q=0.7",
            "Cache-Control": "no-cache",
            "Pragma": "no-cache",
            "Sec-Fetch-Dest": "document",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "same-origin",
            "Sec-Fetch-User": "?1",
            "Upgrade-Insecure-Requests": "1",
            "Referer": (referer or self.host) + "/",
        }

    def _session_obj(self):
        if self._session is not None:
            return self._session
        if requests is None:
            return None
        try:
            s = requests.Session()
            s.verify = False
            s.headers.update(self._headers())
            self._session = s
            return s
        except Exception:
            return None

    def _ensure_str(self, data):
        if isinstance(data, str):
            return data
        if data is None:
            return ""
        if isinstance(data, bytes):
            if len(data) >= 2 and data[:2] == b"\x1f\x8b":
                import gzip
                try:
                    data = gzip.decompress(data)
                except Exception:
                    pass
            for bom, enc in ((b"\xff\xfe\x00\x00", "utf-32"), (b"\x00\x00\xfe\xff", "utf-32"),
                             (b"\xff\xfe", "utf-16"), (b"\xfe\xff", "utf-16")):
                if data[:len(bom)] == bom:
                    try:
                        return data.decode(enc)
                    except Exception:
                        break
            try:
                return data.decode("utf-8")
            except UnicodeDecodeError:
                return data.decode("gbk", errors="ignore")
        return str(data)

    def _get(self, url, referer=None, asjson=False, raw=False):
        fail = dict() if asjson else (b"" if raw else "")
        if not url:
            return fail
        headers = self._headers(referer)
        sess = self._session_obj()
        if sess is not None:
            for _ in range(3):
                try:
                    r = sess.get(url, headers=headers, timeout=self._TIMEOUT)
                    if asjson:
                        try:
                            return r.json()
                        except Exception:
                            return dict()
                    if raw:
                        return r.content
                    return self._ensure_str(r.content)
                except Exception:
                    time.sleep(1)
            return fail
        if requests is not None:
            for _ in range(3):
                try:
                    r = requests.get(url, headers=headers, timeout=self._TIMEOUT, verify=False)
                    if asjson:
                        try:
                            return r.json()
                        except Exception:
                            return dict()
                    if raw:
                        return r.content
                    return self._ensure_str(r.content)
                except Exception:
                    time.sleep(1)
            return fail
        import gzip
        for _ in range(3):
            try:
                req = urllib.request.Request(url, headers=headers)
                resp = urllib.request.urlopen(req, timeout=self._TIMEOUT)
                data = resp.read()
                if asjson:
                    try:
                        return json.loads(self._ensure_str(data))
                    except Exception:
                        return dict()
                if raw:
                    return data
                return self._ensure_str(data)
            except Exception:
                time.sleep(1)
        return fail

    def _get_bin(self, url):
        return self._get(url, raw=True)

    def _fix(self, u):
        if not u:
            return ""
        if u.startswith("//"):
            return "https:" + u
        if u.startswith("/"):
            return self.host + u
        return u

    def _img_src(self, u):
        """剔除 CDN 防盗链查询参数"""
        u = self._fix(u or "")
        if u.startswith("http") and "?" in u:
            u = re.sub(r"\?.*", "", u)
        return u

    # ------------------------------------------------------------------
    # 图片代理 + AES 解密（野果全站封面为 AES-128-CBC 加密图）
    # ------------------------------------------------------------------
    def getProxyUrl(self, local=True):
        if self._proxy_url:
            return self._proxy_url
        try:
            from com.github.catvod import Proxy as _CatProxy
            return str(_CatProxy.getUrl(local)) + "?do=py"
        except Exception:
            pass
        return "http://127.0.0.1:9978/proxy?do=py"

    def _proxy_pic(self, u):
        u = self._img_src(u)
        if not u:
            return ""
        if self.pics_direct:
            return u
        enc = quote(b64encode(u.encode("utf-8")).decode("utf-8"), safe="")
        return self.getProxyUrl() + "&url=" + enc + "&type=img"

    def _decrypt_img(self, raw):
        """封面字节：本身是图片就直接用，否则 AES-128-CBC 解一次"""
        if not raw:
            return raw
        if (raw[:2] == b"\xff\xd8" or raw[:8] == b"\x89PNG\r\n\x1a\n"
                or (raw[:4] == b"RIFF" and raw[8:12] == b"WEBP")
                or raw[:6] in (b"GIF87a", b"GIF89a")):
            return raw
        if len(raw) < 64 or len(raw) % 16 != 0:
            return raw
        # 野果站点 JS 端解密用的 key/iv（与 hg 同规则，站方前端硬编码）
        key = b'f5d965df75336270'
        iv = b'97b60394abc2fbe1'
        pt = None
        if _AES is not None:
            try:
                pt = _AES.new(key, _AES.MODE_CBC, iv).decrypt(raw)
            except Exception:
                pt = None
        if pt is None:
            try:
                pt = _aes_cbc_decrypt(raw, key, iv)
            except Exception:
                return raw
        if not (pt[:2] == b"\xff\xd8" or pt[:8] == b"\x89PNG\r\n\x1a\n"
                or pt[:4] == b"RIFF" or pt[:6] in (b"GIF87a", b"GIF89a")):
            return raw
        pad = pt[-1]
        if 0 < pad <= 16 and pt[-pad:] == bytes([pad]) * pad:
            pt = pt[:-pad]
        if pt[:2] == b"\xff\xd8":
            i = pt.rfind(b"\xff\xd9")
            if i >= 0:
                pt = pt[:i + 2]
        elif pt[:8] == b"\x89PNG\r\n\x1a\n":
            i = pt.rfind(b"IEND")
            if i >= 0:
                pt = pt[:i + 8]
        return pt

    def _img_ct(self, data):
        if data[:8] == b"\x89PNG\r\n\x1a\n":
            return "image/png"
        if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            return "image/webp"
        if data[:6] in (b"GIF87a", b"GIF89a"):
            return "image/gif"
        return "image/jpeg"

    # ------------------------------------------------------------------
    # HTML 解析（野果站 SSR 直出，<article> 卡片）
    # ------------------------------------------------------------------
    def _strip(self, s):
        s = re.sub(r"<[^>]+>", "", str(s or ""))
        s = s.replace("&nbsp;", " ")
        return re.sub(r"\s+", " ", s).strip()

    def _parse_cards(self, html):
        """解析 <article> 卡片列表，对应 JSON 里 cards() 的正则逻辑"""
        out = []
        if not html:
            return out
        if not isinstance(html, str):
            html = self._ensure_str(html)
        arts = re.findall(r"<article[\s\S]*?</article>", html)
        seen = set()
        for a in arts:
            m = re.search(r'href="/drama/detail/(\d+)"', a)
            if not m or m.group(1) in seen:
                continue
            seen.add(m.group(1))
            vid = m.group(1)
            im = re.search(r'data-src="([^"]+)"', a)
            tm = re.search(r"<h3[^>]*>([\s\S]*?)</h3>", a)
            title = self._strip(tm.group(1)) if tm else ""
            if not title:
                am = re.search(r'alt="([^"]*)"', a)
                title = am.group(1) if am else ""
            if not title:
                continue
            rm = re.search(r'([\d.]+[Ww万]?播放|[\d.]+[Ww万]?人追剧)', a)
            remark = rm.group(1) if rm else ""
            pic = im.group(1) if im else ""
            out.append({
                "vod_id": vid,
                "vod_name": title,
                "vod_pic": self._proxy_pic(pic),
                "vod_remarks": ("皇帝影院 · " + remark) if remark else "皇帝影院",
            })
        return out

    def _parse_home_heroes(self, html):
        """首页 swiper 热播榜"""
        out = []
        first_h2 = html.find("<h2")
        head = html[:first_h2] if first_h2 > 0 else html
        chunks = head.split("swiper-slide")
        seen = set()
        for ck in chunks[1:]:
            im3 = re.search(r'href="/drama/detail/(\d+)"', ck)
            if not im3 or im3.group(1) in seen:
                continue
            dm = re.search(r'data-src="([^"]+)"', ck)
            am2 = re.search(r'alt="([^"]*)"', ck)
            if not dm or not am2:
                continue
            seen.add(im3.group(1))
            out.append({
                "vod_id": im3.group(1),
                "vod_name": am2.group(1),
                "vod_pic": self._proxy_pic(dm.group(1)),
                "vod_remarks": "皇帝影院 · 热播榜",
            })
        return out

    # ------------------------------------------------------------------
    # 分类数据装配
    # ------------------------------------------------------------------
    def _explore_url(self, tid, area, year, sort, page):
        """拼探索页地址：/explore/drama/{cate}-{area}-{year}-0-{sort}[/page/N]"""
        cate = self._cate_map.get(tid, "0")
        f = "%s-%s-%s-0-%s" % (cate, area, year, sort)
        suffix = ("/page/%d" % page) if page > 1 else ""
        return "%s/explore/drama/%s%s" % (self.host, f, suffix)

    def _rank_url(self, tid, page):
        path = self._rank_map.get(tid, "/rank/drama")
        suffix = ("/page/%d" % page) if page > 1 else ""
        return self.host + path + suffix

    def _time_url(self, tid, page):
        f = self._time_map.get(tid, "0-0-0-1-0")
        suffix = ("/page/%d" % page) if page > 1 else ""
        return "%s/explore/drama/%s%s" % (self.host, f, suffix)

    def _ensure_cates(self):
        if not getattr(self, "categories", None):
            self._build_cates()
        if not getattr(self, "filters", None):
            self.filters = dict()

    def homeContent(self, filter=None):
        self._ensure_cates()
        return {"class": self.categories, "filters": self.filters}

    def homeVideoContent(self):
        if self._recommend_cache:
            return {"list": self._recommend_cache}
        html = self._get(self.host + "/")
        heroes = self._parse_home_heroes(html) if html else []
        if not heroes:
            heroes = self._parse_cards(html)
        if heroes:
            self._recommend_cache = heroes
        return {"list": heroes}

    def categoryContent(self, tid, pg=1, filter=None, extend=None):
        pg = max(int(pg or 1), 1)
        tid = str(tid or "").strip()
        per = 20

        def _as_dict(x):
            if isinstance(x, dict):
                return x
            if isinstance(x, str) and x.strip().startswith("{"):
                try:
                    v = json.loads(x)
                    return v if isinstance(v, dict) else dict()
                except Exception:
                    return dict()
            return dict()

        ext = _as_dict(extend)
        flt = _as_dict(filter)
        opts = dict()
        for src in (ext, flt, _as_dict(ext.get("filters")), _as_dict(flt.get("filters"))):
            for k, v in src.items():
                if v not in (None, "") and k not in opts:
                    opts[k] = v

        def _opt(key, default="0"):
            v = opts.get(key)
            if v not in (None, ""):
                return str(v).strip()
            return default

        # 首页推荐
        if tid == "HOME":
            if pg == 1:
                return {"list": self.homeVideoContent().get("list", []),
                        "page": 1, "pagecount": 1, "limit": per, "total": per}
            return {"list": [], "page": pg, "pagecount": 1, "limit": per, "total": 0}

        # 排行榜
        if tid in self._rank_map:
            html = self._get(self._rank_url(tid, pg))
            cards = self._parse_cards(html)
            return {"list": cards, "page": pg,
                    "pagecount": (pg if not cards else max(pg, pg + 1 if len(cards) >= per else pg)),
                    "limit": per, "total": len(cards) * pg}

        # 时间上新
        if tid in self._time_map:
            html = self._get(self._time_url(tid, pg))
            cards = self._parse_cards(html)
            pagecount = pg if not cards else (pg + 1 if len(cards) >= per else pg)
            return {"list": cards, "page": pg, "pagecount": pagecount,
                    "limit": per, "total": len(cards) * pg}

        # 普通分类（含筛选）
        area = _opt("fyarea", "0")
        year = _opt("fyyear", "0")
        sort = _opt("fysort", "0")
        html = self._get(self._explore_url(tid, area, year, sort, pg))
        cards = self._parse_cards(html)
        pagecount = pg if not cards else (pg + 1 if len(cards) >= per else pg)
        return {"list": cards, "page": pg, "pagecount": pagecount,
                "limit": per, "total": len(cards) * pg}

    # ------------------------------------------------------------------
    # 详情
    # ------------------------------------------------------------------
    def detailContent(self, ids, second="1"):
        if isinstance(ids, (list, tuple)):
            vid = str(ids[0]) if ids else ""
        else:
            vid = str(ids or "")
        vid = vid.strip()
        if not vid:
            return {"list": []}
        url = "%s/drama/detail/%s" % (self.host, vid)
        html = self._get(url)
        if not html:
            return {"list": []}

        # 标题
        tm = re.search(r"<h1[^>]*>([\s\S]*?)</h1>", html)
        title = self._strip(tm.group(1)) if tm else ""

        # 海报
        pm = re.search(r'property="og:image" content="([^"]+)"', html)
        poster = pm.group(1) if pm else ""
        if not poster:
            im2 = re.search(r'data-src="([^"]+)"', html)
            poster = im2.group(1) if im2 else ""

        # 状态
        sm = re.search(r'(已更新至\d+集|全\d+集|连载中|已完结)', html)
        status = sm.group(1) if sm else ""

        # 标签
        tags = []
        for tg in re.findall(r'/tag/[^"]*"[^>]*>([^<]+)<', html):
            tv = self._strip(tg)
            if tv and tv not in tags:
                tags.append(tv)

        # 简介
        inm = re.search(r'<p class="intro-clamp[^"]*"[^>]*>([\s\S]*?)</p>', html)
        intro = self._strip(inm.group(1)) if inm else ""

        # 集数
        eps = []
        seen_ep = set()
        for em in re.finditer(r'href="/drama/video/(\d+)(?:/ep-(\d+))?"', html):
            if em.group(1) != vid:
                continue
            n = int(em.group(2)) if em.group(2) else 1
            if n not in seen_ep:
                seen_ep.add(n)
                eps.append(n)
        eps.sort()

        if not eps:
            eps = [1]

        # 拼选集（格式：第N集$vid@ep）
        segs = ["第%d集$%s@%d" % (n, vid, n) for n in eps]

        # 头部信息行
        hd = "皇帝影院"
        if status:
            hd += " · " + status
        if tags:
            hd += " · " + " ".join(tags[:5])

        info = {
            "vod_id": vid,
            "vod_name": title or "详情",
            "vod_pic": self._proxy_pic(poster),
            "vod_content": intro,
            "vod_remarks": status,
            "vod_class": ",".join(tags) if tags else "",
            "vod_play_from": "野果短剧",
            "vod_play_url": "#".join(segs),
        }
        return {"list": [info]}

    # ------------------------------------------------------------------
    # 搜索
    # ------------------------------------------------------------------
    def searchContent(self, key, quick=False, pg="1"):
        result = {"list": [], "page": 1, "pagecount": 1, "limit": 20, "total": 0}
        try:
            page = max(int(pg or 1), 1)
            kw = str(key or "").strip()
            if not kw:
                return result
            url = "%s/search/drama/%s/page/%d" % (self.host, quote(kw), page)
            html = self._get(url)
            cards = self._parse_cards(html)
            result["list"] = cards
            result["page"] = page
            result["pagecount"] = page if not cards else page + 1
            result["total"] = len(cards) * page
        except Exception:
            pass
        return result

    def searchContentPage(self, key, quick=False, pg="1", size="20"):
        return self.searchContent(key, quick, pg)

    # ------------------------------------------------------------------
    # 播放：调站方 /api/play_url?id=&ep= 换带 auth_key 的 m3u8
    # ------------------------------------------------------------------
    def playerContent(self, flag, id, vipFlags=None):
        header = self._headers()
        header["Accept"] = "*/*"
        result = {"parse": 0, "jx": 0, "playUrl": "", "url": "", "header": header,
                  "format": "application/x-mpegURL"}
        if not id:
            return result
        raw = str(id).strip()

        # detailContent 输出格式："第N集$vid@ep"
        target = raw
        ep = 1
        if "$" in raw:
            _, _, target = raw.partition("$")
        if "@" in target:
            target, _, eps = target.partition("@")
            try:
                ep = max(int(eps), 1)
            except Exception:
                ep = 1
        target = target.strip()

        # 已是直链
        if target.startswith("http"):
            if ".mp4" in target.lower():
                result["format"] = "video/mp4"
            result["url"] = target
            return result

        if not target.isdigit():
            result["parse"] = 1
            result["url"] = "%s/drama/video/%s/" % (self.host, target)
            return result

        # 调站方接口换直链
        api = "%s/api/play_url?id=%s&ep=%d" % (self.host, target, ep)
        data = self._get(api, referer=self.host, asjson=True)
        play_url = ""
        if isinstance(data, dict) and data.get("code") == 0:
            d = data.get("data")
            if isinstance(d, dict):
                play_url = d.get("url") or ""
            elif isinstance(d, str):
                play_url = d
        if play_url:
            # 拼接 Referer（与 JSON playUrl 中 withRef 逻辑一致）
            video_page = "%s/drama/video/%s%s" % (self.host, target, ("/ep-%d" % ep) if ep > 1 else "")
            header["Referer"] = video_page
            if ".mp4" in play_url.lower():
                result["format"] = "video/mp4"
            result["url"] = play_url
            result["header"] = header
            return result

        # 失败回落到页面解析（让壳去嗅探）
        result["parse"] = 1
        result["url"] = "%s/drama/video/%s%s" % (self.host, target, ("/ep-%d" % ep) if ep > 1 else "")
        return result

    # ------------------------------------------------------------------
    # 代理 / 工具方法（与 hg 一致）
    # ------------------------------------------------------------------
    def proxy(self, param=None):
        result = self.localProxy(param)
        if isinstance(result, (list, tuple)) and len(result) >= 4:
            return [result[0], result[1], result[2]]
        return result

    def localProxy(self, param):
        if isinstance(param, str):
            try:
                param = json.loads(param)
            except Exception:
                param = dict()
        if not isinstance(param, dict):
            param = dict()
        else:
            param = dict(param)

        def _one(v):
            if isinstance(v, (list, tuple)):
                return v[0] if v else ""
            return v
        try:
            kind = _one(param.get("type") or param.get("action") or "")
            kind = str(kind or "").strip().lower()
            if kind not in ("img",):
                kind = "img"
            if kind == "img":
                raw = _one(param.get("url", "")) or ""
                if raw:
                    url = b64decode(unquote(str(raw)).encode("utf-8")).decode("utf-8")
                    url = self._img_src(url)
                    if url:
                        cached = self._img_cache.get(url)
                        if cached:
                            return [200, cached[0], cached[1], {"Access-Control-Allow-Origin": "*"}]
                        raw2 = self._get_bin(url)
                        if raw2:
                            data = self._decrypt_img(raw2)
                            ct = self._img_ct(data)
                            if len(self._img_cache) > 150:
                                self._img_cache.clear()
                            self._img_cache[url] = (ct, data)
                            return [200, ct, data, {"Access-Control-Allow-Origin": "*"}]
        except Exception:
            pass
        return [404, "text/plain", "Not Found", dict()]

    def isVideoFormat(self, url):
        u = (url or "").lower()
        return ".m3u8" in u or ".mp4" in u or ".flv" in u or ".ts" in u or ".m4v" in u

    def manualVideoCheck(self):
        return False

    def action(self, action):
        return dict()

    def destroy(self):
        return None

