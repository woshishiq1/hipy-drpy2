# coding=utf-8
"""
Vidhub视频库 vidhub.tv | TVBox Python 爬虫 
关键:
  - 站点为 MacCMS(mxone 模板)，路由: /vodshow/{tid}-12段 /voddetail/{id}.html /vodplay/{id}-{sid}-{nid}.html
  - 与已盖章 vidhub2.top 同模板；短剧 tid=29 按用户要求提为一级分类
  - 72条/页；筛选12段(0tid 1地区 2排序 3剧情 4语言 5字母 8页码 11年份)；播放 iframe /player/?u= -> var config.url
  - 播放页用加密 iframe: /player/?u=xxx，进入该页后可拿到 var config = {...}，其中 config.url 即真实 m3u8
  - master m3u8 -> 自动挑选最高码率子 m3u8 (兼容只认子清单的播放器)
  - 搜索: 站点搜索页带人机验证码, 改走官方 /index.php/ajax/suggest 接口
  - 筛选/分类/线路名/线路顺序/副标题(又名)/简介前缀 全部按站点原样还原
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
                print("[vidhub]", *a)
            except Exception:
                pass

    Spider = _BaseSpider


HOST = "https://vidhub.tv"
# 多域名容灾：4 个镜像站，任一被 DNS 污染/封锁时自动切换（用户截图要求）
# ============ 成人/伦理向影片精准过滤（防误杀白名单）============
# 黑名单：明确成人向的完整/半完整片名，逐字匹配（不用宽泛单字，避免误杀正片）
_ADULT_BLACK = [
    "变相人妻", "人妻的嘴唇", "女友人妻当自强", "美艳人妻", "仿生人妻子",
    "和机器人啪啪啪", "啪啪啪能算", "成人内容", "成人派对", "成人练习生",
    "成人级爱情", "成人教科书", "成人高中", "成人记", "成人生活技能",
    "闪舞成人版", "成人世界", "成人初学者", "关于爱，仅限成人",
    "女优的告白", "女优灵", "女优，摔吧", "邻家女优", "明日女优",
    "成人的选择", "成人网站拐杀案", "成人杂志", "成人礼",
]
# 白名单：含敏感词但明确是正常影视，强制放行（防误杀最后防线）
_ADULT_WHITE = [
    "千年女优", "映画女优", "我的老婆是女优", "女优这事", "松尾铃木",
    "犀利人妻", "我的继母", "继母与继姐", "继母是豪门", "成人礼",
    "长大成人", "成人生赢家", "成人间", "成人世界", "愤怒的伦理学",
    "伦理课", "花样少男少女", "少男少女", "兄妹", "姐姐", "浴室碎尸案",
    "名侦探光之美少女", "魔法少女", "少女的呢喃", "屠龙少女", "恋爱兄妹",
]

def _is_adult(name):
    """精准判定成人向：命中黑名单且不在白名单才剔除"""
    if not name:
        return False
    for w in _ADULT_WHITE:
        if w in name:
            return False
    for b in _ADULT_BLACK:
        if b in name:
            return True
    return False


BACKUP_HOSTS = [
    "https://vidhub.tv",
    "https://vidhub1.cc",
    "https://vidhub2.top",
    "https://vidhub.cc",
]
# 发布页（动态取最新域名兜底，不在首屏同步请求）
PUBLISH_PAGE = "https://vidhub.link/"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36")
DEFAULT_PIC = HOST + "/mxstatic/image/logo2.png"

INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"


# ===================== 分类（与站点导航/分类页完全一致）=====================
# 站点一级分类: 电影(1) 连续剧(2) 综艺(3) 动漫(4)
# 站点二级分类(电影): 6/7/8/9/10/11/12/20/21/22/23/25/26/30/27
# 站点二级分类(剧集): 13/14/15/16/28/29
CLS_MOVIE = [
    {"type_id": "6",  "type_name": "动作片"},
    {"type_id": "7",  "type_name": "喜剧片"},
    {"type_id": "8",  "type_name": "爱情片"},
    {"type_id": "9",  "type_name": "科幻片"},
    {"type_id": "10", "type_name": "恐怖片"},
    {"type_id": "11", "type_name": "剧情片"},
    {"type_id": "12", "type_name": "战争片"},
    {"type_id": "20", "type_name": "犯罪片"},
    {"type_id": "21", "type_name": "惊悚片"},
    {"type_id": "22", "type_name": "冒险片"},
    {"type_id": "23", "type_name": "悬疑片"},
    {"type_id": "25", "type_name": "武侠片"},
    {"type_id": "26", "type_name": "奇幻片"},
    {"type_id": "30", "type_name": "纪录片"},
    {"type_id": "27", "type_name": "动画电影"},
]
CLS_TV = [
    {"type_id": "13", "type_name": "内地剧"},
    {"type_id": "14", "type_name": "港台剧"},
    {"type_id": "15", "type_name": "日韩剧"},
    {"type_id": "16", "type_name": "欧美剧"},
    {"type_id": "28", "type_name": "泰国剧"},
]

# 短剧(tid=29)按用户铁律提为一级分类，不塞进连续剧
CLS_DUANJU = [
    {"type_id": "29", "type_name": "短剧"},
]

# 一级分类严格 5 个（用户铁律）：电影/连续剧/综艺/动漫/短剧
# 二级分类(动作片/喜剧片/内地剧...)通过筛选的"剧情"维度访问，不进一级导航
CLASSES = [
    {"type_id": "1",  "type_name": "电影"},
    {"type_id": "2",  "type_name": "连续剧"},
    {"type_id": "3",  "type_name": "综艺"},
    {"type_id": "4",  "type_name": "动漫"},
    {"type_id": "29", "type_name": "短剧"},
]

# ---------- 站点筛选数据（逐字取自 /vodshow 片库筛选项）----------
_YEARS = [str(y) for y in range(2026, 2012, -1)]
_LETTERS = list("ABCDEFGHIJKLMNOPQRSTUVWXYZ") + ["0-9"]
_ORDERS = [("时间排序", "time"), ("人气排序", "hits"), ("评分排序", "score")]

_CLASS_MAP = {
    "movie": ["喜剧", "爱情", "恐怖", "动作", "科幻", "剧情", "战争", "警匪", "犯罪",
              "动画", "奇幻", "武侠", "冒险", "枪战", "悬疑", "惊悚", "经典", "青春",
              "文艺", "微电影", "古装", "历史", "运动", "农村", "儿童", "网络电影"],
    "tv":    ["古装", "战争", "青春偶像", "喜剧", "家庭", "犯罪", "动作", "奇幻",
              "剧情", "历史", "经典", "乡村", "情景", "商战", "网剧", "其他"],
    "zy":    ["选秀", "情感", "访谈", "播报", "旅游", "音乐", "美食", "纪实",
              "曲艺", "生活", "游戏互动", "财经", "求职"],
    "dm":    ["情感", "科幻", "热血", "推理", "搞笑", "冒险", "萝莉", "校园", "动作",
              "机战", "运动", "战争", "少年", "少女", "社会", "原创", "亲子", "益智",
              "励志", "其他"],
}

_AREA_MAP = {
    "movie": ["大陆", "香港", "台湾", "美国", "法国", "英国", "日本", "韩国", "德国",
              "泰国", "印度", "意大利", "西班牙", "加拿大", "其他"],
    "tv":    ["内地", "韩国", "香港", "台湾", "日本", "美国", "泰国", "英国",
              "新加坡", "其他"],
    "zy":    ["内地", "港台", "日韩", "欧美"],
    "dm":    ["国产", "日本", "欧美", "其他"],
}

_LANG_MAP = {
    "movie": ["国语", "英语", "粤语", "闽南语", "韩语", "日语", "法语", "德语",
              "其它", "汉语普通话"],
    "tv":    ["国语", "英语", "粤语", "闽南语", "韩语", "日语", "其它", "汉语普通话"],
    "zy":    ["国语", "英语", "粤语", "闽南语", "韩语", "日语", "其它", "汉语普通话"],
    "dm":    ["国语", "英语", "粤语", "闽南语", "韩语", "日语", "其它", "汉语普通话"],
}

# type_id -> 分组
_GROUP_OF = {}
for _c in ["1"] + [x["type_id"] for x in CLS_MOVIE]:
    _GROUP_OF[_c] = "movie"
for _c in ["2"] + [x["type_id"] for x in CLS_TV]:
    _GROUP_OF[_c] = "tv"
_GROUP_OF["29"] = "tv"   # 短剧提一级后，筛选面板仍沿用连续剧组
_GROUP_OF["3"] = "zy"
_GROUP_OF["4"] = "dm"


_TYPE_MAP = {
    '1': [{"n": '动作片', "v": '6'}, {"n": '喜剧片', "v": '7'}, {"n": '爱情片', "v": '8'}, {"n": '科幻片', "v": '9'}, {"n": '恐怖片', "v": '10'}, {"n": '剧情片', "v": '11'}, {"n": '战争片', "v": '12'}, {"n": '犯罪片', "v": '20'}, {"n": '惊悚片', "v": '21'}, {"n": '冒险片', "v": '22'}, {"n": '悬疑片', "v": '23'}, {"n": '武侠片', "v": '25'}, {"n": '奇幻片', "v": '26'}, {"n": '纪录片', "v": '30'}, {"n": '动画电影', "v": '27'}],
    '2': [{"n": '内地剧', "v": '13'}, {"n": '港台剧', "v": '14'}, {"n": '日韩剧', "v": '15'}, {"n": '欧美剧', "v": '16'}, {"n": '泰国剧', "v": '28'}, {"n": '短剧', "v": '29'}],
    '3': [],
    '4': [],
    '29': [{"n": '内地剧', "v": '13'}, {"n": '港台剧', "v": '14'}, {"n": '日韩剧', "v": '15'}, {"n": '欧美剧', "v": '16'}, {"n": '泰国剧', "v": '28'}],
}

def _mk_filter(group, tid=None):
    fl = []
    # 类型维度：网站筛选第一行"全部类型"，值为二级分类 tid；无二级分类则不显示
    _types = _TYPE_MAP.get(str(tid), []) if tid else []
    if _types:
        fl.append({"key": "type", "name": "类型",
                   "value": [{"n": "全部", "v": ""}] +
                            [{"n": x["n"], "v": x["v"]} for x in _types]})
    fl += [
        {"key": "class", "name": "剧情",
         "value": [{"n": "全部", "v": ""}] +
                  [{"n": x, "v": x} for x in _CLASS_MAP.get(group, [])]},
        {"key": "area", "name": "地区",
         "value": [{"n": "全部", "v": ""}] +
                  [{"n": x, "v": x} for x in _AREA_MAP.get(group, [])]},
        {"key": "lang", "name": "语言",
         "value": [{"n": "全部", "v": ""}] +
                  [{"n": x, "v": x} for x in _LANG_MAP.get(group, [])]},
        {"key": "year", "name": "年份",
         "value": [{"n": "全部", "v": ""}] +
                  [{"n": y, "v": y} for y in _YEARS]},
        {"key": "letter", "name": "字母",
         "value": [{"n": "全部", "v": ""}] +
                  [{"n": y, "v": "0-9" if y == "0-9" else y} for y in _LETTERS]},
        {"key": "order", "name": "排序",
         "value": [{"n": n, "v": v} for n, v in _ORDERS]},
    ]
    return fl


FILTERS = {}
for _c in CLASSES:
    _tid = _c["type_id"]
    FILTERS[_tid] = _mk_filter(_GROUP_OF.get(_tid, "movie"), _tid)


# ===================== 正则 =====================
# 列表卡片（首页 / 分类 / 搜索通用）
_RE_CARD_SPLIT = re.compile(r'<div class="module-item(?: [^"]*)?">', re.I)
_RE_VOD_LINK = re.compile(r'href="(/voddetail/(\d+)\.html)"', re.I)
_RE_CARD_NAME = re.compile(r'class="module-item-title"[^>]*title="([^"]*)"', re.I)
_RE_CARD_ALT = re.compile(r'<img[^>]*\balt="([^"]*)"', re.I)
_RE_CARD_PIC = re.compile(r'<img[^>]*\bdata-src="([^"]+)"', re.I)
_RE_CARD_PIC2 = re.compile(r'<img[^>]*\bsrc="([^"]+)"', re.I)
_RE_CARD_REMARK = re.compile(r'class="module-item-text[^"]*">([^<]*)<', re.I)
_RE_CARD_CAPTION = re.compile(
    r'class="module-item-caption">(.*?)</div>', re.S | re.I)
_RE_SPAN = re.compile(r'<span[^>]*>([^<]*)</span>', re.I)
_RE_VC = re.compile(r'class="video-class"[^>]*>([^<]*)<', re.I)

# 分页
_RE_PAGE_A = re.compile(
    r'href="(/vodshow/[^"]+?)"\s+class="page-number([^"]*)"', re.I)
# 网站明文总数（页面内联 JS: $(".mac_total").text('N');）—— 精确总数，零写死
_RE_TOTAL = re.compile(r'\$\(["\']\.mac_total["\']\)\.text\(["\'](\d+)["\']\)', re.I)

# 详情页
_RE_H1 = re.compile(r'<h1 class="page-title">([\s\S]*?)</h1>', re.I)
_RE_SUBTITLE_T = re.compile(r'<h2 class="video-subtitle"[^>]*title="([^"]*)"', re.I)
_RE_COVER = re.compile(
    r'<img[^>]*class="lazyload"[^>]*\bdata-src="([^"]+)"', re.I)
_RE_COVER2 = re.compile(
    r'<div class="module-item-pic"[^>]*>\s*<img[^>]*data-src="([^"]+)"', re.I)
_RE_INFO_ITEM = re.compile(r'<div class="video-info-items">', re.I)
_RE_INFO_TITLE = re.compile(
    r'class="video-info-itemtitle">([^<]*)</span>', re.I)
_RE_A_TEXT = re.compile(r'<a[^>]*>([^<]*)</a>', re.I)
_RE_TAGLINK = re.compile(r'href="(/vodshow/[^"]+\.html)"', re.I)

_RE_VCONTENT = re.compile(
    r'class="video-info-item video-info-content vod_content"[^>]*>([\s\S]*?)</div>',
    re.I)

# 线路(节点) / 剧集
_RE_GLIST = re.compile(
    r'<div class="module-list module-player-list[^"]*"\s+id="glist-(\d+)"'
    r'([\s\S]*?)(?=<div class="module-list module-player-list|</main>)', re.S | re.I)
_RE_TAB = re.compile(
    r'<div class="module-tab-item tab-item"[^>]*data-dropdown-value="([^"]*)"', re.I)
_RE_EP = re.compile(
    r'<a\s+href="(/vodplay/[^"]+?)"[^>]*?(?:title="([^"]*)")?[^>]*>\s*'
    r'<span>([^<]*)</span>', re.S | re.I)

# 播放页 -> 加密 player 页 -> config
_RE_IFRAME = re.compile(
    r'<div class="MacPlayer"[\s\S]{0,4000}?<iframe[^>]*\bsrc="([^"]+)"', re.I)
_RE_IFRAME_ANY = re.compile(r'<iframe[^>]*\bsrc="([^"]+)"', re.I)
_RE_CONFIG = re.compile(r'var\s+config\s*=\s*(\{[\s\S]*?\})\s*;', re.I)
_RE_CONFIG_URL = re.compile(r'"url"\s*:\s*"([^"]*)"', re.I)

# 搜索（站点搜索页有验证码，改用官方 suggest 接口）
_RE_SUGGEST_URL = "%s/index.php/ajax/suggest?mid=1&wd=%s&limit=%d"

_LINE_ALIAS = {
    "bfzym3u8": "暴风资源", "lzm3u8": "量子M3U8", "ffm3u8": "非凡M3U8",
    "wjm3u8": "无尽M3U8", "ffzy": "非凡资源",
}


class Spider(Spider):

    def getName(self):
        return "Vidhub视频库"

    def init(self, extend=""):
        try:
            self.extend = json.loads(extend) if extend else {}
        except Exception:
            self.extend = {}

        self.site_url = (self.extend.get("site") or HOST).rstrip("/")
        # 域名轮换列表：当前域排首位，其余备域殿后（零网络，毫秒级）
        self.hosts = [self.site_url] + [h for h in BACKUP_HOSTS if h.rstrip("/") != self.site_url]
        self._host_idx = 0
        self._hosts_refreshed = False
        self.search_limit = int(self.extend.get("search_limit") or 100)
        self.timeout = int(self.extend.get("timeout") or 20)
        self.headers = {
            "User-Agent": UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            "Cache-Control": "no-cache",
            "Pragma": "no-cache",
            "Referer": self.site_url + "/",
            "Upgrade-Insecure-Requests": "1",
        }
        self.default_pic = DEFAULT_PIC
        self._play_cache = {}
        self._search_cache = {}
        self.log("init[vidhub.tv v1.1 多域名容灾]: site=%s hosts=%s" % (self.site_url, self.hosts))

    # ---------------- 基础 ----------------
    def _fetch(self, url, timeout=None, headers=None):
        """多域名容灾：URL 拆 path，当前域优先、失败自动切备域重发。
        成功即记住可用域名索引，后续请求走可用域（不同网络环境自动选路）。"""
        h = dict(self.headers)
        if headers:
            h.update(headers)
        to = timeout or self.timeout

        # 拆出 path（含 query），拼到各域名上
        try:
            p = urllib.parse.urlparse(url)
            path = p.path + (("?" + p.query) if p.query else "")
        except Exception:
            path = url

        # 当前域排首位，其余依次；已验证可用的域优先
        urls = []
        order = [self._host_idx] + [i for i in range(len(self.hosts)) if i != self._host_idx]
        for i in order:
            u = self.hosts[i].rstrip("/") + path
            if u not in urls:
                urls.append((i, u))

        for idx, u in urls:
            try:
                rsp = self.fetch(u, headers=h, timeout=to)
                text = ""
                if hasattr(rsp, "text"):
                    text = rsp.text or ""
                elif hasattr(rsp, "content"):
                    text = rsp.content.decode("utf-8", "ignore")
                else:
                    text = str(rsp)
                if "System Error" in text[:600]:
                    continue
                if "人机验证" in text[:1200] or "vod_search_verify_code" in text:
                    self.log("⚠️ 触发人机验证(验证码): %s" % u)
                    return ""
                # 有效页面特征：有影片/模块/播放器内容
                if text and ("voddetail" in text or "module" in text or
                             "vodplay" in text or "searchbar" in text or len(text) > 5000):
                    if idx != self._host_idx:
                        self.log("✅ 切换到可用域名: %s" % self.hosts[idx])
                        self._host_idx = idx
                        self.site_url = self.hosts[idx].rstrip("/")
                        # 同步 Referer 到新域
                        self.headers["Referer"] = self.site_url + "/"
                    return text
                if text:
                    return text  # 非典型但非空，直接返回
            except Exception as e:
                self.log("fetch FAIL %s -> %s" % (u, str(e)[:80]))
        # 全部域名失败 -> 尝试从发布页刷新域名（一次性，避免死循环）
        if not getattr(self, "_hosts_refreshed", False):
            self._hosts_refreshed = True
            try:
                self._refresh_hosts_from_publish()
                return self._fetch(url, timeout=to, headers=headers)
            except Exception as e:
                self.log("发布页刷新域名失败: %s" % str(e)[:80])
        return ""

    def _refresh_hosts_from_publish(self):
        """从发布页 vidhub.link 动态提取当前有效域名（失败不影响主流程）"""
        try:
            rsp = self.fetch(PUBLISH_PAGE, headers={"User-Agent": UA}, timeout=12)
            text = rsp.text if hasattr(rsp, "text") else ""
            doms = re.findall(r'(?:https?://)?([a-z0-9-]+\.(?:cc|top|tv|com|net))', text, re.I)
            fresh = []
            for d in doms:
                d = d.strip().lower()
                if d.startswith("vidhub") and ("https://" + d) not in fresh:
                    fresh.append("https://" + d)
            if fresh:
                # 把发布页域名合并进轮换列表（去重），当前可用域仍保留
                merged = list(self.hosts)
                for fh in fresh:
                    if fh not in merged:
                        merged.append(fh)
                self.hosts = merged
                self.log("发布页刷新域名: %s" % fresh)
        except Exception as e:
            self.log("refresh_hosts FAIL: %s" % str(e)[:80])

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

    def _filter_adult(self, videos):
        """剔除成人/伦理向影片，白名单防误杀（列表出口统一调用）"""
        if not videos:
            return videos
        out = [v for v in videos if not _is_adult(v.get("vod_name", ""))]
        removed = len(videos) - len(out)
        if removed:
            self.log("成人过滤: 剔除%d部, 保留%d部" % (removed, len(out)))
        return out

    # ---------------- 列表卡通用解析 ----------------
    def _extract_videos(self, html):
        videos = []
        seen = set()
        if not html:
            self.log("  HTML 为空")
            return videos

        chunks = _RE_CARD_SPLIT.split(html)
        self.log("  卡片块: %d" % (len(chunks) - 1))

        for ch in chunks[1:]:
            m = _RE_VOD_LINK.search(ch)
            if not m:
                continue
            href, vid = m.group(1), m.group(2)
            if vid in seen:
                continue
            seen.add(vid)

            name = ""
            mn = _RE_CARD_NAME.search(ch)
            if mn:
                name = mn.group(1)
            if not name:
                ma = _RE_CARD_ALT.search(ch)
                if ma:
                    name = ma.group(1)

            pic = ""
            mp = _RE_CARD_PIC.search(ch)
            if mp:
                pic = mp.group(1)
            if not pic:
                mp = _RE_CARD_PIC2.search(ch)
                if mp:
                    pic = mp.group(1)

            remark = ""
            mr = _RE_CARD_REMARK.search(ch)
            if mr:
                remark = self._clean(mr.group(1))

            year = area = cls = ""
            mc = _RE_CARD_CAPTION.search(ch)
            if mc:
                spans = [self._clean(x) for x in _RE_SPAN.findall(mc.group(1))]
                spans = [x for x in spans if x]
                if spans:
                    year = spans[0]
                mv = _RE_VC.search(ch)
                if mv:
                    cls = self._clean(mv.group(1))
                if len(spans) > 1:
                    area = spans[-1]

            videos.append({
                "vod_id": href,
                "vod_name": self._clean(name)[:120],
                "vod_pic": self._fix_url(pic) or self.default_pic,
                "vod_remarks": remark,
                "vod_year": year,
                "vod_area": area if area != year else "",
                "vod_class": cls,
            })

        self.log("  解析到: %d 条" % len(videos))
        return videos

    def _pagecount(self, html, page):
        if not html:
            return 1
        pages = []
        for href, cls in _RE_PAGE_A.findall(html):
            if "page-current" in (cls or ""):
                continue
            try:
                seg = href.split("/vodshow/")[-1].replace(".html", "")
                tok = seg.split("-")
                if len(tok) > 8 and tok[8].isdigit():
                    pages.append(int(tok[8]))
            except Exception:
                continue
        if pages:
            return max(pages)
        # 兜底：页面里没有分页条，说明只有一页
        return max(1, page)

    # ---------------- 首页 ----------------
    def homeContent(self, filter=False):
        return {"class": CLASSES, "filters": FILTERS}

    def homeVideoContent(self):
        html = self._fetch(self.site_url + "/")
        self.log("home HTML 长度: %d" % len(html))
        videos = self._filter_adult(self._extract_videos(html))
        return {"list": videos}

    # ---------------- 分类/筛选 ----------------
    def _show_url(self, tid, area="", order="", cls="", lang="",
                  letter="", year="", page=1):
        q = urllib.parse.quote
        # 站点 URL 位序: 0=tid 1=地区 2=排序 3=剧情 4=语言 5=字母 8=页码 11=年份
        fields = [str(tid), q(area or ""), order or "", q(cls or ""),
                  q(lang or ""), letter or "", "", "", str(page or 1),
                  "", "", year or ""]
        return "%s/vodshow/%s.html" % (self.site_url, "-".join(fields))

    def categoryContent(self, tid, pg, filter, extend):
        page = int(pg) if pg else 1
        if isinstance(extend, str):
            try:
                extend = json.loads(extend)
            except Exception:
                extend = {}
        extend = extend or {}

        def _val(k):
            v = (extend.get(k) or "").strip()
            return "" if v in ("全部", "none", "0") and k != "year" else v

        area = _val("area")
        order = (extend.get("order") or "").strip()
        cls = _val("class")
        lang = _val("lang")
        letter = _val("letter")
        year = (extend.get("year") or "").strip()
        # 类型维度选了二级分类 -> 覆盖 tid（保持一级5分类，二级靠筛选访问）
        _type = _val("type")
        if _type and _type.isdigit():
            tid = _type

        url = self._show_url(tid, area, order, cls, lang, letter, year, page)
        self.log("category: %s" % url)
        html = self._fetch(url)
        self.log("  HTML 长度: %d" % len(html))

        videos = self._filter_adult(self._extract_videos(html))
        pagecount = self._pagecount(html, page)
        if not videos and page > 1:
            # 页码越界（站点返回空页/System Error），回退到实际末页
            pagecount = max(1, min(pagecount, page - 1))

        # 网站明文总数（精确）：页面内联 $(".mac_total").text('N') 每次实时读，
        # 与网站显示逐字一致（末页零头不靠 pagecount*72 估算）。网站一更新即同步。
        total = 0
        mt = _RE_TOTAL.search(html)
        if mt:
            try:
                total = int(mt.group(1))
            except Exception:
                total = 0
        if not total:
            total = pagecount * 72  # 兜底：明文缺失才用尾页估算
        self.log("  最终: %d 条, 总页数: %d, 网站总数: %d" % (len(videos), pagecount, total))

        return {
            "list": videos, "page": page, "pagecount": pagecount,
            "limit": 72, "total": total,
        }

    # ---------------- 搜索（站点搜索页带验证码，走官方 suggest 接口）----------------
    def _suggest(self, key):
        now = int(time.time())
        hit = self._search_cache.get(key)
        if hit and now - hit[0] < 300:
            return hit[1]

        url = _RE_SUGGEST_URL % (self.site_url, urllib.parse.quote(key),
                                 self.search_limit)
        txt = self._fetch(url, headers={"Accept": "application/json, text/javascript, */*"})
        items = []
        try:
            js = json.loads(txt) if txt else {}
            for it in (js.get("list") or []):
                vid = str(it.get("id") or "")
                if not vid:
                    continue
                items.append({
                    "vod_id": "/voddetail/%s.html" % vid,
                    "vod_name": self._clean(it.get("name") or ""),
                    "vod_pic": self._fix_url(it.get("pic") or "") or self.default_pic,
                    "vod_remarks": "",
                })
        except Exception as e:
            self.log("suggest 解析失败: %s" % e)

        if not items:
            items = self._search_html(key)
        items = self._filter_adult(items)
        self._search_cache[key] = (now, items)
        return items

    def _search_html(self, key):
        """站点搜索页兜底（若站点关闭验证码则可用）"""
        url = "%s/vodsearch/%s----------1---.html" % (
            self.site_url, urllib.parse.quote("-" + key))
        html = self._fetch(url)
        self.log("search(html) 长度: %d" % len(html))
        return self._extract_videos(html)

    def searchContent(self, key, quick, pg="1"):
        page = int(pg) if pg else 1
        all_items = self._suggest(key)
        per = 20
        start = (page - 1) * per
        part = all_items[start:start + per]
        pagecount = max(1, (len(all_items) + per - 1) // per)
        self.log("search: %s -> %d 条 (第%d页/%d页)" % (key, len(part), page, pagecount))
        return {
            "list": part, "page": page, "pagecount": pagecount,
            "limit": per, "total": len(all_items),
        }

    def searchContentPage(self, key, quick, pg="1"):
        return self.searchContent(key, quick, pg)

    # ---------------- 详情 ----------------
    def _parse_info_items(self, html):
        info = {}
        for blk in _RE_INFO_ITEM.split(html)[1:]:
            mt = _RE_INFO_TITLE.search(blk)
            if not mt:
                continue
            title = self._clean(mt.group(1)).rstrip("：:").strip()
            if not title:
                continue
            anchors = [self._clean(x) for x in _RE_A_TEXT.findall(blk)]
            anchors = [x for x in anchors if x]
            if title in ("导演", "主演", "演员"):
                val = ",".join(anchors)
            else:
                val = ""
            if not val:
                body = blk[mt.end():]
                body = body.split('<span class="video-info-itemtitle"')[0]
                body = body.split('<div class="video-info-items">')[0]
                body = re.sub(r'<a[^>]*shrink[^>]*>[\s\S]*?</a>', "", body)
                val = self._clean(body)
            if title not in info and val:
                info[title] = val
        return info

    def detailContent(self, ids):
        if not ids:
            return {"list": []}
        vod_id = str(ids[0]) if not isinstance(ids, str) else ids
        url = vod_id if vod_id.startswith("http") else self._fix_url(vod_id)
        self.log("detail: %s" % url)

        html = self._fetch(url)
        self.log("  HTML 长度: %d" % len(html))
        if not html:
            return {"list": []}

        # ---- 标题 ----
        name = ""
        m = _RE_H1.search(html)
        if m:
            name = self._clean(m.group(1))
        if not name:
            m = re.search(r"<title>(.*?)</title>", html, re.S)
            if m:
                name = self._clean(m.group(1).split("-")[0].split("_")[0])
        name = re.sub(r"\s*\(\d{4}\)\s*$", "", name).strip()

        # ---- 副标题(又名) ----
        sub = ""
        m = _RE_SUBTITLE_T.search(html)
        if m:
            sub = self._clean(m.group(1))
            sub = re.sub(r"^又名[：:]\s*", "", sub).strip()
        if not sub:
            m = re.search(r'<h2 class="video-subtitle"[^>]*>([\s\S]*?)</h2>', html, re.I)
            if m:
                sub = self._clean(m.group(1))

        # ---- 封面 ----
        pic = self.default_pic
        m = _RE_COVER.search(html)
        if m:
            pic = self._fix_url(m.group(1))
        else:
            m = _RE_COVER2.search(html)
            if m:
                pic = self._fix_url(m.group(1))

        # ---- 元信息 ----
        info = self._parse_info_items(html)
        director = info.get("导演", "")
        actor = info.get("主演", "") or info.get("演员", "")
        score = info.get("评分", "")
        ms = re.search(r"(\d+(?:\.\d+)?)\s*分?", score or "")
        score = ms.group(1) if ms and score not in ("暂无评分",) else ""
        if score in ("0", "0.0"):
            score = ""
        ep_info = info.get("集数", "")
        total_ep = info.get("总集数", "")
        release = info.get("上映", "")
        year = ""
        area = ""
        # 从详情页标签链接还原: /vodshow/{tid}-{area}-----...-{year}.html
        for th in _RE_TAGLINK.findall(html):
            seg = th.split("/vodshow/")[-1].replace(".html", "")
            tok = seg.split("-")
            if len(tok) > 11:
                if not area and tok[1]:
                    area = urllib.parse.unquote(tok[1])
                if not year and re.match(r"^\d{4}$", tok[11] or ""):
                    year = tok[11]
        if release:
            my = re.match(r"(\d{4})", release)
            if my and not year:
                year = my.group(1)
            ma = re.search(r"[（(]([^）)]+)[）)]", release)
            if ma and not area:
                area = ma.group(1)

        # ---- 简介 ----
        content = ""
        m = _RE_VCONTENT.search(html)
        if m:
            raw = re.sub(r'<a[^>]*>[\s\S]*?收起[\s\S]*?</a>', "", m.group(1))
            raw = re.sub(r'<a[^>]*class="shrink"[^>]*>[\s\S]*?</a>', "", raw)
            content = self._clean(raw)
        if not content:
            m = re.search(r'name=["\']description["\'][^>]*content=["\']([^"\']*)', html, re.I)
            if m:
                content = self._clean(m.group(1))
        if not content:
            m = re.search(r'<meta[^>]*content=["\']([^"\']*)["\'][^>]*name=["\']description["\']',
                          html, re.I)
            if m:
                content = self._clean(m.group(1))

        head = INTRO_PREFIX
        if sub:
            head += "\n又名：%s" % sub
        content = head + ("\n" + content if content else "")

        # ---- 线路(节点) + 剧集 ----
        tabs = [self._clean(x) for x in _RE_TAB.findall(html)]
        groups = []
        for gm in _RE_GLIST.finditer(html):
            try:
                sid = int(gm.group(1))
            except Exception:
                sid = 0
            block = gm.group(2)
            eps = []
            used = set()
            for em in _RE_EP.finditer(block):
                href = em.group(1).replace("&amp;", "&")
                title = self._clean(em.group(2) or "")
                ep_name = self._clean(em.group(3) or "")
                if not ep_name:
                    ep_name = re.sub(r"^播放\s*", "", title) or title
                if not ep_name:
                    ep_name = "第%d集" % (len(eps) + 1)
                if href in used:
                    continue
                used.add(href)
                eps.append((ep_name, self._fix_url(href)))
            if eps:
                groups.append((sid, eps))

        self.log("  线路: %s, 剧集: %s" % (len(groups), [len(g[1]) for g in groups]))
        if not groups:
            return {"list": []}

        groups.sort(key=lambda x: x[0])

        play_from = []
        play_url = []
        used_names = {}
        for idx, (sid, eps) in enumerate(groups):
            # 线路名按 sid 对齐站点“播放节点列表”
            line = ""
            if 0 < sid <= len(tabs):
                line = tabs[sid - 1]
            if not line and idx < len(tabs):
                line = tabs[idx]
            line = _LINE_ALIAS.get(line, line) or ("线路%d" % (idx + 1))
            if line in used_names:
                used_names[line] += 1
                line = "%s%d" % (line, used_names[line])
            else:
                used_names[line] = 1
            play_from.append(line)
            play_url.append("#".join("%s$%s" % (n, h) for n, h in eps))

        max_ep = max(len(g[1]) for g in groups)
        remarks = ep_info or ""
        if not remarks:
            remarks = info.get("备注", "") or total_ep or ""
        if not remarks:
            remarks = ("更新至第%d集" % max_ep) if max_ep > 1 else "HD"

        return {"list": [{
            "vod_id": vod_id,
            "vod_name": name or vod_id,
            "vod_pic": pic,
            "vod_sub": sub,
            "vod_content": content,
            "vod_actor": actor,
            "vod_director": director,
            "vod_score": score,
            "vod_year": year,
            "vod_area": area,
            "vod_remarks": remarks,
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url":  "$$$".join(play_url),
        }]}

    # ---------------- 播放 ----------------
    def playerContent(self, flag, id, vipFlags):
        play_page = id if id.startswith("http") else self._fix_url(id)
        self.log("player[%s]: %s" % (flag, play_page))

        now = int(time.time())
        if play_page in self._play_cache:
            ts, res = self._play_cache[play_page]
            if now - ts < 600:
                return res

        html = self._fetch(play_page)
        iframe = self._extract_iframe(html) if html else ""
        self.log("  iframe: %s" % (iframe[:120] if iframe else "EMPTY"))

        real = ""
        if iframe:
            player_url = self._fix_url(iframe).replace("&amp;", "&")
            cfg_page = self._fetch(player_url, headers={
                "Accept": "text/html,application/xhtml+xml,*/*",
                "Referer": play_page,
            })
            real = self._extract_config_url(cfg_page)
            self.log("  config.url: %s" % (real[:160] if real else "EMPTY"))

        if real and real.lower().startswith("http"):
            if ".m3u8" in real.lower():
                # master m3u8 -> 第一条子 m3u8，兼容只认子清单的播放器
                real = self._pick_variant(real, referer=play_page)
            res = {
                "parse": 0,
                "playUrl": "",
                "url": real,
                "header": {"User-Agent": UA, "Referer": self.site_url + "/"},
            }
            self._play_cache[play_page] = (now, res)
            self.log("  => 直链: %s" % real[:160])
            return res

        # 兜底：让 TVBox 嗅探播放页
        res = {"parse": 1, "playUrl": "", "url": play_page,
               "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}
        self._play_cache[play_page] = (now, res)
        return res

    def _extract_iframe(self, html):
        if not html:
            return ""
        m = _RE_IFRAME.search(html)
        if not m:
            m = _RE_IFRAME_ANY.search(html)
        if not m:
            return ""
        return m.group(1).replace("&amp;", "&")

    def _extract_config_url(self, html):
        if not html:
            return ""
        m = _RE_CONFIG.search(html)
        if m:
            raw = m.group(1)
            try:
                cfg = json.loads(raw)
                u = cfg.get("url") or ""
                return u
            except Exception:
                mu = _RE_CONFIG_URL.search(raw)
                if mu:
                    return mu.group(1).replace("\\/", "/").replace("\\u0026", "&")
        mu = _RE_CONFIG_URL.search(html)
        if mu:
            return mu.group(1).replace("\\/", "/").replace("\\u0026", "&")
        return ""

    def _pick_variant(self, url, referer=None):
        """master m3u8 -> 第一条子 m3u8；直链 m3u8 原样返回"""
        try:
            h = {"User-Agent": UA, "Referer": referer or (self.site_url + "/")}
            rsp = self.fetch(url, headers=h, timeout=12)
            text = ""
            if hasattr(rsp, "text"):
                text = rsp.text or ""
            elif hasattr(rsp, "content"):
                text = rsp.content.decode("utf-8", "ignore")
            if not text or "#EXTM3U" not in text:
                return url

            lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
            best = ("", -1)
            for i, ln in enumerate(lines):
                if not ln.startswith("#EXT-X-STREAM-INF"):
                    continue
                if i + 1 >= len(lines):
                    continue
                sub = lines[i + 1]
                if sub.startswith("http"):
                    full = sub
                else:
                    full = urllib.parse.urljoin(url, sub)
                mb = re.search(r"BANDWIDTH=(\d+)", ln, re.I)
                bw = int(mb.group(1)) if mb else 0
                if bw > best[1]:
                    best = (full, bw)
            if best[0]:
                self.log("  子 m3u8: %s" % best[0][:160])
                return best[0]
            return url
        except Exception as e:
            self.log("  pick_variant fail: %s" % e)
            return url

    # ---------------- 图片代理 ----------------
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
        self._play_cache = {}
        self._search_cache = {}

    def close(self):
        self.destroy()
