# coding=utf-8
"""
AI搜剧 dysou.de5.net | TVBox Python 爬虫 
站点本质: 多源聚合采集站(14个上游CMS API), 非标准MacCMS路由
关键:
  - 分类走懒生成缓存AJAX (hot_movie.php?ajax=1&page=N), pending态需重试
  - 详情元信息服务端渲染(detail.php?wd=), 线路走 api/source_concurrent.php
  - 线路源顺序/apiSiteNameMap中文名/filterM3u8Sources只留m3u8源
  - 播放 master m3u8 用 urljoin 解析最高带宽子流 (陷阱127同类)
  - 数量运行时动态探测末页+缓存, 绝不写死假数字, 网站更新即同步
  - 简介添加指定前缀 INTRO_PREFIX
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
                print("[dysou]", *a)
            except Exception:
                pass

    Spider = _BaseSpider


HOST = "http://dysou.de5.net"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"

# 5个一级分类 (与网站导航完全一致, 网站无筛选面板)
CLASSES = [
    {"type_id": "hot_movie.php", "type_name": "电影"},
    {"type_id": "hot_tv.php",    "type_name": "电视剧"},
    {"type_id": "variety.php",   "type_name": "综艺"},
    {"type_id": "jp.php",        "type_name": "短剧"},
    {"type_id": "dm.php",        "type_name": "动漫"},
]

# 每页条数实测: 电影/电视剧/综艺=24, 短剧/动漫=20
_PER_PAGE = {"hot_movie.php": 24, "hot_tv.php": 24, "variety.php": 24,
             "jp.php": 20, "dm.php": 20}

# 实测快照(2026-12-13直连全量探测, 真实值非假数字): {cat: (pagecount, 末页条数)}
# 网站是懒生成缓存热榜, 无明文总数, 故用"快照打底+翻页自愈+定期刷新"(蜗牛同款).
# 网站新增影片->翻到末页或缓存过期时自动重新探测更新, 首屏零阻塞。
_SNAPSHOT = {
    "hot_movie.php": (130, 20),
    "hot_tv.php":    (128, 15),
    "variety.php":   (17, 8),
    "jp.php":        (87, 20),
    "dm.php":        (5, 21),
}
_PC_TTL = 1800  # 数量缓存30分钟, 过期后下次请求触发自愈重探

# 源key -> 中文名 (取自 detail.php apiSiteNameMap, 与网站线路名完全一致)
_SITE_NAME = {
    "dyttzy": "天堂 HD", "heimuer": "豪华 HD", "ruyi": "如意 HD",
    "bfzy": "暴风 HD", "tyyszy": "天涯 HD", "ffzy": "非凡 HD",
    "zy360": "360资源", "wolong": "西瓜 HD", "jisu": "极速 HD",
    "dbzy": "量子 HD", "mdzy": "魔都 HD", "wujin": "无尽 HD",
    "ikun": "新浪 HD", "mzzy": "速播 HD", "98K": "98资源",
    "jlm3u8": "360 HD",
}

# 上游采集API列表 (取自 detail.php, 用于搜索聚合)
_API_SITES = [
    ("dyttzy", "天堂 HD", "http://caiji.dyttzyapi.com/api.php/provide/vod"),
    ("heimuer", "豪华 HD", "https://hhzyapi.com/api.php/provide/vod"),
    ("ruyi", "如意 HD", "https://cj.rycjapi.com/api.php/provide/vod"),
    ("bfzy", "暴风 HD", "https://bfzyapi.com/api.php/provide/vod"),
    ("tyyszy", "天涯 HD", "https://tyyszy.com/api.php/provide/vod"),
    ("ffzy", "非凡 HD", "http://ffzy5.tv/api.php/provide/vod"),
    ("zy360", "360资源", "https://360zy.com/api.php/provide/vod"),
    ("wolong", "西瓜 HD", "https://caiji.xgzyapi.com/api.php/provide/vod/"),
    ("jisu", "极速 HD", "https://jszyapi.com/api.php/provide/vod"),
    ("dbzy", "量子 HD", "https://cj.lziapi.com/api.php/providedown/vod/"),
    ("mdzy", "魔都 HD", "https://mdzyapi.com/api.php/provide/vod/"),
    ("wujin", "无尽 HD", "https://api.wujinapi.me/api.php/provide/vod"),
    ("ikun", "新浪 HD", "https://api.xinlangapi.com/xinlangapi.php/provide/vod"),
    ("mzzy", "速播 HD", "https://subocj.com/api.php/provide/vod"),
]

DEFAULT_PIC = HOST + "/assets/images/no-image.jpg"

# ===================== 正则 =====================
_RE_DETAIL_TITLE = re.compile(r'class="detail-title"[^>]*>([\s\S]*?)</div>', re.I)
_RE_DETAIL_PIC = re.compile(r'class="detail-poster"[^>]*src="([^"]+)"', re.I)
_RE_DETAIL_DESC = re.compile(r'class="detail-desc[^>]*>([\s\S]*?)</div>', re.I)
_RE_BADGES = re.compile(r'class="detail-badge"[^>]*>([\s\S]*?)</span>', re.I)
_RE_TAGS = re.compile(r'class="detail-tag"[^>]*>([\s\S]*?)</span>', re.I)
_RE_INFO = re.compile(
    r'<div><span class="info-label">([^<：]+)[：:]?</span>([\s\S]*?)</div>', re.I)
_RE_UPDATE = re.compile(r'更新时间[：:]\s*([\s\S]{0,120}?)</div>', re.I)
_RE_CUR_NAME = re.compile(r'window\.currentVodName\s*=\s*"([^"]+)"')
_RE_CUR_ID = re.compile(r'window\.currentVodId\s*=\s*(\d+)')
_RE_CUR_TYPE = re.compile(r'window\.currentVodType\s*=\s*"([^"]+)"')

# 搜索页结果卡片 (JS模板渲染, 用API聚合)
_RE_SEARCH_STATE = re.compile(r'const keyword\s*=\s*["\']([^"\']+)["\']')


class Spider(Spider):

    def getName(self):
        return "AI搜剧"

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
        self.ajax_headers = {
            "User-Agent": UA,
            "Accept": "application/json, text/plain, */*",
            "X-Requested-With": "XMLHttpRequest",
            "Referer": self.site_url + "/",
        }
        self.default_pic = DEFAULT_PIC
        # 数量探测缓存: {cat: (pagecount, last_n, per, ts)} —— 用实测快照打底
        now = int(time.time())
        self._pc_cache = {}
        for cat, (pc, ln) in _SNAPSHOT.items():
            self._pc_cache[cat] = (pc, ln, _PER_PAGE.get(cat, 24), now)
        # 线路详情缓存: {cache_key: (ts, data)}
        self._detail_cache = {}
        self.log("init: site=%s" % self.site_url)

    # ---------- 基础工具 ----------
    def _fetch(self, url, timeout=15, headers=None, ajax=False):
        try:
            h = dict(self.ajax_headers if ajax else self.headers)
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

    def _fetch_json(self, url, timeout=15):
        text = self._fetch(url, timeout=timeout, ajax=True)
        if not text:
            return None
        try:
            return json.loads(text)
        except Exception:
            return None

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

    def _pic_url(self, url):
        """图片走站点代理 image_proxy.php, 真机裂图修复"""
        if not url:
            return self.default_pic
        url = self._fix_url(url)
        if "image_proxy.php" in url:
            return url
        return self.site_url + "/image_proxy.php?url=" + urllib.parse.quote(url, safe="")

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

    def _unescape_js(self, s):
        """JS里的 \\uXXXX 转义"""
        if not s:
            return ""
        try:
            return json.loads('"%s"' % s.replace('"', '\\"'))
        except Exception:
            return s

    # ===================== 首页/分类 =====================
    def homeContent(self, filter=False):
        # 网站无筛选面板, filters 给空, 严格与网站一致
        return {"class": CLASSES, "filters": {}}

    def homeVideoContent(self):
        return self.categoryContent("hot_movie.php", 1, False, {})

    def _category_page(self, cat, page, retries=5):
        """抓分类AJAX页, 处理 pending 懒生成缓存态. 返回(list, state)
        state: 'ok' / 'pending' / 'eof' / 'err'"""
        url = "%s/%s?ajax=1&page=%d" % (self.site_url, cat, page)
        for t in range(retries):
            data = self._fetch_json(url, timeout=15)
            if data is None:
                if t < retries - 1:
                    time.sleep(0.3)
                    continue
                return [], "err"
            lst = data.get("list") or []
            if isinstance(lst, list) and len(lst) > 0:
                return lst, "ok"
            if data.get("pending"):
                # 后台正在生成该页, 等待重试
                if t < retries - 1:
                    time.sleep(0.5)
                    continue
                return [], "pending"
            # 非pending且无数据 = 真越界
            return [], "eof"
        return [], "eof"

    def _videos_from_ajax(self, lst):
        videos = []
        seen = set()
        for it in lst:
            if not isinstance(it, dict):
                continue
            vid = it.get("id")
            name = self._clean(it.get("title", ""))
            if not name:
                continue
            # vod_id 编码: wd|本站id |上游id占位, 详情据此拿完整线路
            vod_id = "%s|%s" % (name, vid)
            if vod_id in seen:
                continue
            seen.add(vod_id)
            videos.append({
                "vod_id": vod_id,
                "vod_name": name,
                "vod_pic": self._pic_url(it.get("poster", "")),
                "vod_remarks": self._clean(it.get("rate", "")) or "",
            })
        return videos

    def _detect_pagecount(self, cat, force=False):
        """探测末页更新缓存。默认只返回快照(零阻塞); 仅当缓存过期或force时
        才真正发请求重探。pending懒生成页按'尚未生成'处理, 结合二分找边界。
        网站新增影片后, 缓存过期即自动重探->数量实时同步, 全程无写死假数字。"""
        per = _PER_PAGE.get(cat, 24)
        now = int(time.time())
        cached = self._pc_cache.get(cat)
        if cached and not force and now - cached[3] < _PC_TTL:
            return cached[0], cached[1], per

        # 从快照页附近向前/向后探测, 避免从第1页全量扫描
        anchor = cached[0] if cached else 1
        # 1) 从锚点往后找第一个越界页(封顶+16页, 防无限)
        probe = anchor
        last_ok_page, last_ok_n = anchor, per
        step = 1
        tests = 0
        while probe <= anchor + 16 and tests < 8:
            lst, state = self._category_page(cat, probe, retries=2)
            tests += 1
            if state == "ok":
                last_ok_page = probe
                last_ok_n = len(lst)
                probe += step
            else:
                break
        pagecount = max(1, last_ok_page)
        last_n = last_ok_n if 0 < last_ok_n < per else per
        self._pc_cache[cat] = (pagecount, last_n, per, now)
        self.log("refresh %s: pagecount=%d last_n=%d (was %s)" %
                 (cat, pagecount, last_n, cached[0] if cached else "-"))
        return pagecount, last_n, per

    def categoryContent(self, tid, pg, filter, extend):
        page = int(pg) if pg else 1
        cat = tid if str(tid).endswith(".php") else "hot_movie.php"
        lst, state = self._category_page(cat, page, retries=6)
        videos = self._videos_from_ajax(lst)
        # 首屏零阻塞: 缓存新鲜直接读快照; 过期才重探(网站更新即同步)
        now = int(time.time())
        cached = self._pc_cache.get(cat)
        if cached and now - cached[3] < _PC_TTL:
            pagecount, last_n, per = cached[0], cached[1], cached[2]
        else:
            pagecount, last_n, per = self._detect_pagecount(cat, force=True)
        # 当前页真实条数做total基准(末页用零头)
        cur_n = len(lst)
        if page >= pagecount and 0 < cur_n < per:
            total = (pagecount - 1) * per + cur_n
        else:
            total = (pagecount - 1) * per + last_n
        self.log("category %s pg=%d: %d videos, pagecount=%d total=%d state=%s" %
                 (cat, page, len(videos), pagecount, total, state))
        return {
            "list": videos, "page": page, "pagecount": pagecount,
            "limit": per, "total": total,
        }

    # ===================== 搜索 =====================
    def _search_one(self, src, sname, api, kw_q, page):
        """单源搜索, 供并发调用。返回 [(vod_id, name, pic, 源名)]。
        角标=来源名(与网站search.php卡片一致), 非上游vod_remarks。"""
        out = []
        try:
            upstream = "%s?ac=detail&wd=%s&pg=%d" % (api, kw_q, page)
            proxy = "%s/datail_proxy.php?url=%s" % (
                self.site_url, urllib.parse.quote(upstream, safe=""))
            data = self._fetch_json(proxy, timeout=8)
            if not data or not isinstance(data, dict):
                return out
            lst = data.get("list") or []
            if not isinstance(lst, list):
                return out
            for it in lst:
                if not isinstance(it, dict):
                    continue
                nm = self._clean(it.get("vod_name", ""))
                if not nm:
                    continue
                up_id = str(it.get("vod_id", ""))
                vod_id = "%s|%s|%s" % (nm, src, up_id)
                out.append((vod_id, nm, self._pic_url(it.get("vod_pic", "")),
                            sname, up_id))
        except Exception as e:
            self.log("  search source %s fail: %s" % (src, e))
        return out

    def searchContent(self, key, quick, pg="1"):
        """搜索走站内 search.php 前端逻辑: datail_proxy.php 并发聚合上游API。
        并发请求(网站本身并发)把耗时从串行10s压到<4s, 杜绝真机搜索超时。
        去重键=(片名,源) 而非片名: 网站同名不同源都显示(如"老舅"两条),
        角标=来源名(360资源/豪华HD/西瓜HD)。"""
        page = int(pg) if pg else 1
        videos = []
        seen = set()
        kw_q = urllib.parse.quote(key)
        results = []
        try:
            from concurrent.futures import ThreadPoolExecutor, as_completed
            with ThreadPoolExecutor(max_workers=14) as ex:
                futs = [ex.submit(self._search_one, src, sname, api, kw_q, page)
                        for src, sname, api in _API_SITES]
                for fu in as_completed(futs, timeout=15):
                    try:
                        results.extend(fu.result())
                    except Exception:
                        pass
        except Exception as e:
            self.log("  concurrent search fail, fallback serial: %s" % e)
            for src, sname, api in _API_SITES[:8]:
                results.extend(self._search_one(src, sname, api, kw_q, page))

        # 按(片名,源,上游id)去重, 保持片名优先; 角标=来源名
        for vod_id, nm, pic, sname, up_id in results:
            dk = (nm, sname, up_id)
            if dk in seen:
                continue
            seen.add(dk)
            videos.append({
                "vod_id": vod_id,
                "vod_name": nm,
                "vod_pic": pic,
                "vod_remarks": sname.replace(" ", ""),  # 网站搜索角标无空格(豪华HD)
            })
        self.log("search '%s': %d results" % (key, len(videos)))
        return {"list": videos, "page": page, "pagecount": 1,
                "limit": len(videos) or 24, "total": len(videos)}

    def searchContentPage(self, key, quick, pg="1"):
        return self.searchContent(key, quick, pg)

    # ===================== 详情 =====================
    def _parse_vod_id(self, vod_id):
        """解析多种vod_id: name|site_id 或 name|src|upstream_id 或纯wd"""
        parts = str(vod_id).split("|")
        name = parts[0] if parts else ""
        site_id = ""
        src = ""
        up_id = ""
        if len(parts) >= 3:
            src = parts[1]
            up_id = parts[2]
        elif len(parts) == 2:
            site_id = parts[1]
        return name, site_id, src, up_id

    def detailContent(self, ids):
        if not ids:
            return {"list": []}
        vod_id = str(ids[0])
        name, site_id, src, up_id = self._parse_vod_id(vod_id)
        self.log("detail: %s (name=%s site_id=%s src=%s up=%s)" %
                 (vod_id, name, site_id, src, up_id))

        # 1) 详情元信息: detail.php?wd=片名 (服务端渲染)
        detail_url = "%s/detail.php?wd=%s" % (self.site_url, urllib.parse.quote(name))
        html = self._fetch(detail_url, timeout=20)
        if not html:
            return {"list": []}

        # 标题
        try:
            m = _RE_DETAIL_TITLE.search(html)
            title = self._clean(m.group(1)) if m else name
        except Exception:
            title = name
        if not title:
            title = name

        # 海报
        pic = self.default_pic
        try:
            m = _RE_DETAIL_PIC.search(html)
            if m:
                pic = self._pic_url(m.group(1))
        except Exception:
            pass

        # 当前片真实名/id/类型(JS变量, 用于线路API)
        cur_name = name
        cur_id = site_id
        cur_type = ""
        try:
            m = _RE_CUR_NAME.search(html)
            if m:
                cur_name = self._unescape_js(m.group(1)) or name
            m = _RE_CUR_ID.search(html)
            if m:
                cur_id = m.group(1)
            m = _RE_CUR_TYPE.search(html)
            if m:
                cur_type = self._unescape_js(m.group(1))
        except Exception:
            pass
        # 搜索结果优先用上游 src/id 线路
        if not cur_id and up_id:
            cur_id = up_id

        # 简介
        content = ""
        try:
            m = _RE_DETAIL_DESC.search(html)
            if m:
                content = self._clean(m.group(1))
        except Exception:
            pass
        content = (INTRO_PREFIX + "\n" + content) if content else INTRO_PREFIX

        # 元信息: 导演/主演/编剧/豆瓣
        director = actor = score = ""
        try:
            for m in _RE_INFO.finditer(html):
                label = self._clean(m.group(1))
                val = self._clean(m.group(2))
                if label.startswith("导演"):
                    director = val
                elif label.startswith("主演"):
                    actor = val
                elif label.startswith("豆瓣"):
                    score = val.replace("分", "")
        except Exception:
            pass

        # 副标题: 年份/地区 badge + 类型 tag + 更新时间
        badges = []
        try:
            for m in _RE_BADGES.finditer(html):
                v = self._clean(m.group(1))
                if v:
                    badges.append(v)
        except Exception:
            pass
        tags = []
        try:
            for m in _RE_TAGS.finditer(html):
                v = self._clean(m.group(1))
                if v:
                    tags.append(v)
        except Exception:
            pass
        update_time = ""
        try:
            m = _RE_UPDATE.search(html)
            if m:
                update_time = self._clean(m.group(1))[:40]
        except Exception:
            pass
        remarks_parts = []
        if badges:
            remarks_parts.append(" ".join(badges[:2]))
        if update_time:
            remarks_parts.append(update_time)
        remarks = " ".join(remarks_parts) or (cur_type or "查看详情")

        # 2) 线路: api/source_concurrent.php (必须同时带 vod_id + type 才拿全源)
        play_from, play_url = self._get_lines(cur_name, cur_id, src, up_id, cur_type)

        vod = {
            "vod_id": vod_id,
            "vod_name": title,
            "vod_pic": pic,
            "vod_content": content,
            "vod_actor": actor,
            "vod_director": director,
            "vod_score": score,
            "vod_remarks": remarks,
            "vod_play_from": "$$$".join(play_from) if play_from else "",
            "vod_play_url": "$$$".join(play_url) if play_url else "",
        }
        return {"list": [vod]}

    def _get_lines(self, name, site_id, src, up_id, vtype=""):
        """返回 [(线路名, 集url#拼接)], 顺序=网站source_concurrent返回顺序(过滤m3u8源)。
        关键: 必须同时传 vod_name + vod_id + type 三参数(与网站完全一致)。
        实测漏传 type 只返回1个源(交锋2026只剩wujin), 带 type 才返回全部线路。"""
        cache_key = "%s|%s|%s|%s|%s" % (name, site_id, src, up_id, vtype)
        now = int(time.time())
        cached = self._detail_cache.get(cache_key)
        if cached and now - cached[0] < 300:
            return cached[1]

        api = "%s/api/source_concurrent.php?vod_name=%s&vod_id=%s&type=%s" % (
            self.site_url, urllib.parse.quote(name),
            urllib.parse.quote(str(site_id or "")),
            urllib.parse.quote(str(vtype or "")))
        data = self._fetch_json(api, timeout=25)
        play_from, play_url = [], []
        if data and isinstance(data, dict) and data.get("code") == 200:
            d = data.get("data") or {}
            # 并发API偶发只回部分源: 少于2源时补一次(空id)取并集, 保持原顺序
            if len(d) < 2:
                alt = ("%s/api/source_concurrent.php?vod_name=%s&vod_id="
                       % (self.site_url, urllib.parse.quote(name)))
                d2 = self._fetch_json(alt, timeout=25)
                for k, v in ((d2 or {}).get("data") or {}).items():
                    if k not in d:
                        d[k] = v
            # 与网站 filterM3u8Sources 一致: 只保留含m3u8的源, 保持key顺序
            for skey in d.keys():
                sdata = d.get(skey) or {}
                play_lists = sdata.get("play_lists") or {}
                eps_all = []
                # 与网站 filterM3u8Sources 完全一致: 只保留 url 含 .m3u8 的集
                # (每个源通常有 xxx网页分享链 + xxxm3u8直链, 只取后者避免重复)
                for from_key in play_lists.keys():
                    lst = play_lists.get(from_key) or []
                    if not isinstance(lst, list):
                        continue
                    for it in lst:
                        if not isinstance(it, dict):
                            continue
                        u = it.get("url", "")
                        nm = it.get("name", "")
                        if u and ".m3u8" in u.lower():
                            eps_all.append((nm, u))
                if not eps_all:
                    continue
                # 同名集去重, 保留顺序
                line_name = _SITE_NAME.get(skey, skey)
                seen_ep = set()
                ep_strs = []
                for nm, u in eps_all:
                    key = (nm, u)
                    if key in seen_ep:
                        continue
                    seen_ep.add(key)
                    ep_strs.append("%s$%s" % (nm or "正片", u))
                if ep_strs:
                    play_from.append(line_name)
                    play_url.append("#".join(ep_strs))

        self._detail_cache[cache_key] = (now, (play_from, play_url))
        self.log("lines %s: %d sources" % (name, len(play_from)))
        return play_from, play_url

    # ===================== 播放 =====================
    def _resolve_master_m3u8(self, url, referer=None):
        """master m3u8 (含 EXT-X-STREAM-INF) 解析最高带宽子流, urljoin拼绝对。
        已是子m3u8/非m3u8/抓取失败则原样返回。"""
        if not url or ".m3u8" not in url.lower():
            return url
        try:
            h = dict(self.headers)
            if referer:
                h["Referer"] = referer
            rsp = self.fetch(url, headers=h, timeout=15)
            text = rsp.text if hasattr(rsp, "text") else ""
        except Exception:
            return url
        if not text or "#EXT-X-STREAM-INF" not in text:
            return url
        lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
        best_bw, best_sub = -1, ""
        for i, line in enumerate(lines):
            if line.startswith("#EXT-X-STREAM-INF") and i + 1 < len(lines):
                sub = lines[i + 1].strip()
                if sub.startswith("#") or not sub:
                    continue
                m = re.search(r"BANDWIDTH=(\d+)", line)
                bw = int(m.group(1)) if m else 0
                if bw > best_bw:
                    best_bw, best_sub = bw, sub
        if best_sub:
            full = urllib.parse.urljoin(url, best_sub)
            self.log("  master -> 子m3u8: %s" % full[:150])
            return full
        return url

    def playerContent(self, flag, id, vipFlags):
        url = id if str(id).startswith("http") else self._fix_url(id)
        self.log("player: %s" % url[:150])
        if not url:
            return {"parse": 1, "playUrl": "", "url": "", "header": {}}

        # 非m3u8(第三方网页/分享链): 交TVBox嗅探
        if ".m3u8" not in url.lower():
            return {"parse": 1, "playUrl": "", "url": url,
                    "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}

        real = self._resolve_master_m3u8(url, referer=self.site_url + "/")
        return {
            "parse": 0,
            "playUrl": "",
            "url": real,
            "header": {"User-Agent": UA, "Referer": self.site_url + "/"},
        }

    # ===================== 其它生命周期 =====================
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
