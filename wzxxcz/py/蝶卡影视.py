# coding=utf-8
"""
蝶卡影视网 diekawang.com | TVBox Python 爬虫 
站点: https://www.diekawang.com/  (自研 Nuxt SPA + 服务端 SEO 直出页)
关键:
  - 数量实时: 列表页 fed-count 服务端直出, 逐分类/筛选实时读 (零快照)
  - 路由: /vod/list/{page}/{tid}/{子类id}  (page 从 1 起, 0=全部)
  - 卡片: /vod/player/0/{vodId} + data-original 外链图 + rate评分
  - 详情: h1/label-list/score/text-main-info剧情/演员表/剧集(numberbox)
  - 播放: /openapi/playline/{lineId} -> info.file = m3u8 直链 (parse=0)
  - 副标题: playline.info.subTitle / 详情 label-list / 列表 rate
  - 简介添加指定前缀; 零依赖 urllib 兜底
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
    try:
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
                    print("[diekawang]", *a)
                except Exception:
                    pass

        Spider = _BaseSpider
    except ImportError:
        import gzip as _gz
        import ssl as _ssl
        import urllib.request as _uq

        class _Rsp:
            def __init__(self, data, headers):
                self.content = data
                self.text = data.decode("utf-8", "ignore")
                self.headers = headers

            def get(self, k, d=""):
                try:
                    return self.headers.get(k, d)
                except Exception:
                    return d

        class _BaseSpider:
            def __init__(self):
                pass

            def fetch(self, url, headers=None, **kw):
                timeout = kw.pop('timeout', 15)
                req = _uq.Request(url, headers=headers or {})
                ctx = _ssl._create_unverified_context()
                rsp = _uq.urlopen(req, timeout=timeout, context=ctx)
                data = rsp.read()
                rsp.close()
                hdr = dict(rsp.headers.items()) if hasattr(rsp, "headers") else {}
                if hdr.get("Content-Encoding", "") == "gzip":
                    try:
                        data = _gz.decompress(data)
                    except Exception:
                        pass
                return _Rsp(data, hdr)

            def log(self, *a, **kw):
                try:
                    print("[diekawang]", *a)
                except Exception:
                    pass

        Spider = _BaseSpider


HOST = "https://www.diekawang.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
DEFAULT_PIC = HOST + "/template/douhua/douhua.me.png"

INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"

# 6 分类逐字照网站导航
CLASSES = [
    {"type_id": "1", "type_name": "电影"},
    {"type_id": "2", "type_name": "电视剧"},
    {"type_id": "3", "type_name": "综艺"},
    {"type_id": "4", "type_name": "动漫"},
    {"type_id": "457", "type_name": "短剧大全"},
    {"type_id": "462", "type_name": "体育"},
]

# 类型维度逐字抄各分类筛选面板: /vod/list/1/{tid}/{子类id}
_TYPE_MAP = {
    "1": [("全部", "0"), ("动作片", "9"), ("喜剧片", "10"), ("爱情片", "11"),
          ("恐怖片", "12"), ("剧情片", "13"), ("科幻片", "14"), ("惊悚片", "15"),
          ("奇幻片", "16"), ("动画片", "17"), ("悬疑片", "18"), ("冒险片", "19"),
          ("纪录片", "20"), ("战争片", "21")],
    "2": [("全部", "0"), ("国产剧", "22"), ("香港剧", "23"), ("台湾剧", "24"),
          ("欧美剧", "25"), ("日本剧", "26"), ("韩国剧", "27"), ("泰国剧", "28"),
          ("海外剧", "29")],
    "3": [("全部", "0"), ("大陆综艺", "30"), ("港台综艺", "31"), ("日韩综艺", "32"),
          ("欧美综艺", "33"), ("海外综艺", "34")],
    "4": [("全部", "0"), ("国产动漫", "35"), ("日韩动漫", "36"), ("欧美动漫", "37"),
          ("海外动漫", "38"), ("港台动漫", "459")],
    "457": [("全部", "0"), ("漫剧", "540"), ("玄幻", "541"), ("剧情", "542"),
            ("女性成长", "543"), ("权谋", "544"), ("豪门", "545"), ("齐幻", "546"),
            ("宫斗", "547"), ("脑洞", "548"), ("科幻", "549"), ("冒险", "550"),
            ("仙侠", "551"), ("喜剧", "552"), ("动作", "553"), ("悬疑", "554"),
            ("战神", "555"), ("刑侦", "556"), ("求生", "557"), ("商战", "558"),
            ("恐怖", "559"), ("武侠", "560"), ("爱情", "561"), ("AI漫剧", "562"),
            ("擦边剧", "563")],
    "462": [("全部", "0")],
}

FILTERS = {}
for c in CLASSES:
    tid = c["type_id"]
    FILTERS[tid] = [{"key": "class", "name": "类型",
                     "value": [{"n": n, "v": v} for n, v in _TYPE_MAP.get(tid, [("全部", "0")])]}]

# ===================== 正则 =====================
# 列表卡片整块: <a href="/vod/player/0/{id}" ...> ... data-original ... rate ... 片名
_RE_CARD_BLOCK = re.compile(
    r'<a\b(?=[^>]*\bhref="/vod/player/\d+/\d+")[^>]*>([\s\S]{0,2500}?)</a>',
    re.S | re.I)
_RE_B_HREF = re.compile(r'href="/vod/player/(\d+)/(\d+)"', re.I)
_RE_B_PIC = re.compile(r'(?:data-original|data-src)="([^"]+)"', re.I)
_RE_B_NAME = re.compile(r'class="[^"]*(?:item-title|ohv-ellipsis)[^"]*"[^>]*>([\s\S]*?)</', re.I)
_RE_B_RATE = re.compile(r'class="[^"]*rate[^"]*"[^>]*>([\s\S]*?)</', re.I)
_RE_B_LABEL = re.compile(r'class="[^"]*Label-bottom-list[^"]*"[^>]*>([\s\S]*?)</div>', re.I)
# 搜索卡片: <a href="/vod/player/0/{id}" class="moon-item seachlist"> ... <h2>片名</h2> ... label-list
_RE_SEARCH_CARD = re.compile(
    r'<a\b[^>]*href="/vod/player/\d+/(\d+)"[^>]*class="[^"]*seachlist[^"]*"[^>]*>'
    r'([\s\S]{0,2000}?)</a>', re.I)

_RE_H1 = re.compile(r'<h1[^>]*>([\s\S]*?)</h1>', re.I)
_RE_LABEL_LIST = re.compile(r'class="label-list"[^>]*>([\s\S]*?)</div>', re.I)
_RE_SCORE = re.compile(r'class="score[^"]*"[^>]*>([\s\S]*?)</div>', re.I)
_RE_INTRO = re.compile(r'class="[^"]*text-main-info[^"]*"[^>]*>([\s\S]*?)</div>', re.S | re.I)
_RE_ACTOR_BLOCK = re.compile(
    r'class="[^"]*actor-list[^"]*"[^>]*>[\s\S]{0,200}?'
    r'class="[^"]*worker-name[^"]*"[^>]*>([^<]+)</a>'
    r'[\s\S]{0,200}?class="flex-r-s-s">([\s\S]*?)</div>', re.I)
_RE_EPISODE = re.compile(
    r'href="/vod/player/(\d+)/(\d+)"[^>]*class="numberbox[^"]*"[^>]*>([\s\S]*?)</a>', re.I)
_RE_LINE = re.compile(r'onclick="cupTab\(\s*(\d+)\s*\)"[^>]*>([^<]+)</span>', re.I)
_RE_FED_COUNT = re.compile(r'id="fed-count"[^>]*>\s*(\d+)', re.I)
_RE_PLAYLINE = re.compile(r'/openapi/playline/(\d+)')


class Spider(Spider):

    def getName(self):
        return "蝶卡影视"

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

    def _fetch(self, url, timeout=25, headers=None):
        h = dict(self.headers)
        if headers:
            h.update(headers)
        sleeps = [0, 1.0, 1.5, 2.0, 2.0]
        for attempt in range(len(sleeps)):
            try:
                rsp = self.fetch(url, headers=h, timeout=timeout)
                if hasattr(rsp, "text"):
                    text = rsp.text or ""
                elif hasattr(rsp, "content"):
                    text = rsp.content.decode("utf-8", "ignore")
                else:
                    text = str(rsp)
                if text and "diekawang" not in text and len(text) < 500:
                    text = ""
                if text:
                    return text
            except Exception as e:
                self.log("fetch FAIL(%d) %s -> %s" % (attempt, url, e))
                text = ""
            time.sleep(sleeps[attempt])
        return ""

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

    def _list_url(self, tid, sub_id, page):
        # /vod/list/{page}/{tid}/{子类id}  page 从 1 起
        return "%s/vod/list/%d/%s/%s" % (self.site_url, page, tid, sub_id or "0")

    def _real_total(self, html):
        # fed-count=网站服务端直出的实时影片总数(铁条件: 零快照, 与网站逐字一致)
        m = _RE_FED_COUNT.search(html) if html else None
        if m:
            try:
                return int(m.group(1))
            except Exception:
                pass
        return 0

    def _page_count(self, html):
        # 每页 10 条 -> 总页数
        total = self._real_total(html)
        if total:
            return max(1, (total + 9) // 10)
        return 1

    def _extract_videos(self, html):
        videos = []
        seen = set()
        if not html:
            return videos
        # 搜索结果卡片优先(结构不同: seachlist + data-src + h2 + label-list)
        for m in _RE_SEARCH_CARD.finditer(html):
            vod_id, block = m.group(1), m.group(2)
            href = "/vod/player/0/" + vod_id
            if href in seen:
                continue
            seen.add(href)
            name = ""
            nm = re.search(r'<h2[^>]*>([\s\S]*?)</h2>', block, re.I)
            if nm:
                name = self._clean(nm.group(1))
            pic = ""
            pm = _RE_B_PIC.search(block)
            if pm:
                pic = self._fix_url(pm.group(1))
            sub = ""
            lm = re.search(r'class="label-list"[^>]*>([\s\S]*?)</div>', block, re.I)
            if lm:
                sub = " ".join(self._clean(x) for x in
                               re.findall(r"<span[^>]*>([\s\S]*?)</span>", lm.group(1)))
            videos.append({
                "vod_id": href,
                "vod_name": name[:100] or vod_id,
                "vod_pic": pic or self.default_pic,
                "vod_remarks": sub,
            })
        if videos:
            return videos
        # 分类/首页卡片
        for m in _RE_CARD_BLOCK.finditer(html):
            hm = _RE_B_HREF.search(m.group(0))
            if not hm:
                continue
            line_id, vod_id = hm.group(1), hm.group(2)
            href = "/vod/player/0/" + vod_id
            if href in seen:
                continue
            seen.add(href)
            block = m.group(1)
            name = ""
            nm = _RE_B_NAME.search(block)
            if nm:
                name = self._clean(nm.group(1))
            if not name:
                am = re.search(r'\balt="([^"]+)"', m.group(0))
                if am:
                    name = self._clean(am.group(1))
            pic = ""
            pm = _RE_B_PIC.search(block)
            if pm:
                pic = self._fix_url(pm.group(1))
            # 副标题 = 评分 (网站卡片唯一的附加信息)
            sub = ""
            rm = _RE_B_RATE.search(block)
            if rm:
                sub = self._clean(rm.group(1))
            videos.append({
                "vod_id": href,
                "vod_name": name[:100] or vod_id,
                "vod_pic": pic or self.default_pic,
                "vod_remarks": sub,
            })
        return videos

    # ===================== TVBox 生命周期 =====================
    def homeContent(self, filter=False):
        return {"class": CLASSES, "filters": FILTERS}

    def homeVideoContent(self):
        html = self._fetch(self._list_url("1", "0", 1))
        return {"list": self._extract_videos(html)}

    def categoryContent(self, tid, pg, filter, extend):
        page = int(pg) if pg else 1
        if isinstance(extend, str):
            try:
                extend = json.loads(extend)
            except Exception:
                extend = {}
        if not extend:
            extend = {}
        sub_id = extend.get("class") or "0"
        url = self._list_url(tid, sub_id, page)
        self.log("category: %s" % url)
        html = self._fetch(url)
        videos = self._extract_videos(html)
        pagecount = self._page_count(html)
        real_total = self._real_total(html)
        if pagecount < page:
            pagecount = page
        self.log("  共%d条/页, 总页数%d, 网站总数%d" % (len(videos), pagecount, real_total))
        return {
            "list": videos, "page": page, "pagecount": pagecount,
            "limit": 10, "total": real_total or pagecount * 10,
        }

    def searchContent(self, key, quick, pg="1"):
        page = int(pg) if pg else 1
        keyword = urllib.parse.quote(key)
        # 搜索走服务端片段接口(前端 Nuxt 客户端渲染的同源接口)
        url = "%s/public/auto/search1.html?keyword=%s" % (self.site_url, keyword)
        self.log("search: %s" % url)
        html = self._fetch(url)
        videos = self._extract_videos(html)
        if not videos:
            # 兜底: 官方搜索页
            html = self._fetch("%s/search/index.html?keyword=%s" % (self.site_url, keyword))
            videos = self._extract_videos(html)
        return {"list": videos, "page": page, "pagecount": 1,
                "limit": 10, "total": len(videos)}

    def searchContentPage(self, key, quick, pg="1"):
        return self.searchContent(key, quick, pg)

    def detailContent(self, ids):
        if not ids:
            return {"list": []}
        url = str(ids[0])
        if not url.startswith("http"):
            url = self._fix_url(url)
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
            m = re.search(r"<title>(.*?)</title>", html, re.S)
            if m:
                name = self._clean(m.group(1).split("_")[0].split("-")[0])

        # 封面
        pic = self.default_pic
        m = re.search(r'\balt="([^"]*)"[^>]*data-original="([^"]+)"', html)
        if not m:
            m = re.search(r'data-original="([^"]+)"[^>]*\balt="', html)
        if m:
            pic = self._fix_url(m.group(2) if m.lastindex == 2 else m.group(1))

        # label-list: 日期/地区 ; score: 评分
        labels, area, year = [], "", ""
        m = _RE_LABEL_LIST.search(html)
        if m:
            labels = [self._clean(x) for x in re.findall(r"<span[^>]*>([\s\S]*?)</span>", m.group(1))]
        for x in labels:
            if "分" in x or not x:
                continue  # 评分
            if re.match(r"^\d{4}(-\d{2}-\d{2})?$", x):
                year = x[:4]
            elif not area:
                area = x

        # 剧情简介
        content = ""
        m = _RE_INTRO.search(html)
        if m:
            content = self._clean(m.group(1))
        content = INTRO_PREFIX + ("\n" + content if content else "")

        # 演员表: 导演 / 演员
        director, actor = "", ""
        for m in _RE_ACTOR_BLOCK.finditer(html):
            role = self._clean(m.group(1))
            names = self._clean(m.group(2))
            # 演员间以空白/换行分隔 -> 统一成 ", "
            names = re.sub(r"[\s,、/]+", ", ", names).strip(", ")
            names = re.sub(r",\s*,", ",", names)
            if "导演" in role:
                director = names
            elif "演员" in role or "主演" in role:
                actor = names

        # 剧集: href 第一个数字=lineId, 第二个=vodId
        eps = []
        for m in _RE_EPISODE.finditer(html):
            line_id, vod_id, inner = m.group(1), m.group(2), m.group(3)
            # inner 可能混入内联 <script>(var url1=...), 只取首个文本节点
            inner = re.split(r"<\s*(?:script|br|div|p)\b", inner, flags=re.I)[0]
            ep_name = self._clean(inner)
            ep_name = ep_name.split("var url1")[0].strip()
            if not ep_name:
                ep_name = "第%d集" % (len(eps) + 1)
            eps.append((ep_name, "/vod/player/%s/%s" % (line_id, vod_id)))
        # 去重(同一集可能多 tab 重复)
        uniq, seen = [], set()
        for nm, href in eps:
            if href in seen:
                continue
            seen.add(href)
            uniq.append((nm, href))
        eps = uniq
        self.log("  剧集: %d 条" % len(eps))

        # 线路名: cupTab tab (DOM 顺序=网站显示顺序)
        lines = []
        seen_l = set()
        for m in _RE_LINE.finditer(html):
            if m.group(1) in seen_l:
                continue
            seen_l.add(m.group(1))
            lines.append(self._clean(m.group(2)) or "线路")
        if not lines:
            lines = ["默认线路"]

        # 副标题: 详情 label-list 无独立别名 -> 用评分/年份地区组合
        # 列表卡片副标题是评分; 详情优先评分
        score = ""
        m = _RE_SCORE.search(html)
        if m:
            score = self._clean(m.group(1))
        sub = score or ("%d集" % len(eps) if eps else "")

        play_from = "$$$".join(lines)
        play_url = "#".join("%s$%s" % (nm, href) for nm, href in eps)

        vod = {
            "vod_id": url,
            "vod_name": name,
            "vod_pic": pic,
            "vod_content": content,
            "vod_actor": actor,
            "vod_director": director,
            "vod_sub": sub,
            "vod_remarks": sub or ("%d集" % len(eps) if eps else ""),
            "vod_year": year,
            "vod_area": area,
            "vod_lang": "",
            "type_name": "",
            "vod_play_from": play_from,
            "vod_play_url": play_url,
        }
        return {"list": [vod]}

    # ===================== 播放 =====================
    def playerContent(self, flag, id, vipFlags):
        play_page = id if id.startswith("http") else self._fix_url(id)
        self.log("player: %s" % play_page)
        now = int(time.time())
        if play_page in self._play_cache:
            ts, res = self._play_cache[play_page]
            if now - ts < 600:
                return res

        # 从播放页 URL 提取 lineId: /vod/player/{lineId}/{vodId}
        line_id = ""
        m = re.search(r"/vod/player/(\d+)/(\d+)", play_page)
        if m:
            line_id = m.group(1)

        # 若传入的是详情/列表 URL(0/{vodId}), 则抓详情提取第一个 lineId
        if not line_id or line_id == "0":
            html = self._fetch(play_page)
            if html:
                em = _RE_EPISODE.search(html)
                if em:
                    line_id = em.group(1)
                else:
                    pm = _RE_PLAYLINE.search(html)
                    if pm:
                        line_id = pm.group(1)

        real_m3u8 = ""
        if line_id and line_id != "0":
            api = "%s/openapi/playline/%s" % (self.site_url, line_id)
            self.log("  api: %s" % api)
            text = self._fetch(api, headers={"Accept": "application/json, text/plain, */*"})
            if text:
                try:
                    data = json.loads(text)
                    info = data.get("info") or {}
                    real_m3u8 = (info.get("file") or "").replace("\\/", "/")
                    sub = info.get("subTitle") or ""
                    if sub:
                        self.log("  subTitle: %s" % sub)
                except Exception as e:
                    self.log("  json FAIL: %s" % e)

        if real_m3u8.startswith("http"):
            res = {
                "parse": 0, "playUrl": "", "url": real_m3u8,
                "header": {"User-Agent": UA, "Referer": self.site_url + "/"},
            }
            self._play_cache[play_page] = (now, res)
            self.log("  => 直链: %s" % real_m3u8[:160])
            return res

        # 兜底: 交给壳子嗅探(失败不写缓存)
        return {"parse": 1, "playUrl": "", "url": play_page,
                "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}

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
            h = dict(self.headers)
            h["Referer"] = self.site_url + "/"
            rsp = self.fetch(url, headers=h, timeout=15)
            content = rsp.content
            ctype = rsp.headers.get("Content-Type", "image/jpeg") if hasattr(rsp, "headers") else "image/jpeg"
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
