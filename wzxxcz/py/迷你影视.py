# coding=utf-8
"""
迷你影视 www.lvmin.org | TVBox Python 爬虫
站点实测（2026-12-30）：
  - 站点：迷你影视，MacCMS + mianbaowang stui 模板，HTML 直出。
  - UA：完整桌面 Chrome 被 envoy 403，完整移动 Chrome UA 正常 200（本脚本固定移动 UA）。
  - 导航主类原序：电视剧2 / 动漫5 / 短剧29 / 电影1 / 综艺37。
  - 列表：/show/{tid}.html，36 卡/页；筛选 类型(class=子分类tid)/年份/语言/字母，路径
    /show/{tid}[/year/{year}][/lang/{lang}][/letter/{letter}][/page/{N}].html；
    页头 <span class="num">当前/总页</span> 给实时总页数，total 用「总页数+末页实际卡数」精算，零硬编码。
  - 搜索：/search.html?wd=关键词，翻页 /search/page/{p}/wd/{quote}.html，10 卡/页；
    页面偶发 600B「系统提示」限流页，识别后退避 3.2s 重试。
  - 详情：/detail/{vid}.html；标题/封面/备注/评分/主演/导演/剧情简介全文；无年份/地区/语言字段不造假。
  - 线路：详情页 .stui-pannel-box.b.playlist.mb 块原序（如 GS/YZ/FF/FX/LZ/SN/JS/ZD 线路），
    块内 ul.stui-content__playlist 选集原序，href=/play/{vid}_{sid}_{nid}.html。
  - 播放：播放页 player_aaaa JSON（encrypt 0/1/2 兼容），url 为直链 m3u8；master m3u8 取最高
    BANDWIDTH 子流；直链 header 仅完整移动 Chrome UA（实测 CDN 带不带 Referer 均可，不带更稳）。
  - 首屏：homeContent 纯本地 0 网络毫秒级；homeVideoContent 缓存/后台 daemon 预热立即返回。
"""
import base64
import copy
import json
import re
import sys
import threading
import time
import urllib.parse


try:
    from base.spider import Spider as _BaseSpider
except Exception:
    try:
        import urllib3
        urllib3.disable_warnings()
    except Exception:
        pass

    class _BaseSpider:
        def __init__(self):
            self._session = None

        def log(self, *args, **kwargs):
            try:
                print("[lvmin]", *args)
            except Exception:
                pass

    Spider = _BaseSpider


HOST = "https://www.lvmin.org"
NAME = "迷你影视"
UA = ("Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/130.0.0.0 Mobile Safari/537.36")
DEFAULT_PIC = HOST + "/template/mianbaowang/img/load.gif"
INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"

_SHOW_LIMIT = 36
_SEARCH_LIMIT = 10

# 首页导航主类原序（站点 /type/{tid}.html 顶部导航顺序）
_CLASSES = [
    {"type_id": "2", "type_name": "电视剧"},
    {"type_id": "5", "type_name": "动漫"},
    {"type_id": "29", "type_name": "短剧"},
    {"type_id": "1", "type_name": "电影"},
    {"type_id": "37", "type_name": "综艺"},
]
_CLASS_NAMES = {c["type_id"]: c["type_name"] for c in _CLASSES}

_SUB_TO_BASE = {'6': '1', '7': '1', '8': '1', '9': '1', '10': '1', '11': '1', '12': '1', '20': '1', '21': '1', '22': '1', '23': '1', '24': '1', '25': '1', '26': '1', '30': '2', '15': '2', '14': '2', '13': '2', '16': '2', '27': '2', '28': '2', '17': '5', '47': '5', '49': '5', '18': '5', '48': '5', '46': '5', '52': '29', '53': '29', '54': '29', '55': '29', '56': '29', '57': '29', '38': '37', '43': '37', '39': '37', '40': '37', '41': '37', '42': '37'}
_STATIC_FILTERS = {'1': [{'key': 'class', 'name': '类型', 'value': [{'n': '全部', 'v': ''}, {'n': '动作片', 'v': '6'}, {'n': '爱情片', 'v': '7'}, {'n': '科幻片', 'v': '8'}, {'n': '恐怖片', 'v': '9'}, {'n': '战争片', 'v': '10'}, {'n': '喜剧片', 'v': '11'}, {'n': '剧情片', 'v': '12'}, {'n': '惊悚片', 'v': '20'}, {'n': '恋爱片', 'v': '21'}, {'n': '悬疑片', 'v': '22'}, {'n': '奇幻片', 'v': '23'}, {'n': '纪实片', 'v': '24'}, {'n': '军事片', 'v': '25'}, {'n': '犯罪片', 'v': '26'}]}, {'key': 'year', 'name': '年份', 'value': [{'n': '全部', 'v': ''}, {'n': '2026', 'v': '2026'}, {'n': '2025', 'v': '2025'}, {'n': '2024', 'v': '2024'}, {'n': '2023', 'v': '2023'}, {'n': '2022', 'v': '2022'}, {'n': '2021', 'v': '2021'}, {'n': '2020', 'v': '2020'}, {'n': '2019', 'v': '2019'}, {'n': '2018', 'v': '2018'}, {'n': '2017', 'v': '2017'}, {'n': '2016', 'v': '2016'}, {'n': '2015', 'v': '2015'}, {'n': '2014', 'v': '2014'}, {'n': '2013', 'v': '2013'}, {'n': '2012', 'v': '2012'}, {'n': '2011', 'v': '2011'}, {'n': '2010', 'v': '2010'}]}, {'key': 'lang', 'name': '语言', 'value': [{'n': '全部', 'v': ''}, {'n': '国语', 'v': '国语'}, {'n': '英语', 'v': '英语'}, {'n': '粤语', 'v': '粤语'}, {'n': '闽南语', 'v': '闽南语'}, {'n': '韩语', 'v': '韩语'}, {'n': '日语', 'v': '日语'}, {'n': '法语', 'v': '法语'}, {'n': '德语', 'v': '德语'}, {'n': '其它', 'v': '其它'}]}, {'key': 'letter', 'name': '字母', 'value': [{'n': '全部', 'v': ''}, {'n': 'A', 'v': 'A'}, {'n': 'B', 'v': 'B'}, {'n': 'C', 'v': 'C'}, {'n': 'D', 'v': 'D'}, {'n': 'E', 'v': 'E'}, {'n': 'F', 'v': 'F'}, {'n': 'G', 'v': 'G'}, {'n': 'H', 'v': 'H'}, {'n': 'I', 'v': 'I'}, {'n': 'J', 'v': 'J'}, {'n': 'K', 'v': 'K'}, {'n': 'L', 'v': 'L'}, {'n': 'M', 'v': 'M'}, {'n': 'N', 'v': 'N'}, {'n': 'O', 'v': 'O'}, {'n': 'P', 'v': 'P'}, {'n': 'Q', 'v': 'Q'}, {'n': 'R', 'v': 'R'}, {'n': 'S', 'v': 'S'}, {'n': 'T', 'v': 'T'}, {'n': 'U', 'v': 'U'}, {'n': 'V', 'v': 'V'}, {'n': 'W', 'v': 'W'}, {'n': 'X', 'v': 'X'}, {'n': 'Y', 'v': 'Y'}, {'n': 'Z', 'v': 'Z'}, {'n': '0-9', 'v': '0-9'}]}], '2': [{'key': 'class', 'name': '类型', 'value': [{'n': '全部', 'v': ''}, {'n': '大陆剧', 'v': '30'}, {'n': '韩剧', 'v': '15'}, {'n': '美剧', 'v': '14'}, {'n': '港剧', 'v': '13'}, {'n': '日剧', 'v': '16'}, {'n': '台剧', 'v': '27'}, {'n': '泰剧', 'v': '28'}]}, {'key': 'year', 'name': '年份', 'value': [{'n': '全部', 'v': ''}, {'n': '2026', 'v': '2026'}, {'n': '2025', 'v': '2025'}, {'n': '2024', 'v': '2024'}, {'n': '2023', 'v': '2023'}, {'n': '2022', 'v': '2022'}, {'n': '2021', 'v': '2021'}, {'n': '2020', 'v': '2020'}, {'n': '2019', 'v': '2019'}, {'n': '2018', 'v': '2018'}, {'n': '2017', 'v': '2017'}, {'n': '2016', 'v': '2016'}, {'n': '2015', 'v': '2015'}, {'n': '2014', 'v': '2014'}, {'n': '2013', 'v': '2013'}, {'n': '2012', 'v': '2012'}, {'n': '2011', 'v': '2011'}, {'n': '2010', 'v': '2010'}, {'n': '2009', 'v': '2009'}, {'n': '2008', 'v': '2008'}, {'n': '2006', 'v': '2006'}, {'n': '2005', 'v': '2005'}, {'n': '2004', 'v': '2004'}]}, {'key': 'lang', 'name': '语言', 'value': [{'n': '全部', 'v': ''}, {'n': '国语', 'v': '国语'}, {'n': '英语', 'v': '英语'}, {'n': '粤语', 'v': '粤语'}, {'n': '闽南语', 'v': '闽南语'}, {'n': '韩语', 'v': '韩语'}, {'n': '日语', 'v': '日语'}, {'n': '其它', 'v': '其它'}]}, {'key': 'letter', 'name': '字母', 'value': [{'n': '全部', 'v': ''}, {'n': 'A', 'v': 'A'}, {'n': 'B', 'v': 'B'}, {'n': 'C', 'v': 'C'}, {'n': 'D', 'v': 'D'}, {'n': 'E', 'v': 'E'}, {'n': 'F', 'v': 'F'}, {'n': 'G', 'v': 'G'}, {'n': 'H', 'v': 'H'}, {'n': 'I', 'v': 'I'}, {'n': 'J', 'v': 'J'}, {'n': 'K', 'v': 'K'}, {'n': 'L', 'v': 'L'}, {'n': 'M', 'v': 'M'}, {'n': 'N', 'v': 'N'}, {'n': 'O', 'v': 'O'}, {'n': 'P', 'v': 'P'}, {'n': 'Q', 'v': 'Q'}, {'n': 'R', 'v': 'R'}, {'n': 'S', 'v': 'S'}, {'n': 'T', 'v': 'T'}, {'n': 'U', 'v': 'U'}, {'n': 'V', 'v': 'V'}, {'n': 'W', 'v': 'W'}, {'n': 'X', 'v': 'X'}, {'n': 'Y', 'v': 'Y'}, {'n': 'Z', 'v': 'Z'}, {'n': '0-9', 'v': '0-9'}]}], '5': [{'key': 'class', 'name': '类型', 'value': [{'n': '全部', 'v': ''}, {'n': '大陆动漫', 'v': '17'}, {'n': '日本动漫', 'v': '47'}, {'n': '欧美动漫', 'v': '49'}, {'n': '香港动漫', 'v': '18'}, {'n': '韩国动漫', 'v': '48'}, {'n': '台湾动漫', 'v': '46'}]}, {'key': 'year', 'name': '年份', 'value': [{'n': '全部', 'v': ''}, {'n': '2026', 'v': '2026'}, {'n': '2025', 'v': '2025'}, {'n': '2024', 'v': '2024'}, {'n': '2023', 'v': '2023'}, {'n': '2022', 'v': '2022'}, {'n': '2021', 'v': '2021'}, {'n': '2020', 'v': '2020'}, {'n': '2019', 'v': '2019'}, {'n': '2018', 'v': '2018'}, {'n': '2017', 'v': '2017'}, {'n': '2016', 'v': '2016'}, {'n': '2015', 'v': '2015'}, {'n': '2014', 'v': '2014'}, {'n': '2013', 'v': '2013'}, {'n': '2012', 'v': '2012'}, {'n': '2011', 'v': '2011'}, {'n': '2010', 'v': '2010'}]}, {'key': 'lang', 'name': '语言', 'value': [{'n': '全部', 'v': ''}, {'n': '国语', 'v': '国语'}, {'n': '英语', 'v': '英语'}, {'n': '粤语', 'v': '粤语'}, {'n': '闽南语', 'v': '闽南语'}, {'n': '韩语', 'v': '韩语'}, {'n': '日语', 'v': '日语'}, {'n': '其它', 'v': '其它'}]}, {'key': 'letter', 'name': '字母', 'value': [{'n': '全部', 'v': ''}, {'n': 'A', 'v': 'A'}, {'n': 'B', 'v': 'B'}, {'n': 'C', 'v': 'C'}, {'n': 'D', 'v': 'D'}, {'n': 'E', 'v': 'E'}, {'n': 'F', 'v': 'F'}, {'n': 'G', 'v': 'G'}, {'n': 'H', 'v': 'H'}, {'n': 'I', 'v': 'I'}, {'n': 'J', 'v': 'J'}, {'n': 'K', 'v': 'K'}, {'n': 'L', 'v': 'L'}, {'n': 'M', 'v': 'M'}, {'n': 'N', 'v': 'N'}, {'n': 'O', 'v': 'O'}, {'n': 'P', 'v': 'P'}, {'n': 'Q', 'v': 'Q'}, {'n': 'R', 'v': 'R'}, {'n': 'S', 'v': 'S'}, {'n': 'T', 'v': 'T'}, {'n': 'U', 'v': 'U'}, {'n': 'V', 'v': 'V'}, {'n': 'W', 'v': 'W'}, {'n': 'X', 'v': 'X'}, {'n': 'Y', 'v': 'Y'}, {'n': 'Z', 'v': 'Z'}, {'n': '0-9', 'v': '0-9'}]}], '29': [{'key': 'class', 'name': '类型', 'value': [{'n': '全部', 'v': ''}, {'n': '总裁短剧', 'v': '52'}, {'n': '神豪短剧', 'v': '53'}, {'n': '穿越重生短剧', 'v': '54'}, {'n': '都市短剧', 'v': '55'}, {'n': '年代短剧', 'v': '56'}, {'n': '长篇短剧', 'v': '57'}]}, {'key': 'year', 'name': '年份', 'value': [{'n': '全部', 'v': ''}, {'n': '2026', 'v': '2026'}, {'n': '2025', 'v': '2025'}, {'n': '2024', 'v': '2024'}, {'n': '2023', 'v': '2023'}, {'n': '2022', 'v': '2022'}, {'n': '2021', 'v': '2021'}, {'n': '2020', 'v': '2020'}, {'n': '2019', 'v': '2019'}, {'n': '2018', 'v': '2018'}, {'n': '2017', 'v': '2017'}, {'n': '2016', 'v': '2016'}, {'n': '2015', 'v': '2015'}, {'n': '2014', 'v': '2014'}, {'n': '2013', 'v': '2013'}, {'n': '2012', 'v': '2012'}, {'n': '2011', 'v': '2011'}, {'n': '2010', 'v': '2010'}]}, {'key': 'lang', 'name': '语言', 'value': [{'n': '全部', 'v': ''}, {'n': '国语', 'v': '国语'}, {'n': '英语', 'v': '英语'}, {'n': '粤语', 'v': '粤语'}, {'n': '闽南语', 'v': '闽南语'}, {'n': '韩语', 'v': '韩语'}, {'n': '日语', 'v': '日语'}, {'n': '其它', 'v': '其它'}]}, {'key': 'letter', 'name': '字母', 'value': [{'n': '全部', 'v': ''}, {'n': 'A', 'v': 'A'}, {'n': 'B', 'v': 'B'}, {'n': 'C', 'v': 'C'}, {'n': 'D', 'v': 'D'}, {'n': 'E', 'v': 'E'}, {'n': 'F', 'v': 'F'}, {'n': 'G', 'v': 'G'}, {'n': 'H', 'v': 'H'}, {'n': 'I', 'v': 'I'}, {'n': 'J', 'v': 'J'}, {'n': 'K', 'v': 'K'}, {'n': 'L', 'v': 'L'}, {'n': 'M', 'v': 'M'}, {'n': 'N', 'v': 'N'}, {'n': 'O', 'v': 'O'}, {'n': 'P', 'v': 'P'}, {'n': 'Q', 'v': 'Q'}, {'n': 'R', 'v': 'R'}, {'n': 'S', 'v': 'S'}, {'n': 'T', 'v': 'T'}, {'n': 'U', 'v': 'U'}, {'n': 'V', 'v': 'V'}, {'n': 'W', 'v': 'W'}, {'n': 'X', 'v': 'X'}, {'n': 'Y', 'v': 'Y'}, {'n': 'Z', 'v': 'Z'}, {'n': '0-9', 'v': '0-9'}]}], '37': [{'key': 'class', 'name': '类型', 'value': [{'n': '全部', 'v': ''}, {'n': '大陆综艺', 'v': '38'}, {'n': '欧美综艺', 'v': '43'}, {'n': '香港综艺', 'v': '39'}, {'n': '台湾综艺', 'v': '40'}, {'n': '日本综艺', 'v': '41'}, {'n': '韩国综艺', 'v': '42'}]}, {'key': 'year', 'name': '年份', 'value': [{'n': '全部', 'v': ''}, {'n': '2026', 'v': '2026'}, {'n': '2025', 'v': '2025'}, {'n': '2024', 'v': '2024'}, {'n': '2023', 'v': '2023'}, {'n': '2022', 'v': '2022'}, {'n': '2021', 'v': '2021'}, {'n': '2020', 'v': '2020'}, {'n': '2019', 'v': '2019'}, {'n': '2018', 'v': '2018'}, {'n': '2017', 'v': '2017'}, {'n': '2016', 'v': '2016'}, {'n': '2015', 'v': '2015'}, {'n': '2014', 'v': '2014'}, {'n': '2013', 'v': '2013'}, {'n': '2012', 'v': '2012'}, {'n': '2011', 'v': '2011'}, {'n': '2010', 'v': '2010'}]}, {'key': 'lang', 'name': '语言', 'value': [{'n': '全部', 'v': ''}, {'n': '国语', 'v': '国语'}, {'n': '英语', 'v': '英语'}, {'n': '粤语', 'v': '粤语'}, {'n': '闽南语', 'v': '闽南语'}, {'n': '韩语', 'v': '韩语'}, {'n': '日语', 'v': '日语'}, {'n': '其它', 'v': '其它'}]}, {'key': 'letter', 'name': '字母', 'value': [{'n': '全部', 'v': ''}, {'n': 'A', 'v': 'A'}, {'n': 'B', 'v': 'B'}, {'n': 'C', 'v': 'C'}, {'n': 'D', 'v': 'D'}, {'n': 'E', 'v': 'E'}, {'n': 'F', 'v': 'F'}, {'n': 'G', 'v': 'G'}, {'n': 'H', 'v': 'H'}, {'n': 'I', 'v': 'I'}, {'n': 'J', 'v': 'J'}, {'n': 'K', 'v': 'K'}, {'n': 'L', 'v': 'L'}, {'n': 'M', 'v': 'M'}, {'n': 'N', 'v': 'N'}, {'n': 'O', 'v': 'O'}, {'n': 'P', 'v': 'P'}, {'n': 'Q', 'v': 'Q'}, {'n': 'R', 'v': 'R'}, {'n': 'S', 'v': 'S'}, {'n': 'T', 'v': 'T'}, {'n': 'U', 'v': 'U'}, {'n': 'V', 'v': 'V'}, {'n': 'W', 'v': 'W'}, {'n': 'X', 'v': 'X'}, {'n': 'Y', 'v': 'Y'}, {'n': 'Z', 'v': 'Z'}, {'n': '0-9', 'v': '0-9'}]}]}

_RE_CARD = re.compile(
    r'<a\b([^>]*\bclass\s*=\s*["\'][^"\']*stui-vodlist__thumb[^"\']*["\'][^>]*)>([\s\S]*?)</a>',
    re.I,
)
_RE_DETAIL_ID = re.compile(r'/detail/(\d+)\.html', re.I)
_RE_PLAY_PATH = re.compile(r'/play/(\d+)_(\d+)_(\d+)\.html', re.I)


def _attr(attrs, name):
    m = re.search(r'(?:^|\s)%s\s*=\s*["\']([^"\']*)["\']' % re.escape(name), attrs or "", re.I)
    return m.group(1) if m else ""


def _strip_tags(s):
    return re.sub(r'<[^>]+>', '', s or '')


def _clean(s):
    if s is None:
        return ""
    s = str(s)
    s = (s.replace('&nbsp;', ' ').replace('\xa0', ' ')
          .replace('&amp;', '&').replace('&quot;', '"')
          .replace('&#39;', "'").replace('&lt;', '<').replace('&gt;', '>'))
    s = re.sub(r'[ \t\r\f\v]+', ' ', s)
    s = re.sub(r'\n\s*\n+', '\n', s)
    return s.strip()


def _clean_person(s):
    s = _clean(s)
    s = s.replace('&nbsp;', ' ')
    return re.sub(r'\s+', ' ', s).strip(' ,，/、')


def _abs_url(u, base):
    u = _clean(u)
    if not u:
        return ""
    if u.startswith('//'):
        return 'https:' + u
    if u.startswith('http://') or u.startswith('https://'):
        return u
    if u.startswith('/'):
        return base.rstrip('/') + u
    return urllib.parse.urljoin(base.rstrip('/') + '/', u)


class Spider(_BaseSpider):

    def getName(self):
        return NAME

    def init(self, extend=""):
        try:
            self.extend = json.loads(extend) if isinstance(extend, str) and extend else (extend or {})
        except Exception:
            self.extend = {}
        if not isinstance(self.extend, dict):
            self.extend = {}
        self.site_url = (self.extend.get("site") or HOST).rstrip('/')
        self.headers = {
            'User-Agent': UA,
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
            'Accept-Language': 'zh-CN,zh;q=0.9',
            'Referer': self.site_url + '/',
            'Connection': 'keep-alive',
        }
        self._session = None
        self._play_cache = {}
        self._home_cache = (0.0, None)
        self._home_warm_started = False
        self.log("init site=%s" % self.site_url)

    # ===================== 基础网络 =====================
    def _ensure(self):
        if self._session is None:
            import requests
            s = requests.Session()
            try:
                s.verify = False
            except Exception:
                pass
            try:
                import urllib3
                urllib3.disable_warnings()
            except Exception:
                pass
            ad = requests.adapters.HTTPAdapter(pool_connections=10, pool_maxsize=10, max_retries=0)
            s.mount('https://', ad)
            s.mount('http://', ad)
            self._session = s
        return self._session

    def _get(self, url, timeout=15, tries=3, headers=None):
        url = _abs_url(url, self.site_url)
        if not url:
            return None
        last = None
        for attempt in range(max(1, int(tries))):
            try:
                h = dict(self.headers)
                if headers:
                    h.update(headers)
                r = self._ensure().get(url, headers=h, timeout=timeout,
                                       verify=False, allow_redirects=True)
                last = r
                if r.status_code == 200 and r.content:
                    try:
                        r.encoding = 'utf-8'
                    except Exception:
                        pass
                    return r
                # 403/429/5xx 抖动重试
                if r.status_code in (403, 429, 500, 502, 503, 504):
                    time.sleep(0.28 * (attempt + 1))
            except Exception as e:
                last = e
                if attempt >= 1:
                    self.log("GET ERR(%d) %s: %s" % (attempt + 1, url[:120], e))
                time.sleep(0.25 * (attempt + 1))
        return None

    def _get_html(self, url, timeout=15, tries=3, headers=None):
        r = self._get(url, timeout=timeout, tries=tries, headers=headers)
        if r is not None and getattr(r, 'status_code', 0) == 200:
            return r.text or ''
        return ''

    # ===================== 卡片/页数解析 =====================
    def _parse_cards(self, html_text, scoped=False):
        out = []
        seen = set()
        region = html_text or ''
        if scoped:
            m = re.search(
                r'<ul[^>]*class=["\'][^"\']*stui-vodlist__media[^"\']*["\'][^>]*>([\s\S]*?)</ul>',
                region, re.I)
            region = m.group(1) if m else ''
        for m in _RE_CARD.finditer(region):
            attrs, body = m.group(1), m.group(2)
            href = _attr(attrs, 'href')
            hm = _RE_DETAIL_ID.search(href)
            if not hm:
                continue
            vid = hm.group(1)
            if vid in seen:
                continue
            seen.add(vid)
            title = _clean(_attr(attrs, 'title'))
            if not title:
                title = _clean(_strip_tags(body))
            pic = (_attr(attrs, 'data-original') or _attr(attrs, 'data-src')
                   or _attr(attrs, 'src'))
            if not pic or 'load.gif' in pic:
                im = re.search(r'<img[^>]*>', body, re.I)
                if im:
                    pic = _attr(im.group(0), 'data-original') or _attr(im.group(0), 'data-src') or pic
            rem = ""
            rm = re.search(r'<span[^>]*class=["\'][^"\']*pic-text[^"\']*["\'][^>]*>([\s\S]*?)</span>',
                           body, re.I)
            if rm:
                rem = _clean(_strip_tags(rm.group(1)))
            out.append({
                'vod_id': vid,
                'vod_name': title[:100],
                'vod_pic': _abs_url(pic, self.site_url) or DEFAULT_PIC,
                'vod_remarks': rem,
            })
        return out

    def _parse_page_info(self, html_text):
        """返回 (当前页, 总页数)。站点页头 <span class="num">1/669</span>。"""
        h = html_text or ''
        m = re.search(r'<span[^>]*class=["\'][^"\']*\bnum\b[^"\']*["\'][^>]*>\s*(\d+)\s*/\s*(\d+)\s*</span>',
                      h, re.I)
        if m:
            return int(m.group(1)), max(1, int(m.group(2)))
        pages = [int(x) for x in re.findall(r'/page/(\d+)\.html', h)]
        if pages:
            return 1, max(pages)
        return 1, 1

    # ===================== 契约: 首页 =====================
    def homeContent(self, filter=False):
        try:
            return {
                'class': copy.deepcopy(_CLASSES),
                'filters': copy.deepcopy(_STATIC_FILTERS),
            }
        except Exception as e:
            self.log("homeContent ERR:", e)
            return {'class': [], 'filters': {}}

    def _warm_home_cards(self):
        try:
            html = self._get_html(self.site_url + '/', timeout=10, tries=2)
            cards = self._parse_cards(html) if html else []
            if cards:
                self._home_cache = (time.time(), cards)
                self.log("home warm cards=%d" % len(cards))
        except Exception as e:
            self.log("home warm ERR:", e)
        finally:
            self._home_warm_started = False

    def homeVideoContent(self):
        try:
            now = time.time()
            ts, cards = self._home_cache
            if cards and now - ts < 180:
                return {'list': cards}
            if not self._home_warm_started:
                self._home_warm_started = True
                threading.Thread(target=self._warm_home_cards, daemon=True).start()
            return {'list': cards or []}
        except Exception as e:
            self.log("homeVideoContent ERR:", e)
            return {'list': []}

    # ===================== 契约: 分类/筛选 =====================
    def _norm_extend(self, extend):
        if isinstance(extend, str):
            try:
                extend = json.loads(extend)
            except Exception:
                extend = {}
        if not isinstance(extend, dict):
            extend = {}
        return extend

    def _allowed_vals(self, base_tid, key):
        vals = ['']
        for grp in _STATIC_FILTERS.get(base_tid, []):
            if grp.get('key') == key:
                vals.extend([x.get('v', '') for x in grp.get('value', [])])
        return set(vals)

    def _category_url(self, tid, page, extend=None):
        ext = self._norm_extend(extend)
        base_tid = tid
        # 类型筛选=子分类 tid；若传了子类 tid 也归一到父类筛选表
        if str(tid) in _SUB_TO_BASE:
            base_tid = _SUB_TO_BASE[str(tid)]
        sel = _clean(ext.get('class') or '')
        if sel and sel in _SUB_TO_BASE and _SUB_TO_BASE[sel] == base_tid:
            use_tid = sel
        elif str(tid) in _SUB_TO_BASE:
            use_tid = str(tid)
        else:
            use_tid = base_tid
        suffix = ""
        for key in ('year', 'lang', 'letter'):
            val = _clean(ext.get(key) or '')
            if val and val in self._allowed_vals(base_tid, key):
                suffix += "/%s/%s" % (key, urllib.parse.quote(val, safe=''))
        url = "%s/show/%s%s" % (self.site_url, use_tid, suffix)
        pg = int(page or 1)
        if pg > 1:
            url += "/page/%d" % pg
        return url + ".html"

    def categoryContent(self, tid, pg, filter, extend):
        page = 1
        try:
            page = max(1, int(pg or 1))
        except Exception:
            page = 1
        tid = _clean(tid)
        try:
            if tid not in _CLASS_NAMES and tid not in _SUB_TO_BASE:
                return {'list': [], 'page': page, 'pagecount': 1,
                        'limit': _SHOW_LIMIT, 'total': 0}
            url = self._category_url(tid, page, extend)
            html = self._get_html(url, timeout=10, tries=2)
            if not html:
                self.log("category EMPTY tid=%s page=%s url=%s" % (tid, page, url[:150]))
                return {'list': [], 'page': page, 'pagecount': 1,
                        'limit': _SHOW_LIMIT, 'total': 0}
            cards = self._parse_cards(html)
            cur, pagecount = self._parse_page_info(html)
            if pagecount < 1:
                pagecount = 1
            total = 0
            if pagecount <= 1:
                total = len(cards)
            elif page >= pagecount:
                total = (pagecount - 1) * _SHOW_LIMIT + len(cards)
            else:
                total = pagecount * _SHOW_LIMIT
                try:
                    last_url = self._category_url(tid, pagecount, extend)
                    last_html = self._get_html(last_url, timeout=8, tries=1)
                    if last_html:
                        last_cards = self._parse_cards(last_html)
                        total = (pagecount - 1) * _SHOW_LIMIT + len(last_cards)
                except Exception as e:
                    self.log("category last page ERR:", e)
            self.log("category tid=%s page=%s cards=%d total=%d pages=%d url=%s" % (
                tid, page, len(cards), total, pagecount, url[:150]))
            return {'list': cards, 'page': page, 'pagecount': pagecount,
                    'limit': _SHOW_LIMIT, 'total': int(total)}
        except Exception as e:
            self.log("categoryContent ERR:", e)
            return {'list': [], 'page': page, 'pagecount': 1,
                    'limit': _SHOW_LIMIT, 'total': 0}

    # ===================== 契约: 搜索 =====================
    def _search_url(self, kw, page):
        if page <= 1:
            return self.site_url + "/search.html?" + urllib.parse.urlencode({'wd': kw})
        return "%s/search/page/%d/wd/%s.html" % (
            self.site_url, page, urllib.parse.quote(kw, safe=''))

    def _search_html(self, kw, page):
        url = self._search_url(kw, page)
        for attempt in range(4):
            html = self._get_html(url, timeout=12, tries=2)
            if html and ('<title>系统提示' in html or
                         ('系统提示' in html and 'stui-vodlist' not in html and len(html) < 2000)):
                self.log("search flood-control, wait 3.2s")
                time.sleep(3.2)
                continue
            return html
        return ''

    def searchContent(self, key, quick=False, pg="1"):
        page = 1
        try:
            page = max(1, int(pg or 1))
        except Exception:
            page = 1
        kw = _clean(key)
        try:
            if not kw:
                return {'list': [], 'page': 1, 'pagecount': 1,
                        'limit': _SEARCH_LIMIT, 'total': 0}
            html = self._search_html(kw, page)
            if not html:
                return {'list': [], 'page': page, 'pagecount': 1,
                        'limit': _SEARCH_LIMIT, 'total': 0}
            cards = self._parse_cards(html, scoped=True)
            cur, pagecount = self._parse_page_info(html)
            if pagecount < 1:
                pagecount = 1
            if pagecount <= 1:
                total = len(cards)
            elif page >= pagecount:
                total = (pagecount - 1) * _SEARCH_LIMIT + len(cards)
            else:
                total = pagecount * _SEARCH_LIMIT
                try:
                    last_html = self._search_html(kw, pagecount)
                    if last_html:
                        last_cards = self._parse_cards(last_html, scoped=True)
                        total = (pagecount - 1) * _SEARCH_LIMIT + len(last_cards)
                except Exception as e:
                    self.log("search last page ERR:", e)
            if page == 1 and not cards and pagecount <= 1:
                total = 0
            self.log("search kw=%s page=%s cards=%d total=%d pages=%d" % (
                kw, page, len(cards), total, pagecount))
            return {'list': cards, 'page': page, 'pagecount': pagecount,
                    'limit': _SEARCH_LIMIT, 'total': int(total)}
        except Exception as e:
            self.log("searchContent ERR:", e)
            return {'list': [], 'page': page, 'pagecount': 1,
                    'limit': _SEARCH_LIMIT, 'total': 0}

    def searchContentPage(self, key, quick=False, pg="1"):
        try:
            return self.searchContent(key, quick, pg)
        except Exception:
            return {'list': [], 'page': 1, 'pagecount': 1,
                    'limit': _SEARCH_LIMIT, 'total': 0}

    # ===================== 契约: 详情 =====================
    def _detail_url(self, vid):
        raw = _clean(vid)
        if not raw:
            return ""
        m = _RE_DETAIL_ID.search(raw)
        if m:
            return self.site_url + "/detail/%s.html" % m.group(1)
        m = re.match(r'^(\d+)$', raw)
        if m:
            return self.site_url + "/detail/%s.html" % m.group(1)
        return ""

    def _parse_people(self, phtml, label):
        anchors = [_clean_person(_strip_tags(x)) for x in
                   re.findall(r'<a\b[^>]*>([\s\S]*?)</a>', phtml or '', re.I)]
        anchors = [x for x in anchors if x]
        if anchors:
            return ", ".join(anchors)
        text = _clean(_strip_tags(phtml))
        text = re.sub(r'^\s*%s\s*[：:]\s*' % re.escape(label), '', text)
        return _clean_person(text)

    def _parse_detail_lines(self, html_text):
        lines = []
        try:
            blocks = re.split(
                r'<div[^>]*class=["\'][^"\']*\bplaylist\b[^"\']*["\'][^>]*>',
                html_text or '', flags=re.I)
            for block in blocks[1:]:
                hm = re.search(r'<h3[^>]*class=["\'][^"\']*title[^"\']*["\'][^>]*>([\s\S]*?)</h3>',
                               block, re.I)
                if not hm:
                    continue
                name = _clean(_strip_tags(hm.group(1)))
                if not name:
                    continue
                um = re.search(r'<ul[^>]*class=["\'][^"\']*stui-content__playlist[^"\']*["\'][^>]*>([\s\S]*?)</ul>',
                               block, re.I)
                if not um:
                    continue
                eps = []
                seen = set()
                for am in re.finditer(r'<a\b[^>]*href=["\']([^"\']*?/play/(\d+)_(\d+)_(\d+)\.html)["\'][^>]*>([\s\S]*?)</a>',
                                      um.group(1), re.I):
                    href, vid, sid, nid, epname = am.groups()
                    if href in seen:
                        continue
                    seen.add(href)
                    name2 = _clean(_strip_tags(epname)) or ("第%s集" % nid)
                    eps.append("%s$%s" % (name2, _abs_url(href, self.site_url)))
                if eps:
                    lines.append((name, eps))
        except Exception as e:
            self.log("detail lines ERR:", e)
        return lines

    def detailContent(self, ids):
        try:
            if not ids:
                return {'list': []}
            raw_id = ids[0] if isinstance(ids, (list, tuple)) else ids
            if isinstance(raw_id, dict):
                raw_id = raw_id.get('vod_id') or raw_id.get('id') or ''
            url = self._detail_url(raw_id)
            if not url:
                return {'list': []}
            html = self._get_html(url, timeout=15, tries=2)
            if not html:
                self.log("detail EMPTY url=%s" % url)
                return {'list': []}
            vid_m = _RE_DETAIL_ID.search(url)
            vid = vid_m.group(1) if vid_m else str(raw_id)

            tm = re.search(r'<h1[^>]*class=["\'][^"\']*title[^"\']*["\'][^>]*>([\s\S]*?)</h1>',
                           html, re.I)
            title = _clean(_strip_tags(tm.group(1))) if tm else ""

            # 封面 & 备注
            pic = ""
            cm = re.search(r'<div[^>]*class=["\'][^"\']*stui-content__thumb[^"\']*["\'][^>]*>([\s\S]*?)</div>',
                           html, re.I)
            if cm:
                im = re.search(r'<img[^>]*>', cm.group(1), re.I)
                if im:
                    pic = _attr(im.group(0), 'data-original') or _attr(im.group(0), 'data-src') or _attr(im.group(0), 'src')
            if not pic:
                im = re.search(r'<img[^>]*class=["\'][^"\']*lazyload[^"\']*["\'][^>]*>', html, re.I)
                if im:
                    pic = _attr(im.group(0), 'data-original') or _attr(im.group(0), 'data-src') or ""
            remarks = ""
            if cm:
                rm = re.search(r'<span[^>]*class=["\'][^"\']*pic-text[^"\']*["\'][^>]*>([\s\S]*?)</span>',
                               cm.group(1), re.I)
                if rm:
                    remarks = _clean(_strip_tags(rm.group(1)))

            # 评分（0/0.0 占位清洗为空）
            score = ""
            sm = re.search(r'<div[^>]*class=["\'][^"\']*score[^"\']*["\'][^>]*>[\s\S]*?'
                           r'<span[^>]*class=["\'][^"\']*branch[^"\']*["\'][^>]*>([\s\S]*?)</span>',
                           html, re.I)
            if sm:
                sc = _clean(_strip_tags(sm.group(1)))
                try:
                    if float(sc) > 0:
                        score = sc
                except Exception:
                    score = sc if sc and sc not in ('0', '0.0') else ""

            # 主演 / 导演（p.data 原序）
            actor, director = "", ""
            for pm in re.finditer(r'<p[^>]*class=["\'][^"\']*\bdata\b[^"\']*["\'][^>]*>([\s\S]*?)</p>',
                                  html, re.I):
                phtml = pm.group(1)
                ptxt = _strip_tags(phtml)
                if '主演' in ptxt and not actor:
                    actor = self._parse_people(phtml, '主演')
                elif '导演' in ptxt and not director:
                    director = self._parse_people(phtml, '导演')

            # 主分类 breadcrumb（详情页只显示主类，不造其它字段）
            vod_class = ""
            bm = re.search(r'<li[^>]*class=["\'][^"\']*active[^"\']*["\'][^>]*>\s*'
                           r'<a[^>]*href=["\'][^"\']*/type/(\d+)\.html["\'][^>]*>([\s\S]*?)</a>',
                           html, re.I)
            if bm:
                vod_class = _clean(_strip_tags(bm.group(2))) or _CLASS_NAMES.get(bm.group(1), "")

            # 简介全文：优先 #desc 剧情简介块的正文；兜底 p.desc 短简介
            desc = ""
            dm = re.search(r'<div[^>]*id=["\']desc["\'][^>]*>([\s\S]*?)</div>\s*</div>\s*</div>',
                           html, re.I)
            if dm:
                dpm = re.search(r'<p[^>]*>([\s\S]*?)</p>', dm.group(1), re.I)
                if dpm:
                    desc = _clean(_strip_tags(dpm.group(1)))
            if not desc:
                pm = re.search(r'<p[^>]*class=["\'][^"\']*\bdesc\b[^"\']*["\'][^>]*>([\s\S]*?)</p>',
                               html, re.I)
                if pm:
                    desc = _clean(_strip_tags(pm.group(1)))
                    desc = re.sub(r'^\s*简介\s*[：:]\s*', '', desc)
            content = INTRO_PREFIX + ("\n" + desc if desc else "")

            lines = self._parse_detail_lines(html)
            if not title and not lines:
                self.log("detail invalid/empty vid=%s" % vid)
                return {'list': []}
            froms = [x[0] for x in lines]
            play_urls = ["#".join(x[1]) for x in lines]

            vod = {
                'vod_id': vid,
                'vod_name': title[:100],
                'vod_pic': _abs_url(pic, self.site_url) or DEFAULT_PIC,
                'vod_content': content,
                'vod_actor': actor,
                'vod_director': director,
                'vod_score': score,
                'vod_remarks': remarks,
                'vod_class': vod_class,
                'vod_year': "",
                'vod_area': "",
                'vod_lang': "",
                'vod_subtitle': "",
                'vod_play_from': "$$$".join(froms),
                'vod_play_url': "$$$".join(play_urls),
            }
            self.log("detail vid=%s name=%s score=%s lines=%d from=%s" % (
                vid, title[:30], score or '-', len(lines), "$$$".join(froms)))
            return {'list': [vod]}
        except Exception as e:
            self.log("detailContent ERR:", e)
            return {'list': []}

    # ===================== 契约: 播放 =====================
    def _extract_player_json(self, html_text):
        h = html_text or ''
        m = re.search(r'player_aaaa\s*=\s*', h)
        if not m:
            return {}
        i = h.find('{', m.end())
        if i < 0:
            return {}
        depth = 0
        quote = None
        esc = False
        for j in range(i, len(h)):
            ch = h[j]
            if quote:
                if esc:
                    esc = False
                elif ch == '\\':
                    esc = True
                elif ch == quote:
                    quote = None
                continue
            if ch in ('"', "'"):
                quote = ch
            elif ch == '{':
                depth += 1
            elif ch == '}':
                depth -= 1
                if depth == 0:
                    raw = h[i:j + 1]
                    try:
                        return json.loads(raw)
                    except Exception:
                        try:
                            return json.loads(raw.replace('\\/', '/'))
                        except Exception:
                            return {}
        return {}

    def _decode_mac_url(self, url, encrypt):
        s = str(url or '')
        if not s:
            return ""
        try:
            enc = int(encrypt or 0)
        except Exception:
            enc = 0
        try:
            if enc == 1:
                s = base64.b64decode(s + '===').decode('utf-8', 'ignore')
                s = urllib.parse.unquote(s)
            elif enc == 2:
                s = base64.b64decode(s + '===').decode('utf-8', 'ignore')
                s = base64.b64decode(s + '===').decode('utf-8', 'ignore')
                s = urllib.parse.unquote(s)
        except Exception:
            pass
        return _clean(s)

    def _resolve_master_m3u8(self, url):
        """master m3u8 取最高 BANDWIDTH 子流；失败原样返回 master。"""
        try:
            u = _clean(url)
            if '.m3u8' not in u.lower():
                return u
            r = self._ensure().get(u, headers={'User-Agent': UA}, timeout=4,
                                   verify=False, allow_redirects=True)
            if r.status_code != 200:
                return u
            text = r.text or ''
            if '#EXT-X-STREAM-INF' not in text:
                return u
            lines = text.splitlines()
            variants = []
            for i, line in enumerate(lines):
                if line.startswith('#EXT-X-STREAM-INF'):
                    bw = re.search(r'BANDWIDTH=(\d+)', line)
                    bwv = int(bw.group(1)) if bw else 0
                    nxt = ''
                    for k in range(i + 1, len(lines)):
                        x = lines[k].strip()
                        if x and not x.startswith('#'):
                            nxt = x
                            break
                    if nxt:
                        variants.append((bwv, urllib.parse.urljoin(u, nxt)))
            if not variants:
                return u
            variants.sort(key=lambda x: x[0], reverse=True)
            for bwv, child in variants:
                try:
                    cr = self._ensure().get(child, headers={'User-Agent': UA}, timeout=4,
                                            verify=False, allow_redirects=True)
                    if cr.status_code == 200 and cr.content:
                        return child
                except Exception:
                    continue
            return u
        except Exception:
            return url

    def playerContent(self, flag, id, vipFlags=None):
        try:
            raw = _clean(id)
            if not raw:
                return {'parse': 1, 'playUrl': '', 'url': '', 'header': {'User-Agent': UA}}
            # 允许传入完整 URL 或相对 /play/... 路径
            play_url = raw if raw.startswith('http') else (
                self.site_url + raw if raw.startswith('/') else _abs_url(raw, self.site_url))
            key = play_url
            now = time.time()
            hit = self._play_cache.get(key)
            if hit and now - hit[0] < 60 and hit[1]:
                return {'parse': 0, 'playUrl': '', 'url': hit[1], 'header': {'User-Agent': UA}}
            html = self._get_html(play_url, timeout=12, tries=2)
            if not html:
                return {'parse': 1, 'playUrl': '', 'url': play_url, 'header': {'User-Agent': UA}}
            pj = self._extract_player_json(html)
            direct = self._decode_mac_url(pj.get('url') or '', pj.get('encrypt', 0))
            if direct and (direct.startswith('http://') or direct.startswith('https://')):
                direct = self._resolve_master_m3u8(direct)
                self._play_cache[key] = (now, direct)
                self.log("player direct from=%s url=%s" % (pj.get('from') or flag, direct[:120]))
                return {'parse': 0, 'playUrl': '', 'url': direct,
                        'header': {'User-Agent': UA}}
            self.log("player fallback parse1 url=%s player_keys=%s" % (play_url[:120], list(pj.keys())[:5]))
            return {'parse': 1, 'playUrl': '', 'url': play_url,
                    'header': {'User-Agent': UA}}
        except Exception as e:
            self.log("playerContent ERR:", e)
            try:
                u = _clean(id)
                if u and not u.startswith('http'):
                    u = self.site_url + u if u.startswith('/') else _abs_url(u, self.site_url)
            except Exception:
                u = _clean(id)
            return {'parse': 1, 'playUrl': '', 'url': u,
                    'header': {'User-Agent': UA}}

    # ===================== 其余契约 =====================
    def localProxy(self, param):
        try:
            return [200, 'image/gif', b'', '']
        except Exception:
            return [200, 'image/gif', b'', '']

    def isVideoFormat(self, url):
        try:
            u = str(url or '').lower()
            return '.m3u8' in u or '.mp4' in u or u.startswith('http')
        except Exception:
            return False

    def manualVideoCheck(self):
        return False

    def destroy(self):
        try:
            if self._session is not None:
                self._session.close()
        except Exception:
            pass
        self._session = None
        self._play_cache = {}

    def close(self):
        self.destroy()
