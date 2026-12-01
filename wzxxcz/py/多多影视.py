# coding=utf-8
"""
多多影视 dduotv01.top | TVBox Python 爬虫
站点类型: Vue SPA + /api.php/web/ 系列 JSON API (苹果CMS二次开发)
鉴权: 所有 api.php 请求头带 web-sign: ddtvf65f3a83d6d9ad6f

已完全攻破:
  - 首页/分类/筛选/搜索/详情/副标题/线路顺序/数量核对
  - 关键坑: filter/vod 的 type_id 参数无效，必须用 type_name 中文名!

播放层(已完全攻破, 纯 Python 无 WASM):
  - 所有线路 play_url 是加密串, 真链须 POST /api.php/web/decode/url (protobuf) 解码.
  - 请求 protobuf: 1=加密串 2=原始线路名(from) 3=毫秒time 4=nonce(16字节hex)
      5=sign(大写64hex) 6=com.web.player 7=1
  - 签名公式(经 WASM 内存 dump + SHA256 校验 100% 命中):
      sign = SHA256("finger={FINGER}&id=com.web.player&nonce={nonce}&sk={SK}&time={ms}&v=1")
  - FINGER/SK 均为固定常量(从 wasm 数据段提取), nonce=os.urandom(16).hex(), ms=当前毫秒.
  - 实测 6 条线路 5 条可解出真链(CO4K 站点自身 PLATFORM_NOT_ALLOWED, 浏览器亦如此).
  - 已实测: http://43.248.3.46:7788/m3u8/pan1.php?token=... 等真实 m3u8 直链.
"""
import re
import os
import sys
import json
import time
import hashlib
import urllib.parse

try:
    import requests as _requests
    try:
        import urllib3
        urllib3.disable_warnings()
    except Exception:
        pass
except ImportError:
    _requests = None

try:
    from base.spider import Spider
except ImportError:
    import requests as _rq
    class _BaseSpider:
        def __init__(self): self._session = None
        @property
        def _sess(self):
            if self._session is None:
                self._session = _rq.Session()
            return self._session
        def fetch(self, url, headers=None, **kw):
            timeout = kw.pop('timeout', 15)
            r = self._sess.get(url, headers=headers, timeout=timeout, **kw)
            r.encoding = 'utf-8'
            return r
        def post(self, url, headers=None, data=None, **kw):
            timeout = kw.pop('timeout', 15)
            return self._sess.post(url, headers=headers, data=data, timeout=timeout, **kw)
        def log(self, *a, **kw):
            try: print("[dduo]", *a)
            except Exception: pass
    Spider = _BaseSpider

sys.path.append('..')

HOST = "https://dduotv01.top"
WEB_SIGN = "ddtvf65f3a83d6d9ad6f"
X_CLIENT = "8f3d2a1c7b6e5d4c9a0b1f2e3d4c5b6a"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"

# 分类: type_id 仅用于映射, 筛选时必须用 type_name (type_id 参数无效!)
CLASSES = [
    {"type_id": "1", "type_name": "电影"},
    {"type_id": "2", "type_name": "剧集"},
    {"type_id": "3", "type_name": "动漫"},
    {"type_id": "4", "type_name": "综艺"},
]
TYPE_NAME = {c["type_id"]: c["type_name"] for c in CLASSES}
TYPE_ID = {v: k for k, v in TYPE_NAME.items()}

_SORTS = [{"n": "人气", "v": "hits"}, {"n": "最新", "v": "time"},
          {"n": "评分", "v": "score"}, {"n": "年份", "v": "year"}]

# 筛选配置: 与网站 TypePage 完全一致 (2026 年)
_FILTERS = {
    "电影": {
        "class": ["动作","喜剧","爱情","科幻","恐怖","悬疑","犯罪","战争","动画","冒险","历史","灾难","纪录","剧情"],
        "area": ["大陆","香港","台湾","美国","日本","韩国","泰国","印度","英国","法国","德国","加拿大","西班牙","意大利","澳大利亚"],
        "year_start": 2016,
        "year_extra": ["2015-2011","2010-2000","90年代","80年代","更早"],
    },
    "剧集": {
        "class": ["爱情","古装","武侠","历史","家庭","喜剧","悬疑","犯罪","战争","奇幻","科幻","恐怖"],
        "area": ["大陆","香港","台湾","美国","日本","韩国","泰国","英国"],
        "year_start": 2021,
        "year_extra": ["2020-2016","2015-2011","2010-2000","更早"],
    },
    "综艺": {
        "class": ["真人秀","音乐","脱口秀","歌舞","爱情"],
        "area": ["大陆","香港","台湾","美国","日本","韩国"],
        "year_start": 2011,
        "year_extra": ["更早"],
    },
    "动漫": {
        "class": ["冒险","奇幻","科幻","武侠","悬疑"],
        "area": ["大陆","日本","欧美"],
        "year_start": 2011,
        "year_extra": ["更早"],
    },
}

def _years(start, extra):
    from datetime import datetime
    now = datetime.now().year
    vals = [{"n": "全部", "v": ""}]
    vals += [{"n": str(y), "v": str(y)} for y in range(now, start - 1, -1)]
    vals += [{"n": x, "v": x} for x in extra]
    return vals

FILTERS = {}
for c in CLASSES:
    tn = c["type_name"]
    cfg = _FILTERS[tn]
    FILTERS[c["type_id"]] = [
        {"key": "class", "name": "分类", "value": [{"n": "全部", "v": ""}] + [{"n": x, "v": x} for x in cfg["class"]]},
        {"key": "area", "name": "地区", "value": [{"n": "全部", "v": ""}] + [{"n": x, "v": x} for x in cfg["area"]]},
        {"key": "year", "name": "年份", "value": _years(cfg["year_start"], cfg["year_extra"])},
        {"key": "sort", "name": "排序", "value": _SORTS},
    ]

# 线路排序权重 (与网站 vodplayer.sort 一致, 升序)
_LINE_SORT = {
    "qiyi": 2.6, "bilibili": 2.5, "youku": 2.4, "PAN1": 2.4, "qq": 2.3,
    "zijianm3u8": 2.3, "mgtv": 2.2, "CO4K": 2.0, "co": 1.4, "NBY": 1.2,
    "qsvip": 1.1, "BBA": 0.1,
}
_LINE_SHOW = {
    "qiyi": "奇艺", "youku": "优酷", "qq": "腾讯", "mgtv": "芒果",
    "bilibili": "bilibili", "PAN1": "PO蓝光", "zijianm3u8": "ZJ4K",
    "CO4K": "CO4K", "co": "CO蓝光", "NBY": "NB蓝光", "qsvip": "青山蓝光", "BBA": "BB蓝光",
}

API = {
    "home": "/api.php/web/index/home",
    "filter": "/api.php/web/filter/vod",
    "search": "/api.php/web/search/index",
    "detail": "/api.php/web/vod/get_detail",
    "decode": "/api.php/web/decode/url",
    "aggregate": "/api.php/web/internal/search_aggregate",
}

# ---- 播放解码签名常量(从 wasm 提取, 已验证 SHA256 命中) ----
SIGN_FINGER = "WF-2c064bc5b3400788f31b848849bc3a60f835423ba2dfe69d7ea93974c216e4f2"
SIGN_SK = "WEB-50a8e9c84a1dc05669a692ded99a2dac46527229e607a7be15db88dbc59059d1"
SIGN_ID = "com.web.player"
# 站点线路显示名(show) -> 解码用的原始线路名(from)
SHOW_TO_FROM = {
    "奇艺": "qiyi", "优酷": "youku", "腾讯": "qq", "芒果": "mgtv",
    "bilibili": "bilibili", "PO蓝光": "PAN1", "ZJ4K": "zijianm3u8",
    "CO4K": "CO4K", "CO蓝光": "co", "NB蓝光": "NBY",
    "青山蓝光": "qsvip", "BB蓝光": "BBA",
}


class Spider(Spider):

    def getName(self):
        return "多多影视"

    def init(self, extend=""):
        self.site = HOST
        self.headers = {
            "User-Agent": UA,
            "Accept": "application/json",
            "web-sign": WEB_SIGN,
            "X-Client": X_CLIENT,
            "Referer": self.site + "/",
        }
        self._show2from = dict(SHOW_TO_FROM)  # 显示名->原始线路名(可由详情动态补充)
        self._decode_cache = {}  # ticket -> 真链(短期缓存)
        # 线路元数据: 显示名 -> {from, decode, external, site_key}
        # decode=0 明文直链; decode=1 需签名解码; external 站外聚合
        self._route_meta = {}
        # 自建 session: 完全不依赖基类私有属性(真机 Spider 无 _sess/fetch 差异)
        self._session = None
        if _requests is not None:
            try:
                s = _requests.Session()
                s.verify = False
                try:
                    ad = _requests.adapters.HTTPAdapter(
                        pool_connections=8, pool_maxsize=8, max_retries=0)
                    s.mount("https://", ad)
                    s.mount("http://", ad)
                except Exception:
                    pass
                self._session = s
            except Exception:
                self._session = None

    # ---------- 通用请求 ----------
    def _http(self, method, url, headers=None, params=None, data=None, timeout=20):
        """统一 HTTP: 优先自建 session, 回退基类 self.fetch/self.post(兼容各壳子)."""
        if self._session is not None:
            try:
                if method == "POST":
                    return self._session.post(url, data=data, headers=headers,
                                              timeout=timeout, verify=False)
                return self._session.get(url, params=params, headers=headers,
                                         timeout=timeout, verify=False)
            except Exception:
                pass
        # 回退基类方法(不同壳子签名不一, 逐个尝试)
        # 注意: 基类 fetch 通常不支持 params, 必须手动拼进 URL, 否则筛选/搜索/详情全空
        try:
            if method == "POST":
                try:
                    return self.post(url, data=data, headers=headers, timeout=timeout)
                except TypeError:
                    return self.post(url, data=data, headers=headers)
            else:
                if params:
                    try:
                        from urllib.parse import urlencode
                        sep = "&" if "?" in url else "?"
                        url = url + sep + urlencode(params)
                    except Exception:
                        pass
                try:
                    rsp = self.fetch(url, headers=headers, timeout=timeout)
                except TypeError:
                    rsp = self.fetch(url, headers=headers)
                if rsp is not None:
                    return rsp
        except Exception:
            pass
        # 最后兜底: urllib 原生(关闭 SSL 校验), 真机无 requests/基类 fetch 异常时仍可用
        try:
            import ssl
            import urllib.request as _ur
            ctx = ssl._create_unverified_context()
            final_url = url
            if params:
                from urllib.parse import urlencode
                final_url += ("&" if "?" in url else "?") + urlencode(params)
            payload = data if isinstance(data, bytes) else (data.encode() if data else None)
            req = _ur.Request(final_url, data=payload, headers=headers or {},
                              method=method)
            resp = _ur.urlopen(req, timeout=timeout, context=ctx)
            class _R:
                def __init__(self, b, h):
                    self.content = b
                    self.headers = h
                    self.text = b.decode("utf-8", "ignore")
            return _R(resp.read(), resp.headers)
        except Exception:
            return None

    def _api(self, path, params=None):
        url = self.site + path
        try:
            rsp = self._http("GET", url, headers=self.headers, params=params)
            if rsp is None:
                return {}
            text = rsp.text or ""
            if not text and hasattr(rsp, "content"):
                text = rsp.content.decode("utf-8", "ignore")
            try:
                return json.loads(text)
            except Exception:
                self.log("api 非JSON", path, text[:100])
                return {}
        except Exception as e:
            self.log("api fail", path, e)
            return {}

    def _items(self, data):
        """把列表项统一成 TVBox 卡片"""
        out = []
        for it in data or []:
            vid = it.get("vod_id")
            if not vid:
                continue
            out.append({
                "vod_id": str(vid),
                "vod_name": it.get("vod_name", ""),
                "vod_pic": it.get("vod_pic", ""),
                "vod_remarks": it.get("vod_remarks", ""),
            })
        return out

    # ---------- 首页 ----------
    def homeContent(self, filter=False):
        return {"class": CLASSES, "filters": FILTERS}

    def homeVideoContent(self):
        d = self._api(API["home"])
        rec = ((d.get("data") or {}).get("recommend") or [])
        return {"list": self._items(rec)}

    # ---------- 分类/筛选 ----------
    def categoryContent(self, tid, pg, filter, extend):
        if isinstance(extend, str):
            try: extend = json.loads(extend)
            except Exception: extend = {}
        extend = extend or {}
        params = {"type_name": TYPE_NAME.get(str(tid), "电影"), "page": int(pg),
                  "sort": extend.get("sort") or "hits"}
        for k in ("class", "area", "year"):
            v = extend.get(k, "")
            if v and v != "全部":
                params[k] = v
        d = self._api(API["filter"], params)
        lst = self._items(d.get("data") or [])
        has_more = len(d.get("data") or []) >= 18
        pagecount = 9999 if has_more else int(pg)
        return {"list": lst, "page": int(pg), "pagecount": pagecount,
                "limit": 24, "total": 1000 if TYPE_NAME.get(str(tid)) else 1000}

    # ---------- 搜索 ----------
    def searchContent(self, key, quick, pg="1"):
        d = self._api(API["search"], {"wd": key, "page": int(pg), "limit": 15})
        return {"list": self._items(d.get("data") or []), "page": int(pg),
                "pagecount": 9999, "limit": 15, "total": 999}

    def searchContentPage(self, key, quick, pg="1"):
        return self.searchContent(key, quick, pg)

    # ---------- 详情 ----------
    def detailContent(self, ids):
        if not ids:
            return {"list": []}
        vid = str(ids[0]).split("/")[0]
        d = self._api(API["detail"], {"vod_id": vid})
        arr = d.get("data") or []
        if not arr:
            return {"list": []}
        v = arr[0]
        players = d.get("vodplayer") or []

        # 线路排序: 按 vodplayer.sort 升序, 显示名用 show
        pinfo = {}
        for p in players:
            f = p.get("from")
            show = p.get("show") or f
            pinfo[f] = {"show": show, "sort": float(p.get("sort") or 9999)}
            # 记录 显示名->原始from, 供 playerContent 解码用
            if show and f:
                try:
                    self._show2from[show] = f
                except Exception:
                    pass
        froms = [x for x in (v.get("vod_play_from") or "").split("$$$") if x]
        urls = [x for x in (v.get("vod_play_url") or "").split("$$$") if x]

        def _eps(u):
            out = []
            for seg in (u or "").split("#"):
                if "$" not in seg:
                    continue
                name, val = seg.split("$", 1)
                if name.strip() and val.strip():
                    out.append((name.strip(), val.strip()))
            return out

        # ---- 站内线路(5条) ----
        pairs = []  # (sort, show, from, decode, external, site_key, eps)
        for f, u in zip(froms, urls):
            eps = _eps(u)
            if not eps:
                continue
            info = pinfo.get(f, {})
            show = info.get("show") or _LINE_SHOW.get(f, f) or f
            dec = str(info.get("decode", 1))
            pairs.append((float(info.get("sort", _LINE_SORT.get(f, 9999))),
                          show, f, dec, False, "", eps))
            self._route_meta[show] = {"from": f, "decode": dec,
                                      "external": False, "site_key": ""}

        # ---- 站外聚合线路(按片名查, 与网站一致) ----
        name = (v.get("vod_name") or "").strip()
        if name:
            try:
                agg = self._api(API["aggregate"], {"name": name}) or {}
                adata = agg.get("data") or []
                if isinstance(adata, list):
                    for i, x in enumerate(adata):
                        eps = _eps(x.get("vod_play_url") or "")
                        if not eps:
                            continue
                        site_key = (x.get("site_key") or "").strip()
                        show = (x.get("site_name") or "").strip()
                        if not show:
                            show = (x.get("vod_play_from") or site_key
                                    or ("external_%d" % i)).strip()
                        dec = str(x.get("decode_status", 1))
                        frm = (x.get("vod_play_from") or site_key or show).strip()
                        srt = x.get("sort")
                        try:
                            srt = float(srt)
                        except Exception:
                            srt = 1000.0 + i
                        pairs.append((srt, show, frm, dec, True, site_key, eps))
                        self._route_meta[show] = {
                            "from": frm, "decode": dec,
                            "external": True, "site_key": site_key}
            except Exception as e:
                self.log("aggregate fail", e)

        # 同名线路去重(站内优先), 然后按 sort 升序——与网站 It()/聚合排序一致
        pairs.sort(key=lambda x: x[0])
        play_from, play_url = [], []
        seen = set()
        for srt, show, frm, dec, ext, skey, eps in pairs:
            if show in seen:
                continue
            seen.add(show)
            play_from.append(show)
            play_url.append("#".join("%s$%s" % (n, u) for n, u in eps))

        sub = (v.get("vod_sub") or "").strip()
        content = (v.get("vod_content") or "").strip()
        content = re.sub(r"<[^>]+>", "", content).replace("&nbsp;", " ")
        content = INTRO_PREFIX + "\n" + content

        detail = {
            "vod_id": vid,
            "vod_name": v.get("vod_name", ""),
            "vod_pic": v.get("vod_pic", ""),
            "vod_content": content,
            "vod_actor": v.get("vod_actor", ""),
            "vod_director": v.get("vod_director", ""),
            "vod_area": v.get("vod_area", ""),
            "vod_year": str(v.get("vod_year", "")),
            "vod_remarks": v.get("vod_remarks", ""),
            "vod_score": str(v.get("vod_douban_score", "")),
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url),
        }
        if sub:
            detail["vod_sub"] = sub
        return {"list": [detail]}

    # ---------- 播放 ----------
    @staticmethod
    def _varint(n):
        out = b""
        while True:
            b = n & 0x7F
            n >>= 7
            if n:
                out += bytes([b | 0x80])
            else:
                out += bytes([b])
                return out

    @classmethod
    def _pb_field_bytes(cls, idx, val):
        if isinstance(val, str):
            val = val.encode("utf-8")
        return cls._varint((idx << 3) | 2) + cls._varint(len(val)) + val

    @classmethod
    def _pb_field_varint(cls, idx, n):
        return cls._varint((idx << 3) | 0) + cls._varint(n)

    def _build_decode_body(self, ticket, line_from):
        """纯 Python 构造解码 protobuf(签名公式已验证命中 WASM)."""
        nonce = os.urandom(16).hex()
        ms = str(int(time.time() * 1000))
        raw = ("finger=%s&id=%s&nonce=%s&sk=%s&time=%s&v=1"
               % (SIGN_FINGER, SIGN_ID, nonce, SIGN_SK, ms))
        sign = hashlib.sha256(raw.encode("utf-8")).hexdigest().upper()
        body = (self._pb_field_bytes(1, ticket)
                + self._pb_field_bytes(2, line_from)
                + self._pb_field_varint(3, int(ms))
                + self._pb_field_bytes(4, nonce)
                + self._pb_field_bytes(5, sign)
                + self._pb_field_bytes(6, SIGN_ID)
                + self._pb_field_varint(7, 1))
        return body

    @staticmethod
    def _parse_decode_resp(data):
        """解析响应 protobuf: 1=code 2=msg 3=真链."""
        def rv(i):
            v = 0; s = 0
            while i < len(data):
                x = data[i]; i += 1
                v |= (x & 0x7F) << s
                if not (x & 0x80):
                    return v, i
                s += 7
            return v, i
        fields = {}

        i = 0
        while i < len(data):
            try:
                key, i = rv(i)
            except Exception:
                break
            f = key >> 3; w = key & 7
            if w == 2:
                try:
                    ln, i = rv(i)
                except Exception:
                    break
                val = data[i:i + ln]
                i += ln
                try:
                    fields[f] = val.decode("utf-8")
                except Exception:
                    fields[f] = val.decode("utf-8", "ignore")
            elif w == 0:
                v, i = rv(i)
                fields[f] = v
            else:
                break
        return fields

    def _decode_ticket(self, ticket, line_from):
        """POST 解码加密票, 返回真链或 None."""
        ck = ticket[:80]
        if ck in self._decode_cache:
            return self._decode_cache[ck]
        body = self._build_decode_body(ticket, line_from)
        hdr = dict(self.headers)
        hdr["Content-Type"] = "application/x-protobuf"
        try:
            url = self.site + API["decode"]
            rsp = self._http("POST", url, headers=hdr, data=body)
            if rsp is None:
                return None
            raw = rsp.content
            f = self._parse_decode_resp(raw)
            code = f.get(1)
            real = f.get(3) or ""
            if code == 1 and real and real.startswith("http"):
                self._decode_cache[ck] = real
                return real
            self.log("decode fail", code, f.get(2))
        except Exception as e:
            self.log("decode err", e)
        return None

    def playerContent(self, flag, id, vipFlags):
        """flag=线路显示名, id=票. 明文直出 / 加密签名解码 / 第三方网页嗅探."""
        header = {"User-Agent": UA, "Referer": self.site + "/"}
        try:
            ticket = str(id or "").strip()
            meta = self._route_meta.get(str(flag), {}) if hasattr(self, "_route_meta") else {}
            line_from = meta.get("from") or self._show2from.get(str(flag), str(flag))

            # 1) 第三方视频网页(iqiyi/qq/youku...) -> 交壳子嗅探(不是直链!)
            if re.search(r"(iqiyi\.com|v\.qq\.com|youku\.com|mgtv\.com|bilibili\.com)", ticket):
                return {"parse": 1, "playUrl": "", "url": ticket, "header": header}

            # 2) 明文直链(m3u8/mp4) -> 直接播(站外 decode=0 及部分站内)
            if ticket.startswith("http"):
                return {"parse": 0, "playUrl": "", "url": ticket, "header": header}

            # 3) 本站加密票 -> 纯 Python 签名解码换真链
            if ticket.startswith(("PAN1-", "zijian_", "NBY-", "jjkk-", "CO4K_", "co_")):
                real = self._decode_ticket(ticket, line_from)
                if real:
                    return {"parse": 0, "playUrl": "", "url": real, "header": header}
                return {"parse": 1, "playUrl": "", "url": "", "header": header}

            # 4) 未知票型: 先尝试解码, 失败则嗅探
            real = self._decode_ticket(ticket, line_from)
            if real:
                return {"parse": 0, "playUrl": "", "url": real, "header": header}
        except Exception as e:
            self.log("playerContent err", e)
        return {"parse": 1, "playUrl": "", "url": "", "header": header}

    def isVideoFormat(self, url):
        return ".m3u8" in url or ".mp4" in url or url.startswith("http")

    def manualVideoCheck(self):
        return False

    def localProxy(self, param):
        return None

    def destroy(self):
        pass

    def close(self):
        self.destroy()


if __name__ == '__main__':
    pass
