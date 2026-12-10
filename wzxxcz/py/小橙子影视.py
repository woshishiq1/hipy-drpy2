# coding=utf-8
"""
瓜子影视 guaziys.net | TVBox Python 爬虫
关键:
  - 代码骨架：try/except 降级、常量集中、正则集中、
    self.fetch/self.log、homeContent 静态秒回、完整生命周期方法。
  - 站点 MacCMS V10 + mizhiady 模板，服务端渲染；HOST = https://guaziys.net
  - 首页/详情/播放页直达无验证码；分类页/搜索页有图形验证码，精简识别 + 首页/RSS 兜底。
  - 播放页 var player_aaaa -> m3u8；master 清单自动选最高码率子清单，保证真机可播。
  - 简介统一加 INTRO_PREFIX（逐字不可改）。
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
    # 2026-12-06 label 末页逐页复核（网站持续增长，取当前真值）：
    # 电影 4613页*12 末页11条=55355；电视剧 2727页*12 满页=32727（2026-12-09 核对追新）；综艺 672页满=8064
    # 动漫 14222（2026-12-09 核对追新）；短剧 3614页末页5条=43361；ai漫剧 1569页末页8条=18824
    "1": (2307, 11, 55355),
    "2": (1364, 15, 32727),
    "3": (336, 24, 8064),
    "4": (593, 14, 14222),
    "21": (1808, 5, 43361),
    "22": (785, 8, 18824),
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
        self._verify_ttl = 120        # 同一筛选120秒内只校验一次（连续翻页零额外请求，出片速度不受影响）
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
        """抓 label 第 n 页卡片数；验证码/网络失败返回 -1（区别于真空页 0）。"""
        u = self._build_label_url(tid, n, extend)
        h = self._fetch(u, headers={"Referer": self.site_url + "/"})
        if h and not self._is_verify(h):
            return len(self._extract_videos(h))
        return -1

    def _commit_total(self, key, new_total, old_total):
        """把自愈得到的新总数写回缓存并返回 (pagecount, total)。"""
        new_total = int(new_total)
        pagecount = max(1, (new_total + PAGE_SIZE - 1) // PAGE_SIZE)
        self._pagecount_cache[key] = (pagecount, new_total)
        self.log("筛选总数自愈: %s %s→%s" % (key, old_total, new_total))
        return (pagecount, new_total)

    def _probe_empty_confirmed(self, tid, extend, p):
        """空页复核：防"软限流空页"冒充真空页。
        高频探测会触发站点软限流——返回正常 HTTP 但列表为空（非验证码页，-1 判不出）。
        真空页(超出末页)恒空；限流空页隔 1.5 秒重探通常恢复出片。
        返回 True=确认真空页 / False=有数据(不是空页) / None=两次都是 -1(网络故障)。
        两次探得 0 才认定真空页；一次 >0 或前后不一致都按'不是空页'处理（保守）。"""
        import time as _t
        seen_empty = False
        for i in range(2):
            c = self._label_page_cards(tid, extend, p)
            if c > 0:
                return False
            if c == 0:
                if seen_empty:
                    return True           # 两次都是 0 → 确认真空页
                seen_empty = True
                _t.sleep(1.5)             # 给限流一点恢复时间再复探
            # c < 0：网络/验证码失败 → 视为不确定
            else:
                return None
        return seen_empty  # 第二次仍是0已在循环内返回True；此处兜底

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
            for _ in range(6):
                c = self._label_page_cards(tid, extend, p)
                if c < 0:
                    return None
                if c > 0:
                    return (p - 1) * LABEL_PAGE_SIZE + c
                p -= 1
            return None
        # n == LABEL_PAGE_SIZE 满页：往后找第一个空页/不满页
        p = page + 1
        for _ in range(6):
            c = self._label_page_cards(tid, extend, p)
            if c < 0:
                return None
            if c == 0:
                # 空页必须二次复核，防软限流冒充（复核后仍0才认）
                if not self._probe_empty_confirmed(tid, extend, p):
                    return None            # 复核翻案/不确定 → 保守放弃本轮自愈
                return (p - 1) * LABEL_PAGE_SIZE          # 上一页满12条即末页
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
                if abs(new_total - total) > 100:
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
        """探测任意筛选条件的精确 (pagecount, total)，带缓存。
        用无验证码的 label 接口（每页12条）。
        【2026-12-05 重构】旧版发24请求(14指数爬升1→8192 + 10二分)：并发8路触发
        站点限流(fetch FAIL)，失败页被当空页导致总数算错，且17秒阻塞首屏→真机判空。
        新版：用 SITE_STATS 分类精确总数反推末页上界，直接纯串行二分(log2≈10次)，
        不再傻爬1→8192；请求数24→~10，不触发限流、不误判、更快。"""
        # by 排序不改数量，key 剔除 by，与刷新脚本/筛选分支保持一致
        _ext = {k: v for k, v in (extend or {}).items() if k != "by"}
        key = "%s|%s" % (tid, "|".join("%s=%s" % (k, v) for k, v in sorted(_ext.items())))
        if key in self._pagecount_cache:
            return self._pagecount_cache[key]

        def has(n):
            """返回该页卡片数。并发度已压到3避免限流，单次请求即可，不重试
            （重试会让请求数翻倍、反而触发限流拖慢整体）。
            【2026-12-09 防骗加固】"0 空页"必须二次复核——高频探测触发的软限流会
            返回正常HTTP但列表为空（非验证码页，-1 判不出），曾被二分误判成真空页，
            把电影总数 55355 收敛成 54984。空页隔 1.5s 复探一次：仍为 0 才认空页；
            复探出数据/失败则按不确定(-1)处理，上层保守停搜。"""
            u = self._build_label_url(tid, n, extend)
            h = self._fetch(u, headers={"Referer": self.site_url + "/"})
            if h and not self._is_verify(h):
                c = len(self._extract_videos(h))  # >0有数据 / 0空页(超末页)？
                if c == 0:
                    time.sleep(1.5)               # 给软限流恢复时间
                    h2 = self._fetch(u, headers={"Referer": self.site_url + "/"})
                    if h2 and not self._is_verify(h2):
                        c2 = len(self._extract_videos(h2))
                        if c2 > 0:
                            return c2             # 复核翻案：其实有数据
                        if c2 == 0:
                            return 0              # 两次都是 0 → 真空页
                    return -1                     # 复核失败/验证码 → 不确定
                return c
            return -1                                # 网络失败，上层保守处理

        # 上界：分类无筛选精确总数 → label 末页。筛选结果必是分类子集，末页不会超它。
        cat_total = SITE_STATS.get(str(tid), (1, 24, 24))[2]
        hi = max(2, (cat_total + LABEL_PAGE_SIZE - 1) // LABEL_PAGE_SIZE + 2)
        lo = 1
        if force_refresh:
            # 自愈重探：网站已增片，放宽上界~480部，且禁用旧缓存继承，
            # 避免用过时的紧上界把新末页截断、算小总数。
            hi += 40
        else:
            # 继承缓存：同分类已探测末页作更紧上界（筛选结果是子集）
            tighter = None
            for ck, (pc, tt) in self._pagecount_cache.items():
                if ck.startswith("%s|" % tid):
                    ph = (tt + LABEL_PAGE_SIZE - 1) // LABEL_PAGE_SIZE + 2
                    if ph < hi:
                        tighter = ph if tighter is None else min(tighter, ph)
            if tighter and tighter > 2:
                hi = tighter

        # 【真机空白根因修复】纯串行二分，禁用并发：真机 fetch 非线程安全，子线程静默返回空
        # 会让中点探测全失败、误判末页算小总数（如电视剧2026 算成 24）。内嵌快照已让绝大多数
        # 筛选零探测秒回，这里只在表外新组合兜底，串行慢一点但结果正确、真机稳定。
        # 【2026-12-09 终局加固】①探测 -1 先复探一次再中断；②"末页必须是'有数据且下一页
        # 确认为空'或'不满页'"——中断在满页上绝不提交错误总数（实测 -1 中断在 4582 满页
        # 曾把电影总数 55355 错算成 54984），无法确认就返回 None 保守沿用缓存。
        broke = False
        while lo + 1 < hi:
            mid = (lo + hi) // 2
            v = has(mid)
            if v < 0:
                time.sleep(2)              # 网络抖动/临时验证码，缓口气复探一次
                v = has(mid)
                if v < 0:
                    broke = True           # 复探仍失败 → 中断，结果不可信
                    break
            if v > 0:
                lo = mid                   # 中点有数据→末页在右半区间
            else:
                hi = mid                   # 中点空页→末页在左半区间
        lastn = has(lo)
        if lastn < 0:
            time.sleep(2)
            lastn = has(lo)
        if lastn < 0:
            return None                    # 末页条数都探不到 → 结论不可信，不提交
        if lastn == LABEL_PAGE_SIZE:
            # lo 是满页 ≠ 末页（真实末页可能还在后面）：必须确认下一页为空才可信
            if not self._probe_empty_confirmed(tid, extend, lo + 1):
                return None                # 下一页非空/确认失败 → 总数未定，保守放弃
        # total = (末页-1)*12 + 末页实际条数（label 每页 12 条）
        total = (lo - 1) * LABEL_PAGE_SIZE + lastn
        if total <= 0:  # 探测完全失败，兜底分类上界，绝不给0条
            total = cat_total
        # pagecount 按客户端 limit=24 折算，保证翻页步调与展示一致
        pagecount = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
        result = (pagecount, max(1, total))
        self._pagecount_cache[key] = result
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
        if self._home_cache and time.time() - self._cache_time < 300:
            return self._home_cache
        html = self._fetch(self.site_url + "/")
        if html and not self._is_verify(html):
            self._home_cache = html
            self._cache_time = time.time()
        return html or self._home_cache or ""

    # ---------- 首页：homeContent 静态秒回（真机首屏不卡） ----------
    def homeContent(self, filter=False):
        return {"class": CLASSES, "filters": FILTERS}

    def homeVideoContent(self):
        videos = self._extract_videos(self._home_html())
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
        # 站点有两套路由：
        #   /vod/type/id/{tid}.html —— SEO 静态页，无验证码，但只有固定 24 条（伪分页）
        #   /vod/show/id/{tid}/page/{N}.html —— 真分页，但必过图形验证码
        # 无筛选首页走 type（真机零验证码必出数据），筛选/翻页走 show。
        if use_type:
            return self.site_url + "/index.php/vod/type/id/%s.html" % tid
        pre = ""
        # 排序在最前：源码 /vod/show/by/{time|score}/id/{tid}.html（hits 是默认，留空）
        by = (extend or {}).get("by", "")
        if by and by != "hits":
            pre += "by/%s/" % urllib.parse.quote(by)
        for k in ("area", "class"):
            v = (extend or {}).get(k, "")
            if v:
                pre += "%s/%s/" % (k, urllib.parse.quote(v))
        url = self.site_url + "/index.php/vod/show/" + pre + "id/%s" % tid
        for k in ("year", "lang"):
            v = (extend or {}).get(k, "")
            if v:
                url += "/%s/%s" % (k, urllib.parse.quote(v))
        if page > 1:
            url += "/page/%d" % page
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
        """重打 BOSS 版：和首页同样简单——取数 + 查表 + 返回，首屏零多余请求。
        真机"点分类全空"根因：旧版出片后还串行发 2~4 个末页校验请求（7~9秒），
        真机一慢就超客户端 ~15s 超时被整页判空。本版彻底移除首屏校验/探测，
        全部取数统一走已验证稳定的无验证码 label 接口，数量直接读内嵌精确快照。"""
        page = int(pg) if str(pg).isdigit() else 1
        extend = {k: v for k, v in (extend or {}).items() if v}  # 去掉空值(含 by=空)

        # === 1. 取数：统一 label（无验证码，与首页同源，真机已验证稳定）===
        # label 每页 12 条，合并相邻两页凑 24，翻页步调与网站一致。
        videos = self._label_videos_2page(tid, 2 * page - 1, 2 * page, extend)
        # 多维叠加网站返回空：逐单维降级，保证"选后有影片"（仅首屏）。
        if not videos and extend and page == 1:
            for k, v in extend.items():
                if k == "by" or not v:
                    continue
                got = self._label_videos(tid, 1, {k: v})
                if got:
                    videos = got
                    extend = {k: v}
                    break
        # 兜底仅用于首屏(page==1)。翻页(page>1)取不到=该筛选组合翻到头，
        # 直接返回空（网站 show 页也无第2页），绝不塞入其他内容。
        if not videos and page == 1:
            videos = self._fallback_category(tid, page)

        # === 2. 数量：快照 + 实时自愈（用户最关心"网站时时更新我们同步更新"）===
        # 排序 by 不改数量，构造 key 时剔除。内嵌表由离线二分实测作为基线。
        # 【2026-12-09 接线】此前自愈引擎(_verify_and_refresh)已实现但未调用=死代码，
        # 数量永远是静态快照，网站增片不同步。现接线：
        #   命中快照 → 末页指纹校验(TTL 节流，1~2 请求)：末页条数对不上=网站已增删片
        #   → 邻域扫描 2~3 请求精确重探并写回缓存，"访问即自愈"；
        #   表外组合 → 分类上界秒回不阻塞出片 + 后台线程精确探测，下次同条件即精确。
        key_ext = {k: v for k, v in extend.items() if k != "by"}
        key = "%s|%s" % (tid, "|".join("%s=%s" % (k, v) for k, v in sorted(key_ext.items())))
        if key in self._pagecount_cache:
            cached = self._pagecount_cache[key]
            # 【2026-12-09 真机空白终局修复】两条血泪铁律必须同时遵守：
            # ①首屏(pg==1)绝不发校验请求——串行 2~4 个校验请求超壳子 ~15s 超时→整页判空；
            # ②首屏绝不起后台线程——真机 base.spider.fetch 基于 WebView/共享 Handler
            #   非线程安全，后台线程与主线程首屏取数【并发互踩】，主线程两页取数被踩成
            #   静默空 → 整页「这里什么都没有」（实测：每点一个分类 spawn 一次校验线程
            #   即全空，撤掉后台线程恢复正常的真机实锤）。
            # 时时同步唯一安全时机 = 翻页(pg>1)：主线程串行请求（与旧版取数同模式，
            # 绝无并发），且壳子已出片，校验多 1~3 秒用户无感。
            if page > 1 and getattr(self, "live_sync", True):
                pagecount, total = self._verify_and_refresh(key, tid, key_ext, cached)
            else:
                pagecount, total = cached
        else:
            # 表外组合（如多维叠加/新筛选）：用分类总数上界，绝不阻塞出片。
            # 【真机安全】同样绝不起后台探测线程（并发互踩同上），保持与真机验证
            # 通过的旧版完全一致——表外组合总数为上界估计，不影响出片与翻页。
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
        playlists = re.findall(r'<div id="playlist(\d+)"[^>]*>(.*?)</div>\s*</div>', html, re.S)
        for idx, (sid, block) in enumerate(playlists):
            line_name = line_names[idx] if idx < len(line_names) else ("线路%s" % sid)
            eps = re.findall(
                r'href="(/index\.php/vod/play/id/\d+/sid/\d+/nid/\d+\.html)"[^>]*>([^<]+)</a>', block)
            if not eps:
                eps = re.findall(r'href="([^"]*vod/play[^"]+)"[^>]*>([^<]+)</a>', block)
            if not eps:
                continue
            ep_str = "#".join("%s$%s" % (self._clean(n), self._fix_url(u)) for u, n in eps)
            play_from_list.append(line_name.strip())
            play_url_list.append(ep_str)

        return {"list": [{
            "vod_id": vid,
            "vod_name": name or vid,
            "vod_pic": pic,
            "vod_remarks": pick(r'<a class="tag"[^>]*>([^<]+)</a>'),
            "vod_actor": actor,
            "vod_director": director,
            "vod_content": desc + (("　别名：" + alias) if alias and alias != "未知" else ""),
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

    # ---------- 播放：master 自动选最高码率 ----------
    def _resolve_master_m3u8(self, url, referer=""):
        if not url or ".m3u8" not in url:
            return url
        try:
            txt = ""
            for _ in range(3):
                txt = self._fetch(url, headers={"Referer": referer or (self.site_url + "/")}, timeout=15)
                if txt and ("#EXT-X-STREAM-INF" in txt or "#EXTM3U" in txt):
                    break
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
                if best_uri.startswith("http"):
                    return best_uri
                if best_uri.startswith("/"):
                    return re.match(r'(https?://[^/]+)', url).group(1) + best_uri
                return url.rsplit("/", 1)[0] + "/" + best_uri
        except Exception as e:
            self.log("master解析异常 %s" % str(e)[:80])
        return url

    def playerContent(self, flag, id, vipFlags):
        header = {"User-Agent": UA, "Referer": self.site_url + "/"}
        if id.startswith("http"):
            url = id
        else:
            url = self._fix_url(id)
        if ".m3u8" in url and "/vod/play/" not in url:
            return self._pack(self._resolve_master_m3u8(url), header)

        html = self._fetch(url, headers={"Referer": self.site_url + "/"})
        play_url = ""
        m = _RE_PLAYER_AA.search(html) if html else None
        if m:
            txt = m.group(1)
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
        if not play_url or "http" not in play_url:
            pm = re.search(r'(https?:\\?/\\?/[^"\' ]+?\.m3u8[^"\' ]*)', html or "")
            if pm:
                play_url = pm.group(1).replace('\\/', '/')
        if play_url:
            play_url = self._resolve_master_m3u8(play_url, self.site_url + "/")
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
