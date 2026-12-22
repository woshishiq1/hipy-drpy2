# coding=utf-8
"""
脚本文件: spider_926dy.py
枫叶影院 www.926dy.com | TVBox Python 爬虫

站点结构:
  - 首页:   /                                      栏目: 热门上映/热门电影/热门连续剧/热门综艺/热门动漫/热门短剧/最近更新
  - 分类墙: 电影1 / 连续剧2 / 综艺3 / 动漫4 / 短剧34（nav 原序）
  - 筛选列表: /sort/<tid>.html 与
              /sort/<tid>/[by/{time|hits|score}/][class/..][area/..][year/..][page/N].html
              （段序宽容，20 条/页，页尾 "..N页" 为真实总页数，实时）
  - 子类列表: /type/<tid>/page/N.html（电影子类 6动作/7喜剧/8爱情/9科幻/10恐怖/11剧情/12战争/13悬疑/14冒险/15奇幻/16惊悚/17动画/18纪录/19其他）
  - 详情:   /post/<id>.html                       元信息 label/span 配对（类型/导演/主演/年份/地区/资源/豆瓣）
  - 播放:   /watch/<id>-<sid>-<nid>.html          页内 var player_aaaa={...}，encrypt=1 时 url 为 URL 编码明文直链
  - 搜索:   GET /search/<wd>-------------.html（13 横杠 14 段）
            翻页 /search/<wd>----------<N>---.html（页码落第 10 段）
            结果容器 main_search（只认此包裹防排行榜假卡）；总数/总页由服务端 JS 注入
            mac_record_total").text(N) / mac_page_total").text(M) 实时可解

线路: playerconfig.js 实锤 —— dyttm3u8=DD线路 / rym3u8=RY线路 / lzm3u8=量子资源库，全部 ps=0（直链可播）。
      详情页 tab(i) ↔ rb-item 块(i) 按索引配对（站方即如此，块内 href 自带真实 sid，原样照抄）。
      player_aaaa.url: %xx URL 编码明文 → unquote 即 m3u8；兼容 base64 与明文形态。

V1 架构（照盖章陷阱138/139/144/145/146/147 范式）:
  - init/homeContent/homeVideoContent 零网络毫秒级返回（真机首屏同步联网必被壳子判空）；
    首屏数据三级本地链：后台预热 _WARM → 进程末次成功缓存 _LAST_HOME → 硬编码真实影片 FALLBACK_CARDS。
  - 后台线程绝不碰 self.fetch（真机子线程 fetch 非线程安全——陷阱139），自带独立 requests 栈。
  - 分类/筛选数量三层保险（陷阱145/146/147）：解析成功即回灌 _PC 组合缓存（key 去 by 读写同源）；
    解析失手走 缓存→实测快照 _PC0→主分类页数估算，绝不 1 页；后台 _pc_worker 快检自愈（60s 冷却防打爆）；
    空响应走兜底边界、超末页按末页口径止翻。

简介统一加锁定前缀 INTRO_PREFIX（逐字不可改）。
"""
import re
import sys
import json
import time
import threading
import urllib.parse

sys.path.append('..')

try:
    # 壳子内走真实 base.spider（别名 _BaseSpider，保证 class 定义分支两侧都有定义——
    # 若直接 import Spider 成功则 except 不执行、_BaseSpider 缺名 → 模块级 NameError 判死空箱）
    from base.spider import Spider as _BaseSpider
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
                print("[926dy]", *a)
            except Exception:
                pass

    Spider = _BaseSpider


HOST = "https://www.926dy.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
PAGE_LIMIT = 21  # 站点 /sort 列表实测每页渲染 21 个 li.item（20+置顶），与站点逐张一致
CAT_BUDGET = 10.0
HOME_WAIT = 3.0

INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"

CLASSES = [
    {"type_id": "1",  "type_name": "电影"},
    {"type_id": "2",  "type_name": "连续剧"},
    {"type_id": "3",  "type_name": "综艺"},
    {"type_id": "4",  "type_name": "动漫"},
    {"type_id": "34", "type_name": "短剧"},
]

# ===================== 筛选面板（2026-12-20 /sort/<tid>.html 原文逐字提取，站方原序） =====================
_YEAR26 = ["2025", "2024", "2023", "2022", "2021", "2020", "2019", "2018", "2017",
           "2016", "2015", "2014", "2013", "2012", "2011", "2010", "2009", "2008",
           "2007", "2006", "2005", "2004", "2003", "2002", "2001", "2000"]

_PANEL = {
    "1": [("class", "类型", ["喜剧", "爱情", "恐怖", "动作", "科幻", "剧情", "战争", "警匪",
                            "犯罪", "动画", "奇幻", "武侠", "冒险", "枪战", "悬疑", "惊悚",
                            "经典", "青春", "文艺", "微电影", "古装", "历史", "运动", "农村",
                            "儿童", "网络电影"]),
          ("area", "地区", ["大陆", "香港", "台湾", "美国", "法国", "英国", "日本", "韩国",
                            "德国", "泰国", "印度", "意大利", "西班牙", "加拿大", "其他"]),
          ("year", "年份", _YEAR26)],
    "2": [("class", "类型", ["古装", "战争", "青春偶像", "喜剧", "家庭", "犯罪", "动作", "奇幻",
                             "剧情", "历史", "经典", "乡村", "情景", "商战", "网剧", "其他"]),
          ("area", "地区", ["内地", "韩国", "香港", "台湾", "日本", "美国", "泰国", "英国",
                            "新加坡", "其他"]),
          ("year", "年份", _YEAR26)],
    "3": [("class", "类型", ["选秀", "情感", "访谈", "播报", "旅游", "音乐", "美食", "纪实",
                             "曲艺", "生活", "游戏互动", "财经", "求职"]),
          ("area", "地区", ["内地", "港台", "日韩", "欧美"]),
          ("year", "年份", _YEAR26)],
    "4": [("class", "类型", ["情感", "科幻", "热血", "推理", "搞笑", "冒险", "萝莉", "校园",
                             "动作", "机战", "运动", "战争", "少年", "少女", "社会", "原创",
                             "亲子", "益智", "励志", "其他"]),
          ("area", "地区", ["国产", "日本", "欧美", "其他"]),
          ("year", "年份", _YEAR26)],
    "34": [("year", "年份", ["2025", "2024", "2023", "2022", "2021"])],
}
_SORTS = [("time", "最新"), ("hits", "最热"), ("score", "评分")]

# ===================== 面板首行「片种/剧种」（2026-12-20 /type/<tid>.html 原文提取，
#  站方首行为独立子分类 tid（/sort/<sub>.html），选它与 class/area/year 可叠加） =====================
_PANEL_SUBS = {
    "1": [("6", "动作片"), ("7", "喜剧片"), ("8", "爱情片"), ("9", "科幻片"),
          ("10", "恐怖片"), ("11", "剧情片"), ("12", "战争片"), ("13", "悬疑片"),
          ("14", "冒险片"), ("15", "奇幻片"), ("16", "惊悚片"), ("17", "动画片"),
          ("18", "纪录片"), ("19", "其他片")],
    "2": [("20", "国产剧"), ("21", "港台剧"), ("22", "日韩剧"), ("23", "欧美剧"),
          ("24", "海外剧")],
    "3": [("25", "大陆综艺"), ("26", "日韩综艺"), ("27", "港台综艺"),
          ("28", "欧美综艺"), ("29", "海外综艺")],
    "4": [("30", "国产动漫"), ("31", "日本动漫"), ("32", "欧美动漫"),
          ("33", "海外动漫")],
}
_SUB_NAMES = {"1": "片种", "2": "剧种", "3": "分类", "4": "分类"}

FILTERS = {}
for _tid, _rows in _PANEL.items():
    _fs = []
    if _tid in _PANEL_SUBS:
        _fs.append({"key": "sub", "name": _SUB_NAMES[_tid],
                    "value": [{"n": "全部", "v": ""}] +
                             [{"n": n, "v": v} for v, n in _PANEL_SUBS[_tid]]})
    for _k, _name, _vals in _rows:
        _fs.append({"key": _k, "name": _name,
                    "value": [{"n": "全部", "v": ""}] +
                             [{"n": v, "v": v} for v in _vals]})
    _fs.append({"key": "by", "name": "排序",
                "value": [{"n": n, "v": v} for v, n in _SORTS]})
    FILTERS[_tid] = _fs

# 子分类全量（面板首行 tid，/type/<sub>.html 单路 + /sort/<sub>/... 组合皆通，2026-12-20 实测）
SUB_TIDS = {
    "6": "动作片", "7": "喜剧片", "8": "爱情片", "9": "科幻片", "10": "恐怖片",
    "11": "剧情片", "12": "战争片", "13": "悬疑片", "14": "冒险片", "15": "奇幻片",
    "16": "惊悚片", "17": "动画片", "18": "纪录片", "19": "其他片",
    "20": "国产剧", "21": "港台剧", "22": "日韩剧", "23": "欧美剧", "24": "海外剧",
    "25": "大陆综艺", "26": "日韩综艺", "27": "港台综艺", "28": "欧美综艺",
    "29": "海外综艺", "30": "国产动漫", "31": "日本动漫", "32": "欧美动漫",
    "33": "海外动漫",
}

# 实测快照（2026-12-20，实时页数，仅兜底；正常走实时 "..N页"）
SITE_STATS = {"1": 3059, "2": 898, "3": 270, "4": 363, "34": 1442,
              "6": 240, "7": 375, "20": 225, "21": 130, "22": 192, "23": 288,
              "24": 65, "25": 145, "26": 38, "27": 25, "28": 64, "29": 1,
              "30": 103, "31": 210, "32": 49, "33": 1}
_PC0 = {
    "1|": 3059, "2|": 898, "3|": 270, "4|": 363, "34|": 1442,
    "6|": 240, "7|": 375, "20|": 225, "21|": 130, "22|": 192, "23|": 288,
    "24|": 65, "25|": 145, "26|": 38, "27|": 25, "28|": 64, "29|": 1,
    "30|": 103, "31|": 210, "32|": 49, "33|": 1,
    "1|class=喜剧": 374, "1|year=2026": 73, "1|class=网络电影": 1,
    "1|year=2025": 346, "2|year=2025": 110, "34|year=2025": 1189,
    "20|year=2025": 13, "30|year=2024": 8,
}

# 首页硬编码终极兜底（2026-12-20 首页真实卡片，网络全灭+缓存全清也绝不空——BOSS7 铁律）
FALLBACK_CARDS = [
    ["/post/118657", "四渡", "https://p.lzp261211.com/upload/vod/20260731-1/4b03edfb4d4705a9955c34de792a1474.webp"],
    ["/post/123142", "空枪", "https://p.lzp261211.com/upload/vod/20261023-1/131f2933f98d0fdce5253b5ab576548d.webp"],
    ["/post/122729", "杯雪一战成名", "https://p.lzp261211.com/upload/vod/20261017-1/34ee87b22c53d86b9b532b9f74323827.webp"],
    ["/post/122295", "全城追缉", "https://p.lzp261211.com/upload/vod/20261011-1/62f8fa0e346214b9ed19ce4d0bd52938.webp"],
    ["/post/122296", "一路超平安", "https://p.lzp261211.com/upload/vod/20261011-1/4df8525b463014f65194acf2002f37c4.webp"],
    ["/post/120212", "特立独行", "https://p.lzp261211.com/upload/vod/20260904-1/d78245c6e9b3a45ff66cf8e095779300.webp"],
    ["/post/120149", "小气鬼2026", "https://p.lzp261211.com/upload/vod/20260903-1/a11537d70885fea239a2e914ac32b578.webp"],
    ["/post/125925", "疾风劲草", "https://p.lzp261211.com/upload/vod/20261204-1/1d5a7f4023f65775767a85c6f8fab66b.webp"],
    ["/post/125517", "古乐风华录", "https://p.lzp261211.com/upload/vod/20261129-1/5208b455d120af9330a90bb2dc7553ff.webp"],
    ["/post/125830", "此刻的生活", "https://p.lzp261211.com/upload/vod/20261203-1/4ea755e790fd904ad6611a58e1fe5b5b.webp"],
    ["/post/97869", "骄阳似我", "https://p.lzp261211.com/upload/vod/20251222-1/b3f91bf4093edb5f4963b9f814d8c0c1.jpg"],
    ["/post/124651", "十万狂花入梦来", "https://p.lzp261211.com/upload/vod/20261115-1/465b7d57425597d228cde21d85c2df4f.webp"],
]

# ===================== 正则 =====================
_RE_CARD_BLOCK = re.compile(r'<li class="item">([\s\S]*?)</li>\s*(?=<li class="item">|</ul>)')
_RE_CARD_HREF = re.compile(r'<a href="(/post/\d+)\.html"[^>]*?(?:title="([^"]*)")?[^>]*>')
_RE_CARD_IMG = re.compile(r'<img[^>]*data-original="([^"]+)"')
_RE_CARD_TITLE = re.compile(r'title="([^"]{1,120})"')
_RE_CARD_SUBJECT = re.compile(r'<h5 class="subject">\s*<a[^>]*>([^<]{1,120})</a>')
_RE_CARD_TAGS = re.compile(r'<p class="tags">([^<]{1,80})</p>')
_RE_CARD_STATE = re.compile(r'<span class="state">([^<]{1,20})</span>')
_RE_CARD_SCORE = re.compile(r'<span class="tip-score">([\d.]+)</span>')
_RE_TOTAL = re.compile(r'\.\.(\d{1,6})页')
_RE_SECTION = re.compile(r'<h2[^>]*>\s*([^<]{2,12})\s*</h2>')
_RE_META = re.compile(r'<p><label>(类型|导演|主演|年份|地区|资源|豆瓣)：</label><span>([\s\S]{0,300}?)</span></p>')
_RE_TAB = re.compile(r'tab-nav">([^<]{1,20})</a>')
_RE_BLOCK = re.compile(r'<div class="rb-item"[^>]*>\s*<ul class="episodes-list clearfix">([\s\S]*?)</ul>')
_RE_EP = re.compile(r'href="(/watch/\d+-\d+-\d+)\.html"[^>]*>\s*([^<]{1,60}?)\s*</a>')
_RE_PLAYER = re.compile(r'var player_aaaa=(\{[\s\S]{0,4000}?\})\s*;?\s*</script>')
_RE_SEARCH_TOTAL = re.compile(r'mac_record_total"\)\.text\((\d+)\)')
_RE_SEARCH_PAGES = re.compile(r'mac_page_total"\)\.text\((\d+)\)')

# ===================== 模块级缓存 =====================
_WARM = {"ok": False, "cards": []}
_LAST_HOME = {"cards": None}
_PC = {}
_PC_ING = {}
_PC_TRY = {}
_PC_TTL = 180.0
_PC_CD = 60.0
_PLAY_CACHE = {}
_PLAY_TTL = 600.0


def _atoi(v, default=0):
    try:
        return int(str(v).strip())
    except Exception:
        try:
            return int(float(str(v).strip()))
        except Exception:
            return default


def _clean(s):
    try:
        s = re.sub(r'<[^>]+>', ' ', s or '')
        s = s.replace('&nbsp;', ' ').replace('&amp;', '&').replace('&quot;', '"')
        s = s.replace('&lt;', '<').replace('&gt;', '>').replace('&#39;', "'")
        return re.sub(r'\s+', ' ', s).strip()
    except Exception:
        return (s or '').strip()


def _quote(v):
    try:
        return urllib.parse.quote(str(v), safe='')
    except Exception:
        return str(v)


class Spider(_BaseSpider):
    def getName(self):
        return "枫叶影院"

    # ---------- 生命周期 ----------
    def init(self, extend=""):
        try:
            t = threading.Thread(target=self._warm_worker, daemon=True)
            t.start()
        except Exception:
            pass

    def destroy(self):
        try:
            _PLAY_CACHE.clear()
        except Exception:
            pass

    def close(self):
        self.destroy()

    def localProxy(self, param):
        return [200, "image/jpeg", b"", ""]

    def isVideoFormat(self, url):
        try:
            u = (url or "").lower()
            return (".m3u8" in u or ".mp4" in u or ".flv" in u
                    or u.startswith("http"))
        except Exception:
            return False

    def manualVideoCheck(self):
        return False

    def log(self, *a, **kw):
        try:
            print("[926dy]", *a)
        except Exception:
            pass

    # ---------- 首屏零网络链（陷阱138/139） ----------
    def _warm_fetch_html(self, path, timeout=9):
        """后台线程专用独立网络栈（懒加载 requests 自建会话，
        绝不碰 self.fetch / self._sess——真机子线程非线程安全，陷阱139）。"""
        try:
            import requests as _rq
            try:
                import urllib3 as _u3
                _u3.disable_warnings()
            except Exception:
                pass
            r = _rq.get(HOST + path, headers={"User-Agent": UA},
                        timeout=timeout, verify=False)
            if r.status_code != 200 or not r.content:
                return ""
            r.encoding = 'utf-8'
            return r.text or ""
        except Exception:
            return ""

    def _warm_worker(self):
        try:
            html = self._warm_fetch_html("/", timeout=9)
            if not html:
                return
            cards = self._parse_home_cards(html)
            if cards:
                _WARM["ok"] = True
                _WARM["cards"] = cards
                _LAST_HOME["cards"] = cards
        except Exception:
            pass

    def homeContent(self, filter=False):
        return {"class": CLASSES, "filters": FILTERS}

    def homeVideoContent(self):
        try:
            if _WARM["ok"] and _WARM["cards"]:
                return {"list": _WARM["cards"]}
            if _LAST_HOME.get("cards"):
                return {"list": _LAST_HOME["cards"]}
            # 首屏短等（只等预热，绝不同步联网）
            try:
                import threading as _th
                deadline = time.time() + HOME_WAIT
                while time.time() < deadline:
                    if _WARM["ok"] and _WARM["cards"]:
                        return {"list": _WARM["cards"]}
                    time.sleep(0.1)
            except Exception:
                pass
            if _LAST_HOME.get("cards"):
                return {"list": _LAST_HOME["cards"]}
            cards = []
            for pid, name, pic in FALLBACK_CARDS:
                cards.append({"vod_id": pid, "vod_name": name, "vod_pic": pic,
                              "vod_remarks": "", "vod_subtitle": ""})
            return {"list": cards}
        except Exception:
            return {"list": []}

    def _get_html(self, url, headers=None, tries=2, timeout=None):
        """网络层双击重试（站点偶发抖动/000），200+非空才算命中。"""
        if timeout is None:
            timeout = CAT_BUDGET
        if headers is None:
            headers = {"User-Agent": UA}
        html = ""
        for _ in range(max(1, tries)):
            try:
                r = self.fetch(url, headers=headers, timeout=timeout)
                if r is not None and getattr(r, "status_code", 0) == 200:
                    r.encoding = 'utf-8'
                    html = r.text or ""
                    if html.strip():
                        return html
            except Exception:
                html = ""
        return html

    # ---------- 卡片解析 ----------
    def _parse_card_block(self, blk):
        try:
            mh = _RE_CARD_HREF.search(blk)
            if not mh:
                return None
            vid = mh.group(1)
            mi = _RE_CARD_IMG.search(blk)
            pic = mi.group(1) if mi else ""
            mt = _RE_CARD_SUBJECT.search(blk)
            name = _clean(mt.group(1)) if mt else _clean(mh.group(2) or "")
            if not name:
                mt2 = _RE_CARD_TITLE.search(blk)
                name = _clean(mt2.group(1)) if mt2 else ""
            if not name:
                return None
            st = _RE_CARD_STATE.search(blk)
            remarks = _clean(st.group(1)) if st else ""
            sc = _RE_CARD_SCORE.search(blk)
            if sc and remarks and not remarks.endswith(sc.group(1)):
                remarks = remarks + " " + sc.group(1)
            tg = _RE_CARD_TAGS.search(blk)
            subtitle = _clean(tg.group(1)) if tg else ""
            return {"vod_id": vid, "vod_name": name[:100], "vod_pic": pic,
                    "vod_remarks": remarks, "vod_subtitle": subtitle}
        except Exception:
            return None

    def _parse_list_cards(self, html):
        out, seen = [], set()
        for m in _RE_CARD_BLOCK.finditer(html or ""):
            c = self._parse_card_block(m.group(1))
            if c and c["vod_id"] not in seen:
                seen.add(c["vod_id"])
                out.append(c)
        return out

    def _parse_home_cards(self, html):
        """首页栏目卡：热门上映(swiper) + 各热门板块 + 最近更新，原序去重。"""
        out, seen = [], set()
        try:
            secs = _RE_SECTION.split(html or "")
            # secs = [前置, 栏目名, 内容, 栏目名, 内容, ...]
            for i in range(1, len(secs) - 1, 2):
                name, body = secs[i], secs[i + 1]
                if not _clean(name):
                    continue
                for m in re.finditer(
                        r'<a href="(/post/\d+)\.html"[^>]*>\s*<img[^>]*'
                        r'data-original="([^"]+)"[^>]*?(?:alt="([^"]{1,120})")?[^>]*>', body):
                    vid, pic, alt = m.group(1), m.group(2), _clean(m.group(3) or "")
                    if vid in seen:
                        continue
                    if not alt:
                        mt = _RE_CARD_TITLE.search(m.group(0))
                        alt = _clean(mt.group(1)) if mt else ""
                    if not alt:
                        continue
                    seen.add(vid)
                    out.append({"vod_id": vid, "vod_name": alt[:100], "vod_pic": pic,
                                "vod_remarks": "", "vod_subtitle": ""})
        except Exception:
            pass
        return out

    # ---------- 筛选态数量三层保险（陷阱145/146/147） ----------
    def _subset_key(self, tid, ext):
        """筛选组合缓存 key：by(排序)只重排不改集合必须去掉；读/写同源（陷阱147②）。"""
        try:
            items = sorted((str(k), str(v)) for k, v in (ext or {}).items()
                           if k != "by" and v)
            return "%s|%s" % (tid, ";".join("%s=%s" % (a, b) for a, b in items))
        except Exception:
            return "%s|" % tid

    def _pc_note(self, key, pgc):
        try:
            pgc = int(pgc)
            if pgc > 1:
                _PC[key] = (pgc, time.time())
        except Exception:
            pass

    def _pc_fallback(self, key, tid, ext):
        """解析失手兜底：缓存 → 实测快照 → 主分类页数估算 → 2，绝不 1 页。"""
        now = time.time()
        hit = _PC.get(key)
        if hit and hit[0] > 1:
            if (now - hit[1]) >= _PC_TTL:
                self._pc_heal(key, tid, ext)
            return hit[0]
        seed = _PC0.get(key)
        if seed and seed > 1:
            self._pc_heal(key, tid, ext)
            return seed
        self._pc_heal(key, tid, ext)
        base = str(tid) if str(tid) in SITE_STATS else "1"
        st = SITE_STATS.get(base)
        if st and st > 1:
            return st
        return 2

    def _pc_heal(self, key, tid, ext):
        try:
            now = time.time()
            if _PC_ING.get(key):
                return
            if now - _PC_TRY.get(key, 0.0) < _PC_CD:
                return
            _PC_ING[key] = True
            _PC_TRY[key] = now
            threading.Thread(target=self._pc_worker, args=(key, tid, ext),
                             daemon=True).start()
        except Exception:
            try:
                _PC_ING[key] = False
            except Exception:
                pass

    def _pc_worker(self, key, tid, ext):
        try:
            url = self._sort_url(tid, 1, ext or {})
            html = self._warm_fetch_html(url.replace(HOST, "") if url.startswith(HOST) else url,
                                         timeout=9)
            pgc = self._parse_total(html) if html else 1
            if pgc > 1:
                _PC[key] = (pgc, time.time())
        except Exception:
            pass
        finally:
            try:
                _PC_ING[key] = False
            except Exception:
                pass

    # ---------- URL 构造 ----------
    def _sort_url(self, tid, pg, ext):
        """筛选列表 URL：/sort/<tid>/[by/][class/][area/][year/][page/N].html（段序宽容）。"""
        segs = ["sort", str(tid)]
        by = (ext or {}).get("by", "")
        if by:
            segs += ["by", str(by)]
        for k in ("class", "area", "year"):
            v = (ext or {}).get(k, "")
            if v:
                segs += [k, _quote(v)]
        pg = _atoi(pg, 1)
        if pg > 1:
            segs += ["page", str(pg)]
        return HOST + "/" + "/".join(segs) + ".html"

    def _type_url(self, tid, pg):
        tid = str(tid)
        pg = _atoi(pg, 1)
        if pg > 1:
            return HOST + "/type/%s/page/%d.html" % (tid, pg)
        return HOST + "/type/%s.html" % tid

    def _parse_total(self, html):
        try:
            m = _RE_TOTAL.search(html or "")
            if m:
                return max(1, _atoi(m.group(1), 1))
        except Exception:
            pass
        return 1

    # ---------- 分类 ----------
    def categoryContent(self, tid, pg, filter, extend):
        try:
            tid = str(tid)
            try:
                ext = json.loads(extend) if extend and str(extend).strip() else {}
            except Exception:
                ext = {}
            if not isinstance(ext, dict):
                ext = {}
            # 面板首行「片种/剧种」：sub 值为站方独立子分类 tid，切换列表 tid 后其余维度照常叠加
            _sub = str(ext.get("sub") or "")
            if _sub.isdigit():
                tid = _sub
                ext = dict((k, v) for k, v in ext.items() if k != "sub")
            # 路由：有筛选维度（含子tid叠加）→ /sort/<tid>/... 组合路；
            # 主分类无维度 → /sort/<tid>.html；纯子分类（主分类面板首行单选）→ /type/<sub>.html
            if ext:
                url = self._sort_url(tid, pg, ext)
            elif tid in _PANEL:
                url = self._sort_url(tid, pg, {})
            else:
                url = self._type_url(tid, pg)
            html = self._get_html(url)
            cards = self._parse_list_cards(html)
            page = max(1, _atoi(pg, 1))
            # 数量实时解析（..N页）+ 三层保险（陷阱145/146/147）
            pgc = self._parse_total(html)
            key = self._subset_key(tid, ext)
            if pgc > 1:
                self._pc_note(key, pgc)
            elif cards:
                pgc = self._pc_fallback(key, tid, ext)
            if cards:
                pc = max(1, pgc)
                page = max(1, min(page, pc))
            else:
                pgc = self._pc_fallback(key, tid, ext)
                pc = max(page, 1)
                if pgc > 1 and page > pgc:
                    pc = pgc
                    page = pgc
            total = pc * PAGE_LIMIT
            self.log("cat tid=%s p=%d ext=%s -> %d/%d" % (tid, page, ext, len(cards), pc))
            return {"list": cards, "page": page, "pagecount": pc,
                    "limit": PAGE_LIMIT, "total": total}
        except Exception as e:
            try:
                self.log("cat ERR", e)
            except Exception:
                pass
            return {"list": [], "page": 1, "pagecount": 1,
                    "limit": PAGE_LIMIT, "total": 0}

    # ---------- 搜索 ----------
    def searchContent(self, key, quick, pg="1"):
        return self._search_impl(key, pg)

    def searchContentPage(self, key, quick, pg="1"):
        return self._search_impl(key, pg)

    def _search_impl(self, key, pg):
        try:
            q = _quote((key or "").strip())
            page = max(1, _atoi(pg, 1))
            if page > 1:
                # 13 横杠 14 段：页码落第 10 段（/search/<wd>----------N---.html）
                url = "%s/search/%s----------%d---.html" % (HOST, q, page)
            else:
                url = "%s/search/%s-------------.html" % (HOST, q)
            html = self._get_html(url, headers={"User-Agent": UA,
                                                "Referer": HOST + "/"})
            # 只认 main_search 结果包裹，防排行榜假卡（契约铁律）
            seg = html
            i = html.find('main_search')
            if i >= 0:
                seg = html[i:]
            cards = self._parse_list_cards(seg)
            # 总数/总页：服务端 JS 注入，实时
            pc = 1
            total = 0
            m = _RE_SEARCH_PAGES.search(html or "")
            if m:
                pc = max(1, _atoi(m.group(1), 1))
            mt = _RE_SEARCH_TOTAL.search(html or "")
            if mt:
                total = _atoi(mt.group(1), 0)
            if pc <= 1 and len(cards) >= PAGE_LIMIT:
                pc = page + 1  # 满页滑动兜底
            page = max(1, min(page, pc)) if cards else page
            self.log("search key=%s p=%d -> %d/%d total=%s" % (key, page, len(cards), pc, total))
            return {"list": cards, "page": page, "pagecount": pc,
                    "limit": PAGE_LIMIT, "total": total}
        except Exception as e:
            try:
                self.log("search ERR", e)
            except Exception:
                pass
            return {"list": [], "page": 1, "pagecount": 1,
                    "limit": PAGE_LIMIT, "total": 0}

    # ---------- 详情 ----------
    def detailContent(self, ids):
        try:
            vid = str(ids[0] if isinstance(ids, list) else ids)
            vid = vid.replace(HOST, "").strip()
            if not vid.startswith("/post/"):
                vid = "/post/" + vid.split("/")[-1].replace(".html", "")
            if not vid.endswith(".html"):
                vid += ".html"
            url = HOST + vid
            html = ""
            try:
                r = self.fetch(url, headers={"User-Agent": UA}, timeout=CAT_BUDGET)
                if r is not None and getattr(r, "status_code", 0) == 200:
                    r.encoding = 'utf-8'
                    html = r.text or ""
            except Exception:
                html = ""
            if not html:
                return {"list": []}
            nid = vid.replace("/post/", "").replace(".html", "")
            # 片名
            name = ""
            m = re.search(r'<h1 class="article-subject-m">([^<]{1,150})</h1>', html)
            if m:
                name = _clean(m.group(1))
            if not name:
                m = _RE_CARD_TITLE.search(html)
                name = _clean(m.group(1)) if m else nid
            # 封面
            pic = ""
            mp = re.search(r'property="og:image" content="([^"]+)"', html)
            if mp:
                pic = mp.group(1)
            if not pic:
                mp = re.search(r'id="movie_thumb"[^>]*data-original="([^"]+)"', html) or \
                     re.search(r'<img[^>]*id="movie_thumb"[^>]*>', html)
                if mp:
                    mg = re.search(r'data-original="([^"]+)"', mp.group(0))
                    pic = mg.group(1) if mg else ""
            # 元信息 label/span 逐标签配对
            meta = {}
            for mm in _RE_META.finditer(html):
                meta[mm.group(1)] = _clean(mm.group(2))
            # 简介
            intro = ""
            mi = re.search(r'详情介绍</h2>\s*<div class="box">([\s\S]{0,8000}?)</div>\s*</div>', html)
            if mi:
                intro = _clean(mi.group(1))
            if not intro:
                mi = re.search(r'<label>简介：</label><span>([\s\S]{0,4000}?)</span>', html)
                if mi:
                    intro = _clean(mi.group(1))
            content = INTRO_PREFIX + (intro or "")
            # 线路 tab ↔ 选集块 按索引配对（站方原样照抄，块内 href 自带真实 sid）
            tabs = [_clean(t) for t in _RE_TAB.findall(html)]
            blocks = _RE_BLOCK.findall(html)
            play_from, play_groups, used = [], [], 0
            for bi, blk in enumerate(blocks):
                eps = []
                seen = set()
                for hm in _RE_EP.finditer(blk):
                    href, ename = hm.group(1), _clean(hm.group(2))
                    if href in seen:
                        continue
                    seen.add(href)
                    eps.append("%s$%s" % (ename or ("第%02d集" % (len(eps) + 1)), href))
                if not eps:
                    continue
                line = tabs[bi] if bi < len(tabs) else ("线路%d" % (bi + 1))
                play_from.append(line)
                play_groups.append("#".join(eps))
                used += 1
            if not play_from:
                play_from, play_groups = ["飞驰线路"], []
            remarks = meta.get("资源", "")
            res = {
                "vod_id": nid,
                "vod_name": name,
                "vod_pic": pic,
                "vod_content": content,
                "vod_actor": meta.get("主演", ""),
                "vod_director": meta.get("导演", ""),
                "vod_score": meta.get("豆瓣", "") if _clean(meta.get("豆瓣", "")) not in ("0", "0.0", "") else "",
                "vod_remarks": remarks,
                "vod_class": meta.get("类型", ""),
                "vod_year": meta.get("年份", ""),
                "vod_area": meta.get("地区", ""),
                "vod_lang": "",
                "vod_subtitle": "",
                "type_name": meta.get("类型", ""),
                "vod_play_from": "$$$".join(play_from),
                "vod_play_url": "$$$".join(play_groups),
            }
            self.log("detail %s -> lines=%d" % (nid, used))
            return {"list": [res]}
        except Exception as e:
            try:
                self.log("detail ERR", e)
            except Exception:
                pass
            return {"list": []}

    # ---------- 播放 ----------
    def playerContent(self, flag, id, vipFlags):
        try:
            raw = str(id).strip()
            # id 兼容 "第01集$/watch/106616-3-1.html" 或裸路径
            if "$" in raw:
                raw = raw.split("$", 1)[1]
            raw = raw.strip().strip('"').strip("'")
            m = re.search(r'/watch/(\d+)-(\d+)-(\d+)\.html', raw)
            if not m:
                m2 = re.search(r'(\d+)-(\d+)-(\d+)', raw)
                if not m2:
                    return {"parse": 1, "playUrl": "", "url": raw or (HOST + "/"),
                            "header": {"User-Agent": UA}}
                raw = "/watch/%s-%s-%s.html" % (m2.group(1), m2.group(2), m2.group(3))
                path = raw
            else:
                path = m.group(0)
            url = HOST + path
            key = path
            now = time.time()
            hit = _PLAY_CACHE.get(key)
            if hit and now - hit[1] < _PLAY_TTL:
                return hit[0]
            html = self._get_html(url, headers={"User-Agent": UA,
                                                "Referer": HOST + "/"})
            direct = ""
            mp = _RE_PLAYER.search(html or "")
            if mp:
                try:
                    pj = json.loads(mp.group(1))
                    u = pj.get("url", "") or ""
                    enc = _atoi(pj.get("encrypt", 0), 0)
                    if u.startswith("%"):
                        try:
                            u = urllib.parse.unquote(u)
                        except Exception:
                            pass
                    elif enc in (1, 2) and u and not u.lower().startswith("http"):
                        try:
                            pad = "=" * (-len(u) % 4)
                            u = __import__("base64").b64decode(u + pad).decode("utf-8", "ignore")
                            if u.startswith("%"):
                                u = urllib.parse.unquote(u)
                        except Exception:
                            pass
                    if u and u.lower().startswith("http"):
                        direct = u
                except Exception:
                    direct = ""
            if direct:
                # UA+Referer=站方浏览器播放本征头（2026-12-20 矩阵实测：带 Referer 无一受害、
                # dyttzyv/RY 系明显受益；LZ 只升不降），与站方可播性严格等价
                res = {"parse": 0, "playUrl": "", "url": direct,
                       "header": {"User-Agent": UA, "Referer": HOST + "/"}}
            else:
                res = {"parse": 1, "playUrl": "", "url": url,
                       "header": {"User-Agent": UA, "Referer": HOST + "/"}}
            _PLAY_CACHE[key] = (res, now)
            self.log("player %s -> %s" % (path, "direct" if direct else "parse1"))
            return res
        except Exception as e:
            try:
                self.log("player ERR", e)
            except Exception:
                pass
            try:
                return {"parse": 1, "playUrl": "", "url": HOST + "/",
                        "header": {"User-Agent": UA}}
            except Exception:
                return {"parse": 1, "playUrl": "", "url": "", "header": {}}
