# -*- coding: utf-8 -*-
"""
快追影视 (kuaizhui.tv) —— OK影视 / TVBox Python 爬虫源

用法: 把本文件放进配置同目录的 py/ 文件夹, 在配置 sites 里加:
    {"key": "kuaizhui", "name": "快追影视", "type": 3, "api": "./py/kuaizhui.py",
     "searchable": 1, "quickSearch": 1, "filterable": 1}

说明:
- 数据走站点同款 JSON 接口 (2026-12-22 实测):
    分类   POST /u/main/category {}
    筛选   POST /u/category/detail {"TypeID": 分类ID}
    列表   POST /u/category/vod/list {"Cond": {"ParentTypeID": 分类ID,
           "Paging": {"PageIndex": 0, "PageSize": 18}}}  (返回分区块)
    分页   POST /u/category/vod/list/more {"Cond": {"ParentTypeID": 分类ID,
           "Sort": "", "Area": "", "SubCategory": 子类ID, "Year": "",
           "Paging": {"PageIndex": 0, "PageSize": 18}}}
           (SubCategory 必填, 缺省用该分类第一个区块)
    搜索   POST /u/vod/search {"VodName": 关键词}
    详情   POST /u/vod/detail {"VodID": id, "SuggestCount": 36,
           "DataSource": 来源}  Players[] 为多线路, Contents[] 为选集,
           多数线路集数 Url 直接是 m3u8 直链
    解析   POST /u/vod/parse/url {"Url": 原始地址, "PlayerCode": 线路代码}
           (NeedParse 的线路, 如爱奇艺, 用它换 m3u8)
- 接口协议: 请求/响应体均为 AES-128-ECB(PKCS7) 加密后的大写 hex,
  密钥为站点前端公开参数; 请求头带 KV=1 与 V=客户端版本。
  本脚本内置纯 Python AES 实现, 不依赖第三方加密库;
  HTTP 优先用 requests (站点分块响应与 urllib 不兼容), 无则回落 urllib。
- 站点换域名时可在配置 ext 里填新域名, 如 "ext": "https://新域名"
  (接口域名不变时无需改)。

v2 (2026-12-23): 真机首页空白修复 —— 分区块接口响应约 200KB,
  纯 Python AES 解密在手机上超时。AES 改查表加速 (约 10 倍),
  首页/分类改用 list/more 小响应, 筛选并行获取。
"""

import base64
import json
import re
import sys
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

sys.path.append("..")
try:
    from base.spider import Spider as BaseSpider
except Exception:  # 本地调试时没有 base 包也能 import
    BaseSpider = object

try:
    import requests
except Exception:
    requests = None

_API_HOST = "https://kao.kuaicloud.one"
_AES_KEY = b"kWJ2D5aDlneVeRcr"
_CLIENT_VERSION = "1.1.11"


# ---------------- 纯 Python AES-128 (ECB) ----------------
def _gf_mul(a, b):
    p = 0
    for _ in range(8):
        if b & 1:
            p ^= a
        hi = a & 0x80
        a = (a << 1) & 0xFF
        if hi:
            a ^= 0x1B
        b >>= 1
    return p


def _build_sboxes():
    sbox, inv = [0] * 256, [0] * 256
    for i in range(256):
        x = 0
        if i:
            # GF(2^8) 乘法逆元: i^254
            x, base, exp = 1, i, 254
            while exp:
                if exp & 1:
                    x = _gf_mul(x, base)
                base = _gf_mul(base, base)
                exp >>= 1
        s = x ^ ((x << 1) | (x >> 7)) ^ ((x << 2) | (x >> 6)) \
            ^ ((x << 3) | (x >> 5)) ^ ((x << 4) | (x >> 4)) ^ 0x63
        sbox[i] = s & 0xFF
        inv[sbox[i]] = i
    return sbox, inv


_SBOX, _INV_SBOX = _build_sboxes()
_RCON = [1, 2, 4, 8, 16, 32, 64, 128, 27, 54]
# 查表加速: 纯 Python 逐位乘法解密大响应要十几秒, 手机上会超时空白
_MUL = {c: [_gf_mul(i, c) for i in range(256)]
        for c in (2, 3, 9, 11, 13, 14)}


def _expand_key(key):
    words = [list(key[i:i + 4]) for i in range(0, 16, 4)]
    for i in range(4, 44):
        temp = list(words[i - 1])
        if i % 4 == 0:
            temp = [_SBOX[temp[1]] ^ _RCON[i // 4 - 1],
                    _SBOX[temp[2]], _SBOX[temp[3]], _SBOX[temp[0]]]
        words.append([words[i - 4][j] ^ temp[j] for j in range(4)])
    return words


def _aes_block(block, words, decrypt=False):
    # state 按列主序: state[r][c] = block[c*4+r]
    state = [[block[c * 4 + r] for c in range(4)] for r in range(4)]

    def add_round(rnd):
        for c in range(4):
            for r in range(4):
                state[r][c] ^= words[rnd * 4 + c][r]

    def sub(inv=False):
        box = _INV_SBOX if inv else _SBOX
        for r in range(4):
            for c in range(4):
                state[r][c] = box[state[r][c]]

    def shift(inv=False):
        for r in range(1, 4):
            row = [state[r][c] for c in range(4)]
            n = -r if inv else r
            for c in range(4):
                state[r][c] = row[(c + n) % 4]

    def mix(inv=False):
        m2, m3 = _MUL[2], _MUL[3]
        m9, m11, m13, m14 = _MUL[9], _MUL[11], _MUL[13], _MUL[14]
        for c in range(4):
            a = [state[r][c] for r in range(4)]
            if not inv:
                state[0][c] = m2[a[0]] ^ m3[a[1]] ^ a[2] ^ a[3]
                state[1][c] = a[0] ^ m2[a[1]] ^ m3[a[2]] ^ a[3]
                state[2][c] = a[0] ^ a[1] ^ m2[a[2]] ^ m3[a[3]]
                state[3][c] = m3[a[0]] ^ a[1] ^ a[2] ^ m2[a[3]]
            else:
                state[0][c] = m14[a[0]] ^ m11[a[1]] ^ m13[a[2]] ^ m9[a[3]]
                state[1][c] = m9[a[0]] ^ m14[a[1]] ^ m11[a[2]] ^ m13[a[3]]
                state[2][c] = m13[a[0]] ^ m9[a[1]] ^ m14[a[2]] ^ m11[a[3]]
                state[3][c] = m11[a[0]] ^ m13[a[1]] ^ m9[a[2]] ^ m14[a[3]]

    if not decrypt:
        add_round(0)
        for rnd in range(1, 10):
            sub(); shift(); mix(); add_round(rnd)
        sub(); shift(); add_round(10)
    else:
        add_round(10)
        for rnd in range(9, 0, -1):
            shift(inv=True); sub(inv=True); add_round(rnd); mix(inv=True)
        shift(inv=True); sub(inv=True); add_round(0)
    return bytes(state[r][c] for c in range(4) for r in range(4))


_WORDS = _expand_key(_AES_KEY)


def _aes_encrypt_hex(plain):
    data = plain.encode()
    pad = 16 - len(data) % 16
    data += bytes([pad]) * pad
    out = b"".join(_aes_block(data[i:i + 16], _WORDS)
                   for i in range(0, len(data), 16))
    return out.hex().upper()


def _aes_decrypt_hex(hex_text):
    data = bytes.fromhex(hex_text.strip())
    out = b"".join(_aes_block(data[i:i + 16], _WORDS, decrypt=True)
                   for i in range(0, len(data), 16))
    if out:
        pad = out[-1]
        if 1 <= pad <= 16:
            out = out[:-pad]
    return out.decode("utf-8", "ignore")


def _clean(s):
    return "" if s is None else str(s).strip()


class Spider(BaseSpider):
    def init(self, extend=""):
        self.host = "https://www.kuaizhui.tv"
        ext = extend if isinstance(extend, str) else ""
        m = re.search(r"https?://[^\s&#,]+", ext or "")
        if m:
            self.host = m.group(0).rstrip("/")
        self.ua = (
            "Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36"
        )
        self.headers = {
            "User-Agent": self.ua,
            "Referer": self.host + "/",
            "Origin": self.host,
            "Accept-Language": "zh-CN,zh;q=0.9",
        }
        self._classes = None
        self._default_sub = {}
        self._session = requests.Session() if requests else None

    def getName(self):
        return "快追影视"

    def isVideoFormat(self, url):
        return bool(re.search(r"\.(m3u8|mp4|flv|mkv|ts)(\?|$)", url or "", re.I))

    def manualVideoCheck(self):
        return False

    def destroy(self):
        pass

    # ---------------- 接口 ----------------
    def _api(self, path, obj):
        body = _aes_encrypt_hex(json.dumps(obj, separators=(",", ":"),
                                           ensure_ascii=False))
        headers = dict(self.headers)
        headers.update({"Content-Type": "application/json",
                        "KV": "1", "V": _CLIENT_VERSION})
        text = ""
        try:
            if self._session is not None:
                resp = self._session.post(_API_HOST + path, data=body,
                                          headers=headers, timeout=15)
                text = resp.text
            else:
                req = Request(_API_HOST + path, data=body.encode(),
                              headers=headers, method="POST")
                try:
                    with urlopen(req, timeout=15) as resp:
                        text = resp.read().decode("utf-8", "ignore")
                except Exception as e:  # 分块响应不完整时用已读部分
                    partial = getattr(e, "partial", b"") or b""
                    text = partial.decode("utf-8", "ignore")
        except Exception:
            return None
        text = (text or "").strip()
        if not text:
            return None
        try:
            if re.fullmatch(r"[0-9A-Fa-f]+", text):
                return json.loads(_aes_decrypt_hex(text))
            return json.loads(text)
        except Exception:
            return None

    # ---------------- 卡片 -> vod ----------------
    @staticmethod
    def _vod_from_item(item):
        return {
            "vod_id": "%s|%s" % (item.get("VodID", ""),
                                 item.get("DataSource", "")),
            "vod_name": _clean(item.get("VodName")),
            "vod_pic": _clean(item.get("VodPicThumb")
                              or item.get("LocalVodPic")),
            "vod_remarks": _clean(item.get("VodRemarks")),
            "vod_year": _clean(item.get("VodYear")),
            "type_name": _clean(item.get("VodClass")),
            "vod_actor": _clean(item.get("VodActor")),
        }

    def _items_to_vods(self, items):
        vods, seen = [], set()
        for item in items or []:
            if not isinstance(item, dict) or not item.get("VodID"):
                continue
            vod = self._vod_from_item(item)
            if vod["vod_id"] not in seen:
                seen.add(vod["vod_id"])
                vods.append(vod)
        return vods

    # 各分类默认子类的 SubCategory (2026-12-23 实测); 用 list/more
    # 小响应代替分区块大响应 (约 25KB vs 200KB), 手机上解密才不超时
    _DEFAULT_SUB = {"1001": "10101", "1005": "501", "2": "201",
                    "1": "101", "4": "401", "3": "301", "37": "371",
                    "93": "95", "107": "108", "1002": "10101",
                    "1003": "10104"}

    def _sections(self, type_id):
        payload = self._api("/u/category/vod/list", {"Cond": {
            "ParentTypeID": int(type_id),
            "Paging": {"PageIndex": 0, "PageSize": 18}}})
        sections = (payload or {}).get("Vods") or []
        for section in sections:
            if section.get("SubCategory") and not section.get("IsIcon"):
                self._default_sub[str(type_id)] = \
                    str(section["SubCategory"])
                break
        return sections

    def _list_more(self, parent, sub, page, extend=None):
        extend = extend or {}
        payload = self._api("/u/category/vod/list/more", {"Cond": {
            "ParentTypeID": parent,
            "Sort": _clean(extend.get("Sort")),
            "Area": _clean(extend.get("Area")),
            "SubCategory": sub,
            "Year": _clean(extend.get("Year")),
            "Paging": {"PageIndex": page - 1, "PageSize": 18},
        }}) or {}
        return payload

    # ---------------- 首页 / 分类 ----------------
    def _get_classes(self):
        if self._classes is not None:
            return self._classes
        payload = self._api("/u/main/category", {})
        classes = []
        if isinstance(payload, list):
            for cat in payload:
                if isinstance(cat, dict) and cat.get("TypeID"):
                    classes.append({
                        "type_id": str(cat["TypeID"]),
                        "type_name": _clean(cat.get("DisplayName")
                                            or cat.get("TypeName")),
                    })
        if not classes:
            classes = [
                {"type_id": "1001", "type_name": "推荐"},
                {"type_id": "2", "type_name": "电视剧"},
                {"type_id": "1", "type_name": "电影"},
                {"type_id": "4", "type_name": "动漫"},
                {"type_id": "3", "type_name": "综艺"},
                {"type_id": "37", "type_name": "短剧"},
            ]
        self._classes = classes
        return classes

    def _filters_for(self, type_id):
        payload = self._api("/u/category/detail", {"TypeID": int(type_id)})
        rows = []
        for flt in (payload or {}).get("Filters") or []:
            code = _clean(flt.get("FilterCode"))
            if not code or code == "MainCategory":
                continue
            vals = []
            for opt in flt.get("FilterItems") or []:
                name = _clean(opt.get("ItemName"))
                value = _clean(opt.get("ItemValue"))
                if name:
                    vals.append({"n": name, "v": value})
            if len(vals) > 1:
                rows.append({"key": code,
                             "name": _clean(flt.get("FilterTitle")) or code,
                             "value": vals})
        return rows

    def homeContent(self, filter=False):
        classes = self._get_classes()
        filters = {}
        if filter:
            # 11 个分类的筛选并行取, 避免串行等十几次请求
            try:
                from concurrent.futures import ThreadPoolExecutor
                with ThreadPoolExecutor(max_workers=6) as pool:
                    results = pool.map(
                        lambda c: (c["type_id"],
                                   self._filters_for(c["type_id"])),
                        classes)
                    for type_id, rows in results:
                        if rows:
                            filters[type_id] = rows
            except Exception:
                for cat in classes:
                    rows = self._filters_for(cat["type_id"])
                    if rows:
                        filters[cat["type_id"]] = rows
        return {"class": classes, "filters": filters,
                "list": self.homeVideoContent()["list"]}

    def homeVideoContent(self):
        payload = self._list_more(1001, self._DEFAULT_SUB["1001"], 1)
        return {"list": self._items_to_vods(payload.get("Result") or [])}

    def categoryContent(self, tid, pg, filter=False, extend=None):
        tid = _clean(tid)
        page = max(1, int(pg or 1))
        extend = extend or {}
        # 排行榜 (1003) 服务端直查报错, 用推荐分类的殿堂神作榜代替
        parent = int(extend.get("MainCategory")
                     or (1001 if tid == "1003" else tid))
        sub = _clean(extend.get("SubCategory")) \
            or self._default_sub.get(tid) \
            or self._DEFAULT_SUB.get(tid, "")
        if not sub:
            self._sections(parent)
            sub = self._default_sub.get(str(parent), "")
        payload = self._list_more(parent, sub, page, extend)
        items = payload.get("Result") or []
        if not items and page == 1 and not _clean(extend.get("SubCategory")):
            # 默认子类可能已变更: 重新探一次分区块拿到新子类再查
            self._sections(parent)
            new_sub = self._default_sub.get(str(parent), "")
            if new_sub and new_sub != sub:
                payload = self._list_more(parent, new_sub, page, extend)
                items = payload.get("Result") or []
        paging = payload.get("Paging") or {}
        total = paging.get("AllCount") or len(items)
        pagecount = max(page, (total + 17) // 18) if total else page
        return {"list": self._items_to_vods(items), "page": page,
                "pagecount": pagecount, "limit": 18, "total": total}

    # ---------------- 搜索 ----------------
    def searchContent(self, key, quick=False, pg="1"):
        page = max(1, int(pg or 1))
        if page > 1 or not _clean(key):
            return {"list": [], "page": page, "pagecount": page}
        payload = self._api("/u/vod/search", {"VodName": _clean(key)})
        items = payload if isinstance(payload, list) else \
            (payload or {}).get("Result") or []
        return {"list": self._items_to_vods(items), "page": 1,
                "pagecount": 1, "limit": 36, "total": len(items)}

    # ---------------- 详情 ----------------
    @staticmethod
    def _encode_play(url, player_code, need_parse):
        raw = json.dumps({"u": url, "p": player_code, "n": bool(need_parse)},
                         separators=(",", ":")).encode()
        return base64.urlsafe_b64encode(raw).decode().rstrip("=")

    @staticmethod
    def _decode_play(play_id):
        try:
            pad = "=" * (-len(play_id) % 4)
            data = json.loads(base64.urlsafe_b64decode(play_id + pad))
            return data.get("u", ""), data.get("p", ""), bool(data.get("n"))
        except Exception:
            return play_id, "", False

    def detailContent(self, ids):
        raw = _clean(ids[0]) if isinstance(ids, (list, tuple)) and ids \
            else _clean(ids).split(",")[0]
        m = re.search(r"/detail/([A-Za-z0-9_-]+)", raw)
        if m:  # 站点详情链接: base64("{VodID}|{DataSource}")
            try:
                token = m.group(1)
                raw = base64.urlsafe_b64decode(
                    token + "=" * (-len(token) % 4)).decode()
            except Exception:
                pass
        vod_id, _, source = raw.partition("|")
        if not vod_id.isdigit():
            return {"list": []}
        payload = self._api("/u/vod/detail", {
            "VodID": int(vod_id), "SuggestCount": 36,
            **({"DataSource": source} if source else {})}) or {}
        if not payload:
            return {"list": []}

        meta = {}
        for entry in payload.get("VodTypes") or []:
            if isinstance(entry, dict):
                meta[_clean(entry.get("Type"))] = _clean(entry.get("Content"))

        play_from, play_url = [], []
        for player in payload.get("Players") or []:
            if not isinstance(player, dict):
                continue
            eps = []
            for ep in player.get("Contents") or []:
                if not isinstance(ep, dict) or not ep.get("Url"):
                    continue
                name = _clean(ep.get("EpisodeTitle")) or "正片"
                eps.append("%s$%s" % (
                    re.sub(r"[$#]", " ", name),
                    self._encode_play(
                        ep["Url"], _clean(player.get("PlayerCode")),
                        ep.get("NeedParse", player.get("NeedParse")))))
            if eps:
                play_from.append(_clean(player.get("PlayerName")) or "快追影视")
                play_url.append("#".join(eps))

        vod = {
            "vod_id": raw,
            "vod_name": _clean(payload.get("Title")) or vod_id,
            "vod_pic": _clean(payload.get("PosterUrl")),
            "type_name": meta.get("category", ""),
            "vod_year": meta.get("year", ""),
            "vod_area": meta.get("area", ""),
            "vod_remarks": meta.get("total_episodes", ""),
            "vod_director": meta.get("director", ""),
            "vod_actor": meta.get("actor", ""),
            "vod_lang": meta.get("language", ""),
            "vod_content": _clean(payload.get("Summary")),
            "vod_play_from": "$$$".join(play_from) or "快追影视",
            "vod_play_url": "$$$".join(play_url),
        }
        return {"list": [vod]}

    # ---------------- 播放 ----------------
    def playerContent(self, flag, id, vipFlags=None):
        url, player_code, need_parse = self._decode_play(_clean(id))
        header = {"User-Agent": self.ua, "Referer": self.host + "/",
                  "Origin": self.host}
        if need_parse and url:
            for _ in range(2):  # 解析接口偶发报错, 重试一次
                payload = self._api(
                    "/u/vod/parse/url",
                    {"Url": url, "PlayerCode": player_code}) or {}
                resolved = _clean(payload.get("Url"))
                if resolved:
                    url = resolved
                    break
        if url and self.isVideoFormat(url):
            return {"parse": 0, "playUrl": "", "url": url, "header": header}
        return {"parse": 1, "playUrl": "", "url": url, "header": header}
