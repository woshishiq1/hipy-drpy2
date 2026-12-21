# coding=utf-8
"""
大马猴影视 skykb.com | TVBox Python 爬虫 
关键:
  - 风控铁律 (curl_cffi 实证): 服务端按 TLS 指纹识别客户端, python 裸指纹
      (urllib/requests) 列表放行但 get_detail 线路/search_aggregate 站外线路被
      静默掐除(200+空数据); 浏览器指纹全放行 => 传输层优先 curl_cffi
      impersonate=chrome131, 缺失时走 shell fetch + 空线路自动换通道重取
  - Vue SPA + ewave 家族 web API (/api.php/web/...), 签名体系:
      每请求现生成 x-aid/x-ave/x-time/x-nonc/x-sign (+x-platform: web + X-Client)
      sign = SHA256("finger={finger}&id={appId}&nonce={16字节hex随机}&sk={secretKey}&time={毫秒}&v=1").upper()
      常量 appId=cde75dbd61ce274e07e8ce29 finger=505a0e62069a061e07698eb4b6327d88
           secretKey=9b1fccddb6f8e1b385de7e6e736e050144a7f3a208130fff  (挖自 index-DCEjsse9.js)
  - 路由: 分类列表 GET /api.php/web/filter/vod (必须 type_name+type_id 字符串双传!
          只传 type_id 服务端不按分类过滤 => 全站混杂+total 封顶1000 假值;
          带 type_name 后精确过滤 total 真值; page,sort 默认hits,class,area,year)
          搜索   GET /api.php/web/search/index (wd,page,limit=15)
          详情   GET /api.php/web/vod/get_detail (vod_id) -> data[0] + vodplayer[]
          解码   POST /api.php/web/decode/url (protobuf: 1=url 2=vodFrom 3=ts 4=nonce 5=sign 6=appId 7=v=1)
                 响应 protobuf: field1=code field2=msg field3=真实直链(m3u8/mp4)
  - 剧集 url 是 dmh1. 开头加密串 = 短时效令牌! (网站 play.js 有 PlayTokenExpiredError
      9001 逻辑: 过期即重拉详情换新令牌再解码, 我们完全同款):
      playerContent 播放时先用打包令牌试解码, 失败(9001/9002过期/无效)立即重拉
      get_detail 取新鲜令牌按线路from+集名定位再解码 => 网站秒播放同款体验
  - 线路全景 (2026-12-20 play.js 挖掘实证): 网站播放页5条线路 =
      站内 get_detail (vod_play_from$$$段, lzm3u8云播/Ace/RR...) 
      + 站外聚合 GET /api.php/web/internal/search_aggregate?vod_id=xxx
        (极速jsm3u8/暴风bfzym3u8/爱坤ikm3u8, 全明文直链无需解码)
      合并顺序: 站内按 vodplayer.sort (0/4/5) 在前, 站外 sort=99 在后 =>
      云播 ACE 极速 暴风 爱坤, 与网站完全一致
  - 播放头铁律: 直链一律裸 UA, 绝不带 Referer! (暴风 baofeng12.com 带
      Referer 直接404 实证; 极速/爱坤/云播 lzcdn27 裸UA 全200)
  - RR 线路 after_parse_status=1: 解码后包 mediaProxy?vodFrom=&url= 再播
  - 数量实时同步: filter/vod 响应外层 total/pageCount 直接透传 (服务端 total 封顶1000,
      剧集p42=16条/p43=0条实证, 网站一变我们跟着变, 零写死)
  - 排序: hits人气 / time最新 / score评分 / year年份 (4项, 挖自 TypePage)
  - 筛选: class/area/year 逐分类快照逐字抄自 index/home categories.filter_options
  - 首屏铁律: homeContent 零网络毫秒级; homeVideoContent 走 index/home
  - 简介 INTRO_PREFIX 一字不改
"""
import re
import sys
import json
import time
import secrets
import hashlib
import urllib.parse
import urllib.request
import ssl

sys.path.append('..')

# 浏览器 TLS 指纹传输层 (2026-12-20 风控实证):
#   服务端按 TLS 指纹识别客户端 —— python 裸指纹(urllib/requests) 列表接口放行,
#   但 get_detail 线路 / search_aggregate 站外线路 被静默掐除(返回200但无播放数据);
#   浏览器指纹放行一切。curl_cffi 模拟浏览器指纹后立即恢复。必须优先走此通道!
try:
    from curl_cffi import requests as _cf_requests
    _HAS_CF = True
except Exception:
    _cf_requests = None
    _HAS_CF = False
_CF_IMPERSONATE = "chrome131"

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

        def fetch(self, url, headers=None, data=None, **kw):
            timeout = kw.pop('timeout', 15)
            r = self._sess.post(url, data=data, headers=headers,
                                timeout=timeout) if data else \
                self._sess.get(url, headers=headers, timeout=timeout)
            r.encoding = 'utf-8'
            return r

        def log(self, *a, **kw):
            try:
                print("[skykb]", *a)
            except Exception:
                pass

    Spider = _BaseSpider


HOST = "https://skykb.com"
API = HOST + "/api.php/web"
SION_ID = "6ac4b6643b9fea31774d1157"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")

# 签名常量 (挖自 /assets/index-DCEjsse9.js, 长期稳定)
_APP_ID = "cde75dbd61ce274e07e8ce29"
_FINGER = "505a0e62069a061e07698eb4b6327d88"
_SECRET = "9b1fccddb6f8e1b385de7e6e736e050144a7f3a208130fff"
_X_CLIENT = "YOUR_PUBLIC_CLIENT_ID"   # 网站源码字面量, 原样回传

INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"

# 一级分类 (index/home categories 实测: 剧集22/电影23/动漫24/综艺25)
CLASSES = [
    {"type_id": "22", "type_name": "剧集"},
    {"type_id": "23", "type_name": "电影"},
    {"type_id": "24", "type_name": "动漫"},
    {"type_id": "25", "type_name": "综艺"},
]

# 排序 (TypePage JS 实证 4项)
_SORTS = [{"n": "人气", "v": "hits"},
          {"n": "最新", "v": "time"},
          {"n": "评分", "v": "score"},
          {"n": "年份", "v": "year"}]
_SORT_ALIAS = {"hits": "hits", "time": "time", "score": "score", "year": "year",
               "人气": "hits", "最新": "time", "评分": "score", "年份": "year",
               "play_hot": "hits", "group_douban": "score"}

# 逐分类筛选快照: 逐字抄自 GET /api.php/web/index/home -> categories.filter_options
# (2026-12-20 实证; class/area/year 三维, 显示名即传参值)
_FILTER_RAW = {
    "22": {
        "class": ["爱情", "古装", "武侠", "历史", "家庭", "喜剧", "悬疑", "犯罪", "战争", "奇幻", "科幻", "恐怖"],
        "area":  ["大陆", "香港", "台湾", "美国", "日本", "韩国", "泰国", "英国"],
        "year":  ["2026", "2025", "2024", "2023", "2022", "2021",
                  "2020-2016", "2015-2011", "2010-2000"],
    },
    "23": {
        "class": ["动作", "喜剧", "爱情", "科幻", "恐怖", "悬疑", "犯罪", "战争", "动画",
                  "冒险", "历史", "灾难", "纪录", "剧情"],
        "area":  ["大陆", "香港", "台湾", "美国", "日本", "韩国", "泰国", "印度", "英国",
                  "法国", "德国", "加拿大", "西班牙", "意大利", "澳大利亚"],
        "year":  ["2026", "2025", "2024", "2023", "2022", "2021", "2020", "2019", "2018",
                  "2017", "2016", "2015-2011", "2010-2000", "90年代", "80年代"],
    },
    "24": {
        "class": ["冒险", "奇幻", "科幻", "武侠", "悬疑"],
        "area":  ["大陆", "日本", "欧美"],
        "year":  ["2026", "2025", "2024", "2023", "2022", "2021", "2020", "2019", "2018",
                  "2017", "2016", "2015", "2014", "2013", "2012", "2011"],
    },
    "25": {
        "class": ["真人秀", "音乐", "脱口秀", "歌舞", "爱情"],
        "area":  ["大陆", "香港", "台湾", "美国", "日本", "韩国"],
        "year":  ["2026", "2025", "2024", "2023", "2022", "2021", "2020", "2019", "2018",
                  "2017", "2016", "2015", "2014", "2013", "2012", "2011"],
    },
}

FILTERS = {}
for _tid, _d in _FILTER_RAW.items():
    FILTERS[_tid] = [
        {"key": "class", "name": "剧情", "value": [{"n": "全部", "v": ""}] + [{"n": x, "v": x} for x in _d["class"]]},
        {"key": "area", "name": "地区", "value": [{"n": "全部", "v": ""}] + [{"n": x, "v": x} for x in _d["area"]]},
        {"key": "year", "name": "年份", "value": [{"n": "全部", "v": ""}] + [{"n": x, "v": x} for x in _d["year"]]},
        {"key": "sort", "name": "排序", "value": _SORTS},
    ]

_DIM_KEYS = ("class", "area", "year", "sort")

_CTX = ssl.create_default_context()
_CTX.check_hostname = False
_CTX.verify_mode = ssl.CERT_NONE


def _varint(n):
    out = b''
    while True:
        b7 = n & 0x7f
        n >>= 7
        out += bytes([b7 | (0x80 if n else 0)])
        if not n:
            break
    return out


def _pb_str(tag, s):
    b = s.encode('utf-8')
    return bytes([tag << 3 | 2]) + _varint(len(b)) + b


class Spider(Spider):

    def getName(self):
        return "大马猴影视"

    def init(self, extend=""):
        try:
            self.extend = json.loads(extend) if extend else {}
        except Exception:
            self.extend = {}
        self.site_url = (self.extend.get("site") or HOST).rstrip("/")
        self.api = (self.extend.get("api") or API).rstrip("/")
        self.headers = {
            "User-Agent": UA,
            "Accept": "application/json",
            "x-platform": "web",
            "X-Client": _X_CLIENT,
            "Referer": self.site_url + "/",
        }
        self.default_pic = self.site_url + "/nofound.svg?v=3"
        self._play_cache = {}
        self.log("init: site=%s api=%s | VER=20251220c (type_name分类修正+curl_cffi浏览器指纹+换通道重取)" % (self.site_url, self.api))

    # ===================== 签名体系 =====================
    def _signed_headers(self):
        t = str(int(time.time() * 1000))
        nonce = secrets.token_hex(16)
        raw = ("finger=%s&id=%s&nonce=%s&sk=%s&time=%s&v=1"
               % (_FINGER, _APP_ID, nonce, _SECRET, t))
        sign = hashlib.sha256(raw.encode('utf-8')).hexdigest().upper()
        h = dict(self.headers)
        h.update({
            "x-aid": _APP_ID,
            "x-ave": "1",
            "x-time": t,
            "x-nonc": nonce,
            "x-sign": sign,
        })
        return h

    # ===================== 网络层 =====================
    def _http(self, url, headers, data=None, timeout=15):
        """统一传输层: 优先 curl_cffi 浏览器TLS指纹; 缺失/失败时走 shell fetch。
        self._alt_transport=True 时反转优先级 (风控换通道重试用)"""
        cf = _cf_requests if _HAS_CF else None
        primary_cf = (cf is not None) != bool(getattr(self, "_alt_transport", False))
        if cf is not None and primary_cf:
            try:
                if data is not None:
                    r = cf.post(url, headers=headers, data=data,
                                impersonate=_CF_IMPERSONATE, timeout=timeout, verify=False)
                else:
                    r = cf.get(url, headers=headers,
                               impersonate=_CF_IMPERSONATE, timeout=timeout, verify=False)
                return r.content
            except Exception as e:
                self.log("cf 传输失败, 转备用通道: %s" % str(e)[:80])
        # 备用: shell fetch / requests
        try:
            if data is not None:
                rsp = self.fetch(url, headers=headers, data=data, timeout=timeout)
            else:
                rsp = self.fetch(url, headers=headers, timeout=timeout)
            if hasattr(rsp, "content"):
                return rsp.content
            if hasattr(rsp, "text"):
                return rsp.text.encode('utf-8', 'ignore')
            return bytes(rsp)
        except TypeError:
            rsp = self.fetch(url, headers=headers)
            if hasattr(rsp, "content"):
                return rsp.content
            return rsp.text.encode('utf-8', 'ignore')

    def _api_get(self, path, params=None, retries=3):
        q = urllib.parse.urlencode(params or {})
        url = "%s/%s%s" % (self.api, path, ("?" + q) if q else "")
        last = ""
        for i in range(retries):
            try:
                raw = self._http(url, self._signed_headers(), timeout=15)
                return json.loads(raw.decode('utf-8', 'ignore'))
            except Exception as e:
                last = str(e)
                try:
                    time.sleep(0.4)
                except Exception:
                    pass
        self.log("api GET fail %s -> %s" % (path, last[:120]))
        return {"code": -1, "msg": last[:200], "data": []}

    def _api_get_alt(self, path, params=None):
        """换通道重试: 风控静默掐播放数据时, 翻转传输层优先级再取一次"""
        try:
            self._alt_transport = not bool(getattr(self, "_alt_transport", False))
            d = self._api_get(path, params, retries=1)
            self._alt_transport = not bool(getattr(self, "_alt_transport", False))
            return d
        except Exception:
            self._alt_transport = False
            return {"code": -1, "data": []}

    def _api_post_pb(self, url, body, retries=2):
        h = self._signed_headers()
        h["Content-Type"] = "application/x-protobuf"
        h["Accept"] = "application/x-protobuf"
        last = ""
        for i in range(retries):
            try:
                raw = self._http(url, h, data=body, timeout=15)
                if raw:
                    return raw
            except Exception as e:
                last = str(e)
                try:
                    time.sleep(0.4)
                except Exception:
                    pass
        self.log("decode POST fail -> %s" % last[:120])
        return b""

    # ===================== 工具 =====================
    def _clean(self, s):
        if not s:
            return ""
        s = re.sub(r"<[^>]+>", "", str(s))
        s = (s.replace("&nbsp;", " ").replace("\xa0", " ")
              .replace("&amp;", "&").replace("&quot;", '"')
              .replace("&#39;", "'").replace("&lt;", "<").replace("&gt;", ">"))
        s = re.sub(r"\s+", " ", s)
        return s.strip()

    def _norm_key(self, s):
        s = (s or "").strip()
        out = []
        for ch in s:
            o = ord(ch)
            if 0xFF01 <= o <= 0xFF5E:
                ch = chr(o - 0xFEE0)
            elif ch in ("\u3000", "\xa0"):
                ch = " "
            if 0x200B <= o <= 0x200F or o in (0x2028, 0x2029, 0xFEFF):
                continue
            if ch.isspace() or ch in "·,，/\\|:：-_()（）[]【】":
                continue
            out.append(ch.lower())
        return "".join(out)

    def _dedupe(self, videos):
        out, seen = [], set()
        for v in videos:
            if not isinstance(v, dict):
                continue
            key = self._norm_key(v.get("vod_name", ""))
            vid = str(v.get("vod_id", ""))
            k = key or vid
            if not k or k in seen:
                continue
            seen.add(k)
            out.append(v)
        return out

    def _card(self, it):
        pic = str(it.get("vod_pic") or "").strip()
        return {
            "vod_id": str(it.get("vod_id", "")),
            "vod_name": self._clean(it.get("vod_name"))[:100],
            "vod_pic": pic or self.default_pic,
            "vod_remarks": self._clean(it.get("vod_remarks"))[:40],
        }

    def _norm_filter(self, kind, val, tid):
        if val in (None, "", "全部", -1, "-1"):
            return ""
        val = str(val).strip()
        if kind == "sort":
            return _SORT_ALIAS.get(val, val if val in ("hits", "time", "score", "year") else "")
        opts = _FILTER_RAW.get(str(tid), {}).get(kind, [])
        return val if val in opts else ""

    # ===================== 对外接口 =====================
    def homeContent(self, filter=False):
        return {"class": CLASSES, "filters": FILTERS}

    def homeVideoContent(self):
        d = self._api_get("index/home")
        videos = []
        data = d.get("data") or {}
        rec = data.get("recommend") or []
        for it in rec:
            videos.append(self._card(it))
        for c in (data.get("categories") or []):
            for it in (c.get("videos") or []):
                videos.append(self._card(it))
        return {"list": self._dedupe(videos)[:40]}

    def categoryContent(self, tid, pg, filter, extend):
        page = int(pg) if pg else 1
        if isinstance(extend, str):
            try:
                extend = json.loads(extend)
            except Exception:
                extend = {}
        extend = extend or {}
        # 网站同款 (type.js/index.js pr 实证): 必须传 type_name + type_id(字符串)!
        # 只传 type_id 服务端不按分类过滤 => 全站混杂(电视剧混进电影) + total 封顶1000 假值
        # 带 type_name 后服务端精确过滤 => total 真值实时透传
        tid_name = ""
        for c in CLASSES:
            if str(c["type_id"]) == str(tid):
                tid_name = c["type_name"]
                break
        params = {
            "type_id": str(tid),
            "page": page,
        }
        if tid_name:
            params["type_name"] = tid_name
        # 网站默认 sort=hits (pr: sort: t.sort ?? "hits")
        params["sort"] = self._norm_filter("sort", extend.get("sort", "hits"), tid) or "hits"
        for k in ("class", "area", "year"):
            v = self._norm_filter(k, extend.get(k, ""), tid)
            if v:
                params[k] = v
        d = self._api_get("filter/vod", params)
        lst = d.get("data") or []
        if not isinstance(lst, list):
            lst = []
        videos = [self._card(it) for it in lst]
        total = int(d.get("total") or 0)
        pagecount = int(d.get("pageCount") or 0)
        if not pagecount and total:
            pagecount = max(1, (total + 23) // 24)
        if not pagecount:
            pagecount = page if videos else 1
        if not total:
            total = pagecount * 24
        self.log("category tid=%s(%s) pg=%s f=%s -> %d条 total=%s pc=%s"
                 % (tid, tid_name, page, params, len(videos), total, pagecount))
        return {"list": videos, "page": page, "pagecount": pagecount,
                "limit": 24, "total": total}

    def searchContent(self, key, quick, pg="1"):
        page = int(pg) if pg else 1
        d = self._api_get("search/index", {"wd": str(key), "page": page, "limit": 15})
        lst = d.get("data") or []
        if not isinstance(lst, list):
            lst = []
        videos = [self._card(it) for it in lst]
        total = int(d.get("total") or 0)
        pagecount = int(d.get("pageCount") or 0)
        if not pagecount:
            pagecount = max(1, (total + 14) // 15) if total else 1
        self.log("search wd=%s pg=%d -> %d条 total=%s" % (key, page, len(videos), total))
        return {"list": videos, "page": page, "pagecount": pagecount,
                "limit": 15, "total": total}

    def searchContentPage(self, key, quick, pg="1"):
        return self.searchContent(key, quick, pg)

    # ===================== 详情/聚合 (带风控换通道重取) =====================
    def _detail_data(self, vod_id):
        """get_detail + 空线路检测: 风控静默掐线路(200但无播放数据)时换通道重取"""
        params = {"vod_id": int(vod_id) if str(vod_id).isdigit() else vod_id}
        d = self._api_get("vod/get_detail", params)
        arr = d.get("data") or []
        if not (isinstance(arr, list) and arr
                and str(arr[0].get("vod_play_from") or "").strip()):
            d2 = self._api_get_alt("vod/get_detail", params)
            arr2 = d2.get("data") or []
            if isinstance(arr2, list) and arr2 \
                    and str(arr2[0].get("vod_play_from") or "").strip():
                d, arr = d2, arr2
        return d, (arr if isinstance(arr, list) else [])

    def _aggregate_data(self, vod_id):
        """search_aggregate + 空数据检测换通道"""
        params = {"vod_id": int(vod_id) if str(vod_id).isdigit() else vod_id}
        agg = self._api_get("internal/search_aggregate", params)
        lst = agg.get("data") or []
        if not isinstance(lst, list) or not lst:
            agg2 = self._api_get_alt("internal/search_aggregate", params)
            lst2 = agg2.get("data") or []
            if isinstance(lst2, list) and lst2:
                agg, lst = agg2, lst2
        return agg, (lst if isinstance(lst, list) else [])

    def detailContent(self, ids):
        if not ids:
            return {"list": []}
        vod_id = str(ids[0]).replace("/voddetail/", "").replace(".html", "")
        if vod_id.startswith("http"):
            m = re.search(r"(\d+)", vod_id)
            vod_id = m.group(1) if m else ""
        d, arr = self._detail_data(vod_id)
        if not arr:
            self.log("detail empty: %s" % d.get("msg", ""))
            return {"list": []}
        it = arr[0]

        name = self._clean(it.get("vod_name")) or vod_id
        pic = str(it.get("vod_pic") or "").strip() or self.default_pic
        remark = self._clean(it.get("vod_remarks"))

        # 简介 + 指定前缀(一字不改)
        content = self._clean(it.get("vod_content")) or self._clean(it.get("vod_blurb"))
        content = (INTRO_PREFIX + "\n" + content) if content else INTRO_PREFIX

        area = it.get("vod_area")
        if isinstance(area, list):
            area = ",".join(str(x) for x in area)
        vclass = it.get("vod_class")
        if isinstance(vclass, list):
            vclass = ",".join(str(x) for x in vclass)
        year = str(it.get("vod_year") or "")
        director = self._clean(it.get("vod_director"))
        actor = self._clean(it.get("vod_actor"))
        score = str(it.get("vod_douban_score") or it.get("vod_score") or "").strip()
        if score in ("0", "0.0", "None"):
            score = ""

        # ===== 线路/剧集: 站内 get_detail + 站外 search_aggregate 合并, 顺序=网站原序 =====
        # 站内: vod_play_from$$$ 各段, 显示名/排序取 vodplayer (sort 0/4/5)
        # 站外: internal/search_aggregate, site_name 显示名 (极速/暴风/爱坤), sort=99 在后
        vp = {}
        for v in (d.get("vodplayer") or []):
            if isinstance(v, dict) and v.get("from"):
                vp[str(v["from"]).strip().lower()] = v

        def _vp_sort(frm, idx):
            cfg = vp.get(str(frm).strip().lower()) or {}
            try:
                return (float(cfg.get("sort")) if str(cfg.get("sort", "")).strip() != "" else 1000.0 + idx)
            except Exception:
                return 1000.0 + idx

        play_from_raw = str(it.get("vod_play_from") or "").split("$$$")
        play_url_raw = str(it.get("vod_play_url") or "").split("$$$")
        internal = []  # (sort, idx, show, frm, eps, cfg)
        for i, frm in enumerate(play_from_raw):
            frm = frm.strip()
            seg = play_url_raw[i] if i < len(play_url_raw) else ""
            if not frm or not seg:
                continue
            cfg = vp.get(frm.lower()) or {}
            show = self._clean(cfg.get("show")) or frm
            eps = []
            for e in seg.split("#"):
                if "$" not in e:
                    continue
                nm, u = e.split("$", 1)
                if not nm or not u:
                    continue
                nm = self._clean(nm)
                # 打包: frm||vodid||集名||令牌或直链 [|AP=解码后需过mediaProxy]
                pack = "%s||%s||%s||%s" % (frm, vod_id, nm, u)
                if str(cfg.get("after_parse_status")) == "1":
                    pack += "||AP"
                eps.append("%s$%s" % (nm, pack))
            if eps:
                internal.append((_vp_sort(frm, i), i, show, frm, eps, cfg))
        internal.sort(key=lambda x: (x[0], x[1]))

        external = []  # (sort, idx, show, frm, eps, cfg)
        agg, agg_arr = self._aggregate_data(vod_id)
        for j, r in enumerate(agg_arr):
            if not isinstance(r, dict):
                continue
            pu = str(r.get("vod_play_url") or "")
            if not pu:
                continue
            frm = str(r.get("vod_play_from") or r.get("site_key") or "").strip()
            if not frm:
                continue
            show = (self._clean(r.get("site_name")) or self._clean(r.get("external_display_name")) or frm)
            eps = []
            for e in pu.split("$$$")[0].split("#"):
                if "$" not in e:
                    continue
                nm, u = e.split("$", 1)
                if not nm or not u:
                    continue
                nm = self._clean(nm)
                pack = "%s||%s||%s||%s" % (frm, vod_id, nm, u)
                if str(r.get("after_parse_status")) == "1":
                    pack += "||AP"
                eps.append("%s$%s" % (nm, pack))
            if eps:
                try:
                    srt = float(r.get("sort") or 99)
                except Exception:
                    srt = 99.0
                # 与网站一致: 同 sort 按 API 数组原序 (1e3+l 仅兜底)
                external.append((srt if srt != 99 else 1000.0 + j, j, show, frm, eps, r))
        external.sort(key=lambda x: (x[0], x[1]))

        # 站内(自然 sort 0/4/5)在前, 站外(99→1000+j)在后: 直接按 sort 合并排序
        all_sources = sorted(internal + external, key=lambda x: (x[0], x[1]))

        play_from, play_url = [], []
        for srt, idx, show, frm, eps, cfg in all_sources:
            play_from.append(show)
            play_url.append("#".join(eps))

        if not play_url:
            self.log("detail 无剧集: %s" % name)
            return {"list": []}

        self.log("detail %s | 线路 %s" % (name, play_from))
        return {"list": [{
            "vod_id": vod_id,
            "vod_name": name,
            "vod_pic": pic,
            "vod_content": content,
            "vod_actor": actor,
            "vod_director": director,
            "vod_year": year,
            "vod_area": str(area or ""),
            "vod_type": str(vclass or ""),
            "vod_score": score,
            "vod_remarks": remark or ("%d条线路" % len(play_from)),
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url),
        }]}

    # ===================== 播放: decode/url protobuf 解码 =====================
    def _decode_play_url(self, enc, vod_from):
        """POST /api.php/web/decode/url, protobuf 响应 field1=code field2=msg field3=直链"""
        t = int(time.time() * 1000)
        nonce = secrets.token_hex(16)
        raw = ("finger=%s&id=%s&nonce=%s&sk=%s&time=%s&v=1"
               % (_FINGER, _APP_ID, nonce, _SECRET, t))
        sign = hashlib.sha256(raw.encode('utf-8')).hexdigest().upper()
        body = (b"".join([
            _pb_str(1, enc),
            _pb_str(2, vod_from or ""),
        ]) + bytes([3 << 3]) + _varint(t)
            + _pb_str(4, nonce) + _pb_str(5, sign)
            + _pb_str(6, _APP_ID) + bytes([7 << 3]) + _varint(1))
        data = self._api_post_pb(self.api.rsplit("/web", 1)[0] + "/web/decode/url", body)
        if not data:
            return ""
        # 解析 protobuf: field1 varint, field2/3 str
        code, real = None, ""
        try:
            i = 0
            while i < len(data):
                tag = data[i]
                i += 1
                f, wt = tag >> 3, tag & 7
                if wt == 0:
                    v = 0
                    sh = 0
                    while True:
                        b = data[i]
                        i += 1
                        v |= (b & 0x7f) << sh
                        sh += 7
                        if not b & 0x80:
                            break
                    if f == 1:
                        code = v
                elif wt == 2:
                    ln = 0
                    sh = 0
                    while True:
                        b = data[i]
                        i += 1
                        ln |= (b & 0x7f) << sh
                        sh += 7
                        if not b & 0x80:
                            break
                    val = data[i:i + ln].decode('utf-8', 'ignore')
                    i += ln
                    if f == 3:
                        real = val
                else:
                    break
        except Exception as e:
            self.log("protobuf 解析失败: %s" % e)
        self.log("decode %s/%s -> code=%s url=%s" % (vod_from, enc[:24], code, real[:90]))
        return real if real.startswith("http") else ""

    def _fresh_token_decode(self, vod_id, frm, epname):
        """令牌过期兜底: 重拉 get_detail 取新鲜 dmh1 令牌, 按线路from+集名定位再解码
        (网站 play.js PlayTokenExpiredError 逻辑同款, 9001/9002 过期即换新令牌)"""
        d, arr = self._detail_data(vod_id)
        if not arr:
            return ""
        it = arr[0]
        frms = str(it.get("vod_play_from") or "").split("$$$")
        segs = str(it.get("vod_play_url") or "").split("$$$")
        names, encs = [], []
        for i, f in enumerate(frms):
            if f.strip().lower() != str(frm).strip().lower():
                continue
            for e in (segs[i] if i < len(segs) else "").split("#"):
                if "$" not in e:
                    continue
                nm, u = e.split("$", 1)
                names.append(self._clean(nm))
                encs.append(u)
        if not encs:
            return ""
        idx = None
        for k, nm in enumerate(names):
            if nm == epname:
                idx = k
                break
        if idx is None:
            # 集名容错: 去前导零/纯数字比对
            try:
                want = re.sub(r"^第0*", "第", epname)
                for k, nm in enumerate(names):
                    if re.sub(r"^第0*", "第", nm) == want:
                        idx = k
                        break
            except Exception:
                pass
        if idx is None:
            idx = 0
        return self._decode_play_url(encs[idx], frm)

    def _fresh_external_url(self, vod_id, frm, epname):
        """站外聚合直链也短时效(暴风404实证): 播放时重拉 search_aggregate 取新鲜直链"""
        agg, arr = self._aggregate_data(vod_id)
        for r in arr:
            if not isinstance(r, dict):
                continue
            f = str(r.get("vod_play_from") or r.get("site_key") or "").strip()
            if f.lower() != str(frm).strip().lower():
                continue
            names, urls = [], []
            for e in str(r.get("vod_play_url") or "").split("$$$")[0].split("#"):
                if "$" not in e:
                    continue
                nm, u = e.split("$", 1)
                names.append(self._clean(nm))
                urls.append(u)
            idx = None
            for k, nm in enumerate(names):
                if nm == epname:
                    idx = k
                    break
            if idx is None:
                try:
                    want = re.sub(r"^第0*", "第", epname)
                    for k, nm in enumerate(names):
                        if re.sub(r"^第0*", "第", nm) == want:
                            idx = k
                            break
                except Exception:
                    pass
            if idx is None:
                idx = 0
            return urls[idx] if urls else ""
        return ""

    def _media_proxy(self, frm, url):
        """after_parse_status=1 线路 (RR): 解码后包 mediaProxy 再播"""
        q = urllib.parse.urlencode({"vodFrom": frm, "url": url})
        return self.site_url + "/api.php/proxy/media?" + q

    def playerContent(self, flag, id, vipFlags):
        raw = str(id)
        now = int(time.time())
        if raw in self._play_cache:
            ts, res = self._play_cache[raw]
            if now - ts < 120:
                return res

        # 打包格式: frm||vodid||集名||令牌或直链[||AP]  (裸直链原始 http 开头也兼容)
        # 网站同款: 每次播放都现拉新鲜数据(令牌/直链均短时效), 打包值仅作兜底
        url, sniff_url = "", ""
        parts = raw.split("||")
        if raw.startswith("http"):
            url = raw
        elif len(parts) >= 4:
            frm, vod_id, epname, target = parts[0], parts[1], parts[2], parts[3]
            ap = parts[4] if len(parts) > 4 else ""
            sniff_url = "%s/play/%s#sid=%s&nid=1" % (self.site_url, vod_id, frm)
            if target.startswith("http"):
                # 站外聚合明文直链: 现拉新直链, 失败用打包兜底
                url = self._fresh_external_url(vod_id, frm, epname) or target
            else:
                # dmh1 令牌: 现拉新鲜令牌解码(9001/9002 过期同款), 打包令牌兜底
                url = self._fresh_token_decode(vod_id, frm, epname)
                if not url:
                    url = self._decode_play_url(target, frm)
            if url and ap == "AP":
                url = self._media_proxy(frm, url)
        elif len(parts) == 2:
            # 旧格式兼容: from||令牌
            frm, enc = parts
            url = self._decode_play_url(enc, frm) if not enc.startswith("http") else enc
        else:
            url = raw if raw.startswith("http") else ""

        # 播放头铁律: 裸 UA, 绝不带 Referer (暴风带 Referer 404 实证)
        hdr = {"User-Agent": UA}
        if url:
            res = {"parse": 0, "playUrl": "", "url": url, "header": hdr}
        elif sniff_url:
            # 兜底: 嗅探网站真实播放页 (SPA 解码后仍是 m3u8 请求, 可嗅探)
            res = {"parse": 1, "playUrl": "", "url": sniff_url, "header": hdr}
        else:
            res = {"parse": 1, "playUrl": "", "url": self.site_url, "header": hdr}
        if res.get("parse") == 0:
            self._play_cache[raw] = (now, res)
        return res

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
            if not url.startswith("http"):
                url = self.site_url + (url if url.startswith("/") else "/" + url)
            rsp = self.fetch(url, headers={"User-Agent": UA,
                                           "Referer": self.site_url + "/"}, timeout=15)
            content = rsp.content
            ctype = rsp.headers.get("Content-Type", "image/jpeg")
            if not ctype.startswith("image/"):
                ctype = "image/jpeg"
            return [200, ctype, content, ""]
        except Exception:
            return [200, "image/jpeg", b"", ""]

    def isVideoFormat(self, url):
        return ".m3u8" in url or ".mp4" in url or url.startswith("http")

    def manualVideoCheck(self):
        return False

    def destroy(self):
        pass

    def close(self):
        self.destroy()
