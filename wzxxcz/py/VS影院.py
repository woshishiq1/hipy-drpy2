# coding=utf-8
"""
脚本文件: spider_vssdy.py
VS影院 www.vssdy.com | TVBox Python 爬虫

站点结构:
  - 首页:    /                                      栏目: 电视剧/电影/综艺/动漫 热播 + 各热播榜（共 48 卡，原序去重）
  - 目录:    /catalog/<PinDao>-<DiQu>-<NianDai>-<LeiXing>---<sort>-<pageidx>-<size>.html
             10 段槽位: 0=频道 1=地区 2=年代 3=类型 4~6 空 7=排序(0 按时间 / 1 按人气) 8=页索引 9=size
             翻页: ?order=<sort>&page=<0 基页索引>&size=28（实测每页 28 卡；页脚「尾页」锚给出真实总页数）
  - 频道:    电影 / 电视剧 / 动漫 / 综艺 / 体育赛事 / 短剧（短剧独立一级分类，不并入电视剧；站方「其他」频道为空分类，按用户定不展示）
  - 筛选:    labs_s.js 静态共享 地区 30 项 / 年代 2026~2000+其他 / 类型 36 项 + 排序两键（按时间 / 按人气），逐字照抄
  - 详情:    /resource/<id>.html                    h1.title 片名；p.data 类型(频道+剧情标签)/地区/年份/主演/导演/更新；
             封面 data-original；剧情介绍在 #desc 内 div.col-pd（可能为空或“暂无简介”）
  - 线路:    tab 的 data-target=".ff-playurl-tab-N" 与 ul.stui-content__playlist.ff-playurl-tab-N 同号配对，
             选集 a[href="/play/<vid>-<pid>-<epid>.html"]，N-1 即 pid
  - 播放:    /play/<vid>-<pid>-<epid>.html 页内 getPlay('cciframe','gpyj')（dypck.js jsjiami v7）
             → GET /gpyj?vid=&pid=&epid=&t=<unix秒>&k=<k>（带 UA / Referer=播放页 / X-Requested-With）
             k = t*(t%16) + t*(t%32) + t*(t%64) + 0x3020d + 0x5fb   （8 组样本 + 5 组随机全 MATCH）
             响应为 hex 串，n=字节数：v=int(hex,16); ch=chr((v-0x367-(n-1-i))%256); 逐字节逆序拼回
             → "/dydysf/player/dpx2/?...&url=<urlencoded m3u8>" → 取 url= 解码即真 m3u8 直链
             master 多码率（#EXT-X-STREAM-INF）取首条子流并转绝对地址
  - 搜索:    GET /search?searchword=<kw>&page=<0 基页索引>&size=24
             只认 ul.stui-vodlist__media 结果包裹（防侧栏排行榜假卡）；总数/页码页头“共有“N”部影片，当前第“M”页”
  - 限速:    /catalog 路由带 IP 限速，过快返回 403 "ip limit, Access speed is too fast."
             → 全站请求统一节流（NET_GAP）+ 403 冷却退避重试；封禁期内回落本地缓存/实测快照，绝不死循环

架构（照盖章陷阱138/139/144/145/146/147 范式）:
  - init/homeContent/homeVideoContent 零网络毫秒级返回（真机首屏同步联网必被壳子判空）；
    首屏三级本地链：后台预热 _WARM → 末次成功缓存 _LAST_HOME → 硬编码 FALLBACK_CARDS
  - 后台线程自带独立 requests 栈（懒加载），绝不碰 self.fetch（真机子线程 fetch 非线程安全）
  - 分类页数实时解析（尾页锚）+ 三层保险：解析成功回灌 _PC 组合缓存；失手走 缓存→实测快照 _PC0→主分类页数；
    后台 _pc_worker 冷却自愈，绝不 1 页
  - 总数 total：末页实卡精算（(pages-1)*28 + 末页卡数）缓存 _TOTAL；未知时后台 _total_worker 精算，先回满页估值

简介统一加锁定前缀 INTRO_PREFIX（逐字不可改）。
"""
import re
import sys
import json
import time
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
                print("[vssdy]", *a)
            except Exception:
                pass

    Spider = _BaseSpider


HOST = "https://www.vssdy.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
PAGE_LIMIT = 28  # 站点 /catalog 目录实测每页 28 卡（?size=28）
SEARCH_LIMIT = 24  # 站点 /search 实测每页 24 卡
CAT_BUDGET = 12.0
HOME_WAIT = 3.0
HOME_TTL = 45.0  # 首页预热保鲜期：超过即后台刷新（网站一更新，下次进首页就换新）
WARM_TRIES = 4   # 预热失败重试次数（首页 50x/503 抖动时自愈）
NET_GAP = 2.0  # 站内两次请求最小间隔（秒）：/catalog IP 限速保护（实测 2s 间隔连发 25 次不封）
DEFAULT_PIC = HOST + "/dydysf/yj_pic/img/load.jpg"

INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"

# ===================== 分类墙（labs_s.js PinDao 原序，短剧为一级分类） =====================
CLASSES = [
    {"type_id": "电影", "type_name": "电影"},
    {"type_id": "电视剧", "type_name": "电视剧"},
    {"type_id": "动漫", "type_name": "动漫"},
    {"type_id": "综艺", "type_name": "综艺"},
    {"type_id": "体育赛事", "type_name": "体育赛事"},
    {"type_id": "短剧", "type_name": "短剧"},
]

# ===================== 筛选面板（labs_s.js 原文逐字提取，站方原序） =====================
_DIQU = ["中国大陆", "台湾", "香港", "日本", "韩国", "美国", "泰国", "英国", "法国",
         "印度", "荷兰", "巴西", "丹麦", "波兰", "瑞典", "挪威", "芬兰", "新加坡",
         "加拿大", "俄罗斯", "西班牙", "意大利", "土耳其", "墨西哥", "爱尔兰",
         "比利时", "澳大利亚", "马来西亚", "其他"]

_NIANDAI = [str(y) for y in range(2026, 1999, -1)] + ["其他"]

_LEIXING = ["喜剧", "爱情", "家庭", "热血", "运动", "冒险", "动作", "奇幻", "科幻",
            "悬疑", "恐怖", "惊悚", "灾难", "犯罪", "伦理", "战争", "剧情", "音乐",
            "歌舞", "古装", "武侠", "历史", "传记", "亲子", "访谈", "戏曲", "同性",
            "西部", "真人秀", "脱口秀", "纪录片", "动画", "其他"]

_SORTS = [("0", "按时间"), ("1", "按人气")]

FILTERS = {}
for _c in CLASSES:
    FILTERS[_c["type_id"]] = [
        {"key": "diq", "name": "地区",
         "value": [{"n": "全部", "v": ""}] + [{"n": x, "v": x} for x in _DIQU]},
        {"key": "nian", "name": "年代",
         "value": [{"n": "全部", "v": ""}] + [{"n": x, "v": x} for x in _NIANDAI]},
        {"key": "lei", "name": "类型",
         "value": [{"n": "全部", "v": ""}] + [{"n": x, "v": x} for x in _LEIXING]},
        {"key": "sort", "name": "排序",
         "value": [{"n": n, "v": v} for v, n in _SORTS]},
    ]

# 实测快照（2026-12-23 实时总页数，仅解析失手兜底用；正常走页面「尾页」锚实时解析）
SITE_STATS = {"电影": 3201, "电视剧": 1422, "动漫": 800, "综艺": 437,
              "体育赛事": 152, "短剧": 2910, "其他": 0}
_PC0 = {
    "电影|": 3201, "电视剧|": 1422, "动漫|": 800, "综艺|": 437,
    "体育赛事|": 152, "短剧|": 2910,
    "电影|lei=喜剧": 590,
}

# 首页硬编码终极兜底（2026-12-23 首页真实卡片原序，网络全灭+缓存全清也绝不空）
FALLBACK_CARDS = [
    ["/resource/23128095.html", "火场追凶", "https://img.vssdy.com/pic/7cefe35517ac1c923ea62f3751edd4ac.webp", "第20集已完结", "邢键钧,许凯,刘奕铁"],
    ["/resource/21997785.html", "时空爱戒", "https://img.vssdy.com/pic/c6f1d8aa2820fc6e2024d002d1aa9d06.webp", "第24集完结", "未知,瓦拉妮·塔瓦翁,卡丽塔·桑萨欧帕"],
    ["/resource/21845310.html", "花朵盛开", "https://img.vssdy.com/pic/47fc1360c7ef594f269debd07b1e7a12.webp", "更新至63集", "盆子原诚,石桥静河,渡部笃郎"],
    ["/resource/13653365.html", "宝岛西米乐", "https://img.vssdy.com/pic/4023d0109ba22afcf08106a757d315d2.webp", "更新至400集", "洪于茹,尹昭德,何宜珊"],
    ["/resource/23550655.html", "隐瞒之事2026", "https://img.vssdy.com/pic/fbef44f01cdf255d16ce842871ff1e02.webp", "更新至第12集", "连奕琦,陈晓,杨子姗"],
    ["/resource/23668170.html", "她的引力", "https://img.vssdy.com/pic/f159f0a9afbb3dabcfc9d96d177b3f60.webp", "第8集", "李恒建,戚砚笛,樊治欣"],
    ["/resource/23128000.html", "北派笔记第二季", "https://img.vssdy.com/pic/ce16fb7e05df73c5c7d555dc5d3a4c82.webp", "第26集", "杨念,内详"],
    ["/resource/23721085.html", "大小姐请出马", "https://img.vssdy.com/pic/5f279cc82d4cf81245936da498012080.webp", "第16集已完结", "范静祎"],
    ["/resource/23014950.html", "我拿什么奉献给你", "https://img.vssdy.com/pic/b8322f12b81ff1a67ebeb855c1994826.webp", "更新至第48集", "习辛,于晓光,戴娇倩"],
    ["/resource/23668740.html", "晋公的君团", "https://img.vssdy.com/pic/ce396c2d538c91a7981950ed997075b7.webp", "更新至第10集", "陈匀佼,刘俊孝,沈帆"],
    ["/resource/23606515.html", "她们的罪名", "https://img.vssdy.com/pic/e03ee3cbf4a8e18824fe520ec1373e03.webp", "更新至第14集", "杨振,吴佳怡,李媛"],
    ["/resource/20568700.html", "北派笔记", "https://img.vssdy.com/pic/9e168f9af1b24bbd12729c71a70635fd.webp", "更新至第26集", "杨念"],
    ["/resource/23725550.html", "山海异兽录", "https://img.vssdy.com/pic/0b6628b0aecf13a02530200dcb77d7ee.webp", "HD国语", "郭宏泽,陈砚"],
    ["/resource/23725075.html", "像风一样自由", "https://img.vssdy.com/pic/09162d2a194cc31fe4eebd1d6d807269.webp", "HD国语", "韩志,范逸臣,屈菁菁"],
    ["/resource/14357885.html", "巫法闯情关", "https://img.vssdy.com/pic/d767b5a722b4e6cabf03b1e253c654af.webp", "HD中字", "格里芬·邓恩,桑德拉·布洛克,妮可·基德曼"],
    ["/resource/23725170.html", "入错棺材死错人", "https://img.vssdy.com/pic/d84e53914b8329fd45f6091a6703242e.webp", "HD中字", "布莱恩·福布斯,约翰·米尔斯,拉尔夫·理查德森"],
    ["/resource/23725265.html", "最后一记耳光", "https://img.vssdy.com/pic/3fdede006161151e3ab997567217d73f.webp", "HD中字", "马特奥·顾里图,朱塞佩·巴蒂斯通 Giuseppe Battiston,Alessia Franchini"],
    ["/resource/23724885.html", "自我蒙蔽的人", "https://img.vssdy.com/pic/447b6963d3a2072925c99c209638a84e.webp", "HD中字", "Felix E. Feist,Lee J. Cobb,Jane Wyatt"],
    ["/resource/23724980.html", "异类美妆帝国", "https://img.vssdy.com/pic/bf6abe68b11966a42bcd88ab89845a84.webp", "HD中字", "Aref Mahabadi,Brandon Truaxe,Esfandiar Roshan"],
    ["/resource/23709115.html", "耳畔鬼低语", "https://img.vssdy.com/pic/59060e11fd2fa524b10e52b2f8f025a1.webp", "正片", "Emilia Cotella,Clara Kovacic"],
]

# ===================== 正则 =====================
_RE_CARD_A = re.compile(
    r'<a class="stui-vodlist__thumb lazyload" href="(/resource/\d+)\.html" title="([^"]*)" data-original="([^"]+)"')
_RE_CARD_A2 = re.compile(
    r'<a class="stui-vodlist__thumb lazyload"[^>]*?href="(/resource/\d+)\.html"[^>]*?>')
_RE_PIC_TEXT = re.compile(r'<span class="pic-text[^"]*">([^<]*)</span>')
_RE_CARD_ACTOR = re.compile(r'<p class="text[^"]*">([^<]*)</p>')
_RE_TAIL = re.compile(r'href="([^"]*)"[^>]*>\s*尾页\s*</a>')
_RE_PAGE_NUM = re.compile(r'[?&]page=(\d+)')
_RE_PAGELINK_NUM = re.compile(r'class="page-link"[^>]*>\s*(\d+)\s*<')
_RE_SEARCH_TOTAL = re.compile(r'共有[“"]?(\d+)[”"]?部影片')
_RE_SEARCH_A = re.compile(
    r'<a class="v-thumb stui-vodlist__thumb lazyload" href="(/resource/\d+)\.html" title="([^"]*)" data-original="([^"]+)"')
_RE_SA = re.compile(r'<a href="/play/(\d+)-(\d+)-(\d+)\.html"')
_RE_RESOURCE = re.compile(r'/resource/(\d+)')

# ===================== 模块级缓存 =====================
_WARM = {"ok": False, "cards": [], "ts": 0.0, "running": False}
_LAST_HOME = {"cards": None}
_PC = {}
_PC_ING = {}
_PC_TRY = {}
_PC_TTL = 180.0
_PC_CD = 60.0
_TOTAL = {}
_TOTAL_ING = {}
_TOTAL_TRY = {}
_TOTAL_TTL = 600.0
_TOTAL_CD = 20.0
_PLAY_CACHE = {}
_PLAY_TTL = 600.0
_NET_LOCK = threading.Lock()
_NET_LAST = {"t": 0.0}


def _atoi(v, default=0):
    try:
        return int(str(v).strip())
    except Exception:
        try:
            return int(float(str(v).strip()))
        except Exception:
            return default


def _clean(s):
    try:
        s = re.sub(r'<[^>]+>', ' ', s or '')
        s = s.replace('&nbsp;', ' ').replace('\xa0', ' ')
        s = s.replace('&amp;', '&').replace('&quot;', '"')
        s = s.replace('&lt;', '<').replace('&gt;', '>').replace('&#39;', "'")
        return re.sub(r'\s+', ' ', s).strip()
    except Exception:
        return (s or '').strip()


def _clean_names(names):
    """主演/导演锚文本清洗：去含空格合并链；去「拼人名」垃圾锚（如 齐妙闫薇儿孟剑波魏杰 = 其余人名依次拼接）；保序去重。"""
    try:
        names = [x for x in names if x and (' ' not in x)]
        others_all = list(names)
        kept = []
        for x in names:
            junk = False
            if len(x) >= 6:
                rem = x
                used = 0
                cands = sorted(set(y for y in others_all if y and y != x), key=len, reverse=True)
                guard = 0
                while rem and guard < 16:
                    guard += 1
                    hit = False
                    for y in cands:
                        if rem.startswith(y):
                            rem = rem[len(y):]
                            used += 1
                            hit = True
                            break
                    if not hit:
                        break
                if used >= 2 and rem == "":
                    junk = True
            if not junk and x not in kept:
                kept.append(x)
        return kept
    except Exception:
        return names


def _quote(v):
    try:
        return urllib.parse.quote(str(v), safe='')
    except Exception:
        return str(v)


class Spider(_BaseSpider):
    def getName(self):
        return "VS影院"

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
            return (".m3u8" in u or ".mp4" in u or ".flv" in u
                    or u.startswith("http"))
        except Exception:
            return False

    def manualVideoCheck(self):
        return False

    def log(self, *a, **kw):
        try:
            print("[vssdy]", *a)
        except Exception:
            pass

    # ---------- 节流（站方 /catalog IP 限速） ----------
    def _pace(self):
        try:
            with _NET_LOCK:
                now = time.time()
                wait = NET_GAP - (now - _NET_LAST["t"])
                if wait > 0:
                    time.sleep(min(wait, NET_GAP))
                _NET_LAST["t"] = time.time()
        except Exception:
            pass

    # ---------- 首屏零网络链（陷阱138/139） ----------
    def _warm_fetch_html(self, path, timeout=10):
        """后台线程专用独立网络栈（懒加载 requests 自建会话，
        绝不碰 self.fetch / self._sess——真机子线程非线程安全，陷阱139）。"""
        try:
            import requests as _rq
            try:
                import urllib3 as _u3
                _u3.disable_warnings()
            except Exception:
                pass
            url = path if path.startswith("http") else (HOST + path)
            self._pace()
            r = _rq.get(url, headers={"User-Agent": UA},
                        timeout=timeout, verify=False)
            if r.status_code != 200 or not r.content:
                return ""
            r.encoding = 'utf-8'
            return r.text or ""
        except Exception:
            return ""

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
        try:
            for i in range(max(1, WARM_TRIES)):
                try:
                    html = self._warm_fetch_html("/", timeout=10)
                except Exception:
                    html = ""
                cards = self._parse_list_cards(html) if html else []
                if cards:
                    _WARM["ok"] = True
                    _WARM["cards"] = cards
                    _WARM["ts"] = time.time()
                    _LAST_HOME["cards"] = cards
                    break
                time.sleep(1.2 + 1.2 * i)
        except Exception:
            pass
        finally:
            _WARM["running"] = False

    def homeContent(self, filter=False):
        return {"class": CLASSES, "filters": FILTERS}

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
            # 预热还没成（首页 50x 抖动/限速）：再后台补一次，本次先回兜底
            self._kick_warm()
            cards = []
            for pid, name, pic, remarks, sub in FALLBACK_CARDS:
                cards.append({"vod_id": pid, "vod_name": name, "vod_pic": pic,
                              "vod_remarks": remarks, "vod_subtitle": sub})
            return {"list": cards}
        except Exception:
            return {"list": []}

    def _get_html(self, url, headers=None, tries=2, timeout=None):
        """网络层：节流 + 重试；200+非空才算命中；403（IP 限速）冷却退避后重试。"""
        if timeout is None:
            timeout = CAT_BUDGET
        if headers is None:
            headers = {"User-Agent": UA}
        html = ""
        for i in range(max(1, tries)):
            try:
                self._pace()
                r = self.fetch(url, headers=headers, timeout=timeout)
                sc = getattr(r, "status_code", 0)
                if sc == 200:
                    r.encoding = 'utf-8'
                    html = r.text or ""
                    if html.strip():
                        return html
                elif sc == 403:
                    # "ip limit, Access speed is too fast." —— 冷却后重试，绝不死循环
                    try:
                        time.sleep(1.5 + 1.5 * i)
                    except Exception:
                        pass
            except Exception:
                html = ""
        return html

    # ---------- 卡片解析 ----------
    def _parse_list_cards(self, html):
        """目录/首页卡片: a.stui-vodlist__thumb.lazyload + span.pic-text + p.text（副标题）"""
        out, seen = [], set()
        html = html or ""
        ms = list(_RE_CARD_A.finditer(html))
        for i, m in enumerate(ms):
            href, title, pic = m.group(1), _clean(m.group(2)), m.group(3)
            if href in seen:
                continue
            end = ms[i + 1].start() if i + 1 < len(ms) else len(html)
            blk = html[m.end():min(end, m.end() + 1500)]
            mrem = _RE_PIC_TEXT.search(blk)
            remarks = _clean(mrem.group(1)) if mrem else ""
            mact = _RE_CARD_ACTOR.search(blk)
            subtitle = _clean(mact.group(1)) if mact else ""
            if not title:
                mt = re.search(r'<h4 class="title[^"]*">\s*<a[^>]*>([^<]+)</a>', blk)
                title = _clean(mt.group(1)) if mt else ""
            if not title:
                continue
            seen.add(href)
            out.append({"vod_id": href, "vod_name": title[:100],
                        "vod_pic": pic or DEFAULT_PIC,
                        "vod_remarks": remarks, "vod_subtitle": subtitle})
        return out

    def _parse_search_cards(self, html):
        """搜索结果卡片（只认 ul.stui-vodlist__media 结果包裹，防侧栏/热榜假卡）"""
        out, seen = [], set()
        html = html or ""
        i = html.find('stui-vodlist__media')
        if i < 0:
            return out
        j = html.find('stui-page', i)
        seg = html[i:j] if j > i else html[i:]
        ms = list(_RE_SEARCH_A.finditer(seg))
        for k, m in enumerate(ms):
            href, title, pic = m.group(1), _clean(m.group(2)), m.group(3)
            if href in seen:
                continue
            end = ms[k + 1].start() if k + 1 < len(ms) else len(seg)
            blk = seg[m.end():min(end, m.end() + 2500)]
            mrem = _RE_PIC_TEXT.search(blk)
            remarks = _clean(mrem.group(1)) if mrem else ""
            subtitle = ""
            ma = re.search(r'主演：</span>([\s\S]*?)</p>', blk)
            if ma:
                names = [_clean(x) for x in re.findall(r'<a[^>]*>([^<]+)</a>', ma.group(1))]
                names = [x for x in names if x and (' ' not in x)]
                subtitle = ",".join(names[:6])
            if not title:
                continue
            seen.add(href)
            out.append({"vod_id": href, "vod_name": title[:100],
                        "vod_pic": pic or DEFAULT_PIC,
                        "vod_remarks": remarks, "vod_subtitle": subtitle})
        return out

    # ---------- 筛选态数量三层保险（陷阱145/146/147） ----------
    def _subset_key(self, tid, diq="", nian="", lei="", sort=""):
        """筛选组合缓存 key：sort(排序)只重排不改集合必须去掉；读/写同源（陷阱147②）。"""
        try:
            items = []
            for k, v in (("diq", diq), ("nian", nian), ("lei", lei)):
                v = str(v or "").strip()
                if v and v != "全部":
                    items.append("%s=%s" % (k, v))
            return "%s|%s" % (tid, ";".join(items))
        except Exception:
            return "%s|" % tid

    def _pc_note(self, key, pgc):
        try:
            pgc = int(pgc)
            if pgc > 1:
                _PC[key] = (pgc, time.time())
        except Exception:
            pass

    def _pc_fallback(self, key, tid, diq, nian, lei, sort):
        """解析失手兜底：缓存 → 实测快照 → 主分类页数估算 → 2，绝不 1 页。"""
        now = time.time()
        hit = _PC.get(key)
        if hit and hit[0] > 1:
            if (now - hit[1]) >= _PC_TTL:
                self._pc_heal(key, tid, diq, nian, lei, sort)
            return hit[0]
        seed = _PC0.get(key)
        if seed and seed > 1:
            self._pc_heal(key, tid, diq, nian, lei, sort)
            return seed
        self._pc_heal(key, tid, diq, nian, lei, sort)
        st = SITE_STATS.get(str(tid))
        if st and st > 1:
            return st
        return 2

    def _pc_heal(self, key, tid, diq, nian, lei, sort):
        try:
            now = time.time()
            if _PC_ING.get(key):
                return
            if now - _PC_TRY.get(key, 0.0) < _PC_CD:
                return
            _PC_ING[key] = True
            _PC_TRY[key] = now
            threading.Thread(target=self._pc_worker,
                             args=(key, tid, diq, nian, lei, sort), daemon=True).start()
        except Exception:
            try:
                _PC_ING[key] = False
            except Exception:
                pass

    def _pc_worker(self, key, tid, diq, nian, lei, sort):
        try:
            url = self._catalog_url(tid, diq, nian, lei, sort, 1)
            html = self._warm_fetch_html(url, timeout=10)
            pgc = self._parse_pagecount(html) if html else 0
            if pgc > 1:
                _PC[key] = (pgc, time.time())
        except Exception:
            pass
        finally:
            try:
                _PC_ING[key] = False
            except Exception:
                pass

    # ---------- 总数精算（末页实卡：total = (pages-1)*28 + 末页卡数） ----------
    def _total_heal(self, key, tid, diq, nian, lei, sort, pc):
        try:
            now = time.time()
            if _TOTAL_ING.get(key):
                return
            if now - _TOTAL_TRY.get(key, 0.0) < _TOTAL_CD:
                return
            _TOTAL_ING[key] = True
            _TOTAL_TRY[key] = now
            threading.Thread(target=self._total_worker,
                             args=(key, tid, diq, nian, lei, sort, int(pc)), daemon=True).start()
        except Exception:
            try:
                _TOTAL_ING[key] = False
            except Exception:
                pass

    def _total_worker(self, key, tid, diq, nian, lei, sort, pc):
        try:
            if pc <= 0:
                return
            url = self._catalog_url(tid, diq, nian, lei, sort, pc)
            html = self._warm_fetch_html(url, timeout=10)
            if not html:
                return
            cards = self._parse_list_cards(html)
            if cards:
                _TOTAL[key] = ((pc - 1) * PAGE_LIMIT + len(cards), time.time())
        except Exception:
            pass
        finally:
            try:
                _TOTAL_ING[key] = False
            except Exception:
                pass

    # ---------- URL 构造 ----------
    def _catalog_url(self, pin, diq, nian, lei, sort, page):
        """站方目录 URL（10 段槽位）: /catalog/<pin>-<diq>-<nian>-<lei>---<sort>-0-24.html
        翻页 query: ?order=<sort>&page=<0 基页索引>&size=28"""
        try:
            sort = str(sort if sort not in (None, "") else "0")
            page = max(1, _atoi(page, 1))
            sg = [pin or "", diq or "", nian or "", lei or "", "", "", "",
                  sort, "0", "24"]
            path = "/catalog/" + "-".join(_quote(x) for x in sg) + ".html"
            return HOST + path + ("?order=%s&page=%d&size=%d" % (sort, page - 1, PAGE_LIMIT))
        except Exception:
            return HOST + "/catalog/--------0-24.html?order=0&page=0&size=28"

    def _parse_pagecount(self, html):
        """页脚「尾页」锚 ?page=N（0 基）→ 总页数 = N + 1；
        末页时「尾页」锚被禁用（javascript:void(0)），改读分页条数字（末页数字即总页数）；无分页=1 页。"""
        try:
            html = html or ""
            m = _RE_TAIL.search(html)
            if m:
                m2 = _RE_PAGE_NUM.search(m.group(1) or "")
                if m2:
                    return max(1, _atoi(m2.group(1), 0) + 1)
            nums = [_atoi(x, 0) for x in _RE_PAGELINK_NUM.findall(html)]
            nums = [x for x in nums if x > 0]
            if nums:
                return max(1, max(nums))
        except Exception:
            pass
        return 1

    # ---------- 分类 ----------
    def categoryContent(self, tid, pg, filter, extend):
        try:
            tid = str(tid or "").strip()
            try:
                if isinstance(extend, dict):
                    ext = extend
                else:
                    ext = json.loads(extend) if extend and str(extend).strip() else {}
            except Exception:
                ext = {}
            if not isinstance(ext, dict):
                ext = {}
            diq = str(ext.get("diq") or "").strip()
            nian = str(ext.get("nian") or "").strip()
            lei = str(ext.get("lei") or "").strip()
            sort = str(ext.get("sort") or "0").strip() or "0"
            diq = "" if diq == "全部" else diq
            nian = "" if nian == "全部" else nian
            lei = "" if lei == "全部" else lei
            page = max(1, _atoi(pg, 1))
            key = self._subset_key(tid, diq, nian, lei)
            url = self._catalog_url(tid, diq, nian, lei, sort, page)
            html = self._get_html(url)
            cards = self._parse_list_cards(html)
            valid = bool(html) and ('stui-vodlist' in html)
            pgc = self._parse_pagecount(html) if valid else 0

            if valid:
                pc = pgc if pgc >= 1 else 1
                if pc > 1:
                    self._pc_note(key, pc)
            else:
                pc = self._pc_fallback(key, tid, diq, nian, lei, sort)
                pc = max(1, pc)

            if page > pc:
                page = pc
            if cards and not valid:
                valid = True

            # 数量 total（绝对条数）：末页实卡精算并缓存；未知时先回满页估值并后台 heal
            total = 0
            now = time.time()
            hit = _TOTAL.get(key)
            if pc <= 1:
                if page == 1 and cards:
                    total = len(cards)
                    _TOTAL[key] = (total, now)
                elif hit:
                    total = hit[0]
                elif valid:
                    total = len(cards)
            elif page >= pc and cards:
                total = (pc - 1) * PAGE_LIMIT + len(cards)
                _TOTAL[key] = (total, now)
            elif hit and hit[0] > 0:
                total = hit[0]
                if (now - hit[1]) >= _TOTAL_TTL:
                    self._total_heal(key, tid, diq, nian, lei, sort, pc)
            else:
                total = pc * PAGE_LIMIT
                if valid:
                    self._total_heal(key, tid, diq, nian, lei, sort, pc)

            self.log("cat tid=%s p=%d ext=%s/%s/%s/%s -> %d/%d total=%d" % (
                tid, page, diq, nian, lei, sort, len(cards), pc, total))
            return {"list": cards, "page": page, "pagecount": pc,
                    "limit": PAGE_LIMIT, "total": total}
        except Exception as e:
            try:
                self.log("cat ERR", e)
            except Exception:
                pass
            return {"list": [], "page": 1, "pagecount": 1,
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
            url = "%s/search?searchword=%s&page=%d&size=%d" % (
                HOST, _quote(kw), page - 1, SEARCH_LIMIT)
            html = self._get_html(url, headers={"User-Agent": UA, "Referer": HOST + "/"})
            cards = self._parse_search_cards(html)
            total = 0
            m = _RE_SEARCH_TOTAL.search(html or "")
            if m:
                total = _atoi(m.group(1), 0)
            pc = 1
            if total > 0:
                pc = max(1, (total + SEARCH_LIMIT - 1) // SEARCH_LIMIT)
            else:
                pc = self._parse_pagecount(html) if html else 1
            pc = max(1, pc)
            if page > pc:
                page = pc
            self.log("search key=%s p=%d -> %d/%d total=%s" % (key, page, len(cards), pc, total))
            return {"list": cards, "page": page, "pagecount": pc,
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
            m = _RE_RESOURCE.search(raw)
            if m:
                nid = m.group(1)
                path = "/resource/%s.html" % nid
            elif raw.isdigit():
                nid = raw
                path = "/resource/%s.html" % nid
            else:
                path = raw if raw.startswith("/") else "/" + raw
                nid = re.sub(r'\D', '', path) or path
            url = HOST + path
            html = self._get_html(url,
                                  headers={"User-Agent": UA, "Referer": HOST + "/"})
            if not html or 'stui-content__detail' not in html:
                return {"list": []}

            # 片名
            name = ""
            mn = re.search(r'<h1 class="title">\s*([\s\S]{1,200}?)\s*</h1>', html)
            if mn:
                name = _clean(mn.group(1))
            if not name:
                mn = re.search(r'<meta property="og:title" content="([^"]+)"', html)
                name = _clean(mn.group(1)) if mn else nid
            # 封面 + 角标
            pic, remarks = "", ""
            mt = re.search(r'<div class="stui-content__thumb">([\s\S]{0,1500}?)</div>', html)
            if mt:
                tb = mt.group(1)
                mb = re.search(r'data-original="([^"]+)"', tb)
                if mb:
                    pic = mb.group(1)
                mr = _RE_PIC_TEXT.search(tb)
                if mr:
                    remarks = _clean(mr.group(1))
            if not pic:
                mb = re.search(r'<img class="lazyload"[^>]*data-original="([^"]+)"', html)
                pic = mb.group(1) if mb else ""

            # 类型（频道 + 剧情标签）/ 地区 / 年份
            typ_part = ""
            m1 = re.search(r'类型：</span>([\s\S]*?)(?:<span class="split-line"></span>|</p>)', html)
            if m1:
                typ_part = m1.group(1)
            diq_txt = ""
            m2 = re.search(r'地区：</span>([\s\S]*?)(?:<span class="split-line"></span>|</p>)', html)
            if m2:
                diq_txt = _clean(m2.group(1))
            nian_txt = ""
            m3 = re.search(r'年份：</span>([\s\S]*?)(?:<span class="split-line"></span>|</p>)', html)
            if m3:
                nian_txt = _clean(m3.group(1))
            typ_list = [_clean(x) for x in re.findall(r'<a[^>]*>([^<]+)</a>', typ_part)]
            typ_list = [x for x in typ_list if x]
            type_name = typ_list[0] if typ_list else ""
            vod_class = ",".join(typ_list[1:]) if len(typ_list) > 1 else ""

            # 主演 / 导演（跳过“全部主演”合并链：含空格且不是单人名）
            actor = ""
            ma = re.search(r'主演：</span>([\s\S]*?)</p>', html)
            if ma:
                names = [_clean(x) for x in re.findall(r'<a[^>]*>([^<]+)</a>', ma.group(1))]
                names = _clean_names(names)
                actor = ", ".join(names)
            director = ""
            md = re.search(r'导演：</span>([\s\S]*?)</p>', html)
            if md:
                names = [_clean(x) for x in re.findall(r'<a[^>]*>([^<]+)</a>', md.group(1))]
                names = _clean_names(names)
                director = ", ".join(names)
            # 更新时间 → vod_subtitle（契约：编剧/更新时间并入副标题）
            uptime = ""
            mu = re.search(r'更新：</span>\s*([^<\n]{4,40})', html)
            if mu:
                uptime = _clean(mu.group(1))

            # 简介（#desc 内 div.col-pd 全文）
            intro = ""
            mi = re.search(r'id="desc"[\s\S]*?<div class="col-pd">([\s\S]{0,8000}?)</div>', html)
            if mi:
                intro = _clean(mi.group(1))
            if not intro:
                mi2 = re.search(r'<p class="desc[^"]*">\s*<span[^>]*>简介：</span>([\s\S]{0,3000}?)<a href="#desc"', html)
                if mi2:
                    intro = _clean(mi2.group(1))
            if intro in ("...", "…", "......"):
                intro = ""
            content = INTRO_PREFIX + (intro or "")

            # 线路：tab 的 .ff-playurl-tab-N ↔ ul.stui-content__playlist.ff-playurl-tab-N 同号配对
            tabs = []
            for mm in re.finditer(
                    r'data-target="\.ff-playurl-tab-(\d+)"[^>]*>\s*<span[^>]*>\s*</span>\s*([^<]+?)\s*</a>', html):
                tabs.append((mm.group(1), _clean(mm.group(2))))
            blocks = {}
            for mm in re.finditer(
                    r'<ul class="stui-content__playlist[^"]*ff-playurl-tab-(\d+)[^"]*">([\s\S]*?)</ul>', html):
                blocks[mm.group(1)] = mm.group(2)
            play_from, play_groups = [], []
            for num, line in tabs:
                blk = blocks.get(num, "")
                if not blk:
                    continue
                eps, seen = [], set()
                for hm in re.finditer(r'<a[^>]*href="(/play/\d+-\d+-\d+\.html)"[^>]*>([\s\S]*?)</a>', blk):
                    href, ename = hm.group(1), _clean(hm.group(2))
                    if not ename:
                        mt2 = re.search(r'title="([^"]*)"', hm.group(0))
                        ename = _clean(mt2.group(1)) if mt2 else ""
                    if href in seen:
                        continue
                    seen.add(href)
                    eps.append("%s$%s" % (ename or ("第%02d集" % (len(eps) + 1)), href))
                if not eps:
                    continue
                play_from.append(line or ("线路%d" % (len(play_from) + 1)))
                play_groups.append("#".join(eps))

            res = {
                "vod_id": path,
                "vod_name": name,
                "vod_pic": pic or DEFAULT_PIC,
                "vod_content": content,
                "vod_actor": actor,
                "vod_director": director,
                "vod_score": "",
                "vod_remarks": remarks,
                "vod_class": vod_class,
                "vod_year": nian_txt,
                "vod_area": diq_txt,
                "vod_lang": "",
                "vod_subtitle": ("更新：" + uptime) if uptime else "",
                "type_name": type_name,
                "vod_play_from": "$$$".join(play_from),
                "vod_play_url": "$$$".join(play_groups),
            }
            self.log("detail %s -> lines=%d eps=%s" % (nid, len(play_from), [len(x.split("#")) for x in play_groups]))
            return {"list": [res]}
        except Exception as e:
            try:
                self.log("detail ERR", e)
            except Exception:
                pass
            return {"list": []}

    # ---------- 播放（gpyj 取链：k 公式 + hex 逆序解密） ----------
    def _gpyj(self, vid, pid, epid):
        """GET /gpyj?vid&pid&epid&t&k → hex 密文 → 明文 dpx2 播放器地址 → 取 url= 真 m3u8。"""
        try:
            last = ""
            for attempt in range(3):
                try:
                    t = int(time.time())
                    k = (t * (t % 16) + t * (t % 32) + t * (t % 64) + 0x3020d + 0x5fb)
                    play_page = "%s/play/%s-%s-%s.html" % (HOST, vid, pid, epid)
                    url = "%s/gpyj?vid=%s&pid=%s&epid=%s&t=%d&k=%d" % (
                        HOST, vid, pid, epid, t, k)
                    headers = {"User-Agent": UA, "Referer": play_page,
                               "X-Requested-With": "XMLHttpRequest",
                               "Accept": "*/*"}
                    self._pace()
                    r = self.fetch(url, headers=headers, timeout=CAT_BUDGET)
                    if r is None or getattr(r, "status_code", 0) != 200:
                        time.sleep(0.8 + 0.8 * attempt)
                        continue
                    raw = (r.text or "").strip().strip('"').strip("'")
                    if not raw or len(raw) % 2 != 0:
                        time.sleep(0.8 + 0.8 * attempt)
                        continue
                    n = len(raw) // 2
                    out = []
                    ok = True
                    for i in range(0, len(raw), 2):
                        try:
                            v = int(raw[i:i + 2], 16)
                        except Exception:
                            ok = False
                            break
                        out.append(chr((v - 0x367 - (n - 1 - i // 2)) % 256))
                    if not ok:
                        time.sleep(0.8 + 0.8 * attempt)
                        continue
                    txt = "".join(reversed(out))
                    last = txt
                    mu = re.search(r'[?&]url=([^&#]+)', txt)
                    if mu:
                        return urllib.parse.unquote(mu.group(1))
                    if txt.lower().startswith("http"):
                        return txt
                except Exception:
                    try:
                        time.sleep(0.8 + 0.8 * attempt)
                    except Exception:
                        pass
            return ""
        except Exception:
            return ""

    def _resolve_master(self, u):
        """master 多码率 m3u8 → 取首条子流（#EXT-X-STREAM-INF）并补全为绝对地址；失败原样返回。"""
        try:
            if ".m3u8" not in (u or "").lower():
                return u
            r = self.fetch(u, headers={"User-Agent": UA, "Referer": HOST + "/"}, timeout=8)
            if r is None or getattr(r, "status_code", 0) != 200:
                return u
            txt = r.text or ""
            if "#EXT-X-STREAM-INF" not in txt:
                return u
            lines = [x.strip() for x in txt.splitlines() if x.strip()]
            for i, ln in enumerate(lines):
                if ln.startswith("#EXT-X-STREAM-INF"):
                    for j in range(i + 1, min(i + 4, len(lines))):
                        nx = lines[j]
                        if nx and not nx.startswith("#"):
                            return urllib.parse.urljoin(u, nx)
        except Exception:
            pass
        return u

    def playerContent(self, flag, id, vipFlags):
        try:
            raw = str(id or "").strip()
            if "$" in raw:
                raw = raw.split("$", 1)[1]
            raw = raw.strip().strip('"').strip("'")
            m = re.search(r'/play/(\d+)-(\d+)-(\d+)\.html', raw)
            if not m:
                m = re.search(r'(\d+)-(\d+)-(\d+)', raw)
            if not m:
                return {"parse": 1, "playUrl": "", "url": raw or (HOST + "/"),
                        "header": {"User-Agent": UA, "Referer": HOST + "/"}}
            vid, pid, epid = m.group(1), m.group(2), m.group(3)
            key = "%s-%s-%s" % (vid, pid, epid)
            now = time.time()
            hit = _PLAY_CACHE.get(key)
            if hit and now - hit[1] < _PLAY_TTL:
                return hit[0]
            m3u8 = self._gpyj(vid, pid, epid)
            if m3u8 and m3u8.lower().startswith("http"):
                final = self._resolve_master(m3u8)
                res = {"parse": 0, "playUrl": "", "url": final,
                       "header": {"User-Agent": UA, "Referer": HOST + "/"}}
                _PLAY_CACHE[key] = (res, now)
                self.log("player %s -> direct %s" % (key, final[:120]))
                return res
            play_url = "%s/play/%s-%s-%s.html" % (HOST, vid, pid, epid)
            res = {"parse": 1, "playUrl": "", "url": play_url,
                   "header": {"User-Agent": UA, "Referer": HOST + "/"}}
            _PLAY_CACHE[key] = (res, now)
            self.log("player %s -> parse1" % key)
            return res
        except Exception as e:
            try:
                self.log("player ERR", e)
            except Exception:
                pass
            try:
                return {"parse": 1, "playUrl": "", "url": HOST + "/",
                        "header": {"User-Agent": UA}}
            except Exception:
                return {"parse": 1, "playUrl": "", "url": "", "header": {}}
