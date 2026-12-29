# -*- coding: utf-8 -*-
# ★写源必加清单
#  ①大图片：列表 item 无 style → 由壳默认卡片；OK影视/影视仓走默认竖卡，不加为大图卡（用户未点单）
#  ②二级分类/筛选器：homeContent 返 filters（key=type_id；class/area/year 三组实测真生效，lang/order/state 站点忽略不做假筛选），
#     categoryContent 消费 extend（accepts dict / JSON str / filter 三种形态）
#  ③搜索：searchContent(key,quick,pg) 关键词 _enc() 编码
# ★写源必检查清单
#  ①翻页：page/pagecount/limit/total 四件齐全，pagecount=满12页+1/半页当前页/越界回退，禁 999 伪分页
#  ②多线路：detail 直链线路排前、内码线路“(需解析)”排后保留不剔除；★线路名用 App 接口名
#     （/config → data.parser 的 player_id→player_name，运行时动态覆盖内置 PLAYER_NAME 表）
#  ③播放线路全通·不通就修：playerContent 只回 parse/url/header，已删除自创 playUrl 字段
#  ④分类覆盖度：/types 返回的全部分类原样保留（14 类：电影/剧集/综艺/动漫/短剧/直播/热舞/传媒/吃瓜/福利/午夜/AI短剧/滴滴/嗒嗒）
#  ⑤图片占位：_pic_fix 过滤死图床/占位图并按 PIC_HOST 补全相对路径；热舞之后的成人分类图床
#     已死/防盗链 → 走本地回环中继 127.0.0.1（补 Referer+UA 拉原图，取不到回退内置分类封面）
# 必加/必检查清单结束
# ★写源前必调·三底座
#  ①记忆库：query_memory 知识库/影视源开发（牛牛视频 v9 四件套补齐 / py源四件套）
#  ②技能包：/sdcard/Download/Operit/skills/SKILL_INDEX.md（tvbox-py-v73 + adaptive 四工作台 + wei-ai-xiao-ge 交付）
#  ③母版：71模板 555 骨架（sys.path.append + from base.spider import Spider + ImportError 兜底）；
#     门禁：checklist_gate.py --deliver --with-doc
# ★OK影视壳加载不出来的四条硬因（2026-10-28 实修，本文件已全部落地）
#  1. init 返回 None → 壳把 spider 置空 → 整源「加载不出来」。必须 return self。
#  2. class Spider(object) 未继承 base.spider.Spider → 壳反射不到基类方法（getProxyUrl/localProxy）即判加载失败。
#     必须 sys.path.append('..') + try: from base.spider import Spider except ImportError: 兜底 + class Spider(Spider)。
#  3. 方法签名缺默认值 → 壳无参调用 TypeError（categoryContent/playerContent/searchContent 最常中）。
#     全部补默认值 + *args/**kwargs。
#  4. 文件名带空格和括号（如「牛牛视频 (1).py」）→ 壳按文件名当模块名 → 非法模块名，加载即失败。
#     ★部署时请改名为 牛牛视频.py 或 nnys.py（纯中文/纯英文，无空格无括号）。
# SKILL_INDEX v2
"""
牛牛视频 (com.qingbian.jz 1.6.3) — TVBox / FongMi py 源
纯标准库：不依赖 requests / Crypto / cryptography

接口层（反编译所得）
  base   : 域名池见 BASES（官方配置源 nn.php 解出，主域会换）
  分类   : GET /types
  首页   : GET /main
  列表   : GET /list?class=&area=&year=&state=&order=&type_id=&wd=&page=
  详情   : GET /detail?vod_id=
  搜索   : GET /search/suggest?wd=   (建议)  /list?wd= (结果)

★ 筛选参数实测（2026-10-28 逐参数比对，每项换值看结果重合度）
  class / area / year  → 真生效，换值结果重合 0（area 取值是「内地」不是「大陆」）
  lang / order / state → 站点一律忽略，换值返回完全相同的 12 条 → 不做假筛选

响应加密
  全部为 AES/ECB/PKCS7 + Base64；密钥 = 请求「路径?参数」前 16 位，不足补 '0'
  例: /types                    -> key="/types0000000000"
      /list?type_id=1&page=1   -> key="/list?type_id=1&"

★ OK影视 / 影视仓「没数据」的四条根因（2026-10-28 实修）
  1. 方法签名缺默认值 —— 壳无参调用直接 TypeError: missing 1 required
     positional argument，表现为「首页空白、分类点不动、搜索无反应」。
     必须全部带默认值（见下方 Spider 各方法）。
  2. 超时预算过长 —— 原逻辑 4 个备用域名 × 15s = 最坏 60s+，壳的加载
     超时（约 10~15s）早到，用户只看到「没数据」。现改：单次 6s、
     总预算 9s、域名按序快速切换、命中即记住，冷启动实测 ~1s。
  3. urllib 没禁系统代理 + 没放宽 SSL —— 电视/盒子上常有全局代理残留，
     且 Android 内置 CA 不全，https 握手直接失败。现统一走
     ProxyHandler({}) + 不校验证书的 opener。
  4. 播放地址含中文未编码 —— bfzy 线路形如 .../video/anina/HD中字/index.m3u8，
     urllib 直接 UnicodeEncodeError，壳播放器也可能拒。现 _u8() 统一百分号编码。
"""
import base64
import json
import re
import sys
import time
try:
    import ssl
except Exception:
    ssl = None
from urllib import request as _rq
from urllib.parse import quote, unquote, urlsplit

try:
    import requests as _rqs
except Exception:
    _rqs = None

# ---------------- 内联 AES（纯标准库，壳里不需要装依赖） ----------------
_SBOX = [
    0x63,0x7c,0x77,0x7b,0xf2,0x6b,0x6f,0xc5,0x30,0x01,0x67,0x2b,0xfe,0xd7,0xab,0x76,
    0xca,0x82,0xc9,0x7d,0xfa,0x59,0x47,0xf0,0xad,0xd4,0xa2,0xaf,0x9c,0xa4,0x72,0xc0,
    0xb7,0xfd,0x93,0x26,0x36,0x3f,0xf7,0xcc,0x34,0xa5,0xe5,0xf1,0x71,0xd8,0x31,0x15,
    0x04,0xc7,0x23,0xc3,0x18,0x96,0x05,0x9a,0x07,0x12,0x80,0xe2,0xeb,0x27,0xb2,0x75,
    0x09,0x83,0x2c,0x1a,0x1b,0x6e,0x5a,0xa0,0x52,0x3b,0xd6,0xb3,0x29,0xe3,0x2f,0x84,
    0x53,0xd1,0x00,0xed,0x20,0xfc,0xb1,0x5b,0x6a,0xcb,0xbe,0x39,0x4a,0x4c,0x58,0xcf,
    0xd0,0xef,0xaa,0xfb,0x43,0x4d,0x33,0x85,0x45,0xf9,0x02,0x7f,0x50,0x3c,0x9f,0xa8,
    0x51,0xa3,0x40,0x8f,0x92,0x9d,0x38,0xf5,0xbc,0xb6,0xda,0x21,0x10,0xff,0xf3,0xd2,
    0xcd,0x0c,0x13,0xec,0x5f,0x97,0x44,0x17,0xc4,0xa7,0x7e,0x3d,0x64,0x5d,0x19,0x73,
    0x60,0x81,0x4f,0xdc,0x22,0x2a,0x90,0x88,0x46,0xee,0xb8,0x14,0xde,0x5e,0x0b,0xdb,
    0xe0,0x32,0x3a,0x0a,0x49,0x06,0x24,0x5c,0xc2,0xd3,0xac,0x62,0x91,0x95,0xe4,0x79,
    0xe7,0xc8,0x37,0x6d,0x8d,0xd5,0x4e,0xa9,0x6c,0x56,0xf4,0xea,0x65,0x7a,0xae,0x08,
    0xba,0x78,0x25,0x2e,0x1c,0xa6,0xb4,0xc6,0xe8,0xdd,0x74,0x1f,0x4b,0xbd,0x8b,0x8a,
    0x70,0x3e,0xb5,0x66,0x48,0x03,0xf6,0x0e,0x61,0x35,0x57,0xb9,0x86,0xc1,0x1d,0x9e,
    0xe1,0xf8,0x98,0x11,0x69,0xd9,0x8e,0x94,0x9b,0x1e,0x87,0xe9,0xce,0x55,0x28,0xdf,
    0x8c,0xa1,0x89,0x0d,0xbf,0xe6,0x42,0x68,0x41,0x99,0x2d,0x0f,0xb0,0x54,0xbb,0x16,
]

_INV_SBOX = [0] * 256
for _i, _v in enumerate(_SBOX):
    _INV_SBOX[_v] = _i

_RCON = [0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1b, 0x36]


def _xtime(a):
    a <<= 1
    if a & 0x100:
        a ^= 0x11b
    return a & 0xff


def _mul(a, b):
    r = 0
    while b:
        if b & 1:
            r ^= a
        a = _xtime(a)
        b >>= 1
    return r & 0xff


def _expand_key(key):
    nk = len(key) // 4
    if nk not in (4, 6, 8):
        raise ValueError('bad key length')
    nr = nk + 6
    w = [list(key[4 * i:4 * i + 4]) for i in range(nk)]
    for i in range(nk, 4 * (nr + 1)):
        t = list(w[i - 1])
        if i % nk == 0:
            t = t[1:] + t[:1]
            t = [_SBOX[b] for b in t]
            t[0] ^= _RCON[i // nk - 1]
        elif nk > 6 and i % nk == 4:
            t = [_SBOX[b] for b in t]
        w.append([w[i - nk][j] ^ t[j] for j in range(4)])
    return w, nr


def _decrypt_block(block, w, nr):
    s = [list(block[i::4]) for i in range(4)]  # 列主序 state
    # AddRoundKey (last)
    for c in range(4):
        for r in range(4):
            s[r][c] ^= w[(nr * 4) + c][r]
    for rnd in range(nr - 1, -1, -1):
        # InvShiftRows
        for r in range(1, 4):
            s[r] = s[r][-r:] + s[r][:-r]
        # InvSubBytes
        for r in range(4):
            for c in range(4):
                s[r][c] = _INV_SBOX[s[r][c]]
        # AddRoundKey
        for c in range(4):
            for r in range(4):
                s[r][c] ^= w[rnd * 4 + c][r]
        if rnd:
            # InvMixColumns
            for c in range(4):
                a0, a1, a2, a3 = s[0][c], s[1][c], s[2][c], s[3][c]
                s[0][c] = _mul(a0, 14) ^ _mul(a1, 11) ^ _mul(a2, 13) ^ _mul(a3, 9)
                s[1][c] = _mul(a0, 9) ^ _mul(a1, 14) ^ _mul(a2, 11) ^ _mul(a3, 13)
                s[2][c] = _mul(a0, 13) ^ _mul(a1, 9) ^ _mul(a2, 14) ^ _mul(a3, 11)
                s[3][c] = _mul(a0, 11) ^ _mul(a1, 13) ^ _mul(a2, 9) ^ _mul(a3, 14)
    out = bytearray(16)
    for c in range(4):
        for r in range(4):
            out[4 * c + r] = s[r][c]
    return bytes(out)


def decrypt_ecb(data, key):
    """AES-ECB 解密并去 PKCS7 填充，返回 bytes"""
    w, nr = _expand_key(key)
    if len(data) % 16:
        data = data[:len(data) - (len(data) % 16)]
    out = bytearray()
    for i in range(0, len(data), 16):
        out += _decrypt_block(data[i:i + 16], w, nr)
    if out:
        pad = out[-1]
        if 0 < pad <= 16 and out[-pad:] == bytes([pad]) * pad:
            out = out[:-pad]
    return bytes(out)


BASE = "https://ccc.chaojichaojichanga.com:35620"
UA = "okhttp/4.9.0"
# ★ 单次 6s + 总预算 9s：壳的加载超时约 10~15s，原来 15s×4 域名会让用户只看到「没数据」
TIMEOUT = 6
_BUDGET = 9.0
# 域名池：★ 顺序按 App 官方配置源 nn.php 解出的结果（2026-10-28 实测）
# 官方池已把 nn.123xiangshang.com 移除，故降为最后兜底；启动时会用 refresh_bases 自动刷新
BASES = [
    "https://kkksss.yuechangyuehao.com:35820",
    "https://ccc.chaojichaojichanga.com:35620",
    "https://ccc.zhegeyoudianchang.com:35620",
    "https://nn.123xiangshang.com:35620",
]
# 配置源（AES/ECB 密钥固定），用于拉最新域名池
CFG_URLS = [
    "https://nnal.oss-cn-beijing.aliyuncs.com/nn.php",
    "https://nn-1352193558.cos.ap-guangzhou.myqcloud.com/nn.php",
]
CFG_KEY = b"@@bull!!!video$$"
# Android Uri.encode 保留集（unreserved + 自定义 allow）
_SAFE = "_-!.~'()*-![.:/,%?&="

# 三步解析接口表（反编译 /config 所得，player_id -> 解析模板）
PARSERS = {
    "djzy": ("http://82.156.24.206:12345/jx/dj.php?url=%s", ""),
    "qyzy": ("http://91.110.167.179:6100/jx/qy.php?url=%s", ""),
    "bddj": ("http://82.156.24.206:12345/jx/bddj.php?id=%s", ""),
    "qmdj": ("http://82.156.24.206:12345/jx/qmdj.php?id=%s", ""),
    "hmjc": ("http://154.8.141.13:5560/jx/dj.php?url=%s", ""),
    "jzzy": ("http://154.8.141.13:5560/jx/ht.php?url=%s", ""),
    "madou": ("http://154.8.141.13:5200/jx/jx.php?id=%s", "m3u8"),
    "nnzy10": ("http://154.8.141.13:5200/jx/jx.php?id=%s", "m3u8"),
    "pp": ("http://ccs.js.yy.028ncf.cn/jx/ss.php?id=%s", "nnsp"),
    "xj": ("http://82.156.24.206:12345/jx/xj22.php?id=%s", ""),
    "meiju": ("http://82.156.24.206:12345/jx/jxm.php?url=%s", ""),
    "xm": ("http://152.136.196.209:12345/jx/xm.php?url=%s", ""),
    "jm3u8": ("http://82.156.24.206:12345/jx/jx.php?url=%s", "Mozi"),
    "hm3u8": ("http://82.156.24.206:12345/jx/jx.php?url=%s", "Mozi"),
    "zbjx": ("http://192.144.141.22/jx/migu.php?id=%s", "Mozilla/5.0"),
    "91gc": ("http://91.110.167.179:6100/jx/wy.php?id=%s", ""),
    "dle": ("http://91.110.167.179:856/jx/dlejx.php?id=%s", ""),
    "thzy": ("http://91.110.167.179:856/jx/thz.php?id=%s", "Mozilla/5.0"),
    "leidian": ("http://91.110.167.179:856/jx/thz.php?id=%s", "Mozilla/5.0"),
    "ffzy": ("http://91.110.167.179:6100/jx/ff.php?url=%s", "Mozilla/5.0"),
    "kkzy": ("http://91.110.167.179:6100/jx/ff.php?url=%s", "Mozilla/5.0"),
    "tkzy": ("http://91.110.167.179:6100/jx/ff.php?url=%s", "Mozilla/5.0"),
    "lzzy": ("http://91.110.167.179:6100/jx/ff.php?url=%s", "Mozilla/5.0"),
    "bfzy": ("http://49.232.251.44:894/jx/bf.php?url=%s", "Mozilla/5.0"),
    "snzy": ("http://49.232.251.44:894/jx/sn.php?url=%s", "Mozilla/5.0"),
    "jszy": ("http://91.110.167.179:6100/jx/jszy.php?url=%s", "Mozilla/5.0"),
    "jyzy": ("http://91.110.167.179:6100/jx/js.php?url=%s", ""),
    "douban": ("http://91.110.167.179:6100/jx/db.php?url=%s", ""),
    "shizi": ("http://116.211.150.40:856/newzhenxiang/jx.php?id=%s", ""),
    "juzi": ("http://116.211.150.40:856/newzhenxiang/jx.php?id=%s", ""),
    "paopao": ("http://116.211.150.40:856/duanju/djby.php?id=%s", ""),
    "nnzy9": ("http://116.211.150.40:856/duanju/djby.php?id=%s", ""),
    "xm3u8": ("http://116.211.150.40:856/duanju/djby.php?id=%s", ""),
    "newxc": ("http://116.211.150.40:856/duanju/djby.php?id=%s", ""),
}
# 51吃瓜（吃瓜分类 vod_douban_id 形如 288985_51cg）帖子页域名池：页面 data-config 里有带签名的 m3u8
C51_BASES = [
    "https://tobjui.rplshrfcp.cc",
    "https://tobmjui.rplshrfcp.cc",
    "https://tkcuuhg.aovcsiumk.cc",
    "https://51cg1.com",
]
_UA_M3U8 = "Mozilla/5.0 (Linux; Android 10) AppleWebKit/537.36 Chrome/92.0 Mobile Safari/537.36"
# ★必加①大图片四件套：item 给 style/land/ratio/type_name，分类项由壳默认（本文件列表走大图卡）
CARD_ON = True
CARD_TYPE = "rect"
CARD_LAND = 1
CARD_RATIO = 1.78
# ★分类口径：/types 返回的全部分类原样保留（电影/剧集/综艺/动漫/短剧/直播/热舞/传媒/吃瓜/福利/午夜/AI短剧/滴滴/嗒嗒）
# ★多线路：全部线路保留，按「直链优先 → 可解析内码线 → 未知内码线」排序
# ★线路名用 App 的接口名（/config → data.parser 的 player_id→player_name，运行时动态覆盖本表）
PLAYER_NAME = {
    "xm3u8": "牛牛资源", "jm3u8": "人人资源(无广)", "hm3u8": "人人资源(无广)",
    "xm": "牛牛资源", "jzzy": "牛牛资源", "hmjc": "牛牛资源", "thzy": "牛牛资源",
    "madou": "牛牛视频", "pp": "牛牛视频", "djzy": "牛牛短剧", "qyzy": "牛牛短剧",
    "bddj": "短剧", "qmdj": "短剧", "meiju": "热舞资源", "xj": "香蕉资源(有广)",
    "hema": "河马资源", "ffzy": "菲菲资源(屏蔽海外)", "bfzy": "暴风资源",
    "jszy": "极速资源(有广)", "snzy": "索尼资源(屏蔽海外)", "jyzy": "金鹰资源(有广)",
    "kkzy": "豪华资源(有广)", "tkzy": "天空资源(有广)", "lzzy": "量子资源(屏蔽海外)",
    "douban": "预告片", "juzi": "高端资源", "xiaocao": "小草资源",
    "zbjx": "牛牛直播", "shizi": "石头资源", "yunbo": "云播资源",
}


def _enc(q):
    return quote(q, safe=_SAFE)


def _key(path, query=""):
    s = path + ("?" + _enc(query) if query else "")
    return (s if len(s) >= 16 else s + "0" * (16 - len(s)))[:16].encode()


_OPENER = None


def _opener():
    """全局 opener：★ 必须禁系统代理（电视盒子常残留全局代理 → 全部请求超时）
    + 放宽 SSL 校验（Android 内置 CA 不全 → https 握手失败 → 表现为「没数据」）"""
    global _OPENER
    if _OPENER is not None:
        return _OPENER
    handlers = [_rq.ProxyHandler({})]
    try:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        try:
            ctx.set_ciphers("DEFAULT@SECLEVEL=1")
        except Exception:
            pass
        handlers.append(_rq.HTTPSHandler(context=ctx))
    except Exception:
        pass
    _OPENER = _rq.build_opener(*handlers)
    return _OPENER


def _u8(u):
    # ★ URL 中文/空格必须百分号编码（bfzy 形如 .../video/anina/HD中字/index.m3u8，urllib 遇非 ASCII 直接 UnicodeEncodeError）
    try:
        str(u).encode("ascii")
        return u
    except Exception:
        return quote(str(u), safe=":/?#[]@!$&'()*+,;=%~")


# ★图片占位修复（2026-12-18）：热舞之后 7 个分类的封面图床已死/停放/防盗链
#   （ppcg 停放、xjimg/hgai/mgsp 解析失败、hsck/91gc 超时、dle 502），直连必占位。
#   改为直接输出内置分类封面的 data URI（FongMi/影视仓 ImgUtil 原生支持 data:image），
#   不依赖本地 127.0.0.1 回环中继，也不会再等图床超时。
PIC_HOST = "https://kkksss.yuechangyuehao.com:35820"
PIC_BAD = ("nopic", "noimg", "placeholder", "default.jpg", "grey.gif", "loading.gif", "blank.gif")
IMG_HOSTS = ("hsck.com", "ppcg.com", "xjimg.com", "91gc.com", "hgai.com", "mgsp.com", "dle.com")
_FALLBACK_IMG = {
    "7": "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",
    "8": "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",
    "6": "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",
    "9": "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAoHCAkIBgoJCAkMCwoMDxoRDw4ODx8WGBMaJSEnJiQhJCMpLjsyKSw4LCMkM0Y0OD0/QkNCKDFITUhATTtBQj//2wBDAQsMDA8NDx4RER4/KiQqPz8/Pz8/Pz8/Pz8/Pz8/Pz8/Pz8/Pz8/Pz8/Pz8/Pz8/Pz8/Pz8/Pz8/Pz8/Pz8/Pz//wAARCAGQASwDASIAAhEBAxEB/8QAHAABAQACAwEBAAAAAAAAAAAAAAECAwQGBwUI/8QAQxAAAQMDAgIGBgYHBwUAAAAAAAECAwQFEQYhEjEHE0FRYXEUInOBkbEVMjM0NqEjUlNicsHRFjVCVpKV4SVjorLw/8QAGQEBAQEBAQEAAAAAAAAAAAAAAAECAwQF/8QAKhEBAAICAgEEAQEJAAAAAAAAAAECAxESITEEEyJBM3EjRFGRobHR4fD/2gAMAwEAAhEDEQA/APNQAfVcgAAAAABQUACgQoAAFAAAAAAVQFAQKxOJ6IQ2wJ6yr3AbgCkVCgAAAAAKBAUAAClEKAAAKB8wAplEBQUAUAAAABQAAAAApVQoAQAAAFAA3QJ6qr4mk5EX2aCRmACKAFAhQAABSiFAAAFAhQAAAA+aCgiABQIUAAACgAUKhQAgAAAKAAAAAoChyIvs0OOciLeNAMigAAUAAAABQAAAAAAAUAAAB80oBEAAVQFAAABAAoEKAAAKFQoAAAFAAoEN8H1VTxNJshXD8d4G8AEAFAAAAACgQoAAAAAAUAAB84FBEAAAAKBCgAAChUKAAABQBQAAAAAFAyavC5FIAOWDCJcsRO1DMyABQIUAAAAAAKABQIUAAACj5wKDKAAAAoCgAKAAAAoAAAAAUohQAABQICgDOJ3C7wU5BxDfE7ibheaEkbAAAAAAFAEKAAABQBQAAAHzgUGQABQAKBCgAAAAAKUQoAAAoEKAAAKBAUACtVWrlCAo5LXI5uUKcdjlauUOQ1UcmUIKAAABQICgAAUCAoAAFKPmgFMiFAAAAACgoAAACgCFAAAFAhQAAAKAKAABQIZNcrVyhAByGuRybGRxkVUXKLg3NkRdl2UmhmAUCFAAAFKIUAAAAPnAAgAoAAAACgAAAAKAIUAAAUohQAAKAIUAAAAABSiFAAya9W8l27ja2Rq89jQBocpMKmxTiplOS4M0kcnbnzGhvBqSbbdpl1re5SDMGHWt7lCyp2Io0rMppWVexpFkf349xdDigFMogKAAAAAoAAAoHJoqCsr5HsoaaWofGzjc2JiuVG5RM4TzQ4x6t0MUOIrncHJzc2Fi+XrO+bTnkvwryWIeVvjfG9WSNcx7VwrXJhUIe/68qLXQaflrbnb6eteipHFHK1MucvYi802yu3ceC1MjJqmSSKFsDHOVWxMVVRidyKqqpMWT3I3omNNQKDqgDnW+0XC5QVE1BSSTspm8UqsTPCn8/JO44I3AAAACgo2U1NPV1DIKWGSaZ/1Y42q5y9uyIcuWy3WH7a2Vkf8AFTvT+R9bo7/Hds/jf/6OPcrtNJT2etmhdwyRwPex2M4VGqqKebLmnHaKxCxG35qex8b1ZI1WOTmjkwqGJuq6qetqpKmrldNPIuXveuVVTSelAHdLN0fXC66adcmSJHO/1qeB6Y6xvfnsz2f85OoVFPNS1EkFTE6KaNeF7HphUUzW9bTMRPhWsAG0AUAAAABQAAAGgApgQFAAAFAFAAAoEP0JoS2fROkKGBzcSyM66Tv4nb7+SYT3HjGjLMt81PSUjm5ga7rJ/wCBu6/HZPeep9Imq22O2rQ0b/8AqNSzDeFfsmcuLz7vj2Hk9Ru8xjhqHxtd1Nh1BXRwT6pjpGUauasLaR8qcecKvEioi8sfHvPjWfQdqvb5W2vVCVDokRXolC5uM8ubk7joR6b0MffLt7OP5uNWrOLH8Z8foeZaLp0a0Vpo1q7jqNIYEcjVetEq7ry5PPi/2f0v/nJn+3Sf1PRelb8Ey+3j+Z4cMM3yV3Nv7E9PbNP6j0bYbTFQ0d0Zwt3e9YZMyO7XL6p1LXbtIXKKS4Wivay4Zy6KOF6Nm785RERe3PadBBuuCK25RMpsOyUl30zFRwx1WlevnaxEklS4SN43Y3XHZnuOtg6zXkjtX01pP/J6/wC5Sne4dG2aosVPXU+mY1qJo0kWmkuMrFRF3ROLvx3oh5vo2zOvmpaWkVvFA13WTr2IxOfx2T3n6BqJ4aSlkqJ3pHDExXPcvJqIm5489uExFZn+ctQ8hddLZpa7RTP0TNRVkSqsb318ipywuMoqLz8TtumdZJq6rqba60rDD6O5ZHLUcSKi4bjZqc8nmmqtVV+oKyZHzPbQdZxQ0/JGomyKvev9Tv8A0Q2taex1Nxkbh1XJwsVf1G9vxVfgay0iMfK0d/rJDj3bS1Hb+J0WiErYk/xU90lVf9Koi/DJ1R140tDMrX6Nc2RjsOa+4y5RU7FRUPQukqpuyWmGhstLWSy1D8yyU0T3cDU7MtTbK49yKeXW/SN+r7hHTrbKuDrHetLUQuYxqdqqqoXFPKu7z/Wf8ku5t6WY2MRrLFwtamERKrCIn+g6vrHVNLqXqZG2htLVRrhZ+u4lc39VUwh2PU3Rp6La46iyPknnhZ+midzl73N8fD+fPzVUVFVFRUVNlRTeKuKflRJ2gBT0ogKAAAAAAACgo0AFMCAoAAFAhQAAByKFaVK2Fa9srqXjTrUhVEfw9uM7ZA7np690Oj9NvqIVjqr1cEy1jVy2BifV4lTt7cc+WcHS62rqK+slqqyV008ruJ73LuqnZePQX7PUHxh/qOPQX7PUHxh/qca6iZnU7lXUz03oX++Xb2cfzcde4tBfs9QfGH+p3jozXT61Nw+gW3FruBnW+mcGMZXGOH3mc1t45jRHlzelb8Ey+3j+Z4ee/a/W2Jph/wBMpVLSdazKUvDx5zt9bbB5bx6C/Z6g+MP9THprap4WXVY2PkkbHG1XveqNa1qZVVXkiHZr9oe72S2w10rEmicxFm6vdYV7neHjy/n9OyXfQ9lubK6npLzNNGi8HXticjV70RHJudqd0p2BzVa6juCtVMKixR4X/wAzpfJk3HGvSah40U+tqWps9XdXT2KmnpqZ6ZdHLhMO7eFEVcJ4ZPudH+mmXStdc7lwstdGvE90i4a9yb4yvYnNfh2nabxWvKR33oz0+tosPpdQzhq63D3IqbtZ/hT+fv8AA+Z0sS3l1A2GmpnNtLcOnma5F4nZ2RU5oibea+R22w6io7/LWpb+J0NK9rOtVMI9VReSd2x03pmVfQrUmVwskmU9zT59JtOb5eWvp5jb6Oa4XCno6duZZ5EY1PFV5n6Kp46Ox2aCB0jIaWmY2NHPXCdiJnxVfmed9F9kjpKabUlyVsUTGq2B0myIn+J/8k95wuku7zXalttTRSq6zTcXBhFRVla5UXiTyxjzU7Zf2uSKR4hI6bNaQ60oK6puC1tSlC56q1aOdyMib2IrdsbduMZN/RbWXe6X6olrblWT01PDuySdzmq5y4TKKvcjjvelq9t10lQ1M7myK+BGzKqoqKqJh2fh+ZxdF2emtdDVy0iJ1VZUvliX/tZwxPLG6eZynJ8JrMdrpztT3X6F07WV6cKyRMxGjuSvXZv5qfn+51890uM1bVcHXTO4ncDEamfJD0XpfvGXUtmidy/TzY96NT5r8DzA9Hpqcacp+0kAB6mQApRAUAACgQoAGgFBgAAAAAAApRCgAAAAPTOhj75dvZx/Nx5oel9DH3y6+zj+bjj6j8crHl2TpV/BMvt4/meIHt/Sr+Cpfbx/M8QMel/Gs+QFB6mUPq3K/V1fRw0SubBQwNRI6WFFaxPFe1V7crk+WCTET5HrHQ1/d1z9qz5KcjpTSiWSy/STpUpEklWRIky5yIjVwnnyz2ZOP0Nf3dc/as+SmPTL90tX8cnyaeD95/7+DX06XqTVdXe42UkbG0lthwkVLHyRE5ZXt+R9vo/WlvVsuGl7i7DZv09M7tY9NlVPHkuO7J0M59ifXR3yjfamufWtlRYmtTmvd5Y5+GT12xxw1HSOxWrR92TVv0JVLLFTfaTvY5UZJEi80788vDPgewXW4Utks81ZPhkFOz1WptnsRqefI5kSvWJjpWo2RWpxIi5RF7Uyed9J1o1Dc5In0cXpFuhTKQwrl/F2uVvb3JjJ4efvXiLdNeHmN0uE90udRXVTuKad6uXuTuRPBE2OIZSMfHI5kjHMe1cK1yYVCH04jUdMIUAoAoAhQUCFAAAAqtABURV5Jk5ogNiRPXsx5lSFc7qhRqKbuo/e/IdR+9+QGkG1YV7FQiwv7sgawVWqnNFTzBQAAA9M6Gfvl19nH83Hmh3Do+1NQ6bnrpK9k70naxGJC1FXZVzzVO845om2OYhYd/6VfwVL7eP5niB3zWuvIdQWz6PoqJ8UKvR7pJnJxLjsRE2T4nQzPp6TSmpJAUHoQAAHrHQ3/d1z9qz5KYdMv3S1fxyfJp8LQGrbfpujrY66Ooe6Z7XMSFqLyReeVQmptX2/UtZTpXUdRFRUvE5jYnN45XLjZVXZqbdiKePhb3+Wuv8ATX06tabVXXitbS26ndNKvPHJqd6ryRD1O2UVh6PaH0i51LZrpKzfgTieqfqsb2J4rjP5HR5NaVdPRLRWGkgtNKvPqfWkd5vXdV8eZ1qaWSeV0s8j5JHLlz3uVVVfFVO1qWydW6hPDvEvSbdHX5lUyJjaBvq+ifrN71d+t+Xgeo2O+2+/USVFvmR6J9eNdnsXuVP/AJD85nIoa2qt9S2ooaiSCZvJ8bsL/wAoYyemraPj0sS/RFys1sujcXChgqFxjiexOJPJeaHleurRpSzPfT0S1SXHGUhjkRzGZ5cSuyvuRcnNsvSlURNbHeqRJ0TZZoPVd72rsvuwef11VLXV89XOqrJPIr3Kveq5MYcOStvlPRMuOCg9rKFAAAAqgKAAAArYmpzTK+Jn5AHJFBMlAAZGQKCAKpg6Ni9mPIzBRodC5E23NZyyOajuaDY4pTN8atyqboazSKAAAAAAFAAAoAACghQKCAKoIUoAACggAoAAAADMEKcQAAFBABQAUUEAFAAFNT40Xduy9xsAHFBvexHb8l7zQuy4NbFBAUUEKAAAFBABQAAKQFFGSFAFIAKCACghQBSADMEBxFBABkDEpRQQAUEAFAAFM4YZZ5WxQRvlkd9VjGq5V8kQ1naNCyU9vuU96rtqegiVUxzfI71WtTxVOL4EtbUbHxobTXz0VTVx07uopVxM5yo3gXxRVyfOkYjkynP5no1uqYq/RmqKqapnkWeVj5XuhRFRVVNkTiXKe9Dp9W+zLaoY6OOq9OY5esmkwjZEX93K4wZreZmdj48NNPOyR8MMkjIky9zGKqNTxxyOTU2qupLdTV1RBwU1T9i9XNXj92cna7NXwaf0XWyvlkhrLu7q4liajnMjblFfjKY3VyJvz8jfqdtEugtMJLPUJEiP4VbC1XO5c04tvio9yeWtfaugHJnoaunSnWankalS1HwrjaRF7u85F2ltEleyS1U9TFS4TjileiuynPDt+fih3GgdRyaIopriyow2tbFbI3zNVWrxIrnIqNTLc5Rc55YTBq15iInSOgOjkZKsT2ObIi4Viphc92CzwTU074aiN8UrFw5j2qitXxRT1O80znXe6XJa2tZJT3OnhjiZPiPDkjzlMeK9x8yrnhh6ZZqmvmjZTQP9d0z0RETqsImF57ryQxGbf19Lp0Wrt9XRRU8tVCsbKmPrIlVUXib37GNHSVNfVMpqOF80788LGJlVwmVPSpoW1kFho5JaKKSSjhi9Ile7rkdxpnqXIuM4XOd0XZN8mbbbXV09BZHXSvio6eeog9JarUdNInE7K+vxYRMJy+GdnvddmnljmuY9WvRWuauFRUwqKQzqFV1RI50jpFVy5e/m7fmviazuigAooIAKCAClIAKCFAAAoyBCnECkAFBABQQAUEAGQIAKcqGrbHT9VJSxTNRyuTrHSJhV8EcidnccQAd+09URO6PdRPSjga1ro8sRX4dunPLs/BUOsR3lkdtqKJlpoOCdUVZFbIr2qnJWqr9sFoL7JRaduFqZA1za1zVdIqrlqJ3IfIMVr3O1c1a2N7WpLQU8itajeJ75c4RMfrna9UzxR6C0y51FA9rmyYY5z8N5csOz8VU6OfUvN8luFitluWBrI6BHIj0XKvVe3wLNdzA01d3ir6WjpJrdR0sVNsktMx3Wq3mqKrnLnK77nebxfqSl0fp90trjfT1EUnVRNdvC5jmcLkcqZVcZzyzk8vPt1GoFqbZaqKeiikjtrHpGjnLh6uVFy5ExttyT/gWpE6HpEdRBXaTul5qaZWuqJ1uENO6TDuGNGNaqqnZlv59p0dLvT1Gq59Q3Wkj6qSJ00NK/10ldhY2t5csoqqv7vkcW36uuNHX1NVMynrPSYUgfFUR5jRicmo1MIiJ3cjTcr+lzrIJ6m2UTGU8fBFBTsWOPGVXdEXKplV2RU5mK45rMj0aK42iKy2C6VbKd1RMlNTRdbEjGxKx+ZHtyiYRMrum2yHISpjprrb6xXcdGlTWVkskaK/gjcjmsdhMrh2+Fxg8pnvEtZWpVXCNtU5jUbFE5eGKNE5NRqY2TuRU8cnJt2p7jRaiZeHSddOicLmO2a5mMcOE2RO5E5YQzOGTb40iosjlTkqqpDZVTekVc06RtjSV7n8DEw1uVzhPA1HqRQQFFBCgUEAFBABQABQQBWRTEHJGQIAKCAClIAKCACggKKCADIGIyBkF3RUMclyFaF2VUIZS7Oz3mBpFKQAUEAVQQpRQQAUEAFBCgCkAFBABQQAZDJCnJFBABQQoVQQAUEGSigmRkCgmRkCghQKCADCXkims2yfUU0lgUEBRQAAKQAUEBRSmIyBkCACgmRkDIEAFBABlkZIDkKCDIFKY5GQMgYlAoICiggAoIAMgYgDIEAB31V8jSbXfVXyNBYGQICiggAoIAKACiggAoIAKUxAGQJkZAoIAMgQHIUEAFGSAC5BAUZAxLkCgmRkClMcjIGQIAKCAA5cNU0myRfUNRYFBMgouQTJcgUEyAKCACghSiggAoIAKCACggAyBAchQQAUEAFBAUUEAGQyQBVBAEUEGQqlMclAwkXkhgV65cpiVFBAUUAAUEAFBABQQAZDJABQQFFBABlkGJQAIDkrIGJQiggCrkZICopTEoFBABcjJAFXIJkZAocuG5Jk1vdlcdwEBAaRSkGQKCACggCqCAClMShFBAFUZIAKUxyMlGQyY5AFBAchlkGIAyBABQQZAuRkgyBkDHIKMgQAUEyMgHLhMmoOdlSFFKYlAoICiggAoIMgUpjkZAyBBkCgmRkCggAoAAoIAP/9k=",
    "12": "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",
    "13": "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",
    "14": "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",
    "0": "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",
}


def _img_fallback(tid):
    b64 = _FALLBACK_IMG.get(str(tid or "")) or _FALLBACK_IMG.get("0") or ""
    if not b64:
        return b""
    try:
        return base64.b64decode(b64)
    except Exception:
        return b""


def _img_data_uri(tid):
    # ★直接返回 data URI（壳 Glide/ImgUtil 原生支持 data: 图片），不依赖 127.0.0.1 回环中继
    b64 = _FALLBACK_IMG.get(str(tid or "")) or _FALLBACK_IMG.get("0") or ""
    return ("data:image/jpeg;base64," + b64) if b64 else ""


def _pic_fix(u, tid=""):
    u = str(u or "").strip()
    if not u:
        return ""
    low = u.lower()
    if low.startswith("data:image"):
        return ""
    for b in PIC_BAD:
        if b in low:
            return ""
    if u.startswith("//"):
        u = "https:" + u
    elif u.startswith("/"):
        u = PIC_HOST + u
    host = (urlsplit(u).hostname or "").lower()
    if any(host == h or host.endswith("." + h) for h in IMG_HOSTS):
        # 这些图床域名已死/停放/防盗链（热舞之后的 7 个分类全部命中），直连必占位 → 内置分类封面
        d = _img_data_uri(tid)
        if d:
            return d
    return _u8(u)

def _http(url, headers=None, retries=1, timeout=None):
    """三级降级取字节：requests(无代理) → urllib opener(禁代理/宽 SSL)"""
    url = _u8(url)
    h = dict(headers or {"User-Agent": UA})
    h.setdefault("Accept-Encoding", "identity")
    last = None
    for i in range(retries + 1):
        if _rqs is not None:
            try:
                r = _rqs.get(url, headers=h, timeout=timeout or TIMEOUT,
                             verify=False, proxies={"http": None, "https": None})
                if r.status_code < 400 and r.content:
                    return r.content
            except Exception as e:
                last = e
        try:
            req = _rq.Request(url, headers=h)
            with _opener().open(req, timeout=timeout or TIMEOUT) as r:
                b = r.read()
                if b:
                    return b
        except Exception as e:
            last = e
        if i < retries:
            time.sleep(0.4)
    raise last if last else ValueError("empty response: %s" % url)


_GOOD = [None]     # 命中过的域名，下次直接用（省掉无谓的 4 域名轮询）


def api(path, query="", timeout=None, budget=None):
    """请求并解密，返回 dict；失败自动切备用域名。
    ★ 有总预算上限（默认 9s）：域名全挂时也不会拖到壳超时，保证壳能拿到
      「空列表」而不是「一直转圈 → 没数据」。"""
    global BASES
    budget = _BUDGET if budget is None else budget
    t0 = time.time()
    last = None
    order = list(BASES)
    if _GOOD[0] in order:
        order.remove(_GOOD[0])
        order.insert(0, _GOOD[0])
    for round_ in range(2):
        for base in order:
            left = budget - (time.time() - t0)
            if left <= 1.0:
                break
            try:
                url = base + path + ("?" + _enc(query) if query else "")
                raw = _http(url, retries=0,
                            timeout=min(timeout or TIMEOUT, max(2.0, left))).strip()
                if not raw or raw[:1] == b"<":
                    raise ValueError("non-api body")
                body = decrypt_ecb(base64.b64decode(raw), _key(path, query))
                data = json.loads(body.decode("utf-8", "replace"))
                if data.get("status") not in (0, None):
                    raise ValueError("api status=%r %r"
                                     % (data.get("status"), data.get("msg")))
                _GOOD[0] = base
                if base != BASES[0]:
                    BASES.remove(base)
                    BASES.insert(0, base)   # 把能用的挪到最前
                return data
            except Exception as e:
                last = e
                continue
        if round_ == 0 and (budget - (time.time() - t0)) > 3.0 and refresh_bases():
            order = list(BASES)
            continue   # 换了新域名池再试一轮
    raise last if last else ValueError("no base available")


def refresh_bases():
    """从配置源拉最新域名池；★ 合并而非替换（旧域名仍可作为兜底）"""
    global BASES
    for u in CFG_URLS:
        try:
            raw = _http(u, {"User-Agent": UA}, retries=0, timeout=4).strip()
            txt = decrypt_ecb(base64.b64decode(raw), CFG_KEY).decode("utf-8", "replace")
            doms = [x.strip().rstrip("/") for x in txt.splitlines() if x.strip().startswith("http")]
            if doms:
                BASES = doms + [b for b in BASES if b not in doms]
                return True
        except Exception:
            continue
    return False


def _join(*parts):
    return "$$$".join([p for p in parts if p])


try:
    sys.path.append("..")
    from base.spider import Spider
except Exception:
    class Spider(object):
        def getProxyUrl(self):
            return ""

        def localProxy(self, param=None, *args, **kwargs):
            return [404, "text/plain", b""]


class Spider(Spider):

    def __init__(self, *a, **kw):
        try:
            super(Spider, self).__init__()
        except Exception:
            pass
        self.extend = {}
        # ★ 硬契约：header 必须是 dict（部分壳初始化时会读它，取不到就整体不加载）
        self.header = {
            "User-Agent": UA,
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "zh-CN,zh;q=0.9",
        }
        self._home = None
        self._cls = None
        self._pn = None

    def init(self, extend="", *args, **kwargs):
        # ★OK影视/影视仓硬契约：init 必须返回 self（返回 None 时壳把 spider 置空 → 整体「加载不出来」）
        try:
            if isinstance(extend, dict):
                self.extend = dict(extend)
            elif extend and str(extend).strip().startswith("{"):
                self.extend = json.loads(extend)
        except Exception:
            self.extend = {}
        return self

    # ---------------- 基础 ----------------
    def _types(self):
        if self._cls is None:
            raw = api("/types").get("data") or []
            self._cls = [t for t in raw if str(t.get("type_id") or "").strip()]
        return self._cls

    def _pnames(self):
        # ★线路名取 App 的接口名：/config → data.parser 的 player_id → player_name（动态覆盖内置表）
        if self._pn is not None:
            return self._pn
        d = dict(PLAYER_NAME)
        try:
            c = api("/config").get("data") or {}
            for p in (c.get("parser") or []):
                pid = str(p.get("player_id") or "").strip()
                nm = str(p.get("player_name") or "").strip()
                if pid and nm:
                    d[pid] = nm
        except Exception:
            pass
        self._pn = d
        return d

    # ---------------- 首页 ----------------
    def homeContent(self, filter=None, *args, **kwargs):
        """★ 签名必须带默认值：OK影视 / 影视仓 会以 homeContent() 无参调用，
        原来 (self, filter) 直接 TypeError → 用户看到的就是「没数据」。
        ★ 返回体必须带 list：部分壳不兜底 homeVideoContent，只认 homeContent 里的 list。"""
        # ★必加②(方法级)filters key=type_id，categoryContent 消费 extend
        res = {"class": [], "filters": {}, "list": []}
        try:
            data = self._types()
        except Exception:
            data = []
        classes = []
        filters = {}
        for t in data:
            tid = str(t.get("type_id"))
            name = t.get("type_name") or tid
            classes.append({"type_id": tid, "type_name": name})
            ext = t.get("type_extend") or {}
            fl = []
            # ★ 只做实测真正生效的三组（2026-10-28 逐参数验证）：
            #   class / area / year 换值后结果重合度为 0；
            #   lang / order / state 站点一律忽略（换值结果完全相同）→ 不做假筛选。
            for k, label in (("class", "类型"), ("area", "地区"), ("year", "年份")):
                vals = ext.get(k) or ""
                if not vals:
                    continue
                items = [{"n": "全部", "v": ""}]
                for v in str(vals).split(","):
                    v = v.strip()
                    if v:
                        items.append({"n": v, "v": v})
                if len(items) > 1:
                    fl.append({"key": k, "name": label, "value": items})
            if fl:
                filters[tid] = fl
        res["class"] = classes
        res["filters"] = filters
        try:
            res["list"] = self._home_list()
        except Exception:
            res["list"] = []
        return res

    def _home_list(self):
        if self._home is None:
            videos = []
            try:
                data = api("/main").get("data") or []
            except Exception:
                data = []
            for sec in data:
                for v in (sec.get("list") or []):
                    videos.append(self._vod(v, sec.get("type_id")))
            if not videos:
                # /main 空时用首个分类兜底，保证首页永远有内容
                try:
                    r = api("/list", "type_id=%s&page=1" % (self._types()[0].get("type_id")
                                                            if self._types() else 1))
                    ftid = self._types()[0].get("type_id") if self._types() else ""
                    videos = [self._vod(v, ftid) for v in (r.get("data") or [])]
                except Exception:
                    videos = []
            self._home = videos
        return self._home

    def homeVideoContent(self, *args, **kwargs):
        try:
            return {"list": self._home_list()}
        except Exception:
            return {"list": []}

    # ---------------- 分类 ----------------
    def categoryContent(self, tid="", pg=1, filter=None, extend=None, *args, **kwargs):
        """★ 签名必须带默认值（硬契约）：原来 (tid, pg, filter, extend) 四个全必填，
        壳少传一个就 TypeError → 分类页永远空白。"""
        try:
            p = max(1, int(pg or 1))
        except Exception:
            p = 1
        ext = {}
        if isinstance(extend, dict):
            ext = dict(extend)
        elif isinstance(extend, (str, bytes)) and extend:
            try:
                e = json.loads(extend)
                if isinstance(e, dict):
                    ext = e
            except Exception:
                ext = {}
        if not ext and isinstance(filter, dict):
            ext = dict(filter)    # 少数壳把筛选值塞在 filter 里
        if isinstance(ext.get("filter"), dict):
            ext = dict(ext.get("filter") or {})
        # ★必检①(方法级)翻页四件齐全 + pagecount 真解析（满页+1 / 半页当前 / 越界回退）
        q = "type_id=%s&page=%d" % (tid, p)
        # 只传实测生效的三个筛选维度（lang / order / state 站点忽略，传了也没用）
        for k in ("class", "area", "year"):
            v = ext.get(k)
            if v:
                q += "&%s=%s" % (k, _enc(str(v)))
        try:
            r = api("/list", q)
        except Exception:
            return {"list": [], "page": p, "pagecount": p, "limit": 12, "total": 0}
        vlist = [self._vod(v, tid) for v in (r.get("data") or [])]
        n = len(vlist)
        if n >= 12:
            pc = p + 1                    # 满页 → 还有下一页
        elif n == 0 and p > 1:
            pc = p - 1                    # 越界 → 回退，避免壳无限翻页
        else:
            pc = p                        # 半页 → 已到末页
        return {"list": vlist, "page": p, "pagecount": pc,
                "limit": 12, "total": pc * 12}

    # ---------------- 搜索 ----------------
    def searchContent(self, key="", quick=False, pg="1", *args, **kwargs):
        """★ quick 必须带默认值（原来缺 → searchContent('xx') 直接 TypeError）"""
        # ★必加③(方法级)搜索关键词 _enc() 编码
        kw = str(key or "").strip()
        if not kw:
            return {"list": [], "page": 1, "pagecount": 1, "limit": 12, "total": 0}
        if " " in kw:
            kw = kw.split()[0]        # 多词取首词（该接口不做分词）
        try:
            p = max(1, int(pg or 1))
        except Exception:
            p = 1
        try:
            r = api("/list", "wd=%s&page=%d" % (_enc(kw), p))
        except Exception:
            return {"list": [], "page": p, "pagecount": p, "limit": 12, "total": 0}
        vlist = [self._vod(v, v.get("type_id") or "") for v in (r.get("data") or [])]
        n = len(vlist)
        pc = p + 1 if n >= 12 else (p - 1 if (n == 0 and p > 1) else p)
        return {"list": vlist, "page": p, "pagecount": max(1, pc),
                "limit": 12, "total": max(1, pc) * 12}

    # ---------------- 详情 ----------------
    def detailContent(self, ids=None, *args, **kwargs):
        if not ids:
            return {"list": []}
        if not isinstance(ids, (list, tuple)):
            ids = [ids]
        vid = str(ids[0]).strip()
        if "$" in vid:
            vid = vid.split("$")[-1].strip()
        try:
            d = api("/detail", "vod_id=%s" % vid).get("data") or {}
        except Exception:
            d = {}
        if not isinstance(d, dict):
            d = {}
        # ★必检②(方法级)直链线路排前、内码线路排后保留不剔除
        play_from, play_url = [], []
        direct_lines, code_lines = [], []
        pnm = self._pnames()
        for src in (d.get("sources") or []):
            pid = src.get("player_id") or "src"
            eps = src.get("episodes") or []
            if not eps:
                continue
            names, urls = [], []
            direct = 0
            for i, ep in enumerate(eps):
                u = (ep.get("url") or "").strip()
                if not u:
                    continue
                nm = ep.get("name") or ("第%02d集" % (i + 1))
                names.append(nm)
                if "://" in u:
                    urls.append(u)
                    direct += 1
                else:
                    # 内码源（源2 加密线路），标记为不可直出
                    urls.append("nncode://" + pid + "/" + u)
            if not names:
                continue
            # ★线路名用 App 接口名（player_id → player_name）；未知且无解析器的内码线才标 (需解析)
            label = str(pnm.get(pid) or pid)
            if not direct and pid not in PARSERS and not label.endswith("(需解析)"):
                label += "(需解析)"
            line = (label, "#".join("%s$%s" % (n, u) for n, u in zip(names, urls)), pid)
            if direct:
                direct_lines.append(line)
            elif pid in PARSERS:
                code_lines.append(line)
            else:
                code_lines.append(line)
        # 可直出的线路排前面，TVBox 默认用第一条；内码线排后（全部保留，playerContent 逐个解析）
        all_lines = direct_lines + code_lines
        # 同名线路加序号避免壳里重名
        seen = {}
        for label, pu, _pid in all_lines:
            k = label
            if k in seen:
                seen[k] += 1
                label = "%s%d" % (k, seen[k])
            else:
                seen[k] = 1
            play_from.append(label)
            play_url.append(pu)
        if not play_from:
            return {"list": []}      # 无任何有效线路 → 直接不返回，避免点开黑屏
        vod = {
            "vod_id": str(d.get("vod_id", vid)),
            "vod_name": d.get("vod_name") or "",
            "vod_pic": _pic_fix(d.get("vod_pic"), d.get("type_id") or ""),
            "vod_year": str(d.get("vod_year") or ""),
            "vod_area": d.get("vod_area") or "",
            "vod_remarks": d.get("vod_remarks") or "",
            "vod_actor": d.get("vod_actor") or "",
            "vod_director": d.get("vod_director") or "",
            "vod_content": re.sub(r"<[^>]+>", "", d.get("vod_content") or ""),
            "type_name": d.get("vod_class") or "",
            "vod_play_from": _join(*play_from),
            "vod_play_url": _join(*play_url),
        }
        return {"list": [vod]}

    # ---------------- 播放 ----------------
    def playerContent(self, flag="", id="", vipFlags=None, *args, **kwargs):
        """★ vipFlags 必须带默认值（原来缺 → 部分壳只传 2 个参数就 TypeError）
        ★ 只回 parse/url/header，禁自创 playUrl/format/jx 字段（多塞字段会让壳走错播放通道）"""
        # ★必检③(方法级)只回 parse/url/header，禁 format/jx/playUrl
        u = (id or "").strip()
        if "$" in u:
            u = u.split("$")[-1].strip()      # 壳可能把「名称$地址」整条传进来
        if u.startswith("nncode://"):
            body = u[len("nncode://"):]
            pid, _, code = body.partition("/")
            real = self._parse_code(pid, code)
            return {"parse": 0, "url": _u8(real) if real else "",
                    "header": {"User-Agent": _UA_M3U8}}
        u2 = _u8(u)
        return {"parse": 0, "url": u2,
                "header": {"User-Agent": _UA_M3U8}}

    def _probe(self, u, tmo=2.5):
        # ★必查②/③ 单线探活（硬超时 2.5s），只判活不剔除
        u = _u8(u)
        if not u:
            return False
        try:
            req = _rq.Request(u, headers={"User-Agent": _UA_M3U8, "Range": "bytes=0-1023"})
            with _opener().open(req, timeout=tmo) as r:
                b = r.read(1024) or b""
                code = getattr(r, "status", 200)
                if code not in (200, 206):
                    return False
                return b[:7] == b"#EXTM3U" or b[:3] == b"\xff\xd8\xff" or len(b) > 200
        except Exception:
            return False

    def _lmap(self, urls):
        # ★必查② 并发探活，死线排后不剔除
        if not urls:
            return []
        try:
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=min(4, len(urls))) as ex:
                return list(ex.map(self._probe, urls))
        except Exception:
            return [self._probe(x) for x in urls]

    def _jx(self, url, ua="", method="GET", hdrs=None, data=None, timeout=6):
        h = {"User-Agent": ua or "Mozilla/5.0"}
        if hdrs:
            for k, v in hdrs.items():
                if k and v:
                    h[k] = v
        if method.upper() == "POST":
            h.setdefault("Content-Type", "application/json")
            body = data if isinstance(data, (str, bytes)) else json.dumps(data or {})
            if isinstance(body, str):
                body = body.encode("utf-8")
            if _rqs is not None:
                r = _rqs.post(url, headers=h, data=body, timeout=timeout, verify=False,
                              proxies={"http": None, "https": None})
                return r.text
            req = _rq.Request(url, data=body, headers=h)
            with _opener().open(req, timeout=timeout) as r:
                return r.read().decode("utf-8", "replace")
        return _http(url, h, retries=0, timeout=timeout).decode("utf-8", "replace")

    def _dec_resp(self, text, url):
        t = (text or "").strip()
        if not t:
            return ""
        if t[:1] in "{<[":
            return t
        s = re.sub(r"\s+", "", t)
        try:
            p = urlsplit(url)
            raw = base64.b64decode(s + "=" * (-len(s) % 4))
            for q in (p.query, unquote(p.query)):
                out = decrypt_ecb(raw, _key(p.path, q))
                d = out.decode("utf-8", "replace").strip()
                if d and (d[:1] in "{<[" or "http" in d):
                    return d
        except Exception:
            pass
        return t

    def _pick_url(self, obj):
        if isinstance(obj, str):
            s = obj.strip()
            return s if s.startswith("http") and len(s) > 12 else ""
        if isinstance(obj, list):
            for x in obj:
                u = self._pick_url(x)
                if u:
                    return u
            return ""
        if not isinstance(obj, dict):
            return ""
        for k in ("main", "url", "play_url", "playUrl", "video_url", "videoUrl", "m3u8", "hd", "sd"):
            v = obj.get(k)
            if isinstance(v, str) and v.startswith("http"):
                return v
        for k in ("streams", "data", "result", "play", "video"):
            if k in obj:
                u = self._pick_url(obj.get(k))
                if u:
                    return u
        for v in obj.values():
            u = self._pick_url(v)
            if u:
                return u
        return ""

    def _resolve_51cg(self, code):
        """吃瓜(51cg)专用：直连帖子页取 data-config.video.url（带签名 m3u8）。
        源站给的两条线路 nnzy10/madou 的解析接口已失效（超时/空），这里绕开解析器。"""
        m = re.match(r"^(\d+)_51cg$", str(code or "").strip(), re.I)
        if not m:
            return ""
        pid = m.group(1)
        for base in C51_BASES:
            try:
                req = _rq.Request(base + "/archives/" + pid + "/", headers={
                    "User-Agent": _UA_M3U8,
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                    "Cache-Control": "no-cache",
                })
                with _opener().open(req, timeout=8) as r:
                    html = r.read().decode("utf-8", "ignore")
            except Exception:
                continue
            mm = re.search(r'"video"\s*:\s*\{[^{}]*?"url"\s*:\s*"((?:[^"\\]|\\.)*)"', html)
            u = ""
            if mm:
                try:
                    u = json.loads('"' + mm.group(1) + '"')
                except Exception:
                    u = mm.group(1).replace("\\/", "/")
            if not u:
                mm = re.search(r'https?:\\?/\\?/[^"\'\s<>]+\.m3u8[^"\'\s<>]*', html)
                if mm:
                    u = mm.group(0).replace("\\/", "/")
            if u.startswith("http"):
                return u
        return ""

    def _parse_code(self, pid, code):
        item = PARSERS.get(pid)
        if not item:
            if "_51cg" in str(code or "").lower():
                return self._resolve_51cg(code)
            return ""
        code = str(code or "").strip()
        if "_51cg" in code.lower():
            real = self._resolve_51cg(code)
            if real:
                return real
        if pid == "juzi" and code.count("@") == 1:
            a, b = code.split("@", 1)
            code = a + "@0@" + b
        tpl, ua = item
        url = tpl % quote(code, safe="")
        try:
            txt = self._dec_resp(self._jx(url, ua), url)
        except Exception:
            return ""
        for _ in range(3):
            try:
                j = json.loads(txt)
            except Exception:
                j = None
            if isinstance(j, dict):
                t = str(j.get("type") or "").lower()
                follow = str(j.get("url") or "").strip()
                if (t == "url" or str(j.get("get") or "") in ("0", "1")) and follow.startswith("http"):
                    hdrs = {}
                    for line in str(j.get("headers") or "").splitlines():
                        if ":" in line:
                            k, v = line.split(":", 1)
                            if k.strip():
                                hdrs[k.strip()] = v.strip()
                    meth = "GET" if str(j.get("get") or "0") == "1" else "POST"
                    try:
                        nxt = self._jx(follow, hdrs.get("User-Agent") or "Mozilla/5.0", meth, hdrs, j.get("body") or "{}")
                        txt = self._dec_resp(nxt, follow)
                        continue
                    except Exception:
                        break
                u = self._pick_url(j)
                if u:
                    return u.replace("\\/", "/")
            m = re.search(r'https?://[^\s"<>\\]+?\.(?:m3u8|mp4)[^\s"<>\\]*', txt)
            if m:
                return m.group(0).replace("\\/", "/")
            m = re.search(r'"url"\s*:\s*"([^"]+)"', txt)
            if m and m.group(1).startswith("http"):
                return m.group(1).replace("\\/", "/")
            break
        return ""

    # ---------------- 壳对接必需方法（OK影视/影视仓会反射探测，缺了会判「加载失败」） ----------------
    def getName(self, *args, **kwargs):
        return "牛牛视频"

    def getDependence(self, *args, **kwargs):
        return []

    def manualVideoCheck(self, *args, **kwargs):
        return False

    def isVideoFormat(self, url, *args, **kwargs):
        u = str(url or "").lower()
        return bool(u) and (u.endswith((".m3u8", ".mp4", ".flv", ".mkv", ".ts")) or "m3u8" in u)

    def action(self, action="", *args, **kwargs):
        return {}

    def destroy(self, *args, **kwargs):
        return None

    def localProxy(self, param=None, *args, **kwargs):
        # 播放/图片走本地代理时的兜底：直接取字节回给壳；不支持则 404 不报错
        p = param if isinstance(param, dict) else {}
        u = p.get("url") or p.get("key") or p.get("u") or ""
        if not u:
            return [404, "text/plain", b""]
        try:
            b = _http(u, {"User-Agent": _UA_M3U8}, retries=0, timeout=8)
            ct = "application/vnd.apple.mpegurl" if b[:7] == b"#EXTM3U" else "application/octet-stream"
            return [200, ct, b]
        except Exception:
            return [404, "text/plain", b""]

    # ---------------- 工具 ----------------
    @staticmethod
    def _vod(v, tid=""):
        d = {
            "vod_id": str(v.get("vod_id") or ""),
            "vod_name": v.get("vod_name") or "",
            "vod_pic": _pic_fix(v.get("vod_pic"), tid or v.get("type_id") or ""),
            "vod_remarks": v.get("vod_remarks") or "",
            "vod_year": str(v.get("vod_year") or ""),
            "vod_area": v.get("vod_area") or "",
        }
        if CARD_ON:
            # ★必加①(方法级)大图片四件套（秀网阁同款）：style/land/ratio/type_name
            d["style"] = {"type": CARD_TYPE, "ratio": CARD_RATIO}
            d["land"] = CARD_LAND
            d["ratio"] = CARD_RATIO
            d["type_name"] = v.get("vod_class") or v.get("type_name") or ""
        return d
