# coding=utf-8
"""
66影视 www.xaxhj.com | TVBox Python 爬虫 
站点: MacCMS V10 + stui(A001/xaxhj) 模板
关键:
  - 5 分类: 电影1/电视剧2/综艺3/动漫4/短剧26
  - 筛选: 类型(独立 vodtype tid 替换) / 地区 / 年份
  - 12段11横杠路由 /vodshow/{tid}-{area}-{by}-{class}-{lang}-{}-{}-{}-{page}-{}-{year}.html
  - show 页明文 "共检索到\"N\"条结果"; 筛选时该数是分类总数, 精确数=(pagecount-1)*12+末页零头
  - 卡片副标题取 pic-text 状态角标(更新至第X集/HD中字), 排除 pic-text1 分类角标
  - 详情线路 tab 按 href="#playlistN" 与剧集 playlist 对应 (DOM 顺序不等于网站线路顺序)
  - 播放 var player_aaaa={...} 的 url 即明文 m3u8 (括号配对提取 JSON)
  - 简介添加指定前缀 INTRO_PREFIX
  - 站点 https 常超时, 优先走 http; 全程重试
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
            allow = kw.pop('allow_redirects', True)
            method = kw.pop('method', 'GET')
            data = kw.pop('data', None)
            if method == 'POST':
                r = self._sess.post(url, headers=headers, data=data,
                                    timeout=timeout, allow_redirects=allow, **kw)
            else:
                r = self._sess.get(url, headers=headers,
                                   timeout=timeout, allow_redirects=allow, **kw)
            r.encoding = 'utf-8'
            return r

        def log(self, *a, **kw):
            try:
                print("[xaxhj]", *a)
            except Exception:
                pass

    Spider = _BaseSpider


HOST = "https://www.xaxhj.com"
# 站点 https 常超时, http 更稳; 可通过 ext 覆盖
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
DEFAULT_PIC = HOST + "/template/xaxhj/statics/img/load.jpg"

INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"

CLASSES = [
    {"type_id": "1", "type_name": "电影"},
    {"type_id": "2", "type_name": "电视剧"},
    {"type_id": "3", "type_name": "综艺"},
    {"type_id": "4", "type_name": "动漫"},
    {"type_id": "26", "type_name": "短剧"},
]

# 各分类"类型"子维度(独立 vodtype tid) —— 逐字取自各 list 页筛选区
_SUBTYPE_MAP = {
    "1": [("动作片", "6"), ("喜剧片", "7"), ("爱情片", "8"), ("科幻片", "9"),
          ("恐怖片", "10"), ("剧情片", "11"), ("战争片", "12"), ("纪录片", "24")],
    "2": [("美剧", "20"), ("韩剧", "13"), ("日剧", "14"),
          ("泰剧", "15"), ("港剧", "16"), ("国产剧", "25")],
    "3": [], "4": [], "26": [],
}
# 地区(area)选项 —— 逐字取自各 list 页筛选区
_AREA_MAP = {
    "1": ["大陆", "香港", "台湾", "美国", "法国", "英国", "日本", "韩国",
          "德国", "泰国", "印度", "意大利", "西班牙", "加拿大", "其他"],
    "2": ["内地", "韩国", "香港", "台湾", "日本", "美国", "泰国", "英国", "新加坡", "其他"],
    "3": ["内地", "港台", "日韩", "欧美"],
    "4": ["国产", "日本", "欧美", "其他"],
    "26": [],
}
_YEARS_22 = [str(y) for y in range(2021, 1999, -1)]
_YEARS_12 = [str(y) for y in range(2021, 2009, -1)]
_YEAR_MAP = {
    "1": _YEARS_12, "2": _YEARS_22, "3": _YEARS_22, "4": _YEARS_22, "26": [],
}
_SORTS = [{"n": "时间", "v": "time"}, {"n": "人气", "v": "hits"}, {"n": "评分", "v": "score"}]
# 语言维度 —— 各分类 vodshow 页统一为这7项
_LANGS = ["国语", "英语", "粤语", "闽南语", "韩语", "日语", "其它"]

def _opts(names):
    return [{"n": "全部", "v": ""}] + [{"n": x, "v": x} for x in names]

FILTERS = {}
for _c in CLASSES:
    _tid = _c["type_id"]
    # 短剧(26): 网站 list/26 只有空的 按类型/地区/年份 占位, 无语言/排序行
    #          无有效筛选项 -> TVBox 侧不加任何筛选行
    if _tid == "26":
        FILTERS[_tid] = []
        continue
    _rows = []
    if _SUBTYPE_MAP.get(_tid):
        _rows.append({"key": "subtype", "name": "类型",
                      "value": [{"n": "全部", "v": ""}] +
                               [{"n": n, "v": v} for n, v in _SUBTYPE_MAP[_tid]]})
    if _AREA_MAP.get(_tid):
        _rows.append({"key": "area", "name": "地区", "value": _opts(_AREA_MAP[_tid])})
    if _YEAR_MAP.get(_tid):
        _rows.append({"key": "year", "name": "年份", "value": _opts(_YEAR_MAP[_tid])})
    _rows.append({"key": "lang", "name": "语言", "value": _opts(_LANGS)})
    _rows.append({"key": "by", "name": "排序", "value": _SORTS})
    FILTERS[_tid] = _rows

# ===================== 正则 =====================
_RE_CARD = re.compile(
    r'href="(/product/\d+\.html)"[^>]*title="([^"]*)"[^>]*data-original="([^"]+)"', re.I)
_RE_CARD_IMG = re.compile(r'data-original="([^"]+)"', re.I)
# 精确匹配状态角标 pic-text(更新至第X集/HD中字), 排除分类角标 pic-text1
_RE_CARD_TAG = re.compile(r'class="pic-text\s[^"]*"><b>([^<]+)</b>', re.I)
_RE_TOTAL = re.compile(r'共检索到.{0,5}?(\d+).{0,5}?条结果', re.S)
_RE_PAGECUR = re.compile(r'<a>(\d+)/(\d+)</a>')
_RE_PAGEURL = re.compile(r'/vodshow/[^"]*?/page/(\d+)\.html|page=(\d+)|/list/\d+-(\d+)\.html', re.I)  # 兜底兼容 list/{tid}-{总页数}.html
_RE_H1 = re.compile(r'<h1[^>]*>([\s\S]*?)</h1>', re.I)
_RE_LINE_TAB = re.compile(r'href="#(playlist\d+)"[^>]*>([^<]+)</a>', re.I)
_RE_PLAYLIST = re.compile(r'id="(playlist\d+)"[^>]*>\s*<ul[^>]*>([\s\S]*?)</ul>', re.I)
# 剧集名取 <a> 可见文本(网站显示"第01集"), title 属性是带片名的提示(不能当剧集名)
_RE_EP = re.compile(r'href="([^"]+)"[^>]*>([^<]+)</a>', re.I)
_RE_PLAYER = re.compile(r'var player_aaaa\s*=\s*(\{)', re.I)
_RE_META = re.compile(r'(类型|地区|年份|状态|导演|主演|更新)：([\s\S]*?)(?:</p>|<br|</div>)', re.I)
_RE_INTRO_FULL = re.compile(r'<span class="detail-content"[^>]*>([\s\S]*?)</span>', re.I)
_RE_INTRO_SKETCH = re.compile(r'<span class="detail-sketch">([\s\S]*?)</span>', re.I)


class Spider(Spider):

    def getName(self):
        return "66影视"

    def init(self, extend=""):
        try:
            self.extend = json.loads(extend) if extend else {}
        except Exception:
            self.extend = {}
        site = self.extend.get("site") or HOST
        # 默认用网站真实协议(https,真机秒开); fetch失败会自动降级http并记住, 适配特殊网络环境
        self.site_url = site.rstrip("/")
        self._scheme = "https" if self.site_url.startswith("https") else "http"
        self.headers = {
            "User-Agent": UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            "Referer": self.site_url + "/",
            "Upgrade-Insecure-Requests": "1",
        }
        self.default_pic = DEFAULT_PIC
        self._play_cache = {}
        self.log("init: site=%s" % self.site_url)

    # ---------- 网络: 带重试 ----------
    def _switch_scheme(self, url):
        if url.startswith("https://"):
            return "http://" + url[8:]
        if url.startswith("http://"):
            return "https://" + url[7:]
        return url

    def _fetch(self, url, timeout=12, headers=None, retry=3):
        h = dict(self.headers)
        if headers:
            h.update(headers)
        # 按已记住的协议优先; 失败则切另一协议, 成功后记住(真机https秒开, 特殊网络降级http)
        primary = url if (url.startswith(self._scheme + "://")) else self._switch_scheme(url)
        alt = self._switch_scheme(primary)
        last = ""
        for u in (primary, alt):
            for i in range(retry):
                try:
                    rsp = self.fetch(u, headers=h, timeout=timeout)
                    if hasattr(rsp, "text"):
                        txt = rsp.text or ""
                    elif hasattr(rsp, "content"):
                        txt = rsp.content.decode("utf-8", "ignore")
                    else:
                        txt = str(rsp)
                    if txt:
                        self._scheme = "https" if u.startswith("https://") else "http"
                        return txt
                    last = "empty"
                except Exception as e:
                    last = str(e)
                if i < retry - 1:
                    time.sleep(0.2)
            self.log("fetch 协议切换 %s -> %s" % (u.split("/")[0], last))
        self.log("fetch FAIL %s -> %s" % (url, last))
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
        s = re.sub(r"[ \t\r\f\v]+", " ", s)
        s = re.sub(r"\n{2,}", "\n", s)
        return s.strip()

    def _extract_videos(self, html):
        videos = []
        seen = set()
        if not html:
            return videos
        for m in _RE_CARD.finditer(html):
            href, name, pic = m.group(1), self._clean(m.group(2)), m.group(3)
            if href in seen:
                continue
            seen.add(href)
            seg = html[m.end():m.end() + 300]
            mt = _RE_CARD_TAG.search(seg)
            sub = self._clean(mt.group(1)) if mt else ""
            videos.append({
                "vod_id": href,
                "vod_name": name or href.split("/")[-1].split(".")[0],
                "vod_pic": self._fix_url(pic) or self.default_pic,
                "vod_remarks": sub,
            })
        return videos

    def _page_info(self, html):
        total, pagecount = 0, 1
        if not html:
            return total, pagecount
        mt = _RE_TOTAL.search(html)
        if mt:
            total = int(mt.group(1))
        mp = _RE_PAGECUR.search(html)
        if mp:
            pagecount = int(mp.group(2))
        else:
            pgs = [int(x) for p in _RE_PAGEURL.findall(html) for x in p if x]
            if pgs:
                pagecount = max(pgs)
        return total, pagecount

    # ---------- show 页 URL (12段 MacCMS 路由) ----------
    def _build_show_url(self, tid, page, extend):
        e = extend or {}
        seg = [""] * 12
        seg[0] = str(tid)
        seg[1] = urllib.parse.quote(str(e.get("area", "")))
        by = e.get("by", "")
        seg[2] = urllib.parse.quote(str(by)) if by else ""  # 时间=time/人气=hits/评分=score
        seg[4] = urllib.parse.quote(str(e.get("lang", "")))  # 语言位(第5段)
        seg[11] = urllib.parse.quote(str(e.get("year", "")))
        if page and page > 1:
            seg[8] = str(page)
        return "%s/vodshow/%s.html" % (self.site_url, "-".join(seg))

    def _show_html(self, tid, page, extend, force_show=False):
        """无任何筛选走 list 直达; 有筛选(含子类/语言/地区/年份/排序)走 vodshow."""
        no_filter = not extend and not force_show
        if no_filter:
            vurl = "%s/list/%s%s.html" % (
                self.site_url, tid, ("-" + str(page)) if page and page > 1 else "")
            html = self._fetch(vurl)
            if html and "product/" in html:
                return html
            # 回退 vodtype
            vurl2 = "%s/vodtype/%s%s.html" % (
                self.site_url, tid, ("-" + str(page)) if page and page > 1 else "")
            html = self._fetch(vurl2)
            if html and "product/" in html:
                return html
        url = self._build_show_url(tid, page, extend)
        return self._fetch(url)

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
            try:
                extend = json.loads(extend)
            except Exception:
                extend = {}
        extend = {k: v for k, v in (extend or {}).items()
                  if v and v not in ("全部", "全部剧集")}
        # "类型"子维度(独立 tid) 替换 tid, 但必须走 vodshow 才是网站的"最新"排序
        subtype = extend.pop("subtype", "")
        has_subtype = bool(subtype and str(subtype).isdigit())
        if has_subtype:
            tid = str(subtype)
        force_show = has_subtype  # 选了子分类即视为筛选态, 走 vodshow
        html = self._show_html(tid, page, extend, force_show=force_show)
        videos = self._extract_videos(html)
        total, pagecount = self._page_info(html)
        no_filter = not extend and not force_show
        # 规律: 子分类(subtype替换tid)明文total即精确值; 纯条件筛选(年份/地区/语言/排序)
        #       明文是分类总数, 真实数=(pagecount-1)*12+末页零头
        pure_filter = bool(extend) and not has_subtype
        if pure_filter and pagecount > 1 and total > pagecount * 12:
            per = 12
            if page == pagecount:
                last_count = len(videos)
            else:
                last_html = self._show_html(tid, pagecount, extend, force_show=force_show)
                last_count = len(self._extract_videos(last_html)) if last_html else 0
            total = (pagecount - 1) * per + (last_count if last_count else 1)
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
        if page <= 1:
            url = "%s/vodsearch/-------------.html?wd=%s" % (self.site_url, kw)
        else:
            url = "%s/vodsearch/---------%d----.html?wd=%s" % (self.site_url, page, kw)
        html = self._fetch(url)
        videos = self._extract_videos(html)
        total, pagecount = self._page_info(html)
        return {"list": videos, "page": page, "pagecount": max(1, pagecount),
                "limit": 12, "total": int(total) if total else len(videos) * max(1, page)}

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

        name = ""
        m = _RE_H1.search(html)
        if m:
            name = self._clean(m.group(1))
        if not name:
            mt = re.search(r"<title>(.*?)</title>", html, re.S)
            if mt:
                name = self._clean(mt.group(1).split("_")[0].split("-")[0])

        pic = self.default_pic
        mp = re.search(r'data-original="([^"]+)"', html)
        if mp:
            pic = self._fix_url(mp.group(1)) or self.default_pic

        # 简介: 优先完整 detail-content, 回退 detail-sketch
        intro = ""
        mi = _RE_INTRO_FULL.search(html)
        if mi:
            intro = self._clean(mi.group(1))
        if not intro:
            ms = _RE_INTRO_SKETCH.search(html)
            if ms:
                intro = self._clean(ms.group(1))
        content = (INTRO_PREFIX + "\n" + intro) if intro else INTRO_PREFIX

        # 元信息
        meta = {}
        for k, v in _RE_META.findall(html):
            key = self._clean(k)
            if key not in meta:
                meta[key] = self._clean(v)

        def _all_a(key):
            out = []
            for mk, seg in re.findall(
                    r'(%s)：([\s\S]*?)(?:</p>|<br|</div>)' % key, html, re.I):
                out += [self._clean(x) for x in re.findall(r'<a[^>]*>([^<]+)</a>', seg)]
            return [x for x in out if x]

        director = " ".join(_all_a("导演")) or meta.get("导演", "")
        actor = ", ".join(_all_a("主演")) or meta.get("主演", "")

        # 副标题: 网站信息区 状态 | 类型/地区/年份整行 | 更新 (简介不动)
        # 注意: 网站把"类型/地区/年份"写在同一行 <p>, _RE_META 的"类型"值已含整行,
        #       不要再单独拼地区/年份, 否则重复。
        parts = []
        if meta.get("状态"):
            parts.append(meta["状态"])
        if meta.get("类型"):
            parts.append(meta["类型"])
        if meta.get("更新"):
            parts.append("更新:" + meta["更新"])
        remarks = " | ".join(parts)

        # 线路 + 剧集: 按 tab 的 href 对应, 保持网站线路顺序
        tab_order = [(n, pid) for pid, n in _RE_LINE_TAB.findall(html)]
        playlists = {}
        for pid, ul in _RE_PLAYLIST.findall(html):
            eps = [(self._clean(n), self._fix_url(h)) for h, n in _RE_EP.findall(ul)]
            if eps:
                playlists[pid] = eps
        play_from, play_url = [], []
        used = set()
        for lname, pid in tab_order:
            if pid in playlists and pid not in used:
                used.add(pid)
                play_from.append(lname or pid)
                play_url.append("#".join("%s$%s" % (n, h) for n, h in playlists[pid]))
        # 兜底: tab 未覆盖的 playlist
        for pid, eps in playlists.items():
            if pid not in used:
                play_from.append(pid)
                play_url.append("#".join("%s$%s" % (n, h) for n, h in eps))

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
            if now - ts < 600:
                return res
        html = self._fetch(play_page)
        m3u8 = ""
        if html:
            m = _RE_PLAYER.search(html)
            if m:
                start = m.end() - 1
                depth, end = 0, -1
                for i in range(start, len(html)):
                    if html[i] == "{":
                        depth += 1
                    elif html[i] == "}":
                        depth -= 1
                        if depth == 0:
                            end = i + 1
                            break
                if end > 0:
                    raw = html[start:end]
                    raw = (raw.replace("\\/", "/").replace("\\u0026", "&")
                              .replace('\\"', '"'))
                    try:
                        obj = json.loads(raw)
                        m3u8 = obj.get("url", "")
                    except Exception:
                        mu = re.search(r'"url"\s*:\s*"([^"]+)"', raw)
                        if mu:
                            m3u8 = mu.group(1)
        if m3u8:
            m3u8 = m3u8.replace("\\/", "/")
            res = {"parse": 0, "playUrl": "", "url": m3u8,
                   "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}
            self._play_cache[play_page] = (now, res)
            return res
        res = {"parse": 1, "playUrl": "", "url": play_page,
               "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}
        self._play_cache[play_page] = (now, res)
        return res

    def localProxy(self, param):
        return [200, "image/jpeg", b"", ""]

    def isVideoFormat(self, url):
        return ".m3u8" in url or ".mp4" in url or url.startswith("http")

    def manualVideoCheck(self):
        return False

    def destroy(self):
        pass

    def close(self):
        self.destroy()
