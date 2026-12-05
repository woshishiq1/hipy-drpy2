# coding=utf-8
"""
瓜子影视 guaziys.net | TVBox Python 爬虫
关键:
  - 代码骨架：try/except 降级、常量集中、正则集中、
    self.fetch/self.log、homeContent 静态秒回、完整生命周期方法。
  - 站点 MacCMS V10 + mizhiady 模板，服务端渲染；HOST = https://guaziys.net
  - 首页/详情/播放页直达无验证码；分类页/搜索页有图形验证码，精简识别 + 首页/RSS 兜底。
  - 播放页 var player_aaaa -> m3u8；master 清单自动选最高码率子清单，保证真机可播。
  - 简介统一加 INTRO_PREFIX（逐字不可改）。
"""
import re
import sys
import json
import time
import urllib.parse
import io as _io

# PIL 可选：真机常无 PIL，此时 _Image=None，验证码走纯标准库 PNG 解码兜底。
# 关键：必须先定义 _Image，否则 _binarize_seg 里 `_Image is not None` 抛 NameError，
# 真机无 tesseract 时验证码永远过不了（分类翻页/筛选全失败）。
try:
    from PIL import Image as _Image
except Exception:
    _Image = None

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
                print("[guazi]", *a)
            except Exception:
                pass

    Spider = _BaseSpider


HOST = "https://guaziys.net"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
DEFAULT_PIC = ""
INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"
PAGE_SIZE = 24
# 网站前端 AJAX 用的 label/list_new 接口：无验证码、支持筛选、真分页，每页固定 12 条。
# 这是 BOSS 老巢——筛选/翻页走它即可彻底绕开 show 路由的图形验证码。
LABEL_PAGE_SIZE = 12

# 与网站导航栏逐项对齐（首页除外）；福利 tid=28 按用户要求剔除。
# 顺序严格照网站：电影 / 电视剧 / 综艺 / 动漫 / 短剧 / ai漫剧。
CLASSES = [
    {"type_id": "1", "type_name": "电影"},
    {"type_id": "2", "type_name": "电视剧"},
    {"type_id": "3", "type_name": "综艺"},
    {"type_id": "4", "type_name": "动漫"},
    {"type_id": "21", "type_name": "短剧"},
    {"type_id": "22", "type_name": "ai漫剧"},
]

# 网站实测精确统计（模块级常量，照豆花常量集中风格；2026-12-04 重新二分复核）：
# tid -> (末页号, 末页片数, 精确总数)。末页不满 24，故不能用 pagecount*24。
# 电影 2305*24+23=55343；电视剧 1362*24+24=32712；综艺 335*24+21=8061；动漫 592*24+13=14221
SITE_STATS = {
    "1": (2306, 23, 55343),
    "2": (1363, 24, 32712),
    "3": (336, 21, 8061),
    "4": (593, 13, 14221),
    # 新增两分类：源码二分实测（2026-12-04）——末页均不满24，必须用零头算
    # 短剧：1806*24+11=43355
    "21": (1807, 11, 43355),
    # ai漫剧：783*24+7=18799
    "22": (784, 7, 18799),
}

# 筛选维度（从网站真实筛选页提取，各分类地区/剧情/语言选项不同；照豆花常量集中）
FILTERS = {
    "1": [{"key":"area","name":"地区","value":[{"n":"全部","v":""},{"n":"大陆","v":"大陆"},{"n":"香港","v":"香港"},{"n":"台湾","v":"台湾"},{"n":"美国","v":"美国"},{"n":"法国","v":"法国"},{"n":"英国","v":"英国"},{"n":"日本","v":"日本"},{"n":"韩国","v":"韩国"},{"n":"德国","v":"德国"},{"n":"泰国","v":"泰国"},{"n":"印度","v":"印度"},{"n":"意大利","v":"意大利"},{"n":"西班牙","v":"西班牙"},{"n":"加拿大","v":"加拿大"},{"n":"其他","v":"其他"}]},{"key":"year","name":"年份","value":[{"n":"全部","v":""},{"n":"2026","v":"2026"},{"n":"2025","v":"2025"},{"n":"2024","v":"2024"},{"n":"2023","v":"2023"},{"n":"2022","v":"2022"},{"n":"2021","v":"2021"},{"n":"2020","v":"2020"},{"n":"2019","v":"2019"},{"n":"2018","v":"2018"},{"n":"2017","v":"2017"},{"n":"2016","v":"2016"},{"n":"2015","v":"2015"},{"n":"2014","v":"2014"},{"n":"2013","v":"2013"},{"n":"2012","v":"2012"},{"n":"2011","v":"2011"},{"n":"2010","v":"2010"}]},{"key":"class","name":"剧情","value":[{"n":"全部","v":""},{"n":"喜剧","v":"喜剧"},{"n":"爱情","v":"爱情"},{"n":"恐怖","v":"恐怖"},{"n":"动作","v":"动作"},{"n":"科幻","v":"科幻"},{"n":"剧情","v":"剧情"},{"n":"战争","v":"战争"},{"n":"警匪","v":"警匪"},{"n":"犯罪","v":"犯罪"},{"n":"动画","v":"动画"},{"n":"奇幻","v":"奇幻"},{"n":"武侠","v":"武侠"},{"n":"冒险","v":"冒险"},{"n":"枪战","v":"枪战"},{"n":"悬疑","v":"悬疑"},{"n":"惊悚","v":"惊悚"},{"n":"经典","v":"经典"},{"n":"青春","v":"青春"},{"n":"文艺","v":"文艺"},{"n":"微电影","v":"微电影"},{"n":"古装","v":"古装"},{"n":"历史","v":"历史"},{"n":"运动","v":"运动"},{"n":"农村","v":"农村"},{"n":"儿童","v":"儿童"},{"n":"网络电影","v":"网络电影"}]},{"key":"lang","name":"语言","value":[{"n":"全部","v":""},{"n":"国语","v":"国语"},{"n":"英语","v":"英语"},{"n":"粤语","v":"粤语"},{"n":"闽南语","v":"闽南语"},{"n":"韩语","v":"韩语"},{"n":"日语","v":"日语"},{"n":"法语","v":"法语"},{"n":"德语","v":"德语"},{"n":"其它","v":"其它"}]},{"key":"by","name":"排序","value":[{"n":"添加时间","v":"time"},{"n":"人气高低","v":""},{"n":"评分高低","v":"score"}]}],
    "2": [{"key":"area","name":"地区","value":[{"n":"全部","v":""},{"n":"内地","v":"内地"},{"n":"韩国","v":"韩国"},{"n":"香港","v":"香港"},{"n":"台湾","v":"台湾"},{"n":"日本","v":"日本"},{"n":"美国","v":"美国"},{"n":"泰国","v":"泰国"},{"n":"英国","v":"英国"},{"n":"新加坡","v":"新加坡"},{"n":"其他","v":"其他"}]},{"key":"year","name":"年份","value":[{"n":"全部","v":""},{"n":"2026","v":"2026"},{"n":"2025","v":"2025"},{"n":"2024","v":"2024"},{"n":"2023","v":"2023"},{"n":"2022","v":"2022"},{"n":"2021","v":"2021"},{"n":"2020","v":"2020"},{"n":"2019","v":"2019"},{"n":"2018","v":"2018"},{"n":"2017","v":"2017"},{"n":"2016","v":"2016"},{"n":"2015","v":"2015"},{"n":"2014","v":"2014"},{"n":"2013","v":"2013"},{"n":"2012","v":"2012"},{"n":"2011","v":"2011"},{"n":"2010","v":"2010"}]},{"key":"class","name":"剧情","value":[{"n":"全部","v":""},{"n":"古装","v":"古装"},{"n":"战争","v":"战争"},{"n":"青春偶像","v":"青春偶像"},{"n":"喜剧","v":"喜剧"},{"n":"家庭","v":"家庭"},{"n":"犯罪","v":"犯罪"},{"n":"动作","v":"动作"},{"n":"奇幻","v":"奇幻"},{"n":"剧情","v":"剧情"},{"n":"历史","v":"历史"},{"n":"经典","v":"经典"},{"n":"乡村","v":"乡村"},{"n":"情景","v":"情景"},{"n":"商战","v":"商战"},{"n":"网剧","v":"网剧"},{"n":"其他","v":"其他"}]},{"key":"lang","name":"语言","value":[{"n":"全部","v":""},{"n":"国语","v":"国语"},{"n":"英语","v":"英语"},{"n":"粤语","v":"粤语"},{"n":"闽南语","v":"闽南语"},{"n":"韩语","v":"韩语"},{"n":"日语","v":"日语"},{"n":"其它","v":"其它"}]},{"key":"by","name":"排序","value":[{"n":"添加时间","v":"time"},{"n":"人气高低","v":""},{"n":"评分高低","v":"score"}]}],
    "3": [{"key":"area","name":"地区","value":[{"n":"全部","v":""},{"n":"内地","v":"内地"},{"n":"港台","v":"港台"},{"n":"日韩","v":"日韩"},{"n":"欧美","v":"欧美"}]},{"key":"year","name":"年份","value":[{"n":"全部","v":""},{"n":"2026","v":"2026"},{"n":"2025","v":"2025"},{"n":"2024","v":"2024"},{"n":"2023","v":"2023"},{"n":"2022","v":"2022"},{"n":"2021","v":"2021"},{"n":"2020","v":"2020"},{"n":"2019","v":"2019"},{"n":"2018","v":"2018"},{"n":"2017","v":"2017"},{"n":"2016","v":"2016"},{"n":"2015","v":"2015"},{"n":"2014","v":"2014"},{"n":"2013","v":"2013"},{"n":"2012","v":"2012"},{"n":"2011","v":"2011"},{"n":"2010","v":"2010"}]},{"key":"class","name":"剧情","value":[{"n":"全部","v":""},{"n":"选秀","v":"选秀"},{"n":"情感","v":"情感"},{"n":"访谈","v":"访谈"},{"n":"播报","v":"播报"},{"n":"旅游","v":"旅游"},{"n":"音乐","v":"音乐"},{"n":"美食","v":"美食"},{"n":"纪实","v":"纪实"},{"n":"曲艺","v":"曲艺"},{"n":"生活","v":"生活"},{"n":"游戏互动","v":"游戏互动"},{"n":"财经","v":"财经"},{"n":"求职","v":"求职"}]},{"key":"lang","name":"语言","value":[{"n":"全部","v":""},{"n":"国语","v":"国语"},{"n":"英语","v":"英语"},{"n":"粤语","v":"粤语"},{"n":"闽南语","v":"闽南语"},{"n":"韩语","v":"韩语"},{"n":"日语","v":"日语"},{"n":"其它","v":"其它"}]},{"key":"by","name":"排序","value":[{"n":"添加时间","v":"time"},{"n":"人气高低","v":""},{"n":"评分高低","v":"score"}]}],
    "4": [{"key":"area","name":"地区","value":[{"n":"全部","v":""},{"n":"国产","v":"国产"},{"n":"日本","v":"日本"},{"n":"欧美","v":"欧美"},{"n":"其他","v":"其他"}]},{"key":"year","name":"年份","value":[{"n":"全部","v":""},{"n":"2026","v":"2026"},{"n":"2025","v":"2025"},{"n":"2024","v":"2024"},{"n":"2023","v":"2023"},{"n":"2022","v":"2022"},{"n":"2021","v":"2021"},{"n":"2020","v":"2020"},{"n":"2019","v":"2019"},{"n":"2018","v":"2018"},{"n":"2017","v":"2017"},{"n":"2016","v":"2016"},{"n":"2015","v":"2015"},{"n":"2014","v":"2014"},{"n":"2013","v":"2013"},{"n":"2012","v":"2012"},{"n":"2011","v":"2011"},{"n":"2010","v":"2010"}]},{"key":"class","name":"剧情","value":[{"n":"全部","v":""},{"n":"情感","v":"情感"},{"n":"科幻","v":"科幻"},{"n":"热血","v":"热血"},{"n":"推理","v":"推理"},{"n":"搞笑","v":"搞笑"},{"n":"冒险","v":"冒险"},{"n":"萝莉","v":"萝莉"},{"n":"校园","v":"校园"},{"n":"动作","v":"动作"},{"n":"机战","v":"机战"},{"n":"运动","v":"运动"},{"n":"战争","v":"战争"},{"n":"少年","v":"少年"},{"n":"少女","v":"少女"},{"n":"社会","v":"社会"},{"n":"原创","v":"原创"},{"n":"亲子","v":"亲子"},{"n":"益智","v":"益智"},{"n":"励志","v":"励志"},{"n":"其他","v":"其他"}]},{"key":"lang","name":"语言","value":[{"n":"全部","v":""},{"n":"国语","v":"国语"},{"n":"英语","v":"英语"},{"n":"粤语","v":"粤语"},{"n":"闽南语","v":"闽南语"},{"n":"韩语","v":"韩语"},{"n":"日语","v":"日语"},{"n":"其它","v":"其它"}]},{"key":"by","name":"排序","value":[{"n":"添加时间","v":"time"},{"n":"人气高低","v":""},{"n":"评分高低","v":"score"}]}],
    # 短剧 / ai漫剧：源码实测无筛选区（show 页无 地区/年份/剧情/语言/排序），置空
    "21": [],
    "22": [],
}

# ===================== 正则（集中定义，照豆花） =====================
_RE_CARD = re.compile(r'<div class="myui-vodbox-content">([\s\S]*?)(?=<div class="myui-vodbox-content">|$)', re.S)
_RE_DETAIL_HREF = re.compile(r'href="(/index\.php/vod/detail/id/(\d+)\.html)"')
_RE_TITLE = re.compile(r'class="title"[^>]*>([^<]+)</div>')
_RE_IMG = re.compile(r'<img[^>]*src="([^"]+)"[^>]*alt=')
_RE_IMG2 = re.compile(r'<img[^>]*src="([^"]+)"')
_RE_TAG = re.compile(r'class="tag[^"]*"[^>]*>([^<]+)</div>')
_RE_PLAYER_AA = re.compile(r'var player_aaaa=(\{.*?\})</script>', re.S)
_RE_VERIFY = re.compile(r'(系统安全验证|请输入验证码|verify_submit)')

# 验证码位图模板库（从本站正确样本提取，14x18 二值位图；真机无需 PIL/tesseract）
_TPL_B64 = {"0":["D/j/AfgDwA4AMADBAgwYMGDBBgwYMEHABwA8Afgf8f8=","D8H8A8AHABgAYAGDBB4AeAHBBwQcEABAAYAOAHwD+D8=","D+B/APgDwA4AODDhwwYMOGHDhg44cAHAD4A/AfwP/f8=","D+H/g/AHwA4AMBCAwgcAeAHgDgQAEADABwA+APwf+H8=","D/H/AfgHwA8AOADhxwYcOGHDhg4YMMHABwA+AfgP8D8=","CABgAIACABgwYMGDBgwQMEDBAwQMEHBDwQAEABAAYAE=","D8H/A/AHgAwAMDCBwg8AeAHgDgQAMAHABwA+Af4f+H8=","D8H8A+AHAAgAIEADgB4AfAHgB4AMCAAgAYAHAD4D/j8=","D/B/AfwHiAggAIACAAgAAAAAgQIGCBggQ4B+B/gf8/8=","D4D+AfAHwA4AMGDBwg8IOAHBDwQ4MODABwA+APgP8D8=","D+H/B/APwBwAcAHAxg8IPAPBDwQ4MEDAAwA+APwH8D8=","D/H/gfwD4A8GOBjAwwcIOGHBhgQwMcHHB4A+AfwP/f8="],"2":["D/B+APgDwA4AOGHDB3g/wf4P8H+CPADwA4AOAHAfx/8=","D/B/AfwD4A8AfGH/h/w/8f8H+D/B/g/4B8AeAHgDwA8=","D+B8AOACAAgQQMECBHh/w/8O8MOADgAgAYA8B/D/x/8=","D+fgDwAcCHBx48OfD/A8APAHw/8P/D74AeAHgA4D+f8=","D4fgDwAcGHBhw4OfD+A8APAfw/8Hzhg4AOADwB+H/v8=","D4H4A8AGABgAQcEHDBwwwf4P8EOADAAwAIAGAPg/5/8=","DgA4AMCD/g/4P+D/A4AIAGABgHwP8H/B/wP8ADAHwB8=","D/n/AfgDwA4IYOGHhjx/w/4P+GfCHgB4AYA+A/B/x/8="],"6":["D/H/AfAHgH4D8EOAAgAAAAAAAcAGADAAAIAOAHgD+D8=","D/3/gfwH4I8HODng4wGIAmGPBjwwecHGD5A/AfwP+P8=","D8H4A9wPDgA4AOABjAJwAMDAAwAMADAAwAADAD4B/h8=","D/3/AfgDwB4A8AeADgAYAEABAwQcEHBAAwAcAPAH4D8=","D8H8AeADAAwAMHCAPgA4AOABBwQcEADgA4AOAH4D/j8="],"4":["D/3/h/wf8H/B/gfwH4B+AbgAwgIICAAAAQAMAHDjx/8=","D/j/g/wP4D+A/APgD4A8MPHAiAAAAAAAAAAEABHwf8M=","D/H+B/gf4H8B/AfgH4A8APEAhAIAAAAAAAAEABh4b+M=","D/P/j/w/4P+D/A/wP4D+A/EPjD4wAAAAA/wf8D8APAE="],"3":["D+B/APgDwg8IPmD+B/h/wf8H/B44cAHADwB+AfgP/f8=","D8B+APADgA44eOP4H+B/gPwD/g/8P+DABwA8A/Af4f8=","D8/4B8IOGBjgQMGDB/z/wP8B/AP/b924cOHDhg4wfAE=","D/h/APgDwA4AMGHjB/AfwH4B+Af8HsDABwA8AfgP8f8=","DwH4A8AOADAAwMMOHCATgH4A/4M8AABAAQAGADgD+B8="],"8":["D+H/AfgHwA8IfCHgB4A+AfAHhh4YcAHADwA+AfgP+P8=","D8f4A8ADBgw4MGDAg4A+AfgDxAAIADgB4AeDAA4A/z8=","D4P8AeADgg4MOCDwA8AeAfAPgDwQcMHDBwwcMHgD+B8="],"9":["D4/4B8AMDAAwAMADAAwAMDEA5AOYAHBBwwcPA/wB/z8=","D4P4B8AOADAAQYEEBAAAAAAAAAICHBB/AfgPgH4D/D8=","D+H/AfADgAwAIMCDAAwAAAAAAAIADBA/gfgPwH4D+D8=","D/B/APgDwA4AMDDBgwQMADABwAeAPwD4BwA8AfAP4P8=","AAAAAAAAHgB4AeAAAAAAAAAA/4P+D/gB4AAAAAAAMAM=","D8/8H8B+APADwY+OHhg8APgB4MfPD+w+APgD4D/B/58=","D4P4A8AHABwAYMCDAgAYAGABwAeAEEDAAwAMAHgD8D8="],"7":["Dh/8D+IDGAxwMcH+B/A/gf4P8H+D/A/gfwP8H/B/8f8=","Dj/4AMADAA/g/4f+H/D/w/4f8P+H/h/w/wf8P/D/x/8=","D/gAAAAAABAA34P+D/g/4P+D+B/gf4H+B/gf4P4H+B8=","D/+/8P4D4A4AIAEADhh/wf8P/D/w/4P8D/A/wP8P/P8=","D/+8APAA/APgPwH8B/A/gf4H8B/A/wP8D/B/gf4P+D8=","D5/+H/IfyH8w+eD/B/A/gf4H8D+B/A/gfwf8H/D/9/8="],"5":["AADAAwAMADABx/8AHAAwYAPA/wOcDDAw5MOTBkwA+Ac=","D/n/B/AfADAB4B+DDgAYACAAgIIOCHgnAPAHADwB8B8=","D/g+APAHwB8AeH/gHwA8IPCDhg/4fMHADwB8AfAP4f8=","D/w/gOADABgD4AOAAgAAAAAABwA8A/B/g4AcAPAP4H8=","CA/gAIAGABh8w/8P/ADwAMABAAf8EPHDhwAcAHAB+Ac=","D5/+D/gDwA4AOADhB4CcAfAH5g/8MEDAAwAcAHgD+B8=","D8BgAYAGABgA4A+CDgAAAAAAA4B8D+A4AMAEABAD4D8=","D/w/APADwD4B+B/gB4AOACDgh4I+H/B4A8AcAPAH4P8="],"1":["AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAHwD8=","D85/CP4H/B/gfwf8H+D/g/4P8H/B8A/AP4D/A/8H/z8="]}
_TPL = None


class Spider(Spider):

    def getName(self):
        return "瓜子影视"

    def init(self, extend=""):
        try:
            self.extend = json.loads(extend) if extend else {}
        except Exception:
            self.extend = {}
        self.site_url = (self.extend.get("site") or HOST).rstrip("/")
        self.headers = {
            "User-Agent": UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9",
            "Referer": self.site_url + "/",
        }
        self.default_pic = DEFAULT_PIC
        self._verify_ok = {}
        self._home_cache = None
        self._cache_time = 0
        self._pagecount_cache = {}
        # 验证码绑定 PHPSESSID：真机基类 fetch 每次新连接、不保持 cookie，
        # 必须手动捕获 Set-Cookie 并在后续每个请求显式带上，否则筛选/翻页永远过不了验证码。
        self._phpsessid = ""
        self.log("init: site=%s" % self.site_url)

    # ---------- 会话 Cookie：跨请求保持 PHPSESSID（真机筛选无影片的根因修复） ----------
    def _hdr(self, headers=None):
        """构造请求头，带上已捕获的 PHPSESSID。"""
        h = dict(self.headers)
        if headers:
            h.update(headers)
        if self._phpsessid:
            h["Cookie"] = "PHPSESSID=" + self._phpsessid
        return h

    def _grab_cookie(self, rsp):
        """从响应头 Set-Cookie 捕获 PHPSESSID，供后续请求复用。"""
        try:
            hd = getattr(rsp, "headers", None)
            sc = None
            if hasattr(hd, "get"):
                sc = hd.get("Set-Cookie") or hd.get("set-cookie")
            if sc:
                m = re.search(r'PHPSESSID=([^;\s,]+)', sc)
                if m:
                    self._phpsessid = m.group(1)
        except Exception:
            pass

    # ---------- 网络：照豆花 _fetch，统一走 self.fetch ----------
    def _call_fetch(self, url, headers=None, timeout=None):
        """兼容真机各版本 base.spider.fetch 的签名差异（筛选空白的根因修复）。
        真机核心实现五花八门，常见三种：
          1) fetch(self, url, headers=None, timeout=None)  —— 标准，带 timeout
          2) fetch(self, url, headers=None)                 —— 不接受 timeout
          3) fetch(self, url)                                —— 只收 url
        原代码一律 self.fetch(url, headers=h, timeout=timeout) 调，遇到 2/3 直接 TypeError，
        被 _fetch 的 try/except 静默吞掉返回空串 —— 真机筛选/翻页/详情全空白，沙箱却正常
        （沙箱 mock 的 fetch 恰好带 timeout 形参，恰好掩盖了它）。
        这里按"全参数 -> 仅 headers -> 仅 url"依次尝试，谁不报 TypeError 用谁，全部兼容。"""
        last = None
        for _try in (
            lambda: self.fetch(url, headers=headers, timeout=timeout),
            lambda: self.fetch(url, headers=headers),
            lambda: self.fetch(url),
        ):
            try:
                return _try()
            except TypeError as _te:
                last = _te
                continue
        raise last if last else Exception("fetch all signatures failed")

    def _fetch(self, url, timeout=30, headers=None):
        try:
            h = self._hdr(headers)
            rsp = self._call_fetch(url, headers=h, timeout=timeout)
            self._grab_cookie(rsp)
            text = ""
            if hasattr(rsp, "text"):
                text = rsp.text or ""
            elif hasattr(rsp, "content"):
                text = rsp.content.decode("utf-8", "ignore")
            else:
                text = str(rsp)
            return text
        except Exception as e:
            self.log("fetch FAIL %s -> %s" % (url, str(e)[:100]))
            return ""

    def _fetch_bytes(self, url, timeout=15, headers=None):
        try:
            h = self._hdr(headers)
            rsp = self._call_fetch(url, headers=h, timeout=timeout)
            self._grab_cookie(rsp)
            if hasattr(rsp, "content"):
                return rsp.content
            if isinstance(rsp, bytes):
                return rsp
            if isinstance(rsp, str):
                return rsp.encode("utf-8", "ignore")
            return b""
        except Exception:
            return b""

    def _verify_post(self, url, params, referer=None, timeout=12):
        """POST 提交验证码：urllib+SSL 优先（显式带 PHPSESSID，真机必经），requests 兜底。"""
        h = self._hdr()  # 关键：带 PHPSESSID，验证码校验与后续抓取同一会话
        h["X-Requested-With"] = "XMLHttpRequest"
        if referer:
            h["Referer"] = referer
        h["Content-Type"] = "application/x-www-form-urlencoded"
        # 1) urllib + SSL 豁免（真机无 requests 也能跑，且显式带 Cookie）
        try:
            import urllib.request as _ur
            import urllib.parse as _up
            import ssl as _ssl
            data = _up.urlencode(params or {}).encode("utf-8")
            req = _ur.Request(url, data=data, headers=h)
            resp = _ur.urlopen(req, timeout=timeout,
                               context=_ssl._create_unverified_context())
            self._grab_cookie(resp)
            body = resp.read()
            return body.decode("utf-8", "ignore")
        except Exception:
            pass
        # 2) requests（可能带独立 session，同样显式带 Cookie）
        try:
            import requests as _rq
            r = _rq.post(url, params=params, headers=h, timeout=timeout, verify=False)
            self._grab_cookie(r)
            return r.text if hasattr(r, "text") else r.read().decode("utf-8", "ignore")
        except Exception:
            return ""

    def _fix_url(self, url):
        if not url:
            return ""
        url = url.strip().replace("&amp;", "&")
        if url.startswith("//"):
            return "https:" + url
        if url.startswith("http"):
            return url
        if url.startswith("/"):
            return self.site_url + url
        return urllib.parse.urljoin(self.site_url + "/", url)

    def _clean(self, s):
        if not s:
            return ""
        s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
        s = re.sub(r"<[^>]+>", "", s)
        s = (s.replace("&nbsp;", " ").replace("\xa0", " ")
              .replace("&amp;", "&").replace("&quot;", '"')
              .replace("&#39;", "'").replace("&lt;", "<").replace("&gt;", ">"))
        return re.sub(r"[ \t\r\f\v]+", " ", s).strip()

    def _is_verify(self, html):
        return bool(html and _RE_VERIFY.search(html))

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

    # ---------- 卡片解析：照豆花 _extract_videos ----------
    def _extract_videos(self, html):
        videos = []
        seen = set()
        if not html:
            return videos
        for blk in _RE_CARD.findall(html):
            m = _RE_DETAIL_HREF.search(blk)
            if not m:
                continue
            vid = m.group(2)
            if vid in seen:
                continue
            seen.add(vid)
            name = ""
            mn = _RE_TITLE.search(blk)
            if mn:
                name = self._clean(mn.group(1))
            pic = ""
            mp = _RE_IMG.search(blk) or _RE_IMG2.search(blk)
            if mp:
                pic = self._fix_url(mp.group(1))
            sub = ""
            ms = _RE_TAG.search(blk)
            if ms:
                sub = self._clean(ms.group(1))
            videos.append({
                "vod_id": vid,
                "vod_name": name or vid,
                "vod_pic": pic or self.default_pic,
                "vod_remarks": sub,
            })
        return videos

    def _page_count(self, html):
        if not html:
            return 1
        pages = re.findall(r'/page/(\d+)\.html', html)
        if pages:
            try:
                return max(int(p) for p in pages)
            except Exception:
                pass
        return 1

    def _exact_total(self, extend, tid, page=1):
        """探测任意筛选条件的精确 (pagecount, total)，带缓存。
        用无验证码的 label 接口（每页12条）。为治"筛选很慢"——里程碑页并发探测：
        一次性并发发多个指数页请求，快速夹逼末页区间，把串行20秒压到几秒；
        并发不可用时自动降级串行。实测总数与 show 完全一致。"""
        key = "%s|%s" % (tid, "|".join("%s=%s" % (k, v) for k, v in sorted((extend or {}).items())))
        if key in self._pagecount_cache:
            return self._pagecount_cache[key]

        def has(n):
            u = self._build_label_url(tid, n, extend)
            h = self._fetch(u, headers={"Referer": self.site_url + "/"})
            return len(self._extract_videos(h)) if h and not self._is_verify(h) else 0

        # 指数扩界：一次性并发探测里程碑页（1轮），找末页区间，请求数少又不慢
        # 上限 8192 页×12≈10万条，覆盖任意分类/筛选；纯排序走 SITE_STATS 无需探测
        milestones = [1, 2, 4, 8, 16, 32, 64, 128, 256, 512, 1024, 2048, 4096, 8192]
        try:
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=8) as ex:
                vals = list(ex.map(has, milestones))
            exres = dict(zip(milestones, vals))
        except Exception:
            exres = {n: has(n) for n in milestones}
        lo, hi = max(1, page), None
        for n in milestones:
            if exres.get(n, 0) > 0:
                lo = n
            else:
                hi = n
                break
        if hi is None:
            hi = lo * 2
        # 二分找最后有数据的页（串行，但区间已夹逼，只需 log2(hi-lo) 次）
        while lo + 1 < hi:
            mid = (lo + hi) // 2
            if has(mid) > 0:
                lo = mid
            else:
                hi = mid
        lastn = has(lo) if lo >= 1 else 0
        # total = (末页-1)*12 + 末页实际条数（label 每页 12 条）
        total = (lo - 1) * LABEL_PAGE_SIZE + lastn
        # pagecount 按客户端 limit=24 折算，保证翻页步调与展示一致
        pagecount = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
        result = (pagecount, max(1, total))
        self._pagecount_cache[key] = result
        return result

    # ---------- 验证码：纯标准库位图识别（真机无需 PIL/tesseract）+ 兜底 ----------
    def _solve_verify(self, vtarget, page_url, try_count=60):
        if self._verify_ok.get(vtarget):
            return True
        self._fetch(page_url)  # 触发分类页，建立 session
        for _ in range(try_count):
            img = self._fetch_bytes(
                self.site_url + "/index.php/verify/index.html?r=" + str(time.time()),
                headers={"Referer": page_url})
            code = self._ocr(img)
            if len(code) != 4 or not code.isdigit():
                continue
            # 用带 XHR 头的 POST 提交（真机走 urllib 兜底也能成功）
            resp = self._verify_post(
                self.site_url + "/index.php/ajax/verify_check",
                params={"type": vtarget, "verify": code}, referer=page_url)
            try:
                if json.loads(resp).get("code") == 1:
                    self._verify_ok[vtarget] = True
                    return True
            except Exception:
                pass
        return False

    def _ocr(self, img_bytes):
        """优先纯标准库位图模板识别（真机可用）；失败再用 tesseract 兜底。"""
        if not img_bytes:
            return ""
        code = self._ocr_pil(img_bytes)
        if len(code) == 4 and code.isdigit():
            return code
        code = re.sub(r'[^0-9]', '', self._ocr_tesseract(img_bytes))
        return code if len(code) == 4 else ""

    def _ocr_tesseract(self, img_bytes):
        try:
            import subprocess, tempfile, os
            fd, path = tempfile.mkstemp(suffix=".png")
            try:
                os.write(fd, img_bytes)
                os.close(fd)
                out = subprocess.check_output(
                    ["tesseract", path, "stdout", "--psm", "7",
                     "-c", "tessedit_char_whitelist=0123456789"],
                    stderr=subprocess.STDOUT, timeout=6)
                return out.decode("utf-8", "ignore").strip()
            finally:
                try:
                    os.unlink(path)
                except Exception:
                    pass
        except Exception:
            return ""

    def _home_html(self):
        if self._home_cache and time.time() - self._cache_time < 300:
            return self._home_cache
        html = self._fetch(self.site_url + "/")
        if html and not self._is_verify(html):
            self._home_cache = html
            self._cache_time = time.time()
        return html or self._home_cache or ""

    # ---------- 首页：homeContent 静态秒回（真机首屏不卡） ----------
    def homeContent(self, filter=False):
        return {"class": CLASSES, "filters": FILTERS}

    def homeVideoContent(self):
        videos = self._extract_videos(self._home_html())
        return {"list": videos}

    # ---------- 分类 ----------
    def _build_label_url(self, tid, page, extend):
        """网站 AJAX 真实使用的无验证码筛选接口：/index.php/label/list_new/type_id/{tid}/...
        实测支持 by/area/class/lang/year 全部筛选 + 真分页，每页 12 条，结果与 show 路由逐条一致。
        注意：必须显式写 by（默认 hits），否则 label 默认按 time 排序，与网站筛选默认不一致。"""
        e = extend or {}
        url = self.site_url + "/index.php/label/list_new/type_id/%s" % tid
        by = e.get("by") or "hits"  # 网站筛选默认按人气(hits)
        url += "/by/%s" % urllib.parse.quote(by)
        # area/class/year/lang 依次拼接（实测该顺序可用；多维叠加站点返回空，由调用方降级单维）
        for k in ("area", "class", "year", "lang"):
            v = e.get(k, "")
            if v:
                url += "/%s/%s" % (k, urllib.parse.quote(str(v)))
        url += "/page/%d.html" % max(1, page)
        return url

    def _build_category_url(self, tid, page, extend, use_type=False):
        # 站点有两套路由：
        #   /vod/type/id/{tid}.html —— SEO 静态页，无验证码，但只有固定 24 条（伪分页）
        #   /vod/show/id/{tid}/page/{N}.html —— 真分页，但必过图形验证码
        # 无筛选首页走 type（真机零验证码必出数据），筛选/翻页走 show。
        if use_type:
            return self.site_url + "/index.php/vod/type/id/%s.html" % tid
        pre = ""
        # 排序在最前：源码 /vod/show/by/{time|score}/id/{tid}.html（hits 是默认，留空）
        by = (extend or {}).get("by", "")
        if by and by != "hits":
            pre += "by/%s/" % urllib.parse.quote(by)
        for k in ("area", "class"):
            v = (extend or {}).get(k, "")
            if v:
                pre += "%s/%s/" % (k, urllib.parse.quote(v))
        url = self.site_url + "/index.php/vod/show/" + pre + "id/%s" % tid
        for k in ("year", "lang"):
            v = (extend or {}).get(k, "")
            if v:
                url += "/%s/%s" % (k, urllib.parse.quote(v))
        if page > 1:
            url += "/page/%d" % page
        return url + ".html"

    def _label_videos(self, tid, page, extend):
        """走无验证码 label 接口取一页（12条）。"""
        u = self._build_label_url(tid, page, extend)
        h = self._fetch(u, headers={"Referer": self.site_url + "/"})
        return self._extract_videos(h) if h and not self._is_verify(h) else []

    def categoryContent(self, tid, pg, filter, extend):
        page = int(pg) if str(pg).isdigit() else 1
        extend = extend or {}
        has_filter = any(v for v in extend.values())
        videos = []
        if has_filter:
            # 筛选：走网站 AJAX 的 label 接口（无验证码，逐条与网站一致）。
            # label 每页 12 条，客户端 limit=24：合并两页凑满 24，翻页步调一致。
            videos = self._label_videos(tid, 2 * page - 1, extend)
            videos += self._label_videos(tid, 2 * page, extend)
            # 网站不支持多维叠加：组合返回空时逐单维降级，确保"选后有影片"。
            if not videos:
                for k, v in extend.items():
                    if not v or v == "hits":
                        continue
                    got = self._label_videos(tid, 2 * page - 1, {k: v})
                    if not got:
                        got = self._label_videos(tid, 1, {k: v})
                    if got:
                        videos = got
                        break
        elif page == 1:
            # 无筛选第 1 页走 type 静态页：真机零验证码、稳定出 24 条。
            url = self._build_category_url(tid, page, {}, use_type=True)
            html = self._fetch(url, headers={"Referer": self.site_url + "/"})
            videos = self._extract_videos(html) if html and not self._is_verify(html) else []
        else:
            # 无筛选翻页：走 label（无验证码），每页 12 条合并成 24。
            videos = self._label_videos(tid, 2 * page - 1, {})
            videos += self._label_videos(tid, 2 * page, {})

        if not videos:
            videos = self._fallback_category(tid, page)
        # 无筛选：网站实测精确统计秒回；带筛选：label 二分探测精确总数（无验证码，缓存）。
        # 关键：排序(by)只改变顺序不改变影片数量——纯 by 筛选直接复用该分类 SITE_STATS，
        # 避免 by=time 下 label 分页异常导致总数翻倍（实测 time 排序二分会虚高）。
        real_filters = {k: v for k, v in extend.items() if k != "by" and v}
        if not real_filters and str(tid) in SITE_STATS:
            # 无实质筛选（空 或 仅排序）：秒回分类总数，无需探测
            pagecount, lastn, total = SITE_STATS[str(tid)]
        elif real_filters:
            pagecount, total = self._exact_total(extend, tid, page)
        else:
            pagecount, total = self._exact_total({}, tid, page)
        return {
            "list": videos, "page": page, "pagecount": max(1, pagecount),
            "limit": PAGE_SIZE, "total": total,
        }

    def _fallback_category(self, tid, page):
        pool = self._extract_videos(self._home_html())
        seen = set()
        uniq = []
        for v in pool:
            if v["vod_id"] in seen:
                continue
            seen.add(v["vod_id"])
            uniq.append(v)
        start = (page - 1) * PAGE_SIZE
        return uniq[start:start + PAGE_SIZE]

    # ---------- 详情：全线路全剧集 ----------
    def detailContent(self, ids):
        if not ids:
            return {"list": []}
        vid = str(ids[0])
        url = self.site_url + "/index.php/vod/detail/id/%s.html" % vid
        html = self._fetch(url, headers={"Referer": self.site_url + "/"})
        if not html or self._is_verify(html):
            return {"list": []}

        def pick(pat, default=""):
            m = re.search(pat, html, re.S)
            return self._clean(m.group(1)) if m else default

        name = pick(r'<h1 class="title"[^>]*>(.*?)</h1>')
        pic = self.default_pic
        pm = re.search(r'class="myui-vodlist__thumb[^"]*"[^>]*>.*?<img[^>]*src="([^"]+)"', html, re.S)
        if pm:
            pic = self._fix_url(pm.group(1))
        # 导演/主演/别名：真实源码 <div class="director"><div class="name">导演:</div>文本</div>
        actor = pick(r'<div class="name">主演:</div>\s*([\s\S]*?)\s*</div>')
        director = pick(r'<div class="name">导演:</div>\s*([\s\S]*?)\s*</div>')
        alias = pick(r'<div class="name">别名:</div>\s*([\s\S]*?)\s*</div>')
        # 简介：真实源码 wrapper_more_text 里的第一个 <div>（完整长文本，meta 是截断版不可用）
        desc = ""
        wm = re.search(r'class="wrapper_more_text"[^>]*>([\s\S]*?)</div>\s*</div>\s*</div>', html, re.S)
        if wm:
            dm = re.search(r'<div>([\s\S]*?)</div>', wm.group(1), re.S)
            desc = self._clean(dm.group(1) if dm else wm.group(1))
        if not desc:
            desc = pick(r'简介[:：]\s*(?:<p>)?\s*(.*?)(?:</p>)?\s*</div>')
        if not desc:
            dm = re.search(r'<meta[^>]*name="description"[^>]*content="([^"]+)"', html)
            if dm:
                desc = self._clean(dm.group(1))
        desc = INTRO_PREFIX + desc

        play_from_list = []
        play_url_list = []
        line_names = re.findall(r'class="swiper-slide-text">([^<]+)</a>', html)
        playlists = re.findall(r'<div id="playlist(\d+)"[^>]*>(.*?)</div>\s*</div>', html, re.S)
        for idx, (sid, block) in enumerate(playlists):
            line_name = line_names[idx] if idx < len(line_names) else ("线路%s" % sid)
            eps = re.findall(
                r'href="(/index\.php/vod/play/id/\d+/sid/\d+/nid/\d+\.html)"[^>]*>([^<]+)</a>', block)
            if not eps:
                eps = re.findall(r'href="([^"]*vod/play[^"]+)"[^>]*>([^<]+)</a>', block)
            if not eps:
                continue
            ep_str = "#".join("%s$%s" % (self._clean(n), self._fix_url(u)) for u, n in eps)
            play_from_list.append(line_name.strip())
            play_url_list.append(ep_str)

        return {"list": [{
            "vod_id": vid,
            "vod_name": name or vid,
            "vod_pic": pic,
            "vod_remarks": pick(r'<a class="tag"[^>]*>([^<]+)</a>'),
            "vod_actor": actor,
            "vod_director": director,
            "vod_content": desc + (("　别名：" + alias) if alias and alias != "未知" else ""),
            "vod_play_from": "$$$".join(play_from_list),
            "vod_play_url": "$$$".join(play_url_list),
        }]}

    # ---------- 搜索 ----------
    # 搜索 BOSS 终结：网站前端搜索真正取数的无验证码接口（与筛选 label 同源）。
    # /index.php/label/list_new/wd/{关键词}.html —— 零验证码、零等待，结果与过验证码后的
    # /vod/search.html 逐条一致（实测前8条 & 数量完全相同）；真机搜索秒出。
    # 注意：wd 接口不分页，固定 10~12 条；第1页走它秒回，翻页(pg>1)才回退搜索页+验证码。
    def _search_label_url(self, key):
        return (self.site_url + "/index.php/label/list_new/wd/"
                + urllib.parse.quote(key) + ".html")

    def searchContent(self, key, quick, pg="1"):
        videos = []
        # 主通道：无验证码 label/wd 接口，首屏秒出（破解"等几十秒"的核心）
        if str(pg) == "1":
            h = self._fetch(self._search_label_url(key),
                            headers={"Referer": self.site_url + "/"})
            if h and not self._is_verify(h):
                videos = self._extract_videos(h)
        # 翻页或无结果：回退原搜索页（过验证码后取数）
        if not videos or str(pg) != "1":
            url = self.site_url + "/index.php/vod/search.html?wd=" + urllib.parse.quote(key)
            if str(pg) != "1":
                url += "&page=" + str(pg)
            html = self._fetch(url, headers={"Referer": self.site_url + "/"})
            if self._is_verify(html):
                if self._solve_verify("search", url):
                    html = self._fetch(url, headers={"Referer": self.site_url + "/"})
            got = self._extract_videos(html) if html and not self._is_verify(html) else []
            if got:
                videos = got
        if not videos:
            # 无验证码首页本地模糊兜底
            for v in self._extract_videos(self._home_html()):
                if key in v.get("vod_name", ""):
                    videos.append(v)
        return {"list": videos}

    def searchContentPage(self, key, quick, pg="1"):
        return self.searchContent(key, quick, pg)

    # ---------- 播放：master 自动选最高码率 ----------
    def _resolve_master_m3u8(self, url, referer=""):
        if not url or ".m3u8" not in url:
            return url
        try:
            txt = ""
            for _ in range(3):
                txt = self._fetch(url, headers={"Referer": referer or (self.site_url + "/")}, timeout=15)
                if txt and ("#EXT-X-STREAM-INF" in txt or "#EXTM3U" in txt):
                    break
            if not txt or "#EXT-X-STREAM-INF" not in txt:
                return url
            best_bw, best_uri = -1, ""
            lines = [l.strip() for l in txt.splitlines() if l.strip()]
            for i, line in enumerate(lines):
                if line.startswith("#EXT-X-STREAM-INF"):
                    bw = re.search(r'BANDWIDTH=(\d+)', line)
                    bw = int(bw.group(1)) if bw else 0
                    uri = lines[i + 1] if i + 1 < len(lines) and not lines[i + 1].startswith("#") else ""
                    if uri and bw > best_bw:
                        best_bw, best_uri = bw, uri
            if best_uri:
                if best_uri.startswith("http"):
                    return best_uri
                if best_uri.startswith("/"):
                    return re.match(r'(https?://[^/]+)', url).group(1) + best_uri
                return url.rsplit("/", 1)[0] + "/" + best_uri
        except Exception as e:
            self.log("master解析异常 %s" % str(e)[:80])
        return url

    def playerContent(self, flag, id, vipFlags):
        header = {"User-Agent": UA, "Referer": self.site_url + "/"}
        if id.startswith("http"):
            url = id
        else:
            url = self._fix_url(id)
        if ".m3u8" in url and "/vod/play/" not in url:
            return self._pack(self._resolve_master_m3u8(url), header)

        html = self._fetch(url, headers={"Referer": self.site_url + "/"})
        play_url = ""
        m = _RE_PLAYER_AA.search(html) if html else None
        if m:
            txt = m.group(1)
            um = re.search(r'"url"\s*:\s*"((?:[^"\\]|\\.)*)"', txt)
            if um:
                raw = um.group(1)
                try:
                    play_url = json.loads('"' + raw + '"')
                except Exception:
                    play_url = raw.replace('\\/', '/')
            if not play_url or "http" not in play_url:
                for field in ("url_next", "vod_play_url"):
                    fm = re.search(r'"%s"\s*:\s*"((?:[^"\\]|\\.)*)"' % field, txt)
                    if fm:
                        cand = fm.group(1).replace('\\/', '/')
                        if "http" in cand:
                            play_url = cand
                            break
        if not play_url or "http" not in play_url:
            pm = re.search(r'(https?:\\?/\\?/[^"\' ]+?\.m3u8[^"\' ]*)', html or "")
            if pm:
                play_url = pm.group(1).replace('\\/', '/')
        if play_url:
            play_url = self._resolve_master_m3u8(play_url, self.site_url + "/")
        return self._pack(play_url, header)

    def _pack(self, play_url, header):
        return {"parse": 0, "playUrl": "", "url": play_url or "", "header": json.dumps(header)}

    def localProxy(self, param):
        try:
            url = param.get("url", "") if isinstance(param, dict) else ""
            if not url:
                return [200, "image/jpeg", b"", ""]
            url = urllib.parse.unquote(url)
            rsp = self._call_fetch(self._fix_url(url), headers={
                "User-Agent": UA, "Referer": self.site_url + "/"}, timeout=15)
            # 兼容真机 fetch 返回 str/bytes/Response 三类
            if hasattr(rsp, "content"):
                content = rsp.content
                hd = getattr(rsp, "headers", None) or {}
                ctype = hd.get("Content-Type", "image/jpeg") if hasattr(hd, "get") else "image/jpeg"
            elif isinstance(rsp, bytes):
                content = rsp
                ctype = "image/jpeg"
            else:
                content = str(rsp).encode("utf-8", "ignore") if rsp else b""
                ctype = "image/jpeg"
            if not str(ctype).startswith("image/"):
                ctype = "image/jpeg"
            return [200, ctype, content, ""]
        except Exception:
            return [200, "image/jpeg", b"", ""]

    def isVideoFormat(self, url):
        return ".m3u8" in url or ".mp4" in url or url.startswith("http")

    def manualVideoCheck(self):
        return False

    def destroy(self):
        self._home_cache = None

    def close(self):
        self.destroy()


if __name__ == "__main__":
    pass
