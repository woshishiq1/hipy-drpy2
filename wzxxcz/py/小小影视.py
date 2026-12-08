# coding=utf-8
"""
小小影视 biaorui168.com | TVBox Python 爬虫 
站点: MacCMS stui 系, 但路由为自定义 /xxyc/{拼音}/ 分类, /xxyd/{id}/ 详情, /play/{id}-{sid}-{n}/ 播放
关键(死磕源码重写):
  - 分类页分两级: 聚合页(dianying/dianshiju/dongman/zongyi)本身无筛选;
    每个叶子分类(/xxyc/{slug}/)有独立筛选面板, POST /show/{slug}/,
    维度 cf(按类型)+yf(按年份), 每类选项逐字取自源码 -> FILTER_DATA
  - 筛选值即网站表单 cf/yf 的中文/年代原值; categoryContent 带筛选时 POST /show/{slug}/
  - 伦理片ID集合 + 精准成人词 双重过滤, 无条件剔除伦理片/成人片
  - 线路 tab 按 switchPlayLine(n) 顺序, 剧集首线路直接在HTML, 其余走 /play-eps/{vod}-{sid}/ JSON接口
  - 播放页 var videoSrc 明文 m3u8 (转义 \\/)
  - 简介加指定前缀
"""
import re
import sys
import json
import time
import urllib.parse
import urllib.request
import ssl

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
            allow = kw.pop('allow_redirects', True)
            method = kw.pop('method', 'GET')
            data = kw.pop('data', None)
            if method and method.upper() == 'POST':
                r = self._sess.post(url, headers=headers, data=data,
                                   timeout=timeout, allow_redirects=allow, **kw)
            else:
                r = self._sess.get(url, headers=headers, timeout=timeout,
                                   allow_redirects=allow, **kw)
            r.encoding = 'utf-8'
            return r

        def log(self, *a, **kw):
            try:
                print("[biaorui]", *a)
            except Exception:
                pass

    Spider = _BaseSpider


HOST = "https://www.biaorui168.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
DEFAULT_PIC = HOST + "/static/zmb/img/load.jpg"

INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"

# 一级分类 = 网站顶部导航(聚合页) + 全部叶子分类(逐字取自源码; 伦理片 lunlipian 剔除)
# 一级分类 = 网站顶部导航(电影/电视剧/动漫/综艺/纪录片/短剧), 伦理片 lunlipian 剔除
CLASSES = [
    {"type_id": "dianying", "type_name": "电影"},
    {"type_id": "dianshiju", "type_name": "电视剧"},
    {"type_id": "dongman", "type_name": "动漫"},
    {"type_id": "zongyi", "type_name": "综艺"},
    {"type_id": "jilupian", "type_name": "纪录片"},
    {"type_id": "duanju", "type_name": "短剧"},
]

# 聚合分类 -> 子分类(leaf slug, 显示名), 顺序逐字取自网站导航
SUBCATS = {
    "dianying": [
        ("dongzuopian", "动作片"), ("xijupian", "喜剧片"),
        ("aiqingpian", "爱情片"), ("kehuanpian", "科幻片"),
        ("kongbupian", "恐怖片"), ("juqingpian", "剧情片"),
        ("zhanzhengpian", "战争片"), ("fanzuipian", "犯罪片"),
        ("guzhuangpian", "古装片"),
    ],
    "dianshiju": [
        ("guochanju", "国产剧"), ("hanguoju", "韩剧"),
        ("oumeiju", "欧美剧"), ("ribenju", "日剧"),
        ("xianggangju", "港剧"), ("taiguoju", "泰剧"),
        ("taiwanju", "台剧"),
    ],
    "dongman": [
        ("guochandongman", "国产动漫"), ("dongmandianying", "动漫电影"),
        ("jingdiandonghua", "经典动画"), ("oumeidongman", "欧美动漫"),
        ("rimanhanman", "日漫韩漫"),
    ],
    "zongyi": [
        ("daluzongyi", "大陆综艺"), ("gangtaizongyi", "港台综艺"),
        ("oumeizongyi", "欧美综艺"), ("rihanzongyi", "日韩综艺"),
    ],
}

FILTER_DATA = {
    "dongzuopian": {"cf": ["杀手","追杀","硬汉","复仇","枪战","特工","间谍","格斗","功夫","狙击"], "af": ["中国大陆","中国香港","中国台湾","韩国","日本","美国","泰国","印度","德国","英国","法国","其他国家"], "lf": ["国语","粤语","英语","日语","韩语","闽南语","其它语言"], "yf": ["2026","2025","2024","2023","2022","2021","2020","2019-2010","2009-2000","1999-1990","90以前"]},
    "xijupian": {"cf": ["职场喜剧","无厘头","恶搞","合家欢","校园喜剧","荒诞喜剧","家庭喜剧","黑色幽默","青春喜剧","方言喜剧","讽刺喜剧"], "af": ["中国大陆","中国香港","中国台湾","韩国","日本","美国","泰国","印度","德国","英国","法国","其他国家"], "lf": ["国语","粤语","英语","日语","韩语","闽南语","其它语言"], "yf": ["2026","2025","2024","2023","2022","2021","2020","2019-2010","2009-2000","1999-1990","90以前"]},
    "aiqingpian": {"cf": ["青梅竹马","校园爱情","虐恋","三角恋","暗恋","纯爱","爱情喜剧","都市爱情","初恋","青春爱情","婚恋","姐弟恋","异地恋","甜宠"], "af": ["中国大陆","中国香港","中国台湾","韩国","日本","美国","泰国","印度","德国","英国","法国","其他国家"], "lf": ["国语","粤语","英语","日语","韩语","闽南语","其它语言"], "yf": ["2026","2025","2024","2023","2022","2021","2020","2019-2010","2009-2000","1999-1990","90以前"]},
    "kehuanpian": {"cf": ["太空","生化","未来世界","平行宇宙","机器人","克隆","人工智能","星际","机甲","外星人","时间旅行"], "af": ["中国大陆","中国香港","中国台湾","韩国","日本","美国","泰国","印度","德国","英国","法国","其他国家"], "lf": ["国语","粤语","英语","日语","韩语","闽南语","其它语言"], "yf": ["2026","2025","2024","2023","2022","2021","2020","2019-2010","2009-2000","1999-1990","90以前"]},
    "kongbupian": {"cf": ["吸血鬼","怪物","狼人","血腥","杀人狂","僵尸","惊悚","鬼片","丧尸","灵异","邪教","驱魔","诅咒"], "af": ["中国大陆","中国香港","中国台湾","韩国","日本","美国","泰国","印度","德国","英国","法国","其他国家"], "lf": ["国语","粤语","英语","日语","韩语","闽南语","其它语言"], "yf": ["2026","2025","2024","2023","2022","2021","2020","2019-2010","2009-2000","1999-1990","90以前"]},
    "juqingpian": {"cf": ["真实事件","文艺","传记","家庭","成长","励志","社会","人性","职场"], "af": ["中国大陆","中国香港","中国台湾","韩国","日本","美国","泰国","印度","德国","英国","法国","其他国家"], "lf": ["国语","粤语","英语","日语","韩语","闽南语","其它语言"], "yf": ["2026","2025","2024","2023","2022","2021","2020","2019-2010","2009-2000","1999-1990","90以前"]},
    "zhanzhengpian": {"cf": ["特种作战","二战","战役","军旅","革命","军事","抗战"], "af": ["中国大陆","中国香港","中国台湾","韩国","日本","美国","泰国","印度","德国","英国","法国","其他国家"], "lf": ["国语","粤语","英语","日语","韩语","闽南语","其它语言"], "yf": ["2026","2025","2024","2023","2022","2021","2020","2019-2010","2009-2000","1999-1990","90以前"]},
    "fanzuipian": {"cf": ["罪案","缉毒","刑侦","诈骗","谋杀","卧底","连环杀人","盗窃","黑帮","抢劫","悬案","警匪","法庭"], "af": ["中国大陆","中国香港","中国台湾","韩国","日本","美国","泰国","印度","德国","英国","法国","其他国家"], "lf": ["国语","粤语","英语","日语","韩语","闽南语","其它语言"], "yf": ["2026","2025","2024","2023","2022","2021","2020","2019-2010","2009-2000","1999-1990","90以前"]},
    "guzhuangpian": {"cf": ["武侠","宫廷","玄幻","神话","权谋","帝王","仙侠","宫斗","江湖"], "af": ["中国大陆","中国香港","中国台湾"], "lf": ["国语","粤语","英语","日语","韩语","其它语言"], "yf": ["2026","2025","2024","2023","2022","2021","2020","2019-2010","2009-2000","1999-1990","90以前"]},
    "guochanju": {"cf": ["抗战","青春","都市","年代","校园","刑侦","军旅","家庭","谍战","职场","玄幻","古装","权谋","悬疑","仙侠"], "yf": ["2026","2025","2024","2023","2022","2021","2020","2019-2010","2009-2000","1999-1990","90以前"]},
    "hanguoju": {"cf": ["青春","医疗","财阀","古装","校园","爱情","家庭","丧尸","治愈","刑侦","悬疑","复仇","律政","犯罪","职场","穿越","奇幻"], "yf": ["2026","2025","2024","2023","2022","2021","2020","2019-2010","2009-2000","1999-1990","90以前"]},
    "oumeiju": {"cf": ["战争","超英","科幻","动作","家庭","恐怖","间谍","犯罪","医疗","惊悚","悬疑","西部","政治","末日","喜剧","黑色幽默","职场","奇幻","律政","历史","校园"], "yf": ["2026","2025","2024","2023","2022","2021","2020","2019-2010","2009-2000","1999-1990","90以前"]},
    "ribenju": {"cf": ["科幻","青春","漫改","悬疑","美食","社会派","奇幻","刑侦","爱情","古装","校园","家庭","犯罪","治愈","穿越","律政","医疗","推理","职场"], "yf": ["2026","2025","2024","2023","2022","2021","2020","2019-2010","2009-2000","1999-1990","90以前"]},
    "xianggangju": {"cf": ["律政","爱情","警匪","武侠","悬疑","黑帮","犯罪","医疗","家庭","年代","职场","权谋","刑侦","喜剧","商战","古装","宫廷","家族","廉政"], "yf": ["2026","2025","2024","2023","2022","2021","2020","2019-2010","2009-2000","1999-1990","90以前"]},
    "taiguoju": {"cf": ["同性","爱情","悬疑","穿越","霸总","家庭","犯罪","古装","奇幻","校园","灵异","职场","青春","豪门","甜宠","复仇","虐恋"], "yf": ["2026","2025","2024","2023","2022","2021","2020","2019-2010","2009-2000","1999-1990","90以前"]},
    "taiwanju": {"cf": ["青春","律政","都市","灵异","同志","医疗","悬疑","校园","刑侦","家庭","偶像","婚姻","职场","爱情","乡土","犯罪","甜宠","喜剧","虐恋"], "yf": ["2026","2025","2024","2023","2022","2021","2020","2019-2010","2009-2000","1999-1990","90以前"]},
    "duanju": {"cf": ["闪婚","豪门","真假千金","霸总","重生","穿越","赘婿","异能","神豪","萌宝","复仇","修仙","逆袭","虐恋","末日","打脸","战神","甜宠","系统","先婚后爱","女强"], "yf": ["2026","2025","2024","2023","2022","2021","2020","2019-2010","2009-2000","1999-1990","90以前"]},
    "guochandongman": {"cf": ["科幻","热血","仙侠","系统","冒险","治愈","重生","玄幻","异能","武侠","末日","穿越","神话","机甲","修仙","搞笑","恋爱","校园"], "yf": ["2026","2025","2024","2023","2022","2021","2020","2019-2010","2009-2000","1999-1990","90以前"]},
    "dongmandianying": {"cf": ["校园","战争","科幻","治愈","音乐","动作","热血","神话","童话","搞笑","冒险","奇幻","家庭","爱情","悬疑","恐怖"], "yf": ["2026","2025","2024","2023","2022","2021","2020","2019-2010","2009-2000","1999-1990","90以前"]},
    "jingdiandonghua": {"cf": ["童年","经典","TV动画","名著改编","神话","寓言","怀旧","儿童","童话"], "yf": ["2026","2025","2024","2023","2022","2021","2020","2019-2010","2009-2000","1999-1990","90以前"]},
    "oumeidongman": {"cf": ["家庭","成人","动作","机器人","奇幻","科幻","超英","悬疑","魔法","搞笑","犯罪","末日","冒险","恐怖","校园"], "yf": ["2026","2025","2024","2023","2022","2021","2020","2019-2010","2009-2000","1999-1990","90以前"]},
    "rimanhanman": {"cf": ["治愈","搞笑","复仇","穿越","战斗","推理","校园","奇幻","悬疑","重生","冒险","魔法","异世界","末日","热血","恐怖","恋爱","系统","机甲","科幻","妖怪"], "yf": ["2026","2025","2024","2023","2022","2021","2020","2019-2010","2009-2000","1999-1990","90以前"]},
    "daluzongyi": {"cf": ["喜剧","脱口秀","竞技","访谈","美食","选秀","明星","舞蹈","生活","真人秀","音乐","文化","旅游","游戏","亲子","情感","搞笑"], "yf": ["2026","2025","2024","2023","2022","2021","2020","2019-2010","2009-2000","1999-1990","90以前"]},
    "gangtaizongyi": {"cf": ["资讯","娱乐","明星","音乐","美食","舞蹈","生活","脱口秀","旅游","情感","真人秀","搞笑","游戏","访谈","选秀","时尚"], "yf": ["2026","2025","2024","2023","2022","2021","2020","2019-2010","2009-2000","1999-1990","90以前"]},
    "oumeizongyi": {"cf": ["旅行","竞技","美食","时尚","搞笑","舞蹈","纪录","喜剧","音乐","脱口秀","挑战","选秀","生活","真人秀","访谈","明星"], "yf": ["2026","2025","2024","2023","2022","2021","2020","2019-2010","2009-2000","1999-1990","90以前"]},
    "rihanzongyi": {"cf": ["搞笑","真人秀","选秀","访谈","竞技","游戏","偶像","观察","明星","生活","恋爱","音乐","旅行","情感","美食","舞蹈"], "yf": ["2026","2025","2024","2023","2022","2021","2020","2019-2010","2009-2000","1999-1990","90以前"]},
    "jilupian": {"cf": ["自然","人物","动物","旅行","历史","科学","宇宙","人文","美食"], "af": ["中国大陆","中国香港","中国台湾","韩国","日本","美国","泰国","印度","德国","英国","法国","其他国家"], "lf": ["国语","粤语","英语","日语","韩语","闽南语","其它语言"], "yf": ["2026","2025","2024","2023","2022","2021","2020","2019-2010","2009-2000","1999-1990","90以前"]},
}

# 年份显示名(网站写"更早90年以前", 表单值写"90以前")
_YF_LABEL = {"90以前": "更早90年以前"}


def _yf_vals(slug):
    """年份筛选值 -> [{n:显示名, v:表单值}] (必须返回 dict 列表, 字符串项会让壳子解析失败)"""
    return [{"n": _YF_LABEL.get(x, x), "v": x}
            for x in FILTER_DATA.get(slug, {}).get("yf", [])]


# 字母筛选行(网站全部筛选页都有: 全部+A-Z+0-9)
_TF_ROW = {"key": "tf", "name": "字母",
           "value": ([{"n": "全部", "v": ""}]
                     + [{"n": ch, "v": ch} for ch in
                        "A B C D E F G H I J K L M N O P Q R S T U V W X Y Z".split()]
                     + [{"n": "0-9", "v": "0-9"}])}
# 排序行(网站列表上方 tab: 按时间/按人气/按评分 -> catFilter('by',...))
_BY_ROW = {"key": "by", "name": "排序",
           "value": [{"n": "按时间", "v": "time"},
                     {"n": "按人气", "v": "hits"},
                     {"n": "按评分", "v": "score"}]}


def _dim_vals(slug, key):
    """维度筛选值 -> [{n,v}] (按类型/地区/语言/年份通用)"""
    return [{"n": x, "v": x}
            for x in FILTER_DATA.get(slug, {}).get(key, [])]


# TVBox filters(静态): 聚合分类=类型(子分类)+按类型+按地区+按语言(并集, 仅当子分类支持)+按年份+字母+排序;
# 短剧/纪录片本身是叶子, 直接用网站真实面板行
FILTERS = {}
for _tid in ("dianying", "dianshiju", "dongman", "zongyi"):
    _subs = [{"n": n, "v": s_} for s_, n in SUBCATS[_tid]]
    _un = {"cf": [], "af": [], "lf": [], "yf": []}
    for s_, _n in SUBCATS[_tid]:
        for k in _un:
            for x in FILTER_DATA.get(s_, {}).get(k, []):
                if x not in _un[k]:
                    _un[k].append(x)
    _rows = [{"key": "sub", "name": "类型",
              "value": [{"n": "全部", "v": ""}] + _subs}]
    for _k, _nm in (("cf", "按类型"), ("af", "按地区"),
                    ("lf", "按语言"), ("yf", "按年份")):
        if _un[_k]:
            # 并集是字符串列表, 必须转成 {n,v} dict 列表(yf 显示名走 _YF_LABEL)
            _vals = [{"n": _YF_LABEL.get(x, x) if _k == "yf" else x, "v": x}
                     for x in _un[_k]]
            _rows.append({"key": _k, "name": _nm,
                          "value": [{"n": "全部", "v": ""}] + _vals})
    _rows.append(dict(_TF_ROW))
    _rows.append(dict(_BY_ROW))
    FILTERS[_tid] = _rows

# 短剧/纪录片: 叶子一级分类, 面板行与网站逐行一致
for _leaf in ("duanju", "jilupian"):
    _rows = []
    for _k, _nm in (("cf", "按类型"), ("af", "按地区"),
                    ("lf", "按语言"), ("yf", "按年份")):
        _vals = _dim_vals(_leaf, _k)
        if _vals:
            _rows.append({"key": _k, "name": _nm,
                          "value": [{"n": "全部", "v": ""}] + _vals})
    _rows.append(dict(_TF_ROW))
    _rows.append(dict(_BY_ROW))
    FILTERS[_leaf] = _rows

# ===== 成人/伦理片 ID 黑名单 (无条件剔除; 纯ID精确匹配, 绝不用宽泛词误杀正常片) =====
# 来源: 网站 /xxyc/lunlipian/ 分类当前全部影片 + 历史伦理片ID(防换ID回锅) + 2部确认成人片(网站未归入伦理分类)
# 注意: 2026-12 复核发现旧版用"诱惑/儿媳/做爱"等词误杀了《妻子的诱惑2008》《不屈的儿媳》
#       《女友的妹妹~充满诱惑的三角关系》《什么叫做爱2》等正常剧, 已全部改为纯ID匹配
ADULT_IDS = set("""10173584 11423078 15015450 163767 17270040 17360939 18963261 19313105
19951572 21797870 22965417 24444875 25185269 2680448 27970431 30199235
34032810 35463940 3661299 37497307 4077959 40841389 42119977 42551606
43443585 47083377 47932412 49099748 5018850 5032116 5120242 53916947
5613627 56264139 56507953 58451702 62863058 63678685 64839680 67634540
69147244 71294685 73746042 73896881 74124445 74288339 76651408 77565232
78897581 79021353 82565559 82863507 83755486 852427 88182346 89897412
95169577 95232874 95821099 96603318 98104994 98452227 98881618 98934633""".split())
LUNLI_IDS = ADULT_IDS  # 兼容旧引用

# ===== 过滤策略(2026-12 重点修正) =====
# 只用 ID 黑名单精确匹配, 绝不用标题词匹配!
# 血泪教训: 旧版用"诱惑/儿媳/做爱/性感/成人"等词, 误杀了《妻子的诱惑2008》《不屈的儿媳》《女友的妹妹~充满诱惑的三角关系》《什么叫做爱2》等正常剧
# 用户强调"除伦理片/成人片外数量必须与网站完全一致, 不要因过滤减少大量正常影片", 故改为纯ID。
# 伦理片在网站是独立分类 /xxyc/lunlipian/, ADULT_IDS 已收录其当前全部影片 + 历史ID(防回锅) + 2部确认成人但网站未归入伦理分类的片子; 逐分类核对误杀=0。
def is_adult(vid, title):
    """仅按 ID 黑名单精确过滤, 不看标题, 绝无误杀"""
    return str(vid) in ADULT_IDS


# 动态黑名单刷新(网站时时更新也保持同步): 网站新增伦理片时自动并入,
# 缓存6小时, 失败静默沿用静态名单, 不影响正常浏览
_ADULT_REFRESH_INTERVAL = 6 * 3600


# ===================== 正则 =====================
## 列表卡片: <a ... href="/xxyd/{id}/" ...> 站内 href 不一定在首位, 放宽匹配再从属性取
_RE_CARD = re.compile(r'<a[^>]*href="/xxyd/(\d+)/"([^>]*)>', re.I)
_RE_TITLE = re.compile(r'title="([^"]*)"', re.I)
_RE_PICATTR = re.compile(r'(?:data-original|src)="([^"]*)"', re.I)
# 详情信息区
_RE_H1 = re.compile(r'<h1 class="title">([^<]+)</h1>', re.I)
_RE_PIC = re.compile(r'data-original="(/xxyd/\d+\.jpg)"', re.I)
_RE_DATA_ROW = re.compile(r'<p class="data[^"]*">([\s\S]*?)</p>', re.I)
_RE_DESC_FULL = re.compile(r'id="desc"[\s\S]*?<p class="col-pd">([\s\S]*?)</p>', re.I)
_RE_DESC_SHORT = re.compile(r'<p class="desc[^"]*">([\s\S]*?)</p>', re.I)
# 线路 tab: switchPlayLine(n) ... 线路名
_RE_LINE_TAB = re.compile(r'switchPlayLine\(\s*(\d+)\s*\)[^>]*>([^<]+)</a>', re.I)
# 线路面板: id="playlineN" data-sid="X" ... (首线路剧集在HTML)
_RE_PANE = re.compile(
    r'id="playline(\d+)"[^>]*data-sid="(\d+)"[^>]*data-total="(\d+)"[^>]*data-loaded="(\d+)"', re.I)
_RE_PANE_UL = re.compile(r'id="playline\d+"[^>]*>([\s\S]*?)</div>', re.I)
_RE_EP = re.compile(r'<li><a href="([^"]+)">([^<]+)</a></li>', re.I)
# 播放页明文 m3u8: var videoSrc = "https:\/\/...\/index.m3u8"
_RE_VIDEOSRC = re.compile(r'var\s+videoSrc\s*=\s*"([^"]+)"', re.I)


class Spider(Spider):

    def getName(self):
        return "小小影视"

    def init(self, extend=""):
        try:
            self.extend = json.loads(extend) if extend else {}
        except Exception:
            self.extend = {}
        self.site_url = (self.extend.get("site") or HOST).rstrip("/")
        self._scheme = "https" if self.site_url.startswith("https") else "http"
        self.headers = {
            "User-Agent": UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            "Referer": self.site_url + "/",
        }
        self.default_pic = DEFAULT_PIC
        self._play_cache = {}
        self._adult_ts = 0
        self.log("init: site=%s" % self.site_url)

    def _refresh_adult_ids(self):
        """动态刷新成人/伦理片黑名单: 抓伦理分类最新3页(按时间排序,
        网站新增的伦理片必在第1页)影片ID并入。全站伦理库有245页~8800部,
        全量抓太重且老ID只出现在伦理分类(不展示), 无需收录;
        混进正常分类的新伦理片按时间排序必在最新页, 3页足以同步。
        缓存6小时, 失败静默沿用旧名单。"""
        now = int(time.time())
        if now - getattr(self, "_adult_ts", 0) < _ADULT_REFRESH_INTERVAL:
            return
        self._adult_ts = now
        try:
            ids = set()
            page = 1
            for _ in range(3):  # 最新3页, 轻量同步
                fields = {"cf": "", "af": "", "lf": "", "yf": "",
                          "tf": "", "by": "", "page": str(page)}
                html = self._fetch_post("/show/lunlipian/", fields)
                found = re.findall(r'href="/xxyd/(\d+)/"', html or "")
                if not found:
                    break
                ids.update(found)
                page += 1
            if ids:
                ADULT_IDS.update(ids)
                self.log("成人黑名单动态刷新: +动态%d个, 现共%d个"
                         % (len(ids), len(ADULT_IDS)))
        except Exception as e:
            self.log("黑名单刷新失败(沿用静态): %s" % str(e)[:60])

    def _switch_scheme(self, url):
        if url.startswith("https://"):
            return "http://" + url[8:]
        if url.startswith("http://"):
            return "https://" + url[7:]
        return url

    def _fetch(self, url, timeout=15, headers=None, retry=3, method="GET", data=None):
        h = dict(self.headers)
        if headers:
            h.update(headers)
        primary = url if url.startswith(self._scheme + "://") else self._switch_scheme(url)
        alt = self._switch_scheme(primary)
        last = ""
        for u in (primary, alt):
            for i in range(retry):
                try:
                    try:
                        rsp = self.fetch(u, headers=h, timeout=timeout, method=method, data=data)
                    except TypeError:
                        rsp = self.fetch(u, headers=h, timeout=timeout)
                    if hasattr(rsp, "text"):
                        txt = rsp.text or ""
                    elif hasattr(rsp, "content"):
                        txt = rsp.content.decode("utf-8", "ignore")
                    else:
                        txt = str(rsp)
                    if txt:
                        self._scheme = "https" if u.startswith("https://") else "http"
                        return txt
                    last = "empty"
                except Exception as e:
                    last = str(e)
                if i < retry - 1:
                    time.sleep(0.2)
            self.log("fetch 切换 %s -> %s" % (u.split("/")[0], str(last)[:80]))
        self.log("fetch FAIL %s" % url)
        return ""

    def _fetch_post(self, path, fields, timeout=15):
        """网站筛选/翻页必须 POST /show/{slug}/ (GET 伪路由无效)。
        headers 必须带 User-Agent! 实测: 无 UA 的 POST 会被网站防护直接
        403 Forbidden(真机 SDK fetch 默认无 UA -> 筛选/翻页全空), Referer+UA
        缺一不可; Content-Length/Origin 手动头仍不加(会让真机 SDK 异常)。
        TypeError(精简 fetch 不认 method/data)绝不降级 GET(会静默返回未筛选内容),
        直接进 urllib 兜底。"""
        body = urllib.parse.urlencode(fields).encode("utf-8")
        url = self.site_url + path
        h = {"User-Agent": UA,
             "Referer": self.site_url + path,
             "Content-Type": "application/x-www-form-urlencoded"}
        # 真机 SDK fetch 返回的页面可能是 JSON 包裹转义 HTML(\\" \\r\\n),
        # 不反转义则卡片正则全部失配 -> 空列表 (dyttmo 同款处理)
        def _unescape(t):
            if '\\"' in t or '\\r\\n' in t:
                t = t.replace('\\\"', '"').replace('\\/', '/').replace('\\r\\n', '\n')
            return t

        # 1) SDK fetch POST (真机验证可用)
        try:
            rsp = self.fetch(url, headers=h, timeout=timeout,
                             method="POST", data=body)
            if hasattr(rsp, "text"):
                txt = rsp.text or ""
            elif hasattr(rsp, "content"):
                txt = rsp.content.decode("utf-8", "ignore")
            else:
                txt = str(rsp)
            txt = _unescape(txt)
            if txt and "xxyd/" in txt:
                return txt
        except TypeError:
            pass  # 精简 fetch 不支持 POST -> 不降级, 进兜底
        except Exception as e:
            self.log("SDK POST 异常 %s: %s" % (path, str(e)[:80]))
        # 2) urllib 兜底
        try:
            h2 = dict(self.headers)
            h2.update(h)
            ctx = ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
            req = urllib.request.Request(url, data=body, headers=h2, method="POST")
            resp = urllib.request.urlopen(req, timeout=timeout, context=ctx)
            txt = _unescape(resp.read().decode("utf-8", "ignore"))
            if txt and "xxyd/" in txt:
                return txt
        except Exception as e:
            self.log("POST 兜底失败 %s -> %s" % (path, str(e)[:80]))
        return ""

    def _fix_url(self, url):
        if not url:
            return ""
        url = url.strip().replace("\\/", "/").replace("&amp;", "&")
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
        s = re.sub(r"[ \t\r\f\v]+", " ", s)
        s = re.sub(r"\n{2,}", "\n", s)
        return s.strip()

    def _extract_videos(self, html, main_only=False):
        videos = []
        seen = set()
        if not html:
            return videos
        self._refresh_adult_ids()  # 动态同步成人黑名单(6h节流)
        if main_only:
            # 主列表 = 所有 <ul class="stui-vodlist clearfix"> 板块。
            # 叶子分类页: 只有1个主列表(36条/页);
            # 聚合页(/xxyc/{拼音}/): 每个子分类一个板块(各24条, 无分页),
            #   必须全部抓取并按网站板块顺序合并, 只抓第一个会丢掉其余板块
            #   (电影聚合页10个板块约240条, 旧版只出24条 = 数量大幅缩水)!
            # 排行榜 ul 是 "stui-vodlist__text ... clearfix", 与精确串
            # "stui-vodlist clearfix" 不匹配, 天然排除。
            blocks = re.findall(
                r'<ul class="stui-vodlist clearfix">([\s\S]*?)</ul>', html, re.I)
            scope = "\n".join(blocks)
            if not blocks:
                scope = html
        else:
            scope = html
        # 按卡片块解析: 块内 thumb 链接(id/标题/图) + 标题下灰字演员行 + pic-text 更新集数
        for part in re.split(r'<li\b[^>]*>', scope)[1:]:
            part = part.split('</li>')[0]
            m = re.search(r'href="/xxyd/(\d+)/"[^>]*title="([^"]*)"', part, re.I)
            if not m:
                continue
            vid, title = m.group(1), m.group(2)
            mp = _RE_PICATTR.search(part)
            pic = mp.group(1) if mp else ""
            if vid in seen:
                continue
            # 无条件剔除伦理片/成人片
            if is_adult(vid, title):
                continue
            seen.add(vid)
            # 副标题与网站一致: 封面角标 pic-text = "更新至第X集/HD/完结"(TVBox 渲染在封面角标位, 对应网站角标);
            # 无 pic-text 才用标题下灰字演员串兜底
            remark = ""
            mt2 = re.search(r'class="pic-text[^"]*"[^>]*>\s*([^<]+?)\s*<', part, re.I)
            if mt2:
                remark = re.sub(r'\s+', ' ', mt2.group(1)).strip()
            else:
                mr = re.search(r'<p class="text[^"]*text-muted[^"]*">\s*([^<]+?)\s*</p>',
                               part, re.I)
                if mr:
                    remark = re.sub(r'\s+', ' ', mr.group(1)).strip()
            videos.append({
                "vod_id": "/xxyd/%s/" % vid,
                "vod_name": self._clean(title)[:100] or vid,
                "vod_pic": self._fix_url(pic) or ("%s/xxyd/%s.jpg" % (self.site_url, vid)),
                "vod_remarks": self._clean(remark),
            })
        self.log("  提取(已过滤成人) %d 条" % len(videos))
        return videos

    # ---------- 首页 ----------
    def homeContent(self, filter=False):
        return {"class": CLASSES, "filters": FILTERS}

    def homeVideoContent(self):
        html = self._fetch(self.site_url + "/")
        return {"list": self._extract_videos(html)}

    # ---------- 分类(与网站逐页一致: 叶子走 /show/{slug}/ 36条/页, 聚合走主列表) ----------
    def categoryContent(self, tid, pg, filter, extend):
        if isinstance(extend, str):
            try:
                extend = json.loads(extend)
            except Exception:
                extend = {}
        extend = {k: v for k, v in (extend or {}).items()
                  if v and v not in ("全部", "全部剧集", "全部筛选")}
        page = int(pg) if str(pg).isdigit() and int(pg) > 0 else 1
        _rev = {v: k for k, v in _YF_LABEL.items()}
        cf = str(extend.get("cf", "") or "").strip()
        yf = str(extend.get("yf", "") or "").strip()
        yf = _rev.get(yf, yf)
        tf = str(extend.get("tf", "") or "").strip()
        if tf not in ("", "0-9") and not re.match(r'^[A-Z]$', tf):
            tf = ""
        af = str(extend.get("af", "") or "").strip()
        lf = str(extend.get("lf", "") or "").strip()
        by = str(extend.get("by", "") or "").strip()
        if by not in ("time", "hits", "score"):
            by = ""
        sub = str(extend.get("sub", "") or "").strip()
        if sub not in FILTER_DATA:
            sub = ""
        # 路由: 一级聚合 -> 选中子分类(leaf); 叶子(tid本身有面板) -> tid
        if tid in SUBCATS:
            slug = sub
        elif tid in FILTER_DATA:
            slug = tid
        else:
            slug = sub or tid

        def get_pagecount(html):
            mm = re.findall(r"catOpenPicker\(this,\s*\d+\s*,\s*(\d+)\s*,\s*'catGoPage'\)",
                            html or "")
            return int(mm[-1]) if mm else 1

        if slug:
            # 叶子分类: 与网站筛选页一致, 36条/页, POST 翻页
            if cf or af or lf or yf or tf:
                fd = FILTER_DATA.get(slug, {})
                if cf and cf not in fd.get("cf", []):
                    cf = ""
                if af and af not in fd.get("af", []):
                    af = ""
                if lf and lf not in fd.get("lf", []):
                    lf = ""
                if yf and yf not in fd.get("yf", []):
                    yf = ""
                fields = {"cf": cf, "af": af, "lf": lf, "yf": yf,
                          "tf": tf, "by": by, "page": str(page)}
                html = self._fetch_post("/show/%s/" % slug, fields)
                self.log("筛选: %s cf=%s af=%s lf=%s yf=%s tf=%s by=%s p=%d"
                         % (slug, cf, af, lf, yf, tf, by, page))
            elif page > 1:
                fields = {"cf": "", "af": "", "lf": "", "yf": "", "tf": "",
                          "by": "", "page": str(page)}
                html = self._fetch_post("/show/%s/" % slug, fields)
                self.log("翻页: %s p=%d" % (slug, page))
            else:
                html = self._fetch("%s/show/%s/" % (self.site_url, slug))
                self.log("分类: %s 第1页 (无筛选)" % slug)
            videos = self._extract_videos(html, main_only=True)
            pagecount = get_pagecount(html)
            total = pagecount * len(videos) if videos else 0
            return {
                "list": videos, "page": page, "pagecount": pagecount,
                "limit": len(videos) or 36, "total": total,
            }
        if cf or af or lf or yf or tf:
            # 聚合"全部"+筛选: 网站无聚合筛选页, 遍历子分类合并(每类只提交自己支持的维度)
            videos, seen = [], set()
            for s_, _n in SUBCATS.get(tid, []):
                fd = FILTER_DATA.get(s_, {})
                c2 = cf if cf in fd.get("cf", []) else ""
                a2 = af if af in fd.get("af", []) else ""
                l2 = lf if lf in fd.get("lf", []) else ""
                y2 = yf if yf in fd.get("yf", []) else ""
                if not (c2 or a2 or l2 or y2 or tf):
                    continue
                fields = {"cf": c2, "af": a2, "lf": l2, "yf": y2,
                          "tf": tf, "by": by, "page": "1"}
                h2 = self._fetch_post("/show/%s/" % s_, fields)
                for v in self._extract_videos(h2, main_only=True):
                    if v["vod_id"] not in seen:
                        seen.add(v["vod_id"])
                        videos.append(v)
            self.log("聚合筛选: %s cf=%s af=%s lf=%s yf=%s -> %d 条"
                     % (tid, cf, af, lf, yf, len(videos)))
            return {
                "list": videos, "page": 1, "pagecount": 1,
                "limit": len(videos) or 1, "total": len(videos),
            }
        # 聚合"全部"无筛选: 与网站导航页一致(主列表, 无分页)
        html = self._fetch("%s/xxyc/%s/" % (self.site_url, tid))
        videos = self._extract_videos(html, main_only=True)
        self.log("聚合分类: %s 主列表 %d 条" % (tid, len(videos)))
        return {
            "list": videos, "page": 1, "pagecount": 1,
            "limit": len(videos) or 1, "total": len(videos),
        }

    # ---------- 搜索 ----------
    def searchContent(self, key, quick, pg="1"):
        kw = urllib.parse.quote(str(key))
        url = "%s/opo/?wd=%s" % (self.site_url, kw)
        # 站点搜索是 POST, 先尝试 GET ?wd=, 失败用 POST
        html = self._fetch(url)
        if not html or "xxyd/" not in html:
            try:
                h = dict(self.headers)
                rsp = self.fetch("%s/opo/" % self.site_url, headers=h,
                                 timeout=15, data=("wd=" + str(key)).encode("utf-8"))
                html = rsp.text if hasattr(rsp, "text") else str(rsp)
            except Exception:
                pass
        videos = self._extract_videos(html)
        return {"list": videos, "page": 1, "pagecount": 1, "limit": len(videos) or 1,
                "total": len(videos)}

    def searchContentPage(self, key, quick, pg="1"):
        return self.searchContent(key, quick, pg)

    # ---------- 详情 ----------
    def detailContent(self, ids):
        if not ids:
            return {"list": []}
        vid = str(ids[0])
        m = re.search(r'/xxyd/(\d+)', vid)
        vid_num = m.group(1) if m else vid
        # 成人片详情直接拒绝
        if is_adult(vid_num, ""):
            return {"list": []}
        url = vid if vid.startswith("http") else self._fix_url(vid)
        html = self._fetch(url)
        if not html:
            return {"list": []}

        # 片名
        mn = _RE_H1.search(html)
        name = self._clean(mn.group(1)) if mn else ""
        # 封面
        pic = self.default_pic
        mp = _RE_PIC.search(html)
        if mp:
            pic = self._fix_url(mp.group(1))

        # 信息区: 类型/地区/年份, 主演, 导演, 更新
        type_line = ""
        director = ""
        actor = ""
        update = ""
        for row in _RE_DATA_ROW.findall(html):
            if "简介" in row or "desc" in row:
                continue
            spans = re.findall(r'<span[^>]*>([^<]+)</span>', row)
            labels = [self._clean(s).rstrip("：:") for s in spans]
            # 取该行去掉 span 标签后的值
            val = self._clean(re.sub(r'<span[^>]*>[^<]*</span>', '', row))
            val = re.sub(r'\s+', ' ', val).strip()  # 压成一行
            val = re.sub(r'^[\s\|/,]+', '', val).strip()
            if not labels:
                continue
            key = labels[0]
            if key == "类型":
                type_line = val
            elif key == "导演":
                director = val
            elif key == "主演":
                actor = val
            elif key == "更新":
                update = val

        # 副标题
        parts = [x for x in [type_line] if x]
        if update:
            parts.append("更新:" + update)
        remarks = " | ".join(parts)

        # 简介: 优先完整版 #desc, 否则截断版 desc
        content = ""
        md = _RE_DESC_FULL.search(html)
        if md:
            content = self._clean(md.group(1))
        if not content:
            md = _RE_DESC_SHORT.search(html)
            if md:
                content = self._clean(md.group(1))
        # 清理站点推广尾巴
        content = re.sub(r'如果您喜欢.*$', '', content).strip()
        content = re.sub(r'别忘了推荐给你的好友.*$', '', content).strip()
        content = INTRO_PREFIX + ("\n" + content if content else "")

        # ===== 线路 + 剧集 =====
        tab_order = _RE_LINE_TAB.findall(html)  # [(n, 线路名), ...]
        panes = {}
        for pnum, sid, total, loaded in _RE_PANE.findall(html):
            panes[int(pnum)] = {"sid": sid, "total": total, "loaded": loaded}
        # 首屏已加载线路面板的剧集
        eps_by_pane = {}
        ul_blocks = re.findall(r'id="playline(\d+)"[^>]*>([\s\S]*?)</div>', html)
        for pnum, block in ul_blocks:
            eps = [(self._clean(t), self._fix_url(href)) for href, t in _RE_EP.findall(block)]
            if eps:
                eps_by_pane[int(pnum)] = eps

        play_from, play_url = [], []
        for n_str, lname in tab_order:
            n = int(n_str)
            info = panes.get(n, {})
            sid = info.get("sid", "")
            eps = eps_by_pane.get(n)
            if not eps and sid:
                # 调线路接口取剧集
                eps = self._fetch_eps(vid_num, sid)
            if not eps:
                continue
            play_from.append(lname or ("线路%d" % (n + 1)))
            play_url.append("#".join("%s$%s" % (nm, href) for nm, href in eps))

        # 兜底: tab 未覆盖但 HTML 里有剧集
        for n, eps in eps_by_pane.items():
            if n < len(tab_order):
                continue
            play_from.append("线路%d" % (n + 1))
            play_url.append("#".join("%s$%s" % (nm, href) for nm, href in eps))

        return {"list": [{
            "vod_id": vid, "vod_name": name or vid_num, "vod_pic": pic,
            "vod_content": content, "vod_actor": actor, "vod_director": director,
            "vod_remarks": remarks,
            "vod_play_from": "$$$".join(play_from) if play_from else "线路",
            "vod_play_url": "$$$".join(play_url) if play_url else "",
        }]}

    def _fetch_eps(self, vid, sid):
        """从 /play-eps/{vod}-{sid}/ 取剧集 JSON: [{u,t},...]"""
        url = "%s/play-eps/%s-%s/" % (self.site_url, vid, sid)
        txt = self._fetch(url, timeout=12)
        if not txt:
            return []
        try:
            data = json.loads(txt)
            eps = []
            for it in data:
                u = it.get("u", "")
                t = it.get("t", "")
                if u:
                    eps.append((self._clean(t), self._fix_url(u)))
            return eps
        except Exception:
            return []

    def _encode_nonascii(self, url):
        """对 URL 中非 ASCII 字符做 percent-encode(等价浏览器自动编码行为)。
        只动中文等字符, 不碰已有的 %XX 序列与 ASCII 结构, 否则会二次编码破坏 URL。
        实测: 网站播放页 videoSrc 可能含中文路径(如 /HD中字/index.m3u8),
        浏览器打开能播(#EXTM3U 47KB), 不编码则播放器报 ascii codec 错误。"""
        if not url or url.isascii():
            return url
        return re.sub(r'[^\x00-\x7F]+',
                      lambda m: urllib.parse.quote(m.group(0)), url)

    # ---------- 播放 ----------
    def playerContent(self, flag, id, vipFlags):
        play_page = id if id.startswith("http") else self._fix_url(id)
        now = int(time.time())
        if play_page in self._play_cache:
            ts, res = self._play_cache[play_page]
            if now - ts < 600:
                return res
        html = self._fetch(play_page)
        url = ""
        mv = _RE_VIDEOSRC.search(html or "")
        if mv:
            url = self._fix_url(mv.group(1))
            url = self._encode_nonascii(url)
        if url and (".m3u8" in url.lower() or ".mp4" in url.lower()):
            res = {"parse": 0, "playUrl": "", "url": url,
                   "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}
        else:
            res = {"parse": 1, "playUrl": "", "url": play_page,
                   "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}
        self._play_cache[play_page] = (now, res)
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
            rsp = self.fetch(url, headers={"User-Agent": UA, "Referer": self.site_url + "/"}, timeout=15)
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
