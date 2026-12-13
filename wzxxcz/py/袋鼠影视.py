# coding=utf-8
"""
袋鼠影视 dsystv.com | TVBox Python 爬虫 
站点: 苹果CMS V10 (wapian/ys 模板)
关键:
  - 分类/筛选走 search.php?searchtype=5&tid=N, 明文总数+尾页 (天然实时同步)
  - 线路 div.panel[data-playlist-index/name/line], DOM顺序≠index≠line
  - 播放页 var now="...m3u8" 是 master, 必须解析子流 (陷阱127同类)
  - 简介添加 INTRO_PREFIX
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
                print("[douhua]", *a)
            except Exception:
                pass

    Spider = _BaseSpider


HOST = "https://dsystv.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
DEFAULT_PIC = HOST + "/templets/wapian/images/load.gif"

INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"

# 主分类: tid -> 名称 (来自 /frim/indexN.html 与 search.php?tid=N)
CLASSES = [
    {"type_id": "1",  "type_name": "电影"},
    {"type_id": "2",  "type_name": "电视剧"},
    {"type_id": "3",  "type_name": "综艺"},
    {"type_id": "4",  "type_name": "动漫"},
    {"type_id": "44", "type_name": "短剧"},
]

# 子分类(tid) —— 与网站 search.php?searchtype=5&tid=N 的"按类型"维度逐项一致
# 全部来自真实页面 href 的 tid 参数 (v=子tid; 主分类 tid 见 CLASSES)
_SUB_TYPES = {
    "1":  [("全部", "1"), ("动作片", "5"), ("科幻片", "7"), ("恐怖片", "8"),
           ("战争片", "9"), ("喜剧片", "10"), ("动画片", "41"), ("剧情片", "12"),
           ("爱情片", "6"), ("纪录片", "11")],
    "2":  [("全部", "2"), ("国产剧", "13"), ("港台剧", "14"), ("欧美剧", "15"),
           ("日韩剧", "16"), ("海外剧", "42")],
    "3":  [("全部", "3"), ("内地综艺", "29"), ("港台综艺", "30"),
           ("欧美综艺", "32"), ("日韩综艺", "33")],
    "4":  [("全部", "4"), ("国产动漫", "34"), ("日韩动漫", "35"),
           ("欧美动漫", "36")],
    "44": [("全部", "44"), ("短剧", "28"), ("微电影", "39"), ("AI漫剧", "45")],
}

# 按剧情 (jq) —— 网站每个分类都有此维度, 参数 jq=<中文剧情名>
_JQ = ["剧情", "喜剧", "动作", "爱情", "科幻", "动画", "悬疑", "惊悚", "恐怖",
       "犯罪", "同性", "音乐", "歌舞", "传记", "历史", "西部", "奇幻", "冒险",
       "灾难", "武侠", "情色", "旅游"]
_JQ_VALUES = [("全部", "")] + [(x, x) for x in _JQ]

_AREAS = [
    ("全部", ""), ("大陆", "大陆"), ("香港", "香港"), ("台湾", "台湾"),
    ("日本", "日本"), ("韩国", "韩国"), ("美国", "美国"), ("英国", "英国"),
    ("法国", "法国"), ("泰国", "泰国"), ("印度", "印度"), ("加拿大", "加拿大"),
    ("西班牙", "西班牙"),
]
_YEARS = [("全部", "")] + [(str(y), str(y)) for y in range(2026, 2012, -1)] + \
         [("其他年份", "more"), ("年份未知", "unknown")]
_LANGS = [
    ("全部", ""), ("国语", "国语"), ("粤语", "粤语"), ("英语", "英语"),
    ("日语", "日语"), ("韩语", "韩语"), ("泰语", "泰语"), ("法语", "法语"),
    ("西班牙语", "西班牙语"),
]
# 字母维度 letter: A-Z + 0-9 (网站"全部"项 class=hide, 折叠时不显示)
_LETTERS = [("全部", "")] + [(chr(c), chr(c)) for c in range(65, 91)] + [("0-9", "0-9")]
_SORTS = [("按时间", "time"), ("按人气", "hit"), ("按推荐", "commend"),
          ("按评分", "douban")]

FILTERS = {}
for _c in CLASSES:
    _tid = _c["type_id"]
    FILTERS[_tid] = [
        {"key": "class", "name": "类型",
         "value": [{"n": n, "v": v} for n, v in _SUB_TYPES.get(_tid, [])]},
        {"key": "jq", "name": "剧情",
         "value": [{"n": n, "v": v} for n, v in _JQ_VALUES]},
        {"key": "area", "name": "地区",
         "value": [{"n": n, "v": v} for n, v in _AREAS]},
        {"key": "year", "name": "年份",
         "value": [{"n": n, "v": v} for n, v in _YEARS]},
        {"key": "yuyan", "name": "语言",
         "value": [{"n": n, "v": v} for n, v in _LANGS]},
        {"key": "letter", "name": "字母",
         "value": [{"n": n, "v": v} for n, v in _LETTERS]},
        {"key": "order", "name": "排序",
         "value": [{"n": n, "v": v} for n, v in _SORTS]},
    ]


# ===================== 正则 =====================
_RE_TOTAL = re.compile(r'共有<span[^>]*>[^<]*?([\d,]+)[^<]*?</span>个影片')
_RE_LASTPAGE = re.compile(r'\?page=(\d+)[^"]*"[^>]*>尾页')
_RE_NUM_PAGES = re.compile(r'num">\d+/([\d,]+)')

# 卡片: <a class="videopic" href="/movie/indexN.html" title="名"...> ... img + note + score
_RE_CARD = re.compile(
    r'<a\s+class="videopic"\s+href="([^"]+)"\s+title="([^"]*)"[^>]*>([\s\S]{0,900}?)</a>',
    re.I | re.S)
_RE_CARD_IMG = re.compile(r'data-original="([^"]+)"', re.I)
_RE_CARD_NOTE = re.compile(r'<span class="note[^"]*">([\s\S]*?)</span>', re.I)
_RE_CARD_SCORE = re.compile(r'<span class="score">([\s\S]*?)</span>', re.I)

# 详情
_RE_H1 = re.compile(r'<h1[^>]*>([\s\S]*?)</h1>', re.I)
_RE_DETAIL_PIC = re.compile(r'<dt[\s\S]{0,400}?data-original="([^"]+)"', re.I)
_RE_NOTE = re.compile(r'<span class="note[^"]*">([\s\S]*?)</span>', re.I)
_RE_META_DESC = re.compile(
    r'<meta[^>]*name="description"[^>]*content="([^"]*)"', re.I)
# 完整简介: <div class="video-section-body video-plot" data-video-plot>正文</div>
# (meta description 是截断版, 不可用; 注意排除 data-video-plot-section/panel 等父容器)
_RE_PLOT = re.compile(
    r'<div[^>]*\bdata-video-plot\s*>([\s\S]*?)</div>', re.I)
_RE_META_ITEM = re.compile(
    r'<li[^>]*>(?:<span class="text-muted">([^<：]+)[：:]?</span>)([\s\S]*?)</li>', re.I)
_RE_META_DATA = re.compile(r'data-video-meta="([^"]*)"', re.I)
_RE_SCORE = re.compile(r'data-ai-score="([\d.]+)"', re.I)

# 线路面板: DOM 顺序即显示顺序; 完整匹配 panel 起始标签(含默认展开标记 in)
_RE_PANEL = re.compile(
    r'<div\s+class="panel[^"]*"\s+'
    r'data-playlist-index="(\d+)"\s+'
    r'data-playlist-name="([^"]+)"\s+'
    r'data-playlist-line="(\d+)"([^>]*)>', re.I)
_RE_EP = re.compile(r'<a[^>]*href="(/play/[^"]+)"[^>]*>([\s\S]*?)</a>', re.I)

# 播放页 var now="...m3u8"
_RE_NOW = re.compile(r'var\s+now\s*=\s*"([^"]+)"', re.I)
_RE_PLAYER_NAME = re.compile(r'var\s+pn\s*=\s*"([^"]+)"', re.I)


class Spider(Spider):

    def getName(self):
        return "袋鼠影视"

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

    def _fetch(self, url, timeout=20, headers=None):
        try:
            h = dict(self.headers)
            if headers:
                h.update(headers)
            rsp = self.fetch(url, headers=h, timeout=timeout)
            if hasattr(rsp, "text"):
                return rsp.text or ""
            if hasattr(rsp, "content"):
                return rsp.content.decode("utf-8", "ignore")
            return str(rsp)
        except Exception as e:
            self.log("fetch FAIL %s -> %s" % (url, e))
            return ""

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

    # ---------- 列表 ----------
    def _videos_from_html(self, html):
        videos = []
        seen = set()
        for m in _RE_CARD.finditer(html or ""):
            href, title, inner = m.group(1), m.group(2), m.group(3)
            vid = self._extract_id(href)
            if not vid or vid in seen:
                continue
            seen.add(vid)
            im = _RE_CARD_IMG.search(inner)
            pic = self._fix_url(im.group(1)) if im else self.default_pic
            nm = self._clean(title)[:100] or ("影片" + vid)
            note = _RE_CARD_NOTE.search(inner)
            sc = _RE_CARD_SCORE.search(inner)
            remark = self._clean(note.group(1)) if note else ""
            if not remark and sc:
                remark = "评分" + self._clean(sc.group(1))
            videos.append({
                "vod_id": vid,
                "vod_name": nm,
                "vod_pic": pic or self.default_pic,
                "vod_remarks": remark,
            })
        return videos

    def _extract_id(self, href):
        m = re.search(r"/movie/index(\d+)\.html", href or "")
        return m.group(1) if m else ""

    def _page_meta(self, html):
        """明文总数 + 尾页。total=pagecount*limit(末页零头不单独算, 用明文总数覆盖)。"""
        pagecount, total = 1, 0
        m = _RE_LASTPAGE.search(html or "")
        if not m:
            m2 = _RE_NUM_PAGES.search(html or "")
            if m2:
                pagecount = int(m2.group(1).replace(",", ""))
        else:
            pagecount = int(m.group(1))
        m3 = _RE_TOTAL.search(html or "")
        if m3:
            total = int(m3.group(1).replace(",", ""))
        return max(1, pagecount), total

    def homeContent(self, filter=False):
        return {"class": CLASSES, "filters": FILTERS}

    def homeVideoContent(self):
        html = self._fetch(self.site_url + "/")
        return {"list": self._videos_from_html(html)}

    def categoryContent(self, tid, pg, filter, extend):
        page = int(pg) if pg else 1
        if isinstance(extend, str):
            try:
                extend = json.loads(extend)
            except Exception:
                extend = {}
        extend = extend or {}
        # 类型(class) -> 子分类tid; value 即真实子tid(全部=主tid)
        real_tid = str(tid)
        sub = extend.get("class", "")
        if sub and str(sub) != str(tid):
            real_tid = str(sub)
        params = {
            "searchtype": "5",
            "tid": real_tid,
            "page": page,
        }
        # 与网站筛选URL逐项一致: area/year/yuyan/jq/letter/order
        for k in ("area", "year", "yuyan", "jq", "letter", "order"):
            v = extend.get(k, "")
            if v and v != "全部":
                params[k] = v
        url = "%s/search.php?%s" % (self.site_url, urllib.parse.urlencode(params))
        self.log("category: %s" % url)
        html = self._fetch(url)
        videos = self._videos_from_html(html)
        pagecount, plain_total = self._page_meta(html)
        limit = 36
        total = plain_total if plain_total else pagecount * limit
        return {"list": videos, "page": page, "pagecount": pagecount,
                "limit": limit, "total": total}

    def searchContent(self, key, quick, pg="1"):
        page = int(pg) if pg else 1
        params = {"searchword": key, "page": page}
        url = "%s/search.php?%s" % (self.site_url, urllib.parse.urlencode(params))
        self.log("search: %s" % url)
        html = self._fetch(url)
        videos = self._videos_from_html(html)
        pagecount, plain_total = self._page_meta(html)
        total = plain_total if plain_total else len(videos)
        return {"list": videos, "page": page, "pagecount": pagecount,
                "limit": 36, "total": total}

    def searchContentPage(self, key, quick, pg="1"):
        return self.searchContent(key, quick, pg)

    # ---------- 详情 ----------
    def detailContent(self, ids):
        if not ids:
            return {"list": []}
        vid = str(ids[0])
        url = vid if vid.startswith("http") else self._fix_url("/movie/index%s.html" % vid)
        self.log("detail: %s" % url)
        html = self._fetch(url)
        if not html:
            return {"list": []}

        # 标题
        m = _RE_H1.search(html)
        title = self._clean(m.group(1)) if m else ""
        if not title:
            m = re.search(r"<title>(.*?)</title>", html, re.S)
            title = self._clean(m.group(1).split("_")[0].split("-")[0]) if m else vid

        # 海报 (dt 区第一张 data-original)
        pic = self.default_pic
        m = _RE_DETAIL_PIC.search(html)
        if m:
            pic = self._fix_url(m.group(1))

        # 副标题角标 (note)
        note = _RE_NOTE.search(html)
        remark = self._clean(note.group(1)) if note else ""

        # 简介: 完整正文在 <div data-video-plot>...</div>; meta description 是截断版
        content = ""
        m = _RE_PLOT.search(html)
        if m:
            content = self._clean(m.group(1))
        if not content:
            m = _RE_META_DESC.search(html)
            if m:
                content = self._clean(m.group(1))
        content = (INTRO_PREFIX + "\n" + content) if content else INTRO_PREFIX

        # 元信息: li label + data-video-meta (与网站详情页字段一一对应)
        director = actor = area = year = lang = score = type_name = alias = ""
        for m in _RE_META_ITEM.finditer(html):
            label = self._clean(m.group(1))
            body = m.group(2)
            dm = _RE_META_DATA.search(body)
            val = self._clean(dm.group(1)) if dm else self._clean(body)
            if label.startswith("导演"):
                director = val
            elif label.startswith("主演"):
                actor = val
            elif label.startswith("地区"):
                area = val
            elif label.startswith("年份"):
                year = val
            elif label.startswith("语言"):
                lang = val
            elif label.startswith("类型"):
                type_name = val
            elif label.startswith("豆瓣"):
                score = val.replace("暂无评分", "").strip()
            elif label.startswith("又名"):
                alias = val
        sm = _RE_SCORE.search(html)
        if sm and not score and float(sm.group(1) or 0) > 0:
            score = sm.group(1)

        # 线路: 严格按 div.panel 的 DOM 顺序 = 网站显示顺序, 绝不重排
        # 网贴铁律: 线路顺序无条件与网站完全一致; 集数链接用 data-playlist-line
        play_from, play_url = [], []
        seen_line = set()
        for pm in _RE_PANEL.finditer(html):
            idx, line_name, line_no = pm.group(1), pm.group(2), pm.group(3)
            if line_no in seen_line:
                continue
            seen_line.add(line_no)
            nxt = html.find("data-playlist-index=", pm.end())
            seg = html[pm.end(): nxt if nxt > 0 else len(html)]
            eps, seen_ep = [], set()
            for em in _RE_EP.finditer(seg):
                href, name = em.group(1), self._clean(em.group(2))
                if href in seen_ep:
                    continue
                seen_ep.add(href)
                eps.append("%s$%s" % (name or "正片", self._fix_url(href)))
            if eps:
                play_from.append(self._clean(line_name))
                play_url.append("#".join(eps))

        vod = {
            "vod_id": vid,
            "vod_name": title,
            "vod_pic": pic,
            "vod_content": content,
            "vod_actor": actor,
            "vod_director": director,
            "vod_score": score,
            "vod_remarks": remark or (("%s %s" % (year, area)).strip() or type_name),
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url),
        }
        return {"list": [vod]}

    # ---------- 播放 ----------
    def _resolve_master_m3u8(self, url, referer=None):
        """master m3u8(含 EXT-X-STREAM-INF)解析最高带宽子流, urljoin拼绝对。"""
        if ".m3u8" not in (url or "").lower():
            return url
        try:
            h = dict(self.headers)
            h["Referer"] = referer or (self.site_url + "/")
            rsp = self.fetch(url, headers=h, timeout=15)
            text = rsp.text if hasattr(rsp, "text") else ""
        except Exception:
            return url
        if "#EXT-X-STREAM-INF" not in (text or ""):
            return url
        lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
        best_bw, best_sub = -1, ""
        for i, line in enumerate(lines):
            if line.startswith("#EXT-X-STREAM-INF") and i + 1 < len(lines):
                bw = 0
                mb = re.search(r"BANDWIDTH=(\d+)", line)
                if mb:
                    bw = int(mb.group(1))
                sub = lines[i + 1].strip()
                if sub.startswith("#") or not sub:
                    continue
                if bw > best_bw:
                    best_bw, best_sub = bw, sub
        if best_sub:
            full = urllib.parse.urljoin(url, best_sub)
            self.log("  master -> 子m3u8: %s" % full[:120])
            return full
        return url

    def playerContent(self, flag, id, vipFlags):
        play_page = id if id.startswith("http") else self._fix_url(id)
        self.log("player: %s" % play_page)
        now = int(time.time())
        if play_page in self._play_cache:
            ts, res = self._play_cache[play_page]
            if now - ts < 600:
                return res

        # 若 id 直接就是 m3u8 (少数情况)
        if ".m3u8" in id.lower():
            real = self._resolve_master_m3u8(id, referer=play_page)
            res = {"parse": 0, "playUrl": "", "url": real,
                   "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}
            self._play_cache[play_page] = (now, res)
            return res

        html = self._fetch(play_page)
        m = _RE_NOW.search(html or "")
        if m:
            stream_url = m.group(1).replace("&amp;", "&")
            real = self._resolve_master_m3u8(stream_url, referer=play_page)
            pn = _RE_PLAYER_NAME.search(html)
            res = {"parse": 0, "playUrl": "", "url": real,
                   "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}
            self._play_cache[play_page] = (now, res)
            self.log("  => %s : %s" % (pn.group(1) if pn else "m3u8", real[:110]))
            return res

        # 兜底: 嗅探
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
            rsp = self.fetch(url, headers={"User-Agent": UA,
                                           "Referer": self.site_url + "/"}, timeout=15)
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
