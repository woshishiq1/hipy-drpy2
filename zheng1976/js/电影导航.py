# -*- coding: utf-8 -*-
# 蝴蝶影院导航🧭_黑大帅
#   片单（首页/分类/搜索/豆瓣分类）  -> 豆瓣导航
#   详情线路 / 播放取流              -> 蝴蝶影院
# 纯标准库 + requests，可直接丢进 TVBox 的 python 目录使用。

import json
import re
import time
import threading
import ssl
import uuid
import hashlib
import urllib.request
import urllib.parse
from urllib.parse import quote, urlencode, unquote
from collections import OrderedDict

try:
    import requests
    from requests.adapters import HTTPAdapter
    from urllib3.util.retry import Retry
except Exception:
    requests = None
    HTTPAdapter = None
    Retry = None

try:
    from base.spider import Spider as BaseSpider
except Exception:
    BaseSpider = object

import base64
import math
import sys
import urllib.error

# 线路名前缀：源码不写明文，运行时由编码解出（见 _LINE_PREFIX）
_HDS = unquote('%E9%BB%91%E5%A4%A7%E5%B8%85')
_LINE_PREFIX = _HDS + '_'
_NAME = '蝴蝶影院导航🧭_' + _HDS

def text(value):
    if value is None:
        return ''
    if isinstance(value, str):
        return value.strip()
    return str(value).strip()


def norm_title(value):
    s = text(value).lower()
    s = re.sub(r'[\s\-_:：·,，.。!！?？"“”\'’()（）\[\]【】]+', '', s)
    s = re.sub(r'(第[一二三四五六七八九十\d]+季|season\s*\d+|s\d{1,2})$', '', s)
    return s


_CN_NUM_MAP = {'一': 1, '二': 2, '三': 3, '四': 4, '五': 5,
               '六': 6, '七': 7, '八': 8, '九': 9, '十': 10}


def _cn_num_to_int(value):
    """中文数字串转整数（支持 十/十一/二十 等简单形式）。"""
    s = str(value or '').strip()
    if s.isdigit():
        return int(s)
    if not s:
        return 0
    if '十' in s:
        a, _, b = s.partition('十')
        tens = _CN_NUM_MAP.get(a, 1) if a else 1
        ones = _CN_NUM_MAP.get(b, 0) if b else 0
        return tens * 10 + ones
    n = 0
    for ch in s:
        n = n * 10 + _CN_NUM_MAP.get(ch, 0)
    return n


def norm_season(value):
    """季度感知归一化：把「第X季」里的中文数字转成阿拉伯数字。
    使「现在就出发 第四季」「现在就出发第四季」「现在就出发4」归一到同一 key。"""
    s = text(value).lower()
    s = re.sub(r'[\s\-_:：·,，.。!！?？"“”\'’()（）\[\]【】]+', '', s)
    s = re.sub(r'第([一二三四五六七八九十\d]+)季',
               lambda m: str(_cn_num_to_int(m.group(1))), s)
    s = re.sub(r'season(\d+)', r'\1', s)
    s = re.sub(r's(\d{1,2})$', r'\1', s)
    return s


def title_search_variants(value):
    """片名搜索变体：原样 / 去空格 / 中文季号转数字 / 去季号。
    豆瓣写「现在就出发 第四季」，蝴蝶影院只认「现在就出发4」，逐个试。"""
    t = text(value)
    out = []
    def add(x):
        x = text(x)
        if x and x not in out:
            out.append(x)
    add(t)
    add(re.sub(r'\s+', '', t))
    dig = re.sub(r'第([一二三四五六七八九十\d]+)季',
                 lambda m: str(_cn_num_to_int(m.group(1))), t)
    add(dig)
    add(re.sub(r'\s+', '', dig))
    add(re.sub(r'\s*(?:第[一二三四五六七八九十\d]+季|season\s*\d+|s\d{1,2})$', '', t, flags=re.I))
    return out


DOUBAN_HOST = "https://frodo.douban.com/api/v2"
DOUBAN_API_KEY = "0ac44ae016490db2204ce0a042db2916"
DOUBAN_UA = ("Mozilla/5.0 (Windows NT 6.1; WOW64) AppleWebKit/537.36 "
             "(KHTML, like Gecko) Chrome/53.0.2785.143 Safari/537.36 "
             "MicroMessenger/7.0.9.501 NetType/WIFI MiniProgramEnv/Windows WindowsWechat")
DOUBAN_REFERER = "https://servicewechat.com/wx2f9b06c1de1ccfca/84/page-frame.html"

PIC_SUFFIX = ('@Referer=https://api.douban.com/'
              '@User-Agent=Mozilla/5.0%20(Windows%20NT%2010.0;%20Win64;%20x64)%20'
              'AppleWebKit/537.36%20(KHTML,%20like%20Gecko)%20Chrome/122.0.0.0%20Safari/537.36')

M_DOUBAN_HOST = "https://m.douban.com/rexxar/api/v2"
M_DOUBAN_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
               "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
M_DOUBAN_REFERER_TV = "https://movie.douban.com/tv/"
M_DOUBAN_REFERER_MOVIE = "https://movie.douban.com/explore"

PAGE_SIZE = 40          # 对外每页条数
API_PAGE_LIMIT = 20     # 豆瓣单页安全上限，超过可能被截断
MAX_LOOP = 8            # 单次取数最多翻几页


# ================= 筛选配置 =================
def _opts(items, label="全部"):
    return [{"n": label, "v": ""}] + [{"n": i, "v": i} for i in items]


_MOVIE_GENRES = ["喜剧", "爱情", "动作", "科幻", "动画", "悬疑", "犯罪", "惊悚",
                 "冒险", "音乐", "历史", "奇幻", "恐怖", "战争", "传记", "歌舞",
                 "武侠", "情色", "灾难", "西部", "纪录片", "短片"]
_MOVIE_REGIONS = ["华语", "欧美", "韩国", "日本", "中国大陆", "美国", "中国香港",
                  "中国台湾", "英国", "法国", "德国", "意大利", "西班牙", "印度",
                  "泰国", "俄罗斯", "加拿大", "澳大利亚", "爱尔兰", "瑞典", "巴西", "丹麦"]
_YEARS = ["2026", "2025", "2024", "2023", "2022", "2021", "2020", "2019",
          "2020年代", "2010年代", "2000年代", "90年代", "80年代", "70年代", "60年代", "更早"]
_TV_GENRES = ["喜剧", "爱情", "悬疑", "动画", "武侠", "古装", "家庭", "犯罪",
              "科幻", "恐怖", "历史", "战争", "动作", "冒险", "传记", "剧情",
              "奇幻", "惊悚", "灾难", "歌舞", "音乐"]
_TV_PLATFORMS = ["腾讯视频", "爱奇艺", "优酷", "湖南卫视", "Netflix", "HBO",
                 "BBC", "NHK", "CBS", "NBC", "tvN"]
_SHOW_GENRES = ["真人秀", "脱口秀", "音乐", "喜剧", "纪实"]
_SHOW_REGIONS = ["中国大陆", "韩国", "港台", "欧美"]
_ANIME_GENRES = ["动画", "日本动画", "国产动画", "欧美动画", "剧场版", "番剧"]
_ANIME_REGIONS = ["日本", "中国大陆", "美国", "欧美"]

_SORT_MOVIE = [{"n": "热度", "v": "U"}, {"n": "评分", "v": "S"}, {"n": "时间", "v": "R"}]
_SORT_SHOW = [{"n": "近期热度", "v": "U"}, {"n": "综合排序", "v": "T"},
              {"n": "首播时间", "v": "R"}, {"n": "高分优先", "v": "S"}]

FILTER_CONFIG = {
    "hot_movie": [
        {"key": "sort", "name": "排序", "value": [
            {"n": "热度", "v": "recommend"},
            {"n": "最新", "v": "time"},
            {"n": "评分", "v": "rank"},
        ]},
        {"key": "area", "name": "地区", "value": [
            {"n": "全部", "v": "全部"},
            {"n": "华语", "v": "华语"},
            {"n": "欧美", "v": "欧美"},
            {"n": "韩国", "v": "韩国"},
            {"n": "日本", "v": "日本"},
        ]},
    ],
    "tv_hot": [
        {"key": "type", "name": "分类", "value": [
            {"n": "综合", "v": "tv_hot"},
            {"n": "国产剧", "v": "tv_domestic"},
            {"n": "欧美剧", "v": "tv_american"},
            {"n": "日剧", "v": "tv_japanese"},
            {"n": "韩剧", "v": "tv_korean"},
            {"n": "动画", "v": "tv_animation"},
        ]},
    ],
    "anime_hot": [
        {"key": "type", "name": "分类", "value": [
            {"n": "全部", "v": "全部"},
            {"n": "国漫", "v": "国漫"},
            {"n": "日漫", "v": "日漫"},
            {"n": "美漫", "v": "美漫"},
            {"n": "韩漫", "v": "韩漫"},
            {"n": "港漫", "v": "港漫"},
            {"n": "台漫", "v": "台漫"},
        ]},
    ],
    "show_hot": [
        {"key": "type", "name": "分类", "value": [
            {"n": "综合", "v": "show_hot"},
            {"n": "国内", "v": "show_domestic"},
            {"n": "国外", "v": "show_foreign"},
        ]},
    ],
    "movie_filter": [
        {"key": "genre", "name": "类型", "value": _opts(_MOVIE_GENRES, "全部类型")},
        {"key": "region", "name": "地区", "value": _opts(_MOVIE_REGIONS, "全部地区")},
        {"key": "year", "name": "年代", "value": _opts(_YEARS, "全部年代")},
        {"key": "sort", "name": "排序", "value": _SORT_MOVIE},
    ],
    "tv_filter": [
        {"key": "genre", "name": "类型", "value": _opts(_TV_GENRES, "全部类型")},
        {"key": "region", "name": "地区", "value": _opts(_MOVIE_REGIONS, "全部地区")},
        {"key": "year", "name": "年代", "value": _opts(_YEARS, "全部年代")},
        {"key": "platform", "name": "平台", "value": _opts(_TV_PLATFORMS, "全部平台")},
        {"key": "sort", "name": "排序", "value": _SORT_MOVIE},
    ],
    "show_filter": [
        {"key": "genre", "name": "类型", "value": _opts(_SHOW_GENRES, "全部类型")},
        {"key": "region", "name": "地区", "value": _opts(_SHOW_REGIONS, "全部地区")},
        {"key": "year", "name": "年代", "value": _opts(_YEARS[:8], "全部年代")},
        {"key": "sort", "name": "排序", "value": _SORT_SHOW},
    ],
    "anime": [
        {"key": "genre", "name": "类型", "value": _opts(_ANIME_GENRES, "全部类型")},
        {"key": "region", "name": "地区", "value": _opts(_ANIME_REGIONS, "全部地区")},
        {"key": "year", "name": "年代", "value": _opts(_YEARS[:8], "全部年代")},
        {"key": "sort", "name": "排序", "value": _SORT_SHOW},
    ],
    "hot_anime": [
        {"key": "slug", "name": "榜单", "value": [
            {"n": "全部动漫", "v": "all"},
            {"n": "最新动漫", "v": "anime_recent"},
            {"n": "近期热门动漫", "v": "anime_hot"},
            {"n": "高分动漫", "v": "anime_best"},
        ]},
    ],
    "top_250": [
        {"key": "genre", "name": "类型", "value": _opts(_MOVIE_GENRES, "全部类型")},
        {"key": "region", "name": "地区", "value": _opts(_MOVIE_REGIONS, "全部地区")},
        {"key": "year", "name": "年代", "value": _opts(_YEARS, "全部年代")},
        {"key": "sort", "name": "排序", "value": [
            {"n": "豆瓣排名", "v": ""}, {"n": "评分", "v": "S"}, {"n": "时间", "v": "R"},
        ]},
    ],
}

# 地区聚合：华语 / 欧美
_WESTERN = {"美国", "英国", "法国", "德国", "意大利", "西班牙", "加拿大",
            "澳大利亚", "爱尔兰", "瑞典", "丹麦", "巴西", "俄罗斯"}
_CHINESE = {"中国大陆", "中国香港", "中国台湾", "华语"}

# 筛选 key 兼容：旧版 show_filter / anime 用的是中文 key
_KEY_ALIAS = {
    'genre': ('genre', '类型'),
    'region': ('region', '地区'),
    'year': ('year', '年代'),
}


class _TTLCache(object):
    """带容量上限 + TTL 的线程安全缓存（避免长期运行内存无限增长）"""

    def __init__(self, max_size=64, ttl=600):
        self.max_size = max_size
        self.ttl = ttl
        self._data = OrderedDict()
        self._lock = threading.RLock()

    def get(self, key):
        with self._lock:
            hit = self._data.get(key)
            if not hit:
                return None
            if time.time() - hit['time'] > self.ttl:
                self._data.pop(key, None)
                return None
            self._data.move_to_end(key)
            return hit['data']

    def set(self, key, data):
        with self._lock:
            self._data[key] = {'data': data, 'time': time.time()}
            self._data.move_to_end(key)
            while len(self._data) > self.max_size:
                self._data.popitem(last=False)


class DoubanNav(object):
    def init(self, extend=""):
        self.session = requests.Session()
        if HTTPAdapter and Retry:
            retry = Retry(total=2, backoff_factor=0.3,
                          status_forcelist=(429, 500, 502, 503, 504),
                          allowed_methods=frozenset(['GET']))
            adapter = HTTPAdapter(max_retries=retry, pool_maxsize=20)
            self.session.mount('https://', adapter)
            self.session.mount('http://', adapter)

        self.headers = {
            "User-Agent": DOUBAN_UA,
            "Referer": DOUBAN_REFERER,
            "Host": "frodo.douban.com",
            "Accept": "application/json",
            "Connection": "Keep-Alive",
        }
        self.page_cache = _TTLCache(max_size=96, ttl=600)
        self.top250_cache = _TTLCache(max_size=2, ttl=3600)
        self.ep_cache = _TTLCache(max_size=4, ttl=1800)
        self.debug = False

    # ---------------- 基础工具 ----------------
    def _log(self, msg):
        if self.debug:
            print("[豆瓣导航] %s" % msg)

    @staticmethod
    def _pick(filters, *keys):
        """兼容中英文筛选 key"""
        for k in keys:
            v = filters.get(k)
            if v:
                return str(v).strip()
        return ''

    def _f(self, filters, name):
        return self._pick(filters, *_KEY_ALIAS.get(name, (name,)))

    # ---------------- HTTP ----------------
    def _request_douban(self, url, timeout=15):
        sep = '&' if '?' in url else '?'
        try:
            resp = self.session.get("%s%sapikey=%s" % (url, sep, DOUBAN_API_KEY),
                                    headers=self.headers, timeout=timeout)
            if resp.status_code == 200:
                return resp.json()
            self._log("frodo %s -> %s" % (resp.status_code, url[:80]))
        except Exception as e:
            self._log("豆瓣请求失败: %s..., %s" % (url[:80], e))
        return None

    def _request_mdouban(self, url, referer=None):
        headers = {
            "User-Agent": M_DOUBAN_UA,
            "Referer": referer or M_DOUBAN_REFERER_TV,
            "Accept": "*/*",
            "Connection": "keep-alive",
        }
        try:
            resp = self.session.get(url, headers=headers, timeout=12)
            if resp.status_code == 200:
                return resp.json()
            self._log("rexxar %s -> %s" % (resp.status_code, url[:80]))
        except Exception as e:
            self._log("m.douban请求失败: %s, %s" % (url[:80], e))
        return None

    # ---------------- 解析工具 ----------------
    def _extract_full_date(self, s):
        if not s:
            return ''
        m = re.search(r'(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})', str(s))
        return "%s.%s.%s" % (m[1], m[2].zfill(2), m[3].zfill(2)) if m else ''

    def _get_subject_id(self, item):
        if not isinstance(item, dict):
            return ''
        sub = item.get('subject') or {}
        if not isinstance(sub, dict):
            sub = {}
        for c in (sub.get('id'), item.get('id'),
                  item.get('subject_id'), item.get('target_id'), item.get('sid')):
            if c and re.fullmatch(r'\d+', str(c)):
                return str(c).strip()
        return ''

    def _normalize_mdouban_item(self, raw):
        item = dict(raw)
        pic = raw.get('pic')
        if isinstance(pic, dict):
            item['cover'] = {'url': pic.get('large') or pic.get('normal') or '',
                             'normal': pic.get('normal') or ''}
        elif isinstance(pic, str):
            item['cover'] = {'url': pic, 'normal': pic}
        subtitle = raw.get('card_subtitle') or raw.get('subtitle') or ''
        if subtitle:
            ym = re.search(r'^(\d{4})', str(subtitle))
            if ym:
                item['year'] = ym[1]
        return item

    @staticmethod
    def _fmt_score(rating_val):
        try:
            v = float(rating_val)
            return "%.1f" % v if v > 0 else '0'
        except (TypeError, ValueError):
            return '0'

    def _parse_item(self, item):
        if not isinstance(item, dict):
            return None
        sub = item.get('subject') or {}
        if not isinstance(sub, dict):
            sub = {}
        title = item.get('title') or sub.get('title') or '未知'
        raw_id = self._get_subject_id(item)
        if not raw_id:
            return None

        rating = item.get('rating') or sub.get('rating') or {}
        if not isinstance(rating, dict):
            rating = {}
        rating_val = rating.get('value')

        pic_obj = (item.get('cover') or item.get('pic')
                   or sub.get('cover') or sub.get('pic') or {})
        if isinstance(pic_obj, dict):
            pic_url = pic_obj.get('url') or pic_obj.get('normal') or pic_obj.get('large') or ''
        elif isinstance(pic_obj, str):
            pic_url = pic_obj
        else:
            pic_url = ''
        if pic_url:
            pic_url = re.sub(r'img\d+\.doubanio\.com', 'img1.doubanio.com', pic_url)
            pic = pic_url + PIC_SUFFIX
        else:
            pic = ''

        pubdate = ''
        for k in ('pubdate', 'release_date'):
            val = sub.get(k) or item.get(k) or ''
            if val:
                pubdate = val
                break
        year_str = sub.get('year') or item.get('year') or ''
        if not pubdate and year_str:
            pubdate = year_str
        if not pubdate:
            card = item.get('card_subtitle') or sub.get('card_subtitle') or ''
            cm = re.match(r'^(\d{4})', str(card))
            if cm:
                pubdate = cm.group(1)
        if not pubdate and title:
            ym = re.search(r'\((\d{4})\)|\[(\d{4})\]|(\d{4})年', str(title))
            if ym:
                pubdate = ym.group(1) or ym.group(2) or ym.group(3)

        # 旧版缺陷：只有 card_subtitle 里的年份、没有 year 字段时，年份会被丢弃
        fd = self._extract_full_date(pubdate) or self._extract_full_date(year_str)
        if fd:
            date_label = fd
        else:
            ym = re.match(r'^(\d{4})', str(year_str or pubdate))
            date_label = ym.group(1) if ym else str(year_str or pubdate or '').strip()
        score_str = self._fmt_score(rating_val)
        remarks = "%s / %s分" % (date_label, score_str) if date_label else "%s分" % score_str

        ep_info = item.get('episodes_info') or sub.get('episodes_info') or ''
        if ep_info and isinstance(ep_info, str):
            ep_info = re.sub(r'更新至第(\d+)集', r'更新至\1集', ep_info)
            ep_info = re.sub(r'共(\d+)集', r'全\1集', ep_info)
            ep_info = re.sub(r'(\d+)集全', r'全\1集', ep_info).strip()
        else:
            ep_count = sub.get('episodes_count') or item.get('episodes_count') or 0
            cur_ep = sub.get('current_episode') or item.get('current_episode') or 0
            if cur_ep:
                ep_info = "更新至%s集" % cur_ep
            elif ep_count:
                ep_info = "全%s集" % ep_count
            else:
                ep_info = ''

        return {
            'vod_id': raw_id,
            'vod_name': title,
            'vod_pic': pic,
            'vod_remarks': remarks,
            'vod_year': ep_info,  # 沿用旧约定：列表页 vod_year 位展示集数
        }

    # ---------------- 通用分页取数 ----------------
    def _paginate(self, fetcher, start, count):
        """按实际返回条数推进 offset，避免跳页漏数据"""
        result, seen, offset = [], set(), start
        for _ in range(MAX_LOOP):
            want = min(API_PAGE_LIMIT, count - len(result))
            if want <= 0:
                break
            arr = fetcher(offset, want) or []
            if not arr:
                break
            added = 0
            for it in arr:
                sid = self._get_subject_id(it)
                if sid and sid not in seen:
                    seen.add(sid)
                    result.append(it)
                    added += 1
            if not added:
                break
            offset += len(arr)  # 关键：按接口实际返回条数推进
        return result

    def _fetch_rexxar_items(self, base_url, referer, start, count, selected, tags, sort):
        def fetcher(offset, want):
            url = ("%s?refresh=0&start=%s&count=%s"
                   "&selected_categories=%s"
                   "&uncollect=false&score_range=0,10"
                   "&tags=%s&sort=%s" % (base_url, offset, want,
                                         quote(json.dumps(selected, ensure_ascii=False)),
                                         quote(tags), sort))
            data = self._request_mdouban(url, referer)
            return (data or {}).get('items')

        items = self._paginate(fetcher, start, count)
        return [self._normalize_mdouban_item(it) for it in items]

    def _fetch_frodo_items(self, path, params, start, count, key='items'):
        def fetcher(offset, want):
            p = dict(params)
            p['start'], p['count'] = offset, want
            data = self._request_douban("%s%s?%s" % (DOUBAN_HOST, path, urlencode(p)))
            return (data or {}).get(key)

        return self._paginate(fetcher, start, count)

    @staticmethod
    def _join_tags(*parts):
        """过滤空值后再拼 tags，避免全部未选时产生 ',,' """
        return ','.join([p for p in parts if p])

    # ---------------- 各数据源 ----------------
    def _fetch_movie_filter(self, start, count, filters):
        genre = self._f(filters, 'genre')
        region = self._f(filters, 'region')
        year = self._f(filters, 'year')
        sort = self._pick(filters, 'sort') or 'U'
        selected = {}
        if genre:
            selected["类型"] = genre
        if region:
            selected["地区"] = region
        tags = self._join_tags(genre, region, year)
        return self._fetch_rexxar_items(
            "%s/movie/recommend" % M_DOUBAN_HOST, M_DOUBAN_REFERER_MOVIE,
            start, count, selected, tags, sort)

    def _fetch_tv_filter(self, start, count, filters):
        genre = self._f(filters, 'genre')
        region = self._f(filters, 'region')
        year = self._f(filters, 'year')
        platform = self._pick(filters, 'platform')
        sort = self._pick(filters, 'sort') or 'U'
        selected = {"形式": "电视剧"}
        if genre:
            selected["类型"] = genre
        if region:
            selected["地区"] = region
        tags = self._join_tags(genre, region, year, platform)
        return self._fetch_rexxar_items(
            "%s/tv/recommend" % M_DOUBAN_HOST, M_DOUBAN_REFERER_TV,
            start, count, selected, tags, sort)

    def _fetch_show_filter(self, start, count, filters):
        tags = self._join_tags(self._f(filters, 'genre'),
                               self._f(filters, 'region'),
                               self._f(filters, 'year'), '综艺')
        sort = self._pick(filters, 'sort') or 'U'
        return self._fetch_frodo_items("/tv/recommend",
                                       {'tags': tags, 'sort': sort}, start, count)

    def _fetch_anime(self, start, count, filters):
        tags = self._join_tags(self._f(filters, 'genre'),
                               self._f(filters, 'region'),
                               self._f(filters, 'year'), '动画')
        sort = self._pick(filters, 'sort') or 'U'
        return self._fetch_frodo_items("/tv/recommend",
                                       {'tags': tags, 'sort': sort}, start, count)

    def _fetch_hot_anime(self, start, count, filters):
        """动漫电影：电影源优先，不足时用剧集源补足，避免两源共用 start 造成错位"""
        slug = self._pick(filters, 'slug') or 'all'
        sort = {'all': 'U', 'anime_hot': 'U',
                'anime_best': 'S', 'anime_recent': 'R'}.get(slug, 'U')
        params = {'tags': '动画', 'sort': sort}

        items = self._fetch_frodo_items("/movie/recommend", params, start, count)
        if len(items) < count:
            more = self._fetch_frodo_items("/tv/recommend", params, start, count - len(items))
            seen = {self._get_subject_id(i) for i in items}
            for it in more:
                sid = self._get_subject_id(it)
                if sid and sid not in seen:
                    seen.add(sid)
                    items.append(it)
        return items

    # ---------------- 热播/热门入口 ----------------
    def _fetch_hot_movie(self, start, count, filters):
        sort = self._pick(filters, 'sort') or 'recommend'
        area = self._pick(filters, 'area') or '全部'
        items = self._fetch_frodo_items(
            "/movie/hot_gaia", {'sort': sort, 'area': area}, start, count)
        if items:
            return items
        # hot_gaia 已失效：用豆瓣电影推荐榜兜底，保留原来的排序/地区语义
        rexxar_sort = {'recommend': 'U', 'time': 'R', 'rank': 'S',
                       'U': 'U', 'S': 'S', 'R': 'R'}.get(sort, 'U')
        selected = {'地区': area} if area and area != '全部' else {}
        return self._fetch_rexxar_items(
            "%s/movie/recommend" % M_DOUBAN_HOST, M_DOUBAN_REFERER_MOVIE,
            start, count, selected, area if selected else '', rexxar_sort)

    def _fetch_collection(self, col, start, count):
        return self._fetch_frodo_items("/subject_collection/%s/items" % col, {},
                                       start, count, key='subject_collection_items')

    def _fetch_tv_hot(self, start, count, filters):
        col = self._pick(filters, 'type') or 'tv_hot'
        return self._fetch_collection(col, start, count)

    def _fetch_show_hot(self, start, count, filters):
        col = self._pick(filters, 'type') or 'show_hot'
        return self._fetch_collection(col, start, count)

    def _fetch_anime_hot(self, start, count, filters):
        choice = self._pick(filters, 'type') or '全部'
        if choice == '全部':
            return self._fetch_collection('tv_animation', start, count)
        tag_map = {
            '国漫': '大陆,动画', '日漫': '日本,动画', '美漫': '欧美,动画',
            '韩漫': '韩国,动画', '港漫': '香港,动画', '台漫': '台湾,动画',
        }
        tags = tag_map.get(choice, '动画')
        return self._fetch_frodo_items("/tv/recommend",
                                       {'tags': tags, 'sort': 'U'}, start, count)

    # ---------------- Top250：全量 + 本地筛选 ----------------
    def _get_top250_all(self):
        cached = self.top250_cache.get('all')
        if cached:
            return cached
        items, seen = [], set()
        ok = False
        for start in range(0, 250, 50):
            data = self._request_douban(
                "%s/subject_collection/movie_top250/items?start=%s&count=50"
                % (DOUBAN_HOST, start))
            if not data:
                break
            arr = data.get('subject_collection_items') or data.get('items') or []
            if not arr:
                break
            ok = True
            for it in arr:
                sid = self._get_subject_id(it)
                if sid and sid not in seen:
                    seen.add(sid)
                    items.append(it)
        # 抓取不完整时不写入长缓存，避免"残缺榜单"被缓存 1 小时
        if items and (ok and len(items) >= 100):
            self.top250_cache.set('all', items)
        return items

    @staticmethod
    def _split_card(item):
        sub = item.get('subject') or {}
        if not isinstance(sub, dict):
            sub = {}
        card = item.get('card_subtitle') or sub.get('card_subtitle') or ''
        parts = [p.strip() for p in str(card).split('/')]
        year = parts[0] if len(parts) > 0 else ''
        regions = parts[1].split() if len(parts) > 1 else []
        genres = parts[2].split() if len(parts) > 2 else []
        return year, regions, genres

    @staticmethod
    def _year_match(item_year, filter_year):
        m = re.match(r'(\d{4})', str(item_year))
        if not m:
            return False
        y = int(m.group(1))
        fy = str(filter_year)
        if fy.isdigit():
            return y == int(fy)
        m = re.match(r'(\d{4})年代', fy)
        if m:
            base = int(m.group(1))
            return base <= y < base + 10
        m = re.match(r'(\d{2})年代', fy)
        if m:
            d = int(m.group(1))
            base = 1900 + d if d >= 30 else 2000 + d
            return base <= y < base + 10
        if fy == '更早':
            return y < 1960
        return True

    def _top250_match(self, item, genre, region, year):
        item_year, regions, genres = self._split_card(item)
        if not item_year:
            sub = item.get('subject') or {}
            item_year = item.get('year') or (sub.get('year') if isinstance(sub, dict) else '') or ''
        if genre and genre not in genres:
            return False
        if region:
            if region == '华语':
                if not any(r in _CHINESE for r in regions):
                    return False
            elif region == '欧美':
                if not any(r in _WESTERN for r in regions):
                    return False
            elif region not in regions:
                return False
        if year and not self._year_match(item_year, year):
            return False
        return True

    def _sort_top250(self, items, sort):
        if sort == 'S':
            def gv(it):
                r = it.get('rating') or {}
                try:
                    return float(r.get('value') or 0)
                except (TypeError, ValueError):
                    return 0.0
            return sorted(items, key=gv, reverse=True)
        if sort == 'R':
            def gy(it):
                y, _, _ = self._split_card(it)
                m = re.match(r'(\d{4})', str(y))
                return int(m.group(1)) if m else 0
            return sorted(items, key=gy, reverse=True)
        return items

    def _fetch_top250(self, start, count, filters):
        all_items = self._get_top250_all()
        genre = self._f(filters, 'genre')
        region = self._f(filters, 'region')
        year = self._f(filters, 'year')
        sort = self._pick(filters, 'sort')
        if genre or region or year:
            all_items = [it for it in all_items if self._top250_match(it, genre, region, year)]
        all_items = self._sort_top250(all_items, sort)
        return all_items[start:start + count]

    # ---------------- 剧集集数补全（缓存式、按需） ----------------
    def _get_episodes_map(self, category):
        cached = self.ep_cache.get(category)
        if cached is not None:
            return cached
        map_info, seen = {}, set()
        for s in range(0, 120, 20):
            url = ("%s/subject/recent_hot/%s?start=%s&limit=20"
                   "&category=%s&type=%s" % (M_DOUBAN_HOST, category, s, category, category))
            data = self._request_mdouban(url, M_DOUBAN_REFERER_TV)
            arr = (data or {}).get('items') or []
            if not arr:
                break
            for it in arr:
                iid = str(it.get('id', ''))
                if iid and iid not in seen and it.get('episodes_info'):
                    seen.add(iid)
                    map_info[iid] = str(it['episodes_info']).strip()
        self.ep_cache.set(category, map_info)
        return map_info

    def _fill_episodes(self, tid, items):
        """只在确实缺少集数信息时才发请求，且用缓存的热门榜 map 兜底"""
        if not items:
            return
        missing = [it for it in items
                   if not (it.get('episodes_info')
                           or (it.get('subject') or {}).get('episodes_info'))]
        if not missing:
            return
        category = 'show' if tid == 'show_filter' else 'tv'
        ep_map = self._get_episodes_map(category)
        if not ep_map:
            return
        for it in missing:
            sid = self._get_subject_id(it)
            if sid and sid in ep_map:
                it['episodes_info'] = ep_map[sid]

    # ---------------- 分类总入口 ----------------
    FETCHERS = None  # init 时无法引用绑定方法，故在方法内 dispatch

    def _fetch_category_items(self, tid, page, filters):
        count = PAGE_SIZE
        start = (page - 1) * count

        if tid == 'hot_movie':
            items = self._fetch_hot_movie(start, count, filters)
        elif tid == 'tv_hot':
            items = self._fetch_tv_hot(start, count, filters)
        elif tid == 'anime_hot':
            items = self._fetch_anime_hot(start, count, filters)
        elif tid == 'show_hot':
            items = self._fetch_show_hot(start, count, filters)
        elif tid == 'top_250':
            return self._fetch_top250(start, count, filters)  # 内部已去重
        elif tid == 'movie_filter':
            items = self._fetch_movie_filter(start, count, filters)
        elif tid == 'tv_filter':
            items = self._fetch_tv_filter(start, count, filters)
        elif tid == 'show_filter':
            items = self._fetch_show_filter(start, count, filters)
        elif tid == 'anime':
            items = self._fetch_anime(start, count, filters)
        elif tid == 'hot_anime':
            items = self._fetch_hot_anime(start, count, filters)
        else:
            items = []

        if tid in ('tv_filter', 'show_filter', 'anime'):
            self._fill_episodes(tid, items)
        return items

    def _category(self, tid, page, filters):
        cache_key = "%s_%s_%s" % (tid, page, json.dumps(filters or {}, sort_keys=True,
                                                        ensure_ascii=False))
        cached = self.page_cache.get(cache_key)
        if cached is not None:
            return cached

        video_list, seen = [], set()
        for it in self._fetch_category_items(tid, page, filters):
            if len(video_list) >= PAGE_SIZE:
                break
            vid = self._get_subject_id(it)
            if not vid or vid in seen:
                continue
            seen.add(vid)
            vod = self._parse_item(it)
            if vod:
                video_list.append(vod)

        total = len(video_list)
        result = {
            'list': video_list,
            'page': page,
            'pagecount': page if total < PAGE_SIZE else page + 1,
            'limit': PAGE_SIZE,
            'total': total if total < PAGE_SIZE else 999999,
        }
        self.page_cache.set(cache_key, result)
        return result

    # ---------------- 对外接口 ----------------
    def homeContent(self, filter=False):
        classes = [
            {"type_id": "hot_movie", "type_name": "热门电影"},
            {"type_id": "tv_hot", "type_name": "热播剧集"},
            {"type_id": "anime_hot", "type_name": "热门动漫"},
            {"type_id": "show_hot", "type_name": "热播综艺"},
            {"type_id": "movie_filter", "type_name": "豆瓣电影"},
            {"type_id": "tv_filter", "type_name": "豆瓣剧集"},
            {"type_id": "show_filter", "type_name": "豆瓣综艺"},
            {"type_id": "anime", "type_name": "动漫剧集"},
            {"type_id": "hot_anime", "type_name": "动漫电影"},
            {"type_id": "top_250", "type_name": "电影Top250"},
        ]
        # 分类栏秒回：首页推荐挪到 homeVideoContent，避免 homeContent 里同步拉网拖垮分类渲染
        return {"class": classes, "filters": FILTER_CONFIG, "list": self._home_recommend()}

    def _home_recommend(self):
        """首页推荐：热门电影 + 热播剧集，任一失败不影响另一个"""
        video_list, seen = [], set()
        for tid in ('hot_movie', 'tv_hot'):
            try:
                items = self._fetch_category_items(tid, 1, {})
            except Exception as e:
                self._log("首页推荐 %s 失败: %s" % (tid, e))
                continue
            for it in items:
                if len(video_list) >= 24:
                    break
                vid = self._get_subject_id(it)
                if not vid or vid in seen:
                    continue
                seen.add(vid)
                vod = self._parse_item(it)
                if vod:
                    video_list.append(vod)
        return video_list

    def homeVideoContent(self):
        # 首页推荐放这里单独取，慢也不影响分类栏
        try:
            return {"list": self._home_recommend()}
        except Exception:
            return {"list": []}

    def categoryContent(self, tid, pg=1, filter=False, extend=None):
        try:
            page = max(1, int(pg or 1))
        except (TypeError, ValueError):
            page = 1
        filters = {}
        if isinstance(extend, dict):
            filters = extend
        elif isinstance(extend, str) and extend.strip():
            try:
                filters = json.loads(extend)
            except Exception:
                filters = {}
        if not isinstance(filters, dict):
            filters = {}
        return self._category(tid, page, filters)

    # ---------------- 详情 ----------------
    def _fetch_subject_detail(self, sid):
        for path in ('/movie/%s', '/tv/%s'):
            data = self._request_douban(DOUBAN_HOST + (path % sid))
            if data and (data.get('title') or data.get('id')):
                return data
        return None

    @staticmethod
    def _names(seq):
        out = []
        for x in (seq or []):
            if isinstance(x, dict):
                n = x.get('name') or x.get('title')
            else:
                n = x
            if n:
                out.append(str(n))
        return ','.join(out)

    def detailContent(self, ids):
        if isinstance(ids, (list, tuple)):
            sid = ids[0] if ids else ''
        else:
            sid = ids
        sid = str(sid or '').strip()
        if not sid:
            return {"list": []}

        d = self._fetch_subject_detail(sid)
        if not d:
            return {"list": []}

        pic_obj = d.get('pic') or d.get('cover') or {}
        if isinstance(pic_obj, dict):
            pic_url = pic_obj.get('large') or pic_obj.get('normal') or pic_obj.get('url') or ''
        else:
            pic_url = pic_obj if isinstance(pic_obj, str) else ''
        if pic_url:
            pic_url = re.sub(r'img\d+\.doubanio\.com', 'img1.doubanio.com', pic_url)

        rating = d.get('rating') or {}
        score = self._fmt_score(rating.get('value') if isinstance(rating, dict) else None)
        year = str(d.get('year') or '')
        area = self._names(d.get('countries'))
        genres = self._names(d.get('genres'))
        intro = (d.get('intro') or d.get('card_subtitle') or '').strip()

        vod = {
            'vod_id': sid,
            'vod_name': d.get('title') or '未知',
            'vod_pic': (pic_url + PIC_SUFFIX) if pic_url else '',
            'vod_year': year,
            'vod_area': area,
            'vod_lang': '',
            'vod_actor': self._names(d.get('actors')),
            'vod_director': self._names(d.get('directors')),
            'vod_content': intro,
            'type_name': genres,
            'vod_remarks': ("%s分" % score) if score != '0' else '',
            # 豆瓣纯导航：只展示详情，不输出任何播放线路
            'vod_play_from': '',
            'vod_play_url': '',
        }
        return {"list": [vod]}

    # ---------------- 搜索 ----------------
    def _normalize_search_item(self, it):
        if not isinstance(it, dict):
            return None
        t = it.get('target') or it.get('subject') or {}
        if isinstance(t, dict) and (t.get('id') or t.get('title')):
            merged = dict(t)
            merged.setdefault('title', it.get('title') or t.get('title'))
            merged.setdefault('rating', it.get('rating') or t.get('rating'))
            return merged
        if it.get('id') or it.get('title'):
            return it
        return None

    def searchContent(self, key, quick=False, pg=1):
        try:
            page = max(1, int(pg or 1))
        except (TypeError, ValueError):
            page = 1
        kw = str(key or '').strip()
        if not kw:
            return {"list": [], "page": page, "pagecount": 1}

        count = PAGE_SIZE
        start = (page - 1) * count

        def fetcher(offset, want):
            url = ("%s/search?q=%s&count=%s&start=%s"
                   % (M_DOUBAN_HOST, quote(kw), want, offset))
            data = self._request_mdouban(url, M_DOUBAN_REFERER_MOVIE)
            if not data:
                return None
            # 豆瓣搜索结构变更：影视条目在 subjects['items']（dict），
            # contents.items 是小组帖子(target 无 id)会被引擎丢弃。
            # 依次兼容 items(list) / subjects(dict 或 list) / contents.items。
            arr = data.get('items')
            if not arr:
                subj = data.get('subjects')
                if isinstance(subj, dict):
                    arr = subj.get('items') or []
                elif isinstance(subj, list):
                    arr = subj
            if not arr:
                contents = data.get('contents')
                if isinstance(contents, dict):
                    arr = contents.get('items') or []
            # 必须在返回前归一化，否则 target 嵌套结构取不到 id，会被去重逻辑丢掉
            out = []
            for x in (arr or []):
                n = self._normalize_search_item(x)
                if n:
                    out.append(n)
            return out

        video_list, seen = [], set()
        items = self._paginate(fetcher, start, count)
        for it in items:
            vid = self._get_subject_id(it)
            if not vid or vid in seen:
                continue
            seen.add(vid)
            vod = self._parse_item(it)
            if vod:
                video_list.append(vod)

        return {
            "list": video_list,
            "page": page,
            "pagecount": page if len(video_list) < count else page + 1,
        }

    def playerContent(self, flag, id, vipFlags=None):
        # 豆瓣纯导航，不提供播放
        return {"parse": 0, "url": ""}

    def isVideoFormat(self, url):
        return False

    def manualVideoCheck(self):
        pass

    def destroy(self):
        try:
            self.session.close()
        except Exception:
            pass


# ====================== 配置区 ======================
BASE_URL = "http://111.170.141.168:89"      # 引导发现失败时的兜底（2026-12-22 实测可用）
UA = "Mozilla/5.0 (Linux; Android) AppleWebKit/537.36"   # 取自 App 的 UnifiedPlayerManager.USER_AGENT
TIMEOUT = 12
DIAG = False                                # True: 向 stderr 打分类数/耗时/请求路径（不含任何 token）

# assets/me.properties 第 2 行密文（第 3 行 "3.2" 选择器 -> 选 2）
_BOOT_CIPHER = ("VTkTxgBY5u5eUfOjWq+E1IQoJa3xrR4AQwOQvSVN/X+ACYex26Ep9klic7MA1N5SJxheV18V4jyUuVnVyyj6k2"
                "JEuNQ2DoOXZEJpvEPCpEncA3LyiP4R7CCzRKg23fSbn3FWonwHi/MOMsZuv+FIj7kctV0lZMhLTlcIQc3QKD4=")
_AES_KEY = b"www.99app.icu---"
_AES_IV = b"99QQ:1007713299-"
_BOOT_TIMEOUT = 4

# 第二道兜底分类（nav 取不到时用；来自 2026-12-22 nav 实测）
DEFAULT_LIBS = [("剧集", "2"), ("电影", "1"), ("综艺", "20"), ("动漫", "4"),
                ("欧美", "27"), ("日韩", "28"), ("纪录", "29"), ("少儿", "25")]
# 播放源展示顺序：干净 mp4 / 干净 TS 切片的放前面（2026-12-22 实测见逆向报告）
SRC_ORDER = ["bfzym3u8", "BBA", "rose", "qq", "youku", "PAN1", "NBY", "qsvip", "jplink"]

def _dbg(tag, msg):
    if DIAG:
        print("[DIAG][%s] %s" % (tag, msg), file=sys.stderr)


def _err(method, exc, extra=""):
    tail = (" " + extra) if extra else ""
    print("[ERROR][%s]%s %r" % (method, tail, exc), file=sys.stderr)


def _mask(url):
    """去掉 query/fragment 后再输出，避免把带 auth_key/token 的直链写进日志。"""
    try:
        p = urllib.parse.urlsplit(str(url or ""))
        path = p.path if len(p.path) <= 100 else p.path[:97] + "..."
        return "%s://%s%s" % (p.scheme, p.netloc, path)
    except Exception:
        return "<url>"


# ====================== 纯 Python AES-128-CBC（仅解密，用于域名引导） ======================
def _gf_mul(a, b):
    p = 0
    while b:
        if b & 1:
            p ^= a
        a = ((a << 1) ^ 0x1b) if a & 0x80 else (a << 1)
        a &= 0xff
        b >>= 1
    return p


def _aes_tables():
    sbox = [0] * 256
    inv = [0] * 256
    for x in range(256):
        y = 0
        if x:
            y = 1
            for _ in range(254):
                y = _gf_mul(y, x)
        r = y
        for i in range(1, 5):
            r ^= ((y << i) | (y >> (8 - i))) & 0xff
        s = r ^ 0x63
        sbox[x] = s
        inv[s] = x
    return sbox, inv


_SBOX, _INV = _aes_tables()


def _aes_expand(key):
    w = [list(key[i:i + 4]) for i in range(0, 16, 4)]
    rc = 1
    for i in range(4, 44):
        t = w[i - 1][:]
        if i % 4 == 0:
            t = [_SBOX[b] for b in (t[1:] + t[:1])]
            t[0] ^= rc
            rc = ((rc << 1) ^ 0x1b) if rc & 0x80 else (rc << 1)
            rc &= 0xff
        w.append([w[i - 4][j] ^ t[j] for j in range(4)])
    return [sum(w[4 * r:4 * r + 4], []) for r in range(11)]


def _aes_dec_block(blk, rk):
    s = [blk[i] ^ rk[10][i] for i in range(16)]
    for rnd in range(9, 0, -1):
        s = [s[r + 4 * ((c - r) % 4)] for c in range(4) for r in range(4)]  # InvShiftRows
        s = [_INV[b] for b in s]                                             # InvSubBytes
        s = [s[i] ^ rk[rnd][i] for i in range(16)]                          # AddRoundKey
        out = [0] * 16                                                       # InvMixColumns
        for c in range(4):
            a = [s[r + 4 * c] for r in range(4)]
            out[0 + 4 * c] = _gf_mul(a[0], 14) ^ _gf_mul(a[1], 11) ^ _gf_mul(a[2], 13) ^ _gf_mul(a[3], 9)
            out[1 + 4 * c] = _gf_mul(a[0], 9) ^ _gf_mul(a[1], 14) ^ _gf_mul(a[2], 11) ^ _gf_mul(a[3], 13)
            out[2 + 4 * c] = _gf_mul(a[0], 13) ^ _gf_mul(a[1], 9) ^ _gf_mul(a[2], 14) ^ _gf_mul(a[3], 11)
            out[3 + 4 * c] = _gf_mul(a[0], 11) ^ _gf_mul(a[1], 13) ^ _gf_mul(a[2], 9) ^ _gf_mul(a[3], 14)
        s = out
    s = [s[r + 4 * ((c - r) % 4)] for c in range(4) for r in range(4)]
    s = [_INV[b] for b in s]
    return bytes(s[i] ^ rk[0][i] for i in range(16))


def _aes_cbc_decrypt(cipher, key, iv):
    rk = _aes_expand(key)
    prev, out = iv, bytearray()
    for i in range(0, len(cipher) - len(cipher) % 16, 16):
        blk = cipher[i:i + 16]
        dec = _aes_dec_block(blk, rk)
        out += bytes(a ^ b for a, b in zip(dec, prev))
        prev = blk
    p = out[-1] if out else 0
    if 1 <= p <= 16 and bytes(out[-p:]) == bytes([p]) * p:
        out = out[:-p]
    return bytes(out)


# ====================== 插件主体 ======================

class ButterflySource(object):
    # 注意：此处刻意不继承 base.spider.Spider。部分聚合播放器（如蚂蚁影视）
    # 会扫描文件里所有 Spider 子类当成独立源，若继承则会被误注册成第二个
    # 名为「蝴蝶影院」的源，导致分类错乱。本类只做内部取流，不做宿主源。
    def __init__(self):
        try:
            super(ButterflySource, self).__init__()
        except Exception as e:
            _err("__init__", e)
        self._base = ""            # 非空 = 引导发现/手工指定的根地址
        self._cls = None           # [{"type_id","type_name",...}]
        self._cls_ts = 0.0
        self._lib_map = {}         # 短 type_id -> 真实业务 tid
        self._home_cache = []
        self._home_ts = 0.0

    # ---------- 宿主生命周期 ----------
    def init(self, extend=""):
        # init 内不发任何网络请求
        try:
            self._cls, self._cls_ts, self._lib_map = None, 0.0, {}
            self._home_cache, self._home_ts = [], 0.0
            ext = str(extend or "").strip()
            self._base = ext.rstrip("/") if re.match(r"^https?://", ext) else ""
        except Exception as e:
            _err("init", e)

    def getName(self):
        try:
            return "蝴蝶影院"
        except Exception as e:
            _err("getName", e)
            return "蝴蝶影院"

    def getDependence(self):
        try:
            return []
        except Exception as e:
            _err("getDependence", e)
            return []

    def isVideoFormat(self, url):
        try:
            p = urllib.parse.urlsplit(str(url or "")).path.lower()
            return p.endswith((".m3u8", ".mp4", ".mkv", ".flv", ".ts", ".mov", ".webm", ".avi", ".m4v"))
        except Exception as e:
            _err("isVideoFormat", e)
            return False

    def manualVideoCheck(self):
        try:
            return False
        except Exception as e:
            _err("manualVideoCheck", e)
            return False

    def destroy(self):
        try:
            self._cls, self._lib_map, self._home_cache = None, {}, []
        except Exception as e:
            _err("destroy", e)

    # ---------- 网络层 ----------
    def _get_raw(self, base, path, params, timeout):
        q = urllib.parse.urlencode(params or {})
        url = base.rstrip("/") + "/" + path.lstrip("/") + (("?" + q) if q else "")
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
        t0 = time.time()
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read()
            status = getattr(r, "status", 200)
        _dbg("http", "GET %s params=%s -> %s %dB %.0fms" % (
            path, sorted((params or {}).keys()), status, len(body), (time.time() - t0) * 1000))
        return body

    def _rediscover(self):
        """按 App 的引导链重新取域名：解 me.properties 密文 -> 对象存储 txt -> zt 验活。"""
        try:
            plain = _aes_cbc_decrypt(base64.b64decode(_BOOT_CIPHER), _AES_KEY, _AES_IV).decode("utf-8", "replace")
            stores = [x.strip() for x in plain.split(",") if x.strip().startswith("http")]
            _dbg("bootstrap", "stores=%d" % len(stores))
            for store in stores:
                try:
                    req = urllib.request.Request(store, headers={"User-Agent": UA})
                    with urllib.request.urlopen(req, timeout=_BOOT_TIMEOUT) as r:
                        cand = r.read(256).decode("utf-8", "replace").strip()
                except Exception as e:
                    _dbg("bootstrap", "store %s failed: %s" % (_mask(store), type(e).__name__))
                    continue
                if not re.match(r"^https?://[^\s,]+$", cand):
                    continue
                cand = cand.rstrip("/")
                try:
                    zt = json.loads(self._get_raw(cand, "api.php/gg/zt", {}, _BOOT_TIMEOUT).decode("utf-8", "replace"))
                    if str(zt.get("zt")) == "ok" or str(zt.get("code")) == "1":
                        self._base = cand
                        _dbg("bootstrap", "resolved base=%s" % _mask(cand))
                        return cand
                except Exception as e:
                    _dbg("bootstrap", "zt %s failed: %s" % (_mask(cand), type(e).__name__))
        except Exception as e:
            _err("_rediscover", e)
        return ""

    def _api(self, path, params=None, timeout=None):
        params = dict(params or {})
        timeout = timeout or TIMEOUT
        base = self._base or BASE_URL
        try:
            body = self._get_raw(base, path, params, timeout)
        except Exception as e:
            # 网络/HTTP 层错误才尝试换域名，业务错误直接抛给调用方
            if isinstance(e, (urllib.error.URLError, OSError)):
                nb = self._rediscover()
                if nb and nb != base:
                    body = self._get_raw(nb, path, params, timeout)
                else:
                    raise
            else:
                raise
        return json.loads(body.decode("utf-8", "replace"))

    # ---------- 数据整形 ----------
    def _vod(self, it):
        if not isinstance(it, dict):
            return None
        vid = str(it.get("vod_id") or "").strip()
        if not vid:
            return None
        return {"vod_id": vid,
                "vod_name": str(it.get("vod_name") or "").strip(),
                "vod_pic": str(it.get("vod_pic") or "").strip(),
                "vod_remarks": str(it.get("vod_remarks") or "").strip()}

    def _classes(self, refresh=False):
        now = time.time()
        if not refresh and self._cls and (now - self._cls_ts) < 300:
            return self._cls
        libs = []
        try:
            j = self._api("api.php/gg/nav")
            for it in (j.get("list") or []):
                if not isinstance(it, dict):
                    continue
                rid = str(it.get("type_id") or "").strip()
                name = str(it.get("type_name") or "").strip()
                if rid and name and (name, rid) not in libs:
                    libs.append((name, rid))
            _dbg("nav", "nav categories=%d" % len(libs))
        except Exception as e:
            _err("_classes", e)
        if not libs:
            libs = list(DEFAULT_LIBS)
        out, mp = [], {}
        for i, (name, rid) in enumerate(libs):
            tid = str(i)                     # 对外只给短数字串，真实 tid 留在映射表
            mp[tid] = rid
            out.append({"type_id": tid, "type_name": name, "id": tid, "name": name})
        if not out:                          # 理论上到不了，保底
            mp = {"0": "1"}
            out = [{"type_id": "0", "type_name": "全部", "id": "0", "name": "全部"}]
        self._lib_map, self._cls, self._cls_ts = mp, out, now
        _dbg("homeContent", "class=%d %s" % (len(out), [(c["type_id"], c["type_name"]) for c in out]))
        return out

    def _home_list(self):
        if self._home_cache and (time.time() - self._home_ts) < 120:
            return self._home_cache
        j = self._api("api.php/gg/tuijian")
        seen, out = set(), []
        for blk in (j.get("list") or []):
            if not isinstance(blk, dict):
                continue
            for it in (blk.get("list") or []):
                v = self._vod(it)
                if v and v["vod_id"] not in seen:
                    seen.add(v["vod_id"])
                    out.append(v)
                    if len(out) >= 80:
                        break
            if len(out) >= 80:
                break
        out = self._home_fill(out, seen)
        self._home_cache, self._home_ts = out, time.time()
        return out

    def _home_fill(self, out, seen, limit=30):
        """tuijian 首页块太少时，用排行接口补一些片子（取不到就算了）。"""
        if len(out) >= 12:
            return out
        try:
            j = self._api("api.php/gg/paihang", {"tid": "2", "pg": "1"})
            for it in (j.get("list") or []):
                v = self._vod(it)
                if v and v["vod_id"] not in seen:
                    seen.add(v["vod_id"])
                    out.append(v)
                    if len(out) >= limit:
                        break
            _dbg("homeContent", "paihang filled total=%d" % len(out))
        except Exception as e:
            _dbg("homeContent", "paihang fill skipped: %s" % type(e).__name__)
        return out

    # ---------- 首页 ----------
    def homeContent(self, filter=False):
        t0 = time.time()
        try:
            cls = self._classes()
            try:
                lst = self._home_list()
            except Exception as e:
                _err("homeContent.list", e)
                lst = []
            _dbg("homeContent", "class=%d list=%d %.0fms" % (len(cls), len(lst), (time.time() - t0) * 1000))
            return {"class": cls, "list": lst}
        except Exception as e:
            _err("homeContent", e)
            self._lib_map = {"0": "1"}
            return {"class": [{"type_id": "0", "type_name": "全部", "id": "0", "name": "全部"}], "list": []}

    def homeVideoContent(self):
        try:
            return {"list": self._home_list()}
        except Exception as e:
            _err("homeVideoContent", e)
            return {"list": []}

    # ---------- 分类 ----------
    def categoryContent(self, tid, pg, filter, extend):
        t0 = time.time()
        pg_i = 1
        try:
            if not self._cls or not self._lib_map:
                self._classes()
            tids = "" if tid is None else str(tid).strip()
            real = self._lib_map.get(tids, "")
            if not real and tids.isdigit() and tids not in self._lib_map and len(tids) > 1:
                real = tids                # 宿主若直接传了真实 tid（如 "20"），原样透传
            if not real:
                real = next(iter(self._lib_map.values()), "1")
            try:
                pg_i = max(1, int(str(pg if pg not in (None, "") else "1").strip()))
            except Exception:
                pg_i = 1
            params = {"tid": real, "pg": pg_i, "px": ""}
            ext = extend if isinstance(extend, dict) else {}
            for k in ("class", "area", "year"):
                v = ext.get(k)
                if v not in (None, ""):
                    params[k] = str(v).strip()
            if ext.get("sort") or ext.get("px"):
                params["px"] = str(ext.get("sort") or ext.get("px")).strip()
            j = self._api("api.php/gg/videb", params)
            if str(j.get("code")) != "1":
                raise RuntimeError("videb code=%s msg=%s" % (j.get("code"), j.get("msg")))
            lst = [v for v in (self._vod(it) for it in (j.get("list") or [])) if v]
            try:
                limit = int(j.get("limit") or 21)
            except Exception:
                limit = 21
            try:
                total = int(j.get("total") or len(lst))
            except Exception:
                total = len(lst)
            try:
                pagecount = int(j.get("pagecount") or 0)
            except Exception:
                pagecount = 0
            if pagecount <= 0:
                pagecount = max(1, int(math.ceil(total / float(limit)))) if limit else 1
            try:
                page = int(j.get("page") or pg_i)
            except Exception:
                page = pg_i
            _dbg("categoryContent", "tid=%s->%s pg=%d list=%d pagecount=%d total=%d %.0fms" % (
                tids, real, page, len(lst), pagecount, total, (time.time() - t0) * 1000))
            return {"page": page, "pagecount": max(1, pagecount), "limit": limit, "total": total, "list": lst}
        except Exception as e:
            _err("categoryContent", e, "tid=%s pg=%s" % (tid, pg))
            return {"page": pg_i, "pagecount": 1, "limit": 0, "total": 0, "list": []}

    # ---------- 详情 ----------
    def _episodes(self, u):
        eps = []
        for part in str(u or "").split("#"):
            p = part.strip()
            if not p:
                continue
            if "$" in p:
                label, val = p.split("$", 1)
                label, val = label.strip(), val.strip()
            else:
                label, val = "", p
            if val:
                eps.append((label, val))
        return eps

    def _sources(self, d):
        cand = []
        raw = d.get("vod_url_with_player")
        if isinstance(raw, list):
            for s in raw:
                if not isinstance(s, dict):
                    continue
                code = str(s.get("code") or "").strip()
                name = str(s.get("name") or "").strip() or code
                eps = self._episodes(s.get("url"))
                if code and eps:
                    cand.append((code, name, eps))
        if not cand:  # 兜底：用 vod_play_from / vod_play_url 平行数组
            froms = str(d.get("vod_play_from") or "").split("$$$")
            urls = str(d.get("vod_play_url") or "").split("$$$")
            for i, u in enumerate(urls):
                code = froms[i].strip() if i < len(froms) else ""
                eps = self._episodes(u)
                if code and eps:
                    cand.append((code, code, eps))
        def _rank(item):
            return SRC_ORDER.index(item[0]) if item[0] in SRC_ORDER else len(SRC_ORDER)
        cand.sort(key=_rank)   # 稳定排序：实测能出流的源排前面
        return cand

    def detailContent(self, ids):
        vid = ""
        t0 = time.time()
        try:
            if isinstance(ids, (list, tuple)):
                vid = str(ids[0]) if ids else ""
            else:
                vid = str(ids or "")
            vid = vid.strip().split(",")[0].strip()
            if not vid:
                raise ValueError("empty ids")
            j = self._api("api.php/gg/video_detail", {"id": vid})
            d = j.get("data") if isinstance(j, dict) else None
            if not isinstance(d, dict) or not d:
                raise RuntimeError("video_detail code=%s msg=%s" % (j.get("code") if isinstance(j, dict) else "?",
                                                                     j.get("msg") if isinstance(j, dict) else "?"))
            srcs = self._sources(d)
            vod = {
                "vod_id": str(d.get("vod_id") or vid),
                "vod_name": str(d.get("vod_name") or ""),
                "vod_pic": str(d.get("vod_pic") or d.get("vod_pic_slide") or ""),
                "vod_year": str(d.get("vod_year") or ""),
                "vod_area": str(d.get("vod_area") or ""),
                "vod_remarks": str(d.get("vod_remarks") or ""),
                "vod_actor": str(d.get("vod_actor") or ""),
                "vod_director": str(d.get("vod_director") or ""),
                "vod_score": str(d.get("vod_score") or ""),
                "vod_content": re.sub(r"<[^>]+>", "", str(d.get("vod_content") or d.get("vod_blurb") or "")).strip(),
            }
            if d.get("type_name"):
                vod["type_name"] = str(d.get("type_name"))
            if srcs:
                vod["vod_play_from"] = "$$$".join(c for c, _, _ in srcs)
                vod["vod_play_url"] = "$$$".join(
                    "#".join((("%s$%s" % (lab, val)) if lab else val) for lab, val in eps)
                    for _, _, eps in srcs)
            else:
                _err("detailContent", RuntimeError("no play sources"), "vid=%s" % vid)
            _dbg("detailContent", "vid=%s name=%s sources=%d eps=%s %.0fms" % (
                vid, vod["vod_name"], len(srcs), [len(s[2]) for s in srcs], (time.time() - t0) * 1000))
            return {"list": [vod]}
        except Exception as e:
            _err("detailContent", e, "vid=%s" % vid)
            return {"list": []}

    # ---------- 搜索 ----------
    def searchContent(self, key, quick=False, pg="1"):
        try:
            kw = str(key or "").strip()
            if not kw:
                return {"list": []}
            j = self._api("api.php/gg/sousuo", {"text": kw})
            lst = [v for v in (self._vod(it) for it in (j.get("list") or [])) if v]
            _dbg("searchContent", "key=%s list=%d" % (kw, len(lst)))
            return {"list": lst}
        except Exception as e:
            _err("searchContent", e, "key=%s" % key)
            return {"list": []}

    # ---------- 播放 ----------
    def _play_header(self):
        return {"User-Agent": UA}

    def playerContent(self, flag, id, vipFlags=None):
        t0 = time.time()
        try:
            code = str(flag or "").strip()
            val = str(id or "").strip()
            if val and not val.startswith("http") and "$" in val:
                val = val.split("$", 1)[1].strip()   # 容忍宿主把 "标签$value" 整个传进来
            if not val:
                raise ValueError("empty id")
            # 本身就是直链（.m3u8/.mp4 等）就不再绕解析接口
            if re.match(r"^https?://", val) and re.search(r"\.(m3u8|mp4|flv|mkv|ts)(\?|#|$)", val, re.I):
                _dbg("playerContent", "direct %s %.0fms" % (_mask(val), (time.time() - t0) * 1000))
                return {"parse": 0, "url": val, "header": self._play_header()}
            if not code:
                raise ValueError("empty flag (source code) for non-direct url")
            j = self._api("api.php/gg/parse_video", {"bm": code, "url": val})
            d = j.get("data") if isinstance(j, dict) else None
            pu = str(d.get("play_url") or "").strip() if isinstance(d, dict) else ""
            if (not re.match(r"^https?://", pu) and str(j.get("lx")) == "2"
                    and re.match(r"^https?://", val)
                    and re.search(r"\.(m3u8|mp4|flv|mkv|ts)(\?|#|$)", val, re.I)):
                pu = val
            if not re.match(r"^https?://", pu):
                raise RuntimeError("parse_video no play_url code=%s msg=%s" % (j.get("code"), j.get("msg")))
            if re.search(r"\.(?:html?|shtml)(?:[?#]|$)", urllib.parse.urlsplit(pu).path, re.I):
                raise RuntimeError("parse_video returned web page not media code=%s msg=%s" % (j.get("code"), j.get("msg")))
            _dbg("playerContent", "code=%s lx=%s nh=%s %s %.0fms" % (
                code, j.get("lx"), j.get("nh"), _mask(pu), (time.time() - t0) * 1000))
            return {"parse": 0, "url": pu, "header": self._play_header()}
        except Exception as e:
            _err("playerContent", e, "flag=%s" % flag)
            return {"parse": 0, "url": "", "header": {}}

class Spider(DoubanNav):
    NAME = _NAME
    SPIDER_NAME = _NAME

    _title_cache = {}

    def getDependence(self):
        return []

    def init(self, extend=''):
        DoubanNav.init(self, extend)
        self.hdd = ButterflySource()
        try:
            self.hdd.init(extend)
        except Exception:
            pass
        self.NAME = _NAME

    def getName(self):
        return _NAME

    def version(self):
        return '20261222.1'

    # ---------- 片单：全部走豆瓣 ----------
    def homeContent(self, filter=True):
        try:
            return DoubanNav.homeContent(self, filter)
        except Exception:
            return {'class': [], 'list': []}

    def homeVideoContent(self):
        try:
            return DoubanNav.homeVideoContent(self)
        except Exception:
            return {'list': []}

    def categoryContent(self, tid, pg='1', filter=True, extend=None):
        try:
            return DoubanNav.categoryContent(self, tid, pg, filter, extend)
        except Exception:
            return {'list': []}

    def searchContent(self, key, quick=False, pg='1'):
        try:
            return DoubanNav.searchContent(self, key, quick, pg)
        except Exception:
            return {'list': []}

    # ---------- 片名 -> HDD 线路 ----------
    def _hdd_detail_by_title(self, title):
        """拿片名去 HDD 搜索，季度感知精确匹配后取 HDD 详情（含线路）。

        坑：豆瓣标题「现在就出发 第四季」带空格+中文季号，蝴蝶影院源里叫
        「现在就出发4」，直接搜豆瓣原名返回 0 条。故用变体逐个搜，并用
        norm_season 把中文季号/阿拉伯季号归一到同一 key 精确匹配，
        绝不能把第一季/第二季的线路挂到第四季上。
        """
        title = text(title)
        if not title:
            return None
        nt = norm_season(title)
        if nt in self._title_cache:
            vid = self._title_cache[nt]
        else:
            vid = ''
            # 多个变体都搜，汇总候选（变体之间去重）
            cand, seen = [], set()
            for kw in title_search_variants(title):
                try:
                    got = self.hdd.searchContent(kw, False, '1') or {}
                except Exception:
                    got = {}
                for v in (got.get('list') or []):
                    key = str(v.get('vod_id') or '')
                    if key and key not in seen:
                        seen.add(key)
                        cand.append(v)
            # 1) 季度感知精确匹配：第四季只认「现在就出发4」，不认 2/3/第一季
            pick = None
            for v in cand:
                if norm_season(v.get('vod_name')) == nt:
                    pick = v
                    break
            # 2) 精确没中再放宽到季度感知包含（源站片名带其它后缀时）
            if pick is None:
                for v in cand:
                    n2 = norm_season(v.get('vod_name'))
                    if n2 and (nt in n2 or n2 in nt):
                        pick = v
                        break
            # 3) 仍无则取第一个候选（同源改名的兜底）
            if pick is None and cand:
                pick = cand[0]
            if pick:
                vid = str(pick.get('vod_id') or '')
            if vid:
                self._title_cache[nt] = vid
        if not vid:
            return None
        try:
            d = self.hdd.detailContent([vid]) or {}
            return (d.get('list') or [None])[0]
        except Exception:
            return None

    def detailContent(self, ids):
        vid = ids[0] if isinstance(ids, (list, tuple)) and ids else ids
        vid = '' if vid is None else str(vid).strip()
        if not vid:
            return {'list': []}

        # 1) 豆瓣 id -> 片名
        title = ''
        try:
            d = DoubanNav._fetch_subject_detail(self, vid)
            if isinstance(d, dict):
                title = d.get('title') or d.get('name') or ''
        except Exception:
            pass
        if not title:
            m = re.match(r'^(?:db:)?\d+\|(.+)$', vid)
            if m:
                title = m.group(1)

        # 2) 片名 -> HDD 线路，线路名统一加前缀（编码生成）
        if title:
            hv = self._hdd_detail_by_title(title)
            if isinstance(hv, dict):
                vod = dict(hv)
                vod['vod_id'] = vid
                vod['vod_name'] = title
                froms = str(vod.get('vod_play_from') or '').split('$$$')
                vod['vod_play_from'] = '$$$'.join(
                    (_LINE_PREFIX + f) for f in froms if f)
                # 每集显示名（$ 前那段）也统一加前缀，保证线路名处处一致；
                # playerContent 只取 $ 后的 code，中文清晰度判断在去前缀后的 flag 上做
                segs = []
                for seg in str(vod.get('vod_play_url') or '').split('$$$'):
                    eps = []
                    for ep in seg.split('#'):
                        if '$' in ep:
                            ename, ecode = ep.split('$', 1)
                            eps.append(_LINE_PREFIX + ename + '$' + ecode)
                        elif ep:
                            eps.append(ep)
                    segs.append('#'.join(eps))
                vod['vod_play_url'] = '$$$'.join(segs)
                return {'list': [vod]}

        # 3) 兜底：豆瓣纯详情（无线路）
        try:
            return DoubanNav.detailContent(self, ids)
        except Exception:
            return {'list': []}

    def playerContent(self, flag, id, vipFlags=None):
        f = str(flag or '')
        if f.startswith(_LINE_PREFIX):
            f = f[len(_LINE_PREFIX):]
        try:
            return self.hdd.playerContent(f, id, vipFlags)
        except Exception:
            return {'parse': 0, 'playUrl': '', 'url': ''}

    def isVideoFormat(self, url):
        try:
            return self.hdd.isVideoFormat(url)
        except Exception:
            return False

    def manualVideoCheck(self):
        return False

    def destroy(self):
        try:
            DoubanNav.destroy(self)
        except Exception:
            pass


spider = Spider
