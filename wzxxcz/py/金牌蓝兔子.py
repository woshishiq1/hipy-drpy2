# coding=utf-8
"""
脚本文件: spider_lwdys.py
金牌影院 www.lwdys.com | TVBox Python 爬虫

站点结构:
  - 首页:    / （RSC 服务端渲染；卡片真实海报/数据走同源签名 API）
             首页聚合接口: GET /api/mw-movie/anonymous/v1/home/all/list?pageNum=1&clientType=1
             data 字段: homeBroadcastPageData(正在热播) / homeManagerPageData(站长推荐) / homeTrailerPageData(预告片)
                        homeNewMoviePageData / newestTvPageData / newestVarietyPageData /
                        newestCartoonPageData / newestShortTvPageData
             首页卡片墙 = 正在热播 → 最新电影 → 最新电视剧 → 最新综艺 → 最新动漫 → 最新短剧 依序合并去重
             （实测 14+12*5=74 条去重后 64 条 == 首页 HTML 64 个唯一 content-card，顺序逐一对齐）
  - 分类墙:  电影(type_id=1) / 电视剧(2) / 综艺(3) / 动漫(4) / 短剧(88，独立一级分类)
             （/sports 体育直播为赛程 liveData、/rank 为榜单，均非点播分类）
  - 筛选:    /vod/show/id/<tid>/<type|class|area|year|lang>/<value>/.../page/<N>
             filerList 逐字: typeList→type(itemValue) / plotList→v_class(itemText)
             districtList→area / yearList→year / languageList→lang（全部为 itemText）
             面板行序: 状态(空,跳过) → 类型 → 剧情 → 地区 → 年份 → 语言；电影(tid=1)站点跳过「类型」行
  - 排序:    电影: 上映时间(sort=1) / 人气高低(3) / 评分高低(4)
             其他: 最近更新(1) / 添加时间(2) / 人气高低(3) / 评分高低(4)；sortBy=1 降序
  - 列表 API: GET /api/mw-movie/anonymous/video/list
             params: type1(主分类) / type / v_class / area / year / lang / sort / sortBy / pageNum / pageSize
             每页 48；返回 data.{totalCount,pageNum,pageSize,totalPage,list[]}
             站方自身分页上限: pageNum 1~208 时 totalCount=10000/totalPage=209（首页文案「共有 10000 个筛选结果」）
             —— 照站点显示原样透出 total/pagecount，绝不硬编码假数字（每次实时调 API）
  - 搜索:    GET /api/mw-movie/anonymous/video/searchByWord?keyword=&pageNum=&pageSize=
             返回 data.result.{totalCount,pageNum,pageSize,totalPage,list[]}，每页 48
  - 详情:    GET /api/mw-movie/anonymous/video/detail?id=<vodId>
             返回 {vodName,vodSub,vodClass,vodContent,vodActor,vodDirector,vodScore,vodRemarks,
                   vodDuration,vodYear,vodArea,vodLang,vodPubdate,typeName,typeId1,episodeList[]...}
             episodeList: [{nid,name,sort}]（按 sort 升序即站点选集顺序）
  - 播放:    GET /api/mw-movie/anonymous/v2/video/episode/url?clientType=1&id=<vodId>&nid=<nid>
             返回 {data:{list:[{flag,needLogin,resolution,resolutionName,url,newFlag}]}}
             站点固定 3 档原序: 1080 蓝光 → 720 高清 → 480 标清（url 为 blbtgg CDN 直链 m3u8，auth_key 约 12h）
             站点详情/播放页播放列表只有一条线路「金牌影院播放器」，选集名逐字取 episodeList.name（电影=蓝光，剧=1/2/3…）
             选集链接 /vod/play/<vid>/sid/<nid>；清晰度是播放器内档位（1080P蓝光/720P高清/480P标清）
             站点清晰度菜单三档原序 [1080蓝光,720高清,480标清]，三档匿名直链实测均 200 可播；
            V1.2 画质优先：默认取最高清晰度（1080 蓝光），异常无 url 时回落其它档
             playerContent 默认取最高清晰度档（1080 蓝光）直链返 parse:0，画质优先（V1.2）
  - 签名:    SIGNKEY=cb808529bae6b6be45ecfab29a4889bc
             e=params(按 key 字典序, 字符串形式) → q="k1=v1&k2=v2"
             g = q + "&key=" + SIGNKEY + "&t=" + t(毫秒)
             sign = sha1(md5_hex_lower(g))   （两次 hex 摘要）
             headers: client-type:1 / sign / t / deviceId / authorization:"" / Content-Type:application/json
             时间校验: code=122008 表示时间参数异常 → 读响应 Date 头校准偏移后自动重试

架构（照盖章陷阱138/139/144/145/146/147 范式）:
  - init/homeContent 零网络毫秒级返回；homeVideoContent 走后台预热 _WARM → 末次成功缓存 _LAST_HOME → 硬编码 FALLBACK_CARDS
  - 后台线程自带独立 requests 栈（懒加载），绝不碰 self.fetch（真机子线程 fetch 非线程安全）
  - 列表/搜索/详情主通道 = 签名 API；失手兜底 = 站点 SSR RSC 载荷（videoList / result / detail）
  - 所有方法整体 try 兜异常，绝不冒泡；卡片/详情字段一律实时取自站点接口（网站更新即同步，无硬编码数量）

简介统一加锁定前缀 INTRO_PREFIX（逐字不可改）。
"""
import re
import sys
import json
import time
import uuid
import hashlib
import threading
import urllib.parse

sys.path.append('..')

try:
    # 壳子内走真实 base.spider（别名 _BaseSpider，保证 class 定义分支两侧都有定义——
    # 若直接 import Spider 成功则 except 不执行、_BaseSpider 缺名 → 模块级 NameError 判死空箱）
    from base.spider import Spider as _BaseSpider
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
                print("[lwdys]", *a)
            except Exception:
                pass

    Spider = _BaseSpider


HOST = "https://www.lwdys.com"
API_BASE = HOST + "/api/mw-movie"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
SIGN_KEY = "cb808529bae6b6be45ecfab29a4889bc"
NAME = "金牌影院"
PAGE_LIMIT = 48  # 站点列表 API 实测每页 48 卡
SEARCH_LIMIT = 48  # 站点搜索 API 实测每页 48 卡
CAT_BUDGET = 15.0
HOME_WAIT = 3.0
HOME_TTL = 45.0  # 首页预热保鲜期：超过即后台刷新（网站一更新，下次进首页就换新）
WARM_TRIES = 4  # 预热失败重试次数（网络抖动自愈）
DEFAULT_PIC = "https://obs.3688baihuo.com/upload/site_logo/20260531-1/53f999f64bcc79414b096bae18ddc63f.png"

INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"

# ===================== 分类墙（站点导航 VOD 分类原序，短剧独立一级） =====================
CLASSES = [
    {"type_id": "1", "type_name": "电影"},
    {"type_id": "2", "type_name": "电视剧"},
    {"type_id": "3", "type_name": "综艺"},
    {"type_id": "4", "type_name": "动漫"},
    {"type_id": "88", "type_name": "短剧"},
]

TID_NAME = {"1": "电影", "2": "电视剧", "3": "综艺", "4": "动漫", "88": "短剧"}

# ===================== 筛选面板（filerList 元数据逐字逐序，2026-12-23 实测） =====================
# 类型行（value 用 itemValue）；电影(tid=1)站点跳过类型行 → 空
_TYPE = {
    "1": [],
    "2": [("国产剧", "14"), ("欧美剧", "15"), ("港台剧", "16"), ("日韩剧", "62"), ("其他剧", "68")],
    "3": [("国产综艺", "69"), ("港台综艺", "70"), ("日韩综艺", "72"), ("欧美综艺", "73")],
    "4": [("国产动漫", "75"), ("日韩动漫", "76"), ("欧美动漫", "77")],
    "88": [("喜剧", "100"), ("奇幻", "99"), ("惊悚", "98"), ("悬疑", "97"),
           ("古装", "96"), ("剧情", "94"), ("爱情", "95")],
}

# 剧情行（value 用 itemText）
_PLOT = {
    "1": ["喜剧", "动作", "爱情", "科幻", "悬疑", "奇幻", "恐怖", "剧情",
          "犯罪", "动画", "惊悚", "战争", "冒险", "灾难", "伦理", "其他"],
    "2": ["古装", "战争", "喜剧", "家庭", "犯罪", "动作", "奇幻", "剧情",
          "历史", "短片", "其他"],
    "3": ["真人秀", "音乐", "脱口秀"],
    "4": ["喜剧", "科幻", "热血", "冒险", "动作", "运动", "战争", "动画"],
    "88": ["逆袭", "甜宠", "虐恋", "穿越", "重生", "剧情", "科幻", "武侠",
           "爱情", "动作", "战争", "冒险", "其他"],
}

# 地区行
_AREA = {
    "1": ["中国大陆", "中国香港", "中国台湾", "美国", "日本", "韩国", "印度",
          "泰国", "英国", "法国", "其他"],
    "2": ["中国大陆", "中国香港", "中国台湾", "日本", "韩国", "美国", "泰国", "其他"],
    "3": ["中国大陆", "中国香港", "中国台湾", "日本", "韩国", "美国", "其他"],
    "4": ["中国大陆", "日本", "美国", "其他"],
    "88": [],
}

# 年份行
_YEAR = {
    "1": [str(y) for y in range(2026, 2009, -1)] + ["2009~2000"],
    "2": [str(y) for y in range(2026, 2009, -1)],
    "3": [str(y) for y in range(2026, 2019, -1)],
    "4": [str(y) for y in range(2026, 2009, -1)],
    "88": [str(y) for y in range(2026, 2019, -1)] + ["更早"],
}

# 语言行
_LANG = {
    "1": ["国语", "英语", "粤语", "韩语", "日语", "其他"],
    "2": ["国语", "英语", "粤语", "韩语", "日语", "泰语", "其他"],
    "3": ["国语", "英语", "粤语", "韩语", "日语", "其他"],
    "4": ["国语", "英语", "日语", "其他"],
    "88": [],
}

# 排序面板（站点 sort 列表原序）
_SORT_MOVIE = [("上映时间", "1"), ("人气高低", "3"), ("评分高低", "4")]
_SORT_DEFAULT = [("最近更新", "1"), ("添加时间", "2"), ("人气高低", "3"), ("评分高低", "4")]


def _build_filters():
    """组装壳子 FILTERS：每组 dict 列表 [{key,name,value:[{n,v}]}]（禁止 tuple/字符串数组）。"""
    filters = {}
    for tid in ("1", "2", "3", "4", "88"):
        rows = []
        types = _TYPE.get(tid) or []
        if types:
            rows.append({"key": "type", "name": "类型",
                         "value": [{"n": "全部", "v": ""}] +
                                  [{"n": n, "v": v} for n, v in types]})
        if _PLOT.get(tid):
            rows.append({"key": "class", "name": "剧情",
                         "value": [{"n": "全部", "v": ""}] +
                                  [{"n": x, "v": x} for x in _PLOT[tid]]})
        if _AREA.get(tid):
            rows.append({"key": "area", "name": "地区",
                         "value": [{"n": "全部", "v": ""}] +
                                  [{"n": x, "v": x} for x in _AREA[tid]]})
        if _YEAR.get(tid):
            rows.append({"key": "year", "name": "年份",
                         "value": [{"n": "全部", "v": ""}] +
                                  [{"n": x, "v": x} for x in _YEAR[tid]]})
        if _LANG.get(tid):
            rows.append({"key": "lang", "name": "语言",
                         "value": [{"n": "全部", "v": ""}] +
                                  [{"n": x, "v": x} for x in _LANG[tid]]})
        sorts = _SORT_MOVIE if tid == "1" else _SORT_DEFAULT
        rows.append({"key": "sort", "name": "排序",
                     "value": [{"n": n, "v": v} for n, v in sorts]})
        filters[tid] = rows
    return filters


FILTERS = _build_filters()

# 首页卡片墙数据块（站点首页栏目原序）
_HOME_SECTIONS = [
    "homeBroadcastPageData",  # 正在热播
    "homeNewMoviePageData",   # 最新电影
    "newestTvPageData",       # 最新电视剧
    "newestVarietyPageData",  # 最新综艺
    "newestCartoonPageData",  # 最新动漫
    "newestShortTvPageData",  # 最新短剧
]
HOME_PATH = "/anonymous/v1/home/all/list"
_PLAY_TTL = 600.0  # 播放直链缓存秒数（auth_key 约 12h，10 分钟内复用安全）

# 首页兜底快照（2026-12-23 实时抓取，仅当预热线程 + 缓存双双失手时兜底；正常每次实时刷新）
FALLBACK_CARDS = [
    (148644, '第二个信号', 'https://obs.3688baihuo.com/upload/movie/20261208/vod34607563.webp', '(7/8)', '李帝勋,金惠秀,赵震雄,安宰弘'),
    (148448, '泥面人', 'https://obs.3688baihuo.com/upload/movie/20261129/vod37154591.webp', '蓝光', '汤姆·里斯·哈里斯,娜奥米·阿基,大卫·丹席克,麦克思·明格拉,埃迪·马'),
    (148745, '梦响年代', 'https://obs.3688baihuo.com/upload/movie/20261212/vod36924132.webp', '(15/22)', '宋慧乔,孔刘,金雪炫,车胜元,李荷'),
    (148301, '斗破苍穹剧场版 双帝之战', 'https://obs.3688baihuo.com/upload/movie/20261122/vod37471473.webp', '蓝光', ''),
    (148456, '古乐风华录', 'https://obs.3688baihuo.com/upload/movie/20261129/vod35235327.webp', '(40全)', '李一桐,陈鑫海,郭俊辰,何洛洛,肖'),
    (59933, '凡人修仙传', 'https://obs.3688baihuo.com/upload/vod/20240325-1/b1a916f0df01a56f04e673801e7316e4.webp', '(205/228)', '钱文青,杨天翔,佟心竹,歪歪,谷江山'),
    (148717, '火场追凶', 'https://obs.3688baihuo.com/upload/movie/20261211/vod36779981.webp', '(17/20)', '许凯,刘奕铁,王子璇,王奕婷,杜'),
    (148298, '好搭档2', 'https://obs.3688baihuo.com/upload/movie/20261121/vod37172392.webp', '(10/16)', '张娜拉,金惠奫,朴海镇,表志勋'),
    (147933, '生化危机：爆发夜', 'https://obs.3688baihuo.com/upload/movie/20261102/vod37068446.webp', '蓝光', '奥斯汀·艾布拉姆斯,扎克·切利,卡莉·瑞斯,保罗·沃尔特·豪泽,安德莉亚·米尔特'),
    (148607, '神之珠', 'https://obs.3688baihuo.com/upload/movie/20261206/vod36833253.webp', '(6/14)', '安普贤,李星民,尹筠相,金秀贤,河允庆'),
    (147582, '杯雪一战成名', 'https://obs.3688baihuo.com/upload/movie/20261016/vod37516455.webp', '蓝光', '潘斌龙,安志杰,奚望,淳于珊珊,姜政'),
    (147271, '现在就出发 第四季', 'https://obs.3688baihuo.com/upload/movie/20261004/vod37816990.webp', '(1220期)', '沈腾,白敬亭,王安宇,贾冰,黄景'),
    (148585, '火旺', 'https://obs.3688baihuo.com/upload/movie/20261205/vod36912925.webp', '(5/18)', ''),
    (148679, '云初令', 'https://obs.3688baihuo.com/upload/movie/20261209/vod37069655.webp', '(24全)', '虞书欣,张云龙,张天阳,曾宥臻,邵'),
    (148866, '心迷宫之三重罪', 'https://obs.3688baihuo.com/upload/movie/20261218/vod37295792.webp', '蓝光', '姜武,杜光祎,顾鑫,范祎琳,王维'),
    (148844, '我们仅有一次的人生', 'https://obs.3688baihuo.com/upload/movie/20261217/vod36424371.webp', '蓝光', '宋佳,文淇,祖峰,张占义,马羚'),
]

_WARM = {"ok": False, "cards": [], "ts": 0.0, "running": False}
_LAST_HOME = {"cards": []}
_PLAY_CACHE = {}
_DEVICE_ID = str(uuid.uuid4())
_TIME_OFFSET = {"ms": 0}


# ===================== 基础清洗 =====================
def _atoi(v, default=0):
    try:
        s = re.sub(r'[^\d-]', '', str(v))
        return int(s) if s not in ('', '-') else default
    except Exception:
        return default


def _clean(s):
    try:
        s = re.sub(r'<[^>]+>', ' ', str(s or ''))
        s = (s.replace('&nbsp;', ' ').replace('&amp;', '&').replace('&quot;', '"')
             .replace('&#39;', "'").replace('&lt;', '<').replace('&gt;', '>'))
        return re.sub(r'\s+', ' ', s).strip()
    except Exception:
        return str(s or '').strip()


def _clean_content(s):
    """简介正文：逐字对齐站点 chunk_detailpage 的 P.j(vodContent) 渲染：
       去注释/DOCTYPE/script/style 块 → 去所有 HTML 标签（不插空格、<br> 不转换换行）→ 原样保留文本。"""
    try:
        s = str(s or '')
        s = re.sub(r'<!--[\s\S]*?-->', '', s)
        s = re.sub(r'<!DOCTYPE\b[^>]*>', '', s, flags=re.I)
        s = re.sub(r"""<(script|style)(?=[\s/>])(?:[^<>"']|"[^"]*"|'[^']*')*>[\s\S]*?</\1\s*>""", "", s, flags=re.I)
        s = re.sub(r"""</?[a-zA-Z][\w:-]*(?=[\s/>])(?:[^<>"']|"[^"]*"|'[^']*')*>""", "", s)
        return s.strip()
    except Exception:
        return ''


def _join_names(v):
    """主演/导演：站方逗号分隔串 → 顿号/逗号统一 ', ' 展示。"""
    try:
        s = str(v or '').strip()
        if not s:
            return ''
        parts = [x.strip() for x in re.split(r'[，,/、;；]+', s)]
        out = []
        for x in parts:
            if x and x not in out:
                out.append(x)
        return ', '.join(out)
    except Exception:
        return ''


def _quote(v):
    try:
        return urllib.parse.quote(str(v), safe='')
    except Exception:
        return str(v)


def _ep_name(tid1, raw):
    """选集按钮文案 = 站点播放列表组件逐字原样渲染 e.name（电影=蓝光；剧集=1/2/3…；不改成「第 N 集」）。"""
    nm = str(raw if raw is not None else '').strip()
    return nm or "正片"


def _card_from_item(it):
    """站点列表/搜索/首页 统一 item → TVBox 卡片。"""
    vid = str(it.get("vodId") or "").strip()
    name = _clean(it.get("vodName"))
    if len(name) > 90:
        name = name[:90]
    pic = _clean(it.get("vodPic")) or _clean(it.get("vodPicSlide")) or DEFAULT_PIC
    remarks = (_clean(it.get("vodRemarks")) or _clean(it.get("vodVersion"))
               or _clean(it.get("vodDuration")))
    # 站点卡片「主演：A/B/C」用斜杠分隔，逐字对齐
    actor_parts = [x.strip() for x in str(it.get("vodActor") or "").split(",") if x.strip()]
    sub = "/".join(actor_parts)
    return {
        "vod_id": "/detail/" + vid,
        "vod_name": name,
        "vod_pic": pic,
        "vod_remarks": remarks,
        "vod_subtitle": sub,
    }


# ===================== 签名 API（md5+sha1, 时间偏移校准, 抖动重试） =====================
def _now_ms():
    try:
        return int(time.time() * 1000) + int(_TIME_OFFSET.get("ms", 0))
    except Exception:
        return int(time.time() * 1000)


def _sync_offset(resp):
    """用响应 Date 头校准本地时钟偏移（站点校验 t，过早返回 122008）。"""
    try:
        from email.utils import parsedate_to_datetime
        hd = getattr(resp, "headers", None)
        dv = ""
        try:
            dv = hd.get("Date") or hd.get("date") or ""
        except Exception:
            dv = ""
        if dv:
            srv = int(parsedate_to_datetime(dv).timestamp() * 1000)
            _TIME_OFFSET["ms"] = srv - int(time.time() * 1000)
    except Exception:
        pass


def _sign_headers(params, tms):
    try:
        keys = sorted(params.keys())
        q = "&".join("%s=%s" % (k, params[k]) for k in keys)
        g = q + "&key=" + SIGN_KEY + "&t=" + str(tms)
        m5 = hashlib.md5(g.encode("utf-8")).hexdigest()
        sign = hashlib.sha1(m5.encode("utf-8")).hexdigest()
    except Exception:
        sign = ""
    return {
        "User-Agent": UA,
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "zh-CN,zh;q=0.9",
        "client-type": "1",
        "sign": sign,
        "t": str(tms),
        "deviceId": _DEVICE_ID,
        "authorization": "",
        "Content-Type": "application/json",
        "Referer": HOST + "/",
        "Origin": HOST,
    }


def _http_get_rq(url, headers=None, timeout=15):
    """独立 requests 栈（懒加载，供后台预热线程使用），绝不碰 self.fetch。"""
    import requests as _rq
    try:
        import urllib3 as _u3
        _u3.disable_warnings()
    except Exception:
        pass
    return _rq.get(url, headers=headers, timeout=timeout, verify=False)


def _api_call(fetcher, path, params, timeout=None, retries=3):
    """签名 GET：
       clean = {k: str(v) 非空}；q 按 key 字典序；g=q&key=SIGNKEY&t=毫秒；sign=sha1(md5hex(g))
       code=122008（时间参数异常）→ Date 头校准偏移后立即重试；网络异常/非 200 → 退避重试。"""
    if timeout is None:
        timeout = CAT_BUDGET
    clean = {}
    try:
        for k, v in (params or {}).items():
            if v is None:
                continue
            sv = str(v)
            if sv == "":
                continue
            clean[k] = sv
    except Exception:
        clean = {}
    url = API_BASE + path
    if clean:
        url = url + "?" + urllib.parse.urlencode(clean)
    tries = max(1, int(retries))
    fails = 0
    hard = 0
    resynced = 0
    while fails < tries and hard < tries + 3:
        hard += 1
        try:
            tms = _now_ms()
            headers = _sign_headers(clean, tms)
            r = fetcher(url, headers=headers, timeout=timeout)
            sc = getattr(r, "status_code", 0)
            if sc != 200:
                fails += 1
                time.sleep(0.6 + 0.5 * fails)
                continue
            txt = getattr(r, "text", "") or ""
            try:
                j = json.loads(txt)
            except Exception:
                fails += 1
                time.sleep(0.4)
                continue
            if not isinstance(j, dict):
                return None
            code = j.get("code")
            if code == 200 or code == "200":
                return j
            if code == 122008 or code == "122008":
                if resynced < 2:
                    resynced += 1
                    _sync_offset(r)
                    time.sleep(0.15)
                    continue
                fails += 1
                time.sleep(0.3)
                continue
            if code == 122012 or code == "122012":
                fails += 1
                time.sleep(0.3)
                continue
            # 其他业务错误码：不重试
            return None
        except Exception:
            fails += 1
            time.sleep(0.8 + 0.5 * fails)
    return None


# ===================== Next.js RSC 载荷解析（SSR 兜底通道） =====================
_RE_FLIGHT = re.compile(r'self\.__next_f\.push\((\[.*?\])\)</script>', re.S)


def _flight_text(html):
    try:
        out = []
        for m in _RE_FLIGHT.finditer(html or ""):
            try:
                arr = json.loads(m.group(1))
            except Exception:
                continue
            if isinstance(arr, list) and len(arr) >= 2 and isinstance(arr[1], str):
                out.append(arr[1])
        return "".join(out)
    except Exception:
        return ""


def _extract_json_after(text, key, start=0):
    """在 flight 文本里找 "key": 后紧跟的 JSON 对象（大括号配平），返回 (obj, end)。"""
    try:
        idx = text.find('"%s":' % key, start)
        if idx < 0:
            return None, -1
        j = text.find('{', idx)
        if j < 0:
            return None, -1
        depth = 0
        in_s = False
        esc = False
        for k in range(j, len(text)):
            c = text[k]
            if in_s:
                if esc:
                    esc = False
                elif c == '\\':
                    esc = True
                elif c == '"':
                    in_s = False
                continue
            if c == '"':
                in_s = True
            elif c == '{':
                depth += 1
            elif c == '}':
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(text[j:k + 1]), k + 1
                    except Exception:
                        return None, -1
        return None, -1
    except Exception:
        return None, -1


def _ssr_data(html, key):
    """取 flight 里 "key" 对应响应的 data 块。"""
    try:
        obj, _ = _extract_json_after(_flight_text(html), key)
        if isinstance(obj, dict):
            d = obj.get("data")
            if isinstance(d, dict):
                return d
            if "list" in obj or "totalCount" in obj:
                return obj
        return {}
    except Exception:
        return {}


def _parse_ssr_video_list(html):
    return _ssr_data(html, "videoList")


def _parse_ssr_search(html):
    try:
        ft = _flight_text(html)
        obj, _ = _extract_json_after(ft, "result")
        if isinstance(obj, dict) and ("list" in obj or "totalCount" in obj):
            return obj
        obj, _ = _extract_json_after(ft, "data")
        if isinstance(obj, dict):
            r = obj.get("result")
            if isinstance(r, dict):
                return r
        return {}
    except Exception:
        return {}


def _parse_ssr_detail(html):
    try:
        ft = _flight_text(html)
        pos = 0
        for _ in range(10):
            obj, end = _extract_json_after(ft, "data", pos)
            if not isinstance(obj, dict) or end < 0:
                break
            pos = end
            if "vodId" in obj:
                return obj
            d = obj.get("data")
            if isinstance(d, dict) and "vodId" in d:
                return d
        return {}
    except Exception:
        return {}


class Spider(_BaseSpider):
    def getName(self):
        return NAME

    # ---------- 生命周期 ----------
    def init(self, extend=""):
        try:
            self._kick_warm()
        except Exception:
            pass

    def destroy(self):
        try:
            _PLAY_CACHE.clear()
        except Exception:
            pass

    def close(self):
        self.destroy()

    def localProxy(self, param):
        return [200, "image/jpeg", b"", ""]

    def isVideoFormat(self, url):
        try:
            u = (url or "").lower()
            return (".m3u8" in u or ".mp4" in u or ".flv" in u)
        except Exception:
            return False

    def manualVideoCheck(self):
        return False

    def log(self, *a, **kw):
        try:
            print("[lwdys]", *a)
        except Exception:
            pass

    # ---------- 网络层 ----------
    def _api(self, path, params, timeout=None, retries=3):
        try:
            return _api_call(self.fetch, path, params, timeout=timeout, retries=retries)
        except Exception:
            return None

    def _get_html(self, path, referer=None, tries=2, timeout=None):
        """SSR 兜底通道：200+非空才算命中；403/429/503 冷却退避重试。"""
        if timeout is None:
            timeout = CAT_BUDGET
        url = path if str(path).startswith("http") else (HOST + path)
        hh = {
            "User-Agent": UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9",
            "Referer": referer or (HOST + "/"),
        }
        for i in range(max(1, tries)):
            try:
                r = self.fetch(url, headers=hh, timeout=timeout)
                sc = getattr(r, "status_code", 0)
                if sc == 200:
                    try:
                        r.encoding = 'utf-8'
                    except Exception:
                        pass
                    html = getattr(r, "text", "") or ""
                    if html.strip():
                        return html
                    time.sleep(0.5)
                elif sc in (403, 429, 503):
                    time.sleep(1.2 + 1.0 * i)
                else:
                    time.sleep(0.6)
            except Exception:
                time.sleep(0.8 + 0.6 * i)
        return ""

    # ---------- 首屏零网络链（陷阱138/139） ----------
    def _kick_warm(self):
        """启动一次后台预热（同一时刻只跑一个；已 ok 也可再来刷新）。"""
        try:
            if _WARM.get("running"):
                return
            _WARM["running"] = True
            t = threading.Thread(target=self._warm_worker, daemon=True)
            t.start()
        except Exception:
            _WARM["running"] = False

    def _warm_worker(self):
        """后台线程：独立 requests 栈拿首页聚合 API，构建首页卡片墙（实时，绝无硬编码数量）。"""
        try:
            for i in range(max(1, WARM_TRIES)):
                cards = []
                try:
                    j = _api_call(_http_get_rq, HOME_PATH,
                                  {"pageNum": "1", "clientType": "1"},
                                  timeout=10.0, retries=1)
                    cards = self._build_home_cards(j)
                except Exception:
                    cards = []
                if cards:
                    _WARM["ok"] = True
                    _WARM["cards"] = cards
                    _WARM["ts"] = time.time()
                    _LAST_HOME["cards"] = cards
                    break
                time.sleep(1.0 + 0.8 * i)
        except Exception:
            pass
        finally:
            _WARM["running"] = False

    def _build_home_cards(self, j):
        try:
            if not isinstance(j, dict):
                return []
            d = j.get("data")
            if not isinstance(d, dict):
                return []
            cards = []
            seen = set()
            for sec in _HOME_SECTIONS:
                blk = d.get(sec)
                if not isinstance(blk, dict):
                    continue
                for it in (blk.get("list") or []):
                    if not isinstance(it, dict):
                        continue
                    vid = str(it.get("vodId") or "").strip()
                    if not vid or vid in seen:
                        continue
                    seen.add(vid)
                    cards.append(_card_from_item(it))
            return cards
        except Exception:
            return []

    def homeContent(self, filter=False):
        try:
            self._kick_warm()
        except Exception:
            pass
        try:
            return {"class": [dict(c) for c in CLASSES],
                    "filters": json.loads(json.dumps(FILTERS))}
        except Exception:
            try:
                return {"class": CLASSES, "filters": FILTERS}
            except Exception:
                return {"class": [], "filters": {}}

    def homeVideoContent(self):
        try:
            if _WARM["ok"] and _WARM["cards"]:
                # 保鲜期外：后台异步刷新（绝不阻塞），本次先回现有实时卡
                try:
                    if time.time() - _WARM.get("ts", 0.0) > HOME_TTL:
                        self._kick_warm()
                except Exception:
                    pass
                return {"list": _WARM["cards"]}
            if _LAST_HOME.get("cards"):
                self._kick_warm()
                return {"list": _LAST_HOME["cards"]}
            # 首屏短等（只等预热线程，绝不在主线程同步联网）
            try:
                deadline = time.time() + HOME_WAIT
                while time.time() < deadline:
                    if _WARM["ok"] and _WARM["cards"]:
                        return {"list": _WARM["cards"]}
                    time.sleep(0.1)
            except Exception:
                pass
            if _LAST_HOME.get("cards"):
                return {"list": _LAST_HOME["cards"]}
            # 预热还没成（网络抖动）：再后台补一次，本次先回兜底快照
            self._kick_warm()
            cards = []
            for vid, name, pic, remarks, sub in FALLBACK_CARDS:
                cards.append({"vod_id": "/detail/%s" % vid, "vod_name": name,
                              "vod_pic": pic, "vod_remarks": remarks,
                              "vod_subtitle": sub})
            return {"list": cards}
        except Exception:
            return {"list": []}

    # ---------- 筛选入参规整 ----------
    def _norm_ext(self, extend):
        ext = extend
        if isinstance(extend, str):
            try:
                ext = json.loads(extend or "{}")
            except Exception:
                ext = {}
        if not isinstance(ext, dict):
            ext = {}
        out = {}
        try:
            for k, v in ext.items():
                if v is None:
                    continue
                s = str(v).strip()
                if s == "" or s.lower() == "all" or s == "全部":
                    continue
                out[str(k)] = s
        except Exception:
            out = {}
        return out

    # ---------- 分类列表 ----------
    def categoryContent(self, tid, pg, filter, extend):
        tid = str(tid or "").strip()
        try:
            page = max(1, _atoi(pg, 1))
            ext = self._norm_ext(extend)
            params = {"type1": tid}
            if ext.get("type"):
                params["type"] = ext["type"]
            if ext.get("class"):
                params["v_class"] = ext["class"]
            if ext.get("area"):
                params["area"] = ext["area"]
            if ext.get("year"):
                params["year"] = ext["year"]
            if ext.get("lang"):
                params["lang"] = ext["lang"]
            sort = ext.get("sort") or "1"
            params["sort"] = sort
            params["sortBy"] = "1"
            params["pageNum"] = str(page)
            params["pageSize"] = str(PAGE_LIMIT)

            j = self._api("/anonymous/video/list", params, timeout=CAT_BUDGET, retries=3)
            d = {}
            if isinstance(j, dict):
                dd = j.get("data")
                if isinstance(dd, dict):
                    d = dd
            if isinstance(d, dict) and d.get("list") is not None:
                items = d.get("list") or []
                cards = []
                for it in items:
                    if isinstance(it, dict) and it.get("vodId") not in (None, ""):
                        cards.append(_card_from_item(it))
                total = _atoi(d.get("totalCount"), len(cards))
                if total <= 0:
                    total = len(cards)
                pc = _atoi(d.get("totalPage"), 0)
                if pc <= 0:
                    pc = max(1, (total + PAGE_LIMIT - 1) // PAGE_LIMIT)
                self.log("cat tid=%s p=%d sort=%s -> %d/%d total=%s" % (
                    tid, page, sort, len(cards), pc, total))
                return {"list": cards, "page": page, "pagecount": max(1, pc),
                        "limit": PAGE_LIMIT, "total": total}

            # ---- 兜底：站点 SSR 目录页 /vod/show/id/<tid>/... RSC 载荷 ----
            return self._category_ssr(tid, page, params)
        except Exception as e:
            try:
                self.log("category ERR", e)
            except Exception:
                pass
            return {"list": [], "page": 1, "pagecount": 1,
                    "limit": PAGE_LIMIT, "total": 0}

    def _category_ssr(self, tid, page, params):
        """站点筛选 URL 原样拼装: /vod/show/id/<tid>[/type/<v>][/class/<v>][/area/<v>][/year/<v>][/lang/<v>][/page/<N>]"""
        try:
            parts = ["/vod/show/id", tid]
            for k in ("type", "v_class", "area", "year", "lang"):
                v = params.get(k)
                if v:
                    parts += ["class" if k == "v_class" else k, _quote(v)]
            if page > 1:
                parts += ["page", str(page)]
            path = "/".join(parts)
            html = self._get_html(path, referer=HOST + "/vod/show/id/" + tid)
            d = _parse_ssr_video_list(html)
            items = d.get("list") or []
            cards = []
            for it in items:
                if isinstance(it, dict) and it.get("vodId") not in (None, ""):
                    cards.append(_card_from_item(it))
            total = _atoi(d.get("totalCount"), len(cards))
            if total <= 0:
                total = len(cards)
            pc = _atoi(d.get("totalPage"), 0)
            if pc <= 0:
                pc = max(1, (total + PAGE_LIMIT - 1) // PAGE_LIMIT)
            self.log("cat-ssr tid=%s p=%d -> %d/%d total=%s" % (tid, page, len(cards), pc, total))
            return {"list": cards, "page": page, "pagecount": max(1, pc),
                    "limit": PAGE_LIMIT, "total": total}
        except Exception:
            return {"list": [], "page": page, "pagecount": 1,
                    "limit": PAGE_LIMIT, "total": 0}

    # ---------- 搜索 ----------
    def searchContent(self, key, quick, pg="1"):
        return self._search_impl(key, pg)

    def searchContentPage(self, key, quick, pg="1"):
        return self._search_impl(key, pg)

    def _search_impl(self, key, pg):
        try:
            kw = (key or "").strip()
            if not kw:
                return {"list": [], "page": 1, "pagecount": 1,
                        "limit": SEARCH_LIMIT, "total": 0}
            page = max(1, _atoi(pg, 1))
            j = self._api("/anonymous/video/searchByWord",
                          {"keyword": kw, "pageNum": str(page), "pageSize": str(SEARCH_LIMIT)},
                          timeout=CAT_BUDGET, retries=3)
            d = {}
            if isinstance(j, dict):
                dd = j.get("data")
                if isinstance(dd, dict):
                    rr = dd.get("result")
                    if isinstance(rr, dict):
                        d = rr
            if isinstance(d, dict) and d.get("list") is not None:
                cards = []
                for it in (d.get("list") or []):
                    if isinstance(it, dict) and it.get("vodId") not in (None, ""):
                        cards.append(_card_from_item(it))
                total = _atoi(d.get("totalCount"), len(cards))
                if total < 0:
                    total = 0
                pc = _atoi(d.get("totalPage"), 0)
                if pc <= 0:
                    pc = max(1, (total + SEARCH_LIMIT - 1) // SEARCH_LIMIT)
                if page > pc:
                    page = pc
                self.log("search key=%s p=%d -> %d/%d total=%s" % (kw, page, len(cards), pc, total))
                return {"list": cards, "page": page, "pagecount": max(1, pc),
                        "limit": SEARCH_LIMIT, "total": total}

            # ---- 兜底：SSR 搜索页 /vod/search/<kw> RSC 载荷 ----
            html = self._get_html("/vod/search/" + _quote(kw))
            d = _parse_ssr_search(html)
            cards = []
            for it in (d.get("list") or []):
                if isinstance(it, dict) and it.get("vodId") not in (None, ""):
                    cards.append(_card_from_item(it))
            total = _atoi(d.get("totalCount"), len(cards))
            pc = _atoi(d.get("totalPage"), 0)
            if pc <= 0:
                pc = max(1, (total + SEARCH_LIMIT - 1) // SEARCH_LIMIT)
            if page > pc:
                page = pc
            self.log("search-ssr key=%s p=%d -> %d/%d total=%s" % (
                kw, page, len(cards), pc, total))
            return {"list": cards, "page": page, "pagecount": max(1, pc),
                    "limit": SEARCH_LIMIT, "total": total}
        except Exception as e:
            try:
                self.log("search ERR", e)
            except Exception:
                pass
            return {"list": [], "page": 1, "pagecount": 1,
                    "limit": SEARCH_LIMIT, "total": 0}

    # ---------- 详情 ----------
    def detailContent(self, ids):
        try:
            raw = str(ids[0] if isinstance(ids, list) and ids else ids)
            raw = raw.replace(HOST, "").strip()
            m = re.search(r'/detail/(\d+)', raw) or re.search(r'/vod/play/(\d+)', raw)
            if m:
                vid = m.group(1)
            else:
                vid = re.sub(r'\D', '', raw)
            if not vid:
                return {"list": []}

            d = {}
            j = self._api("/anonymous/video/detail", {"id": vid},
                          timeout=CAT_BUDGET, retries=3)
            if isinstance(j, dict):
                dd = j.get("data")
                if isinstance(dd, dict):
                    d = dd
            if not d or not d.get("vodId"):
                html = self._get_html("/detail/%s" % vid)
                d = _parse_ssr_detail(html)
            if not d or not d.get("vodId"):
                return {"list": []}

            v = self._build_detail(d, vid)
            return {"list": [v]}
        except Exception as e:
            try:
                self.log("detail ERR", e)
            except Exception:
                pass
            return {"list": []}

    def _build_detail(self, d, vid):
        tid1 = str(d.get("typeId1") or "").strip()
        name = _clean(d.get("vodName")) or str(vid)
        pic = _clean(d.get("vodPic")) or _clean(d.get("vodPicSlide")) or DEFAULT_PIC

        # 简介：站点详情页 chunk_detailpage 的 P.j(vodContent) 去标签原文 + 锁定前缀（一字不改）
        # 站点 vodContent 为空时「简介：」后空白（不是「暂无简介」），按契约空简介只返回前缀
        intro = _clean_content(d.get("vodContent"))
        content = INTRO_PREFIX + intro

        actor = _join_names(d.get("vodActor"))
        director = _join_names(d.get("vodDirector"))

        score = ""
        try:
            sc = d.get("vodScore")
            if sc in (None, "", 0, "0", 0.0):
                sc = d.get("vodDoubanScore")
            fsc = float(sc)
            if fsc > 0:
                score = str(sc).strip()
        except Exception:
            score = ""

        # 备注：站点 vodRemarks → 片长 → 版本（沙丘这类电影 remarks 空，站点详情显 片长）
        remarks = (_clean(d.get("vodRemarks")) or _clean(d.get("vodDuration"))
                   or _clean(d.get("vodVersion")))
        # 副标题(别名)：站点 chunk_detailpage 把 vodSub.split(",") 逐项渲染，项间空白间隔；无则显示「未知」
        sub_parts = []
        for x in str(d.get("vodSub") or "").split(","):
            x = _clean(x)
            if x and x not in sub_parts:
                sub_parts.append(x)
        vod_sub = " ".join(sub_parts) if sub_parts else "未知"
        vod_class = _clean(d.get("vodClass")) or _clean(d.get("typeName"))
        type_name = _clean(d.get("typeName"))
        year = _clean(d.get("vodYear"))
        if not year:
            pd = _clean(d.get("vodPubdate"))
            year = pd[:4] if pd[:4].isdigit() else ""
        area = _clean(d.get("vodArea"))
        lang = _clean(d.get("vodLang"))

        # 剧集：站点播放列表组件按 API episodeList 原序 map 渲染（不重排、不改名）
        eps = []
        for e in (d.get("episodeList") or []):
            if not isinstance(e, dict):
                continue
            nid = e.get("nid")
            if nid in (None, "", 0):
                continue
            eps.append({"nid": str(nid), "name": _clean(e.get("name"))})

        play_from, play_url = "", ""
        if eps:
            # 站点详情/播放页播放列表只有一条线路「金牌影院播放器」，链接 /vod/play/<vid>/sid/<nid>
            segs = []
            for e in eps:
                segs.append("%s$/vod/play/%s/sid/%s" % (
                    _ep_name(tid1, e["name"]), vid, e["nid"]))
            play_from = "金牌影院播放器"
            play_url = "#".join(segs)

        res = {
            "vod_id": "/detail/" + str(vid),
            "vod_name": name,
            "vod_pic": pic,
            "vod_content": content,
            "vod_actor": actor,
            "vod_director": director,
            "vod_score": score,
            "vod_remarks": remarks,
            "vod_class": vod_class,
            "vod_year": year,
            "vod_area": area,
            "vod_lang": lang,
            "vod_subtitle": vod_sub,
            "vod_type": TID_NAME.get(tid1, ""),
            "type_name": TID_NAME.get(tid1, "") or type_name,
            "vod_play_from": play_from,
            "vod_play_url": play_url,
        }
        try:
            self.log("detail %s %s -> lines=%d eps=%s" % (
                vid, name, len(play_from.split("$$$")) if play_from else 0,
                [len(x.split("#")) for x in play_url.split("$$$")] if play_url else []))
        except Exception:
            pass
        return res

    # ---------- 播放 ----------
    def _episode_urls(self, vid, nid):
        """GET /anonymous/v2/video/episode/url?clientType=1&id=&nid= → list[{resolution,resolutionName,url,flag,needLogin}]"""
        try:
            key = "%s_%s" % (vid, nid)
            now = time.time()
            c = _PLAY_CACHE.get(key)
            if isinstance(c, (list, tuple)) and len(c) == 2 and now - c[0] < _PLAY_TTL and c[1]:
                return c[1]
            j = self._api("/anonymous/v2/video/episode/url",
                          {"clientType": "1", "id": str(vid), "nid": str(nid)},
                          timeout=12.0, retries=3)
            lst = []
            if isinstance(j, dict):
                dd = j.get("data")
                if isinstance(dd, dict):
                    lst = dd.get("list") or []
            lst = [x for x in (lst or []) if isinstance(x, dict) and x.get("url")]
            if lst:
                try:
                    if len(_PLAY_CACHE) > 300:
                        _PLAY_CACHE.clear()
                    _PLAY_CACHE[key] = (now, lst)
                except Exception:
                    pass
            return lst
        except Exception:
            return []

    def playerContent(self, flag, id, vipFlags=None):
        header = {"User-Agent": UA, "Referer": HOST + "/"}
        try:
            raw = str(id or "").strip()
            if raw.startswith("http"):
                return {"parse": 0, "playUrl": "", "url": raw, "header": header, "danmaku": ""}
            # 站点选集路由：/vod/play/<vid>/sid/<nid>（详情页播放列表）或 /vod/play/<vid>/1/<nid>（数字选集）
            # 兼容旧版显式清晰度 4 段 /vod/play/<vid>/1/<nid>/<resolution>
            m = re.search(r'/vod/play/(\d+)/(?:sid|\d+)/(\d+)(?:/([^/?#]+))?', raw)
            if not m:
                return {"parse": 1, "playUrl": "", "url": HOST + "/", "header": header, "danmaku": ""}
            vid, nid, res = m.group(1), m.group(2), (m.group(3) or "")

            lst = self._episode_urls(vid, nid)
            if not lst:
                try:
                    _PLAY_CACHE.pop("%s_%s" % (vid, nid), None)
                except Exception:
                    pass
                lst = self._episode_urls(vid, nid)

            pick = None
            if res:
                for it in lst:
                    if str(it.get("resolution") or "").strip() == res:
                        pick = it
                        break
            if pick is None and lst:
                # V1.2 画质优先：站点播放器清晰度菜单三档原序 [1080蓝光,720高清,480标清]，
                # 三档匿名直链实测均 200 可播 → 默认取 resolution 数值最高档（1080 蓝光）；
                # 若最高档缺 url 则自动落到下一档，全部缺失才回落首项
                best, best_val = None, -1
                for it in lst:
                    if not str(it.get("url") or "").strip():
                        continue
                    try:
                        rv = int(re.sub(r"\D", "", str(it.get("resolution") or "")) or 0)
                    except Exception:
                        rv = 0
                    if rv > best_val:
                        best, best_val = it, rv
                pick = best or lst[0]

            url = str((pick or {}).get("url") or "").strip()
            if url:
                url = url.replace("\\u0026", "&").replace("&amp;", "&")
                try:
                    self.log("play vid=%s nid=%s res=%s -> %s" % (
                        vid, nid, (pick or {}).get("resolution"), url[:90]))
                except Exception:
                    pass
                return {"parse": 0, "playUrl": "", "url": url, "header": header, "danmaku": ""}

            # 兜底：回落站点播放页（H5 自行解析）
            return {"parse": 1, "playUrl": "",
                    "url": "%s/vod/play/%s/sid/%s" % (HOST, vid, nid),
                    "header": header, "danmaku": ""}
        except Exception as e:
            try:
                self.log("playerContent ERR", e)
            except Exception:
                pass
            return {"parse": 1, "playUrl": "", "url": "", "header": header, "danmaku": ""}
