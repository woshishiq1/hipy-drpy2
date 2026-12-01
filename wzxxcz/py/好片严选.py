# coding=utf-8
"""
好片严选 haopianwang.com | TVBox Python 爬虫

站点形态（线上快照实证）:
  - 服务端渲染 MacCMS 定制模板（/static/haopian/），非 SPA、无后端 JSON API。
  - 分类路由: /vodshow/{tid}.html；子分类用独立 tid；
      筛选走路径段 /vodshow/{tid}/area/{地区}/year/{年份}/by/{排序}/page/{N}.html
      （后端按 key 解析，段顺序不敏感；本脚本固定 area→year→by→page）。
  - 详情: /voddetail/{id}.html；播放: /vodplay/{id}-{sid}-{nid}.html。
  - 播放链路（无签名/无加密/无 PoW）:
      vodplay 页内 iframe -> /Player/ec?episode={id}-{sid}-{nid}
      -> window.HP_PLAYER_CONFIG.url 的 u 参数(base64) = 明文 m3u8 直链；
      backupUrls[0] 为同源明文 m3u8 兜底。
  - 线路: 详情 .hp-source-tabs 的 data-line-raw-name 为线路名(顺序即网站顺序)，
      每条线路一个 .hp-ep-group，集数独立（sid 各不相同）。
  - 元信息: <script type="application/ld+json"> 的 @graph[Movie] 含
      name/alternateName(副标题)/director/actor/datePublished/description/genre。
  - 数量: 分页区直接给出「共 N 部影片 · 当前第 X / Y 页」，权威可核对。
"""
import re
import sys
import json
import time
import base64
import socket
import urllib.parse

sys.path.append('..')

# ---- 强制 IPv4 ----
_orig_getaddrinfo = socket.getaddrinfo
def _ipv4_getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):
    try:
        v4 = [r for r in _orig_getaddrinfo(host, port, socket.AF_INET, type, proto, flags)
              if r[0] == socket.AF_INET]
        if v4:
            return v4
    except Exception:
        pass
    return _orig_getaddrinfo(host, port, family, type, proto, flags)
socket.getaddrinfo = _ipv4_getaddrinfo

try:
    import requests as _requests
    try:
        import urllib3
        urllib3.disable_warnings()
    except Exception:
        pass
except ImportError:
    _requests = None

try:
    from base.spider import Spider
except ImportError:
    class _BaseSpider:
        def __init__(self):
            self._session = None
        def log(self, *a, **kw):
            try:
                print("[haopian]", *a)
            except Exception:
                pass
    Spider = _BaseSpider


HOST = "https://haopianwang.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
DEFAULT_PIC = ""
INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"
PAGE_SIZE = 36

# 主分类（网站频道顺序）
CLASSES = [
    {"type_id": "1", "type_name": "电影"},
    {"type_id": "2", "type_name": "剧集"},
    {"type_id": "3", "type_name": "综艺"},
    {"type_id": "4", "type_name": "动漫"},
    {"type_id": "5", "type_name": "短剧"},
    {"type_id": "6", "type_name": "纪录片"},
]

# 子分类 tid -> 名称（网站「子类」维度，独立 tid）
SUBCLASS = {
    # 电影
    "7": "动作片", "8": "喜剧片", "9": "爱情片", "10": "科幻片",
    "11": "恐怖惊悚", "12": "剧情片", "13": "战争犯罪", "14": "奇幻冒险",
    # 剧集
    "15": "大陆剧", "16": "港台剧", "17": "日韩剧", "18": "欧美剧", "19": "海外剧",
    # 综艺
    "20": "大陆综艺", "21": "港台综艺", "22": "日韩综艺", "23": "欧美综艺",
    # 动漫
    "24": "国产动漫", "25": "日本动漫", "26": "欧美动漫",
}
# 每个主分类的子类 tid 列表（保持网站面板顺序）
_SUB_BY_MAIN = {
    "1": ["7", "8", "9", "10", "11", "12", "13", "14"],
    "2": ["15", "16", "17", "18", "19"],
    "3": ["20", "21", "22", "23"],
    "4": ["24", "25", "26"],
    "5": [], "6": [],
}
AREAS = ["大陆", "香港", "台湾", "美国", "韩国", "日本", "英国", "法国", "泰国"]
YEARS = [str(y) for y in range(2026, 2019, -1)]
SORTS = [{"n": "最新上线", "v": ""}, {"n": "人气热度", "v": "hits"},
         {"n": "口碑评分", "v": "score"}]

FILTERS = {}
for _c in CLASSES:
    _tid = _c["type_id"]
    _subs = [{"n": "全部", "v": ""}] + [
        {"n": SUBCLASS[s], "v": s} for s in _SUB_BY_MAIN.get(_tid, [])]
    FILTERS[_tid] = [
        {"key": "class", "name": "子类", "value": _subs},
        {"key": "area", "name": "地区", "value": [{"n": "全部", "v": ""}] +
         [{"n": a, "v": a} for a in AREAS]},
        {"key": "year", "name": "年份", "value": [{"n": "全部", "v": ""}] +
         [{"n": y, "v": y} for y in YEARS]},
        {"key": "sort", "name": "排序", "value": SORTS},
    ]

# ---- 正则 ----
_RE_CARD = re.compile(
    r'<a class="hp-card-poster" href="(/voddetail/\d+\.html)"[^>]*title="([^"]*)"[^>]*>'
    r'[\s\S]{0,600}?<img[^>]*?(?:src|data-src|data-fallback)="([^"]*)"',
    re.S | re.I)
_RE_CARD_IMG_ALT = re.compile(r'alt="([^"]*)封面图"')
_RE_BADGE = re.compile(r'hp-card-badge-left">([^<]*)<')
_RE_PAGE_INFO = re.compile(
    r'hp-page-info[^>]*>\s*共\s*(\d+)\s*部影片\s*·\s*当前第\s*(\d+)\s*/\s*(\d+)\s*页')
_RE_H1 = re.compile(r'<h1[^>]*>([\s\S]*?)</h1>', re.I)
_RE_LDJSON = re.compile(r'<script type="application/ld\+json">([\s\S]*?)</script>', re.S | re.I)
_RE_ARCHIVE = re.compile(r'hp-archive-digest[^>]*>([\s\S]*?)</div>', re.S | re.I)
_RE_SUMMARY = re.compile(r'hp-summary-text[^>]*>([\s\S]*?)</p>', re.S | re.I)
_RE_DETAIL_TAGS = re.compile(r'class="hp-detail-tag"[^>]*>([^<]+)</a>', re.I)
_RE_SOURCE_TAB = re.compile(r'data-line-raw-name="([^"]+)"', re.I)
_RE_PLAYER_CFG = re.compile(r'window\.HP_PLAYER_CONFIG\s*=\s*(\{[\s\S]*?\});', re.S)
_RE_IFRAME = re.compile(r'<iframe[^>]*src="([^"]+)"', re.I)
_RE_DESC_META = re.compile(
    r'<meta[^>]*name="description"[^>]*content="([^"]*)"', re.I)
_RE_OG_IMG = re.compile(
    r'<meta[^>]*property="og:image"[^>]*content="([^"]*)"', re.I)
_RE_DETAIL_IMG = re.compile(r'fetchpriority="high"[^>]*?src="([^"]+)"', re.I)


class Spider(Spider):

    # ---------- 日志 ----------
    def log(self, *a, **kw):
        try:
            parts = []
            for x in a:
                parts.append(json.dumps(x, ensure_ascii=False)
                             if isinstance(x, (dict, list)) else str(x))
            print("[haopian]", " ".join(parts))
        except Exception:
            pass

    def getName(self):
        return "好片严选"

    def init(self, extend=""):
        try:
            self.extend = json.loads(extend) if extend else {}
        except Exception:
            self.extend = {}
        self.site = (self.extend.get("site") or HOST).rstrip("/")
        self.headers = {
            "User-Agent": UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9",
            "Referer": self.site + "/",
        }
        self._play_cache = {}
        self._session = None
        if _requests is not None:
            try:
                sess = _requests.Session()
                sess.verify = False
                adapter = _requests.adapters.HTTPAdapter(
                    pool_connections=10, pool_maxsize=10, max_retries=0)
                sess.mount("https://", adapter)
                sess.mount("http://", adapter)
                self._session = sess
            except Exception as e:
                self.log("session init fail", e)

    # ---------- 请求（三层兜底，绝不依赖基类私有属性）----------
    def _http(self, url, timeout=25, headers=None):
        h = dict(self.headers)
        if headers:
            h.update(headers)
        # 1) 自建 session（含一次重试，抗真机网络抖动）
        if self._session is not None:
            for _attempt in range(2):
                try:
                    r = self._session.get(url, headers=h, timeout=timeout, verify=False)
                    r.encoding = "utf-8"
                    return r
                except Exception as e:
                    self.log("session get fail", url[:60], e)
        # 2) 回退基类 fetch（params 由调用方拼进 URL）
        try:
            try:
                r = self.fetch(url, headers=h, timeout=timeout)
            except TypeError:
                r = self.fetch(url, headers=h)
            if hasattr(r, "text") and r.text:
                if hasattr(r, "encoding"):
                    r.encoding = "utf-8"
                return r
        except Exception as e:
            self.log("fetch fail", url[:60], e)
        # 3) urllib 原生兜底（含一次重试）
        import urllib.request
        import ssl
        ctx = ssl._create_unverified_context()
        for _attempt in range(2):
            try:
                req = urllib.request.Request(url, headers=h)
                data = urllib.request.urlopen(req, timeout=timeout, context=ctx).read()
                class _R:
                    pass
                r = _R()
                r.text = data.decode("utf-8", "ignore")
                r.content = data
                r.headers = {}
                r.encoding = "utf-8"
                return r
            except Exception as e:
                self.log("urllib fail", url[:60], e)
        return None

    def _get(self, url, timeout=25):
        rsp = self._http(url, timeout=timeout)
        if rsp is None:
            return ""
        text = ""
        if hasattr(rsp, "text"):
            text = rsp.text or ""
        elif hasattr(rsp, "content"):
            text = rsp.content.decode("utf-8", "ignore")
        return text

    @staticmethod
    def _clean(s):
        if not s:
            return ""
        s = re.sub(r"<br\s*/?>", "\n", str(s), flags=re.I)
        s = re.sub(r"<[^>]+>", "", s)
        s = (s.replace("&nbsp;", " ").replace("\xa0", " ")
              .replace("&amp;", "&").replace("&quot;", '"')
              .replace("&#39;", "'").replace("&lt;", "<").replace("&gt;", ">"))
        s = re.sub(r"[ \t\r\f\v]+", " ", s)
        s = re.sub(r"\n{2,}", "\n", s)
        return s.strip()

    def _fix_url(self, url):
        if not url:
            return ""
        url = url.strip()
        if url.startswith("//"):
            return "https:" + url
        if url.startswith("http"):
            return url
        if url.startswith("/"):
            return self.site + url
        return urllib.parse.urljoin(self.site + "/", url)

    def _pic(self, raw):
        if not raw:
            return DEFAULT_PIC
        raw = raw.replace("&amp;", "&")
        # 站点 img-proxy 是服务端图片代理：把真实图链(mdzypic/lztutu/hhmage 等
        # 真机裸请求会防盗链裂图)统一转成同源 webp。真机必须走代理，绝不拆包直连。
        if "/img-proxy/" in raw:
            return self._fix_url(raw)
        # 非代理的真实图链：能整除兜底以 img-proxy 包一层走站点代理
        url = self._fix_url(raw)
        if url.startswith("http") and not url.startswith(self.site):
            try:
                return (self.site + "/img-proxy/?url=" +
                        urllib.parse.quote(url, safe="") + "&w=460&output=webp&q=85")
            except Exception:
                pass
        return url

    # ---------- 首页 ----------
    def homeContent(self, filter=False):
        return {"class": CLASSES, "filters": FILTERS}

    def homeVideoContent(self):
        html = self._get(self.site + "/")
        return {"list": self._cards(html)}

    def _cards(self, html):
        videos = []
        seen = set()
        if not html:
            return videos
        for href, title, img in _RE_CARD.findall(html):
            href = href.replace("&amp;", "&")
            if href in seen:
                continue
            seen.add(href)
            videos.append({
                "vod_id": href,
                "vod_name": self._clean(title)[:100] or href,
                "vod_pic": self._pic(img) or DEFAULT_PIC,
                "vod_remarks": "",
            })
        return videos

    # ---------- 分类 / 筛选 ----------
    def categoryContent(self, tid, pg, filter, extend):
        page = int(pg) if pg else 1
        if isinstance(extend, str):
            try:
                extend = json.loads(extend)
            except Exception:
                extend = {}
        extend = extend or {}

        # 子类：若选了子分类 tid，直接切到该 tid 频道
        cat = str(extend.get("class") or "").strip()
        base_tid = cat if cat in SUBCLASS else str(tid)
        if not base_tid:
            base_tid = "1"

        segs = ["/vodshow/%s" % base_tid]
        area = str(extend.get("area") or "").strip()
        year = str(extend.get("year") or "").strip()
        sort = str(extend.get("sort") or "").strip()
        if area and area != "全部":
            segs += ["/area/" + urllib.parse.quote(area)]
        if year and year != "全部":
            segs += ["/year/" + urllib.parse.quote(year)]
        if sort:
            segs += ["/by/" + urllib.parse.quote(sort)]
        if page > 1:
            segs += ["/page/%d" % page]
        url = self.site + "".join(segs) + ".html"
        self.log("category:", url)

        html = self._get(url)
        videos = self._cards(html)
        m = _RE_PAGE_INFO.search(html or "")
        pagecount = int(m.group(3)) if m else (9999 if videos else 1)
        total = int(m.group(1)) if m else (pagecount * PAGE_SIZE)
        if not videos:
            pagecount = int(pg) if pg else 1
        return {"list": videos, "page": page, "pagecount": pagecount,
                "limit": PAGE_SIZE, "total": total}

    # ---------- 搜索 ----------
    def searchContent(self, key, quick, pg="1"):
        page = int(pg) if pg else 1
        wd = urllib.parse.quote(str(key or ""))
        url = "%s/vodsearch.html?wd=%s&page=%d" % (self.site, wd, page)
        html = self._get(url)
        videos = self._cards(html)
        m = _RE_PAGE_INFO.search(html or "")
        pagecount = int(m.group(3)) if m else (9999 if videos else 1)
        if not videos:
            pagecount = int(pg) if pg else 1
        return {"list": videos, "page": page, "pagecount": pagecount,
                "limit": PAGE_SIZE, "total": int(m.group(1)) if m else 999}

    def searchContentPage(self, key, quick, pg="1"):
        return self.searchContent(key, quick, pg)

    # ---------- 详情 ----------
    def _ld_movie(self, html):
        m = _RE_LDJSON.search(html or "")
        if not m:
            return {}
        try:
            d = json.loads(m.group(1))
        except Exception:
            return {}
        nodes = d.get("@graph") if isinstance(d, dict) else None
        if isinstance(d, dict) and d.get("@type") in ("Movie", "TVSeries", "CreativeWork"):
            return d
        for n in (nodes or []):
            if isinstance(n, dict) and n.get("@type") in ("Movie", "TVSeries", "CreativeWork"):
                return n
        return {}

    @staticmethod
    def _join_names(val):
        if not val:
            return ""
        if isinstance(val, list):
            out = []
            for x in val:
                if isinstance(x, dict):
                    nm = x.get("name")
                    if nm:
                        out.append(str(nm))
                elif x:
                    out.append(str(x))
            return ", ".join(out)
        return str(val)

    def detailContent(self, ids):
        if not ids:
            return {"list": []}
        vod_id = str(ids[0])
        url = vod_id if vod_id.startswith("http") else self._fix_url(vod_id)
        html = self._get(url)
        if not html:
            return {"list": []}

        movie = self._ld_movie(html)
        name = self._clean(movie.get("name") or "") or vod_id
        h1 = _RE_H1.search(html)
        if h1:
            nm = self._clean(h1.group(1))
            if nm:
                name = nm
        name = re.sub(r"\s*\(\d{4}\)\s*$", "", name).strip() or vod_id

        # 副标题：ld+json alternateName；兜底 archive-digest 译名
        sub = self._join_names(movie.get("alternateName"))
        if not sub:
            ma = _RE_ARCHIVE.search(html)
            if ma:
                txt = self._clean(ma.group(1))
                mm = re.search(r"译名[：:]\s*([^\n<]+)", txt)
                if mm:
                    sub = mm.group(1).strip()

        # 简介：ld+json description → summary-text → meta description
        desc = self._clean(movie.get("description") or "")
        if not desc:
            ms = _RE_SUMMARY.search(html)
            if ms:
                desc = self._clean(ms.group(1))
        if not desc:
            md = _RE_DESC_META.search(html)
            if md:
                desc = self._clean(md.group(1))
        content = (INTRO_PREFIX + "\n" + desc) if desc else INTRO_PREFIX

        actor = self._join_names(movie.get("actor"))
        director = self._join_names(movie.get("director"))
        year = self._clean(str(movie.get("datePublished") or ""))
        cls = self._join_names(movie.get("genre"))

        # 详情标签补齐 年份/地区/类型
        tags = [self._clean(x) for x in _RE_DETAIL_TAGS.findall(html)]
        area = ""
        for t in tags:
            if t in AREAS or t in ("大陆", "香港", "台湾"):
                area = t
                break
        if not year:
            for t in tags:
                if re.fullmatch(r"(19|20)\d{2}", t):
                    year = t
                    break

        # 详情主图：og:image / fetchpriority=high 主图，均走站点 img-proxy
        pic = ""
        mo = _RE_OG_IMG.search(html)
        if mo:
            pic = self._pic(mo.group(1))
        if not pic:
            mp = _RE_DETAIL_IMG.search(html)
            if mp:
                pic = self._pic(mp.group(1))

        # 线路与选集：tab 顺序 = 网站顺序，每条线路独立 ep-group
        lines = _RE_SOURCE_TAB.findall(html)
        groups = re.findall(r'<div class="hp-ep-group[^"]*"[^>]*>([\s\S]*?)</div>\s*</div>', html, re.S)
        play_from, play_url = [], []
        if groups:
            for i, g in enumerate(groups):
                line_name = lines[i] if i < len(lines) else ("线路%d" % (i + 1))
                eps = []
                for href, epname in re.findall(
                        r'<a class="hp-ep-btn"[^>]*href="([^"]+)"[^>]*>([^<]+)</a>', g, re.S):
                    eps.append((self._clean(epname), href.replace("&amp;", "&")))
                if eps:
                    play_from.append(line_name)
                    play_url.append("#".join("%s$%s" % (n, u) for n, u in eps))
        if not play_from:
            # 兜底：直接抓所有 vodplay 链接，按 sid 分组
            sid_eps = {}
            for href, epname in re.findall(
                    r'<a class="hp-ep-btn"[^>]*href="([^"]+)"[^>]*>([^<]+)</a>', html, re.S):
                m = re.search(r"vodplay/(\d+)-(\d+)-(\d+)", href)
                if m:
                    sid_eps.setdefault(m.group(2), []).append(
                        (self._clean(epname), href.replace("&amp;", "&")))
            for j, (sid, eps) in enumerate(sid_eps.items()):
                ln = lines[j] if j < len(lines) else ("线路%s" % sid)
                play_from.append(ln)
                play_url.append("#".join("%s$%s" % (n, u) for n, u in eps))

        return {"list": [{
            "vod_id": vod_id,
            "vod_name": name[:100],
            "vod_pic": pic or DEFAULT_PIC,
            "vod_content": content,
            "vod_subtitle": sub,
            "vod_actor": actor,
            "vod_director": director,
            "vod_class": cls,
            "vod_year": year,
            "vod_area": area,
            "vod_remarks": "更新至" + ("%d条线路" % len(play_from) if play_from else ""),
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url),
        }]}

    # ---------- 播放 ----------
    def _resolve_player(self, play_url):
        """vodplay -> iframe -> HP_PLAYER_CONFIG -> 真机可播 m3u8（全站稳链优先）
        优先级：
          1) hls_m3u8 代理：ts 分片被站点重写成 /api_hp.php?action=hls_seg 同源链，
             绕开源站非标端口(:65/:999/:9999)、跨域、防盗链——真机必播；
          2) hls_clean 代理 cfg.url：站点清洗代理（浏览器前端实际所用），ts 仍走源站；
          3) backupUrls 明文裸链；
          4) cfg.url 解 base64 裸链（最后的兜底，部分源站 504/非标端口会失败）。
        """
        html = self._get(play_url)
        if not html:
            return ""
        iframe = _RE_IFRAME.search(html)
        if not iframe:
            return ""
        player_url = self._fix_url(iframe.group(1).replace("&amp;", "&"))
        ph = self._get(player_url)
        if not ph:
            return ""
        m = _RE_PLAYER_CFG.search(ph)
        if not m:
            return ""
        try:
            cfg = json.loads(m.group(1))
        except Exception:
            return ""

        def full(u):
            u = (u or "").replace("&amp;", "&")
            return self._fix_url(u)

        # 1) hls_m3u8 稳链：分片走站点同源 hls_seg（真机穿透所有网络差异）
        for b in cfg.get("backupUrls") or []:
            if "action=hls_m3u8" in b:
                return full(b)
        # 2) hls_clean 代理（前端 ArtPlayer 实际加载的 cfg.url）
        cu = cfg.get("url") or ""
        if "action=hls_clean" in cu or "/api_hp.php" in cu:
            return full(cu)
        # 3) backupUrls 明文裸链
        for b in cfg.get("backupUrls") or []:
            if str(b).startswith("http") and (".m3u8" in b or ".mp4" in b):
                return full(b)
        # 4) cfg.url 解 base64 裸链
        u = re.search(r"[?&]u=([^&]+)", cu)
        if u:
            try:
                raw = u.group(1)
                raw += "=" * (-len(raw) % 4)
                real = base64.b64decode(raw).decode("utf-8", "ignore")
                if real.startswith("http"):
                    return real
            except Exception:
                pass
        if str(cu).startswith("http"):
            return full(cu)
        return ""

    def playerContent(self, flag, id, vipFlags):
        header = {"User-Agent": UA, "Referer": self.site + "/"}
        try:
            play_url = id if str(id).startswith("http") else self._fix_url(str(id))
            now = int(time.time())
            if play_url in self._play_cache:
                ts, res = self._play_cache[play_url]
                if now - ts < 600:
                    return res
            # 若传入的 id 本身就是直链
            if play_url.startswith("http") and (".m3u8" in play_url or ".mp4" in play_url):
                return {"parse": 0, "playUrl": "", "url": play_url, "header": header}
            real = self._resolve_player(play_url)
            if real:
                res = {"parse": 0, "playUrl": "", "url": real,
                       "header": {"User-Agent": UA, "Referer": self.site + "/"}}
                self._play_cache[play_url] = (now, res)
                return res
        except Exception as e:
            self.log("player err", e)
        return {"parse": 1, "playUrl": "", "url": str(id or "") if str(id or "").startswith("http") else "",
                "header": header}

    # ---------- 其余契约 ----------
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
            rsp = self._http(url, timeout=15)
            content = rsp.content if rsp and hasattr(rsp, "content") else b""
            ctype = (rsp.headers.get("Content-Type", "image/jpeg")
                     if rsp and hasattr(rsp, "headers") else "image/jpeg")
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
