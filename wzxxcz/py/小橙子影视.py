# -*- coding: utf-8 -*-
"""
瓜子影视 App API 真机探针（TVBox py 壳专用）
================================================
作用：用瓜子影视 App 的私有签名协议，真机打一次 API，把结果以影片卡片形式显示。
      - 首页/搜索里出现「[探针] API 通了」+ 真实片名 -> 正门可用，可全量移植
      - 出现「[探针] 403 / 被拒」-> 真机也走不通，回头死磕网页端

完全零第三方依赖：纯标准库实现 AES-128-CBC + RSA(PKCS1v1.5) + MD5。
TVBox 契约：不覆盖构造、不调 super、getName + init 零网络、三级网络降级。
协议来源：conflux.guazi v2.5.0（maxbo718.github.io/conflux-subscribe）。
"""
import hashlib
import base64
import json
import os
import time
import re

# ---------------- 站点协议常量（来自瓜子 App 客户端 v2.5.0）----------------
GZ_KEY = "aaaabbbbccccdddd"
GZ_IV = "1111222233334444"
GZ_SALT = "&ffddffujhjhgvdvdvdz4Y!s!2br"
GZ_APPVER = "2026033001"
GZ_APIVER = "3.0.6.3"
GZ_PKGNAME = "com.jfm202203"
GZ_CODE = "GZ0520"
GZ_UA = "Phenomara/1 CFNetwork/3896.200.61 Darwin/27.2.0"

# RSA 密钥（大整数，硬编码避免真机做 DER 解析出错）
# 发送加密：公钥 (n, e)；响应解密：另一把私钥 (n, d) —— 两者 MODULUS 本就不同，属混合设计
PUB_N = 105436873248803965023530721385035229382880498514429006817781625587494285562394356452874138250028393651724032570750921044364711080039916729251413347608773869529325676943160438561348472980077332920142396905950069168884064357366713538598789176849726279381447939109431741330277065566770783032899752571391469791211
PUB_E = 65537
PRIV_N = 98997477028516819095093164368588084560944248791815064310855650135871236290437734529175999034938766970061925207683977944562334614038671607577327267224224652669760767882283177620494019114148353511283204942452740324691955034287623190484691624518498409526901448406297868883631347415287390921433047807156878983387
PRIV_D = 77802829727189027332832881028556355698246707634942501219081299356061215746452934291464958821635963372751415532401101179679076043008923506109187454806459159397741884339839336090150419574944562273729391591219911766320481284203942211389096752595554676330108302347287753260439620144752926883903701646454548475953

# 域名池（内置 + 远程动态，作者靠 GitHub 持续换被封域名）
GZ_HOSTS = [
    "https://api.sef5w7.com", "https://api.mxtxqe.com", "https://sdapi.u4gdp3.com",
    "https://sdapi.4zu76s.com", "https://sdapi.re3k7n.com", "https://api.8b42w67.com",
    "https://api.4pmyvfz.com", "https://sdapi.s3432pr.com", "https://sdapi.q5sn3gk.com",
    "https://apinew.qwepe.com",
]
GZ_THIRD = "https://raw.githubusercontent.com/tdopops/jiafeimao/main/0103/jfm-ios-prod.json"
THIRD_AES_KEY = "m4nQCskrndxTCULX"
THIRD_AES_IV = "92ilxgNlcweTTfvG"

# ---------------- 纯标准库 AES-128 ----------------
_SBOX = [
    0x63,0x7c,0x77,0x7b,0xf2,0x6b,0x6f,0xc5,0x30,0x01,0x67,0x2b,0xfe,0xd7,0xab,0x76,
    0xca,0x82,0xc9,0x7d,0xfa,0x59,0x47,0xf0,0xad,0xd4,0xa2,0xaf,0x9c,0xa4,0x72,0xc0,
    0xb7,0xfd,0x93,0x26,0x36,0x3f,0xf7,0xcc,0x34,0xa5,0xe5,0xf1,0x71,0xd8,0x31,0x15,
    0x04,0xc7,0x23,0xc3,0x18,0x96,0x05,0x9a,0x07,0x12,0x80,0xe2,0xeb,0x27,0xb2,0x75,
    0x09,0x83,0x2c,0x1a,0x1b,0x6e,0x5a,0xa0,0x52,0x3b,0xd6,0xb3,0x29,0xe3,0x2f,0x84,
    0x53,0xd1,0x00,0xed,0x20,0xfc,0xb1,0x5b,0x6a,0xcb,0xbe,0x39,0x4a,0x4c,0x58,0xcf,
    0xd0,0xef,0xaa,0xfb,0x43,0x4d,0x33,0x85,0x45,0xf9,0x02,0x7f,0x50,0x3c,0x9f,0xa8,
    0x51,0xa3,0x40,0x8f,0x92,0x9d,0x38,0xf5,0xbc,0xb6,0xda,0x21,0x10,0xff,0xf3,0xd2,
    0xcd,0x0c,0x13,0xec,0x5f,0x97,0x44,0x17,0xc4,0xa7,0x7e,0x3d,0x64,0x5d,0x19,0x73,
    0x60,0x81,0x4f,0xdc,0x22,0x2a,0x90,0x88,0x46,0xee,0xb8,0x14,0xde,0x5e,0x0b,0xdb,
    0xe0,0x32,0x3a,0x0a,0x49,0x06,0x24,0x5c,0xc2,0xd3,0xac,0x62,0x91,0x95,0xe4,0x79,
    0xe7,0xc8,0x37,0x6d,0x8d,0xd5,0x4e,0xa9,0x6c,0x56,0xf4,0xea,0x65,0x7a,0xae,0x08,
    0xba,0x78,0x25,0x2e,0x1c,0xa6,0xb4,0xc6,0xe8,0xdd,0x74,0x1f,0x4b,0xbd,0x8b,0x8a,
    0x70,0x3e,0xb5,0x66,0x48,0x03,0xf6,0x0e,0x61,0x35,0x57,0xb9,0x86,0xc1,0x1d,0x9e,
    0xe1,0xf8,0x98,0x11,0x69,0xd9,0x8e,0x94,0x9b,0x1e,0x87,0xe9,0xce,0x55,0x28,0xdf,
    0x8c,0xa1,0x89,0x0d,0xbf,0xe6,0x42,0x68,0x41,0x99,0x2d,0x0f,0xb0,0x54,0xbb,0x16,
]
_INV_SBOX = [0] * 256
for _i, _v in enumerate(_SBOX):
    _INV_SBOX[_v] = _i
_RCON = [0x00,0x01,0x02,0x04,0x08,0x10,0x20,0x40,0x80,0x1b,0x36]


def _xtime(a):
    return ((a << 1) ^ 0x1b) & 0xff if a & 0x80 else (a << 1) & 0xff


def _key_expand(key):
    w = [list(key[i * 4:i * 4 + 4]) for i in range(4)]
    for i in range(4, 44):
        temp = w[i - 1][:]
        if i % 4 == 0:
            temp = temp[1:] + temp[:1]
            temp = [_SBOX[b] for b in temp]
            temp[0] ^= _RCON[i // 4]
        w.append([w[i - 4][j] ^ temp[j] for j in range(4)])
    flat = []
    for rnd in range(11):
        flat.append(w[rnd * 4] + w[rnd * 4 + 1] + w[rnd * 4 + 2] + w[rnd * 4 + 3])
    return flat


def _encrypt_block(block, ks):
    s = list(block)
    for i in range(16):
        s[i] ^= ks[0][i]
    for rnd in range(1, 11):
        s = [_SBOX[b] for b in s]
        t = s[1]; s[1]=s[5]; s[5]=s[9]; s[9]=s[13]; s[13]=t
        t = s[2]; s[2]=s[10]; s[10]=t; t = s[6]; s[6]=s[14]; s[14]=t
        t = s[15]; s[15]=s[11]; s[11]=s[7]; s[7]=s[3]; s[3]=t
        if rnd < 10:
            for c in range(0, 16, 4):
                a0,a1,a2,a3 = s[c],s[c+1],s[c+2],s[c+3]
                x = a0 ^ a1 ^ a2 ^ a3
                s[c]   ^= x ^ _xtime(a0 ^ a1)
                s[c+1] ^= x ^ _xtime(a1 ^ a2)
                s[c+2] ^= x ^ _xtime(a2 ^ a3)
                s[c+3] ^= x ^ _xtime(a3 ^ a0)
        for i in range(16):
            s[i] ^= ks[rnd][i]
    return bytes(s)


def _gmul(x, y):
    # GF(2^8) 乘法：按 y 的二进制位累加（对齐源包 gmul）
    r = 0
    while y:
        if y & 1:
            r ^= x
        x = _xtime(x)
        y >>= 1
    return r & 0xff


def _decrypt_block(block, ks):
    # 1:1 对齐源包 decryptBlock：逆ShiftRows -> InvSubBytes -> AddRoundKey -> 逆MixColumns
    s = list(block)
    for i in range(16):
        s[i] ^= ks[10][i]
    for rnd in range(9, -1, -1):
        t = s[13]; s[13]=s[9]; s[9]=s[5]; s[5]=s[1]; s[1]=t
        t = s[2]; s[2]=s[10]; s[10]=t; t = s[6]; s[6]=s[14]; s[14]=t
        t = s[3]; s[3]=s[7]; s[7]=s[11]; s[11]=s[15]; s[15]=t
        s = [_INV_SBOX[b] for b in s]
        for i in range(16):
            s[i] ^= ks[rnd][i]
        if rnd > 0:
            for c in range(0, 16, 4):
                a0,a1,a2,a3 = s[c],s[c+1],s[c+2],s[c+3]
                s[c]   = _gmul(a0,14) ^ _gmul(a1,11) ^ _gmul(a2,13) ^ _gmul(a3,9)
                s[c+1] = _gmul(a0,9)  ^ _gmul(a1,14) ^ _gmul(a2,11) ^ _gmul(a3,13)
                s[c+2] = _gmul(a0,13) ^ _gmul(a1,9)  ^ _gmul(a2,14) ^ _gmul(a3,11)
                s[c+3] = _gmul(a0,11) ^ _gmul(a1,13) ^ _gmul(a2,9)  ^ _gmul(a3,14)
    return bytes(s)


def aes_encrypt_hex(text, key=GZ_KEY, iv=GZ_IV):
    kb = key.encode('utf-8'); ib = iv.encode('utf-8')
    ks = _key_expand(kb)
    data = text.encode('utf-8')
    padn = 16 - len(data) % 16
    data += bytes([padn]) * padn
    prev = ib
    out = b''
    for i in range(0, len(data), 16):
        chunk = data[i:i+16]
        blk = bytes(chunk[j] ^ prev[j] for j in range(16))
        prev = _encrypt_block(blk, ks)
        out += prev
    return out.hex()


def aes_decrypt_hex(hexstr, key=GZ_KEY, iv=GZ_IV):
    kb = key.encode('utf-8'); ib = iv.encode('utf-8')
    ks = _key_expand(kb)
    data = bytes.fromhex(hexstr)
    if not data or len(data) % 16:
        return ''
    prev = ib
    out = b''
    for i in range(0, len(data), 16):
        blk = data[i:i+16]
        plain = bytes(_decrypt_block(blk, ks)[j] ^ prev[j] for j in range(16))
        prev = blk
        out += plain
    padn = out[-1]
    if 1 <= padn <= 16:
        out = out[:-padn]
    return out.decode('utf-8', 'ignore')


# ---------------- 纯标准库 RSA (PKCS1 v1.5) ----------------
def _rsa_encrypt(text, n, e):
    k = (n.bit_length() + 7) // 8
    msg = text.encode('utf-8')
    if len(msg) > k - 11:
        raise ValueError('RSA plain too long')
    ps = bytearray()
    while len(ps) < k - 3 - len(msg):
        b = os.urandom(1)[0]
        if b != 0:
            ps.append(b)
    em = b'\x00\x02' + bytes(ps) + b'\x00' + msg
    c = pow(int.from_bytes(em, 'big'), e, n)
    return base64.b64encode(c.to_bytes(k, 'big')).decode('ascii')


def _rsa_decrypt(b64, n, d):
    try:
        k = (n.bit_length() + 7) // 8
        raw = base64.b64decode(b64)
        out = b''
        for off in range(0, len(raw), k):
            c = int.from_bytes(raw[off:off+k], 'big')
            em = pow(c, d, n).to_bytes(k, 'big')
            if em[0] != 0 or em[1] != 2:
                return ''
            sep = em.find(b'\x00', 2)
            if sep < 10:
                return ''
            out += em[sep+1:]
        return out.decode('utf-8', 'ignore')
    except Exception:
        return ''


def md5(text):
    return hashlib.md5(text.encode('utf-8')).hexdigest()

# ==================== 站点业务常量（集中定义，照豆花骨架） ====================
INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"

# 瓜子在 TVBox 侧固定的四个主分类（对应 App 片库 tid）
CLASSES = [
    {"type_id": "1", "type_name": "电影"},
    {"type_id": "2", "type_name": "电视剧"},
    {"type_id": "3", "type_name": "综艺"},
    {"type_id": "4", "type_name": "动漫"},
]

# 片库 tid -> 子类 sub（来自 conflux.guazi v2.5.0 LIBRARY_TYPES）
LIB_SUBS = {
    "1": [("0", "全部"), ("5", "动作片"), ("29", "悬疑片"), ("6", "喜剧片"),
          ("7", "爱情片"), ("8", "科幻片"), ("9", "恐怖片"), ("10", "剧情片"),
          ("11", "战争片"), ("36", "动画片"), ("20", "纪录片"), ("38", "灾难片"), ("61", "犯罪片")],
    "2": [("0", "全部"), ("12", "国产剧"), ("13", "香港剧"), ("14", "台湾剧"),
          ("15", "欧美剧"), ("16", "日本剧"), ("17", "韩国剧"), ("18", "海外剧"),
          ("19", "泰国剧"), ("69", "新加坡")],
    "3": [("0", "全部"), ("22", "大陆综艺"), ("23", "港台综艺"),
          ("24", "日韩综艺"), ("25", "欧美综艺")],
    "4": [("0", "全部"), ("30", "中国动漫"), ("31", "日本动漫"), ("33", "欧美动漫")],
    "64": [("0", "全部")], "72": [("0", "全部")], "74": [("0", "全部")],
}
FILTERS = {}
for _tid, _subs in LIB_SUBS.items():
    if len(_subs) > 1:
        FILTERS[_tid] = [{
            "key": "sub", "name": "分类",
            "value": [{"n": n, "v": v} for v, n in _subs],
        }]

# 官方周榜 cateId（App 榜单，免鉴权）
RANKS = [
    ("148", "本周电影榜"), ("15", "本周国剧榜"), ("8", "本周美剧榜"),
    ("10", "本周韩剧榜"), ("149", "本周泰剧榜"), ("12", "本周动漫榜"),
    ("171", "本周综艺榜"), ("172", "本周纪录片榜"),
    ("2", "Netflix新片榜"), ("3", "Disney+新片榜"), ("5", "Apple TV+新片榜"),
    ("4", "HBOmax新片榜"), ("6", "prime video新片榜"),
]
HOME_RANK_ID = "148"          # 首页默认榜单：本周电影榜
LIBRARY_PAGE_SIZE = 30        # App 片库每页条数

# 推广片识别（被标记设备只会拿到广告，绝不当正片播）
_RE_AD = re.compile(r'wanglaoshi|xn--fiqs8s|/hls2?/index\.m3u8', re.I)


# ==================== 基类/网络降级（严格对齐豆花骨架：优先继承壳子 Spider） ====================
import sys
sys.path.append('..')

try:
    from base.spider import Spider
except ImportError:
    try:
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
                    print("[guazi-api]", *a)
                except Exception:
                    pass

        Spider = _BaseSpider
    except ImportError:
        import urllib.request as _ur
        import ssl as _ssl

        class _BaseSpider:
            def log(self, *a, **kw):
                try:
                    print("[guazi-api]", *a)
                except Exception:
                    pass

        Spider = _BaseSpider


class Spider(Spider):

    def getName(self):
        return "瓜子影视"

    def init(self, extend=""):
        # 零网络本地装配（真机首屏不卡铁律）
        try:
            self.extend = json.loads(extend) if extend else {}
        except Exception:
            self.extend = {}
        self._token = ""
        self._tid = ""
        self._dev = ""
        self._host = ""
        self._session = None
        self._remote_cache = None
        self._hosts_fixed = []
        self.log("init ok")

    # ---------- 设备 / 请求体 / 响应解包（复用探针地基） ----------
    def _new_dev(self):
        h = md5("%d|%f|%f|%f|%f" % (
            int(time.time() * 1000), __import__('random').random(),
            __import__('random').random(), __import__('random').random(),
            __import__('random').random()))
        return h[0:8] + "-" + h[8:12] + "-4" + h[13:16] + "-8" + h[17:20] + "-" + h[20:32]

    def _device(self):
        if not self._dev:
            self._dev = self._new_dev()
        return self._dev

    def _rotate_device(self):
        self._dev = ""
        self._token = ""
        self._tid = ""

    def _headers(self):
        return {
            "Content-Type": "application/json",
            "Accept": "application/json, text/plain, */*",
            "Version": GZ_APPVER, "api-ver": GZ_APIVER,
            "packagename": GZ_PKGNAME, "code": GZ_CODE, "ver": GZ_APIVER,
            "deviceid": self._device(), "ip": "", "lang": "zh_cn",
            "User-Agent": GZ_UA, "x-customer-client-ip": "", "parent-code": "",
        }

    def _payload(self, params):
        ts = int(time.time())
        rk = aes_encrypt_hex(json.dumps(params or {}, separators=(',', ':'), ensure_ascii=False))
        keys = _rsa_encrypt(json.dumps({"key": GZ_KEY, "iv": GZ_IV}, separators=(',', ':')), PUB_N, PUB_E)
        sb = ("token_id=%s,token=%s,phone_type=2,request_key=%s,app_id=1,time=%s,keys=%s"
              % (self._tid, self._token, rk, ts, keys))
        sig = md5(sb + "*" + GZ_SALT).upper()
        return json.dumps({
            "token": self._token, "token_id": self._tid, "time": ts, "app_id": "1",
            "phone_type": 2, "keys": keys, "request_key": rk, "signature": sig, "ad_version": 1,
        }, separators=(',', ':'))

    def _decode(self, obj):
        if not isinstance(obj, dict):
            return obj
        d = obj.get('data')
        if isinstance(d, dict) and d.get('response_key') and d.get('keys'):
            try:
                ai = json.loads(_rsa_decrypt(d['keys'], PRIV_N, PRIV_D))
                txt = aes_decrypt_hex(d['response_key'], ai['key'], ai['iv'])
                try:
                    obj['data'] = json.loads(txt)
                except Exception:
                    obj['data'] = txt
            except Exception as e:
                self.log("解密失败 %s" % str(e)[:60])
        return obj

    def _post(self, url, body_str, timeout=20, mini=False):
        hdrs = ({"Content-Type": "application/json",
                 "Accept": "application/json, text/plain, */*",
                 "User-Agent": GZ_UA} if mini else self._headers())
        # 1) requests session
        try:
            import requests as _rq2
            if getattr(self, "_session", None) is None:
                self._session = _rq2.Session()
                self._session.verify = False
            r = self._session.post(url, data=body_str.encode('utf-8'), headers=hdrs, timeout=timeout)
            return r.status_code, r.text
        except Exception:
            pass
        # 2) 基类 fetch（真机网络栈）
        try:
            if hasattr(self, 'fetch'):
                try:
                    r = self.fetch(url, headers=hdrs, timeout=timeout)
                except TypeError:
                    r = self.fetch(url, headers=hdrs)
                if isinstance(r, bytes):
                    r = r.decode('utf-8', 'ignore')
                if isinstance(r, str) and r:
                    return 200, r
        except Exception:
            pass
        # 3) urllib + SSL 豁免（POST）
        try:
            import urllib.request as _ur2
            import ssl as _ssl2
            req = _ur2.Request(url, data=body_str.encode('utf-8'), headers=hdrs, method='POST')
            resp = _ur2.urlopen(req, timeout=timeout, context=_ssl2._create_unverified_context())
            return resp.getcode(), resp.read().decode('utf-8', 'ignore')
        except Exception as e:
            return (getattr(e, 'code', None) or 0), str(e)[:160]

    def _get(self, url, timeout=10):
        try:
            import requests as _rq3
            if getattr(self, "_session", None) is None:
                self._session = _rq3.Session()
                self._session.verify = False
            r = self._session.get(url, headers={"User-Agent": GZ_UA}, timeout=timeout)
            return r.status_code, r.text
        except Exception:
            pass
        try:
            import urllib.request as _ur3
            import ssl as _ssl3
            resp = _ur3.urlopen(_ur3.Request(url, headers={"User-Agent": GZ_UA}),
                                timeout=timeout, context=_ssl3._create_unverified_context())
            return resp.getcode(), resp.read().decode('utf-8', 'ignore')
        except Exception as e:
            return (getattr(e, 'code', None) or 0), ""

    # ---------- 域名池 / 登录 / 主调用（多域名轮换 + 重登 + 退避） ----------
    def _remote_hosts(self):
        if self._remote_cache is not None:
            return self._remote_cache
        out = []
        try:
            status, text = self._get(GZ_THIRD)
            obj = json.loads(text)
            enc = obj.get('data', {}).get('response_key')
            if enc:
                txt = aes_decrypt_hex(enc, THIRD_AES_KEY, THIRD_AES_IV)
                lst = json.loads(txt).get('list', [])
                for u in lst:
                    if re.match(r'^https://[a-z0-9.-]+$', u):
                        out.append(u.rstrip('/'))
        except Exception:
            pass
        self._remote_cache = out
        return out

    def _all_hosts(self):
        out = []
        for h in ([self._host] + self._hosts_fixed + GZ_HOSTS + self._remote_hosts()):
            if h and h not in out:
                out.append(h)
        return out

    def _login(self, host):
        dev = self._device()
        for path in ("/App/Authentication/Device/signIn", "/App/Authentication/Device/signUp"):
            status, text = self._post(host + path, self._payload({"new_key": dev, "old_key": dev}))
            try:
                obj = json.loads(text)
            except Exception:
                continue
            if obj.get('code') == 200 and isinstance(obj.get('data'), dict) and obj['data'].get('token'):
                self._token = obj['data']['token']
                self._tid = str(obj['data'].get('token_id', ''))
                return True
        return False

    def _once(self, host, path, params, need_auth):
        if need_auth and not self._token:
            if not self._login(host):
                return None
        status, text = self._post(host + path, self._payload(params))
        try:
            obj = self._decode(json.loads(text))
        except Exception:
            self.log("%s 非JSON status=%s" % (path, status))
            return None
        code = obj.get('code') if isinstance(obj, dict) else None
        if code in (301, 401, 403) and need_auth:
            self._token = ""; self._tid = ""
            if self._login(host):
                status, text = self._post(host + path, self._payload(params))
                try:
                    obj = self._decode(json.loads(text))
                except Exception:
                    pass
        return obj

    def _call(self, path, params, need_auth=True):
        hosts = self._all_hosts()
        # 并发限流：429/404 是假错误，退避 600ms 重发一次
        last = None
        for host in hosts:
            obj = self._once(host, path, params, need_auth)
            if not isinstance(obj, dict):
                continue
            code = obj.get('code')
            if code in (429, 404, 300):
                import time as _t
                _t.sleep(0.6)
                obj = self._once(host, path, params, need_auth)
            if isinstance(obj, dict) and obj.get('code') in (200, 0):
                self._host = host
                return obj.get('data')
            last = obj
        self.log("调用失败 %s" % path)
        return None

    # ---------- 数据整形 ----------
    @staticmethod
    def _rows(v):
        if isinstance(v, list):
            return v
        if isinstance(v, dict) and isinstance(v.get('list'), list):
            return v['list']
        return []

    def _norm(self, rows):
        out = []
        for r in rows:
            if not isinstance(r, dict):
                continue
            vid = str(r.get('vod_id') or r.get('id') or '')
            if not vid.isdigit():
                continue
            name = r.get('title') or r.get('vod_name') or '未命名'
            total = (int(r.get('total') or 0) or int(r.get('vod_continu') or 0)
                     or int(r.get('episode_count') or 0) or int(r.get('d_total') or 0))
            desc = r.get('desc') or r.get('sub_title') or r.get('vod_remarks') or ''
            remarks = []
            if r.get('year') or r.get('vod_year'):
                remarks.append(str(r.get('year') or r.get('vod_year'))[:4])
            if total > 1:
                remarks.append("%d集" % total)
            out.append({
                "vod_id": vid,
                "vod_name": ("【含会员集】" if str(r.get('pay_has_paid_episode')) == "1" else "") + str(name),
                "vod_pic": str(r.get('cover') or r.get('pic') or r.get('vod_pic') or ''),
                "vod_remarks": " · ".join(remarks) or str(desc)[:30],
            })
        return out

    # ---------- TVBox 契约接口 ----------
    def homeContent(self, filter=False):
        return {"class": CLASSES, "filters": FILTERS}
    def homeVideoContent(self):
        # API 验尸报告：把每个域名的真实响应写成卡片，真机一眼看清被拒/超时/成功
        cards = []
        body = self._payload({"cateId": HOME_RANK_ID, "page": 1, "pageSize": str(LIBRARY_PAGE_SIZE)})
        n = 0
        for host in GZ_HOSTS[:4]:
            n += 1
            tag = host.replace("https://", "").replace("http://", "")[:14]
            try:
                status, text = self._post(host + "/App/NewDiscover/getList", body, timeout=3, mini=True)
                obj = None
                try:
                    obj = json.loads(text)
                except Exception:
                    pass
                code = obj.get("code") if isinstance(obj, dict) else "?"
                cards.append({"vod_id": str(n),
                              "vod_name": "[%d] %s HTTP%s code=%s" % (n, tag, status, code),
                              "vod_pic": "", "vod_remarks": str(text)[:75]})
            except Exception as e:
                cards.append({"vod_id": str(n), "vod_name": "[%d] %s 异常" % (n, tag),
                              "vod_pic": "", "vod_remarks": str(e)[:75]})
        try:
            dev = self._device()
            lb = self._payload({"new_key": dev, "old_key": dev})
            status, text = self._post(GZ_HOSTS[0] + "/App/Authentication/Device/signIn", lb, timeout=3, mini=True)
            cards.append({"vod_id": "9", "vod_name": "[signIn] HTTP%s" % status,
                          "vod_pic": "", "vod_remarks": str(text)[:90]})
        except Exception as e:
            cards.append({"vod_id": "9", "vod_name": "[signIn] 异常", "vod_pic": "", "vod_remarks": str(e)[:90]})
        return {"list": cards}

    def categoryContent(self, tid, pg, filter, extend):
        return {"list": [{"vod_id": "c", "vod_name": "分类正常", "vod_pic": "", "vod_remarks": str(tid)}], "page": 1, "pagecount": 1, "limit": 1, "total": 1}

    def detailContent(self, ids):
        return {"list": [{"vod_id": ids[0] if ids else "d", "vod_name": "详情正常", "vod_pic": "", "vod_content": "诊断", "vod_play_from": "诊断线", "vod_play_url": "第1集$http://example.com/1.m3u8"}]}

    def searchContent(self, key, quick, pg="1"):
        return {"list": [{"vod_id": "s", "vod_name": "搜索:" + str(key), "vod_pic": "", "vod_remarks": ""}]}

    def playerContent(self, flag, id, vipFlags):
        return {"parse": 0, "playUrl": "", "url": id, "header": ""}

    def destroy(self):
        pass

if __name__ == "__main__":
    pass
