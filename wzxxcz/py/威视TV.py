# coding=utf-8
"""
威视TV weishitv.xyz | TVBox Python 爬虫 
关键:
  - MacCMS 内核 + shoutu45 模板, pathinfo 路由 /index.php/vod/{show|detail|play}/...
  - 分类页筛选面板逐 tid 定制(类型/地区/年份/语言/字母 + by排序), 逐字抄站点
  - 数量实时主源: 网页每页 hl-total').html('N') 实时总数(网站更新即同步), 尾页算法兜底
  - 播放页 var player_aaaa={url:...} 二级 master m3u8 -> urljoin 跟到单层可播
  - 线路 tab <-> anthology-list-box 按 DOM 顺序配对; 剧集名取 a.episode-btn 文本
  - 搜索 /index.php/vod/search.html?wd= 有 Cloudflare managed challenge 盾(无法纯urllib破) -> 盾感知+重试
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
                print("[weishitv]", *a)
            except Exception:
                pass

    Spider = _BaseSpider


HOST = "https://weishitv.xyz"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
DEFAULT_PIC = HOST + "/upload/site/20250918-1/e9f71ee646f6b31fd32bbc72a8665d57.png"

INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"

CLASSES = [
    {"type_id": "1", "type_name": "电影"},
    {"type_id": "2", "type_name": "剧集"},
    {"type_id": "3", "type_name": "综艺"},
    {"type_id": "4", "type_name": "动漫"},
]

# 逐 tid 定制筛选面板 (逐字抄站点 library/filter-text 区块, 2026-12 实测)
# 注意: 电影类型有重复"恐怖"两项, 逐字保留不去重
_YEARS = [str(y) for y in range(2026, 1999, -1)]
_LETTERS = [chr(c) for c in range(ord('A'), ord('Z') + 1)] + ["0-9"]
_SORTS = [{"n": "按最新", "v": "time"},
          {"n": "按最热", "v": "hits"},
          {"n": "按评分", "v": "score"}]

_PANELS = {
    "1": {
        "class": ["喜剧", "爱情", "恐怖", "动作", "科幻", "剧情", "战争", "同性", "警匪",
                  "犯罪", "动画", "奇幻", "武侠", "冒险", "枪战", "恐怖", "悬疑", "惊悚",
                  "经典", "青春", "文艺", "微电影", "古装", "历史", "运动", "农村", "儿童", "网络电影"],
        "area": ["大陆", "香港", "台湾", "美国", "法国", "英国", "日本", "韩国", "德国",
                 "泰国", "印度", "意大利", "西班牙", "加拿大", "其他"],
        "lang": ["国语", "英语", "粤语", "闽南语", "韩语", "日语", "法语", "德语", "其它"],
    },
    "2": {
        "class": ["古装", "战争", "青春偶像", "喜剧", "家庭", "同性", "犯罪", "动作", "奇幻",
                  "剧情", "历史", "经典", "乡村", "情景", "商战", "网剧", "其他"],
        "area": ["内地", "韩国", "香港", "台湾", "日本", "美国", "泰国", "英国", "新加坡", "其他"],
        "lang": ["国语", "英语", "粤语", "闽南语", "韩语", "日语", "其它"],
    },
    "3": {
        "lang": ["国语", "英语", "粤语", "闽南语", "韩语", "日语", "其它"],
    },
    "4": {
        "area": ["国产", "日本", "欧美", "其他"],
        "lang": ["国语", "英语", "粤语", "闽南语", "韩语", "日语", "其它"],
    },
}

_LABEL = {"class": "类型", "area": "地区", "year": "年份", "lang": "语言", "letter": "字母"}


def _opts(names, empty_first=True):
    v = [{"n": x, "v": x} for x in names]
    return ([{"n": "全部", "v": ""}] if empty_first else []) + v


FILTERS = {}
for _c in CLASSES:
    _tid = _c["type_id"]
    _p = _PANELS.get(_tid, {})
    _rows = []
    for _key in ("class", "area"):
        if _p.get(_key):
            _rows.append({"key": _key, "name": _LABEL[_key], "value": _opts(_p[_key])})
    _rows.append({"key": "year", "name": "年份", "value": _opts(_YEARS)})
    if _p.get("lang"):
        _rows.append({"key": "lang", "name": "语言", "value": _opts(_p["lang"])})
    _rows.append({"key": "letter", "name": "字母", "value": _opts(_LETTERS)})
    _rows.append({"key": "by", "name": "排序", "value": _SORTS})
    FILTERS[_tid] = _rows


# ===================== 正则 =====================
# 列表卡片: <div class="public-list-box ..."> <a class="public-list-exp" href=... title=...>
_RE_CARD = re.compile(
    r'<a[^>]*class="public-list-exp"[^>]*href="([^"]+)"[^>]*title="([^"]*)"'
    r'([\s\S]{0,2000}?)</a>', re.S | re.I)
_RE_CARD_IMG = re.compile(r'data-src="([^"]+)"', re.I)
_RE_CARD_IMG_ALT = re.compile(r'(?:data-src|src)="([^"]+)"', re.I)
_RE_CARD_PR = re.compile(r'public-prt[^>]*>\s*([\d.]+)\s*<', re.I)
_RE_HREF = re.compile(r'href="([^"]*?/vod/detail/id/\d+\.html)"', re.I)

# 实时总数: hl-total').html('119367')
_RE_TOTAL = re.compile(r"hl-total'\)\.html\('(\d+)'\)")
# 页数: 1&nbsp;/&nbsp;2132页
_RE_PAGES = re.compile(r'&nbsp;/&nbsp;(\d+)页')

# 详情
_RE_TITLE = re.compile(r'<div class="this-desc-title">([\s\S]*?)</div>', re.I)
_RE_BG = re.compile(r'this-pic-bj[^>]*background-image:\s*url\([\'"]?([^\'")]+)', re.I)
_RE_INFO_LI = re.compile(r'<li[^>]*>\s*<em[^>]*>([^<：]+)：</em>([\s\S]*?)</li>', re.I)
_RE_TAGS = re.compile(r'<div class="this-desc-tags">([\s\S]*?)</div>', re.I)
_RE_TAG_SPAN = re.compile(r'<span>([^<]*)</span>')

# 线路 tab: <a class="swiper-slide line-btn">...播放线路N</a> (DOM顺序)
_RE_LINE_TAB = re.compile(r'<a[^>]*class="[^"]*line-btn[^"]*"[^>]*>([\s\S]*?)</a>', re.I)
# 剧集块: <div class="anthology-list-box ..."> ... <a class="episode-btn" href=...>名</a>
_RE_LINE_BOX = re.compile(
    r'<div class="anthology-list-box[\s\S]*?</div>\s*(?=<div class="anthology-list-box|<script|</div>\s*</div>\s*</div>)',
    re.I)
_RE_EP = re.compile(r'<a[^>]*class="episode-btn"[^>]*href="([^"]+)"[^>]*>([\s\S]*?)</a>', re.I)

# 播放: var player_aaaa={...}
_RE_PLAYER_AA = re.compile(r'var\s+player_aaaa\s*=\s*(\{.*?\})\s*</script>', re.S | re.I)
_RE_MASTER_STREAM = re.compile(r'#EXT-X-STREAM-INF[^\n]*\n\s*([^\n#]+?)\s*(?:\r?\n|$)', re.I)

# Cloudflare 盾
_RE_CF = re.compile(r'Just a moment|cf_chl|challenge-platform|cdn-cgi/challenge', re.I)


class Spider(Spider):

    def getName(self):
        return "威视TV"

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
            "Upgrade-Insecure-Requests": "1",
        }
        self.default_pic = DEFAULT_PIC
        self._play_cache = {}
        self.log("init: site=%s" % self.site_url)

    def _fix_url(self, url):
        if not url:
            return ""
        url = url.strip().replace("\\/", "/")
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
        s = re.sub(r"<[^>]+>", " ", s)
        s = (s.replace("&nbsp;", " ").replace("\xa0", " ")
              .replace("&amp;", "&").replace("&quot;", '"')
              .replace("&#39;", "'").replace("&lt;", "<").replace("&gt;", ">"))
        s = re.sub(r"[ \t\r\f\v]+", " ", s)
        s = re.sub(r"\n{2,}", "\n", s)
        return s.strip()

    def _fetch(self, url, timeout=30, headers=None):
        try:
            h = dict(self.headers)
            if headers:
                h.update(headers)
            rsp = self.fetch(url, headers=h, timeout=timeout)
            text = ""
            if hasattr(rsp, "text"):
                text = rsp.text or ""
            elif hasattr(rsp, "content"):
                text = rsp.content.decode("utf-8", "ignore")
            else:
                text = str(rsp)
            if _RE_CF.search(text[:3000]):
                self.log("⚠️ Cloudflare 盾: %s" % url[:100])
                return "__CF_BLOCK__"
            return text
        except Exception as e:
            self.log("fetch FAIL %s -> %s" % (url, e))
            return ""

    # -------- 列表卡片 --------
    def _extract_videos(self, html):
        videos = []
        seen = set()
        if not html or html == "__CF_BLOCK__":
            return videos
        for m in _RE_CARD.finditer(html):
            href, title, inner = m.group(1), m.group(2), m.group(3)
            href = href.replace("&amp;", "&")
            if "/vod/detail/" not in href or href in seen:
                continue
            seen.add(href)
            pic = ""
            pm = _RE_CARD_IMG.search(inner) or _RE_CARD_IMG_ALT.search(inner)
            if pm:
                pic = pm.group(1)
            if pic.startswith("data:"):
                pic = ""
            pr = ""
            prm = _RE_CARD_PR.search(inner)
            if prm:
                pr = prm.group(1) + "分"
            videos.append({
                "vod_id": href,
                "vod_name": self._clean(title)[:100],
                "vod_pic": self._fix_url(pic) or self.default_pic,
                "vod_remarks": pr,
            })
        return videos

    # -------- 数量实时: 网页 hl-total 主源 --------
    def _read_total(self, html):
        m = _RE_TOTAL.search(html or "")
        if m:
            return int(m.group(1))
        return None

    def _page_count(self, html):
        if not html:
            return 1
        ps = _RE_PAGES.findall(html)
        if ps:
            return max(int(x) for x in ps)
        m = _RE_TOTAL.search(html)
        if m:
            return max(1, (int(m.group(1)) + 55) // 56)
        return 1

    def _build_url(self, tid, page, ext):
        """pathinfo: /show/id/{tid}[/by/{order}][/class/{c}][/area/{a}][/year/{y}][/lang/{l}][/letter/{e}][/page/{n}].html
        注意: 本站 Cloudflare 只放行「参数后置」写法; 页面里 class/喜剧/id/1.html 这种前置写法会被 403 盾拦,
        实测把 class/area/by 也移到 id 之后全部 200 (陷阱161)。"""
        seg = "/show/id/%s" % tid
        for key in ("by", "class", "area", "year", "lang", "letter"):
            if ext.get(key):
                seg += "/%s/%s" % (key, urllib.parse.quote(str(ext[key])))
        if page > 1:
            seg += "/page/%d" % page
        return "%s/index.php/vod%s.html" % (self.site_url, seg)

    # ================= 筛选面板: 运行时实时抓取 =================
    def _live_filters(self):
        """每次从网站分类页实时读取筛选面板, 网站选项变化(增删/改名/改顺序)即刻同步,
        彻底杜绝写死快照与网站不一致。网络失败时回退到逐字抄录的 FILTERS。"""
        out = {}
        label_key = {"类型": "class", "地区": "area", "年份": "year", "语言": "lang", "字母": "letter"}
        for c in CLASSES:
            tid = c["type_id"]
            try:
                html = self._fetch(self._build_url(tid, 1, {}))
            except Exception:
                html = ""
            if not html or html == "__CF_BLOCK__":
                out[tid] = FILTERS.get(tid, [])
                continue
            blocks = re.split(r'<div class="filter-text[^"]*">\s*<span>([^<]*)</span>\s*</div>', html)
            rows = []
            for i in range(1, len(blocks), 2):
                lab = blocks[i].strip()
                key = label_key.get(lab)
                if not key:
                    continue
                body = blocks[i + 1] if i + 1 < len(blocks) else ""
                ul = re.search(r'<ul class="swiper-wrapper">([\s\S]*?)</ul>', body, re.S)
                if not ul:
                    continue
                vals = []
                for m in re.finditer(r'<a[^>]*href="([^"]*)"[^>]*>([^<]+)</a>', ul.group(1), re.S):
                    href, name = m.group(1), self._clean(m.group(2))
                    if not name:
                        continue
                    # v: 从链接 pathinfo 段取真实值; "全部"/javascript 用空串
                    v = ""
                    sm = re.search(r'/%s/([^/]+?)(?:/|\.html)' % key, href)
                    if sm and name != "全部":
                        v = urllib.parse.unquote(sm.group(1))
                    vals.append({"n": name, "v": v})
                if vals:
                    rows.append({"key": key, "name": lab, "value": vals})
            # 排序行: 网站 by/time|hits|score 固定, 实时抓链接验证
            sorts = _SORTS[:]
            sm_rows = re.findall(r'href="[^"]*/by/(time|hits|score)[^"]*"[^>]*>([^<]*)</a>', html)
            if sm_rows:
                live_sorts = []
                seen = set()
                for v, nm in sm_rows:
                    nm = self._clean(nm)
                    if v in seen:
                        continue
                    seen.add(v)
                    live_sorts.append({"n": nm or {"time": "按最新", "hits": "按最热", "score": "按评分"}[v], "v": v})
                if live_sorts:
                    sorts = live_sorts
            rows.append({"key": "by", "name": "排序", "value": sorts})
            out[tid] = rows if rows else FILTERS.get(tid, [])
        return out

    # ================= TVBox 接口 =================
    def homeContent(self, filter=False):
        if filter:
            try:
                live = self._live_filters()
                if live and all(live.get(c["type_id"]) for c in CLASSES):
                    return {"class": CLASSES, "filters": live}
            except Exception as e:
                self.log("live filters fail, 用兜底: %s" % e)
        return {"class": CLASSES, "filters": FILTERS}

    def homeVideoContent(self):
        html = self._fetch(self.site_url + "/")
        return {"list": self._extract_videos(html)}

    def categoryContent(self, tid, pg, filter, extend):
        page = int(pg) if pg else 1
        if page < 1:
            page = 1
        if isinstance(extend, str):
            try:
                extend = json.loads(extend)
            except Exception:
                extend = {}
        extend = extend or {}
        ext = {k: v for k, v in extend.items() if v not in ("", None, "全部")}
        url = self._build_url(tid, page, ext)
        self.log("category: %s" % url)
        html = self._fetch(url)
        videos = self._extract_videos(html)
        pagecount = self._page_count(html)
        if pagecount < page:
            pagecount = page
        cap = len(videos) or 56
        stat = self._read_total(html)
        if stat is not None:
            total = stat
        else:
            # 兜底: 尾页实抓零头
            if pagecount > 1:
                tail_url = self._build_url(tid, pagecount, ext)
                tail_html = self._fetch(tail_url)
                n_tail = len(self._extract_videos(tail_html)) or cap
                total = (pagecount - 1) * cap + min(n_tail, cap)
            else:
                total = len(videos)
        self.log("category tid=%s pg=%d: %d条 pagecount=%d total=%d 筛选=%s"
                 % (tid, page, len(videos), pagecount, total, ext))
        return {
            "list": videos, "page": page, "pagecount": pagecount,
            "limit": cap, "total": total,
        }

    def searchContent(self, key, quick, pg="1"):
        page = int(pg) if pg else 1
        keyword = urllib.parse.quote(key)
        url = "%s/index.php/vod/search.html?wd=%s" % (self.site_url, keyword)
        self.log("search: %s" % url)
        html = ""
        for attempt in range(3):
            html = self._fetch(url, headers={"Referer": self.site_url + "/"})
            if html != "__CF_BLOCK__" and html:
                break
            self.log("search Cloudflare 盾 #%d, 退避重试" % attempt)
            time.sleep(0.8 * (attempt + 1))
        videos = self._extract_videos(html) if html != "__CF_BLOCK__" else []
        self.log("search '%s': %d条 %s" % (key, len(videos), "(盾拦截)" if html == "__CF_BLOCK__" else ""))
        return {
            "list": videos, "page": page,
            "pagecount": 1 if videos else 0,
            "limit": 56, "total": len(videos),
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
        if not html or html == "__CF_BLOCK__":
            return {"list": []}
        html_nc = re.sub(r"<!--[\s\S]*?-->", "", html)

        # 标题
        name = ""
        m = _RE_TITLE.search(html_nc)
        if m:
            name = self._clean(m.group(1))
        if not name:
            m = re.search(r"<title>(.*?)</title>", html_nc, re.S)
            if m:
                name = self._clean(m.group(1).split("_")[0].replace("《", "").replace("》", ""))
        name = name.strip() or vod_id

        # 封面
        pic = self.default_pic
        m = _RE_BG.search(html_nc)
        if m:
            pic = self._fix_url(m.group(1))

        # 元信息 (片名/状态/主演/导演/年份/地区/类型/上映/语言/更新/简介)
        info = {}
        for m in _RE_INFO_LI.finditer(html_nc):
            label = self._clean(m.group(1))
            val = self._clean(m.group(2))
            info[label] = val
        director = info.get("导演", "")
        actor = re.sub(r"\s+,\s*", ", ", info.get("主演", ""))
        year = info.get("年份", "")
        area = info.get("地区", "")
        vod_type = info.get("类型", "")
        remark = info.get("状态", "")

        # 类型标签 (this-desc-tags)
        tags = []
        m = _RE_TAGS.search(html_nc)
        if m:
            tags = [self._clean(x) for x in _RE_TAG_SPAN.findall(m.group(1)) if self._clean(x)]
        if tags and not vod_type:
            vod_type = " ".join(tags)

        # 简介: info-parameter 的"简介"行, 兜底 meta description
        content = info.get("简介", "")
        if not content:
            m = re.search(r'<meta[^>]*name="description"[^>]*content="([^"]*)"', html_nc, re.I)
            if m:
                content = self._clean(m.group(1))
                content = re.sub(r"^.*?(剧情介绍：|剧情：|讲述的是)", "", content)
        content = (INTRO_PREFIX + "\n" + content) if content else INTRO_PREFIX

        # ===== 线路与剧集: tab 与 anthology-list-box 按 DOM 顺序配对 =====
        tabs = []
        for m in _RE_LINE_TAB.finditer(html_nc):
            t = re.sub(r'<span[^>]*class="[^"]*badge[^"]*"[^>]*>[\s\S]*?</span>', '', m.group(1))
            tabs.append(self._clean(t).replace("\xa0", "").strip() or "线路")

        blocks = []
        for m in _RE_LINE_BOX.finditer(html_nc):
            eps = []
            for em in _RE_EP.finditer(m.group(0)):
                href = em.group(1).replace("&amp;", "&")
                ep_name = self._clean(em.group(2)) or ("第%d集" % (len(eps) + 1))
                eps.append((ep_name, href))
            if eps:
                blocks.append(eps)

        play_from = []
        play_url = []
        n = max(len(tabs), len(blocks))
        for i in range(n):
            line_name = tabs[i] if i < len(tabs) else ("线路%d" % (i + 1))
            eps = blocks[i] if i < len(blocks) else []
            if not eps:
                continue
            play_from.append(line_name)
            play_url.append("#".join("%s$%s" % (nm, h) for nm, h in eps))

        if not play_from:
            self.log("detail 无线路: %s" % url)
            return {"list": []}

        if len(play_from) > 1:
            remarks = "%d条线路" % len(play_from)
        else:
            remarks = remark or (play_url[0].split("#")[-1].split("$")[0] if play_url else "")

        return {"list": [{
            "vod_id": vod_id,
            "vod_name": name,
            "vod_pic": pic,
            "vod_remarks": remarks,
            "vod_year": year,
            "vod_area": area,
            "vod_type": vod_type,
            "vod_class": vod_type,
            "vod_actor": actor,
            "vod_director": director,
            "vod_content": content,
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url),
        }]}

    # -------- 播放: player_aaaa.url 二级 master 跟随 --------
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
        m = _RE_PLAYER_AA.search(html or "")
        if m:
            try:
                aa = json.loads(m.group(1))
                api_url = aa.get("url", "")
            except Exception:
                m2 = re.search(r'"url"\s*:\s*"([^"]+)"', m.group(1))
                if m2:
                    api_url = m2.group(1)
        if not api_url:
            m2 = re.search(r'"url"\s*:\s*"([^"]+\.m3u8[^"]*)"', html or "", re.I)
            if m2:
                api_url = m2.group(1)

        if api_url:
            api_url = api_url.replace("\\/", "/").replace("&amp;", "&")
            if api_url.startswith("/"):
                api_url = self.site_url + api_url
            real = self._resolve_master(api_url)
            res = {"parse": 0, "playUrl": "", "url": real,
                   "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}
            self._play_cache[play_page] = (now, res)
            self.log("  => m3u8: %s" % real[:160])
            return res

        res = {"parse": 1, "playUrl": "", "url": play_page,
               "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}
        self._play_cache[play_page] = (now, res)
        return res

    def _resolve_master(self, url):
        """二级 master (#EXT-X-STREAM-INF) urljoin 跟到单层子列表 (最多3层)"""
        depth = 0
        cur = url
        while depth < 3:
            try:
                rsp = self.fetch(cur, headers={"User-Agent": UA, "Referer": self.site_url + "/"}, timeout=15)
                text = rsp.text if hasattr(rsp, "text") else ""
            except Exception as e:
                self.log("resolve fail: %s" % e)
                return cur
            if "#EXTM3U" not in text or "#EXT-X-STREAM-INF" not in text:
                return cur
            m = _RE_MASTER_STREAM.search(text)
            if not m:
                return cur
            sub = m.group(1).strip().replace("\\/", "/")
            if sub.startswith("http"):
                cur = sub
            elif sub.startswith("/"):
                cur = urllib.parse.urljoin(cur, sub)
            else:
                cur = urllib.parse.urljoin(cur, sub)
            self.log("  master -> %s" % cur[:150])
            depth += 1
        return cur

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
