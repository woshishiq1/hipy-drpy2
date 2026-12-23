# coding=utf-8
"""
网飞TV www.wangfei.tv | TVBox Python 爬虫 
关键:
  - MacCMS10 + mxtheme/mxpro 参数式路由:
      分类/片库 /vodshow/{area/by/class/id/lang/letter/page/release_kind/year}.html (键按字母序)
      详情 /voddetail/{id}.html  播放 /vodplay/{id}-{sid}-{nid}.html
      搜索 /vodsearch/wd/{kw}.html
  - 6个一级分类: 电影1 / 剧集2 / 综艺3 / 动漫4 / 纪录5 / 短剧47 (短剧独立一级)
  - 每页42条，尾页链接实时读 page=N；精确总数 = (pagecount-1)*42 + 末页零头(实时/快照)
  - 筛选面板逐分类逐字抄自网站，7维(类型/剧情/地区/语言/年份/字母/排序)；"类型"为独立子tid切换
  - 线路名取 #play-src-list 的 data-dropdown-value DOM 原序，与 #panel-play-N 按N配对
  - 播放页 var player_aaaa=encrypt:0 明文直链；master m3u8 自动选最高带宽子清单
  - 简介固定 INTRO_PREFIX 前缀；站点502/403偶发，_fetch 多轮梯度重试
"""
import re
import sys
import json
import time
import urllib.request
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
                print("[wangfei]", *a)
            except Exception:
                pass

    Spider = _BaseSpider


HOST = "https://www.wangfei.tv"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
DEFAULT_PIC = HOST + "/mxtheme/images/logo.png"
INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"

CLASSES = [
    {"type_id": "1",  "type_name": "电影"},
    {"type_id": "2",  "type_name": "剧集"},
    {"type_id": "3",  "type_name": "综艺"},
    {"type_id": "4",  "type_name": "动漫"},
    {"type_id": "5",  "type_name": "纪录"},
    {"type_id": "47", "type_name": "短剧"},
]

# 每页42条；末页零头实测快照（仅当尾页数未变时直用，变化时自动现抓尾页刷新）
PAGE_SIZE = 42
_TAIL_SNAP = {"1": 40, "2": 20, "3": 21, "4": 21, "5": 10, "47": 20}
_SNAP_PC   = {"1": 1575, "2": 669, "3": 174, "4": 232, "5": 154, "47": 2635}

# 排序中文名 -> 网站 by 值
_SORT_CN = {
    "更新时间": "time", "最多播放": "hits", "实时热播": "hits_day",
    "本周热播": "hits_week", "本月热播": "hits_month", "新片上线": "time_add",
}

# ===================== 筛选面板：逐分类逐字抄自网站 =====================
FILTERS_DATA = {
    "1": [
        {"key": "type", "name": "类型", "value": [{"n": "全部", "v": ""}, {"n": "动作片", "v": "9"}, {"n": "喜剧片", "v": "10"}, {"n": "爱情片", "v": "11"}, {"n": "犯罪片", "v": "13"}, {"n": "恐怖片", "v": "14"}, {"n": "科幻片", "v": "12"}, {"n": "悬疑片", "v": "15"}, {"n": "剧情片", "v": "18"}, {"n": "动画片", "v": "19"}, {"n": "战争片", "v": "20"}]},
        {"key": "class", "name": "剧情", "value": [{"n": "全部", "v": ""}, {"n": "喜剧", "v": "喜剧"}, {"n": "爱情", "v": "爱情"}, {"n": "恐怖", "v": "恐怖"}, {"n": "动作", "v": "动作"}, {"n": "科幻", "v": "科幻"}, {"n": "剧情", "v": "剧情"}, {"n": "战争", "v": "战争"}, {"n": "犯罪", "v": "犯罪"}, {"n": "动画", "v": "动画"}, {"n": "奇幻", "v": "奇幻"}, {"n": "武侠", "v": "武侠"}, {"n": "冒险", "v": "冒险"}, {"n": "悬疑", "v": "悬疑"}, {"n": "惊悚", "v": "惊悚"}, {"n": "经典", "v": "经典"}, {"n": "古装", "v": "古装"}, {"n": "其它", "v": "其它"}]},
        {"key": "area", "name": "地区", "value": [{"n": "全部", "v": ""}, {"n": "中国", "v": "中国"}, {"n": "香港", "v": "香港"}, {"n": "台湾", "v": "台湾"}, {"n": "美国", "v": "美国"}, {"n": "韩国", "v": "韩国"}, {"n": "法国", "v": "法国"}, {"n": "英国", "v": "英国"}, {"n": "日本", "v": "日本"}, {"n": "德国", "v": "德国"}, {"n": "泰国", "v": "泰国"}, {"n": "印度", "v": "印度"}, {"n": "意大利", "v": "意大利"}, {"n": "西班牙", "v": "西班牙"}, {"n": "加拿大", "v": "加拿大"}, {"n": "其它", "v": "其它"}]},
        {"key": "lang", "name": "语言", "value": [{"n": "全部", "v": ""}, {"n": "普通话", "v": "普通话"}, {"n": "英语", "v": "英语"}, {"n": "粤语", "v": "粤语"}, {"n": "闽南语", "v": "闽南语"}, {"n": "韩语", "v": "韩语"}, {"n": "日语", "v": "日语"}, {"n": "法语", "v": "法语"}, {"n": "德语", "v": "德语"}, {"n": "其它", "v": "其它"}]},
        {"key": "year", "name": "年份", "value": [{"n": "全部", "v": ""}, {"n": "2027", "v": "2027"}, {"n": "2026", "v": "2026"}, {"n": "2025", "v": "2025"}, {"n": "2024", "v": "2024"}, {"n": "2023", "v": "2023"}, {"n": "2022", "v": "2022"}, {"n": "2021", "v": "2021"}, {"n": "2020", "v": "2020"}, {"n": "2019", "v": "2019"}, {"n": "2018", "v": "2018"}, {"n": "2017", "v": "2017"}, {"n": "2016", "v": "2016"}, {"n": "2015", "v": "2015"}, {"n": "2014", "v": "2014"}, {"n": "2013", "v": "2013"}, {"n": "2012", "v": "2012"}, {"n": "2011", "v": "2011"}, {"n": "2010", "v": "2010"}, {"n": "2009", "v": "2009"}]},
        {"key": "letter", "name": "字母", "value": [{"n": "全部", "v": ""}, {"n": "A", "v": "A"}, {"n": "B", "v": "B"}, {"n": "C", "v": "C"}, {"n": "D", "v": "D"}, {"n": "E", "v": "E"}, {"n": "F", "v": "F"}, {"n": "G", "v": "G"}, {"n": "H", "v": "H"}, {"n": "I", "v": "I"}, {"n": "J", "v": "J"}, {"n": "K", "v": "K"}, {"n": "L", "v": "L"}, {"n": "M", "v": "M"}, {"n": "N", "v": "N"}, {"n": "O", "v": "O"}, {"n": "P", "v": "P"}, {"n": "Q", "v": "Q"}, {"n": "R", "v": "R"}, {"n": "S", "v": "S"}, {"n": "T", "v": "T"}, {"n": "U", "v": "U"}, {"n": "V", "v": "V"}, {"n": "W", "v": "W"}, {"n": "X", "v": "X"}, {"n": "Y", "v": "Y"}, {"n": "Z", "v": "Z"}, {"n": "0-9", "v": "0-9"}]},
        {"key": "by", "name": "排序", "value": [{"n": "更新时间", "v": "time"}, {"n": "最多播放", "v": "hits"}, {"n": "实时热播", "v": "hits_day"}, {"n": "本周热播", "v": "hits_week"}, {"n": "本月热播", "v": "hits_month"}, {"n": "新片上线", "v": "time_add"}, {"n": "院线电影", "v": "1"}]},
    ],
    "2": [
        {"key": "type", "name": "类型", "value": [{"n": "全部", "v": ""}, {"n": "国产剧", "v": "22"}, {"n": "香港剧", "v": "23"}, {"n": "台湾剧", "v": "24"}, {"n": "欧美剧", "v": "25"}, {"n": "日本剧", "v": "27"}, {"n": "韩国剧", "v": "28"}, {"n": "东南亚", "v": "29"}, {"n": "其他剧", "v": "30"}]},
        {"key": "class", "name": "剧情", "value": [{"n": "全部", "v": ""}, {"n": "爱情", "v": "爱情"}, {"n": "古装", "v": "古装"}, {"n": "战争", "v": "战争"}, {"n": "青春", "v": "青春"}, {"n": "偶像", "v": "偶像"}, {"n": "喜剧", "v": "喜剧"}, {"n": "家庭", "v": "家庭"}, {"n": "犯罪", "v": "犯罪"}, {"n": "动作", "v": "动作"}, {"n": "奇幻", "v": "奇幻"}, {"n": "剧情", "v": "剧情"}, {"n": "历史", "v": "历史"}, {"n": "经典", "v": "经典"}, {"n": "犯罪", "v": "犯罪"}, {"n": "其它", "v": "其它"}]},
        {"key": "area", "name": "地区", "value": [{"n": "全部", "v": ""}, {"n": "中国", "v": "中国"}, {"n": "香港", "v": "香港"}, {"n": "台湾", "v": "台湾"}, {"n": "美国", "v": "美国"}, {"n": "韩国", "v": "韩国"}, {"n": "法国", "v": "法国"}, {"n": "英国", "v": "英国"}, {"n": "日本", "v": "日本"}, {"n": "德国", "v": "德国"}, {"n": "泰国", "v": "泰国"}, {"n": "印度", "v": "印度"}, {"n": "意大利", "v": "意大利"}, {"n": "西班牙", "v": "西班牙"}, {"n": "加拿大", "v": "加拿大"}, {"n": "其它", "v": "其它"}]},
        {"key": "lang", "name": "语言", "value": [{"n": "全部", "v": ""}, {"n": "普通话", "v": "普通话"}, {"n": "英语", "v": "英语"}, {"n": "粤语", "v": "粤语"}, {"n": "闽南语", "v": "闽南语"}, {"n": "韩语", "v": "韩语"}, {"n": "日语", "v": "日语"}, {"n": "法语", "v": "法语"}, {"n": "德语", "v": "德语"}, {"n": "其它", "v": "其它"}]},
        {"key": "year", "name": "年份", "value": [{"n": "全部", "v": ""}, {"n": "2027", "v": "2027"}, {"n": "2026", "v": "2026"}, {"n": "2025", "v": "2025"}, {"n": "2024", "v": "2024"}, {"n": "2023", "v": "2023"}, {"n": "2022", "v": "2022"}, {"n": "2021", "v": "2021"}, {"n": "2020", "v": "2020"}, {"n": "2019", "v": "2019"}, {"n": "2018", "v": "2018"}, {"n": "2017", "v": "2017"}, {"n": "2016", "v": "2016"}, {"n": "2015", "v": "2015"}, {"n": "2014", "v": "2014"}, {"n": "2013", "v": "2013"}, {"n": "2012", "v": "2012"}, {"n": "2011", "v": "2011"}, {"n": "2010", "v": "2010"}, {"n": "2009", "v": "2009"}]},
        {"key": "letter", "name": "字母", "value": [{"n": "全部", "v": ""}, {"n": "A", "v": "A"}, {"n": "B", "v": "B"}, {"n": "C", "v": "C"}, {"n": "D", "v": "D"}, {"n": "E", "v": "E"}, {"n": "F", "v": "F"}, {"n": "G", "v": "G"}, {"n": "H", "v": "H"}, {"n": "I", "v": "I"}, {"n": "J", "v": "J"}, {"n": "K", "v": "K"}, {"n": "L", "v": "L"}, {"n": "M", "v": "M"}, {"n": "N", "v": "N"}, {"n": "O", "v": "O"}, {"n": "P", "v": "P"}, {"n": "Q", "v": "Q"}, {"n": "R", "v": "R"}, {"n": "S", "v": "S"}, {"n": "T", "v": "T"}, {"n": "U", "v": "U"}, {"n": "V", "v": "V"}, {"n": "W", "v": "W"}, {"n": "X", "v": "X"}, {"n": "Y", "v": "Y"}, {"n": "Z", "v": "Z"}, {"n": "0-9", "v": "0-9"}]},
        {"key": "by", "name": "排序", "value": [{"n": "更新时间", "v": "time"}, {"n": "最多播放", "v": "hits"}, {"n": "实时热播", "v": "hits_day"}, {"n": "本周热播", "v": "hits_week"}, {"n": "本月热播", "v": "hits_month"}, {"n": "新片上线", "v": "time_add"}]},
    ],
    "3": [
        {"key": "type", "name": "类型", "value": [{"n": "全部", "v": ""}, {"n": "大陆综艺", "v": "31"}, {"n": "港台综艺", "v": "32"}, {"n": "日韩综艺", "v": "34"}, {"n": "欧美综艺", "v": "36"}, {"n": "其他综艺", "v": "37"}]},
        {"key": "class", "name": "剧情", "value": [{"n": "全部", "v": ""}, {"n": "选秀", "v": "选秀"}, {"n": "情感", "v": "情感"}, {"n": "访谈", "v": "访谈"}, {"n": "播报", "v": "播报"}, {"n": "旅游", "v": "旅游"}, {"n": "音乐", "v": "音乐"}, {"n": "美食", "v": "美食"}, {"n": "纪实", "v": "纪实"}, {"n": "曲艺", "v": "曲艺"}, {"n": "生活", "v": "生活"}, {"n": "游戏互动", "v": "游戏互动"}, {"n": "财经", "v": "财经"}, {"n": "求职", "v": "求职"}, {"n": "其它", "v": "其它"}]},
        {"key": "area", "name": "地区", "value": [{"n": "全部", "v": ""}, {"n": "中国", "v": "中国"}, {"n": "香港", "v": "香港"}, {"n": "台湾", "v": "台湾"}, {"n": "日本", "v": "日本"}, {"n": "韩国", "v": "韩国"}, {"n": "欧美", "v": "欧美"}, {"n": "其它", "v": "其它"}]},
        {"key": "lang", "name": "语言", "value": [{"n": "全部", "v": ""}, {"n": "普通话", "v": "普通话"}, {"n": "英语", "v": "英语"}, {"n": "粤语", "v": "粤语"}, {"n": "闽南语", "v": "闽南语"}, {"n": "韩语", "v": "韩语"}, {"n": "日语", "v": "日语"}, {"n": "其它", "v": "其它"}]},
        {"key": "year", "name": "年份", "value": [{"n": "全部", "v": ""}, {"n": "2027", "v": "2027"}, {"n": "2026", "v": "2026"}, {"n": "2025", "v": "2025"}, {"n": "2024", "v": "2024"}, {"n": "2023", "v": "2023"}, {"n": "2022", "v": "2022"}, {"n": "2021", "v": "2021"}, {"n": "2020", "v": "2020"}, {"n": "2019", "v": "2019"}, {"n": "2018", "v": "2018"}, {"n": "2017", "v": "2017"}, {"n": "2016", "v": "2016"}, {"n": "2015", "v": "2015"}, {"n": "2014", "v": "2014"}, {"n": "2013", "v": "2013"}, {"n": "2012", "v": "2012"}, {"n": "2011", "v": "2011"}, {"n": "2010", "v": "2010"}, {"n": "2009", "v": "2009"}]},
        {"key": "letter", "name": "字母", "value": [{"n": "全部", "v": ""}, {"n": "A", "v": "A"}, {"n": "B", "v": "B"}, {"n": "C", "v": "C"}, {"n": "D", "v": "D"}, {"n": "E", "v": "E"}, {"n": "F", "v": "F"}, {"n": "G", "v": "G"}, {"n": "H", "v": "H"}, {"n": "I", "v": "I"}, {"n": "J", "v": "J"}, {"n": "K", "v": "K"}, {"n": "L", "v": "L"}, {"n": "M", "v": "M"}, {"n": "N", "v": "N"}, {"n": "O", "v": "O"}, {"n": "P", "v": "P"}, {"n": "Q", "v": "Q"}, {"n": "R", "v": "R"}, {"n": "S", "v": "S"}, {"n": "T", "v": "T"}, {"n": "U", "v": "U"}, {"n": "V", "v": "V"}, {"n": "W", "v": "W"}, {"n": "X", "v": "X"}, {"n": "Y", "v": "Y"}, {"n": "Z", "v": "Z"}, {"n": "0-9", "v": "0-9"}]},
        {"key": "by", "name": "排序", "value": [{"n": "更新时间", "v": "time"}, {"n": "最多播放", "v": "hits"}, {"n": "实时热播", "v": "hits_day"}, {"n": "本周热播", "v": "hits_week"}, {"n": "本月热播", "v": "hits_month"}, {"n": "新片上线", "v": "time_add"}]},
    ],
    "4": [
        {"key": "type", "name": "类型", "value": [{"n": "全部", "v": ""}, {"n": "国产动漫", "v": "38"}, {"n": "日韩动漫", "v": "39"}, {"n": "欧美动漫", "v": "40"}, {"n": "其他动漫", "v": "41"}]},
        {"key": "class", "name": "剧情", "value": [{"n": "全部", "v": ""}, {"n": "科幻", "v": "科幻"}, {"n": "热血", "v": "热血"}, {"n": "推理", "v": "推理"}, {"n": "搞笑", "v": "搞笑"}, {"n": "冒险", "v": "冒险"}, {"n": "校园", "v": "校园"}, {"n": "动作", "v": "动作"}, {"n": "机战", "v": "机战"}, {"n": "运动", "v": "运动"}, {"n": "战争", "v": "战争"}, {"n": "少年", "v": "少年"}, {"n": "少女", "v": "少女"}, {"n": "社会", "v": "社会"}, {"n": "原创", "v": "原创"}, {"n": "亲子", "v": "亲子"}, {"n": "益智", "v": "益智"}, {"n": "励志", "v": "励志"}, {"n": "其它", "v": "其它"}]},
        {"key": "area", "name": "地区", "value": [{"n": "全部", "v": ""}, {"n": "中国", "v": "中国"}, {"n": "韩国", "v": "韩国"}, {"n": "日本", "v": "日本"}, {"n": "美国", "v": "美国"}, {"n": "法国", "v": "法国"}, {"n": "德国", "v": "德国"}, {"n": "其它", "v": "其它"}]},
        {"key": "lang", "name": "语言", "value": [{"n": "全部", "v": ""}, {"n": "普通话", "v": "普通话"}, {"n": "英语", "v": "英语"}, {"n": "粤语", "v": "粤语"}, {"n": "闽南语", "v": "闽南语"}, {"n": "韩语", "v": "韩语"}, {"n": "日语", "v": "日语"}, {"n": "其它", "v": "其它"}]},
        {"key": "year", "name": "年份", "value": [{"n": "全部", "v": ""}, {"n": "2027", "v": "2027"}, {"n": "2026", "v": "2026"}, {"n": "2025", "v": "2025"}, {"n": "2024", "v": "2024"}, {"n": "2023", "v": "2023"}, {"n": "2022", "v": "2022"}, {"n": "2021", "v": "2021"}, {"n": "2020", "v": "2020"}, {"n": "2019", "v": "2019"}, {"n": "2018", "v": "2018"}, {"n": "2017", "v": "2017"}, {"n": "2016", "v": "2016"}, {"n": "2015", "v": "2015"}, {"n": "2014", "v": "2014"}, {"n": "2013", "v": "2013"}, {"n": "2012", "v": "2012"}, {"n": "2011", "v": "2011"}, {"n": "2010", "v": "2010"}, {"n": "2009", "v": "2009"}]},
        {"key": "letter", "name": "字母", "value": [{"n": "全部", "v": ""}, {"n": "A", "v": "A"}, {"n": "B", "v": "B"}, {"n": "C", "v": "C"}, {"n": "D", "v": "D"}, {"n": "E", "v": "E"}, {"n": "F", "v": "F"}, {"n": "G", "v": "G"}, {"n": "H", "v": "H"}, {"n": "I", "v": "I"}, {"n": "J", "v": "J"}, {"n": "K", "v": "K"}, {"n": "L", "v": "L"}, {"n": "M", "v": "M"}, {"n": "N", "v": "N"}, {"n": "O", "v": "O"}, {"n": "P", "v": "P"}, {"n": "Q", "v": "Q"}, {"n": "R", "v": "R"}, {"n": "S", "v": "S"}, {"n": "T", "v": "T"}, {"n": "U", "v": "U"}, {"n": "V", "v": "V"}, {"n": "W", "v": "W"}, {"n": "X", "v": "X"}, {"n": "Y", "v": "Y"}, {"n": "Z", "v": "Z"}, {"n": "0-9", "v": "0-9"}]},
        {"key": "by", "name": "排序", "value": [{"n": "更新时间", "v": "time"}, {"n": "最多播放", "v": "hits"}, {"n": "实时热播", "v": "hits_day"}, {"n": "本周热播", "v": "hits_week"}, {"n": "本月热播", "v": "hits_month"}, {"n": "新片上线", "v": "time_add"}]},
    ],
    "5": [
        {"key": "class", "name": "剧情", "value": [{"n": "全部", "v": ""}, {"n": "人物", "v": "人物"}, {"n": "军事", "v": "军事"}, {"n": "历史", "v": "历史"}, {"n": "文化", "v": "文化"}, {"n": "探索", "v": "探索"}, {"n": "科技", "v": "科技"}, {"n": "自然", "v": "自然"}, {"n": "解密", "v": "解密"}, {"n": "其他", "v": "其他"}]},
        {"key": "area", "name": "地区", "value": [{"n": "全部", "v": ""}, {"n": "内地", "v": "内地"}, {"n": "香港", "v": "香港"}, {"n": "台湾", "v": "台湾"}, {"n": "美国", "v": "美国"}, {"n": "韩国", "v": "韩国"}, {"n": "法国", "v": "法国"}, {"n": "英国", "v": "英国"}, {"n": "日本", "v": "日本"}, {"n": "德国", "v": "德国"}, {"n": "泰国", "v": "泰国"}, {"n": "印度", "v": "印度"}, {"n": "意大利", "v": "意大利"}, {"n": "西班牙", "v": "西班牙"}, {"n": "加拿大", "v": "加拿大"}, {"n": "其他", "v": "其他"}]},
        {"key": "lang", "name": "语言", "value": [{"n": "全部", "v": ""}, {"n": "普通话", "v": "普通话"}, {"n": "英语", "v": "英语"}, {"n": "粤语", "v": "粤语"}, {"n": "闽南语", "v": "闽南语"}, {"n": "韩语", "v": "韩语"}, {"n": "日语", "v": "日语"}, {"n": "法语", "v": "法语"}, {"n": "德语", "v": "德语"}, {"n": "其它", "v": "其它"}]},
        {"key": "year", "name": "年份", "value": [{"n": "全部", "v": ""}, {"n": "2027", "v": "2027"}, {"n": "2026", "v": "2026"}, {"n": "2025", "v": "2025"}, {"n": "2024", "v": "2024"}, {"n": "2023", "v": "2023"}, {"n": "2022", "v": "2022"}, {"n": "2021", "v": "2021"}, {"n": "2020", "v": "2020"}, {"n": "2019", "v": "2019"}, {"n": "2018", "v": "2018"}, {"n": "2017", "v": "2017"}, {"n": "2016", "v": "2016"}, {"n": "2015", "v": "2015"}, {"n": "2014", "v": "2014"}, {"n": "2013", "v": "2013"}, {"n": "2012", "v": "2012"}, {"n": "2011", "v": "2011"}, {"n": "2010", "v": "2010"}, {"n": "2009", "v": "2009"}]},
        {"key": "letter", "name": "字母", "value": [{"n": "全部", "v": ""}, {"n": "A", "v": "A"}, {"n": "B", "v": "B"}, {"n": "C", "v": "C"}, {"n": "D", "v": "D"}, {"n": "E", "v": "E"}, {"n": "F", "v": "F"}, {"n": "G", "v": "G"}, {"n": "H", "v": "H"}, {"n": "I", "v": "I"}, {"n": "J", "v": "J"}, {"n": "K", "v": "K"}, {"n": "L", "v": "L"}, {"n": "M", "v": "M"}, {"n": "N", "v": "N"}, {"n": "O", "v": "O"}, {"n": "P", "v": "P"}, {"n": "Q", "v": "Q"}, {"n": "R", "v": "R"}, {"n": "S", "v": "S"}, {"n": "T", "v": "T"}, {"n": "U", "v": "U"}, {"n": "V", "v": "V"}, {"n": "W", "v": "W"}, {"n": "X", "v": "X"}, {"n": "Y", "v": "Y"}, {"n": "Z", "v": "Z"}, {"n": "0-9", "v": "0-9"}]},
        {"key": "by", "name": "排序", "value": [{"n": "更新时间", "v": "time"}, {"n": "最多播放", "v": "hits"}, {"n": "实时热播", "v": "hits_day"}, {"n": "本周热播", "v": "hits_week"}, {"n": "本月热播", "v": "hits_month"}, {"n": "新片上线", "v": "time_add"}]},
    ],
    "47": [
        {"key": "type", "name": "类型", "value": [{"n": "全部", "v": ""}, {"n": "女频恋爱", "v": "53"}, {"n": "反转爽剧", "v": "54"}, {"n": "脑洞悬疑", "v": "55"}, {"n": "年代穿越", "v": "56"}, {"n": "古装仙侠", "v": "57"}, {"n": "现代都市", "v": "58"}, {"n": "Ai漫剧", "v": "59"}]},
        {"key": "class", "name": "剧情", "value": [{"n": "全部", "v": ""}, {"n": "爱情", "v": "爱情"}, {"n": "女尊", "v": "女尊"}, {"n": "古装", "v": "古装"}, {"n": "重生", "v": "重生"}, {"n": "穿越", "v": "穿越"}, {"n": "逆袭", "v": "逆袭"}, {"n": "恋爱", "v": "恋爱"}, {"n": "悬疑", "v": "悬疑"}, {"n": "现代", "v": "现代"}, {"n": "古装", "v": "古装"}]},
        {"key": "area", "name": "地区", "value": [{"n": "全部", "v": ""}, {"n": "中国", "v": "中国"}, {"n": "香港", "v": "香港"}, {"n": "台湾", "v": "台湾"}, {"n": "美国", "v": "美国"}, {"n": "韩国", "v": "韩国"}, {"n": "法国", "v": "法国"}, {"n": "英国", "v": "英国"}, {"n": "日本", "v": "日本"}, {"n": "德国", "v": "德国"}, {"n": "泰国", "v": "泰国"}, {"n": "印度", "v": "印度"}, {"n": "意大利", "v": "意大利"}, {"n": "西班牙", "v": "西班牙"}, {"n": "加拿大", "v": "加拿大"}, {"n": "其它", "v": "其它"}]},
        {"key": "lang", "name": "语言", "value": [{"n": "全部", "v": ""}, {"n": "普通话", "v": "普通话"}, {"n": "英语", "v": "英语"}, {"n": "粤语", "v": "粤语"}, {"n": "闽南语", "v": "闽南语"}, {"n": "韩语", "v": "韩语"}, {"n": "日语", "v": "日语"}, {"n": "法语", "v": "法语"}, {"n": "德语", "v": "德语"}, {"n": "其它", "v": "其它"}]},
        {"key": "year", "name": "年份", "value": [{"n": "全部", "v": ""}, {"n": "2027", "v": "2027"}, {"n": "2026", "v": "2026"}, {"n": "2025", "v": "2025"}, {"n": "2024", "v": "2024"}, {"n": "2023", "v": "2023"}, {"n": "2022", "v": "2022"}, {"n": "2021", "v": "2021"}, {"n": "2020", "v": "2020"}, {"n": "2019", "v": "2019"}, {"n": "2018", "v": "2018"}, {"n": "2017", "v": "2017"}, {"n": "2016", "v": "2016"}, {"n": "2015", "v": "2015"}, {"n": "2014", "v": "2014"}, {"n": "2013", "v": "2013"}, {"n": "2012", "v": "2012"}, {"n": "2011", "v": "2011"}, {"n": "2010", "v": "2010"}, {"n": "2009", "v": "2009"}]},
        {"key": "letter", "name": "字母", "value": [{"n": "全部", "v": ""}, {"n": "A", "v": "A"}, {"n": "B", "v": "B"}, {"n": "C", "v": "C"}, {"n": "D", "v": "D"}, {"n": "E", "v": "E"}, {"n": "F", "v": "F"}, {"n": "G", "v": "G"}, {"n": "H", "v": "H"}, {"n": "I", "v": "I"}, {"n": "J", "v": "J"}, {"n": "K", "v": "K"}, {"n": "L", "v": "L"}, {"n": "M", "v": "M"}, {"n": "N", "v": "N"}, {"n": "O", "v": "O"}, {"n": "P", "v": "P"}, {"n": "Q", "v": "Q"}, {"n": "R", "v": "R"}, {"n": "S", "v": "S"}, {"n": "T", "v": "T"}, {"n": "U", "v": "U"}, {"n": "V", "v": "V"}, {"n": "W", "v": "W"}, {"n": "X", "v": "X"}, {"n": "Y", "v": "Y"}, {"n": "Z", "v": "Z"}, {"n": "0-9", "v": "0-9"}]},
        {"key": "by", "name": "排序", "value": [{"n": "更新时间", "v": "time"}, {"n": "最多播放", "v": "hits"}, {"n": "实时热播", "v": "hits_day"}, {"n": "本周热播", "v": "hits_week"}, {"n": "本月热播", "v": "hits_month"}, {"n": "新片上线", "v": "time_add"}]},
    ],
}

FILTERS = dict(FILTERS_DATA)

# ===================== 正则 =====================
# 列表/首页卡片: <a href="..." title="..." class="module-poster-item module-item"> ... </a>
_RE_POSTER_CARD = re.compile(
    r'<a\s+href="([^"]*?/voddetail/\d+\.html)"[^>]*class="module-poster-item[^"]*"[^>]*>'
    r'([\s\S]*?)</a>', re.S | re.I)
# 兼容 title/class 顺序变化
_RE_POSTER_CARD_ALT = re.compile(
    r'<a\s+class="module-poster-item[^"]*"[^>]*href="([^"]*?/voddetail/\d+\.html)"[^>]*>'
    r'([\s\S]*?)</a>', re.S | re.I)
_RE_IMG = re.compile(r'<img[^>]*?(?:data-original|src)="([^"]+)"[^>]*?alt="([^"]*)"', re.S | re.I)
_RE_IMG_ALT = re.compile(r'<img[^>]*?alt="([^"]*)"[^>]*?(?:data-original|src)="([^"]+)"', re.S | re.I)
_RE_NOTE = re.compile(r'class="module-item-note"[^>]*>([^<]*)<', re.I)
_RE_TITLE_DIV = re.compile(r'class="module-poster-item-title"[^>]*>([\s\S]*?)</div>', re.I)

# 搜索卡片
_RE_SEARCH_CARD = re.compile(
    r'<div class="module-card-item module-item">([\s\S]*?)(?=<div class="module-card-item module-item">|id="page"|</div></div></div>\s*</div>)',
    re.S | re.I)
_RE_SEARCH_HREF = re.compile(r'href="([^"]*?/voddetail/\d+\.html)"', re.I)
_RE_SEARCH_STRONG = re.compile(r'class="module-card-item-title"[^>]*>\s*<a[^>]*>\s*<strong>([\s\S]*?)</strong>', re.I)
_RE_SEARCH_CLASS = re.compile(r'class="module-card-item-class"[^>]*>([^<]*)<', re.I)

# 尾页
_RE_TAIL = re.compile(r'href="([^"]+)"[^>]*title="尾页"', re.I)
_RE_PAGE_NO = re.compile(r'/page/(\d+)', re.I)

# 详情
_RE_H1_MAIN = re.compile(r'class="vod-title-main"[^>]*>([\s\S]*?)</span>', re.I)
_RE_H1_META = re.compile(r'class="vod-title-meta"[^>]*>([\s\S]*?)</span>', re.I)
_RE_SUBTITLE = re.compile(r'class="video-subtitle"[^>]*title="([^"]*)"', re.I)
_RE_POSTER_IMG = re.compile(r'class="module-info-poster"[\s\S]{0,800}?<img[^>]*?src="([^"]+)"', re.I)
_RE_INTRO = re.compile(
    r'class="module-info-introduction-content[^"]*"[^>]*>([\s\S]*?)</div>', re.I)
_RE_INFO_ITEM = re.compile(
    r'<span class="module-info-item-title">([^<]+)</span>\s*'
    r'<div class="module-info-item-content">([\s\S]*?)</div>', re.I)
_RE_TAG_LINK = re.compile(r'class="module-info-tag-link[^"]*"[^>]*>([\s\S]*?)</div>', re.I)
_RE_SCORE = re.compile(r'data-score="([\d.]+)"', re.I)
_RE_OG_SCORE = re.compile(r'property="og:video:score"\s+content="([\d.]+)分"', re.I)
_RE_SRC_BOX = re.compile(
    r'<div class="module-tab-items-box hisSwiper" id="play-src-list">([\s\S]*?)</div>\s*</div>', re.I)
_RE_SRC_TAB = re.compile(r'data-dropdown-value="([^"]+)"', re.I)
_RE_PANEL_SPLIT = re.compile(
    r'(?=<div class="module-list sort-list tab-list his-tab-list[^"]*" id="panel-play-\d+">)', re.I)
_RE_PANEL_ID = re.compile(r'id="panel-play-(\d+)"', re.I)
_RE_PLAY_LINK = re.compile(
    r'<a\s+class="module-play-list-link"\s+href="([^"]*?/vodplay/\d+-\d+-\d+\.html)"([^>]*)>([\s\S]*?)</a>', re.I)
_RE_SPAN_TEXT = re.compile(r'<span[^>]*>([\s\S]*?)</span>', re.I)
_RE_PLAYER_AAAA = re.compile(r'var\s+player_aaaa\s*=\s*(\{)', re.I)
_RE_H1 = re.compile(r'<h1[^>]*>([\s\S]*?)</h1>', re.I)
_RE_META_DESC = re.compile(
    r'<meta[^>]*name=["\']description["\'][^>]*content=["\']([^"\']*)["\']', re.I)


class Spider(Spider):

    def getName(self):
        return "网飞TV"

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
            "Referer": self.site_url + "/",
            "Cache-Control": "no-cache",
        }
        self._play_cache = {}
        self._tail_cache = {}
        self._html_cache = {}
        self.log("init: site=%s" % self.site_url)

    # ---------- 网络层：站点偶发 502/403/520，多轮梯度重试 ----------
    def _bad_html(self, text, rsp=None):
        if not text or len(text) < 1000:
            return True
        if rsp is not None and getattr(rsp, "status_code", 200) != 200:
            return True
        head = text[:1500]
        for kw in ("error code: 502", "502: Bad gateway", "520:", "系统提示......",
                   "Just a moment", "error code: 520", "<title></title>"):
            if kw in head:
                return True
        if "您没有权限访问此数据" in text:
            return True
        return False

    def _fetch(self, url, timeout=None, headers=None, tries=None):
        timeout = timeout or 15
        tries = tries or 16
        h = dict(self.headers)
        if headers:
            h.update(headers)
        # 每次都先实时请求；成功缓存仅在网络全灭时兜底，绝不挡住实时更新
        now = time.time()
        ce = self._html_cache.get(url)
        uas = [UA,
               "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
               "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
               "curl/8.0",
               "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
               "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"]
        text = ""
        for i in range(tries):
            try:
                hh = dict(h)
                hh["User-Agent"] = uas[(i // 3) % len(uas)]
                rsp = self.fetch(url, headers=hh, timeout=timeout)
                if hasattr(rsp, "text"):
                    text = rsp.text or ""
                elif hasattr(rsp, "content"):
                    text = rsp.content.decode("utf-8", "ignore")
                else:
                    text = str(rsp)
                if not self._bad_html(text, rsp):
                    self._html_cache[url] = (now, text)
                    return text
            except Exception as e:
                if i == 0:
                    self.log("fetch try fail %s -> %s" % (url, e))
            if i < tries - 1:
                time.sleep(min(0.12 + i * 0.10, 0.85))
        # 标准库兜底（真机无 requests 或连接被重置时）
        try:
            req = urllib.request.Request(url, headers=h)
            with urllib.request.urlopen(req, timeout=timeout) as rsp:
                text = rsp.read().decode("utf-8", "ignore")
                if not self._bad_html(text):
                    self._html_cache[url] = (now, text)
                    return text
        except Exception as e:
            self.log("urllib fail %s -> %s" % (url, e))
        if ce and now - ce[0] < 3600:
            self.log("fetch fallback cache %s" % url)
            return ce[1]
        self.log("fetch FAIL %s" % url)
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
        s = re.sub(r"<[^>]+>", " ", s)
        try:
            import html as _html
            s = _html.unescape(s)
        except Exception:
            pass
        s = (s.replace("\xa0", " ").replace("\u3000", " ")
              .replace("\u200b", ""))
        s = re.sub(r"[ \t\r\f\v]+", " ", s)
        s = re.sub(r"\n{2,}", "\n", s)
        return s.strip()

    # ---------- 筛选归一 ----------
    def _allowed(self, tid, key):
        vals = set()
        for row in FILTERS_DATA.get(str(tid), []):
            if row["key"] == key:
                for o in row["value"]:
                    if o["v"]:
                        vals.add(o["v"])
                        vals.add(o["n"])
        return vals

    def _norm_filter(self, tid, extend):
        if isinstance(extend, str):
            try:
                extend = json.loads(extend)
            except Exception:
                extend = {}
        if not isinstance(extend, dict):
            extend = {}
        out = {}
        eff_tid = str(tid)
        allowed_type = self._allowed(tid, "type")
        for k in ("type", "class", "area", "lang", "year", "letter", "by", "release_kind"):
            v = extend.get(k)
            if v is None:
                continue
            v = str(v).strip()
            if not v or v in ("全部", "0", "全部类型", "全部剧情", "全部地区", "全部语言",
                              "全部年份", "全部字母", "不限"):
                continue
            if k == "type":
                # 仅允许本分类面板中的子 tid 数字
                if v.isdigit() and v in allowed_type:
                    eff_tid = v
                continue
            if k == "by":
                if v in _SORT_CN:
                    out["by"] = _SORT_CN[v]
                elif v == "院线电影" or v == "1":
                    out["release_kind"] = "1"
                elif v in ("time", "hits", "hits_day", "hits_week", "hits_month", "time_add"):
                    out["by"] = v
                continue
            if k == "release_kind":
                if v == "1":
                    out["release_kind"] = "1"
                continue
            vals = self._allowed(tid, k)
            if v in vals or (k == "year" and len(v) == 4 and v.isdigit()):
                out[k] = v
        return eff_tid, out

    # ---------- 参数式路由（键按字母序，与网站尾页/筛选项链接完全一致）----------
    def _show_url(self, tid, pg, params, base=None):
        pairs = dict(params)
        pairs["id"] = str(tid)
        if pg and pg > 1:
            pairs["page"] = str(pg)
        else:
            pairs.pop("page", None)
        segs = []
        for k in sorted(pairs.keys()):
            v = pairs[k]
            if v:
                segs.append(k)
                segs.append(urllib.parse.quote(str(v), safe=""))
        return (base or self.site_url) + "/vodshow/" + "/".join(segs) + ".html"

    def _extract_videos(self, html):
        videos = []
        seen = set()
        if not html:
            return videos
        cards = _RE_POSTER_CARD.findall(html)
        if not cards:
            cards = _RE_POSTER_CARD_ALT.findall(html)
        for href, blk in cards:
            href = self._fix_url(href)
            if href in seen:
                continue
            seen.add(href)
            pic, alt = "", ""
            m = _RE_IMG.search(blk)
            if m:
                pic, alt = m.group(1), m.group(2)
            else:
                m = _RE_IMG_ALT.search(blk)
                if m:
                    alt, pic = m.group(1), m.group(2)
            name = alt.strip()
            m = _RE_TITLE_DIV.search(blk)
            if m:
                name = self._clean(m.group(1)) or name
            note = ""
            m = _RE_NOTE.search(blk)
            if m:
                note = self._clean(m.group(1))
            videos.append({
                "vod_id": href,
                "vod_name": name or href.split("/")[-1],
                "vod_pic": self._fix_url(pic) or DEFAULT_PIC,
                "vod_remarks": note,
                "vod_sub": note,
            })
        return videos

    def _extract_search_videos(self, html):
        videos = []
        seen = set()
        for blk in _RE_SEARCH_CARD.findall(html):
            m = _RE_SEARCH_HREF.search(blk)
            if not m:
                continue
            href = self._fix_url(m.group(1))
            if href in seen:
                continue
            seen.add(href)
            m = _RE_SEARCH_STRONG.search(blk)
            name = self._clean(m.group(1)) if m else ""
            pic, palt = "", ""
            m = _RE_IMG.search(blk)
            if m:
                pic, palt = m.group(1), m.group(2)
            else:
                m = _RE_IMG_ALT.search(blk)
                if m:
                    palt, pic = m.group(1), m.group(2)
            m = _RE_SEARCH_CLASS.search(blk)
            cls = self._clean(m.group(1)) if m else ""
            videos.append({
                "vod_id": href,
                "vod_name": name or palt or href,
                "vod_pic": self._fix_url(pic) or DEFAULT_PIC,
                "vod_remarks": cls,
                "vod_sub": cls,
            })
        return videos

    def _pagecount(self, html):
        m = _RE_TAIL.search(html)
        if m:
            mp = _RE_PAGE_NO.search(m.group(1))
            if mp:
                try:
                    return max(1, int(mp.group(1)))
                except Exception:
                    pass
        return 1

    def _tail_count(self, tid, pagecount, url_base, params):
        """精确末页条数：快照命中秒回；pagecount变化或筛选组合则现抓尾页"""
        key = (str(tid), pagecount, self._show_url(tid, 1, params))
        if key in self._tail_cache:
            return self._tail_cache[key]
        # 无筛选且尾页未变 -> 实测快照直用；尾页数一变立即现抓末页零头
        if (not params and str(tid) in _TAIL_SNAP
                and _SNAP_PC.get(str(tid)) == pagecount):
            return _TAIL_SNAP[str(tid)]
        url = self._show_url(tid, pagecount, params)
        html = self._fetch(url, timeout=12, tries=4)
        if html:
            n = len(self._extract_videos(html))
            if n > 0:
                self._tail_cache[key] = n
                return n
        return PAGE_SIZE

    def homeContent(self, filter=False):
        return {"class": CLASSES, "filters": FILTERS}

    def homeVideoContent(self):
        html = self._fetch(self.site_url + "/", tries=6)
        return {"list": self._extract_videos(html)}

    def categoryContent(self, tid, pg, filter, extend):
        page = int(pg) if pg else 1
        eff_tid, params = self._norm_filter(tid, extend)
        url = self._show_url(eff_tid, page, params)
        html = self._fetch(url)
        if not html:
            return {"list": [], "page": page, "pagecount": 1,
                    "limit": PAGE_SIZE, "total": 0}
        videos = self._extract_videos(html)
        pagecount = self._pagecount(html)
        if page == pagecount and videos:
            tail_n = len(videos)
            self._tail_cache[(str(tid), pagecount, self._show_url(tid, 1, params))] = tail_n
        else:
            tail_n = self._tail_count(eff_tid, pagecount, url, params)
        total = (pagecount - 1) * PAGE_SIZE + tail_n
        self.log("category tid=%s pg=%d url=%s cards=%d pc=%d total=%d"
                 % (tid, page, url, len(videos), pagecount, total))
        return {
            "list": videos, "page": page, "pagecount": pagecount,
            "limit": PAGE_SIZE, "total": total,
        }

    def searchContent(self, key, quick, pg="1"):
        page = int(pg) if pg else 1
        kw = urllib.parse.quote(str(key), safe="")
        url = "%s/vodsearch/wd/%s.html" % (self.site_url, kw)
        if page > 1:
            url = "%s/vodsearch/wd/%s/page/%d.html" % (self.site_url, kw, page)
        html = self._fetch(url, tries=6)
        videos = self._extract_search_videos(html)
        return {"list": videos, "page": page, "pagecount": 1, "limit": 10, "total": len(videos)}

    def searchContentPage(self, key, quick, pg="1"):
        return self.searchContent(key, quick, pg)

    # ---------- 详情 ----------
    def _text_of(self, s):
        return self._clean(s)

    def _parse_info_items(self, html):
        out = {}
        for label, val in _RE_INFO_ITEM.findall(html):
            k = self._clean(label).rstrip("：:")
            v = self._clean(val).strip(" /|")
            if v:
                out[k] = v
        return out

    def _parse_tags(self, html):
        tags = []
        for blk in _RE_TAG_LINK.findall(html):
            txt = self._clean(blk)
            if txt:
                tags.append(txt)
        return tags

    def _extract_lines(self, html):
        """线路名按 #play-src-list DOM 原序，剧集按 #panel-play-N 的 N 配对"""
        m = _RE_SRC_BOX.search(html)
        names = []
        if m:
            names = [self._clean(x) for x in _RE_SRC_TAB.findall(m.group(1))]
        panels = {}
        for chunk in _RE_PANEL_SPLIT.split(html):
            mi = _RE_PANEL_ID.search(chunk)
            if not mi:
                continue
            idx = int(mi.group(1))
            eps = []
            for href, attrs, inner in _RE_PLAY_LINK.findall(chunk):
                ms = _RE_SPAN_TEXT.search(inner)
                ep_name = self._clean(ms.group(1)) if ms else self._clean(inner)
                if not ep_name:
                    mt = re.search(r'title="[^"]*?\s([^"\s]+)"', attrs)
                    ep_name = self._clean(mt.group(1)) if mt else ("第%d集" % (len(eps) + 1))
                eps.append((ep_name, self._fix_url(href)))
            panels[idx] = eps
        play_from, play_url = [], []
        # 按线路 tab 顺序，panel-play-1..N 与之逐一对应
        for i, name in enumerate(names, 1):
            eps = panels.get(i, [])
            if not eps:
                continue
            play_from.append(name or ("线路%d" % i))
            play_url.append("#".join("%s$%s" % (n, u) for n, u in eps))
        # 若 tab 缺失，按 panel 序号兜底
        if not play_from:
            for idx in sorted(panels.keys()):
                eps = panels[idx]
                if eps:
                    play_from.append("线路%d" % idx)
                    play_url.append("#".join("%s$%s" % (n, u) for n, u in eps))
        return play_from, play_url

    def detailContent(self, ids):
        if not ids:
            return {"list": []}
        vod_id = str(ids[0])
        url = vod_id if vod_id.startswith("http") else self._fix_url("/voddetail/%s.html" % vod_id.lstrip("/"))
        html = self._fetch(url, tries=8)
        if not html:
            return {"list": []}

        name = ""
        m = _RE_H1_MAIN.search(html)
        if m:
            name = self._clean(m.group(1))
        if not name:
            m = _RE_H1.search(html)
            if m:
                name = self._clean(re.sub(r"<[^>]*span[^>]*>", " ", m.group(1)))
        if not name:
            m = re.search(r"<title>(.*?)</title>", html, re.S)
            if m:
                name = self._clean(m.group(1).split(" - ")[0])
        name = name or vod_id

        pic = DEFAULT_PIC
        m = _RE_POSTER_IMG.search(html)
        if m:
            pic = self._fix_url(m.group(1))

        intro = ""
        m = _RE_INTRO.search(html)
        if m:
            intro = self._clean(m.group(1))
        if not intro:
            m = _RE_META_DESC.search(html)
            if m:
                d = self._clean(m.group(1))
                if "剧情：" in d:
                    intro = d.split("剧情：", 1)[1].strip()
                else:
                    intro = d
        intro = INTRO_PREFIX + ("\n" + intro if intro else "")

        info = self._parse_info_items(html)
        tags = self._parse_tags(html)

        alias = info.get("别名", "")
        director = info.get("导演", "")
        actor = info.get("主演", "")
        writer = info.get("编剧", "")
        # 导演含别名/多写法，按网站原样保留（去尾斜杠）
        director = director.strip(" /")
        actor = actor.strip(" /")

        year, area, lang, vtype, vclass, duration = "", "", "", "", "", ""
        for t in tags:
            if re.fullmatch(r"(19|20)\d{2}", t):
                year = year or t
            elif re.search(r"\d+分钟", t):
                duration = t
            elif t == "院线电影":
                continue
            elif "/" in t and "·" not in t:
                vclass = vclass or t.replace("/", ", ")
            elif not area and not t.endswith("语") and "分钟" not in t:
                area = t
            elif t.endswith("语"):
                lang = (lang + ", " + t) if lang else t
        m = _RE_H1_META.search(html)
        if m:
            meta = self._clean(m.group(1)).replace("·", " ")
            if not year:
                my = re.search(r"((?:19|20)\d{2})", meta)
                if my:
                    year = my.group(1)
            if not vtype:
                vtype = re.sub(r"(?:19|20)\d{2}\s*", "", meta).strip()
        for k in ("上映", "首播", "进度"):
            if k in info and not year:
                my = re.search(r"((?:19|20)\d{2})", info[k])
                if my:
                    year = my.group(1)

        score = ""
        m = _RE_SCORE.search(html)
        if m:
            score = m.group(1)
        else:
            m = _RE_OG_SCORE.search(html)
            if m:
                score = m.group(1)

        # 副标题/状态：进度行 > 状态角标（与列表卡片角标一致）
        remarks = ""
        prog = info.get("进度", "")
        mp = re.search(r"(第\s*\d+\s*集|已完结|全\s*\d+\s*集|完结)", prog)
        if mp:
            remarks = mp.group(1)
        play_from, play_url = self._extract_lines(html)
        if not remarks and play_url:
            # 从剧集名推断最大集数状态
            eps0 = play_url[0].split("#")
            last = eps0[-1].split("$", 1)[0] if eps0 else ""
            if re.search(r"第\s*\d+\s*集|已完结|完结|HD|正片", last):
                remarks = last
        sub = remarks or alias
        if len(play_from) > 1 and not remarks:
            remarks = "%d条线路" % len(play_from)

        m = _RE_SUBTITLE.search(html)
        sub_title_attr = self._clean(m.group(1)) if m else ""

        return {"list": [{
            "vod_id": url,
            "vod_name": name,
            "vod_pic": pic,
            "vod_content": intro,
            "vod_actor": actor,
            "vod_director": director,
            "vod_year": year,
            "vod_area": area,
            "vod_lang": lang,
            "vod_type": vtype,
            "vod_class": vclass,
            "vod_score": score,
            "vod_alias": alias,
            "vod_sub": sub,
            "vod_remarks": remarks or sub_title_attr,
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url),
        }]}

    # ---------- 播放 ----------
    def _json_braces(self, text, pos):
        depth = 0
        in_str = False
        esc = False
        for i in range(pos, len(text)):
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
                        return text[pos:i + 1]
        return ""

    def _extract_player_url(self, html):
        m = _RE_PLAYER_AAAA.search(html)
        if not m:
            m2 = re.search(r'(https?:\\?/\\?/[^"\'\s<>]+\.m3u8[^"\'\s<>]*)', html, re.I)
            return (m2.group(1).replace("\\/", "/") if m2 else "")
        raw = self._json_braces(html, m.start(1))
        if not raw:
            return ""
        try:
            aa = json.loads(raw)
        except Exception:
            m2 = re.search(r'"url"\s*:\s*"([^"]+)"', raw)
            return m2.group(1).replace("\\/", "/") if m2 else ""
        url = aa.get("url", "")
        if not url:
            return ""
        url = url.replace("\\/", "/")
        enc = aa.get("encrypt", 0)
        if str(enc) in ("1", "2"):
            try:
                import base64
                url = base64.b64decode(url).decode("utf-8", "ignore")
                if str(enc) == "2":
                    url = urllib.parse.unquote(url)
            except Exception:
                pass
        return url

    def _resolve_master(self, url, referer=None):
        """master m3u8 -> 选 BANDWIDTH 最大的单层子清单"""
        try:
            h = {"User-Agent": UA}
            if referer:
                h["Referer"] = referer
            rsp = self.fetch(url, headers=h, timeout=12)
            text = rsp.text if hasattr(rsp, "text") else ""
            if "#EXT-X-STREAM-INF" not in text:
                return url
            lines = [x.strip() for x in text.split("\n") if x.strip()]
            best_bw, best_sub = -1, ""
            for i, ln in enumerate(lines):
                if ln.startswith("#EXT-X-STREAM-INF") and i + 1 < len(lines):
                    mb = re.search(r"BANDWIDTH=(\d+)", ln)
                    bw = int(mb.group(1)) if mb else 0
                    sub = lines[i + 1].strip()
                    if sub.startswith("#"):
                        continue
                    if bw >= best_bw:
                        best_bw, best_sub = bw, sub
            if best_sub:
                return urllib.parse.urljoin(url, best_sub)
        except Exception:
            pass
        return url

    def playerContent(self, flag, id, vipFlags):
        play_page = id if id.startswith("http") else self._fix_url(id)
        now = int(time.time())
        if play_page in self._play_cache:
            ts, res = self._play_cache[play_page]
            if now - ts < 600:
                return res
        html = self._fetch(play_page, timeout=15, tries=8)
        url = self._extract_player_url(html) if html else ""
        if url and url.startswith("//"):
            url = "https:" + url
        if url and url.startswith("/"):
            url = self.site_url + url
        if url and ".m3u8" in url.lower():
            url = self._resolve_master(url, referer=self.site_url + "/")
            res = {
                "parse": 0, "playUrl": "", "url": url,
                "header": {"User-Agent": UA, "Referer": self.site_url + "/"},
            }
            self._play_cache[play_page] = (now, res)
            self.log("player OK: %s" % url[:150])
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
            if "%" in url:
                url = urllib.parse.unquote(url)
            url = self._fix_url(url)
            rsp = self.fetch(url, headers={"User-Agent": UA,
                                           "Referer": self.site_url + "/"}, timeout=15)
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
        pass

    def close(self):
        self.destroy()
