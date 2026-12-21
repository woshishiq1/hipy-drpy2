# coding=utf-8
"""
脚本文件: spider_loldyw.py
滴答影院 www.loldyw.com | TVBox Python 爬虫

站点结构:
  - 首页:   /
  - 分类:   /filter/id/<tid>.html                              36 条/页
  - 筛选:   /filter/[by/{time|hits|score}/][area/..][class/..][lang/..][letter/..]
                    id/<tid>/[year/..][page/N].html
  - 详情:   /film/<id>f.html                                   （详情 en 恒为 <数字id>f）
  - 选集:   /watch/<id>f/<sid>/<nid>.html                      （sid=线路号, nid=集号）
  - 播放:   /watch/... 页内 var player_aaaa={...}（JSON）
  - 搜索:   /index.php/ajax/suggest?mid=1&wd=<kw>              JSON {total,pagecount,list[{id,name,en,pic}]}

分类墙: 电影1 / 电视剧2 / 综艺片3 / 动漫4 / 短剧24
分页: 每页 36 条。页尾「尾页」锚 /genre/<tid>-<N>.html 的 N 为当前筛选结果集总页数；
      深翻页实测通畅（/page/101 起正常出片），页数不封顶，页码超末页回末页口径。
列表区: 「最新XX」标题之后、分页「尾页」之前；顶部「XX推荐」、底部「XX榜」不计入。

V5 架构（照盖章陷阱138/BOSS7 首屏铁律重构）:
  - init/homeContent/homeVideoContent 一律零网络毫秒级返回（真机弱 CPU 首屏同步联网必被壳子判空，
    连分类导航一起拖空——陷阱138 十轮盖章结论）。
  - 首屏数据三级本地链：后台预热数据 _WARM → 进程末次成功缓存 _LAST_HOME → 硬编码真实影片兜底
    FALLBACK_CARDS（网络全灭+缓存全清也绝不空，BOSS7 终极兜底）。
  - 真实数据由 init 起的 daemon 线程异步抓（只 start 不 wait），抓到写 _WARM 并回填缓存；
    首屏对预热只做本地 Event 短等（盖章 libvio 模式，≤4s，数据一到立即放行，绝不同步联网）。
  - 后台线程绝不碰 self.fetch（真机子线程 fetch 非线程安全，静默返回空——陷阱139），
    自带独立网络栈：requests.Session（Cookie 持久化，对齐浏览器）→ 标准库 urllib。
  - 分类/详情/搜索/播放为二级页面，允许有界同步取页（硬预算 + 响应验真 + 多域名重试）。

简介统一加锁定前缀（逐字不可改）。

V6.2（筛选数量无条件一致，陷阱145/146/147 落地）:
  - _page_total 增强：通用「锚+尾页」兜底（内嵌 span/实体不漏）+「共N页」兜底。
  - 筛选态数量三层保险：_PC 缓存（解析成功即回灌，读/写同 key）→ 实测快照 _PC0
    → 主分类页数估算兜底，绝不回 1 页；后台 _pc_worker 独立网络栈快检自愈（60s 防打爆）。
  - 末页边界锁定：翻过真实末页时按末页口径止翻（缓存里的 pgc 即精确边界）。
"""
import re
import sys
import json
import time
import socket
import threading
import urllib.parse

sys.path.append('..')

_addr_patched = [False]


def _patch_ipv4():
    """IPv4 优先（A 记录优先，无 A 回退系统解析）；exec 零副作用，只在 init 时挂一次。"""
    if _addr_patched[0]:
        return
    try:
        _orig = socket.getaddrinfo

        def _ipv4_first(host, port, family=0, type=0, proto=0, flags=0):
            try:
                v4 = _orig(host, port, socket.AF_INET, type, proto, flags)
                if v4:
                    return v4
            except Exception:
                pass
            return _orig(host, port, family, type, proto, flags)

        socket.getaddrinfo = _ipv4_first
        _addr_patched[0] = True
    except Exception:
        pass

try:
    from base.spider import Spider as _BaseSpider
except Exception:
    class _BaseSpider(object):
        """本地 / 无壳环境兜底基类；壳子内走 base.spider.Spider。"""

        def fetch(self, url, headers=None, timeout=None, **kw):
            h = dict(headers or {})
            try:
                import requests
                r = requests.get(url, headers=h, timeout=timeout or 15, verify=False)
                r.encoding = "utf-8"
                return r
            except Exception:
                import urllib.request
                import ssl
                ctx = ssl.create_default_context()
                ctx.check_hostname = False
                ctx.verify_mode = ssl.CERT_NONE
                req = urllib.request.Request(url, headers=h)
                body = urllib.request.urlopen(req, timeout=timeout or 15, context=ctx).read()
                return type("R", (), {"text": body.decode("utf-8", "ignore"),
                                      "content": body, "headers": {}})()

        def log(self, msg):
            pass


HOSTS = ["https://www.loldyw.com", "https://loldyw.com", "http://www.loldyw.com"]
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
PAGE_LIMIT = 36
# 站点侧栏片量快照（2026-12-20 网站实读）：tid -> (总片数, 总页数)。
# 深翻页实测通畅（/filter/id/1/page/101.html 正常出片、尾页 19800），不封顶；
# 快照仅作 total 零头与兜底页数，运行时以页面「尾页」锚实时页数为准（实时更新）。
SITE_STATS = {
    "1": (712773, 19800),   # 电影
    "2": (119266, 3313),    # 电视剧
    "3": (27236, 757),      # 综艺片
    "4": (22322, 621),      # 动漫
    "24": (72232, 2007),    # 短剧
}
# 壳子 SiteApi.homeContent() 里 homeContent(true)+homeVideoContent() 共用一次 30s 同步等待
# （SiteViewModel.execute → Constant.TIMEOUT_VOD=30s，超时直接丢 Result.empty() ⇒ 连分类墙都没了）。
# 冷启动 30s 里壳子还要先扣掉：配置重载 + Python 启动 + 脚本下载（PyLoader OkHttp 最长 15s）。
# 但 V5 首屏三方法已零网络毫秒级返回（陷阱138 铁律），首页路径只剩本地等待，无撞线风险。
CAT_BUDGET = 12.0
DETAIL_BUDGET = 12.0
PLAY_BUDGET = 10.0
SEARCH_BUDGET = 8.0
HOME_WAIT = 3.0         # homeContent 对预热的本地 Event 短等上限（数据一到立即放行）
HOME_WAIT2 = 3.0        # homeVideoContent 补刀短等上限（两段总等待 ≤6s，绝不拖壳子超时）
DEFAULT_PIC = "/template/three/statics/img/load.gif"
INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"

# 播放器配置实锤（/static/js/playerconfig.js 原文抓取，2026-12-20）：
# lzm3u8 量子高清 ps=0 直链即播；其余四家线路 ps=1 站点挂 parse 页（广告中转），
# 但四家 CDN 的 m3u8 直链在 H5 内核可直接播，故直链优先，解析失败才落 parse 页兜底。
_PLAYER_PARSE = {
    "jsm3u8": "https://jisuzyjx.com/play/?url=",       # 极速高清
    "bfzym3u8": "https://play.baishancdn.com/?url=",   # 暴风超清
    "dyttm3u8": "https://play.baishancdn.com/?url=",   # 天堂高清
    "wjm3u8": "https://play.baishancdn.com/?url=",     # 无尽4K
    "lzm3u8": "",                                      # 量子高清（直链，无 parse）
}

# 终极兜底（BOSS7）：硬编码真实影片（2026-12-20 站点实时接口实测取得真实 id/名/图链）。
# 网络全灭 + 缓存全清 + 预热未就绪时首页也绝不空；点进去时网络已恢复，详情/播放照常解析。
FALLBACK_CARDS = [
    {"vod_id": "/film/978528f.html", "vod_name": "春色韫韫之疯王爷把我当掌心宝第二季",
     "vod_pic": "https://p.lzp261211.com/upload/vod/20261220-1/52b416e2f21e4b16a1376bbd94c98969.jpg", "vod_remarks": "已完结"},
    {"vod_id": "/film/978511f.html", "vod_name": "怒踹太子后错撩摄政王",
     "vod_pic": "https://p.lzp261211.com/upload/vod/20261220-1/2db640096af706a7e5d7ec87e22dade4.jpg", "vod_remarks": "已完结"},
    {"vod_id": "/film/978487f.html", "vod_name": "穿越成陪葬妃，我与王爷共夺天下",
     "vod_pic": "https://p.lzp261211.com/upload/vod/20261220-1/8a98c82d1a4f81e382b9430495afa921.jpg", "vod_remarks": "已完结"},
    {"vod_id": "/film/978467f.html", "vod_name": "锦帐春深：错嫁纨绔王爷",
     "vod_pic": "https://p.lzp261211.com/upload/vod/20261220-1/d6d5c837b113d2abc3869cdeb663c5be.jpg", "vod_remarks": "已完结"},
    {"vod_id": "/film/978454f.html", "vod_name": "战神归来：猎王的养家路",
     "vod_pic": "https://pic.wujintupian.com/upload/vod/20261220-1/d913e1dd6bd4440ab9e9b1579ab63598.jpg", "vod_remarks": "已完结"},
    {"vod_id": "/film/978433f.html", "vod_name": "二嫁侯门，王爷他蓄谋已久",
     "vod_pic": "https://p.lzp261211.com/upload/vod/20261220-1/16d830c95b9e58fad43976274529fa04.jpg", "vod_remarks": "已完结"},
    {"vod_id": "/film/978407f.html", "vod_name": "快逃，大王又来巡山啦！",
     "vod_pic": "https://p.lzp261211.com/upload/vod/20261220-1/9e5141f3d4f6a2a1fe82d05e514587ff.jpg", "vod_remarks": "已完结"},
    {"vod_id": "/film/978384f.html", "vod_name": "我是恋综王牌男嘉宾",
     "vod_pic": "https://pic.youkupic.com/upload/vod/20261220-1/c0d99de476c3d9197aa15c8fefd88f53.jpg", "vod_remarks": "已完结"},
    {"vod_id": "/film/978295f.html", "vod_name": "史前传承，透视医王",
     "vod_pic": "https://pic.wujintupian.com/upload/vod/20261219-1/46765ad09878064c38b8247e37b7edd1.jpg", "vod_remarks": "已完结"},
    {"vod_id": "/film/753103f.html", "vod_name": "金牌调解",
     "vod_pic": "https://pic.wujintupian.com/upload/vod/20260630-1/8ca6bff4624c6dc4d41acaf1fda27176.jpg", "vod_remarks": "更新至第20261219期"},
]

# 成人/伦理类黑名单：纯 ID 精确剔除（不用标题词，避免误杀）。本站未见该类频道，保持空集。
ADULT_IDS = set()

CLASSES = [
    {"type_id": "1", "type_name": "电影"},
    {"type_id": "2", "type_name": "电视剧"},
    {"type_id": "3", "type_name": "综艺片"},
    {"type_id": "4", "type_name": "动漫"},
    {"type_id": "24", "type_name": "短剧"},
]


def _row(name, key, pairs, with_all=True):
    """筛选行：pairs 为 [(显示名, 路由值), ...]，值必须是 {"n":..,"v":..} 对象列表。"""
    val = [{"n": "全部", "v": ""}] if with_all else []
    val += [{"n": str(n), "v": str(v)} for n, v in pairs]
    return {"name": name, "key": key, "value": val}


def _same(names, with_all=True):
    return [(x, x) for x in names]


_LETTERS = ["A", "B", "C", "D", "E", "F", "G", "H", "I", "J", "K", "L", "M",
            "N", "O", "P", "Q", "R", "S", "T", "U", "V", "W", "X", "Y", "Z", "0-9"]

# 与站点实读面板逐项一致（2026-12-20 五分类 /filter/id/{1,13,3,4,24}.html 全量复核）：
# 电影年份无 2011、电视剧年份带重复段、短剧只有类型/字母/排序三行，均为站点原样
FILTERS = {
    "1": [
        _row("类型", "sub", [("动作片", "6"), ("喜剧片", "7"), ("爱情片", "8"), ("科幻片", "9"),
                            ("剧情片", "10"), ("战争片", "11"), ("动画片", "41"),
                            ("记录片", "12"), ("恐怖片", "39")]),
        _row("剧情", "class", _same([
            "喜剧", "爱情", "恐怖", "动作", "科幻", "剧情", "战争", "警匪", "犯罪", "动画",
            "奇幻", "武侠", "冒险", "枪战", "恐怖", "悬疑", "惊悚", "经典", "青春", "文艺",
            "微电影", "古装", "历史", "运动", "农村", "儿童", "网络电影"])),
        _row("地区", "area", _same([
            "大陆", "香港", "台湾", "美国", "法国", "英国", "日本", "韩国", "德国",
            "泰国", "印度", "意大利", "西班牙", "加拿大", "其他"])),
        _row("年份", "year", _same([str(y) for y in [2010] + list(range(2012, 2027))])),
        _row("语言", "lang", _same(["国语", "英语", "粤语", "闽南语", "韩语", "日语", "法语", "德语", "其它"])),
        _row("字母", "letter", _same(_LETTERS)),
        _row("排序", "by", [("时间", "time"), ("人气", "hits"), ("评分", "score")], with_all=False),
    ],
    "2": [
        _row("类型", "sub", [("国产剧", "13"), ("香港剧", "14"), ("韩国剧", "15"), ("欧美剧", "16"),
                            ("台湾剧", "22"), ("日本剧", "21"), ("泰国剧", "20"), ("海外剧", "23")]),
        _row("剧情", "class", _same([
            "古装", "战争", "青春偶像", "喜剧", "家庭", "犯罪", "动作", "奇幻", "剧情",
            "历史", "经典", "乡村", "情景", "商战", "网剧", "其他"])),
        _row("地区", "area", _same(["内地", "韩国", "香港", "台湾", "日本", "美国", "泰国", "英国", "新加坡", "其他"])),
        # 年份行与站点逐字一致（2026-12-20 /filter/id/13.html 实读：先 2018→2010 降序，
        # 再 2012→2019 升序（模板重复段），再 2020→2026；含重复年份，照抄不去重）
        _row("年份", "year", _same([
            "2018", "2017", "2016", "2015", "2014", "2013", "2012", "2011", "2010",
            "2012", "2013", "2014", "2015", "2016", "2017", "2018", "2019",
            "2020", "2021", "2022", "2023", "2024", "2025", "2026"])),
        _row("语言", "lang", _same(["国语", "英语", "粤语", "闽南语", "韩语", "日语", "其它"])),
        _row("字母", "letter", _same(_LETTERS)),
        _row("排序", "by", [("时间", "time"), ("人气", "hits"), ("评分", "score")], with_all=False),
    ],
    "3": [
        _row("类型", "sub", [("大陆综艺", "25"), ("日韩综艺", "26"), ("港台综艺", "27"), ("欧美综艺", "28")]),
        _row("剧情", "class", _same([
            "选秀", "情感", "访谈", "播报", "旅游", "音乐", "美食", "纪实", "曲艺",
            "生活", "游戏互动", "财经", "求职"])),
        _row("地区", "area", _same(["内地", "港台", "日韩", "欧美"])),
        _row("年份", "year", _same([str(y) for y in range(2018, 2003, -1)])),
        _row("语言", "lang", _same(["国语", "英语", "粤语", "闽南语", "韩语", "日语", "其它"])),
        _row("字母", "letter", _same(_LETTERS)),
        _row("排序", "by", [("时间", "time"), ("人气", "hits"), ("评分", "score")], with_all=False),
    ],
    "4": [
        _row("类型", "sub", [("国产动漫", "29"), ("日本动漫", "30"), ("港台动漫", "42"),
                            ("欧美动漫", "31"), ("海外动漫", "43")]),
        _row("剧情", "class", _same([
            "情感", "科幻", "热血", "推理", "搞笑", "冒险", "萝莉", "校园", "动作", "机战",
            "运动", "战争", "少年", "少女", "社会", "原创", "亲子", "益智", "励志", "其他"])),
        _row("地区", "area", _same(["国产", "日本", "欧美", "其他"])),
        _row("年份", "year", _same([str(y) for y in range(2018, 2003, -1)])),
        _row("语言", "lang", _same(["国语", "英语", "粤语", "闽南语", "韩语", "日语", "其它"])),
        _row("字母", "letter", _same(_LETTERS)),
        _row("排序", "by", [("时间", "time"), ("人气", "hits"), ("评分", "score")], with_all=False),
    ],
    "24": [
        _row("类型", "sub", [("短剧大全", "40"), ("AI漫剧", "44")]),
        _row("字母", "letter", _same(_LETTERS)),
        _row("排序", "by", [("时间", "time"), ("人气", "hits"), ("评分", "score")], with_all=False),
    ],
}

# ===== 正则 =====
_RE_ANCHOR = re.compile(r'<a\b([^>]*)>([\s\S]*?)</a>', re.I)
_RE_FILM_HREF = re.compile(r'/film/([A-Za-z0-9]+)\.html', re.I)
_RE_IMG_ATTR = re.compile(r'(?:data-original|data-src|data-echo|src)\s*=\s*["\']([^"\']+)["\']', re.I)
_RE_TITLE_ATTR = re.compile(r'\btitle\s*=\s*["\']([^"\']*)["\']', re.I)
_RE_HREF_ATTR = re.compile(r'\bhref\s*=\s*["\']([^"\']+)["\']', re.I)
_RE_SCORE_TXT = re.compile(r'^\s*(\d+(?:\.\d+)?)\s*分\s*(.*)$')
_RE_PAGER_NUM = re.compile(r'(\d{1,7})\s*/\s*(\d{1,7})')
_RE_TAIL_A = re.compile(r'href\s*=\s*["\'][^"\']*?-\d+-(\d+)\.html["\'][^>]*>\s*尾页')
_RE_TAIL_B = re.compile(r'href\s*=\s*["\'][^"\']*?page[/=](\d+)[^"\']*["\'][^>]*>\s*尾页')
# 真实 HTML 兜底形态：尾页锚内嵌 span/实体等标记时 >尾页 匹配不上，整锚捕获再从 href 提页码
_RE_TAIL_ANCHOR = re.compile(r'<a[^>]*href\s*=\s*["\']([^"\']+)["\'][^>]*>((?:(?!</a>)[\s\S]){0,60}?)尾页', re.I)
_RE_TAIL_ANCHOR_NUM_A = re.compile(r'-(\d+)\.html\s*$')
_RE_TAIL_ANCHOR_NUM_B = re.compile(r'page[/=](\d+)')
_RE_TOTAL_CN = re.compile(r'共\s*(\d{1,7})\s*页')

_NAME_NOISE = ("详情", "更多", "立即播放", "播放", "下载", "APP下载", "展开", "收起", "正片")

_INTRO_LABELS = ("剧情简介", "故事提要", "故事摘要", "故事脉络", "故事大要", "叙事撮要",
                 "内容提要", "剧情梗概", "剧情介绍", "内容简介", "故事简介", "影片简介",
                 "故事钩沉", "情节曲线", "剧情")
_INTRO_STOPS = ("播放地址", "观众心声", "相关推荐", "猜你喜欢", "网友评论", "剧集列表", "立即播放")

# Cloudflare 错误页特征（520/403/521/522...），命中任何一条即判本次请求失败
_CF_ERR_MARKS = ("cf-error-details", "Error code 5", "error code: 10",
                 "Attention Required", "cf-browser-verification")

# 进程级共享状态：粘性域名 + 首页末次成功缓存 + 预热数据/事件 + 会话（Cookie 持久化）
_GOOD_HOST_IDX = [0]
_LAST_HOME = {"cards": [], "ts": 0.0}
_HOME_T0 = [0.0]
_WARM = {"cards": None, "ev": threading.Event(), "started": False}
_SESS = [None]
# 实时零头缓存：tid -> (末页实际条数, 采集时间)。网站更新后后台自愈线程刷新，
# total 与站点侧栏同步更新（列表本体每次调用都实时取页，本就同步）。
_TAIL = {}
_TAIL_ING = {}
_TAIL_TTL = 180.0
# 筛选态总页数缓存（陷阱145/146/147 数量无条件一致架构）：key=_subset_key(tid,ext)。
# 主流程解析成功即写入（主流程读 key 与后台探测写 key 统一，陷阱147②）；解析失手时
# 读缓存，再落实测快照，再落主分类页数估算兜底——绝不回 1 页（否则壳子只回本页 36 条、
# 翻不了页，用户以为只有 36 部，正是"筛选数量少很多"的真身，陷阱146）；后台线程快检自愈。
_PC = {}
_PC_ING = {}
_PC_TRY = {}
_PC_TTL = 180.0
_PC_CD = 60.0
# 实测快照打底（2026-12-20 web_fetch 站点原文实读，仅兜底层，后台自愈会用实时值覆盖）
_PC0 = {
    "7|": 2451, "13|": 1318, "25|": 346, "40|": 1325,
    "1|class=喜剧": 24, "2|year=2026": 134, "2|letter=A": 99,
}


def _atoi(v, default=0):
    try:
        s = str(v).strip()
        return int(s) if s.isdigit() else default
    except Exception:
        return default


def is_adult(x):
    try:
        s = re.sub(r'\D', '', str(x or ''))
        return bool(s) and s in ADULT_IDS
    except Exception:
        return False


class Spider(_BaseSpider):

    def getName(self):
        return "滴答影院"

    def getDependence(self):
        return []

    def log(self, *a, **kw):
        """覆写基类单参 log，多参也拼成一行，绝不抛异常。"""
        try:
            msg = " ".join(str(x) for x in a)
            print("[loldyw] " + msg[:300])
        except Exception:
            pass

    def init(self, extend=""):
        try:
            ext = extend
            if isinstance(ext, str):
                try:
                    ext = json.loads(ext) if ext.strip() else {}
                except Exception:
                    ext = {}
            if not isinstance(ext, dict):
                ext = {}
            self.extend = ext
            self.site_url = str(ext.get("site") or "").strip().rstrip("/") or HOSTS[0]
            self.headers = {
                "User-Agent": UA,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
                "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
                "Referer": self.site_url + "/",
                "Upgrade-Insecure-Requests": "1",
            }
            self.default_pic = DEFAULT_PIC
            self._play_cache = {}
            _patch_ipv4()
            self._start_warm()    # 只 start 不 wait，init 毫秒级返回（陷阱138 铁律）
            self.log("init site=" + self.site_url)
        except Exception as e:
            self.log("init FAIL", repr(e)[:120])

    # ================= 后台预热（独立网络栈，绝不碰 self.fetch） =================
    def _warm_fetch(self, url, timeout=9):
        """预热线程专用取页：requests.Session（Cookie 持久化）→ 标准库 urllib，
        不用 self.fetch（真机子线程 fetch 非线程安全，静默返回空——陷阱139）。"""
        h = dict(self.headers)
        sess = self._get_sess()
        if sess is not None:
            try:
                r = sess.get(url, headers=h, timeout=timeout, verify=False)
                r.encoding = "utf-8"
                return r.text or ""
            except Exception as e:
                self.log("warm sess FAIL", url, repr(e)[:80])
        return self._urllib_get(url, timeout=timeout, headers=h)

    def _start_warm(self):
        """起 daemon 预热线程（只 start 不 wait）；预热失败自动重试（自愈窗口 ~40s）。"""
        try:
            if _WARM["started"]:
                return
            _WARM["started"] = True
            t = threading.Thread(target=self._warm_worker, daemon=True)
            t.start()
        except Exception as e:
            self.log("warm start FAIL", repr(e)[:80])

    def _warm_worker(self):
        """后台抓首页卡片写 _WARM；失败重试 5 轮（每轮 4 段域名 × 2 通道），网络晚就绪也能补上。"""
        for rnd in range(5):
            for path in ("/", "/filter/id/1.html"):
                idx = _GOOD_HOST_IDX[0] if 0 <= _GOOD_HOST_IDX[0] < len(HOSTS) else 0
                for host in [HOSTS[idx]] + [x for i, x in enumerate(HOSTS) if i != idx]:
                    try:
                        html = self._warm_fetch(host + path, timeout=9)
                        if not self._valid(html, "html"):
                            continue
                        cards = self._parse_cards(html, home=(path == "/"))
                        if not cards and path == "/":
                            cards = self._parse_cards(html)
                        if cards:
                            if path != "/" and _WARM["cards"]:
                                break
                            _WARM["cards"] = cards
                            _LAST_HOME["cards"] = cards
                            _LAST_HOME["ts"] = time.time()
                            _WARM["ev"].set()
                            self.log("warm OK %d cards (round %d)" % (len(cards), rnd + 1))
                            return
                    except Exception as e:
                        self.log("warm FAIL", repr(e)[:80])
            # 预热未成 → 等 8s 再来一轮（网络晚就绪自愈）
            time.sleep(8.0)
        self.log("warm giveup -> 首屏走兜底链")

    def _local_cards(self, wait=0.0):
        """首页三级本地链（零同步网络）：预热数据（Event 短等）→ 进程缓存 → 硬编码兜底。"""
        try:
            if wait > 0 and not _WARM["ev"].is_set():
                _WARM["ev"].wait(wait)          # 本地等待，数据一到立即放行
        except Exception:
            pass
        if _WARM.get("cards"):
            return _WARM["cards"]
        if _LAST_HOME.get("cards"):
            return _LAST_HOME["cards"]
        return FALLBACK_CARDS

    def _ensure(self):
        """任何回调先于 init 到达时自愈，不依赖 init 一定被调用过。"""
        try:
            if not getattr(self, "site_url", ""):
                self.init("")
            if not getattr(self, "headers", None):
                self.headers = {"User-Agent": UA, "Referer": self.site_url + "/"}
            if not isinstance(getattr(self, "_play_cache", None), dict):
                self._play_cache = {}
        except Exception:
            self.site_url = HOSTS[0]
            self.headers = {"User-Agent": UA, "Referer": HOSTS[0] + "/"}
            self._play_cache = {}

    # ================= 请求（V4 核心：校验 + 重试 + 域名池） =================
    def _resp_text(self, rsp):
        try:
            if rsp is None:
                return ""
            # 部分壳子 base.fetch 直接返回 str（盖章文档：返回值是 str 不是 Response）
            if isinstance(rsp, str):
                return rsp
            t = getattr(rsp, "text", None)
            if callable(t):
                try:
                    t = t()
                except Exception:
                    t = None
            if isinstance(t, str) and t.strip():
                return t
            c = getattr(rsp, "content", None)
            if isinstance(c, (bytes, bytearray)):
                return c.decode("utf-8", "ignore")
            if isinstance(c, str) and c.strip():
                return c
            if isinstance(t, str):
                return t
        except Exception:
            pass
        return ""

    def _valid(self, txt, expect):
        """响应有效性校验：Cloudflare 520/403 错误页、空壳页一律判失败。"""
        try:
            if not txt or len(txt) < 2:
                return False
            head = txt[:4000]
            for mk in _CF_ERR_MARKS:
                if mk in head:
                    return False
            if expect == "json":
                s = txt.strip()
                if not s.startswith(("{", "[")):
                    return False
                try:
                    json.loads(s[:200000])
                    return True
                except Exception:
                    return False
            if len(txt) < 500:
                return False
            # html：必须真有标签结构
            if "<" not in txt or ">" not in txt:
                return False
            return True
        except Exception:
            return False

    def _urllib_get(self, url, timeout=8, headers=None):
        try:
            import urllib.request as _rq
            import ssl as _ssl
            ctx = _ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = _ssl.CERT_NONE
            req = _rq.Request(url, headers=dict(headers or self.headers))
            resp = _rq.urlopen(req, timeout=max(1.0, float(timeout)), context=ctx)
            return resp.read().decode("utf-8", "ignore")
        except Exception as e:
            self.log("urllib FAIL", url, repr(e)[:100])
            return ""

    def _get_sess(self):
        """进程级 requests.Session：复用连接 + 持久化 Cookie（CF __cf_bm），
        对齐浏览器行为；requests 不可用时返回 None 走壳子 fetch。"""
        if _SESS[0] is not None:
            return _SESS[0]
        try:
            import requests as _requests
            try:
                import urllib3
                urllib3.disable_warnings()
            except Exception:
                pass
            s = _requests.Session()
            s.verify = False
            s.headers.update({"User-Agent": UA})
            _SESS[0] = s
            return s
        except Exception:
            return None

    def _try_one(self, url, ct, rt, h):
        """单次请求：优先会话内 requests（带 Cookie），失败退壳子 fetch。"""
        sess = self._get_sess()
        if sess is not None:
            try:
                r = sess.get(url, headers=h, timeout=(ct, rt), verify=False,
                             allow_redirects=True)
                r.encoding = "utf-8"
                return r.text or ""
            except TypeError:
                try:
                    r = sess.get(url, headers=h, timeout=max(1.0, ct + rt), verify=False)
                    r.encoding = "utf-8"
                    return r.text or ""
                except Exception as e:
                    self.log("sess FAIL", url, repr(e)[:90])
                    return ""
            except Exception as e:
                self.log("sess FAIL", url, repr(e)[:90])
                return ""
        try:
            try:
                rsp = self.fetch(url, headers=h, timeout=(ct, rt))
            except TypeError:
                rsp = self.fetch(url, headers=h, timeout=max(1.0, ct + rt))
            return self._resp_text(rsp)
        except Exception as e:
            self.log("fetch FAIL", url, repr(e)[:90])
            return ""

    def _http(self, path, budget=10.0, expect="html", headers=None):
        """GET 文本，总耗时不超过 budget 秒。
        通道序：主域名 fetch ×2 → 主域名 urllib → 备用域名 fetch → 备用域名 urllib。
        每次响应都过 _valid 校验（识破 CF 520/403 错误页），失败立即换下一通道。
        绝不 sleep 空耗预算。"""
        t0 = time.time()
        total = float(budget or 10.0)
        if total > 12.0:
            total = 12.0
        h = dict(self.headers)
        if headers:
            h.update(headers)

        try:
            if path.startswith("http"):
                plans = [path]
            else:
                idx = _GOOD_HOST_IDX[0] if 0 <= _GOOD_HOST_IDX[0] < len(HOSTS) else 0
                order = [HOSTS[idx]] + [x for i, x in enumerate(HOSTS) if i != idx]
                plans = [o + path for o in order]

            for pi, url in enumerate(plans):
                # ---- 壳子 fetch 两次（源站抽风时第二次 TCP 常能成） ----
                for attempt in (0, 1):
                    left = total - (time.time() - t0)
                    if left < 1.5:
                        break
                    ct = max(1.0, min(3.5, left * 0.30))
                    rt = max(1.5, min(6.0, left - ct - 0.5))
                    txt = self._try_one(url, ct, rt, h)
                    if self._valid(txt, expect):
                        self._remember_host(url, path, pi)
                        return txt
                # ---- urllib 兜底一次 ----
                left = total - (time.time() - t0)
                if left > 1.2:
                    txt = self._urllib_get(url, timeout=left - 0.15, headers=h)
                    if self._valid(txt, expect):
                        self._remember_host(url, path, pi)
                        return txt
            return ""
        except Exception as e:
            self.log("http FAIL", path, repr(e)[:90])
            return ""

    def _remember_host(self, url, path, plan_idx):
        """成功后把该域名记为首选（进程级粘性）。"""
        try:
            if path.startswith("http"):
                return
            base = url[:url.find(path)] if path in url else ""
            for i, host in enumerate(HOSTS):
                if base.rstrip("/") == host:
                    _GOOD_HOST_IDX[0] = i
                    break
        except Exception:
            pass

    # ================= 清洗 / 工具 =================
    def _fix_url(self, url):
        try:
            if not url:
                return ""
            u = str(url).strip().replace("\\/", "/").replace("&amp;", "&")
            if u.startswith("//"):
                return "https:" + u
            if u.startswith("http"):
                return u
            if u.startswith("/"):
                return self.site_url + u
            return urllib.parse.urljoin(self.site_url + "/", u)
        except Exception:
            return ""

    def _clean(self, s):
        try:
            if not s:
                return ""
            s = re.sub(r"<br\s*/?>", "\n", str(s), flags=re.I)
            s = re.sub(r"<[^>]+>", "", s)
            s = (s.replace("&nbsp;", " ").replace("\xa0", " ")
                 .replace("&amp;", "&").replace("&quot;", '"')
                 .replace("&#39;", "'").replace("&#x27;", "'")
                 .replace("&#34;", '"').replace("&lt;", "<").replace("&gt;", ">"))
            s = re.sub(r"[ \t\r\f\v]+", " ", s)
            s = re.sub(r"\n\s*\n+", "\n", s)
            return s.strip()
        except Exception:
            return ""

    def _text(self, html):
        """HTML → 带换行的纯文本（块级标签断行），用于详情页取字段/简介。"""
        try:
            s = html or ""
            s = re.sub(r'<script\b[\s\S]*?</script>', ' ', s, flags=re.I)
            s = re.sub(r'<style\b[\s\S]*?</style>', ' ', s, flags=re.I)
            s = re.sub(r'<(?:br\s*/?|/p|/div|/li|/h[1-6]|/tr|/dd|/dt|/td)\s*>', '\n', s, flags=re.I)
            return self._clean(s)
        except Exception:
            return ""

    # ================= 列表解析 =================
    def _list_region(self, html, home=False):
        """列表区：
        分类页 = 「最新XX」标题 → 分页「尾页」之前（避开顶部「XX推荐」位）；
        首页   = 页首 → 第一个「XX榜」标题之前（保留「大片推荐」，避开底部榜单）。"""
        if not html:
            return ""
        start = 0
        if not home:
            m = re.search(r'>\s*最新[^<>]{0,10}<', html)
            if m:
                start = m.start()
            else:
                starts = [x.start() for x in re.finditer(
                    r'(?:>|\s)最新[\u4e00-\u9fa5A-Za-z]{1,8}', html)]
                if starts:
                    start = starts[-1]
        seg = html[start:]
        pat = r'>\s*[^<>\s]{1,8}榜\s*<' if home else r'>\s*尾页\s*<'
        mm = re.search(pat, seg)
        if mm:
            seg = seg[:mm.start()]
        return seg

    def _is_name(self, s):
        try:
            if not s:
                return False
            s = s.strip()
            if not s or len(s) > 80:
                return False
            if s.isdigit():
                return False
            if s in _NAME_NOISE:
                return False
            if _RE_SCORE_TXT.match(s):
                return False
            return True
        except Exception:
            return False

    def _strip_rank(self, name, pool):
        """「1片名」式序号前缀：仅当去前缀后确为同页另一条片名时才剥离。"""
        try:
            m = re.match(r'^\s*\d{1,3}[.、]?\s*(.+)$', name or "")
            if not m:
                return name
            rest = m.group(1).strip()
            return rest if rest and rest in pool else name
        except Exception:
            return name

    def _parse_cards(self, html, home=False):
        seg = self._list_region(html, home=home)
        if not seg:
            return []
        anchors = _RE_ANCHOR.findall(seg)
        pool = set()
        for attrs, inner in anchors:
            if "/film/" not in (attrs or ""):
                continue
            t = self._clean(inner)
            if t and not _RE_SCORE_TXT.match(t):
                pool.add(t)

        found, order = {}, []
        for attrs, inner in anchors:
            mh = _RE_FILM_HREF.search(attrs or "")
            if not mh:
                continue
            en = mh.group(1)
            if is_adult(en):
                continue
            txt = self._clean(inner)
            mt = _RE_TITLE_ATTR.search(attrs or "")
            tattr = self._clean(mt.group(1)) if mt else ""
            pic = ""
            mp = _RE_IMG_ATTR.search(attrs or "")
            if mp:
                pic = mp.group(1)
            if not pic:
                mp = _RE_IMG_ATTR.search(inner or "")
                if mp:
                    pic = mp.group(1)

            c = found.get(en)
            if c is None:
                c = {"name": "", "pic": "", "remarks": ""}
                found[en] = c
                order.append(en)

            if pic and not c["pic"] and "load.gif" not in pic and not pic.startswith("data:"):
                c["pic"] = self._fix_url(pic)

            ms = _RE_SCORE_TXT.match(txt)
            if ms:
                if not c["remarks"]:
                    c["remarks"] = self._clean(ms.group(2))
            elif not c["name"]:
                for cand in (tattr, txt):
                    cand = self._strip_rank(cand, pool)
                    if self._is_name(cand):
                        c["name"] = cand[:100]
                        break

        out = []
        for en in order:
            c = found[en]
            if not c["name"]:
                continue
            out.append({
                "vod_id": "/film/%s.html" % en,
                "vod_name": c["name"],
                "vod_pic": c["pic"] or self.default_pic,
                "vod_remarks": c["remarks"],
                "vod_subtitle": "",
            })
        return out

    def _tail_for(self, tid, pc):
        """末页零头：优先后台实测缓存（180s 新鲜期内直接用）；过期时起后台自愈线程
        实测末页条数（绝不阻塞当前调用，首屏铁律同款思路）；无缓存落快照，再落整页 36。"""
        now = time.time()
        hit = _TAIL.get(tid)
        if hit and (now - hit[1]) < _TAIL_TTL:
            return hit[0]
        try:
            if not _TAIL_ING.get(tid) and pc >= 1:
                _TAIL_ING[tid] = True
                threading.Thread(target=self._tail_worker, args=(tid, int(pc)),
                                 daemon=True).start()
        except Exception:
            try:
                _TAIL_ING[tid] = False
            except Exception:
                pass
        if hit:
            return hit[0]
        if tid in SITE_STATS:
            _t, _p = SITE_STATS[tid]
            _tail = _t - (_p - 1) * PAGE_LIMIT
            if 1 <= _tail <= PAGE_LIMIT:
                return _tail
        return PAGE_LIMIT

    def _tail_worker(self, tid, pc):
        """后台末页零头自愈：独立网络栈 _warm_fetch（绝不碰 self.fetch——陷阱139），
        数末页实际卡片数；失败也落时间戳防打爆，180s 后自动重试。"""
        try:
            url = "%s/filter/id/%s/page/%d.html" % (self.site_url, tid, pc)
            html = self._warm_fetch(url, timeout=9)
            cards = self._parse_cards(html) if html else []
            n = len(cards) if cards else _TAIL.get(tid, (PAGE_LIMIT, 0))[0]
            _TAIL[tid] = (n, time.time())
        except Exception:
            try:
                _TAIL[tid] = (_TAIL.get(tid, (PAGE_LIMIT, 0))[0], time.time())
            except Exception:
                pass
        finally:
            try:
                _TAIL_ING[tid] = False
            except Exception:
                pass

    def _page_total(self, html):
        """总页数：尾页锚 /genre/<tid>-<N>.html → 通用锚+尾页（内嵌标记兜底）→ 文本「N/M」
        → 共N页 → 1。真实 HTML 形态多变，解析失手由 _PC 缓存+快照+估算兜底（陷阱146）。"""
        try:
            html = html or ""
            m = _RE_TAIL_A.search(html) or _RE_TAIL_B.search(html)
            if m:
                return max(1, _atoi(m.group(1), 1))
            for mm in _RE_TAIL_ANCHOR.finditer(html):
                href = (mm.group(1) or "").strip()
                m2 = _RE_TAIL_ANCHOR_NUM_A.search(href) or _RE_TAIL_ANCHOR_NUM_B.search(href)
                if m2:
                    return max(1, _atoi(m2.group(1), 1))
            txt = self._clean(html[-6000:])
            m = _RE_TOTAL_CN.search(txt)
            if m:
                return max(1, _atoi(m.group(1), 1))
            for a, b in reversed(_RE_PAGER_NUM.findall(txt)):
                ia, ib = _atoi(a, 0), _atoi(b, 0)
                if ia >= 1 and ib >= ia:
                    return ib
        except Exception:
            pass
        return 1

    # ================= 筛选态数量三层保险（陷阱145/146/147） =================
    def _subset_key(self, tid, ext):
        """筛选组合缓存 key：by(排序)只重排不改集合必须去掉；主流程读 key 与后台探测
        写 key 共用本函数，绝不允许两套 key（陷阱147②，key 不一致精确值永远读不到）。"""
        try:
            items = sorted((str(k), str(v)) for k, v in (ext or {}).items()
                           if k != "by" and v)
            return "%s|%s" % (tid, ";".join("%s=%s" % (a, b) for a, b in items))
        except Exception:
            return "%s|" % tid

    def _pc_note(self, key, pgc):
        """解析成功即回灌缓存：用户翻页全程每个响应都在喂精确值；翻到末页时此值即边界。"""
        try:
            pgc = int(pgc)
            if pgc > 1:
                _PC[key] = (pgc, time.time())
        except Exception:
            pass

    def _pc_fallback(self, key, tid, ext):
        """解析失手时的数量兜底：实时缓存 → 实测快照 → 主分类页数估算，绝不 1 页
        （陷阱146②：未覆盖组合必须有估算兜底保证可翻页）；同时起后台快检自愈。"""
        now = time.time()
        hit = _PC.get(key)
        if hit and hit[0] > 1:
            if (now - hit[1]) >= _PC_TTL:
                self._pc_heal(key, tid, ext)
            return hit[0]
        seed = _PC0.get(key)
        if seed and seed > 1:
            self._pc_heal(key, tid, ext)
            return seed
        self._pc_heal(key, tid, ext)
        st = SITE_STATS.get(tid)
        if st and st[1] > 1:
            return st[1]
        return 2

    def _pc_heal(self, key, tid, ext):
        """后台快检自愈（绝不阻塞当前调用，也绝不碰 self.fetch——陷阱139）。"""
        try:
            now = time.time()
            if _PC_ING.get(key):
                return
            if now - _PC_TRY.get(key, 0.0) < _PC_CD:
                return
            _PC_ING[key] = True
            _PC_TRY[key] = now
            threading.Thread(target=self._pc_worker, args=(key, tid, ext),
                             daemon=True).start()
        except Exception:
            try:
                _PC_ING[key] = False
            except Exception:
                pass

    def _pc_worker(self, key, tid, ext):
        """后台取该筛选组合第 1 页解析真实总页数回灌 _PC；失败落时间戳防打爆。"""
        try:
            url = self._filter_url(tid, 1, ext)
            html = self._warm_fetch(url, timeout=9)
            pgc = self._page_total(html) if html else 1
            if pgc > 1:
                _PC[key] = (pgc, time.time())
        except Exception:
            pass
        finally:
            try:
                _PC_ING[key] = False
            except Exception:
                pass

    # ================= 首页 =================
    def homeContent(self, filter=False):
        """首屏零同步网络（陷阱138 铁律）：类目墙静态秒回 + 首页卡片走三级本地链。
        对预热线程只做本地 Event 短等（≤3s，数据一到立即放行），真机弱 CPU 也不超时。"""
        try:
            self._ensure()
            self._start_warm()
            _HOME_T0[0] = time.time()
            cards = self._local_cards(wait=HOME_WAIT)
            fs = {}
            for c in CLASSES:
                fs[c["type_id"]] = FILTERS.get(c["type_id"], [])
            res = {"class": CLASSES, "filters": fs}
            if cards:
                # 壳子 SiteApi.homeContent：homeContent 的 list 与 homeVideoContent 的 list
                # 二选一取非空；这里也带上卡片，任一返回为空首页都有片。
                res["list"] = cards[:60]
            self.log("homeContent -> %d" % len(cards))
            return res
        except Exception as e:
            self.log("homeContent FAIL", repr(e)[:120])
            return {"class": CLASSES, "filters": {}}

    def homeVideoContent(self):
        """首屏零同步网络（BOSS7 铁律）：本地三级链毫秒级返回，绝不发请求。
        预热未就绪时返回硬编码真实影片兜底，网络全灭+缓存全清也绝不空。"""
        try:
            self._ensure()
            self._start_warm()
            # 两段总等待刚性 ≤6s：homeContent 已等过的时间从这里扣掉
            elapsed = (time.time() - _HOME_T0[0]) if _HOME_T0[0] else HOME_WAIT
            wait2 = max(0.5, min(HOME_WAIT2, 6.0 - elapsed))
            cards = self._local_cards(wait=wait2)
            self.log("homeVideo -> %d" % len(cards))
            return {"list": (cards or [])[:60]}
        except Exception as e:
            self.log("homeVideoContent FAIL", repr(e)[:120])
            return {"list": FALLBACK_CARDS[:60]}

    # ================= 分类 =================
    def _ext_dict(self, extend):
        ext = extend
        if isinstance(ext, str):
            try:
                ext = json.loads(ext) if ext.strip() else {}
            except Exception:
                ext = {}
        if not isinstance(ext, dict):
            ext = {}
        out = {}
        for k, v in ext.items():
            if v is None:
                continue
            s = str(v).strip()
            if not s or s in ("全部", "全部筛选", "全部剧集"):
                continue
            out[str(k)] = s
        return out

    def _filter_url(self, tid, page, ext):
        q = lambda v: urllib.parse.quote(str(v))
        parts = []
        by = str(ext.get("by", "") or "")
        if by in ("time", "hits", "score"):
            parts.append("by/%s" % by)
        for k in ("area", "class", "lang", "letter"):
            v = str(ext.get(k, "") or "").strip()
            if v:
                parts.append("%s/%s" % (k, q(v)))
        url = "%s/filter/%sid/%s" % (self.site_url, ("/".join(parts) + "/") if parts else "", tid)
        year = str(ext.get("year", "") or "").strip()
        if re.match(r'^\d{4}$', year):
            url += "/year/%s" % year
        if page > 1:
            url += "/page/%d" % page
        return url + ".html"

    def categoryContent(self, tid, pg, filter, extend):
        try:
            self._ensure()
            ext = self._ext_dict(extend)
            page = max(1, _atoi(pg, 1) or 1)
            tid = str(tid or "").strip() or "1"

            sub = str(ext.pop("sub", "") or "").strip()
            if sub.isdigit():
                tid = sub

            t0 = time.time()
            url = self._filter_url(tid, page, ext)
            html = self._http(url, budget=CAT_BUDGET * 0.55, expect="html")
            cards = self._parse_cards(html)
            if not cards and (time.time() - t0) < (CAT_BUDGET - 6.0):
                # 二次机会：无筛选时换站点认的等价地址 /filter/id/<tid>.html?page=N，
                # 有筛选时原地址再取一次；不 sleep 轮询
                if not ext:
                    alt = "%s/filter/id/%s.html%s" % (
                        self.site_url, tid, ("?page=%d" % page) if page > 1 else "")
                else:
                    alt = url
                html2 = self._http(alt, budget=max(4.0, CAT_BUDGET - (time.time() - t0)),
                                   expect="html")
                cards2 = self._parse_cards(html2)
                if cards2:
                    cards, html = cards2, html2
            if len(cards) > PAGE_LIMIT:
                cards = cards[-PAGE_LIMIT:]

            # 页数不封顶：深翻页实测通畅（/page/101 起正常出片），回传站点自己的真实 pagecount；
            # 页码超出站点末页时收到站点末页口径（与网站一致）。
            # 筛选态三层保险（陷阱145/146/147）：解析成功即回灌 _PC；解析失手走
            # 缓存→实测快照→主类页数估算兜底，绝不同 1 页（否则壳子只回本页 36 条，
            # 翻不了页=用户看到的"筛选数量少很多"）。
            pgc = self._page_total(html)
            key = self._subset_key(tid, ext)
            if pgc > 1:
                self._pc_note(key, pgc)
            elif cards:
                pgc = self._pc_fallback(key, tid, ext)
            if cards:
                pc = max(1, pgc)
                page = max(1, min(page, pc))
            else:
                # 空响应（翻过真实末页/瞬时失败）：走兜底拿边界，翻过末页按末页口径止翻，
                # 防壳子对空页无限重试（陷阱146③末页边界信号锁定）
                pgc = self._pc_fallback(key, tid, ext)
                pc = max(page, 1)
                if pgc > 1 and page > pgc:
                    pc = pgc
                    page = pgc
            # total 精确口径：无筛选走实时零头（后台自愈，网站一更新数量同步更新）；
            # 有筛选时按整页估算（与站点差值 ≤1 页零头）
            tail = PAGE_LIMIT if ext else self._tail_for(tid, pc)
            total = (pc - 1) * PAGE_LIMIT + tail
            self.log("cat tid=%s p=%d ext=%s -> %d/%d" % (tid, page, ext, len(cards), pc))
            return {"list": cards, "page": page, "pagecount": pc,
                    "limit": len(cards) or PAGE_LIMIT, "total": total}
        except Exception as e:
            self.log("categoryContent FAIL", repr(e)[:120])
            return {"list": [], "page": 1, "pagecount": 1, "limit": PAGE_LIMIT, "total": 0}

    # ================= 搜索 =================
    def searchContent(self, key, quick, pg="1"):
        try:
            self._ensure()
            kw = str(key or "").strip()
            if not kw:
                return {"list": [], "page": 1, "pagecount": 1, "limit": 1, "total": 0}
            url = "%s/index.php/ajax/suggest?mid=1&wd=%s" % (
                self.site_url, urllib.parse.quote(kw))
            txt = self._http(url, budget=SEARCH_BUDGET, expect="json")
            data = None
            if txt:
                try:
                    data = json.loads(txt)
                except Exception:
                    m0 = re.search(r'\{[\s\S]*\}', txt)
                    if m0:
                        try:
                            data = json.loads(m0.group(0))
                        except Exception:
                            data = None
            cards, total = [], 0
            if isinstance(data, dict):
                total = _atoi(data.get("total"), 0)
                for it in (data.get("list") or []):
                    try:
                        vid = re.sub(r'\D', '', str(it.get("id") or ""))
                        nm = self._clean(it.get("name") or "")
                        if not vid or not nm or is_adult(vid):
                            continue
                        cards.append({
                            "vod_id": "/film/%sf.html" % vid,
                            "vod_name": nm[:100],
                            "vod_pic": self._fix_url(it.get("pic") or "") or self.default_pic,
                            "vod_remarks": "",
                            "vod_subtitle": "",
                        })
                    except Exception:
                        continue
            self.log("search %s -> %d" % (kw, len(cards)))
            return {"list": cards, "page": 1, "pagecount": 1,
                    "limit": len(cards) or 20, "total": total or len(cards)}
        except Exception as e:
            self.log("searchContent FAIL", repr(e)[:120])
            return {"list": [], "page": 1, "pagecount": 1, "limit": 1, "total": 0}

    def searchContentPage(self, key, quick, pg="1"):
        return self.searchContent(key, quick, pg)

    # ================= 详情 =================
    def detailContent(self, ids):
        try:
            self._ensure()
            return self._detail(ids)
        except Exception as e:
            self.log("detailContent FAIL", repr(e)[:150])
            return {"list": []}

    def _field(self, text, label, stops, maxlen=120):
        """取「标签：值」行的值；stops 仅在「词+冒号」时截断（下一个标签开始），
        避免值本身含标签字样被误切（如导演名"张导演"）。"""
        try:
            m = re.search(label + r'\s*[:：]\s*([^\n]{0,160})', text)
            if not m:
                return ""
            v = m.group(1)
            cut = len(v)
            for st in stops:
                for mm in re.finditer(re.escape(st) + r'\s*[:：]', v):
                    p = mm.start()
                    if p >= 0 and p < cut:
                        cut = p
                    break
            return self._clean(v[:cut])[:maxlen].strip(" /,，|")
        except Exception:
            return ""

    def _intro(self, html, text, lines):
        """简介正文：标题（剧情简介/故事脉络/…）后面到下一小节之前的所有段落，去重（截断版是全文前缀则弃短留长）。"""
        body_lines = []
        started = False
        for l in lines:
            if not started:
                hit = ""
                for lb in _INTRO_LABELS:
                    if l == lb or l.startswith(lb):
                        hit = lb
                        break
                if hit:
                    started = True
                    rest = l[len(hit):].strip(" :：")
                    if rest and rest not in _NAME_NOISE:
                        body_lines.append(rest)
                continue
            if any(l.startswith(s) for s in _INTRO_STOPS):
                break
            if l.startswith(("导演：", "导演:", "主演：", "主演:", "分类：", "分类:")):
                continue
            body_lines.append(l)

        def _key(x):
            return x.rstrip("。，、…．.!?！？;； ")

        paras = []  # [(原文, 去尾标点key)]
        for p in body_lines:
            p = p.strip()
            if len(p) < 2 or p in _NAME_NOISE:
                continue
            pk = _key(p)
            if len(pk) < 2:
                continue
            drop_old = []
            skip = False
            for q, qk in paras:
                if qk.startswith(pk):
                    skip = True
                    break
                if pk.startswith(qk):
                    drop_old.append((q, qk))
            if skip:
                continue
            if drop_old:
                paras = [x for x in paras if x not in drop_old]
            paras.append((p, pk))

        body = "\n".join(x[0] for x in paras).strip()
        if not body:
            # 兜底 1：顶部「简介：xxx」摘要行
            for l in lines:
                if l.startswith("简介：") or l.startswith("简介:"):
                    v = self._clean(l[3:].strip())
                    v = re.sub(r'\s*详情\s*$', '', v).strip()
                    if v:
                        body = v
                        break
        if not body:
            # 兜底 2：meta description
            mm = re.search(r'<meta[^>]*name\s*=\s*["\']description["\'][^>]*content\s*=\s*["\']([^"\']+)["\']', html or "", re.I)
            if mm:
                body = self._clean(mm.group(1))
        body = re.sub(r'如果您喜欢.*$', '', body).strip()
        return INTRO_PREFIX + ("\n" + body if body else "")

    def _detail(self, ids):
        if not ids:
            return {"list": []}
        first = ids[0] if isinstance(ids, (list, tuple)) else ids
        raw = str(first or "").strip()
        m = re.search(r'/film/([A-Za-z0-9]+)\.html', raw)
        en = m.group(1) if m else re.sub(r'[^A-Za-z0-9]', '', raw)
        if not en:
            return {"list": []}
        if is_adult(en):
            return {"list": []}
        if en.isdigit():
            en = en + "f"
        url = "%s/film/%s.html" % (self.site_url, en)
        html = self._http(url, budget=DETAIL_BUDGET, expect="html")
        if not html:
            return {"list": []}
        text = self._text(html)
        lines = [l.strip() for l in text.split("\n") if l.strip()]

        # 片名
        name = ""
        mh = re.search(r'<h1\b[^>]*>([\s\S]{1,200}?)</h1>', html, re.I)
        if mh:
            name = self._clean(mh.group(1))
        if not name:
            mt = re.search(r'<title>([^<]*)</title>', html, re.I)
            if mt:
                t = self._clean(mt.group(1))
                mq = re.search(r'《([^》]+)》', t)
                name = mq.group(1) if mq else re.sub(r'\s*[-_|].*$', '', t)
        name = (name or en)[:100]

        # 元信息
        stops_all = ("分类", "地区", "年份", "主演", "导演", "编剧", "更新", "语言", "简介", "类型", "片长", "别名")
        vod_class = self._field(text, "分类", stops_all)
        area = self._field(text, "地区", stops_all)
        ym = re.search(r'年份\s*[:：]\s*(\d{4})', text)
        year = ym.group(1) if ym else ""
        lang = self._field(text, "语言", stops_all)
        actor = self._field(text, "主演", stops_all)
        director = self._field(text, "导演", stops_all)
        if actor:
            actor = re.sub(r'\s*[,，、]\s*', ', ', actor)
        if director:
            director = re.sub(r'\s*[,，、]\s*', ', ', director)

        # 更新/状态/日期（页面有两次「更新：」：先上传日期，后 状态/日期；状态与日期取同一行）
        state, date = "", ""
        m = re.search(r'更新\s*[:：]\s*([^\n/]{1,30}?)\s*/\s*(\d{4}-\d{2}-\d{2})', text)
        if m:
            st = self._clean(m.group(1))
            if st and not re.match(r'^\d{4}-\d{2}-\d{2}$', st):
                state, date = st, m.group(2)
        if not date:
            m2 = re.search(r'更新\s*[:：]\s*(\d{4}-\d{2}-\d{2})', text)
            if m2:
                date = m2.group(1)
        if not date:
            m3 = re.search(r'(\d{4}-\d{2}-\d{2})', text)
            if m3:
                date = m3.group(1)
        remarks = state or date
        subtitle = ("%s/%s" % (state, date)) if (state and date and state != date) else (state or date)

        # 评分（只在页头前段找，避免正文里的数字+推荐误命中）
        score = ""
        head = text[:1500]
        ms = re.search(r'(\d+(?:\.\d+)?)\s*(?:分)?\s*(?:还行|力荐|推荐|较差|很差|不错|一般)', head)
        if ms:
            score = ms.group(1)
            if score in ("0", "0.0", "0.00"):
                score = ""

        content = self._intro(html, text, lines)

        # 封面：og:image 优先，其次页面首图；占位 load.gif 不算
        pic = ""
        mo = re.search(r'<meta[^>]*property\s*=\s*["\']og:image["\'][^>]*content\s*=\s*["\']([^"\']+)["\']', html, re.I)
        if mo:
            pic = self._fix_url(mo.group(1))
        if (not pic) or ("load.gif" in pic):
            mp = re.search(r'<img\b[^>]*?(?:data-original|data-src|data-echo|src)\s*=\s*["\']([^"\']+)["\']', html, re.I)
            if mp:
                pic = self._fix_url(mp.group(1))
        if (not pic) or ("load.gif" in pic):
            pic = self.default_pic

        # 线路 + 选集：只取「播放地址」之后；tab 顺序即页面顺序
        play_seg = html
        mp0 = re.search(r'播放地址', html)
        if mp0:
            play_seg = html[mp0.start():]

        tabs, eps = [], {}
        for attrs, inner in _RE_ANCHOR.findall(play_seg):
            mhref = _RE_HREF_ATTR.search(attrs or "")
            if not mhref:
                continue
            href = mhref.group(1).replace("&amp;", "&")
            mtab = re.search(r'#(?:playlist|player)(\d+)', href)
            if mtab:
                sid = str(int(mtab.group(1)))
                nm = self._clean(inner)
                if nm and sid not in [x[0] for x in tabs]:
                    tabs.append((sid, nm))
                continue
            mep = re.search(r'/watch/([^/"#?]+)/(\d+)/(\d+)\.html', href)
            if mep:
                sid = str(int(mep.group(2)))
                nid = _atoi(mep.group(3), 0)
                nm = self._clean(inner)
                if nm in _NAME_NOISE:
                    nm = ""
                eps.setdefault(sid, []).append((nid, nm, self._fix_url(href.split("#")[0])))

        if not tabs:
            # 兜底：tab 头不是 <a href="#playlistN"> 时（如 data-target 写法）按文本再扫一遍
            for mt2 in re.finditer(r'#(?:playlist|player)(\d+)["\'][^>]*>\s*([^<>]{1,30}?)\s*<', play_seg):
                sid2 = str(int(mt2.group(1)))
                nm2 = self._clean(mt2.group(2))
                if nm2 and sid2 not in [x[0] for x in tabs]:
                    tabs.append((sid2, nm2))

        order = [sid for sid, _nm in tabs]
        for sid in eps:
            if sid not in order:
                order.append(sid)

        def _line(sid):
            items = eps.get(sid) or []
            if not items:
                return ""
            items = sorted(items, key=lambda x: x[0])
            best, seq = {}, []
            for nid, nm, u in items:
                if not u:
                    continue
                if u not in best:
                    best[u] = [nid, nm]
                    seq.append(u)
                elif nm and not best[u][1]:
                    best[u][1] = nm
            single = (len(seq) == 1)
            parts = []
            for u in seq:
                nid, nm = best[u]
                if not nm:
                    nm = "正片" if single else ("第%d集" % nid)
                nm = nm.replace("#", " ").replace("$", " ").strip()
                parts.append("%s$%s" % (nm, u))
            return "#".join(parts)

        play_from, play_url = [], []
        tab_name = dict(tabs)
        for sid in order:
            line = _line(sid)
            if not line:
                continue
            play_from.append(tab_name.get(sid) or ("线路%s" % sid))
            play_url.append(line)
        if not play_url:
            m1 = re.search(r'href\s*=\s*["\'](/watch/[^"\'#?]+/1/1\.html)["\']', html)
            if m1:
                play_from = ["线路1"]
                play_url = ["正片$" + self._fix_url(m1.group(1))]

        return {"list": [{
            "vod_id": "/film/%s.html" % en,
            "vod_name": name,
            "vod_pic": pic,
            "vod_content": content,
            "vod_actor": actor,
            "vod_director": director,
            "vod_score": score,
            "vod_class": vod_class,
            "vod_area": area,
            "vod_year": year,
            "vod_lang": lang,
            "vod_remarks": remarks,
            "vod_subtitle": subtitle,
            "vod_play_from": "$$$".join(play_from) if play_from else "线路",
            "vod_play_url": "$$$".join(play_url) if play_url else "",
        }]}

    # ================= 播放 =================
    def _norm(self, u):
        try:
            u = str(u or "").strip().strip('"\'')
            u = u.replace("\\/", "/").replace("&amp;", "&")
            if "\\u" in u:
                u = re.sub(r'\\u([0-9a-fA-F]{4})', lambda m: chr(int(m.group(1), 16)), u)
            if u.startswith("//"):
                u = "https:" + u
            return u
        except Exception:
            return ""

    def _is_media(self, u):
        try:
            p = urllib.parse.urlparse(u or "")
            path = (p.path or "").lower()
            if path.endswith((".m3u8", ".mp4", ".flv", ".mkv")):
                return True
            if "m3u8" in (p.query or "").lower():
                return True
        except Exception:
            pass
        return False

    def _decode(self, raw, enc):
        u = self._norm(raw)
        try:
            e = str(enc)
        except Exception:
            e = "0"
        if e in ("1", "2") and u:
            cands = []
            try:
                s = urllib.parse.unquote(u)
                if e == "2":
                    import base64
                    pad = "=" * (-len(s) % 4)
                    cands.append(base64.b64decode(s + pad).decode("utf-8", "ignore"))
                cands.append(s)
            except Exception:
                pass
            for c in cands:
                c = self._norm(c)
                if c.startswith("http") or ".m3u8" in c or ".mp4" in c:
                    return c
        return u

    def _unwrap(self, u):
        """中转页参数里带真实地址：xxx?url=https://.../index.m3u8"""
        try:
            q = urllib.parse.urlparse(u or "").query
            if "url=" in (q or ""):
                inner = urllib.parse.parse_qs(q).get("url", [""])[0]
                inner = self._decode(inner, 0)
                if inner.startswith("http"):
                    return self._norm(inner)
        except Exception:
            pass
        return ""

    def _json_objs(self, html, name):
        """取 name={...} 的平衡大括号 JSON 串（可含嵌套，非贪婪正则会截断）。"""
        res = []
        try:
            idx, n = 0, len(html)
            while True:
                i = html.find(name, idx)
                if i < 0:
                    break
                idx = i + len(name)
                j = html.find("{", idx)
                if j < 0 or j - idx > 40:
                    continue
                depth, k, in_str, esc = 0, j, False, False
                while k < n:
                    ch = html[k]
                    if in_str:
                        if esc:
                            esc = False
                        elif ch == "\\":
                            esc = True
                        elif ch == '"':
                            in_str = False
                    else:
                        if ch == '"':
                            in_str = True
                        elif ch == "{":
                            depth += 1
                        elif ch == "}":
                            depth -= 1
                            if depth == 0:
                                break
                    k += 1
                if depth == 0 and k < n:
                    res.append(html[j:k + 1])
                    idx = k + 1
        except Exception:
            pass
        return res

    def _candidates(self, html):
        out = []
        pflag = ""
        if not html:
            return out, pflag
        # ① MacCMS 标准 player_aaaa（flag 一并带出，供播放器配置决策）
        for blob in self._json_objs(html, "player_aaaa"):
            data = None
            try:
                data = json.loads(blob)
            except Exception:
                data = None
            if isinstance(data, dict):
                if not pflag:
                    pflag = str(data.get("flag") or "").strip()
                enc = data.get("encrypt", 0)
                for key in ("url", "url2"):
                    u = data.get(key) or ""
                    if u:
                        out.append(self._decode(u, enc))
            else:
                mu = re.search(r'["\']url["\']\s*:\s*["\']([^"\']+)["\']', blob)
                if mu:
                    out.append(self._decode(mu.group(1), 0))
        # ② 页面里其它内联 JSON 的 url 字段（含 m3u8/mp4 的）
        for mj in re.finditer(r'["\']url["\']\s*:\s*["\']([^"\']{6,600})["\']', html):
            v = mj.group(1)
            if "m3u8" in v or "mp4" in v:
                out.append(self._decode(v, 0))
        # ③ iframe ④ video/source ⑤ data-*
        for mi in re.finditer(r'<iframe\b[^>]*?src\s*=\s*["\']([^"\']+)["\']', html, re.I):
            out.append(mi.group(1))
        for mv in re.finditer(r'<(?:video|source)\b[^>]*?src\s*=\s*["\']([^"\']+)["\']', html, re.I):
            out.append(mv.group(1))
        for ma in re.finditer(r'data-(?:video|url|play|src)\s*=\s*["\']([^"\']{8,600})["\']', html, re.I):
            out.append(ma.group(1))
        # ⑥ 明文字面直链
        for md in re.finditer(r'https?://[^\s"\'<>\\]+?\.(?:m3u8|mp4)[^\s"\'<>\\]*', html, re.I):
            out.append(md.group(0))
        seen, res = set(), []
        for u in out:
            u = self._norm(u)
            if u and u not in seen:
                seen.add(u)
                res.append(u)
        return res, pflag

    def _resolve(self, html, base_url, depth):
        embed = ""
        cands, pflag = self._candidates(html)
        for cand in cands:
            u = self._fix_url(cand)
            inner = self._unwrap(u)
            if inner:
                u = inner
            if self._is_media(u):
                return u, embed, pflag
            if (not embed) and u.startswith("http") and u != base_url:
                embed = u
                if depth < 1:
                    sub_html = self._http(u, budget=6.0, expect="html")
                    sub, _e, _f = self._resolve(sub_html, u, depth + 1)
                    if sub:
                        return sub, embed, _f or pflag
        return "", embed, pflag

    def playerContent(self, flag, id, vipFlags):
        try:
            self._ensure()
            raw = str(id or "").strip()
            if not raw:
                return {"parse": 1, "playUrl": "", "url": "",
                        "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}
            play_page = raw if raw.startswith("http") else self._fix_url(raw)
            now = int(time.time())
            hit = self._play_cache.get(play_page)
            if hit and now - hit[0] < 600:
                return hit[1]
            html = self._http(play_page, budget=PLAY_BUDGET, expect="html")
            url, embed, pflag = self._resolve(html, play_page, 0)
            if url:
                # 直链优先：量子高清 ps=0 本就直链；极速/暴风/天堂/无尽四家 m3u8
                # H5 内核可直接播（站点挂 parse 页只为广告中转）。
                # 直播头只发 UA，不发 Referer（防 CDN 拒绝外站引用）。
                res = {"parse": 0, "playUrl": "", "url": url,
                       "header": {"User-Agent": UA}}
            elif embed:
                # 拿不到直链：按 playerconfig.js 实锤的 flag→parse 映射落站点自己的
                # 解析页（壳子嗅探 parse 页取真实流），flag 未知才退回原嵌入页
                pfx = _PLAYER_PARSE.get(str(pflag or "").strip())
                if pfx:
                    res = {"parse": 1, "playUrl": "", "url": pfx + urllib.parse.quote(embed, safe=""),
                           "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}
                else:
                    res = {"parse": 1, "playUrl": "", "url": embed,
                           "header": {"User-Agent": UA, "Referer": play_page}}
            else:
                res = {"parse": 1, "playUrl": "", "url": play_page,
                       "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}
            self._play_cache[play_page] = (now, res)
            return res
        except Exception as e:
            self.log("playerContent FAIL", repr(e)[:150])
            try:
                return {"parse": 1, "playUrl": "", "url": id or "",
                        "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}
            except Exception:
                return {"parse": 1, "playUrl": "", "url": "",
                        "header": {"User-Agent": UA, "Referer": HOSTS[0] + "/"}}

    # ================= 其余契约 =================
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
            if "%" in url:
                url = urllib.parse.unquote(url)
            url = self._fix_url(url)
            rsp = self.fetch(url, headers={"User-Agent": UA,
                                           "Referer": self.site_url + "/"}, timeout=15)
            content = getattr(rsp, "content", b"") or b""
            ctype = "image/jpeg"
            try:
                ctype = dict(getattr(rsp, "headers", {}) or {}).get("Content-Type", "image/jpeg")
            except Exception:
                ctype = "image/jpeg"
            if not str(ctype).startswith("image/"):
                ctype = "image/jpeg"
            return [200, ctype, content, ""]
        except Exception:
            return [200, "image/jpeg", b"", ""]

    def isVideoFormat(self, url):
        return ".m3u8" in str(url or "") or ".mp4" in str(url or "") or str(url or "").startswith("http")

    def manualVideoCheck(self):
        return False

    def destroy(self):
        pass

    def close(self):
        self.destroy()
