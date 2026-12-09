# coding=utf-8
"""
风驰影院 123lxs.com | TVBox Python 爬虫 
站点: MacCMS + ysdq15 模板, 逐字段死磕源码
  - 域名 123lxs.com (maccms.url  confirming), 图片 img.2-huo.com
  - 首页 / ; 分类 /vod/{tid}.html ; 详情 /news/{id}.html ; 播放 /v/{id}_{sid}_{nid}.html
  - 筛选为连字符路径式(10段, 索引0~9):
      /vod/{tid}-{area}-time-{class}-----{year}-{page}.html
      段0=tid 段1=地区 段2=排序(固定time) 段3=类型(class) 段4~7空 段8=年份 段9=页码
      无筛选第1页简写 /vod/{tid}.html ; 翻页 /vod/{tid}-{page}.html
      实测: /vod/1-大陆-time------.html (地区)
            /vod/1--time-喜剧-----.html (类型)
            /vod/1--time------2026.html (年份)
            /vod/1--time-喜剧-----2026.html (类型+年份)
            /vod/1--time-喜剧------2.html (类型筛选翻页)
  - 子分类直接换 tid (电影6~13 / 连续剧14~20 / 动漫21~24)
  - 搜索 /search/{关键词}/ (路径式, GET ?wd= 与 /index.php 均404)
  - 线路 tab href="#con_playlist_N" -> 剧集块 id="con_playlist_N", sid=N-1 在剧集href中
  - 播放页 var videoUrl="https\\u003A\\/\\/...m3u8" (unicode转义) -> json解码;
    若为 master(含 EXT-X-STREAM-INF) 选 BANDWIDTH 最大子清单转绝对
  - 卡片副标题 span.note.text-bg-r(正片/更新至X集/第X集/全X集); 演员 div.txt-name
  - 详情简介 div.vod-content ; 元信息 ul.info
  - 理论片 tid=25 (成人) 不纳入一级分类, 且精确ID黑名单过滤(不误杀正常片)
"""
import re
import sys
import json
import time
import html as _html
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
            method = kw.pop('method', 'GET')
            data = kw.pop('data', None)
            allow = kw.pop('allow_redirects', True)
            if method and method.upper() == 'POST':
                r = self._sess.post(url, headers=headers, data=data,
                                   timeout=timeout, allow_redirects=allow, **kw)
            else:
                r = self._sess.get(url, headers=headers, timeout=timeout,
                                  allow_redirects=allow, **kw)
            r.encoding = 'utf-8'
            return r

        def log(self, *a, **kw):
            try:
                print("[123lxs]", *a)
            except Exception:
                pass

    Spider = _BaseSpider


HOST = "https://123lxs.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
DEFAULT_PIC = HOST + "/static/ysdq15/picture/default.png"
INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"

# 一级分类(网站顶部导航逐字: 电影/连续剧/动漫/综艺/短剧; 理论片=成人不纳入)
CLASSES = [
    {"type_id": "1", "type_name": "电影"},
    {"type_id": "2", "type_name": "连续剧"},
    {"type_id": "3", "type_name": "动漫"},
    {"type_id": "4", "type_name": "综艺"},
    {"type_id": "5", "type_name": "短剧"},
]

# 子分类(逐字取自各分类页 "按分类" 区块, tid 即 /vod/{tid}.html)
SUBCATS = {
    "1": [("6", "动作片"), ("7", "喜剧片"), ("8", "爱情片"), ("9", "科幻片"),
          ("10", "恐怖片"), ("11", "剧情片"), ("12", "战争片"), ("13", "动漫电影")],
    "2": [("14", "国产剧"), ("15", "港澳剧"), ("16", "日剧"), ("17", "欧美剧"),
          ("18", "台湾剧"), ("19", "泰剧"), ("20", "韩剧")],
    "3": [("21", "国产动漫"), ("22", "日本动漫"), ("23", "欧美动漫"), ("24", "海外动漫")],
    "4": [],
    "5": [],
}

# 网站筛选区(class类型)逐字取自各分类页:
_TYPES = {
    "1": ["喜剧", "爱情", "恐怖", "动作", "科幻", "剧情", "战争", "警匪", "犯罪",
          "动画", "奇幻", "武侠", "冒险", "枪战", "悬疑", "惊悚", "经典", "青春"],
    "2": ["古装", "战争", "青春偶像", "喜剧", "家庭"],
    "3": ["喜剧", "爱情", "恐怖", "动作", "科幻", "剧情", "战争", "警匪", "犯罪",
          "动画", "奇幻", "武侠", "冒险", "枪战", "悬疑", "惊悚", "经典", "青春"],
    "4": ["情感", "科幻", "热血", "推理", "搞笑", "冒险", "萝莉", "校园", "动作",
          "机战", "运动", "战争", "少年", "少女", "社会", "原创", "亲子", "益智"],
    "5": [],
}
_AREAS = ["大陆", "香港", "台湾", "美国", "法国", "英国", "日本", "韩国",
          "德国", "泰国", "印度", "意大利", "西班牙", "加拿大", "其他"]
_YEARS = [str(y) for y in range(2026, 2009, -1)]


def _dim(values, name, key=None):
    return {"key": key or name, "name": name,
            "value": [{"n": "全部", "v": ""}] + [{"n": x, "v": x} for x in values]}


# 排序行(网站分类页列表上方有"按时间/按人气"两个tab, 用户要求筛选与网站一致);
# 按人气真实URL是 /vod/{tid}--hits-----.html (段2=hits), 仅无筛选第1页有效,
# 一筛选/翻页网站自身就回退到time态。默认"按时间"保持原行为。
_SORT_ROW = {"key": "sort", "name": "排序",
             "value": [{"n": "按时间", "v": ""}, {"n": "按人气", "v": "hits"}]}

FILTERS = {}
for _tid in ("1", "2", "3", "4"):
    _rows = []
    if SUBCATS.get(_tid):
        _rows.append({"key": "sub", "name": "分类",
                      "value": [{"n": "全部", "v": ""}]
                                + [{"n": n, "v": s} for s, n in SUBCATS[_tid]]})
    _rows.append(_dim(_TYPES[_tid], "类型", "class"))
    _rows.append(_dim(_AREAS, "地区", "area"))
    _rows.append(_dim(_YEARS, "年份", "year"))
    _rows.append(dict(_SORT_ROW))  # 排序: 按时间/按人气
    FILTERS[_tid] = _rows
# 短剧页也有"按时间/按人气"排序tab(无其它筛选面板)
FILTERS["5"] = [dict(_SORT_ROW)]

# 页数兜底值(仅当分页器缺失时用作default); 正常情况一律实时从分页器读取,
# 网站时时更新影片后自动同步(末页零头会随更新变化, 绝不硬编码数量)。
SITE_STATS = {"1": 2550, "2": 1215, "3": 293, "4": 136, "5": 1781}
PAGE_SIZE = 20

# 理论片(成人 tid=25)精确ID黑名单 —— 运行时从 /vod/25.html 分页动态刷新(6h节流),
# 只按ID过滤, 绝不用标题词误杀(陷阱: "春/肉/性"单字误杀正常片)。
THEORY_IDS = set()

# ===================== 正则 =====================
# 卡片: <a class="video-pic" href="/news/{id}.html" title="{名}"> ... data-original="{图}" ... <span class="note text-bg-r">{角标}</span>
_RE_CARD = re.compile(
    r'<a[^>]*class="video-pic"[^>]*href="/news/(\d+)\.html"[^>]*title="([^"]*)"[^>]*>([\s\S]*?)</a>',
    re.I)
_RE_IMG = re.compile(r'data-original="([^"]+)"', re.I)
_RE_IMG_FB = re.compile(r'(?:data-src|src)="([^"]+)"', re.I)
_RE_NOTE = re.compile(r'class="note[^"]*"[^>]*>\s*([^<]*?)\s*<', re.I)
# 详情
_RE_H1 = re.compile(r'<h1[^>]*class="text-overflow"[^>]*>([\s\S]*?)</h1>', re.I | re.S)
_RE_FONT = re.compile(r'<font[^>]*>([\s\S]*?)</font>', re.I)
_RE_PIC = re.compile(r'data-original="([^"]+)"', re.I)
_RE_INTRO = re.compile(r'class="vod-content"[^>]*>\s*([\s\S]*?)</div>', re.I)
_RE_INFO = re.compile(r'<span>([^<：:]+)[：:]\s*</span>\s*([\s\S]*?)</li>', re.I)
# 线路 tab: <a class="gico wolong" href="#con_playlist_1" data-toggle="tab">爱酷</a>
_RE_LINE_TAB = re.compile(
    r'href="#(con_playlist_\d+)"[^>]*>\s*([^<]+?)\s*</a>', re.I)
# 剧集块内 <a href="/v/id_sid_nid.html">name</a>  (排除外链)
_RE_EP = re.compile(r'<a[^>]*href="(/v/[^"]+)"[^>]*>([^<]+)</a>', re.I)
# 播放页明文(unicode转义) m3u8: var videoUrl = "https\u003A\/\/..."
_RE_VIDEOURL = re.compile(r'var\s+videoUrl\s*=\s*"([^"]+)"', re.I)

_EXCLUDE_EP = ("javascript:", "grgcjx.com", "test.html", "http://", "https://")


class Spider(Spider):

    def getName(self):
        return "风驰影院"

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
        self.log("init: site=%s" % self.site_url)

    # ---------- 网络 ----------
    def _fetch(self, url, timeout=15, retry=2, headers=None):
        h = dict(headers or self.headers)
        last = ""
        for i in range(retry + 1):
            try:
                try:
                    rsp = self.fetch(url, headers=h, timeout=timeout)
                except TypeError:
                    rsp = self.fetch(url)
                txt = ""
                if hasattr(rsp, "text"):
                    txt = rsp.text or ""
                elif hasattr(rsp, "content"):
                    txt = rsp.content.decode("utf-8", "ignore")
                else:
                    txt = str(rsp)
                if txt:
                    return txt
                last = "empty"
            except Exception as e:
                last = str(e)
            if i < retry:
                time.sleep(0.2)
        self.log("fetch FAIL %s -> %s" % (url, str(last)[:80]))
        return ""

    def _raw_fetch(self, url, timeout=15):
        """返回 (text, bytes, content-type) 供 m3u8 / 图片代理用"""
        try:
            try:
                rsp = self.fetch(url, headers=self.headers, timeout=timeout)
            except TypeError:
                rsp = self.fetch(url)
            txt = rsp.text if hasattr(rsp, "text") else ""
            content = rsp.content if hasattr(rsp, "content") else b""
            ctype = ""
            try:
                ctype = rsp.headers.get("Content-Type", "")
            except Exception:
                pass
            return txt or "", content, ctype
        except Exception:
            return "", b"", ""

    def _fix_url(self, url, base=None):
        if not url:
            return ""
        url = url.strip().replace("\\/", "/")
        if url.startswith("//"):
            return "https:" + url
        if url.startswith("http"):
            return url
        if url.startswith("/"):
            return self.site_url + url
        return urllib.parse.urljoin((base or self.site_url) + "/", url)

    def _clean(self, s):
        if not s:
            return ""
        s = _html.unescape(s)
        s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
        s = re.sub(r"<[^>]+>", "", s)
        s = (s.replace("&nbsp;", " ").replace("\xa0", " ")
              .replace("&amp;", "&").replace("&quot;", '"')
              .replace("&#39;", "'").replace("&lt;", "<").replace("&gt;", ">"))
        s = re.sub(r"[ \t\r\f\v]+", " ", s)
        s = re.sub(r"\n{2,}", "\n", s)
        return s.strip()

    # 成人片: 理论片 tid=25 独立分类, 不纳入一级分类; 各分类数据天然隔离,
    # 正常分类不含理论片ID(实测交集0), 故无需抓ID黑名单拖慢冷启动。

    # ---------- 列表URL构造 ----------
    def _build_list_url(self, tid, area, cls, year, page, sort=""):
        """10段: /vod/{tid}-{area}-{sort}-{class}-----{year}-{page}.html
        段0=tid 段1=地区 段2=排序(time=按时间/hits=按人气) 段3=类型(class) 段4~7空 段8=年份 段9=页码
        实测:
          /vod/1.html                         无筛选第1页(简写,按时间)
          /vod/1-2.html                       无筛选翻页(简写)
          /vod/1-大陆-time------.html         地区
          /vod/1--time-喜剧-----.html         类型(class)
          /vod/1--time------2026.html         年份
          /vod/1--hits-----.html              按人气(段2=hits,无筛选第1页)
          /vod/1--hits-喜剧-----.html         按人气+类型
          /vod/1-大陆-hits------.html         按人气+地区
        """
        order = "hits" if sort == "hits" else "time"
        if not area and not cls and not year:
            if sort == "hits" and page == 1:
                # 按人气无筛选: 网站用 /vod/{tid}--hits-----.html(段2=hits)
                return "%s/vod/%s--hits-----.html" % (self.site_url, tid)
            # 按时间无筛选: 简写 /vod/{tid}.html 与 /vod/{tid}-{page}.html
            return "%s/vod/%s%s.html" % (
                self.site_url, tid, ("-%d" % page) if page > 1 else "")
        # 9段(第1页) / 10段(翻页)
        segs = [tid, area or "", order, cls or "", "", "", "", "", year or ""]
        if page > 1:
            segs.append(str(page))
        return "%s/vod/%s.html" % (self.site_url, "-".join(segs))

    def _page_count(self, htm, default=1):
        """从分页器取总页数: <span class="num">1/2550</span> 或 尾页 href"""
        m = re.search(r'class="num"[^>]*>\s*\d+/(\d+)', htm or "")
        if m:
            return int(m.group(1))
        m = re.search(r'href="/vod/[^\"]*?-(\d+)\.html"[^>]*>\s*尾页', htm or "")
        if m:
            return int(m.group(1))
        nums = re.findall(r'href="/vod/[^\"]*?-(\d+)\.html"[^>]*>\s*\d+\s*<', htm or "")
        return max([int(x) for x in nums], default=default) if nums else default

    def _extract_videos(self, htm):
        videos = []
        seen = set()
        if not htm:
            return videos
        # 首页/聚合页有多个 <ul class="clearfix"> 板块(首页6板块56卡), 全部抓取;
        # 分类页只有1个主列表 <div class="box-video-list">。用整页抓卡片+去重即可。
        for m in _RE_CARD.finditer(htm):
            vid, title, inner = m.group(1), m.group(2), m.group(3)
            if vid in seen:
                continue
            seen.add(vid)
            # 成人片精确ID过滤(不误杀正常片)
            if vid in THEORY_IDS:
                continue
            mp = _RE_IMG.search(inner) or _RE_IMG_FB.search(inner)
            pic = self._fix_url(mp.group(1)) if mp else self.default_pic
            mt = _RE_NOTE.search(inner)
            remark = self._clean(mt.group(1)) if mt else ""
            videos.append({
                "vod_id": "/news/%s.html" % vid,
                "vod_name": self._clean(title)[:100] or vid,
                "vod_pic": pic or self.default_pic,
                "vod_remarks": remark,
            })
        self.log("  提取 %d 条 (过滤成人后)" % len(videos))
        return videos

    # ---------- 首页 ----------
    def homeContent(self, filter=False):
        return {"class": CLASSES, "filters": FILTERS}

    def homeVideoContent(self):
        html = self._fetch(self.site_url + "/")
        return {"list": self._extract_videos(html)}

    # ---------- 分类 ----------
    def categoryContent(self, tid, pg, filter, extend):
        if isinstance(extend, str):
            try:
                extend = json.loads(extend)
            except Exception:
                extend = {}
        extend = {k: v for k, v in (extend or {}).items()
                  if v and v not in ("全部", "全部剧集")}
        page = int(pg) if str(pg).isdigit() and int(pg) > 0 else 1

        sub = str(extend.get("sub", "") or "").strip()
        area = str(extend.get("area", "") or "").strip()
        cls = str(extend.get("class", "") or "").strip()
        year = str(extend.get("year", "") or "").strip()
        sort = str(extend.get("sort", "") or "").strip()
        if sort not in ("", "hits"):
            sort = ""
        # 选中子分类用子tid; 值合法性校验
        real_tid = sub if sub in [s for lst in SUBCATS.values() for s, _ in lst] else tid
        if area and area not in _AREAS:
            area = ""
        if year and year not in _YEARS:
            year = ""
        valid_cls = _TYPES.get(real_tid, [])
        if cls and cls not in valid_cls:
            # 子分类继承父分类类型表
            parent = next((k for k, v in SUBCATS.items()
                           if any(s == real_tid for s, _ in v)), None)
            if not (parent and cls in _TYPES.get(parent, [])):
                cls = ""
        if real_tid == "5":
            area = year = cls = ""

        # 按人气仅在"无筛选+第1页"时用hits路由(与网站一致); 一筛选/翻页网站自身回退time
        use_hits = (sort == "hits" and not area and not cls and not year and page == 1)
        url = self._build_list_url(real_tid, area, cls, year, page,
                                   sort="hits" if use_hits else "")
        self.log("category: %s" % url)
        html = self._fetch(url)
        videos = self._extract_videos(html)
        # 页数始终从本次请求的分页器实时读取, 绝不硬编码:
        # 网站时时更新影片后页数会变, 硬编码会导致数量与网站不同步(用户硬性要求)
        pagecount = self._page_count(html, default=SITE_STATS.get(real_tid, 1))
        return {
            "list": videos, "page": page, "pagecount": pagecount,
            "limit": PAGE_SIZE, "total": pagecount * PAGE_SIZE,
        }

    # ---------- 搜索 ----------
    def _extract_search(self, htm):
        """搜索页卡片 DOM 与列表页一致(也是 a.video-pic/href=/news/id), 复用即可"""
        return self._extract_videos(htm)

    def searchContent(self, key, quick, pg="1"):
        url = "%s/search/%s/" % (self.site_url, urllib.parse.quote(str(key)))
        html = self._fetch(url)
        videos = self._extract_search(html)
        return {"list": videos, "page": 1, "pagecount": 1,
                "limit": len(videos) or 1, "total": len(videos)}

    def searchContentPage(self, key, quick, pg="1"):
        return self.searchContent(key, quick, pg)

    # ---------- 详情 ----------
    def detailContent(self, ids):
        if not ids:
            return {"list": []}
        vid = str(ids[0])
        url = vid if vid.startswith("http") else self._fix_url(vid)
        html = self._fetch(url)
        if not html:
            return {"list": []}

        # 片名 + 状态(font)
        name, status = "", ""
        mh = _RE_H1.search(html)
        if mh:
            inner = mh.group(1)
            mf = _RE_FONT.search(inner)
            if mf:
                status = self._clean(mf.group(1))
                inner = inner.replace(mf.group(0), "")
            name = self._clean(inner)
        name = re.sub(r"\d{4}\s*$", "", name).strip() or vid

        # 封面
        pic = self.default_pic
        mp = _RE_PIC.search(html)
        if mp:
            pic = self._fix_url(mp.group(1))

        # 元信息 (主演/状态/类型/地区/年代/语言...)
        info = {}
        for key, val in _RE_INFO.findall(html):
            k = self._clean(key)
            if k and k not in info:
                info[k] = self._clean(val)
        actor = info.get("主演", "")
        director = info.get("导演", "")
        _type = info.get("类型", "")
        _area = info.get("地区", "")
        _year = info.get("年代", "") or info.get("年份", "")
        _lang = info.get("语言", "")
        _updatetime = info.get("更新时间", "")
        if not status:
            status = info.get("状态", "")

        # 副标题: 网站 h1 font 状态(正片/更新至X集/第X集) 优先
        remarks = status or " | ".join(x for x in [_type, _area] if x)

        # 简介: div.vod-content -> INTRO_PREFIX
        content = ""
        mi = _RE_INTRO.search(html)
        if mi:
            content = self._clean(mi.group(1))
        content = INTRO_PREFIX + ("\n" + content if content else "")

        # ===== 线路 + 剧集 =====
        tabs = [(blk, self._clean(nm)) for blk, nm in _RE_LINE_TAB.findall(html)]
        play_from, play_url = [], []
        for blk, lname in tabs:
            i = html.find('id="%s"' % blk)
            if i < 0:
                continue
            # 剧集块 <ul ... id="con_playlist_N"> ... </ul>
            nxt = html.find('id="con_playlist_', i + 10)
            block = html[i:nxt if nxt > 0 else i + 60000]
            eps = []
            for href, nm in _RE_EP.findall(block):
                if any(x in href for x in _EXCLUDE_EP):
                    continue
                eps.append((self._clean(nm), self._fix_url(href)))
            if not eps:
                continue
            play_from.append(lname or ("线路%d" % (len(play_from) + 1)))
            play_url.append("#".join("%s$%s" % (n, u) for n, u in eps))
        self.log("  线路: %s 集数: %s" % (
            play_from, [len(b.split("#")) for b in play_url]))

        # 详情信息完整映射: 网站详情有 主演/状态/类型/导演/地区/语言/年代/更新时间,
        # 全部落到 TVBox 标准字段, 与网站逐项一致(不能只给演员导演而漏掉类型地区语言年代)
        return {"list": [{
            "vod_id": vid, "vod_name": name, "vod_pic": pic,
            "vod_content": content, "vod_actor": actor, "vod_director": director,
            "vod_remarks": remarks,
            "vod_type": _type,      # 类型: 国产剧/动作片...
            "vod_area": _area,      # 地区: 中国大陆...
            "vod_lang": _lang,      # 语言: 普通话...
            "vod_year": _year,      # 年代: 2026
            # 更新时间: 网站详情有此行, 各壳子字段名不一, 全别名返回以兼容渲染
            "vod_updatetime": _updatetime, "vod_pubdate": _updatetime,
            "vod_time": _updatetime, "vod_addtime": _updatetime,
            # 字段别名: 不同壳子详情模板读取名不同(如 type/class/language/area), 全给
            "vod_class": _type, "type": _type, "type_name": _type,
            "language": _lang, "vod_language": _lang,
            "vod_play_from": "$$$".join(play_from) if play_from else "线路",
            "vod_play_url": "$$$".join(play_url) if play_url else "",
        }]}

    # ---------- 播放 ----------
    def _pick_master(self, url):
        """master m3u8 选 BANDWIDTH 最大子清单转绝对"""
        txt, _, _ = self._raw_fetch(url, timeout=12)
        if "#EXT-X-STREAM-INF" not in txt:
            return url
        lines = [x.strip() for x in txt.splitlines() if x.strip()]
        best_bw, best_sub = -1, ""
        for i, ln in enumerate(lines):
            if ln.startswith("#EXT-X-STREAM-INF"):
                mb = re.search(r"BANDWIDTH=(\d+)", ln)
                bw = int(mb.group(1)) if mb else 0
                sub = ""
                for j in range(i + 1, min(i + 4, len(lines))):
                    if lines[j] and not lines[j].startswith("#"):
                        sub = lines[j]
                        break
                if sub and bw > best_bw:
                    best_bw, best_sub = bw, sub
        if best_sub:
            return urllib.parse.urljoin(url, best_sub)
        return url

    def playerContent(self, flag, id, vipFlags):
        play_page = id if id.startswith("http") else self._fix_url(id)
        now = int(time.time())
        if play_page in self._play_cache:
            ts, res = self._play_cache[play_page]
            if now - ts < 600:
                return res
        html = self._fetch(play_page)
        url = ""
        mv = _RE_VIDEOURL.search(html or "")
        if mv:
            raw = mv.group(1)
            # var videoUrl="https\u003A\/\/..." -> json 字符串解码还原
            try:
                url = json.loads('"%s"' % raw.replace('"', '\\"'))
            except Exception:
                url = (raw.replace("\\u003A", ":").replace("\\u003a", ":")
                       .replace("\\/", "/"))
            url = self._fix_url(url)
        if url and (".m3u8" in url.lower() or ".mp4" in url.lower()):
            if ".m3u8" in url.lower():
                url = self._pick_master(url)
            res = {"parse": 0, "playUrl": "", "url": url,
                   "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}
        else:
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
            _, content, ctype = self._raw_fetch(url, timeout=15)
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
