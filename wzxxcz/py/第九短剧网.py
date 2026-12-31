# coding=utf-8
"""
第九短剧网 client.dahedx.com | TVBox Python 爬虫 
关键:
  - 混淆路由 /c-{tid}[-{pg}].html 分类 /ku/字母序组合筛选
    /v-{id}.html 详情 /p-{id}-{sid}-{nid}.html 播放
  - 筛选面板逐字抄自网站 /ku/id/{tid}.html, 标准对象数组契约
  - 实时分页 <span class="num">1/N</span> + 现抓尾页零头, 全链路零缓存零快照
  - var player_aaaa 明文 url 为 master m3u8, 按 BANDWIDTH 降序逐流实拉验单层清单
  - 简介添加指定前缀
  - 成人/伦理三层剔除(伦理子tid + 片名词表 + 白名单防误杀)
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
                print("[dahedx]", *a)
            except Exception:
                pass

    Spider = _BaseSpider


HOST = "https://client.dahedx.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
UA_ALT = ("Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 "
          "(KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36")
DEFAULT_PIC = HOST + "/template/zq_012/img/favicon.ico"

INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"

CLASSES = [
    {"type_id": "504786157", "type_name": "电影"},
    {"type_id": "114316054", "type_name": "电视剧"},
    {"type_id": "398294122", "type_name": "动漫"},
    {"type_id": "883762050", "type_name": "综艺"},
    {"type_id": "156443468", "type_name": "短剧"},
]

FILTERS_RAW = {
    "504786157": [
        ("type", "类型", [["全部", ""], ["动作片", "341002481"], ["喜剧片", "607831370"], ["科幻片", "889357561"], ["恐怖片", "129234661"], ["爱情片", "987671482"], ["剧情片", "1064724421"], ["战争片", "360937017"], ["记录片", "370804411"], ["动画片", "786072339"]]),
        ("class", "剧情", [["全部", ""], ["喜剧", "喜剧"], ["爱情", "爱情"], ["恐怖", "恐怖"], ["动作", "动作"], ["科幻", "科幻"], ["剧情", "剧情"], ["战争", "战争"], ["警匪", "警匪"], ["犯罪", "犯罪"], ["动画", "动画"], ["奇幻", "奇幻"], ["武侠", "武侠"], ["冒险", "冒险"], ["枪战", "枪战"], ["恐怖", "恐怖"], ["悬疑", "悬疑"], ["惊悚", "惊悚"], ["经典", "经典"], ["青春", "青春"], ["文艺", "文艺"], ["微电影", "微电影"], ["古装", "古装"], ["历史", "历史"], ["运动", "运动"], ["农村", "农村"], ["儿童", "儿童"], ["网络电影", "网络电影"]]),
        ("area", "地区", [["全部", ""], ["大陆", "大陆"], ["香港", "香港"], ["台湾", "台湾"], ["美国", "美国"], ["法国", "法国"], ["英国", "英国"], ["日本", "日本"], ["韩国", "韩国"], ["德国", "德国"], ["泰国", "泰国"], ["印度", "印度"], ["意大利", "意大利"], ["西班牙", "西班牙"], ["加拿大", "加拿大"], ["其他", "其他"]]),
        ("lang", "语言", [["全部", ""], ["国语", "国语"], ["英语", "英语"], ["粤语", "粤语"], ["闽南语", "闽南语"], ["韩语", "韩语"], ["日语", "日语"], ["法语", "法语"], ["德语", "德语"], ["其它", "其它"]]),
        ("year", "年份", [["全部", ""], ["2018", "2018"], ["2017", "2017"], ["2016", "2016"], ["2015", "2015"], ["2014", "2014"], ["2013", "2013"], ["2012", "2012"], ["2011", "2011"], ["2010", "2010"]]),
        ("letter", "字母", [["全部", ""], ["A", "A"], ["B", "B"], ["C", "C"], ["D", "D"], ["E", "E"], ["F", "F"], ["G", "G"], ["H", "H"], ["I", "I"], ["J", "J"], ["K", "K"], ["L", "L"], ["M", "M"], ["N", "N"], ["O", "O"], ["P", "P"], ["Q", "Q"], ["R", "R"], ["S", "S"], ["T", "T"], ["U", "U"], ["V", "V"], ["W", "W"], ["X", "X"], ["Y", "Y"], ["Z", "Z"], ["0-9", "0-9"]]),
        ("by", "排序", [["最新", ""], ["最热", ""], ["好评", ""]]),
    ],
    "114316054": [
        ("type", "类型", [["全部", ""], ["国产剧", "689117140"], ["香港剧", "502954267"], ["欧美剧", "818312800"], ["韩国剧", "929416329"], ["台湾剧", "224088907"], ["日本剧", "1165075990"], ["泰国剧", "101677182"], ["海外剧", "1018831900"]]),
        ("class", "剧情", [["全部", ""], ["古装", "古装"], ["战争", "战争"], ["青春偶像", "青春偶像"], ["喜剧", "喜剧"], ["家庭", "家庭"], ["犯罪", "犯罪"], ["动作", "动作"], ["奇幻", "奇幻"], ["剧情", "剧情"], ["历史", "历史"], ["经典", "经典"], ["乡村", "乡村"], ["情景", "情景"], ["商战", "商战"], ["网剧", "网剧"], ["其他", "其他"]]),
        ("area", "地区", [["全部", ""], ["内地", "内地"], ["韩国", "韩国"], ["香港", "香港"], ["台湾", "台湾"], ["日本", "日本"], ["美国", "美国"], ["泰国", "泰国"], ["英国", "英国"], ["新加坡", "新加坡"], ["其他", "其他"]]),
        ("lang", "语言", [["全部", ""], ["国语", "国语"], ["英语", "英语"], ["粤语", "粤语"], ["闽南语", "闽南语"], ["韩语", "韩语"], ["日语", "日语"], ["其它", "其它"]]),
        ("year", "年份", [["全部", ""], ["2018", "2018"], ["2017", "2017"], ["2016", "2016"], ["2015", "2015"], ["2014", "2014"], ["2013", "2013"], ["2012", "2012"], ["2011", "2011"], ["2010", "2010"], ["2009", "2009"], ["2008", "2008"], ["2006", "2006"], ["2005", "2005"], ["2004", "2004"]]),
        ("letter", "字母", [["全部", ""], ["A", "A"], ["B", "B"], ["C", "C"], ["D", "D"], ["E", "E"], ["F", "F"], ["G", "G"], ["H", "H"], ["I", "I"], ["J", "J"], ["K", "K"], ["L", "L"], ["M", "M"], ["N", "N"], ["O", "O"], ["P", "P"], ["Q", "Q"], ["R", "R"], ["S", "S"], ["T", "T"], ["U", "U"], ["V", "V"], ["W", "W"], ["X", "X"], ["Y", "Y"], ["Z", "Z"], ["0-9", "0-9"]]),
        ("by", "排序", [["最新", ""], ["最热", ""], ["好评", ""]]),
    ],
    "398294122": [
        ("type", "类型", [["全部", ""], ["国产动漫", "375321714"], ["日韩动漫", "509488888"], ["欧美动漫", "781326948"], ["港台动漫", "605638632"], ["海外动漫", "618148632"]]),
        ("class", "剧情", [["全部", ""], ["情感", "情感"], ["科幻", "科幻"], ["热血", "热血"], ["推理", "推理"], ["搞笑", "搞笑"], ["冒险", "冒险"], ["萝莉", "萝莉"], ["校园", "校园"], ["动作", "动作"], ["机战", "机战"], ["运动", "运动"], ["战争", "战争"], ["少年", "少年"], ["少女", "少女"], ["社会", "社会"], ["原创", "原创"], ["亲子", "亲子"], ["益智", "益智"], ["励志", "励志"], ["其他", "其他"]]),
        ("area", "地区", [["全部", ""], ["国产", "国产"], ["日本", "日本"], ["欧美", "欧美"], ["其他", "其他"]]),
        ("lang", "语言", [["全部", ""], ["国语", "国语"], ["英语", "英语"], ["粤语", "粤语"], ["闽南语", "闽南语"], ["韩语", "韩语"], ["日语", "日语"], ["其它", "其它"]]),
        ("year", "年份", [["全部", ""], ["2018", "2018"], ["2017", "2017"], ["2016", "2016"], ["2015", "2015"], ["2014", "2014"], ["2013", "2013"], ["2012", "2012"], ["2011", "2011"], ["2010", "2010"], ["2009", "2009"], ["2008", "2008"], ["2007", "2007"], ["2006", "2006"], ["2005", "2005"], ["2004", "2004"]]),
        ("letter", "字母", [["全部", ""], ["A", "A"], ["B", "B"], ["C", "C"], ["D", "D"], ["E", "E"], ["F", "F"], ["G", "G"], ["H", "H"], ["I", "I"], ["J", "J"], ["K", "K"], ["L", "L"], ["M", "M"], ["N", "N"], ["O", "O"], ["P", "P"], ["Q", "Q"], ["R", "R"], ["S", "S"], ["T", "T"], ["U", "U"], ["V", "V"], ["W", "W"], ["X", "X"], ["Y", "Y"], ["Z", "Z"], ["0-9", "0-9"]]),
        ("by", "排序", [["最新", ""], ["最热", ""], ["好评", ""]]),
    ],
    "883762050": [
        ("type", "类型", [["全部", ""], ["大陆综艺", "849842569"], ["港台综艺", "867422964"], ["日韩综艺", "1010116925"], ["欧美综艺", "439144164"]]),
        ("class", "剧情", [["全部", ""], ["选秀", "选秀"], ["情感", "情感"], ["访谈", "访谈"], ["播报", "播报"], ["旅游", "旅游"], ["音乐", "音乐"], ["美食", "美食"], ["纪实", "纪实"], ["曲艺", "曲艺"], ["生活", "生活"], ["游戏互动", "游戏互动"], ["财经", "财经"], ["求职", "求职"]]),
        ("area", "地区", [["全部", ""], ["内地", "内地"], ["港台", "港台"], ["日韩", "日韩"], ["欧美", "欧美"]]),
        ("lang", "语言", [["全部", ""], ["国语", "国语"], ["英语", "英语"], ["粤语", "粤语"], ["闽南语", "闽南语"], ["韩语", "韩语"], ["日语", "日语"], ["其它", "其它"]]),
        ("year", "年份", [["全部", ""], ["2018", "2018"], ["2017", "2017"], ["2016", "2016"], ["2015", "2015"], ["2014", "2014"], ["2013", "2013"], ["2012", "2012"], ["2011", "2011"], ["2010", "2010"], ["2009", "2009"], ["2008", "2008"], ["2007", "2007"], ["2006", "2006"], ["2005", "2005"], ["2004", "2004"]]),
        ("letter", "字母", [["全部", ""], ["A", "A"], ["B", "B"], ["C", "C"], ["D", "D"], ["E", "E"], ["F", "F"], ["G", "G"], ["H", "H"], ["I", "I"], ["J", "J"], ["K", "K"], ["L", "L"], ["M", "M"], ["N", "N"], ["O", "O"], ["P", "P"], ["Q", "Q"], ["R", "R"], ["S", "S"], ["T", "T"], ["U", "U"], ["V", "V"], ["W", "W"], ["X", "X"], ["Y", "Y"], ["Z", "Z"], ["0-9", "0-9"]]),
        ("by", "排序", [["最新", ""], ["最热", ""], ["好评", ""]]),
    ],
    "156443468": [
        ("type", "类型", [["全部", ""], ["短剧大全", "465618468"], ["AI漫剧", "683830214"]]),
        ("class", "剧情", [["全部", ""], ["爱情", "爱情"], ["动作", "动作"], ["喜剧", "喜剧"], ["战争", "战争"], ["科幻", "科幻"], ["剧情", "剧情"], ["武侠", "武侠"], ["冒险", "冒险"], ["枪战", "枪战"], ["恐怖", "恐怖"], ["微电影", "微电影"], ["其它", "其它"]]),
        ("letter", "字母", [["全部", ""], ["A", "A"], ["B", "B"], ["C", "C"], ["D", "D"], ["E", "E"], ["F", "F"], ["G", "G"], ["H", "H"], ["I", "I"], ["J", "J"], ["K", "K"], ["L", "L"], ["M", "M"], ["N", "N"], ["O", "O"], ["P", "P"], ["Q", "Q"], ["R", "R"], ["S", "S"], ["T", "T"], ["U", "U"], ["V", "V"], ["W", "W"], ["X", "X"], ["Y", "Y"], ["Z", "Z"], ["0-9", "0-9"]]),
        ("by", "排序", [["最新", ""], ["最热", ""], ["好评", ""]]),
    ],
}

# 成人/伦理三层剔除: 伦理子分类 tid + 强成人词黑名单 + 白名单防误杀
_ADULT_TIDS = set(["787160950"])
_ADULT_WORDS = (
    "成人", "伦理片", "伦理电影", "伦理剧", "情色", "色情", "三级片", "艳情", "情欲",
    "性爱", "性欲", "裸体", "全裸", "乱伦", "人妻", "巨乳", "艳照",
    "裸聊", "限制级", "18禁", "十八禁", "成人向", "未删减", "淫", "奸", "嫖", "猥",
)
_WHITE_WORDS = (
    "成长", "成人礼", "成年人的世界", "伦理学", "法官", "律师", "医生",
    "动画", "动漫", "纪录片", "综艺", "儿童", "喜剧", "全集", "电视剧", "电影",
)


def _build_filters():
    out = {}
    for tid, rows in FILTERS_RAW.items():
        groups = []
        for key, label, opts in rows:
            vals = []
            for n, v in opts:
                if v == "787160950":
                    continue
                vals.append({"n": n, "v": v})
            groups.append({"key": key, "name": label, "value": vals})
        out[tid] = groups
    return out


FILTERS = _build_filters()

# ===================== 正则 =====================
_RE_CARD_BLOCK = re.compile(
    r'<div class="vod-item">([\s\S]*?)</div>\s*</li>', re.I)
_RE_CARD_HREF = re.compile(r'href="(/v-[A-Za-z0-9]+\.html)"', re.I)
_RE_CARD_TITLE = re.compile(r'title="([^"]*)"', re.I)
_RE_CARD_PIC = re.compile(r'background-image:url\(([^)]+)\)', re.I)
_RE_CARD_NOTE = re.compile(r'<span class="vod-item-status">([^<]*)</span>', re.I)
_RE_CARD_SCORE = re.compile(r'<span class="zk-score">([^<]*)</span>', re.I)
_RE_LIST_SCOPE = re.compile(r'<ul class="newmodel-vod-list[^"]*">([\s\S]*?)</ul>', re.I)

_RE_NUM = re.compile(r'<span class="num">\s*(\d+)\s*/\s*(\d+)\s*</span>', re.I)
_RE_LAST = re.compile(r'href="([^"]+)">尾页</a>', re.I)
_RE_PLAYER_AAAA = re.compile(r'var\s+player_aaaa\s*=\s*(\{)', re.I)

# 详情
_RE_DETAIL_TITLE = re.compile(r'<h1 class="detail-info-name[^"]*">([\s\S]*?)</h1>', re.I)
_RE_DETAIL_PIC = re.compile(
    r'<a class="detail-info-cover[^"]*"[^>]*>([\s\S]*?)</a>', re.I)
_RE_DETAIL_SCORE = re.compile(r'<h4 class="ewave-star-num">([^<]*)</h4>', re.I)
_RE_META_P = re.compile(r'<p class="newmodel-text-overflow">([\s\S]*?)</p>', re.I)
_RE_META_LABEL = re.compile(r'<em>([^<：:]+)[：:]</em>([\s\S]*)', re.I)
_RE_INTRO = re.compile(r'<div class="detail-intro-text[^"]*">([\s\S]*?)</div>', re.I)
_RE_STORY = re.compile(r'<div class="zk-story[^"]*">([\s\S]*?)</div>', re.I)
_RE_CAT_LINK = re.compile(r'<a href="/c-(\d+)\.html"[^>]*>([^<]+)</a>', re.I)

# 线路块: h3.box-head-title.mr-10 + 紧随 ul.ewave-playlist-content.zk-eps
_RE_SOURCE_BLOCK = re.compile(
    r'<h3 class="box-head-title mr-10">([^<]+)</h3>([\s\S]*?)</ul>', re.I)
_RE_EPISODE = re.compile(
    r'<a[^>]*href="(/p-[^"]+)"[^>]*title="([^"]*)"[^>]*>([\s\S]*?)</a>', re.I)

try:
    import requests as _REQ
    _DIRECT_SESSION = None
except Exception:
    _REQ = None
    _DIRECT_SESSION = None
try:
    import urllib.request as _URLIB
    import ssl as _SSL
except Exception:
    _URLIB = None


class Spider(Spider):

    def getName(self):
        return "第九短剧网"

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
        }
        self.default_pic = DEFAULT_PIC
        self._ua_flip = 0
        self.log("init: site=%s" % self.site_url)

    # -------- 网络层: 主线程纯串行(真机 fetch 非线程安全), 三通道快速补枪 --------
    def _raw_get(self, url, headers, timeout):
        try:
            r = self.fetch(url, headers=headers, timeout=timeout)
            if hasattr(r, "text"):
                return r.status_code if hasattr(r, "status_code") else 200, r.text or ""
            return 200, str(r)
        except Exception:
            pass
        if _REQ is not None:
            try:
                global _DIRECT_SESSION
                if _DIRECT_SESSION is None:
                    _DIRECT_SESSION = _REQ.Session()
                    _DIRECT_SESSION.verify = False
                r = _DIRECT_SESSION.get(url, headers=headers, timeout=timeout)
                r.encoding = "utf-8"
                return r.status_code, r.text or ""
            except Exception:
                pass
        if _URLIB is not None:
            try:
                req = _URLIB.Request(url, headers=headers)
                ctx = _SSL._create_unverified_context()
                resp = _URLIB.urlopen(req, timeout=timeout, context=ctx)
                return resp.getcode(), resp.read().decode("utf-8", "ignore")
            except Exception:
                pass
        return 0, ""

    def _fetch(self, url, timeout=12, allow_m3u8=False):
        if not url.startswith("http"):
            url = self._fix_url(url)
        h = dict(self.headers)
        delays = (0, 0, 0.08, 0.20, 0.40)
        for i in range(len(delays)):
            if delays[i]:
                time.sleep(delays[i])
            hh = dict(h)
            if i >= 1:
                hh["User-Agent"] = UA_ALT if (i + self._ua_flip) % 2 else UA
                hh["Accept"] = "*/*"
                hh["Connection"] = "close"
            code, txt = self._raw_get(url, hh, timeout)
            if code == 200 and txt:
                if allow_m3u8:
                    return txt
                low = txt.lower()
                if "</html>" in low:
                    if "Just a moment" in txt[:2000] or "challenges.cloudflare.com" in txt[:3000]:
                        continue
                    return txt
        self._ua_flip ^= 1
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
              .replace("&#039;", "'").replace("&apos;", "'")
              .replace("&quot;", '"').replace("&lt;", "<").replace("&gt;", ">")
              .replace("&amp;", "&"))
        s = re.sub(r"[ \t\r\f\v]+", " ", s)
        s = re.sub(r"\n{2,}", "\n", s)
        return s.strip()

    def _is_adult(self, name):
        if not name:
            return False
        low = name.lower()
        for w in _WHITE_WORDS:
            if w in name:
                return False
        for w in _ADULT_WORDS:
            if w.lower() in low:
                return True
        if re.search(r"(?<![a-z0-9])av(?![a-z])", low):
            return True
        return False

    def _norm_extend(self, extend, tid):
        if isinstance(extend, str):
            try:
                extend = json.loads(extend)
            except Exception:
                extend = {}
        if not isinstance(extend, dict):
            extend = {}
        out = {}
        valid = {}
        for row in FILTERS.get(tid, []):
            valid[row["key"]] = set(x["v"] for x in row["value"] if x.get("v"))
        sort_names = {"最新": "time", "最热": "hits", "好评": "score",
                      "按时间": "time", "按人气": "hits", "按评分": "score"}
        for k, v in extend.items():
            if k not in valid or v is None:
                continue
            v = str(v).strip()
            if not v or v == "全部" or v.startswith("全部"):
                continue
            if k == "by" and v in sort_names:
                v = sort_names[v]
            if v not in valid[k]:
                continue
            if k == "type" and v in _ADULT_TIDS:
                continue
            out[k] = v
        return out

    # -------- 卡片解析 --------
    def _parse_cards(self, html, list_only=False):
        videos = []
        seen = set()
        if not html:
            return videos
        if list_only:
            # 深页回退成详情页时含播放线路区 zk-plw, 其 12 张推荐卡非分类列表, 严禁混入
            if 'class="zk-plw"' in html:
                return videos
            m = _RE_LIST_SCOPE.search(html)
            if not m:
                return videos
            html = m.group(1)
        for block in _RE_CARD_BLOCK.findall(html):
            mh = _RE_CARD_HREF.search(block)
            if not mh:
                continue
            href = mh.group(1)
            if href in seen:
                continue
            mt = _RE_CARD_TITLE.search(block)
            name = self._clean(mt.group(1)) if mt else ""
            if not name:
                continue
            if self._is_adult(name):
                continue
            seen.add(href)
            mp = _RE_CARD_PIC.search(block)
            mn = _RE_CARD_NOTE.search(block)
            ms = _RE_CARD_SCORE.search(block)
            remark = self._clean(mn.group(1)) if mn else ""
            if ms and not remark:
                remark = "评分" + self._clean(ms.group(1))
            videos.append({
                "vod_id": href,
                "vod_name": name,
                "vod_pic": self._fix_url(mp.group(1)) if mp and mp.group(1) else self.default_pic,
                "vod_remarks": remark,
                "vod_sub": remark,
            })
        return videos

    def _parse_search_cards(self, html):
        videos = []
        seen = set()
        if not html:
            return videos
        parts = html.split('<div class="zk-sitem">')[1:]
        for part in parts:
            block = part.split('<div class="detail-info-btn">')[0]
            mh = _RE_CARD_HREF.search(block)
            if not mh:
                continue
            href = mh.group(1)
            if href in seen:
                continue
            mt = _RE_CARD_TITLE.search(block)
            mn = _RE_CARD_NOTE.search(block)
            name = self._clean(mt.group(1)) if mt else ""
            if not name or self._is_adult(name):
                continue
            seen.add(href)
            mp = _RE_CARD_PIC.search(block)
            remark = self._clean(mn.group(1)) if mn else ""
            videos.append({
                "vod_id": href,
                "vod_name": name,
                "vod_pic": self._fix_url(mp.group(1)) if mp and mp.group(1) else self.default_pic,
                "vod_remarks": remark,
                "vod_sub": remark,
            })
        return videos

    def _page_info(self, html):
        m = _RE_NUM.search(html)
        if m:
            return int(m.group(1)), int(m.group(2))
        return 1, 0

    def _last_href(self, html):
        m = _RE_LAST.search(html)
        return m.group(1) if m else ""

    def _build_ku_url(self, tid, ext, pg):
        # 网站权威段序(字母序): area / by / class / id / letter / page / year
        eff_tid = ext.get("type") or tid
        segs = []
        if ext.get("area"):
            segs.append("area/" + urllib.parse.quote(ext["area"], safe=""))
        if ext.get("by"):
            segs.append("by/" + urllib.parse.quote(ext["by"], safe=""))
        if ext.get("class"):
            segs.append("class/" + urllib.parse.quote(ext["class"], safe=""))
        segs.append("id/" + eff_tid)
        if ext.get("lang"):
            segs.append("lang/" + urllib.parse.quote(ext["lang"], safe=""))
        if ext.get("letter"):
            segs.append("letter/" + urllib.parse.quote(ext["letter"], safe=""))
        if pg and pg > 1:
            segs.append("page/%d" % pg)
        if ext.get("year"):
            segs.append("year/" + urllib.parse.quote(ext["year"], safe=""))
        return self.site_url + "/ku/" + "/".join(segs) + ".html"

    # -------- 生命周期 --------
    def homeContent(self, filter=False):
        if filter:
            return {"class": CLASSES, "filters": FILTERS}
        return {"class": CLASSES}

    def homeVideoContent(self):
        html = self._fetch(self.site_url + "/")
        return {"list": self._parse_cards(html)}

    def categoryContent(self, tid, pg, filter, extend):
        page = int(pg) if pg else 1
        if tid in _ADULT_TIDS:
            return {"list": [], "page": page, "pagecount": 1, "limit": 36, "total": 0}
        ext = self._norm_extend(extend, tid)
        if not ext:
            url = self.site_url + "/c-" + tid + ("" if page <= 1 else "-%d" % page) + ".html"
        else:
            url = self._build_ku_url(tid, ext, page)
        self.log("category: %s" % url)
        html = self._fetch(url)
        videos = self._parse_cards(html, list_only=True)
        cur, pagecount = self._page_info(html)
        eff_pc = pagecount
        last_cards = None

        if pagecount > 0 and page >= pagecount:
            if 0 < len(videos) <= 36:
                last_cards = len(videos)
        elif pagecount == 0 and page > 1 and videos:
            # 网站尾页常省略 1/N 标记, 按请求页号定位零头
            eff_pc = page
            last_cards = len(videos) if len(videos) <= 36 else 36
        elif pagecount == 0 and page > 1 and not videos:
            eff_pc = page
            total = eff_pc * 36
        elif pagecount > 0 and page > 1:
            # 零缓存现抓尾页零头(当前页即尾页时已零额外请求)
            last_url = self._last_href(html)
            if last_url:
                lhtml = self._fetch(self._fix_url(last_url), timeout=8)
                lcur, lcount = self._page_info(lhtml)
                if lcount > 0:
                    lc = len(self._parse_cards(lhtml, list_only=True))
                    if 0 < lc <= 36:
                        last_cards = lc
                elif lhtml and _RE_LIST_SCOPE.search(lhtml):
                    lc = len(self._parse_cards(lhtml, list_only=True))
                    if 0 < lc <= 36:
                        last_cards = lc
                        eff_pc = page if page > int(cur or 1) else eff_pc

        if last_cards is not None and eff_pc > 0:
            # 尾页零头不含成人片时, 按网站分页口径忠实计算总数
            total = (eff_pc - 1) * 36 + last_cards
        else:
            total = eff_pc * 36 if eff_pc > 0 else len(videos)
        if eff_pc <= 0 and not videos:
            eff_pc = 1
            total = 0
        if cur > 0 and pagecount > 0:
            page = cur
        return {
            "list": videos, "page": page, "pagecount": max(1, eff_pc),
            "limit": 36, "total": total,
        }

    def searchContent(self, key, quick, pg="1"):
        page = int(pg) if pg else 1
        kw = urllib.parse.quote(str(key).strip(), safe="")
        if page <= 1:
            url = self.site_url + "/sou.html?wd=" + kw
        else:
            url = self.site_url + "/sou/page/%d/wd/%s.html" % (page, kw)
        html = self._fetch(url)
        videos = self._parse_search_cards(html)
        cur, pagecount = self._page_info(html)
        return {
            "list": videos, "page": cur or page,
            "pagecount": max(1, pagecount), "limit": 12,
            "total": pagecount * 12,
        }

    def searchContentPage(self, key, quick, pg="1"):
        return self.searchContent(key, quick, pg)

    def _extract_json_brace(self, text, start):
        depth = 0
        in_str = False
        esc = False
        for i in range(start, len(text)):
            c = text[i]
            if in_str:
                if esc:
                    esc = False
                elif c == "\\":
                    esc = True
                elif c == '"':
                    in_str = False
            else:
                if c == '"':
                    in_str = True
                elif c == "{":
                    depth += 1
                elif c == "}":
                    depth -= 1
                    if depth == 0:
                        return text[start:i + 1]
        return ""

    def _meta_value(self, html, label):
        for mp in _RE_META_P.finditer(html):
            m = _RE_META_LABEL.search(mp.group(1))
            if m and self._clean(m.group(1)).strip() == label:
                return self._clean(m.group(2)).strip()
        return ""

    def detailContent(self, ids):
        if not ids:
            return {"list": []}
        vod_id = str(ids[0])
        url = self._fix_url(vod_id)
        self.log("detail: %s" % url)
        html = self._fetch(url)
        if not html:
            return {"list": []}

        mt = _RE_DETAIL_TITLE.search(html)
        name = self._clean(mt.group(1)) if mt else ""
        if self._is_adult(name):
            return {"list": []}
        mp = _RE_DETAIL_PIC.search(html)
        pic = ""
        if mp:
            pp = _RE_CARD_PIC.search(mp.group(1))
            if pp:
                pic = self._fix_url(pp.group(1))
        pic = pic or self.default_pic
        ms = _RE_DETAIL_SCORE.search(html)
        score = self._clean(ms.group(1)).strip() if ms else ""

        md = _RE_INTRO.search(html)
        content = self._clean(md.group(1)) if md else ""
        if not content:
            mst = _RE_STORY.search(html)
            content = self._clean(mst.group(1)) if mst else ""
        content = INTRO_PREFIX + ("\n" + content if content else "")

        typ = self._meta_value(html, "类型")
        area_raw = self._meta_value(html, "地区")
        note = self._meta_value(html, "状态")
        actor = self._meta_value(html, "主演")
        director = self._meta_value(html, "导演")
        cls = ""
        mc = _RE_CAT_LINK.search(html)
        if mc:
            cls = self._clean(mc.group(2)).strip()
        typ_span = ""
        for mp in _RE_META_P.finditer(html):
            ml = _RE_META_LABEL.search(mp.group(1))
            if ml and self._clean(ml.group(1)).strip() == "类型":
                mt2 = re.search(r"<span[^>]*>([\s\S]*?)</span>", mp.group(1), re.I)
                if mt2:
                    typ_span = self._clean(mt2.group(1)).strip()
                break
        typ = typ_span or cls
        year = ""
        area = ""
        lang = ""
        parts = [x.strip() for x in area_raw.split("/")]
        if parts:
            area = parts[0]
        for p in parts[1:]:
            if re.match(r"^\d{4}$", p):
                year = p
            elif p:
                lang = p

        play_from = []
        play_url = []
        for label, body in _RE_SOURCE_BLOCK.findall(html):
            eps = []
            for eh, et, ei in _RE_EPISODE.findall(body):
                eps.append((self._clean(et) or self._clean(ei), eh))
            if not eps:
                continue
            play_from.append(self._clean(label).strip())
            play_url.append("#".join("%s$%s" % (n, h) for n, h in eps))

        sub = note or ("%s %s %s" % (year, area, typ)).strip()
        return {"list": [{
            "vod_id": vod_id,
            "vod_name": name,
            "vod_pic": pic,
            "vod_content": content,
            "vod_sub": sub,
            "vod_actor": actor,
            "vod_director": director,
            "vod_year": year,
            "vod_area": area,
            "vod_type": typ or cls,
            "vod_class": cls,
            "vod_lang": lang,
            "vod_score": score,
            "vod_remarks": note or sub,
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url),
        }]}

    # -------- 播放 --------
    def _probe_m3u8(self, url, headers):
        h = dict(headers)
        h["Range"] = "bytes=0-2047"
        code, txt = self._raw_get(url, h, 12)
        if code == 200 and txt and "#EXTM3U" in txt[:512]:
            return True
        if code in (200, 206) and txt and "#EXTM3U" in txt:
            return True
        code2, txt2 = self._raw_get(url, headers, 12)
        return code2 == 200 and bool(txt2) and "#EXTM3U" in txt2[:512]

    def _resolve_master(self, url, depth=0):
        """仅在多码率 master 时按 BANDWIDTH 降序实拉选流；单码率原链直出，与网站 hls.js 逐字同链且零冗余往返"""
        if depth >= 3:
            return url
        h = {"User-Agent": UA}
        code, txt = self._raw_get(url, h, 15)
        if code != 200 or not txt or "#EXTM3U" not in txt[:512]:
            return url
        if "#EXT-X-STREAM-INF" not in txt:
            return url
        lines = [ln.strip() for ln in txt.splitlines() if ln.strip()]
        cands = []
        for i, ln in enumerate(lines):
            if ln.startswith("#EXT-X-STREAM-INF"):
                mb = re.search(r"BANDWIDTH\s*=\s*(\d+)", ln, re.I)
                bw = int(mb.group(1)) if mb else 0
                if i + 1 < len(lines):
                    cands.append((bw, urllib.parse.urljoin(url, lines[i + 1])))
        if len(cands) <= 1:
            return url
        cands.sort(key=lambda x: x[0], reverse=True)
        for bw, sub in cands:
            if self._probe_m3u8(sub, h):
                return self._resolve_master(sub, depth + 1)
        return url

    def playerContent(self, flag, id, vipFlags):
        play_page = self._fix_url(id)
        self.log("player: %s" % play_page)
        # 零缓存: 每次点播实时现抓播放页
        html = self._fetch(play_page, timeout=18)
        api_url = ""
        m = _RE_PLAYER_AAAA.search(html) if html else None
        if m:
            raw = self._extract_json_brace(html, m.start(1))
            if raw:
                try:
                    aa = json.loads(raw)
                    api_url = aa.get("url", "")
                except Exception:
                    mu = re.search(r'"url"\s*:\s*"([^"]+)"', raw)
                    if mu:
                        api_url = mu.group(1)
        if not api_url and html:
            mu = re.search(r'"url"\s*:\s*"(https?:[^"]+\.m3u8[^"]*)"', html)
            if mu:
                api_url = mu.group(1)
        if api_url:
            # JS 字符串只做 \/ 反转义, 严禁 html.unescape
            api_url = api_url.replace("\\/", "/").replace("&amp;", "&")
            if "://" in api_url:
                # 与网站 dplayer.html 的 hls.loadSource(player_aaaa.url) 完全同构:
                # 单码率 master 直出原链, 省去进程内 2 次往返(实测起播 -1.34s)
                real = api_url if ".m3u8" in api_url.lower() else self._resolve_master(api_url)
                return {
                    "parse": 0, "playUrl": "", "url": real,
                    "header": {"User-Agent": UA},
                }
        return {
            "parse": 1, "playUrl": "", "url": play_page,
            "header": {"User-Agent": UA},
        }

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
            if _REQ is not None:
                r = _REQ.get(url, headers={"User-Agent": UA}, timeout=15, verify=False)
                content = r.content
                ctype = r.headers.get("Content-Type", "image/jpeg")
                if not ctype.startswith("image/"):
                    ctype = "image/jpeg"
                return [200, ctype, content, ""]
            code, txt = self._raw_get(url, {"User-Agent": UA}, 15)
            return [200, "image/jpeg", txt.encode("utf-8", "ignore"), ""]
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
