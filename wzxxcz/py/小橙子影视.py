# coding=utf-8
"""
瓜子影视 guaziys.net | TVBox Python 爬虫

站点形态:
  - 标准 MacCMS V10 + mizhiady 模板，服务端渲染，非 SPA。
  - HOST = https://guaziys.net
  - 首页 /                         直达（60 卡片，含图/标题/副标题/演员/简介）
  - 分类 /index.php/vod/show/id/{tid}.html        ★图片验证码
  - 筛选 /index.php/vod/show/class/{类}/id/{tid}.html
         /index.php/vod/show/id/{tid}/year/{年}.html
         /index.php/vod/show/id/{tid}/page/{N}.html
  - 详情 /index.php/vod/detail/id/{id}.html      直达（无验证码）
  - 播放 /index.php/vod/play/id/{id}/sid/{sid}/nid/{nid}.html  直达（无验证码）
      -> <script>var player_aaaa={... "url":"https://.../index.m3u8" ...}</script>
  - RSS  /index.php/rss.html                     直达（无验证码，兜底数据源）
  - 采集 API api.php/provide/vod 已 closed。

验证码铁律:
  - 仅「分类页」与「搜索页」有 MacCMS 图验证码（数字+大小写字母混合，倾斜+噪点）。
  - verify_check 通过一次后，同一 session 的所有分类页长期直通；搜索页需单独验证(type=search)。
  - 识别优先级: 纯 PIL 特征 -> 可选 tesseract -> RSS/首页兜底，绝不因验证码返回空。
"""
import re
import sys
import json
import time
import html as _html
import random
import urllib.parse

sys.path.append('..')

# requests 仅沙箱可选；真机自动降级 None，全程走标准库 urllib
try:
    import requests as _requests
    try:
        import urllib3
        urllib3.disable_warnings()
    except Exception:
        pass
except ImportError:
    _requests = None

# PIL 仅用于验证码识别（可选），缺失时自动降级
try:
    from PIL import Image as _Image
    import io as _io
except ImportError:
    _Image = None
    _io = None

# 基类：真机用 base.spider.Spider；沙箱兜底纯标准库
try:
    from base.spider import Spider
except ImportError:
    class _BaseSpider:
        _CACHE = {}
        def __init__(self):
            self._session = None
        def log(self, *a, **kw):
            try:
                print("[guaziys]", *a)
            except Exception:
                pass
        def getCache(self, key):
            try:
                return self._CACHE.get(key)
            except Exception:
                return None
        def setCache(self, key, value):
            try:
                self._CACHE[key] = value
            except Exception:
                pass
            return "ok"
    Spider = _BaseSpider


HOST = "https://guaziys.net"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"
PAGE_SIZE = 24

# 网站真实主分类（首页板块「更多」链接实测）
CLASSES = [
    {"type_id": "1", "type_name": "电影"},
    {"type_id": "2", "type_name": "电视剧"},
    {"type_id": "3", "type_name": "综艺"},
    {"type_id": "4", "type_name": "动漫"},
]

# 网站真实分页统计（过验证码逐页二分实测，末页片数与总数精确）
# 格式: tid -> (pagecount末页, last_page_count末页片数, total精确总数)
# 电影: 2306页末页22片 -> 2305*24+22=55342; 电视剧: 1363页末页17片 -> 32705
# 综艺: 336页末页20片 -> 8060; 动漫: 593页末页13片 -> 14221
SITE_STATS = {
    "1": (2306, 22, 55342),
    "2": (1363, 17, 32705),
    "3": (336, 20, 8060),
    "4": (593, 13, 14221),
}

# 筛选维度（分类页实测）
FILTER_CFG = {
    "1": [
        {"key": "class", "name": "类型", "value": [
            {"n": "全部", "v": ""}, {"n": "剧情", "v": "剧情"}, {"n": "动作", "v": "动作"},
            {"n": "喜剧", "v": "喜剧"}, {"n": "爱情", "v": "爱情"}, {"n": "科幻", "v": "科幻"},
            {"n": "恐怖", "v": "恐怖"}, {"n": "悬疑", "v": "悬疑"}, {"n": "动画", "v": "动画"},
            {"n": "冒险", "v": "冒险"}, {"n": "历史", "v": "历史"}, {"n": "战争", "v": "战争"},
            {"n": "儿童", "v": "儿童"}, {"n": "经典", "v": "经典"}, {"n": "奇幻", "v": "奇幻"},
        ]},
        {"key": "year", "name": "年份", "value": [
            {"n": "全部", "v": ""}] + [{"n": str(y), "v": str(y)} for y in range(2026, 2009, -1)],
        },
    ],
    "2": [
        {"key": "class", "name": "类型", "value": [
            {"n": "全部", "v": ""}, {"n": "国产剧", "v": "国产剧"}, {"n": "欧美剧", "v": "欧美剧"},
            {"n": "日韩剧", "v": "日韩剧"}, {"n": "港台剧", "v": "港台剧"}, {"n": "剧集", "v": "剧集"},
        ]},
        {"key": "year", "name": "年份", "value": [
            {"n": "全部", "v": ""}] + [{"n": str(y), "v": str(y)} for y in range(2026, 2009, -1)],
        },
    ],
    "3": [
        {"key": "year", "name": "年份", "value": [
            {"n": "全部", "v": ""}] + [{"n": str(y), "v": str(y)} for y in range(2026, 2009, -1)],
        },
    ],
    "4": [
        {"key": "class", "name": "类型", "value": [
            {"n": "全部", "v": ""}, {"n": "国产动漫", "v": "国产动漫"}, {"n": "动画", "v": "动画"},
            {"n": "日本动漫", "v": "日本动漫"},
        ]},
        {"key": "year", "name": "年份", "value": [
            {"n": "全部", "v": ""}] + [{"n": str(y), "v": str(y)} for y in range(2026, 2009, -1)],
        },
    ],
}


class Spider(Spider):
    # 数字字符模板库（从本站验证码正确样本提取，14x18 位图 base64 编码，真机无需 tesseract）
    _TPL_B64 = {"0":["D/j/AfgDwA4AMADBAgwYMGDBBgwYMEHABwA8Afgf8f8=","D8H8A8AHABgAYAGDBB4AeAHBBwQcEABAAYAOAHwD+D8=","D+B/APgDwA4AODDhwwYMOGHDhg44cAHAD4A/AfwP/f8=","D+H/g/AHwA4AMBCAwgcAeAHgDgQAEADABwA+APwf+H8=","D/H/AfgHwA8AOADhxwYcOGHDhg4YMMHABwA+AfgP8D8=","CABgAIACABgwYMGDBgwQMEDBAwQMEHBDwQAEABAAYAE=","D8H/A/AHgAwAMDCBwg8AeAHgDgQAMAHABwA+Af4f+H8=","D8H8A+AHAAgAIEADgB4AfAHgB4AMCAAgAYAHAD4D/j8=","D/B/AfwHiAggAIACAAgAAAAAgQIGCBggQ4B+B/gf8/8=","D4D+AfAHwA4AMGDBwg8IOAHBDwQ4MODABwA+APgP8D8=","D+H/B/APwBwAcAHAxg8IPAPBDwQ4MEDAAwA+APwH8D8=","D/H/gfwD4A8GOBjAwwcIOGHBhgQwMcHHB4A+AfwP/f8="],"2":["D/B+APgDwA4AOGHDB3g/wf4P8H+CPADwA4AOAHAfx/8=","D/B/AfwD4A8AfGH/h/w/8f8H+D/B/g/4B8AeAHgDwA8=","D+B8AOACAAgQQMECBHh/w/8O8MOADgAgAYA8B/D/x/8=","D+fgDwAcCHBx48OfD/A8APAHw/8P/D74AeAHgA4D+f8=","D4fgDwAcGHBhw4OfD+A8APAfw/8Hzhg4AOADwB+H/v8=","D4H4A8AGABgAQcEHDBwwwf4P8EOADAAwAIAGAPg/5/8=","DgA4AMCD/g/4P+D/A4AIAGABgHwP8H/B/wP8ADAHwB8=","D/n/AfgDwA4IYOGHhjx/w/4P+GfCHgB4AYA+A/B/x/8="],"6":["D/H/AfAHgH4D8EOAAgAAAAAAAcAGADAAAIAOAHgD+D8=","D/3/gfwH4I8HODng4wGIAmGPBjwwecHGD5A/AfwP+P8=","D8H4A9wPDgA4AOABjAJwAMDAAwAMADAAwAADAD4B/h8=","D/3/AfgDwB4A8AeADgAYAEABAwQcEHBAAwAcAPAH4D8=","D8H8AeADAAwAMHCAPgA4AOABBwQcEADgA4AOAH4D/j8="],"4":["D/3/h/wf8H/B/gfwH4B+AbgAwgIICAAAAQAMAHDjx/8=","D/j/g/wP4D+A/APgD4A8MPHAiAAAAAAAAAAEABHwf8M=","D/H+B/gf4H8B/AfgH4A8APEAhAIAAAAAAAAEABh4b+M=","D/P/j/w/4P+D/A/wP4D+A/EPjD4wAAAAA/wf8D8APAE="],"3":["D+B/APgDwg8IPmD+B/h/wf8H/B44cAHADwB+AfgP/f8=","D8B+APADgA44eOP4H+B/gPwD/g/8P+DABwA8A/Af4f8=","D8/4B8IOGBjgQMGDB/z/wP8B/AP/b924cOHDhg4wfAE=","D/h/APgDwA4AMGHjB/AfwH4B+Af8HsDABwA8AfgP8f8=","DwH4A8AOADAAwMMOHCATgH4A/4M8AABAAQAGADgD+B8="],"8":["D+H/AfgHwA8IfCHgB4A+AfAHhh4YcAHADwA+AfgP+P8=","D8f4A8ADBgw4MGDAg4A+AfgDxAAIADgB4AeDAA4A/z8=","D4P8AeADgg4MOCDwA8AeAfAPgDwQcMHDBwwcMHgD+B8="],"9":["D4/4B8AMDAAwAMADAAwAMDEA5AOYAHBBwwcPA/wB/z8=","D4P4B8AOADAAQYEEBAAAAAAAAAICHBB/AfgPgH4D/D8=","D+H/AfADgAwAIMCDAAwAAAAAAAIADBA/gfgPwH4D+D8=","D/B/APgDwA4AMDDBgwQMADABwAeAPwD4BwA8AfAP4P8=","AAAAAAAAHgB4AeAAAAAAAAAA/4P+D/gB4AAAAAAAMAM=","D8/8H8B+APADwY+OHhg8APgB4MfPD+w+APgD4D/B/58=","D4P4A8AHABwAYMCDAgAYAGABwAeAEEDAAwAMAHgD8D8="],"7":["Dh/8D+IDGAxwMcH+B/A/gf4P8H+D/A/gfwP8H/B/8f8=","Dj/4AMADAA/g/4f+H/D/w/4f8P+H/h/w/wf8P/D/x/8=","D/gAAAAAABAA34P+D/g/4P+D+B/gf4H+B/gf4P4H+B8=","D/+/8P4D4A4AIAEADhh/wf8P/D/w/4P8D/A/wP8P/P8=","D/+8APAA/APgPwH8B/A/gf4H8B/A/wP8D/B/gf4P+D8=","D5/+H/IfyH8w+eD/B/A/gf4H8D+B/A/gfwf8H/D/9/8="],"5":["AADAAwAMADABx/8AHAAwYAPA/wOcDDAw5MOTBkwA+Ac=","D/n/B/AfADAB4B+DDgAYACAAgIIOCHgnAPAHADwB8B8=","D/g+APAHwB8AeH/gHwA8IPCDhg/4fMHADwB8AfAP4f8=","D/w/gOADABgD4AOAAgAAAAAABwA8A/B/g4AcAPAP4H8=","CA/gAIAGABh8w/8P/ADwAMABAAf8EPHDhwAcAHAB+Ac=","D5/+D/gDwA4AOADhB4CcAfAH5g/8MEDAAwAcAHgD+B8=","D8BgAYAGABgA4A+CDgAAAAAAA4B8D+A4AMAEABAD4D8=","D/w/APADwD4B+B/gB4AOACDgh4I+H/B4A8AcAPAH4P8="],"1":["AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAHwD8=","D85/CP4H/B/gfwf8H+D/g/4P8H/B8A/AP4D/A/8H/z8="]}
    _TPL = None

    def __init__(self):
        super().__init__()
        self.name = "瓜子影视"
        self._sess = None
        self._verify_ok = {}          # {type: True} 该类型验证码已通过
        self._home_cache = None
        self._rss_cache = None
        self._cache_time = 0
        self._filters_cache = None   # 动态筛选维度缓存

    # ---------------- 基础网络 ----------------
    def _get_session(self):
        if self._sess is not None:
            return self._sess
        if _requests is not None:
            s = _requests.Session()
            try:
                s.headers.update({
                    "User-Agent": UA,
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                    "Accept-Language": "zh-CN,zh;q=0.9",
                })
                try:
                    s.verify = False
                except Exception:
                    pass
            except Exception:
                pass
            self._sess = s
        else:
            self._sess = _StdSession()
        return self._sess

    def _get(self, url, referer=None, timeout=15):
        s = self._get_session()
        headers = {}
        if referer:
            headers["Referer"] = referer
        try:
            r = s.get(url, headers=headers, timeout=timeout)
            data = r.text if hasattr(r, "text") else r.read().decode("utf-8", "ignore")
            return data
        except Exception as e:
            self.log("GET失败", url, str(e)[:80])
            return ""

    def _post(self, url, params=None, referer=None, timeout=12):
        s = self._get_session()
        headers = {"X-Requested-With": "XMLHttpRequest"}
        if referer:
            headers["Referer"] = referer
        try:
            if hasattr(s, "post"):
                r = s.post(url, params=params, headers=headers, timeout=timeout)
                return r.text if hasattr(r, "text") else r.read().decode("utf-8", "ignore")
        except Exception as e:
            self.log("POST失败", str(e)[:80])
        return ""

    def _abs(self, url):
        if not url:
            return ""
        url = url.strip()
        if url.startswith("//"):
            return "https:" + url
        if url.startswith("http://") or url.startswith("https://"):
            return url
        if url.startswith("/"):
            return HOST + url
        return HOST + "/" + url

    # ---------------- 验证码 ----------------
    def _is_verify(self, html):
        return ("系统安全验证" in html) or ("verify_submit" in html and "请输入验证码" in html)

    def _load_tpl(self):
        """懒加载模板库：base64 -> int -> 252位01串，按数字分组。"""
        if self._TPL is not None:
            return self._TPL
        import base64 as _b64
        t = {}
        for d, arr in self._TPL_B64.items():
            t[d] = []
            for s in arr:
                val = int.from_bytes(_b64.b64decode(s), 'big')
                t[d].append(format(val, '0252b')[-252:])
        self._TPL = t
        return t

    @staticmethod
    def _binarize_seg(img_bytes):
        """验证码预处理：通用亮度二值化 + 列投影切分，返回字符位图列表。"""
        w0, h0 = 128, 40
        px = [[0] * w0 for _ in range(h0)]
        im = _Image.open(_io.BytesIO(img_bytes)).convert('RGB')
        W, H = im.size
        p = im.load()
        for y in range(min(H, h0)):
            for x in range(min(W, w0)):
                r, g, b = p[x, y]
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
            tim = _Image.new('L', (len(crop[0]), len(crop)))
            tim.putdata([255 if c else 0 for row in crop for c in row])
            tim = tim.resize((14, 18), _Image.BILINEAR)
            bm = ''.join('1' if v < 128 else '0' for v in list(tim.getdata()))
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
        """纯 PIL 模板匹配识别 4 位数字验证码，真机主力方案。"""
        if _Image is None:
            return ''
        try:
            bms = self._binarize_seg(img_bytes)
            if len(bms) != 4:
                return ''
            tpl = self._load_tpl()
            return ''.join(self._match_digit(bm, tpl) for bm in bms)
        except Exception as e:
            self.log('PIL OCR异常', str(e)[:60])
            return ''

    def _ocr_tesseract(self, img_bytes):
        """可选 tesseract 识别（沙箱/部分真机有）。返回字符串或 ''。"""
        try:
            import subprocess
            import tempfile
            path = tempfile.mktemp(suffix=".png")
            with open(path, "wb") as f:
                f.write(img_bytes)
            out = subprocess.run(
                ["tesseract", path, "stdout", "--psm", "7",
                 "-c", "tessedit_char_whitelist=0123456789"],
                capture_output=True, text=True, timeout=8).stdout
            try:
                import os
                os.remove(path)
            except Exception:
                pass
            return re.sub(r"[^0-9A-Za-z]", "", out)
        except Exception:
            return ""

    def _solve_verify(self, vtarget, page_url, try_count=60):
        """攻克验证码：反复取验证码->识别->提交，成功后同 session 分类页直通。"""
        if self._verify_ok.get(vtarget):
            return True
        s = self._get_session()
        # 先触发一次分类页，拿到初始 session
        self._get(page_url)
        for i in range(try_count):
            # 只取一次验证码图片（二进制），避免多次取图导致 session 内验证码错乱
            img_bytes = self._get_bytes(
                HOST + "/index.php/verify/index.html?r=" + str(random.random()),
                referer=page_url, timeout=10)
            if not img_bytes:
                continue
            code = self._ocr_pil(img_bytes)
            if len(code) != 4 or not code.isdigit():
                code2 = self._ocr_tesseract(img_bytes)
                code2 = re.sub(r'[^0-9]', '', code2)
                if len(code2) == 4:
                    code = code2
            if len(code) != 4 or not code.isdigit():
                continue
            resp = self._post(HOST + "/index.php/ajax/verify_check",
                              params={"type": vtarget, "verify": code},
                              referer=page_url, timeout=10)
            try:
                j = json.loads(resp)
                if j.get("code") == 1:
                    self._verify_ok[vtarget] = True
                    return True
            except Exception:
                pass
        return False

    def _get_bytes(self, url, referer=None, timeout=12):
        s = self._get_session()
        headers = {}
        if referer:
            headers["Referer"] = referer
        try:
            r = s.get(url, headers=headers, timeout=timeout)
            if hasattr(r, "content"):
                return r.content
            return r
        except Exception:
            return b""

    # ---------------- 首页 ----------------
    def homeContent(self, filter=False):
        result = {}
        classes = [dict(c) for c in CLASSES]
        result["class"] = classes
        if filter:
            result["filters"] = self._build_filters()
        return result

    def _parse_filter_html(self, html):
        """从分类页真实提取筛选维度（地区/年份/剧情/语言），与网站完全一致。"""
        dims = []
        if not html or self._is_verify(html):
            return dims
        # 逐个 filter-box 解析
        for fm in re.finditer(r'<div class="filter-box">(.*?)</div>\s*</div>', html, re.S):
            box = fm.group(1)
            tm = re.search(r'<div class="filter-title">([^<]+)</div>', box)
            if not tm:
                continue
            title = tm.group(1).strip()
            opts = []
            key = ""
            for am in re.finditer(r'<a class="filter-li[^"]*"\s+href="([^"]*)"[^>]*>([^<]+)</a>', box):
                href, label = am.group(1), _html.unescape(am.group(2)).strip()
                # 从 href 判断维度 key 与 value
                km = re.search(r'/show/(area|year|class|lang|by)/([^/]+)', href)
                if km:
                    k = km.group(1)
                    v = urllib.parse.unquote(km.group(2))
                else:
                    k, v = "", ""   # 全部
                if k and not key:
                    key = k
                opts.append({"n": label, "v": v})
            if opts:
                dims.append({"key": key or self._title_key(title), "name": title, "value": opts})
        return dims

    @staticmethod
    def _title_key(title):
        return {"地区": "area", "年份": "year", "剧情": "class",
                "语言": "lang", "类型": "class", "排序": "by"}.get(title, title)

    def _build_filters(self):
        """动态构建每个分类的筛选（逐分类请求真实分类页解析），缓存。"""
        if self._filters_cache is not None:
            return self._filters_cache
        result = {}
        need_verify = False
        pages = {}
        for c in CLASSES:
            tid = c["type_id"]
            url = HOST + "/index.php/vod/show/id/%s.html" % tid
            html = self._get(url, referer=HOST + "/", timeout=12)
            if self._is_verify(html):
                need_verify = True
                break
            pages[tid] = html
        # 验证码先攻一次，再补齐
        if need_verify:
            ok = self._solve_verify("show", HOST + "/index.php/vod/show/id/1.html")
            if ok:
                for c in CLASSES:
                    tid = c["type_id"]
                    if tid in pages:
                        continue
                    html = self._get(HOST + "/index.php/vod/show/id/%s.html" % tid,
                                     referer=HOST + "/", timeout=12)
                    if not self._is_verify(html):
                        pages[tid] = html
        for c in CLASSES:
            tid = c["type_id"]
            dims = self._parse_filter_html(pages.get(tid, ""))
            result[tid] = dims if dims else FILTER_CFG.get(tid, [])
        self._filters_cache = result
        return result

    def _parse_cards(self, html):
        """解析 mizhiady 卡片列表：图/标题/副标题/演员/简介/年份。"""
        videos = []
        if not html:
            return videos
        # 每个卡片以 <div class="myui-vodbox-content"> 开始
        blocks = re.split(r'<div class="myui-vodbox-content">', html)[1:]
        for blk in blocks:
            # 截断到下一个卡片或合理长度
            blk = blk[:6000]
            m = re.search(r'href="(/index\.php/vod/detail/id/\d+\.html)"', blk)
            if not m:
                continue
            detail_url = m.group(1)
            mid = re.search(r'/id/(\d+)\.html', detail_url)
            if not mid:
                continue
            vid = mid.group(1)
            name = ""
            mn = re.search(r'class="title"[^>]*>([^<]+)</div>', blk)
            if mn:
                name = _html.unescape(mn.group(1)).strip()
            pic = ""
            mp = re.search(r'<img[^>]*src="([^"]+)"[^>]*alt=', blk)
            if not mp:
                mp = re.search(r'<img[^>]*src="([^"]+)"', blk)
            if mp:
                pic = self._abs(_html.unescape(mp.group(1)))
            # 副标题：tag-box 里的"更新至XX"/"完结"
            sub = ""
            ms = re.search(r'class="tag[^"]*"[^>]*>([^<]+)</div>', blk)
            if ms:
                sub = _html.unescape(ms.group(1)).strip()
            # 演员：info-roles 或 role
            actor = ""
            ma = re.search(r'主演：([^<]+)</div>', blk)
            if ma:
                actor = _html.unescape(ma.group(1)).strip()
            # 简介：info-intro 里的 简介：
            desc = ""
            md = re.search(r'简介：(?:<[^>]+>)*([^<]+)', blk)
            if md:
                desc = _html.unescape(md.group(1)).strip()
            if not name:
                continue
            videos.append({
                "vod_id": vid,
                "vod_name": name,
                "vod_pic": pic,
                "vod_remarks": sub,
                "actor": actor,
                "desc": desc,
            })
        return videos

    def _get_home_html(self):
        if self._home_cache and time.time() - self._cache_time < 300:
            return self._home_cache
        html = self._get(HOST + "/", timeout=15)
        if html and "系统安全验证" not in html:
            self._home_cache = html
            self._cache_time = time.time()
            return html
        return self._home_cache or ""

    def _get_rss_items(self):
        if self._rss_cache and time.time() - self._cache_time < 300:
            return self._rss_cache
        xml = self._get(HOST + "/index.php/rss.html", timeout=15)
        items = []
        if xml:
            for m in re.finditer(r'<item>(.*?)</item>', xml, re.S):
                blk = m.group(1)
                t = re.search(r'<title>(.*?)</title>', blk, re.S)
                l = re.search(r'<link>(.*?)</link>', blk, re.S)
                a = re.search(r'<author>(.*?)</author>', blk, re.S)
                d = re.search(r'<description>(.*?)</description>', blk, re.S)
                if not (t and l):
                    continue
                name = _html.unescape(re.sub(r'<[^>]+>', '', t.group(1))).strip()
                lm = re.search(r'/id/(\d+)\.html', l.group(1))
                if not lm:
                    continue
                title = name
                remarks = ""
                # 标题里带 "更新至第X集"/"完结" 等副标题
                rm = re.search(r'\s(更新至[^ ]+|完结|HD|\d+集)$', name)
                if rm:
                    remarks = rm.group(1)
                    title = name[:rm.start()].strip()
                desc = _html.unescape(re.sub(r'<[^>]+>', '', d.group(1))) if d else ""
                desc = desc.strip('"').strip()
                actor = _html.unescape(a.group(1)).strip() if a else ""
                items.append({
                    "vod_id": lm.group(1), "vod_name": title, "vod_pic": "",
                    "vod_remarks": remarks, "actor": actor, "desc": desc,
                })
        self._rss_cache = items
        return items

    def homeVideoContent(self):
        videos = self._parse_cards(self._get_home_html())
        if not videos:
            # RSS 兜底
            videos = self._get_rss_items()[:60]
        for v in videos:
            v["vod_name"] = v.get("vod_name", "")
            v["vod_pic"] = v.get("vod_pic", "")
            v["vod_remarks"] = v.get("vod_remarks", "")
        return {"list": videos}

    # ---------------- 分类 ----------------
    def _build_category_url(self, tid, page, extend):
        """按 MacCMS 规则拼筛选 URL：前缀(area/class) + id/{tid} + 后缀(year/lang) + page。"""
        pre = ""
        # 前缀维度顺序：area, class（网站 href 实测）
        for k in ("area", "class"):
            v = extend.get(k, "")
            if v:
                pre += "%s/%s/" % (k, urllib.parse.quote(v))
        url = HOST + "/index.php/vod/show/" + pre + "id/%s" % tid
        # 后缀维度顺序：year, lang
        for k in ("year", "lang"):
            v = extend.get(k, "")
            if v:
                url += "/%s/%s" % (k, urllib.parse.quote(v))
        if page > 1:
            url += "/page/%d" % page
        return url + ".html"

    def categoryContent(self, tid, pg, filter, extend):
        result = {}
        page = int(pg) if str(pg).isdigit() else 1
        extend = extend or {}
        url = self._build_category_url(tid, page, extend)

        html = self._get(url, referer=HOST + "/", timeout=15)
        if self._is_verify(html):
            ok = self._solve_verify("show", HOST + "/index.php/vod/show/id/%s.html" % tid)
            if ok:
                html = self._get(url, referer=HOST + "/", timeout=15)
        videos = self._parse_cards(html) if html and not self._is_verify(html) else []

        # 验证码实在过不去 -> 用首页/RSS 兜底，并按分类名粗筛
        if not videos:
            videos = self._fallback_category(tid, page)

        # 无筛选：直接用网站实测精确统计，秒回且总数精确（末页不满24片）
        has_filter = any(v for v in (extend or {}).values())
        if not has_filter and str(tid) in SITE_STATS:
            pagecount, lastn, total = SITE_STATS[str(tid)]
        else:
            pagecount = self._get_pagecount(tid, extend)
            total = pagecount * PAGE_SIZE
        result["list"] = videos
        result["page"] = page
        result["pagecount"] = pagecount
        result["limit"] = PAGE_SIZE
        result["total"] = total
        return result

    def _get_pagecount(self, tid, extend):
        """探测分类真实末页并缓存。网站片库很大，用翻倍探测找边界。"""
        key = "%s|%s" % (tid, "|".join("%s=%s" % (k, v) for k, v in sorted((extend or {}).items()) if v))
        if hasattr(self, "_pagecount_cache") and key in self._pagecount_cache:
            return self._pagecount_cache[key]
        if not hasattr(self, "_pagecount_cache"):
            self._pagecount_cache = {}
        # 网站前端只显示5页按钮，但片库深；探测到首个空页的前一页为末页
        last = 1
        pg = 8
        while pg <= 5000:
            url = self._build_category_url(tid, pg, extend)
            h = self._get(url, referer=HOST + "/", timeout=12)
            if self._is_verify(h):
                self._solve_verify("show", HOST + "/index.php/vod/show/id/%s.html" % tid)
                h = self._get(url, referer=HOST + "/", timeout=12)
            n = self._parse_cards(h) if h and not self._is_verify(h) else []
            if n:
                last = pg
                pg *= 2
            else:
                break
        # 二分细化 last..pg 之间
        lo, hi = last, min(pg, last * 2)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            url = self._build_category_url(tid, mid, extend)
            h = self._get(url, referer=HOST + "/", timeout=12)
            if self._is_verify(h):
                self._solve_verify("show", HOST + "/index.php/vod/show/id/%s.html" % tid)
                h = self._get(url, referer=HOST + "/", timeout=12)
            n = self._parse_cards(h) if h and not self._is_verify(h) else []
            if n:
                lo = mid
            else:
                hi = mid - 1
        final = max(1, lo)
        self._pagecount_cache[key] = final
        return final

    def _fallback_category(self, tid, page):
        """验证码失败时的兜底：首页+RSS 混合，按 tid 粗分类。"""
        pool = self._parse_cards(self._get_home_html()) + self._get_rss_items()
        # 去重
        seen = set()
        uniq = []
        for v in pool:
            if v["vod_id"] in seen:
                continue
            seen.add(v["vod_id"])
            uniq.append(v)
        # 按类型名粗分（依赖片名关键词，宽松）
        name_map = {"1": ["电影"], "2": ["剧", "季", "集"], "3": ["综艺", "秀"],
                    "4": ["动漫", "动画", "番"]}
        keys = name_map.get(str(tid), [])
        filtered = [v for v in uniq if any(k in v["vod_name"] for k in keys)] if keys else uniq
        if not filtered:
            filtered = uniq
        start = (page - 1) * PAGE_SIZE
        return filtered[start:start + PAGE_SIZE]

    # ---------------- 详情 ----------------
    def detailContent(self, ids):
        result = []
        if not ids:
            return result
        vid = str(ids[0])
        url = HOST + "/index.php/vod/detail/id/%s.html" % vid
        html = self._get(url, referer=HOST + "/", timeout=15)
        if not html or self._is_verify(html):
            return result

        def pick(pat, default=""):
            m = re.search(pat, html, re.S)
            return _html.unescape(re.sub(r'<[^>]+>', '', m.group(1))).strip() if m else default

        name = pick(r'<h1 class="title"[^>]*>(.*?)</h1>')
        pic_m = re.search(r'<img[^>]*src="([^"]+)"[^>]*alt="%s"' % re.escape(name), html)
        pic = self._abs(_html.unescape(pic_m.group(1))) if pic_m else ""
        if not pic:
            pm = re.search(r'class="myui-vodlist__thumb[^"]*"[^>]*>.*?<img[^>]*src="([^"]+)"', html, re.S)
            pic = self._abs(_html.unescape(pm.group(1))) if pm else ""

        actor = pick(r'主演:</div>\s*(.*?)</div>')
        director = pick(r'导演:</div>\s*(.*?)</div>')
        alias = pick(r'别名:</div>\s*(.*?)</div>')
        # 简介：vod-content 或 mask 里的"简介:"
        desc = pick(r'简介[:：]\s*(?:<p>)?\s*(.*?)(?:</p>)?\s*</div>')
        if not desc:
            dm = re.search(r'<meta[^>]*name="description"[^>]*content="([^"]+)"', html)
            if dm:
                desc = _html.unescape(dm.group(1)).strip()
        desc = INTRO_PREFIX + desc

        # 年份/语言/评分
        year = ""
        ym = re.search(r'(\d{4})</div>\s*<div class="item-bottom">上映时间', html)
        if ym:
            year = ym.group(1)
        lang = pick(r'<div class="item-top">([^<]+)</div>\s*<div class="item-bottom">语言')
        score = pick(r'class="score"[^>]*>([^<]+)</div>')

        # 线路与剧集：player_name(线路名) + id=playlist{N} 里的 listitem
        play_from_list = []
        play_url_list = []
        line_names = re.findall(r'class="swiper-slide-text">([^<]+)</a>', html)
        playlists = re.findall(r'<div id="playlist(\d+)"[^>]*>(.*?)</div>\s*</div>', html, re.S)
        for idx, (sid, block) in enumerate(playlists):
            line_name = line_names[idx] if idx < len(line_names) else ("线路%s" % sid)
            eps = re.findall(r'href="(/index\.php/vod/play/id/\d+/sid/\d+/nid/\d+\.html)"[^>]*>([^<]+)</a>', block)
            if not eps:
                eps = re.findall(r'href="([^"]*vod/play[^"]+)"[^>]*>([^<]+)</a>', block)
            if not eps:
                continue
            ep_str = "#".join("%s$%s" % (_html.unescape(n).strip(), self._abs(u)) for u, n in eps)
            play_from_list.append(line_name.strip())
            play_url_list.append(ep_str)

        vod = {
            "vod_id": vid,
            "vod_name": name,
            "vod_pic": pic,
            "type_name": pick(r'class="tag"[^>]*>([^<]+)</a>'),
            "vod_year": year,
            "vod_area": "",
            "vod_remarks": pick(r'class="tag[^"]*"[^>]*>([^<]+)</div>'),
            "vod_actor": actor,
            "vod_director": director,
            "vod_content": desc,
            "vod_play_from": "$$$".join(play_from_list),
            "vod_play_url": "$$$".join(play_url_list),
        }
        result.append(vod)
        return result

    # ---------------- 搜索 ----------------
    def searchContent(self, key, quick, pg="1"):
        videos = []
        url = HOST + "/index.php/vod/search.html?wd=" + urllib.parse.quote(key)
        if str(pg) != "1":
            url += "&page=" + str(pg)
        html = self._get(url, referer=HOST + "/", timeout=15)
        if self._is_verify(html):
            ok = self._solve_verify("search", HOST + "/index.php/vod/search.html?wd=" + urllib.parse.quote(key))
            if ok:
                html = self._get(url, referer=HOST + "/", timeout=15)
        if html and not self._is_verify(html):
            videos = self._parse_cards(html)
        if not videos:
            # 首页 + RSS + 随机推荐 本地模糊搜索兜底（全部无验证码）
            rand_html = self._get(HOST + "/index.php/label/list_rand2.html", referer=HOST + "/", timeout=12)
            items = (self._parse_cards(self._get_home_html()) + self._get_rss_items()
                     + self._parse_cards(rand_html))
            seen = set()
            videos = []
            for v in items:
                if v["vod_id"] in seen:
                    continue
                if key in v["vod_name"] or key in v.get("actor", ""):
                    seen.add(v["vod_id"])
                    videos.append(v)
        return {"list": videos}

    # ---------------- 播放 ----------------
    def _resolve_master_m3u8(self, url, referer=""):
        """若 url 是 master 清单(#EXT-X-STREAM-INF)，选最高带宽子清单转绝对返回；否则原样返回。"""
        if not url or ".m3u8" not in url:
            return url
        try:
            txt = ""
            for _ in range(3):  # master清单偶发网络抖动，重试确保解析
                txt = self._get(url, referer=referer or HOST + "/", timeout=12)
                if txt and ("#EXT-X-STREAM-INF" in txt or "#EXTM3U" in txt):
                    break
            if not txt or "#EXT-X-STREAM-INF" not in txt:
                return url
            # 解析每个 stream 的 BANDWIDTH 与下一行 uri
            best_bw = -1
            best_uri = ""
            lines = [l.strip() for l in txt.splitlines() if l.strip()]
            for i, line in enumerate(lines):
                if line.startswith("#EXT-X-STREAM-INF"):
                    bw = re.search(r'BANDWIDTH=(\d+)', line)
                    bw = int(bw.group(1)) if bw else 0
                    uri = lines[i + 1] if i + 1 < len(lines) and not lines[i + 1].startswith("#") else ""
                    if uri and bw > best_bw:
                        best_bw = bw
                        best_uri = uri
            if best_uri:
                if best_uri.startswith("http"):
                    return best_uri
                if best_uri.startswith("/"):
                    base = re.match(r'(https?://[^/]+)', url).group(1)
                    return base + best_uri
                # 相对路径：基于 master url 的目录
                base = url.rsplit("/", 1)[0]
                return base + "/" + best_uri
        except Exception as e:
            self.log("master解析异常", str(e)[:60])
        return url

    def playerContent(self, flag, id, vipFlags):
        result = {}
        # id 可能是完整 play url / 相对路径 / 直接的 m3u8
        if id.startswith("http"):
            url = id
        elif id.startswith("/"):
            url = HOST + id
        else:
            url = self._abs(id)
        header = {"User-Agent": UA, "Referer": HOST + "/"}

        # 情形A: id 本身就是 m3u8 直链（少数）
        if ".m3u8" in url and "/vod/play/" not in url:
            play_url = self._resolve_master_m3u8(url, HOST + "/")
            return self._pack_player(play_url, header)

        html = self._get(url, referer=HOST + "/", timeout=15)
        if not html:
            return self._pack_player("", header)
        play_url = ""

        # 优先 player_aaaa JSON
        m = re.search(r'var player_aaaa=(\{.*?\})</script>', html, re.S)
        if m:
            txt = m.group(1)
            # url 字段（可能带 \/ 转义）
            um = re.search(r'"url"\s*:\s*"((?:[^"\\]|\\.)*)"', txt)
            if um:
                raw = um.group(1)
                try:
                    play_url = json.loads('"' + raw + '"')
                except Exception:
                    play_url = raw.replace('\\/', '/')
            # encrypt 非0 时 url 可能是加密串，尝试其它字段
            if not play_url or "http" not in play_url:
                for field in ("url_next", "vod_play_url"):
                    fm = re.search(r'"%s"\s*:\s*"((?:[^"\\]|\\.)*)"' % field, txt)
                    if fm:
                        cand = fm.group(1).replace('\\/', '/').replace('\\u002F', '/')
                        if "http" in cand:
                            play_url = cand
                            break
        # 兜底：全文找 m3u8
        if not play_url or "http" not in play_url:
            pm = re.search(r'(https?:\\?/\\?/[^"\' ]+?\.m3u8[^"\' ]*)', html)
            if pm:
                play_url = pm.group(1).replace('\\/', '/')
        if not play_url:
            pm = re.search(r'"url"\s*:\s*"([^"]+\.m3u8[^"]*)"', html)
            if pm:
                play_url = pm.group(1).replace('\\/', '/')

        # 关键：master m3u8 -> 选最高带宽子清单，确保 TVBox 无条件可播
        if play_url:
            play_url = self._resolve_master_m3u8(play_url, HOST + "/")
        return self._pack_player(play_url, header)

    def _url_alive(self, url, header):
        """轻量校验 url 是否返回 m3u8 内容（避免返回404 html 却交给播放器）。"""
        if not url:
            return False
        try:
            h = self._get(url, referer=header.get("Referer", HOST + "/"), timeout=10)
            if h and ("#EXTM3U" in h[:200] or "#EXT-X" in h[:200]):
                return True
            # 网络抖动/超时不轻易判死，交给播放器
            if not h:
                return True
            return False
        except Exception:
            return True

    def _try_alt_source(self, play_page_url, header):
        """播放页主源失效时，尝试该片其它 sid 的线路。"""
        try:
            m = re.search(r'/vod/play/id/(\d+)/sid/(\d+)/nid/(\d+)', play_page_url)
            if not m:
                return ""
            vid, sid, nid = m.group(1), int(m.group(2)), int(m.group(3))
            for alt_sid in (1, 2, 3):
                if alt_sid == sid:
                    continue
                u = HOST + "/index.php/vod/play/id/%s/sid/%d/nid/%d.html" % (vid, alt_sid, nid)
                h = self._get(u, referer=HOST + "/", timeout=10)
                if not h or self._is_verify(h):
                    continue
                mm = re.search(r'var player_aaaa=(\{.*?\})</script>', h, re.S)
                if not mm:
                    continue
                um = re.search(r'"url"\s*:\s*"((?:[^"\\]|\\.)*)"', mm.group(1))
                if not um:
                    continue
                try:
                    cand = json.loads('"' + um.group(1) + '"')
                except Exception:
                    cand = um.group(1).replace('\\/', '/')
                cand = self._resolve_master_m3u8(cand, HOST + "/")
                if self._url_alive(cand, header):
                    self.log("主源失效,切换到sid", alt_sid)
                    return cand
        except Exception:
            pass
        return ""

    def _pack_player(self, play_url, header):
        return {
            "parse": 0,
            "playUrl": "",
            "url": play_url or "",
            "header": json.dumps(header),
        }

    # ---------------- 生命周期 ----------------
    def init(self, extend=""):
        # 预热首页（无验证码），为首页/兜底准备数据
        try:
            self._get_home_html()
        except Exception:
            pass
        return {}

    def destroy(self):
        self._sess = None
        self._home_cache = None
        self._rss_cache = None


# ---------------- 标准库 Session 兜底（真机无 requests 时） ----------------
import http.cookiejar as _cj
import urllib.request as _ur
import urllib.parse as _up


class _StdSession(object):
    def __init__(self):
        self._cj = _cj.CookieJar()
        self._opener = _ur.build_opener(_ur.HTTPCookieProcessor(self._cj))

    def get(self, url, headers=None, timeout=15):
        req = _ur.Request(url, headers=headers or {})
        resp = self._opener.open(req, timeout=timeout)
        data = resp.read()
        class R(object):
            pass
        r = R()
        r.content = data
        r.text = data.decode("utf-8", "ignore")
        return r

    def post(self, url, params=None, headers=None, timeout=12):
        data = _up.urlencode(params or {}).encode("utf-8") if params else b""
        req = _ur.Request(url, data=data, headers=headers or {})
        resp = self._opener.open(req, timeout=timeout)
        data = resp.read()
        class R(object):
            pass
        r = R()
        r.content = data
        r.text = data.decode("utf-8", "ignore")
        return r


if __name__ == "__main__":
    pass
