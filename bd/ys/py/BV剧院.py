# -*- coding: utf-8 -*-
"""
OK影视 / TVBox 源 —— o3auwo（站点 https://m.o3auwo.com）
适配壳：OK影视（TVBox 家族，裸类 Spider，无继承、无第三方依赖）
接口：实测通过的 /api/mw-movie/* 匿名接口
鉴权头：sign = sha1(md5(signStr))、t = 毫秒时间戳、deviceId = UUID4、authorization = ""（游客）
signStr：query 按 key 升序 k=v&k=v（剔除空值）+ &key=<signKey>&t=<t>；无参数时 key=<signKey>&t=<t>
播放：v2/video/episode/url 实时取链，parse=0 直链（m3u8 无 AES 加密，auth_key/whip/sign 绑定设备出口 IP）
"""

import hashlib
import json
import re
import time
import uuid

try:
    import requests
except Exception:  # 壳内无 requests 时回退 urllib
    requests = None

try:
    from urllib.parse import urlencode
    from urllib.request import Request, urlopen
except Exception:
    from urllib import urlencode
    from urllib2 import Request, urlopen


class Spider(object):
    # ---------------- 基础配置 ----------------
    HOST = "https://m.o3auwo.com"
    API = HOST + "/api/mw-movie"
    SIGN_KEY = "cb808529bae6b6be45ecfab29a4889bc"
    UA = ("Mozilla/5.0 (Linux; Android 12; SM-G975F) AppleWebKit/537.36 "
          "(KHTML, like Gecko) Chrome/124.0.0.0 Mobile Safari/537.36")
    TIMEOUT = 12
    PAGE_SIZE = 20
    IMG_JPG = True          # 封面转 JPG，兼容不支持 webp 的老电视盒
    IMG_HOSTS = ("obs.3688baihuo.com",)

    # 一级分类（体育直播走斗球赛事链路，与点播接口分离）
    CLASSES = [
        {"type_id": "1", "type_name": "电影"},
        {"type_id": "2", "type_name": "电视剧"},
        {"type_id": "3", "type_name": "综艺"},
        {"type_id": "4", "type_name": "动漫"},
        {"type_id": "88", "type_name": "短剧"},
        {"type_id": "sports", "type_name": "体育直播"},
    ]

    # ---------------- 体育直播（斗球赛事） ----------------
    SPORTS_PAGE = HOST + "/sports"
    SPORTS_HOST = "https://www.sujijwp.com"
    SPORTS_REFERER = HOST + "/"
    SPORTS_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                 "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")
    SPORTS_TTL = 120       # 赛事列表缓存秒数
    SPORTS_MAIN = ("chaojiumq",)   # 主 CDN，优先排在前面

    # 三档清晰度线路（接口 resolution 1080/720/480）
    LINES = [("蓝光", 1080), ("高清", 720), ("标清", 480)]

    def __init__(self):
        self.device_id = str(uuid.uuid4())
        self._filters = {}
        self._nid_vid = {}
        self._home_cache = []
        self._sports_cache = []
        self._sports_ts = 0

    # ---------------- 壳生命周期 ----------------
    def getDependence(self):
        return []

    def init(self, extend=""):
        try:
            if isinstance(extend, dict):
                self.device_id = str(extend.get("deviceId") or self.device_id)
        except Exception:
            pass
        return self

    def destroy(self):
        return None

    def manualVideoCheck(self):
        return False

    def action(self, action):
        return {"code": 0, "msg": "ok"}

    def isVideoFormat(self, url):
        u = (url or "").lower()
        return ".m3u8" in u or ".mp4" in u or ".flv" in u

    def localProxy(self, param):
        return param

    # ---------------- 网络层 ----------------
    def _sign(self, params, t):
        q = "&".join("%s=%s" % (k, params[k]) for k in sorted(params)
                     if params[k] is not None and str(params[k]) != "")
        raw = (q + "&key=%s&t=%s" % (self.SIGN_KEY, t)) if q else ("key=%s&t=%s" % (self.SIGN_KEY, t))
        return hashlib.sha1(hashlib.md5(raw.encode("utf-8")).hexdigest().encode("utf-8")).hexdigest()

    def _request(self, path, params=None):
        """GET 签名请求，返回 data 字段；失败/异常一律返回 None"""
        params = dict(params or {})
        params = dict((k, v) for k, v in params.items() if v is not None and str(v) != "")
        for _ in range(2):
            t = str(int(time.time() * 1000))
            headers = {
                "User-Agent": self.UA,
                "Accept": "application/json, text/plain, */*",
                "Content-Type": "application/x-www-form-urlencoded",
                "Referer": self.HOST + "/",
                "sign": self._sign(params, t),
                "t": t,
                "deviceId": self.device_id,
                "authorization": "",
            }
            url = self.API + path + (("?" + urlencode(params)) if params else "")
            try:
                if requests is not None:
                    text = requests.get(url, headers=headers, timeout=self.TIMEOUT).text
                else:
                    text = urlopen(Request(url, headers=headers), timeout=self.TIMEOUT).read().decode("utf-8", "ignore")
                res = json.loads(text)
                if str(res.get("code")) == "200":
                    return res.get("data")
            except Exception:
                time.sleep(0.3)
        return None

    # ---------------- 字段映射 ----------------
    def _pic(self, url):
        url = url or ""
        if not self.IMG_JPG or not url or "?" in url:
            return url
        for host in self.IMG_HOSTS:
            if host in url:
                return url + "?x-oss-process=image/format,jpg"
        return url

    def _item(self, it):
        if not isinstance(it, dict):
            return None
        vid = it.get("vodId")
        if vid is None:
            return None
        remarks = it.get("vodRemarks") or it.get("vodVersion") or it.get("vodSerial") or ""
        return {
            "vod_id": str(vid),
            "vod_name": it.get("vodName") or "",
            "vod_pic": self._pic(it.get("vodPic")),
            "vod_remarks": str(remarks),
        }

    def _list(self, data, limit=None):
        out, seen = [], set()
        for it in ((data or {}).get("list") or []):
            v = self._item(it)
            if not v or v["vod_id"] in seen:
                continue
            seen.add(v["vod_id"])
            out.append(v)
            if limit and len(out) >= limit:
                break
        return out

    # ---------------- 首页 ----------------
    def _build_filters(self):
        """一次性拉取各一级分类的筛选字典（地区/年份/语言/排序）"""
        if self._filters:
            return self._filters
        data = self._request("/anonymous/v1/get/filer/list")
        valid = set(c["type_id"] for c in self.CLASSES)
        result = {}
        if isinstance(data, dict):
            for tid, node in data.items():
                if str(tid) not in valid or not isinstance(node, dict):
                    continue
                groups = []
                for key, label, field in (
                    ("area", "地区", "districtList"),
                    ("year", "年份", "yearList"),
                    ("lang", "语言", "languageList"),
                ):
                    vals = [{"n": "全部", "v": ""}]
                    for v in (node.get(field) or []):
                        txt = v.get("itemText")
                        if txt:
                            vals.append({"n": str(txt), "v": str(txt)})
                    if len(vals) > 1:
                        groups.append({"key": key, "name": label, "value": vals})
                groups.append({"key": "sortBy", "name": "排序", "value": [
                    {"n": "默认", "v": ""},
                    {"n": "最新", "v": "1"},
                    {"n": "评分", "v": "2"},
                    {"n": "时间", "v": "3"},
                ]})
                result[str(tid)] = groups
        if result:
            self._filters = result
        return result

    def _home_items(self):
        if self._home_cache:
            return self._home_cache
        data = self._request("/anonymous/v1/home/all/list", {"clientType": 1, "pageNum": 1})
        out, seen = [], set()
        if isinstance(data, dict):
            keys = ("homeNewMoviePageData", "homeManagerPageData", "newestTvPageData",
                    "homeBroadcastPageData", "newestVarietyPageData", "newestCartoonPageData",
                    "newestShortTvPageData", "homeTrailerPageData", "videoData")
            for key in keys:
                node = data.get(key)
                if not isinstance(node, dict):
                    continue
                for it in (node.get("list") or []):
                    v = self._item(it)
                    if not v or v["vod_id"] in seen:
                        continue
                    seen.add(v["vod_id"])
                    out.append(v)
                    if len(out) >= 60:
                        break
                if len(out) >= 60:
                    break
        if out:
            self._home_cache = out
        return out

    SPORTS_FILTERS = [
        {"key": "status", "name": "状态", "value": [
            {"n": "全部", "v": ""},
            {"n": "直播中", "v": "直播中"},
            {"n": "未开赛", "v": "未开赛"},
        ]},
        {"key": "sport", "name": "球类", "value": [
            {"n": "全部", "v": ""},
            {"n": "篮球", "v": "篮球"},
            {"n": "足球", "v": "足球"},
        ]},
    ]

    def homeContent(self, filter):
        try:
            filters = self._build_filters()
        except Exception:
            filters = {}
        filters = dict(filters or {})
        filters["sports"] = self.SPORTS_FILTERS
        list_ = []
        try:
            list_ = self._home_items()[:40]
        except Exception:
            pass
        return {"class": self.CLASSES, "filters": filters, "list": list_}

    def homeVideoContent(self):
        try:
            return {"list": self._home_items()[:30]}
        except Exception:
            return {"list": []}

    # ---------------- 分类 ----------------
    def categoryContent(self, tid, pg, filter, extend):
        try:
            page = int(pg)
        except Exception:
            page = 1
        if page < 1:
            page = 1
        extend = extend if isinstance(extend, dict) else {}
        if str(tid) == "sports":
            return self._sports_category(page, extend)
        params = {"type1": tid, "pageNum": page, "pageSize": self.PAGE_SIZE}
        for key in ("area", "year", "lang", "sortBy"):
            val = extend.get(key)
            if val is not None and str(val) != "":
                params[key] = val
        data = self._request("/anonymous/video/list", params)
        out = self._list(data)
        total = int((data or {}).get("totalCount") or 0)
        pages = int((data or {}).get("totalPage") or 0) or 1
        return {"list": out, "page": page, "pagecount": pages,
                "limit": self.PAGE_SIZE, "total": total}

    # ---------------- 搜索 ----------------
    def _relevance(self, out, key):
        """过滤接口无命中时返回的推荐兜底数据"""
        kk = re.sub(r"\s+", "", key or "").lower()
        if not kk:
            return out
        hit = []
        for it in out:
            name = (it.get("vod_name") or "").lower()
            if kk in name:
                hit.append(it)
                continue
            frag = [kk[i:i + 2] for i in range(len(kk) - 1)]
            if frag and any(f and f in name for f in frag):
                hit.append(it)
        return hit

    def searchContent(self, key, quick=False, pg="1"):
        try:
            page = int(pg)
        except Exception:
            page = 1
        if page < 1:
            page = 1
        data = self._request("/anonymous/video/searchByWordPageable",
                             {"keyword": key, "pageNum": page, "pageSize": self.PAGE_SIZE})
        raw = self._list(data)
        out = self._relevance(raw, key)
        total = int((data or {}).get("totalCount") or 0)
        pages = int((data or {}).get("totalPage") or 0) or 1
        if not out and raw:
            # 全为推荐兜底，视为无结果
            return {"list": [], "page": page, "pagecount": 1, "limit": self.PAGE_SIZE, "total": 0}
        return {"list": out, "page": page, "pagecount": pages,
                "limit": self.PAGE_SIZE, "total": total}

    # ---------------- 体育直播：赛事列表 ----------------
    def _get_text(self, url, ua=None, referer=None):
        """抓取 HTML 文本，失败返回空串"""
        headers = {"User-Agent": ua or self.UA, "Accept": "*/*"}
        if referer:
            headers["Referer"] = referer
        try:
            if requests is not None:
                return requests.get(url, headers=headers, timeout=self.TIMEOUT).text
            return urlopen(Request(url, headers=headers), timeout=self.TIMEOUT).read().decode("utf-8", "ignore")
        except Exception:
            return ""

    def _flight_json(self, html, key):
        """从 Next.js flight 数据中取出指定 key 的 JSON 对象"""
        if not html:
            return None
        chunks = re.findall(r'self\.__next_f\.push\(\[1,"(.+?)"\]\)', html, re.S)
        if not chunks:
            return None
        text = ""
        for c in chunks:
            try:
                text += json.loads('"' + c + '"')
            except Exception:
                pass
        i = text.find('"%s"' % key)
        if i < 0:
            return None
        j = text.find("{", i)
        if j < 0:
            return None
        depth = 0
        for k in range(j, len(text)):
            ch = text[k]
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(text[j:k + 1])
                    except Exception:
                        return None
        return None

    def _sports_items(self, force=False):
        """抓 /sports 页内联赛事数据；直播中赛事排前"""
        now = int(time.time())
        if not force and self._sports_cache and now - self._sports_ts < self.SPORTS_TTL:
            return self._sports_cache
        html = self._get_text(self.SPORTS_PAGE, ua=self.UA, referer=self.SPORTS_REFERER)
        obj = self._flight_json(html, "initialSchedule")
        if not obj:
            # 桌面 UA 返回的页面结构不同，兜底再试一次
            html = self._get_text(self.SPORTS_PAGE, ua=self.SPORTS_UA, referer=self.SPORTS_REFERER)
            obj = self._flight_json(html, "initialSchedule")
        obj = obj or {}
        raw = []
        for it in (obj.get("matches") or []):
            if isinstance(it, dict):
                raw.append(it)
        for it in (obj.get("featured") or []):
            if isinstance(it, dict):
                raw.append(it)
        out, seen = [], set()
        for it in raw:
            mid = it.get("matchId")
            if mid is None or str(mid) in seen:
                continue
            seen.add(str(mid))
            sport = it.get("sport") or ""
            sport_id = 1 if sport == "football" else 2
            home = (it.get("home") or {}).get("name") or ""
            away = (it.get("away") or {}).get("name") or ""
            if not (home and away):
                continue
            status = it.get("status") or ""
            tm = it.get("time") or ""
            out.append({
                "matchId": str(mid),
                "sportId": sport_id,
                "sport": "足球" if sport_id == 1 else "篮球",
                "league": it.get("league") or "",
                "home": home,
                "away": away,
                "time": tm,
                "status": status,
                "label": it.get("progress") or it.get("statusLabel") or "",
                "pic": (it.get("home") or {}).get("badge") or "",
                "live": 1 if status == "live" else 0,
            })
        out.sort(key=lambda x: (0 if x["live"] else 1, x["time"]))
        if out:
            self._sports_cache = out
            self._sports_ts = now
        return out

    def _sports_category(self, page, extend):
        items = self._sports_items()
        sport = str(extend.get("sport") or "")
        status = str(extend.get("status") or "")
        data = items
        if sport:
            data = [x for x in data if x["sport"] == sport]
        if status == "直播中":
            data = [x for x in data if x["live"]]
        elif status == "未开赛":
            data = [x for x in data if not x["live"]]
        total = len(data)
        start = (page - 1) * self.PAGE_SIZE
        out = []
        for x in data[start:start + self.PAGE_SIZE]:
            label = x["label"] or (x["time"][5:16] if x["time"] else "")
            remark = (x["league"] + " " + label).strip()
            out.append({
                "vod_id": "sp_%s_%d" % (x["matchId"], x["sportId"]),
                "vod_name": "%s vs %s" % (x["home"], x["away"]),
                "vod_pic": self._pic(x["pic"]),
                "vod_remarks": remark,
            })
        pages = ((total + self.PAGE_SIZE - 1) // self.PAGE_SIZE) if total else 1
        return {"list": out, "page": page, "pagecount": pages,
                "limit": self.PAGE_SIZE, "total": total}

    # ---------------- 体育直播：流地址 ----------------
    def _sports_streams(self, match_id, sport_id):
        """实时抓赛事页取 m3u8 直链（txSecret 有时效，不做缓存）"""
        url = "%s/score-detail/live?matchId=%s&sportId=%s" % (self.SPORTS_HOST, match_id, sport_id)
        html = self._get_text(url, ua=self.SPORTS_UA, referer=self.SPORTS_HOST + "/")
        if not html:
            return []
        html = html.replace("\\u0026", "&").replace("&amp;", "&")
        found = re.findall(r'https?://[^\s"\'\\<>()]+?\.m3u8\?[^\s"\'\\<>()]*', html)
        urls, seen = [], set()
        for u in found:
            if u in seen:
                continue
            seen.add(u)
            urls.append(u)
        main = [u for u in urls if any(h in u for h in self.SPORTS_MAIN)]
        other = [u for u in urls if u not in main]
        streams = []
        for u in main:
            if "hd-en" in u:
                name = "英文解说"
            elif "hd-zh" in u:
                name = "中文解说"
            else:
                name = "主线路"
            streams.append((name, u))
        for i, u in enumerate(other):
            streams.append(("备用线路" if len(other) == 1 else "备用线路%d" % (i + 1), u))
        return streams

    def _sports_detail(self, vod_id):
        nums = re.findall(r"\d+", vod_id)
        if len(nums) < 2:
            return {"list": []}
        mid, sid = nums[0], nums[1]
        info = None
        for x in self._sports_items():
            if x["matchId"] == mid:
                info = x
                break
        streams = self._sports_streams(mid, sid)
        name = "%s vs %s" % (info["home"], info["away"]) if info else "赛事 %s" % mid
        if len(streams) > 1:
            play_from = "$$$".join(n for n, _ in streams)
            play_url = "$$$".join("%s$sp_%s_%s_%d" % (n, mid, sid, i) for i, (n, _) in enumerate(streams))
        elif streams:
            play_from = "体育直播"
            play_url = "直播$sp_%s_%s_0" % (mid, sid)
        else:
            play_from = "体育直播"
            play_url = "暂无可播线路$sp_%s_%s_-1" % (mid, sid)
        if info:
            state = info["label"] or info["time"]
            tip = "说明：赛事直播由上游第三方提供，开赛前后线路可能调整，播放失败请稍后重试。"
            if not streams:
                tip = "说明：本场次上游暂未开放可播线路（部分场次只提供受限线路），开赛后或稍后重试可能恢复。"
            content = "%s %s\n%s vs %s\n开赛时间：%s\n当前状态：%s\n%s" % (
                info["sport"], info["league"], info["home"], info["away"], info["time"], state, tip)
            pic = self._pic(info["pic"])
            remarks = (info["league"] + " " + state).strip()
            year = info["time"][:4] if info["time"] else ""
        else:
            content = "赛事信息获取失败，请返回列表重试。"
            pic, remarks, year = "", "", ""
        vod = {
            "vod_id": vod_id,
            "vod_name": name,
            "vod_pic": pic,
            "type_name": "体育直播",
            "vod_year": year,
            "vod_area": "",
            "vod_lang": "",
            "vod_remarks": remarks,
            "vod_actor": "",
            "vod_director": "",
            "vod_content": content,
            "vod_play_from": play_from,
            "vod_play_url": play_url,
        }
        return {"list": [vod]}

    def _sports_play(self, ids):
        nums = re.findall(r"\d+", ids)
        if len(nums) < 3:
            return {"parse": 0, "playUrl": "", "url": "", "jx": 0}
        mid, sid, idx = nums[0], nums[1], int(nums[2])
        streams = self._sports_streams(mid, sid)
        if not streams or idx < 0:
            return {"parse": 0, "playUrl": "", "url": "", "jx": 0}
        if idx >= len(streams):
            idx = 0
        return {
            "parse": 0,
            "playUrl": "",
            "url": streams[idx][1],
            "header": {"User-Agent": self.SPORTS_UA, "Referer": self.SPORTS_HOST + "/"},
            "jx": 0,
        }

    # ---------------- 详情 ----------------
    def detailContent(self, ids):
        ids = ids if isinstance(ids, (list, tuple)) else [ids]
        raw_id = str(ids[0] if ids else "")
        if raw_id.startswith("sp_"):
            return self._sports_detail(raw_id)
        vod_id = (re.findall(r"\d+", raw_id) or [""])[0]
        if not vod_id:
            return {"list": []}
        data = self._request("/anonymous/video/detail", {"id": vod_id})
        if not isinstance(data, dict):
            return {"list": []}

        episodes = [e for e in (data.get("episodeList") or []) if isinstance(e, dict) and e.get("nid") is not None]
        if not episodes:
            return {"list": []}

        single = len(episodes) == 1
        play_list = []
        for idx, ep in enumerate(episodes):
            nid = str(ep.get("nid"))
            name = ep.get("name") or ""
            if single or not name:
                name = "正片" if single else ("第%d集" % (idx + 1))
            self._nid_vid[nid] = vod_id
            play_list.append("%s$%s@%s" % (name, vod_id, nid))

        play_url = "$$$".join("#".join(play_list) for _ in self.LINES)
        play_from = "$$$".join(name for name, _ in self.LINES)

        content = data.get("vodContent") or ""
        content = re.sub(r"<[^>]+>", "", content).replace("&nbsp;", " ").strip()

        vod = {
            "vod_id": vod_id,
            "vod_name": data.get("vodName") or "",
            "vod_pic": self._pic(data.get("vodPic")),
            "type_name": data.get("typeName") or data.get("vodClass") or "",
            "vod_year": str(data.get("vodYear") or ""),
            "vod_area": data.get("vodArea") or "",
            "vod_lang": data.get("vodLang") or "",
            "vod_remarks": str(data.get("vodRemarks") or data.get("vodVersion") or ""),
            "vod_actor": data.get("vodActor") or "",
            "vod_director": data.get("vodDirector") or "",
            "vod_content": content,
            "vod_play_from": play_from,
            "vod_play_url": play_url,
        }
        return {"list": [vod]}

    # ---------------- 播放 ----------------
    def playerContent(self, flag, ids, vipFlags=None):
        if str(ids or "").startswith("sp_"):
            return self._sports_play(str(ids))
        nums = re.findall(r"\d+", str(ids or ""))
        vid, nid = "", ""
        if len(nums) >= 2:
            vid, nid = nums[0], nums[1]
        elif len(nums) == 1:
            nid = nums[0]
            vid = self._nid_vid.get(nid, "")
        if not (vid and nid):
            return {"parse": 0, "playUrl": "", "url": "", "jx": 0}

        data = self._request("/anonymous/v2/video/episode/url",
                             {"clientType": 1, "id": vid, "nid": nid})
        lines = [x for x in ((data or {}).get("list") or []) if isinstance(x, dict) and x.get("url")]
        if not lines:
            return {"parse": 0, "playUrl": "", "url": "", "jx": 0}

        want = 0
        for name, res in self.LINES:
            if name == str(flag or "").strip():
                want = res
                break
        pick = None
        if want:
            for it in lines:
                try:
                    if int(it.get("resolution") or 0) == want:
                        pick = it
                        break
                except Exception:
                    continue
        if pick is None:
            try:
                lines.sort(key=lambda x: int(x.get("resolution") or 0), reverse=True)
            except Exception:
                pass
            pick = lines[0]

        return {
            "parse": 0,
            "playUrl": "",
            "url": pick.get("url"),
            "header": {"User-Agent": self.UA},
            "jx": 0,
        }
