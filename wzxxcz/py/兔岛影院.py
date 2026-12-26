# coding=utf-8
"""
兔岛影院 denengqipei.cn | TVBox Python 爬虫 
关键:
  - 混淆路由 /c-{tid}.html 分类 /v-{id}.html 详情 /p-{id}-{sid}-{nid}.html 播放
  - 字母序组合筛选 /ku/area/by/class/id/letter/page/year.html, 全部现抓网站
  - 实时分页 1/N + 现抓尾页零头, 影片/详情/播放零缓存零快照;
    仅尾页零头数 300s 短 TTL 且页数一变即失效, 网站一更新即同步
  - master m3u8 自动跟随最高带宽子清单, parse=0 秒播
  - 简介添加指定前缀
  - 成人/伦理精准过滤: 仅按片名词表剔除, 不误杀正常影片, 不影响其余影片数量实时同步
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
                print("[tudao]", *a)
            except Exception:
                pass

    Spider = _BaseSpider


HOST = "https://denengqipei.cn"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
UA_ALT = ("Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 "
          "(KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36")
DEFAULT_PIC = HOST + "/template/shoutu45/statics/img/load.gif"

INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"

CLASSES = [
    {"type_id": "8GtABC", "type_name": "电影"},
    {"type_id": "VvDiic", "type_name": "电视剧"},
    {"type_id": "vuEZAI", "type_name": "动漫"},
    {"type_id": "tXqZcB", "type_name": "综艺"},
    {"type_id": "kts263", "type_name": "短剧"},
]

# 筛选面板逐字抄自网站 /ku/id/{tid}.html, 顺序/选项/值/重复项与网站完全一致
FILTERS = {
    "8GtABC": [
        {"key": "type", "name": "按分类", "value": [{"n": "全部", "v": ""}, {"n": "动作片", "v": "BcclEj"}, {"n": "喜剧片", "v": "dzddeE"}, {"n": "科幻片", "v": "MJz0kG"}, {"n": "恐怖片", "v": "DAI1mc"}, {"n": "爱情片", "v": "L9JixI"}, {"n": "剧情片", "v": "u7P0QS"}, {"n": "战争片", "v": "c0GOxX"}, {"n": "记录片", "v": "Du4hzP"}, {"n": "伦理片", "v": "1N60cb"}, {"n": "动画片", "v": "NEWAQp"}]},
        {"key": "class", "name": "按剧情", "value": [{"n": "全部", "v": ""}, {"n": "喜剧", "v": "喜剧"}, {"n": "爱情", "v": "爱情"}, {"n": "恐怖", "v": "恐怖"}, {"n": "动作", "v": "动作"}, {"n": "科幻", "v": "科幻"}, {"n": "剧情", "v": "剧情"}, {"n": "战争", "v": "战争"}, {"n": "警匪", "v": "警匪"}, {"n": "犯罪", "v": "犯罪"}, {"n": "动画", "v": "动画"}, {"n": "奇幻", "v": "奇幻"}, {"n": "武侠", "v": "武侠"}, {"n": "冒险", "v": "冒险"}, {"n": "枪战", "v": "枪战"}, {"n": "恐怖", "v": "恐怖"}, {"n": "悬疑", "v": "悬疑"}, {"n": "惊悚", "v": "惊悚"}, {"n": "经典", "v": "经典"}, {"n": "青春", "v": "青春"}, {"n": "文艺", "v": "文艺"}, {"n": "微电影", "v": "微电影"}, {"n": "古装", "v": "古装"}, {"n": "历史", "v": "历史"}, {"n": "运动", "v": "运动"}, {"n": "农村", "v": "农村"}, {"n": "儿童", "v": "儿童"}, {"n": "网络电影", "v": "网络电影"}]},
        {"key": "area", "name": "按地区", "value": [{"n": "全部", "v": ""}, {"n": "大陆", "v": "大陆"}, {"n": "香港", "v": "香港"}, {"n": "台湾", "v": "台湾"}, {"n": "美国", "v": "美国"}, {"n": "法国", "v": "法国"}, {"n": "英国", "v": "英国"}, {"n": "日本", "v": "日本"}, {"n": "韩国", "v": "韩国"}, {"n": "德国", "v": "德国"}, {"n": "泰国", "v": "泰国"}, {"n": "印度", "v": "印度"}, {"n": "意大利", "v": "意大利"}, {"n": "西班牙", "v": "西班牙"}, {"n": "加拿大", "v": "加拿大"}, {"n": "其他", "v": "其他"}]},
        {"key": "year", "name": "按年份", "value": [{"n": "全部", "v": ""}, {"n": "2018", "v": "2018"}, {"n": "2017", "v": "2017"}, {"n": "2016", "v": "2016"}, {"n": "2015", "v": "2015"}, {"n": "2014", "v": "2014"}, {"n": "2013", "v": "2013"}, {"n": "2012", "v": "2012"}, {"n": "2011", "v": "2011"}, {"n": "2010", "v": "2010"}]},
        {"key": "letter", "name": "按字母", "value": [{"n": "全部", "v": ""}, {"n": "A", "v": "A"}, {"n": "B", "v": "B"}, {"n": "C", "v": "C"}, {"n": "D", "v": "D"}, {"n": "E", "v": "E"}, {"n": "F", "v": "F"}, {"n": "G", "v": "G"}, {"n": "H", "v": "H"}, {"n": "I", "v": "I"}, {"n": "J", "v": "J"}, {"n": "K", "v": "K"}, {"n": "L", "v": "L"}, {"n": "M", "v": "M"}, {"n": "N", "v": "N"}, {"n": "O", "v": "O"}, {"n": "P", "v": "P"}, {"n": "Q", "v": "Q"}, {"n": "R", "v": "R"}, {"n": "S", "v": "S"}, {"n": "T", "v": "T"}, {"n": "U", "v": "U"}, {"n": "V", "v": "V"}, {"n": "W", "v": "W"}, {"n": "X", "v": "X"}, {"n": "Y", "v": "Y"}, {"n": "Z", "v": "Z"}, {"n": "0-9", "v": "0-9"}]},
        {"key": "by", "name": "排序", "value": [{"n": "按时间", "v": "time"}, {"n": "按人气", "v": "hits"}, {"n": "按评分", "v": "score"}]},
    ],
    "VvDiic": [
        {"key": "type", "name": "按分类", "value": [{"n": "全部", "v": ""}, {"n": "国产剧", "v": "PdHU7n"}, {"n": "香港剧", "v": "bN7bio"}, {"n": "欧美剧", "v": "kwCLxc"}, {"n": "韩国剧", "v": "lVdEMa"}, {"n": "台湾剧", "v": "1QJuqz"}, {"n": "日本剧", "v": "EAYi9R"}, {"n": "泰国剧", "v": "P31U57"}, {"n": "海外剧", "v": "uPLgUo"}]},
        {"key": "class", "name": "按剧情", "value": [{"n": "全部", "v": ""}, {"n": "古装", "v": "古装"}, {"n": "战争", "v": "战争"}, {"n": "青春偶像", "v": "青春偶像"}, {"n": "喜剧", "v": "喜剧"}, {"n": "家庭", "v": "家庭"}, {"n": "犯罪", "v": "犯罪"}, {"n": "动作", "v": "动作"}, {"n": "奇幻", "v": "奇幻"}, {"n": "剧情", "v": "剧情"}, {"n": "历史", "v": "历史"}, {"n": "经典", "v": "经典"}, {"n": "乡村", "v": "乡村"}, {"n": "情景", "v": "情景"}, {"n": "商战", "v": "商战"}, {"n": "网剧", "v": "网剧"}, {"n": "其他", "v": "其他"}]},
        {"key": "area", "name": "按地区", "value": [{"n": "全部", "v": ""}, {"n": "内地", "v": "内地"}, {"n": "韩国", "v": "韩国"}, {"n": "香港", "v": "香港"}, {"n": "台湾", "v": "台湾"}, {"n": "日本", "v": "日本"}, {"n": "美国", "v": "美国"}, {"n": "泰国", "v": "泰国"}, {"n": "英国", "v": "英国"}, {"n": "新加坡", "v": "新加坡"}, {"n": "其他", "v": "其他"}]},
        {"key": "year", "name": "按年份", "value": [{"n": "全部", "v": ""}, {"n": "2018", "v": "2018"}, {"n": "2017", "v": "2017"}, {"n": "2016", "v": "2016"}, {"n": "2015", "v": "2015"}, {"n": "2014", "v": "2014"}, {"n": "2013", "v": "2013"}, {"n": "2012", "v": "2012"}, {"n": "2011", "v": "2011"}, {"n": "2010", "v": "2010"}, {"n": "2009", "v": "2009"}, {"n": "2008", "v": "2008"}, {"n": "2006", "v": "2006"}, {"n": "2005", "v": "2005"}, {"n": "2004", "v": "2004"}]},
        {"key": "letter", "name": "按字母", "value": [{"n": "全部", "v": ""}, {"n": "A", "v": "A"}, {"n": "B", "v": "B"}, {"n": "C", "v": "C"}, {"n": "D", "v": "D"}, {"n": "E", "v": "E"}, {"n": "F", "v": "F"}, {"n": "G", "v": "G"}, {"n": "H", "v": "H"}, {"n": "I", "v": "I"}, {"n": "J", "v": "J"}, {"n": "K", "v": "K"}, {"n": "L", "v": "L"}, {"n": "M", "v": "M"}, {"n": "N", "v": "N"}, {"n": "O", "v": "O"}, {"n": "P", "v": "P"}, {"n": "Q", "v": "Q"}, {"n": "R", "v": "R"}, {"n": "S", "v": "S"}, {"n": "T", "v": "T"}, {"n": "U", "v": "U"}, {"n": "V", "v": "V"}, {"n": "W", "v": "W"}, {"n": "X", "v": "X"}, {"n": "Y", "v": "Y"}, {"n": "Z", "v": "Z"}, {"n": "0-9", "v": "0-9"}]},
        {"key": "by", "name": "排序", "value": [{"n": "按时间", "v": "time"}, {"n": "按人气", "v": "hits"}, {"n": "按评分", "v": "score"}]},
    ],
    "vuEZAI": [
        {"key": "type", "name": "按分类", "value": [{"n": "全部", "v": ""}, {"n": "国产动漫", "v": "7rk5LQ"}, {"n": "日韩动漫", "v": "Xx1PNI"}, {"n": "欧美动漫", "v": "vkhljo"}, {"n": "港台动漫", "v": "neQUDg"}, {"n": "海外动漫", "v": "fSRW57"}]},
        {"key": "class", "name": "按剧情", "value": [{"n": "全部", "v": ""}, {"n": "情感", "v": "情感"}, {"n": "科幻", "v": "科幻"}, {"n": "热血", "v": "热血"}, {"n": "推理", "v": "推理"}, {"n": "搞笑", "v": "搞笑"}, {"n": "冒险", "v": "冒险"}, {"n": "萝莉", "v": "萝莉"}, {"n": "校园", "v": "校园"}, {"n": "动作", "v": "动作"}, {"n": "机战", "v": "机战"}, {"n": "运动", "v": "运动"}, {"n": "战争", "v": "战争"}, {"n": "少年", "v": "少年"}, {"n": "少女", "v": "少女"}, {"n": "社会", "v": "社会"}, {"n": "原创", "v": "原创"}, {"n": "亲子", "v": "亲子"}, {"n": "益智", "v": "益智"}, {"n": "励志", "v": "励志"}, {"n": "其他", "v": "其他"}]},
        {"key": "area", "name": "按地区", "value": [{"n": "全部", "v": ""}, {"n": "国产", "v": "国产"}, {"n": "日本", "v": "日本"}, {"n": "欧美", "v": "欧美"}, {"n": "其他", "v": "其他"}]},
        {"key": "year", "name": "按年份", "value": [{"n": "全部", "v": ""}, {"n": "2018", "v": "2018"}, {"n": "2017", "v": "2017"}, {"n": "2016", "v": "2016"}, {"n": "2015", "v": "2015"}, {"n": "2014", "v": "2014"}, {"n": "2013", "v": "2013"}, {"n": "2012", "v": "2012"}, {"n": "2011", "v": "2011"}, {"n": "2010", "v": "2010"}, {"n": "2009", "v": "2009"}, {"n": "2008", "v": "2008"}, {"n": "2007", "v": "2007"}, {"n": "2006", "v": "2006"}, {"n": "2005", "v": "2005"}, {"n": "2004", "v": "2004"}]},
        {"key": "letter", "name": "按字母", "value": [{"n": "全部", "v": ""}, {"n": "A", "v": "A"}, {"n": "B", "v": "B"}, {"n": "C", "v": "C"}, {"n": "D", "v": "D"}, {"n": "E", "v": "E"}, {"n": "F", "v": "F"}, {"n": "G", "v": "G"}, {"n": "H", "v": "H"}, {"n": "I", "v": "I"}, {"n": "J", "v": "J"}, {"n": "K", "v": "K"}, {"n": "L", "v": "L"}, {"n": "M", "v": "M"}, {"n": "N", "v": "N"}, {"n": "O", "v": "O"}, {"n": "P", "v": "P"}, {"n": "Q", "v": "Q"}, {"n": "R", "v": "R"}, {"n": "S", "v": "S"}, {"n": "T", "v": "T"}, {"n": "U", "v": "U"}, {"n": "V", "v": "V"}, {"n": "W", "v": "W"}, {"n": "X", "v": "X"}, {"n": "Y", "v": "Y"}, {"n": "Z", "v": "Z"}, {"n": "0-9", "v": "0-9"}]},
        {"key": "by", "name": "排序", "value": [{"n": "按时间", "v": "time"}, {"n": "按人气", "v": "hits"}, {"n": "按评分", "v": "score"}]},
    ],
    "tXqZcB": [
        {"key": "type", "name": "按分类", "value": [{"n": "全部", "v": ""}, {"n": "大陆综艺", "v": "y5naA1"}, {"n": "港台综艺", "v": "9JBbyV"}, {"n": "日韩综艺", "v": "XhlQ6n"}, {"n": "欧美综艺", "v": "73qrcS"}]},
        {"key": "class", "name": "按剧情", "value": [{"n": "全部", "v": ""}, {"n": "选秀", "v": "选秀"}, {"n": "情感", "v": "情感"}, {"n": "访谈", "v": "访谈"}, {"n": "播报", "v": "播报"}, {"n": "旅游", "v": "旅游"}, {"n": "音乐", "v": "音乐"}, {"n": "美食", "v": "美食"}, {"n": "纪实", "v": "纪实"}, {"n": "曲艺", "v": "曲艺"}, {"n": "生活", "v": "生活"}, {"n": "游戏互动", "v": "游戏互动"}, {"n": "财经", "v": "财经"}, {"n": "求职", "v": "求职"}]},
        {"key": "area", "name": "按地区", "value": [{"n": "全部", "v": ""}, {"n": "内地", "v": "内地"}, {"n": "港台", "v": "港台"}, {"n": "日韩", "v": "日韩"}, {"n": "欧美", "v": "欧美"}]},
        {"key": "year", "name": "按年份", "value": [{"n": "全部", "v": ""}, {"n": "2018", "v": "2018"}, {"n": "2017", "v": "2017"}, {"n": "2016", "v": "2016"}, {"n": "2015", "v": "2015"}, {"n": "2014", "v": "2014"}, {"n": "2013", "v": "2013"}, {"n": "2012", "v": "2012"}, {"n": "2011", "v": "2011"}, {"n": "2010", "v": "2010"}, {"n": "2009", "v": "2009"}, {"n": "2008", "v": "2008"}, {"n": "2007", "v": "2007"}, {"n": "2006", "v": "2006"}, {"n": "2005", "v": "2005"}, {"n": "2004", "v": "2004"}]},
        {"key": "letter", "name": "按字母", "value": [{"n": "全部", "v": ""}, {"n": "A", "v": "A"}, {"n": "B", "v": "B"}, {"n": "C", "v": "C"}, {"n": "D", "v": "D"}, {"n": "E", "v": "E"}, {"n": "F", "v": "F"}, {"n": "G", "v": "G"}, {"n": "H", "v": "H"}, {"n": "I", "v": "I"}, {"n": "J", "v": "J"}, {"n": "K", "v": "K"}, {"n": "L", "v": "L"}, {"n": "M", "v": "M"}, {"n": "N", "v": "N"}, {"n": "O", "v": "O"}, {"n": "P", "v": "P"}, {"n": "Q", "v": "Q"}, {"n": "R", "v": "R"}, {"n": "S", "v": "S"}, {"n": "T", "v": "T"}, {"n": "U", "v": "U"}, {"n": "V", "v": "V"}, {"n": "W", "v": "W"}, {"n": "X", "v": "X"}, {"n": "Y", "v": "Y"}, {"n": "Z", "v": "Z"}, {"n": "0-9", "v": "0-9"}]},
        {"key": "by", "name": "排序", "value": [{"n": "按时间", "v": "time"}, {"n": "按人气", "v": "hits"}, {"n": "按评分", "v": "score"}]},
    ],
    "kts263": [
        {"key": "type", "name": "按分类", "value": [{"n": "全部", "v": ""}, {"n": "短剧大全", "v": "eQh5IV"}, {"n": "AI漫剧", "v": "ccAzIt"}]},
        {"key": "class", "name": "按剧情", "value": [{"n": "全部", "v": ""}]},
        {"key": "area", "name": "按地区", "value": [{"n": "全部", "v": ""}]},
        {"key": "year", "name": "按年份", "value": [{"n": "全部", "v": ""}]},
        {"key": "letter", "name": "按字母", "value": [{"n": "全部", "v": ""}, {"n": "A", "v": "A"}, {"n": "B", "v": "B"}, {"n": "C", "v": "C"}, {"n": "D", "v": "D"}, {"n": "E", "v": "E"}, {"n": "F", "v": "F"}, {"n": "G", "v": "G"}, {"n": "H", "v": "H"}, {"n": "I", "v": "I"}, {"n": "J", "v": "J"}, {"n": "K", "v": "K"}, {"n": "L", "v": "L"}, {"n": "M", "v": "M"}, {"n": "N", "v": "N"}, {"n": "O", "v": "O"}, {"n": "P", "v": "P"}, {"n": "Q", "v": "Q"}, {"n": "R", "v": "R"}, {"n": "S", "v": "S"}, {"n": "T", "v": "T"}, {"n": "U", "v": "U"}, {"n": "V", "v": "V"}, {"n": "W", "v": "W"}, {"n": "X", "v": "X"}, {"n": "Y", "v": "Y"}, {"n": "Z", "v": "Z"}, {"n": "0-9", "v": "0-9"}]},
        {"key": "by", "name": "排序", "value": [{"n": "按时间", "v": "time"}, {"n": "按人气", "v": "hits"}, {"n": "按评分", "v": "score"}]},
    ],}

# 成人/伦理精准过滤词表(仅作用于片名, 不误杀正常影片, 与前45座同一口径)
_ADULT_WORDS = (
    "成人", "伦理片", "伦理电影", "伦理剧", "情色", "色情", "三级片", "艳情", "情欲",
    "性爱", "性欲", "裸体", "全裸", "乱伦", "人妻", "巨乳", "艳照",
    "裸聊", "限制级", "18禁", "十八禁", "成人向", "未删减", "淫", "奸", "嫖", "猥",
)
_ADULT_TIDS = set(["1N60cb"])

# ===================== 正则 =====================
# 分类/首页卡片整块: href + title + data-original + 状态角标 + 评分
_RE_CARD_BLOCK = re.compile(
    r'<div class="stui-vodlist__box">([\s\S]*?)</div>\s*</div>', re.I)
_RE_CARD_HREF = re.compile(r'href="(/v-[A-Za-z0-9]+\.html)"', re.I)
_RE_CARD_TITLE = re.compile(r'title="([^"]*)"', re.I)
_RE_CARD_PIC = re.compile(r'data-original="([^"]*)"', re.I)
_RE_CARD_NOTE = re.compile(r'<span class="pic-text[^"]*">([^<]*)</span>', re.I)
_RE_CARD_SCORE = re.compile(r'<span class="b45-score-tag">([^<]*)</span>', re.I)

# 搜索结果卡片
_RE_SEARCH_BLOCK = re.compile(
    r'<li class="active[^"]*clearfix">([\s\S]*?)</li>', re.I)
_RE_SEARCH_HREF = re.compile(r'href="(/v-[A-Za-z0-9]+\.html)"', re.I)
_RE_SEARCH_TITLE = re.compile(r'<h3 class="title"><a[^>]*>([^<]*)</a></h3>', re.I)
_RE_SEARCH_PIC = re.compile(r'data-original="([^"]*)"', re.I)
_RE_SEARCH_NOTE = re.compile(r'<span class="pic-text[^"]*">([^<]*)</span>', re.I)

_RE_NUM = re.compile(r'<span class="num">\s*(\d+)\s*/\s*(\d+)\s*</span>', re.I)
_RE_LAST = re.compile(r'<li><a href="([^"]+)">尾页</a></li>', re.I)
_RE_PLAYER_AAAA = re.compile(r'var\s+player_aaaa\s*=\s*(\{)', re.I)

# 详情
_RE_DETAIL_TITLE = re.compile(r'<h1 class="b45-detail-title">([\s\S]*?)</h1>', re.I)
_RE_DETAIL_PIC = re.compile(
    r'<div class="b45-detail-poster">[\s\S]*?<img[^>]*src="([^"]+)"', re.I)
_RE_DETAIL_NOTE = re.compile(
    r'<div class="b45-detail-poster">[\s\S]*?<span class="pic-text[^"]*">([^<]*)</span>', re.I)
_RE_META_CHIP = re.compile(
    r'<span class="b45-meta-chip"><span class="b45-meta-label">([^：:]*)[：:]</span>([\s\S]*?)</span>', re.I)
_RE_META_ROW = re.compile(
    r'<div class="b45-meta-row[^"]*">\s*<span class="b45-meta-label">([^：:]*)[：:]</span>([\s\S]*?)</div>', re.I)
_RE_DESC = re.compile(r'<div class="b45-desc-body[^"]*">([\s\S]*?)</div>', re.I)
# 详情评分: 星级数值 / 角标评分两种样式
_RE_SCORE = re.compile(
    r'<span class="b45-stars-val">([^<]*)</span>'
    r'|<span class="b45-score-tag">([^<]*)</span>', re.I)
# 更新日期嵌在导演行内部, 独立匹配
_RE_UPDATE = re.compile(
    r'<span class="b45-meta-label[^"]*">\s*更新：\s*</span>\s*<span[^>]*>([^<]+)</span>', re.I)

# 线路 tabs 与 pane: 严格 DOM 原序配对
_RE_SOURCE_TABS = re.compile(
    r'<div class="b45-source-tabs"[^>]*>([\s\S]*?)</div>', re.I)
_RE_SOURCE_TAB = re.compile(
    r'<a href="javascript:;"[^>]*data-target="#(b45-pane-\d+)"[^>]*>([\s\S]*?)</a>', re.I)
_RE_TAB_NAME = re.compile(r'<span>([^<]+)</span>', re.I)
_RE_PANE_BLOCK = re.compile(
    r'<div id="(b45-pane-\d+)" class="b45-source-pane[^"]*">([\s\S]*?)</div>', re.I)
_RE_EPISODE = re.compile(
    r'<a href="(/p-[^"]+)" title="([^"]*)"[^>]*>([\s\S]*?)</a>', re.I)

# 网络兜底通道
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
        return "兔岛影院"

    def init(self, extend=""):
        try:
            self.extend = json.loads(extend) if extend else {}
        except Exception:
            self.extend = {}
        self.site_url = (self.extend.get("site") or HOST).rstrip("/")
        # 站点同源请求无 Referer; 带 Referer+桌面UA 会触发 CF 首发 403
        # (实测 UA+Ref 403/0.64s, 同 UA 无 Ref 首发 200), 故默认不带 Referer
        self.headers = {
            "User-Agent": UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        }
        self.default_pic = DEFAULT_PIC
        self._play_cache = {}
        self._ua_flip = 0
        self._tail_cache = {}   # (tid, ext) -> (ts, pagecount, last_cards), 短 TTL 零头缓存
        self.log("init: site=%s" % self.site_url)

    # -------- 网络层: 主线程纯串行(真机 fetch 非线程安全), 直连优先+快速换通道 --------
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
                # 复用直连 Session 省去重复 TCP/TLS 握手(主线程串行, 无线程安全问题)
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

    def _fetch(self, url, timeout=12, allow_empty=False):
        if not url.startswith("http"):
            url = self._fix_url(url)
        h = dict(self.headers)
        # 首屏零阻塞: 前两发零等待快速换通道抢答, 仅后续偶发挑战才轻微退避
        # (旧梯度 0.4+1.0+1.8+2.5+3.0=8.7s, 筛选页实测飙到 21.8s)
        delays = (0, 0, 0.08, 0.20, 0.40, 0.70)
        for i in range(len(delays)):
            if delays[i]:
                time.sleep(delays[i])
            hh = dict(h)
            if i >= 1:
                # 立刻换 UA / 精简 Accept / 断连重来, 提高 CF 单次通过率
                hh["User-Agent"] = UA_ALT if (i + self._ua_flip) % 2 else UA
                hh["Accept"] = "*/*" if i % 2 else hh.get("Accept", "*/*")
                hh["Connection"] = "close"
                hh.pop("Referer", None)
            code, txt = self._raw_get(url, hh, timeout)
            if code == 200 and "</html>" in txt.lower():
                if "Just a moment" in txt[:2000] or "challenges.cloudflare.com" in txt[:3000]:
                    continue
                return txt
            if allow_empty and code == 404:
                return ""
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
        for w in _ADULT_WORDS:
            if w.lower() in low:
                return True
        if re.search(r"(?<![a-z0-9])av(?![a-z])", low):
            return True
        return False

    # -------- 卡片解析 --------
    def _parse_cards(self, html, limit_scope=None):
        videos = []
        seen = set()
        if not html:
            return videos
        if limit_scope:
            idx = html.find(limit_scope)
            if idx > 0:
                html = html[idx:]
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
        for block in _RE_SEARCH_BLOCK.findall(html):
            mh = _RE_SEARCH_HREF.search(block)
            if not mh:
                continue
            href = mh.group(1)
            if href in seen:
                continue
            mt = _RE_SEARCH_TITLE.search(block)
            name = self._clean(mt.group(1)) if mt else ""
            if not name or self._is_adult(name):
                continue
            seen.add(href)
            mp = _RE_SEARCH_PIC.search(block)
            mn = _RE_SEARCH_NOTE.search(block)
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

    def _norm_extend(self, extend, tid):
        if isinstance(extend, str):
            try:
                extend = json.loads(extend)
            except Exception:
                extend = {}
        if not isinstance(extend, dict):
            extend = {}
        out = {}
        allow = set(["type", "class", "area", "year", "letter", "by"])
        valid = {}
        for row in FILTERS.get(tid, []):
            valid[row["key"]] = set(x["v"] for x in row["value"] if x.get("v"))
        sort_names = {"按时间": "time", "按人气": "hits", "按评分": "score",
                      "最新": "time", "热门": "hits", "评分": "score"}
        for k, v in extend.items():
            if k not in allow or v is None:
                continue
            v = str(v).strip()
            if not v or v == "全部" or v == "全部" + str(FILTERS.get(tid, [{}])[0].get("name", "")):
                continue
            if k == "by" and v in sort_names:
                v = sort_names[v]
            if k == "type":
                sub = set(x["v"] for x in FILTERS.get(tid, [{}])[0]["value"] if x.get("v"))
                if v not in sub:
                    continue
            elif k in valid and v not in valid[k]:
                continue
            out[k] = v
        return out

    # -------- 生命周期 --------
    def homeContent(self, filter=False):
        if filter:
            return {"class": CLASSES, "filters": FILTERS}
        return {"class": CLASSES}

    def homeVideoContent(self):
        html = self._fetch(self.site_url + "/")
        return {"list": self._parse_cards(html)}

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
        if ext.get("letter"):
            segs.append("letter/" + urllib.parse.quote(ext["letter"], safe=""))
        if pg and pg > 1:
            segs.append("page/%d" % pg)
        if ext.get("year"):
            segs.append("year/" + urllib.parse.quote(ext["year"], safe=""))
        return self.site_url + "/ku/" + "/".join(segs) + ".html"

    def categoryContent(self, tid, pg, filter, extend):
        page = int(pg) if pg else 1
        ext = self._norm_extend(extend, tid)
        if not ext:
            url = self.site_url + "/c-" + tid + ("" if page <= 1 else "-%d" % page) + ".html"
        else:
            url = self._build_ku_url(tid, ext, page)
        self.log("category: %s" % url)
        html = self._fetch(url)
        videos = self._parse_cards(html)
        cur, pagecount = self._page_info(html)
        # 站点明文 1/N 直接给总页数: 常规翻页只需 1 个请求, 与网站同样秒分页
        # 末页零头: 首屏绝不发校验请求(陷阱114铁律); 命中短 TTL 缓存直读,
        # 当前页即尾页则现成精确, 否则仅翻页(pg>1)主线程同步补抓一次
        key = (tid, tuple(sorted(ext.items())))
        now = time.time()
        tail = self._tail_cache.get(key)
        fresh = bool(tail and now - tail[0] < 300 and 0 < tail[2] <= 36)
        cached_pc = tail[1] if fresh else 0
        eff_pc = pagecount
        last_cards = None
        if fresh and tail[1] == pagecount:
            last_cards = tail[2]
        if pagecount > 0 and page >= pagecount:
            # 当前页就是尾页, 零额外请求; 空/异常页绝不写入缓存
            if 0 < len(videos) <= 36:
                last_cards = len(videos)
                self._tail_cache[key] = (now, pagecount, last_cards)
        elif pagecount == 0 and page > 1 and videos:
            # 网站尾页常省略 1/N 标记(_page_info -> (1,0)), 不能把 len(videos) 当 total
            if cached_pc and page < cached_pc:
                # 分页声明增长后的中间页, 沿用缓存零头
                eff_pc = cached_pc
                last_cards = tail[2]
            else:
                # 无标记的真实尾页, 按请求页号定位零头
                eff_pc = page
                last_cards = len(videos) if len(videos) <= 36 else 36
                self._tail_cache[key] = (now, eff_pc, last_cards)
        elif pagecount == 0 and page > 1 and not videos:
            # 网站声明了尾页却自身 404(声明页数多一页), 不能把 total 退化成 0
            eff_pc = cached_pc if cached_pc >= page else page
            total = eff_pc * 36
        elif last_cards is None and page > 1 and pagecount > 0:
            last_url = self._last_href(html)
            if last_url:
                # 零头补抓只发一发: 尾页 404/挑战属正常, 绝不为它跑 6 轮退避拖慢翻页
                code, last_html = self._raw_get(
                    self._fix_url(last_url), dict(self.headers), 8)
                if (code == 200 and last_html and "</html>" in last_html.lower()
                        and "Just a moment" not in last_html[:2000]):
                    lcur, lcount = self._page_info(last_html)
                    if lcount > 0:
                        lc = len(self._parse_cards(last_html))
                        if 0 < lc <= 36:
                            last_cards = lc
                            self._tail_cache[key] = (time.time(), pagecount, last_cards)
        if last_cards is not None and eff_pc > 0:
            total = (eff_pc - 1) * 36 + last_cards
        else:
            total = eff_pc * 36 if eff_pc > 0 else len(videos)
        if eff_pc <= 0 and not videos:
            # 超界页(网站自身回退到随机详情页), 忠实返回空列表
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
        m = _RE_META_CHIP.search(html)
        for mm in _RE_META_CHIP.finditer(html):
            if self._clean(mm.group(1)).strip() == label:
                return self._clean(mm.group(2)).strip()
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
        mp = _RE_DETAIL_PIC.search(html)
        pic = self._fix_url(mp.group(1)) if mp else self.default_pic
        mn = _RE_DETAIL_NOTE.search(html)
        note = self._clean(mn.group(1)) if mn else ""

        md = _RE_DESC.search(html)
        content = self._clean(md.group(1)) if md else ""
        content = INTRO_PREFIX + ("\n" + content if content else "")

        cls = self._meta_value(html, "分类")
        typ = self._meta_value(html, "类型")
        area = self._meta_value(html, "地区")
        year = self._meta_value(html, "年份")
        director = ""
        actor = ""
        update = ""
        score = ""
        ms = _RE_SCORE.search(html)
        if ms:
            score = self._clean(ms.group(1) or ms.group(2) or "").strip()
        for mr in _RE_META_ROW.finditer(html):
            lab = self._clean(mr.group(1)).strip()
            val = self._clean(mr.group(2)).strip()
            val = val.replace("|", "").strip()
            if lab == "主演":
                actor = val
            elif lab == "导演":
                director = val.split("更新：")[0].strip()
            elif lab == "更新":
                update = val
        if not director:
            m = re.search(r'<span class="b45-meta-label">导演：</span>([^<]*)<span', html)
            if m:
                director = self._clean(m.group(1)).strip()
        if not update:
            mu2 = _RE_UPDATE.search(html)
            if mu2:
                update = self._clean(mu2.group(1)).strip()

        # 线路严格按 b45-source-tabs DOM 原序, 与 data-target 对应 pane 逐块配对
        panes = {}
        for pn, pbody in _RE_PANE_BLOCK.findall(html):
            eps = []
            for eh, et, ei in _RE_EPISODE.findall(pbody):
                eps.append((self._clean(et) or self._clean(ei), eh))
            panes[pn] = eps

        play_from = []
        play_url = []
        mts = _RE_SOURCE_TABS.search(html)
        if mts:
            for target, body in _RE_SOURCE_TAB.findall(mts.group(1)):
                mname = _RE_TAB_NAME.search(body)
                label = self._clean(mname.group(1)) if mname else target
                eps = panes.get(target, [])
                if not eps:
                    continue
                play_from.append(label)
                play_url.append("#".join("%s$%s" % (n, h) for n, h in eps))
        if not play_from:
            for pn, eps in panes.items():
                if eps:
                    play_from.append(pn)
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
            "vod_lang": "",
            "vod_score": score,
            "vod_update": update,
            "vod_remarks": note or sub,
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url),
        }]}

    # -------- 播放 --------
    def _resolve_master(self, url):
        # m3u8 非 HTML, 必须走原始通道(不能经 </html> 校验)
        try:
            h = dict(self.headers)
            h.pop("Referer", None)
            code, txt = self._raw_get(url, h, 15)
        except Exception:
            return url
        if code != 200 or not txt or "#EXT-X-STREAM-INF" not in txt:
            return url
        lines = [ln.strip() for ln in txt.splitlines() if ln.strip()]
        best_bw = -1
        best_sub = ""
        for i, ln in enumerate(lines):
            if ln.startswith("#EXT-X-STREAM-INF"):
                mb = re.search(r"BANDWIDTH\s*=\s*(\d+)", ln, re.I)
                bw = int(mb.group(1)) if mb else 0
                if i + 1 < len(lines) and bw >= best_bw:
                    best_bw = bw
                    best_sub = lines[i + 1]
        if best_sub:
            return urllib.parse.urljoin(url, best_sub)
        return url

    def playerContent(self, flag, id, vipFlags):
        play_page = self._fix_url(id)
        self.log("player: %s" % play_page)
        # 零缓存: 每次点播实时现抓播放页, 与网站当前线路即时同步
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
                real = self._resolve_master(api_url)
                res = {
                    "parse": 0, "playUrl": "",
                    "url": real,
                    "header": {"User-Agent": UA, "Referer": self.site_url + "/"},
                }
                return res
        res = {"parse": 1, "playUrl": "", "url": play_page,
               "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}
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
            h = dict(self.headers)
            h["User-Agent"] = UA
            code, txt = self._raw_get(url, h, 15)
            if _REQ is not None:
                r = _REQ.get(url, headers=h, timeout=15, verify=False)
                content = r.content
                ctype = r.headers.get("Content-Type", "image/jpeg")
                if not ctype.startswith("image/"):
                    ctype = "image/jpeg"
                return [200, ctype, content, ""]
            return [200, "image/jpeg", b"", ""]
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
