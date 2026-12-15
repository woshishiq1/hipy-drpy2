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
import threading
import urllib.parse

# 自带 HTML 反转义 (不依赖 html 模块, 真机精简 Python 环境更稳)
import re as _re_ent
_ENT = {"&nbsp;": " ", "&amp;": "&", "&lt;": "<", "&gt;": ">",
        "&quot;": '"', "&apos;": "'", "&#39;": "'", "&middot;": "·"}


def unescape(s):
    if not s or "&" not in s:
        return s
    for k, v in _ENT.items():
        s = s.replace(k, v)
    def _num(m):
        try:
            code = m.group(1)
            return chr(int(code[1:], 16) if code[:1].lower() == "x" else int(code))
        except Exception:
            return m.group(0)
    return _re_ent.sub(r"&#(x[0-9a-fA-F]+|\d+);", _num, s)

sys.path.append('..')

try:
    from base.spider import Spider
except ImportError:
    # 零依赖兜底基类: 仅用标准库, 真机缺 requests/base 也能加载本文件
    import urllib.request as _ur
    import ssl as _ssl

    class _Resp:
        def __init__(self, content, status_code=200, headers=None):
            self.content = content
            self.status_code = status_code
            self.headers = headers or {}

        @property
        def text(self):
            return self.content.decode("utf-8", "ignore")

    class _BaseSpider:
        def __init__(self):
            pass

        def fetch(self, url, headers=None, **kw):
            timeout = kw.pop("timeout", 15)
            ctx = _ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = _ssl.CERT_NONE
            req = _ur.Request(url, headers=headers or {"User-Agent": UA}
                              if "UA" in globals() else headers or {})
            try:
                resp = _ur.urlopen(req, timeout=timeout, context=ctx)
                return _Resp(resp.read(), getattr(resp, "status", 200), resp.headers)
            except Exception as e:
                return _Resp(b"", 0, {})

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
# 【真机关键·根因】qvfic.com 的 DNS 在部分网络只返回 IPv6 或被污染 -> 电视盒子无 IPv6
# 时 login/内容 API 全挂 => 分类空列表。解法: 用 qvfic 的 IPv4 地址直连 + Host 头路由。
# 网关格式 "URL@HOST": _req() 会用 URL 连接、HOST 作 Host 头, 绕过 DNS/IPv6/污染。
_QV_IPS = ["43.137.229.34", "43.141.70.102"]     # vlogic/vcache.qvfic.com 的 A 记录
LOGIC_HOST = "vlogic.qvfic.com"                   # 登录/搜索服务
CACHE_HOST = "vcache.qvfic.com"                   # 详情/剧集/列表服务

def _mk_gws(host):
    """生成 IPv4直连@Host 网关列表 + 原域名兜底"""
    return (["https://%s@%s" % (ip, host) for ip in _QV_IPS] +
            ["https://" + host])                  # 域名兜底(有IPv6/正常DNS时)

# CACHE/LOGIC 都是同一批 IP, 仅 Host 头不同(服务端据此路由到不同服务)
CACHE_GW = "https://%s@%s" % (_QV_IPS[0], CACHE_HOST)
LOGIC_GW = "https://%s@%s" % (_QV_IPS[0], LOGIC_HOST)
APP_ID = "ncat"
APP_VER = "2.5.32"
CHANNEL_ID = "c200000"
SIGN_KEY = b"a1id2db7ced05pwnc323gezxyb"          # APP 端 HmacSHA1 密钥
_RESP_KEY = b"ayt5wy5afwmwrpb19k9s3psx3dymyd0n"   # 响应 AES-256-CBC
_RESP_IV = b"b3t069ijy7pirw0j"
PC_GW = "https://vajax.wxin31.com"                # PC 域名兜底
# 网关池: 登录域(CACHE/LOGIC)的 IPv4 直连 + IP:51080 内容备用 + 域名兜底
_API_GWS = (_mk_gws(CACHE_HOST) + _mk_gws(LOGIC_HOST) +
            ["https://43.248.103.33:51080", "https://103.39.111.180:51080"] +
            [PC_GW])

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


def _parse_gw(url):
    """URL@HOST/path?query -> (真实URL, Host头); 无@则 Host=None
    例: https://1.2.3.4@vlogic.qvfic.com/user/anonymous -> (https://1.2.3.4/user/anonymous, vlogic.qvfic.com)"""
    if "@" in url:
        scheme_ip, rest = url.split("@", 1)   # scheme_ip = "https://1.2.3.4"
        slash = rest.find("/")
        if slash >= 0:
            host, tail = rest[:slash], rest[slash:]   # host + "/path?query"
        else:
            host, tail = rest, ""
        return scheme_ip + tail, host
    return url, None


def _req(method, url, headers, body=None, timeout=8):
    """HTTP 请求: 优先 requests, 缺库时用标准库 urllib 兜底
    支持 URL@HOST 语法: 用 URL 连接, HOST 作 Host 头 (IPv4直连绕DNS)"""
    data = body if isinstance(body, (bytes, type(None))) else body.encode()
    headers = dict(headers or {})
    real_url, gw_host = _parse_gw(url)
    if gw_host:
        headers["Host"] = gw_host
    try:
        import requests as _rq2
        if method == "get":
            return _rq2.get(real_url, headers=headers, data=data,
                            verify=False, timeout=timeout)
        return _rq2.post(real_url, headers=headers, data=data,
                         verify=False, timeout=timeout)
    except ImportError:
        pass
    import urllib.request as _ur
    import ssl as _ssl
    ctx = _ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = _ssl.CERT_NONE
    req = _ur.Request(real_url, data=data, headers=headers, method=method.upper())
    resp = _ur.urlopen(req, timeout=timeout, context=ctx)

    class _R:
        content = resp.read()
        status_code = getattr(resp, "status", 200)
        headers = resp.headers
    return _R()


def _rank_gws(force=False):
    """网关/域名自动测速择优: 并发打明文 /config/units, 快且返回真JSON的排前。
    结果缓存 300s。返回按延迟升序的网关列表 (URL@HOST 格式)。"""
    now = time.time()
    if not force and _GW_SPEED["rank"] and now - _GW_SPEED["ts"] < 300:
        return _GW_SPEED["rank"]
    direct = []   # qvfic IPv4 直连 (@HOST): 已验证 hosting 全部业务接口, 免测优先
    probes = []
    for g in _API_GWS:
        if "@" in g and "qvfic" in g:
            direct.append(g)   # 直连免测, 排最前 (探测路径 /config/units 在 APP 网关是盾页, 会误判)
            continue
        try:
            real, host = _parse_gw(g + "/config/units?os=pc&appId=ncat&userChannel=c200000&userLevel=1")
            h = {"User-Agent": UA}
            if host:
                h["Host"] = host
            probes.append((g, real, h))
        except Exception:
            continue

    def _one(t):
        g, real, h = t
        t0 = time.time()
        try:
            r = _req("get", real, h, timeout=4)
            txt = r.content[:200]
            if r.status_code == 200 and (txt[:1] in (b"{", b"[") or len(r.content) > 400):
                return (g, time.time() - t0)
        except Exception:
            pass
        return (g, 999.0)

    ranked = []
    try:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=len(probes) or 1) as ex:
            ranked = list(ex.map(_one, probes))
    except Exception:
        ranked = [(p[0], 999.0) for p in probes]
    ranked.sort(key=lambda x: x[1])
    rank = direct + [g for g, lat in ranked if lat < 999.0]
    for g in _API_GWS:  # 全部兜底
        if g not in rank:
            rank.append(g)
    _GW_SPEED["rank"] = rank
    _GW_SPEED["ts"] = now
    return rank


def _ordered_gws(prefer=None):
    """按测速结果排序的网关列表; prefer 指定的排最前"""
    rank = _rank_gws()
    out = []
    if prefer:
        out.append(prefer)
    for g in rank:
        if g not in out:
            out.append(g)
    for g in _API_GWS:
        if g not in out:
            out.append(g)
    return out

# ---- 资源图 CDN (imageGroup=vod1) ----
# 【真机裂图根因】旧版用 APP 里的 vsres.* 随机域名, 真机 DNS 污染/不可达 -> 首字色块.
# 网站前端 resourceDomainChecker.js 真实图床 = vres.jzxjlj.com + IP 备胎(心跳 /vod1/heartbeat.check 择优),
# 裸请求返回标准 image/jpeg, 真机网络可达. 路径拼法: CDN + /vod1 + imagePath(/vod/cover/...).
_PIC_CDNS = ["https://vres.jzxjlj.com", "https://103.39.111.180:51050",
             "https://vsres.qbhxzmv.cn", "https://vsres.jijkzla.cn",
             "https://vsres.mlnegvs.cn", "https://vsres.dsty25.com"]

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

# ---- 内置筛选快照 (来源: 网站 5 分类 filter-row 实测 2026-12-14; 真机首屏零网络直接用, 与网站逐项一致) ----
_FILTERS_SNAPSHOT = {
    "1": {
        "category": [{"n": "全部", "v": ""}, {"n": "剧情", "v": "剧情"}, {"n": "喜剧", "v": "喜剧"}, {"n": "动作", "v": "动作"}, {"n": "爱情", "v": "爱情"}, {"n": "恐怖", "v": "恐怖"}, {"n": "惊悚", "v": "惊悚"}, {"n": "犯罪", "v": "犯罪"}, {"n": "科幻", "v": "科幻"}, {"n": "悬疑", "v": "悬疑"}, {"n": "奇幻", "v": "奇幻"}, {"n": "冒险", "v": "冒险"}, {"n": "战争", "v": "战争"}, {"n": "历史", "v": "历史"}, {"n": "古装", "v": "古装"}, {"n": "家庭", "v": "家庭"}, {"n": "传记", "v": "传记"}, {"n": "武侠", "v": "武侠"}, {"n": "歌舞", "v": "歌舞"}, {"n": "短片", "v": "短片"}, {"n": "动画", "v": "动画"}, {"n": "儿童", "v": "儿童"}, {"n": "职场", "v": "职场"}],
        "area": [{"n": "全部", "v": ""}, {"n": "大陆", "v": "中国大陆"}, {"n": "香港", "v": "中国香港"}, {"n": "台湾", "v": "中国台湾"}, {"n": "美国", "v": "美国"}, {"n": "日本", "v": "日本"}, {"n": "韩国", "v": "韩国"}, {"n": "英国", "v": "英国"}, {"n": "法国", "v": "法国"}, {"n": "德国", "v": "德国"}, {"n": "印度", "v": "印度"}, {"n": "泰国", "v": "泰国"}, {"n": "丹麦", "v": "丹麦"}, {"n": "瑞典", "v": "瑞典"}, {"n": "巴西", "v": "巴西"}, {"n": "加拿大", "v": "加拿大"}, {"n": "俄罗斯", "v": "俄罗斯"}, {"n": "意大利", "v": "意大利"}, {"n": "比利时", "v": "比利时"}, {"n": "爱尔兰", "v": "爱尔兰"}, {"n": "西班牙", "v": "西班牙"}, {"n": "澳大利亚", "v": "澳大利亚"}, {"n": "其他", "v": "其他"}],
        "language": [{"n": "全部", "v": ""}, {"n": "国语", "v": "国语"}, {"n": "粤语", "v": "粤语"}, {"n": "英语", "v": "英语"}, {"n": "日语", "v": "日语"}, {"n": "韩语", "v": "韩语"}, {"n": "法语", "v": "法语"}, {"n": "其他", "v": "其他"}],
        "year": [{"n": "全部", "v": ""}, {"n": "2026", "v": "2026"}, {"n": "2025", "v": "2025"}, {"n": "2024", "v": "2024"}, {"n": "2023", "v": "2023"}, {"n": "2022", "v": "2022"}, {"n": "2021", "v": "2021"}, {"n": "2020", "v": "2020"}, {"n": "10年代", "v": "2010_2019"}, {"n": "00年代", "v": "2000_2009"}, {"n": "90年代", "v": "1990_1999"}, {"n": "80年代", "v": "1980_1989"}, {"n": "更早", "v": "0_1979"}],
        "sort": [{"n": "综合", "v": "1"}, {"n": "最新", "v": "2"}, {"n": "最热", "v": "3"}, {"n": "评分", "v": "4"}],
    },
    "2": {
        "category": [{"n": "全部", "v": ""}, {"n": "剧情", "v": "剧情"}, {"n": "爱情", "v": "爱情"}, {"n": "喜剧", "v": "喜剧"}, {"n": "犯罪", "v": "犯罪"}, {"n": "悬疑", "v": "悬疑"}, {"n": "古装", "v": "古装"}, {"n": "动作", "v": "动作"}, {"n": "家庭", "v": "家庭"}, {"n": "惊悚", "v": "惊悚"}, {"n": "奇幻", "v": "奇幻"}, {"n": "美剧", "v": "美剧"}, {"n": "科幻", "v": "科幻"}, {"n": "历史", "v": "历史"}, {"n": "战争", "v": "战争"}, {"n": "韩剧", "v": "韩剧"}, {"n": "武侠", "v": "武侠"}, {"n": "言情", "v": "言情"}, {"n": "恐怖", "v": "恐怖"}, {"n": "冒险", "v": "冒险"}, {"n": "都市", "v": "都市"}, {"n": "职场", "v": "职场"}],
        "area": [{"n": "地区", "v": ""}, {"n": "大陆", "v": "中国大陆"}, {"n": "香港", "v": "中国香港"}, {"n": "韩国", "v": "韩国"}, {"n": "美国", "v": "美国"}, {"n": "日本", "v": "日本"}, {"n": "法国", "v": "法国"}, {"n": "英国", "v": "英国"}, {"n": "德国", "v": "德国"}, {"n": "台湾", "v": "中国台湾"}, {"n": "泰国", "v": "泰国"}, {"n": "印度", "v": "印度"}, {"n": "其他", "v": "其他"}],
        "language": [{"n": "全部", "v": ""}, {"n": "国语", "v": "国语"}, {"n": "粤语", "v": "粤语"}, {"n": "英语", "v": "英语"}, {"n": "日语", "v": "日语"}, {"n": "韩语", "v": "韩语"}, {"n": "法语", "v": "法语"}, {"n": "其他", "v": "其他"}],
        "year": [{"n": "全部", "v": ""}, {"n": "2026", "v": "2026"}, {"n": "2025", "v": "2025"}, {"n": "2024", "v": "2024"}, {"n": "2023", "v": "2023"}, {"n": "2022", "v": "2022"}, {"n": "2021", "v": "2021"}, {"n": "2020", "v": "2020"}, {"n": "10年代", "v": "2010_2019"}, {"n": "00年代", "v": "2000_2009"}, {"n": "90年代", "v": "1990_1999"}, {"n": "80年代", "v": "1980_1989"}, {"n": "更早", "v": "0_1979"}],
        "sort": [{"n": "综合", "v": "1"}, {"n": "最新", "v": "2"}, {"n": "最热", "v": "3"}, {"n": "评分", "v": "4"}],
    },
    "3": {
        "category": [{"n": "全部", "v": ""}, {"n": "动态漫画", "v": "动态漫画"}, {"n": "剧情", "v": "剧情"}, {"n": "动画", "v": "动画"}, {"n": "喜剧", "v": "喜剧"}, {"n": "冒险", "v": "冒险"}, {"n": "动作", "v": "动作"}, {"n": "奇幻", "v": "奇幻"}, {"n": "科幻", "v": "科幻"}, {"n": "儿童", "v": "儿童"}, {"n": "搞笑", "v": "搞笑"}, {"n": "爱情", "v": "爱情"}, {"n": "家庭", "v": "家庭"}, {"n": "短片", "v": "短片"}, {"n": "热血", "v": "热血"}, {"n": "益智", "v": "益智"}, {"n": "悬疑", "v": "悬疑"}, {"n": "经典", "v": "经典"}, {"n": "校园", "v": "校园"}, {"n": "Anime", "v": "Anime"}, {"n": "运动", "v": "运动"}, {"n": "亲子", "v": "亲子"}, {"n": "青春", "v": "青春"}, {"n": "恋爱", "v": "恋爱"}, {"n": "武侠", "v": "武侠"}, {"n": "惊悚", "v": "惊悚"}],
        "area": [{"n": "全部", "v": ""}, {"n": "日本", "v": "日本"}, {"n": "大陆", "v": "中国大陆"}, {"n": "台湾", "v": "中国台湾"}, {"n": "美国", "v": "美国"}, {"n": "香港", "v": "中国香港"}, {"n": "韩国", "v": "韩国"}, {"n": "英国", "v": "英国"}, {"n": "法国", "v": "法国"}, {"n": "德国", "v": "德国"}, {"n": "印度", "v": "印度"}, {"n": "泰国", "v": "泰国"}, {"n": "丹麦", "v": "丹麦"}, {"n": "瑞典", "v": "瑞典"}, {"n": "巴西", "v": "巴西"}, {"n": "加拿大", "v": "加拿大"}, {"n": "俄罗斯", "v": "俄罗斯"}, {"n": "意大利", "v": "意大利"}, {"n": "比利时", "v": "比利时"}, {"n": "爱尔兰", "v": "爱尔兰"}, {"n": "西班牙", "v": "西班牙"}, {"n": "澳大利亚", "v": "澳大利亚"}, {"n": "其他", "v": "其他"}],
        "language": [{"n": "全部", "v": ""}, {"n": "国语", "v": "国语"}, {"n": "粤语", "v": "粤语"}, {"n": "英语", "v": "英语"}, {"n": "日语", "v": "日语"}, {"n": "韩语", "v": "韩语"}, {"n": "法语", "v": "法语"}, {"n": "其他", "v": "其他"}],
        "year": [{"n": "全部", "v": ""}, {"n": "2026", "v": "2026"}, {"n": "2025", "v": "2025"}, {"n": "2024", "v": "2024"}, {"n": "2023", "v": "2023"}, {"n": "2022", "v": "2022"}, {"n": "2021", "v": "2021"}, {"n": "2020", "v": "2020"}, {"n": "10年代", "v": "2010_2019"}, {"n": "00年代", "v": "2000_2009"}, {"n": "90年代", "v": "1990_1999"}, {"n": "80年代", "v": "1980_1989"}, {"n": "更早", "v": "0_1979"}],
        "sort": [{"n": "综合", "v": "1"}, {"n": "最新", "v": "2"}, {"n": "最热", "v": "3"}, {"n": "评分", "v": "4"}],
    },
    "4": {
        "category": [{"n": "全部", "v": ""}, {"n": "纪录", "v": "纪录"}, {"n": "真人秀", "v": "真人秀"}, {"n": "记录", "v": "记录"}, {"n": "脱口秀", "v": "脱口秀"}, {"n": "剧情", "v": "剧情"}, {"n": "历史", "v": "历史"}, {"n": "喜剧", "v": "喜剧"}, {"n": "传记", "v": "传记"}, {"n": "相声", "v": "相声"}, {"n": "节目", "v": "节目"}, {"n": "歌舞", "v": "歌舞"}, {"n": "冒险", "v": "冒险"}, {"n": "运动", "v": "运动"}, {"n": "Season", "v": "Season"}, {"n": "犯罪", "v": "犯罪"}, {"n": "短片", "v": "短片"}, {"n": "搞笑", "v": "搞笑"}, {"n": "晚会", "v": "晚会"}],
        "area": [{"n": "全部", "v": ""}, {"n": "大陆", "v": "中国大陆"}, {"n": "香港", "v": "中国香港"}, {"n": "台湾", "v": "中国台湾"}, {"n": "美国", "v": "美国"}, {"n": "日本", "v": "日本"}, {"n": "韩国", "v": "韩国"}, {"n": "其他", "v": "其他"}],
        "language": [{"n": "全部", "v": ""}, {"n": "国语", "v": "国语"}, {"n": "粤语", "v": "粤语"}, {"n": "英语", "v": "英语"}, {"n": "日语", "v": "日语"}, {"n": "韩语", "v": "韩语"}, {"n": "法语", "v": "法语"}, {"n": "其他", "v": "其他"}],
        "year": [{"n": "全部", "v": ""}, {"n": "2026", "v": "2026"}, {"n": "2025", "v": "2025"}, {"n": "2024", "v": "2024"}, {"n": "2023", "v": "2023"}, {"n": "2022", "v": "2022"}, {"n": "2021", "v": "2021"}, {"n": "2020", "v": "2020"}, {"n": "10年代", "v": "2010_2019"}, {"n": "00年代", "v": "2000_2009"}, {"n": "90年代", "v": "1990_1999"}, {"n": "80年代", "v": "1980_1989"}, {"n": "更早", "v": "0_1979"}],
        "sort": [{"n": "综合", "v": "1"}, {"n": "最新", "v": "2"}, {"n": "最热", "v": "3"}, {"n": "评分", "v": "4"}],
    },
    "6": {
        "category": [{"n": "类型", "v": ""}, {"n": "王爷太子", "v": "王爷太子"}, {"n": "霸道总裁", "v": "霸道总裁"}, {"n": "屌丝逆袭", "v": "屌丝逆袭"}, {"n": "赘婿系列", "v": "赘婿系列"}, {"n": "重生系列", "v": "重生系列"}, {"n": "穿越短剧", "v": "穿越短剧"}, {"n": "美女总裁", "v": "美女总裁"}, {"n": "娇妻系列", "v": "娇妻系列"}, {"n": "龙王系列", "v": "龙王系列"}, {"n": "都市言情", "v": "都市言情"}, {"n": "逆袭", "v": "逆袭"}, {"n": "甜宠", "v": "甜宠"}, {"n": "虐恋", "v": "虐恋"}, {"n": "穿越", "v": "穿越"}, {"n": "重生", "v": "重生"}, {"n": "剧情", "v": "剧情"}, {"n": "科幻", "v": "科幻"}, {"n": "武侠", "v": "武侠"}, {"n": "爱情", "v": "爱情"}, {"n": "动作", "v": "动作"}, {"n": "战争", "v": "战争"}, {"n": "冒险", "v": "冒险"}, {"n": "其它", "v": "其它"}],
        "sort": [{"n": "综合", "v": "1"}, {"n": "最新", "v": "2"}, {"n": "最热", "v": "3"}],
    },
}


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
_HOME_VOD_CACHE = {"data": None, "warming": False}   # 首页推荐流后台预热缓存

# 分类总数实测快照 (2026-12-14 游标倍增+二分实测; 真机首屏秒回精确值, 杜绝数量少非常多;
# 后台探测成功会自动更新, 网站增删片实时自愈): {tid: (total, pagecount, tail)}
_SITE_STATS = {
    "1": (90316, 4301, 16),   # 电影
    "2": (38119, 1816, 4),    # 连续剧
    "3": (19735, 940, 16),    # 动漫
    "4": (23331, 1111, 21),   # 综艺纪录
    "6": (92119, 4387, 13),   # 短剧
}
# 热门子集筛选数量实测快照 (游标二分实测 2026-12-14; 真机首屏带筛选零网络秒回精确值;
# 后台探测持续自愈). key = "tid|category=名", value = (total, pagecount)
_SUBSET_STATS = {
    "1|category=喜剧": (16625, 792),  # 喜剧
    "1|category=剧情": (37186, 1771),  # 剧情
    "1|category=动作": (11646, 555),  # 动作
    "1|category=爱情": (10881, 519),  # 爱情
    "1|category=科幻": (4027, 192),  # 科幻
    "1|category=恐怖": (7347, 350),  # 恐怖
    "1|category=悬疑": (5055, 241),  # 悬疑
    "1|category=奇幻": (4243, 203),  # 奇幻
    "1|category=冒险": (4416, 211),  # 冒险
    "1|category=战争": (2490, 119),  # 战争
    "1|category=历史": (1901, 91),  # 历史
    "1|category=古装": (1670, 80),  # 古装
    "1|category=家庭": (2667, 127),  # 家庭
    "1|category=惊悚": (9501, 453),  # 惊悚
    "1|category=犯罪": (6403, 305),  # 犯罪
    "2|category=剧情": (19368, 923),  # 剧情
    "2|category=爱情": (7861, 375),  # 爱情
    "2|category=喜剧": (5903, 282),  # 喜剧
    "2|category=悬疑": (3828, 183),  # 悬疑
    "2|category=古装": (2411, 115),  # 古装
    "2|category=动作": (1910, 91),  # 动作
    "2|category=家庭": (1664, 80),  # 家庭
    "2|category=都市": (107, 6),  # 都市
    "2|category=韩剧": (220, 11),  # 韩剧
    "2|category=美剧": (200, 10),  # 美剧
    "3|category=剧情": (1902, 91),  # 剧情
    "3|category=喜剧": (2049, 98),  # 喜剧
    "3|category=动作": (1452, 70),  # 动作
    "3|category=爱情": (575, 28),  # 爱情
    "3|category=科幻": (1358, 65),  # 科幻
    "3|category=奇幻": (1927, 92),  # 奇幻
    "3|category=冒险": (1725, 83),  # 冒险
    "4|category=综艺": (1395, 67),  # 综艺
    "4|category=纪录片": (9604, 458),  # 纪录片
    "4|category=真人秀": (5190, 248),  # 真人秀
    "4|category=脱口秀": (687, 33),  # 脱口秀
    "6|category=剧情": (211, 11),  # 剧情
    "6|category=爱情": (13941, 664),  # 爱情
    "6|category=喜剧": (1398, 67),  # 喜剧
    "6|category=悬疑": (5658, 270),  # 悬疑
    "6|category=逆袭": (5065, 242),  # 逆袭
    # ---- 地区/语言/年份维度实测 (并发游标二分) ----
    "1|area=中国台湾": (1897, 91),
    "1|area=中国大陆": (19866, 946),
    "1|area=中国香港": (5341, 255),
    "1|area=日本": (7931, 378),
    "1|area=美国": (28685, 1366),
    "1|area=韩国": (2598, 124),
    "1|language=国语": (4719, 225),
    "1|language=日语": (8343, 398),
    "1|language=粤语": (4267, 204),
    "1|language=英语": (38425, 1830),
    "1|language=韩语": (2600, 124),
    "1|year=2022": (3815, 182),
    "1|year=2023": (3749, 179),
    "1|year=2024": (4207, 201),
    "1|year=2025": (4112, 196),
    "1|year=2026": (2425, 116),
    "2|area=中国台湾": (1370, 66),
    "2|area=中国大陆": (13326, 635),
    "2|area=中国香港": (2619, 125),
    "2|area=日本": (3942, 188),
    "2|area=美国": (6848, 327),
    "2|area=韩国": (2689, 129),
    "2|language=国语": (3360, 160),
    "2|language=日语": (3978, 190),
    "2|language=粤语": (2692, 129),
    "2|language=英语": (9776, 466),
    "2|language=韩语": (2651, 127),
    "2|year=2022": (2520, 120),
    "2|year=2023": (2259, 108),
    "2|year=2024": (2190, 105),
    "2|year=2025": (2387, 114),
    "2|year=2026": (2451, 117),
}

def _subset_key(biz):
    """子集筛选缓存键: 只含收窄维度的 tid+值 (sort不改集合, 不进key)"""
    parts = [str(biz.get("channelId", ""))]
    for k in ("category", "area", "language", "year"):
        if biz.get(k):
            parts.append("%s=%s" % (k, biz[k]))
    return "|".join(parts)

def _estimate_total(tid, biz):
    """未命中快照时的估算兜底 (绝不让用户看到21条/1页):
    基于实测占比经验值, 给出接近真实量级的 total 与足够翻页的 pagecount.
    多维度组合按各维度占比连乘 (近似交集). 后台探测成功后会用精确值覆盖."""
    base = _SITE_STATS.get(str(tid), (90000, 4300, 21))[0]
    ratio = 1.0
    # 年份: 单年约占 1/12, 年代(10年代等)约占 1/8
    v = str(biz.get("year") or "")
    if v:
        ratio *= (1.0 / 8) if ("年代" in v or "更早" in v) else (1.0 / 13)
    # 语言: 国语最多, 其他较少
    v = str(biz.get("language") or "")
    if v:
        ratio *= {"国语": 0.55, "粤语": 0.06, "英语": 0.05,
                  "日语": 0.03, "韩语": 0.03, "法语": 0.01}.get(v, 0.04)
    # 地区: 大陆最多
    v = str(biz.get("area") or "")
    if v:
        ratio *= {"中国大陆": 0.30, "中国香港": 0.10, "中国台湾": 0.05,
                  "美国": 0.12, "日本": 0.08, "韩国": 0.04, "法国": 0.02,
                  "英国": 0.02, "德国": 0.02, "泰国": 0.02, "印度": 0.02}.get(v, 0.03)
    # 类型: 用已探明快照反推占比 (若该类型在快照里有数据)
    v = str(biz.get("category") or "")
    if v:
        cat_total = None
        for key, val in _SUBSET_STATS.items():
            if key.startswith(str(tid) + "|") and ("category=" + v) in key \
               and key.count("=") == 1:
                cat_total = val[0]
                break
        if cat_total:
            ratio *= (float(cat_total) / max(base, 1))
        else:
            ratio *= 0.10
    total = max(int(base * ratio), 21)
    return total, max(1, (total + 20) // 21)

# 增量自愈探测节流: 各分类上次"末页快检"时间戳 (秒), 120s 内不重复
_QUICK_TS = {}

_TOTAL_CACHE = {}      # {(key): (ts, total, pagecount)}
_EP_CACHE = {}         # {(siteId, episodeVodId): (ts, episodes[])}
_URL_CACHE = {}        # {epId: (ts, playUrl)}
_EP_META = {}          # {epId: (vodId, siteNum)} 播放页 SSR 直链构造用
_GW_SPEED = {"rank": [], "ts": 0}   # 网关测速排序 [(url, latency), ...]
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
        t0 = time.time()
        for i in range(5000000):
            h = hashlib.sha1((const + str(i)).encode()).digest()
            if h[n1] == b0 and h[n1 + 1] == b1:
                val = prefix.split("=", 1)[1] + const + str(i) if "=" in prefix \
                    else prefix + const + str(i)
                return val
            if time.time() - t0 > 2.0:  # 真机弱CPU限时, 防拖死请求
                return None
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
                try:
                    c = _cj.Cookie(
                        version=0, name="cdndefend_js_cookie", value=ck,
                        port=None, port_specified=False,
                        domain="www.ncat21.com", domain_specified=True,
                        domain_initial_dot=False, path="/", path_specified=True,
                        secure=False, expires=None, discard=True,
                        comment=None, comment_url=None, rest={}, rfc2109=False)
                    cj.set_cookie(c)
                except Exception:
                    # 极端兜底: 直接给请求头塞 Cookie
                    req.add_header("Cookie", "cdndefend_js_cookie=" + ck)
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
        # anon 只在 qvfic 域(logic/cache)上 hosting; 从测速排序里滤出这些
        _anon_order = [g for g in _ordered_gws(LOGIC_GW)
                       if ("qvfic" in g or g == LOGIC_GW or g == CACHE_GW)] or \
                      [LOGIC_GW, CACHE_GW]
        for g in _anon_order:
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
        # 网关自动择优: 显式 gw 优先, 其余按测速延迟升序
        gws = _ordered_gws(gw)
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

    def _probe_total(self, biz_base, force=False, upper=None):
        """影片总数实时探测: next 游标倍增+二分找真实页数 (缓存600s)
        total = (pagecount-1)*21 + 末页条数, 与网站库实时一致
        force=True 时忽略缓存强制重探; upper=已知上界页数(子集筛选<=无筛选页数, 省倍增)
        【key 统一】用 _subset_key (去 next/sort), 与主流程读取一致 —— sort 不改集合,
        否则带排序的筛选永远读不到探测结果(历史隐藏BUG).
        """
        now = int(time.time())
        key = _subset_key(biz_base)
        if not force and key in _TOTAL_CACHE:
            ts, total, pc = _TOTAL_CACHE[key]
            if now - ts < 600:
                return total, pc
        per = 21
        if upper and upper > 1:
            # 已知上界: 子集筛选页数必然 <= 无筛选页数, 直接从 [1, upper+1] 二分, 省倍增
            lo, hi = 1, upper + 1
        else:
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

    def _quick_total(self, tid):
        """秒级增量自愈: 只探快照末页+末页+1(约1s)即可发现网站增删片.
        未增长->精确更新尾页总数; 有增长->触发全量二分. 节流120s避免重复.
        数量以 APP(channel API)为准 —— 实测 APP 列表比网页 SSR 缓存更新更及时."""
        now = time.time()
        if now - _QUICK_TS.get(tid, 0) < 120:
            return  # 节流期内跳过
        _QUICK_TS[tid] = now
        if tid not in _SITE_STATS:
            return
        old_total, old_pc, old_tail = _SITE_STATS[tid]
        per = 21
        try:
            d1 = self._channel_page({"channelId": tid, "next": "page=%d" % old_pc})
            tail = len(d1.get("items") or [])
            d2 = self._channel_page({"channelId": tid, "next": "page=%d" % (old_pc + 1)})
            grew = bool(d2.get("items"))
            if not grew:
                # 无增长: 按当前尾页精确刷新(修复增删片导致的尾数偏差)
                new_total = (old_pc - 1) * per + tail if old_pc > 1 else tail
                _SITE_STATS[tid] = (max(new_total, 0), old_pc, tail)
                key = _subset_key({"channelId": tid})
                _TOTAL_CACHE[key] = (int(now), new_total, old_pc)
                self.log("quick %s: %d -> %d (尾%d)" % (tid, old_total, new_total, tail))
            else:
                # 有增长: 末页已溢出. 线性小步快探(最多8页), 绝不全量二分
                # (二分4000+页要十几轮请求, 后台线程慢且浪费).
                pc = old_pc + 1
                last_tail = 0
                for _ in range(8):
                    dd = self._channel_page({"channelId": tid,
                                             "next": "page=%d" % pc})
                    tt = len(dd.get("items") or [])
                    if not tt:
                        pc -= 1
                        break
                    last_tail = tt
                    pc += 1
                total = (pc - 1) * per + (last_tail or tail)
                _SITE_STATS[tid] = (total, pc, last_tail or tail)
                key = _subset_key({"channelId": tid})
                _TOTAL_CACHE[key] = (int(now), total, pc)
                self.log("quick %s 增长: %d -> %d (%d页)" % (tid, old_total, total, pc))
        except Exception as e:
            _QUICK_TS[tid] = 0  # 失败则下次重试
            self.log("quick %s FAIL: %s" % (tid, e))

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
        # 用网站 5 分类实测快照, 维度名/显示名/值/顺序与网站逐项一致 (真机首屏零网络).
        _NAMES = {"category": "类型", "area": "地区", "language": "语言",
                  "year": "年份", "sort": "排序"}
        _ORDER = ["category", "area", "language", "year", "sort"]
        result = {}
        for tid, dims in _FILTERS_SNAPSHOT.items():
            result[tid] = [{"key": k, "name": _NAMES[k], "value": dims[k]}
                           for k in _ORDER if k in dims]
        return result

    # ===================== 生命周期 =====================
    def homeContent(self, filter=False):
        # 【真机首屏铁律】零网络秒回: 壳子同步调用本方法, 绝不在首屏串行发网络请求.
        # 旧版在此同步调 _build_filters_live() -> 5 分类逐个过 PoW 盾(每个 500 万次
        # sha1 穷举), 弱 CPU 电视盒子必然超时 -> 壳子判空 -> 分类导航整行不显示.
        # 首屏只用内置实测筛选表(零网络, 秒回), 实时筛选放后台线程惰性预热缓存,
        # 下次进首页再命中, 既不阻塞首屏又保持与网站一致.
        # 实时缓存命中(后台预热成功)用实时值, 否则用实测快照(与网站一致)
        live = _FILTERS_CACHE.get("data")
        fl = live if live else self._fallback_filters()
        if not live:
            try:
                threading.Thread(target=self._warm_filters, daemon=True).start()
            except Exception:
                pass
        return {"class": CLASSES, "filters": fl}

    def _warm_filters(self):
        """后台惰性预热实时筛选 (不阻塞首屏; 真机子线程若 fetch 失效则沿用内置表)"""
        try:
            d = self._build_filters_live()
            if d:
                _FILTERS_CACHE["data"] = d
                _FILTERS_CACHE["ts"] = int(time.time())
                self.log("filters warm done")
        except Exception:
            pass

    def homeVideoContent(self):
        """首页推荐: 各分类最新一页聚合 (与网站首页同源数据)
        【真机铁律】首屏不能同步跑 5 个分类请求(本地就要 6s+, 弱 CPU 必超时).
        缓存命中秒回; 未命中则后台预热, 首屏返回空列表(壳子不阻塞, 分类导航照常显示)."""
        now = time.time()
        ent = _HOME_VOD_CACHE.get("data")
        if ent and now - ent[0] < 600 and ent[1]:
            return {"list": ent[1]}
        if not _HOME_VOD_CACHE.get("warming"):
            _HOME_VOD_CACHE["warming"] = True
            try:
                threading.Thread(target=self._warm_home, daemon=True).start()
            except Exception:
                _HOME_VOD_CACHE["warming"] = False
        return {"list": list(ent[1]) if ent and ent[1] else []}

    def _warm_home(self):
        """后台预热首页推荐流 (不阻塞首屏)"""
        videos = []
        seen = set()
        try:
            for c in CLASSES:
                try:
                    d = self._channel_page({"channelId": c["type_id"],
                                             "next": "page=1"})
                    for it in (d.get("items") or []):
                        if it.get("id") in seen:
                            continue
                        seen.add(it.get("id"))
                        videos.append(self._card(it))
                except Exception:
                    continue
                if len(videos) >= 40:
                    break
        finally:
            _HOME_VOD_CACHE["data"] = (time.time(), videos[:60])
            _HOME_VOD_CACHE["warming"] = False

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

    def _categoryContent_inner(self, tid, pg, filter, extend):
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
                # ---- 末页精确锁定(无条件与APP一致的核心) ----
                # APP 在真实末页返回 next='' —— 这是源站唯一明确告知边界的地方.
                # 用户翻到末页时, 立即用 (page-1)*21+本页条数 算出该筛选组合的
                # 精确总数, 回写缓存与快照. 零探测/零后台线程/不受限流影响,
                # 网站增删片立即反映 → 影片数量与APP逐片一致.
                if not d.get("next") and videos:
                    _last_total = (page - 1) * 21 + len(videos) if page > 1 else len(videos)
                    _lk = _subset_key(biz)
                    _TOTAL_CACHE[_lk] = (int(time.time()), _last_total, page)
                    # 无筛选组合同步刷新分类基线快照, 筛选组合刷新子集快照
                    if not any(k in biz for k in ("category", "area",
                                                  "language", "year")) and tid in _SITE_STATS:
                        _SITE_STATS[tid] = (_last_total, page, len(videos))
                    else:
                        _SUBSET_STATS[_lk] = (_last_total, page)
                    self.log("last-page lock %s: %d 条 / %d 页" % (_lk, _last_total, page))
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
        # ---- 总数: 快照秒回 + 同步探测, 真机绝不依赖后台线程出数量 ----
        # 关键实测: sort(排序)不改变影片集合(连续剧默认/最新/最热末页均1816页),
        #   故"纯sort筛选"数量 == 无筛选快照, 直接秒回精确值;
        # 真实子集筛选(category/area/language/year)会减少影片:
        #   缓存优先; 未命中则同步二分探测(已知上界=无筛选页数, 省倍增, 真机可靠).
        # 【统一 key】去 next/sort(sort不改集合), 与 _probe_total / 末页锁定一致.
        # 旧版主流程 key 含 sort、探测 key 去 sort → 两者永不匹配,
        # 导致带排序组合的精确探测结果白白丢弃(隐藏BUG).
        key = _subset_key(biz)
        subset = any(k in biz for k in ("category", "area", "language", "year"))
        ent = _TOTAL_CACHE.get(key)
        hit_cache = bool(ent and time.time() - ent[0] < 600)
        if not subset and tid in _SITE_STATS:
            # 无筛选/纯sort: sort不改集合, 用实测快照秒回(数量以APP为准).
            # 【铁律】列表返回绝不能被数量探测阻塞! 增量快检放后台线程,
            # 真机子线程失效也无妨——快照已保底, 数量不会少; 同步探测会让
            # 短剧等大分类(二分4000+页)超时被壳子判空("这里什么都没有").
            total, pagecount, _tail = _SITE_STATS[tid]
            if page == 1 and not hit_cache:
                try:
                    threading.Thread(target=self._quick_total,
                                     args=(tid,), daemon=True).start()
                except Exception:
                    pass
        elif subset:
            # 真实子集筛选: 【铁律】列表绝不阻塞于数量探测!
            # 命中实测快照/缓存则秒回精确值; 未命中先用本页条数兜底让列表秒开,
            # 探测一律放后台线程(真机失效也无妨, 快照/缓存保底, 数量不会少).
            # 旧版同步二分(本地喜剧2.3s/剧情6s)在真机弱CPU超时→壳子判空→列表全空,
            # 与短剧陷阱144同源, 只是这次栽在带筛选的组合上.
            snap = _SUBSET_STATS.get(_subset_key(biz))
            if hit_cache:
                total, pagecount = ent[1], ent[2]
            elif snap:
                total, pagecount = snap[0], snap[1]
            else:
                # 未命中快照: 用维度占比估算量级 + 足够翻页, 绝不让用户看到
                # "21条/1页"(那会让人以为网站只有21部, 且翻不了页=少非常多).
                total, pagecount = _estimate_total(tid, biz)
                total = max(total, len(videos))
            # 后台探测自愈: 去掉 sort(sort不改集合), 用无筛选页数做上界
            if not hit_cache:
                probe_biz = {k: v for k, v in biz.items()
                             if k not in ("next", "sort")}
                upper = _SITE_STATS.get(tid, (0, 4096, 0))[1]
                try:
                    threading.Thread(target=self._probe_total,
                                     args=(probe_biz, True, upper),
                                     daemon=True).start()
                except Exception:
                    pass
        return {
            "list": videos, "page": page, "pagecount": max(pagecount, 1),
            "limit": len(videos) or 21, "total": max(total, len(videos)),
        }

    def categoryContent(self, tid, pg, filter, extend):
        """顶层兜底: 任何异常都强制变成可见诊断卡, 绝不静默空屏"""
        try:
            return self._categoryContent_inner(tid, pg, filter, extend)
        except Exception as e:
            _DIAG["category异常"] = repr(e)[:150]
            self.log("categoryContent EXCEPTION: %s" % e)
            try:
                cards = self._diag_cards()
            except Exception:
                cards = [{"vod_id": "ncat_diag",
                          "vod_name": "【诊断】" + repr(e)[:120],
                          "vod_pic": "", "vod_remarks": "ncat21"}]
            return {"list": cards, "page": 1, "pagecount": 1,
                    "limit": 1, "total": 1}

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

    def _ssr_meta(self, html, vod_id):
        """从 SSR 详情页解析元数据 (APP API 失败时兜底, 与网页显示完全一致)"""
        out = {}
        if not html:
            return out
        def clean(x):
            x = re.sub(r"<[^>]+>", " ", x)
            return re.sub(r"\s+", " ", unescape(x)).strip()
        hm = _RE_H1.search(html)
        if hm:
            out["name"] = clean(hm.group(1))
        sm = _RE_SUMMARY.search(html)
        if sm:
            out["content"] = clean(sm.group(1))
        pm = re.search(r'data-original="([^"]+)"', html)
        if pm:
            p = pm.group(1)
            if p.startswith("/"):
                p = "https://www.ncat21.com" + p  # SSR 相对路径 -> 绝对
            out["pic"] = p
        for side, main in _RE_DETAIL_ROW.findall(html):
            s, v = clean(side), clean(main)
            if s == "导演":
                out["director"] = v
            elif s == "演员":
                out["actor"] = v
            elif s == "首映":
                out["year"] = v[:4]
                out["pubdate"] = v
            elif s == "备注":
                out["remark"] = v
        return out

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

        # --- SSR 详情页 (网页同源: 元数据 + 线路 + 剧集, 零加密, 真机稳) ---
        html = self._ssr_get("%s/detail/%s.html" % (self.site_url, vod_id), timeout=12)
        smeta = self._ssr_meta(html, vod_id)

        # --- APP 数据 (优先, 补充 score/area/lang 等 SSR 无的字段) ---
        obj = self._api("/v2/vod/detail.capi", {"vodId": int(vod_id)}, gw=CACHE_GW)
        d = (obj.get("data") or {}) if obj.get("code") == 200 else {}

        # APP 失败时全部回落 SSR (真机 APP 网关不通也能出详情)
        name = self._clean(d.get("title") or "") or smeta.get("name") or vod_id
        pic = self._pic_url(d) or smeta.get("pic", "")
        content = self._clean(d.get("summary") or "") or smeta.get("content", "")
        actor = ", ".join(a.get("name", "") for a in (d.get("actors") or []) if a.get("name")) \
            or smeta.get("actor", "")
        director = ", ".join(a.get("name", "") for a in (d.get("directors") or []) if a.get("name")) \
            or smeta.get("director", "")
        # APP 的 year/area/language/labels 可能是 dict 或 dict 列表, 统一取 name/id
        def _nm(x):
            if isinstance(x, dict):
                return str(x.get("name") or x.get("id") or "")
            return str(x or "")
        def _join_names(x):
            if isinstance(x, dict):
                x = [x]
            return " ".join(_nm(a) for a in (x or []) if _nm(a))
        raw_year = d.get("year")
        if isinstance(raw_year, dict):
            raw_year = raw_year.get("name") or raw_year.get("id")
        vod_year = str(raw_year or "") or smeta.get("year", "")
        vod_area = _join_names(d.get("area"))
        vod_lang = _join_names(d.get("language"))
        vod_type = _join_names(d.get("labels"))
        _score = d.get("score") or d.get("scoreText") or ""
        score = "" if str(_score) in ("0", "0.0", "0.00", "") else str(_score)
        vod_alias = self._clean(d.get("shareText") or "")
        remark = str(d.get("bottomLabel") or d.get("topLeftLabel") or "").strip() \
            or smeta.get("remark", "")

        # 仅缓存 detail 内嵌的直链 (零额外请求, 详情页秒开; 其余播放时按需并发解析)
        ps = d.get("playSources") or []
        _now_ts = int(time.time())
        for s in ps:
            for e in (s.get("list") or []):
                for x in (e.get("playUrls") or []):
                    if x.get("url"):
                        _URL_CACHE[str(e.get("id"))] = (_now_ts, x["url"])
                        break

        # --- SSR: 线路顺序 + 剧集 (与网站 DOM 完全一致) ---
        # epId 全局唯一, 播放时按需解析直链 (并发), 详情页不再预取全部线路
        play_from, play_url = [], []
        matched = 0
        if html:
            labels = [m for m in _RE_SOURCE_LABEL.finditer(html)]
            ep_lists = [_RE_EP_ITEM.findall(x.group(1))
                        for x in _RE_EPISODE_LIST.finditer(html)]
            if labels and ep_lists and len(labels) == len(ep_lists):
                for lm, eps in zip(labels, ep_lists):
                    lb = lm.group(1).strip()
                    eps_out = []
                    for site_num, ep_id, ep_name in eps:
                        # 缓存 epId -> (vodId, siteNum), 供播放页 SSR 直链构造
                        _EP_META[str(ep_id)] = (str(vod_id), str(site_num))
                        eps_out.append("%s$%s" % (self._clean(ep_name) or "正片",
                                                  str(ep_id)))
                    if eps_out:
                        matched += len(eps_out)
                        play_from.append(lb)
                        play_url.append("#".join(eps_out))
        self.log("  SSR线路%d个, 共%d集" % (len(play_from), matched))

        if not play_from:
            # SSR 失败兜底: APP playSources 顺序 (同一后端同源数据)
            for s in ps:
                eps = (s.get("list") or []) or \
                    self._line_eps(vod_id, s.get("siteId"), s.get("episodeVodId"))
                eps_out = ["%s$%s" % (e.get("title") or "正片", e.get("id"))
                           for e in eps if e.get("id")]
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
    # 播放: SSR 播放页内嵌 m3u8 为主 (与网页完全一致, 零签名加密)
    #       APP playUrls 真链兜底 (与 APP 端完全一致)
    # =========================================================
    _RE_PLAYER_M3U8 = re.compile(r'src:\s*"(https?://[^"]+?\.m3u8[^"]*)"', re.I)

    def _ssr_play_url(self, vod_id, site_num, ep_id):
        """抓网页播放页, 抠出内嵌 m3u8 直链 (网页能播=此链能播)。返回 url 或 ''"""
        try:
            page = "%s/play/%s-%s-%s.html" % (
                self.site_url, vod_id, site_num, ep_id)
            html = self._ssr_get(page, timeout=10)
            if not html:
                return ""
            mm = self._RE_PLAYER_M3U8.search(html)
            return mm.group(1) if mm else ""
        except Exception as e:
            self.log("ssr play FAIL: %s" % e)
            return ""

    def playerContent(self, flag, id, vipFlags):
        ep_id = str(id).split("$")[-1].split("|")[-1]
        self.log("player: epId=%s flag=%s" % (ep_id, flag))
        now = int(time.time())
        if ep_id in _URL_CACHE and now - _URL_CACHE[ep_id][0] < 420:
            url = _URL_CACHE[ep_id][1]
            if url:
                return {"parse": 0, "playUrl": "", "url": url,
                        "header": {"User-Agent": UA}}

        url = ""
        # --- 通道1: 网页播放页内嵌直链 (与网页播放完全一致, 零签名/加密/登录) ---
        meta = _EP_META.get(ep_id)
        vod_id, site_num = "", ""
        if meta:
            vod_id, site_num = meta[0], meta[1]
        else:
            vod_id = getattr(self, "_cur_vod", "") or ""
            # siteNum 兜底: 从 flag(线路名) 反查该片线路表
            try:
                html = self._ssr_get("%s/detail/%s.html" % (self.site_url, vod_id),
                                     timeout=10)
                if html:
                    labels = [x.group(1).strip() for x in _RE_SOURCE_LABEL.finditer(html)]
                    ep_lists = [_RE_EP_ITEM.findall(x.group(1))
                                for x in _RE_EPISODE_LIST.finditer(html)]
                    for lb, eps in zip(labels, ep_lists):
                        for sn, eid, nm in eps:
                            _EP_META[str(eid)] = (str(vod_id), str(sn))
                            if str(eid) == ep_id:
                                site_num = str(sn)
            except Exception:
                pass
        if vod_id and site_num:
            url = self._ssr_play_url(vod_id, site_num, ep_id)
            if url:
                self.log("player: SSR直链 OK site=%s" % site_num)
                _URL_CACHE[ep_id] = (now, url)
                return {"parse": 0, "playUrl": "", "url": url,
                        "header": {"User-Agent": UA}}

        # --- 通道2: APP playUrls 兜底 (并发拉全部线路, epId 全局唯一必中) ---
        try:
            if vod_id:
                obj = self._api("/v2/vod/detail.capi", {"vodId": int(vod_id)}, gw=CACHE_GW)
                ps = ((obj.get("data") or {}).get("playSources") or []) \
                    if obj.get("code") == 200 else []
                if ps:
                    line_eps = []
                    try:
                        from concurrent.futures import ThreadPoolExecutor
                        with ThreadPoolExecutor(max_workers=10) as ex:
                            line_eps = list(ex.map(
                                lambda s: (s.get("list") or []) or
                                self._line_eps(vod_id, s.get("siteId"),
                                               s.get("episodeVodId")), ps))
                    except Exception:
                        line_eps = [(s.get("list") or []) or
                                    self._line_eps(vod_id, s.get("siteId"),
                                                   s.get("episodeVodId"))
                                    for s in ps]
                    for eps in line_eps:
                        for e in eps:
                            eid = str(e.get("id"))
                            for x in (e.get("playUrls") or []):
                                if x.get("url"):
                                    _URL_CACHE[eid] = (now, x["url"])
                                    break
                    url = (_URL_CACHE.get(ep_id) or (0, ""))[1]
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
