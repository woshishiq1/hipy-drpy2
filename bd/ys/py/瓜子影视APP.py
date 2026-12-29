# -*- coding: utf-8 -*-
"""瓜子影视（斑斑品牌版）—— TVBox / 默影视 Python 源（纯标准库）

浏览：网页接口明文 JSON；播放：专线/直连/中转走网页直链（各自换域名或协议），
备线走 APP 现签，各线路只返回自己链路的地址，不互相顶替。AES/RSA 自实现，不依赖 Crypto。
"""

import base64
import hashlib
import json
import math
import gzip
import http.client
import os
import random
import time
import urllib.error
import zlib
import urllib.parse
import urllib.request

try:
    from base.spider import Spider as BaseSpider
except Exception:
    class BaseSpider(object):
        pass

WEB_API = "https://haiwaiapi.1fc8ab0.com/Pc"
WEB_ORIGIN = "https://gz360.tv"
WEB_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

APP_HOST = "https://sdapi.wjwyms.com"
APP_HEADERS = {
    "User-Agent": "okhttp/3.12.0",
    "Content-Type": "application/x-www-form-urlencoded",
    "Cache-Control": "no-cache",
    "Referer": APP_HOST,
    "code": "GZ0313",
    "lang": "zh_cn",
    "Version": "2610029",
    "PackageName": "com.j4e93118ac.a7852b1227.zcb468d62120261202",
    "Ver": "3.0.6.4",
    "api-ver": "3.0.6.4",
}
APP_SIGN_TAIL = "*&zvdvdvddbfikkkumtmdwqppp?|4Y!s!2br"
APP_TOKEN_TTL = 1800

APP_PUBLIC_KEY = """-----BEGIN PUBLIC KEY-----
MIGfMA0GCSqGSIb3DQEBAQUAA4GNADCBiQKBgQDUM5+/y8sPsWkd1/RQS64X259E
UwxFXFE5HlA65MqrxnPs0JqoSRojSDy5QhwvROlaD6TwRQHKMY2OAZ6SnQeUJsCh
TEFIR9qUkwrs3/MVUMxjsv6JS6Oe/juclyJGTgVmDhB55EafXsD0SQYVj/QXXsxR
6ewR5E2kL52yAAD4yQIDAQAB
-----END PUBLIC KEY-----"""

APP_PRIVATE_KEY = """-----BEGIN RSA PRIVATE KEY-----
MIICdgIBADANBgkqhkiG9w0BAQEFAASCAmAwggJcAgEAAoGAe6hKrWLi1zQmjTT1
ozbE4QdFeJGNxubxld6GrFGximxfMsMB6BpJhpcTouAqywAFppiKetUBBbXwYsYU
1wNr648XVmPmCMCy4rY8vdliFnbMUj086DU6Z+/oXBdWU3/b1G0DN3E9wULRSwcK
ZT3wj/cCI1vsCm3gj2R5SqkA9Y0CAwEAAQKBgAJH+4CxV0/zBVcLiBCHvSANm0l7
HetybTh/j2p0Y1sTXro4ALwAaCTUeqdBjWiLSo9lNwDHFyq8zX90+gNxa7c5EqcW
V9FmlVXr8VhfBzcZo1nXeNdXFT7tQ2yah/odtdcx+vRMSGJd1t/5k5bDd9wAvYdI
DblMAg+wiKKZ5KcdAkEA1cCakEN4NexkF5tHPRrR6XOY/XHfkqXxEhMqmNbB9U34
saTJnLWIHC8IXys6Qmzz30TtzCjuOqKRRy+FMM4TdwJBAJQZFPjsGC+RqcG5UvVM
iMPhnwe/bXEehShK86yJK/g/UiKrO87h3aEu5gcJqBygTq3BBBoH2md3pr/W+hUM
WBsCQQChfhTIrdDinKi6lRxrdBnn0Ohjg2cwuqK5zzU9p/N+S9x7Ck8wUI53DKm8
jUJE8WAG7WLj/oCOWEh+ic6NIwTdAkEAj0X8nhx6AXsgCYRql1klbqtVmL8+95KZ
K7PnLWG/IfjQUy3pPGoSaZ7fdquG8bq8oyf5+dzjE/oTXcByS+6XRQJAP/5ciy1b
L3NhUhsaOVy55MHXnPjdcTX0FaLi+ybXZIfIQ2P4rb19mVq1feMbCXhz+1LrG8oa
t5lYKfpe8k83ZA==
-----END RSA PRIVATE KEY-----"""

PLAY_UA = "okhttp/3.12.0"
PAGE_SIZE = 20
SEARCH_BATCH = 20
SEARCH_MAX_PAGES = 4
SEARCH_TTL = 300
HOME_TTL = 900
CAT_TTL = 120
DETAIL_TTL = 180
CACHE_MAX = 24
PLAY_TTL = 20
APP_MIN_GAP = 0.6
SORTS = ("d_id", "d_addtime", "d_score")
SKIP_TIDS = ("0", "75")
NORM_DROP = " \u3000\u00a0·-—_:：,，。.！!？?、（）()【】[]《》<>\"'“”‘’"

FALLBACK_CLASSES = (
    ("1", "电影"),
    ("2", "连续剧"),
    ("3", "综艺"),
    ("4", "动漫"),
    ("64", "短剧"),
    ("74", "AI漫剧"),
)


def _gf_mul(a, b):
    result = 0
    for _ in range(8):
        if b & 1:
            result ^= a
        high = a & 0x80
        a = (a << 1) & 0xFF
        if high:
            a ^= 0x1B
        b >>= 1
    return result


def _gf_inv(a):
    if a == 0:
        return 0
    result = 1
    base = a
    power = 254
    while power:
        if power & 1:
            result = _gf_mul(result, base)
        base = _gf_mul(base, base)
        power >>= 1
    return result


def _rotl8(value, bits):
    return ((value << bits) | (value >> (8 - bits))) & 0xFF


def _build_sbox():
    box = [0] * 256
    inverse = [0] * 256
    for x in range(256):
        y = _gf_inv(x)
        s = y ^ _rotl8(y, 1) ^ _rotl8(y, 2) ^ _rotl8(y, 3) ^ _rotl8(y, 4) ^ 0x63
        box[x] = s
        inverse[s] = x
    return box, inverse


_SBOX, _INV_SBOX = _build_sbox()
_RCON = (0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1B, 0x36)


def _expand_key(key):
    words = [list(key[i * 4:i * 4 + 4]) for i in range(4)]
    for i in range(4, 44):
        temp = list(words[i - 1])
        if i % 4 == 0:
            temp = temp[1:] + temp[:1]
            temp = [_SBOX[b] for b in temp]
            temp[0] ^= _RCON[i // 4 - 1]
        words.append([words[i - 4][j] ^ temp[j] for j in range(4)])
    round_keys = []
    for r in range(11):
        flat = []
        for w in words[r * 4:r * 4 + 4]:
            flat.extend(w)
        round_keys.append(flat)
    return round_keys


def _add_key(state, key):
    return [state[i] ^ key[i] for i in range(16)]


def _sub_shift(state):
    out = [0] * 16
    for row in range(4):
        for col in range(4):
            out[row + 4 * col] = _SBOX[state[row + 4 * ((col + row) % 4)]]
    return out


def _inv_sub_shift(state):
    out = [0] * 16
    for row in range(4):
        for col in range(4):
            out[row + 4 * col] = _INV_SBOX[state[row + 4 * ((col - row) % 4)]]
    return out


def _mix_columns(state):
    out = [0] * 16
    for col in range(4):
        a = state[4 * col:4 * col + 4]
        out[4 * col] = _gf_mul(a[0], 2) ^ _gf_mul(a[1], 3) ^ a[2] ^ a[3]
        out[4 * col + 1] = a[0] ^ _gf_mul(a[1], 2) ^ _gf_mul(a[2], 3) ^ a[3]
        out[4 * col + 2] = a[0] ^ a[1] ^ _gf_mul(a[2], 2) ^ _gf_mul(a[3], 3)
        out[4 * col + 3] = _gf_mul(a[0], 3) ^ a[1] ^ a[2] ^ _gf_mul(a[3], 2)
    return out


def _inv_mix_columns(state):
    out = [0] * 16
    for col in range(4):
        a = state[4 * col:4 * col + 4]
        out[4 * col] = (
            _gf_mul(a[0], 14) ^ _gf_mul(a[1], 11) ^ _gf_mul(a[2], 13) ^ _gf_mul(a[3], 9)
        )
        out[4 * col + 1] = (
            _gf_mul(a[0], 9) ^ _gf_mul(a[1], 14) ^ _gf_mul(a[2], 11) ^ _gf_mul(a[3], 13)
        )
        out[4 * col + 2] = (
            _gf_mul(a[0], 13) ^ _gf_mul(a[1], 9) ^ _gf_mul(a[2], 14) ^ _gf_mul(a[3], 11)
        )
        out[4 * col + 3] = (
            _gf_mul(a[0], 11) ^ _gf_mul(a[1], 13) ^ _gf_mul(a[2], 9) ^ _gf_mul(a[3], 14)
        )
    return out


def _encrypt_block(block, round_keys):
    state = _add_key(list(block), round_keys[0])
    for r in range(1, 10):
        state = _sub_shift(state)
        state = _mix_columns(state)
        state = _add_key(state, round_keys[r])
    state = _sub_shift(state)
    state = _add_key(state, round_keys[10])
    return state


def _decrypt_block(block, round_keys):
    state = _add_key(list(block), round_keys[10])
    for r in range(9, 0, -1):
        state = _inv_sub_shift(state)
        state = _add_key(state, round_keys[r])
        state = _inv_mix_columns(state)
    state = _inv_sub_shift(state)
    state = _add_key(state, round_keys[0])
    return state


def pad_pkcs7(data):
    size = 16 - (len(data) % 16)
    return data + bytes(bytearray([size] * size))


def unpad_pkcs7(data):
    if not data:
        return data
    size = data[-1]
    if size < 1 or size > 16 or len(data) < size:
        return data
    if data[-size:] != bytes(bytearray([size] * size)):
        return data
    return data[:-size]


def aes_cbc_encrypt(key, iv, data):
    round_keys = _expand_key(key)
    data = pad_pkcs7(data)
    prev = list(iv)
    out = []
    for offset in range(0, len(data), 16):
        block = [data[offset + i] ^ prev[i] for i in range(16)]
        block = _encrypt_block(block, round_keys)
        prev = block
        out.extend(block)
    return bytes(bytearray(out))


def aes_cbc_decrypt(key, iv, data):
    round_keys = _expand_key(key)
    prev = list(iv)
    out = []
    count = len(data) - (len(data) % 16)
    for offset in range(0, count, 16):
        block = list(data[offset:offset + 16])
        plain = _decrypt_block(block, round_keys)
        plain = [plain[i] ^ prev[i] for i in range(16)]
        prev = block
        out.extend(plain)
    return unpad_pkcs7(bytes(bytearray(out)))


def _tlv(buf, offset):
    tag = buf[offset]
    pos = offset + 1
    length = buf[pos]
    pos += 1
    if length & 0x80:
        count = length & 0x7F
        length = int.from_bytes(buf[pos:pos + count], "big")
        pos += count
    return tag, pos, pos + length


def _der_body(pem_text):
    lines = [line for line in pem_text.splitlines() if not line.startswith("-----")]
    return base64.b64decode("".join(lines).strip())


def parse_public_key(pem_text):
    der = _der_body(pem_text)
    _, start, _ = _tlv(der, 0)
    _, _, after_alg = _tlv(der, start)
    _, bit_start, _ = _tlv(der, after_alg)
    inner = der[bit_start + 1:]
    _, seq_start, _ = _tlv(inner, 0)
    pos = seq_start
    modulus = 0
    exponent = 0
    for _ in range(2):
        _, begin, end = _tlv(inner, pos)
        value = int.from_bytes(inner[begin:end], "big")
        if modulus == 0:
            modulus = value
        else:
            exponent = value
        pos = end
    return modulus, exponent


def parse_private_key(pem_text):
    der = _der_body(pem_text)
    _, start, _ = _tlv(der, 0)
    _, _, after_version = _tlv(der, start)
    _, _, after_alg = _tlv(der, after_version)
    _, octet_start, octet_end = _tlv(der, after_alg)
    inner = der[octet_start:octet_end]
    _, pos, _ = _tlv(inner, 0)
    values = []
    for _ in range(9):
        _, begin, end = _tlv(inner, pos)
        values.append(int.from_bytes(inner[begin:end], "big"))
        pos = end
    return values[1], values[2], values[3]


def rsa_encrypt(modulus, exponent, data):
    size = (modulus.bit_length() + 7) // 8
    pad_len = size - len(data) - 3
    if pad_len < 8:
        raise ValueError("RSA plaintext too long")
    padding = bytes(bytearray(random.randint(1, 255) for _ in range(pad_len)))
    block = b"\x00\x02" + padding + b"\x00" + data
    cipher = pow(int.from_bytes(block, "big"), exponent, modulus)
    return cipher.to_bytes(size, "big")


def rsa_decrypt(modulus, exponent, block):
    size = (modulus.bit_length() + 7) // 8
    plain = pow(int.from_bytes(block, "big"), exponent, modulus)
    raw = plain.to_bytes(size, "big")
    if raw[0] != 0 or raw[1] != 2:
        raise ValueError("RSA cipher format invalid")
    separator = raw.find(b"\x00", 2)
    if separator < 0:
        raise ValueError("RSA padding missing")
    return raw[separator + 1:]


_PUB_N, _PUB_E = 0, 0
_PRIV_N, _PRIV_E, _PRIV_D = 0, 0, 0
try:
    _PUB_N, _PUB_E = parse_public_key(APP_PUBLIC_KEY)
    _PRIV_N, _PRIV_E, _PRIV_D = parse_private_key(APP_PRIVATE_KEY)
except Exception:
    _PUB_N, _PUB_E, _PRIV_N, _PRIV_E, _PRIV_D = 0, 0, 0, 0, 0


class Spider(BaseSpider):
    def init(self, extend=""):
        """壳传入的 ext 是 JSON 字符串；解析失败也不抛，保持可用。"""
        self.headers = {
            "User-Agent": WEB_UA,
            "Referer": WEB_ORIGIN + "/",
            "Origin": WEB_ORIGIN,
            "Content-Type": "application/json",
        }
        self.device = None
        self.token = ""
        self.token_at = 0
        self._search_cache = None
        self._play_cache = {}
        self._vurl_cache = {}
        self._app_cache = {}
        self._app_at = 0.0
        self._home_cache = None
        self._cat_cache = {}
        self._detail_cache = {}
        self._registered = False
        self._deadline = 0.0
        self.options = {}
        if isinstance(extend, str) and extend.strip():
            try:
                options = json.loads(extend)
                if isinstance(options, dict):
                    self.options = options
            except Exception:
                self.options = {}

    # ---------- 自检 ----------

    def selfcheck(self):
        """无网络自检：返回固定分类，说明脚本已被壳加载。"""
        return {"class": [{"type_id": tid, "type_name": name} for tid, name in FALLBACK_CLASSES]}

    # ---------- 首页 / 分类 ----------

    def homeContent(self, filter):
        result = {"class": self.selfcheck()["class"], "list": []}
        try:
            data = self._condition()
            classes, filters = self._home(data)
            if classes:
                result["class"] = classes
                if filter:
                    result["filters"] = filters
        except Exception:
            if filter:
                result["filters"] = {}
        try:
            result["list"] = self.homeVideoContent()["list"]
        except Exception:
            pass
        return result

    def homeVideoContent(self):
        try:
            tid = "1"
            try:
                classes, _ = self._home(self._condition())
                if classes:
                    tid = classes[0]["type_id"]
            except Exception:
                pass
            data = self._list_page(tid, 1, "", {})
            return {"list": data.get("list") or []}
        except Exception:
            return {"list": []}

    def _condition(self):
        cache = self._home_cache
        if cache and time.time() - cache[0] < HOME_TTL:
            return cache[1]
        data = self._web("/Search/GetCondition", {})
        self._home_cache = (time.time(), data)
        return data

    def _home(self, data):
        columns = data.get("column")
        if not isinstance(columns, list):
            raise RuntimeError("瓜子分类数据结构异常")

        classes = []
        filters = {}
        for column in columns:
            tid = self._text(column.get("value")).strip()
            name = self._text(column.get("name")).strip()
            if not tid.isdigit() or tid in SKIP_TIDS or not name:
                continue
            classes.append({"type_id": tid, "type_name": name})
            groups = [
                group
                for group in (
                    self._group("class", "剧情", column.get("class")),
                    self._group("area", "地区", data.get("area")),
                    self._group("year", "年份", data.get("year")),
                    self._group("sort", "排序", self._sort_options(data.get("sort"))),
                )
                if group
            ]
            if groups:
                filters[tid] = groups
        return classes, filters

    def categoryContent(self, tid, pg, filter, extend):
        if isinstance(extend, str):
            try:
                extend = json.loads(extend)
            except Exception:
                extend = {}
        if not isinstance(extend, dict):
            extend = {}
        try:
            key = (str(tid), str(pg), self._text((extend or {}).get("class")),
                   self._text((extend or {}).get("area")), self._text((extend or {}).get("year")),
                   self._text((extend or {}).get("sort")))
            hit = self._cat_cache.get(key)
            if hit and time.time() - hit[0] < CAT_TTL:
                return hit[1]
            data = self._list_page(tid, pg, "", extend or {})
            if len(self._cat_cache) >= CACHE_MAX:
                now = time.time()
                self._cat_cache = dict((k, v) for k, v in self._cat_cache.items() if now - v[0] < CAT_TTL)
            self._cat_cache[key] = (time.time(), data)
            return data
        except Exception:
            return {
                "page": self._page(pg),
                "pagecount": 1,
                "limit": PAGE_SIZE,
                "total": 0,
                "list": [],
            }

    def searchContent(self, key, quick, pg="1"):
        keyword = self._text(key).strip()
        if not keyword:
            return {"page": 1, "pagecount": 1, "limit": PAGE_SIZE, "total": 0, "list": []}
        page = self._page(pg)
        try:
            matched = self._rank(self._search_rows(keyword, page), keyword)
            start = (page - 1) * PAGE_SIZE
            items = [self._card(row) for row in matched[start:start + PAGE_SIZE]]
            total = len(matched)
            return {
                "page": page,
                "pagecount": max(1, math.ceil(total / PAGE_SIZE)) if total else 1,
                "limit": PAGE_SIZE,
                "total": total,
                "list": items,
            }
        except Exception:
            return {"page": page, "pagecount": 1, "limit": PAGE_SIZE, "total": 0, "list": []}

    def _search_rows(self, keyword, need_pages=1):
        cache = self._search_cache
        if cache and cache[0] == keyword and time.time() - cache[1] < SEARCH_TTL:
            return cache[2]

        rows = []
        page = 1
        limit = min(SEARCH_MAX_PAGES, max(2, int(need_pages)))
        while page <= limit:
            data = self._web(
                "/Search/GetConditionList",
                {
                    "tid": "0",
                    "class": "0",
                    "area": "0",
                    "year": "0",
                    "sort": "d_id",
                    "keywords": keyword,
                    "page": page,
                    "pageSize": SEARCH_BATCH,
                },
            )
            batch = data.get("list")
            if not isinstance(batch, list):
                raise RuntimeError("瓜子搜索结构异常")
            rows.extend(batch)
            total = self._int(data.get("total"))
            if not batch or len(rows) >= total:
                break
            page += 1

        self._search_cache = (keyword, time.time(), rows)
        return rows

    def _rank(self, rows, keyword):
        """站内搜索按分词命中，这里按完整关键词收敛并排序。"""
        needle = self._norm(keyword)
        scored = []
        for order, row in enumerate(rows):
            if not isinstance(row, dict):
                continue
            name = self._text(row.get("vod_name"))
            hay = self._norm(name)
            if not hay or needle not in hay:
                continue
            if hay == needle:
                level = 0
            elif hay.startswith(needle):
                level = 1
            else:
                level = 2
            scored.append((level, len(hay) - len(needle), order, row))
        scored.sort(key=lambda item: (item[0], item[1], item[2]))

        ranked = []
        seen = set()
        for _, _, _, row in scored:
            vod_id = self._text(row.get("vod_id")).strip()
            if not vod_id or vod_id in seen:
                continue
            seen.add(vod_id)
            ranked.append(row)
        return ranked

    def _list_page(self, tid, pg, keyword, extend):
        page = self._page(pg)
        sort = self._text(extend.get("sort")).strip()
        payload = {
            "tid": self._text(tid).strip() or "0",
            "class": self._text(extend.get("class")).strip() or "0",
            "area": self._text(extend.get("area")).strip() or "0",
            "year": self._text(extend.get("year")).strip() or "0",
            "sort": sort if sort in SORTS else "d_id",
            "keywords": keyword,
            "page": page,
            "pageSize": PAGE_SIZE,
        }
        data = self._web("/Search/GetConditionList", payload)
        rows = data.get("list")
        if not isinstance(rows, list):
            raise RuntimeError("瓜子列表结构异常")

        total = self._int(data.get("total"))
        size = self._int(data.get("pageSize")) or PAGE_SIZE
        items = []
        seen = set()
        for row in rows:
            vod_id = self._text(row.get("vod_id")).strip()
            if not vod_id or vod_id in seen:
                continue
            seen.add(vod_id)
            items.append(self._card(row))
        count = math.ceil(total / size) if total > 0 else page
        return {
            "page": page,
            "pagecount": max(count, 1),
            "limit": size,
            "total": total or len(items),
            "list": items,
        }

    # ---------- 详情 ----------

    def detailContent(self, ids):
        items = []
        for video_id in (ids or [])[:20]:
            try:
                items.append(self._detail(str(video_id)))
            except Exception as exc:
                items.append(
                    {
                        "vod_id": str(video_id),
                        "vod_name": "瓜子详情加载失败",
                        "vod_content": str(exc)[:120],
                        "vod_play_from": "",
                        "vod_play_url": "",
                    }
                )
        return {"list": items}

    def _detail(self, vod_id):
        vod_id = vod_id.strip()
        if not vod_id.isdigit():
            raise RuntimeError("无效的影片 ID：%s" % vod_id)

        hit = self._detail_cache.get(vod_id)
        if hit and time.time() - hit[0] < DETAIL_TTL:
            return dict(hit[1])

        info = self._web("/Resource/GetVodInfo", {"vod_id": int(vod_id)}).get("vodInfo")
        if not isinstance(info, dict) or not self._text(info.get("vod_id")).strip():
            raise RuntimeError("瓜子详情为空：%s" % vod_id)

        play = {}
        try:
            play = self._web(
                "/Resource/GetOnePlayList", {"vod_id": int(vod_id), "page": 1, "pageSize": 0}
            )
        except Exception:
            play = {}
        self._remember_vurls(vod_id, play.get("urls"))
        episodes = self._episodes(play.get("urls"), vod_id, "cdn")
        episodes_http = self._episodes(play.get("urls"), vod_id, "http")
        episodes_app = self._episodes(play.get("urls"), vod_id, "app")
        episodes_relay = self._episodes(play.get("urls"), vod_id, "relay") if self._relay_base() else ""

        item = {
            "vod_id": self._text(info.get("vod_id")).strip(),
            "vod_name": self._text(info.get("vod_name")),
            "vod_pic": self._pic(info.get("pic") or info.get("vod_pic")),
            "vod_remarks": self._remark(info),
            "vod_year": self._text(info.get("vod_year")),
            "vod_area": self._text(info.get("vod_area")),
            "vod_actor": self._text(info.get("vod_actor")),
            "vod_director": self._text(info.get("vod_director") or info.get("vod_directed")),
            "vod_content": self._text(info.get("vod_use_content") or info.get("vod_content")),
            "style": {"type": "rect", "ratio": 0.75},
        }
        if episodes:
            # 备线出 APP 现签直链，专线/直连出网页直链，互不串用；
            # ext 配了 relay 时再加中转线（用户自有 VPS 反代）。
            names = ["备线", "专线", "直连"]
            groups = [episodes_app, episodes, episodes_http]
            if episodes_relay:
                names.append("中转")
                groups.append(episodes_relay)
            item["vod_play_from"] = "$$$".join(names)
            item["vod_play_url"] = "$$$".join(groups)
        else:
            item["vod_play_from"] = ""
            item["vod_play_url"] = ""
            item["vod_content"] = ("本片暂无在线播放地址\n" + item["vod_content"]).strip()
        if len(self._detail_cache) >= CACHE_MAX:
            now = time.time()
            self._detail_cache = dict((k, v) for k, v in self._detail_cache.items() if now - v[0] < DETAIL_TTL)
        self._detail_cache[vod_id] = (time.time(), dict(item))
        return item

    def _episodes(self, urls, vod_id, line):
        if urls is None:
            return ""
        if not isinstance(urls, list):
            raise RuntimeError("瓜子剧集结构异常")

        rows = []
        seen = set()
        for row in urls:
            if not isinstance(row, dict) or row.get("isApp"):
                continue
            vurl_id = self._text(row.get("vurl_id")).strip()
            if not vurl_id.isdigit() or vurl_id in seen:
                continue
            seen.add(vurl_id)
            rows.append(
                (self._int(row.get("sort")), row, vurl_id, self._text(row.get("resolution")).strip())
            )
        if not rows:
            return ""
        rows.sort(key=lambda item: item[0])

        parts = []
        for index, (_, row, vurl_id, resolution) in enumerate(rows):
            name = self._text(row.get("name")).strip() or str(index + 1)
            name = name.replace("$", "＄").replace("#", "＃")
            value = "%s:%s:%s:%s" % (vod_id, vurl_id, resolution or "1080", line)
            parts.append("%s$%s" % (name, value))
        return "#".join(parts)

    # ---------- 播放 ----------

    def playerContent(self, flag, id, vipFlags):
        self._deadline = time.time() + 12
        try:
            raw = urllib.parse.unquote(self._text(id).strip()).split("$")[-1]
            parts = raw.split(":")
            vod_id = parts[0] if parts else ""
            vurl_id = parts[1] if len(parts) > 1 else ""
            resolution = parts[2] if len(parts) > 2 else ""
            line = parts[3].strip().lower() if len(parts) > 3 else ""
            if line not in ("cdn", "http", "app", "relay"):
                flag_text = self._text(flag)
                if "备线" in flag_text:
                    line = "app"
                elif "直连" in flag_text:
                    line = "http"
                elif "中转" in flag_text:
                    line = "relay"
                else:
                    line = "cdn"
            if not vod_id.isdigit() or not vurl_id.isdigit():
                raise RuntimeError("播放参数无效：%s" % raw)

            info = self._vurl_info(vod_id, vurl_id)
            store = self._vurl_cache.get(str(vod_id)) or {}
            if store and not info:
                raise RuntimeError("瓜子线路不属于本片，已拦下，避免串片")
            want = self._text((info or {}).get("res")).strip() or resolution or "1080"
            cache_key = "%s:%s:%s:%s" % (vod_id, vurl_id, want, line)
            cached = self._play_cache.get(cache_key)
            if cached and cached[0] > time.time():
                return self._play_result(cached[1], cached[2])
            header = {"User-Agent": PLAY_UA, "Accept": "*/*"}
            web_url = self._text((info or {}).get("url")).strip()
            if not web_url.startswith("http"):
                self._vurl_cache.pop(str(vod_id), None)
                info = self._vurl_info(vod_id, vurl_id)
                web_url = self._text((info or {}).get("url")).strip()

            if line == "app":
                url = self._app_direct(vod_id, vurl_id, want)
            else:
                url = self._direct_url(web_url, line)
                if not url.startswith("http"):
                    raise RuntimeError("瓜子线路未返回可播放地址（%s）" % line)
            return self._remember_play(cache_key, url, header)
        finally:
            self._deadline = 0.0

    @staticmethod
    def _play_result(url, header):
        return {"parse": 0, "jx": 0, "url": url, "header": header,
                "format": "application/x-mpegURL"}

    def _remember_play(self, cache_key, url, header):
        if len(self._play_cache) >= 60:
            now = time.time()
            self._play_cache = dict(
                (k, v) for k, v in self._play_cache.items() if v[0] > now
            )
        self._play_cache[cache_key] = (time.time() + PLAY_TTL, url, header)
        return self._play_result(url, header)

    def _app_direct(self, vod_id, vurl_id, want):
        """备线：APP 现签直链，结果复用 PLAY_TTL 秒。"""
        key = "%s:%s:%s" % (vod_id, vurl_id, want)
        cached = self._app_cache.get(key)
        if cached and cached[0] > time.time():
            return cached[1]
        url = self._play_once(vod_id, vurl_id, want)
        if len(self._app_cache) >= 60:
            now = time.time()
            self._app_cache = dict((k, v) for k, v in self._app_cache.items() if v[0] > now)
        self._app_cache[key] = (time.time() + PLAY_TTL, url)
        return url

    def _relay_base(self):
        relay = self._text((getattr(self, "options", None) or {}).get("relay")).strip()
        return relay.rstrip("/") if relay.startswith("http") else ""

    def _direct_url(self, web_url, line):
        """网页直链按线路变换域名/协议；路径与分片相对路径不变。"""
        if not web_url.startswith("http"):
            return ""
        parts = urllib.parse.urlparse(web_url)
        if line == "cdn" and parts.netloc == "wjm.eny7kg.com":
            return urllib.parse.urlunparse(
                ("https", "1553485256.rsc.cdn77.org", parts.path, "", parts.query, "")
            )
        if line == "http":
            return urllib.parse.urlunparse(
                ("http", parts.netloc, parts.path, "", parts.query, "")
            )
        if line == "relay":
            base = self._relay_base()
            if base:
                suffix = parts.path + (("?" + parts.query) if parts.query else "")
                return base + suffix
            return ""
        return web_url

    def _play_once(self, vod_id, vurl_id, resolution):
        data = self._app(
            "/Resource/VurlDetail/showOne",
            {
                "vod_d_id": int(vod_id),
                "vurl_id": int(vurl_id),
                "domain_type": "8",
                "resolution": resolution or "1080",
                "type": "play",
            },
        )
        if self._text(data.get("vurl_id")).strip() not in ("", vurl_id):
            raise RuntimeError("瓜子返回了其他剧集")
        url = self._text(
            data.get("url") or data.get("play_url") or data.get("m3u8_url")
        ).strip()
        if not url.startswith("http"):
            state = self._text(data.get("state")) or "无线路"
            raise RuntimeError("瓜子未返回可播放地址（%s）" % state)
        return url


    def _remember_vurls(self, vod_id, urls):
        """记下网页接口给的线路：vurl_id -> 网页直链与分辨率。"""
        if not isinstance(urls, list):
            return
        store = {}
        for row in urls:
            if not isinstance(row, dict):
                continue
            vurl = self._text(row.get("vurl_id")).strip()
            if not vurl:
                continue
            store[vurl] = {
                "res": self._text(row.get("resolution")).strip(),
                "url": self._text(row.get("url")).strip(),
            }
        if store:
            self._vurl_cache[str(vod_id)] = store

    def _vurl_info(self, vod_id, vurl_id):
        store = self._vurl_cache.get(str(vod_id))
        if store is None:
            try:
                urls = self._web(
                    "/Resource/GetOnePlayList",
                    {"vod_id": int(vod_id), "page": 1, "pageSize": 0},
                ).get("urls")
                self._remember_vurls(vod_id, urls)
            except Exception:
                self._vurl_cache[str(vod_id)] = {}
            store = self._vurl_cache.get(str(vod_id)) or {}
        return store.get(str(vurl_id))

    # ---------- HTTP ----------

    def _budget_ms(self, timeout):
        """播放预算内把单请求超时压到剩余时间（1.5~6 秒）。"""
        deadline = getattr(self, "_deadline", 0.0)
        if deadline:
            remain = deadline - time.time()
            return int(max(1500, min(6000, remain * 1000)))
        return timeout

    def _http(self, url, data, headers, form=False, timeout=15000, rotate=0):
        """多通道快失败：坏响应换下一通道，取不到 200 时把最优结果交上层判读。

        APP form 走 urllib 优先，保证 base64 里的 +/= 被正确编码；网页 JSON 走 net 优先。
        播放预算内只跑一轮，预算外最多两轮。
        """
        timeout = self._budget_ms(timeout)
        in_budget = bool(getattr(self, "_deadline", 0.0))
        if form:
            channels = ("urllib", "net", "requests")
        else:
            channels = ("net", "urllib", "requests")
        if rotate:
            channels = channels[rotate:] + channels[:rotate]
        best = None
        last_exc = None
        rounds = 1 if in_budget else 2
        for _ in range(rounds):
            for channel in channels:
                if in_budget and time.time() > self._deadline - 1:
                    break
                try:
                    code, text = self._http_channel(channel, url, data, headers, form, timeout)
                except Exception as exc:
                    last_exc = exc
                    partial = getattr(exc, "_salvaged", "")
                    if partial:
                        return 200, partial
                    continue
                if code == 200 and text:
                    return code, text
                if best is None or (text and not best[1]):
                    best = (code, text)
            if best is not None and not in_budget:
                break
        if best is not None:
            return best
        if last_exc is not None:
            raise last_exc
        raise RuntimeError("瓜子网络请求失败：%s" % url)

    def _http_channel(self, channel, url, data, headers, form, timeout):
        if channel == "net":
            return self._http_net(url, data, headers, form, timeout)
        if channel == "requests":
            return self._http_requests(url, data, headers, form, timeout)
        return self._http_urllib(url, data, headers, form, timeout)

    def _http_net(self, url, data, headers, form, timeout):
        net = getattr(self, "net", None)
        if net is None or not hasattr(net, "req"):
            raise RuntimeError("no net channel")
        options = {
            "method": "POST" if data is not None else "GET",
            "headers": dict(headers or {}),
            "timeout": timeout,
        }
        if data is not None:
            if form:
                options["postType"] = "form"
                options["data"] = urllib.parse.urlencode(data)
            else:
                options["postType"] = "json"
                options["data"] = data
        resp = net.req(url, options)
        if not isinstance(resp, dict) or resp.get("error"):
            raise RuntimeError("net.req error")
        code = resp.get("code")
        content = resp.get("content") or ""
        if isinstance(content, bytes):
            content = content.decode("utf-8", "replace")
        return (code if isinstance(code, int) else 0), content

    def _http_requests(self, url, data, headers, form, timeout):
        import requests
        fields = dict(headers or {})
        kwargs = {"headers": fields, "timeout": timeout / 1000.0}
        if data is not None:
            if form:
                kwargs["data"] = data
            else:
                kwargs["json"] = data
                fields.setdefault("Content-Type", "application/json")
        resp = requests.request("POST" if data is not None else "GET", url, **kwargs)
        return resp.status_code, resp.content.decode("utf-8", "replace")

    def _http_urllib(self, url, data, headers, form, timeout):
        body = None
        fields = dict(headers or {})
        fields.setdefault("Accept-Encoding", "gzip")
        if data is not None:
            if form:
                body = urllib.parse.urlencode(data).encode()
                fields.setdefault("Content-Type", "application/x-www-form-urlencoded")
            else:
                body = json.dumps(data, separators=(",", ":")).encode()
                fields.setdefault("Content-Type", "application/json")
        method = "POST" if data is not None else "GET"
        request = urllib.request.Request(url, data=body, headers=fields, method=method)
        try:
            with urllib.request.urlopen(request, timeout=timeout / 1000.0) as response:
                code = getattr(response, "status", None) or response.getcode()
                raw = response.read()
                return code, self._decode_body(raw, response.headers.get("Content-Encoding"))
        except urllib.error.HTTPError as exc:
            raw = exc.read()
            return exc.code, self._decode_body(raw, exc.headers.get("Content-Encoding") if exc.headers else "")
        except Exception as exc:
            if "CERTIFICATE" in str(exc).upper() or "SSL" in type(exc).__name__.upper():
                import ssl
                ctx = ssl._create_unverified_context()
                with urllib.request.urlopen(request, timeout=timeout / 1000.0, context=ctx) as response:
                    code = getattr(response, "status", None) or response.getcode()
                    raw = response.read()
                    return code, self._decode_body(raw, response.headers.get("Content-Encoding"))
            if isinstance(exc, (http.client.IncompleteRead, http.client.RemoteDisconnected,
                                ConnectionResetError)):
                raw = getattr(exc, "partial", b"") or b""
                text = self._decode_body(raw, "gzip") if raw[:2] == b"\x1f\x8b" else raw.decode("utf-8", "replace")
                if text.strip():
                    exc._salvaged = text
            raise

    @staticmethod
    def _decode_body(raw, encoding):
        if not raw:
            return ""
        enc = (encoding or "").lower()
        try:
            if "gzip" in enc or raw[:2] == b"\x1f\x8b":
                return gzip.decompress(raw).decode("utf-8", "replace")
        except Exception:
            try:
                obj = zlib.decompressobj(31)
                return (obj.decompress(raw) + obj.flush()).decode("utf-8", "replace")
            except Exception:
                pass
        return raw.decode("utf-8", "replace")

    # ---------- 网页接口 ----------

    def _web(self, path, payload):
        code, text = self._http(WEB_API + path, payload, self.headers)
        try:
            body = json.loads(text)
        except ValueError:
            body = self._salvage_json(text)
            if body is None:
                raise RuntimeError("瓜子网页接口返回非 JSON：%s（HTTP %s）" % (path, code))
        if not isinstance(body, dict):
            raise RuntimeError("瓜子网页接口返回异常：%s" % path)
        data = body.get("data")
        if isinstance(data, dict):
            return data
        message = self._text(body.get("msg") or body.get("message")).strip()
        raise RuntimeError(
            "瓜子网页接口 %s：HTTP %s %s" % (path, code, message[:60] or "无数据")
        )

    @staticmethod
    def _salvage_json(text):
        """断连截断的 JSON 抢救：逐个解出 list 数组里完整的行对象。"""
        if not text:
            return None
        marker = text.find('"list"')
        if marker < 0:
            return None
        start = text.find("[", marker)
        if start < 0:
            return None
        decoder = json.JSONDecoder()
        rows = []
        pos = start + 1
        while pos < len(text):
            while pos < len(text) and text[pos] in " \t\r\n,":
                pos += 1
            if pos >= len(text) or text[pos] == "]":
                break
            try:
                row, pos = decoder.raw_decode(text, pos)
            except ValueError:
                break
            if isinstance(row, dict):
                rows.append(row)
        if not rows:
            return None
        total = 0
        head = text[:marker]
        key = head.rfind('"total"')
        if key >= 0:
            digits = ""
            for ch in head[key + 7:]:
                if ch.isdigit():
                    digits += ch
                elif digits:
                    break
            total = int(digits) if digits else 0
        return {"data": {"total": total or len(rows), "list": rows}}

    # ---------- APP 接口 ----------

    def _app(self, path, payload):
        token = self._bearer()
        data = self._app_post(path, payload, token)
        if data is not None:
            return data
        token = self._bearer(force=True)
        data = self._app_post(path, payload, token)
        if data is None:
            raise RuntimeError("瓜子 APP 接口鉴权失败：%s" % path)
        return data

    def _app_post(self, path, payload, token, rotate=0):
        gap = time.time() - self._app_at
        if 0 < gap < APP_MIN_GAP:
            time.sleep(APP_MIN_GAP - gap)
        self._app_at = time.time()
        form = self._sign(payload, token)
        code, text = self._http(APP_HOST + "/App" + path, form, APP_HEADERS, form=True, rotate=rotate)
        try:
            body = json.loads(text)
        except ValueError:
            raise RuntimeError("瓜子 APP 接口返回非 JSON：%s（HTTP %s）" % (path, code))
        if not isinstance(body, dict):
            raise RuntimeError("瓜子 APP 接口返回数据无效：%s" % path)
        code_value = self._int(body.get("code"))
        if code_value in (401, 403):
            return None
        if code_value == 300 and rotate == 0:
            return self._app_post(path, payload, token, rotate=1)
        if code_value != 200:
            raise RuntimeError(
                "瓜子 APP 接口异常：%s（%s）" % (path, self._text(body.get("msg"))[:40])
            )
        return self._decrypt(body.get("data"))

    def _bearer(self, force=False):
        if not force and self.token and time.time() - self.token_at < APP_TOKEN_TTL:
            return self.token
        token_before = self.token
        self.token = ""
        self.token_at = 0

        device = self._device()
        body = {
            "new_key": device["deviceKey"],
            "old_key": device["oldKey"],
            "phone_type": 1,
            "code": "",
        }
        deadline = getattr(self, "_deadline", 0.0)
        orig_post = self._app_post

        def safe_post(path, payload, tok):
            try:
                return orig_post(path, payload, tok)
            except Exception:
                return None

        self._app_post = safe_post
        try:
            return self._bearer_inner(token_before, body, deadline)
        finally:
            self._app_post = orig_post

    def _bearer_inner(self, token_before, body, deadline):
        data = None
        if token_before:
            data = self._app_post("/Authentication/Authenticator/refresh", {}, token_before)
        if not data and not self._registered:
            data = self._app_post("/Authentication/Device/signUp", body, "")
        if not data and not (deadline and time.time() > deadline - 4):
            data = self._app_post("/Authentication/Device/signIn", body, "")
        if not data and self._registered and not (deadline and time.time() > deadline - 4):
            data = self._app_post("/Authentication/Device/signUp", body, "")
        token = self._text((data or {}).get("token")).strip()
        if not token:
            raise RuntimeError("瓜子 APP 游客认证失败")
        self._registered = True
        self.token = token
        self.token_at = time.time()
        return token

    def _device(self):
        """设备密钥只存内存：不落盘，进程重启即重新注册一台游客设备。"""
        if not isinstance(self.device, dict):
            self.device = {
                "deviceKey": os.urandom(16).hex(),
                "oldKey": os.urandom(16).hex(),
            }
        return self.device

    # ---------- 加解密 ----------

    @staticmethod
    def _sign(payload, token):
        key = os.urandom(8).hex()
        iv = os.urandom(8).hex()
        request_key = aes_cbc_encrypt(
            key.encode(), iv.encode(),
            json.dumps(payload, separators=(",", ":")).encode(),
        ).hex().upper()
        keys = base64.b64encode(
            rsa_encrypt(_PUB_N, _PUB_E, json.dumps({"key": key, "iv": iv}).encode())
        ).decode()
        stamp = str(int(time.time()))
        raw = "token_id=,token=%s,phone_type=1,request_key=%s,app_id=1,time=%s,keys=%s%s" % (
            token, request_key, stamp, keys, APP_SIGN_TAIL,
        )
        return {
            "token": token,
            "token_id": "",
            "phone_type": "1",
            "time": stamp,
            "phone_model": "xiaomi-mi6",
            "keys": keys,
            "request_key": request_key,
            "signature": hashlib.md5(raw.encode()).hexdigest().upper(),
            "app_id": "1",
            "ad_version": "1",
        }

    @staticmethod
    def _decrypt(envelope):
        if not isinstance(envelope, dict):
            raise RuntimeError("瓜子 APP 响应结构异常")
        keys = base64.b64decode(envelope.get("keys") or "")
        if not keys or len(keys) % 128:
            raise RuntimeError("瓜子 APP 响应密钥长度异常")
        raw = ""
        for offset in range(0, len(keys), 128):
            part = rsa_decrypt(_PRIV_N, _PRIV_D, keys[offset:offset + 128])
            raw += part.decode("utf-8", "replace")
        try:
            pair = json.loads(raw)
            pair_key = pair["key"].encode()
            pair_iv = pair["iv"].encode()
        except (ValueError, KeyError, TypeError):
            raise RuntimeError("瓜子 APP 响应密钥格式异常")
        response_key = str(envelope.get("response_key") or "")
        if response_key:
            blob = bytes(bytearray.fromhex(response_key))
        else:
            blob = b""
        text = aes_cbc_decrypt(pair_key, pair_iv, blob).decode("utf-8", "replace")
        return json.loads(text)

    # ---------- 杂项 ----------

    def _card(self, row):
        return {
            "vod_id": self._text(row.get("vod_id")).strip(),
            "vod_name": self._text(row.get("vod_name")),
            "vod_pic": self._pic(row.get("vod_pic") or row.get("pic")),
            "vod_remarks": self._remark(row),
            "vod_year": self._text(row.get("vod_year")),
            "style": {"type": "rect", "ratio": 0.75},
        }

    def _pic(self, url):
        url = self._text(url).strip()
        if not url or url.startswith("data:") or url.startswith("javascript:"):
            return ""
        if url.startswith("//"):
            return "https:" + url
        return url

    def _remark(self, row):
        remark = self._text(row.get("vod_remarks")).strip()
        if remark:
            return remark
        cont = self._text(row.get("vod_continu")).strip()
        if cont and not cont.isdigit():
            return cont
        type_id = self._int(row.get("t_id") or row.get("d_type"))
        if type_id == 1:
            return "电影"
        count = self._int(cont)
        if count > 0:
            if row.get("is_end") is True:
                return "全%d集" % count
            if type_id == 3:
                return "更新至%d期" % count
            return "更新至%d集" % count
        return self._text(row.get("vod_title")).strip()

    def _group(self, key, label, options):
        if isinstance(options, dict):
            options = list(options.values())
        if not isinstance(options, list):
            return None

        values = []
        seen = set()
        names = set()
        for option in options:
            if not isinstance(option, dict):
                continue
            name = self._text(option.get("name")).strip()
            raw = self._text(option.get("value")).strip()
            if not name:
                continue
            value = "" if raw == "0" else raw
            if value in seen or name in names:
                continue
            seen.add(value)
            names.add(name)
            values.append({"n": "全部" if value == "" else name, "v": value})

        if key != "sort" and "" not in seen:
            values.insert(0, {"n": "全部", "v": ""})
        if len(values) <= 1:
            return None
        return {"key": key, "name": label, "init": values[0]["v"], "value": values}

    @staticmethod
    def _sort_options(options):
        if isinstance(options, dict):
            return list(options.values())
        return options

    @staticmethod
    def _norm(text):
        value = str(text or "").lower()
        for ch in NORM_DROP:
            value = value.replace(ch, "")
        return value

    @staticmethod
    def _text(value):
        if value is None:
            return ""
        if isinstance(value, str):
            return value
        if isinstance(value, bool):
            return "1" if value else "0"
        return str(value)

    @staticmethod
    def _int(value):
        try:
            return int(str(value).strip())
        except (TypeError, ValueError):
            return 0

    @staticmethod
    def _page(pg):
        try:
            return max(int(str(pg).strip()), 1)
        except (TypeError, ValueError):
            return 1
