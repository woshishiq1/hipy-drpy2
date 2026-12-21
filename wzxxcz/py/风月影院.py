# coding=utf-8
"""
风月影院 nbspwww.zhongjie-solar.com | TVBox Python 爬虫 
关键:
  - MacCMS10 + mytheme(qqtv) 自定义路由家族:
      列表页 /stack/id/{tid}.html (36部/页, 徽标 1/N, 筛选=排序+字母, 组合 /stack/by/{by}/id/{tid}/letter/{L}.html)
      排序页 /stack/by/{time|hits|score}/id/{tid}.html ; 字母页 /stack/id/{tid}/letter/{A-Z|0-9}.html
      聚合页 /lane/{tid}.html 与 /lane/{tid}-{page}.html (推荐6部 + 各子类面板12部, 网站翻页第2页起即此形态)
      详情页 /yingshi/z{id}.html ; 播放页 /vodview/z{id}/{sid}/{nid}.html
      搜索页 /scan3/wd/{kw}.html (10部/页) ; 翻页 /scan3/page/{N}/wd/{kw}.html ; 属性筛选 /scan3/{area|year}/{val}(/page/{N}).html
  - 影片数量实时同步: 每页头部导航 <span class="count">N</span> 现读总数, pagecount=ceil(总数/36);
    stack 页另有 <a class="btn btn-warm">1/3073</a> 徽标现读双源校验
  - 播放: var player_aaaa.url 即真 m3u8 直链 (encrypt=0)
  - **CF 520 抗连片加固**: 本站源站动态页大面积间歇 520 (CF 缓存页正常),
    _fetch 必须多次重试(实测成功率约20~30%/次), 这是本站可用性的生命线
  - 简介添加指定前缀
"""
import re
import sys
import json
import time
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
                print("[fengyue]", *a)
            except Exception:
                pass

    Spider = _BaseSpider


HOST = "https://nbspwww.zhongjie-solar.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
DEFAULT_PIC = HOST + "/template/qqtv/statics/img/load.gif"

INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"

# 站点导航五大类 (与网站导航一字不差, 综艺片=网站原名)
CLASSES = [
    {"type_id": "1",  "type_name": "电影"},
    {"type_id": "2",  "type_name": "电视剧"},
    {"type_id": "3",  "type_name": "综艺片"},
    {"type_id": "4",  "type_name": "动漫"},
    {"type_id": "24", "type_name": "短剧"},
]

# 逐分类筛选面板: 逐字抄网站 /stack/id/{tid}.html 筛选区 (2026-12-20 抓包实证)
# 结构 (name, key, [(显示名, 值), ...]); 值由网站自身 href 反解, type=子tid, 其余=URL词
_FILTER_RAW = {
    "1": [
        ("类型", "type", [("全部",""), ("动作片","6"), ("喜剧片","7"), ("爱情片","8"), ("科幻片","9"), ("剧情片","10"), ("战争片","11"), ("动画片","41"), ("记录片","12"), ("恐怖片","39")]),
        ("剧情", "class", [("全部",""), ("喜剧","喜剧"), ("爱情","爱情"), ("恐怖","恐怖"), ("动作","动作"), ("科幻","科幻"), ("剧情","剧情"), ("战争","战争"), ("警匪","警匪"), ("犯罪","犯罪"), ("动画","动画"), ("奇幻","奇幻"), ("武侠","武侠"), ("冒险","冒险"), ("枪战","枪战"), ("悬疑","悬疑"), ("惊悚","惊悚"), ("经典","经典"), ("青春","青春"), ("文艺","文艺"), ("微电影","微电影"), ("古装","古装"), ("历史","历史"), ("运动","运动"), ("农村","农村"), ("儿童","儿童"), ("网络电影","网络电影")]),
        ("地区", "area", [("全部",""), ("大陆","大陆"), ("香港","香港"), ("台湾","台湾"), ("美国","美国"), ("法国","法国"), ("英国","英国"), ("日本","日本"), ("韩国","韩国"), ("德国","德国"), ("泰国","泰国"), ("印度","印度"), ("意大利","意大利"), ("西班牙","西班牙"), ("加拿大","加拿大"), ("其他","其他")]),
        ("年份", "year", [("全部",""), ("2010","2010"), ("2012","2012"), ("2013","2013"), ("2014","2014"), ("2015","2015"), ("2016","2016"), ("2017","2017"), ("2018","2018"), ("2019","2019"), ("2020","2020"), ("2021","2021"), ("2022","2022"), ("2023","2023"), ("2024","2024"), ("2025","2025"), ("2026","2026")]),
        ("语言", "lang", [("全部",""), ("国语","国语"), ("英语","英语"), ("粤语","粤语"), ("闽南语","闽南语"), ("韩语","韩语"), ("日语","日语"), ("法语","法语"), ("德语","德语"), ("其它","其它")]),
        ("字母", "letter", [("全部",""), ("A","A"), ("B","B"), ("C","C"), ("D","D"), ("E","E"), ("F","F"), ("G","G"), ("H","H"), ("I","I"), ("J","J"), ("K","K"), ("L","L"), ("M","M"), ("N","N"), ("O","O"), ("P","P"), ("Q","Q"), ("R","R"), ("S","S"), ("T","T"), ("U","U"), ("V","V"), ("W","W"), ("X","X"), ("Y","Y"), ("Z","Z"), ("0-9","0-9")]),
        ("排序", "by", [("时间","time"), ("人气","hits"), ("评分","score")]),
    ],
    "2": [
        ("类型", "type", [("全部",""), ("国产剧","13"), ("香港剧","14"), ("韩国剧","15"), ("欧美剧","16"), ("台湾剧","22"), ("日本剧","21"), ("泰国剧","20"), ("海外剧","23")]),
        ("剧情", "class", [("全部",""), ("古装","古装"), ("战争","战争"), ("青春偶像","青春偶像"), ("喜剧","喜剧"), ("家庭","家庭"), ("犯罪","犯罪"), ("动作","动作"), ("奇幻","奇幻"), ("剧情","剧情"), ("历史","历史"), ("经典","经典"), ("乡村","乡村"), ("情景","情景"), ("商战","商战"), ("网剧","网剧"), ("其他","其他")]),
        ("地区", "area", [("全部",""), ("内地","内地"), ("韩国","韩国"), ("香港","香港"), ("台湾","台湾"), ("日本","日本"), ("美国","美国"), ("泰国","泰国"), ("英国","英国"), ("新加坡","新加坡"), ("其他","其他")]),
        ("年份", "year", [("全部",""), ("2018","2018"), ("2017","2017"), ("2016","2016"), ("2015","2015"), ("2014","2014"), ("2013","2013"), ("2012","2012"), ("2011","2011"), ("2010","2010"), ("2019","2019"), ("2020","2020"), ("2021","2021"), ("2022","2022"), ("2023","2023"), ("2024","2024"), ("2025","2025"), ("2026","2026")]),
        ("语言", "lang", [("全部",""), ("国语","国语"), ("英语","英语"), ("粤语","粤语"), ("闽南语","闽南语"), ("韩语","韩语"), ("日语","日语"), ("其它","其它")]),
        ("字母", "letter", [("全部",""), ("A","A"), ("B","B"), ("C","C"), ("D","D"), ("E","E"), ("F","F"), ("G","G"), ("H","H"), ("I","I"), ("J","J"), ("K","K"), ("L","L"), ("M","M"), ("N","N"), ("O","O"), ("P","P"), ("Q","Q"), ("R","R"), ("S","S"), ("T","T"), ("U","U"), ("V","V"), ("W","W"), ("X","X"), ("Y","Y"), ("Z","Z"), ("0-9","0-9")]),
        ("排序", "by", [("时间","time"), ("人气","hits"), ("评分","score")]),
    ],
    "3": [
        ("类型", "type", [("全部",""), ("大陆综艺","25"), ("日韩综艺","26"), ("港台综艺","27"), ("欧美综艺","28")]),
        ("剧情", "class", [("全部",""), ("选秀","选秀"), ("情感","情感"), ("访谈","访谈"), ("播报","播报"), ("旅游","旅游"), ("音乐","音乐"), ("美食","美食"), ("纪实","纪实"), ("曲艺","曲艺"), ("生活","生活"), ("游戏互动","游戏互动"), ("财经","财经"), ("求职","求职")]),
        ("地区", "area", [("全部",""), ("内地","内地"), ("港台","港台"), ("日韩","日韩"), ("欧美","欧美")]),
        ("年份", "year", [("全部",""), ("2018","2018"), ("2017","2017"), ("2016","2016"), ("2015","2015"), ("2014","2014"), ("2013","2013"), ("2012","2012"), ("2011","2011"), ("2010","2010"), ("2009","2009"), ("2008","2008"), ("2007","2007"), ("2006","2006"), ("2005","2005"), ("2004","2004")]),
        ("语言", "lang", [("全部",""), ("国语","国语"), ("英语","英语"), ("粤语","粤语"), ("闽南语","闽南语"), ("韩语","韩语"), ("日语","日语"), ("其它","其它")]),
        ("字母", "letter", [("全部",""), ("A","A"), ("B","B"), ("C","C"), ("D","D"), ("E","E"), ("F","F"), ("G","G"), ("H","H"), ("I","I"), ("J","J"), ("K","K"), ("L","L"), ("M","M"), ("N","N"), ("O","O"), ("P","P"), ("Q","Q"), ("R","R"), ("S","S"), ("T","T"), ("U","U"), ("V","V"), ("W","W"), ("X","X"), ("Y","Y"), ("Z","Z"), ("0-9","0-9")]),
        ("排序", "by", [("时间","time"), ("人气","hits"), ("评分","score")]),
    ],
    "4": [
        ("类型", "type", [("全部",""), ("国产动漫","29"), ("日本动漫","30"), ("港台动漫","42"), ("欧美动漫","31"), ("海外动漫","43")]),
        ("剧情", "class", [("全部",""), ("情感","情感"), ("科幻","科幻"), ("热血","热血"), ("推理","推理"), ("搞笑","搞笑"), ("冒险","冒险"), ("萝莉","萝莉"), ("校园","校园"), ("动作","动作"), ("机战","机战"), ("运动","运动"), ("战争","战争"), ("少年","少年"), ("少女","少女"), ("社会","社会"), ("原创","原创"), ("亲子","亲子"), ("益智","益智"), ("励志","励志"), ("其他","其他")]),
        ("地区", "area", [("全部",""), ("国产","国产"), ("日本","日本"), ("欧美","欧美"), ("其他","其他")]),
        ("年份", "year", [("全部",""), ("2018","2018"), ("2017","2017"), ("2016","2016"), ("2015","2015"), ("2014","2014"), ("2013","2013"), ("2012","2012"), ("2011","2011"), ("2010","2010"), ("2009","2009"), ("2008","2008"), ("2007","2007"), ("2006","2006"), ("2005","2005"), ("2004","2004")]),
        ("语言", "lang", [("全部",""), ("国语","国语"), ("英语","英语"), ("粤语","粤语"), ("闽南语","闽南语"), ("韩语","韩语"), ("日语","日语"), ("其它","其它")]),
        ("字母", "letter", [("全部",""), ("A","A"), ("B","B"), ("C","C"), ("D","D"), ("E","E"), ("F","F"), ("G","G"), ("H","H"), ("I","I"), ("J","J"), ("K","K"), ("L","L"), ("M","M"), ("N","N"), ("O","O"), ("P","P"), ("Q","Q"), ("R","R"), ("S","S"), ("T","T"), ("U","U"), ("V","V"), ("W","W"), ("X","X"), ("Y","Y"), ("Z","Z"), ("0-9","0-9")]),
        ("排序", "by", [("时间","time"), ("人气","hits"), ("评分","score")]),
    ],
    "24": [
        ("类型", "type", [("全部",""), ("短剧大全","40"), ("AI漫剧","44")]),
        ("字母", "letter", [("全部",""), ("A","A"), ("B","B"), ("C","C"), ("D","D"), ("E","E"), ("F","F"), ("G","G"), ("H","H"), ("I","I"), ("J","J"), ("K","K"), ("L","L"), ("M","M"), ("N","N"), ("O","O"), ("P","P"), ("Q","Q"), ("R","R"), ("S","S"), ("T","T"), ("U","U"), ("V","V"), ("W","W"), ("X","X"), ("Y","Y"), ("Z","Z"), ("0-9","0-9")]),
        ("排序", "by", [("时间","time"), ("人气","hits"), ("评分","score")]),
    ],
}
# 输出给 TVBox 的筛选面板必须是 dict: {"key","name","value"}
# (与真机盖章成功的 yiqiys.py 完全一致; 用 tuple 会被壳子解析失败 -> 首页全空)
FILTERS = {tid: [{"key": k, "name": n,
                  "value": [{"n": a, "v": b} for a, b in vals]}
                 for n, k, vals in dims]
           for tid, dims in _FILTER_RAW.items()}

# 子tid -> 所属一级分类 (防串类: 类型筛选值必须在当前分类子tid白名单内)
_SUB2PARENT = {}
for _pid, _dims in _FILTER_RAW.items():
    for _n, _k, _vals in _dims:
        if _k == "type":
            for _nm, _v in _vals:
                if _v:
                    _SUB2PARENT[_v] = _pid
for _c in CLASSES:
    _SUB2PARENT.setdefault(_c["type_id"], _c["type_id"])

# 维度 key 集合
_DIM_KEYS = ("type", "class", "area", "year", "lang", "letter", "by")
_SORT_CN = {"时间": "time", "最新": "time", "按更新": "time", "time": "time",
            "人气": "hits", "热门": "hits", "hits": "hits",
            "评分": "score", "score": "score"}


# ===================== 正则 =====================
# 列表卡片: thumb 链接 + 标题 + 海报 + 评分 + 副标题
_RE_CARD = re.compile(
    r'<a class="iqy-vodlist__thumb[^"]*" href="(/yingshi/z\d+)\.html" '
    r'title="([^"]*)"[\s\S]{0,300}?data-original="([^"]+)"'
    r'[\s\S]{0,300}?pic-tag pic-tag-top[^>]*>([\d.]+)分'
    r'[\s\S]{0,300}?pic-text text-right">([^<]+)</span>',
    re.I)

# 卡片轻量版 (无评分时兜底)
_RE_CARD_LITE = re.compile(
    r'<a class="iqy-vodlist__thumb[^"]*" href="(/yingshi/z\d+)\.html" '
    r'title="([^"]*)"[\s\S]{0,300}?data-original="([^"]+)"'
    r'[\s\S]{0,600}?pic-text text-right">([^<]+)</span>',
    re.I)

# 面板块 (标题 + 列表)
_RE_PANEL = re.compile(
    r'<h3 class="title">([^<]+)</h3>[\s\S]{0,500}?<ul class="iqy-vodlist'
    r'[\s\S]{0,100000}?</ul>', re.I)

# 导航实时计数: <a href="/lane/{tid}.html"> ... <span class="count">N</span>
# (在 _live_total 中按 tid 现拼正则)

# stack 徽标: <a class="btn btn-warm">1/3073</a>
_RE_BADGE = re.compile(
    r'<a class="btn btn-warm"[^>]*>\s*\d+/(\d+)\s*</a>', re.I)

# 详情页
_RE_TITLE = re.compile(r'<h1 class="title">([\s\S]*?)</h1>', re.I)
_RE_DETAIL_PIC = re.compile(
    r'class="iqy-content__thumb"[\s\S]{0,600}?data-original="([^"]+)"', re.I)
_RE_DETAIL_REMARK = re.compile(
    r'class="iqy-content__thumb"[\s\S]{0,600}?pic-text text-right">([^<]+)</span>',
    re.I)
_RE_VTYPE = re.compile(
    r'分类：</span><a href="/lane/\d+\.html">([^<]+)</a>', re.I)
_RE_AREA = re.compile(r'地区：</span><a[^>]*>([^<]+)</a>', re.I)
_RE_YEAR = re.compile(r'年份：</span><a[^>]*>([^<]+)</a>', re.I)
# 演员/导演位可能是纯文本, 也可能是 <a> 标签列表; 一律取到 </p> 再统一清洗。
# 旧写法 [^<]* 遇到 <a> 就断, 会落空并误命中后面"猜你喜欢"里的同名 label (串演员根因)。
_RE_ACTOR = re.compile(r'主演：</span>([\s\S]{1,300}?)</p>', re.I)
_RE_DIRECTOR = re.compile(r'导演：</span>([\s\S]{1,200}?)</p>', re.I)
_RE_SCORE = re.compile(r'class="branch">([\d.]+)</span>', re.I)
_RE_UPDATE = re.compile(r'class="text-red">([^<]+)</span>', re.I)
# 简介: sketch 优先, 隐藏 data 段兜底
_RE_INTRO = re.compile(
    r'<span class="sketch content">([\s\S]*?)</span>', re.I)
_RE_INTRO_DATA = re.compile(
    r'<span class="data" style="display: none;"><p>([\s\S]*?)</p></span>',
    re.I)
_RE_META_DESC = re.compile(
    r'<meta[^>]*name=["\']description["\'][^>]*content=["\']([^"\']*)["\']',
    re.I)

# 详情页线路 tabs (换线路 dropdown DOM 原序): <a href="#playlist2" data-toggle="tab">线路3</a>
_RE_TABS = re.compile(
    r'<a href="#playlist(\d+)"[^>]*data-toggle="tab">([^<]+)</a>', re.I)
# 剧集: <a class="btn btn-default" href="/vodview/z{id}/{sid}/{nid}.html">第01集</a> (a 标签可带 class 等属性)
_RE_EP = re.compile(r'<a[^>]*href="(/vodview/[^"]+)"[^>]*>([^<]+)</a>', re.I)

# 播放页 player_aaaa
_RE_PLAYER = re.compile(
    r'var\s+player_aaaa\s*=\s*(\{.*?\})\s*</script>', re.S | re.I)

# 搜索/scan 分页徽标 (btn-warm 带 1/N)
_RE_SCAN_BADGE = re.compile(r'(\d+/(\d+))</a>', re.I)


class Spider(Spider):

    def getName(self):
        return "风月影院"

    def init(self, extend=""):
        try:
            self.extend = json.loads(extend) if extend else {}
        except Exception:
            self.extend = {}
        self.site_url = (self.extend.get("site") or HOST).rstrip("/")
        self.headers = {
            "User-Agent": UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            "Cache-Control": "no-cache",
            "Pragma": "no-cache",
            "Referer": self.site_url + "/",
            "Upgrade-Insecure-Requests": "1",
        }
        self.default_pic = DEFAULT_PIC
        self._play_cache = {}
        self._stats_cache = {}   # tid -> (pagecount, total) 页1徽标现读缓存
        self.log("init: site=%s | VER=20251220h (出口统一规范化去重网关 + 修LITE解包雷)" % self.site_url)

    # -------- 真机 fetch 签名兼容层 (与盖章成功的 yiqiys.py 一致) --------
    # 不同壳子的 Spider.fetch 签名可能是 (url,headers,timeout)/(url,headers)/(url),
    # 直接写死三参数会 TypeError -> 每次重试都失败 -> 全站"什么都没有"。
    def _call_fetch(self, url, headers=None, timeout=None):
        tries = []
        if headers is not None and timeout is not None:
            tries.append(lambda: self.fetch(url, headers=headers, timeout=timeout))
        if headers is not None:
            tries.append(lambda: self.fetch(url, headers=headers))
        tries.append(lambda: self.fetch(url))
        last = ""
        for fn in tries:
            try:
                rsp = fn()
                if rsp is None:
                    continue
                if hasattr(rsp, "text"):
                    return rsp.text or ""
                if hasattr(rsp, "content"):
                    return rsp.content.decode("utf-8", "ignore")
                return str(rsp) if not isinstance(rsp, bytes) else rsp.decode("utf-8", "ignore")
            except TypeError:
                continue
            except Exception as e:
                last = str(e)
        if last:
            self.log("fetch fail %s -> %s" % (url[:90], last))
        return ""

    # -------- CF 520 抗连片: 重试是本站生命线 --------
    def _fetch(self, url, timeout=18, headers=None, retries=10):
        h = dict(self.headers)
        if headers:
            h.update(headers)
        last = ""
        for i in range(retries):
            try:
                text = self._call_fetch(url, headers=h, timeout=timeout)
                # 只识别明确的 Cloudflare 错误页; 不再因页面偏短误判
                # (筛选结果少的分类页面本来就可能较短, 旧判据会把它当错误丢掉)
                low = text[:2000].lower()
                is_err = (len(text) < 500 or
                          "error code: 520" in low or "error code: 522" in low or
                          "error code: 524" in low or
                          "web server is returning an unknown error" in low or
                          "attestation failed" in low)
                if not is_err:
                    return text
                last = text
                self.log("  第%d次响应异常(len=%d), 重试: %s" %
                         (i + 1, len(text), url[:80]))
            except Exception as e:
                last = ""
                self.log("  第%d次请求FAIL: %s" % (i + 1, e))
            if i < retries - 1:
                try:
                    time.sleep(0.5)
                except Exception:
                    pass
        self.log("  重试耗尽, 放弃: %s" % url[:80])
        return last

    def _fix_url(self, url):
        if not url:
            return ""
        url = url.strip()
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
        s = re.sub(r"[ \t\r\f\v]+", " ", s)
        s = re.sub(r"\n{2,}", "\n", s)
        return s.strip()

    # ===================== 出口统一去重网关 (新战术) =====================
    # 旧战术: 在 _card_list 里用"精确标题"seen_name 去重。
    # 漏洞: "云初令"/"云初令 "(带NBSP)/"云\u200b初令"(零宽)/全角"雲初令" 都绕得过;
    #       且 LITE 正则解包崩溃时去重整段失效 -> 真机清缓存重启仍重复。
    # 新战术: 不依赖任何单个正则, 在 home/category/search 三个出口统一按
    #        (数字ID 或 规范化标题+备注) 去重一次, 一锤定音。
    def _norm_key(self, s):
        """规范化: 全角->半角, 去零宽/空白/标点, 小写。用于抗同名异写。"""
        if not s:
            return ""
        s = str(s)
        # 全角 ASCII -> 半角, 全角空格 -> 普通空格
        s = "".join(chr(ord(c) - 0xFEE0) if 0xFF01 <= ord(c) <= 0xFF5E else c
                    for c in s)
        s = s.replace("\u3000", " ").replace("\xa0", " ")
        # 去零宽/格式控制符 (U+200B..U+200F / U+FEFF / U+2028/2029)
        s = re.sub(r"[\u200b-\u200f\u2028\u2029\ufeff]", "", s)
        # 去所有空白与常见标点, 英文小写
        s = re.sub(r"[\s\-\.,·、：:！!？?（）()「」『』《》〈〉\[\]【】\"'‘’“”_/\\|]+", "", s)
        return s.lower()

    def _vid_key(self, v):
        """从 vod_id 抓稳定数字 ID (z10639968 -> '10639968')。"""
        try:
            m = re.search(r"[zZ](\d+)", str(v.get("vod_id", "")))
            return m.group(1) if m else ""
        except Exception:
            return ""

    def _dedupe(self, videos):
        """出口去重: 以规范化标题为主键(抗同名异写/零宽/全角), ID为辅助。
        用户铁律: 网站只有一部"云初令", 我们就只能出一个。
        标题相同的不同写法(含空格/零宽/繁简同名)一律压成第一个。保序稳态。"""
        out = []
        seen_name = set()
        seen_id = set()
        for v in videos:
            if not isinstance(v, dict):
                continue
            name = self._norm_key(v.get("vod_name", ""))
            vid = self._vid_key(v)
            # 主键: 规范化标题; 辅键: 数字ID (防止空标题时同名不同ID漏网)
            if name:
                if name in seen_name:
                    continue
                seen_name.add(name)
            elif vid:
                if vid in seen_id:
                    continue
                seen_id.add(vid)
            else:
                continue
            out.append(v)
        return out

    # -------- 卡片/面板提取 --------
    def _card_list(self, html):
        videos = []
        seen = set()       # 按 ID 去重
        seen_name = set()  # 按规范化标题去重
        # 注意: _RE_CARD 有5组, _RE_CARD_LITE 只有4组(无score)。
        # 旧代码对两者统一用5变量解包 -> LITE一旦命中就 ValueError 崩整段。
        # 这里分别解包, 兜底路径不再埋雷。
        def add(href, alt, pic, remark):
            if href in seen:
                return
            nm = self._clean(alt)[:100]
            nk = self._norm_key(nm)
            if nk and nk in seen_name:
                return
            seen.add(href)
            if nk:
                seen_name.add(nk)
            videos.append({
                "vod_id":      href,
                "vod_name":    nm,
                "vod_pic":     self._fix_url(pic) or self.default_pic,
                "vod_remarks": self._clean(remark)[:40],
            })

        for href, alt, pic, _score, remark in _RE_CARD.findall(html):
            add(href, alt, pic, remark)
        if videos:
            return self._dedupe(videos)
        # 兜底: LITE 无评分位, 4组解包
        for href, alt, pic, remark in _RE_CARD_LITE.findall(html):
            add(href, alt, pic, remark)
        return self._dedupe(videos)

    def _panels(self, html):
        """按 h3 标题切面板: 返回 [(标题, 面板html)]"""
        out = []
        for m in _RE_PANEL.finditer(html):
            out.append((m.group(1).strip(), m.group(0)))
        return out

    def _extract_stack(self, html):
        """stack 列表页: 跳过'推荐'面板, 取其余面板中卡片数最多的列表区 (36部)"""
        best = ""
        for title, seg in self._panels(html):
            if "推荐" in title:
                continue
            n = len(re.findall(r'class="iqy-vodlist__thumb', seg))
            if n > len(re.findall(r'class="iqy-vodlist__thumb', best)):
                best = seg
        if best:
            return self._card_list(best)
        return self._card_list(html)

    def _extract_lane(self, html):
        """lane 列表页 (网站第2页起形态): 跳过'推荐'面板, 只取卡片最多的主列表面板。
        绝不合并多个子类面板——否则父分类页会把各子类卡片混进来(串类根源)。"""
        best = ""
        best_n = 0
        for title, seg in self._panels(html):
            if "推荐" in title:
                continue
            n = len(re.findall(r'class="iqy-vodlist__thumb', seg))
            if n > best_n:
                best_n, best = n, seg
        return self._card_list(best) if best else self._card_list(html)

    def _extract_home(self, html):
        """首页: 全部卡片去重"""
        videos = []
        seen = set()
        for v in self._card_list(html):
            if v["vod_id"] in seen:
                continue
            seen.add(v["vod_id"])
            videos.append(v)
        return videos

    # -------- 数量实时同步 --------
    def _live_total(self, html, tid):
        """每页头部导航的 <span class="count">N</span> 即该分类实时总数"""
        m = re.search(
            r'href="/lane/%s\.html"[\s\S]{0,300}?class="count">(\d+)</span>'
            % re.escape(str(tid)), html)
        if m:
            try:
                return int(m.group(1))
            except Exception:
                pass
        return None

    def _page_info(self, html, tid):
        """双源: 优先 stack 徽标 1/N, 否则 ceil(实时总数/36)"""
        pagecount = None
        m = _RE_BADGE.search(html)
        if m:
            try:
                pagecount = max(1, int(m.group(1)))
            except Exception:
                pagecount = None
        total = self._live_total(html, tid)
        if pagecount is None and total:
            pagecount = (total + 35) // 36
        if pagecount is None:
            pagecount = 1
        if total is None:
            total = pagecount * 36
        # 页1时缓存 (lane 第2页起无徽标, 用缓存/实时导航数兜底)
        self._stats_cache[str(tid)] = (pagecount, total)
        return pagecount, total

    def _norm_filter(self, kind, val, tid=None):
        """筛选值清洗: 值必须命中本分类面板白名单才生效 (防串类/脏值)。

        TVBox 壳子可能回传显示名(如"国产剧")或值(如"13"), 两者都接受;
        但任何值必须属于 tid 对应分类的该维度面板, 否则一律丢弃回落空。
        """
        if val in (None, "", "全部", -1, "-1"):
            return ""
        val = str(val).strip()
        if not val:
            return ""
        # 排序别名: 壳子可能回传"热门/最新/时间"等显示名, 实际 key 是 by
        if kind in ("by", "sort"):
            if val in _SORT_CN:
                return _SORT_CN[val]

        # 找到 tid 分类的该维度面板
        dims = FILTERS.get(str(tid), [])
        opts = []
        for d in dims:
            if d.get("key") == kind:
                opts = d.get("value", [])
                break
        if not opts:
            return ""
        for o in opts:  # o = {"n":显示名, "v":值}
            if val == o["n"] or val == o["v"]:
                return o["v"]
        return ""

    def _parent_of(self, tid):
        return _SUB2PARENT.get(str(tid), str(tid))

    def _build_stack_url(self, tid, by="", cls="", area="", year="", lang="", letter=""):
        """mytheme stack 路由: by/class/area 在 id 前, year/lang/letter 在 id 后。
        段序源自网站筛选面板 href 实证 + 组合链接 /stack/by/{b}/id/{t}/letter/{L}.html。
        """
        u = self.site_url + "/stack"
        if by:
            u += "/by/" + by
        if cls:
            u += "/class/" + urllib.parse.quote(cls)
        if area:
            u += "/area/" + urllib.parse.quote(area)
        u += "/id/" + str(tid)
        if year:
            u += "/year/" + year
        if lang:
            u += "/lang/" + urllib.parse.quote(lang)
        if letter:
            u += "/letter/" + urllib.parse.quote(letter)
        return u + ".html"

    def _build_stack_url2(self, tid, by="", letter=""):
        """兼容旧调用: 仅排序+字母"""
        return self._build_stack_url(tid, by=by, letter=letter)

    def _build_lane_url(self, tid, page):
        return "%s/lane/%s-%d.html" % (self.site_url, tid, page)

    def _build_search_url(self, wd, page=1):
        q = urllib.parse.quote(str(wd))
        if page <= 1:
            return "%s/scan3/wd/%s.html" % (self.site_url, q)
        return "%s/scan3/page/%d/wd/%s.html" % (self.site_url, page, q)

    # ===================== 对外接口 =====================
    def homeContent(self, filter=False):
        # 只返回分类+筛选。首页列表由 homeVideoContent 单独提供。
        # 曾经在这里也塞 list, 结果同时支持两个接口的壳子把影片显示两遍(云初令重复根因)。
        return {"class": CLASSES, "filters": FILTERS}

    def homeVideoContent(self):
        html = self._fetch(self.site_url + "/")
        videos = self._dedupe(self._extract_home(html))
        return {"list": videos[:40]}

    # 兼容: 老壳子只传 sort_field/letter; 新壳子传 type/class/area/year/lang/letter/by
    def _read_extend(self, tid, extend):
        """返回清洗后的六维值 dict; 全部按本分类面板白名单校验 (防串类核心)。"""
        parent = self._parent_of(tid)
        def g(*keys):
            for k in keys:
                if k in extend and extend[k] not in (None, ""):
                    return extend[k]
            return ""
        raw = {
            "type":   g("type", "category", "cat"),
            "class":  g("class", "plot", "剧情"),
            "area":   g("area", "region", "地区"),
            "year":   g("year", "年份"),
            "lang":   g("lang", "language", "语言"),
            "letter": g("letter", "初始", "字母"),
            "by":     g("by", "sort_field", "sort", "排序"),
        }
        out = {}
        for k, v in raw.items():
            out[k] = self._norm_filter(k, v, parent)
        # type 切子tid: 值必须是本分类的子tid白名单
        if out["type"] and out["type"] not in _SUB2PARENT:
            out["type"] = ""
        if out["type"] and _SUB2PARENT.get(out["type"]) != parent:
            out["type"] = ""  # 串类值丢弃
        return out

    def categoryContent(self, tid, pg, filter, extend):
        page = int(pg) if pg else 1
        if isinstance(extend, str):
            try:
                extend = json.loads(extend)
            except Exception:
                extend = {}
        if not extend:
            extend = {}

        f = self._read_extend(tid, extend)
        # 类型 -> 切子tid (网站把子分类也做成 /stack/id/{子tid}.html)
        url_tid = f["type"] or str(tid)
        by, cls, area = f["by"], f["class"], f["area"]
        year, lang, letter = f["year"], f["lang"], f["letter"]
        has_filter = any((cls, area, year, lang, letter))

        self.log("category tid=%s pg=%s f=%s url_tid=%s" %
                 (tid, page, f, url_tid))

        # 第1页(含筛选): stack 列表页, 徽标实时可读, 与网站逐项对应
        # 第2页起: 网站翻页形态是 lane 聚合页; 筛选态则保持 stack 分类纯净不带跨类面板
        videos = []
        html = ""
        if page <= 1:
            url = self._build_stack_url(url_tid, by, cls, area, year, lang, letter)
            self.log("  stack: %s" % url)
            html = self._fetch(url)
            videos = self._extract_stack(html)
            # 组合叠加若空(网站不支持多维叠加, 陷阱55): 逐个单维重试
            if not videos and sum(1 for x in (cls, area, year, lang, letter) if x) > 1:
                for k, v in (("class", cls), ("area", area), ("year", year),
                             ("lang", lang), ("letter", letter)):
                    if not v:
                        continue
                    one = self._build_stack_url(url_tid, by=by, **{k: v})
                    self.log("  组合降级单维: %s" % one)
                    h2 = self._fetch(one, retries=4)
                    vids2 = self._extract_stack(h2)
                    if vids2:
                        videos, html = vids2, h2
                        break
        if not videos:
            # 无筛选第1页兜底 lane 聚合页 (CF 缓存命中率高)
            if page <= 1:
                for u in (self._build_lane_url(url_tid, page),
                          self.site_url + "/lane/" + str(url_tid) + ".html"):
                    h2 = self._fetch(u, retries=3)
                    vids2 = self._extract_lane(h2)
                    if vids2:
                        videos, html = vids2, h2
                        break
            else:
                url = self._build_lane_url(url_tid, page)
                self.log("  lane p%d: %s" % (page, url))
                html = self._fetch(url)
                videos = self._extract_lane(html)

        self.log("  HTML 长度: %d, 卡片: %d" % (len(html), len(videos)))
        pagecount, total = self._page_info(html, url_tid)
        if page > 1 and len(videos) == 0:
            pagecount, total = self._stats_cache.get(str(url_tid), (page, page * 36))
        videos = self._dedupe(videos)
        self.log("  最终(去重后): %d 条, 页 %d/%d, 总数 %s" %
                 (len(videos), page, pagecount, total))
        return {"list": videos, "page": page, "pagecount": pagecount,
                "limit": 36, "total": total}

    def searchContent(self, key, quick, pg="1"):
        page = int(pg) if pg else 1
        url = self._build_search_url(key, page)
        self.log("search: %s" % url)
        html = self._fetch(url)
        self.log("  HTML 长度: %d" % len(html))
        videos = self._dedupe(self._card_list(html))
        pagecount = 1
        m = _RE_SCAN_BADGE.search(html)
        if m:
            try:
                pagecount = max(1, int(m.group(2)))
            except Exception:
                pagecount = 1
        self.log("  搜索: %d 条, 页 %d/%d" % (len(videos), page, pagecount))
        return {
            "list": videos, "page": page, "pagecount": pagecount,
            "limit": 10, "total": 999,
        }

    def searchContentPage(self, key, quick, pg="1"):
        return self.searchContent(key, quick, pg)

    def detailContent(self, ids):
        if not ids:
            return {"list": []}
        vod_id = str(ids[0])
        url = vod_id if vod_id.startswith("http") else self._fix_url(vod_id)
        self.log("detail: %s" % url)

        html = self._fetch(url)
        self.log("  HTML 长度: %d" % len(html))
        if not html:
            return {"list": []}

        # 标题
        name = ""
        m = _RE_TITLE.search(html)
        if m:
            name = self._clean(m.group(1))
        if not name:
            m = re.search(r"<title>(.*?)</title>", html, re.S)
            if m:
                name = self._clean(m.group(1).split("-")[0])
        if not name:
            name = vod_id

        # 封面 + 副标题 (thumb 区 pic-text, 如 全15集/HD/已完结)
        pic = self.default_pic
        remark = ""
        m = _RE_DETAIL_PIC.search(html)
        if m:
            pic = self._fix_url(m.group(1))
        m = _RE_DETAIL_REMARK.search(html)
        if m:
            remark = self._clean(m.group(1))
        if not remark:
            m = _RE_UPDATE.search(html)
            if m:
                remark = self._clean(m.group(1)).split("/")[0]

        # 元信息: 一律用全文纯文本 label 解析。
        # 教训: 曾用 _detail_scope 截取正文, 但 "iqy-vodlist" 在顶部导航/侧栏
        # 出现得比主演早, 把主演/导演整段截掉 -> 详情页字段全空。全文解析最稳。
        def clean_val(v):
            return re.sub(r"\s+", " ", (v or "")).strip(" :　·,")
        vtype = clean_val(self._meta_text(html, "分类")) or self._re_meta(html, _RE_VTYPE)
        area = clean_val(self._meta_text(html, "地区")) or self._re_meta(html, _RE_AREA)
        year = clean_val(self._meta_text(html, "年份")) or self._re_meta(html, _RE_YEAR)
        actor = (clean_val(self._meta_text(html, "主演"))
                 or clean_val(self._meta_text(html, "演员"))
                 or self._re_meta(html, _RE_ACTOR))
        director = (clean_val(self._meta_text(html, "导演"))
                    or self._re_meta(html, _RE_DIRECTOR))
        score = self._re_meta(html, _RE_SCORE)

        # 简介多层兜底 + 前缀 (网站无简介时原文"暂无简介，敬请期待")
        content = ""
        m = _RE_INTRO.search(html)
        if m:
            content = self._clean(m.group(1))
        if not content:
            m = _RE_INTRO_DATA.search(html)
            if m:
                content = self._clean(m.group(1))
        if not content:
            m = _RE_META_DESC.search(html)
            if m:
                content = self._clean(m.group(1))
        if not content:
            content = "暂无简介，敬请期待"
        content = INTRO_PREFIX + "\n" + content

        # ===== 线路 + 剧集 (换线路 dropdown DOM 原序) =====
        tabs = _RE_TABS.findall(html)
        self.log("  线路: %s" % tabs)
        play_from = []
        play_url = []
        for pid, tab_name in tabs:
            mzone = re.search(
                r'id="playlist-%s"[^>]*>([\s\S]{0,200000}?)</div>\s*</div>'
                % re.escape(pid), html)
            eps = []
            if mzone:
                for ep_url, ep_name in _RE_EP.findall(mzone.group(1)):
                    eps.append("%s$%s" % (self._clean(ep_name), ep_url))
            if not eps:
                mzone2 = re.search(
                    r'id="playlist%s"[^>]*>([\s\S]{0,200000}?)</ul>'
                    % re.escape(pid), html)
                if mzone2:
                    for ep_url, ep_name in _RE_EP.findall(mzone2.group(1)):
                        eps.append("%s$%s" % (self._clean(ep_name), ep_url))
            if not eps:
                continue
            play_from.append(self._clean(tab_name) or ("线路%s" % pid))
            play_url.append("#".join(eps))

        if not play_from:
            self.log("  无剧集")
            return {"list": []}

        self.log("  线路数: %d, 各线路集数: %s" %
                 (len(play_from), [len(u.split("#")) for u in play_url]))

        return {"list": [{
            "vod_id": vod_id,
            "vod_name": name,
            "vod_pic": pic,
            "vod_content": content,
            "vod_actor": actor,
            "vod_director": director,
            "vod_year": year,
            "vod_area": area,
            "vod_type": vtype,
            "vod_score": score,
            "vod_remarks": remark or ("%d条线路" % len(play_from)),
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url),
        }]}

    def _detail_scope(self, html):
        """详情页主信息区: 从封面/标题起, 到"相关推荐/猜你喜欢"或剧集区之前。
        演员/导演只在此区内匹配, 杜绝误取推荐位的同名 label。"""
        # 从页面开头起, 只截掉尾部"相关推荐/猜你喜欢"。
        # 绝不从封面/title 起截: 正文的主演/导演/分类可能排在封面之前,
        # 一起截掉会导致详情页只剩年份地区(曾经踩过的坑)。
        start = 0
        end = len(html)
        for mark in ("相关推荐", "猜你喜欢", "猜你更喜欢", "iqy-vodlist",
                     "playlist1", "playlist-1"):
            p = html.find(mark, start)
            if p > start:
                end = min(end, p)
        return html[start:end] if end > start else html

    def _re_meta(self, html, rex):
        try:
            m = rex.search(html)
            if m:
                return self._clean(m.group(1))
        except Exception:
            pass
        return ""

    def _meta_text(self, html, label, maxlen=160):
        """不依赖标签结构: 先把 HTML 洗成纯文本, 再按中文 label 取值。
        到下一个已知 label 处截断, 兼容 <span>/<a>/纯文本 任意排版。"""
        try:
            text = self._clean(html)
        except Exception:
            return ""
        pos = text.find(label + "：")
        if pos < 0:
            pos = text.find(label + ":")
        if pos < 0:
            return ""
        seg = text[pos + len(label) + 1: pos + len(label) + 1 + maxlen]
        for nxt in ("导演", "主演", "分类", "地区", "年份", "更新",
                    "剧情", "简介", "语言", "片长"):
            i = seg.find(nxt + "：")
            if i < 0:
                i = seg.find(nxt + ":")
            if i >= 0:
                seg = seg[:i]
        return seg.strip(" :　·")[:120]

    # -------- 播放 --------
    def playerContent(self, flag, id, vipFlags):
        play_page = id if id.startswith("http") else self._fix_url(id)
        self.log("player: %s" % play_page)

        now = 0
        try:
            now = int(time.time())
        except Exception:
            pass
        if play_page in self._play_cache:
            ts, res = self._play_cache[play_page]
            if now - ts < 600:
                return res

        # 播放是最后一步, 重试加码 (加热后秒开)
        html = self._fetch(play_page, retries=15)
        real_m3u8 = ""
        m = _RE_PLAYER.search(html) if html else None
        if m:
            raw = (m.group(1).replace("\\/", "/").replace('\\"', '"'))
            try:
                pj = json.loads(raw)
                real_m3u8 = (pj.get("url") or "").strip()
                self.log("  from=%s encrypt=%s url=%s" %
                         (pj.get("from"), pj.get("encrypt"), real_m3u8[:160]))
            except Exception:
                mu = re.search(r'"url"\s*:\s*"([^"]+)"', raw)
                if mu:
                    real_m3u8 = mu.group(1)

        # 兜底2: player_aaaa 结构变化时, 直接从播放页文本里捞 m3u8
        if not real_m3u8 and html:
            mu = re.search(r'https?:\\?/\\?/[^\s"\'<>]+?\.m3u8[^\s"\'<>]*', html)
            if mu:
                real_m3u8 = mu.group(0).replace("\\/", "/")

        if real_m3u8.startswith("//"):
            real_m3u8 = "https:" + real_m3u8

        if real_m3u8.startswith("http") and \
                (".m3u8" in real_m3u8.lower() or ".mp4" in real_m3u8.lower()):
            res = {
                "parse": 0,
                "playUrl": "",
                "url": real_m3u8,
                "header": {"User-Agent": UA, "Referer": self.site_url + "/"},
            }
            self._play_cache[play_page] = (now, res)
            self.log("  => 直链")
            return res

        # 兜底: 交给 TVBox 嗅探
        res = {"parse": 1, "playUrl": "", "url": play_page,
               "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}
        self._play_cache[play_page] = (now, res)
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
            url = self._fix_url(url)
            rsp = self.fetch(url, headers={
                "User-Agent": UA, "Referer": self.site_url + "/"}, timeout=15)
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
