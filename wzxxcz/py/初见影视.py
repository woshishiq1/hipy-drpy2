# coding=utf-8
"""
初见影视 cjysw.cc | TVBox Python 爬虫 (MacCMS V10 / mxpro 模板)
关键：
  - 分类/筛选：/vodshow/{tid}-{area}--{by}--{lang}-{letter}---{page}---{year}.html (12段)
  - 数量实时同步：分页条「尾页」链接明文总页数 + 每页45张 + 末页实际卡片数，
    网站更新影片→尾页数/末页零头变化→下次请求即同步，绝不写死假数字
  - 线路顺序：详情页 tab DOM 顺序取线路名，panel 顺序取 sid，逐项对应（tab名与sid顺序不一致！）
  - 播放：player_aaaa 明文 JSON 的 url 即真实直链
  - 简介添加指定前缀 INTRO_PREFIX
  - 副标题：列表卡片 module-item-note / 详情「备注」字段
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
                print("[cjysw]", *a)
            except Exception:
                pass

    Spider = _BaseSpider


HOST = "https://cjysw.cc"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
DEFAULT_PIC = HOST + "/template/mxpro/mxtheme/images/load.gif"

INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"

# 网站顶部导航的影视分类（顺序与网站一致）
CLASSES = [
    {"type_id": "60", "type_name": "Netflix"},
    {"type_id": "1",  "type_name": "电影"},
    {"type_id": "15", "type_name": "剧集"},
    {"type_id": "30", "type_name": "动漫"},
    {"type_id": "24", "type_name": "综艺"},
    {"type_id": "63", "type_name": "纪录片"},
    {"type_id": "47", "type_name": "短剧"},
]

# 类型子分类（网站筛选面板「类型」维度，name->tid）
_TYPE_MAP = {
    "1":  ["全部", "动作片", "喜剧片", "爱情片", "科幻片", "恐怖片", "剧情片",
           "战争片", "悬疑片", "动画片", "犯罪片", "奇幻片", "其他片"],
    "15": ["全部", "国产剧", "香港剧", "台湾剧", "美国剧", "韩国剧", "日本剧",
           "海外剧", "泰剧", "其他剧"],
    "30": ["全部", "国产动漫", "日韩动漫", "欧美动漫", "港台动漫", "海外动漫"],
    "24": ["全部", "大陆综艺", "日韩综艺", "港台综艺", "欧美综艺", "演唱会"],
    "63": ["全部"],
    "47": ["全部", "有声动漫", "女频恋爱", "反转爽剧", "脑洞悬疑", "年代穿越",
           "古装仙侠", "现代都市", "漫剧"],
    "60": ["全部", "自制剧", "电影"],
}
# 类型对应的真实 tid（子分类链接是切 tid，非段内筛选）
_TYPE_TID = {
    "1":  {"全部": "1", "动作片": "2", "喜剧片": "3", "爱情片": "4", "科幻片": "5",
           "恐怖片": "6", "剧情片": "7", "战争片": "8", "悬疑片": "10",
           "动画片": "11", "犯罪片": "12", "奇幻片": "13", "其他片": "67"},
    "15": {"全部": "15", "国产剧": "16", "香港剧": "17", "台湾剧": "18",
           "美国剧": "19", "韩国剧": "20", "日本剧": "21", "海外剧": "22",
           "泰剧": "23", "其他剧": "68"},
    "30": {"全部": "30", "国产动漫": "31", "日韩动漫": "32", "欧美动漫": "33",
           "港台动漫": "34", "海外动漫": "35"},
    "24": {"全部": "24", "大陆综艺": "25", "日韩综艺": "26", "港台综艺": "27",
           "欧美综艺": "28", "演唱会": "29"},
    "63": {"全部": "63"},
    "47": {"全部": "47", "有声动漫": "48", "女频恋爱": "49", "反转爽剧": "50",
           "脑洞悬疑": "51", "年代穿越": "52", "古装仙侠": "53", "现代都市": "54",
           "漫剧": "66"},
    "60": {"全部": "60", "自制剧": "61", "电影": "62"},
}

# 地区/语言维度按分类各不同（从网站筛选面板逐项实测）；短剧(47)无此两维
_AREAS_BY_TID = {
    "60": ["全部", "大陆", "香港", "台湾", "韩国", "美国", "法国", "英国", "日本", "德国", "泰国", "印度", "意大利", "西班牙", "加拿大", "其他"],
    "1":  ["全部", "大陆", "香港", "台湾", "美国", "法国", "英国", "日本", "韩国", "德国", "泰国", "印度", "意大利", "西班牙", "加拿大", "其他"],
    "15": ["全部", "内地", "韩国", "香港", "台湾", "日本", "美国", "泰国", "英国", "新加坡", "其他"],
    "30": ["全部", "内地", "日本", "欧美", "其他"],
    "24": ["全部", "内地", "港台", "日韩", "欧美"],
    "63": ["全部", "大陆", "香港", "台湾", "美国", "法国", "英国", "日本", "韩国", "德国", "泰国", "印度", "意大利", "西班牙", "加拿大", "其他"],
}
_LANGS_BY_TID = {
    "60": ["全部", "国语", "英语", "韩语", "日语", "法语", "德语", "其它"],
    "1":  ["全部", "国语", "英语", "粤语", "闽南语", "韩语", "日语", "法语", "德语", "其它"],
    "15": ["全部", "国语", "英语", "粤语", "闽南语", "韩语", "日语", "其它"],
    "30": ["全部", "国语", "英语", "粤语", "闽南语", "韩语", "日语", "其它"],
    "24": ["全部", "国语", "英语", "粤语", "闽南语", "韩语", "日语", "其它"],
    "63": ["全部", "国语", "英语", "粤语", "闽南语", "韩语", "日语", "法语", "德语", "其它"],
}
_YEARS = ["全部"] + [str(y) for y in range(2026, 2013, -1)]
_LETTERS = ["字母"] + [chr(c) for c in range(ord('A'), ord('Z') + 1)] + ["0-9"]
_SORTS = [{"n": "时间排序", "v": "time"},
          {"n": "人气排序", "v": "hits"},
          {"n": "评分排序", "v": "score"}]


def _filter_opts(names):
    """把维度选项名转成筛选 value；「全部」「字母」=空值。"""
    return [{"n": x, "v": "" if x in ("全部", "字母") else x} for x in names]


FILTERS = {}
for c in CLASSES:
    tid = c["type_id"]
    fl = []
    types = _TYPE_MAP.get(tid, ["全部"])
    if types != ["全部"]:                       # 纪录片无「类型」维度
        fl.append({"key": "class", "name": "类型",
                   "value": [{"n": x, "v": x} for x in types]})
    if tid in _AREAS_BY_TID:                    # 短剧无「地区」维度
        fl.append({"key": "area", "name": "地区", "value": _filter_opts(_AREAS_BY_TID[tid])})
    if tid in _LANGS_BY_TID:                    # 短剧无「语言」维度
        fl.append({"key": "lang", "name": "语言", "value": _filter_opts(_LANGS_BY_TID[tid])})
    fl.append({"key": "year", "name": "年份", "value": _filter_opts(_YEARS)})
    fl.append({"key": "letter", "name": "字母", "value": _filter_opts(_LETTERS)})
    fl.append({"key": "by", "name": "排序", "value": _SORTS})
    FILTERS[tid] = fl


# ===================== 正则 =====================
# 影片块：从 voddetail 链接起，到下一个 voddetail 链接前（兼容 poster/card 两种卡片）
_RE_VOD_BLOCK = re.compile(
    r'href="(/voddetail/\d+\.html)"([^>]*>)([\s\S]{0,900}?)(?=href="/voddetail/|\Z)',
    re.I)
_RE_NAME = re.compile(r'alt="([^"]+)"', re.I)
_RE_NAME_STRONG = re.compile(r'<strong>([^<]+)</strong>', re.I)
_RE_PIC = re.compile(r'(?:data-original|data-src|src)="([^"]+)"', re.I)
_RE_NOTE = re.compile(r'module-item-note"[^>]*>([^<]*)</div>', re.I)
_RE_POSTER_TITLE = re.compile(r'module-poster-item-title"[^>]*>([^<]*)</div>', re.I)

# 分页：尾页链接通用提取（兼容筛选态，如 /vodshow/15-内地-------20---.html）
# 页码是 12 段路由的第 9 段（segs[8]），前面地区/语言/年份等中文不影响
_RE_TAIL_PAGE = re.compile(r'href="(/vodshow/[^"]+)"[^>]*title="尾页"', re.I)
_RE_PAGELINK = re.compile(r'href="(/vodshow/[^"]+)"[^>]*title="尾页"', re.I)


def _page_no_from_show_url(url):
    """从 12 段 vodshow 路由取页码（第9段 segs[8]）；失败返回 0。"""
    try:
        core = url.split("/vodshow/", 1)[1].split(".html", 1)[0]
        segs = core.split("-")
        if len(segs) >= 12 and segs[8].isdigit():
            return int(segs[8])
    except Exception:
        pass
    return 0

# 详情
_RE_H1 = re.compile(r'<h1[^>]*>([\s\S]*?)</h1>', re.I)
_RE_TITLE = re.compile(r'<title>(.*?)</title>', re.S | re.I)
_RE_POSTER = re.compile(r'class="gen-movie-img"[^>]*src="([^"]+)"', re.I)
_RE_POSTER2 = re.compile(r'<img[^>]*src="([^"]+)"[^>]*alt="[^"]*"', re.I)
_RE_INFO_ITEM = re.compile(
    r'module-info-item-title">([^<]*?)[:：]\s*</span>\s*'
    r'<div class="module-info-item-content">([\s\S]*?)</div>', re.I)
_RE_KEYWORDS = re.compile(r'<meta[^>]*name="keywords"[^>]*content="([^"]*)"', re.I)
_RE_META_DESC = re.compile(r'<meta[^>]*name="description"[^>]*content="([^"]*)"', re.I)
_RE_DESC = re.compile(r'module-info-content[^>]*>([\s\S]*?)</div>', re.I)

# 线路 tab：data-dropdown-value 顺序 = 线路显示顺序
_RE_LINE_TAB = re.compile(
    r'class="module-tab-item[^"]*"\s+data-dropdown-value="([^"]+)"', re.I)
# 剧集容器：每个 module-list 内第一个 /vodplay/{id}-{sid}-{nid}
_RE_PANEL = re.compile(r'<div class="module-list[^"]*"[^>]*id="panel\d+"[^>]*>([\s\S]*?)</div>\s*</div>\s*</div>', re.I)
_RE_EP = re.compile(
    r'href="(/vodplay/\d+-(\d+)-\d+\.html)"[^>]*title="([^"]*)"[^>]*>\s*<span>([^<]*)</span>', re.I)
# 播放页当前线路名
_RE_CUR_LINE = re.compile(r'module-tab-value[^>]*>([^<]*)</span>', re.I)
_RE_PLAYER_AA = re.compile(r'var\s+player_aaaa\s*=\s*(\{[\s\S]*?\})\s*</script>', re.I)

PER_PAGE = 45              # 网站每页固定卡片数（实测）
PAGE_META_TTL = 300        # 数量元数据缓存秒数


class Spider(Spider):

    def getName(self):
        return "初见影视"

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
        self._page_meta = {}     # {cache_key: (pagecount, total, timestamp)}
        self.log("init: site=%s" % self.site_url)

    def _fetch(self, url, timeout=20, headers=None):
        """抓页面；偶发失败重试（真机偶发抓空的根治）。"""
        h = dict(self.headers)
        if headers:
            h.update(headers)
        last = ""
        for i in range(3):
            try:
                rsp = self.fetch(url, headers=h, timeout=timeout)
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
            if i < 2:
                time.sleep(0.3 * (i + 1))
        self.log("fetch FAIL %s -> %s" % (url, last))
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

    # ---------- 列表 ----------
    def _extract_videos(self, html):
        videos = []
        seen = set()
        if not html:
            return videos
        for m in _RE_VOD_BLOCK.finditer(html):
            href, head, body = m.groups()
            href = href.replace("&amp;", "&")
            if href in seen:
                continue
            seen.add(href)
            # 名称：body 的 alt / poster-title / head 的 title / strong
            # 注意：不能先用 head 的 title——首页 banner 的 title 可能是数字或无关内容
            name = ""
            mn = _RE_NAME.search(body)          # img alt 最可靠
            if mn:
                name = self._clean(mn.group(1))
            if not name:
                mn = _RE_POSTER_TITLE.search(body)
                if mn:
                    name = self._clean(mn.group(1))
            if not name:
                mn = _RE_NAME_STRONG.search(body)
                if mn:
                    name = self._clean(mn.group(1))
            if not name:
                mn = re.search(r'title="([^"]+)"', head)
                if mn:
                    name = self._clean(mn.group(1))
            # 跳过 banner/无效块：名称为纯数字ID 或空
            if not name or name.isdigit():
                continue
            # 图片
            pic = ""
            mp = _RE_PIC.search(body)
            if mp:
                pic = mp.group(1)
            # 副标题/备注
            note = ""
            mnote = _RE_NOTE.search(body)
            if mnote:
                note = self._clean(mnote.group(1))
            videos.append({
                "vod_id":      href,
                "vod_name":    name[:100] or href.split("/")[-1].split(".")[0],
                "vod_pic":     self._fix_url(pic) or self.default_pic,
                "vod_remarks": note,
            })
        return videos

    def _build_show_url(self, tid, page, extend):
        """构建 12 段筛选路由。
        段0=tid 段1=地区 段2=排序 段4=语言 段5=字母 段8=页码 段11=年份
        """
        area = extend.get("area", "") or ""
        lang = extend.get("lang", "") or ""
        letter = extend.get("letter", "") or ""
        by = extend.get("by", "") or ""
        year = extend.get("year", "") or ""
        # 类型维度：切 tid（子分类是独立 tid）
        cls = extend.get("class", "") or ""
        if cls and cls != "全部":
            real_tid = _TYPE_TID.get(tid, {}).get(cls, tid)
        else:
            real_tid = tid
        segs = [real_tid, area, by, "", lang, letter, "", "",
                str(page) if page > 1 else "", "", "", year]
        return "%s/vodshow/%s.html" % (self.site_url, "-".join(segs))

    def homeContent(self, filter=False):
        return {"class": CLASSES, "filters": FILTERS}

    def homeVideoContent(self):
        html = self._fetch(self.site_url + "/")
        self.log("home HTML 长度: %d" % len(html))
        return {"list": self._extract_videos(html)}

    def _detect_count(self, cache_key, url, html):
        """明文实时数量：尾页链接 + 每页45 + 末页实际卡片数。返回 (pagecount, total)。
        兼容筛选态：尾页链接页码藏在第9段（前面带地区/语言中文），不再只认纯数字链接。"""
        now = int(time.time())
        cached = self._page_meta.get(cache_key)
        if cached and (now - cached[2] < PAGE_META_TTL):
            return cached[0], cached[1]
        # 1) 从当前页读尾页（明文总页数）——通用取第9段页码
        pagecount = 0
        mtail = _RE_TAIL_PAGE.search(html)
        if mtail:
            pagecount = _page_no_from_show_url(mtail.group(1))
        # 兜底：从页面任意分页链接取最大页码
        if not pagecount:
            nums = [_page_no_from_show_url(u) for u in _RE_PAGELINK.findall(html)]
            nums = [n for n in nums if n > 0]
            pagecount = max(nums) if nums else 0
        # 2) 抓末页拿实际卡片数（末页一定有效）——基于当前 URL 的 12 段改 segs[8]
        last_n = 0
        if pagecount > 0:
            try:
                core = url.split("/vodshow/", 1)[1].split(".html", 1)[0]
                segs = core.split("-")
                if len(segs) >= 12:
                    segs[8] = str(pagecount)
                    last_url = "%s/vodshow/%s.html" % (self.site_url, "-".join(segs))
                    last_html = self._fetch(last_url)
                    last_n = last_html.count('module-poster-item module-item') or \
                             last_html.count('module-card-item module-item')
            except Exception as e:
                self.log("  末页抓取失败: %s" % e)
        if pagecount <= 0:
            pagecount = 1
        if last_n <= 0:
            last_n = PER_PAGE
        total = (pagecount - 1) * PER_PAGE + last_n
        self._page_meta[cache_key] = (pagecount, total, now)
        self.log("数量 %s: pagecount=%d total=%d (末页%d条)" %
                 (cache_key, pagecount, total, last_n))
        return pagecount, total

    def categoryContent(self, tid, pg, filter, extend):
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

        url = self._build_show_url(tid, page, extend)
        self.log("category: %s" % url)
        html = self._fetch(url)
        self.log("  HTML 长度: %d" % len(html))
        videos = self._extract_videos(html)

        cache_key = "cat_%s_%s" % (tid, "|".join("%s=%s" % (k, extend[k]) for k in sorted(extend)))
        pagecount, total = self._detect_count(cache_key, url, html)
        if not videos and page > pagecount:
            pagecount = max(1, page)
        return {
            "list": videos, "page": page,
            "pagecount": max(1, pagecount), "limit": PER_PAGE, "total": int(total),
        }

    def searchContent(self, key, quick, pg="1"):
        page = int(pg) if pg else 1
        keyword = urllib.parse.quote(str(key))
        url = "%s/vodsearch/-------------.html?wd=%s&page=%d" % (
            self.site_url, keyword, page)
        self.log("search: %s" % url)
        html = self._fetch(url)
        self.log("  HTML 长度: %d" % len(html))
        videos = self._extract_videos(html)
        return {
            "list": videos, "page": page,
            "pagecount": 1, "limit": PER_PAGE, "total": len(videos),
        }

    def searchContentPage(self, key, quick, pg="1"):
        return self.searchContent(key, quick, pg)

    # ---------- 详情 ----------
    def detailContent(self, ids):
        if not ids:
            return {"list": []}
        vod_id = str(ids[0])
        url = vod_id if vod_id.startswith("http") else self._fix_url(vod_id)
        self.log("detail: %s" % url)
        html = self._fetch(url)
        self.log("  HTML 长度: %d" % len(html))
        if not html:
            return {"list": []}

        # 标题
        name = ""
        m = _RE_H1.search(html)
        if m:
            name = self._clean(m.group(1))
        if not name:
            m = _RE_TITLE.search(html)
            if m:
                name = self._clean(m.group(1).split("_")[0].split(" - ")[0])
        name = re.sub(r"\s*\(\d{4}\)\s*$", "", name).strip() or vod_id

        # 封面
        pic = self.default_pic
        m = _RE_POSTER.search(html)
        if not m:
            m = _RE_POSTER2.search(html)
        if m:
            pic = self._fix_url(m.group(1))

        # 元信息 + 副标题（备注）
        director = actor = area = year = score = sub = ""
        for label, val in _RE_INFO_ITEM.findall(html):
            label = self._clean(label)
            val = self._clean(val)
            if "导演" in label:
                director = re.sub(r"[\s/]+$", "", val).strip()
            elif "主演" in label:
                actor = re.sub(r"\s*/\s*", ", ", val)
            elif "地区" in label:
                area = val
            elif "年份" in label or "上映" in label:
                year = val
            elif "评分" in label:
                if re.search(r"\d", val):
                    score = re.search(r"[\d.]+", val).group(0)
            elif "备注" in label or "状态" in label:
                sub = val
        # keywords 兜底：「片名,类型,年份,地区,...」
        mkw = _RE_KEYWORDS.search(html)
        kw = self._clean(mkw.group(1)) if mkw else ""
        if kw:
            parts = kw.split(",")
            # 找 4 位年份 与 地区
            for p in parts:
                p = p.strip()
                if not year and re.fullmatch(r"19\d{2}|20\d{2}", p):
                    year = p
                if not area and p in ("大陆", "中国大陆", "内地", "香港", "中国香港", "台湾", "中国台湾",
                                      "美国", "韩国", "日本", "英国", "法国", "德国", "泰国",
                                      "印度", "意大利", "西班牙", "加拿大", "新加坡", "其他"):
                    area = p
        # 演员末尾清理（meta description 提取常残留尾逗号/空格）
        actor = re.sub(r"[,，、\s]+$", "", actor).strip()
        # meta description 兜底主演：「...,主演：A,B,C。...」
        mdesc = _RE_META_DESC.search(html)
        if mdesc and not actor:
            desc = self._clean(mdesc.group(1))
            ma = re.search(r"主演[:：]\s*([^。]+)", desc)
            if ma:
                actor = ma.group(1).strip()
        # 副标题兜底：title 里 "片名 · 状态（年份）"
        if not sub:
            mt = _RE_TITLE.search(html)
            if mt:
                mm = re.search(r"·\s*([^（(]+)", mt.group(1))
                if mm:
                    sub = self._clean(mm.group(1))

        # 简介
        content = ""
        m = _RE_DESC.search(html)
        if m:
            content = self._clean(m.group(1))
        if not content:
            # meta description 兜底
            m = re.search(r'<meta[^>]*name="description"[^>]*content="([^"]*)"', html, re.I)
            if m:
                content = self._clean(m.group(1))
            if content:
                content = re.sub(r'^.*?。\s*', '', content, count=1)  # 去开头片名介绍
        content = (INTRO_PREFIX + "\n" + content) if content else INTRO_PREFIX

        # 线路 + 剧集：tab DOM 顺序 = 线路显示顺序；panel 顺序 = sid
        line_names = [self._clean(x) for x in _RE_LINE_TAB.findall(html)]
        panels = _RE_PANEL.findall(html)
        play_from, play_url = [], []
        for i, panel_html in enumerate(panels):
            eps = []
            for href, sid, title, span in _RE_EP.findall(panel_html):
                href = href.replace("&amp;", "&")
                # span 是干净的「第N集」，title 常带「播放逐玉」前缀，优先 span
                ep_name = self._clean(span) or self._clean(title) or "正片"
                eps.append((ep_name, href))
            if not eps:
                continue
            line_name = line_names[i] if i < len(line_names) else ("线路%d" % (i + 1))
            play_from.append(line_name)
            play_url.append("#".join("%s$%s" % (n, h) for n, h in eps))
        self.log("  线路: %s 剧集数: %s" %
                 (play_from, [len(x.split("#")) for x in play_url]))

        if not play_from:
            return {"list": []}

        return {"list": [{
            "vod_id": vod_id,
            "vod_name": name,
            "vod_pic": pic,
            "vod_content": content,
            "vod_actor": actor,
            "vod_director": director,
            "vod_score": score,
            "vod_remarks": sub or ("%d条线路" % len(play_from)),
            "vod_sub": sub,
            "vod_area": area,
            "vod_year": year,
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url":  "$$$".join(play_url),
        }]}

    # ---------- 播放 ----------
    def _resolve_master_m3u8(self, url):
        """若 url 是 master m3u8（含 #EXT-X-STREAM-INF），跟随第一个/最高带宽子流
        拼成绝对地址返回；已是子 m3u8 或抓取失败则返回原 url。真机 TVBox 对
        master 嵌套 m3u8 支持差，必须解析到子 m3u8 才能播放。"""
        if not url or not url.lower().split("?")[0].endswith(".m3u8"):
            return url
        try:
            h = self._fetch(url)
        except Exception:
            return url
        if not h or "#EXTM3U" not in h or "#EXT-X-STREAM-INF" not in h:
            return url                      # 已是子 m3u8 或直链，无需再解
        lines = [ln.strip() for ln in h.splitlines() if ln.strip()]
        best_url, best_bw = "", -1
        for i, line in enumerate(lines):
            if line.startswith("#EXT-X-STREAM-INF"):
                bw = 0
                mb = re.search(r"BANDWIDTH=(\d+)", line)
                if mb:
                    bw = int(mb.group(1))
                # 紧随其后的非注释行即子 m3u8 地址
                for j in range(i + 1, min(i + 4, len(lines))):
                    nxt = lines[j]
                    if nxt.startswith("#"):
                        continue
                    if bw > best_bw:
                        best_bw, best_url = bw, nxt
                    break
        if best_url:
            sub = urllib.parse.urljoin(url, best_url.replace("&amp;", "&"))
            self.log("  master→子m3u8: %s" % sub[:160])
            return sub
        return url

    def playerContent(self, flag, id, vipFlags):
        play_page = id if id.startswith("http") else self._fix_url(id)
        self.log("player: %s" % play_page)
        now = int(time.time())
        if play_page in self._play_cache:
            ts, res = self._play_cache[play_page]
            if now - ts < 600:
                return res

        html = self._fetch(play_page)
        m3u8 = ""
        if html:
            m = _RE_PLAYER_AA.search(html)
            if m:
                raw = m.group(1)
                try:
                    aa = json.loads(raw)
                    m3u8 = aa.get("url", "") or ""
                except Exception:
                    m2 = re.search(r'"url"\s*:\s*"([^"]+)"', raw)
                    if m2:
                        m3u8 = m2.group(1)
        if m3u8:
            m3u8 = m3u8.replace("\\/", "/").replace("&amp;", "&")
            # 关键：master m3u8 解析成子 m3u8，否则 TVBox 无法播放
            m3u8 = self._resolve_master_m3u8(m3u8)
            self.log("  直链: %s" % m3u8[:160])
            res = {
                "parse": 0, "playUrl": "", "url": m3u8,
                "header": {"User-Agent": UA, "Referer": self.site_url + "/"},
            }
            self._play_cache[play_page] = (now, res)
            return res
        # 兜底：交给 TVBox 嗅探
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
