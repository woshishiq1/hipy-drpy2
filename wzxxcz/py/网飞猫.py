# coding=utf-8
"""
网飞猫 www.ncat21.com | TVBox Python 爬虫 
====================================================================
架构: 双通道
  A. APP API 通道 (KKYS 体系, 与网站 APP 同源同数据):
     - 网关 cache=vcache.qvfic.com / logic=vlogic.qvfic.com
     - 匿名登录 /user/anonymous -> userId/x-token
     - 分类+筛选+翻页 /vod/channel/list.capi (21条/页, next 游标, 筛选实时)
     - 详情 /v2/vod/detail.capi (简介/演员/导演/副标题/线路与网站同源)
     - 换线路剧集 /v2/vod/episodes.capi -> playUrls 真实 m3u8
     - 搜索 /vod/search/query (total 实时总数, next 游标)
     - 签名: msg=method|path|params|ts|extra| -> HmacSHA1(key='a1id2db7ced05pwnc323gezxyb')
       params=合并参数键名字典序+原样值(无URL编码); extra含 st=2
     - 响应 AES-256-CBC 解密 (key/iv 见 _RESP_KEY/_RESP_IV)
  B. PC SSR 通道 (www.ncat21.com, cdndefend PoW 盾自动解盾):
     - 筛选选项实时同步 (filter-row 7段路由反解, 600s 缓存)
     - 详情页线路顺序/剧集与网站 DOM 完全一致 (source-item + episode-list)
     - 影片总数实时: next 游标倍增+二分探测真实页数 (缓存 600s)
关键:
  - 数量实时: 分类总数由游标页数现算(缓存600s), 搜索 total 直接用网站实时值, 零写死
  - 线路播放顺序 = 网站 DOM 顺序 (SSR source-item), 副标题=网站同源 bottomLabel
  - 播放: playUrls 直链 m3u8 (与网站 APP 端完全一致, 网站能播我们无条件能播)
  - 简介添加指定前缀
"""
import re
import sys
import json
import time
import random
import string
import hashlib
import hmac as _hmac
import urllib.parse

sys.path.append('..')

try:
    from base.spider import Spider
except ImportError:
    import requests as _rq
    try:
        import urllib3
        urllib3.disable_warnings()
    except Exception:
        pass

    class _BaseSpider:
        def __init__(self):
            self._session = None

        @property
        def _sess(self):
            if self._session is None:
                self._session = _rq.Session()
                self._session.verify = False
                adapter = _rq.adapters.HTTPAdapter(
                    pool_connections=10, pool_maxsize=10, max_retries=0)
                self._session.mount('https://', adapter)
                self._session.mount('http://', adapter)
            return self._session

        def fetch(self, url, headers=None, **kw):
            timeout = kw.pop('timeout', 15)
            r = self._sess.get(url, headers=headers, timeout=timeout, **kw)
            r.encoding = 'utf-8'
            return r

        def log(self, *a, **kw):
            try:
                print("[ncat]", *a)
            except Exception:
                pass

    Spider = _BaseSpider


# ===================== 常量 =====================
HOST = "https://www.ncat21.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")

INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"

# ---- APP API (KKYS) ----
CACHE_GW = "https://vcache.qvfic.com"     # detail/episodes/channel-list
LOGIC_GW = "https://vlogic.qvfic.com"     # anonymous/search
APP_ID = "ncat"
APP_VER = "2.5.32"
CHANNEL_ID = "c200000"
SIGN_KEY = b"a1id2db7ced05pwnc323gezxyb"          # APP 端 HmacSHA1 密钥
_RESP_KEY = b"ayt5wy5afwmwrpb19k9s3psx3dymyd0n"   # 响应 AES-256-CBC
_RESP_IV = b"b3t069ijy7pirw0j"
PC_GW = "https://vajax.wxin31.com"                # PC 备用网关
_API_GWS = [CACHE_GW, LOGIC_GW, PC_GW]

# ---- 服务器时间校准 (电视盒子时钟常不准, 签名 ts 以服务器 Date 头为准) ----
_TS_OFF = {"ms": 0}


def _now_ms():
    return int(time.time() * 1000) + _TS_OFF["ms"]


def _sync_ts(r):
    """从响应 Date 头校准本地时钟偏差"""
    try:
        from email.utils import parsedate_to_datetime
        srv = parsedate_to_datetime(r.headers.get("Date")).timestamp() * 1000
        _TS_OFF["ms"] = int(srv - time.time() * 1000)
    except Exception:
        pass


# ---- 纯 Python AES-256-CBC 解密 (零第三方依赖, 真机缺 pycryptodome 时兜底) ----
_AES_TLS = {}


def _gf_mul(a, b):
    r = 0
    for _ in range(8):
        if b & 1:
            r ^= a
        hi = a & 0x80
        a = (a << 1) & 0xFF
        if hi:
            a ^= 0x1B
        b >>= 1
    return r


def _aes_tables():
    t = _AES_TLS
    if "sbox" in t:
        return t
    inv = [0] * 256
    for a in range(1, 256):
        for b in range(1, 256):
            if _gf_mul(a, b) == 1:
                inv[a] = b
                break
    sbox = [0] * 256
    for a in range(256):
        b = inv[a]
        s = b
        for _ in range(4):
            b = ((b << 1) | (b >> 7)) & 0xFF
            s ^= b
        sbox[a] = s ^ 0x63
    isbox = [0] * 256
    for i, v in enumerate(sbox):
        isbox[v] = i
    pm = {c: [_gf_mul(c, x) for x in range(256)] for c in (0x0E, 0x0B, 0x0D, 0x09)}
    t["sbox"], t["isbox"], t["pm"] = sbox, isbox, pm
    return t


def _aes256_key_expansion(key):
    sbox = _aes_tables()["sbox"]
    w = [list(key[4 * i:4 * i + 4]) for i in range(8)]
    rcon = 1
    for i in range(8, 60):
        tmp = list(w[i - 1])
        if i % 8 == 0:
            tmp = tmp[1:] + tmp[:1]
            tmp = [sbox[x] for x in tmp]
            tmp[0] ^= rcon
            rcon = _gf_mul(rcon, 2)
        elif i % 8 == 4:
            tmp = [sbox[x] for x in tmp]
        w.append([w[i - 8][j] ^ tmp[j] for j in range(4)])
    return w


def _aes_dec_block(w, block):
    isbox = _aes_tables()["isbox"]
    pm = _aes_tables()["pm"]
    p14, p11, p13, p09 = pm[0x0E], pm[0x0B], pm[0x0D], pm[0x09]
    s = list(block)

    def add_rk(rd):
        for i in range(16):
            s[i] ^= w[4 * rd + i // 4][i % 4]

    add_rk(14)
    for rd in range(13, 0, -1):
        for r in range(1, 4):  # InvShiftRows
            row = [s[r + 4 * c] for c in range(4)]
            row = row[4 - r:] + row[:4 - r]
            for c in range(4):
                s[r + 4 * c] = row[c]
        for i in range(16):    # InvSubBytes
            s[i] = isbox[s[i]]
        add_rk(rd)
        for c in range(4):     # InvMixColumns
            a = s[4 * c:4 * c + 4]
            s[4 * c + 0] = p14[a[0]] ^ p11[a[1]] ^ p13[a[2]] ^ p09[a[3]]
            s[4 * c + 1] = p09[a[0]] ^ p14[a[1]] ^ p11[a[2]] ^ p13[a[3]]
            s[4 * c + 2] = p13[a[0]] ^ p09[a[1]] ^ p14[a[2]] ^ p11[a[3]]
            s[4 * c + 3] = p11[a[0]] ^ p13[a[1]] ^ p09[a[2]] ^ p14[a[3]]
    for r in range(1, 4):
        row = [s[r + 4 * c] for c in range(4)]
        row = row[4 - r:] + row[:4 - r]
        for c in range(4):
            s[r + 4 * c] = row[c]
    for i in range(16):
        s[i] = isbox[s[i]]
    add_rk(0)
    return bytes(s)


def _aes_cbc_decrypt(key, iv, data):
    if not data or len(data) % 16:
        return None
    if _AES_TLS.get("wk_key") != key:
        _AES_TLS["wk"] = _aes256_key_expansion(key)
        _AES_TLS["wk_key"] = key
    w = _AES_TLS["wk"]
    prev = iv
    out = bytearray()
    for i in range(0, len(data), 16):
        blk = data[i:i + 16]
        dec = _aes_dec_block(w, blk)
        out.extend(bytes(dec[j] ^ prev[j] for j in range(16)))
        prev = blk
    return bytes(out)


def _req(method, url, headers, body=None, timeout=15):
    """HTTP 请求: 优先 requests, 缺库时用标准库 urllib 兜底"""
    data = body if isinstance(body, (bytes, type(None))) else body.encode()
    try:
        import requests as _rq2
        if method == "get":
            return _rq2.get(url, headers=headers, data=data,
                            verify=False, timeout=timeout)
        return _rq2.post(url, headers=headers, data=data,
                         verify=False, timeout=timeout)
    except ImportError:
        pass
    import urllib.request as _ur
    import ssl as _ssl
    ctx = _ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = _ssl.CERT_NONE
    req = _ur.Request(url, data=data, headers=headers, method=method.upper())
    resp = _ur.urlopen(req, timeout=timeout, context=ctx)

    class _R:
        content = resp.read()
        status_code = getattr(resp, "status", 200)
        headers = resp.headers
    return _R()

# ---- 资源图 CDN (imageGroup=vod1) ----
_PIC_CDNS = ["https://vsres.qbhxzmv.cn", "https://vsres.jijkzla.cn",
             "https://vsres.mlnegvs.cn", "https://vsres.mqnqrdg.cn",
             "https://vsres.dsty25.com", "https://vsres.kvod7.com"]

# ---- 分类: 与网站导航完全一致 ----
CLASSES = [
    {"type_id": "1", "type_name": "电影"},
    {"type_id": "2", "type_name": "连续剧"},
    {"type_id": "3", "type_name": "动漫"},
    {"type_id": "4", "type_name": "综艺纪录"},
    {"type_id": "6", "type_name": "短剧"},
]

# ---- 排序: 与网站一致 (SSR href 数字即 APP sort 值) ----
_SORTS = [("综合", "1"), ("最新", "2"), ("最热", "3"), ("评分", "4")]

# ---- 内置筛选兜底 (来源: 网站 /show/{tid}---.html filter-row 实测; 运行时会被实时解析覆盖) ----
_FALLBACK_TYPES = {
    "1": ["剧情", "喜剧", "动作", "爱情", "恐怖", "惊悚", "犯罪", "科幻", "悬疑",
          "奇幻", "冒险", "战争", "历史", "古装", "家庭", "传记", "武侠", "歌舞",
          "短片", "动画", "儿童", "职场"],
    "2": ["爱情", "科幻", "悬疑", "剧情", "古装", "家庭", "犯罪", "奇幻", "动作"],
    "3": [],
    "4": [],
    "6": [],
}
_FALLBACK_AREAS = {
    "1": ["中国大陆", "中国香港", "中国台湾", "美国", "日本", "韩国", "英国",
          "法国", "德国", "泰国", "印度", "西班牙", "意大利", "俄罗斯", "其它"],
    "2": ["中国大陆", "中国香港", "中国台湾", "美国", "韩国", "日本", "英国", "其它"],
    "3": ["中国大陆", "日本", "美国", "韩国", "其它"],
    "4": ["中国大陆", "其它"],
    "6": ["中国大陆", "其它"],
}
_FALLBACK_LANGS = {
    "1": ["国语", "粤语", "英语", "日语", "韩语", "其它"],
    "2": ["国语", "粤语", "英语", "韩语", "日语", "其它"],
    "3": ["国语", "日语", "英语", "其它"],
    "4": ["国语", "英语", "其它"],
    "6": ["国语", "其它"],
}


def _years(tid):
    return [str(y) for y in range(2026, 2012, -1)]


# ---- 正则 ----
_RE_CARD = re.compile(
    r'<a href="(/detail/(\d+)\.html)" class="v-item">([\s\S]{0,1800}?)</a>', re.I)
_RE_COVER = re.compile(r'data-original="(/vod1/[^"]+)"', re.I)
_RE_ITEM_BOTTOM = re.compile(
    r'<div class="v-item-bottom">\s*<span>\s*([^<]*?)\s*</span>', re.I)
_RE_ITEM_TOPLEFT = re.compile(
    r'<div class="v-item-top-left">\s*<span>([^<]*)</span>', re.I)
_RE_TITLE = re.compile(
    r'<div class="v-item-footer">\s*<div class="v-item-title"[^>]*>[^<]*</div>\s*'
    r'<div class="v-item-title">([^<]+)</div>', re.I)
_RE_FILTER_LABEL = re.compile(r'filter-row-side">\s*<strong>([^<]+):</strong>', re.I)
_RE_FILTER_OPT = re.compile(r'<a href="([^"]+)"\s+class="filter-item[^"]*">([^<]+)</a>', re.I)
_RE_SOURCE_LABEL = re.compile(
    r'<a href="#" class="source-item[^"]*">\s*'
    r'<span class="source-item-label">([^<]+)</span>\s*'
    r'<span class="source-item-sublabel">([^<]*)</span>\s*'
    r'<i class="source-item-num">(\d+)</i>\s*</a>', re.I)
_RE_EPISODE_LIST = re.compile(
    r'<div class="episode-list"[^>]*>([\s\S]*?)</div>', re.I)
_RE_EP_ITEM = re.compile(
    r'<a href="/play/\d+-(\d+)-(\d+)\.html"\s+class="episode-item"\s+'
    r'data-index="[^"]*"><span>([^<]+)</span></a>', re.I)
_RE_DETAIL_ROW = re.compile(
    r'<div class="detail-info-row">\s*'
    r'<div class="detail-info-row-side">([^<]+):</div>\s*'
    r'<div class="detail-info-row-main">([\s\S]*?)</div>', re.I)
_RE_A_TXT = re.compile(r'<a[^>]*>([^<]+)</a>', re.I)
_RE_SUMMARY = re.compile(
    r'<div class="detail-desc[^"]*"[^>]*>([\s\S]*?)</div>', re.I)
_RE_H1 = re.compile(r'<h1[^>]*>([\s\S]*?)</h1>', re.I)
_RE_PAGINATION = re.compile(r'class="page-item-(?:next|last)"[^>]*href="([^"]+)"', re.I)
_RE_NEXT_PAGE = re.compile(r'class="page-item-next"[^>]*href="([^"]+)"', re.I)

# 屏蔽 SSR 卡片中的水印标题
_WATERMARK = ("可可影视", "kekys")


def _y4(params):
    """KKYS Y4: 键字典序 + 原样值拼接 (无 URL 编码) —— 签名用"""
    return "&".join("%s=%s" % (k, params[k]) for k in sorted(params.keys()))


def _uq(params):
    """URL query 序列化 (axios 风格, URL 编码)"""
    return "&".join("%s=%s" % (urllib.parse.quote(str(k), safe=""),
                               urllib.parse.quote(str(v), safe=""))
                    for k, v in params.items())


# 缓存
_ANON_CACHE = {"user": None, "ts": 0}
_FILTERS_CACHE = {"data": None, "ts": 0}
_TOTAL_CACHE = {}      # {(key): (ts, total, pagecount)}
_EP_CACHE = {}         # {(siteId, episodeVodId): (ts, episodes[])}
_URL_CACHE = {}        # {epId: (ts, playUrl)}
_DIAG = {}             # 黑匣子: 最后一次失败原因 (真机显示在诊断卡里)
_API_DEAD_UNTIL = {"ts": 0}   # API 全挂后 5 分钟内直走 SSR, 免超时等待


class Spider(Spider):

    def getName(self):
        return "网飞猫"

    def init(self, extend=""):
        try:
            self.extend = json.loads(extend) if extend else {}
        except Exception:
            self.extend = {}
        self.site_url = (self.extend.get("site") or HOST).rstrip("/")
        self.headers = {
            "User-Agent": UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            "Referer": self.site_url + "/",
        }
        # 解盾会话
        self._ss = None
        self._dev = "".join(random.choices(string.ascii_lowercase + string.digits, k=21))
        self._devts = int(time.time() * 1000)
        self.log("init: site=%s" % self.site_url)

    # =========================================================
    # A. PC SSR 通道 (cdndefend PoW 盾自动解盾)
    # =========================================================
    def _ss_session(self):
        if self._ss is None:
            try:
                import requests as _rq2
                s = _rq2.Session()
                s.verify = False
                s.headers.update({"User-Agent": UA,
                                  "Accept-Language": "zh-CN,zh;q=0.9"})
                self._ss = s
            except ImportError:  # 真机缺 requests: urllib+CookieJar 兜底
                import urllib.request as _ur
                import http.cookiejar as _cj
                import ssl as _ssl
                ctx = _ssl.create_default_context()
                ctx.check_hostname = False
                ctx.verify_mode = _ssl.CERT_NONE
                cj = _cj.CookieJar()
                op = _ur.build_opener(_ur.HTTPCookieProcessor(cj),
                                      _ur.HTTPSHandler(context=ctx))
                self._ss = ("urlopen", op, cj)
        return self._ss

    def _solve_pow(self, html):
        """cdndefend HTTP 850 挑战页 -> cookie 值 (常量每次请求变化, 动态解析)"""
        m = re.search(r"const a0_0x2a54=(\[.*?\]);", html)
        rm = re.search(r"\}\(a0_0x2a54,0x([0-9a-f]+)\)\);", html)
        if not m or not rm:
            return None
        arr = re.findall(r"'([^']*)'", m.group(1))
        n = len(arr)
        if n < 3:
            return None
        rot = int(rm.group(1), 16) % n
        arr2 = arr[rot:] + arr[:rot]
        prefix, const = arr2[0], arr2[2]
        cm = re.search(r"s\[n1\]===0x([0-9a-f]+)&&s\[n1\+0x1\]===0x([0-9a-f]+)", html)
        b0 = int(cm.group(1), 16) if cm else 0xb0
        b1 = int(cm.group(2), 16) if cm else 0xb
        try:
            n1 = int(const[0], 16)
        except Exception:
            return None
        for i in range(5000000):
            h = hashlib.sha1((const + str(i)).encode()).digest()
            if h[n1] == b0 and h[n1 + 1] == b1:
                val = prefix.split("=", 1)[1] + const + str(i) if "=" in prefix \
                    else prefix + const + str(i)
                return val
        return None

    def _ssr_get(self, url, timeout=20, max_round=6):
        """带自动解盾的 GET (最多 max_round 轮)"""
        s = self._ss_session()
        if isinstance(s, tuple):  # urllib 兜底会话
            return self._ssr_get_urllib(s, url, timeout, max_round)
        r = None
        for _ in range(max_round):
            try:
                r = s.get(url, timeout=timeout,
                          headers={"Referer": self.site_url + "/"})
            except Exception as e:
                _DIAG["ssr"] = repr(e)[:120]
                self.log("ssr fetch FAIL %s -> %s" % (url, e))
                return ""
            if r.status_code == 200 and "cdndefend" not in r.text[:3000]:
                return r.text
            ck = self._solve_pow(r.text) if r.text else None
            if ck:
                s.cookies.set("cdndefend_js_cookie", ck, domain="www.ncat21.com")
                continue
            time.sleep(0.3)
        ok = r is not None and r.status_code == 200
        if not ok:
            _DIAG["ssr"] = "HTTP%s" % (getattr(r, "status_code", "?") if r is not None else "无响应")
        return r.text if ok else ""

    def _ssr_get_urllib(self, sess, url, timeout, max_round):
        """urllib 会话版解盾 GET (真机缺 requests 时)"""
        _tag, op, cj = sess
        import urllib.request as _ur
        for _ in range(max_round):
            try:
                req = _ur.Request(url, headers={"User-Agent": UA,
                                                "Referer": self.site_url + "/"})
                try:
                    resp = op.open(req, timeout=timeout)
                    status = resp.getcode()
                    text = resp.read().decode("utf-8", "ignore")
                except _ur.HTTPError as e2:  # 850 挑战页以异常形式抛出
                    status = e2.code
                    text = (e2.read() or b"").decode("utf-8", "ignore")
            except Exception as e:
                _DIAG["ssr"] = repr(e)[:120]
                self.log("ssr urllib FAIL %s -> %s" % (url, e))
                return ""
            if status == 200 and "cdndefend" not in text[:3000]:
                return text
            ck = self._solve_pow(text) if text else None
            if ck:
                import http.cookiejar as _cj
                cj.set_cookie(_cj.Cookie(
                    None, "cdndefend_js_cookie", ck, None, False,
                    "www.ncat21.com", False, False, "/", False,
                    False, None, False, None, None, {}))
                continue
            time.sleep(0.3)
        _DIAG["ssr"] = "解盾失败"
        return ""

    def _clean(self, s):
        if not s:
            return ""
        s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
        s = re.sub(r"<[^>]+>", "", s)
        s = (s.replace("&nbsp;", " ").replace("\xa0", " ")
              .replace("&amp;", "&").replace("&quot;", '"')
              .replace("&#39;", "'").replace("&lt;", "<").replace("&gt;", ">"))
        s = re.sub(r"[ \t\r\f\v]+", " ", s)
        s = re.sub(r"\n{2,}", "\n", s)
        return s.strip()

    # =========================================================
    # B. APP API 通道 (KKYS)
    # =========================================================
    def _anon(self, force=False):
        """匿名登录 (缓存12h; LOGIC->CACHE 双网关, 40105 按服务器时间重签)"""
        now = int(time.time())
        if not force and _ANON_CACHE["user"] and now - _ANON_CACHE["ts"] < 43200:
            return _ANON_CACHE["user"]
        extra = "appId=%s&deviceCreatedAt=%d&deviceId=%s&st=2" % (
            APP_ID, self._devts, self._dev)
        for g in (LOGIC_GW, CACHE_GW):
            try:
                for attempt in (0, 1):
                    ts = _now_ms()
                    sign = _hmac.new(SIGN_KEY,
                                     ("post|/user/anonymous||%d|%s|" % (ts, extra)).encode(),
                                     hashlib.sha1).hexdigest()
                    h = {"os": "webapp", "appId": APP_ID, "appVersion": APP_VER,
                         "channelId": CHANNEL_ID, "package": "ncat",
                         "deviceId": self._dev, "deviceCreatedAt": str(self._devts),
                         "st": "2", "userId": "", "x-token": "", "ts": str(ts),
                         "sign": sign, "apiVer": "v2", "User-Agent": UA,
                         "Content-Type": "application/json"}
                    r = _req("post", g + "/user/anonymous", h)
                    _sync_ts(r)
                    obj = self._resp_dec(r.content) or {}
                    user = (obj.get("data") or {})
                    if user.get("id") and user.get("token"):
                        _ANON_CACHE["user"] = user
                        _ANON_CACHE["ts"] = now
                        self.log("anon ok: id=%s" % user["id"])
                        return user
                    if obj.get("code") == 40105 and attempt == 0:
                        continue  # 时钟偏差 -> 校准后重签
                    break
            except Exception as e:
                _DIAG["anon"] = repr(e)[:120]
                self.log("anon FAIL %s -> %s" % (g, e))
        return _ANON_CACHE["user"] or {}

    def _resp_dec(self, data):
        """KKYS 响应 AES-256-CBC 解密 (Crypto库 -> 纯Python 兜底, 零依赖)"""
        if not data:
            return None
        try:
            from Crypto.Cipher import AES as _A
            from Crypto.Util.Padding import unpad as _up
        except ImportError:
            try:
                from Cryptodome.Cipher import AES as _A
                from Cryptodome.Util.Padding import unpad as _up
            except ImportError:
                _A = None
        if _A is not None:
            try:
                pt = _up(_A.new(_RESP_KEY, _A.MODE_CBC, _RESP_IV).decrypt(data), 16)
                return json.loads(pt.decode("utf-8"))
            except Exception:
                pass
        try:  # 纯 Python 兜底
            pt = _aes_cbc_decrypt(_RESP_KEY, _RESP_IV, data)
            if pt and pt[-1] <= 16:
                pt = pt[:len(pt) - pt[-1]]
            return json.loads(pt.decode("utf-8"))
        except Exception:
            return None

    def _api(self, path, biz=None, gw=None, method="get", user_level="2"):
        """KKYS 标准 GET+JSON body 请求
        签名=合并参数字典序; 三网关轮询(CACHE/LOGIC/PC) + 服务器时间校准重签"""
        biz = biz or {}
        gws = ([gw] if gw else []) + [g for g in _API_GWS if g != gw]
        obj = None
        for g in gws:
            for attempt in (0, 1):  # 第2次 = 按服务器时间校准后重签
                try:
                    user = self._anon()
                    merged = {"appId": APP_ID, "os": "webapp",
                              "userLevel": user_level}
                    merged.update({k: str(v) for k, v in biz.items()})
                    sp = _y4(merged)
                    ts = _now_ms()
                    uid = user.get("id", "")
                    extra = "appId=%s&deviceCreatedAt=%d&deviceId=%s&st=2" % (
                        APP_ID, self._devts, self._dev)
                    if uid:
                        extra += "&userId=%s" % uid
                    sign = _hmac.new(SIGN_KEY,
                                     ("%s|%s|%s|%d|%s|" % (method, path, sp, ts, extra)).encode(),
                                     hashlib.sha1).hexdigest()
                    h = {"os": "webapp", "appId": APP_ID, "appVersion": APP_VER,
                         "channelId": CHANNEL_ID, "package": "ncat",
                         "deviceId": self._dev, "deviceCreatedAt": str(self._devts),
                         "st": "2", "userId": uid, "x-token": user.get("token", ""),
                         "ts": str(ts), "sign": sign, "User-Agent": UA,
                         "Content-Type": "application/json"}
                    url = "%s%s?%s" % (g, path, _uq(merged))
                    r = _req(method, url, h, json.dumps(biz).encode())
                except Exception as e:
                    _DIAG["api"] = repr(e)[:120]
                    self.log("api FAIL %s@%s -> %s" % (path, g, e))
                    obj = None
                    break  # 换下一个网关
                _sync_ts(r)
                obj = self._resp_dec(r.content)
                if obj is None:
                    _DIAG["api"] = "解密失败@%s len=%s" % (g, len(r.content or b""))
                    self.log("api %s@%s 解密失败 len=%s" % (path, g, len(r.content or b"")))
                    break  # 换下一个网关
                if obj.get("code") == 200:
                    return obj
                if obj.get("code") == 40105 and attempt == 0:
                    continue  # 时钟偏差 -> 校准后重签一次
                _DIAG["api"] = "code=%s msg=%s" % (obj.get("code"), obj.get("message"))
                self.log("api %s@%s code=%s msg=%s" % (
                    path, g, obj.get("code"), obj.get("message")))
                return obj
        return obj or {}

    # =========================================================
    # 分类列表 + 筛选 (channel/list.capi, next 游标)
    # =========================================================
    def _channel_page(self, biz):
        obj = self._api("/vod/channel/list.capi", biz, gw=CACHE_GW)
        return obj.get("data") or {}

    def _pic_url(self, it):
        """资源图: imagePath + imageGroup(vod1) -> CDN"""
        p = it.get("imagePath") or ""
        if not p:
            return ""
        g = it.get("imageGroup") or "vod1"
        for cd in _PIC_CDNS:
            return "%s/%s%s" % (cd, g, p)
        return p

    def _card(self, it):
        """APP item -> TVBox 卡片 (角标与网站同源: bottomLabel)"""
        rm = it.get("bottomLabel") or it.get("topLeftLabel") or ""
        return {
            "vod_id": str(it.get("id", "")),
            "vod_name": (it.get("title") or "").strip()[:100],
            "vod_pic": self._pic_url(it),
            "vod_remarks": str(rm or "").strip(),
        }

    def _probe_total(self, biz_base):
        """影片总数实时探测: next 游标倍增+二分找真实页数 (缓存600s)
        total = (pagecount-1)*21 + 末页条数, 与网站库实时一致
        """
        now = int(time.time())
        key = json.dumps(biz_base, sort_keys=True, ensure_ascii=False)
        if key in _TOTAL_CACHE:
            ts, total, pc = _TOTAL_CACHE[key]
            if now - ts < 600:
                return total, pc
        per = 21
        # 倍增找上界
        lo, hi = 1, 2
        while True:
            d = self._channel_page(dict(biz_base, next="page=%d" % hi))
            if d.get("items"):
                lo = hi
                hi *= 2
                if hi > 4096:
                    break
            else:
                break
        # 二分收缩
        while hi - lo > 1:
            mid = (lo + hi) // 2
            d = self._channel_page(dict(biz_base, next="page=%d" % mid))
            if d.get("items"):
                lo = mid
            else:
                hi = mid
        pagecount = max(lo, 1)
        d = self._channel_page(dict(biz_base, next="page=%d" % pagecount))
        tail = len(d.get("items") or [])
        total = (pagecount - 1) * per + tail if pagecount > 1 else tail
        _TOTAL_CACHE[key] = (now, total, pagecount)
        self.log("probe total: %s -> %d 条 / %d 页" % (key[:60], total, pagecount))
        return total, pagecount

    # -------- 筛选选项: SSR 实时解析 (600s 缓存), 失败用内置兜底 --------
    def _build_filters_live(self):
        now = int(time.time())
        if _FILTERS_CACHE["data"] and now - _FILTERS_CACHE["ts"] < 600:
            return _FILTERS_CACHE["data"]
        result = {}
        try:
            for c in CLASSES:
                tid = c["type_id"]
                html = self._ssr_get("%s/show/%s------1.html" % (self.site_url, tid))
                if not html:
                    return None
                dims = []
                labels = [m for m in _RE_FILTER_LABEL.finditer(html)]
                for idx, lm in enumerate(labels):
                    label = lm.group(1).strip()
                    start = lm.end()
                    end = labels[idx + 1].start() if idx + 1 < len(labels) else \
                        min(len(html), start + 60000)
                    seg = html[start:end]
                    seg = seg.split("v-item")[0] if "v-item" in seg else seg
                    opts = []
                    for om in _RE_FILTER_OPT.finditer(seg):
                        name = om.group(2).strip()
                        href = om.group(1)
                        v = self._opt_value(label, href)
                        opts.append({"n": name, "v": v})
                    if not opts:
                        continue
                    key = {"类型": "category", "地区": "area", "语言": "language",
                           "年份": "year", "排序": "sort"}.get(label)
                    if not key:
                        continue
                    dims.append({"key": key, "name": label, "value": opts})
                if len(dims) >= 4:
                    result[tid] = dims
            if len(result) == len(CLASSES):
                _FILTERS_CACHE["data"] = result
                _FILTERS_CACHE["ts"] = now
                self.log("filters: SSR 实时同步完成 (%d 分类)" % len(result))
                return result
        except Exception as e:
            self.log("filters live FAIL: %s" % e)
        return None

    def _opt_value(self, label, href):
        """从 7 段路由 href 反解对应段值: tid-类型-地区-语言-年份-排序-页"""
        try:
            body = href.split("/", 3)[-1].replace(".html", "")
            f = body.split("-")
            idx = {"类型": 1, "地区": 2, "语言": 3, "年份": 4, "排序": 5}.get(label)
            if idx is None or len(f) <= idx:
                return ""
            return urllib.parse.unquote(f[idx])
        except Exception:
            return ""

    def _fallback_filters(self):
        result = {}
        for c in CLASSES:
            tid = c["type_id"]
            fs = []
            fs.append({"key": "category", "name": "类型",
                       "value": [{"n": "全部", "v": ""}] +
                                [{"n": x, "v": x} for x in _FALLBACK_TYPES.get(tid, [])]})
            fs.append({"key": "area", "name": "地区",
                       "value": [{"n": "全部", "v": ""}] +
                                [{"n": x, "v": x} for x in _FALLBACK_AREAS.get(tid, [])]})
            fs.append({"key": "language", "name": "语言",
                       "value": [{"n": "全部", "v": ""}] +
                                [{"n": x, "v": x} for x in _FALLBACK_LANGS.get(tid, [])]})
            fs.append({"key": "year", "name": "年份",
                       "value": [{"n": "全部", "v": ""}] +
                                [{"n": x, "v": x} for x in _years(tid)]})
            fs.append({"key": "sort", "name": "排序", "value":
                       [{"n": n, "v": v} for n, v in _SORTS]})
            result[tid] = fs
        return result

    # ===================== 生命周期 =====================
    def homeContent(self, filter=False):
        fl = None
        try:
            fl = self._build_filters_live()
        except Exception:
            fl = None
        return {"class": CLASSES, "filters": fl or self._fallback_filters()}

    def homeVideoContent(self):
        """首页推荐: 各分类最新一页聚合 (与网站首页同源数据)"""
        videos = []
        seen = set()
        for c in CLASSES:
            try:
                d = self._channel_page({"channelId": c["type_id"], "next": "page=1"})
                for it in (d.get("items") or []):
                    if it.get("id") in seen:
                        continue
                    seen.add(it.get("id"))
                    videos.append(self._card(it))
            except Exception:
                continue
            if len(videos) >= 40:
                break
        return {"list": videos[:60]}

    def _parse_ssr_cards(self, h):
        """SSR show 页 -> TVBox 卡片"""
        videos = []
        for _href, vid, blk in _RE_CARD.findall(h):
            t = _RE_TITLE.search(blk)
            cov = _RE_COVER.search(blk)
            rm = _RE_ITEM_BOTTOM.search(blk)
            pic = ""
            if cov:
                for cd in _PIC_CDNS:
                    pic = cd + cov.group(1)
                    break
            videos.append({
                "vod_id": str(vid),
                "vod_name": self._clean(t.group(1)) if t else "",
                "vod_pic": pic,
                "vod_remarks": rm.group(1).strip() if rm else "",
            })
        return videos

    def _ssr_category(self, tid, page, extend):
        """SSR 网页兜底: /show/{tid}-{类型}-{地区}-{语言}-{年份}-{排序}-{页}.html
        (API 通道全挂时; 18卡/页, 站点钳制20页)"""
        def seg(k):
            v = str(extend.get(k) or "")
            return urllib.parse.quote(v, safe="") if v else ""
        sort = str(extend.get("sort") or "")
        if sort not in ("1", "2", "3", "4"):
            sort = "3"
        path = "-".join([tid, seg("category"), seg("area"), seg("language"),
                         seg("year"), sort, str(page)])
        h = self._ssr_get("%s/show/%s.html" % (self.site_url, path))
        return self._parse_ssr_cards(h) if h else []

    def _diag_cards(self):
        """黑匣子诊断卡: API 与 SSR 都挂时, 把失败原因直接显示到屏幕上"""
        info = " | ".join("%s=%s" % (k, v) for k, v in sorted(_DIAG.items()))
        self.log("DIAG: %s" % info)
        return [{"vod_id": "ncat_diag", "vod_name": "【诊断】%s" % (info or "API与SSR均无数据"),
                 "vod_pic": "", "vod_remarks": "ncat21"}]

    def categoryContent(self, tid, pg, filter, extend):
        page = int(pg) if pg else 1
        if isinstance(extend, str):
            try:
                extend = json.loads(extend)
            except Exception:
                extend = {}
        if not isinstance(extend, dict):
            extend = {}
        for k in list(extend.keys()):
            if extend[k] in ("", None, "全部"):
                extend.pop(k, None)
        tid = str(tid)
        biz = {"channelId": tid, "next": "page=%d" % page}
        for k in ("category", "area", "language", "year", "sort"):
            if extend.get(k):
                biz[k] = extend[k]
        # ---- 通道1: APP API (三网关+时间校准+纯AES兜底) ----
        videos, total, pagecount = [], 0, 1
        if time.time() >= _API_DEAD_UNTIL["ts"]:
            d = self._channel_page(biz)
            if d:  # API 通道正常
                videos = [self._card(it) for it in (d.get("items") or [])]
            else:
                _DIAG["api"] = "三网关均失败/解密失败"
                _API_DEAD_UNTIL["ts"] = time.time() + 300  # 5分钟内直走SSR
        # ---- 通道2: PC SSR 网页解析 ----
        if not videos:
            videos = self._ssr_category(tid, page, extend)
            total, pagecount = 360, 20  # SSR 钳制值 (降级模式)
        # ---- 通道3: 诊断卡 (把失败原因亮到屏幕上) ----
        if not videos:
            return {"list": self._diag_cards(), "page": page, "pagecount": 1,
                    "limit": 1, "total": 1}
        # 总数实时探测 (API 通道 page=1 才做, 缓存600s)
        if total == 0:
            if page == 1:
                probe_biz = {k: v for k, v in biz.items() if k != "next"}
                try:
                    total, pagecount = self._probe_total(probe_biz)
                except Exception:
                    total, pagecount = len(videos), 1
            else:
                key = json.dumps({k: v for k, v in biz.items() if k != "next"},
                                 sort_keys=True, ensure_ascii=False)
                if key in _TOTAL_CACHE:
                    total, pagecount = _TOTAL_CACHE[key][1], _TOTAL_CACHE[key][2]
        return {
            "list": videos, "page": page, "pagecount": max(pagecount, 1),
            "limit": len(videos) or 21, "total": max(total, len(videos)),
        }

    def searchContent(self, key, quick, pg="1"):
        return self.searchContentPage(key, quick, pg)

    def searchContentPage(self, key, quick, pg="1"):
        page = int(pg) if pg else 1
        biz = {"next": "page=%d" % page, "k": str(key), "type": 1, "channelId": 0}
        obj = self._api("/vod/search/query", biz, gw=LOGIC_GW)
        d = obj.get("data") or {}
        items = d.get("items") or []
        videos = []
        for it in items:
            t = re.sub(r"</?font[^>]*>", "", it.get("title") or "")
            videos.append({
                "vod_id": str(it.get("id", "")),
                "vod_name": self._clean(t)[:100],
                "vod_pic": self._pic_url(it),
                "vod_remarks": str(it.get("bottomLabel") or it.get("topLeftLabel") or "").strip(),
            })
        # total 为网站实时总数; next 游标翻页
        total = d.get("total") or len(videos)
        nxt = str(d.get("next") or "")
        pagecount = page + 1 if nxt else page
        try:
            m = re.search(r"page=(\d+)", nxt)
            if m:
                pagecount = max(pagecount, int(m.group(1)))
        except Exception:
            pass
        return {
            "list": videos, "page": page, "pagecount": pagecount,
            "limit": len(videos) or 22, "total": total,
        }

    # =========================================================
    # 详情: SSR(线路顺序/剧集=网站DOM) + APP(简介/副标题/播放数据)
    # =========================================================
    def _line_eps(self, vod_id, site_id, episode_vod_id):
        """拉取某线路完整剧集列表(含 playUrls), 5分钟缓存"""
        now = int(time.time())
        ckey = (str(site_id), str(episode_vod_id))
        if ckey in _EP_CACHE and now - _EP_CACHE[ckey][0] < 300:
            return _EP_CACHE[ckey][1]
        obj = self._api("/v2/vod/episodes.capi",
                        {"vodId": int(vod_id), "siteId": str(site_id),
                         "episodeVodId": int(episode_vod_id)},
                        gw=CACHE_GW)
        eps = (obj.get("data") or []) if obj.get("code") == 200 else []
        if eps:
            _EP_CACHE[ckey] = (now, eps)
        return eps

    def detailContent(self, ids):
        if not ids:
            return {"list": []}
        vod_id = str(ids[0]).split("/")[-1].replace(".html", "")
        if not vod_id.isdigit():
            return {"list": [{"vod_id": vod_id, "vod_name": "【诊断卡】分类页无数据, 详见卡片标题",
                              "vod_pic": "", "vod_remarks": "ncat21",
                              "vod_play_from": "", "vod_play_url": ""}]}
        self._cur_vod = vod_id
        self.log("detail: vodId=%s" % vod_id)

        # --- APP 数据 (与网站同源: 简介/演员/导演/副标题/线路) ---
        obj = self._api("/v2/vod/detail.capi", {"vodId": int(vod_id)}, gw=CACHE_GW)
        d = (obj.get("data") or {}) if obj.get("code") == 200 else {}
        name = self._clean(d.get("title") or "") or vod_id
        pic = self._pic_url(d)
        content = self._clean(d.get("summary") or "")
        actor = ", ".join(a.get("name", "") for a in (d.get("actors") or []) if a.get("name"))
        director = ", ".join(a.get("name", "") for a in (d.get("directors") or []) if a.get("name"))
        vod_year = str(d.get("year") or "")
        vod_area = " ".join(a.get("name", "") for a in (d.get("area") or []))
        vod_lang = " ".join(a.get("name", "") for a in (d.get("language") or []))
        vod_type = " ".join(l.get("name", "") for l in (d.get("labels") or []))
        score = str(d.get("score") or d.get("scoreText") or "")
        vod_alias = self._clean(d.get("shareText") or "")
        remark = str(d.get("bottomLabel") or d.get("topLeftLabel") or "").strip()

        # 拉取全部线路完整剧集: epId -> 直链 (playUrls 与网站 APP 端完全一致)
        ps = d.get("playSources") or []
        ep_url = {}
        for s in ps:
            eps = (s.get("list") or []) or \
                self._line_eps(vod_id, s.get("siteId"), s.get("episodeVodId"))
            for e in eps:
                for x in (e.get("playUrls") or []):
                    if x.get("url"):
                        _URL_CACHE[str(e.get("id"))] = (int(time.time()), x["url"])
                        ep_url[str(e.get("id"))] = x["url"]
                        break

        # --- SSR: 线路顺序 + 剧集 (与网站 DOM 完全一致) ---
        play_from, play_url = [], []
        html = self._ssr_get("%s/detail/%s.html" % (self.site_url, vod_id))
        matched = 0
        if html:
            labels = [m for m in _RE_SOURCE_LABEL.finditer(html)]
            ep_lists = [_RE_EP_ITEM.findall(x.group(1))
                        for x in _RE_EPISODE_LIST.finditer(html)]
            if labels and ep_lists and len(labels) == len(ep_lists):
                for lm, eps in zip(labels, ep_lists):
                    lb = lm.group(1).strip()
                    eps_out = []
                    ok = True
                    for site_num, ep_id, ep_name in eps:
                        ep_id = str(ep_id)
                        if ep_id in ep_url:
                            matched += 1
                            eps_out.append("%s$%s" % (ep_name or "正片", ep_id))
                        else:
                            ok = False
                            break
                    if ok and eps_out:
                        play_from.append(lb)
                        play_url.append("#".join(eps_out))
        self.log("  SSR线路%d个, ep匹配%d" % (len(play_from), matched))

        if not play_from:
            # SSR 失败兜底: APP playSources 顺序 (同一后端同源数据)
            for s in ps:
                eps = (s.get("list") or []) or \
                    self._line_eps(vod_id, s.get("siteId"), s.get("episodeVodId"))
                eps_out = []
                for e in eps:
                    if str(e.get("id")) in ep_url:
                        eps_out.append("%s$%s" % (e.get("title") or "正片", e.get("id")))
                if eps_out:
                    play_from.append(s.get("name") or "默认线路")
                    play_url.append("#".join(eps_out))
        if not play_from:
            return {"list": []}

        # 简介前置 (铁律: 前缀一字不改)
        if content:
            content = re.sub(r"\s*\n\s*", "\n", content)
            content = re.sub(r"\n{2,}", "\n", content).strip()
        content = (INTRO_PREFIX + "\n" + content) if content else INTRO_PREFIX

        # 副标题: 网站同源 bottomLabel(如"HD中字"/"更新至第N集"); 兜底组合
        vod_sub = remark
        if not vod_sub:
            parts = [x for x in (vod_area.split(" ")[0], vod_year, vod_type.split(" ")[0]) if x]
            vod_sub = " · ".join(parts)

        vod = {
            "vod_id": vod_id,
            "vod_name": name,
            "vod_pic": pic,
            "vod_content": content,
            "vod_actor": actor,
            "vod_director": director,
            "vod_score": score,
            "vod_year": vod_year,
            "vod_area": vod_area,
            "vod_type": vod_type,
            "vod_lang": vod_lang,
            "vod_alias": vod_alias,
            "vod_class": vod_type,
            "vod_sub": vod_sub,
            "vod_remarks": remark or vod_alias,
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url),
        }
        return {"list": [vod]}

    # =========================================================
    # 播放: APP playUrls 真实直链 (与网站 APP 端完全一致)
    # =========================================================
    def playerContent(self, flag, id, vipFlags):
        ep_id = str(id).split("$")[-1].split("|")[-1]
        self.log("player: epId=%s" % ep_id)
        now = int(time.time())
        if ep_id in _URL_CACHE and now - _URL_CACHE[ep_id][0] < 900:
            url = _URL_CACHE[ep_id][1]
            if url:
                return {"parse": 0, "playUrl": "", "url": url,
                        "header": {"User-Agent": UA}}
        # 兜底: 重拉详情 (选中线路 playUrls 内嵌于 detail.capi)
        url = ""
        try:
            vod_id = getattr(self, "_cur_vod", "") or ""
            if vod_id:
                obj = self._api("/v2/vod/detail.capi", {"vodId": int(vod_id)},
                                gw=CACHE_GW)
                d = (obj.get("data") or {}) if obj.get("code") == 200 else {}
                for s in (d.get("playSources") or []):
                    eps = (s.get("list") or []) or \
                        self._line_eps(vod_id, s.get("siteId"), s.get("episodeVodId"))
                    for e in eps:
                        if str(e.get("id")) == ep_id:
                            for x in (e.get("playUrls") or []):
                                if x.get("url"):
                                    url = x["url"]
                                    break
                            break
                    if url:
                        break
        except Exception:
            pass
        if url:
            _URL_CACHE[ep_id] = (now, url)
            return {"parse": 0, "playUrl": "", "url": url,
                    "header": {"User-Agent": UA}}
        self.log("player: 未取得直链")
        return {"parse": 1, "playUrl": "", "url": "",
                "header": {"User-Agent": UA}}

    def localProxy(self, param):
        try:
            url = ""
            if isinstance(param, dict):
                url = param.get("url", "")
            else:
                for pair in str(param).split("&"):
                    if "=" in pair:
                        k, v = pair.split("=", 1)
                        if k == "url":
                            url = v
            if not url:
                return [200, "image/jpeg", b"", ""]
            url = urllib.parse.unquote(url) if "%" in url else url
            rsp = self.fetch(url, headers={"User-Agent": UA,
                                           "Referer": self.site_url + "/"},
                             timeout=15)
            content = rsp.content
            ctype = rsp.headers.get("Content-Type", "image/jpeg")
            if not ctype.startswith("image/"):
                ctype = "image/jpeg"
            return [200, ctype, content, ""]
        except Exception:
            return [200, "image/jpeg", b"", ""]

    def isVideoFormat(self, url):
        return ".m3u8" in url or ".mp4" in url

    def manualVideoCheck(self):
        return False

    def destroy(self):
        pass

    def close(self):
        self.destroy()
