# coding=utf-8
"""
可视影院 ketv.cc | TVBox Python 爬虫 (海洋CMS SEACMS conch 模板)
关键:
  - 路由: 分类 /s/{tid}-----------.html(12段), 详情 /v_{id}.html, 播放 /p/{id}-{sid}-{nid}.html
  - /s/ 片库页必须带 Referer, 否则 403 (LiteSpeed + CF)
  - 12段: [0]tid [1]地区 [2]排序(time/hits/score) [5]字母 [8]页码 [11]年份
  - 分类维度是切换子分类 tid(如 Action/Funny/china/cn...), 各分类不同
  - 数量实时: 直读页面内联 mac_total(网站"共有X个影片"实时精确值), 与网站逐字一致
  - 详情线路从网页 play_source_tab(alt=线路名) + content_playlist(DOM顺序) 取
  - 详情类型/主演/导演从网页 li.data 提取, 空格分隔与网站一致; 补 type_name 别名
  - 副标题 vodlist_sub(别名/外文名), 详情用 API 补 vod_sub
  - 播放 var player_aaaa encrypt=2: base64decode -> unquote -> m3u8, master 选最高带宽
  - 简介添加 INTRO_PREFIX
"""
import re
import sys
import json
import time
import base64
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
                print("[ketv]", *a)
            except Exception:
                pass

    Spider = _BaseSpider


HOST = "https://www.ketv.cc"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"
DEFAULT_PIC = HOST + "/template/conch/asset/img/loading.png"

# 一级分类(与网站主导航一致): 电影/连续剧/网络短剧/综艺/动漫/纪录片
# 注意: skit(网络短剧)在"全部分类"菜单内, 纳入一级分类
CLASSES = [
    {"type_id": "movie",       "type_name": "电影"},
    {"type_id": "series",      "type_name": "连续剧"},
    {"type_id": "skit",        "type_name": "网络短剧"},
    {"type_id": "variety",     "type_name": "综艺"},
    {"type_id": "anime",       "type_name": "动漫"},
    {"type_id": "documentary", "type_name": "纪录片"},
]

# 每个一级分类的"子分类"维度(切换 tid), 逐字抄自本站筛选面板
# 值为空表示"全部"(保持主 tid)
SUBCATS = {
    "movie": [
        ("全部", ""), ("动作片", "Action"), ("喜剧片", "Funny"),
        ("爱情片", "Lovestory"), ("科幻片", "Science"), ("恐怖片", "terrorist"),
        ("剧情片", "plot"), ("战争片", "war"),
    ],
    "series": [
        ("全部", ""), ("国产剧", "china"), ("香港剧", "hongkong"),
        ("韩国剧", "korea"), ("欧美剧", "eus"), ("日本剧", "japan"),
        ("台湾剧", "taiwan"), ("海外剧", "overseas"),
    ],
    "variety": [
        ("全部", ""), ("大陆", "cn"), ("日韩", "JapanKorea"),
        ("港台", "HongKongTaiwan"), ("欧美", "Eusa"),
    ],
    "anime": [
        ("全部", ""), ("国产", "chn"), ("日本", "jp"),
        ("欧美", "usa"), ("海外", "others"),
    ],
    # skit / documentary 无子分类维度
    "skit": [],
    "documentary": [],
}

# 地区维度: 只有 documentary 有(与网站一致)
# 注意: 电影不加地区行 —— 网站实际浏览路径 导航电影→聚合页(无面板)→子分类页
# (分类/年份/字母/排序, 无地区行), 与网站子分类页无条件一致
AREAS_DOC = [
    ("全部", ""), ("大陆", "大陆"), ("美国", "美国"), ("香港", "香港"),
    ("日本", "日本"), ("台湾", "台湾"), ("法国", "法国"), ("英国", "英国"),
    ("韩国", "韩国"), ("德国", "德国"), ("泰国", "泰国"), ("印度", "印度"),
    ("意大利", "意大利"), ("西班牙", "西班牙"), ("加拿大", "加拿大"),
    ("其他", "其他"),
]
AREAS = {
    "documentary": AREAS_DOC,
}

YEARS = [("全部", "")] + [(str(y), str(y)) for y in range(2024, 2007, -1)]
LETTERS = [("全部", "")] + [(chr(c), chr(c)) for c in range(ord('A'), ord('Z') + 1)] + [("0-9", "0-9")]
SORTS = [("按最新", "time"), ("按最热", "hits"), ("按评分", "score")]

# 每页60部; 数量/页数全部实时直读网站(mac_total+分页器), 无静态缓存
PAGE_LIMIT = 60
# 仅页面异常(无分页器且无mac_total)时的容错兜底, 正常请求不参与取值
SITE_PAGES = {"movie": 1423, "series": 613, "skit": 209,
              "variety": 118, "anime": 216, "documentary": 106}


def _mk_filters():
    out = {}
    for c in CLASSES:
        tid = c["type_id"]
        rows = []
        subs = SUBCATS.get(tid, [])
        if subs:
            rows.append({"key": "class", "name": "分类",
                         "value": [{"n": n, "v": v} for n, v in subs]})
        areas = AREAS.get(tid)
        if areas:
            rows.append({"key": "area", "name": "地区",
                         "value": [{"n": n, "v": v} for n, v in areas]})
        rows.append({"key": "year", "name": "年份",
                     "value": [{"n": n, "v": v} for n, v in YEARS]})
        rows.append({"key": "letter", "name": "字母",
                     "value": [{"n": n, "v": v} for n, v in LETTERS]})
        rows.append({"key": "sort", "name": "排序",
                     "value": [{"n": n, "v": v} for n, v in SORTS]})
        out[tid] = rows
    return out


FILTERS = _mk_filters()


# ===================== 正则 =====================
# 卡片: 列表页 <li class="vodlist_item...">, 搜索页 <li class="searchlist_item...">
_RE_CARD_LI = re.compile(r'<li class="(?:vodlist_item|searchlist_item)[^>]*>([\s\S]*?)</li>', re.S | re.I)
_RE_VHREF = re.compile(r'href="(/v_[A-Za-z0-9]+\.html)"', re.I)
_RE_DATA_ORIGINAL = re.compile(r'data-original="([^"]+)"', re.I)
_RE_PIC_TEXT = re.compile(r'class="pic_text[^"]*">([^<]*)<', re.I)
_RE_LIST_SUB = re.compile(r'class="vodlist_sub">([\s\S]*?)</p>', re.S | re.I)

_RE_PAGECOUNT = re.compile(r'共有\s*(\d+)\s*页')
# 页面内联实时精确总数: <script>$('.mac_total').html('14860');</script>
_RE_MAC_TOTAL = re.compile(r"\$\('\.mac_total'\)\.html\('(\d+)'\)")
_RE_PAGECNT2 = re.compile(r'第\s*(\d+)\s*页\s*/\s*共有\s*(\d+)\s*页')

# 详情
_RE_TITLE = re.compile(r'<h2 class="title">([\s\S]*?)</h2>', re.I)
_RE_PLAYER_AAAA = re.compile(r'var\s+player_aaaa\s*=\s*(\{[\s\S]*?\})\s*</script>', re.S)
_RE_DATA_ID = re.compile(r'data-id="(\d+)"', re.I)
_RE_STAR = re.compile(r'class="star_tips"[^>]*>\s*([\d.]+)', re.I)
_RE_CONTENT_DESC = re.compile(r'<div class="content_desc context[^"]*"[^>]*>\s*<span>([\s\S]*?)</span>', re.S | re.I)
_RE_CONTENT_FULL = re.compile(r'<div class="content_desc full_text[^"]*"[^>]*>\s*<span>([\s\S]*?)</span>', re.S | re.I)

# 详情元信息 <li class="data"> 区块
_RE_DATA_LIS = re.compile(r'<li class="data">([\s\S]*?)</li>', re.S | re.I)
_RE_YEAR = re.compile(r'年份：[\s\S]*?>(\d{4})</a>', re.S)
_RE_AREA = re.compile(r'地区：[\s\S]*?target="_blank">([^<]+)</a>', re.S)
_RE_STATUS = re.compile(r'状态：\s*<span[^>]*>([^<]+)</span>', re.S)
_RE_ACTOR = re.compile(r'主演：([\s\S]*?)(?:</li>|$)', re.S)
_RE_DIRECTOR = re.compile(r'导演：([\s\S]*?)(?:</li>|$)', re.S)
_RE_TYPE = re.compile(r'类型：([\s\S]*?)(?:</li>|$)', re.S)
_RE_A_HREF = re.compile(r'<a[^>]*>([^<]+)</a>', re.S)

# 线路 tab + 剧集
_RE_PLAY_TAB = re.compile(r'<div class="play_source_tab[^"]*"[^>]*>([\s\S]*?)</div>', re.S | re.I)
_RE_TAB_ALT = re.compile(r'alt="([^"]+)"', re.I)
# 每个线路块 play_list_box 内含 2 个 content_playlist ul(折叠版+完整版, 内容相同), 只取最后一个完整版
_RE_PLAYLIST_SPLIT = re.compile(r'<div class="play_list_box[^"]*"')
_RE_CONTENT_PLAYLIST = re.compile(r'<ul class="content_playlist[^"]*">([\s\S]*?)</ul>', re.S | re.I)
_RE_EP = re.compile(r'<a href="(/p/[^"]+\.html)"[^>]*>([^<]+)</a>', re.S | re.I)


class Spider(Spider):

    def getName(self):
        return "可视影院"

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
            "Referer": self.site_url + "/",
        }
        self.default_pic = DEFAULT_PIC
        self._api_cache = {}
        self._play_cache = {}
        self.log("init: site=%s" % self.site_url)

    # ---------- 网络 ----------
    def _fetch(self, url, timeout=20, headers=None):
        h = dict(self.headers)
        if headers:
            h.update(headers)
        try:
            rsp = self.fetch(url, headers=h, timeout=timeout)
            text = ""
            if hasattr(rsp, "text"):
                text = rsp.text or ""
            elif hasattr(rsp, "content"):
                text = rsp.content.decode("utf-8", "ignore")
            if not text:
                # 带 Referer 仍失败时重试一次
                try:
                    rsp = self.fetch(url, headers=h, timeout=timeout)
                    text = rsp.text if hasattr(rsp, "text") else ""
                except Exception:
                    pass
            return text
        except Exception as e:
            self.log("fetch FAIL %s -> %s" % (url, e))
            return ""

    def _api_get(self, numeric_id):
        """海洋CMS API: 补副标题 vod_sub / 完整元信息。失败返回 {}. 短请求带重试."""
        if not numeric_id:
            return {}
        if numeric_id in self._api_cache:
            return self._api_cache[numeric_id]
        url = "%s/api.php/provide/vod/?ac=detail&ids=%s" % (self.site_url, numeric_id)
        for _ in range(2):
            try:
                txt = self._fetch(url, timeout=12)
                if txt:
                    obj = json.loads(txt)
                    lst = obj.get("list") or []
                    if lst:
                        self._api_cache[numeric_id] = lst[0]
                        return lst[0]
            except Exception:
                pass
        return {}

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
        s = re.sub(r"<br\s*/?>", " ", s, flags=re.I)
        s = re.sub(r"<[^>]+>", "", s)
        try:
            import html as _html
            s = _html.unescape(s)
        except Exception:
            s = (s.replace("&nbsp;", " ").replace("\xa0", " ")
                  .replace("&amp;", "&").replace("&quot;", '"')
                  .replace("&#39;", "'").replace("&ldquo;", "“")
                  .replace("&rdquo;", "”"))
        s = re.sub(r"[ \t\r\f\v]+", " ", s)
        s = re.sub(r"\s{2,}", " ", s)
        return s.strip()

    # ---------- 列表提取 ----------
    def _extract_videos(self, html):
        videos = []
        seen = set()
        if not html:
            return videos
        for m in _RE_CARD_LI.finditer(html):
            block = m.group(1)
            mh = _RE_VHREF.search(block)
            if not mh:
                continue
            href = mh.group(1)
            if href in seen:
                continue
            seen.add(href)
            # 图片: 优先 data-original(避免默认占位图)
            mimg = _RE_DATA_ORIGINAL.search(block)
            pic = mimg.group(1) if mimg else ""
            pic = self._fix_url(pic) if pic else self.default_pic
            # 标题: 优先 title 属性(搜索页 a 内含 info_right span, 直接取文本会取到角标)
            title = ""
            mt = re.search(r'href="%s"[^>]*\btitle="([^"]+)"' % re.escape(href), block)
            if not mt:
                mt = re.search(r'\btitle="([^"]+)"', block)
            if mt:
                title = self._clean(mt.group(1))
            if not title:
                ma = re.search(r'href="%s"[^>]*>([\s\S]*?)</a>' % re.escape(href), block)
                if ma:
                    t = re.sub(r'<[^>]+>', '', ma.group(1))
                    title = self._clean(t)
            # 状态角标 pic_text (评分/更新集数)
            mp = _RE_PIC_TEXT.search(block)
            remarks = self._clean(mp.group(1)) if mp else ""
            # 副标题 vodlist_sub(别名/外文名)
            ms = _RE_LIST_SUB.search(block)
            sub = self._clean(ms.group(1)) if ms else ""
            videos.append({
                "vod_id": href,
                "vod_name": title[:100] or href,
                "vod_pic": pic,
                "vod_remarks": remarks,
                "vod_sub": sub,
            })
        return videos

    def _page_count(self, html, default=1):
        if not html:
            return default
        m = _RE_PAGECOUNT.search(html)
        if m:
            try:
                return int(m.group(1))
            except Exception:
                pass
        return default

    # ---------- 接口 ----------
    def homeContent(self, filter=False):
        return {"class": CLASSES, "filters": FILTERS}

    def homeVideoContent(self):
        html = self._fetch(self.site_url + "/")
        videos = self._extract_videos(html)
        return {"list": videos}

    def _build_url(self, tid, area, sort, letter, year, page):
        seg = [tid, "", "", "", "", "", "", "", "", "", "", ""]
        seg[1] = area or ""
        seg[2] = sort or ""
        seg[5] = letter or ""
        seg[8] = str(page) if page and page > 1 else ""
        seg[11] = year or ""
        return "%s/s/%s.html" % (self.site_url, "-".join(seg))

    def categoryContent(self, tid, pg, filter, extend):
        page = int(pg) if pg else 1
        if isinstance(extend, str):
            try:
                extend = json.loads(extend)
            except Exception:
                extend = {}
        extend = extend or {}

        cls = (extend.get("class") or "").strip()
        area = (extend.get("area") or "").strip()
        sort = (extend.get("sort") or "").strip()
        letter = (extend.get("letter") or "").strip()
        year = (extend.get("year") or "").strip()
        # 子分类切换 tid
        real_tid = cls if cls else tid
        # 地区中文需 urlencode
        area_enc = urllib.parse.quote(area) if area else ""

        url = self._build_url(real_tid, area_enc, sort, letter, year, page)
        self.log("category: %s" % url)
        html = self._fetch(url)

        videos = self._extract_videos(html)
        pagecount = self._page_count(html, default=SITE_PAGES.get(tid, 1))

        # 数量实时同步: 网站页面内联 mac_total 即"共有X个影片"的精确实时总数,
        # 与网站显示逐字一致(网站更新即变, 零缓存零静态表);
        # 无该标记时也纯实时兜底: pagecount(实时分页器) + 当页实际条数推算
        mtotal = _RE_MAC_TOTAL.search(html) if html else None
        if mtotal:
            total = int(mtotal.group(1))
        else:
            last = len(videos) if (page == pagecount and videos) else PAGE_LIMIT
            total = max(0, (pagecount - 1) * PAGE_LIMIT + last)

        self.log("  -> %d 条, 共%d页, total=%d" % (len(videos), pagecount, total))
        return {
            "list": videos, "page": page, "pagecount": pagecount,
            "limit": PAGE_LIMIT, "total": total,
        }

    def searchContent(self, key, quick, pg="1"):
        page = int(pg) if pg else 1
        kw = urllib.parse.quote(key)
        # 海洋CMS 搜索: /search/{kw}-------------.html (关键词后 13 个横杠, 共 14 段)
        seg = [kw] + [""] * 13
        if page > 1:
            seg[1] = str(page)
        url = "%s/search/%s.html" % (self.site_url, "-".join(seg))
        self.log("search: %s" % url)
        html = self._fetch(url)
        videos = self._extract_videos(html)
        pg2 = _RE_PAGECNT2.search(html) if html else None
        pagecount = int(pg2.group(2)) if pg2 else self._page_count(html, 1)
        mtotal = _RE_MAC_TOTAL.search(html) if html else None
        total = int(mtotal.group(1)) if mtotal else pagecount * PAGE_LIMIT
        return {"list": videos, "page": page, "pagecount": pagecount,
                "limit": PAGE_LIMIT, "total": total}

    def searchContentPage(self, key, quick, pg="1"):
        return self.searchContent(key, quick, pg)

    # ---------- 详情 ----------
    def detailContent(self, ids):
        if not ids:
            return {"list": []}
        vid = str(ids[0])
        page_url = vid if vid.startswith("http") else self._fix_url(vid)
        self.log("detail: %s" % page_url)
        html = self._fetch(page_url)
        if not html:
            return {"list": []}

        # 标题
        name = ""
        mt = _RE_TITLE.search(html)
        if mt:
            name = self._clean(mt.group(1))
        if not name:
            mt = re.search(r"<title>([^<]+)_", html)
            if mt:
                name = self._clean(mt.group(1))

        # 封面
        pic = self.default_pic
        mimg = _RE_DATA_ORIGINAL.search(html)
        if mimg:
            pic = self._fix_url(mimg.group(1))

        # 数字 id -> API 补元信息/副标题
        mid = _RE_DATA_ID.search(html)
        numeric_id = mid.group(1) if mid else ""
        api = self._api_get(numeric_id)

        # 副标题(别名): API vod_sub 优先, 网页卡片无则空
        sub = (api.get("vod_sub") or "").strip()

        # 元信息: 优先网页, 兜底 API
        year = ""
        area = ""
        actor = ""
        director = ""
        status = ""
        score = ""
        vclass = ""
        for li in _RE_DATA_LIS.finditer(html):
            blk = li.group(1)
            my = _RE_YEAR.search(blk)
            if my and not year:
                year = my.group(1)
            ma = _RE_AREA.search(blk)
            if ma and not area:
                area = self._clean(ma.group(1))
            if "类型：" in blk and not vclass:
                mtp = _RE_TYPE.search(blk)
                if mtp:
                    # 网站类型多个 <a> 以空格分隔: 家长里短 家庭纠葛 ...
                    vclass = " ".join(self._clean(x) for x in _RE_A_HREF.findall(mtp.group(1)))
            if "主演" in blk and not actor:
                mact = _RE_ACTOR.search(blk)
                if mact:
                    # 网站主演/导演以空格分隔(非逗号), 与网站完全一致
                    actor = " ".join(self._clean(x) for x in _RE_A_HREF.findall(mact.group(1)))
            if "导演" in blk and not director:
                mdir = _RE_DIRECTOR.search(blk)
                if mdir:
                    director = " ".join(self._clean(x) for x in _RE_A_HREF.findall(mdir.group(1)))
            mst = _RE_STATUS.search(blk)
            if mst and not status:
                status = self._clean(mst.group(1))
        ms = _RE_STAR.search(html)
        if ms:
            score = ms.group(1)

        if not year:
            year = api.get("vod_year", "") or ""
        if not area:
            area = api.get("vod_area", "") or ""
        if not actor:
            actor = api.get("vod_actor", "") or ""
        if not director:
            director = api.get("vod_director", "") or ""
        if not status:
            status = api.get("vod_remarks", "") or ""
        if not score:
            score = str(api.get("vod_score", "") or "")

        # 类型: 网页提取(空格分隔, 与网站一致), 兜底 API vod_class(逗号转空格)
        if not vclass:
            vclass = (api.get("vod_class", "") or "").replace(",", " ").replace("，", " ").strip()

        # 简介: 完整版优先(full_text > context), 兜底 API vod_content
        content = ""
        mc = _RE_CONTENT_FULL.search(html) or _RE_CONTENT_DESC.search(html)
        if mc:
            content = self._clean(mc.group(1))
        if not content:
            content = self._clean(api.get("vod_content", "") or "")
        if content:
            content = INTRO_PREFIX + "\n" + content
        else:
            content = INTRO_PREFIX

        # 线路 + 剧集(网页 DOM 顺序): 每个 play_list_box 取最后一个 content_playlist ul(完整版)
        play_from = []
        play_url = []
        mtab = _RE_PLAY_TAB.search(html)
        tab_names = _RE_TAB_ALT.findall(mtab.group(1)) if mtab else []
        boxes = _RE_PLAYLIST_SPLIT.split(html)[1:]
        for i, box in enumerate(boxes):
            uls = _RE_CONTENT_PLAYLIST.findall(box)
            if not uls:
                continue
            eps = _RE_EP.findall(uls[-1])
            # 去重(按 href), 保持顺序
            seen_ep = set()
            eps2 = []
            for h, n in eps:
                if h in seen_ep:
                    continue
                seen_ep.add(h)
                eps2.append((h, n))
            if not eps2:
                continue
            lname = tab_names[i] if i < len(tab_names) else ("线路%d" % (i + 1))
            play_from.append(lname)
            play_url.append("#".join("%s$%s" % (self._clean(n), self._fix_url(h)) for h, n in eps2))

        # 网页剧集为空时, 兜底 API vod_play_url(仅首线路)
        if not play_from and api.get("vod_play_url"):
            pf = api.get("vod_play_from", "线路1")
            pu = api.get("vod_play_url", "")
            play_from = [pf]
            play_url = [pu]

        if not play_from:
            return {"list": []}

        return {"list": [{
            "vod_id": vid,
            "vod_name": name,
            "vod_pic": pic,
            "vod_sub": sub,
            "vod_content": content,
            "vod_actor": actor,
            "vod_director": director,
            "vod_year": year,
            "vod_area": area,
            "vod_class": vclass,
            "vod_type": vclass,
            "type": vclass,
            "type_name": vclass,
            "vod_score": score,
            "vod_remarks": status or ("%d条线路" % len(play_from)),
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url),
        }]}

    # ---------- 播放 ----------
    def playerContent(self, flag, id, vipFlags):
        play_page = id if id.startswith("http") else self._fix_url(id)
        self.log("player: %s" % play_page)
        now = int(time.time())
        if play_page in self._play_cache:
            ts, res = self._play_cache[play_page]
            if now - ts < 600:
                return res

        html = self._fetch(play_page)
        api_url = ""
        ma = _RE_PLAYER_AAAA.search(html) if html else None
        if ma:
            try:
                obj = json.loads(ma.group(1))
                enc = obj.get("encrypt", 0)
                raw = obj.get("url", "")
                api_url = self._decode_url(raw, enc)
            except Exception as e:
                self.log("  player_aaaa parse fail: %s" % e)
        if not api_url:
            m = re.search(r'(https?://[^\"\'\s]+\.m3u8[^\"\'\s]*)', html or "")
            if m:
                api_url = m.group(1).replace("\\/", "/")

        self.log("  url: %s" % (api_url[:160] if api_url else "EMPTY"))

        if api_url:
            if api_url.startswith("//"):
                api_url = "https:" + api_url
            elif api_url.startswith("/"):
                api_url = self.site_url + api_url
            # master m3u8 选最高带宽子清单
            final = self._resolve_master(api_url, referer=play_page)
            res = {
                "parse": 0, "playUrl": "", "url": final,
                "header": {"User-Agent": UA, "Referer": self.site_url + "/"},
            }
            self._play_cache[play_page] = (now, res)
            return res

        # 兜底交壳子嗅探
        res = {"parse": 1, "playUrl": "", "url": play_page,
               "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}
        self._play_cache[play_page] = (now, res)
        return res

    def _decode_url(self, raw, enc):
        """海洋CMS encrypt: 0=明文 1=base64 2=base64(unescape)"""
        if not raw:
            return ""
        if enc == 0:
            return raw
        try:
            if enc == 2:
                b = base64.b64decode(raw + "=" * (-len(raw) % 4))
                s = b.decode("utf-8", "ignore")
                return urllib.parse.unquote(s)
            if enc == 1:
                b = base64.b64decode(raw + "=" * (-len(raw) % 4))
                return b.decode("utf-8", "ignore")
        except Exception:
            pass
        # 兜底: 尝试 unquote
        try:
            return urllib.parse.unquote(raw)
        except Exception:
            return raw

    def _resolve_master(self, url, referer=None):
        """若 url 是 master m3u8(含 EXT-X-STREAM-INF), 选 BANDWIDTH 最大的子清单转绝对."""
        try:
            txt = self._fetch(url, timeout=15, headers={"Referer": referer or (self.site_url + "/")})
            if "#EXTM3U" not in txt or "#EXT-X-STREAM-INF" not in txt:
                return url
            lines = [ln.strip() for ln in txt.split("\n") if ln.strip()]
            best_bw, best_sub = -1, ""
            for i, ln in enumerate(lines):
                if ln.startswith("#EXT-X-STREAM-INF"):
                    bw = 0
                    mb = re.search(r"BANDWIDTH=(\d+)", ln)
                    if mb:
                        bw = int(mb.group(1))
                    if i + 1 < len(lines) and not lines[i + 1].startswith("#"):
                        sub = lines[i + 1]
                        if bw > best_bw:
                            best_bw, best_sub = bw, sub
            if best_sub:
                if best_sub.startswith("http"):
                    return best_sub
                elif best_sub.startswith("/"):
                    return urllib.parse.urljoin(self.site_url + "/", best_sub)
                else:
                    return urllib.parse.urljoin(url, best_sub)
            return url
        except Exception:
            return url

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
            rsp = self.fetch(url, headers={"User-Agent": UA, "Referer": self.site_url + "/"}, timeout=15)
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
