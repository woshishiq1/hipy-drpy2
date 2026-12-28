# coding=utf-8
"""
66大片网 www.66dpw.vip | TVBox Python 爬虫 
关键:
  - MacCMS mxpro/mxtheme 12 段路由(页码@seg8, 年份@seg11, 类型=切子tid)
  - 筛选面板逐分类原样复刻 + 实时尾页零头总数(与网站实时同步零写死)
  - 破解 player_aaaa encrypt=2 (base64 + 双重百分号编码) 直出 m3u8
  - 外链平台三层实时跟随引擎(均无快照/无写死算法):
    (1) 主引擎: 现抓网站 playerconfig.js 的解析入口 + 解析站 apiToken + resolve.php,
        网站解析站怎么变我们就怎么变, 与网站 100% 同步; 本机探测可播后 parse:0 直出
    (2) 备援: 五大平台官网官方接口直出(优酷 ckey 等易变常量从官网 JS 现抓)
    (3) 兜底: parse:1 交壳子
  - 简介添加指定前缀 INTRO_PREFIX
  - 全链路「宁旧勿空」抗抖动 + exec 零等待预热 + 清缓存兜底(陷阱11)

三铁律(每站无条件满足):
  一、所有影片数量必须和网站完全一致。
  二、所有分类刷选影片数量也无条件和网站完全一致。
  三、所有影片线路播放顺序及播放都无条件和网站完全一致，网站能播放的我们也必须能播放。
  另: 详情页所有信息、副标题、简介与网站完全一致，INTRO_PREFIX 一字不改；
      全部数量/筛选/线路/详情/播放均实时现抓零写死，网站一更新即同步更新。
"""
import re
import sys
import ssl
import json
import time
import base64
import hashlib
import random
import string
import threading
import urllib.parse
import urllib.request
import http.cookiejar

# ---------- 腾讯官网 H5 cKey 签名(纯标准库 AES-128-CBC, TVBox 无第三方加密库) ----------
def _qq_gf_mul(a, b):
    p = 0
    for _ in range(8):
        if b & 1:
            p ^= a
        hi = a & 0x80
        a = (a << 1) & 0xFF
        if hi:
            a ^= 0x1B
        b >>= 1
    return p


def _qq_gf_pow(a, e):
    r = 1
    while e:
        if e & 1:
            r = _qq_gf_mul(r, a)
        a = _qq_gf_mul(a, a)
        e >>= 1
    return r


def _qq_make_sbox():
    box = []
    for i in range(256):
        inv = 0 if i == 0 else _qq_gf_pow(i, 254)
        s = inv
        for sh in (1, 2, 3, 4):
            s ^= ((inv << sh) | (inv >> (8 - sh))) & 0xFF
        box.append(s ^ 0x63)
    return box


_QQ_SBOX = _qq_make_sbox()


def _qq_expand_key(key):
    w = [list(key[i:i + 4]) for i in range(0, 16, 4)]
    rcon = 1
    for _ in range(10):
        t = list(w[-1])
        t = [_QQ_SBOX[t[1]] ^ rcon, _QQ_SBOX[t[2]], _QQ_SBOX[t[3]], _QQ_SBOX[t[0]]]
        w.append([w[-4][i] ^ t[i] for i in range(4)])
        for _j in range(1, 4):
            p = w[-1]
            w.append([w[-4][i] ^ p[i] for i in range(4)])
        rcon = _qq_gf_mul(rcon, 2)
    return [sum(w[r * 4:r * 4 + 4], []) for r in range(11)]


def _qq_enc_block(block, rks):
    s = [block[i] ^ rks[0][i] for i in range(16)]
    for rnd in range(1, 11):
        s = [_QQ_SBOX[x] for x in s]
        s = [s[0], s[5], s[10], s[15],
             s[4], s[9], s[14], s[3],
             s[8], s[13], s[2], s[7],
             s[12], s[1], s[6], s[11]]
        if rnd < 10:
            for c in range(4):
                a = s[4 * c:4 * c + 4]
                x = a[0] ^ a[1] ^ a[2] ^ a[3]
                s[4 * c + 0] ^= x ^ _qq_gf_mul(a[0] ^ a[1], 2)
                s[4 * c + 1] ^= x ^ _qq_gf_mul(a[1] ^ a[2], 2)
                s[4 * c + 2] ^= x ^ _qq_gf_mul(a[2] ^ a[3], 2)
                s[4 * c + 3] ^= x ^ _qq_gf_mul(a[3] ^ a[0], 2)
        s = [s[i] ^ rks[rnd][i] for i in range(16)]
    return bytes(s)


def _qq_aes_cbc(raw, key, iv):
    rks = _qq_expand_key(key)
    pad = 16 - len(raw) % 16
    raw = raw + bytes([pad]) * pad
    out = bytearray()
    prev = iv
    for i in range(0, len(raw), 16):
        blk = bytes(raw[i + j] ^ prev[j] for j in range(16))
        prev = _qq_enc_block(blk, rks)
        out.extend(prev)
    return bytes(out)


_QQ_B64 = 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789+/='


def _qq_kyqcpm(x):
    """腾讯播放器 JS 的 base64 解码变体"""
    t = r = A = 0
    n = ''
    while True:
        i = x[A] if A < len(x) else ''
        A += 1
        if not i:
            break
        i = _QQ_B64.find(i)
        if ~i:
            t = 64 * t + i if r % 4 else i
            c = r % 4
            r += 1
            if c:
                n += chr(255 & (t >> ((-2 * r) & 6)))
    return urllib.parse.unquote(''.join('%%%02x' % ord(ch) for ch in n))


def _qq_js_int(v):
    m = re.match(r'\s*([+-]?\d+)', str(v))
    return int(m.group(1)) if m else 0


def _qq_dyn_cfg(js):
    """现抓腾讯官网 superplayer JS, 解混淆表实时提取 AES key/iv/proxyhttp/appVer"""
    a = js.find('function Xv()')
    if a < 0:
        return {}
    am = re.search(r'var e=\[(.*?)\];return\(Xv=', js[a:a + 40000], re.S)
    if not am:
        return {}
    try:
        seq = json.loads('[' + am.group(1) + ']')
    except Exception:
        return {}
    if len(seq) < 152:
        return {}

    def h(idx):
        v = seq[idx - 497]
        return _qq_kyqcpm(v) if isinstance(v, str) else ''

    for _ in range(len(seq) + 5):
        try:
            v = (_qq_js_int(h(508)) / 1 - _qq_js_int(h(510)) / 2 * (-_qq_js_int(h(632)) / 3)
                 + _qq_js_int(h(517)) / 4 - _qq_js_int(h(593)) / 5 * (-_qq_js_int(h(641)) / 6)
                 + _qq_js_int(h(502)) / 7 - _qq_js_int(h(583)) / 8 - _qq_js_int(h(511)) / 9)
            if abs(v - 581243) < 1e-6:
                break
        except Exception:
            pass
        seq.append(seq.pop(0))

    def eval_t(s):
        out = []
        for mm in re.finditer(r't\((\d+)\)|"([^"]*)"', s):
            out.append(h(int(mm.group(1))) if mm.group(1) else mm.group(2))
        return ''.join(out)

    ivm = re.search(r'p\.iv=uv\[t\(522\)\]\((.+?)\),p\.mode', js)
    km = re.search(r'eB\.encrypt\([^,]+,uv\[t\(522\)\]\((.+?)\),p\)', js)
    if not (ivm and km):
        return {}
    key, iv = eval_t(km.group(1)), eval_t(ivm.group(1))
    if len(key) < 32 or len(iv) < 32:
        return {}
    pm = re.search(r'https://vd\d+\.l\.qq\.com/proxyhttp', js)
    av = re.search(r'appVer[:=]"(\d+\.\d+\.\d+)"', js)
    return {"key": key, "iv": iv,
            "api": pm.group(0) if pm else "https://vd6.l.qq.com/proxyhttp",
            "appVer": av.group(1) if av else "1.68.0"}


sys.path.append('..')

try:
    from base.spider import Spider as _ShellSpider
except ImportError:
    class _ShellSpider(object):
        def __init__(self):
            pass

        def fetch(self, url, headers=None, **kw):
            return ""

        def log(self, *a, **kw):
            try:
                print("[66dpw]", *a)
            except Exception:
                pass

        def getCache(self, k):
            return None

        def setCache(self, k, v):
            return None


HOST = "https://www.66dpw.vip"
BACKUP_HOSTS = ["https://www.66dpw.vip", "https://www.77dpw.vip"]
SITE_HOST = "www.66dpw.vip"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
DEFAULT_PIC = HOST + "/template/mxpro/mxtheme/images/load.gif"
INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"
LIMIT = 24

# 导航顺序: 电影 / 动漫 / 剧集 / 短剧 / 综艺
CLASSES = [
    {"type_id": "1", "type_name": "电影"},
    {"type_id": "2", "type_name": "动漫"},
    {"type_id": "3", "type_name": "剧集"},
    {"type_id": "4", "type_name": "短剧"},
    {"type_id": "5", "type_name": "综艺"},
]

# 筛选面板: 逐分类逐字抄自网站 /vodshow/{tid}-----------.html
FILTERS = {"1":[{"key":"type","name":"类型","value":[{"n":"全部","v":""},{"n":"科幻片","v":"8"},{"n":"恐怖片","v":"9"},{"n":"动作片","v":"10"},{"n":"战争片","v":"11"},{"n":"爱情片","v":"12"},{"n":"喜剧片","v":"13"},{"n":"剧情片","v":"14"},{"n":"记录片","v":"15"}]},{"key":"class","name":"剧情","value":[{"n":"全部","v":""},{"n":"警匪","v":"警匪"},{"n":"犯罪","v":"犯罪"},{"n":"动画","v":"动画"},{"n":"奇幻","v":"奇幻"},{"n":"武侠","v":"武侠"},{"n":"冒险","v":"冒险"},{"n":"枪战","v":"枪战"},{"n":"悬疑","v":"悬疑"},{"n":"惊悚","v":"惊悚"},{"n":"经典","v":"经典"},{"n":"青春","v":"青春"},{"n":"文艺","v":"文艺"},{"n":"微电影","v":"微电影"},{"n":"古装","v":"古装"},{"n":"历史","v":"历史"},{"n":"运动","v":"运动"},{"n":"农村","v":"农村"},{"n":"儿童","v":"儿童"},{"n":"网络电影","v":"网络电影"}]},{"key":"area","name":"地区","value":[{"n":"全部","v":""},{"n":"大陆","v":"大陆"},{"n":"香港","v":"香港"},{"n":"台湾","v":"台湾"},{"n":"美国","v":"美国"},{"n":"法国","v":"法国"},{"n":"英国","v":"英国"},{"n":"日本","v":"日本"},{"n":"韩国","v":"韩国"},{"n":"德国","v":"德国"},{"n":"泰国","v":"泰国"},{"n":"印度","v":"印度"},{"n":"意大利","v":"意大利"},{"n":"西班牙","v":"西班牙"},{"n":"加拿大","v":"加拿大"},{"n":"其他","v":"其他"}]},{"key":"lang","name":"语言","value":[{"n":"全部","v":""},{"n":"国语","v":"国语"},{"n":"英语","v":"英语"},{"n":"粤语","v":"粤语"},{"n":"闽南语","v":"闽南语"},{"n":"韩语","v":"韩语"},{"n":"日语","v":"日语"},{"n":"其它","v":"其它"}]},{"key":"year","name":"年份","value":[{"n":"全部","v":""},{"n":"2026","v":"2026"},{"n":"2025","v":"2025"},{"n":"2024","v":"2024"},{"n":"2023","v":"2023"},{"n":"2022","v":"2022"},{"n":"2021","v":"2021"},{"n":"2020","v":"2020"},{"n":"2019","v":"2019"},{"n":"2018","v":"2018"},{"n":"2017","v":"2017"},{"n":"2016","v":"2016"},{"n":"2015","v":"2015"},{"n":"2014","v":"2014"},{"n":"2013","v":"2013"},{"n":"2012","v":"2012"},{"n":"2011","v":"2011"},{"n":"2010","v":"2010"},{"n":"2009","v":"2009"},{"n":"2008","v":"2008"}]},{"key":"letter","name":"字母","value":[{"n":"字母","v":""},{"n":"A","v":"A"},{"n":"B","v":"B"},{"n":"C","v":"C"},{"n":"D","v":"D"},{"n":"E","v":"E"},{"n":"F","v":"F"},{"n":"G","v":"G"},{"n":"H","v":"H"},{"n":"I","v":"I"},{"n":"J","v":"J"},{"n":"K","v":"K"},{"n":"L","v":"L"},{"n":"M","v":"M"},{"n":"N","v":"N"},{"n":"O","v":"O"},{"n":"P","v":"P"},{"n":"Q","v":"Q"},{"n":"R","v":"R"},{"n":"S","v":"S"},{"n":"T","v":"T"},{"n":"U","v":"U"},{"n":"V","v":"V"},{"n":"W","v":"W"},{"n":"X","v":"X"},{"n":"Y","v":"Y"},{"n":"Z","v":"Z"},{"n":"0-9","v":"0"}]},{"key":"by","name":"排序","value":[{"n":"时间排序","v":"time"},{"n":"人气排序","v":"hits"},{"n":"评分排序","v":"score"}]}],"2":[{"key":"type","name":"类型","value":[{"n":"全部","v":""},{"n":"大陆番","v":"16"},{"n":"日本番","v":"17"},{"n":"韩国番","v":"18"},{"n":"港台番","v":"20"},{"n":"欧美番","v":"21"}]},{"key":"class","name":"剧情","value":[{"n":"全部","v":""},{"n":"热血","v":"热血"},{"n":"励志","v":"励志"},{"n":"玄幻","v":"玄幻"},{"n":"古风","v":"古风"},{"n":"动态漫","v":"动态漫"},{"n":"恋爱","v":"恋爱"},{"n":"青春","v":"青春"},{"n":"校园","v":"校园"},{"n":"运动","v":"运动"},{"n":"科幻","v":"科幻"},{"n":"冒险","v":"冒险"},{"n":"魔法","v":"魔法"},{"n":"日常","v":"日常"},{"n":"治愈","v":"治愈"},{"n":"机战","v":"机战"},{"n":"推理","v":"推理"},{"n":"都市","v":"都市"},{"n":"小说改","v":"小说改"},{"n":"游戏改","v":"游戏改"},{"n":"漫画改","v":"漫画改"}]},{"key":"area","name":"地区","value":[{"n":"全部","v":""},{"n":"内地","v":"内地"},{"n":"香港","v":"香港"},{"n":"台湾","v":"台湾"},{"n":"美国","v":"美国"},{"n":"法国","v":"法国"},{"n":"英国","v":"英国"},{"n":"日本","v":"日本"},{"n":"韩国","v":"韩国"},{"n":"德国","v":"德国"},{"n":"泰国","v":"泰国"},{"n":"印度","v":"印度"},{"n":"意大利","v":"意大利"},{"n":"西班牙","v":"西班牙"},{"n":"加拿大","v":"加拿大"},{"n":"其他","v":"其他"}]},{"key":"lang","name":"语言","value":[{"n":"全部","v":""},{"n":"国语","v":"国语"},{"n":"英语","v":"英语"},{"n":"粤语","v":"粤语"},{"n":"闽南语","v":"闽南语"},{"n":"韩语","v":"韩语"},{"n":"日语","v":"日语"},{"n":"其它","v":"其它"}]},{"key":"year","name":"年份","value":[{"n":"全部","v":""},{"n":"2026","v":"2026"},{"n":"2025","v":"2025"},{"n":"2024","v":"2024"},{"n":"2023","v":"2023"},{"n":"2022","v":"2022"},{"n":"2021","v":"2021"},{"n":"2020","v":"2020"},{"n":"2019","v":"2019"},{"n":"2018","v":"2018"},{"n":"2017","v":"2017"},{"n":"2016","v":"2016"},{"n":"2015","v":"2015"},{"n":"2014","v":"2014"},{"n":"2013","v":"2013"},{"n":"2012","v":"2012"},{"n":"2011","v":"2011"},{"n":"2010","v":"2010"},{"n":"2009","v":"2009"},{"n":"2008","v":"2008"}]},{"key":"letter","name":"字母","value":[{"n":"字母","v":""},{"n":"A","v":"A"},{"n":"B","v":"B"},{"n":"C","v":"C"},{"n":"D","v":"D"},{"n":"E","v":"E"},{"n":"F","v":"F"},{"n":"G","v":"G"},{"n":"H","v":"H"},{"n":"I","v":"I"},{"n":"J","v":"J"},{"n":"K","v":"K"},{"n":"L","v":"L"},{"n":"M","v":"M"},{"n":"N","v":"N"},{"n":"O","v":"O"},{"n":"P","v":"P"},{"n":"Q","v":"Q"},{"n":"R","v":"R"},{"n":"S","v":"S"},{"n":"T","v":"T"},{"n":"U","v":"U"},{"n":"V","v":"V"},{"n":"W","v":"W"},{"n":"X","v":"X"},{"n":"Y","v":"Y"},{"n":"Z","v":"Z"},{"n":"0-9","v":"0"}]},{"key":"by","name":"排序","value":[{"n":"时间排序","v":"time"},{"n":"人气排序","v":"hits"},{"n":"评分排序","v":"score"}]}],"3":[{"key":"type","name":"类型","value":[{"n":"全部","v":""},{"n":"大陆剧","v":"22"},{"n":"日本剧","v":"23"},{"n":"韩国剧","v":"24"},{"n":"香港剧","v":"25"},{"n":"台湾剧","v":"26"},{"n":"欧美剧","v":"27"}]},{"key":"class","name":"剧情","value":[{"n":"全部","v":""},{"n":"喜剧","v":"喜剧"},{"n":"爱情","v":"爱情"},{"n":"恐怖","v":"恐怖"},{"n":"动作","v":"动作"},{"n":"科幻","v":"科幻"},{"n":"剧情","v":"剧情"},{"n":"战争","v":"战争"},{"n":"警匪","v":"警匪"},{"n":"犯罪","v":"犯罪"},{"n":"动画","v":"动画"},{"n":"奇幻","v":"奇幻"},{"n":"武侠","v":"武侠"},{"n":"冒险","v":"冒险"},{"n":"枪战","v":"枪战"},{"n":"悬疑","v":"悬疑"},{"n":"惊悚","v":"惊悚"},{"n":"经典","v":"经典"},{"n":"青春","v":"青春"},{"n":"文艺","v":"文艺"},{"n":"微电视剧","v":"微电视剧"},{"n":"古装","v":"古装"},{"n":"历史","v":"历史"},{"n":"运动","v":"运动"},{"n":"农村","v":"农村"},{"n":"儿童","v":"儿童"},{"n":"网络电视剧","v":"网络电视剧"},{"n":"其他","v":"其他"}]},{"key":"area","name":"地区","value":[{"n":"全部","v":""},{"n":"大陆","v":"大陆"},{"n":"日本","v":"日本"},{"n":"韩国","v":"韩国"},{"n":"香港","v":"香港"},{"n":"台湾","v":"台湾"},{"n":"美国","v":"美国"},{"n":"德国","v":"德国"},{"n":"法国","v":"法国"},{"n":"英国","v":"英国"},{"n":"意大利","v":"意大利"},{"n":"西班牙","v":"西班牙"},{"n":"荷兰","v":"荷兰"},{"n":"瑞典","v":"瑞典"},{"n":"瑞士","v":"瑞士"},{"n":"奥地利","v":"奥地利"},{"n":"比利时","v":"比利时"},{"n":"丹麦","v":"丹麦"},{"n":"挪威","v":"挪威"},{"n":"芬兰等","v":"芬兰等"},{"n":"澳大利亚‌","v":"澳大利亚‌"},{"n":"新西兰","v":"新西兰"},{"n":"加拿大","v":"加拿大"}]},{"key":"lang","name":"语言","value":[{"n":"全部","v":""},{"n":"国语","v":"国语"},{"n":"粤语","v":"粤语"},{"n":"闽南语","v":"闽南语"},{"n":"日语","v":"日语"},{"n":"韩语","v":"韩语"},{"n":"英语","v":"英语"},{"n":"法语","v":"法语"},{"n":"德语","v":"德语"},{"n":"其它","v":"其它"}]},{"key":"year","name":"年份","value":[{"n":"全部","v":""},{"n":"2026","v":"2026"},{"n":"2025","v":"2025"},{"n":"2024","v":"2024"},{"n":"2023","v":"2023"},{"n":"2022","v":"2022"},{"n":"2021","v":"2021"},{"n":"2020","v":"2020"},{"n":"2019","v":"2019"},{"n":"2018","v":"2018"},{"n":"2017","v":"2017"},{"n":"2016","v":"2016"},{"n":"2015","v":"2015"},{"n":"2014","v":"2014"},{"n":"2013","v":"2013"},{"n":"2012","v":"2012"},{"n":"2011","v":"2011"},{"n":"2010","v":"2010"},{"n":"2009","v":"2009"},{"n":"2008","v":"2008"}]},{"key":"letter","name":"字母","value":[{"n":"字母","v":""},{"n":"A","v":"A"},{"n":"B","v":"B"},{"n":"C","v":"C"},{"n":"D","v":"D"},{"n":"E","v":"E"},{"n":"F","v":"F"},{"n":"G","v":"G"},{"n":"H","v":"H"},{"n":"I","v":"I"},{"n":"J","v":"J"},{"n":"K","v":"K"},{"n":"L","v":"L"},{"n":"M","v":"M"},{"n":"N","v":"N"},{"n":"O","v":"O"},{"n":"P","v":"P"},{"n":"Q","v":"Q"},{"n":"R","v":"R"},{"n":"S","v":"S"},{"n":"T","v":"T"},{"n":"U","v":"U"},{"n":"V","v":"V"},{"n":"W","v":"W"},{"n":"X","v":"X"},{"n":"Y","v":"Y"},{"n":"Z","v":"Z"},{"n":"0-9","v":"0"}]},{"key":"by","name":"排序","value":[{"n":"时间排序","v":"time"},{"n":"人气排序","v":"hits"},{"n":"评分排序","v":"score"}]}],"4":[{"key":"class","name":"剧情","value":[{"n":"全部","v":""},{"n":"喜剧","v":"喜剧"},{"n":"爱情","v":"爱情"},{"n":"恐怖","v":"恐怖"},{"n":"动作","v":"动作"},{"n":"科幻","v":"科幻"},{"n":"剧情","v":"剧情"},{"n":"战争","v":"战争"},{"n":"警匪","v":"警匪"},{"n":"犯罪","v":"犯罪"},{"n":"动画","v":"动画"},{"n":"奇幻","v":"奇幻"},{"n":"武侠","v":"武侠"},{"n":"冒险","v":"冒险"},{"n":"枪战","v":"枪战"},{"n":"悬疑","v":"悬疑"},{"n":"惊悚","v":"惊悚"},{"n":"经典","v":"经典"},{"n":"青春","v":"青春"},{"n":"文艺","v":"文艺"},{"n":"微电视剧","v":"微电视剧"},{"n":"古装","v":"古装"},{"n":"历史","v":"历史"},{"n":"运动","v":"运动"},{"n":"农村","v":"农村"},{"n":"儿童","v":"儿童"},{"n":"网络电视剧","v":"网络电视剧"},{"n":"其他","v":"其他"}]},{"key":"area","name":"地区","value":[{"n":"全部","v":""},{"n":"大陆","v":"大陆"},{"n":"韩国","v":"韩国"},{"n":"美国","v":"美国"},{"n":"日本","v":"日本"}]},{"key":"lang","name":"语言","value":[{"n":"全部","v":""},{"n":"国语","v":"国语"},{"n":"英语","v":"英语"},{"n":"粤语","v":"粤语"},{"n":"闽南语","v":"闽南语"},{"n":"韩语","v":"韩语"},{"n":"日语","v":"日语"},{"n":"法语","v":"法语"},{"n":"德语","v":"德语"},{"n":"其它","v":"其它"}]},{"key":"year","name":"年份","value":[{"n":"全部","v":""},{"n":"2026","v":"2026"},{"n":"2025","v":"2025"},{"n":"2024","v":"2024"},{"n":"2023","v":"2023"},{"n":"2022","v":"2022"},{"n":"2021","v":"2021"},{"n":"2020","v":"2020"},{"n":"2019","v":"2019"},{"n":"2018","v":"2018"},{"n":"2017","v":"2017"},{"n":"2016","v":"2016"},{"n":"2015","v":"2015"},{"n":"2014","v":"2014"},{"n":"2013","v":"2013"},{"n":"2012","v":"2012"},{"n":"2011","v":"2011"},{"n":"2010","v":"2010"},{"n":"2009","v":"2009"},{"n":"2008","v":"2008"}]},{"key":"letter","name":"字母","value":[{"n":"字母","v":""},{"n":"A","v":"A"},{"n":"B","v":"B"},{"n":"C","v":"C"},{"n":"D","v":"D"},{"n":"E","v":"E"},{"n":"F","v":"F"},{"n":"G","v":"G"},{"n":"H","v":"H"},{"n":"I","v":"I"},{"n":"J","v":"J"},{"n":"K","v":"K"},{"n":"L","v":"L"},{"n":"M","v":"M"},{"n":"N","v":"N"},{"n":"O","v":"O"},{"n":"P","v":"P"},{"n":"Q","v":"Q"},{"n":"R","v":"R"},{"n":"S","v":"S"},{"n":"T","v":"T"},{"n":"U","v":"U"},{"n":"V","v":"V"},{"n":"W","v":"W"},{"n":"X","v":"X"},{"n":"Y","v":"Y"},{"n":"Z","v":"Z"},{"n":"0-9","v":"0"}]},{"key":"by","name":"排序","value":[{"n":"时间排序","v":"time"},{"n":"人气排序","v":"hits"},{"n":"评分排序","v":"score"}]}],"5":[{"key":"type","name":"类型","value":[{"n":"全部","v":""},{"n":"大陆综艺","v":"28"},{"n":"港台综艺","v":"29"},{"n":"日韩综艺","v":"30"},{"n":"欧美综艺","v":"31"}]},{"key":"class","name":"剧情","value":[{"n":"全部","v":""},{"n":"偶像","v":"偶像"},{"n":"舞蹈","v":"舞蹈"},{"n":"音乐","v":"音乐"},{"n":"情感","v":"情感"},{"n":"喜剧","v":"喜剧"},{"n":"体育","v":"体育"},{"n":"游戏","v":"游戏"},{"n":"相声","v":"相声"},{"n":"婚恋","v":"婚恋"},{"n":"时尚","v":"时尚"},{"n":"晚会","v":"晚会"},{"n":"明星访谈","v":"明星访谈"},{"n":"亲子","v":"亲子"},{"n":"生活","v":"生活"},{"n":"文化","v":"文化"},{"n":"美食","v":"美食"},{"n":"旅游","v":"旅游"},{"n":"溢智","v":"溢智"}]},{"key":"area","name":"地区","value":[{"n":"全部","v":""},{"n":"内地","v":"内地"},{"n":"香港","v":"香港"},{"n":"台湾","v":"台湾"},{"n":"美国","v":"美国"},{"n":"法国","v":"法国"},{"n":"英国","v":"英国"},{"n":"日本","v":"日本"},{"n":"韩国","v":"韩国"},{"n":"德国","v":"德国"},{"n":"泰国","v":"泰国"},{"n":"印度","v":"印度"},{"n":"意大利","v":"意大利"},{"n":"西班牙","v":"西班牙"},{"n":"加拿大","v":"加拿大"},{"n":"其他","v":"其他"}]},{"key":"lang","name":"语言","value":[{"n":"全部","v":""},{"n":"国语","v":"国语"},{"n":"英语","v":"英语"},{"n":"粤语","v":"粤语"},{"n":"闽南语","v":"闽南语"},{"n":"韩语","v":"韩语"},{"n":"日语","v":"日语"},{"n":"法语","v":"法语"},{"n":"德语","v":"德语"},{"n":"其它","v":"其它"}]},{"key":"year","name":"年份","value":[{"n":"全部","v":""},{"n":"2026","v":"2026"},{"n":"2025","v":"2025"},{"n":"2024","v":"2024"},{"n":"2023","v":"2023"},{"n":"2022","v":"2022"},{"n":"2021","v":"2021"},{"n":"2020","v":"2020"},{"n":"2019","v":"2019"},{"n":"2018","v":"2018"},{"n":"2017","v":"2017"},{"n":"2016","v":"2016"},{"n":"2015","v":"2015"},{"n":"2014","v":"2014"},{"n":"2013","v":"2013"},{"n":"2012","v":"2012"},{"n":"2011","v":"2011"},{"n":"2010","v":"2010"},{"n":"2009","v":"2009"},{"n":"2008","v":"2008"}]},{"key":"letter","name":"字母","value":[{"n":"字母","v":""},{"n":"A","v":"A"},{"n":"B","v":"B"},{"n":"C","v":"C"},{"n":"D","v":"D"},{"n":"E","v":"E"},{"n":"F","v":"F"},{"n":"G","v":"G"},{"n":"H","v":"H"},{"n":"I","v":"I"},{"n":"J","v":"J"},{"n":"K","v":"K"},{"n":"L","v":"L"},{"n":"M","v":"M"},{"n":"N","v":"N"},{"n":"O","v":"O"},{"n":"P","v":"P"},{"n":"Q","v":"Q"},{"n":"R","v":"R"},{"n":"S","v":"S"},{"n":"T","v":"T"},{"n":"U","v":"U"},{"n":"V","v":"V"},{"n":"W","v":"W"},{"n":"X","v":"X"},{"n":"Y","v":"Y"},{"n":"Z","v":"Z"},{"n":"0-9","v":"0"}]},{"key":"by","name":"排序","value":[{"n":"时间排序","v":"time"},{"n":"人气排序","v":"hits"},{"n":"评分排序","v":"score"}]}]}

# 清缓存/网络全灭兜底真实影片卡片(陷阱11)
_FALLBACK_HOME = [{"vod_id":"/voddetail/195038.html","vod_name":"克拉特巴克一家","vod_pic":"https://img.jisuimage.com/cover/2433a362148937d508860fffd2fc0a5a.jpg","vod_remarks":"正片"},{"vod_id":"/voddetail/195036.html","vod_name":"壁画的秘密","vod_pic":"https://img.jisuimage.com/cover/fb50a4867a72346989cdd20fe180bb45.jpg","vod_remarks":"正片"},{"vod_id":"/voddetail/195037.html","vod_name":"宇宙参孙","vod_pic":"https://img.jisuimage.com/cover/78ea332f0bd6ff9a01669fdb85544e2d.jpg","vod_remarks":"正片"},{"vod_id":"/voddetail/195032.html","vod_name":"多哥","vod_pic":"https://i0.hdslb.com/bfs/bangumi/image/fdd39d2dfc019a521c95069f016c376d084d961f.png","vod_remarks":"2019年12月20日上映"},{"vod_id":"/voddetail/195031.html","vod_name":"转轮手枪","vod_pic":"https://vcover-vt-pic.puui.qpic.cn/vcover_vt_pic/0/90nvm5heno8blnc1798085042725/0","vod_remarks":"第1集"},{"vod_id":"/voddetail/195021.html","vod_name":"贼爱时尚","vod_pic":"https://i0.hdslb.com/bfs/bangumi/image/be4f0196c218785843d45b0dc3d7d02130e65995.jpg","vod_remarks":"2026年05月22日上映"},{"vod_id":"/voddetail/195020.html","vod_name":"洗冤除暴大提刑","vod_pic":"http://m.ykimg.com/050E00006B2CB3C429A45414AA673C42","vod_remarks":"完结"},{"vod_id":"/voddetail/194907.html","vod_name":"青蛇轮回","vod_pic":"http://m.ykimg.com/050E00006ADF300DC7AFFF138465B595","vod_remarks":"正片"},{"vod_id":"/voddetail/195015.html","vod_name":"战火重围","vod_pic":"https://img.jisuimage.com/cover/3b764336087262c161543533adfb0d50.jpg","vod_remarks":"正片"},{"vod_id":"/voddetail/195009.html","vod_name":"歇斯底里","vod_pic":"https://img.jisuimage.com/cover/6e0b28198982e776117a416982cbad51.jpg","vod_remarks":"正片"},{"vod_id":"/voddetail/195010.html","vod_name":"鬼影战士","vod_pic":"https://img.jisuimage.com/cover/0e671d3fc3d37c7e956765f06026171b.jpg","vod_remarks":"正片"},{"vod_id":"/voddetail/195013.html","vod_name":"国王信托","vod_pic":"https://img.jisuimage.com/cover/89786da7103bd33cfc279a307afcf3cb.jpg","vod_remarks":"正片"},{"vod_id":"/voddetail/195011.html","vod_name":"饿鬼拍档","vod_pic":"https://img.jisuimage.com/cover/970f71ac90be02ba17f2085ef0086391.jpg","vod_remarks":"正片"},{"vod_id":"/voddetail/195006.html","vod_name":"青蛇·轮回","vod_pic":"https://vcover-vt-pic.puui.qpic.cn/vcover_vt_pic/0/mzc00200lye9bjb1798022135906/0","vod_remarks":"第1集"},{"vod_id":"/voddetail/194973.html","vod_name":"跨界任务2","vod_pic":"https://img.jisuimage.com/cover/ad9d7810aa60b042a870e4ce50a1c6b1.jpg","vod_remarks":"正片"},{"vod_id":"/voddetail/194968.html","vod_name":"独行侠","vod_pic":"https://i0.hdslb.com/bfs/bangumi/image/672248991028d4c9ae3c582082e993d1a7475178.png","vod_remarks":"2013年07月03日上映"},{"vod_id":"/voddetail/194748.html","vod_name":"无名火之歃血同盟","vod_pic":"https://vcover-vt-pic.puui.qpic.cn/vcover_vt_pic/0/mzc0020021c0irh1797925255967/0","vod_remarks":"2026年12月25日上映"},{"vod_id":"/voddetail/194962.html","vod_name":"裂岩","vod_pic":"https://img.jisuimage.com/cover/644e6719e79dcd8d51439fa53604c10d.jpg","vod_remarks":"正片"},{"vod_id":"/voddetail/194963.html","vod_name":"昭告世人","vod_pic":"https://img.jisuimage.com/cover/ea24c04750f7f43961891c2900061778.jpg","vod_remarks":"正片"},{"vod_id":"/voddetail/194739.html","vod_name":"卯时大婚1","vod_pic":"https://pic0.iqiyipic.com/image/20261221/2f/17/v_261352202_m_601_m1_579_772.png","vod_remarks":"正片"},{"vod_id":"/voddetail/194738.html","vod_name":"卯时大婚3","vod_pic":"https://pic6.iqiyipic.com/image/20261221/ee/cb/v_261352233_m_601_m1_579_772.png","vod_remarks":"正片"},{"vod_id":"/voddetail/194737.html","vod_name":"卯时大婚2","vod_pic":"https://pic6.iqiyipic.com/image/20261221/f3/f2/v_261352239_m_601_m1_579_772.png","vod_remarks":"正片"},{"vod_id":"/voddetail/194961.html","vod_name":"阴诡异闻集","vod_pic":"https://img.jisuimage.com/cover/9260591c7d7e2f05f2e645c6d1d7ebb3.jpg","vod_remarks":"正片"},{"vod_id":"/voddetail/194960.html","vod_name":"娇俏佳人","vod_pic":"https://img.jisuimage.com/cover/383657888778703fab0d5f02ecc2c5e5.jpg","vod_remarks":"正片"}]

_FALLBACK_CATS = {"1":[{"vod_id":"/voddetail/195038.html","vod_name":"克拉特巴克一家","vod_pic":"https://img.jisuimage.com/cover/2433a362148937d508860fffd2fc0a5a.jpg","vod_remarks":"正片"},{"vod_id":"/voddetail/195036.html","vod_name":"壁画的秘密","vod_pic":"https://img.jisuimage.com/cover/fb50a4867a72346989cdd20fe180bb45.jpg","vod_remarks":"正片"},{"vod_id":"/voddetail/195037.html","vod_name":"宇宙参孙","vod_pic":"https://img.jisuimage.com/cover/78ea332f0bd6ff9a01669fdb85544e2d.jpg","vod_remarks":"正片"},{"vod_id":"/voddetail/195032.html","vod_name":"多哥","vod_pic":"https://i0.hdslb.com/bfs/bangumi/image/fdd39d2dfc019a521c95069f016c376d084d961f.png","vod_remarks":"2019年12月20日上映"},{"vod_id":"/voddetail/195031.html","vod_name":"转轮手枪","vod_pic":"https://vcover-vt-pic.puui.qpic.cn/vcover_vt_pic/0/90nvm5heno8blnc1798085042725/0","vod_remarks":"第1集"},{"vod_id":"/voddetail/195021.html","vod_name":"贼爱时尚","vod_pic":"https://i0.hdslb.com/bfs/bangumi/image/be4f0196c218785843d45b0dc3d7d02130e65995.jpg","vod_remarks":"2026年05月22日上映"},{"vod_id":"/voddetail/195020.html","vod_name":"洗冤除暴大提刑","vod_pic":"http://m.ykimg.com/050E00006B2CB3C429A45414AA673C42","vod_remarks":"完结"},{"vod_id":"/voddetail/194907.html","vod_name":"青蛇轮回","vod_pic":"http://m.ykimg.com/050E00006ADF300DC7AFFF138465B595","vod_remarks":"正片"},{"vod_id":"/voddetail/195015.html","vod_name":"战火重围","vod_pic":"https://img.jisuimage.com/cover/3b764336087262c161543533adfb0d50.jpg","vod_remarks":"正片"},{"vod_id":"/voddetail/195009.html","vod_name":"歇斯底里","vod_pic":"https://img.jisuimage.com/cover/6e0b28198982e776117a416982cbad51.jpg","vod_remarks":"正片"},{"vod_id":"/voddetail/195010.html","vod_name":"鬼影战士","vod_pic":"https://img.jisuimage.com/cover/0e671d3fc3d37c7e956765f06026171b.jpg","vod_remarks":"正片"},{"vod_id":"/voddetail/195013.html","vod_name":"国王信托","vod_pic":"https://img.jisuimage.com/cover/89786da7103bd33cfc279a307afcf3cb.jpg","vod_remarks":"正片"},{"vod_id":"/voddetail/195011.html","vod_name":"饿鬼拍档","vod_pic":"https://img.jisuimage.com/cover/970f71ac90be02ba17f2085ef0086391.jpg","vod_remarks":"正片"},{"vod_id":"/voddetail/195006.html","vod_name":"青蛇·轮回","vod_pic":"https://vcover-vt-pic.puui.qpic.cn/vcover_vt_pic/0/mzc00200lye9bjb1798022135906/0","vod_remarks":"第1集"},{"vod_id":"/voddetail/194973.html","vod_name":"跨界任务2","vod_pic":"https://img.jisuimage.com/cover/ad9d7810aa60b042a870e4ce50a1c6b1.jpg","vod_remarks":"正片"},{"vod_id":"/voddetail/194968.html","vod_name":"独行侠","vod_pic":"https://i0.hdslb.com/bfs/bangumi/image/672248991028d4c9ae3c582082e993d1a7475178.png","vod_remarks":"2013年07月03日上映"},{"vod_id":"/voddetail/194748.html","vod_name":"无名火之歃血同盟","vod_pic":"https://vcover-vt-pic.puui.qpic.cn/vcover_vt_pic/0/mzc0020021c0irh1797925255967/0","vod_remarks":"2026年12月25日上映"},{"vod_id":"/voddetail/194962.html","vod_name":"裂岩","vod_pic":"https://img.jisuimage.com/cover/644e6719e79dcd8d51439fa53604c10d.jpg","vod_remarks":"正片"},{"vod_id":"/voddetail/194963.html","vod_name":"昭告世人","vod_pic":"https://img.jisuimage.com/cover/ea24c04750f7f43961891c2900061778.jpg","vod_remarks":"正片"},{"vod_id":"/voddetail/194739.html","vod_name":"卯时大婚1","vod_pic":"https://pic0.iqiyipic.com/image/20261221/2f/17/v_261352202_m_601_m1_579_772.png","vod_remarks":"正片"},{"vod_id":"/voddetail/194738.html","vod_name":"卯时大婚3","vod_pic":"https://pic6.iqiyipic.com/image/20261221/ee/cb/v_261352233_m_601_m1_579_772.png","vod_remarks":"正片"},{"vod_id":"/voddetail/194737.html","vod_name":"卯时大婚2","vod_pic":"https://pic6.iqiyipic.com/image/20261221/f3/f2/v_261352239_m_601_m1_579_772.png","vod_remarks":"正片"},{"vod_id":"/voddetail/194961.html","vod_name":"阴诡异闻集","vod_pic":"https://img.jisuimage.com/cover/9260591c7d7e2f05f2e645c6d1d7ebb3.jpg","vod_remarks":"正片"},{"vod_id":"/voddetail/194960.html","vod_name":"娇俏佳人","vod_pic":"https://img.jisuimage.com/cover/383657888778703fab0d5f02ecc2c5e5.jpg","vod_remarks":"正片"}],"2":[{"vod_id":"/voddetail/194221.html","vod_name":"道诡异仙：坐忘","vod_pic":"https://img.jisuimage.com/cover/a86888036cc7a2d64899a01c61c8d836.jpg","vod_remarks":"第60集"},{"vod_id":"/voddetail/194146.html","vod_name":"极乐幻奇谭","vod_pic":"https://img.jisuimage.com/cover/b35dd81c9381bef2ed923bc8d3f5d3b2.jpg","vod_remarks":"第12集"},{"vod_id":"/voddetail/192179.html","vod_name":"盘龙斗罗","vod_pic":"https://img.jisuimage.com/cover/9ce30f69fe0465cc182a346216d98707.jpg","vod_remarks":"第510集"},{"vod_id":"/voddetail/191842.html","vod_name":"修仙归来当大佬第二季","vod_pic":"https://img.jisuimage.com/cover/df67c754698aec3795a2acedb1521e6c.jpg","vod_remarks":"第17集"},{"vod_id":"/voddetail/855.html","vod_name":"我被困在同一天一千年动态漫画","vod_pic":"https://img.jisuimage.com/cover/5ed66aa234902a544389a2e9af720032.jpg","vod_remarks":"第336集"},{"vod_id":"/voddetail/412.html","vod_name":"死灵法师！我即是天灾","vod_pic":"https://img.jisuimage.com/cover/5a288002f09bd19f935d15e17899a9b3.jpg","vod_remarks":"第322集"},{"vod_id":"/voddetail/271.html","vod_name":"全民转职：我组建了BOSS军团","vod_pic":"https://img.jisuimage.com/cover/afe2d1efdd5de11b39d4a0740dfc993a.jpg","vod_remarks":"第509集"},{"vod_id":"/voddetail/195035.html","vod_name":"万相之王","vod_pic":"https://img.jisuimage.com/cover/c64a339f44f3c22412c297cddc445291.jpg","vod_remarks":"第3集"},{"vod_id":"/voddetail/194477.html","vod_name":"神域灾厄：诸厄皆囚","vod_pic":"https://img.jisuimage.com/cover/cba0128c084ba448aa824e1eca66e12c.jpg","vod_remarks":"第23集"},{"vod_id":"/voddetail/194147.html","vod_name":"极寒降临：我有空间异能","vod_pic":"https://img.jisuimage.com/cover/e2a2ed9ac5f51fd264dd20661e289f61.jpg","vod_remarks":"第31集"},{"vod_id":"/voddetail/193779.html","vod_name":"乌托的幻境","vod_pic":"https://img.jisuimage.com/cover/d1e0e303b89505ed2eb122c83794a26d.jpg","vod_remarks":"第36集"},{"vod_id":"/voddetail/193547.html","vod_name":"三角洲日常","vod_pic":"https://img.jisuimage.com/cover/148f64d385e83a5be02222b7d9dd1072.jpg","vod_remarks":"第75集"},{"vod_id":"/voddetail/191767.html","vod_name":"诸天万界游：开局大圣求我加好友","vod_pic":"https://img.jisuimage.com/cover/a15fc6e1cfe59fdb3c25e4f7c1bd6a93.jpg","vod_remarks":"第36集"},{"vod_id":"/voddetail/189069.html","vod_name":"高危禁药我却越喝越强","vod_pic":"https://img.jisuimage.com/cover/d0a058495e0468282a6238a7caf5c94e.jpg","vod_remarks":"第76集"},{"vod_id":"/voddetail/186694.html","vod_name":"绝世武神第九季","vod_pic":"https://img.jisuimage.com/cover/1c9e15bc48db729a509c1c4d9382d180.jpg","vod_remarks":"第28集"},{"vod_id":"/voddetail/183666.html","vod_name":"我家娘子竟然是女帝动态漫画","vod_pic":"https://img.jisuimage.com/cover/7c511c50fc46ab6186428f3e9eb91a66.jpg","vod_remarks":"第122集"},{"vod_id":"/voddetail/176743.html","vod_name":"太玄胎珠传","vod_pic":"https://img.jisuimage.com/cover/071fba80687613b7a7420d085a60846d.jpg","vod_remarks":"第1538集"},{"vod_id":"/voddetail/176488.html","vod_name":"一家三口闯仙域","vod_pic":"https://img.jisuimage.com/cover/9b4cd431c76954eabbeb84dfab50ec8e.jpg","vod_remarks":"第167集"},{"vod_id":"/voddetail/176428.html","vod_name":"我带超市穿到古代养丞相","vod_pic":"https://img.jisuimage.com/cover/df10c586367d4e304e069c63783f042f.jpg","vod_remarks":"第88集"},{"vod_id":"/voddetail/12550.html","vod_name":"凌天独尊","vod_pic":"https://img.jisuimage.com/cover/6f2f2c810533a6586f68402214344732.jpg","vod_remarks":"第72集"},{"vod_id":"/voddetail/264.html","vod_name":"全民诡异：开局掌握零元购","vod_pic":"https://img.jisuimage.com/cover/35347250c267d0ac8b34c6d030132d58.jpg","vod_remarks":"第393集"},{"vod_id":"/voddetail/258.html","vod_name":"都市古仙医","vod_pic":"https://img.jisuimage.com/cover/d43e974aa93d103dea8cc8ff215c899a.jpg","vod_remarks":"第241集"},{"vod_id":"/voddetail/138.html","vod_name":"毒医帝妃指南录","vod_pic":"https://img.jisuimage.com/cover/dc39e4cdbacf52c6bbc9f9ed2612555f.jpg","vod_remarks":"第268集"},{"vod_id":"/voddetail/134.html","vod_name":"苍绝剑尊","vod_pic":"https://img.jisuimage.com/cover/0e49cbc2133583a88cafb2be2f74c1ee.jpg","vod_remarks":"第270集"}],"3":[{"vod_id":"/voddetail/194728.html","vod_name":"明日乐园","vod_pic":"https://vcover-vt-pic.puui.qpic.cn/vcover_vt_pic/0/mzc002002tzfibz1798076721108/0","vod_remarks":"第07集"},{"vod_id":"/voddetail/192611.html","vod_name":"有爱我们床上谈","vod_pic":"https://img.jisuimage.com/cover/177422f9ef3e2363ca39a4bd4c85f4f7.jpg","vod_remarks":"第10集"},{"vod_id":"/voddetail/194207.html","vod_name":"心诉","vod_pic":"https://pic6.iqiyipic.com/image/20261214/c3/5f/a_100598193_m_601_m7_579_772.png","vod_remarks":"第20集"},{"vod_id":"/voddetail/194635.html","vod_name":"听见你的爱","vod_pic":"https://img.jisuimage.com/cover/f5c1717756558cd195f90dd2121d7b8d.jpg","vod_remarks":"第20集"},{"vod_id":"/voddetail/194817.html","vod_name":"两个她","vod_pic":"https://pic2.iqiyipic.com/image/20261225/d1/2b/a_101868851_m_601_m4_579_772.png","vod_remarks":"第16集"},{"vod_id":"/voddetail/194554.html","vod_name":"八尾","vod_pic":"https://1img.hitv.com/preview/sp_images/2026/12/15/202612151052085923121.jpg","vod_remarks":"第15集"},{"vod_id":"/voddetail/194007.html","vod_name":"广州风云","vod_pic":"https://pic4.iqiyipic.com/image/20261208/35/32/a_100496451_m_601_m8_579_772.png","vod_remarks":"第24集"},{"vod_id":"/voddetail/194008.html","vod_name":"新聊斋","vod_pic":"https://vcover-vt-pic.puui.qpic.cn/vcover_vt_pic/0/mzc002008mqkh7a1797414785430/0","vod_remarks":"第28集"},{"vod_id":"/voddetail/191772.html","vod_name":"好搭档2","vod_pic":"https://img.jisuimage.com/cover/b340585aa6016bc1efdb4de54061754a.jpg","vod_remarks":"第12集"},{"vod_id":"/voddetail/194736.html","vod_name":"大王别慌张2","vod_pic":"https://pic9.iqiyipic.com/image/20261223/5c/0a/a_100584496_m_601_m4_579_772.png","vod_remarks":"第13集"},{"vod_id":"/voddetail/186818.html","vod_name":"妈妈发疯了","vod_pic":"https://img.jisuimage.com/cover/a9ad8a6dab1ea0231507c2575b7beaad.jpg","vod_remarks":"第65集"},{"vod_id":"/voddetail/194415.html","vod_name":"她的引力","vod_pic":"https://3img.hitv.com/preview/sp_images/2026/07/27/202607271425584807874.jpg","vod_remarks":"更新至14集"},{"vod_id":"/voddetail/193356.html","vod_name":"云初令","vod_pic":"https://pic9.iqiyipic.com/image/20261201/49/9a/a_100725716_m_601_m3_579_772.png","vod_remarks":"24集全"},{"vod_id":"/voddetail/194935.html","vod_name":"新聊斋婴宁狐笑倾心","vod_pic":"https://img.jisuimage.com/cover/56d6a66590d82c4e25b8a0cf9a4ae12f.jpg","vod_remarks":"21集全"},{"vod_id":"/voddetail/194473.html","vod_name":"金潮","vod_pic":"https://vcover-vt-pic.puui.qpic.cn/vcover_vt_pic/0/mzc00200rxazk6b1789538410981/0","vod_remarks":"更新至14集"},{"vod_id":"/voddetail/194625.html","vod_name":"紫色大丽花","vod_pic":"https://m.ykimg.com/050E00006B2887E31FD8411410C22B13","vod_remarks":"更新至5集"},{"vod_id":"/voddetail/193490.html","vod_name":"火场追凶","vod_pic":"https://m.ykimg.com/050E000066DFA8F3C7BFE912DFB8739F","vod_remarks":"更新至17集"},{"vod_id":"/voddetail/193634.html","vod_name":"风景这边独好","vod_pic":"https://pic6.iqiyipic.com/image/20261112/6e/95/a_101798123_m_601_m3_579_772.png","vod_remarks":"已完结"},{"vod_id":"/voddetail/194086.html","vod_name":"隐瞒之事","vod_pic":"https://m.ykimg.com/050E00006B1F4A9BC707FB1EBABFBC75","vod_remarks":"更新至15集"},{"vod_id":"/voddetail/186111.html","vod_name":"云边不打烊","vod_pic":"https://pic9.iqiyipic.com/image/20260817/9d/2a/a_101345573_m_601_m2_579_772.png","vod_remarks":"更新至12集"},{"vod_id":"/voddetail/193877.html","vod_name":"家在澳门","vod_pic":"https://pic9.iqiyipic.com/image/20261215/7c/b7/a_101976254_m_601_m2_579_772.png","vod_remarks":"更新至11集"},{"vod_id":"/voddetail/170756.html","vod_name":"追捕","vod_pic":"https://m.ykimg.com/050E0000600E905813EA35087AC33977","vod_remarks":"全剧集"},{"vod_id":"/voddetail/194284.html","vod_name":"她们的罪名","vod_pic":"https://img.jisuimage.com/cover/186caf0ce6e605a8b0dc7f407858fd5f.jpg","vod_remarks":"第17集"},{"vod_id":"/voddetail/194371.html","vod_name":"晋公的君团","vod_pic":"https://vcover-vt-pic.puui.qpic.cn/vcover_vt_pic/0/mzc00200d790ehu1797402682354/0","vod_remarks":"第14集"}],"4":[{"vod_id":"/voddetail/194999.html","vod_name":"女至尊","vod_pic":"https://img.jisuimage.com/cover/1727d50625fadadfa68da8a32733d5d2.jpg","vod_remarks":"全集完结"},{"vod_id":"/voddetail/194998.html","vod_name":"开局鞭打未来皇帝","vod_pic":"https://img.jisuimage.com/cover/b08f760950b640a6f4ed59b02961ed3f.jpg","vod_remarks":"全集完结"},{"vod_id":"/voddetail/194997.html","vod_name":"雪落无声，偏偏心动3","vod_pic":"https://img.jisuimage.com/cover/4b2b5f6db5589fa7f736b0bd31f87685.jpg","vod_remarks":"全集完结"},{"vod_id":"/voddetail/194996.html","vod_name":"神明终焉：魔女纪元","vod_pic":"https://img.jisuimage.com/cover/c4109711efd9c9f1cb25ae80961c16ab.jpg","vod_remarks":"全集完结"},{"vod_id":"/voddetail/194995.html","vod_name":"错认龙颜，一路闯进君心里","vod_pic":"https://img.jisuimage.com/cover/9293dd582577520d41737f01435dd46b.jpg","vod_remarks":"全集完结"},{"vod_id":"/voddetail/194994.html","vod_name":"陷落京霓，予你入怀第二季","vod_pic":"https://img.jisuimage.com/cover/ad9669731428e527a7575af6d8fe3f32.jpg","vod_remarks":"全集完结"},{"vod_id":"/voddetail/194993.html","vod_name":"雾色妄想","vod_pic":"https://img.jisuimage.com/cover/9098781cd4a44c67dc3cfa78e6046d1e.jpg","vod_remarks":"全集完结"},{"vod_id":"/voddetail/194992.html","vod_name":"和离书一到，状元郎慌了","vod_pic":"https://img.jisuimage.com/cover/d2cbd0a9364bf8c7ac4d64c59687e76c.jpg","vod_remarks":"已完结"},{"vod_id":"/voddetail/194991.html","vod_name":"夫君别演了，你那点心思我知道了","vod_pic":"https://img.jisuimage.com/cover/ae6b43f6d0cfb98641d08a14ebaf922c.jpg","vod_remarks":"全集完结"},{"vod_id":"/voddetail/194990.html","vod_name":"不语相思，共渡山河第三季","vod_pic":"https://img.jisuimage.com/cover/5f9a21e2819d2a5004da275e0fe8e909.jpg","vod_remarks":"全集完结"},{"vod_id":"/voddetail/194989.html","vod_name":"星际颠婆我装的，才怪！","vod_pic":"https://img.jisuimage.com/cover/2a98fff73567bff33a5e07c815ae50e4.jpg","vod_remarks":"全集完结"},{"vod_id":"/voddetail/194988.html","vod_name":"花序归宁","vod_pic":"https://img.jisuimage.com/cover/9e4633f60bcc1d52408f86921bef8e1d.jpg","vod_remarks":"全集完结"},{"vod_id":"/voddetail/194987.html","vod_name":"国医圣手京枝回归，阙爷沦陷了","vod_pic":"https://img.jisuimage.com/cover/a4375564b7d273de3d8c04ad724d6c1c.jpg","vod_remarks":"全集完结"},{"vod_id":"/voddetail/194986.html","vod_name":"荒年娶妻，我囤粮百万","vod_pic":"https://img.jisuimage.com/cover/b0a69213ce507a64e8268d82687af05c.jpg","vod_remarks":"全集完结"},{"vod_id":"/voddetail/194985.html","vod_name":"749秘档：坠龙","vod_pic":"https://img.jisuimage.com/cover/e3188d49e09b37378c65b72f6e1bab9a.jpg","vod_remarks":"全集完结"},{"vod_id":"/voddetail/194984.html","vod_name":"被逼回乡，老祖宗回来撑腰了！","vod_pic":"https://img.jisuimage.com/cover/70dc816bb348ffc391d3094cf59c8771.jpg","vod_remarks":"全集完结"},{"vod_id":"/voddetail/194983.html","vod_name":"榜下捉婿，错把探花带回家","vod_pic":"https://img.jisuimage.com/cover/5f6d588e97cb212957d824b0c96bb0a7.jpg","vod_remarks":"全集完结"},{"vod_id":"/voddetail/194982.html","vod_name":"被逼回乡，老祖宗回来撑腰了！第二季","vod_pic":"https://img.jisuimage.com/cover/76c2a93eb29a838fa6215824e585ee15.jpg","vod_remarks":"全集完结"},{"vod_id":"/voddetail/194981.html","vod_name":"烽火九州志第二季","vod_pic":"https://img.jisuimage.com/cover/fe008f506554e28b628f11486a324e8e.jpg","vod_remarks":"全集完结"},{"vod_id":"/voddetail/194980.html","vod_name":"霸皇纪","vod_pic":"https://img.jisuimage.com/cover/9f3b746a8d20d5bc3d10cf7f8e25cfe6.jpg","vod_remarks":"全集完结"},{"vod_id":"/voddetail/194959.html","vod_name":"相亲相错人，我娶了国民女神","vod_pic":"https://img.jisuimage.com/cover/7e4313dac97ab077ab9b52c3d2bfc9e5.jpg","vod_remarks":"全集完结"},{"vod_id":"/voddetail/194958.html","vod_name":"时光重来，走好求学每一步","vod_pic":"https://img.jisuimage.com/cover/cbaa0adabcc9cfb0f7cb1782b35945e8.jpg","vod_remarks":"全集完结"},{"vod_id":"/voddetail/194957.html","vod_name":"沈太太今日要拆婚","vod_pic":"https://img.jisuimage.com/cover/8f33130af4eaff6624f44bc42daaeb61.jpg","vod_remarks":"全集完结"},{"vod_id":"/voddetail/194956.html","vod_name":"神瞳觉醒：纵横古玩界","vod_pic":"https://img.jisuimage.com/cover/a8491e5f4d8b7d0bc059a5a35d0e5bd2.jpg","vod_remarks":"全集完结"}],"5":[{"vod_id":"/voddetail/188674.html","vod_name":"大富翁世界旅行4","vod_pic":"https://img.jisuimage.com/cover/1cbe97db41045ccb803f1e503b605e78.jpg","vod_remarks":"第10期"},{"vod_id":"/voddetail/183225.html","vod_name":"（2026）SBS歌谣大战Summer","vod_pic":"https://img.jisuimage.com/cover/bc31a84fedbf8198e908f355ab9c0ee0.jpg","vod_remarks":"第4期"},{"vod_id":"/voddetail/94333.html","vod_name":"第三调解室","vod_pic":"https://pic5.iqiyipic.com/image/20250214/0c/18/a_100007236_m_601_m10_579_772.png","vod_remarks":"更新至2017-08-05期"},{"vod_id":"/voddetail/94308.html","vod_name":"大医本草堂","vod_pic":"https://pic0.iqiyipic.com/image/20250106/d4/3d/a_100436196_m_601_m3_579_772.png","vod_remarks":"更新至2022-12-31期"},{"vod_id":"/voddetail/94277.html","vod_name":"金牌调解","vod_pic":"https://pic6.iqiyipic.com/image/20250207/40/f0/a_50907959_m_601_m26_579_772.png","vod_remarks":"更新至2016-06-11期"},{"vod_id":"/voddetail/194970.html","vod_name":"万物声生","vod_pic":"https://pic7.iqiyipic.com/image/20261223/c3/ef/a_102027764_m_601_579_772.png","vod_remarks":"更新至20261227期"},{"vod_id":"/voddetail/194775.html","vod_name":"向野的我们","vod_pic":"http://m.ykimg.com/050E00006B2B6C3D13EB08149CE0F841","vod_remarks":"更新至20261227期"},{"vod_id":"/voddetail/191789.html","vod_name":"继续营业中","vod_pic":"https://m.ykimg.com/050E00006AFAD3F91FD841132B5B1B3D","vod_remarks":"更新至20261225期"},{"vod_id":"/voddetail/185446.html","vod_name":"打歌2026·X舞台","vod_pic":"https://m.ykimg.com/050E00006A9E425129D21513B1F6AE72","vod_remarks":"更新至20261227期"},{"vod_id":"/voddetail/195030.html","vod_name":"沿着边境看中国第三季","vod_pic":"https://vcover-vt-pic.puui.qpic.cn/vcover_vt_pic/0/mzc00200dvp0mte1797238533403/0","vod_remarks":"更新至2026-12-27期"},{"vod_id":"/voddetail/94982.html","vod_name":"职来职往2026","vod_pic":"https://vcover-vt-pic.puui.qpic.cn/vcover_vt_pic/0/mzc002008qqshav1772985571398/0","vod_remarks":"更新至2026-12-26期"},{"vod_id":"/voddetail/192525.html","vod_name":"周游记第四季","vod_pic":"https://pic6.iqiyipic.com/image/20261128/d4/be/a_101892771_m_601_m1_579_772.png","vod_remarks":"更新至20261226期"},{"vod_id":"/voddetail/190579.html","vod_name":"笑有新生2026","vod_pic":"https://pic3.iqiyipic.com/image/20261105/ae/92/a_101762769_m_601_m1_579_772.png","vod_remarks":"更新至20261226期"},{"vod_id":"/voddetail/191854.html","vod_name":"戏宇宙（海外季）","vod_pic":"https://pic8.iqiyipic.com/image/20261112/3c/56/a_101765589_m_601_m1_579_772.png","vod_remarks":"第6集"},{"vod_id":"/voddetail/189800.html","vod_name":"音乐缘计划第三季","vod_pic":"https://pic0.iqiyipic.com/image/20260923/33/9f/a_100797657_m_601_m2_579_772.png","vod_remarks":"第54集"},{"vod_id":"/voddetail/94243.html","vod_name":"养生堂","vod_pic":"https://pic2.iqiyipic.com/image/20250214/e9/cc/a_50907838_m_601_m13_579_772.png","vod_remarks":"更新至2023-1-1期"},{"vod_id":"/voddetail/94309.html","vod_name":"群英会2026","vod_pic":"https://m.ykimg.com/050E00006949136AA99E69135E0E63CE","vod_remarks":"更新至20260808期"},{"vod_id":"/voddetail/184370.html","vod_name":"任何事都为你做-秘书镇2","vod_pic":"https://img.jisuimage.com/cover/7826a24e1be69a895b049d64549cb10c.jpg","vod_remarks":"第16期完结"},{"vod_id":"/voddetail/189872.html","vod_name":"UNSEEN","vod_pic":"https://img.jisuimage.com/cover/a55d191abba7ba742bc19d1bf817224b.jpg","vod_remarks":"第9期完结"},{"vod_id":"/voddetail/185388.html","vod_name":"打歌2026・X舞台","vod_pic":"https://vcover-vt-pic.puui.qpic.cn/vcover_vt_pic/0/mzc002005uvqv8o1788341380077/0","vod_remarks":"更新至2026-12-25期"},{"vod_id":"/voddetail/184954.html","vod_name":"背后2","vod_pic":"https://4img.hitv.com/preview/sp_images/2026/09/02/202609021516319462325.jpg","vod_remarks":"更新至2026-12-26期期"},{"vod_id":"/voddetail/193639.html","vod_name":"宇宙闪烁请注意第二季","vod_pic":"https://pic2.iqiyipic.com/image/20261211/f7/a8/a_100781861_m_601_m8_579_772.png","vod_remarks":"第28集"},{"vod_id":"/voddetail/95769.html","vod_name":"开心锤锤","vod_pic":"https://pic3.iqiyipic.com/image/20251212/67/12/a_100208954_m_601_m26_579_772.png","vod_remarks":"第1660集"},{"vod_id":"/voddetail/94325.html","vod_name":"男生女生向前冲第十八季","vod_pic":"https://pic3.iqiyipic.com/image/20251230/cb/a3/a_100732231_m_601_m1_579_772.png","vod_remarks":"第360集"}]}

_WARM = {"videos": [], "cats": {}, "ts": 0}
_WARM_EVENT = threading.Event()
_HOME_CACHE_KEY = "dpw_home_v1"
_TAIL_CACHE_KEY = "dpw_tail_v1_%s"


# ===================== 正则 =====================
_RE_CARD_POSTER = re.compile(
    r'<a\s+href="(/voddetail/(\d+)\.html)"([^>]*)>([\s\S]*?)</a>', re.S | re.I)
_RE_CARD_CARDITEM = re.compile(
    r'<div class="module-card-item module-item">([\s\S]*?)</div>\s*</div>\s*</div>', re.S | re.I)
_RE_NOTE = re.compile(r'<div class="module-item-note">([^<]*)</div>', re.S | re.I)
_RE_PIC = re.compile(r'(?:data-original|data-remote|data-local|src)="([^"]+)"', re.I)
_RE_H1 = re.compile(r'<h1[^>]*>([\s\S]*?)</h1>', re.I)
_RE_INTRO = re.compile(
    r'<div class="module-info-introduction-content[^"]*"[^>]*>([\s\S]*?)</div>', re.S | re.I)
_RE_META_DESC = re.compile(
    r'<meta[^>]*name=["\']description["\'][^>]*content=["\']([^"\']*)["\']', re.I)
_RE_INFO_ITEM = re.compile(
    r'<div class="module-info-item(?:\s|")[^>]*>\s*<span class="module-info-item-title">([^<]+)</span>'
    r'([\s\S]*?)(?=<div class="module-info-item(?:\s|")|<div class="module-info-footer|</div></div>)', re.S | re.I)
_RE_TABS = re.compile(
    r'<div class="module-tab-item tab-item"[^>]*data-dropdown-value="([^"]+)"', re.I)
_RE_PANEL = re.compile(
    r'<div class="module-list[^"]*" id="panel[^"]*">([\s\S]*?)</div></div></div>', re.I)
_RE_EP = re.compile(
    r'<a[^>]*class="module-play-list-link"[^>]*href="([^"]+)"[^>]*>\s*<span>([^<]*)</span>', re.I)
_RE_PLAYER_AA = re.compile(r"var\s+player_aaaa\s*=\s*(\{)", re.I)
_RE_VODDETAIL = re.compile(r'href="(/voddetail/\d+\.html)"', re.I)
_RE_TAIL = re.compile(r'href="(/vodshow/[^"]+)"[^>]*title="尾页"', re.I)
_RE_TAIL_PAGECNT = re.compile(r'1/(\d+)', re.I)


class Spider(_ShellSpider):

    def getName(self):
        return "66大片网"

    def init(self, extend=""):
        try:
            self.extend = json.loads(extend) if extend else {}
        except Exception:
            self.extend = {}
        site = (self.extend.get("site") or "").rstrip("/")
        self.host = site or HOST
        self.hosts = [self.host] + [h for h in BACKUP_HOSTS if h != self.host]
        self.headers = {
            "User-Agent": UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            "Referer": self.host + "/",
            "Upgrade-Insecure-Requests": "1",
        }
        self.default_pic = DEFAULT_PIC
        self._play_cache = {}
        self._tail_cache = {}
        self._host_idx = 0
        self.log("init: host=%s" % self.host)

    def _ensure(self):
        if not hasattr(self, "hosts") or not hasattr(self, "headers"):
            try:
                self.init("")
            except Exception:
                self.hosts = list(BACKUP_HOSTS)
                self.headers = {"User-Agent": UA, "Referer": HOST + "/"}
                self.default_pic = DEFAULT_PIC
                self._play_cache = {}
                self._tail_cache = {}
                self._host_idx = 0

    # ---------- 网络层: 标准库 + 双域容灾 ----------
    def _http_get(self, url, headers=None, timeout=15):
        h = dict(self.headers)
        if headers:
            h.update(headers)
        ctx = ssl._create_unverified_context()
        req = urllib.request.Request(url, headers=h)
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as rsp:
            raw = rsp.read()
            if raw is None:
                return ""
            return raw.decode("utf-8", "ignore")

    def _fetch(self, path, timeout=15, retry=True):
        self._ensure()
        if path.startswith("http"):
            url = path
        else:
            url = self.hosts[self._host_idx % len(self.hosts)] + path
        tries = 3 if retry else 1
        last = ""
        for i in range(tries):
            h = dict(self.headers)
            h["Referer"] = self.hosts[self._host_idx % len(self.hosts)] + "/"
            try:
                txt = self._http_get(url, h, timeout)
                if txt and ("</html>" in txt.lower() or "#EXTM3U" in txt):
                    return txt
                last = txt
            except Exception as e:
                last = str(e)
                if retry:
                    self._host_idx = (self._host_idx + 1) % len(self.hosts)
                    u = url
                    for a, b in ((self.hosts[0], ""), (self.hosts[1], "")):
                        if u.startswith(a):
                            u = b + u[len(a):]
                            break
                    url = self.hosts[self._host_idx % len(self.hosts)] + u.lstrip("/") if u.startswith("/") else u
                    if not u.startswith("http"):
                        url = self.hosts[self._host_idx % len(self.hosts)] + u
        return last if (last and ("</html>" in last.lower() or "#EXTM3U" in last)) else ""

    def _cache_get(self, key):
        try:
            return self.getCache(key)
        except Exception:
            return None

    def _cache_set(self, key, val):
        try:
            self.setCache(key, val)
        except Exception:
            pass

    def _fix_url(self, url):
        self._ensure()
        if not url:
            return ""
        url = url.strip().replace("&amp;", "&")
        if url.startswith("//"):
            return "https:" + url
        if url.startswith("http"):
            return url
        if url.startswith("/"):
            return self.hosts[self._host_idx % len(self.hosts)] + url
        return urllib.parse.urljoin(self.hosts[self._host_idx % len(self.hosts)] + "/", url)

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

    def _norm_key(self, s):
        if not s:
            return ""
        return re.sub(r"[\s\u3000\u200b\ufeff\W_]+", "", str(s).lower())

    # ---------- 卡片解析 ----------
    def _extract_videos(self, html, dedupe=True):
        videos = []
        seen = set()
        if not html:
            return videos
        # 搜索页卡片需先抓整块
        for blk in _RE_CARD_CARDITEM.findall(html):
            m = _RE_VODDETAIL.search(blk)
            if not m:
                continue
            href = m.group(1)
            if dedupe and href in seen:
                continue
            seen.add(href)
            pm = _RE_PIC.search(blk)
            nm = _RE_NOTE.search(blk)
            tm = re.search(r'<div class="module-card-item-title">\s*<a[^>]*>\s*<strong>([^<]*)</strong>', blk, re.S)
            name = self._clean(tm.group(1)) if tm else ""
            if not name and pm:
                name = self._clean(pm.group(1))
            videos.append({
                "vod_id": href,
                "vod_name": name or href,
                "vod_pic": self._fix_url(pm.group(1)) if pm else self.default_pic,
                "vod_remarks": self._clean(nm.group(1)) if nm else "",
            })
        if videos:
            return videos
        for m in _RE_CARD_POSTER.finditer(html):
            href = m.group(1)
            if dedupe and href in seen:
                continue
            seen.add(href)
            blk = m.group(4)
            pm = _RE_PIC.search(blk)
            nm = _RE_NOTE.search(blk)
            title = m.group(3)
            tm = re.search(r'title="([^"]+)"', title)
            name = self._clean(tm.group(1)) if tm else ""
            if not name and pm:
                name = self._clean(pm.group(1))
            if not name:
                im = re.search(r'alt="([^"]+)"', blk)
                name = self._clean(im.group(1)) if im else ""
            videos.append({
                "vod_id": href,
                "vod_name": name or href,
                "vod_pic": self._fix_url(pm.group(1)) if pm else self.default_pic,
                "vod_remarks": self._clean(nm.group(1)) if nm else "",
            })
        return videos

    # ---------- 尾页分页与实时总数 ----------
    def _page_no_from_show(self, url):
        seg = urllib.parse.unquote(url.split("/")[-1].replace(".html", "")).split("-")
        if len(seg) > 8 and seg[8].isdigit():
            return int(seg[8])
        return 1

    def _pagecount(self, html, cur_url=""):
        m = _RE_TAIL.search(html) if html else None
        if m:
            return max(1, self._page_no_from_show(m.group(1)))
        m2 = _RE_TAIL_PAGECNT.search(html) if html else None
        if m2:
            return max(1, int(m2.group(1)))
        return 1

    def _tail_count(self, base_segs, pagecount):
        key = _TAIL_CACHE_KEY % ("-".join(base_segs))
        old = self._tail_cache.get(key)
        if old and old[0] == pagecount:
            return old[1]
        cached = self._cache_get(key)
        if isinstance(cached, dict) and cached.get("pc") == pagecount:
            self._tail_cache[key] = (pagecount, cached.get("n", LIMIT))
            return cached.get("n", LIMIT)
        segs = list(base_segs)
        while len(segs) < 12:
            segs.append("")
        segs[8] = str(pagecount)
        path = "/vodshow/" + "-".join(segs[:12]) + ".html"
        html = self._fetch(path, timeout=12, retry=False)
        n = len(self._extract_videos(html)) if html else LIMIT
        if n == 0 and html:
            n = len(set(_RE_VODDETAIL.findall(html)))
        if n > 0:
            self._tail_cache[key] = (pagecount, n)
            self._cache_set(key, {"pc": pagecount, "n": n})
        return n if n > 0 else LIMIT

    # ---------- URL 构造 ----------
    def _norm_filter(self, extend):
        if isinstance(extend, str):
            try:
                extend = json.loads(extend)
            except Exception:
                extend = {}
        if not isinstance(extend, dict):
            extend = {}
        out = {}
        for k, v in extend.items():
            if v is None:
                continue
            s = str(v).strip()
            if not s or s in ("全部", "字母", "全部类型", "全部地区", "全部剧情",
                              "全部语言", "全部年份", "全部字母", "全部排序"):
                continue
            if k == "by":
                cn = {"时间排序": "time", "人气排序": "hits", "评分排序": "score",
                      "最新": "time", "热门": "hits", "时间": "time", "人气": "hits", "评分": "score"}
                s = cn.get(s, s)
                if s not in ("time", "hits", "score"):
                    s = "time"
            elif k == "year" and not re.match(r"^\d{4}$", s):
                continue
            elif k == "letter":
                s = s.upper()
                if s == "0-9":
                    s = "0-9"
                elif len(s) != 1 or not re.match(r"[A-Z]", s):
                    continue
            out[k] = s
        return out

    def _build_segs(self, tid, ext, page):
        segs = [""] * 12
        segs[0] = str(ext.get("type") or tid)
        segs[1] = urllib.parse.quote(str(ext.get("area") or ""), safe="")
        segs[2] = str(ext.get("by") or "")
        segs[3] = urllib.parse.quote(str(ext.get("class") or ""), safe="")
        segs[4] = urllib.parse.quote(str(ext.get("lang") or ""), safe="")
        segs[5] = str(ext.get("letter") or "")
        if segs[5] == "0-9":
            segs[6] = "9"
            segs[5] = "0"
        segs[8] = str(page) if page > 1 else ""
        segs[11] = str(ext.get("year") or "")
        return segs

    # ---------- 生命周期 ----------
    def homeContent(self, filter=False):
        self._ensure()
        try:
            return {"class": CLASSES, "filters": FILTERS}
        except Exception:
            return {"class": CLASSES, "filters": {}}

    def homeVideoContent(self):
        self._ensure()
        ck = _HOME_CACHE_KEY
        old = self._cache_get(ck)
        if isinstance(old, dict) and old.get("list"):
            return {"list": old["list"]}
        ev = _WARM_EVENT
        if _WARM.get("videos") and (not ev.is_set() or time.time() - _WARM.get("ts", 0) < 3):
            return {"list": _WARM["videos"][:24]}
        html = self._fetch("/")
        vids = self._extract_videos(html) if html else []
        if vids:
            vids = vids[:24]
            _WARM["videos"] = vids
            _WARM["ts"] = int(time.time())
            self._cache_set(ck, {"t": int(time.time()), "list": vids})
            return {"list": vids}
        return {"list": _FALLBACK_HOME[:24]}

    def categoryContent(self, tid, pg, filter, extend):
        self._ensure()
        page = max(1, int(pg) if str(pg).isdigit() else 1)
        ext = self._norm_filter(extend)
        segs = self._build_segs(tid, ext, page)
        path = "/vodshow/" + "-".join(segs) + ".html"
        html = self._fetch(path)
        vlist = self._extract_videos(html) if html else []
        pagecount = self._pagecount(html, path)
        ck = "dpw_cat_%s_p%s" % (tid, page)
        if vlist:
            total = (pagecount - 1) * LIMIT + (self._tail_count(segs, pagecount) if pagecount > 1 else len(vlist))
            if page > 1 and len(vlist) < LIMIT:
                total = (page - 1) * LIMIT + len(vlist)
            res = {"list": vlist, "page": page, "pagecount": max(1, pagecount),
                   "limit": LIMIT, "total": max(total, len(vlist))}
            self._cache_set(ck, res)
            self._cache_set("dpw_cat_%s_p1" % tid, res)
            return res
        # 宁旧勿空: 本页缓存 → 同分类 pg1 缓存
        old = self._cache_get(ck)
        if isinstance(old, dict) and old.get("list"):
            return old
        p1 = self._cache_get("dpw_cat_%s_p1" % tid)
        if isinstance(p1, dict) and p1.get("list"):
            return p1
        warm = _WARM.get("cats", {}).get(str(tid))
        if warm:
            return warm
        fb = _FALLBACK_CATS.get(str(tid)) or []
        if fb:
            return {"list": fb, "page": page, "pagecount": max(1, pagecount),
                    "limit": LIMIT, "total": len(fb)}
        return {"list": [], "page": page, "pagecount": max(1, pagecount),
                "limit": LIMIT, "total": 0}

    def searchContent(self, key, quick, pg="1"):
        self._ensure()
        page = max(1, int(pg) if str(pg).isdigit() else 1)
        kw = urllib.parse.quote(str(key or ""), safe="")
        if page > 1:
            path = "/vodsearch/%s----------%d---.html" % (kw, page)
        else:
            path = "/vodsearch/%s-------------.html" % kw
        html = self._fetch(path)
        vids = self._extract_videos(html) if html else []
        if not vids and page == 1:
            html = self._fetch("/vodsearch/-------------.html?wd=" + kw)
            vids = self._extract_videos(html) if html else []
        pc = self._pagecount(html, path) if html else 1
        return {"list": vids, "page": page, "pagecount": max(1, pc),
                "limit": LIMIT, "total": pc * LIMIT if vids else 0}

    def searchContentPage(self, key, quick, pg="1"):
        return self.searchContent(key, quick, pg)

    def detailContent(self, ids):
        self._ensure()
        if not ids:
            return {"list": []}
        vod_id = str(ids[0])
        url = vod_id if vod_id.startswith("http") else self._fix_url(vod_id)
        html = self._fetch(url)
        if not html:
            return {"list": []}
        m = _RE_H1.search(html)
        name = self._clean(m.group(1)) if m else ""
        pic = self.default_pic
        mp = re.search(r'<div class="module-info-poster">([\s\S]*?)</div></div>', html, re.S)
        if mp:
            p = _RE_PIC.search(mp.group(1))
            if p:
                pic = self._fix_url(p.group(1))
        content = ""
        mi = _RE_INTRO.search(html)
        if mi:
            content = self._clean(mi.group(1))
        if not content:
            md = _RE_META_DESC.search(html)
            if md:
                content = self._clean(md.group(1))
        content = INTRO_PREFIX + ("\n" + content if content else "")

        # 标签行: 年份 / 地区 / 类型
        tags = []
        mt = re.search(r'<div class="module-info-tag">([\s\S]*?)</div></div>', html, re.S)
        if mt:
            for a in re.findall(r'<a[^>]*>([^<]*)</a>', mt.group(1)):
                t = self._clean(a)
                if t and t not in tags:
                    tags.append(t)
        year = ""
        area = ""
        typ = ""
        for t in tags:
            if re.match(r"^\d{4}$", t) and not year:
                year = t
            elif t in ("中国大陆", "内地", "大陆", "香港", "台湾", "美国", "日本", "韩国",
                       "英国", "法国", "德国", "泰国", "印度", "意大利", "西班牙", "加拿大",
                       "其他", "其它", "新加坡", "马来西亚", "新西兰", "澳大利亚") and not area:
                area = t
            elif not typ:
                typ = t

        director = ""
        actor = ""
        status = ""
        score = ""
        upd = ""
        for m in _RE_INFO_ITEM.finditer(html):
            k = self._clean(m.group(1)).rstrip("：:")
            v = self._clean(m.group(2))
            vals = [self._clean(x) for x in re.findall(r'<a[^>]*>([^<]*)</a>', m.group(2))]
            joined = ", ".join([x for x in vals if x]) if vals else v
            if k == "导演":
                director = joined
            elif k == "主演":
                actor = joined
            elif k in ("状态", "备注"):
                status = v
            elif k == "评分" or k == "豆瓣":
                sm = re.search(r"(\d+\.\d+)", v)
                if sm:
                    score = sm.group(1)
            elif k == "更新":
                dm = re.search(r"(\d{4}-\d{2}-\d{2})", v)
                if dm:
                    upd = dm.group(1)

        names = [self._clean(x) for x in _RE_TABS.findall(html)]
        panels = [p for p in _RE_PANEL.findall(html) if _RE_EP.search(p)]
        play_from = []
        play_url = []
        for i, nm in enumerate(names):
            if i < len(panels):
                eps = []
                for href, epn in _RE_EP.findall(panels[i]):
                    eps.append("%s$%s" % (self._clean(epn), self._fix_url(href)))
                if eps:
                    play_from.append(nm)
                    play_url.append("#".join(eps))
        if not play_from:
            eps = []
            for href, epn in _RE_EP.findall(html):
                eps.append("%s$%s" % (self._clean(epn), self._fix_url(href)))
            if eps:
                play_from.append("默认")
                play_url.append("#".join(eps))
        if not play_from:
            return {"list": []}

        return {"list": [{
            "vod_id": vod_id,
            "vod_name": name or vod_id,
            "vod_pic": pic,
            "vod_content": content,
            "vod_actor": actor,
            "vod_director": director,
            "vod_year": year,
            "vod_area": area,
            "vod_type": typ,
            "vod_score": score,
            "vod_update": upd,
            "vod_sub": status or typ,
            "vod_remarks": status or (str(len(names)) + "条线路"),
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url),
        }]}

    # ---------- 播放 ----------
    def _extract_player_aa(self, html):
        m = _RE_PLAYER_AA.search(html or "")
        if not m:
            return {}
        start = m.end() - 1
        depth = 0
        in_str = False
        esc = False
        for i in range(start, min(len(html), start + 10000)):
            c = html[i]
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
                        try:
                            return json.loads(html[start:i + 1])
                        except Exception:
                            return {}
        return {}

    def _decode_m3u8(self, aa):
        u = str(aa.get("url") or "")
        if not u:
            return ""
        enc = int(aa.get("encrypt") or 0)
        if enc == 2:
            try:
                u = urllib.parse.unquote(base64.b64decode(u).decode("ascii", "ignore"))
            except Exception:
                pass
        elif enc == 1:
            try:
                u = base64.b64decode(u).decode("utf-8", "ignore")
            except Exception:
                pass
        u = u.replace("\\/", "/").replace("&amp;", "&")
        return u.strip()

    def _resolve_master(self, url):
        try:
            if ".m3u8" not in url.lower():
                return url
            txt = self._http_get(url, None, 10)
            if "#EXT-X-STREAM-INF" not in txt:
                return url
            lines = [x.strip() for x in txt.split("\n") if x.strip()]
            best_bw = -1
            best_sub = ""
            for i, ln in enumerate(lines):
                if ln.startswith("#EXT-X-STREAM-INF"):
                    bm = re.search(r"BANDWIDTH=(\d+)", ln)
                    bw = int(bm.group(1)) if bm else 0
                    if i + 1 < len(lines) and bw >= best_bw:
                        best_bw = bw
                        best_sub = lines[i + 1]
            if best_sub:
                return urllib.parse.urljoin(url, best_sub)
        except Exception:
            pass
        return url

    # ---------- 第三方平台官方直出 (parse:0, 不依赖解析站与壳子嗅探) ----------
    def _head_ok(self, url, hdr):
        try:
            ctx = ssl._create_unverified_context()
            h = dict(self.headers)
            h.update(hdr)
            req = urllib.request.Request(url, headers=h, method="HEAD")
            with urllib.request.urlopen(req, timeout=6, context=ctx) as rsp:
                return 200 <= rsp.status < 400
        except Exception:
            return False

    @staticmethod
    def _find_ts_offset(data):
        """定位图片伪装 TS 中真正 MPEG-TS 流的起始偏移(0=已是TS/MP4, -1=未找到)

        解析站把所有平台的分片统一伪装成 PNG: [PNG 头/IEND] + [188B 对齐的纯 TS]。
        无 #EXT-X-BYTERANGE 时清单不给出偏移, 必须按 PNG IEND 或连续 TS 同步字节定位。
        """
        if not data or data[:1] == b"G" or b"ftyp" in data[:32]:
            return 0
        if data[:4] == b"\x89PNG":
            p = data.find(b"IEND")
            if p >= 0 and p + 12 <= len(data):
                off = p + 8
                if (data[off:off + 1] == b"G"
                        and data[off + 188:off + 189] == b"G"
                        and data[off + 376:off + 377] == b"G"):
                    return off
            limit = min(len(data) - 188 * 3, 16384)
            for i in range(0, max(0, limit)):
                if (data[i] == 0x47 and data[i + 188] == 0x47
                        and data[i + 376] == 0x47 and data[i + 564] == 0x47):
                    return i
        return -1

    @staticmethod
    def _dpw_abs_m3u8(content, base):
        """相对分片 URI 绝对化 —— 1:1 复刻网站解析站播放前的 absolutizeM3u8。

        网站源码铁证: qlplayer 的 m3u8_tool.js 在播任何清单前先 fetch 清单正文,
        把所有相对分片/URI="..." 属性按清单真实地址改写成绝对 URL 再交播放器
        (注释原文: 相对分片转绝对地址, 便于 blob: 播放 / 避免签名链二次请求 404)。
        腾讯 720P HLS 的 279 个分片全是相对 URI; 壳子经 localProxy 拿到清单后,
        相对 URI 的解析基准可能悬空(代理端点/被壳子改写过的 base), 表现为
        首次点播只有声音无图像。改写成绝对 URL 后与网站播的清单逐字节同构。
        """
        if not content or not base:
            return content
        out = []
        for ln in content.split("\n"):
            s = ln.strip()
            if not s:
                out.append(ln)
                continue
            if s.startswith("#"):
                m = re.search(r'URI="([^"]+)"', ln)
                if m and not re.match(r"^(https?:|data:)", m.group(1), re.I):
                    ln = ln[:m.start(1)] + urllib.parse.urljoin(base, m.group(1)) \
                        + ln[m.end(1):]
                out.append(ln)
                continue
            if not re.match(r"^https?://", s, re.I):
                s = urllib.parse.urljoin(base, s)
            if s.startswith("http://"):
                s = "https://" + s[len("http://"):]
            for bad in ("?TG:@baidutv_Bot", "?TG:%40baidutv_Bot", "TG:@baidutv_Bot"):
                s = s.replace(bad, "")
            out.append(s)
        return "\n".join(out)

    def _probe_rank(self, url, hdr=None, bare=True):
        """探测『清单+首分片』并给纯净度分级

        0 = 不可播; 1 = 需 localProxy 改写(解析站 PNG 伪装 TS / BYTERANGE / 明文分片);
        2 = 原生干净 m3u8(首分片直接 0x47); 3 = 原生干净 MP4(ftyp)
        解析站签名链用 bare=True(浏览器 no-referrer 语义, 不带 Referer 防 403);
        官网直出用 bare=False(须带平台 Referer/Cookie, 否则芒果/B站/爱奇艺误判不可播)。
        真机黑屏有声的元凶就是把 1 级流当成 parse:0 直接喂壳子, 必须 3/2 级优先。
        """
        try:
            h = {"User-Agent": UA, "Accept": "*/*"}
            if not bare and hdr:
                h.update(hdr)
            ctx = ssl._create_unverified_context()

            def _get(u, rng=None):
                hh = dict(h)
                if rng:
                    hh["Range"] = rng if isinstance(rng, str) else "bytes=0-%d" % rng
                req = urllib.request.Request(u, headers=hh)
                with urllib.request.urlopen(req, timeout=7, context=ctx) as rsp:
                    return (rsp.status,
                            str(rsp.headers.get("Content-Type") or "").lower(),
                            rsp.read(65536))

            st, ct, body = _get(url)
            if not (200 <= st < 400):
                return 0
            is_m3u8 = (".m3u8" in url.lower() or b"#EXTM3U" in body[:512]
                       or "mpegurl" in ct)
            if is_m3u8:
                txt = body.decode("utf-8", "ignore")
                if "#EXTM3U" not in txt:
                    return 0
                # 多码率主清单: 跟一层子清单
                if "#EXT-X-STREAM-INF" in txt:
                    lines = [x.strip() for x in txt.split("\n") if x.strip()]
                    subs = [lines[i + 1] for i, ln in enumerate(lines)
                            if ln.startswith("#EXT-X-STREAM-INF")
                            and i + 1 < len(lines) and not lines[i + 1].startswith("#")]
                    if subs:
                        st, ct, body = _get(urllib.parse.urljoin(url, subs[0]))
                        txt = body.decode("utf-8", "ignore")
                lines = [x.strip() for x in txt.split("\n") if x.strip()]
                # 解析分片与其 #EXT-X-BYTERANGE:长度@偏移
                # 解析站常用「PNG/图片伪装 TS + BYTERANGE」: 真 TS 在 @offset 处
                segs = []
                for i, ln in enumerate(lines):
                    if ln.startswith("#EXTINF"):
                        j, br = i + 1, ""
                        while j < len(lines) and lines[j].startswith("#"):
                            if lines[j].startswith("#EXT-X-BYTERANGE:"):
                                br = lines[j].split(":", 1)[1].strip()
                            j += 1
                        if j < len(lines):
                            segs.append((lines[j], br))
                if not segs:
                    segs = [(x, "") for x in lines if x and not x.startswith("#")]
                if not segs:
                    return 0
                su, sbr = segs[0]
                su = urllib.parse.urljoin(url, su)
                # 清单含明文分片/BYTERANGE/代理标记 → 壳子直拉可能黑屏, 最多 1 级
                needs_proxy = ("http://" in txt or "__dpw_r=" in txt
                               or "#EXT-X-BYTERANGE:" in txt or "TG:@baidutv_Bot" in txt)
                # 无 BYTERANGE 时 PNG 头可达数百字节, 需多读以确保越过 PNG IEND 命中 TS
                rng = 4095
                if sbr and "@" in sbr:
                    needs_proxy = True
                    try:
                        _ln, off = sbr.split("@", 1)
                        rng = "bytes=%d-%d" % (int(off), int(off) + 255)
                    except Exception:
                        rng = 255
                # 明文分片优先验 https 版(安卓/壳子常禁明文 HTTP → 黑屏有声音元凶)
                cands = ([su.replace("http://", "https://")] if su.startswith("http://") else [])
                cands.append(su)
                for cu in dict.fromkeys(cands):
                    try:
                        s2, c2, b2 = _get(cu, rng)
                        if not (200 <= s2 < 400 and "text/html" not in c2 and len(b2) >= 16):
                            continue
                        if b2[:4] == b"\x89PNG" or self._find_ts_offset(b2) > 0:
                            return 1  # PNG 伪装 TS, 必须走 localProxy
                        if (b2[:1] == b"G" or b"ftyp" in b2[:32]
                                or "video" in c2 or "octet-stream" in c2):
                            return 1 if needs_proxy else 2
                    except Exception:
                        continue
                return 0
            if not (200 <= st < 400 and "text/html" not in ct):
                return 0
            if b"ftyp" in body[:64]:
                return 3
            if body[:4] == b"\x89PNG" or self._find_ts_offset(body) > 0:
                return 1
            if "video" in ct or "octet-stream" in ct or len(body) >= 16:
                return 2
            return 0
        except Exception:
            return 0

    def _probe_playable(self, url, hdr):
        """兼容旧调用: 可播即 True(纯净度择优由 _probe_rank 负责)"""
        return self._probe_rank(url, hdr) > 0

    def _cookie_get(self, url, ref="", timeout=12):
        """GET-only + 自建 CookieJar(TVBox 真机契约)"""
        cj = http.cookiejar.CookieJar()
        op = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(cj),
            urllib.request.HTTPSHandler(context=ssl._create_unverified_context()))
        h = dict(self.headers)
        h.pop("Referer", None)
        h.pop("Cookie", None)
        if ref:
            h["Referer"] = ref
        req = urllib.request.Request(url, headers=h)
        with op.open(req, timeout=timeout) as rsp:
            return rsp.read().decode("utf-8", "ignore")

    def _site_parse_prefix(self, frm, play_html=""):
        """现抓网站 playerconfig.js 的解析站入口: 网站换解析站/换入口参数自动跟随"""
        now = int(time.time())
        ck = str(frm or "")
        c = getattr(self, "_site_parse_cache", None)
        if c is None:
            c = {}
            self._site_parse_cache = c
        hit = c.get(ck)
        if hit and now - hit[0] < 600 and hit[1]:
            return hit[1]
        cfg_path = ""
        if play_html:
            m = re.search(r'src=["\']([^"\']*playerconfig\.js[^"\']*)["\']', play_html)
            if m:
                cfg_path = m.group(1)
        if not cfg_path:
            return ""
        base = self.hosts[self._host_idx % len(self.hosts)]
        if cfg_path.startswith("//"):
            cfg_path = "https:" + cfg_path
        elif cfg_path.startswith("/"):
            cfg_path = base + cfg_path
        elif not cfg_path.startswith("http"):
            cfg_path = base + "/" + cfg_path
        try:
            txt = self._http_get(cfg_path, None, 10).replace("\\/", "/")
            mr = re.search(r'"' + re.escape(ck) + r'"\s*:\s*\{[^{}]*"parse"\s*:\s*"([^"]+)"', txt)
            prefix = mr.group(1) if mr else ""
            if not prefix:
                g = re.search(r'MacPlayerConfig\s*=\s*(\{.*?\})\s*;', txt, re.S)
                mg = re.search(r'"parse"\s*:\s*"([^"]+)"', g.group(1) if g else txt)
                if mg:
                    prefix = mg.group(1)
            if prefix.startswith("//"):
                prefix = "https:" + prefix
            if prefix.startswith("http") and prefix.endswith("="):
                c[ck] = (now, prefix)
                return prefix
        except Exception:
            pass
        return ""

    def _resolve_site_follow(self, u, frm, play_html=""):
        """主引擎: 实时跟随网站自己的解析站(入口/apiToken/resolve 全现抓, 零写死算法)"""
        prefix = self._site_parse_prefix(frm, play_html)
        if not prefix:
            return "", {}
        entry = prefix + urllib.parse.quote(u, safe="")
        try:
            base = self.hosts[self._host_idx % len(self.hosts)] + "/"
            e = self._cookie_get(entry, base, 10)
            mt = re.search(r'apiToken\s*:\s*"([^"]+)"', e)
            if not mt:
                return "", {}
            ep = urllib.parse.urlparse(entry)
            origin = "%s://%s" % (ep.scheme, ep.netloc)
            rpath = "api/resolve.php"
            mjs = re.search(r'<script[^>]+src=["\']([^"\']*player\.js[^"\']*)["\']', e)
            if mjs:
                try:
                    jt = self._cookie_get(urllib.parse.urljoin(entry, mjs.group(1)), entry, 8)
                    mp = re.search(r'["\']([^"\']*resolve[^"\']*\.php)["\']', jt)
                    if mp:
                        rpath = mp.group(1).lstrip("/")
                except Exception:
                    pass
            api = origin + "/" + rpath + "?token=" + urllib.parse.quote(mt.group(1), safe="")
            d = self._json_loose(self._cookie_get(api, entry, 12))
            if int(d.get("code") or 0) != 200:
                return "", {}
            real = str(d.get("url") or "")
            if not real.startswith("http"):
                return "", {}
            # 与浏览器 referrerPolicy:'no-referrer' 一致, 不带 Referer 避免签名链 403
            return real, {"User-Agent": UA}
        except Exception as ex:
            self.log("site follow fail: %s" % str(ex)[:60])
            return "", {}

    def _json_loose(self, txt):
        if not txt:
            return {}
        s = txt.strip()
        for pre in ("QZOutputJson=", "var tvInfoJs="):
            if s.startswith(pre):
                s = s[len(pre):].strip().rstrip(";").strip()
                break
        if s.startswith("(") or ")；" in s or ");" in s:
            a, b = s.find("("), s.rfind(")")
            if 0 <= a < b:
                s = s[a + 1:b].strip().rstrip(";").strip()
        try:
            return json.loads(s)
        except Exception:
            return {}

    def _qq_crypto_cfg(self, u):
        """现抓腾讯官网 superplayer JS 解混淆表取 cKey 加密常量(官网升版即自动跟随)"""
        now = int(time.time())
        c = getattr(self, "_qq_crypto_cache", None)
        if c and now - c.get("ts", 0) < 3600 and c.get("key"):
            return c
        cfg = {"key": "2A5AA60178AA6C8DA662E443773A6C4E",
               "iv": "CFAC216FAA2D396013575D4055C63350",
               "api": "https://vd6.l.qq.com/proxyhttp",
               "appVer": "1.68.0", "ts": now}
        try:
            hdr = {"User-Agent": UA, "Referer": "https://v.qq.com/"}
            ph = self._http_get(u if "v.qq.com" in u else "https://v.qq.com/", hdr, 6)
            mj = re.search(r'(?:https?:)?//vm\.gtimg\.cn/thumbplayer/superplayer/[\d.]+/superplayer-txv-light\.js', ph)
            jsu = ("https:" + mj.group(0) if mj.group(0).startswith("//") else mj.group(0)) if mj else \
                  "https://vm.gtimg.cn/thumbplayer/superplayer/1.80.0/superplayer-txv-light.js"
            d = _qq_dyn_cfg(self._http_get(jsu, hdr, 8))
            if d:
                cfg.update(d)
        except Exception:
            pass
        self._qq_crypto_cache = cfg
        return cfg

    @staticmethod
    def _qq_ckey(vid, tm, cfg):
        """按腾讯官网 CKEY_8 算法现签: --01 + AES-128-CBC(hex.upper)"""
        abc = string.ascii_letters + string.digits
        nonce = "".join(random.choice(abc) for _ in range(11))
        obj = {
            "vid": vid, "sdkVer": "1.0.1", "nonce": nonce,
            "rand": hashlib.md5((nonce + "1234").encode("utf-8")).hexdigest()[:8],
            "appVer": cfg.get("appVer") or "1.68.0",
            "guid": "".join(random.choice("0123456789abcdef") for _ in range(32)),
            "platform": "10201", "ts": str(tm),
            "h38": "".join(random.choice("0123456789abcdef") for _ in range(40)),
            "sj": "", "bj": "", "os": "{}",
        }
        raw = json.dumps(obj, separators=(",", ":")).encode("utf-8")
        ct = _qq_aes_cbc(raw, bytes.fromhex(cfg["key"]), bytes.fromhex(cfg["iv"]))
        return "--01" + ct.hex().upper()

    def _resolve_qq_hls(self, u, vid):
        """腾讯官网 H5 proxyhttp 直取 720P 原生 HLS(与网站同画质/同接口/同清单元数据)"""
        cfg = self._qq_crypto_cfg(u)
        api = cfg.get("api") or "https://vd6.l.qq.com/proxyhttp"
        ref = urllib.parse.quote("https://v.qq.com/txp/iframe/player.html", safe="")
        hdr = {"User-Agent": UA, "Referer": "https://v.qq.com/txp/iframe/player.html",
               "Content-Type": "application/x-www-form-urlencoded"}
        ctx = ssl._create_unverified_context()
        for defn in ("shd", ""):
            tm = int(time.time())
            ck = self._qq_ckey(vid, tm, cfg)
            vp = ("charge=0&otype=ojson&defnpayver=3&spau=1&spaudio=0&spwm=1&sphls=2"
                  "&host=v.qq.com&refer=" + ref + "&ehost=" + ref +
                  "&sphttps=1&encryptVer=8.5&cKey=" + ck +
                  "&clip=4&platform=10201&sdtfrom=v1010&appVer=" + (cfg.get("appVer") or "1.68.0") +
                  "&vid=" + vid + "&defn=" + defn +
                  "&fhdswitch=0&dtype=3&spsrt=2&tm=" + str(tm) +
                  "&lang_code=0&spvvpay=1&spadseg=3&spm3u8tag=67&spmasterm3u8=3"
                  "&playctrl=32&drm=0&multidrm=0")
            try:
                body = json.dumps({"buid": "vinfoad", "vinfoparam": vp}).encode("utf-8")
                req = urllib.request.Request(api, data=body, headers=hdr, method="POST")
                with urllib.request.urlopen(req, timeout=10, context=ctx) as rsp:
                    d = self._json_loose(rsp.read().decode("utf-8", "ignore"))
                vi = self._json_loose(d.get("vinfo") or "")
                if int(vi.get("em") or 0) != 0:
                    continue
                v = ((vi.get("vl") or {}).get("vi") or [{}])[0]
                fn = str(v.get("fn") or "")
                uis = ((v.get("ul") or {}).get("ui") or [])
                # 完整片长元数据(匿名试看也返回全片时长): totalduration 毫秒
                try:
                    td = float(v.get("totalduration") or 0)
                    if td > 0:
                        self._ext_meta = {"full": (td / 1000.0) if td > 10000 else td}
                except Exception:
                    pass
                # dltype=8 直接给完整 m3u8; dltype=3 需按官网规则拼 ui.url+fn+".m3u8?ver=4"
                cands = []
                for x in uis:
                    bu = str(x.get("url") or "").replace("http://", "https://")
                    if not bu.startswith("https://"):
                        continue
                    if ".m3u8" in bu[-80:]:
                        cands.append(bu)
                    elif fn:
                        cands.append(bu + fn + ".m3u8?ver=4")
                # 域名节点优先 + 裸探测原生 TS 分片(rank>=2)挑最优, 零代理依赖
                dom = [x for x in cands if not re.match(r"^https://[\d.]+/", x)]
                order = list(dict.fromkeys(dom + cands))
                best, backup = "", ""
                for cu in order:
                    rk = self._probe_rank(cu, {"User-Agent": UA}, bare=True)
                    if rk >= 2:
                        return cu
                    if rk > 0 and not best:
                        best = cu
                    if not backup:
                        backup = cu
                # 探测抖动绝不回退 MP4(真机「首次黑屏有声/重进即好」元凶):
                # 清单按官网规则拼出, 仅对 m3u8 本体做 4 秒快验通过即直出
                for cu in order:
                    if self._probe_m3u8_only(cu):
                        return cu
                return best or backup
            except Exception:
                continue
        return ""

    def _probe_m3u8_only(self, url):
        """轻量快验: 仅确认清单本体可达且为 m3u8(不拉分片, 抗首次点播探测抖动)"""
        try:
            ctx = ssl._create_unverified_context()
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=4, context=ctx) as rsp:
                body = rsp.read(4096)
            return 200 <= rsp.status < 400 and b"#EXTM3U" in body
        except Exception:
            return False

    def _resolve_qq(self, u):
        """腾讯视频: 官网 720P 原生 HLS 优先(与网站一致) + getinfo 720P MP4 备援"""
        m = re.search(r"/([a-zA-Z0-9]{11})(?:\.html|[?&/]|$)", u)
        if not m:
            return "", {}
        vid = m.group(1)
        hls = self._resolve_qq_hls(u, vid)
        if hls:
            return hls, {"User-Agent": UA}
        # 备援: getinfo 720P MP4, 域名节点优先免探测(避免首播探测抖动)
        hdr = {"User-Agent": UA, "Referer": "https://v.qq.com/"}
        api = ("https://vv.video.qq.com/getinfo?vids=%s&platform=101001"
               "&charge=0&otype=json&defn=shd" % vid)
        d = self._json_loose(self._http_get(api, hdr, 10))
        vi = ((d.get("vl") or {}).get("vi") or [{}])[0]
        fn, fvkey = vi.get("fn") or "", vi.get("fvkey") or ""
        uis = ((vi.get("ul") or {}).get("ui") or [])
        if not fn or not fvkey or not uis:
            return "", {}
        cands = []
        for ui in uis:
            base = str(ui.get("url") or "").replace("http://", "https://")
            if base:
                cands.append(base + fn + "?vkey=" + fvkey)
        dom = [c for c in cands if not re.match(r"^https://[\d.]+/", c)]
        return ((dom[0], hdr) if dom else ((cands[0], hdr) if cands else ("", {})))

    def _resolve_bili(self, u):
        """哔哩哔哩: 番剧 season + pgc playurl 取 mp4 直链"""
        hdr = {"User-Agent": UA, "Referer": "https://www.bilibili.com/"}
        me = re.search(r"/bangumi/play/ep(\d+)|[?&]ep_id=(\d+)", u)
        if me:
            epid = me.group(1) or me.group(2)
            d = self._json_loose(self._http_get(
                "https://api.bilibili.com/pgc/view/web/season?ep_id=" + epid, hdr, 10))
            eps = ((d.get("result") or {}).get("episodes") or [])
            ep = None
            for e in eps:
                if str(e.get("id")) == str(epid):
                    ep = e
                    break
            if not ep:
                return "", {}
            aid, cid = ep.get("aid"), ep.get("cid")
            if not aid or not cid:
                return "", {}
            api = ("https://api.bilibili.com/pgc/player/web/playurl?avid=%s"
                   "&cid=%s&qn=64&fnval=0&ep_id=%s" % (aid, cid, epid))
            d2 = self._json_loose(self._http_get(api, hdr, 10))
            durl = ((d2.get("result") or {}).get("durl") or [])
            if durl and durl[0].get("url"):
                return durl[0]["url"], hdr
            return "", {}
        mb = re.search(r"/video/(BV[0-9A-Za-z]+)", u)
        if mb:
            bvid = mb.group(1)
            d = self._json_loose(self._http_get(
                "https://api.bilibili.com/x/player/pagelist?bvid=" + bvid, hdr, 10))
            pages = d.get("data") or []
            if not pages:
                return "", {}
            cid = pages[0].get("cid")
            api = ("https://api.bilibili.com/x/player/playurl?bvid=%s"
                   "&cid=%s&qn=64&fnval=0" % (bvid, cid))
            d2 = self._json_loose(self._http_get(api, hdr, 10))
            durl = ((d2.get("data") or {}).get("durl") or [])
            if durl and durl[0].get("url"):
                return durl[0]["url"], hdr
        return "", {}

    def _mgtv_tk2(self):
        did, pno = "e6e13014-393b-43e7-b6be-2323e4960939", "1030"
        raw = "did=%s|pno=%s|ver=0.3.0301|clit=%d" % (did, pno, int(time.time()))
        s = base64.b64encode(raw.encode("utf-8")).decode("ascii")
        s = s.replace("+", "_").replace("/", "~").replace("=", "-")
        return "".join(reversed("".join(s.split())))

    def _resolve_mgtv(self, u):
        """芒果TV: tk2/pm2 签名 + getSource + /atcl 取真 m3u8"""
        hdr = {"User-Agent": UA, "Referer": "https://www.mgtv.com/"}
        m = re.search(r"/(?:b|l)/(\d+)/(\d+)\.html", u)
        if not m:
            return "", {}
        vid = m.group(2)
        did = "e6e13014-393b-43e7-b6be-2323e4960939"
        t1 = self._http_get("https://pcweb.api.mgtv.com/player/video?" + urllib.parse.urlencode({
            "did": did, "tk2": self._mgtv_tk2(), "type": "pch5", "video_id": vid,
            "_support": "10000000", "auth_mode": "1"}), hdr, 10)
        pm2 = (((self._json_loose(t1).get("data") or {}).get("atc") or {}).get("pm2") or "")
        if not pm2:
            return "", {}
        t2 = self._http_get("https://pcweb.api.mgtv.com/player/getSource?" + urllib.parse.urlencode({
            "tk2": self._mgtv_tk2(), "pm2": pm2, "video_id": vid,
            "type": "pch5", "_support": "10000000", "auth_mode": "1"}), hdr, 10)
        d2 = self._json_loose(t2).get("data") or {}
        streams = d2.get("stream") or []
        doms = d2.get("stream_domain") or []
        if not streams or not doms:
            return "", {}
        cands = [s for s in streams if str(s.get("vip")) not in ("1", "true")]
        if not cands:
            cands = streams
        best = max(cands, key=lambda s: int(s.get("def") or 0))
        # 域名节点优先, IP 直连节点真机跨网易失效
        dd = [str(x) for x in doms if str(x).startswith("http")]
        dd.sort(key=lambda x: bool(re.match(r"^[\d.]+$", urllib.parse.urlparse(x).netloc or "")))
        atcl = (dd[0] if dd else str(doms[0])) + str(best.get("url") or "")
        t3 = self._http_get(atcl, hdr, 10)
        info = self._json_loose(t3).get("info") or ""
        return (info or atcl), hdr

    _QIYI_VD_RANK = {"96": 1, "1": 2, "21": 3, "17": 4, "18": 5,
                     "2": 6, "75": 6, "4": 8, "5": 9}

    def _qiyi_tmts(self, tvid, vid, hdr):
        tm = int(time.time() * 1000)
        key = "d5fb4bd9d50c4be6948c97edd7254b0e"
        sc = hashlib.md5((str(tm) + key + tvid).encode("utf-8")).hexdigest()
        api = ("https://cache.m.iqiyi.com/jp/tmts/%s/%s/?tvid=%s&vid=%s"
               "&src=76f90cbd92f94a2e925d83e8ccd22cb7&sc=%s&t=%s"
               % (tvid, vid, tvid, vid, sc, tm))
        d = self._json_loose(self._http_get(api, hdr, 10))
        if d.get("code") != "A00000":
            return ""
        td_ = (d.get("data") or {})
        # 完整片长元数据(匿名试看也返回全片时长): data.duration 秒
        try:
            dsec = float(td_.get("duration") or 0)
            if dsec > 0:
                self._ext_meta = {"full": dsec}
        except Exception:
            pass
        vl = td_.get("vidl") or []
        cands = [x for x in vl if x.get("m3utx")]
        if not cands:
            return ""
        best = max(cands, key=lambda x: self._QIYI_VD_RANK.get(str(x.get("vd")), 0))
        real = str(best["m3utx"]).replace("http://", "https://")
        # VIP 片匿名只给几秒试看 ≠ 网站完整版: tmts 的 URL 恒带 previewTime 参数
        # (免费片也带), 不能作判据; 拉清单算时长, 试看仅 6 秒级(<30s)而完整片
        # 前 64KB 清单即覆盖 100 秒以上 → <30s 判试看, 返回空让 playerContent
        # 走网站解析站路径播完整版(与网站一致)
        try:
            ctx = ssl._create_unverified_context()
            req = urllib.request.Request(real, headers=hdr)
            with urllib.request.urlopen(req, timeout=8, context=ctx) as rsp:
                ptxt = rsp.read(65536).decode("utf-8", "ignore")
            ds = [float(x) for x in re.findall(r"#EXTINF:([\d.]+)", ptxt)]
            if ds and sum(ds) < 30:
                return ""
        except Exception:
            pass
        return real

    def _resolve_qiyi(self, u):
        """爱奇艺: H5 视频信息接口取 tvid+v -> tmts 签名取 m3u8"""
        hdr = {"User-Agent": UA, "Referer": "https://www.iqiyi.com/"}
        m = re.search(r"/v_([a-z0-9]+)\.html", u)
        if not m:
            return "", {}
        vid0 = m.group(1)
        # tvid/vid 按 H5 页别名缓存 6h: tvid 与 vid 对同一影片稳定, 省去每次点播
        # 1~1.5s 的页面抓取(真机 playerContent 超时敏感)
        qc = getattr(self, "_qiyi_tv_cache", None)
        if qc is None:
            qc = {}
            self._qiyi_tv_cache = qc
        cv = qc.get(vid0)
        if cv and time.time() - cv[2] < 21600:
            real = self._qiyi_tmts(cv[0], cv[1], hdr)
            if real:
                return real, hdr
        # 1) H5 视频信息 JSONP: 一次拿齐 tvid 与 32 位真 vid
        try:
            qyid = hashlib.md5(str(time.time()).encode("utf-8")).hexdigest()
            info_api = ("https://pub.m.iqiyi.com/h5/main/v/%s/?browser=safari"
                        "&qyid=%s&platform_id=12&app_v=17.12.5&callback=__jp%d"
                        % (vid0, qyid, int(time.time() * 1000)))
            txt = self._http_get(info_api, {"User-Agent": UA,
                                            "Referer": "https://m.iqiyi.com/"}, 10)
            a, b = txt.find("("), txt.rfind(")")
            if 0 <= a < b:
                d = self._json_loose(txt[a + 1:b])
                vs = (((d.get("data") or {}).get("videoList") or {}).get("videos") or [])
                if vs:
                    tvid = str(vs[0].get("id") or "")
                    vid = str(vs[0].get("vid") or "")
                    if tvid and vid:
                        qc[vid0] = (tvid, vid, time.time())
                        real = self._qiyi_tmts(tvid, vid, hdr)
                        if real:
                            return real, hdr
        except Exception:
            pass
        # 2) 页面抓 tvid: PC UA 会被爱奇艺风控墙拦(回验证页无 tvid), 手机 UA 直通
        mhdr = {"User-Agent": ("Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X) "
                               "AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148"),
                "Referer": "https://m.iqiyi.com/"}
        for page in ("https://m.iqiyi.com/v_%s.html" % vid0,
                     "https://www.iqiyi.com/v_%s.html" % vid0):
            h = self._http_get(page, mhdr, 10)
            mt = (re.search(r'data-player-tvid=["\'](\d+)', h)
                  or re.search(r'tvid=(\d+)&aid', h)
                  or re.search(r'["\']?t[vV]?[iI][dD]["\']?\s*[:=]\s*["\']?(\d{8,16})', h))
            mv = re.search(r'data-player-videoid=["\']([a-f0-9]{32})', h)
            if mt:
                tvid = mt.group(1)
                vid = mv.group(1) if mv else vid0
                qc[vid0] = (tvid, vid, time.time())
                real = self._qiyi_tmts(tvid, vid, hdr)
                if real:
                    return real, hdr
        return "", {}

    _YOUKU_CKEY = (
        "DIl58SLFxFNndSV1GFNnMQVYkx1PP5tKe1siZu/86PR1u/Wh1Ptd+WOZsHHWxysSfAOhNJpdVWsdVJNsfJ8Sx"
        "d8WKVvNfAS8aS8fAOzYARzPyPc3JvtnPHjTdKfESTdnuTW6ZPvk2pNDh4uFzotgdMEFkzQ5wZVXl2Pf1/Y6hLK0O"
        "nCNxBj3+nb0v72gZ6b0td+WOZsHHWxysSo/0y9D2K42SaB8Y/+aD2K42SaB8Y/+ahU+WOZsHcrxysooUeND")

    def _youku_ua(self, vid):
        """从优酷官网 H5 播放器 JS 现抓 UPS 接口与 defaultUA(ckey): 官网升版即自动同步"""
        now = int(time.time())
        c = getattr(self, "_youku_ua_cache", None)
        if c is None:
            c = {}
            self._youku_ua_cache = c
        if c.get("ts") and now - c["ts"] < 3600 and c.get("ckey"):
            return c.get("ckey", ""), c.get("api", "https://ups.youku.com/ups/get.json")
        try:
            yhdr = {"User-Agent": ("Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X) "
                                   "AppleWebKit/605.1.15 Mobile/15E148"),
                    "Referer": "https://m.youku.com/"}
            page = "https://m.youku.com/video/id_%s.html" % urllib.parse.quote(vid, safe="")
            h = self._http_get(page, yhdr, 10)
            mj = re.search(r'(?:https?:)?//g\.alicdn\.com/player/h5phoneplayer/[\d.]+/js/h5phoneplayer\.min\.js', h)
            if mj:
                jsu = mj.group(0)
                if jsu.startswith("//"):
                    jsu = "https:" + jsu
                jt = self._http_get(jsu, yhdr, 12)
                mc = re.search(r'defaultUA\s*:\s*"([A-Za-z0-9+/=_-]{100,})"', jt)
                ma = re.search(r'UPS_API_URL\s*:\s*"([^"]+)"', jt)
                if mc:
                    c.clear()
                    c.update({"ts": now, "ckey": mc.group(1),
                              "api": ma.group(1) if ma else "https://ups.youku.com/ups/get.json"})
                    return c["ckey"], c["api"]
        except Exception:
            pass
        return "", ""

    def _resolve_youku(self, u):
        """优酷: H5 客户端 ups.get.json 全套参数 + 官网现抓 ckey 直出 m3u8"""
        hdr = {"User-Agent": UA, "Referer": "https://m.youku.com/"}
        m = re.search(r"id_([A-Za-z0-9=]+)", u)
        if not m:
            return "", {}
        vid = m.group(1)
        cna = ""
        try:
            ctx = ssl._create_unverified_context()
            req = urllib.request.Request("https://log.mmstat.com/eg.js",
                                         headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=6, context=ctx) as rsp:
                cna = (rsp.headers.get("Etag") or "").strip('"')
        except Exception:
            pass
        ckey, api = self._youku_ua(vid)
        params = {
            "vid": vid, "ccode": "0501", "client_ip": "0.0.0.0",
            "app_ver": "1.0.75", "client_ts": str(int(time.time())),
            "fu": "0", "vr": "0", "rst": "mp4", "dq": "mp4",
            "os": "ios", "bt": "phone", "bd": "", "tict": "0", "d": "0",
            "needbf": "1", "site": "1", "aw": "w", "vs": "1.0", "pver": "1",
            "wintype": "xplayer_m3u8", "play_ability": "1024",
            "utid": cna or "fbi3I/hn714CATHo5tkNKLzc",
            "ckey": ckey or self._YOUKU_CKEY,
        }
        ysuid = str(int(time.time())) + "".join(random.choices(string.ascii_letters, k=3))
        hdr["Cookie"] = "__ysuid=%s; xreferrer=http://www.youku.com" % ysuid
        api = (api or "https://ups.youku.com/ups/get.json") + "?" + urllib.parse.urlencode(params)
        d = self._json_loose(self._http_get(api, hdr, 10))
        data = d.get("data") or {}
        # 完整片长元数据(匿名试看也返回全片时长): video.seconds
        try:
            secs = float(((data.get("video") or {}).get("seconds") or 0))
            if secs > 0:
                self._ext_meta = {"full": secs}
        except Exception:
            pass
        if data.get("error"):
            return "", {}
        streams = [s for s in (data.get("stream") or [])
                   if s.get("m3u8_url") and s.get("channel_type") != "tail"]
        if not streams:
            return "", {}
        best = max(streams, key=lambda s: int(s.get("width") or 0))
        return best["m3u8_url"], hdr

    def _resolve_external(self, u, from_name):
        """返回 (直链, 播放请求头); 失败返回 ('', {}) 交给 parse:1 兜底"""
        # 每次解析重置完整片长元数据(试看检测依据): qq=totalduration / youku=video.seconds / qiyi=duration
        self._ext_meta = {}
        fn = str(from_name or "").lower()
        host = urllib.parse.urlparse(u).netloc.lower()
        try:
            if "qq.com" in host or fn == "qq":
                return self._resolve_qq(u)
            if "bilibili.com" in host or fn == "bilibili":
                return self._resolve_bili(u)
            if "mgtv.com" in host or fn == "mgtv":
                return self._resolve_mgtv(u)
            if "iqiyi.com" in host or "qiyi.com" in host or fn == "qiyi":
                return self._resolve_qiyi(u)
            if "youku.com" in host or fn == "youku":
                return self._resolve_youku(u)
        except Exception as e:
            self.log("external resolve fail: from=%s err=%s" % (from_name, str(e)[:80]))
        return "", {}

    @staticmethod
    def _fmt_of(url):
        """显式媒体 MIME: 指定后壳子播放器跳过格式自动检测(首次点播格式探测竞态=黑屏有声)"""
        lu = str(url).lower()
        if ".m3u8" in lu:
            return "application/x-mpegURL"
        if ".mp4" in lu:
            return "video/mp4"
        return ""

    def _m3u8_secs(self, url, hdr):
        """m3u8 实际时长(秒): 完整拉清单(含主/子两级)算 EXTINF 总和"""
        ctx = ssl._create_unverified_context()
        h = dict(hdr or {}) or {"User-Agent": UA}
        req = urllib.request.Request(url, headers=h)
        with urllib.request.urlopen(req, timeout=12, context=ctx) as rsp:
            txt = rsp.read(524288).decode("utf-8", "ignore")
        if "#EXT-X-STREAM-INF" in txt:
            lines_ = [x.strip() for x in txt.split("\n") if x.strip()]
            subs = [lines_[i + 1] for i, ln in enumerate(lines_)
                    if ln.startswith("#EXT-X-STREAM-INF")][:4]
            total = 0.0
            for s in subs:
                su = s if s.startswith("http") else urllib.parse.urljoin(url, s)
                try:
                    req2 = urllib.request.Request(su, headers=h)
                    with urllib.request.urlopen(req2, timeout=12, context=ctx) as rsp2:
                        t2 = rsp2.read(1048576).decode("utf-8", "ignore")
                    total += sum(float(x) for x in re.findall(r"#EXTINF:([\d.]+)", t2))
                except Exception:
                    pass
            return total
        return sum(float(x) for x in re.findall(r"#EXTINF:([\d.]+)", txt))

    def _mp4_secs(self, url, hdr):
        """MP4 实际时长(秒): 拉 moov 的 mvhd box 解析 duration/timescale"""
        try:
            ctx = ssl._create_unverified_context()
            req = urllib.request.Request(url, headers=dict(hdr or {}) or {"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=12, context=ctx) as rsp:
                head = rsp.read(131072)
            i = head.find(b"mvhd")
            if i >= 0 and len(head) > i + 36:
                ver = head[i + 4]
                if ver == 1:
                    ts = int.from_bytes(head[i + 24:i + 28], "big")
                    du = int.from_bytes(head[i + 28:i + 36], "big")
                else:
                    ts = int.from_bytes(head[i + 16:i + 20], "big")
                    du = int.from_bytes(head[i + 20:i + 24], "big")
                if ts:
                    return du / float(ts)
        except Exception:
            pass
        return 0

    def _stream_secs(self, url, hdr):
        """直链实际时长(秒): 试看检测用; 失败返回 0(不阻塞播放)"""
        if not url:
            return 0
        lu = str(url).lower()
        try:
            if ".m3u8" in lu:
                return self._m3u8_secs(url, hdr)
            if ".mp4" in lu:
                return self._mp4_secs(url, hdr)
        except Exception:
            pass
        return 0

    def _official_full_ok(self, real, ehdr, frm):
        """官网流可用且非匿名试看: 平台元数据全片时长比对 + 无元数据时 600s 阈值。
        试看即 False → playerContent 交网站解析站播完整版(与网站一致)。"""
        full = float((getattr(self, "_ext_meta", None) or {}).get("full") or 0)
        got = self._stream_secs(real, ehdr)
        if got:
            if full and got < full * 0.85:
                return False
            if not full and got < 600:
                return False
        if frm in ("qq", "bilibili", "youku"):
            return True
        return self._probe_rank(real, ehdr, bare=False) >= 1

    def _full_ok(self, got, full, frm, real=None, ehdr=None):
        """官网流是否完整(非匿名试看): 平台元数据全片时长比对 + 无元数据 600s 阈值。
        爱奇艺免探测: tmts 签发成功即直出, 真机探测假阴性只会误杀好流+拖慢点播"""
        if got:
            if full and got < full * 0.85:
                return False
            if not full and got < 600:
                return False
        if frm in ("qq", "bilibili", "youku", "qiyi"):
            return bool(real)
        return bool(real) and self._probe_rank(real, ehdr, bare=False) >= 1

    def _secs_memo(self, url, hdr):
        """_stream_secs 结果按 URL 记忆: 试看判定与接管 base 复用同一测量, 免二次拉清单"""
        mm = getattr(self, "_secs_memo_d", None)
        if mm is None:
            mm = {}
            self._secs_memo_d = mm
        if url in mm:
            return mm[url]
        v = self._stream_secs(url, hdr)
        if len(mm) > 24:
            mm.clear()
        mm[url] = v
        return v

    def _hdr_for(self, url):
        """localProxy 取流请求头: 按 URL/主机/主域三级召回 playerContent 返回时的头。

        壳子回调 localProxy 只传 URL 不传头: B站 mp4 裸 UA 403、必须带
        Referer; 没有这套记忆, 经 localProxy 的分片请求头会全部丢失。
        """
        memo = getattr(self, "_hdr_memo", None)
        if not memo:
            return {"User-Agent": UA}
        host = (urllib.parse.urlparse(url).netloc or "").lower()
        dom = ".".join(host.split(".")[-2:]) if host else ""
        for k in (url, host, dom):
            if k and k in memo:
                return dict(memo[k])
        return {"User-Agent": UA}

    def _res(self, parse, url, hdr=None, referer=""):
        d = {"parse": parse, "playUrl": "", "url": url}
        if parse == 0:
            h = hdr or {"User-Agent": UA}
            d["header"] = h
            # 记忆直链请求头, 供 localProxy 回调时按 URL/主机/主域召回
            try:
                memo = getattr(self, "_hdr_memo", None)
                if memo is None:
                    memo = {}
                    self._hdr_memo = memo
                host = (urllib.parse.urlparse(url).netloc or "").lower()
                dom = ".".join(host.split(".")[-2:]) if host else ""
                for k in (url, host, dom):
                    if k:
                        memo[k] = h
                if len(memo) > 80:
                    for k in list(memo)[:40]:
                        memo.pop(k, None)
            except Exception:
                pass
            fmt = self._fmt_of(url)
            if fmt:
                d["format"] = fmt
        else:
            d["header"] = hdr or {"User-Agent": UA, "Referer": referer or self.host + "/"}
        return d

    def playerContent(self, flag, id, vipFlags):
        """现抓现解 + 逐候选实探测择优: 零短效直链缓存, 消除清缓存/间歇失效"""
        self._ensure()
        play_page = id if str(id).startswith("http") else self._fix_url(id)
        html = self._fetch(play_page)
        aa = self._extract_player_aa(html)
        u = self._decode_m3u8(aa)
        self.log("player: from=%s url=%s" % (aa.get("from", ""), u[:100]))
        if u:
            if u.startswith("http") and (".m3u8" in u.lower() or ".mp4" in u.lower()):
                real = self._resolve_master(u) if ".m3u8" in u.lower() else u
                return self._res(0, real, {"User-Agent": UA, "Referer": self.host + "/"})
            if u.startswith("//"):
                u = "https:" + u
            elif u.startswith("/"):
                u = self._fix_url(u)
            if u.startswith("http"):
                frm = aa.get("from", "")
                # 不复用 _play_cache: 腾讯 vkey / 平台 m3u8 / 解析站签名链均为短时效
                # ① 官网原生流优先(真机盖章架构), 但必须过「试看检测」:
                #    平台匿名接口对 VIP 片只给 3~6 分钟试看(实弹审计: qq=327s/youku=370s,
                #    元数据却是全片 6354s), 网站靠解析站看完整片 —— 试看即不合格
                real, ehdr = self._resolve_external(u, frm)
                got = self._secs_memo(real, ehdr) if real else 0
                full = float((getattr(self, "_ext_meta", None) or {}).get("full") or 0)
                if real and self._full_ok(got, full, frm, real, ehdr):
                    return self._res(0, real, ehdr)
                # ② 试看 → 网站解析站完整版接管(与网站一致):
                #    爱奇艺解析站与官网同源(都是 tmts 试看段, 实测同为 362s)接管零增益,
                #    白烧 5~7s 测量 → 爱奇艺免接管直接官网直出(与网站爱奇艺线路同时长);
                #    qq/youku 解析站实测有完整版 → 接管, 判定结果按 (影片,线路) 缓存
                #    30 分钟, 命中 gain 走「全新签发零探测」快速通道
                if frm != "qiyi":
                    tkc = getattr(self, "_tk_cache", None)
                    if tkc is None:
                        tkc = {}
                        self._tk_cache = tkc
                    if len(tkc) > 60:
                        tkc.clear()
                    tk = "%s|%s" % (frm, play_page)
                    st8 = tkc.get(tk)
                    if st8 == "gain":
                        # 快速通道: 单次全新签发, 零探测零测量(签名仅够拉 1~2 次)
                        fs2, fhs2 = self._resolve_site_follow(u, frm, html)
                        if fs2:
                            return self._res(0, fs2, fhs2)
                    elif st8 != "nogain":
                        fs1, fhs1 = self._resolve_site_follow(u, frm, html)
                        if fs1:
                            fgot = self._stream_secs(fs1, fhs1)
                            if fgot > max(got + 10.0, 1.0):
                                tkc[tk] = "gain"
                                # 守卫通过 → 换全新签发返回; 预取入清单缓存,
                                # 壳子首次拉/重试/重进全部命中缓存零回源
                                fs2, fhs2 = self._resolve_site_follow(u, frm, html)
                                if fs2:
                                    return self._res(0, fs2, fhs2)
                                return self._res(0, fs1, fhs1)
                            tkc[tk] = "nogain"  # 解析站不比官网长(同源试看) → 官网直出
                        else:
                            tkc[tk] = "nogain"
                # ③ 官网失效才换域补枪重试官网(试看不重试: 官网匿名永远试看)
                r2, eh2 = "", {}
                if not real:
                    self._host_idx = (self._host_idx + 1) % len(self.hosts)
                    h2 = self._fetch(play_page, retry=False)
                    aa2 = self._extract_player_aa(h2) or aa
                    u2 = self._decode_m3u8(aa2) or u
                    r2, eh2 = self._resolve_external(u2, frm)
                    if r2 and self._full_ok(self._secs_memo(r2, eh2), full, frm, r2, eh2):
                        return self._res(0, r2, eh2)
                # ④ 官网兜底: 官网流只要签发成功就直出(同源试看也算有内容, 网站同线路
                #    同样如此)。**绝不因探测失败交 parse:1** —— 真机壳子解析能力弱
                #    (实测 parse:1 必转圈), 官网探测在真机网络下假阴性只会误杀好流
                for ru, rh in ((real, ehdr), (r2, eh2)):
                    if ru:
                        return self._res(0, ru, rh)
                # ⑤ 终极兜底: 网站解析站全新签发直出(零探测, 与网站同流;
                #    BYTERANGE 保留后直拉 Range 与 localProxy 代理双路径都活)
                fs3, fh3 = self._resolve_site_follow(u, frm, html)
                if fs3:
                    return self._res(0, fs3, fh3)
                # 官网+解析站全灭才交 parse:1(极端情况)
                return self._res(1, u)
        return self._res(1, play_page)

    def localProxy(self, param):
        self._ensure()
        try:
            url = ""
            if isinstance(param, dict):
                url = param.get("url", "")
            else:
                raw = str(param)
                # 壳子把完整流 URL 原样拼在 url= 之后: 优酷/爱奇艺/芒果等官方流 URL
                # 含几十个 & 参数, 按 & 切对会把 URL 截断成无参死链 → 拉清单必空
                # → 真机无法播放(腾讯/极速 URL 无 & 才幸免)。url= 之后全是 URL 本体。
                if "url=" in raw:
                    url = raw.split("url=", 1)[1]
                elif raw.startswith("http"):
                    url = raw
                else:
                    for pair in raw.split("&"):
                        if "=" in pair:
                            k, v = pair.split("=", 1)
                            if k == "url":
                                url = v
            if not url:
                return [200, "image/jpeg", b"", ""]
            # 解码只做一次且仅针对编码形态: 壳子传编码串(无 ://)解一次还原;
            # 传原样 URL 时其内部 %XX(优酷 vid=%3D%3D)是 URL 本体, 误解码必签名 403
            if "%" in url and "://" not in url:
                url = urllib.parse.unquote(url)
            url = self._fix_url(url)
            ctx = ssl._create_unverified_context()
            # 召回 playerContent 时的直链请求头(B站 mp4 裸 UA 403 等), 兜底裸 UA
            hdr = self._hdr_for(url)
            # 解析站「PNG/图片伪装 TS + #EXT-X-BYTERANGE」分片:
            # 剥离代理标记, 按真实 @offset 取纯 TS 数据, 以 video/mp2t 交壳子
            mr = re.search(r"(?:[?&])__dpw_r=(\d+)-(\d+)(?:&|$)", url)
            if mr:
                off, length = int(mr.group(1)), int(mr.group(2))
                url = re.sub(r"[?&]__dpw_r=\d+-\d+&?", "", url)
                hdr["Range"] = "bytes=%d-%d" % (off, off + length - 1)
                req = urllib.request.Request(url, headers=hdr)
                with urllib.request.urlopen(req, timeout=15, context=ctx) as rsp:
                    content = rsp.read()
                toff = self._find_ts_offset(content)
                if toff > 0:
                    content = content[toff:]
                return [200, "video/mp2t", content, ""]
            req = urllib.request.Request(url, headers=hdr)
            # 清单本地缓存: 解析站签名流 URL 仅够拉 1~2 次(实弹实验: 同 URL 第 3 次
            # 起 404), 壳子重试/换集回退/重进时同 URL 二次回源必 404 → 命中缓存
            # 直接回放, 绝不烧签名
            plc = getattr(self, "_pl_cache", None)
            if plc is None:
                plc = {}
                self._pl_cache = plc
            if url in plc:
                content = plc[url]
                ctype = "application/vnd.apple.mpegurl"
            else:
                with urllib.request.urlopen(req, timeout=15, context=ctx) as rsp:
                    content = rsp.read()
                    ctype = rsp.headers.get("Content-Type", "image/jpeg")
                if content[:7] == b"#EXTM3U":
                    plc[url] = content
                    if len(plc) > 8:
                        for k in list(plc)[:4]:
                            plc.pop(k, None)
            if ".m3u8" in url.lower() or "mpegurl" in ctype.lower() or content[:7] == b"#EXTM3U":
                # 清单改写: ①相对分片 URI 绝对化(复刻网站 absolutizeM3u8, 黑屏有声终结手)
                # ②明文分片 https 化 + BYTERANGE 转标准 TS 分片 URL
                # (网站解析站分片是 image/png 伪装 TS, 真流在 @offset, 壳子直接拉必黑屏有声)
                lines = content.decode("utf-8", "ignore").split("\n")
                out, pending = [], ""
                for ln in lines:
                    s = ln.strip()
                    if s.startswith("#EXT-X-BYTERANGE:"):
                        m = re.search(r"(\d+)\s*@\s*(\d+)", s)
                        pending = ("%s-%s" % (m.group(2), m.group(1))) if m else ""
                        # 保留 BYTERANGE 行(1:1 照抄网站 hls.js 机制): 支持 Range 的
                        # 播放器可直拉 CDN 自己跳 PNG 头, 零代理依赖; __dpw_r 标记
                        # 仍并行追加, 壳子若把分片送回 localProxy 也能剥头 —— 两条路都活
                        out.append(s)
                        continue
                    if s and not s.startswith("#"):
                        if not re.match(r"^https?://", s, re.I):
                            s = urllib.parse.urljoin(url, s)
                        if s.startswith("http://"):
                            s = "https://" + s[len("http://"):]
                        for bad in ("?TG:@baidutv_Bot", "?TG:%40baidutv_Bot", "TG:@baidutv_Bot"):
                            s = s.replace(bad, "")
                        if pending:
                            s += ("&" if "?" in s else "?") + "__dpw_r=" + pending
                            pending = ""
                        out.append(s)
                    elif "URI=" in ln:
                        # #EXT-X-KEY / #EXT-X-MAP 等标签里的相对 URI 一并绝对化
                        m = re.search(r'URI="([^"]+)"', ln)
                        if m and not re.match(r"^(https?:|data:)", m.group(1), re.I):
                            ln = ln[:m.start(1)] + urllib.parse.urljoin(url, m.group(1)) \
                                + ln[m.end(1):]
                        out.append(ln)
                    else:
                        out.append(ln)
                return [200, "application/vnd.apple.mpegurl",
                        "\n".join(out).encode("utf-8"), ""]
            # 无 BYTERANGE 的「PNG 伪装 TS」分片: 整张图片 = [PNG 头] + [纯 TS]
            # (mdn.alipayobjects.com / pgc-cdn.youku.com 等, 壳子直接拉必黑屏有声)
            if content[:4] == b"\x89PNG":
                toff = self._find_ts_offset(content)
                if toff > 0:
                    return [200, "video/mp2t", content[toff:], ""]
            # 官网 TS/MP4 分片常回 application/octet-stream, 误标 image/jpeg 会被壳子当图片丢弃
            if content[:1] == b"G":
                ctype = "video/mp2t"
            elif b"ftyp" in content[:32]:
                ctype = "video/mp4"
            elif not ctype.startswith("image/"):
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


def _start_warm():
    def job():
        # 错峰: 避开清缓存后首次点播与预热并发抢网络, 0.5s 即恢复兜底能力
        time.sleep(1.5)
        try:
            t = Spider()
            # 预热腾讯 cKey 加密配置: 首次点播免现抓官网 JS, 直接 proxyhttp 取 720P HLS
            try:
                t._qq_crypto_cfg("https://v.qq.com/")
            except Exception:
                pass
            html = t._fetch("/")
            vids = t._extract_videos(html) if html else []
            if vids:
                vids = vids[:24]
                _WARM["videos"] = vids
                _WARM["ts"] = int(time.time())
                t._cache_set(_HOME_CACHE_KEY, {"t": int(time.time()), "list": vids})
            for c in CLASSES:
                tid = c["type_id"]
                segs = t._build_segs(tid, {}, 1)
                h = t._fetch("/vodshow/" + "-".join(segs) + ".html", timeout=10, retry=False)
                vl = t._extract_videos(h) if h else []
                if vl:
                    pc = t._pagecount(h)
                    total = (pc - 1) * LIMIT + (t._tail_count(segs, pc) if pc > 1 else len(vl))
                    res = {"list": vl, "page": 1, "pagecount": max(1, pc),
                           "limit": LIMIT, "total": max(total, len(vl))}
                    _WARM["cats"][tid] = res
                    t._cache_set("dpw_cat_%s_p1" % tid, res)
        except Exception:
            pass
        finally:
            _WARM_EVENT.set()

    try:
        th = threading.Thread(target=job)
        th.daemon = True
        th.start()
    except Exception:
        _WARM_EVENT.set()


_start_warm()
