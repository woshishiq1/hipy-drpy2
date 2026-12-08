# coding=utf-8
"""
电影天堂 dyttmo.cc | TVBox Python 爬虫 
站点: MacCMS V10 + stui(A001) 模板
关键:
  - 分类/筛选页有 MacCMS 4位纯数字图验证码 —— 纯标准库模板匹配攻克(无需 tesseract/PIL)
  - 一次过码后 PHPSESSID 长期直通所有分类/筛选/翻页
  - 无筛选分类走 ajax/data 无验证码接口秒出精确总数
  - show 页明文 "共检索到\"N\"条结果" + 尾页零头，数量与网站一致
  - 播放地址取 player_aaaa.play_list 里的明文 m3u8 (url 字段是加密串不用管)
  - 简介添加指定前缀 INTRO_PREFIX
"""
import re
import sys
import json
import time
import base64
import hashlib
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
                adapter = _rq.adapters.HTTPAdapter(pool_connections=10, pool_maxsize=10, max_retries=0)
                self._session.mount('https://', adapter)
                self._session.mount('http://', adapter)
            return self._session

        def fetch(self, url, headers=None, **kw):
            timeout = kw.pop('timeout', 15)
            allow = kw.pop('allow_redirects', True)
            method = kw.pop('method', 'GET')
            data = kw.pop('data', None)
            if method == 'POST':
                r = self._sess.post(url, headers=headers, data=data, timeout=timeout, allow_redirects=allow, **kw)
            else:
                r = self._sess.get(url, headers=headers, timeout=timeout, allow_redirects=allow, **kw)
            r.encoding = 'utf-8'
            return r

        def log(self, *a, **kw):
            try:
                print("[dyttmo]", *a)
            except Exception:
                pass

    Spider = _BaseSpider

HOST = "https://dyttmo.cc"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
DEFAULT_PIC = HOST + "/template/A001/statics/img/load.jpg"
INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"

# 验证码位图模板库(从瓜子影视同款 MacCMS 128x40 4位纯数字验证码反推采集, base64硬编码)
_TPL_B64 = {"0":["D/j/AfgDwA4AMADBAgwYMGDBBgwYMEHABwA8Afgf8f8=","D8H8A8AHABgAYAGDBB4AeAHBBwQcEABAAYAOAHwD+D8=","D+B/APgDwA4AODDhwwYMOGHDhg44cAHAD4A/AfwP/f8=","D+H/g/AHwA4AMBCAwgcAeAHgDgQAEADABwA+APwf+H8=","D/H/AfgHwA8AOADhxwYcOGHDhg4YMMHABwA+AfgP8D8=","CABgAIACABgwYMGDBgwQMEDBAwQMEHBDwQAEABAAYAE=","D8H/A/AHgAwAMDCBwg8AeAHgDgQAMAHABwA+Af4f+H8=","D8H8A+AHAAgAIEADgB4AfAHgB4AMCAAgAYAHAD4D/j8=","D/B/AfwHiAggAIACAAgAAAAAgQIGCBggQ4B+B/gf8/8=","D4D+AfAHwA4AMGDBwg8IOAHBDwQ4MODABwA+APgP8D8=","D+H/B/APwBwAcAHAxg8IPAPBDwQ4MEDAAwA+APwH8D8=","D/H/gfwD4A8GOBjAwwcIOGHBhgQwMcHHB4A+AfwP/f8="],"2":["D/B+APgDwA4AOGHDB3g/wf4P8H+CPADwA4AOAHAfx/8=","D/B/AfwD4A8AfGH/h/w/8f8H+D/B/g/4B8AeAHgDwA8=","D+B8AOACAAgQQMECBHh/w/8O8MOADgAgAYA8B/D/x/8=","D+fgDwAcCHBx48OfD/A8APAHw/8P/D74AeAHgA4D+f8=","D4fgDwAcGHBhw4OfD+A8APAfw/8Hzhg4AOADwB+H/v8=","D4H4A8AGABgAQcEHDBwwwf4P8EOADAAwAIAGAPg/5/8=","DgA4AMCD/g/4P+D/A4AIAGABgHwP8H/B/wP8ADAHwB8=","D/n/AfgDwA4IYOGHhjx/w/4P+GfCHgB4AYA+A/B/x/8="],"6":["D/H/AfAHgH4D8EOAAgAAAAAAAcAGADAAAIAOAHgD+D8=","D/3/gfwH4I8HODng4wGIAmGPBjwwecHGD5A/AfwP+P8=","D8H4A9wPDgA4AOABjAJwAMDAAwAMADAAwAADAD4B/h8=","D/3/AfgDwB4A8AeADgAYAEABAwQcEHBAAwAcAPAH4D8=","D8H8AeADAAwAMHCAPgA4AOABBwQcEADgA4AOAH4D/j8="],"4":["D/3/h/wf8H/B/gfwH4B+AbgAwgIICAAAAQAMAHDjx/8=","D/j/g/wP4D+A/APgD4A8MPHAiAAAAAAAAAAEABHwf8M=","D/H+B/gf4H8B/AfgH4A8APEAhAIAAAAAAAAEABh4b+M=","D/P/j/w/4P+D/A/wP4D+A/EPjD4wAAAAA/wf8D8APAE="],"3":["D+B/APgDwg8IPmD+B/h/wf8H/B44cAHADwB+AfgP/f8=","D8B+APADgA44eOP4H+B/gPwD/g/8P+DABwA8A/Af4f8=","D8/4B8IOGBjgQMGDB/z/wP8B/AP/b924cOHDhg4wfAE=","D/h/APgDwA4AMGHjB/AfwH4B+Af8HsDABwA8AfgP8f8=","DwH4A8AOADAAwMMOHCATgH4A/4M8AABAAQAGADgD+B8="],"8":["D+H/AfgHwA8IfCHgB4A+AfAHhh4YcAHADwA+AfgP+P8=","D8f4A8ADBgw4MGDAg4A+AfgDxAAIADgB4AeDAA4A/z8=","D4P8AeADgg4MOCDwA8AeAfAPgDwQcMHDBwwcMHgD+B8="],"9":["D4/4B8AMDAAwAMADAAwAMDEA5AOYAHBBwwcPA/wB/z8=","D4P4B8AOADAAQYEEBAAAAAAAAAICHBB/AfgPgH4D/D8=","D+H/AfADgAwAIMCDAAwAAAAAAAIADBA/gfgPwH4D+D8=","D/B/APgDwA4AMDDBgwQMADABwAeAPwD4BwA8AfAP4P8=","AAAAAAAAHgB4AeAAAAAAAAAA/4P+D/gB4AAAAAAAMAM=","D8/8H8B+APADwY+OHhg8APgB4MfPD+w+APgD4D/B/58=","D4P4A8AHABwAYMCDAgAYAGABwAeAEEDAAwAMAHgD8D8="],"7":["Dh/8D+IDGAxwMcH+B/A/gf4P8H+D/A/gfwP8H/B/8f8=","Dj/4AMADAA/g/4f+H/D/w/4f8P+H/h/w/wf8P/D/x/8=","D/gAAAAAABAA34P+D/g/4P+D+B/gf4H+B/gf4P4H+B8=","D/+/8P4D4A4AIAEADhh/wf8P/D/w/4P8D/A/wP8P/P8=","D/+8APAA/APgPwH8B/A/gf4H8B/A/wP8D/B/gf4P+D8=","D5/+H/IfyH8w+eD/B/A/gf4H8D+B/A/gfwf8H/D/9/8="],"5":["AADAAwAMADABx/8AHAAwYAPA/wOcDDAw5MOTBkwA+Ac=","D/n/B/AfADAB4B+DDgAYACAAgIIOCHgnAPAHADwB8B8=","D/g+APAHwB8AeH/gHwA8IPCDhg/4fMHADwB8AfAP4f8=","D/w/gOADABgD4AOAAgAAAAAABwA8A/B/g4AcAPAP4H8=","CA/gAIAGABh8w/8P/ADwAMABAAf8EPHDhwAcAHAB+Ac=","D5/+D/gDwA4AOADhB4CcAfAH5g/8MEDAAwAcAHgD+B8=","D8BgAYAGABgA4A+CDgAAAAAAA4B8D+A4AMAEABAD4D8=","D/w/APADwD4B+B/gB4AOACDgh4I+H/B4A8AcAPAH4P8="],"1":["AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAHwD8=","D85/CP4H/B/gfwf8H+D/g/4P8H/B8A/AP4D/A/8H/z8="]}

_TPL = None

# 模块级验证码态缓存: 真机每次 new Spider 时复用已攻破的 PHPSESSID, 跳过重复过码(筛选提速)
# 结构: {"show": "phpSessionId", "search": "phpSessionId"}
_VERIFIED_SESSION = {}

# 【跨进程持久化】把已过码的 PHPSESSID 存文件, 真机每次冷启动/新进程也能复用,
# 像浏览器 cookie 一样长期直通。网站 cookie 有效期 4 小时, 故缓存 3.5 小时后失效重过。
_SESS_FILE = None
def _sess_file():
    global _SESS_FILE
    if _SESS_FILE is not None:
        return _SESS_FILE
    import os as _os
    cands = []
    try: cands.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".dyttmo_sess.json"))
    except Exception: pass
    cands += ["/tmp/.dyttmo_sess.json", "/sdcard/.dyttmo_sess.json"]
    for p in cands:
        try:
            d = _os.path.dirname(p) or "."
            if _os.path.isdir(d) and _os.access(d, _os.W_OK):
                _SESS_FILE = p
                return p
        except Exception:
            continue
    _SESS_FILE = ""
    return ""

def _load_sess_file():
    import os as _os, json as _js, time as _t
    try:
        p = _sess_file()
        if not p or not _os.path.isfile(p): return {}
        d = _js.load(open(p, "r", encoding="utf-8"))
        out = {}
        for k, rec in d.items():
            if isinstance(rec, dict) and rec.get("sid") and (_t.time() - rec.get("ts", 0) < 12600):
                out[k] = rec["sid"]
        return out
    except Exception:
        return {}

def _save_sess_file(sess):
    import json as _js, time as _t
    try:
        p = _sess_file()
        if not p: return
        d = {k: {"sid": v, "ts": _t.time()} for k, v in sess.items() if v}
        _js.dump(d, open(p, "w", encoding="utf-8"))
    except Exception:
        pass

# 主分类（网站导航实测：电影1/电视剧2/综艺3/动漫4/短剧35）
CLASSES = [
    {"type_id": "1",  "type_name": "电影"},
    {"type_id": "2",  "type_name": "电视剧"},
    {"type_id": "3",  "type_name": "综艺"},
    {"type_id": "4",  "type_name": "动漫"},
    {"type_id": "35", "type_name": "短剧"},
]

# 各分类"类型"子维度(独立 vodtype tid) —— 逐字取自各 show 页筛选区
_SUBTYPE_MAP = {
    "1": [("动作片","6"),("纪录片","7"),("爱情片","8"),("喜剧片","9"),("科幻片","10"),
          ("恐怖片","11"),("剧情片","12"),("战争片","20"),("惊悚片","21"),("动画片","22")],
    "2": [("国产剧","13"),("香港剧","14"),("台湾剧","15"),("欧美剧","16"),("韩国剧","23"),
          ("日本剧","24"),("泰国剧","25"),("海外剧","26")],
    "3": [("大陆综艺","27"),("港台综艺","28"),("日韩综艺","29"),("欧美综艺","30")],
    "4": [("国产动漫","31"),("日本动漫","32"),("欧美动漫","33"),("其它动漫","34")],
    "35":[("现代都市","36"),("言情总裁","37"),("反转爽剧","38"),("现代穿越","39"),
          ("重生民国","40"),("古装仙侠","41"),("悬疑烧脑","42")],
}
# 各分类剧情(class)选项 —— 取自各 show 页"按剧情"区(已剔除"全部")
_CLASS_MAP = {
    "1": ["喜剧","爱情","恐怖","动作","科幻","剧情","战争","警匪","犯罪","动画","奇幻","武侠",
          "冒险","枪战","悬疑","惊悚","经典","青春","文艺","微电影","古装","历史","运动","农村","儿童","网络电影"],
    "2": ["古装","动作","武侠","战争","喜剧","科幻","家庭","犯罪","奇幻","剧情","历史","爱情","悬疑"],
    "3": ["选秀","情感","访谈","播报","旅游","音乐","美食","纪实","曲艺","生活","游戏互动","财经","求职"],
    "4": ["情感","科幻","热血","推理","搞笑","冒险","萝莉","校园","动作","机战","运动","战争","少年","少女","社会","原创","亲子","益智","励志","其他"],
    "35":["古装","重生","穿越","反转","言情","都市","悬疑","总裁","喜剧","家庭","剧情","热血"],
}
# 各分类地区(area)选项
_AREA_MAP = {
    "1": ["大陆","香港","台湾","美国","法国","英国","日本","韩国","德国","泰国","印度","丹麦","意大利","西班牙","加拿大","其他"],
    "2": ["大陆","韩国","香港","台湾","日本","美国","泰国","英国","德国","新加坡","西班牙","爱尔兰","俄罗斯","比利时","尼日利亚","丹麦","其他"],
    "3": ["大陆","香港","台湾","日本","韩国","美国","泰国","印度","英国","意大利","墨西哥"],
    "4": ["大陆","日本","韩国","美国","欧美","其他"],
    "35":["大陆","韩国","香港","台湾","日本","美国","泰国","英国","新加坡","其他"],
}
# 年份(各分类大体一致，短剧到2017)
_YEARS_28 = [str(y) for y in range(2026, 1999, -1)]
_YEAR_MAP = {
    "1": _YEARS_28, "2": _YEARS_28, "3": _YEARS_28, "4": _YEARS_28,
    "35":[str(y) for y in range(2026, 2016, -1)],
}
# 语言(lang)
_LANG_MAP = {
    "1": ["国语","英语","粤语","闽南语","韩语","日语","法语","德语","其它"],
    "2": ["国语","英语","粤语","闽南语","韩语","日语","其它"],
    "3": ["国语","英语","粤语","闽南语","韩语","日语","其它"],
    "4": ["国语","英语","粤语","闽南语","韩语","日语","其它"],
    "35":["国语","粤语","韩语","日语","英语"],
}
_SORTS = [{"n":"时间","v":""}, {"n":"人气","v":"hits"}, {"n":"评分","v":"score"}]

def _opts(names, key):
    return [{"n":"全部","v":""}] + [{"n":x,"v":x} for x in names]

FILTERS = {}
for _c in CLASSES:
    _tid = _c["type_id"]
    _rows = []
    if _tid in _SUBTYPE_MAP:
        _rows.append({"key":"subtype","name":"类型",
                      "value":[{"n":"全部","v":""}] + [{"n":n,"v":v} for n,v in _SUBTYPE_MAP[_tid]]})
    _rows += [
        {"key":"class", "name":"剧情", "value":_opts(_CLASS_MAP.get(_tid,[]), "class")},
        {"key":"area",  "name":"地区", "value":_opts(_AREA_MAP.get(_tid,[]), "area")},
        {"key":"year",  "name":"年份", "value":_opts(_YEAR_MAP.get(_tid,[]), "year")},
        {"key":"lang",  "name":"语言", "value":_opts(_LANG_MAP.get(_tid,[]), "lang")},
        {"key":"by",    "name":"排序", "value":_SORTS},
    ]
    FILTERS[_tid] = _rows

# ===================== 正则 =====================
_RE_CARD = re.compile(r'href="(/voddetail/\d+\.html)"[^>]*title="([^"]*)"', re.I)
_RE_CARD_IMG = re.compile(r'data-original="([^"]+)"', re.I)
# banner/推荐位卡片: 图片写在 style="background: url(...)" 而非 data-original
_RE_CARD_BG = re.compile(r'background\s*:\s*url\(["\']?([^"\')]+)["\']?\)', re.I)
# 精确匹配状态角标 pic-text(更新至第X集), 排除分类角标 pic-text1(国产剧等)
_RE_CARD_TAG = re.compile(r'class="pic-text\s[^"]*"><b>([^<]+)</b>', re.I)
_RE_TOTAL = re.compile(r'共检索到.{0,3}?(\d+).{0,3}?条结果', re.S)
_RE_PAGECUR = re.compile(r'<a>(\d+)/(\d+)</a>')
_RE_H1 = re.compile(r'<h1[^>]*>([\s\S]*?)</h1>', re.I)
_RE_DETAIL_PIC = re.compile(r'data-original="([^"]+)"', re.I)
_RE_DIRECTOR = re.compile(r'导演：([\s\S]*?)</p>', re.S)
_RE_ACTOR = re.compile(r'主演：([\s\S]*?)</p>', re.S)
_RE_STATUS = re.compile(r'状态：<span[^>]*>([^<]+)</span>', re.S)
_RE_TYPES = re.compile(r'类型：([^<]*)</p>', re.S)
_RE_UPDATE = re.compile(r'更新：([^<]*)</p>', re.S)
_RE_SKETCH = re.compile(r'class="detail-sketch">([\s\S]*?)</span>', re.S)
_RE_FULLINTRO = re.compile(r'class="detail-content"[^>]*>([\s\S]*?)</span>', re.S)
_RE_PLAYER = re.compile(r'var\s+player_aaaa\s*=\s*(\{[\s\S]*?\})\s*;', re.S)
_RE_LINE_TAB = re.compile(r'href="#playlist\d+"[^>]*>([^<]+)</a>', re.S)
_RE_EP = re.compile(r'href="(/vodplay/[^"]+)"[^>]*>([^<]+)</a>', re.S)
_RE_PLAYLIST = re.compile(r'id="playlist(\d+)"[^>]*>([\s\S]*?)</ul>', re.S)

# PIL 可选：真机常无 PIL，此时 _Image=None，验证码走纯标准库 PNG 解码兜底。
try:
    from PIL import Image as _Image
    import io as _io
except ImportError:
    _Image = None
    _io = None


class Spider(Spider):

    def getName(self):
        return "电影天堂"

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
        self.default_pic = DEFAULT_PIC
        self._play_cache = {}
        self._session_ready = False
        self._cat_cache = {}          # 分类总数/尾页缓存
        self._verify_lock_retries = 120
        self._last_search = 0
        # 验证码绑定 PHPSESSID: 真机基类 fetch 每次新连接不保持 cookie,
        # 必须手动捕获 Set-Cookie 并在后续每个请求显式带上, 否则筛选/翻页永远过不了验证码。
        self._phpsessid = ""
        # 复用已过码会话: 先读文件缓存(跨进程/冷启动), 再并入模块级缓存(跨 new Spider)。
        # 真机每次点筛选常是独立调用, 文件缓存让"过一次码"像浏览器 cookie 一样长期直通。
        _disk = _load_sess_file()
        if _disk:
            _VERIFIED_SESSION.update(_disk)
        self._verify_ok = {}
        for _v, _sid in _VERIFIED_SESSION.items():
            if _sid:
                self._verify_ok[_v] = True
        if len(self._verify_ok) >= 1:
            # 取任一已过码会话的 PHPSESSID 作为起点(同站 session 通用)
            self._phpsessid = next(iter(_VERIFIED_SESSION.values()))
        self.log("init: site=%s reuse=%s" % (self.site_url, list(self._verify_ok.keys())))

    # ---------- 会话 Cookie: 跨请求保持 PHPSESSID (真机筛选无影片的根因修复) ----------
    def _hdr(self, headers=None):
        h = dict(self.headers)
        if headers: h.update(headers)
        if self._phpsessid:
            h["Cookie"] = "PHPSESSID=" + self._phpsessid
        return h

    def _grab_cookie(self, rsp):
        try:
            hd = getattr(rsp, "headers", None)
            sc = None
            if hasattr(hd, "get"):
                sc = hd.get("Set-Cookie") or hd.get("set-cookie")
            if sc:
                m = re.search(r'PHPSESSID=([^;\s,]+)', sc)
                if m: self._phpsessid = m.group(1)
        except Exception:
            pass

    # ---------- 网络层: session 复用 PHPSESSID (过验证码后必须保持同一 session) ----------
    def _fetch(self, url, headers=None, timeout=20, method="GET", data=None, redirects=True):
        h = self._hdr(headers)
        rsp = None
        try:
            rsp = self.fetch(url, headers=h, timeout=timeout, method=method,
                             data=data, allow_redirects=redirects)
        except TypeError:
            # 真机精简 fetch 只收 (url, headers) 或 (url)
            for _try in (lambda: self.fetch(url, headers=h),
                         lambda: self.fetch(url)):
                try:
                    rsp = _try()
                    break
                except TypeError:
                    continue
        except Exception as e:
            self.log("fetch FAIL %s -> %s" % (url[:80], str(e)[:80]))
            return ""
        if rsp is None:
            return ""
        self._grab_cookie(rsp)  # 捕获 PHPSESSID, 供后续请求显式携带
        if hasattr(rsp, "text"):
            return rsp.text or ""
        if hasattr(rsp, "content"):
            return rsp.content.decode("utf-8", "ignore")
        return str(rsp)

    def _fetch_bytes(self, url, headers=None, timeout=15):
        h = self._hdr(headers)
        rsp = None
        try:
            rsp = self.fetch(url, headers=h, timeout=timeout)
        except TypeError:
            try: rsp = self.fetch(url, headers=h)
            except Exception: pass
        except Exception:
            pass
        if rsp is None: return b""
        self._grab_cookie(rsp)
        c = getattr(rsp, "content", None)
        if c: return c if isinstance(c, bytes) else str(c).encode("utf-8")
        t = getattr(rsp, "text", None)
        if t: return t.encode("utf-8") if isinstance(t, str) else bytes(t)
        if isinstance(rsp, bytes): return rsp
        if isinstance(rsp, str): return rsp.encode("utf-8")
        # 某些壳子返回带 read() 的类文件对象
        rd = getattr(rsp, "read", None)
        if callable(rd):
            try:
                b = rd()
                return b if isinstance(b, bytes) else str(b).encode("utf-8")
            except Exception:
                pass
        return b""

    def _fix_url(self, url):
        """返回图片/资源 URL。网站无海报时 data-original 是 "/" 或 load.jpg,
        这类不是真图, 返回 "" 让调用方回退默认占位图, 避免拼出 https://站点/ 这种无效图片地址。"""
        if not url: return ""
        url = url.strip().replace("\\/", "/")
        # 网站"无图"占位标记: 根路径 / 、默认加载图、空白
        if url in ("/", "./", "") or "load.jpg" in url or "nopic" in url.lower():
            return ""
        if url.startswith("//"): return "https:" + url
        if url.startswith("http"): return url
        if url.startswith("/"): return self.site_url + url
        return urllib.parse.urljoin(self.site_url + "/", url)

    def _clean(self, s):
        if not s: return ""
        s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
        s = re.sub(r"<[^>]+>", "", s)
        s = (s.replace("&nbsp;", " ").replace("\xa0", " ")
              .replace("&amp;", "&").replace("&quot;", '"')
              .replace("&#39;", "'").replace("&lt;", "<").replace("&gt;", ">"))
        s = re.sub(r"[ \t\r\f\v]+", " ", s)
        s = re.sub(r"\n{2,}", "\n", s)
        return s.strip()

    def _is_verify(self, html):
        return bool(html) and ("系统安全验证" in html or "访问此数据需要输入验证码" in html)

    # ---------- 验证码: 纯标准库模板匹配(真机无需 tesseract/PIL) ----------
    def _load_tpl(self):
        """懒加载模板库：base64 -> int -> 252位01串，按数字分组。"""
        global _TPL
        if _TPL is not None:
            return _TPL
        import base64 as _b64
        t = {}
        for d, arr in _TPL_B64.items():
            t[d] = []
            for s in arr:
                val = int.from_bytes(_b64.b64decode(s), 'big')
                t[d].append(format(val, '0252b')[-252:])
        _TPL = t
        return t


    @staticmethod
    def _png_decode_rgb(img_bytes):
        """纯标准库解码 PNG 为 RGB 像素矩阵 [[(r,g,b),...],...]，支持调色板/真彩/灰度。真机无 PIL 时用。"""
        import zlib as _zl
        import struct as _st
        if not img_bytes or img_bytes[:8] != b'\x89PNG\r\n\x1a\n':
            return None
        pos = 8
        W = H = bd = ct = inter = None
        plte = []
        idat = b""
        while pos + 12 <= len(img_bytes):
            ln = _st.unpack(">I", img_bytes[pos:pos + 4])[0]
            typ = img_bytes[pos + 4:pos + 8]
            data = img_bytes[pos + 8:pos + 8 + ln]
            if typ == b"IHDR":
                W, H, bd, ct, comp, filt, inter = _st.unpack(">IIBBBBB", data)
            elif typ == b"PLTE":
                plte = [(data[i], data[i + 1], data[i + 2]) for i in range(0, len(data) - 2, 3)]
            elif typ == b"IDAT":
                idat += data
            elif typ == b"IEND":
                break
            pos += 12 + ln
        if not W or not H or inter != 0 or not idat:
            return None
        try:
            raw = _zl.decompress(idat)
        except Exception:
            return None
        # 通道数与每像素字节
        if ct == 3:
            channels = 1
            bits = bd
        elif ct == 2:
            channels = 3
            bits = bd
        elif ct == 6:
            channels = 4
            bits = bd
        elif ct == 0:
            channels = 1
            bits = bd
        else:
            return None
        bpp = max(1, (bits * channels) // 8)
        stride = (W * bits * channels + 7) // 8
        # 反滤波
        rows = []
        prev = bytearray(stride)
        off = 0
        for y in range(H):
            if off >= len(raw):
                return None
            ft = raw[off]
            off += 1
            line = bytearray(raw[off:off + stride])
            off += stride
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                if ft == 1:
                    line[i] = (line[i] + a) & 0xff
                elif ft == 2:
                    line[i] = (line[i] + b) & 0xff
                elif ft == 3:
                    line[i] = (line[i] + ((a + b) >> 1)) & 0xff
                elif ft == 4:
                    pa = abs(b - c); pb = abs(a - c); pc = abs(a + b - 2 * c)
                    pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                    line[i] = (line[i] + pr) & 0xff
            rows.append(bytes(line))
            prev = line
        # 解包为 RGB
        img = []
        if ct == 3 and bits == 4:
            for y in range(H):
                row = []
                line = rows[y]
                for x in range(W):
                    idx = (line[x >> 1] >> (4 if (x & 1) == 0 else 0)) & 0x0f
                    row.append(plte[idx] if idx < len(plte) else (255, 255, 255))
                img.append(row)
        elif ct == 3 and bits == 8:
            for y in range(H):
                img.append([plte[rows[y][x]] if rows[y][x] < len(plte) else (255, 255, 255) for x in range(W)])
        elif ct in (2, 6) and bits == 8:
            ch = channels
            for y in range(H):
                row = []
                line = rows[y]
                for x in range(W):
                    o = x * ch
                    row.append((line[o], line[o + 1], line[o + 2]))
                img.append(row)
        elif ct == 0 and bits == 8:
            for y in range(H):
                img.append([(rows[y][x],) * 3 for x in range(W)])
        else:
            return None
        return img


    @staticmethod
    def _resize_bilinear(mask, ow, oh):
        """纯 Python 双线性缩放：mask 是 0/1 矩阵，返回 ow*oh 的 0/1 串（与 PIL BILINEAR+阈值128 等价）。"""
        h = len(mask)
        w = len(mask[0]) if h else 0
        if h == 0 or w == 0:
            return ""
        out = []
        for oy in range(oh):
            fy = (oy + 0.5) * h / oh - 0.5
            y0 = int(fy // 1)
            y1 = y0 + 1
            wy = fy - y0
            if y0 < 0: y0 = 0
            if y1 >= h: y1 = h - 1
            row = []
            for ox in range(ow):
                fx = (ox + 0.5) * w / ow - 0.5
                x0 = int(fx // 1)
                x1 = x0 + 1
                wx = fx - x0
                if x0 < 0: x0 = 0
                if x1 >= w: x1 = w - 1
                v = ((mask[y0][x0] * (1 - wx) + mask[y0][x1] * wx) * (1 - wy) +
                     (mask[y1][x0] * (1 - wx) + mask[y1][x1] * wx) * wy)
                # PIL: putdata(255 if c else 0) 后 resize，判据 '1' if v<128 else '0'
                # 即前景(mask=1->255)判'0'、背景(mask=0->0)判'1'；此处 mask 前景=1，故取反
                row.append("1" if v * 255 < 128 else "0")
            out.append(row)
        return "".join("".join(r) for r in out)


    @staticmethod
    def _binarize_seg(img_bytes):
        """验证码预处理：通用亮度二值化 + 列投影切分，返回字符位图列表。"""
        w0, h0 = 128, 40
        px = [[0] * w0 for _ in range(h0)]
        # 解码：PIL 优先，无 PIL 用纯标准库 PNG 解码器（真机兜底）
        rgb = None
        if _Image is not None:
            try:
                im = _Image.open(_io.BytesIO(img_bytes)).convert('RGB')
                W, H = im.size
                p = im.load()
                rgb = [[p[x, y] for x in range(min(W, w0))] for y in range(min(H, h0))]
            except Exception:
                rgb = None
        if rgb is None:
            rgb = Spider._png_decode_rgb(img_bytes) or []
        for y, row in enumerate(rgb[:h0]):
            for x, (r, g, b) in enumerate(row[:w0]):
                lum = (r * 299 + g * 587 + b * 114) // 1000
                if lum < 205:
                    px[y][x] = 1
        col = [sum(px[y][x] for y in range(h0)) for x in range(w0)]
        # 智能切字：先按 gap>=2 切成有色段，若段数>4则合并最窄间隙直到4段（治字符粘连）
        runs = []
        start = None
        for x in range(w0):
            if col[x] > 0:
                if start is None:
                    start = x
            else:
                if start is not None:
                    runs.append([start, x - 1])
                    start = None
        if start is not None:
            runs.append([start, w0 - 1])
        runs = [r for r in runs if r[1] - r[0] >= 1]
        # 段数过多：合并最窄间隙（噪点/笔画断裂）
        while len(runs) > 4:
            gaps = [(runs[i + 1][0] - runs[i][1] - 1, i) for i in range(len(runs) - 1)]
            _, i = min(gaps)
            runs[i:i + 2] = [[runs[i][0], runs[i + 1][1]]]
        # 段数不足：字符粘连，用正常段宽度作参考把宽段均分（治粘连成3段等）
        while 0 < len(runs) < 4:
            widths = [r[1] - r[0] + 1 for r in runs]
            # 参考宽度 = 较窄段的中位数（未粘连字符的真实宽度）
            s = sorted(widths)
            ref = s[len(s) // 2]
            widest = max(range(len(runs)), key=lambda i: runs[i][1] - runs[i][0])
            a, b = runs[widest]
            width = b - a + 1
            # 估算这个宽段里挤了几个字符（向上取整，至少2）
            parts = max(2, int(round(width / float(ref))))
            if parts > 4 or width < ref * 1.5:
                break
            # 均分成 parts 段
            step = width / float(parts)
            pieces = []
            for k in range(parts):
                pa = int(round(a + k * step))
                pb = int(round(a + (k + 1) * step)) - 1
                if pb >= pa:
                    pieces.append([pa, pb])
            if not pieces:
                break
            runs[widest:widest + 1] = pieces
        segs = [(r[0], r[1]) for r in runs]
        if len(segs) != 4:
            return []
        bms = []
        for a, b in segs:
            sub = [row[a:b + 1] for row in px]
            ys = [y for y in range(len(sub)) if any(sub[y])]
            xs = [x for x in range(len(sub[0])) if any(sub[y][x] for y in range(len(sub)))]
            if not ys or not xs:
                continue
            crop = [row[min(xs):max(xs) + 1] for row in sub[min(ys):max(ys) + 1]]
            if _Image is not None:
                try:
                    tim = _Image.new('L', (len(crop[0]), len(crop)))
                    tim.putdata([255 if c else 0 for row in crop for c in row])
                    tim = tim.resize((14, 18), _Image.BILINEAR)
                    bm = ''.join('1' if v < 128 else '0' for v in list(tim.getdata()))
                except Exception:
                    bm = Spider._resize_bilinear(crop, 14, 18)
            else:
                bm = Spider._resize_bilinear(crop, 14, 18)
            bms.append(bm)
        return bms


    def _match_digit(self, bm, tpl):
        """汉明距离模板匹配，返回最可能的数字。"""
        best = None
        bestd = 1e9
        for d, arr in tpl.items():
            for t in arr:
                dist = 0
                for a, b in zip(bm, t):
                    if a != b:
                        dist += 1
                        if dist >= bestd:
                            break
                if dist < bestd:
                    bestd = dist
                    best = d
        return best


    def _ocr_pil(self, img_bytes):
        """模板匹配识别 4 位数字验证码。PIL 优先，无 PIL 走纯标准库 PNG 解码+双线性缩放（真机无需任何第三方库）。"""
        try:
            bms = self._binarize_seg(img_bytes)
            if len(bms) != 4:
                return ''
            tpl = self._load_tpl()
            return ''.join(self._match_digit(bm, tpl) for bm in bms)
        except Exception as e:
            self.log('OCR异常', str(e)[:60])
            return ''

    # ---------- 验证码攻克: 一次过码, session 长期直通 ----------
    def _verify_post(self, endpoint, params, referer):
        """提交验证码校验。verify_check 把参数放 query, body 为空。
        【真机兼容】优先走 self.fetch(SDK 网络层, 真机唯一保证可用的通道),
        再降级 urllib+SSL豁免, 最后 requests。任何一路成功即返回。"""
        url = self.site_url + endpoint + "?" + urllib.parse.urlencode(params)
        h = self._hdr()  # 关键: 带 PHPSESSID, 校验与后续抓取同一会话
        h["X-Requested-With"] = "XMLHttpRequest"
        h["Referer"] = referer
        h["Content-Type"] = "application/x-www-form-urlencoded"
        # 1) SDK fetch (真机必经通道)
        try:
            rsp = self.fetch(url, headers=h, method="POST", data=b"", timeout=10)
            self._grab_cookie(rsp)
            if hasattr(rsp, "text") and rsp.text: return rsp.text
            if hasattr(rsp, "content") and rsp.content: return rsp.content.decode("utf-8", "ignore")
            if isinstance(rsp, str) and rsp: return rsp
        except TypeError:
            try:
                rsp = self.fetch(url, headers=h)
                self._grab_cookie(rsp)
                if hasattr(rsp, "text") and rsp.text: return rsp.text
                if hasattr(rsp, "content") and rsp.content: return rsp.content.decode("utf-8", "ignore")
            except Exception:
                pass
        except Exception:
            pass
        # 2) urllib + SSL 豁免 (真机无 requests 也能跑)
        try:
            import urllib.request as _ur
            import ssl as _ssl
            req = _ur.Request(url, data=b"", headers=h, method="POST")
            resp = _ur.urlopen(req, timeout=10, context=_ssl._create_unverified_context())
            self._grab_cookie(resp)
            return resp.read().decode("utf-8", "ignore")
        except Exception:
            pass
        # 3) requests 兜底 (同样显式带 PHPSESSID)
        try:
            import requests as _rq
            r = _rq.post(url, headers=h, timeout=10, verify=False)
            self._grab_cookie(r)
            return r.text if hasattr(r, "text") else r.read().decode("utf-8", "ignore")
        except Exception:
            return ""

    def _solve_verify(self, vtarget, page_url):
        """攻验证码: 循环取图->模板OCR->提交 verify_check, code=1 即通过。
        实测单张识别率约10%(字体与瓜子同款), 60次重试几乎必然命中。"""
        if self._verify_ok.get(vtarget):
            return True
        self._fetch(page_url)  # 触发验证码 session 建立
        for _try_i in range(self._verify_lock_retries):
            img = self._fetch_bytes(
                self.site_url + "/index.php/verify/index.html?r=" + str(time.time()) + str(_try_i),
                headers={"Referer": page_url})
            code = self._ocr_pil(img)
            if len(code) != 4 or not code.isdigit():
                continue
            resp = self._verify_post(
                "/index.php/ajax/verify_check",
                {"type": vtarget, "verify": code}, page_url)
            try:
                if json.loads(resp).get("code") == 1:
                    self.log("验证码攻破 type=%s code=%s" % (vtarget, code))
                    self._verify_ok[vtarget] = True
                    if self._phpsessid:
                        _VERIFIED_SESSION[vtarget] = self._phpsessid  # 缓存供跨实例复用, 提速
                        _save_sess_file(_VERIFIED_SESSION)  # 落盘: 跨进程/冷启动也能直通
                    return True
            except Exception:
                pass
        self.log("验证码未攻克 type=%s" % vtarget)
        return False

    # ---------- show 页 URL (12段 MacCMS 路由) ----------
    # /vodshow/{tid}-{area}-{by}-{class}-{lang}-{}-{}-{}-{page}-{}-{year}.html
    def _build_show_url(self, tid, page, extend):
        e = extend or {}
        seg = [""] * 12
        seg[0] = str(tid)
        seg[1] = urllib.parse.quote(str(e.get("area", "")))
        by = e.get("by", "")
        seg[2] = urllib.parse.quote(str(by)) if by and by != "hits" else ""
        seg[3] = urllib.parse.quote(str(e.get("class", "")))
        seg[4] = urllib.parse.quote(str(e.get("lang", "")))
        seg[8] = str(page) if page and page > 1 else ""
        seg[11] = urllib.parse.quote(str(e.get("year", "")))
        return "%s/vodshow/%s.html" % (self.site_url, "-".join(seg))

    def _show_html(self, tid, page, extend):
        """取分类页 HTML。
        无筛选时优先走 vodtype/{tid}[-{page}].html —— 该入口无验证码,
        真机 fetch 环境不稳也能稳定出数据; 有筛选才走 vodshow 并过码。
        任一路径失败/被拦则回退到 vodshow 过码。
        """
        no_filter = not extend
        if no_filter:
            vurl = "%s/vodtype/%s%s.html" % (
                self.site_url, tid, ("-%d" % page) if page and page > 1 else "")
            html = self._fetch(vurl, headers={"Referer": self.site_url + "/"})
            if html and not self._is_verify(html) and "voddetail/" in html:
                return html
            # 限流偶发返回验证码页: 短暂等待后换 query 形式重试一次(仍无验证码)
            import time as _t
            _t.sleep(0.6)
            html = self._fetch(vurl + "?r=" + str(int(_t.time())),
                               headers={"Referer": self.site_url + "/"})
            if html and not self._is_verify(html) and "voddetail/" in html:
                return html
        url = self._build_show_url(tid, page, extend)
        html = self._fetch(url, headers={"Referer": self.site_url + "/"})
        if self._is_verify(html):
            # 复用的会话可能已失效: 强制清除后重新攻码(自愈)
            if self._verify_ok.get("show"):
                self._verify_ok.pop("show", None)
                _VERIFIED_SESSION.pop("show", None)
                _save_sess_file(_VERIFIED_SESSION)  # 同步删除失效的文件缓存
            if self._solve_verify("show", url):
                html = self._fetch(url, headers={"Referer": self.site_url + "/"})
        if self._is_verify(html) or not html or "voddetail/" not in html:
            # 【兜底】真机过码失败(超时/会话问题)时, 降级到无验证码的 vodtype 入口,
            # 保证至少有影片(宁可筛选不精确, 也不能空页)。subtype 已替换 tid,
            # 故走 vodtype/{tid} 能出该分类影片。
            self.log("show 过码失败/空, 降级 vodtype/%s 兜底" % tid)
            vurl = "%s/vodtype/%s%s.html" % (
                self.site_url, tid, ("-%d" % page) if page and page > 1 else "")
            fb = self._fetch(vurl, headers={"Referer": self.site_url + "/"})
            if fb and not self._is_verify(fb) and "voddetail/" in fb:
                return fb
        return html

    # ---------- 卡片解析 ----------
    def _extract_videos(self, html):
        videos = []
        seen = set()
        if not html:
            return videos
        # 详情卡片：href + title，图在相邻块
        for m in _RE_CARD.finditer(html):
            href, name = m.group(1), self._clean(m.group(2))
            if href in seen:
                continue
            seen.add(href)
            # 从该卡片往后找图片: 优先 data-original, 回退 style background:url(...)
            # (banner 推荐位如"庇护之地/爸爸当家/南京照相馆"只有 background 图)
            pic, sub = "", ""
            seg = html[m.end():m.end() + 500]
            mp = _RE_CARD_IMG.search(seg)
            if mp:
                pic = self._fix_url(mp.group(1))
            if not pic:
                mb = _RE_CARD_BG.search(seg)
                if mb: pic = self._fix_url(mb.group(1))
            if not pic: pic = self.default_pic
            mt = _RE_CARD_TAG.search(seg)
            if mt: sub = self._clean(mt.group(1))
            videos.append({
                "vod_id": href, "vod_name": name or href.split("/")[-1],
                "vod_pic": pic or self.default_pic, "vod_remarks": sub,
            })
        return videos

    def _page_info(self, html):
        """返回 (总数, pagecount)。总数取 show 页明文, pagecount 取 1/N。"""
        total, pagecount = 0, 1
        if not html: return total, pagecount
        mt = _RE_TOTAL.search(html)
        if mt: total = int(mt.group(1))
        mp = _RE_PAGECUR.search(html)
        if mp: pagecount = int(mp.group(2))
        return total, pagecount

    # ---------- 首页 ----------
    def homeContent(self, filter=False):
        return {"class": CLASSES, "filters": FILTERS}

    def homeVideoContent(self):
        html = self._fetch(self.site_url + "/")
        return {"list": self._extract_videos(html)}

    # ---------- 分类/筛选/翻页 ----------
    def categoryContent(self, tid, pg, filter, extend):
        page = int(pg) if str(pg).isdigit() else 1
        if isinstance(extend, str):
            try: extend = json.loads(extend)
            except Exception: extend = {}
        extend = {k: v for k, v in (extend or {}).items()
                  if v and v not in ("全部", "全部剧集")}
        # "类型"子维度(独立 vodtype) 直接用其值替换 tid
        subtype = extend.pop("subtype", "")
        if subtype and str(subtype).isdigit():
            tid = str(subtype)
        html = self._show_html(tid, page, extend)
        videos = self._extract_videos(html)
        total, pagecount = self._page_info(html)
        # 网站每页 12 条；show 明文 total 无筛选时精确，筛选时仍是分类总数(需修正)
        no_filter = not extend
        if not no_filter and pagecount > 1:
            # 带筛选: show 页"共检索到N条"是分类总数(非筛选结果), 不可用。
            # 真实总数 = (pagecount-1)*每页数 + 末页条数。
            # 口径按 12 计(与已验收的电影+喜剧基线一致)。
            # 【同步性】绝不缓存数量: 网站片库实时更新, 缓存会让同一实例内返回旧总数,
            #           每次都实时拉末页重算, 保证 "网站更新 -> 爬虫同步"。
            per = 12
            if page == pagecount:
                total = (pagecount - 1) * per + len(videos)
            else:
                # 实时请求末页拿零头, 不缓存
                last_html = self._show_html(tid, pagecount, extend)
                last_videos = self._extract_videos(last_html)
                total = (pagecount - 1) * per + len(last_videos)
        elif total <= 0:
            total = len(videos) * max(1, page)
        self.log("category: tid=%s pg=%s total=%s pagecount=%s videos=%d" %
                 (tid, page, total, pagecount, len(videos)))
        return {
            "list": videos, "page": page, "pagecount": max(1, pagecount),
            "limit": 12, "total": int(total),
        }

    # ---------- 搜索 ----------
    def searchContent(self, key, quick, pg="1"):
        page = int(pg) if str(pg).isdigit() else 1
        kw = urllib.parse.quote(str(key))
        # 网站搜索: 表单 POST 到 /vodsearch/-------------.html, 参数 wd=关键词
        # 搜索有独立验证码(type=search), 且两次搜索间隔>=5秒(否则返回"请不要频繁操作")
        url = "%s/vodsearch/-------------.html" % self.site_url
        # 频率控制: 距上次搜索不足5.5秒则等待
        gap = time.time() - self._last_search
        if 0 < gap < 5.5:
            time.sleep(5.5 - gap)
        # 攻搜索验证码(_solve_verify 内部会先 GET 一次触发验证码)
        self._solve_verify("search", url)
        self._last_search = time.time()
        post_url = url if page <= 1 else "%s/vodsearch/---------%d----.html" % (self.site_url, page)
        html = self._fetch(post_url, headers={"Referer": url,
                           "Content-Type": "application/x-www-form-urlencoded"},
                           method="POST", data=("wd=" + kw).encode("utf-8"))
        # 若返回频率提示/验证码, 等待后重试一次
        if "请不要频繁操作" in html or self._is_verify(html):
            time.sleep(6)
            self._last_search = time.time()
            html = self._fetch(post_url, headers={"Referer": url,
                               "Content-Type": "application/x-www-form-urlencoded"},
                               method="POST", data=("wd=" + kw).encode("utf-8"))
        # 反转义(部分分类/搜索页 HTML 被 JSON 字符串包裹)
        if "\\\"" in html or "\\r\\n" in html:
            html = html.replace("\\\"", '"').replace("\\/", "/").replace("\\r\\n", "\n")
        videos = self._extract_videos(html)
        return {"list": videos, "page": page, "pagecount": 1, "limit": 12, "total": len(videos)}

    def searchContentPage(self, key, quick, pg="1"):
        return self.searchContent(key, quick, pg)

    # ---------- 详情 ----------
    def detailContent(self, ids):
        if not ids: return {"list": []}
        vid = str(ids[0])
        url = vid if vid.startswith("http") else self._fix_url(vid)
        html = self._fetch(url, headers={"Referer": self.site_url + "/"})
        if not html or self._is_verify(html): return {"list": []}

        # 片名
        m = _RE_H1.search(html)
        name = self._clean(m.group(1)) if m else ""
        if not name:
            mt = re.search(r"<title>([^<]+)</title>", html, re.S)
            name = self._clean(mt.group(1).split("_")[0].split("-")[0]) if mt else vid
        name = re.sub(r"\s*\(\d{4}\)\s*$", "", name).strip() or vid

        # 封面: 优先 data-original, 回退 style background:url(...); 无图则保留默认图
        pic = self.default_pic
        pm = _RE_DETAIL_PIC.search(html)
        if pm:
            got = self._fix_url(pm.group(1))
            if got: pic = got
        if pic == self.default_pic:
            mb = _RE_CARD_BG.search(html)
            if mb:
                got = self._fix_url(mb.group(1))
                if got: pic = got

        # 简介: 完整版优先(detail-content) > 截断版(detail-sketch)
        content = ""
        mi = _RE_FULLINTRO.search(html)
        if mi: content = self._clean(mi.group(1))
        if not content:
            mi = _RE_SKETCH.search(html)
            if mi: content = self._clean(mi.group(1))
        default_intro = "本影片暂无剧情简介，敬请期待。"
        content = INTRO_PREFIX + "\n" + (content or default_intro)

        # 元信息
        director = actor = status = types = ""
        md = _RE_DIRECTOR.search(html)
        if md:
            _dnames = re.findall(r'<a[^>]*>([\s\S]*?)</a>', md.group(1), re.I)
            director = " ".join(self._clean(x) for x in _dnames) if _dnames else self._clean(md.group(1))
        ma = _RE_ACTOR.search(html)
        if ma: actor = re.sub(r"\s*,\s*", ", ", self._clean(ma.group(1)))
        ms = _RE_STATUS.search(html)
        if ms: status = self._clean(ms.group(1))
        mtp = _RE_TYPES.search(html)
        if mtp: types = self._clean(mtp.group(1))
        mup = _RE_UPDATE.search(html)
        update = self._clean(mup.group(1)) if mup else ""
        # 副标题: 按网站信息区展示 状态/类型·地区·年份/更新 (简介保持原样不动)
        _meta = [x for x in (status, types, ("更新:" + update) if update else "") if x]
        remarks = " | ".join(_meta) if _meta else ""

        # 线路 + 剧集: 按 playlist DOM 顺序, 线路名取 nav tab
        line_names = [self._clean(x) for x in _RE_LINE_TAB.findall(html)]
        plays = []
        for si, ul in _RE_PLAYLIST.findall(html):
            eps = [(self._clean(n), h) for h, n in _RE_EP.findall(ul)]
            if not eps: continue
            plays.append((si, eps))
        play_from, play_url = [], []
        for idx, (si, eps) in enumerate(plays):
            lname = line_names[idx] if idx < len(line_names) else ("线路%s" % (idx + 1))
            play_from.append(lname or ("线路%s" % (idx + 1)))
            play_url.append("#".join("%s$%s" % (n, self._fix_url(h)) for n, h in eps))

        return {"list": [{
            "vod_id": vid, "vod_name": name, "vod_pic": pic,
            "vod_content": content, "vod_actor": actor, "vod_director": director,
            "vod_remarks": remarks,
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url),
        }]}

    # ---------- 播放 ----------
    def playerContent(self, flag, id, vipFlags):
        play_page = id if id.startswith("http") else self._fix_url(id)
        now = int(time.time())
        if play_page in self._play_cache:
            ts, res = self._play_cache[play_page]
            if now - ts < 600: return res
        html = self._fetch(play_page, headers={"Referer": self.site_url + "/"})
        play_url = ""
        # 括号配对精确提取 player_aaaa JSON(内部有嵌套{}, 不能用简单正则)
        pos = html.find("var player_aaaa=")
        info = None
        if pos >= 0:
            b = html.find("{", pos)
            depth = 0; in_str = False; esc = False; end = -1
            for ci in range(b, len(html)):
                c = html[ci]
                if in_str:
                    if esc: esc = False
                    elif c == "\\": esc = True
                    elif c == '"': in_str = False
                    continue
                if c == '"': in_str = True
                elif c == "{": depth += 1
                elif c == "}":
                    depth -= 1
                    if depth == 0:
                        end = ci + 1; break
            if end > b:
                try: info = json.loads(html[b:end])
                except Exception as e: self.log("player json err %s" % str(e)[:60])
        if info:
            try:
                # play_list 里是明文真实地址(优先), url 字段是加密串不用管
                plist = info.get("play_list") or {}
                for sid in sorted(plist.keys(), key=lambda x: int(x) if str(x).isdigit() else 0):
                    node = plist[sid]
                    urls = node.get("urls") or {}
                    for nid in sorted(urls.keys(), key=lambda x: int(x) if str(x).isdigit() else 0):
                        u = urls[nid].get("url", "")
                        if u:
                            play_url = self._fix_url(u)
                            break
                    if play_url: break
                if not play_url:
                    # 兜底: node.url 形如 "集名$地址"
                    for sid in plist:
                        raw = plist[sid].get("url", "")
                        if "$" in raw:
                            play_url = self._fix_url(raw.split("$", 1)[1]); break
            except Exception as e:
                self.log("player parse err %s" % str(e)[:60])
        if play_url:
            res = {"parse": 0, "playUrl": "", "url": play_url,
                   "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}
        else:
            # 兜底: 交给 TVBox 嗅探
            res = {"parse": 1, "playUrl": "", "url": play_page,
                   "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}
        self._play_cache[play_page] = (now, res)
        return res

    def localProxy(self, param):
        try:
            url = param.get("url", "") if isinstance(param, dict) else ""
            if not url: return [200, "image/jpeg", b"", ""]
            url = urllib.parse.unquote(url)
            rsp = self.fetch(self._fix_url(url), headers={"User-Agent": UA,
                             "Referer": self.site_url + "/"}, timeout=15)
            content = rsp.content
            ctype = rsp.headers.get("Content-Type", "image/jpeg")
            if not str(ctype).startswith("image/"): ctype = "image/jpeg"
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
