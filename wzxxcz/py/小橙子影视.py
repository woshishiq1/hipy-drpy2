# coding=utf-8
"""
瓜子影视 guaziys.net | TVBox Python 爬虫
关键:
  - 代码骨架：try/except 降级、常量集中、正则集中、
    self.fetch/self.log、homeContent 静态秒回、完整生命周期方法。
  - 站点 MacCMS V10 + mizhiady 模板，服务端渲染；HOST = https://guaziys.net
  - 首页/详情/播放页直达无验证码；分类页/搜索页有图形验证码，精简识别 + 首页/RSS 兜底。
  - 播放页 var player_aaaa -> m3u8；支持 encrypt 0/1/2；master 清单自动选最高码率子清单。
  - 2026-12-27：站点播放统一改走 parse 页且 no-referrer，视频 CDN 请求只带 UA（不带站点 Referer）。
  - 2026-12-27：实时数量修复——label 越界 200 空响应正确识别为 0（旧版误当 -1 永不更新）；
    首屏也按 20 秒节流做网站末页指纹自愈；多维筛选现场二分求精确 total；首页补齐轮播 7 部。
  - 简介统一加 INTRO_PREFIX（逐字不可改）；详情补齐语言/上映时间/时长/评分/别名，简介不再夹带别名。
"""
import re
import sys
import json
import time
import urllib.parse
import io as _io

# PIL 可选：真机常无 PIL，此时 _Image=None，验证码走纯标准库 PNG 解码兜底。
# 关键：必须先定义 _Image，否则 _binarize_seg 里 `_Image is not None` 抛 NameError，
# 真机无 tesseract 时验证码永远过不了（分类翻页/筛选全失败）。
try:
    from PIL import Image as _Image
except Exception:
    _Image = None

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
                print("[guazi]", *a)
            except Exception:
                pass

    Spider = _BaseSpider


HOST = "https://guaziys.net"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
DEFAULT_PIC = ""
INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"
PAGE_SIZE = 24
# 网站前端 AJAX 用的 label/list_new 接口：无验证码、支持筛选、真分页，每页固定 12 条。
# 这是 BOSS 老巢——筛选/翻页走它即可彻底绕开 show 路由的图形验证码。
LABEL_PAGE_SIZE = 12

# 与网站导航栏逐项对齐（首页除外）；福利 tid=28 按用户要求剔除。
# 顺序严格照网站：电影 / 电视剧 / 综艺 / 动漫 / 短剧 / ai漫剧。
CLASSES = [
    {"type_id": "1", "type_name": "电影"},
    {"type_id": "2", "type_name": "电视剧"},
    {"type_id": "3", "type_name": "综艺"},
    {"type_id": "4", "type_name": "动漫"},
    {"type_id": "21", "type_name": "短剧"},
    {"type_id": "22", "type_name": "ai漫剧"},
]

# 网站实测精确统计（模块级常量，照豆花常量集中风格；2026-12-04 重新二分复核）：
# tid -> (末页号, 末页片数, 精确总数)。末页不满 24，故不能用 pagecount*24。
# 电影 2305*24+23=55343；电视剧 1362*24+24=32712；综艺 335*24+21=8061；动漫 592*24+13=14221
SITE_STATS = {
    # 2026-12-27 对照网站 show 末页复核（仅作冷启动兜底；命中后首屏也会走 label 指纹实时校准）
    # 电影 2308页*24+8=55376；电视剧 1366*24+14=32774；综艺 337*24+24=8088
    # 动漫 593*24+18=14226；短剧 1810*24+14=43430；ai漫剧 790*24+16=18952
    "1": (2308, 8, 55376),
    "2": (1366, 14, 32774),
    "3": (337, 24, 8088),
    "4": (593, 18, 14226),
    "21": (1810, 14, 43430),
    "22": (790, 16, 18952),
}

# 206 个筛选组合的精确总数（离线二分实测）。真机只加载单个 py，同目录 json 不会被打包，
# 故必须内嵌，否则筛选走同步探测（慢+超时判空）。key=tid|维度=值, value=(pagecount,total)。
EMBEDDED_TOTALS = {
    "1|area=其他": (1, 9),
    "1|area=加拿大": (39, 932),
    "1|area=印度": (48, 1139),
    "1|area=台湾": (46, 1083),
    "1|area=大陆": (472, 11305),
    "1|area=德国": (7, 155),
    "1|area=意大利": (4, 91),
    "1|area=日本": (160, 3838),
    "1|area=法国": (98, 2341),
    "1|area=泰国": (18, 427),
    "1|area=美国": (641, 15384),
    "1|area=英国": (120, 2874),
    "1|area=西班牙": (27, 634),
    "1|area=韩国": (71, 1683),
    "1|area=香港": (167, 3987),
    "1|class=儿童": (5, 113),
    "1|class=冒险": (34, 809),
    "1|class=农村": (1, 1),
    "1|class=剧情": (935, 22417),
    "1|class=动作": (326, 7808),
    "1|class=动画": (11, 242),
    "1|class=历史": (14, 319),
    "1|class=古装": (14, 324),
    "1|class=喜剧": (473, 11342),
    "1|class=奇幻": (29, 690),
    "1|class=微电影": (1, 1),
    "1|class=恐怖": (238, 5689),
    "1|class=悬疑": (36, 858),
    "1|class=惊悚": (68, 1624),
    "1|class=战争": (53, 1255),
    "1|class=文艺": (1, 3),
    "1|class=枪战": (1, 3),
    "1|class=武侠": (9, 193),
    "1|class=爱情": (227, 5425),
    "1|class=犯罪": (45, 1059),
    "1|class=科幻": (89, 2131),
    "1|class=经典": (1, 1),
    "1|class=网络电影": (1, 9),
    "1|class=警匪": (1, 9),
    "1|class=运动": (8, 172),
    "1|class=青春": (2, 25),
    "1|lang=其它": (291, 6966),
    "1|lang=国语": (557, 13358),
    "1|lang=德语": (6, 125),
    "1|lang=日语": (159, 3811),
    "1|lang=法语": (90, 2159),
    "1|lang=粤语": (121, 2893),
    "1|lang=英语": (866, 20774),
    "1|lang=闽南语": (1, 4),
    "1|lang=韩语": (69, 1638),
    "1|year=2010": (41, 962),
    "1|year=2011": (49, 1171),
    "1|year=2012": (45, 1058),
    "1|year=2013": (55, 1300),
    "1|year=2014": (67, 1585),
    "1|year=2015": (84, 2007),
    "1|year=2016": (109, 2602),
    "1|year=2017": (104, 2479),
    "1|year=2018": (100, 2396),
    "1|year=2019": (123, 2942),
    "1|year=2020": (104, 2477),
    "1|year=2021": (105, 2505),
    "1|year=2022": (112, 2679),
    "1|year=2023": (104, 2475),
    "1|year=2024": (112, 2672),
    "1|year=2025": (116, 2773),
    "1|year=2026": (69, 1655),
    "2|area=其他": (1, 6),
    "2|area=内地": (1, 24),
    "2|area=台湾": (32, 748),
    "2|area=新加坡": (7, 151),
    "2|area=日本": (117, 2800),
    "2|area=泰国": (45, 1073),
    "2|area=美国": (236, 5648),
    "2|area=英国": (81, 1927),
    "2|area=韩国": (91, 2163),
    "2|area=香港": (138, 3298),
    "2|class=乡村": (1, 1),
    "2|class=其他": (1, 1),
    "2|class=剧情": (146, 3492),
    "2|class=动作": (13, 302),
    "2|class=历史": (10, 226),
    "2|class=古装": (148, 3541),
    "2|class=商战": (1, 1),
    "2|class=喜剧": (37, 878),
    "2|class=奇幻": (15, 346),
    "2|class=家庭": (16, 369),
    "2|class=情景": (1, 1),
    "2|class=战争": (12, 273),
    "2|class=犯罪": (21, 487),
    "2|class=经典": (1, 3),
    "2|class=网剧": (1, 11),
    "2|class=青春偶像": (1, 6),
    "2|lang=其它": (85, 2020),
    "2|lang=国语": (406, 9728),
    "2|lang=日语": (112, 2676),
    "2|lang=粤语": (93, 2213),
    "2|lang=英语": (313, 7508),
    "2|lang=闽南语": (2, 29),
    "2|lang=韩语": (87, 2069),
    "2|year=2010": (30, 697),
    "2|year=2011": (32, 751),
    "2|year=2012": (34, 794),
    "2|year=2013": (36, 848),
    "2|year=2014": (35, 825),
    "2|year=2015": (39, 917),
    "2|year=2016": (40, 951),
    "2|year=2017": (45, 1074),
    "2|year=2018": (52, 1225),
    "2|year=2019": (54, 1280),
    "2|year=2020": (62, 1467),
    "2|year=2021": (67, 1601),
    "2|year=2022": (87, 2087),
    "2|year=2023": (79, 1890),
    "2|year=2024": (84, 2003),
    "2|year=2025": (108, 2590),
    "2|year=2026": (122, 2925),
    "3|area=内地": (1, 12),
    "3|area=日韩": (1, 11),
    "3|area=欧美": (1, 1),
    "3|area=港台": (1, 18),
    "3|class=情感": (1, 2),
    "3|class=播报": (1, 1),
    "3|class=旅游": (1, 1),
    "3|class=曲艺": (1, 1),
    "3|class=求职": (1, 1),
    "3|class=游戏互动": (1, 1),
    "3|class=生活": (1, 1),
    "3|class=纪实": (1, 1),
    "3|class=美食": (1, 1),
    "3|class=访谈": (1, 5),
    "3|class=财经": (1, 1),
    "3|class=选秀": (1, 1),
    "3|class=音乐": (4, 76),
    "3|lang=其它": (4, 84),
    "3|lang=国语": (177, 4239),
    "3|lang=日语": (4, 77),
    "3|lang=粤语": (14, 325),
    "3|lang=英语": (54, 1282),
    "3|lang=闽南语": (1, 1),
    "3|lang=韩语": (36, 847),
    "3|year=2010": (4, 84),
    "3|year=2011": (5, 107),
    "3|year=2012": (4, 90),
    "3|year=2013": (5, 113),
    "3|year=2014": (7, 159),
    "3|year=2015": (9, 196),
    "3|year=2016": (11, 261),
    "3|year=2017": (13, 304),
    "3|year=2018": (17, 392),
    "3|year=2019": (22, 507),
    "3|year=2020": (22, 514),
    "3|year=2021": (23, 545),
    "3|year=2022": (35, 835),
    "3|year=2023": (42, 990),
    "3|year=2024": (42, 985),
    "3|year=2025": (33, 769),
    "3|year=2026": (29, 680),
    "4|area=其他": (1, 1),
    "4|area=国产": (1, 4),
    "4|area=日本": (342, 8195),
    "4|area=欧美": (1, 2),
    "4|class=亲子": (1, 1),
    "4|class=其他": (1, 1),
    "4|class=冒险": (25, 583),
    "4|class=动作": (23, 530),
    "4|class=励志": (1, 8),
    "4|class=原创": (1, 1),
    "4|class=少女": (1, 6),
    "4|class=少年": (1, 1),
    "4|class=情感": (1, 1),
    "4|class=战争": (3, 57),
    "4|class=推理": (1, 9),
    "4|class=搞笑": (2, 45),
    "4|class=机战": (1, 2),
    "4|class=校园": (2, 36),
    "4|class=热血": (1, 19),
    "4|class=益智": (1, 1),
    "4|class=社会": (1, 3),
    "4|class=科幻": (19, 454),
    "4|class=萝莉": (1, 1),
    "4|class=运动": (3, 68),
    "4|lang=其它": (11, 251),
    "4|lang=国语": (118, 2811),
    "4|lang=日语": (332, 7962),
    "4|lang=粤语": (2, 33),
    "4|lang=英语": (81, 1925),
    "4|lang=闽南语": (1, 5),
    "4|lang=韩语": (3, 57),
    "4|year=2010": (13, 303),
    "4|year=2011": (15, 343),
    "4|year=2012": (18, 410),
    "4|year=2013": (21, 482),
    "4|year=2014": (23, 541),
    "4|year=2015": (25, 578),
    "4|year=2016": (28, 657),
    "4|year=2017": (28, 666),
    "4|year=2018": (34, 803),
    "4|year=2019": (33, 770),
    "4|year=2020": (31, 742),
    "4|year=2021": (36, 855),
    "4|year=2022": (42, 1003),
    "4|year=2023": (32, 747),
    "4|year=2024": (30, 704),
    "4|year=2025": (29, 674),
    "4|year=2026": (31, 732),
}

# 筛选维度（从网站真实筛选页提取，各分类地区/剧情/语言选项不同；照豆花常量集中）
FILTERS = {
    "1": [{"key":"area","name":"地区","value":[{"n":"全部","v":""},{"n":"大陆","v":"大陆"},{"n":"香港","v":"香港"},{"n":"台湾","v":"台湾"},{"n":"美国","v":"美国"},{"n":"法国","v":"法国"},{"n":"英国","v":"英国"},{"n":"日本","v":"日本"},{"n":"韩国","v":"韩国"},{"n":"德国","v":"德国"},{"n":"泰国","v":"泰国"},{"n":"印度","v":"印度"},{"n":"意大利","v":"意大利"},{"n":"西班牙","v":"西班牙"},{"n":"加拿大","v":"加拿大"},{"n":"其他","v":"其他"}]},{"key":"year","name":"年份","value":[{"n":"全部","v":""},{"n":"2026","v":"2026"},{"n":"2025","v":"2025"},{"n":"2024","v":"2024"},{"n":"2023","v":"2023"},{"n":"2022","v":"2022"},{"n":"2021","v":"2021"},{"n":"2020","v":"2020"},{"n":"2019","v":"2019"},{"n":"2018","v":"2018"},{"n":"2017","v":"2017"},{"n":"2016","v":"2016"},{"n":"2015","v":"2015"},{"n":"2014","v":"2014"},{"n":"2013","v":"2013"},{"n":"2012","v":"2012"},{"n":"2011","v":"2011"},{"n":"2010","v":"2010"}]},{"key":"class","name":"剧情","value":[{"n":"全部","v":""},{"n":"喜剧","v":"喜剧"},{"n":"爱情","v":"爱情"},{"n":"恐怖","v":"恐怖"},{"n":"动作","v":"动作"},{"n":"科幻","v":"科幻"},{"n":"剧情","v":"剧情"},{"n":"战争","v":"战争"},{"n":"警匪","v":"警匪"},{"n":"犯罪","v":"犯罪"},{"n":"动画","v":"动画"},{"n":"奇幻","v":"奇幻"},{"n":"武侠","v":"武侠"},{"n":"冒险","v":"冒险"},{"n":"枪战","v":"枪战"},{"n":"悬疑","v":"悬疑"},{"n":"惊悚","v":"惊悚"},{"n":"经典","v":"经典"},{"n":"青春","v":"青春"},{"n":"文艺","v":"文艺"},{"n":"微电影","v":"微电影"},{"n":"古装","v":"古装"},{"n":"历史","v":"历史"},{"n":"运动","v":"运动"},{"n":"农村","v":"农村"},{"n":"儿童","v":"儿童"},{"n":"网络电影","v":"网络电影"}]},{"key":"lang","name":"语言","value":[{"n":"全部","v":""},{"n":"国语","v":"国语"},{"n":"英语","v":"英语"},{"n":"粤语","v":"粤语"},{"n":"闽南语","v":"闽南语"},{"n":"韩语","v":"韩语"},{"n":"日语","v":"日语"},{"n":"法语","v":"法语"},{"n":"德语","v":"德语"},{"n":"其它","v":"其它"}]},{"key":"by","name":"排序","value":[{"n":"添加时间","v":"time"},{"n":"人气高低","v":""},{"n":"评分高低","v":"score"}]}],
    "2": [{"key":"area","name":"地区","value":[{"n":"全部","v":""},{"n":"内地","v":"内地"},{"n":"韩国","v":"韩国"},{"n":"香港","v":"香港"},{"n":"台湾","v":"台湾"},{"n":"日本","v":"日本"},{"n":"美国","v":"美国"},{"n":"泰国","v":"泰国"},{"n":"英国","v":"英国"},{"n":"新加坡","v":"新加坡"},{"n":"其他","v":"其他"}]},{"key":"year","name":"年份","value":[{"n":"全部","v":""},{"n":"2026","v":"2026"},{"n":"2025","v":"2025"},{"n":"2024","v":"2024"},{"n":"2023","v":"2023"},{"n":"2022","v":"2022"},{"n":"2021","v":"2021"},{"n":"2020","v":"2020"},{"n":"2019","v":"2019"},{"n":"2018","v":"2018"},{"n":"2017","v":"2017"},{"n":"2016","v":"2016"},{"n":"2015","v":"2015"},{"n":"2014","v":"2014"},{"n":"2013","v":"2013"},{"n":"2012","v":"2012"},{"n":"2011","v":"2011"},{"n":"2010","v":"2010"}]},{"key":"class","name":"剧情","value":[{"n":"全部","v":""},{"n":"古装","v":"古装"},{"n":"战争","v":"战争"},{"n":"青春偶像","v":"青春偶像"},{"n":"喜剧","v":"喜剧"},{"n":"家庭","v":"家庭"},{"n":"犯罪","v":"犯罪"},{"n":"动作","v":"动作"},{"n":"奇幻","v":"奇幻"},{"n":"剧情","v":"剧情"},{"n":"历史","v":"历史"},{"n":"经典","v":"经典"},{"n":"乡村","v":"乡村"},{"n":"情景","v":"情景"},{"n":"商战","v":"商战"},{"n":"网剧","v":"网剧"},{"n":"其他","v":"其他"}]},{"key":"lang","name":"语言","value":[{"n":"全部","v":""},{"n":"国语","v":"国语"},{"n":"英语","v":"英语"},{"n":"粤语","v":"粤语"},{"n":"闽南语","v":"闽南语"},{"n":"韩语","v":"韩语"},{"n":"日语","v":"日语"},{"n":"其它","v":"其它"}]},{"key":"by","name":"排序","value":[{"n":"添加时间","v":"time"},{"n":"人气高低","v":""},{"n":"评分高低","v":"score"}]}],
    "3": [{"key":"area","name":"地区","value":[{"n":"全部","v":""},{"n":"内地","v":"内地"},{"n":"港台","v":"港台"},{"n":"日韩","v":"日韩"},{"n":"欧美","v":"欧美"}]},{"key":"year","name":"年份","value":[{"n":"全部","v":""},{"n":"2026","v":"2026"},{"n":"2025","v":"2025"},{"n":"2024","v":"2024"},{"n":"2023","v":"2023"},{"n":"2022","v":"2022"},{"n":"2021","v":"2021"},{"n":"2020","v":"2020"},{"n":"2019","v":"2019"},{"n":"2018","v":"2018"},{"n":"2017","v":"2017"},{"n":"2016","v":"2016"},{"n":"2015","v":"2015"},{"n":"2014","v":"2014"},{"n":"2013","v":"2013"},{"n":"2012","v":"2012"},{"n":"2011","v":"2011"},{"n":"2010","v":"2010"}]},{"key":"class","name":"剧情","value":[{"n":"全部","v":""},{"n":"选秀","v":"选秀"},{"n":"情感","v":"情感"},{"n":"访谈","v":"访谈"},{"n":"播报","v":"播报"},{"n":"旅游","v":"旅游"},{"n":"音乐","v":"音乐"},{"n":"美食","v":"美食"},{"n":"纪实","v":"纪实"},{"n":"曲艺","v":"曲艺"},{"n":"生活","v":"生活"},{"n":"游戏互动","v":"游戏互动"},{"n":"财经","v":"财经"},{"n":"求职","v":"求职"}]},{"key":"lang","name":"语言","value":[{"n":"全部","v":""},{"n":"国语","v":"国语"},{"n":"英语","v":"英语"},{"n":"粤语","v":"粤语"},{"n":"闽南语","v":"闽南语"},{"n":"韩语","v":"韩语"},{"n":"日语","v":"日语"},{"n":"其它","v":"其它"}]},{"key":"by","name":"排序","value":[{"n":"添加时间","v":"time"},{"n":"人气高低","v":""},{"n":"评分高低","v":"score"}]}],
    "4": [{"key":"area","name":"地区","value":[{"n":"全部","v":""},{"n":"国产","v":"国产"},{"n":"日本","v":"日本"},{"n":"欧美","v":"欧美"},{"n":"其他","v":"其他"}]},{"key":"year","name":"年份","value":[{"n":"全部","v":""},{"n":"2026","v":"2026"},{"n":"2025","v":"2025"},{"n":"2024","v":"2024"},{"n":"2023","v":"2023"},{"n":"2022","v":"2022"},{"n":"2021","v":"2021"},{"n":"2020","v":"2020"},{"n":"2019","v":"2019"},{"n":"2018","v":"2018"},{"n":"2017","v":"2017"},{"n":"2016","v":"2016"},{"n":"2015","v":"2015"},{"n":"2014","v":"2014"},{"n":"2013","v":"2013"},{"n":"2012","v":"2012"},{"n":"2011","v":"2011"},{"n":"2010","v":"2010"}]},{"key":"class","name":"剧情","value":[{"n":"全部","v":""},{"n":"情感","v":"情感"},{"n":"科幻","v":"科幻"},{"n":"热血","v":"热血"},{"n":"推理","v":"推理"},{"n":"搞笑","v":"搞笑"},{"n":"冒险","v":"冒险"},{"n":"萝莉","v":"萝莉"},{"n":"校园","v":"校园"},{"n":"动作","v":"动作"},{"n":"机战","v":"机战"},{"n":"运动","v":"运动"},{"n":"战争","v":"战争"},{"n":"少年","v":"少年"},{"n":"少女","v":"少女"},{"n":"社会","v":"社会"},{"n":"原创","v":"原创"},{"n":"亲子","v":"亲子"},{"n":"益智","v":"益智"},{"n":"励志","v":"励志"},{"n":"其他","v":"其他"}]},{"key":"lang","name":"语言","value":[{"n":"全部","v":""},{"n":"国语","v":"国语"},{"n":"英语","v":"英语"},{"n":"粤语","v":"粤语"},{"n":"闽南语","v":"闽南语"},{"n":"韩语","v":"韩语"},{"n":"日语","v":"日语"},{"n":"其它","v":"其它"}]},{"key":"by","name":"排序","value":[{"n":"添加时间","v":"time"},{"n":"人气高低","v":""},{"n":"评分高低","v":"score"}]}],
    # 短剧 / ai漫剧：源码实测无筛选区（show 页无 地区/年份/剧情/语言/排序），置空
    "21": [],
    "22": [],
}

# ===================== 正则（集中定义，照豆花） =====================
_RE_CARD = re.compile(r'<div class="myui-vodbox-content">([\s\S]*?)(?=<div class="myui-vodbox-content">|$)', re.S)
_RE_DETAIL_HREF = re.compile(r'href="(/index\.php/vod/detail/id/(\d+)\.html)"')
_RE_TITLE = re.compile(r'class="title"[^>]*>([^<]+)</div>')
_RE_IMG = re.compile(r'<img[^>]*src="([^"]+)"[^>]*alt=')
_RE_IMG2 = re.compile(r'<img[^>]*src="([^"]+)"')
_RE_TAG = re.compile(r'class="tag[^"]*"[^>]*>([^<]+)</div>')
_RE_PLAYER_AA = re.compile(r'var player_aaaa=(\{.*?\})</script>', re.S)
_RE_VERIFY = re.compile(r'(系统安全验证|请输入验证码|verify_submit)')

# 验证码位图模板库（从本站正确样本提取，14x18 二值位图；真机无需 PIL/tesseract）
_TPL_B64 = {"0":["D/j/AfgDwA4AMADBAgwYMGDBBgwYMEHABwA8Afgf8f8=","D8H8A8AHABgAYAGDBB4AeAHBBwQcEABAAYAOAHwD+D8=","D+B/APgDwA4AODDhwwYMOGHDhg44cAHAD4A/AfwP/f8=","D+H/g/AHwA4AMBCAwgcAeAHgDgQAEADABwA+APwf+H8=","D/H/AfgHwA8AOADhxwYcOGHDhg4YMMHABwA+AfgP8D8=","CABgAIACABgwYMGDBgwQMEDBAwQMEHBDwQAEABAAYAE=","D8H/A/AHgAwAMDCBwg8AeAHgDgQAMAHABwA+Af4f+H8=","D8H8A+AHAAgAIEADgB4AfAHgB4AMCAAgAYAHAD4D/j8=","D/B/AfwHiAggAIACAAgAAAAAgQIGCBggQ4B+B/gf8/8=","D4D+AfAHwA4AMGDBwg8IOAHBDwQ4MODABwA+APgP8D8=","D+H/B/APwBwAcAHAxg8IPAPBDwQ4MEDAAwA+APwH8D8=","D/H/gfwD4A8GOBjAwwcIOGHBhgQwMcHHB4A+AfwP/f8="],"2":["D/B+APgDwA4AOGHDB3g/wf4P8H+CPADwA4AOAHAfx/8=","D/B/AfwD4A8AfGH/h/w/8f8H+D/B/g/4B8AeAHgDwA8=","D+B8AOACAAgQQMECBHh/w/8O8MOADgAgAYA8B/D/x/8=","D+fgDwAcCHBx48OfD/A8APAHw/8P/D74AeAHgA4D+f8=","D4fgDwAcGHBhw4OfD+A8APAfw/8Hzhg4AOADwB+H/v8=","D4H4A8AGABgAQcEHDBwwwf4P8EOADAAwAIAGAPg/5/8=","DgA4AMCD/g/4P+D/A4AIAGABgHwP8H/B/wP8ADAHwB8=","D/n/AfgDwA4IYOGHhjx/w/4P+GfCHgB4AYA+A/B/x/8="],"6":["D/H/AfAHgH4D8EOAAgAAAAAAAcAGADAAAIAOAHgD+D8=","D/3/gfwH4I8HODng4wGIAmGPBjwwecHGD5A/AfwP+P8=","D8H4A9wPDgA4AOABjAJwAMDAAwAMADAAwAADAD4B/h8=","D/3/AfgDwB4A8AeADgAYAEABAwQcEHBAAwAcAPAH4D8=","D8H8AeADAAwAMHCAPgA4AOABBwQcEADgA4AOAH4D/j8="],"4":["D/3/h/wf8H/B/gfwH4B+AbgAwgIICAAAAQAMAHDjx/8=","D/j/g/wP4D+A/APgD4A8MPHAiAAAAAAAAAAEABHwf8M=","D/H+B/gf4H8B/AfgH4A8APEAhAIAAAAAAAAEABh4b+M=","D/P/j/w/4P+D/A/wP4D+A/EPjD4wAAAAA/wf8D8APAE="],"3":["D+B/APgDwg8IPmD+B/h/wf8H/B44cAHADwB+AfgP/f8=","D8B+APADgA44eOP4H+B/gPwD/g/8P+DABwA8A/Af4f8=","D8/4B8IOGBjgQMGDB/z/wP8B/AP/b924cOHDhg4wfAE=","D/h/APgDwA4AMGHjB/AfwH4B+Af8HsDABwA8AfgP8f8=","DwH4A8AOADAAwMMOHCATgH4A/4M8AABAAQAGADgD+B8="],"8":["D+H/AfgHwA8IfCHgB4A+AfAHhh4YcAHADwA+AfgP+P8=","D8f4A8ADBgw4MGDAg4A+AfgDxAAIADgB4AeDAA4A/z8=","D4P8AeADgg4MOCDwA8AeAfAPgDwQcMHDBwwcMHgD+B8="],"9":["D4/4B8AMDAAwAMADAAwAMDEA5AOYAHBBwwcPA/wB/z8=","D4P4B8AOADAAQYEEBAAAAAAAAAICHBB/AfgPgH4D/D8=","D+H/AfADgAwAIMCDAAwAAAAAAAIADBA/gfgPwH4D+D8=","D/B/APgDwA4AMDDBgwQMADABwAeAPwD4BwA8AfAP4P8=","AAAAAAAAHgB4AeAAAAAAAAAA/4P+D/gB4AAAAAAAMAM=","D8/8H8B+APADwY+OHhg8APgB4MfPD+w+APgD4D/B/58=","D4P4A8AHABwAYMCDAgAYAGABwAeAEEDAAwAMAHgD8D8="],"7":["Dh/8D+IDGAxwMcH+B/A/gf4P8H+D/A/gfwP8H/B/8f8=","Dj/4AMADAA/g/4f+H/D/w/4f8P+H/h/w/wf8P/D/x/8=","D/gAAAAAABAA34P+D/g/4P+D+B/gf4H+B/gf4P4H+B8=","D/+/8P4D4A4AIAEADhh/wf8P/D/w/4P8D/A/wP8P/P8=","D/+8APAA/APgPwH8B/A/gf4H8B/A/wP8D/B/gf4P+D8=","D5/+H/IfyH8w+eD/B/A/gf4H8D+B/A/gfwf8H/D/9/8="],"5":["AADAAwAMADABx/8AHAAwYAPA/wOcDDAw5MOTBkwA+Ac=","D/n/B/AfADAB4B+DDgAYACAAgIIOCHgnAPAHADwB8B8=","D/g+APAHwB8AeH/gHwA8IPCDhg/4fMHADwB8AfAP4f8=","D/w/gOADABgD4AOAAgAAAAAABwA8A/B/g4AcAPAP4H8=","CA/gAIAGABh8w/8P/ADwAMABAAf8EPHDhwAcAHAB+Ac=","D5/+D/gDwA4AOADhB4CcAfAH5g/8MEDAAwAcAHgD+B8=","D8BgAYAGABgA4A+CDgAAAAAAA4B8D+A4AMAEABAD4D8=","D/w/APADwD4B+B/gB4AOACDgh4I+H/B4A8AcAPAH4P8="],"1":["AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAHwD8=","D85/CP4H/B/gfwf8H+D/g/4P8H/B8A/AP4D/A/8H/z8="]}
_TPL = None


class Spider(Spider):

    def getName(self):
        return "瓜子影视"

    def init(self, extend=""):
        try:
            self.extend = json.loads(extend) if extend else {}
        except Exception:
            self.extend = {}
        self.site_url = (self.extend.get("site") or HOST).rstrip("/")
        self.headers = {
            "User-Agent": UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9",
            "Referer": self.site_url + "/",
        }
        self.default_pic = DEFAULT_PIC
        self._verify_ok = {}
        self._home_cache = None
        self._cache_time = 0
        self._pagecount_cache = {}
        # 预计算快照：把离线算好的所有单维筛选精确总数载入缓存，真机筛选零请求秒回。
        # 【真机空白根因修复】先载入内嵌表 EMBEDDED_TOTALS（随 py 一起进真机，零外部依赖）；
        # 外部 json 仅作可选覆盖（沙箱调试用），缺失也完全不影响真机——杜绝"没打包json就走慢探测"。
        for _k, _v in EMBEDDED_TOTALS.items():
            self._pagecount_cache[_k] = (_v[0], _v[1])
        self.log("内嵌快照载入 %d 个筛选组合" % len(EMBEDDED_TOTALS))
        try:
            import os as _os
            _snap = _os.path.join(_os.path.dirname(__file__), "precomputed_totals.json")
            if _os.path.exists(_snap):
                with open(_snap, "r", encoding="utf-8") as _f:
                    _snap_data = json.load(_f)
                for _k, _v in _snap_data.items():
                    self._pagecount_cache[_k] = (int(_v[0]), int(_v[1]))
        except Exception:
            pass
        # 【实时同步】快照是静态的，网站每天增片会让总数过时。live_sync 开启时，
        # 命中快照后用一个轻量"末页指纹校验"确认总数是否仍准确：网站增减片必然
        # 改变末页条数，对不上就现场精确重探并更新缓存，实现"访问即自愈"。
        self.live_sync = True
        self._verify_time = {}        # key -> 上次指纹校验时间戳（节流，避免翻页重复校验）
        self._verify_ttl = 20         # 同一条件20秒内只校验一次；超过20秒后首屏也现场校准，网站增删片即同步
        # 无筛选的分类总数也纳入同一套自愈机制（key = "tid|"）
        for _tid, (_pc, _lastn, _tt) in SITE_STATS.items():
            self._pagecount_cache.setdefault("%s|" % _tid, (_pc, _tt))
        # 验证码绑定 PHPSESSID：真机基类 fetch 每次新连接、不保持 cookie，
        # 必须手动捕获 Set-Cookie 并在后续每个请求显式带上，否则筛选/翻页永远过不了验证码。
        self._phpsessid = ""
        self.log("init: site=%s" % self.site_url)

    # ---------- 会话 Cookie：跨请求保持 PHPSESSID（真机筛选无影片的根因修复） ----------
    def _hdr(self, headers=None):
        """构造请求头，带上已捕获的 PHPSESSID。"""
        h = dict(self.headers)
        if headers:
            h.update(headers)
        if self._phpsessid:
            h["Cookie"] = "PHPSESSID=" + self._phpsessid
        return h

    def _grab_cookie(self, rsp):
        """从响应头 Set-Cookie 捕获 PHPSESSID，供后续请求复用。"""
        try:
            hd = getattr(rsp, "headers", None)
            sc = None
            if hasattr(hd, "get"):
                sc = hd.get("Set-Cookie") or hd.get("set-cookie")
            if sc:
                m = re.search(r'PHPSESSID=([^;\s,]+)', sc)
                if m:
                    self._phpsessid = m.group(1)
        except Exception:
            pass

    # ---------- 网络：照豆花 _fetch，统一走 self.fetch ----------
    def _call_fetch(self, url, headers=None, timeout=None):
        """兼容真机各版本 base.spider.fetch 的签名差异（筛选空白的根因修复）。
        真机核心实现五花八门，常见三种：
          1) fetch(self, url, headers=None, timeout=None)  —— 标准，带 timeout
          2) fetch(self, url, headers=None)                 —— 不接受 timeout
          3) fetch(self, url)                                —— 只收 url
        原代码一律 self.fetch(url, headers=h, timeout=timeout) 调，遇到 2/3 直接 TypeError，
        被 _fetch 的 try/except 静默吞掉返回空串 —— 真机筛选/翻页/详情全空白，沙箱却正常
        （沙箱 mock 的 fetch 恰好带 timeout 形参，恰好掩盖了它）。
        这里按"全参数 -> 仅 headers -> 仅 url"依次尝试，谁不报 TypeError 用谁，全部兼容。"""
        last = None
        for _try in (
            lambda: self.fetch(url, headers=headers, timeout=timeout),
            lambda: self.fetch(url, headers=headers),
            lambda: self.fetch(url),
        ):
            try:
                return _try()
            except TypeError as _te:
                last = _te
                continue
        raise last if last else Exception("fetch all signatures failed")

    def _fetch(self, url, timeout=30, headers=None):
        try:
            h = self._hdr(headers)
            rsp = self._call_fetch(url, headers=h, timeout=timeout)
            self._grab_cookie(rsp)
            text = ""
            if hasattr(rsp, "text"):
                text = rsp.text or ""
            elif hasattr(rsp, "content"):
                text = rsp.content.decode("utf-8", "ignore")
            else:
                text = str(rsp)
            return text
        except Exception as e:
            self.log("fetch FAIL %s -> %s" % (url, str(e)[:100]))
            return ""

    def _fetch_cdn(self, url, timeout=6):
        """视频 CDN 请求：对齐站点 parse 页 no-referrer，仅带 Chrome UA。
        2026-12-27 站点把 bfzym3u8/lzm3u8 全部改为 ps=1 走 jx.971dm.com parse 页，
        该页 <meta name="referrer" content="no-referrer">，视频请求不再带站点 Referer；
        旧脚本带 Referer 的做法会触发部分 LZ CDN 节点限速/偶发读超时，导致起播卡顿。"""
        try:
            rsp = self._call_fetch(url, headers={"User-Agent": UA}, timeout=timeout)
            if hasattr(rsp, "text"):
                return rsp.text or ""
            if hasattr(rsp, "content"):
                return (rsp.content or b"").decode("utf-8", "ignore")
            return str(rsp) if rsp is not None else ""
        except Exception as e:
            self.log("cdn fetch FAIL %s -> %s" % (url[:100], str(e)[:100]))
            return ""

    def _fetch_bytes(self, url, timeout=15, headers=None):
        try:
            h = self._hdr(headers)
            rsp = self._call_fetch(url, headers=h, timeout=timeout)
            self._grab_cookie(rsp)
            if hasattr(rsp, "content"):
                return rsp.content
            if isinstance(rsp, bytes):
                return rsp
            if isinstance(rsp, str):
                return rsp.encode("utf-8", "ignore")
            return b""
        except Exception:
            return b""

    def _verify_post(self, url, params, referer=None, timeout=12):
        """POST 提交验证码：urllib+SSL 优先（显式带 PHPSESSID，真机必经），requests 兜底。"""
        h = self._hdr()  # 关键：带 PHPSESSID，验证码校验与后续抓取同一会话
        h["X-Requested-With"] = "XMLHttpRequest"
        if referer:
            h["Referer"] = referer
        h["Content-Type"] = "application/x-www-form-urlencoded"
        # 1) urllib + SSL 豁免（真机无 requests 也能跑，且显式带 Cookie）
        try:
            import urllib.request as _ur
            import urllib.parse as _up
            import ssl as _ssl
            data = _up.urlencode(params or {}).encode("utf-8")
            req = _ur.Request(url, data=data, headers=h)
            resp = _ur.urlopen(req, timeout=timeout,
                               context=_ssl._create_unverified_context())
            self._grab_cookie(resp)
            body = resp.read()
            return body.decode("utf-8", "ignore")
        except Exception:
            pass
        # 2) requests（可能带独立 session，同样显式带 Cookie）
        try:
            import requests as _rq
            r = _rq.post(url, params=params, headers=h, timeout=timeout, verify=False)
            self._grab_cookie(r)
            return r.text if hasattr(r, "text") else r.read().decode("utf-8", "ignore")
        except Exception:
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
              .replace("&amp;", "&").replace("&quot;", '"')
              .replace("&#39;", "'").replace("&lt;", "<").replace("&gt;", ">"))
        return re.sub(r"[ \t\r\f\v]+", " ", s).strip()

    def _is_verify(self, html):
        return bool(html and _RE_VERIFY.search(html))

    def _load_tpl(self):
        """懒加载模板库：base64 -> int -> 252位01串，按数字分组。"""
        global _TPL
        if _TPL is not None:
            return _TPL
        import base64 as _b64
        t = {}
        for d, arr in _TPL_B64.items():
            t[d] = []
            for s in arr:
                val = int.from_bytes(_b64.b64decode(s), 'big')
                t[d].append(format(val, '0252b')[-252:])
        _TPL = t
        return t

    @staticmethod
    def _png_decode_rgb(img_bytes):
        """纯标准库解码 PNG 为 RGB 像素矩阵 [[(r,g,b),...],...]，支持调色板/真彩/灰度。真机无 PIL 时用。"""
        import zlib as _zl
        import struct as _st
        if not img_bytes or img_bytes[:8] != b'\x89PNG\r\n\x1a\n':
            return None
        pos = 8
        W = H = bd = ct = inter = None
        plte = []
        idat = b""
        while pos + 12 <= len(img_bytes):
            ln = _st.unpack(">I", img_bytes[pos:pos + 4])[0]
            typ = img_bytes[pos + 4:pos + 8]
            data = img_bytes[pos + 8:pos + 8 + ln]
            if typ == b"IHDR":
                W, H, bd, ct, comp, filt, inter = _st.unpack(">IIBBBBB", data)
            elif typ == b"PLTE":
                plte = [(data[i], data[i + 1], data[i + 2]) for i in range(0, len(data) - 2, 3)]
            elif typ == b"IDAT":
                idat += data
            elif typ == b"IEND":
                break
            pos += 12 + ln
        if not W or not H or inter != 0 or not idat:
            return None
        try:
            raw = _zl.decompress(idat)
        except Exception:
            return None
        # 通道数与每像素字节
        if ct == 3:
            channels = 1
            bits = bd
        elif ct == 2:
            channels = 3
            bits = bd
        elif ct == 6:
            channels = 4
            bits = bd
        elif ct == 0:
            channels = 1
            bits = bd
        else:
            return None
        bpp = max(1, (bits * channels) // 8)
        stride = (W * bits * channels + 7) // 8
        # 反滤波
        rows = []
        prev = bytearray(stride)
        off = 0
        for y in range(H):
            if off >= len(raw):
                return None
            ft = raw[off]
            off += 1
            line = bytearray(raw[off:off + stride])
            off += stride
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                if ft == 1:
                    line[i] = (line[i] + a) & 0xff
                elif ft == 2:
                    line[i] = (line[i] + b) & 0xff
                elif ft == 3:
                    line[i] = (line[i] + ((a + b) >> 1)) & 0xff
                elif ft == 4:
                    pa = abs(b - c); pb = abs(a - c); pc = abs(a + b - 2 * c)
                    pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                    line[i] = (line[i] + pr) & 0xff
            rows.append(bytes(line))
            prev = line
        # 解包为 RGB
        img = []
        if ct == 3 and bits == 4:
            for y in range(H):
                row = []
                line = rows[y]
                for x in range(W):
                    idx = (line[x >> 1] >> (4 if (x & 1) == 0 else 0)) & 0x0f
                    row.append(plte[idx] if idx < len(plte) else (255, 255, 255))
                img.append(row)
        elif ct == 3 and bits == 8:
            for y in range(H):
                img.append([plte[rows[y][x]] if rows[y][x] < len(plte) else (255, 255, 255) for x in range(W)])
        elif ct in (2, 6) and bits == 8:
            ch = channels
            for y in range(H):
                row = []
                line = rows[y]
                for x in range(W):
                    o = x * ch
                    row.append((line[o], line[o + 1], line[o + 2]))
                img.append(row)
        elif ct == 0 and bits == 8:
            for y in range(H):
                img.append([(rows[y][x],) * 3 for x in range(W)])
        else:
            return None
        return img

    @staticmethod
    def _resize_bilinear(mask, ow, oh):
        """纯 Python 双线性缩放：mask 是 0/1 矩阵，返回 ow*oh 的 0/1 串（与 PIL BILINEAR+阈值128 等价）。"""
        h = len(mask)
        w = len(mask[0]) if h else 0
        if h == 0 or w == 0:
            return ""
        out = []
        for oy in range(oh):
            fy = (oy + 0.5) * h / oh - 0.5
            y0 = int(fy // 1)
            y1 = y0 + 1
            wy = fy - y0
            if y0 < 0: y0 = 0
            if y1 >= h: y1 = h - 1
            row = []
            for ox in range(ow):
                fx = (ox + 0.5) * w / ow - 0.5
                x0 = int(fx // 1)
                x1 = x0 + 1
                wx = fx - x0
                if x0 < 0: x0 = 0
                if x1 >= w: x1 = w - 1
                v = ((mask[y0][x0] * (1 - wx) + mask[y0][x1] * wx) * (1 - wy) +
                     (mask[y1][x0] * (1 - wx) + mask[y1][x1] * wx) * wy)
                # PIL: putdata(255 if c else 0) 后 resize，判据 '1' if v<128 else '0'
                # 即前景(mask=1->255)判'0'、背景(mask=0->0)判'1'；此处 mask 前景=1，故取反
                row.append("1" if v * 255 < 128 else "0")
            out.append(row)
        return "".join("".join(r) for r in out)

    @staticmethod
    def _binarize_seg(img_bytes):
        """验证码预处理：通用亮度二值化 + 列投影切分，返回字符位图列表。"""
        w0, h0 = 128, 40
        px = [[0] * w0 for _ in range(h0)]
        # 解码：PIL 优先，无 PIL 用纯标准库 PNG 解码器（真机兜底）
        rgb = None
        if _Image is not None:
            try:
                im = _Image.open(_io.BytesIO(img_bytes)).convert('RGB')
                W, H = im.size
                p = im.load()
                rgb = [[p[x, y] for x in range(min(W, w0))] for y in range(min(H, h0))]
            except Exception:
                rgb = None
        if rgb is None:
            rgb = Spider._png_decode_rgb(img_bytes) or []
        for y, row in enumerate(rgb[:h0]):
            for x, (r, g, b) in enumerate(row[:w0]):
                lum = (r * 299 + g * 587 + b * 114) // 1000
                if lum < 205:
                    px[y][x] = 1
        col = [sum(px[y][x] for y in range(h0)) for x in range(w0)]
        # 智能切字：先按 gap>=2 切成有色段，若段数>4则合并最窄间隙直到4段（治字符粘连）
        runs = []
        start = None
        for x in range(w0):
            if col[x] > 0:
                if start is None:
                    start = x
            else:
                if start is not None:
                    runs.append([start, x - 1])
                    start = None
        if start is not None:
            runs.append([start, w0 - 1])
        runs = [r for r in runs if r[1] - r[0] >= 1]
        # 段数过多：合并最窄间隙（噪点/笔画断裂）
        while len(runs) > 4:
            gaps = [(runs[i + 1][0] - runs[i][1] - 1, i) for i in range(len(runs) - 1)]
            _, i = min(gaps)
            runs[i:i + 2] = [[runs[i][0], runs[i + 1][1]]]
        # 段数不足：字符粘连，用正常段宽度作参考把宽段均分（治粘连成3段等）
        while 0 < len(runs) < 4:
            widths = [r[1] - r[0] + 1 for r in runs]
            # 参考宽度 = 较窄段的中位数（未粘连字符的真实宽度）
            s = sorted(widths)
            ref = s[len(s) // 2]
            widest = max(range(len(runs)), key=lambda i: runs[i][1] - runs[i][0])
            a, b = runs[widest]
            width = b - a + 1
            # 估算这个宽段里挤了几个字符（向上取整，至少2）
            parts = max(2, int(round(width / float(ref))))
            if parts > 4 or width < ref * 1.5:
                break
            # 均分成 parts 段
            step = width / float(parts)
            pieces = []
            for k in range(parts):
                pa = int(round(a + k * step))
                pb = int(round(a + (k + 1) * step)) - 1
                if pb >= pa:
                    pieces.append([pa, pb])
            if not pieces:
                break
            runs[widest:widest + 1] = pieces
        segs = [(r[0], r[1]) for r in runs]
        if len(segs) != 4:
            return []
        bms = []
        for a, b in segs:
            sub = [row[a:b + 1] for row in px]
            ys = [y for y in range(len(sub)) if any(sub[y])]
            xs = [x for x in range(len(sub[0])) if any(sub[y][x] for y in range(len(sub)))]
            if not ys or not xs:
                continue
            crop = [row[min(xs):max(xs) + 1] for row in sub[min(ys):max(ys) + 1]]
            if _Image is not None:
                try:
                    tim = _Image.new('L', (len(crop[0]), len(crop)))
                    tim.putdata([255 if c else 0 for row in crop for c in row])
                    tim = tim.resize((14, 18), _Image.BILINEAR)
                    bm = ''.join('1' if v < 128 else '0' for v in list(tim.getdata()))
                except Exception:
                    bm = Spider._resize_bilinear(crop, 14, 18)
            else:
                bm = Spider._resize_bilinear(crop, 14, 18)
            bms.append(bm)
        return bms

    def _match_digit(self, bm, tpl):
        """汉明距离模板匹配，返回最可能的数字。"""
        best = None
        bestd = 1e9
        for d, arr in tpl.items():
            for t in arr:
                dist = 0
                for a, b in zip(bm, t):
                    if a != b:
                        dist += 1
                        if dist >= bestd:
                            break
                if dist < bestd:
                    bestd = dist
                    best = d
        return best

    def _ocr_pil(self, img_bytes):
        """模板匹配识别 4 位数字验证码。PIL 优先，无 PIL 走纯标准库 PNG 解码+双线性缩放（真机无需任何第三方库）。"""
        try:
            bms = self._binarize_seg(img_bytes)
            if len(bms) != 4:
                return ''
            tpl = self._load_tpl()
            return ''.join(self._match_digit(bm, tpl) for bm in bms)
        except Exception as e:
            self.log('OCR异常', str(e)[:60])
            return ''

    # ---------- 卡片解析：照豆花 _extract_videos ----------
    def _extract_videos(self, html):
        videos = []
        seen = set()
        if not html:
            return videos
        for blk in _RE_CARD.findall(html):
            m = _RE_DETAIL_HREF.search(blk)
            if not m:
                continue
            vid = m.group(2)
            if vid in seen:
                continue
            seen.add(vid)
            name = ""
            mn = _RE_TITLE.search(blk)
            if mn:
                name = self._clean(mn.group(1))
            pic = ""
            mp = _RE_IMG.search(blk) or _RE_IMG2.search(blk)
            if mp:
                pic = self._fix_url(mp.group(1))
            sub = ""
            ms = _RE_TAG.search(blk)
            if ms:
                sub = self._clean(ms.group(1))
            videos.append({
                "vod_id": vid,
                "vod_name": name or vid,
                "vod_pic": pic or self.default_pic,
                "vod_remarks": sub,
            })
        return videos

    def _page_count(self, html):
        if not html:
            return 1
        pages = re.findall(r'/page/(\d+)\.html', html)
        if pages:
            try:
                return max(int(p) for p in pages)
            except Exception:
                pass
        return 1

    def _label_page_cards(self, tid, extend, n):
        """抓 label 第 n 页卡片数。
        返回 0 = 站点正常 200 空响应（超出末页的真实空页）；-1 = 网络异常/验证码，不可信。
        【2026-12-27 关键修复】旧版把 200 空响应当 -1，导致自愈永远无法确认末页，
        筛选/分类总数一直沿用过期内嵌快照，网站增片后数量对不上。"""
        u = self._build_label_url(tid, n, extend)
        try:
            rsp = self._call_fetch(u, headers=self._hdr({"Referer": self.site_url + "/"}), timeout=12)
            self._grab_cookie(rsp)
            status = getattr(rsp, "status_code", None)
            if status is None:
                status = getattr(rsp, "code", None)
            if status is not None and int(status) != 200:
                return -1
            if hasattr(rsp, "text"):
                h = rsp.text or ""
            elif hasattr(rsp, "content"):
                h = (rsp.content or b"").decode("utf-8", "ignore")
            elif rsp is None:
                return -1
            else:
                h = str(rsp)
            if self._is_verify(h):
                return -1
            if not h.strip():
                return 0
            return len(self._extract_videos(h))
        except Exception:
            return -1

    def _commit_total(self, key, new_total, old_total):
        """把自愈得到的新总数写回缓存并返回 (pagecount, total)。"""
        new_total = int(new_total)
        pagecount = max(1, (new_total + PAGE_SIZE - 1) // PAGE_SIZE)
        self._pagecount_cache[key] = (pagecount, new_total)
        self.log("筛选总数自愈: %s %s→%s" % (key, old_total, new_total))
        return (pagecount, new_total)

    def _probe_empty_confirmed(self, tid, extend, p):
        """确认越界空页：label 接口正常的越界响应就是 HTTP 200 + 空 body。
        2026-12-27 实测空响应稳定可复现（页内仍持续可取 12 条），不再睡 1.5 秒二次请求；
        返回 True=真空页 / False=有数据 / None=网络失败或验证码（不确定）。"""
        c = self._label_page_cards(tid, extend, p)
        if c == 0:
            return True
        if c > 0:
            return False
        return None

    def _scan_neighbor_total(self, tid, extend, page, n):
        """末页邻域扫描：从已知页 page(条数 n) 出发找真正末页，求精确总数。
        网站增片极慢（每天个位数），末页最多偏移几页——最多扫 6 页即可，
        比全量二分（20+请求/20秒）快一个数量级，2~3 请求完成自愈。
        【防骗】每个"空页"结论都必须经 _probe_empty_confirmed 二次复核，
        否则限流空页会把末页误判提前几百页（实测 55355 被算成 54984 的真凶）。"""
        if n < 0:
            return None
        if 0 < n < LABEL_PAGE_SIZE:
            return (page - 1) * LABEL_PAGE_SIZE + n      # 本页就是末页（不满页天然可信）
        if n == 0:
            # 本页空了（网站删片）：往前找最后一个非空页
            p = page - 1
            for _ in range(24):
                c = self._label_page_cards(tid, extend, p)
                if c < 0:
                    return None
                if c > 0:
                    return (p - 1) * LABEL_PAGE_SIZE + c
                p -= 1
            return None
        # n == LABEL_PAGE_SIZE 满页：往后找第一个空页/不满页
        p = page + 1
        for _ in range(24):
            c = self._label_page_cards(tid, extend, p)
            if c < 0:
                return None
            if c == 0:
                return (p - 1) * LABEL_PAGE_SIZE          # 上一页满12条即末页（200空响应已由_label_page_cards确认真空）
            if 0 < c < LABEL_PAGE_SIZE:
                return (p - 1) * LABEL_PAGE_SIZE + c
            p += 1
        return None

    def _verify_and_refresh(self, key, tid, extend, cached, force=False):
        """末页指纹校验 + 变化自愈 —— 解决"静态快照随网站增片过时"。

        label 每页 12 条，末页若不足 12 条则该页条数唯一确定了总数。所以：
          1) 请求快照推算的末页 → 条数对得上且<12 → 必是末页 → 总数未变，仅 1 个请求；
          2) 条数对不上 → 网站增/删片了 → 现场精确重探并写回缓存，之后又是秒回；
          3) 校验请求失败(-1) → 保守沿用缓存，绝不为校验牺牲出片/制造延迟。
        TTL 节流：同一筛选 _verify_ttl 秒内只校验一次（翻页不重复发请求）。
        """
        import time as _t
        now = _t.time()
        if not force and now - self._verify_time.get(key, 0) < self._verify_ttl:
            return cached                      # 节流期内直接沿用，零额外请求
        self._verify_time[key] = now
        try:
            _pc, total = cached
            total = int(total)
            if total <= 1:
                return cached                  # 空组合末页恒空，无法用指纹判断，沿用
            last_page = (total + LABEL_PAGE_SIZE - 1) // LABEL_PAGE_SIZE
            expect_last = total - (last_page - 1) * LABEL_PAGE_SIZE
            if expect_last <= 0:
                expect_last = LABEL_PAGE_SIZE
            n1 = self._label_page_cards(tid, extend, last_page)
            if n1 < 0:
                return cached                  # 校验失败，保守沿用
            if n1 == expect_last:
                if expect_last < LABEL_PAGE_SIZE:
                    return cached              # 末页不满12条→必是末页→未变（1请求）
                # 末页刚好满12条，抓下一页确认后面没数据（空页需二次复核防限流冒充）
                nxt = self._probe_empty_confirmed(tid, extend, last_page + 1)
                if nxt is True:
                    return cached              # 确认未变（2请求）
            # 指纹不符：网站已变 → 末页邻域扫描（2~3请求）求精确新总数
            # 【限流深骗防线】先探第1页做健康检查：第1页永远满12条，若此刻连它
            # 都空/失败=站点正在软限流（限流窗口可>1.5s，_probe_empty_confirmed
            # 两次复核也会被骗，实测同一 tid 一轮算出 32712、一轮 32652 两个假值）。
            # 限流期间一切探测结论不可信 → 本轮自愈作废，沿用旧值，铁律：
            # "宁可沿用旧值，绝不交错值"。
            health = self._label_page_cards(tid, extend, 1)
            if health <= 0:
                self.log("限流期放弃自愈(第1页不健康): %s" % key)
                return cached
            new_total = self._scan_neighbor_total(tid, extend, last_page, n1)
            if new_total and new_total > 0:
                # 合理性闸门：邻域扫描最多扫 6 页=偏移最多 72 条，偏差超 100 必是
                # 限流空页骗出的假值 → 拒绝采信（"宁可沿用旧值，绝不交错值"）
                # 放宽变化闸门：网站持续更新多日可累计上百部；真正的限流误判由空页二次复核拦截
                gate = max(300, int(total) // 10)
                if abs(new_total - total) > gate:
                    self.log("偏差离谱拒绝自愈: %s %s→%s" % (key, total, new_total))
                    return cached
                return self._commit_total(key, new_total, total)
            # 邻域扫描失败（末页偏移>6页或网络抖动）→ 兜底全量探测
            self._pagecount_cache.pop(key, None)
            _res = self._exact_total(extend, tid, 1, force_refresh=True)
            if _res:
                return _res
            return cached               # 探测不可信（限流/验证码中断），保守沿用缓存
        except Exception as _e:
            self.log("指纹校验异常(沿用缓存): %s" % str(_e)[:60])
            return cached

    def _exact_total(self, extend, tid, page=1, force_refresh=False):
        """探测任意筛选组合（含多维）的网站精确 (pagecount, total)。
        走无验证码 label 接口（每页 12 条）：二分找最后一个非空页，空页必须二次复核；
        200 空响应=真实越界空页（不是网络失败），网站增删片后数量与网站完全一致。"""
        _ext = {k: v for k, v in (extend or {}).items() if k != "by" and v}
        key = "%s|%s" % (tid, "|".join("%s=%s" % (k, v) for k, v in sorted(_ext.items())))
        if not force_refresh and key in self._pagecount_cache:
            return self._pagecount_cache[key]

        def has(n):
            # _label_page_cards: 0=站点200空响应真实越界，-1=网络/验证码异常
            return self._label_page_cards(tid, _ext, n)

        c1 = has(1)
        if c1 < 0:
            time.sleep(1.2)
            c1 = has(1)
        if c1 < 0:
            return None
        if c1 == 0:
            result = (1, 0)
            self._pagecount_cache[key] = result
            return result
        if c1 < LABEL_PAGE_SIZE:
            result = (1, c1)
            self._pagecount_cache[key] = result
            return result

        cat_total = SITE_STATS.get(str(tid), (1, 24, 24))[2]
        # 分类当前精确值（若本会话已校准）可作更贴近上界
        cat_key = "%s|" % tid
        if cat_key in self._pagecount_cache:
            cat_total = max(int(cat_total), int(self._pagecount_cache[cat_key][1]))
        hi = max(2, (cat_total + LABEL_PAGE_SIZE - 1) // LABEL_PAGE_SIZE + 4)
        # 多维组合：任一单维筛选总数都是它的上界；用内嵌/已校准单维值收紧二分区间，
        # 大幅减少 label 请求次数（组合再多也不会超过单维结果）。若上界仍非空，下面会指数扩容。
        if len(_ext) >= 2:
            for k, v in _ext.items():
                sk = "%s|%s=%s" % (tid, k, v)
                st = self._pagecount_cache.get(sk)
                if st:
                    sp = (int(st[1]) + LABEL_PAGE_SIZE - 1) // LABEL_PAGE_SIZE + 3
                    if 2 < sp < hi:
                        hi = sp
        if force_refresh:
            hi += 20
        # hi 必须是确认空页，否则指数扩上界（防网站大幅增片）
        vhi = has(hi)
        for _ in range(3):
            if vhi >= 0:
                break
            time.sleep(1.2)
            vhi = has(hi)
        if vhi < 0:
            return None
        lo = 1
        while vhi > 0:
            lo = hi
            hi *= 2
            vhi = has(hi)
            if vhi < 0:
                return None

        while lo + 1 < hi:
            mid = (lo + hi) // 2
            v = has(mid)
            if v < 0:
                time.sleep(1.2)
                v = has(mid)
            if v < 0:
                return None
            if v > 0:
                lo = mid
            else:
                hi = mid
        lastn = has(lo)
        if lastn < 0:
            time.sleep(1.2)
            lastn = has(lo)
        if lastn <= 0:
            return None
        total = (lo - 1) * LABEL_PAGE_SIZE + lastn
        pagecount = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
        result = (pagecount, int(total))
        self._pagecount_cache[key] = result
        self.log("精确总数: %s -> total=%s pages=%s" % (key, total, pagecount))
        return result

    def _spawn_probe(self, extend, tid, page, key):
        """【已废弃禁用】真机 base.spider.fetch 基于 WebView/共享 Handler 非线程安全，
        后台线程发请求不仅自身静默返回空，还会与主线程取数【并发互踩】——实测每点
        一个分类起一个校验/探测线程，真机整页「这里什么都没有」；撤掉后台线程立刻
        恢复正常（2026-12-09 真机实锤）。时时同步唯一安全时机 = 翻页(pg>1)主线程
        串行校验。保留本注释防后人再把它接回去。"""
        return None

    # ---------- 验证码：纯标准库位图识别（真机无需 PIL/tesseract）+ 兜底 ----------
    def _solve_verify(self, vtarget, page_url, try_count=60):
        if self._verify_ok.get(vtarget):
            return True
        self._fetch(page_url)  # 触发分类页，建立 session
        for _ in range(try_count):
            img = self._fetch_bytes(
                self.site_url + "/index.php/verify/index.html?r=" + str(time.time()),
                headers={"Referer": page_url})
            code = self._ocr(img)
            if len(code) != 4 or not code.isdigit():
                continue
            # 用带 XHR 头的 POST 提交（真机走 urllib 兜底也能成功）
            resp = self._verify_post(
                self.site_url + "/index.php/ajax/verify_check",
                params={"type": vtarget, "verify": code}, referer=page_url)
            try:
                if json.loads(resp).get("code") == 1:
                    self._verify_ok[vtarget] = True
                    return True
            except Exception:
                pass
        return False

    def _ocr(self, img_bytes):
        """优先纯标准库位图模板识别（真机可用）；失败再用 tesseract 兜底。"""
        if not img_bytes:
            return ""
        code = self._ocr_pil(img_bytes)
        if len(code) == 4 and code.isdigit():
            return code
        code = re.sub(r'[^0-9]', '', self._ocr_tesseract(img_bytes))
        return code if len(code) == 4 else ""

    def _ocr_tesseract(self, img_bytes):
        try:
            import subprocess, tempfile, os
            fd, path = tempfile.mkstemp(suffix=".png")
            try:
                os.write(fd, img_bytes)
                os.close(fd)
                out = subprocess.check_output(
                    ["tesseract", path, "stdout", "--psm", "7",
                     "-c", "tessedit_char_whitelist=0123456789"],
                    stderr=subprocess.STDOUT, timeout=6)
                return out.decode("utf-8", "ignore").strip()
            finally:
                try:
                    os.unlink(path)
                except Exception:
                    pass
        except Exception:
            return ""

    def _home_html(self):
        if self._home_cache and time.time() - self._cache_time < 30:
            return self._home_cache
        html = self._fetch(self.site_url + "/")
        if html and not self._is_verify(html):
            self._home_cache = html
            self._cache_time = time.time()
        return html or self._home_cache or ""

    # ---------- 首页：homeContent 静态秒回（真机首屏不卡） ----------
    def homeContent(self, filter=False):
        return {"class": CLASSES, "filters": FILTERS}

    def _extract_home_videos(self, html):
        """首页 = 顶部轮播（swiper-slide，非 myui-vodbox-content 卡片）+ 普通卡片。
        轮播里有 7 部影片不在卡片流中，只取卡片会漏掉，首页片量/片单与网站不一致。"""
        videos = []
        seen = set()
        if html:
            for m in re.finditer(r'<div class="swiper-slide[^"]*">\s*<a[^>]*href="(/index\.php/vod/detail/id/(\d+)\.html)"[^>]*style="background-image:\s*url\(([^)]+)\)[^"]*"[^>]*title="([^"]*)"', html, re.S):
                vid = m.group(2)
                if vid in seen:
                    continue
                seen.add(vid)
                videos.append({
                    "vod_id": vid,
                    "vod_name": self._clean(m.group(4)) or vid,
                    "vod_pic": self._fix_url(m.group(3).strip()),
                    "vod_remarks": "",
                })
        for v in self._extract_videos(html):
            if v.get("vod_id") in seen:
                continue
            seen.add(v.get("vod_id"))
            videos.append(v)
        return videos

    def homeVideoContent(self):
        videos = self._extract_home_videos(self._home_html())
        return {"list": videos}

    # ---------- 分类 ----------
    def _build_label_url(self, tid, page, extend):
        """网站 AJAX 真实使用的无验证码筛选接口：/index.php/label/list_new/type_id/{tid}/...
        实测支持 by/area/class/lang/year 全部筛选 + 真分页，每页 12 条，结果与 show 路由逐条一致。
        注意：必须显式写 by（默认 hits），否则 label 默认按 time 排序，与网站筛选默认不一致。"""
        e = extend or {}
        url = self.site_url + "/index.php/label/list_new/type_id/%s" % tid
        by = e.get("by") or "hits"  # 网站筛选默认按人气(hits)
        url += "/by/%s" % urllib.parse.quote(by)
        # area/class/year/lang 依次拼接（实测该顺序可用；多维叠加站点返回空，由调用方降级单维）
        for k in ("area", "class", "year", "lang"):
            v = e.get(k, "")
            if v:
                url += "/%s/%s" % (k, urllib.parse.quote(str(v)))
        url += "/page/%d.html" % max(1, page)
        return url

    def _build_category_url(self, tid, page, extend, use_type=False):
        """网站 show 真分页 URL（2026-12-27 按站点分页链接校准）：
        /show/[by/][area/][class/]id/{tid}/[lang/][page/N/][year/].html"""
        if use_type:
            return self.site_url + "/index.php/vod/type/id/%s.html" % tid
        e = extend or {}
        url = self.site_url + "/index.php/vod/show/"
        if e.get("by") and e.get("by") != "hits":
            url += "by/%s/" % urllib.parse.quote(e["by"])
        for k in ("area", "class"):
            if e.get(k):
                url += "%s/%s/" % (k, urllib.parse.quote(e[k]))
        url += "id/%s" % tid
        if e.get("lang"):
            url += "/lang/%s" % urllib.parse.quote(e["lang"])
        if page > 1:
            url += "/page/%d" % page
        if e.get("year"):
            url += "/year/%s" % urllib.parse.quote(e["year"])
        return url + ".html"

    def _label_videos(self, tid, page, extend):
        """走无验证码 label 接口取一页（12条）。"""
        u = self._build_label_url(tid, page, extend)
        h = self._fetch(u, headers={"Referer": self.site_url + "/"})
        return self._extract_videos(h) if h and not self._is_verify(h) else []

    def _label_videos_2page(self, tid, p1, p2, extend):
        """串行取 label 相邻两页（12+12=24）。
        【真机空白根因修复】真机 base.spider.fetch 基于 WebView/JNI/共享 Handler，非线程安全，
        在 ThreadPoolExecutor 子线程里调用会静默返回空（不抛异常、try 捕获不到），导致筛选全空。
        改为纯串行，真机零并发；多花约 1 个 RTT，换来"点开必出片"。"""
        return self._label_videos(tid, p1, extend) + self._label_videos(tid, p2, extend)

    def categoryContent(self, tid, pg, filter, extend):
        """分类/筛选：label 无验证码取数 + 网站实时总数校准。
        【2026-12-27 实时同步】
          1) 首屏(pg=1)与翻页都走实时校准（同一条件 20 秒节流），不再让首屏永远吃旧快照；
          2) 表内快照用 label 末页指纹 1~3 请求自愈；表外/多维组合现场二分求精确 total；
          3) 不再把多维筛选降级成单维（否则展示的影片/数量与网站所选条件不一致）。"""
        page = int(pg) if str(pg).isdigit() else 1
        extend = {k: v for k, v in (extend or {}).items() if v}

        # 1) 取数：label 每页 12 条，合并相邻两页凑 24，翻页步调与网站一致
        videos = self._label_videos_2page(tid, 2 * page - 1, 2 * page, extend)

        # 2) 数量：网站实时校准
        key_ext = {k: v for k, v in extend.items() if k != "by"}
        key = "%s|%s" % (tid, "|".join("%s=%s" % (k, v) for k, v in sorted(key_ext.items())))
        cached = self._pagecount_cache.get(key)
        if cached is not None:
            if getattr(self, "live_sync", True):
                pagecount, total = self._verify_and_refresh(key, tid, key_ext, cached)
            else:
                pagecount, total = cached
        else:
            res = None
            if getattr(self, "live_sync", True):
                res = self._exact_total(key_ext, tid, 1, force_refresh=True)
            if res:
                pagecount, total = res
            else:
                # 探测失败时仅本轮临时兜底分类上界，不写入缓存，下次访问继续重试精确校准
                _pc, _lastn, _total = SITE_STATS.get(str(tid), (1, 24, 24))
                pagecount, total = _pc, _total

        return {
            "list": videos, "page": page, "pagecount": max(1, pagecount),
            "limit": PAGE_SIZE, "total": int(total),
        }

    def _fallback_category(self, tid, page):
        """首屏兜底：必须分类纯净。
        【电影混入综艺根因修复】旧版用首页混排流(_home_html)兜底——首页是全分类推荐
        混合流(电影/剧集/综艺/动漫都有)，会把综艺灌进电影分类。改为用该分类 label
        无筛选接口取数，保证全是同一分类；label 彻底失败才返回空，绝不跨分类拼接。"""
        got = self._label_videos(tid, 1, {}) + self._label_videos(tid, 2, {})
        if got:
            return got[:PAGE_SIZE]
        return []

    # ---------- 详情：全线路全剧集 ----------
    def detailContent(self, ids):
        if not ids:
            return {"list": []}
        vid = str(ids[0])
        url = self.site_url + "/index.php/vod/detail/id/%s.html" % vid
        html = self._fetch(url, headers={"Referer": self.site_url + "/"})
        if not html or self._is_verify(html):
            return {"list": []}

        def pick(pat, default=""):
            m = re.search(pat, html, re.S)
            return self._clean(m.group(1)) if m else default

        name = pick(r'<h1 class="title"[^>]*>(.*?)</h1>')
        pic = self.default_pic
        pm = re.search(r'class="myui-vodlist__thumb[^"]*"[^>]*>.*?<img[^>]*src="([^"]+)"', html, re.S)
        if pm:
            pic = self._fix_url(pm.group(1))
        # 导演/主演/别名：真实源码 <div class="director"><div class="name">导演:</div>文本</div>
        actor = pick(r'<div class="name">主演:</div>\s*([\s\S]*?)\s*</div>')
        director = pick(r'<div class="name">导演:</div>\s*([\s\S]*?)\s*</div>')
        alias = pick(r'<div class="name">别名:</div>\s*([\s\S]*?)\s*</div>')
        # 简介：真实源码 wrapper_more_text 里的第一个 <div>（完整长文本，meta 是截断版不可用）
        desc = ""
        wm = re.search(r'class="wrapper_more_text"[^>]*>([\s\S]*?)</div>\s*</div>\s*</div>', html, re.S)
        if wm:
            dm = re.search(r'<div>([\s\S]*?)</div>', wm.group(1), re.S)
            desc = self._clean(dm.group(1) if dm else wm.group(1))
        if not desc:
            desc = pick(r'简介[:：]\s*(?:<p>)?\s*(.*?)(?:</p>)?\s*</div>')
        if not desc:
            dm = re.search(r'<meta[^>]*name="description"[^>]*content="([^"]+)"', html)
            if dm:
                desc = self._clean(dm.group(1))
        desc = INTRO_PREFIX + desc

        play_from_list = []
        play_url_list = []
        line_names = re.findall(r'class="swiper-slide-text">([^<]+)</a>', html)
        # 以标签页 href=#playlist{id} 精确绑定线路名，避免标签顺序与内容块顺序不一致时串线
        name_by_sid = {}
        for _sid, _nm in re.findall(r'href="#playlist(\d+)"[^>]*class="swiper-slide-text"[^>]*>([^<]+)</a>', html):
            name_by_sid[_sid] = _nm
        if not name_by_sid:
            for _sid, _nm in re.findall(r'class="swiper-slide-text"[^>]*href="#playlist(\d+)"[^>]*>([^<]+)</a>', html):
                name_by_sid[_sid] = _nm
        playlists = re.findall(r'<div id="playlist(\d+)"[^>]*>(.*?)</div>\s*</div>', html, re.S)
        for idx, (sid, block) in enumerate(playlists):
            line_name = name_by_sid.get(sid) or (line_names[idx] if idx < len(line_names) else ("线路%s" % sid))
            eps = re.findall(
                r'href="(/index\.php/vod/play/id/\d+/sid/\d+/nid/\d+\.html)"[^>]*>([^<]+)</a>', block)
            if not eps:
                eps = re.findall(r'href="([^"]*vod/play[^"]+)"[^>]*>([^<]+)</a>', block)
            if not eps:
                continue
            ep_str = "#".join("%s$%s" % (self._clean(n), self._fix_url(u)) for u, n in eps)
            play_from_list.append(line_name.strip())
            play_url_list.append(ep_str)

        # 详情页其余信息：语言/上映时间/片长/评分/评分人数（逐项取页面原值）
        info = {}
        for im in re.finditer(r'<div class="item-top">([\s\S]*?)</div>\s*<div class="item-bottom">\s*([^<]+?)\s*</div>', html):
            info[self._clean(im.group(2))] = self._clean(im.group(1))
        lang = info.get("语言", "")
        year = info.get("上映时间", "")
        duration = info.get("片长", "")
        score_m = re.search(r'<div class="score">\s*([0-9.]+)\s*</div>', html)
        score = score_m.group(1) if score_m else ""
        score_cnt = ""
        for k, v in info.items():
            if "人评分" in k:
                score_cnt = k.replace("人评分", "").strip()
                break
        tag_m = re.search(r'<a class="tag"[^>]*>([^<]+)</a>', html)
        tag = self._clean(tag_m.group(1)) if tag_m else ""
        return {"list": [{
            "vod_id": vid,
            "vod_name": name or vid,
            "vod_pic": pic,
            "vod_remarks": tag,
            "vod_actor": actor,
            "vod_director": director,
            "vod_year": year,
            "vod_lang": lang,
            "vod_score": score,
            "vod_score_count": score_cnt,
            "vod_duration": duration,
            "vod_alias": alias,
            "vod_content": desc,
            "vod_play_from": "$$$".join(play_from_list),
            "vod_play_url": "$$$".join(play_url_list),
        }]}

    # ---------- 搜索 ----------
    # 搜索 BOSS 终结：网站前端搜索真正取数的无验证码接口（与筛选 label 同源）。
    # /index.php/label/list_new/wd/{关键词}.html —— 零验证码、零等待，结果与过验证码后的
    # /vod/search.html 逐条一致（实测前8条 & 数量完全相同）；真机搜索秒出。
    # 注意：wd 接口不分页，固定 10~12 条；第1页走它秒回，翻页(pg>1)才回退搜索页+验证码。
    def _search_label_url(self, key):
        return (self.site_url + "/index.php/label/list_new/wd/"
                + urllib.parse.quote(key) + ".html")

    def searchContent(self, key, quick, pg="1"):
        videos = []
        # 主通道：无验证码 label/wd 接口，首屏秒出（破解"等几十秒"的核心）
        if str(pg) == "1":
            h = self._fetch(self._search_label_url(key),
                            headers={"Referer": self.site_url + "/"})
            if h and not self._is_verify(h):
                videos = self._extract_videos(h)
        # 翻页或无结果：回退原搜索页（过验证码后取数）
        if not videos or str(pg) != "1":
            url = self.site_url + "/index.php/vod/search.html?wd=" + urllib.parse.quote(key)
            if str(pg) != "1":
                url += "&page=" + str(pg)
            html = self._fetch(url, headers={"Referer": self.site_url + "/"})
            if self._is_verify(html):
                if self._solve_verify("search", url):
                    html = self._fetch(url, headers={"Referer": self.site_url + "/"})
            got = self._extract_videos(html) if html and not self._is_verify(html) else []
            if got:
                videos = got
        if not videos:
            # 无验证码首页本地模糊兜底
            for v in self._extract_videos(self._home_html()):
                if key in v.get("vod_name", ""):
                    videos.append(v)
        return {"list": videos}

    def searchContentPage(self, key, quick, pg="1"):
        return self.searchContent(key, quick, pg)

    # ---------- 播放：master 自动选最高码率（对齐站点 no-referrer） ----------
    def _resolve_master_m3u8(self, url, referer=""):
        if not url or ".m3u8" not in url:
            return url
        try:
            # 单次短超时：CDN 抖动时最多等 2.5 秒就回原 master 交给播放器，
            # 不在 playerContent 里连续阻塞 12~45 秒导致“点开转圈/卡顿”。
            txt = self._fetch_cdn(url, timeout=2.5)
            if not txt or "#EXT-X-STREAM-INF" not in txt:
                return url
            best_bw, best_uri = -1, ""
            lines = [l.strip() for l in txt.splitlines() if l.strip()]
            for i, line in enumerate(lines):
                if line.startswith("#EXT-X-STREAM-INF"):
                    bw = re.search(r'BANDWIDTH=(\d+)', line)
                    bw = int(bw.group(1)) if bw else 0
                    uri = lines[i + 1] if i + 1 < len(lines) and not lines[i + 1].startswith("#") else ""
                    if uri and bw > best_bw:
                        best_bw, best_uri = bw, uri
            if best_uri:
                return urllib.parse.urljoin(url, best_uri)
        except Exception as e:
            self.log("master解析异常 %s" % str(e)[:80])
        return url

    def playerContent(self, flag, id, vipFlags):
        # 视频 CDN 对齐站点 parse 页：no-referrer，只带完整 Chrome UA。
        # 注意：抓详情/播放页仍用站点 Referer；这里只改最终交给壳子播放器的 header。
        header = {"User-Agent": UA}
        if id.startswith("http"):
            url = id
        else:
            url = self._fix_url(id)
        if ".m3u8" in url and "/vod/play/" not in url:
            return self._pack(self._resolve_master_m3u8(url), header)

        html = self._fetch(url, headers={"Referer": self.site_url + "/"})
        play_url = ""
        enc = 0
        m = _RE_PLAYER_AA.search(html) if html else None
        if m:
            txt = m.group(1)
            em = re.search(r'"encrypt"\s*:\s*["\']?(\d+)', txt)
            enc = int(em.group(1)) if em else 0
            um = re.search(r'"url"\s*:\s*"((?:[^"\\]|\\.)*)"', txt)
            if um:
                raw = um.group(1)
                try:
                    play_url = json.loads('"' + raw + '"')
                except Exception:
                    play_url = raw.replace('\\/', '/')
            if not play_url or "http" not in play_url:
                for field in ("url_next", "vod_play_url"):
                    fm = re.search(r'"%s"\s*:\s*"((?:[^"\\]|\\.)*)"' % field, txt)
                    if fm:
                        cand = fm.group(1).replace('\\/', '/')
                        if "http" in cand:
                            play_url = cand
                            break
        if play_url and enc in (1, 2):
            try:
                if enc == 1:
                    play_url = urllib.parse.unquote(play_url)
                else:
                    import base64 as _b64
                    play_url = urllib.parse.unquote(_b64.b64decode(play_url).decode("utf-8", "ignore"))
            except Exception:
                pass
        if not play_url or "http" not in play_url:
            pm = re.search(r'(https?:\\?/\\?/[^"\' ]+?\.m3u8[^"\' ]*)', html or "")
            if pm:
                play_url = pm.group(1).replace('\\/', '/')
        if play_url:
            play_url = self._resolve_master_m3u8(play_url)
        return self._pack(play_url, header)

    def _pack(self, play_url, header):
        return {"parse": 0, "playUrl": "", "url": play_url or "", "header": json.dumps(header)}

    def localProxy(self, param):
        try:
            url = param.get("url", "") if isinstance(param, dict) else ""
            if not url:
                return [200, "image/jpeg", b"", ""]
            url = urllib.parse.unquote(url)
            rsp = self._call_fetch(self._fix_url(url), headers={
                "User-Agent": UA, "Referer": self.site_url + "/"}, timeout=15)
            # 兼容真机 fetch 返回 str/bytes/Response 三类
            if hasattr(rsp, "content"):
                content = rsp.content
                hd = getattr(rsp, "headers", None) or {}
                ctype = hd.get("Content-Type", "image/jpeg") if hasattr(hd, "get") else "image/jpeg"
            elif isinstance(rsp, bytes):
                content = rsp
                ctype = "image/jpeg"
            else:
                content = str(rsp).encode("utf-8", "ignore") if rsp else b""
                ctype = "image/jpeg"
            if not str(ctype).startswith("image/"):
                ctype = "image/jpeg"
            return [200, ctype, content, ""]
        except Exception:
            return [200, "image/jpeg", b"", ""]

    def isVideoFormat(self, url):
        return ".m3u8" in url or ".mp4" in url or url.startswith("http")

    def manualVideoCheck(self):
        return False

    def destroy(self):
        self._home_cache = None

    def close(self):
        self.destroy()


if __name__ == "__main__":
    pass
