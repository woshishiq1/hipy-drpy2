# coding=utf-8
"""
扁豆影院 www.hngqjc.com | TVBox Python 爬虫 (MacCMS a_0013 模板)
关键:
  - Cloudflare managed challenge: 用简单UA(curl/8.0)直接放行, 完整Chrome UA会触发Turnstile盾
  - 路由 /vodtype/{tid}.html(主/子分类) /vodshow/{12段}.html(筛选分页) /voddetail/{id}.html /vodplay/{id}-{sid}-{nid}.html
  - 主列表容器 video-film-list(24条/页), 必须避开顶部 swiper 推荐位(video-slide-list), 否则数量/顺序全错
  - 总数在 $(".ewave-total").text(数字) 里, 直接提取无需翻页统计
  - 12段筛选: 段2=class(拼音) 段3=by(hits/score/time) 段5=area 段9=page 段12=year
  - 详情: H1标题 + meta description简介 + player-from-box线路tab + ewave-playlist-N剧集(正序)
  - 播放: var player_aaaa={encrypt:0} 明文 m3u8 直链, parse:0 直接播
  - 短剧独立一级分类(tid=36), 不放电视剧
"""
import re
import sys
import json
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
                print("[hngqjc]", *a)
            except Exception:
                pass

    Spider = _BaseSpider


HOST = "https://www.hngqjc.com"
# 简单UA: 完整Chrome UA会触发Cloudflare Turnstile质询, curl/8.0等简单UA被直接放行
UA = "curl/8.0"
UA_BROWSER = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
DEFAULT_PIC = HOST + "/template/a_0013/assets/images/loading.png"

INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"

# 一级分类 (短剧独立一级, type36)
CLASSES = [
    {"type_id": "1",  "type_name": "电影"},
    {"type_id": "2",  "type_name": "电视剧"},
    {"type_id": "3",  "type_name": "综艺"},
    {"type_id": "4",  "type_name": "动漫"},
    {"type_id": "35", "type_name": "动画片"},
    {"type_id": "36", "type_name": "短剧"},
]

# 子分类 (站点"热播XX片"区块, 通过独立vodtype tid实现, 非筛选面板)
_SUBCLASS = {
    "1":  [("动作片", "6"), ("喜剧片", "7"), ("爱情片", "8"), ("科幻片", "9"),
           ("恐怖片", "10"), ("剧情片", "11"), ("战争片", "12"), ("纪录片", "24")],
    "2":  [("国产剧", "13"), ("香港剧", "14"), ("台湾剧", "15"), ("日本剧", "16"),
           ("泰国剧", "20"), ("韩国剧", "21"), ("欧美剧", "22"), ("海外剧", "23")],
    "3":  [("大陆综艺", "25"), ("港台综艺", "26"), ("日韩综艺", "27"), ("欧美综艺", "28")],
    "4":  [("国产动漫", "29"), ("日韩动漫", "30"), ("港台动漫", "31"),
           ("欧美动漫", "32"), ("海外动漫", "34")],
    "35": [],
    "36": [("女频恋爱", "37"), ("反转爽剧", "38"), ("年代穿越", "39"), ("脑洞悬疑", "40"),
           ("现代都市", "41"), ("古装仙侠", "42"), ("热血剧情", "43")],
}

# 类型class拼音映射 (MacCMS段2用拼音)
_CLASS_PINYIN = {
    "动作": "dongzuo", "喜剧": "xiju", "爱情": "aiqing", "科幻": "kehuan",
    "恐怖": "kongbu", "剧情": "juqing", "战争": "zhanzheng", "纪录": "jilu",
    "国产": "guochan", "香港": "xianggang", "台湾": "taiwan", "日本": "riben",
    "泰国": "taiguo", "韩国": "hanguo", "欧美": "oumei", "海外": "haiwai",
}
_AREAS = [{"n": "全部", "v": ""}] + [{"n": x, "v": x} for x in
          ["中国大陆", "美国", "日本", "韩国", "香港", "台湾", "英国", "法国"]]
_YEARS = [{"n": "全部", "v": ""}] + [{"n": str(y), "v": str(y)} for y in range(2026, 1999, -1)]
_SORTS = [{"n": "按更新", "v": "time"}, {"n": "按人气", "v": "hits"}, {"n": "按评分", "v": "score"}]

FILTERS = {}
for _c in CLASSES:
    _tid = _c["type_id"]
    _cls_vals = [{"n": "全部", "v": ""}] + [{"n": n, "v": v} for n, v in _SUBCLASS.get(_tid, [])]
    # 站点a_0013模板筛选面板只呈现: 分类(子分类) + 排序(按更新/人气/评分).
    # 无地区/年份面板 —— 保持与网站一致, 不暴露网站没有的筛选项.
    FILTERS[_tid] = [
        {"key": "class", "name": "分类", "value": _cls_vals},
        {"key": "by", "name": "排序", "value": _SORTS},
    ]


# ===================== 正则 =====================
# 卡片: /voddetail/{id}.html + data-original 海报 (覆盖分类页video-link / 搜索页detail-img-link)
_RE_CARD = re.compile(
    r'href="(/voddetail/\d+\.html)"[^>]*?title="([^"]*)"[\s\S]{0,400}?data-original="([^"]+)"',
    re.S | re.I)
_RE_CARD2 = re.compile(
    r'<a[^>]*href="(/voddetail/\d+\.html)"[^>]*>\s*<div[^>]*data-original="([^"]+)"[^>]*>[\s\S]{0,300}?</div>[\s\S]{0,300}?<h2[^>]*>([^<]+)</h2>',
    re.S | re.I)
# 备注 video-duration
_RE_DURATION = re.compile(
    r'href="(/voddetail/\d+\.html)"[\s\S]{0,500}?<div class="video-duration">([^<]*)</div>',
    re.S | re.I)
# 主列表容器 video-film-list
_RE_FILM_LIST = re.compile(
    r'<ul class="row video-list video-film-list[^"]*">([\s\S]*?)</ul>', re.S | re.I)
# 总数
_RE_TOTAL = re.compile(r'\.ewave-total"\)\.text\((\d+)\)')
# 末页
_RE_LASTPAGE = re.compile(r'/vodshow/[^"]*?(\d+)---\.html')

# 详情
_RE_H1 = re.compile(r'<h1[^>]*class="media-title[^"]*"[^>]*>([\s\S]*?)</h1>', re.I)
_RE_META_DESC = re.compile(r'<meta[^>]*name="description"[^>]*content="([^"]*)"', re.I)
# 元信息: 年份：<span>2026</span> / 类型：<span><a>反转爽</a></span> / <span>主演：未知</span>
def _meta_pat(label):
    return re.compile(
        label + r'[：:]\s*(?:<span[^>]*>\s*)?(?:<a[^>]*>\s*)?([^<]+)',  # 捕获到下一个'<'前全部文本
        re.I)
_RE_CAT = _meta_pat("类型")
_RE_ACTOR = _meta_pat("主演")
_RE_DIRECTOR = _meta_pat("导演")
_RE_YEAR = _meta_pat("年份")
_RE_AREA = _meta_pat("地区")
_RE_LANG = _meta_pat("语言")
_RE_INTRO_TEXT = re.compile(r'<li[^>]*>\s*<i class="fa fa-file-text-o[^"]*"></i>简介[：:]\s*([^<]+)</li>', re.I)
# 线路tab: data-target="#ewave-playlist-N">线路名</li>
_RE_TAB = re.compile(r'data-target="#(ewave-playlist-\d+)"[^>]*>([^<]+)</li>', re.I)
_RE_BLOCK = re.compile(
    r'id="(ewave-playlist-\d+)"[^>]*>([\s\S]*?)</div>\s*</div>\s*</div>', re.S | re.I)
_RE_EP = re.compile(r'<a href="(/vodplay/[^"]+)"[^>]*>([^<]+)</a>', re.I)
# 播放
_RE_PLAYER_AA = re.compile(r'var player_aaaa=(\{.*?\})</script>', re.S)
_RE_PLAYER_URL = re.compile(r'"url"\s*:\s*"([^"]+)"')


def _pinYin_or_raw(s):
    """中文类型名->拼音, 否则原样返回"""
    return _CLASS_PINYIN.get(s, s)


class Spider(Spider):

    def getName(self):
        return "扁豆影院"

    def init(self, extend=""):
        try:
            self.extend = json.loads(extend) if extend else {}
        except Exception:
            self.extend = {}
        self.site_url = (self.extend.get("site") or HOST).rstrip("/")
        self.headers = {
            "User-Agent": UA,  # 简单UA过Cloudflare
            "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9",
            "Referer": self.site_url + "/",
        }
        self._warmed = False
        self.log("init: site=%s" % self.site_url)

    def _warm_up(self):
        if self._warmed:
            return
        try:
            self._fetch(self.site_url + "/")
            self._warmed = True
        except Exception:
            pass

    def _fetch(self, url, timeout=20, headers=None, allow_redirects=True):
        """取数: L1标准fetch -> L2 requests直连(verify=False, 简单UA过CF).
        每步强制 utf-8 解码, 避免盾/中文页面乱码."""
        errs = []
        h = dict(self.headers)
        if headers:
            h.update(headers)
        # L1
        try:
            rsp = self.fetch(url, headers=h, timeout=timeout)
            text = rsp.text if hasattr(rsp, "text") else (
                rsp.content.decode("utf-8", "ignore") if hasattr(rsp, "content") else str(rsp))
            if text and "Just a moment" not in text and "请稍候" not in text:
                return text
            errs.append("L1:盾/空")
        except Exception as e:
            errs.append("L1:%s" % type(e).__name__)
        # L2 requests 直连
        try:
            import requests as _rq
            try:
                import urllib3 as _u3
                _u3.disable_warnings()
            except Exception:
                pass
            rsp = _rq.get(url, headers=h, timeout=timeout, verify=False,
                          allow_redirects=allow_redirects)
            rsp.encoding = "utf-8"  # 强制UTF-8, 防盾页面/中文乱码
            text = rsp.text if hasattr(rsp, "text") else rsp.content.decode("utf-8", "ignore")
            if text and "Just a moment" not in text and "请稍候" not in text:
                return text
            errs.append("L2:盾/空")
        except Exception as e:
            errs.append("L2:%s" % type(e).__name__)
        self.log("取数失败 %s -> %s" % (url[:80], "|".join(errs)))
        return ""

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

    def _extract_videos(self, html):
        """只从主列表 video-film-list 提取, 避开顶部swiper推荐位.
        搜索页无 video-film-list 时用 detail-search 区."""
        videos = []
        seen = set()
        if not html:
            return videos
        # 备注映射
        remarks = {}
        for href, rem in _RE_DURATION.findall(html):
            remarks[href] = self._clean(rem)[:20]

        scope = html
        m = _RE_FILM_LIST.search(html)
        if m:
            scope = m.group(1)  # 只取主列表区
        else:
            # 搜索页: 取 detail-search 区
            idx = html.find("detail-search")
            if idx > 0:
                scope = html[idx:]

        cards = _RE_CARD.findall(scope)
        for href, title, pic in cards:
            if href in seen:
                continue
            seen.add(href)
            videos.append({
                "vod_id": href,
                "vod_name": self._clean(title)[:100],
                "vod_pic": self._fix_url(pic) or DEFAULT_PIC,
                "vod_remarks": remarks.get(href, ""),
            })
        if not videos:
            # 兜底: 搜索页 detail-img-link 结构
            for href, pic, title in _RE_CARD2.findall(scope):
                if href in seen:
                    continue
                seen.add(href)
                videos.append({
                    "vod_id": href,
                    "vod_name": self._clean(title)[:100],
                    "vod_pic": self._fix_url(pic) or DEFAULT_PIC,
                    "vod_remarks": remarks.get(href, ""),
                })
        return videos

    def _page_count(self, html):
        if not html:
            return 1
        pages = _RE_LASTPAGE.findall(html)
        if pages:
            try:
                return max(int(p) for p in pages)
            except Exception:
                pass
        return 1

    def _total(self, html):
        m = _RE_TOTAL.search(html)
        return int(m.group(1)) if m else 0

    # ================= TVBox 接口 =================
    def homeContent(self, filter=False):
        return {"class": CLASSES, "filters": FILTERS}

    def homeVideoContent(self):
        self._warm_up()
        html = self._fetch(self.site_url + "/")
        videos = self._extract_videos(html)
        self.log("home: %d 条" % len(videos))
        return {"list": videos}

    def categoryContent(self, tid, pg, filter, extend):
        self._warm_up()
        page = int(pg) if pg else 1
        if isinstance(extend, str):
            try:
                extend = json.loads(extend)
            except Exception:
                extend = {}
        if not extend:
            extend = {}
        for k in list(extend.keys()):
            if extend[k] in ("", None, "全部"):
                del extend[k]

        # class 可以是子分类tid(如6=动作片) -> 直接用vodtype/{tid}
        real_tid = str(tid)
        cls = extend.get("class", "")
        if cls and cls.isdigit():
            real_tid = str(cls)

        area = extend.get("area", "")
        year = extend.get("year", "")
        by = extend.get("by", "")

        # 统一走 /vodshow/{12段}.html 标准片库列表(24条/页, 单一video-film-list).
        # 注意: /vodtype/{tid}.html 是首页式聚合页(多个video-film-list块+推荐位),
        # 用它会导致第1页只取到12条且总数/顺序错, 故分类与筛选都用 vodshow.
        parts = [""] * 12
        parts[0] = real_tid
        if cls and not cls.isdigit():
            parts[1] = urllib.parse.quote(_pinYin_or_raw(cls))  # 段2 class(拼音)
        if by:
            parts[2] = by  # 段3 排序 hits/score/time
        if area:
            parts[4] = urllib.parse.quote(area)  # 段5 area
        parts[8] = str(page)  # 段9 页码
        if year:
            parts[11] = str(year)  # 段12 年份
        url = "%s/vodshow/%s.html" % (self.site_url, "-".join(parts))
        has_filter = any([area, year, by, (cls and not cls.isdigit())])
        self.log("%s: %s" % ("filter" if has_filter else "category", url))
        html = self._fetch(url)

        videos = self._extract_videos(html)
        pagecount = self._page_count(html)
        total = self._total(html)
        self.log("  %d 条, 共%d页, 总%d部" % (len(videos), pagecount, total))

        # 空结果兜底: 去掉条件回退到该tid的标准片库首页
        if not videos and has_filter:
            p2 = [""] * 12
            p2[0] = real_tid
            p2[8] = str(page)
            u2 = "%s/vodshow/%s.html" % (self.site_url, "-".join(p2))
            h2 = self._fetch(u2)
            videos = self._extract_videos(h2)
            if videos:
                pagecount, total = self._page_count(h2), self._total(h2)
                self.log("  回退片库页: %d条" % len(videos))

        return {
            "list": videos, "page": page, "pagecount": pagecount,
            "limit": 24, "total": total if total else pagecount * 24,
        }

    def searchContent(self, key, quick, pg="1"):
        self._warm_up()
        page = int(pg) if pg else 1
        keyword = urllib.parse.quote(key)
        url = "%s/vodsearch/-------------.html?wd=%s&page=%d" % (
            self.site_url, keyword, page)
        self.log("search: %s" % url)
        html = self._fetch(url)
        videos = self._extract_videos(html)
        self.log("  %d 条" % len(videos))
        return {
            "list": videos, "page": page, "pagecount": self._page_count(html),
            "limit": 24, "total": self._total(html) or 999,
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
        if not html:
            return {"list": []}

        # 标题
        name = ""
        m = _RE_H1.search(html)
        if m:
            name = self._clean(m.group(1))
        if not name:
            m = re.search(r"<title>([^<]*)", html, re.S)
            if m:
                name = self._clean(m.group(1).split("_")[0])
        name = name or vod_id
        self.log("  name: %s" % name)

        # 简介 (过滤"暂无简介/敬请期待/暂无"等占位)
        content = ""
        m = _RE_INTRO_TEXT.search(html)
        if m:
            content = self._clean(m.group(1))
        if not content or "暂无" in content or "敬请期待" in content or "暂无简介" in content:
            content = ""
            m = _RE_META_DESC.search(html)
            if m:
                meta = self._clean(m.group(1))
                meta = re.sub(r"^.*?剧情[:：]", "", meta)
                if meta and "暂无简介" not in meta and "敬请期待" not in meta:
                    content = meta
        content = (INTRO_PREFIX + "\n" + content) if content else INTRO_PREFIX

        # 元信息 (网站 ul.desc: 主演/类型/导演/状态/年份/地区/语言/豆瓣/热度/更新)
        def _li_seg(label):
            idx = html.find(label + "：")
            if idx < 0:
                idx = html.find(label + ":")
            if idx < 0:
                return ""
            end = html.find("</li>", idx)
            return html[idx:end if end > idx else idx + 400]

        def _li_text(label):
            """取 <li> 中 label： 后的可见文本(去标签)"""
            idx = html.find(label + "：")
            if idx < 0:
                idx = html.find(label + ":")
            if idx < 0:
                return ""
            start = idx + len(label) + 1
            end = html.find("</li>", start)
            seg = html[start:end if end > start else start + 200]
            return self._clean(re.sub(r"<[^>]+>", "", seg))

        def _li_links(label):
            """取 <li> 中 label： 后所有 <a> 文本, 空格连接(演员是多个并列<a>)"""
            seg = _li_seg(label)
            if not seg:
                return ""
            names = [self._clean(x) for x in re.findall(r"<a[^>]*>([^<]+)</a>", seg)]
            return " ".join(n for n in names if n)

        def _valid(v):
            return "" if v in ("未知", "0.0分", "0", "暂无") else v

        actor = _valid(_li_links("主演"))       # 完整演员表(原正则只取第一个a)
        director = _valid(_li_text("导演"))
        cat = _valid(_li_text("类型"))
        year = _valid(_li_text("年份"))
        area = _valid(_li_text("地区"))
        lang = _valid(_li_text("语言"))
        status = _valid(_li_text("状态"))
        score = _valid(_li_text("豆瓣"))
        updated = _valid(_li_text("更新"))
        hits = _valid(_li_text("热度"))

        # 详情海报 (原代码固定返回loading占位图)
        pic = DEFAULT_PIC
        mp = re.search(r'class="detail-cover[^"]*"[^>]*data-original="([^"]+)"', html)
        if not mp:
            mp = re.search(r'class="detail-img"[^>]*>[\s\S]{0,300}?data-original="([^"]+)"', html)
        if not mp:
            mp = re.search(r'data-original="([^"]+\.(?:jpg|png|webp))"', html)
        if mp:
            pic = self._fix_url(mp.group(1))

        # 线路 + 剧集 (按tab顺序, 剧集正序)
        blocks = {}
        for pid, body in _RE_BLOCK.findall(html):
            blocks[pid] = body
        play_from, play_url = [], []
        for pid, line_name in _RE_TAB.findall(html):
            if line_name in play_from:
                continue
            body = blocks.get(pid, "")
            eps = _RE_EP.findall(body)
            if not eps:
                continue
            items = ["%s$%s" % (self._clean(n) or ("第%d集" % (i + 1)), self._fix_url(h))
                     for i, (h, n) in enumerate(eps)]
            play_from.append(self._clean(line_name))
            play_url.append("#".join(items))
        self.log("  线路: %s" % play_from)
        if not play_from:
            return {"list": []}

        # 备注行带上网站有的状态/更新/热度, 让壳子详情页能展示更多信息
        remark_bits = []
        if status:
            remark_bits.append(status)
        if updated:
            remark_bits.append("更新" + updated)
        if hits:
            remark_bits.append("热度" + hits)
        remark_bits.append("%d条线路" % len(play_from))
        remarks = " · ".join(remark_bits)

        return {"list": [{
            "vod_id": vod_id,
            "vod_name": name,
            "vod_pic": pic,
            "vod_content": content,
            "vod_actor": actor,
            "vod_director": director,
            "vod_class": cat,
            "vod_year": year,
            "vod_area": area,
            "vod_lang": lang,
            "vod_score": score,
            "vod_status": status,
            "vod_updated": updated,
            "vod_hits": hits,
            "vod_remarks": remarks,
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url),
        }]}

    # ================= 播放 =================
    def playerContent(self, flag, id, vipFlags):
        play_page = id if id.startswith("http") else self._fix_url(id)
        self.log("player: %s" % play_page)
        html = self._fetch(play_page, headers={"Referer": self.site_url + "/"})
        if not html:
            return {"parse": 1, "playUrl": "", "url": play_page, "header": {}}

        m = _RE_PLAYER_AA.search(html)
        url = ""
        if m:
            raw = m.group(1).replace("\\/", "/")
            try:
                d = json.loads(raw)
                encrypt = int(d.get("encrypt", 0))
                url = d.get("url", "")
                if encrypt == 1:
                    import base64
                    url = base64.b64decode(url).decode("utf-8", "ignore")
                elif encrypt == 2:
                    import base64
                    url = base64.b64decode(urllib.parse.unescape(url)).decode("utf-8", "ignore")
            except Exception:
                mu = _RE_PLAYER_URL.search(raw)
                url = mu.group(1) if mu else ""
        if not url:
            mu = _RE_PLAYER_URL.search(html)
            url = mu.group(1).replace("\\/", "/") if mu else ""

        if url and url.startswith("http"):
            self.log("  => 直链: %s" % url[:160])
            return {
                "parse": 0, "playUrl": "", "url": url,
                "header": {"User-Agent": UA_BROWSER, "Referer": self.site_url + "/"},
            }
        self.log("  => 未取得直链, 交嗅探")
        return {"parse": 1, "playUrl": "", "url": play_page,
                "header": {"User-Agent": UA_BROWSER, "Referer": self.site_url + "/"}}

    def localProxy(self, param):
        try:
            url = param.get("url", "") if isinstance(param, dict) else ""
            if not url:
                return [200, "image/jpeg", b"", ""]
            url = urllib.parse.unquote(url) if "%" in url else url
            url = self._fix_url(url)
            rsp = self.fetch(url, headers={"User-Agent": UA, "Referer": self.site_url + "/"}, timeout=15)
            ctype = rsp.headers.get("Content-Type", "image/jpeg")
            if not ctype.startswith("image/"):
                ctype = "image/jpeg"
            return [200, ctype, rsp.content, ""]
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
