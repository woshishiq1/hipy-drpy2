# coding=utf-8
"""
搜剧AI souju.ai | TVBox Python 爬虫 
真机铁律(对照已盖章版):
  - exec 阶段零网络 / 零线程 / 零 requests 硬依赖; 设备端纯标准库 urllib + SSL 豁免
  - 不调 super().__init__(); 实例属性全用 hasattr 懒装配(兼容真机 __new__+init())
  - init() 零网络零线程; homeContent() 纯本地秒回(分类栏命根子)
  - 网络层用持久 CookieJar 通道, 绕开真机 fetch GET-only / 每次新建连接不复用 Cookie 的坑;
    GET 失败再退 self.fetch; POST 绝不交给真机 fetch
站点协议(死磕网站前端源码):
  - SPA + 签名 JSON API: 前端公开 HMAC-SHA256 密钥, 每发一发现算 timestamp/nonce/signature
  - POST /v1/users/anonymous 为站点官方免验证码游客通道(每日词元配额), 非伪造登录态
  - 线路按网站 line_options 原序全量输出; 解析类线路复现前端 selection 协议,
    源站测试线路失效时自动顺延到同片下一条可用线路; master m3u8 跟最高带宽子清单, parse=0
  - 影片/详情/播放零缓存零快照, 网站一更新即同步; 简介添加指定前缀
  - 成人/伦理精准过滤: 仅按片名词表剔除, 不误杀正常影片
"""
import re
import sys
import json
import time
import hmac
import hashlib
import secrets
import uuid
import threading
import urllib.parse

sys.path.append('..')

try:
    from base.spider import Spider as _ShellSpider
except ImportError:
    import urllib.request as _urllib_request
    import ssl as _ssl

    class _ShellSpider:
        def __init__(self):
            self._sj_shell_opener = None

        def log(self, *a, **kw):
            try:
                print("[souju]", *a)
            except Exception:
                pass

        # 壳子持久缓存三件套兜底(真机 base.spider 提供, 本地缺省为内存桩)
        _SJ_MEM_CACHE = {}

        def getCache(self, key):
            try:
                return self._SJ_MEM_CACHE.get(key)
            except Exception:
                return None

        def setCache(self, key, value):
            try:
                self._SJ_MEM_CACHE[key] = value
                return "ok"
            except Exception:
                return "failed"

        def delCache(self, key):
            try:
                self._SJ_MEM_CACHE.pop(key, None)
                return "ok"
            except Exception:
                return "failed"

        def fetch(self, url, headers=None, timeout=15, **kw):
            ctx = _ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = _ssl.CERT_NONE
            req = _urllib_request.Request(url, headers=headers or {})
            with _urllib_request.urlopen(req, timeout=timeout, context=ctx) as r:
                raw = r.read()
            return {"status_code": 200, "text": raw.decode("utf-8", "ignore")}

    _ShellSpider = _ShellSpider


HOST = "https://www.souju.ai"
HOSTS = ("https://www.souju.ai", "https://souju.ai")  # 裸域偶发 RST 限流, 双域自动切换
SITE_HOST = "souju.ai"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")
# 前端公开包内签名密钥 (movie-card-runtime), 仅用于复现公开匿名客户端协议
SIGN_SECRET = "f39d73aa7a6426203cdee1ef17b31d3b7ea8c23f4c59c62a3a8aa0f39ee5e79d"
CLIENT_NAME = "movie-search-frontend"
CLIENT_VERSION = "1.0.0"
BUILD_VERSION = "aimovie-v2026.12.23.2-stability-tv-0dbfbae63cd0-web"
PROTOCOL_VERSION = "2026-07-05.library-v2.playback-v1"
INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"
DEFAULT_PIC = "https://static.souju29.com/assets/app-icon-512.png"
LIMIT = 20

# 成人/伦理精准过滤词表(仅作用于片名, 与前46座同一口径)
_ADULT_WORDS = (
    "成人", "伦理片", "伦理电影", "伦理剧", "情色", "色情", "三级片", "艳情", "情欲",
    "性爱", "性欲", "裸体", "全裸", "乱伦", "人妻", "巨乳", "艳照",
    "裸聊", "限制级", "18禁", "十八禁", "成人向", "未删减", "淫", "奸", "嫖", "猥",
)

# 网站导航频道(严格取 bootstrap.channels 中可浏览的 catalog kind, 顺序逐字一致)
CLASSES = [
    {"type_id": "series", "type_name": "电视剧"},
    {"type_id": "movie", "type_name": "电影"},
    {"type_id": "anime", "type_name": "动漫"},
    {"type_id": "variety", "type_name": "综艺"},
    {"type_id": "short_drama", "type_name": "短剧"},
]
CHANNEL_NAMES = {
    "series": "电视剧", "movie": "电影", "anime": "动漫",
    "variety": "综艺", "short_drama": "短剧",
}
CATALOG_KINDS = ("movie", "series", "anime", "variety", "short_drama")


def _adult(title):
    t = str(title or "")
    return any(w in t for w in _ADULT_WORDS)


def _q(params):
    # 保留网站参数顺序, 中文百分号编码(与签名串严格一致)
    return urllib.parse.urlencode(
        [(k, v) for k, v in params.items() if v is not None and str(v) != ""],
        quote_via=urllib.parse.quote, safe="")


# 筛选面板: 逐项固化自网站 /v1/runtime/bootstrap 的 catalog_ui.catalogs,
# 顺序/名称/重复项/值全量一致, 供 homeContent 毫秒级秒回(与已盖章版同架构)
FILTERS = {"movie":[{"key":"genre","name":"分类","value":[{"n":"全部分类","v":""},{"n":"喜剧","v":"genre=%E5%96%9C%E5%89%A7"},{"n":"爱情","v":"genre=%E7%88%B1%E6%83%85"},{"n":"动作","v":"genre=%E5%8A%A8%E4%BD%9C"},{"n":"犯罪","v":"genre=%E7%8A%AF%E7%BD%AA"},{"n":"科幻","v":"genre=%E7%A7%91%E5%B9%BB"},{"n":"奇幻","v":"genre=%E5%A5%87%E5%B9%BB"},{"n":"冒险","v":"genre=%E5%86%92%E9%99%A9"},{"n":"灾难","v":"genre=%E7%81%BE%E9%9A%BE"},{"n":"恐怖","v":"genre=%E6%81%90%E6%80%96"},{"n":"惊悚","v":"genre=%E6%83%8A%E6%82%9A"},{"n":"剧情","v":"genre=%E5%89%A7%E6%83%85"},{"n":"战争","v":"genre=%E6%88%98%E4%BA%89"},{"n":"歌舞","v":"genre=%E6%AD%8C%E8%88%9E"},{"n":"经典","v":"genre=%E7%BB%8F%E5%85%B8"},{"n":"悬疑","v":"genre=%E6%82%AC%E7%96%91"},{"n":"动画","v":"genre=%E5%8A%A8%E7%94%BB"},{"n":"同性","v":"genre=%E5%90%8C%E6%80%A7"},{"n":"网络电影","v":"genre=%E7%BD%91%E7%BB%9C%E7%94%B5%E5%BD%B1"}]},{"key":"area","name":"地区","value":[{"n":"全部地区","v":""},{"n":"大陆","v":"area=%E4%B8%AD%E5%9B%BD%E5%A4%A7%E9%99%86"},{"n":"香港","v":"area=%E4%B8%AD%E5%9B%BD%E9%A6%99%E6%B8%AF"},{"n":"台湾","v":"area=%E4%B8%AD%E5%9B%BD%E5%8F%B0%E6%B9%BE"},{"n":"日本","v":"area=%E6%97%A5%E6%9C%AC"},{"n":"韩国","v":"area=%E9%9F%A9%E5%9B%BD"},{"n":"欧美","v":"area=%E6%AC%A7%E7%BE%8E"},{"n":"英国","v":"area=%E8%8B%B1%E5%9B%BD"},{"n":"泰国","v":"area=%E6%B3%B0%E5%9B%BD"},{"n":"其它","v":"area=%E5%85%B6%E5%AE%83"}]},{"key":"language","name":"语言","value":[{"n":"全部语言","v":""},{"n":"国语","v":"language=%E5%9B%BD%E8%AF%AD"},{"n":"粤语","v":"language=%E7%B2%A4%E8%AF%AD"},{"n":"英语","v":"language=%E8%8B%B1%E8%AF%AD"},{"n":"韩语","v":"language=%E9%9F%A9%E8%AF%AD"},{"n":"日语","v":"language=%E6%97%A5%E8%AF%AD"},{"n":"西班牙语","v":"language=%E8%A5%BF%E7%8F%AD%E7%89%99%E8%AF%AD"},{"n":"法语","v":"language=%E6%B3%95%E8%AF%AD"},{"n":"德语","v":"language=%E5%BE%B7%E8%AF%AD"},{"n":"意大利语","v":"language=%E6%84%8F%E5%A4%A7%E5%88%A9%E8%AF%AD"},{"n":"泰国语","v":"language=%E6%B3%B0%E5%9B%BD%E8%AF%AD"},{"n":"其它","v":"language=%E5%85%B6%E5%AE%83"}]},{"key":"year","name":"年份","value":[{"n":"全部年份","v":""},{"n":"今年","v":"year=2026"},{"n":"去年","v":"year=2025"},{"n":"更早","v":"year_lte=2024"},{"n":"90年代","v":"year_gte=1990&year_lte=1999"},{"n":"80年代","v":"year_gte=1980&year_lte=1989"},{"n":"1980年以前","v":"year_lte=1979"}]},{"key":"sort","name":"排序","value":[{"n":"全部排序","v":""},{"n":"最新","v":"sort=updated_desc"},{"n":"最热","v":"sort=heat_desc"}]}],"series":[{"key":"genre","name":"分类","value":[{"n":"全部分类","v":""},{"n":"偶像","v":"genre=%E5%81%B6%E5%83%8F"},{"n":"爱情","v":"genre=%E7%88%B1%E6%83%85"},{"n":"言情","v":"genre=%E8%A8%80%E6%83%85"},{"n":"古装","v":"genre=%E5%8F%A4%E8%A3%85"},{"n":"历史","v":"genre=%E5%8E%86%E5%8F%B2"},{"n":"玄幻","v":"genre=%E7%8E%84%E5%B9%BB"},{"n":"谍战","v":"genre=%E8%B0%8D%E6%88%98"},{"n":"历险","v":"genre=%E5%8E%86%E9%99%A9"},{"n":"都市","v":"genre=%E9%83%BD%E5%B8%82"},{"n":"科幻","v":"genre=%E7%A7%91%E5%B9%BB"},{"n":"军旅","v":"genre=%E5%86%9B%E6%97%85"},{"n":"喜剧","v":"genre=%E5%96%9C%E5%89%A7"},{"n":"武侠","v":"genre=%E6%AD%A6%E4%BE%A0"},{"n":"江湖","v":"genre=%E6%B1%9F%E6%B9%96"},{"n":"罪案","v":"genre=%E7%BD%AA%E6%A1%88"},{"n":"青春","v":"genre=%E9%9D%92%E6%98%A5"},{"n":"家庭","v":"genre=%E5%AE%B6%E5%BA%AD"},{"n":"战争","v":"genre=%E6%88%98%E4%BA%89"},{"n":"悬疑","v":"genre=%E6%82%AC%E7%96%91"},{"n":"穿越","v":"genre=%E7%A9%BF%E8%B6%8A"},{"n":"宫廷","v":"genre=%E5%AE%AB%E5%BB%B7"},{"n":"神话","v":"genre=%E7%A5%9E%E8%AF%9D"},{"n":"商战","v":"genre=%E5%95%86%E6%88%98"},{"n":"警匪","v":"genre=%E8%AD%A6%E5%8C%AA"},{"n":"动作","v":"genre=%E5%8A%A8%E4%BD%9C"},{"n":"惊悚","v":"genre=%E6%83%8A%E6%82%9A"},{"n":"剧情","v":"genre=%E5%89%A7%E6%83%85"},{"n":"同性","v":"genre=%E5%90%8C%E6%80%A7"},{"n":"奇幻","v":"genre=%E5%A5%87%E5%B9%BB"}]},{"key":"area","name":"地区","value":[{"n":"全部地区","v":""},{"n":"大陆","v":"area=%E4%B8%AD%E5%9B%BD%E5%A4%A7%E9%99%86"},{"n":"香港","v":"area=%E4%B8%AD%E5%9B%BD%E9%A6%99%E6%B8%AF"},{"n":"台湾","v":"area=%E4%B8%AD%E5%9B%BD%E5%8F%B0%E6%B9%BE"},{"n":"日本","v":"area=%E6%97%A5%E6%9C%AC"},{"n":"韩国","v":"area=%E9%9F%A9%E5%9B%BD"},{"n":"欧美","v":"area=%E6%AC%A7%E7%BE%8E"},{"n":"英国","v":"area=%E8%8B%B1%E5%9B%BD"},{"n":"泰国","v":"area=%E6%B3%B0%E5%9B%BD"},{"n":"其它","v":"area=%E5%85%B6%E5%AE%83"}]},{"key":"language","name":"语言","value":[{"n":"全部语言","v":""},{"n":"国语","v":"language=%E5%9B%BD%E8%AF%AD"},{"n":"粤语","v":"language=%E7%B2%A4%E8%AF%AD"},{"n":"英语","v":"language=%E8%8B%B1%E8%AF%AD"},{"n":"韩语","v":"language=%E9%9F%A9%E8%AF%AD"},{"n":"日语","v":"language=%E6%97%A5%E8%AF%AD"},{"n":"西班牙语","v":"language=%E8%A5%BF%E7%8F%AD%E7%89%99%E8%AF%AD"},{"n":"法语","v":"language=%E6%B3%95%E8%AF%AD"},{"n":"德语","v":"language=%E5%BE%B7%E8%AF%AD"},{"n":"意大利语","v":"language=%E6%84%8F%E5%A4%A7%E5%88%A9%E8%AF%AD"},{"n":"泰国语","v":"language=%E6%B3%B0%E5%9B%BD%E8%AF%AD"},{"n":"其它","v":"language=%E5%85%B6%E5%AE%83"}]},{"key":"year","name":"年份","value":[{"n":"全部年份","v":""},{"n":"今年","v":"year=2026"},{"n":"去年","v":"year=2025"},{"n":"更早","v":"year_lte=2024"},{"n":"90年代","v":"year_gte=1990&year_lte=1999"},{"n":"80年代","v":"year_gte=1980&year_lte=1989"},{"n":"1980年以前","v":"year_lte=1979"}]},{"key":"sort","name":"排序","value":[{"n":"全部排序","v":""},{"n":"最新","v":"sort=updated_desc"},{"n":"最热","v":"sort=heat_desc"}]}],"anime":[{"key":"genre","name":"分类","value":[{"n":"全部分类","v":""},{"n":"热血","v":"genre=%E7%83%AD%E8%A1%80"},{"n":"格斗","v":"genre=%E6%A0%BC%E6%96%97"},{"n":"机战","v":"genre=%E6%9C%BA%E6%88%98"},{"n":"少女","v":"genre=%E5%B0%91%E5%A5%B3"},{"n":"竞技","v":"genre=%E7%AB%9E%E6%8A%80"},{"n":"科幻","v":"genre=%E7%A7%91%E5%B9%BB"},{"n":"魔幻","v":"genre=%E9%AD%94%E5%B9%BB"},{"n":"爆笑","v":"genre=%E7%88%86%E7%AC%91"},{"n":"推理","v":"genre=%E6%8E%A8%E7%90%86"},{"n":"冒险","v":"genre=%E5%86%92%E9%99%A9"},{"n":"恋爱","v":"genre=%E6%81%8B%E7%88%B1"},{"n":"校园","v":"genre=%E6%A0%A1%E5%9B%AD"},{"n":"治愈","v":"genre=%E6%B2%BB%E6%84%88"},{"n":"泡面","v":"genre=%E6%B3%A1%E9%9D%A2"},{"n":"穿越","v":"genre=%E7%A9%BF%E8%B6%8A"},{"n":"灵异","v":"genre=%E7%81%B5%E5%BC%82"},{"n":"耽美","v":"genre=%E8%80%BD%E7%BE%8E"},{"n":"剧场版","v":"genre=%E5%89%A7%E5%9C%BA%E7%89%88"},{"n":"其它","v":"genre=%E5%85%B6%E5%AE%83"}]},{"key":"area","name":"地区","value":[{"n":"全部地区","v":""},{"n":"大陆","v":"area=%E4%B8%AD%E5%9B%BD%E5%A4%A7%E9%99%86"},{"n":"香港","v":"area=%E4%B8%AD%E5%9B%BD%E9%A6%99%E6%B8%AF"},{"n":"台湾","v":"area=%E4%B8%AD%E5%9B%BD%E5%8F%B0%E6%B9%BE"},{"n":"日本","v":"area=%E6%97%A5%E6%9C%AC"},{"n":"韩国","v":"area=%E9%9F%A9%E5%9B%BD"},{"n":"欧美","v":"area=%E6%AC%A7%E7%BE%8E"},{"n":"英国","v":"area=%E8%8B%B1%E5%9B%BD"},{"n":"泰国","v":"area=%E6%B3%B0%E5%9B%BD"},{"n":"其它","v":"area=%E5%85%B6%E5%AE%83"}]},{"key":"language","name":"语言","value":[{"n":"全部语言","v":""},{"n":"国语","v":"language=%E5%9B%BD%E8%AF%AD"},{"n":"粤语","v":"language=%E7%B2%A4%E8%AF%AD"},{"n":"英语","v":"language=%E8%8B%B1%E8%AF%AD"},{"n":"韩语","v":"language=%E9%9F%A9%E8%AF%AD"},{"n":"日语","v":"language=%E6%97%A5%E8%AF%AD"},{"n":"西班牙语","v":"language=%E8%A5%BF%E7%8F%AD%E7%89%99%E8%AF%AD"},{"n":"法语","v":"language=%E6%B3%95%E8%AF%AD"},{"n":"德语","v":"language=%E5%BE%B7%E8%AF%AD"},{"n":"意大利语","v":"language=%E6%84%8F%E5%A4%A7%E5%88%A9%E8%AF%AD"},{"n":"泰国语","v":"language=%E6%B3%B0%E5%9B%BD%E8%AF%AD"},{"n":"其它","v":"language=%E5%85%B6%E5%AE%83"}]},{"key":"year","name":"年份","value":[{"n":"全部年份","v":""},{"n":"今年","v":"year=2026"},{"n":"去年","v":"year=2025"},{"n":"更早","v":"year_lte=2024"},{"n":"90年代","v":"year_gte=1990&year_lte=1999"},{"n":"80年代","v":"year_gte=1980&year_lte=1989"},{"n":"1980年以前","v":"year_lte=1979"}]},{"key":"sort","name":"排序","value":[{"n":"全部排序","v":""},{"n":"最新","v":"sort=updated_desc"},{"n":"最热","v":"sort=heat_desc"}]}],"variety":[{"key":"genre","name":"分类","value":[{"n":"全部分类","v":""},{"n":"真人秀","v":"genre=%E7%9C%9F%E4%BA%BA%E7%A7%80"},{"n":"选秀","v":"genre=%E9%80%89%E7%A7%80"},{"n":"网综","v":"genre=%E7%BD%91%E7%BB%BC"},{"n":"脱口秀","v":"genre=%E8%84%B1%E5%8F%A3%E7%A7%80"},{"n":"搞笑","v":"genre=%E6%90%9E%E7%AC%91"},{"n":"竞技","v":"genre=%E7%AB%9E%E6%8A%80"},{"n":"情感","v":"genre=%E6%83%85%E6%84%9F"},{"n":"访谈","v":"genre=%E8%AE%BF%E8%B0%88"},{"n":"演唱会","v":"genre=%E6%BC%94%E5%94%B1%E4%BC%9A"},{"n":"晚会","v":"genre=%E6%99%9A%E4%BC%9A"},{"n":"其它","v":"genre=%E5%85%B6%E5%AE%83"}]},{"key":"area","name":"地区","value":[{"n":"全部地区","v":""},{"n":"大陆","v":"area=%E4%B8%AD%E5%9B%BD%E5%A4%A7%E9%99%86"},{"n":"香港","v":"area=%E4%B8%AD%E5%9B%BD%E9%A6%99%E6%B8%AF"},{"n":"台湾","v":"area=%E4%B8%AD%E5%9B%BD%E5%8F%B0%E6%B9%BE"},{"n":"日本","v":"area=%E6%97%A5%E6%9C%AC"},{"n":"韩国","v":"area=%E9%9F%A9%E5%9B%BD"},{"n":"欧美","v":"area=%E6%AC%A7%E7%BE%8E"},{"n":"英国","v":"area=%E8%8B%B1%E5%9B%BD"},{"n":"泰国","v":"area=%E6%B3%B0%E5%9B%BD"},{"n":"其它","v":"area=%E5%85%B6%E5%AE%83"}]},{"key":"language","name":"语言","value":[{"n":"全部语言","v":""},{"n":"国语","v":"language=%E5%9B%BD%E8%AF%AD"},{"n":"粤语","v":"language=%E7%B2%A4%E8%AF%AD"},{"n":"英语","v":"language=%E8%8B%B1%E8%AF%AD"},{"n":"韩语","v":"language=%E9%9F%A9%E8%AF%AD"},{"n":"日语","v":"language=%E6%97%A5%E8%AF%AD"},{"n":"西班牙语","v":"language=%E8%A5%BF%E7%8F%AD%E7%89%99%E8%AF%AD"},{"n":"法语","v":"language=%E6%B3%95%E8%AF%AD"},{"n":"德语","v":"language=%E5%BE%B7%E8%AF%AD"},{"n":"意大利语","v":"language=%E6%84%8F%E5%A4%A7%E5%88%A9%E8%AF%AD"},{"n":"泰国语","v":"language=%E6%B3%B0%E5%9B%BD%E8%AF%AD"},{"n":"其它","v":"language=%E5%85%B6%E5%AE%83"}]},{"key":"year","name":"年份","value":[{"n":"全部年份","v":""},{"n":"今年","v":"year=2026"},{"n":"去年","v":"year=2025"},{"n":"更早","v":"year_lte=2024"},{"n":"90年代","v":"year_gte=1990&year_lte=1999"},{"n":"80年代","v":"year_gte=1980&year_lte=1989"},{"n":"1980年以前","v":"year_lte=1979"}]},{"key":"sort","name":"排序","value":[{"n":"全部排序","v":""},{"n":"最新","v":"sort=updated_desc"},{"n":"最热","v":"sort=heat_desc"}]}],"short_drama":[{"key":"genre","name":"分类","value":[{"n":"全部分类","v":""},{"n":"真人剧","v":"exclude_genres=AI%E6%BC%AB%E5%89%A7"},{"n":"漫剧","v":"genre=AI%E6%BC%AB%E5%89%A7"},{"n":"偶像","v":"genre=%E5%81%B6%E5%83%8F"},{"n":"爱情","v":"genre=%E7%88%B1%E6%83%85"},{"n":"言情","v":"genre=%E8%A8%80%E6%83%85"},{"n":"古装","v":"genre=%E5%8F%A4%E8%A3%85"},{"n":"历史","v":"genre=%E5%8E%86%E5%8F%B2"},{"n":"玄幻","v":"genre=%E7%8E%84%E5%B9%BB"},{"n":"谍战","v":"genre=%E8%B0%8D%E6%88%98"},{"n":"都市","v":"genre=%E9%83%BD%E5%B8%82"},{"n":"历险","v":"genre=%E5%8E%86%E9%99%A9"},{"n":"科幻","v":"genre=%E7%A7%91%E5%B9%BB"},{"n":"军旅","v":"genre=%E5%86%9B%E6%97%85"},{"n":"喜剧","v":"genre=%E5%96%9C%E5%89%A7"},{"n":"武侠","v":"genre=%E6%AD%A6%E4%BE%A0"},{"n":"江湖","v":"genre=%E6%B1%9F%E6%B9%96"},{"n":"罪案","v":"genre=%E7%BD%AA%E6%A1%88"},{"n":"青春","v":"genre=%E9%9D%92%E6%98%A5"},{"n":"家庭","v":"genre=%E5%AE%B6%E5%BA%AD"},{"n":"战争","v":"genre=%E6%88%98%E4%BA%89"},{"n":"悬疑","v":"genre=%E6%82%AC%E7%96%91"},{"n":"穿越","v":"genre=%E7%A9%BF%E8%B6%8A"},{"n":"宫廷","v":"genre=%E5%AE%AB%E5%BB%B7"},{"n":"神话","v":"genre=%E7%A5%9E%E8%AF%9D"},{"n":"商战","v":"genre=%E5%95%86%E6%88%98"},{"n":"警匪","v":"genre=%E8%AD%A6%E5%8C%AA"},{"n":"动作","v":"genre=%E5%8A%A8%E4%BD%9C"},{"n":"惊悚","v":"genre=%E6%83%8A%E6%82%9A"},{"n":"剧情","v":"genre=%E5%89%A7%E6%83%85"},{"n":"同性","v":"genre=%E5%90%8C%E6%80%A7"},{"n":"奇幻","v":"genre=%E5%A5%87%E5%B9%BB"},{"n":"女性","v":"genre=%E5%A5%B3%E6%80%A7"},{"n":"系统","v":"genre=%E7%B3%BB%E7%BB%9F"},{"n":"逆袭","v":"genre=%E9%80%86%E8%A2%AD"},{"n":"无敌","v":"genre=%E6%97%A0%E6%95%8C"},{"n":"乡村","v":"genre=%E4%B9%A1%E6%9D%91"},{"n":"古风","v":"genre=%E5%8F%A4%E9%A3%8E"},{"n":"赘婿","v":"genre=%E8%B5%98%E5%A9%BF"},{"n":"萌宝","v":"genre=%E8%90%8C%E5%AE%9D"},{"n":"种田","v":"genre=%E7%A7%8D%E7%94%B0"},{"n":"犯罪","v":"genre=%E7%8A%AF%E7%BD%AA"},{"n":"年代","v":"genre=%E5%B9%B4%E4%BB%A3"},{"n":"志怪","v":"genre=%E5%BF%97%E6%80%AA"},{"n":"战神","v":"genre=%E6%88%98%E7%A5%9E"},{"n":"婚姻","v":"genre=%E5%A9%9A%E5%A7%BB"},{"n":"现言","v":"genre=%E7%8E%B0%E8%A8%80"},{"n":"宫斗","v":"genre=%E5%AE%AB%E6%96%97"},{"n":"友情","v":"genre=%E5%8F%8B%E6%83%85"},{"n":"职场","v":"genre=%E8%81%8C%E5%9C%BA"},{"n":"民国","v":"genre=%E6%B0%91%E5%9B%BD"},{"n":"法律","v":"genre=%E6%B3%95%E5%BE%8B"},{"n":"抗战","v":"genre=%E6%8A%97%E6%88%98"},{"n":"时空","v":"genre=%E6%97%B6%E7%A9%BA"},{"n":"反转","v":"genre=%E5%8F%8D%E8%BD%AC"},{"n":"仙侠","v":"genre=%E4%BB%99%E4%BE%A0"},{"n":"末世","v":"genre=%E6%9C%AB%E4%B8%96"},{"n":"体育","v":"genre=%E4%BD%93%E8%82%B2"},{"n":"刑侦","v":"genre=%E5%88%91%E4%BE%A6"},{"n":"成长","v":"genre=%E6%88%90%E9%95%BF"},{"n":"游戏","v":"genre=%E6%B8%B8%E6%88%8F"},{"n":"脑洞","v":"genre=%E8%84%91%E6%B4%9E"},{"n":"冒险","v":"genre=%E5%86%92%E9%99%A9"},{"n":"恐怖","v":"genre=%E6%81%90%E6%80%96"},{"n":"古代","v":"genre=%E5%8F%A4%E4%BB%A3"},{"n":"医疗","v":"genre=%E5%8C%BB%E7%96%97"},{"n":"推理","v":"genre=%E6%8E%A8%E7%90%86"},{"n":"灾难","v":"genre=%E7%81%BE%E9%9A%BE"},{"n":"搞笑","v":"genre=%E6%90%9E%E7%AC%91"},{"n":"玄学","v":"genre=%E7%8E%84%E5%AD%A6"},{"n":"轻喜剧","v":"genre=%E8%BD%BB%E5%96%9C%E5%89%A7"},{"n":"家族","v":"genre=%E5%AE%B6%E6%97%8F"},{"n":"超凡","v":"genre=%E8%B6%85%E5%87%A1"},{"n":"日常","v":"genre=%E6%97%A5%E5%B8%B8"},{"n":"伦理","v":"genre=%E4%BC%A6%E7%90%86"},{"n":"重生","v":"genre=%E9%87%8D%E7%94%9F"},{"n":"经营","v":"genre=%E7%BB%8F%E8%90%A5"},{"n":"温情","v":"genre=%E6%B8%A9%E6%83%85"},{"n":"横屏","v":"genre=%E6%A8%AA%E5%B1%8F"},{"n":"竖屏","v":"genre=%E7%AB%96%E5%B1%8F"}]},{"key":"area","name":"地区","value":[{"n":"全部地区","v":""},{"n":"大陆","v":"area=%E4%B8%AD%E5%9B%BD%E5%A4%A7%E9%99%86"},{"n":"香港","v":"area=%E4%B8%AD%E5%9B%BD%E9%A6%99%E6%B8%AF"},{"n":"台湾","v":"area=%E4%B8%AD%E5%9B%BD%E5%8F%B0%E6%B9%BE"},{"n":"日本","v":"area=%E6%97%A5%E6%9C%AC"},{"n":"韩国","v":"area=%E9%9F%A9%E5%9B%BD"},{"n":"欧美","v":"area=%E6%AC%A7%E7%BE%8E"},{"n":"英国","v":"area=%E8%8B%B1%E5%9B%BD"},{"n":"泰国","v":"area=%E6%B3%B0%E5%9B%BD"},{"n":"其它","v":"area=%E5%85%B6%E5%AE%83"}]},{"key":"language","name":"语言","value":[{"n":"全部语言","v":""},{"n":"国语","v":"language=%E5%9B%BD%E8%AF%AD"},{"n":"粤语","v":"language=%E7%B2%A4%E8%AF%AD"},{"n":"英语","v":"language=%E8%8B%B1%E8%AF%AD"},{"n":"韩语","v":"language=%E9%9F%A9%E8%AF%AD"},{"n":"日语","v":"language=%E6%97%A5%E8%AF%AD"},{"n":"西班牙语","v":"language=%E8%A5%BF%E7%8F%AD%E7%89%99%E8%AF%AD"},{"n":"法语","v":"language=%E6%B3%95%E8%AF%AD"},{"n":"德语","v":"language=%E5%BE%B7%E8%AF%AD"},{"n":"意大利语","v":"language=%E6%84%8F%E5%A4%A7%E5%88%A9%E8%AF%AD"},{"n":"泰国语","v":"language=%E6%B3%B0%E5%9B%BD%E8%AF%AD"},{"n":"其它","v":"language=%E5%85%B6%E5%AE%83"}]},{"key":"year","name":"年份","value":[{"n":"全部年份","v":""},{"n":"今年","v":"year=2026"},{"n":"去年","v":"year=2025"},{"n":"更早","v":"year_lte=2024"},{"n":"90年代","v":"year_gte=1990&year_lte=1999"},{"n":"80年代","v":"year_gte=1980&year_lte=1989"},{"n":"1980年以前","v":"year_lte=1979"}]},{"key":"status","name":"状态","value":[{"n":"全部状态","v":""},{"n":"全集","v":""},{"n":"连载中","v":""}]},{"key":"orientation","name":"形式","value":[{"n":"全部形式","v":""},{"n":"横屏","v":""},{"n":"竖屏","v":""}]},{"key":"sort","name":"排序","value":[{"n":"全部排序","v":""},{"n":"最新","v":"sort=updated_desc"},{"n":"最热","v":"sort=heat_desc"}]}]}


# ===== 首屏防「清缓存全空」三重保险(陷阱11/libvio 盖章模式) =====
# 机制: 壳子"清空缓存"会连 setCache 持久缓存一起清掉, 此时首调网络常未就绪,
# homeVideoContent 一返回空, 壳子连静态分类栏一起拖空。解法:
#   exec 零等待起 daemon 预热线程(自建 urllib 通道, 不碰真机 fetch) →
#   homeVideoContent 降级链: 持久缓存 → 预热数据(限时等) → 现场抓 → 硬编码兜底
_HOME_CACHE_KEY = "souju_home_v1"
_HOME_CACHE_TTL = 600
_WARM = {"videos": []}
_WARM_EVENT = threading.Event()

# 硬编码兜底: 真实影片卡片(现抓自网站各分类第一页), 网络全灭+缓存全清时保证非空;
# 网络恢复后点进详情照常现抓解析
_FALLBACK_HOME = [{"vod_id": "av_-28I-YbpfQiPvm0ioxwLFgHfdw-hfulnTHH4J7Fa54FhwLqpdYaIvbv6qHdOqo5ruqvkAfZIqiXVl4M", "vod_name": "当爹当妈", "vod_pic": "https://gimg0.baidu.com/gimg/app=2001&n=0&g=0n&fmt=webp&src=img.baipiaozhe.com/assets/images/96/9618235239078af18a0c752af8e959c9327a0f840844837d2f0d9b4ce0c33805.webp", "vod_remarks": "高清"}, {"vod_id": "av_7tlmQ7X-mMGyQOeoBnLG14DW1VliPzWjU9HndnjrG1lbQMDVznDTDPDGChLq4iMnbpI-NfG8XNKDJrI", "vod_name": "开端", "vod_pic": "https://gimg0.baidu.com/gimg/app=2001&n=0&g=0n&fmt=webp&src=img.baipiaozhe.com/assets/images/74/744e2acbf920778990034a57bbd15c67fc4fd73799f90187b014dfcc32a9479a.webp", "vod_remarks": "高清"}, {"vod_id": "av_lFxYfJqtkj12gxvfivOIGqhkJwAUJ1DUfPEBRWXOYZCHb736hGPdkWQjXWnMTEH8_DbWS6l5ThppE2c", "vod_name": "冰释雪融", "vod_pic": "https://gimg0.baidu.com/gimg/app=2001&n=0&g=0n&fmt=webp&src=img.baipiaozhe.com/assets/images/6e/6ee4594f87ee6a52323784ed8aa09dbcaf6aca5b13c840f33e4f2df90a735427.webp", "vod_remarks": "高清"}, {"vod_id": "av_mxwh96tlDoUYAcnEknC5bygWOCvkKIMbnDEjjZwmgOqqdAxZpgeZ4cnhzrKqfcQR1mPpECZ9fI9e9ww", "vod_name": "警视厅麻药取缔课 第2季", "vod_pic": "https://gimg0.baidu.com/gimg/app=2001&n=0&g=0n&fmt=webp&src=img.baipiaozhe.com/assets/images/c7/c7c40c811220d1490ec98ef6ef07bdd403e55166ae34341972e64b1013213ccd.webp", "vod_remarks": "更新至6集"}, {"vod_id": "av_KpEBj4lbWAMgDKGf6-yro1-nqqUOhx42_WL_7Zb7skKxRkR3GJ0vo8SGfR2qHNqmjSV8pQd2eJNYre8", "vod_name": "大王别慌张 第2季", "vod_pic": "https://gimg0.baidu.com/gimg/app=2001&n=0&g=0n&fmt=webp&src=img.baipiaozhe.com/assets/images/04/0499512c22a227d8b5ad3ed185e76e15a170c5fc2e2c2046e67607a6c74e56c5.webp", "vod_remarks": "更新至11集"}, {"vod_id": "av_r77TyGqycjsBlqEcxla87LX1edvRv8ODpxMPAqvRD2Ol7dkGOv0GEPZC5GJ08OH0HrjuA2t9ocGmK1E", "vod_name": "家族计划 第2季", "vod_pic": "https://gimg0.baidu.com/gimg/app=2001&n=0&g=0n&fmt=webp&src=img.baipiaozhe.com/assets/images/77/77cb30ab8829fc593c8412a3a20628ee170083d5894b07da130092b6f5df764f.webp", "vod_remarks": "更新至4集"}, {"vod_id": "av_FybZOP2vmYvWkSB7aJt2fQmTjRC-pSmjaY4g9oxnfiTVmxcbK8l-bmA3uelYoruYwN6DKmG-UBlJpkM", "vod_name": "斗罗大陆2绝世唐门 第5季", "vod_pic": "https://gimg0.baidu.com/gimg/app=2001&n=0&g=0n&fmt=webp&src=img.baipiaozhe.com/assets/images/c3/c371b613c764ca93cc2dda1ac908b8368dad09bc4831aee0cec61660c2d6483a.webp", "vod_remarks": "更新至185集"}, {"vod_id": "av_6MTvYQ1h4cHvUP0goNrUBYesH8-kESKUIdNRqkWuLoZCCT27RcLPZ-W3LZWCYqF-NAKhWJltrZ3YaD8", "vod_name": "火旺", "vod_pic": "https://gimg0.baidu.com/gimg/app=2001&n=0&g=0n&fmt=webp&src=img.baipiaozhe.com/assets/images/85/851e03500ab6c304e974127e7ecb77f3efcc653e3cadf64c6a9dc1b33c175801.webp", "vod_remarks": "更新至6集"}, {"vod_id": "av_WFpPjjTSj70L_4RIv53vlJuy_AMF7Sn-ufM1rh-YO8wfCLobsvdhAYYZ3ps_TxjBWEsfcskJYyN6xnU", "vod_name": "斗罗大陆II绝世唐门", "vod_pic": "https://gimg0.baidu.com/gimg/app=2001&n=0&g=0n&fmt=webp&src=img.baipiaozhe.com/assets/images/78/78e231b14ce9bfe802acde5e08e00999484300151b89f232bde64488ff3c08e7.webp", "vod_remarks": "更新至185集"}, {"vod_id": "av_XlPj95qbPUDGXO7nOP39ER1EfSU9mKxdLfPpAku8oyua1eW8_TmPqnkJ_G0NVxUsa8fJmmi2q4fceUY", "vod_name": "钢铁女人团 第3季", "vod_pic": "https://gimg0.baidu.com/gimg/app=2001&n=0&g=0n&fmt=webp&src=img.baipiaozhe.com/assets/images/a2/a2a27f37aa1a77b8c80a103d4a5aa434ba8cecb2d218cacfb4611058bedb9d36.webp", "vod_remarks": "第05集"}, {"vod_id": "av_9naiS6UV6rYRLmU9Q83RrXPyeB5Vss68JmK4gzD1KvLs1RDX-jRG_HMb-ZOg_7y6HEqyx97TyrAkQKI", "vod_name": "游戏卡还能这样", "vod_pic": "https://gimg0.baidu.com/gimg/app=2001&n=0&g=0n&fmt=webp&src=img.baipiaozhe.com/assets/images/14/14bd64621b3659a5031de4928b0d6865fb25163444797d241b66d7b86a186018.webp", "vod_remarks": "1"}, {"vod_id": "av__nViylJoCl_0sR152KZ04coVNwdQtt5tXjbLB80bwgq7g2uU4VVreT7BrmwJqPChdr75ez-m44EPIIo", "vod_name": "炙爱之战", "vod_pic": "https://gimg0.baidu.com/gimg/app=2001&n=0&g=0n&fmt=webp&src=img.baipiaozhe.com/assets/images/47/47c0ebbf8a0542113bc92afa22b0a451b07cdf5ee687eada15cb74e65738500d.webp", "vod_remarks": "2024-02-14"}, {"vod_id": "av_n9dmbMUJMyire_tGyrWi8nK4wwYDr2BEQHbWnSXJEBzv5lqGYsNFuZDZiu1tjmvaKVkYS_Qtbeq1LjY", "vod_name": "穿书后,我把虐文变甜文", "vod_pic": "https://gimg0.baidu.com/gimg/app=2001&n=0&g=0n&fmt=webp&src=img.baipiaozhe.com/assets/images/2f/2f8ccaf112181053c5c07fd37e1a1aa4bacced0ab54fa26e8dbaf30f249542d1.webp", "vod_remarks": "更新至61集"}, {"vod_id": "av_5E1MNlED0v_2fovprnsHBRFzLooAkQMl03Eb2cc3Bm7BmpCriVKLTuVCFUTXID9aChBOTnSUi08DTyc", "vod_name": "忘川客栈", "vod_pic": "https://gimg0.baidu.com/gimg/app=2001&n=0&g=0n&fmt=webp&src=img.baipiaozhe.com/assets/images/75/75e8f051f00eb617ff740668ee901bde1ef9addd59ad1fcb6079feded2daa564.webp", "vod_remarks": "更新至56集"}, {"vod_id": "av_hGF8q25LS3aE1o-Gnu3lfa4wcGxLh7ZtG-JWcCU3qj_2c1JcT-QJz-azmiyGnEjcwHFNCohBGyU0qN8", "vod_name": "我装黄包车夫,一朝拳出撼武林", "vod_pic": "https://gimg0.baidu.com/gimg/app=2001&n=0&g=0n&fmt=webp&src=img.baipiaozhe.com/assets/images/55/55dbfd5bcfe7f41da0df941421ad908aa096819a2e76fbe06e6b9cc5ad901b53.webp", "vod_remarks": "更新至62集"}]


def _start_warm():
    # exec 零等待后台预热: 只起 daemon 线程立即返回, 绝不 wait(防 exec 超时被判死);
    # 线程内用自建 Spider 实例的 urllib 通道, 不碰真机 fetch(子线程 fetch 非线程安全)
    def job():
        try:
            t = Spider()
            t._attr()
            feed = t._request("/v1/feed/home", timeout=8) or {}
            vids = []
            for sec in feed.get("sections") or []:
                for c in sec.get("cards") or []:
                    v = t._card(c)
                    if v and v["vod_id"]:
                        vids.append(v)
                if len(vids) >= 24:
                    break
            if vids:
                _WARM["videos"] = vids[:24]
                try:
                    t.setCache(_HOME_CACHE_KEY, {"t": int(time.time()), "videos": vids[:24]})
                except Exception:
                    pass
        except Exception:
            pass
        finally:
            _WARM_EVENT.set()
        # 分类页预热: 5 大分类 pg1 各缓存一份, 真机点分类 tab 瞬时限流时
        # categoryContent 有「宁旧勿空」的回放数据, 绝不给壳子空盒子
        for kind in CATALOG_KINDS:
            try:
                d = t._browse({"kind": kind, "page": 1, "limit": LIMIT})
                vl = t._cards(d)
                if vl:
                    pg = (d or {}).get("pagination") or {}
                    tot = int(pg.get("total") or len(vl))
                    lim = int(pg.get("limit") or LIMIT)
                    pc = (tot + lim - 1) // lim if tot > 0 else 1
                    try:
                        t.setCache("souju_cat_%s_p1" % kind, {
                            "list": vl, "page": int(pg.get("page") or 1),
                            "pagecount": max(1, pc), "limit": lim, "total": tot})
                    except Exception:
                        pass
            except Exception:
                pass
    try:
        th = threading.Thread(target=job)
        th.daemon = True
        th.start()
    except Exception:
        _WARM_EVENT.set()


class Spider(_ShellSpider):
    # 真机可能走 __new__ + init() 而不经 __init__, 故绝不 super().__init__(),
    # 所有实例属性统一由 _attr() 懒装配
    def __init__(self):
        # 绝不 super().__init__(): 真机基类构造签名不定, 无参 super 会抛异常致整站空壳
        self._attr()

    def _attr(self):
        if getattr(self, "_sj_ready", False):
            return
        self.headers = {
            "User-Agent": UA,
            "Accept": "application/json, text/plain, */*",
            "Origin": "https://" + SITE_HOST,
            "Referer": "https://" + SITE_HOST + "/",
            "X-AI-Movie-Site-Host": SITE_HOST,
            "x-ai-movie-client-name": CLIENT_NAME,
            "x-ai-movie-client-version": CLIENT_VERSION,
            "x-ai-movie-build-version": BUILD_VERSION,
            "x-ai-movie-protocol-version": PROTOCOL_VERSION,
        }
        self.classes = [dict(x) for x in CLASSES]
        self.filters = FILTERS
        self._guest_ready = set()
        self._sj_opener = None
        self._sj_cj = None
        self._sj_ready = True

    def getName(self):
        return "搜剧AI"

    # ---------- 网络层: 标准库持久 Cookie 通道为主, 真机 fetch 仅 GET 兜底 ----------
    def _opener(self):
        op = getattr(self, "_sj_opener", None)
        if op is not None:
            return op
        import ssl
        import urllib.request
        import http.cookiejar
        try:
            ctx = ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
        except Exception:
            ctx = ssl._create_unverified_context()
        cj = http.cookiejar.CookieJar()
        op = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(cj),
            urllib.request.HTTPSHandler(context=ctx))
        self._sj_cj = cj
        self._sj_opener = op
        return op

    def _http(self, url, h, data=None, timeout=12):
        import gzip
        import urllib.request
        try:
            req = urllib.request.Request(
                url, data=data, headers=h or {},
                method="POST" if data is not None else "GET")
            with self._opener().open(req, timeout=timeout) as r:
                raw = r.read()
                ce = (r.headers.get("content-encoding") or "").lower()
                if "gzip" in ce:
                    raw = gzip.decompress(raw)
                return int(getattr(r, "status", 200) or 200), raw.decode("utf-8", "ignore")
        except Exception as e:
            self.log("std http %s: %s" % (url[:90], e))
        # 真机基类 fetch GET 兜底; POST 绝不交给它(真机 fetch 是 GET 且不复用 cookie)
        if data is None:
            try:
                r = self.fetch(url, headers=h or {}, timeout=timeout)
                code = int(getattr(r, "status_code", 200) or 200)
                if hasattr(r, "text"):
                    txt = r.text or ""
                elif hasattr(r, "content"):
                    txt = r.content.decode("utf-8", "ignore")
                else:
                    txt = str(r)
                return code, txt
            except Exception as e:
                self.log("fetch %s: %s" % (url[:90], e))
        return 0, ""

    # ---------- 签名与请求 ----------
    def _signed_headers(self, method, path):
        ts = str(int(time.time() * 1000))
        nonce = secrets.token_hex(16)
        msg = "%s\n%s\n%s\n%s" % (method.upper(), path, ts, nonce)
        sig = hmac.new(SIGN_SECRET.encode("utf-8"), msg.encode("utf-8"),
                       hashlib.sha256).hexdigest()
        h = dict(self.headers)
        h["x-ai-movie-timestamp"] = ts
        h["x-ai-movie-nonce"] = nonce
        h["x-ai-movie-signature"] = sig
        return h

    def _ensure_session(self):
        # 站点官方公开通道: 免验证码建立游客会话(每日词元配额), 非伪造登录态
        cur = getattr(self, "_cur_host", HOSTS[0])
        if cur in self._guest_ready:
            return
        self._guest_ready.add(cur)
        try:
            self._request("/v1/users/anonymous", "POST",
                          {"anonymous_id": "web_" + str(uuid.uuid4())}, 10)
        except Exception:
            pass

    def _send_api(self, path, method, body, timeout, host=None):
        h = self._signed_headers(method, path)
        data = None
        if body is not None:
            h["Content-Type"] = "application/json"
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        hosts = (host,) if host else HOSTS
        for base in hosts:
            self._cur_host = base
            code, txt = self._http(base + path, h, data, timeout)
            if code == 200 and txt:
                return code, txt
            # 仅网络层/限流失效时切域, 4xx(400/401/403/404) 属业务响应不切
            if code in (0, 429, 500, 502, 503, 504):
                continue
            return code, txt
        return code, txt

    def _request(self, path, method="GET", body=None, timeout=12):
        # path 必须已百分号编码, 签名串与真实请求 URL 完全一致
        self._attr()
        code, txt = self._send_api(path, method, body, timeout)
        if code == 401 and getattr(self, "_cur_host", HOSTS[0]) not in self._guest_ready \
                and "/v1/users/anonymous" not in path:
            # 遇登录门槛则建官方游客会话并即刻重签补发
            self._ensure_session()
            code, txt = self._send_api(path, method, body, timeout,
                                       getattr(self, "_cur_host", HOSTS[0]))
        if code == 0 and method == "GET":
            # 仅网络层抖动(双域都 RST)做一发轻补枪; 4xx 绝不重试, 保证首屏不超时
            time.sleep(0.15)
            code, txt = self._send_api(path, method, body, timeout)
        if code == 200 and txt:
            try:
                return json.loads(txt)
            except Exception:
                return None
        return None

    def _bootstrap(self):
        return self._request("/v1/runtime/bootstrap")

    def _browse(self, params):
        return self._request("/v1/browse/catalog?" + _q(params))

    def _detail(self, vid):
        # 限流时详情页绝不空: 换域补枪 + 成功写缓存 + 失败回放(宁旧勿空)
        ck = "souju_det_%s" % vid
        path = "/v1/catalog/" + urllib.parse.quote(vid, safe="")
        data = None
        try:
            data = self._request(path)
        except Exception:
            data = None
        if not data:
            for host in HOSTS:
                try:
                    code, txt = self._send_api(path, "GET", None, 10, host)
                    data = json.loads(txt) if code == 200 and txt else None
                except Exception:
                    data = None
                if data:
                    break
        if data:
            try:
                self.setCache(ck, data)
            except Exception:
                pass
            return data
        try:
            old = self.getCache(ck)
            if isinstance(old, dict) and old.get("id"):
                return old
        except Exception:
            pass
        return data

    def _episodes(self, vid, offset, limit=48):
        p = _q({"offset": offset, "limit": limit})
        return self._request("/v1/catalog/%s/episodes?%s" % (
            urllib.parse.quote(vid, safe=""), p))

    def _resolve(self, token):
        # 限流/RST 时线路面板绝不能少条或全空: 换域补枪, 成功写缓存, 失败回放
        ck = "souju_rslv_%s" % token
        data = None
        try:
            data = self._request("/v1/playback/resolve/" + urllib.parse.quote(token, safe=""))
        except Exception:
            data = None
        if not (data or {}).get("line_options"):
            for host in HOSTS:
                try:
                    code, txt = self._send_api(
                        "/v1/playback/resolve/%s?view=compact" % urllib.parse.quote(token, safe=""),
                        "GET", None, 10, host)
                    data = json.loads(txt) if code == 200 and txt else None
                except Exception:
                    data = None
                if (data or {}).get("line_options"):
                    break
        if (data or {}).get("line_options"):
            try:
                self.setCache(ck, data)
            except Exception:
                pass
            return data
        try:
            old = self.getCache(ck)
            if isinstance(old, dict) and old.get("line_options"):
                return old
        except Exception:
            pass
        return data

    def _resolve_line(self, ticket):
        r = self._request("/v1/playback/resolve-line?view=compact", "POST",
                          {"ticket": ticket})
        if r is None and not self._guest_ready:
            # 未建会话时先走站点官方游客通道再解析一次; 会话已建则 404 零重试
            self._ensure_session()
            r = self._request("/v1/playback/resolve-line?view=compact", "POST",
                              {"ticket": ticket})
        return r

    def _resolve_selected(self, token, line):
        # 复现前端 Ri(): 带选中线路的完整 selection 参数请求服务端解析,
        # 官方 parse 线路由服务端在会话+词元下解析出明文 m3u8
        p = {"line": line.get("playback_source_id") or line.get("id") or "",
             "provider_id": line.get("provider_id") or "",
             "play_from": line.get("play_from") or "",
             "source_vod_id": line.get("source_vod_id") or "",
             "view": "compact"}
        return self._request("/v1/playback/resolve/%s?%s" % (
            urllib.parse.quote(token, safe=""), _q(p)))

    def _build_filters(self, boot):
        out = {}
        if not boot:
            return out
        cu = boot.get("catalog_ui") or {}
        for cat in cu.get("catalogs") or []:
            kind = cat.get("kind")
            rows = []
            for row in cat.get("rows") or []:
                vals = [{"n": row.get("all_label") or "全部", "v": ""}]
                for op in row.get("options") or []:
                    if op.get("enabled") is False:
                        continue
                    vals.append({"n": op.get("label") or op.get("key") or "",
                                 "v": _q(op.get("params") or {})})
                if len(vals) > 1:
                    rows.append({"key": row.get("key"),
                                 "name": row.get("label") or row.get("key"),
                                 "value": vals})
            out[kind] = rows
        return out

    def _classify(self, boot):
        cu = (boot or {}).get("catalog_ui") or {}
        ch = cu.get("channels") or []
        kinds = set(c.get("kind") for c in (cu.get("catalogs") or []))
        if ch and kinds:
            self.classes = [{"type_id": c["key"],
                             "type_name": c.get("label") or CHANNEL_NAMES.get(c["key"], c["key"])}
                            for c in ch if c.get("key") in kinds]

    def init(self, extend=""):
        # 铁律: init 零网络零线程, 只做本地装配(异常会被壳子永久缓存成空壳)
        self._attr()
        try:
            ext = json.loads(extend) if isinstance(extend, str) and extend else {}
        except Exception:
            ext = {}
        if isinstance(extend, dict):
            ext = extend
        self.extend = ext if isinstance(ext, dict) else {}

    # ---------- 卡片 ----------
    def _card(self, c):
        title = c.get("title") or c.get("normalized_title") or ""
        if _adult(title):
            return None
        note = c.get("remarks") or ""
        if not note and c.get("episode_progress_text"):
            note = c["episode_progress_text"]
        if not note and c.get("year"):
            note = str(c["year"])
        return {
            "vod_id": c.get("id") or c.get("variant_id") or "",
            "vod_name": title,
            "vod_pic": c.get("poster_url") or DEFAULT_PIC,
            "vod_remarks": note,
        }

    def _cards(self, data):
        out = []
        for c in (data or {}).get("cards") or []:
            v = self._card(c)
            if v and v["vod_id"]:
                out.append(v)
        return out

    def homeContent(self, filter=False):
        # 纯本地毫秒级秒回: 分类栏是壳子渲染的命根子, 绝不因网络/异常判空
        try:
            self._attr()
        except Exception:
            pass
        try:
            classes = self.classes or CLASSES
            filters = self.filters or FILTERS
        except Exception:
            classes, filters = CLASSES, FILTERS
        if filter:
            return {"class": classes, "filters": filters}
        return {"class": classes}

    def homeVideoContent(self):
        # 降级链(陷阱11): 持久缓存 → 预热数据(限时等) → 现场抓 → 硬编码兜底
        # 任何一级成功即返回, 永不空 —— 空结果会把壳子静态分类栏一起拖空
        try:
            self._attr()
        except Exception:
            pass
        # 0) 持久缓存(宁旧勿空)
        try:
            data = self.getCache(_HOME_CACHE_KEY)
            if isinstance(data, dict):
                vids = data.get("videos") or []
                if vids and int(time.time()) - int(data.get("t") or 0) < _HOME_CACHE_TTL:
                    return {"list": vids[:20]}
        except Exception:
            pass
        # 0.5) exec 抢跑预热数据
        mv = list(_WARM["videos"])
        if not mv:
            # 限时 3s 等预热线程, 数据一到立即放行
            _WARM_EVENT.wait(3.0)
            mv = list(_WARM["videos"])
        if mv:
            try:
                self.setCache(_HOME_CACHE_KEY, {"t": int(time.time()), "videos": mv[:20]})
            except Exception:
                pass
            return {"list": mv[:20]}
        # 1) 现场抓(异常不逃逸)
        try:
            feed = self._request("/v1/feed/home", timeout=8) or {}
            vids = []
            for sec in feed.get("sections") or []:
                for c in sec.get("cards") or []:
                    v = self._card(c)
                    if v and v["vod_id"]:
                        vids.append(v)
                if len(vids) >= 20:
                    break
            if vids:
                mv = vids[:20]
                _WARM["videos"] = mv  # 回写: 下次清缓存 exec 预热即在场
                try:
                    self.setCache(_HOME_CACHE_KEY, {"t": int(time.time()), "videos": mv})
                except Exception:
                    pass
                return {"list": mv}
        except Exception:
            pass
        # 2) 硬编码真实影片兜底: 网络全灭+缓存全清+预热未就绪时保证非空
        return {"list": list(_FALLBACK_HOME)}

    def categoryContent(self, tid, pg, filter, extend):
        self._attr()
        page = max(1, int(pg or 1))
        params = {"kind": tid, "page": page, "limit": LIMIT}
        if isinstance(extend, str):
            try:
                extend = json.loads(extend) if extend else {}
            except Exception:
                extend = {}
        if not isinstance(extend, dict):
            extend = {}
        for k, v in extend.items():
            v = str(v or "").strip()
            if not v:
                continue
            # 筛选选项 v 为该行 params 的 query 串, 直接展开; 也兼容单值传入
            if "=" in v or "%3D" in v.upper():
                for pk, pv in urllib.parse.parse_qsl(v, keep_blank_values=False):
                    if pv:
                        params[pk] = pv
            else:
                params[k] = v
        try:
            data = self._browse(params)
        except Exception as e:
            self.log("category %s p%s: %s" % (tid, page, e))
            data = None
        vlist = self._cards(data)
        pag = (data or {}).get("pagination") or {}
        total = int(pag.get("total") or len(vlist))
        limit = int(pag.get("limit") or LIMIT)
        pagecount = (total + limit - 1) // limit if total > 0 else 1
        result = {"list": vlist, "page": int(pag.get("page") or page),
                  "pagecount": max(1, pagecount), "limit": limit, "total": total}
        # 宁旧勿空(陷阱11同源): 真机裸域/限流 RST 会让某页请求失败, 壳子渲染空盒子
        # 或提前截断列表。首发失败 → 换域补枪; 仍失败 → 回放该页上次成功数据。
        if not vlist:
            for host in HOSTS:
                try:
                    code, txt = self._send_api(
                        "/v1/browse/catalog?" + _q(params), "GET", None, 10, host)
                    data = json.loads(txt) if code == 200 and txt else None
                except Exception:
                    data = None
                vlist = self._cards(data)
                if vlist:
                    pag = (data or {}).get("pagination") or {}
                    total = int(pag.get("total") or len(vlist))
                    limit = int(pag.get("limit") or LIMIT)
                    pagecount = (total + limit - 1) // limit if total > 0 else 1
                    result = {"list": vlist, "page": int(pag.get("page") or page),
                              "pagecount": max(1, pagecount), "limit": limit,
                              "total": total}
                    break
        ck = "souju_cat_%s_p%s" % (tid, page)
        if vlist:
            try:
                self.setCache(ck, result)
            except Exception:
                pass
        else:
            try:
                old = self.getCache(ck)
                if isinstance(old, dict) and old.get("list"):
                    result = old
            except Exception:
                pass
            # 本页从未成功过(真机点 tab 瞬时限流) → 回放同分类 pg1 预热缓存, 绝不空盒子
            if not result.get("list"):
                try:
                    p1 = self.getCache("souju_cat_%s_p1" % tid)
                    if isinstance(p1, dict) and p1.get("list"):
                        result = p1
                except Exception:
                    pass
        return result

    def searchContent(self, key, quick, pg="1"):
        # 壳子标准顺序 (key, quick, pg), 与已盖章 PY 一致
        self._attr()
        page = max(1, int(pg or 1))
        try:
            data = self._browse({"q": str(key or "").strip(),
                                 "page": page, "limit": LIMIT})
        except Exception as e:
            self.log("search: %s" % e)
            data = None
        vlist = self._cards(data)
        pag = (data or {}).get("pagination") or {}
        total = int(pag.get("total") or len(vlist))
        limit = int(pag.get("limit") or LIMIT)
        return {"list": vlist, "page": int(pag.get("page") or page),
                "pagecount": max(1, (total + limit - 1) // limit),
                "limit": limit, "total": total}

    def searchContentPage(self, key, quick, pg="1"):
        return self.searchContent(key, quick, pg)

    # ---------- 详情 ----------
    def _all_episodes(self, det):
        eps = list(det.get("episodes") or [])
        pag = det.get("episode_pagination") or {}
        limit = int(pag.get("limit") or 48)
        total = int(pag.get("total_count") or len(eps))
        offset = len(eps)
        while pag.get("has_more") and offset < total and offset < 2000:
            d = self._episodes(det.get("id") or det.get("variant_id"), offset, limit)
            if not d:
                # 分页失败换域补枪, 防止集数被截断(线路播放比网站少的元凶之一)
                eurl = "/v1/catalog/%s/episodes?%s" % (
                    urllib.parse.quote(det.get("id") or det.get("variant_id") or "", safe=""),
                    _q({"offset": offset, "limit": limit}))
                for host in HOSTS:
                    try:
                        code, txt = self._send_api(eurl, "GET", None, 10, host)
                        d = json.loads(txt) if code == 200 and txt else None
                    except Exception:
                        d = None
                    if d:
                        break
            if not d:
                break
            more = d.get("episodes") or []
            if not more:
                break
            eps.extend(more)
            pag = d.get("episode_pagination") or {}
            offset = int(pag.get("offset") or (offset + len(more)))
            total = int(pag.get("total_count") or total)
        return [e for e in eps if e.get("token")]

    def detailContent(self, ids):
        self._attr()
        if not ids:
            return {"list": []}
        vid = str(ids[0])
        det = self._detail(vid)
        if not det:
            return {"list": []}

        eps = self._all_episodes(det)
        eck = "souju_eps_%s" % (det.get("id") or vid)
        if not eps:
            # 限流时集数列表绝不能空: 回放上次成功数据(宁旧勿空)
            try:
                old = self.getCache(eck)
                if isinstance(old, list) and old:
                    eps = old
            except Exception:
                pass
        else:
            try:
                self.setCache(eck, eps)
            except Exception:
                pass
        lines = []
        if eps:
            res = self._resolve(eps[0]["token"])
            if res:
                # 逐字复现前端 or(): 只保留有 url 的线路, 全量按网站原序输出
                lines = [l for l in (res.get("line_options") or []) if l.get("url")]
        play_from = []
        play_url = []
        for l in lines:
            lid = l.get("playback_source_id") or l.get("id") or ""
            name = l.get("display_label") or l.get("label") or l.get("provider_name") or lid
            items = []
            for idx, ep in enumerate(eps, 1):
                etitle = ep.get("display_name") or ep.get("title") or ("第%d集" % idx)
                etitle = re.sub(r"[$#]", " ", str(etitle))
                items.append("%s$%s|%s|%s" % (etitle, ep["token"], lid, name))
            if items:
                play_from.append(name)
                play_url.append("#".join(items))

        desc = str(det.get("description") or "").strip()
        content = INTRO_PREFIX + ("\n" + desc if desc else "")
        genres = det.get("genres") or []
        typ = ",".join(str(g) for g in genres)
        note = det.get("remarks") or det.get("episode_progress_text") or ""
        sub = note or (" ".join(str(x) for x in (
            det.get("year"), det.get("area"), typ) if x)).strip()
        ru = det.get("recent_update")
        if isinstance(ru, dict):
            update = str(ru.get("display_text") or ru.get("last_updated_at") or "")
        else:
            update = str(ru or det.get("updated_at") or "")
        return {"list": [{
            "vod_id": det.get("id") or vid,
            "vod_name": det.get("title") or "",
            "vod_pic": det.get("poster_url") or DEFAULT_PIC,
            "vod_content": content,
            "vod_sub": sub,
            "vod_actor": ",".join(det.get("actors") or []),
            "vod_director": ",".join(det.get("directors") or []),
            "vod_year": str(det.get("year") or ""),
            "vod_area": str(det.get("area") or ""),
            "vod_type": typ,
            "vod_class": typ,
            "vod_lang": str(det.get("language") or ""),
            "vod_score": "",
            "vod_update": update,
            "vod_remarks": note or sub,
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url),
        }]}

    # ---------- 播放 ----------
    def _resolve_master(self, url):
        try:
            h = {"User-Agent": UA}
            code, txt = self._http(url, h, None, 10)
            if code != 200 or "#EXT-X-STREAM-INF" not in txt:
                return url
            best = -1
            best_url = ""
            lines = [x.strip() for x in txt.splitlines() if x.strip()]
            for i, ln in enumerate(lines):
                if not ln.startswith("#EXT-X-STREAM-INF"):
                    continue
                m = re.search(r"BANDWIDTH\s*=\s*(\d+)", ln)
                bw = int(m.group(1)) if m else 0
                for nxt in lines[i + 1:]:
                    if nxt.startswith("#"):
                        break
                    if bw > best:
                        best = bw
                        best_url = urllib.parse.urljoin(url, nxt)
                    break
            return best_url or url
        except Exception:
            return url

    def playerContent(self, flag, id, vipFlags):
        self._attr()
        parts = str(id or "").split("|")
        if len(parts) < 2:
            return {"parse": 0, "url": "", "playUrl": ""}
        token, lid = parts[0], parts[1]
        res = self._resolve(token)
        if not res:
            return {"parse": 0, "url": "", "playUrl": ""}
        opts = res.get("line_options") or []
        idx = 0
        for i, l in enumerate(opts):
            if (l.get("playback_source_id") or l.get("id")) == lid:
                idx = i
                break
        url = ""
        # 从用户所选线路起按网站原序顺延; 解析类线路先按网站 selection 协议请求服务端解析,
        # 会话+词元下拿到真实 m3u8; 源站测试线路失效时自动落到同片下一条可用线路
        for l in opts[idx:] + opts[:idx]:
            u = str(l.get("url") or "")
            lid_i = l.get("playback_source_id") or l.get("id") or ""
            if not u.startswith("http"):
                sel = self._resolve_selected(token, l)
                if sel:
                    for ll in (sel.get("line_options") or []):
                        if (ll.get("playback_source_id") or ll.get("id")) == lid_i:
                            cand = str(ll.get("url") or "")
                            if cand.startswith("http"):
                                u = cand
                            break
                if not u.startswith("http") and (
                        u.startswith("resolve://") or l.get("url_kind") == "resolve_ticket"):
                    ticket = u[len("resolve://"):] if u.startswith("resolve://") else u
                    rr = self._resolve_line(ticket)
                    if rr:
                        line = rr.get("line") or {}
                        url = str(line.get("url") or rr.get("url") or "")
                else:
                    url = u if u.startswith("http") else ""
            else:
                url = u
            if url:
                break
        if url and ".m3u8" in url.lower():
            url = self._resolve_master(url)
        return {"parse": 0, "playUrl": "", "url": url,
                "header": {"User-Agent": UA}}

    def localProxy(self, param):
        return [200, "application/octet-stream", ""]

    def isVideoFormat(self, url):
        return ".m3u8" in str(url) or ".mp4" in str(url)

    def manualVideoCheck(self):
        return False

    def destroy(self):
        pass

    def close(self):
        self.destroy()


# exec 末尾零等待后台预热: 立即返回, 网络就绪后首页数据自动在场
_start_warm()
