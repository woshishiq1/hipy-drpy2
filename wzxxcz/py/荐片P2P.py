# coding=utf-8
"""
荐片 P2P jianpian | TVBox Python 爬虫 
关键:
  - 代码骨架：try/except 降级、常量集中、正则集中、
    self.fetch/self.log、homeContent 静态秒回、完整生命周期方法。
  - 站点：荐片新式 JSON API（api.ztcgi.com / www.zxfmj.com 双域名），FongMi/TVBox 通用。
  - 列表/详情/搜索每次实时请求官方 API，影片内容天然实时同步网站。
  - 列表接口 crumb/list 不返回 total/pagecount：内嵌精确快照首屏秒回（真机零阻塞），
    翻页时用末页指纹校验 + 邻域自愈重探，网站增片自动同步数量（用户最关心）。
  - 详情 source_list_source 数组顺序即网站线路显示顺序，逐条原样输出保证播放顺序一致。
  - 简介统一加 INTRO_PREFIX（逐字不可改）。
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
                print("[jianpian]", *a)
            except Exception:
                pass

    Spider = _BaseSpider


# ============================ 常量集中 ============================
HOST = "https://api.ztcgi.com"
# 备用域名：主域异常时轮换（已实测 www.zxfmj.com 同样返回 code=1）
HOSTS = ["https://api.ztcgi.com", "https://www.zxfmj.com"]
UA = ("Mozilla/5.0 (Linux; Android 9; V2196A Build/PQ3A.190705.08211809; wv) "
      "AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/91.0.4472.114 "
      "Mobile Safari/537.36;webank/h5face;webank/1.0;netType:NETWORK_WIFI;"
      "appVersion:416;packageName:com.jp3.xg3")
# 图片域：官方 imgDomain(static.ztcuc.com) 已整体下线(真机裂成首字色块)。
# 【BOSS 攻克】从荐片官方 H5(h5.jianpian.tv) 前端白名单挖出仍在服务的图床
# img.shanhuixiu.com —— 实测带 UA / 裸请求均 200 出真 JPEG，正是壳子取图方式。
DEFAULT_IMGHOST = "https://img.shanhuixiu.com"
# 备用图床池（H5 官方白名单，逐个轮换；主域失效时兜底）
IMG_HOSTS = ["https://img.shanhuixiu.com", "https://static.szqng.com"]
INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"
PAGE_SIZE = 15                       # crumb/list 每页固定 15 条（实测）
VERIFY_TTL = 600                     # 末页指纹校验节流秒数
SHORT_DRAMA_TID = "67"               # 短剧：走 category_id=67（非 fcate_pid）
DOCUMENTARY_TID = "50"               # 纪录片：走 fcate_pid=50（官方 H5 独立频道）

# 一级分类：顺序与荐片官方 H5 一致（电影/电视剧/动漫/综艺/纪录片/短剧）
CLASSES = [
    {"type_id": "1", "type_name": "电影"},
    {"type_id": "2", "type_name": "电视剧"},
    {"type_id": "3", "type_name": "动漫"},
    {"type_id": "4", "type_name": "综艺"},
    {"type_id": DOCUMENTARY_TID, "type_name": "纪录片"},
    {"type_id": SHORT_DRAMA_TID, "type_name": "短剧"},
]

# 筛选模板（逐字照官方）：cateId 映射 API 的 type 参数；area/year/sort 同名。
_FILTER_ITEM = [
    {"key": "cateId", "name": "分类", "value": [
        {"v": "1", "n": "剧情"}, {"v": "2", "n": "爱情"}, {"v": "3", "n": "动画"},
        {"v": "4", "n": "喜剧"}, {"v": "5", "n": "战争"}, {"v": "6", "n": "歌舞"},
        {"v": "7", "n": "古装"}, {"v": "8", "n": "奇幻"}, {"v": "9", "n": "冒险"},
        {"v": "10", "n": "动作"}, {"v": "11", "n": "科幻"}, {"v": "12", "n": "悬疑"},
        {"v": "13", "n": "犯罪"}, {"v": "14", "n": "家庭"}, {"v": "15", "n": "传记"},
        {"v": "16", "n": "运动"}, {"v": "18", "n": "惊悚"}, {"v": "20", "n": "短片"},
        {"v": "21", "n": "历史"}, {"v": "22", "n": "音乐"}, {"v": "23", "n": "西部"},
        {"v": "24", "n": "武侠"}, {"v": "25", "n": "恐怖"}]},
    {"key": "area", "name": "地區", "value": [
        {"v": "1", "n": "国产"}, {"v": "3", "n": "中国香港"}, {"v": "6", "n": "中国台湾"},
        {"v": "5", "n": "美国"}, {"v": "18", "n": "韩国"}, {"v": "2", "n": "日本"}]},
    {"key": "year", "name": "年代", "value": [
        {"v": "107", "n": "2025"}, {"v": "119", "n": "2024"}, {"v": "153", "n": "2023"},
        {"v": "101", "n": "2022"}, {"v": "118", "n": "2021"}, {"v": "16", "n": "2020"},
        {"v": "7", "n": "2019"}, {"v": "22", "n": "2016"}, {"v": "2015", "n": "2015以前"}]},
    {"key": "sort", "name": "排序", "value": [
        {"v": "update", "n": "最新"}, {"v": "hot", "n": "最热"}, {"v": "rating", "n": "评分"}]},
]
FILTERS = {"1": _FILTER_ITEM, "2": _FILTER_ITEM, "3": _FILTER_ITEM,
           "4": _FILTER_ITEM, DOCUMENTARY_TID: _FILTER_ITEM, SHORT_DRAMA_TID: _FILTER_ITEM}

# 无筛选精确统计（2026-12-10 二分实测；tid -> (末页号, 精确总数)）。
# 末页不满 15 条时 total=(pagecount-1)*15+末页零头；电影末页满 15。
# 电影 1353*15=20295；剧集 757*15+9=11364；动漫 227*15+11=3416；
# 综艺 75*15+3=1128；纪录片 148*15=2220；短剧 4*15+13=73（category_id=67）。
SITE_STATS = {
    "1": (1353, 20295),
    "2": (758, 11364),
    "3": (228, 3416),
    "4": (76, 1128),
    DOCUMENTARY_TID: (148, 2220),
    SHORT_DRAMA_TID: (5, 73),
}

# ============================ 正则集中 ============================
_RE_PATH = re.compile(r"^https?://", re.I)


class Spider(Spider):
    def getName(self):
        return "荐片P2P"

    def init(self, extend=""):
        """零网络装配：真机冷启动禁止同步预热（并发互踩会静默出空）。"""
        self.imghost = DEFAULT_IMGHOST
        self._img_ready = False
        self.live_sync = True
        self._hosts = list(HOSTS)
        self._pagecount_cache = {}
        self._verify_time = {}
        # 载入内嵌快照（无筛选 key 就是 tid 字符串）
        for tid, (pc, total) in SITE_STATS.items():
            self._pagecount_cache[tid] = (pc, total)
        # 解析 ext（支持 {"site":"https://..."} 或裸字符串）
        try:
            cfg = None
            if isinstance(extend, dict):
                cfg = extend
            elif extend:
                try:
                    cfg = json.loads(extend)
                except Exception:
                    cfg = None
            if cfg:
                site = cfg.get("site") or cfg.get("host")
                if site:
                    if isinstance(site, list):
                        self._hosts = [str(s).rstrip('/') for s in site] + self._hosts
                    else:
                        self._hosts = [str(site).rstrip('/')] + self._hosts
        except Exception:
            pass

    # ---------- 网络层：多域名轮换 + fetch 签名降级 + 重试 ----------
    def _call_fetch(self, url, headers=None, timeout=20):
        """兼容精简引擎的 fetch 签名（time out/headers 可选）。"""
        headers = headers or {}
        try:
            return self.fetch(url, headers=headers, timeout=timeout)
        except TypeError:
            try:
                return self.fetch(url, headers=headers)
            except TypeError:
                return self.fetch(url)

    def _request(self, url, headers=None, timeout=20):
        hd = {"User-Agent": UA}
        if headers:
            hd.update(headers)
        last = None
        for _ in range(2):
            try:
                r = self._call_fetch(url, headers=hd, timeout=timeout)
                if hasattr(r, "text"):
                    txt = r.text
                elif hasattr(r, "content"):
                    txt = r.content.decode("utf-8", "ignore")
                else:
                    txt = str(r)
                if txt:
                    return txt
            except Exception as e:
                last = e
                time.sleep(0.3)
        if last is not None:
            self.log("fetch fail: %s" % str(last)[:80])
        return None

    def _api(self, path):
        """依次尝试各域名，返回 code==1 的 JSON；失败返回 None。"""
        for host in self._hosts:
            base = host.rstrip('/')
            txt = self._request(base + path, headers={"Referer": base + "/"})
            if not txt:
                continue
            try:
                j = json.loads(txt)
                if isinstance(j, dict) and (j.get("code") == 1 or "data" in j):
                    return j
            except Exception:
                continue
        return None

    def _ensure_imghost(self):
        """图床已内嵌为官方 H5 白名单中的活跃域名 img.shanhuixiu.com，零网络。
        【不再用 appAuthConfig.imgDomain】它指向的 static.ztcuc.com 已下线，
        真机会裂成首字色块。实测 img.shanhuixiu.com 裸请求/带 UA 均 200 出真图。"""
        self._img_ready = True

    def _pic(self, p):
        if not p:
            return ""
        if _RE_PATH.match(str(p)):
            return p
        return self.imghost.rstrip('/') + "/" + str(p).lstrip('/')

    def _crumb_url(self, tid, page, extend=None):
        ext = extend or {}
        typ = ext.get("cateId", "") or ""
        area = ext.get("area", "") or ""
        year = ext.get("year", "") or ""
        sort = ext.get("sort", "") or ""
        # 【短剧 BOSS】短剧走 category_id=67 + fcate_pid=0，其余分类走 fcate_pid=tid。
        if str(tid) == SHORT_DRAMA_TID:
            return ("/api/crumb/list?fcate_pid=0&category_id=%s&area=%s&year=%s"
                    "&type=%s&sort=%s&page=%s" % (
                        SHORT_DRAMA_TID, area, year, typ, sort, page))
        return ("/api/crumb/list?fcate_pid=%s&category_id=&area=%s&year=%s"
                "&type=%s&sort=%s&page=%s" % (
                    tid, area, year, typ, sort, page))

    def _crumb_page(self, tid, page, extend=None):
        """返回该页影片 list（实时）；失败返回 None。"""
        j = self._api(self._crumb_url(tid, page, extend))
        if not j:
            return None
        data = j.get("data")
        return data if isinstance(data, list) else None

    # ---------- 首页：静态秒回，零网络 ----------
    def homeContent(self, filter=False):
        return {"class": CLASSES, "filters": FILTERS}

    def homeVod(self):
        """首页推荐 = 官方轮播 + 全站最新更新流，两者都是实时请求，零缓存。
        【用户铁律】必须与网站时时同步：追加 fcate_pid=0 & sort=update 的实时
        更新流（跨电影/剧集/动漫/综艺混排，按网站 changed 时间倒序），
        保证壳子一打开第一屏就是网站刚更新的片，而非固定 roster。"""
        self._ensure_imghost()
        videos = []
        seen = set()

        # 1) 官方轮播（置顶推荐，实时）
        j = self._api("/api/slide/list?pos_id=88")
        for it in ((j or {}).get("data") or []):
            if not isinstance(it, dict):
                continue
            vid = it.get("jump_id") or it.get("id")
            if not vid or str(vid) in seen:
                continue
            seen.add(str(vid))
            videos.append({
                "vod_id": str(vid),
                "vod_name": it.get("title") or "",
                "vod_pic": self._pic(it.get("thumbnail") or it.get("tvimg")),
                "vod_remarks": "",
            })

        # 2) 全站最新更新流（fcate_pid=0 + sort=update，实时按网站更新时间倒序）
        #    失败/为空时静默跳过，绝不影响轮播出片。
        try:
            latest = self._crumb_page("0", 1, {"sort": "update"}) or []
            for it in latest:
                if not isinstance(it, dict):
                    continue
                vid = it.get("id")
                if not vid or str(vid) in seen:
                    continue
                seen.add(str(vid))
                videos.append({
                    "vod_id": str(vid),
                    "vod_name": it.get("title") or "",
                    "vod_pic": self._pic(it.get("path") or it.get("tvimg")),
                    "vod_remarks": it.get("mask") or "",
                })
        except Exception:
            pass
        return {"list": videos}

    # ---------- 分类：实时列表 + 数量快照自愈 ----------
    def categoryContent(self, tid, pg, filter, extend):
        page = int(pg) if str(pg).isdigit() else 1
        if page < 1:
            page = 1
        self._ensure_imghost()
        ext = {k: v for k, v in (extend or {}).items() if v}

        # 1) 取数：实时请求官方 crumb/list（内容天然与网站同步）
        videos_src = self._crumb_page(tid, page, ext)
        if videos_src is None:                    # 网络抖动重试一次
            videos_src = self._crumb_page(tid, page, ext)
        # 首屏兜底：改走该分类无筛选第 1 页，绝不用首页混排流（分类不纯净）
        if not videos_src and page == 1:
            videos_src = self._crumb_page(tid, 1, {}) or []

        videos = []
        for it in videos_src:
            if not isinstance(it, dict):
                continue
            videos.append({
                "vod_id": str(it.get("id", "")),
                "vod_name": it.get("title") or "",
                "vod_pic": self._pic(it.get("path") or it.get("tvimg")),
                "vod_remarks": it.get("mask") or "",
            })

        # 2) 数量：内嵌快照秒回 + 翻页指纹自愈（网站增片自动同步）
        key_ext = dict(ext)
        key = str(tid) if not key_ext else "%s|%s" % (
            tid, "|".join("%s=%s" % (k, v) for k, v in sorted(key_ext.items())))
        if key in self._pagecount_cache:
            cached = self._pagecount_cache[key]
            # 【真机铁律】首屏零校验/零后台线程；唯一安全自愈时机=翻页(pg>1)，
            # 此时已出片，多 1~3 个串行请求用户无感，且 base.spider.fetch 非线程安全。
            if page > 1 and getattr(self, "live_sync", True):
                pagecount, total = self._verify_and_refresh(
                    key, tid, ext, cached)
            else:
                pagecount, total = cached
        else:
            # 表外组合：用分类上界秒回不阻塞出片，翻页时再精确探测写缓存。
            _pc, _total = SITE_STATS.get(str(tid), (1, PAGE_SIZE))
            pagecount, total = _pc, _total
            if page > 1 and getattr(self, "live_sync", True):
                got = self._exact_total(tid, ext, upper=_pc + 5)
                if got:
                    pagecount, total = got
                    self._pagecount_cache[key] = got

        return {
            "list": videos, "page": page, "pagecount": max(1, int(pagecount)),
            "limit": PAGE_SIZE, "total": int(total),
        }

    def _verify_and_refresh(self, key, tid, extend, cached):
        """末页指纹校验 + 变化自愈：解决静态快照随网站增片过时。

        每页固定 15 条，末页不满 15 时其条数唯一确定总数：
          1) 请求快照末页 → 条数吻合且<15 → 必是末页 → 总数未变（1 请求）；
          2) 末页满 15 → 抓下一页确认空（2 请求）；
          3) 条数不符 → 网站增删片 → 邻域二分重探写回缓存，之后又是秒回。
        TTL 节流：同 key 在 VERIFY_TTL 秒内只校验一次。
        """
        try:
            now = time.time()
            if now - self._verify_time.get(key, 0) < VERIFY_TTL:
                return cached
            self._verify_time[key] = now
            pc, total = cached
            total = int(total)
            if total <= 1:
                return cached
            expect_last = total - (pc - 1) * PAGE_SIZE
            if expect_last <= 0 or expect_last > PAGE_SIZE:
                return cached
            n1 = self._crumb_page(tid, pc, extend)
            if n1 is None:
                return cached                     # 校验失败，保守沿用
            n1 = len(n1)
            if n1 == expect_last:
                if expect_last < PAGE_SIZE:
                    return cached                 # 末页不满 → 未变
                nxt = self._crumb_page(tid, pc + 1, extend)
                if nxt is not None and len(nxt) == 0:
                    return cached                 # 满页且下一页空 → 未变
            # 指纹不符：现场精确重探（上界放宽 5 页）
            got = self._exact_total(tid, extend, upper=pc + 5)
            if got and got[1] > 0 and abs(got[1] - total) <= 2000:
                self._pagecount_cache[key] = got
                self.log("数量自愈: %s %s->%s" % (key, total, got[1]))
                return got
            return cached
        except Exception as e:
            self.log("校验异常(沿用缓存): %s" % str(e)[:60])
            return cached

    def _exact_total(self, tid, extend, upper):
        """二分探测精确的 (pagecount, total)，上界来自分类快照。"""
        def has(n):
            lst = self._crumb_page(tid, n, extend)
            if lst is None:
                return -1
            c = len(lst)
            if c == 0:                            # 空页二次复核防限流冒充
                time.sleep(0.4)
                lst2 = self._crumb_page(tid, n, extend)
                if lst2 is None:
                    return -1
                c = len(lst2)
            return c

        lo, hi = 1, max(1, int(upper))
        if has(hi) > 0:
            hi = hi * 2                           # 上界不够则翻倍兜底
        while lo + 1 < hi:
            mid = (lo + hi) // 2
            c = has(mid)
            if c < 0:
                return None
            if c == 0:
                hi = mid
            else:
                lo = mid
        last_n = has(lo)
        if last_n <= 0:
            return None
        return (lo, (lo - 1) * PAGE_SIZE + last_n)

    # ---------- 详情：全线路全剧集，顺序与网站一致 ----------
    def detailContent(self, ids):
        if not ids:
            return {"list": []}
        vid = str(ids[0])
        self._ensure_imghost()
        j = self._api("/api/video/detailv2?id=" + urllib.parse.quote(vid))
        data = (j or {}).get("data")
        if not isinstance(data, dict) or not data:
            return {"list": []}

        # 线路名：按 source_list_source 数组顺序；兼容把「常规线路」显示为「边下边播」
        src_groups = data.get("source_list_source") or []
        play_from_list, play_url_list = [], []
        for grp in src_groups:
            if not isinstance(grp, dict):
                continue
            name = re.sub(r"常规线路", "边下边播", str(grp.get("name") or ""))
            episodes = []
            for ep in (grp.get("source_list") or []):
                if not isinstance(ep, dict):
                    continue
                u = ep.get("url")
                if not u:
                    continue
                episodes.append("%s$%s" % (ep.get("source_name") or "", u))
            if episodes:
                play_from_list.append(name)
                play_url_list.append("#".join(episodes))
        # 站点无常规线路时上方已产出；若为空尝试 vip 线路兜底
        if not play_url_list:
            for grp in (data.get("vip_source_list_source") or []):
                if not isinstance(grp, dict):
                    continue
                eps = ["%s$%s" % (e.get("source_name") or "", e.get("url"))
                       for e in (grp.get("source_list") or []) if isinstance(e, dict) and e.get("url")]
                if eps:
                    play_from_list.append(str(grp.get("name") or ""))
                    play_url_list.append("#".join(eps))

        desc = str(data.get("description") or "")
        # 副标题（又名）：与网站 others_name 一致
        others = [str(x.get("value")) for x in (data.get("others_name") or [])
                  if isinstance(x, dict) and x.get("value")]
        vod = {
            "vod_id": str(data.get("id") or vid),
            "vod_name": data.get("title") or "",
            "vod_year": data.get("year") or "",
            "vod_area": data.get("area") or "",
            "vod_remarks": data.get("mask") or "",
            "vod_content": INTRO_PREFIX + desc,
            "vod_pic": self._pic(data.get("thumbnail") or data.get("tvimg")),
            "vod_play_from": "$$$".join(play_from_list),
            "vod_play_url": "$$$".join(play_url_list),
        }
        if others:
            vod["vod_sub"] = "/".join(others)
        return {"list": [vod]}

    # ---------- 搜索：实时；官方返回 total，按页翻 ----------
    def searchContent(self, key, quick, pg="1"):
        return self.searchContentPage(key, quick, pg)

    def searchContentPage(self, key, quick, pg="1"):
        page = int(pg) if str(pg).isdigit() else 1
        self._ensure_imghost()
        url = ("/api/v2/search/videoV2?key=%s&category_id=88&page=%s&pageSize=20"
               % (urllib.parse.quote(str(key)), page))
        j = self._api(url)
        videos = []
        for it in ((j or {}).get("data") or []):
            if not isinstance(it, dict):
                continue
            videos.append({
                "vod_id": str(it.get("id", "")),
                "vod_name": it.get("title") or "",
                "vod_pic": self._pic(it.get("thumbnail") or it.get("tvimg")),
                "vod_remarks": it.get("mask") or "",
            })
        return {"list": videos}

    # ---------- 播放：m3u8 直链直通；非直链加 P2P 协议前缀 ----------
    def playerContent(self, flag, id, vipFlags):
        url = str(id)
        # 与原 JS 源一致：只要不是 m3u8/mp4 直链，就加荐片 P2P 协议前缀
        if ".m3u8" not in url and ".mp4" not in url:
            url = "tvbox-xg:" + url
        return {
            "parse": 0,
            "play_url": url,
            "url": url,
            "header": UA,
        }

    # ---------- 生命周期 ----------
    def isVideoFormat(self, url):
        return ".m3u8" in str(url) or ".mp4" in str(url) or str(url).startswith("http")

    def manualVideoCheck(self):
        return False

    def destroy(self):
        try:
            self._pagecount_cache = {}
            self._verify_time = {}
        except Exception:
            pass

    def close(self):
        self.destroy()


if __name__ == "__main__":
    pass
