# coding=utf-8
"""
美丽影视 www.meili51.cn | TVBox Python 爬虫 

站点形态:
  MacCMS + HDZ8 / Nightfall 静态模板, 全部页面 HTML 直出, 无验证码/JS盾/签名接口。
  - 首页       /                                                              (43 张去重卡片)
  - 分类       /vodtype/<tid>.html, 第N页 /vodtype/<tid>-<N>.html            (24 卡/页)
  - 筛选       /vodshow/<12段>.html (首屏入口), 翻页 canonical:
               /vodtype/<tid>-<page>/area/<area>/lang/<lang>/year/<year>.html
               12 段槽位 = [tid, area, '', '', lang, '', '', '', '', '', '', year]
               分类行 /vodtype/<subtid>... 把 tid 换成子类 tid
  - 题材聚合   /genre/<slug>.html, 第N页 /genre/<slug>-<N>.html               (36 卡/页, 独立总数)
  - 搜索       /vodsearch/<urlencode(kw)>----------<page>---.html             (14 段, 24 卡/页)
  - 详情       /voddetail/<vid>.html
  - 播放       /vodplay/<vid>-<sid>-<nid>.html

分类（站点导航 + /vod/index.html 官方分类索引原序, 共 7 类）:
  电影 2 / 电视剧 3 / 动漫 5 / 综艺 4 / 短剧 1 / 体育赛事 19 / AI制作 20
  (顶部导航 6 类 + 首页 AI制作 板块及分类索引中的 AI制作)

筛选面板（每类 5 行, 站点 DOM 原序）:
  分类(class) / 地区(area) / 年份(year) / 题材(genre) / 语言(lang)
  选项文字、slug、顺序均取自各分类页 section.filters; 折叠 details.chip-more 内选项一并读取。
  分类行站点 DOM 把「全部」排最后; TVBox 筛选默认选中首项, 为避免首屏误筛成第一个子类,
  仅把「全部」value="" 提到首位, 其余子类顺序不变。题材行为站内全局 /genre 路由, 选中时
  与站点点击行为一致跳题材聚合页, 数量取该页真实显示总数。

卡片:
  article.film-card -> a.poster[href=/voddetail/<vid>.html] + img[src] + .film-status 角标
  + h3>a 片名; 全站列表/搜索/首页共用, 按 vod_id 去重保序。

详情:
  h1 片名; .detail-poster img 封面; .detail-subtitle 别名; .nf-dateupdate 更新时间;
  .score-badge 豆瓣评分; 第一个 .chip-nav 为 分类/年份/地区/语言/状态(span.accent);
  SAME TAG 板块的 .chip-nav 为题材标签; dl.credits 逐项读 导演/演员/语言;
  section.story p 为完整简介, 空只回固定前缀; 简介强制 INTRO_PREFIX。
  副标题 = 别名 + 更新时间 (TVBox 无独立更新时间键, 按契约并入 vod_subtitle)。
  vod_class = 主分类 + 同题材标签去重逗号拼接 (完整保留详情页展示信息)。

线路与播放 (V2 强BOSS修正):
  站点详情页 nav.line-tabs 只有「智能线路 / 高速播放器」两个播放入口, 但「高速播放器」是
  jlplayer iframe(/s/<hash>), 其内嵌播放器线路菜单(截图原样)才是真正线路层:
    share-boot.sources[] 原序: smart(智能线路), line1(线路1) ... lineN(线路N)
    每条 source 带 id/label/url; 不同影片线路数不同(2~7 条不等), 一律以该片实际 sources 为准。
  V2 详情直接取第一集 sid2 播放页 -> player_aaaa.url -> /s/<hash> -> share-boot.sources,
  vod_play_from 按 sources 原序与 label 逐条落成 TVBox 线路(智能线路,线路1,线路2,...);
  每条线路的每一集 token = "source_id|/vodplay/<vid>-2-<nid>.html";
  playerContent 按 source_id 精确解析该 source 的 m3u8(绝不回落到其它线路):
    smart -> .../public/playback/<hash>/smart.m3u8
    lineN -> .../public/playback/<hash>/lines/lineN.m3u8 (部分片源会 302 到外部 CDN, 取最终地址)
  直链可能是媒体 m3u8 或 master m3u8; master 解析首条可访问子流并绝对化。AES-128 KEY 由内核处理。
  实测教训: jimaoys CDN 只认 Chrome UA, 带站内 Referer 会 403 access_denied; 94 等单节点会
  临时 403/503, 78-99 节点互为镜像, 失败自动轮换同 path 其它节点(不把坏节点当死链);
  外链 /s/<hash> 同样轮换; 直链 header 只回 {"User-Agent": UA}。
  任何一步异常 -> parse:1 回播放页交壳子嗅探, 绝不冒泡到 Java 侧。

成人片/伦理片剔除 (V2 无条件合规):
  站点三个成人子分类: 电影/伦理片(39)、电影/写真热舞(40)、短剧/擦边短剧(66)。
  - 筛选面板分类行删除这三项(兜底与运行时解析两侧同时剔除); 直达 tid 39/40/66 返回空。
  - 全站首页、分类、筛选、题材、搜索统一按「三子分类全量 ID 快照(10242 个, zlib+base64 内嵌)
    + 三子分类最新页后台增量刷新 ID」精确过滤; 严禁标题关键词猜测(V2.1 修正: 只认站点成人子分类 ID,
    避免"蓝色情人节"含"色情"、"神偷情贼"含"偷情"、"熟女镇"等正常片被误杀);
    详情页按站点 chip 分类 + 成人 ID 双重拦截。
  - 父分类(电影 2 / 短剧 1)展示总数实时扣除对应成人子分类标题显示总数:
    电影 clean = 站点标题总数 - 伦理片标题总数 - 写真热舞标题总数(每次现抓, 45s 缓存);
    短剧 clean = 站点标题总数 - 擦边短剧标题总数。
  - 父分类带地区/年份/语言筛选时: 原始总数按尾页实抓, 再实时扣除成人子分类同条件总数(并行抓取)。

数量实时:
  每次 categoryContent/searchContent 都现抓当前页; 实时总数/成人扣除缓存 TTL 45 秒。
  分类/题材页若标题带站点显示总数(共N部 / （N部）) -> total 取站点显示数(父类再扣成人子类);
  筛选页/搜索页无显示总数 -> pagecount 取分页条「第 x / N 页」, 尾页现抓卡片数,
  total=(pagecount-1)*每页数+尾页数(父类再扣成人同条件总数)。网站更新后页数/尾页/显示数均实时同步。

脚本文件名: spider_meili51.py (交付 api 链接须含 .py 后缀, 满足壳子 isPy 判定)
"""
import re
import sys
import json
import time
import base64
import zlib
import threading
import urllib.parse
import html as _html

sys.path.append('..')

try:
    from base.spider import Spider as _BaseSpider
except ImportError:
    try:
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
                timeout = kw.pop('timeout', 20)
                r = self._sess.get(url, headers=headers, timeout=timeout, **kw)
                r.encoding = 'utf-8'
                return r

            def log(self, *a, **kw):
                try:
                    print("[meili51]", *a)
                except Exception:
                    pass

        Spider = _BaseSpider
    except Exception:
        class _BaseSpider:
            def fetch(self, *a, **kw):
                return None

            def log(self, *a, **kw):
                pass

        Spider = _BaseSpider


HOST = "https://www.meili51.cn"
NAME = "美丽影视"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")
DEFAULT_PIC = HOST + "/template/hdz8/assets/mark.svg"

INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"

# ===================== 成人片/伦理片剔除（无条件） =====================
# 站点子分类: 电影/伦理片 39、电影/写真热舞 40、短剧/擦边短剧 66
ADULT_TIDS = ("39", "40", "66")
ADULT_NAMES = ("伦理片", "写真热舞", "擦边短剧")
# 父分类 -> 需要从父分类展示总数中实时扣除的成人子分类
ADULT_RELATED = {"2": ("39", "40"), "1": ("66",)}

# 严格按站点归属剔除：只认三个成人子分类的全量 ID 快照 + 最新页增量 ID。
# 不做标题关键词猜测（"蓝色情人节"含"色情"、"神偷情贼"含"偷情"、"熟女镇"等都会误杀正常片）。
ADULT_TITLE_FILTER = False

# 三子分类全量视频 ID 快照（zlib+base64，10242 个；运行时再从三子分类最新页增量刷新）
_ADULT_ID_BLOB = "eNo8nQmy3CAMBa+SIwyg9f4XC+K1f1KVjm0kMAixmlnpcdL+rcd4tN3i4dqW6EcMiJxViv179N8W10eF983zhOVii/FLWGIqHWm6n6FwWUpPmfSXcx2wnlz+zEXpz7VNPBuG6Fwjt5fCbTuwRKU3j/InzURX/qSj5/4VS/p5nwzCp94zMxW+lD9ZW3oqFL6S+6VwrfTUT+msn/L7ckGet0GHCZ/eWr+P0rPWDx6o8GtzrXy7RO4syHND3rhv6HXuO9el8Nuk78g+6nzXoXCm8i5DHru7DKjn2EOl8qeyJV8roMKVyq/KDRJO9nJJeOIvlfM1I8m37PnSoMI3+dCHa+V3/5S/vRTfpcOACQkXP3hgi7KPS8mfI9qRnCFneo9LxWfIGenx3w8qXpf9txvPSY+r/rc34Z9dxe+sEnc+5rOHS9fz4r7yd/jCX7NY4qvHl68+xMqXj7H3s7/LZ/exbb/n25dDrp/dX4bCxyuPS57H8yuX8dKxy6S/lb7zO1B6jvzCMMQvXD25szLFfvEc0nf2aTEkv1P3j97jWInK58tXLy6d++iPpXTEUfyp9zgVG77w9nv2ECb/dN3ys7vrlvX+dv8j9oEJX/5fs4Bb4UPva/lzqOe5ua9yNMr1UnpT6b5U+CL+Qr6eH7hu/wdV3i6/Ms1AwhJVPpcOea739v3s8zIVnvz1swwq/EFfhu6X7PWaR4nKn/i9dmKaFZ6/9ipiSd81lKf/umexZb/RKfmW3vzpvfO34PNzkUvhLhVuvXoXtx3Rc+wnt/IzT7/8Tvmxad5E7HksVzzcJ3z+FE/KHi5f+m/xHPhdK3x9z91hicqvbJVftv8g18/fRP2e34zrRkNU/a29odJdW/ZRW3ZYR+mso3hvM21Q+kz1qqjP11+6qPT2lt/oo/Jok74O0/1Uvnaq3l9yX/nV+YWTXXU9v3up9HfLnro3PNxXPnS/9vfy+dGhQ+7rfbufn7yl8tI/LNji4vlacMMDkXvlPkyIniBci6pHl8ceN+FOSL+l9BnpCtPzCDFTegq5Wkpn7R9c0GBAwh/CHcKdDdFLuuo4/OSIx5A35A15Q86QM8I74Rz9jr5AjvypQC5IbyRETxJvoi+R//IjiZ/8q0Q+iS/RU+gp9BTyhXwRfyFfyFMe8k9D5Bq5Jt5GvpHvT17x9+8HFzzQoPQ09taUZz9/keuncli/Vy9zqX273WLl76VBhyHKvi4JF4SL73lC6d/JfeXfkn+93W3Z/1I/Yqjn53BNvEflvEz2tIx0GOlV+3a77dxX/+V6Bdn5/qm8t/rBQ4cBE7507aX83Muh0n+rl8Itldsmny4Vz5Yd7U24o/Lf8ldDPVc/7VJ2tY30OOlx0hPIBekJ5EPlfGnQYUC9Ryzkk3CNHPmQ8i+XSr/6cXdYo/zc2NfGnnZvybfK55JwRjjjuRGe/OnX38kjfz50GKLy43LBDQ9ETvX69rtevMdUf4/6k3lcdn58w+fvhwrvzv0vvOrtSeXrUT/0knBJOkv5epmwoPSU8vlywQ0PRE75e/CbB/9w8A8H/3DwDwf/cPADh3p/KJdDvb7c8ECDAZHbyJE/vZHbyJ2PSk8bzxWvqT93Kb9sGgcOU1Q7cMnz145eqn6YxjXD71p6V6KHeLbey/AHdtBzVF/MZGe3uySG7OIyYMKC0hvyA5cLboge0hGJvkQf8UaiL9FX6Cv0FfoKfYW+Ql+hr9BX6Cv0NfoafY2eRk+jp9HT6Gn0kH/qFw4X3PBAgw4DJiyIvoU+yiUX+hb6FvoW+hb6FvoW+hb6Nvo2+jb6Nvqwq+sJIfqws8QucqPvoO+g56DnoAd7TOxI/cIheg56DD2GHiO8Ed4Ib4R3wjvv4cg58TvxO/E7+hx91IcM5AP5QD6Qx74T+8745EkHdp3Yb2KPiR0m9pbYWWJniZ3Rf7DGTvD3vmRfrnH5peq9b7335YIbHmjwC4+eRC4Jn4RPwifhi/BFvKoHd5z3MaGeH9nLZYiyg0vCH56f7znyKv9L9Kj8LxdEj6HH0EM+HEOfoc/QZ+gjnw75dMinQz4d8ol+ziX6yC/6PZfoC/QF+gJ9gb5AX6AvCUd+H/L7kN8n0Z/oL/QXckX4Inyht0gn5XQKPZTXafQ0ehq5Rg67Oo2c/JbTT3LNEw0PNOhQeuwQjvI2ypt+otv5wiVUfBZcx3dN/Ngn/Qo38s3INyPfGFddoj/RR37SH7ndDvSRj0Y+Gvlo5KORj0Y+Ml67JB1NOqgH1ughX418pR/sTn3wzTX55KTDiUfzQDOBrvTS7jj+3fHvjl91/Krjd243Snro/zjjSKef44W9Mg7xJlyTnqb+NHbf2C/9dtd4+3pJ2UfQHw/6DaH54+HLv9A80dBgwBJVj0PzdMk8z0z0QeVXaD5/JvIWDMh9g6rPQX0N7D9M+Rem9isMvdhhmPxMYH+B3QV2F9gP6yVDrtVuhvOeznu6cc37uX33Fb/mbW/rIX9zGVDp0Xz5TPSI9GuDcf7tziTkmvQzXg/ajdD80VDyzXu13msmMkTJ3+6Gi8V9xZ+Mx2634wcPfOm/3YcSZQdJO3K7Bbp/ZNeJn0utYw2l96ge3Q6knlP/k3IYR/ZI/zCpH2ORj/T/k/mO1Hzgva33LsY5d9hQYvI8uZZfuNT1Ur/rDh9CRH4Rbqt9KdqH0rzkTOdtaFD6QnZbpLsYh9xmfYnBtepbk77LDR2GWDyX37rDC8nTzjfteVMOTXveW/6paZf7qHzblI8dyuem39Kl8r5cMGBCyeFvmnHWJfKL8PJDzXxWM5/VzGddIke6sPNm3qqZr7rk+SF+Qw/5WOQD81WtedbhFx69RjocOSd+R5581LxsMj95GcQXyAVylF9Rfsx3NfNdzXxXa91wSPyJPsqpvnynnJnfaua3mvmtLsqd8WozXm3Gq814tZnHauaxmnmsZvzazGM18wvNeLYZzzb90GYeq+mHXiYsiBx2wDi4GQc3499m/HuJPHbBeLgZD3fzPv3s81rhs4drhQu+cEMTneuXb5fvveunea/LlJ7N/fOTHq27XWtOhZPdjBt44Zf8x+V7n8tXzsOCPH/lOCRcEu6V59BhwIToSfQUekp6Fs9J91L9vd5jL7ihnh/iM+4b97Vf4PL84IKEO4Q7DpVOrX9c90d4jw0PdKjwcT4mVLxhBxqUXHI//64T6r01jquV5Ge9fsv1Hq/+Xio9W+u3l8/+i3XLy2ePwwO5v7l+/uZS+XDJfeXDVv+kNvm9Na65JLz6Ibc5QJ/6pZet8JrfulR+bc1D1M7++N53y89eqtx2EU9thwEL6j00bzVEjvRrnn+IPO8hfzgkXvKxHD2kV/5wiJyjj3zW/PpNBfnavHfr/c5P+Xx+m+s3T3Cp9N5hI2yFU//hUvouXzxH61T3bVTuR+OMYcKC0mOL8KqvR/2+4YEG0bfQt9BHum2jZ6Nno4f30XrZED0bPbyn+pdD9PG+1LtDvTvUu6Px0RB9Bz0HPYa8IW/IG3KGnJEOI15HzpFz5Jx4HTlHzonXidfRE8gH8oF8IB/IBXJJvIlcIpfIJelO5JP4Ez356SH+Ql+hr9CHvWkcN0Rfoa/QV+gr9DX6VE/v8F/hnHQ76XPS5cQb2E/w3sF7a75vKP2J3SZ2mujX/NMlchq3XRJvkl9JfiXx4h+O+mHFvHcx713Mexfz3MU89zAg4bDrwq7xMwc/c/Azp7Bj/M3B3zBPPkQeO8bvHPzOwe8c9deG6MOetd54iV0Xdl3YNf7q0B6fwr7xXwf/ddSfG6IPO8d/HfzXwX8d/Ncp7L2w98LeCzsv7Lywc/XrhsgH8pRjxSdPOijPojyL8izsv7Cvwv4LOyvsv7D/wv4L+6/PHrD/wv4L+y/svrD3wt4Le69GrpFr5Bq5Jn7subDnxv4a+1M/cOgwIOHxw40fbuyS9oL1kCHy2Gnjhxt7bfxxY7eN3Tb+uPHHjR039tvYb2O/jf02dtvYbWO3jd029trYaWOnjZ02dtrYaWOnjZ02dtrYaWOnjZ02dtrYaWOnjZ02dtrYaWOnjZ02dtr45Q7Shd02dtvYbWO3jb029trYa2OnjZ02dtrYZ2OfjV02dtnYY2OHjf01/rfxu11feNKLHTZ+l/79JenFHrVPb0i6scuWXZrmLYr1r6FBhykunssujH650S83+uVGv9zolxv9cKMffolcIVfIFXL1yZE+va9p/+cQPXpf036RIfoafY2+7z1V/0zzLsMFNzzQoEPpWYtw5IP2Uw0J59znvTbyG3nN213K/myTT5v3pB9smncbSp/mu4dKP/0bo59i9EOMfoLRLpv26V4vT3q1Llis/xXrbMV6UrEuVKz/FOspxXpKsZ4yVDjaSdO68FDpop0x/Lzh3w2/bvhTw38Z9d6ov0Z9NOqjUf+M+ubaN3Rbp4+qZ5cHGtRz7W++lJ351vuwTlKsK8x0k65dfsMZnznjDaffci8dBnzv44y/nHGIkz+ueZpi3njI88190kE76rSjTnvmtFdOO+WadyjHLzv+Jahv7Pe7ra/0BXYUWh8p5nEr6C8G48X8qR1I7U+8ravSnYyHk/HapcOAhN+EV78mNb883BD5g/xBXvmXmn++NOSNeA05I7wRztHv6HfCO/qd8E76gvBBuEBvEE72lYwnkn56Mh5P7UO5lL0n9Yp9jEPJB/kY5JfmWYcKp/XqSq0rD7lPfibvTz1MrcNeK7CPCxp0GDBhwRY/PY687LuYhyntPxmiJ9CTyCVySfgkftlRMW9wu8kKt+Vn2T85VDq0nnp7W+qPldbjhgmVbif9TroZ/18eqPj13cFsc+da9aMoj9K+4KHiC/V7ivK5JDzpjI0c6Q3yKUiv9kUM0VPoKfTwHvjJop9e9CuKfkTRfjflcpmi8rlpJ1v7ioe6v5Su1nr1bMuH8iNNPWqtr95eqepRM75txrWt7w6uN9kfJecqx9s9eulv7Te/5D7jNOaZi3nm4Xe/oPQxDmE+uZhPHjpEnvQwDmFe+ZL8YTzC/HIxv1zMKxfzysW8cjGvXMwjF/PIxfxxMX9czB8X88dD5JJ4kngSPYmeJL5EX6Iv0VfoK/SRn4wzmnEG88/F/HMx/1zMPw/Rh71o39QQfY2+Rl+jr9HX6Gv0qR/EfPRwwwMNOgyYsCB6sE/GJ8xTD9G30IedMj5h3rqYry7mq4fo2cht5LAvxiHsZ748yB3iPcgd5A7xUT8YjzTjkabf0YwbWv3nO0p77dds1zbx5ePNtWefN9d4rnnOYYjOdRpM2GIh9+xhyPNCb/O8kX/lOUQ/6dj9hZdeze8NF9xQ6VF7frkNJizI84Me3k/7QS5Teozw8ifXSnh/rdcOHUq/vgsZLrgh4dHvFvCTK6h0qR0YosfRQ3475ST/NUSfo8/R5+gL9AX6An2BvkBfoC/QF+gL9AX6En2JvkQf+ebYg76XG6Iv0YN9eKGnRe2DvVwKp/ZqmPC7L/nADrVeMMugyJPPQf4G+RnkZ5BvwXsE7xG8R/AewXsEdh2kP0i/2sHrLY7kkvJP4k/iV72+3uP5l2adZpo73de61KX0LO2bHJooO136vm7YourVOsq3K65w6hdeL6R6srCX5d992Qv7qy9Vr5b2I89naR/1XPOLww0VPlVPV/F+aueulyP9Gu80+7SbfdnX6ym9e8m+tvZ/NPuxe+MPNvV+a1w45Lr0/BD+9Hf90rM1T3+pdG/y4dJgQMWv/cbNvu1mX3azrnK9r/wJ+6CvF9b7sj4xfOk66v/dbsk+0MTgOniu9z6k93b7Ja9+3CV6scejftf16novvisbJpS89mMOFzyQ54fnB30H+fM9b9EIZ+iRHzsa9w2RN9JjpIf3UH/+0tHj6HH0OOHqI+FVnkffoTXzhc08XjOP06bvKdu2yo99xpfK78uCLeq9jXbMaMcukVc7Ywc92p84NOgwoPRjZ6Z1oDbs61LxOs+17+dS5WHYGft7m/29zX7eZt9us2/20rhv3Ff+st/zkniwU/8p3f5TfrvGPbf1l/259ts0+zXns1E9x05d+02HCpeqv651g3bNgww3NEg4ldd9zScfpCO0vnQpuwitLzX7oJrvwy+VzlD/eyg5/HXgr4P6EfjrwF+H5n2G6EvkC/lCvpAv5Au5It5CvpBvwjfxNOGb9DZystOgfIPyDY2HhwcalH7tzx4SbvFc+RrU99C+6qHi1bjiUv4xNE/SqXnOSz3Pn/oDqX0Izb6tIc+VD0l7xHf0Q8npe/D5TE/XW+lPzf9dql6l5v+G3/2ACQuixwhv3Jd9pPYZD5fYXPd3vSHyTXxNfE18jV7STf8x6Tcm/cakHZ0PWmDAhMgv5FUPUt8/DdGz0LPQs9Cz0CP/wbzTJfmt/QLNPFQzD9XMQzXzUM081BA9Gz0HPQc9h3RRLodyOZTLoVwO5XIol0O5HMpb+6iH6DP0UW70m5m3GqKP8tQ81iXlqvmsZj6rmc8aos/R5+hz9Dn6sGPto27mu4boC/QF+gJ9gb5AH/VA883zmSn6sDfttx6ij3p1qDf0Q1LzjJ30R/Jgl9qfOCQ8dniwQ8MOtU/6kvwwwjt2RL+f+blO/EzSv+Q74eZ8iU6Nszsbe8MPp9ZFuvDHl0+uNN/SnPPQzG91UX+L+lrU19m4AqWP+lqM+wr74TvhoeTJv9I+oZkWUTjNP860h8IzfirGQ8yLNfNiM/1RkOfK99J3dkO9F+OF0j6imf5QOH0vM1Q6NF8w0wwJv2vpb9JJPra+t5zpgRfudpxffjR+r/VdZbf2b1xq/NCktxk/NeOnZvzUjJ+a8VMzfuL8hqH0hOpz0261vktp9l/O58wL8ry++wETKj1a9xgi18jJTtnHOTxQ8WmeqtnH2Mwndb9+Wv3mj5i6fvXk8n0HOZxyeXTRdf+Vy9BgfpSe9x3e7NJVPOudA/CYUPefn7x8+2mGR/ffd5uXr79yO5vP/h8P/O4HTFiwxf2DyG/kx28/Ir+R38hv5A/yB/mzReO+cd/QZ6TL0GvoM/Q5co6co690f5OerXK44yTJv307w9zwQIOSM/S8/u2QfHPyzck3J9+cfPG9IeHIH9+EJ3+c/HHyx8kfJ3+c/HnzMI/oOcR30HPQQz46+ebkm5Nfrz4OS/dfv3JYCv/GJ7PtU+95uwswWyyuFf68ebNH5Frh3jrBMBXujXeHhN88f/Nnl0fvof1mjwG5r3pwYkHZ4UmVi8ZRl69/ftnE2ypHrcfPKssy0RPq/lL9M+qFxlHDw7Xy37by147sxt4+r8cDDboo+zHKReu2jxseKLnW+2s9dKj88Z/yy3+yT62HPjosUeVzucX+Qd3fyrfLDQMmLNii7FHfNz0qPOWj75hqpucM6n6QjqjvWnpT9cZT9cFT9cGTdCTpePu/hvJbnrx/FteNnOxO66+PDgNKX/EedQh3vvvIG89VLl6qP/7awbruW/4jzkfla5jsL0x+ON73TI+6fuPj4VJ4V3mF8zzkHyKU/gilO2J/z6U/lP6Iw/PDfeO+7OpyQ/QaevU+EYY86Q1Dj6PH0ePocfQ4ehw9jh5Hj+rRJfoCfYGeQE8gH8gH8oF8IJ/IJXJJ/IXeIp313UdvoZdyCsopmvCN3kZvI0+5BeWSsneNYx83PNCgw4AFFX9S7rnQs9Cz0LPQs9Cz0LNIx0LfQt9GH3ZDPQrqUVB/Ijdyh3CHcIdw2FGeLxz6sZ/EbhK7oV+i8+sekcN+EvtJ7Cexn8R+qM+R2E9iP4n9JPaT2A/1PVL+NIryeetUQ+wHv54/5be+q5pVbPm/pJ5lKB8S+0zyP/EvWUpHNvdb5ZCt+pet/ND6/FDpraNyq6PyqqP8LPoXRb+rXOU+G1dEtatFe15u3Fd+ar37MmRXFXrvwi8U9loh/1f4sSrZfbXsrVp200vloPPb5nQ9paOP7KmP2oM+sqs+sqt+6/aPT3/T72nS3S57ulQ8rnJrD8KrHjftttaHHx2GqHLR+u7jggciF8gFcvUxIfEU+hp9qvdaT31ETyPfyDfy6sfo+57HBTc80GHAhAXRs5BfyKveN+19Y29aN31EjvLpjTzl1Bu5TfhNfAc9h/uH+4a8kW7yvY1wRnxOfE482E076cV+2pGnnDoI//J76Tyo+Rzo94MbGgyYsMVF+JdfQ+Se3V26wr/zoi4Pet7338PWfUPf2wf1KLm3D/5R953wak/nM6UNFS5Jt/z+UHLyX/OZkvS+8ed8jmTS8/ZFz2mUL//uW7z8v2/x2vHLZ++Xz64vlY5lev/19nE8Pv13eKPn6mfdUdpWOLXDQ4VLve9SPbqjNqVP5wkNMyD3X7/+jupUTvvtF33c8IXflAPjxcU48TK4Rs9S/m31H5e+F3o80CHP7QcX5Lnee7/50UfCO+Gd8I5+R39wX/m63/z/I/oCfYG+RF+iJ9GTyCfpSeQT+SKeQq6QK+IrwtcXnvia+Br5VjxH9rXP77suKLkju9hH9WIfykHtzzAgcgu5jZxLr1Guhtz7bueR+7InnfP0qOfY33b0OuXplKfGo3PsFuGwg6D8qVc7Saf6KZcHGvftu5Ye9feXvv+az/qe31w3u46oenx+yvfzU76fn/L9YD9nq36dN588dMnhJ85bn7oM2Y3OTxrKPvS9x2PCgpLX+GLpO49Hwh/Cq97qu4k5ZVb67Kfwlym+9m0Z6dc+5ceA3/0WZRdGvdS+5ceEhF+E34RXuV9uiPxGfhMv6dR8zhB9G30HfQd9vM866DvoO+g76ON910HfQZ+hz9Bn6DP0yY5tk+5Nuvf+7geU3k36NunDH9kmHfgfw//YJr5NfNvQa4R3wvt3nZD45NdtB+Eo7x3oDfRRzvgnwx8Z/kj7x9/nqIRvPad+2+G9D+9tlJehR/NUM+2n60BO471ltAP+U7675hOHDt97Oe23L73Xrf4GAxJO9cuX0ulb7cjlhgEVfi/uL67V3vqRn/ZAH+2vzvV4VPo0vrkk/Um68SOu/tQwocKpPzVccMMDDTpEz0YP8WpccHnQd9B30HfQd9Bz0HOQJ91tyKv9CtrdoN2Nn/Irfqr3oXHOpep9aJ5uiNxCj/xA0A+L30LfQt9C30LfRt9G30bfRt9G30bfRt9G30bfRt9B30HfQd9B30Gf8iXwK4FfiKX6c+lQeqmXsdXfCNrJoL0Lzb9Nd0jXrnY6XO0z8wxL6+qPC/Jc7Ujg9yO5n+oPBP2rKMqn5I+inPvO/YTFfdWbaPK9SWfzfhrPrnjf8zy+9Cf9sqS88ic/kj/J509y+VO9yZ/Sm5onHH73kU/0FnoLfcX95r76JzrX5BG9jV6lM39N/E08qreJ38glP5D0/3UeyqNBhwETfnqULtq5ZFygc+4v8euJH05Dn3Ot+bShrpP0JPEn8ST6E/34m9Q8zDvx5FHj0bdTVFwfua96VtRj5gmW9tnXKtqvWtzHzrWv/vFAwsk+xjLhS0/hV0vzuUPJbfmXon9dtGdFvSnas6KfXbRrRX+76C8V/e2in130s2s7ck543oN2r2j3inavNu9De1e0d7W/9wjkyJ+dyCXxJfJJuhM9iZ5Ej+xb5zU/6jntpNZnh6qPZZSTk8/B+zGeKsq/kvwtlXNpvmAVfrs0rh4eaPALl7Cg0qFx9hB54qcdqMZONN5ejZ9v/HPjnxs/2thNL+VHax3gttaqb22qV01/t7VuMeS58qG1brHaVB46f/8xRPmL2VAFS3Tuq7zak/vyN+2qP40/1vcHj4Qvgw7Rr/58e6Gv0Nfoa/Q1+ho9jR6VF/NPS+u9l6X6yvzGDHMDJqxH9UeHC254oEGHARN+elpsyas/NExYUOHeeRyPCyK3DjToEH0bfS19b7/PMCVnxKvy29q3/PhdK36V13DDAwlfDgnfhO8FkWvkmvBNPJ2woPS8/QxD3jN4P9XLm0ukX/MrW+dU1xyDfOALr/NnaqYrWnz2OcvVCUtUua6jcl5vX8xQ6Vyh91+h91/qHwwTSo/WGYaE13sv+ZGh5Er2sAp96h/spfbkUva41Z8atvj6U8MFN+S58dx4bjw39Kmc91K+bbUvW/uRH6Xnnf8/rYnyn3mBO6p6/b6hwpfyeWscMUz40s368UxLbFHve7D3c5RPOm9kdt28+nlHY6qHRj006qH9lD7GbduwIzfZcai/fVsN5WOq37ZL/eKNX9/6juvxu356S+siuzSO3615+M389cYPbfzOxq/s1rz8pdKh744uNa+7dW7TcP/ggqP3tlavfM/v7duus9T/va3Ws4M51uXdP5pPO+edrzqrDM+Ojs5veMetpPjKf44pMdjiK9ejc4cfE5ZYCv/2Eb1jTAJKPpRee/uLHnVf454Tyq/DOt9suy7x9ROO9pnNMR51oJ6r3px8+2vesR1LfH710H+aY6y5DsI9P3X0+0DvGA9oDl+89EuutSkdOk9tPnd/4UzfWzzm49vv8z4/X+LTb+ynMJ1TNHzpn2H4Fl8+G/sZ5vjneHz7BYevPOc46IIK/84pvVT7azqXZT4PX9Kj/SLzubj0aVxsJv9k+t2U+Uxc6TO1f2Yar8627BfO33frl1qfGb7rUD/UWKc21qXnmOenN9RPmc/Hn1xqvXaO8S3x+bnhk58T8oY6728+F1c6WuvcxjqM/7RPxH/qd/tP6zWTXF336yfM598/mI+ab/P9zl+/VHsznPd3ncM+q2qv3g9L3PBw/zh8eo/auzmuVizuv+/Nao51ffeZV7tu5/ktd83vO/sSnH0G7uoXzu+CGXzpTvW3PNWfuizx7f9/1HOtj83n5u+63n7Y4bM/J3/nd6bEdw71o4nPH7q+Jx2+enNzSXpa4xpvzZ/MZ+ZPvtV/ddZ3Zlph7s/vHeWjP380DPH5odD3NY+jL3Qu13yW/so7dL7OpeZDQud61PwOUImHa+kz7Z8Ke9/fPKb48jl0vu3j0+eajw19dz98dhCh+cUI9asun1++3HqucUfoXNXHDQ80iNwrt2FC9BfPi/v13SfeJp5GXxO+pU/jlWHCgpLX/P9wwQ0PNOgQfQt9C30LfRt95IPWf4fo2+jb6Nvo2+jb6NvoO+g76DvoO+g76DPuG3JOeOe+E94J78TvhKdc377nR8JRjodyPJTjoRxPfuHQRzkeytHIZyM/jXw08tHIPyP/3vlaj4rHKR+nfHx996XPz0eDDqVf6+WznUbP33kEj3oe2HFiH/n7rpWeRF+i752XVRHUi6Be5E96U/OKo+6lm3maYJ4mmJ+Z7ScOA0pO8+DDBTc80KDixa60b3zYC+p+KL907sKjQcWn/sf8jpTiLdltln98z0vz0cMXz4x8oEGHCQsSXuVYGncNkV/IL+QWcgu5jdxGTullXmaI/CZ+1afSeG2Ivo2+g76DvoO+g76DnoOeg56DvCGXhC+ekz/Ut6L+lPqfQ+nVftah0uWkw5Fz1csK3lv7zkL7zh8Vj/rdw+9a+jQPdyk7qSK92gdye+U8V/8jWuOd2f7TYnEtu9Q5Co8LHmhQclr3Gm5IuE04lU9r3evyQCOc89y5r/dprY9cJnqS+/LzjZ00dtLYSWMPTfk35d+Uf1PuTfm25vOGByo+2qWmPWqtTw8JTz7hhxt/2SZ7auO9TOXUpvpzs1/PsYdWvzQa/9KJnpT9aJ/9I8/V/rf6hUPFU+Sv9kuEzoF4PNAg4cnvIn1FvmMv7BsK9g2Fzht+RF+gL9AX6Av0Bfp4r+K9iveqRF+ij3LWODh0XsQjerDTKvRQHkV5aPwfOifiET2UU5GP2s8U7GcK9jOFzol4RA/5W1/+NnoaPS092s8U7GcK9jGFzoV4TEh46lVTr5r61NiBxrfBfqVgfBuMb4fop3419t6Uv8YpwX6lYH9S0A8dEt4Ib1844sNu6E+ybymY1wv2LQX7luLr13ZjR40dNfbT2EtjJ419NPbR2EVjF41dNHbR2EVjF41daH6E390bYgdN+Tfl3ZRzU85aB0q+KxkuaOLTN9sfuX7lnjrP4vF7Lj0LPQs9au+HCic/muy/SvZf5U/rA6lzKh6/64LSf9B/0H/Qr/0tQ4MOAyaUvkP86scOeX7Qf3h+0H/Qf9B/0H+QP+g9pNPQY+gx9Bh6DD2GHkMP+fC+83tEn6PP0efoc/Q5+hx9jj5Hn6PP0RfoC/QF+gJ9gb5AX6Av0BfoC/Ql+hJ9ib5EX6Iv0ZfoS/Qlego9hZ5CT6Gn0FPoKfQU8o1cI9eSM+zGsBvDbuz3PTfoMGDCgorHsGPDjgw7Vv9+iL6FPuzMsDP194fo2+jb6Nvo28ht5DZyGzns1bBXw04NOzXs07A/84+Eo/yN8jTK0yhPozyN8jTK0yhPozyN8jHKx+q7T/xF+ikX+8qlFc7JPyf/nPzz9T0PmLCg0uvkn5N/Tv7pu6gheshPJz+d/HTy08lPJz+d+u/kq1PvnXzV91FD9FD/nfrv1H+n3jv13qn3Tn136q9Tb92/++il3jr11ik3p9469dapt069deqtU2+dcnbK2Slnp5ydcnbK2Snn+H10mLCg9AX1ISjPoDyD/A/yPcj3IN+DfA/yPcj3IN8Dew7yP8j/IP+D/A/yP8j/IP8D+w/KISiHoBwC/xuUR+B/A/8b+N/A/wb1KCi3wO8G5RaUW3z5Rz0J/F7g9wJ/F/i7wN8F9Snwa5rHHhKOehTUo6Q8kvJIyiMpj+T9kvdL3i/Rm+hN9CZ6C32Fvyv0FeVblG9RX4t6WpRjUY5FORblWJRjUX5F+RTlU5RPUT5F+gu7rviukceui35C4zea9DR+ovEL7R8Vn/aZzzTFhgcadFF2urRONiT8IdwhnPJXvx87/PQHepPwxXP5yaX9pUPkVf5L+yyHXMvfLY0zc2n9ePhdH+gQ+US+kC/kCjnZ3dL+j+F3bVD6Nvq0j2N+/3ZB5GRXS/uQ+V3bmt+vDaj3PP1Rz2lvF+3oop3U72M8Kn59/zLHjRIukVN/del72lwhu2U/+yX5RP1f+l4nl75/TtZPZ1rqBxdU/NjP0rhjKD3qn+fWum+yj/pyc63y3bQ/W+vOw+86YcEWle4date25qmGBxpEz0YP8eJfN/514183fnXjVzd+deNXN35141c3+bbxo5v82/jPjf/c+M+N/9z4z43/3PjPjf/c+v5viLwj78g78oF8IB/IBekI0hHoCfQEegI9iZ5ET5IOyg9/vfHTGz+9tR41RE+hp9BT6Cn0FHpUv7fWoXJrf8FQevF/u5W+g/85+J+D/znaXzlM0bhWvEfzSXMMClS/6mjfbLJOlfq9hkc913rLHAvyE+X3D+V2yGf2rechXw/5esi3Q74d8uXw/kffO87yrEOueZ9c37X06fu+1HlWw/qo9Gj+JvU7Ao/SS/6xrj+/l7uhQYcBv3AFJb81TjCt8w83PNCgw4QF0bOQX8jrfU3zu0PCL8Jvwm3i2YTfhN+EO6TvoP+QjkP4Q/iD/oOcIWfEY8RjvI+hx9Bj6DH0GHqceB09jh5Hj6PH0ePocfQ4eoL0BHKBXCBHOep7mssk3iTeJN5EPpFP5BP5/OSJt4i30FfoK/QV+gp9hb5CX6Gv0IedMW9gzBsY8wbGvIExb2DMGxjtoNEOGvMFxnyBMR9gzAcY8wDGPIAxjrbD+zFuNsbNxrjZGDcb42Zj3Gy0R3Z4r8N76bvzIfKNfH/PlQ7G08Z42hhPG+NeY7zLdwND5MgnxqtGe26MU2fjgUh+GPnB+FW/b/1IPOSTkU+GvRr5ZNgr415j3GuGvRr2atirYa/0L8ywV8NeGS9zLkNyLkNyLkNyLsMQfdgx42pjPG2Mp43+izGeNsbTZtgx/RqjX2OGHRvlbZQ3ft0YhxvjcMPPG+NwYxxuRnkbdmyUuzX6KH/DfzJON8N/Gv7TsAvDLhy7oF253PBAgw4LIo/fZD7AmAcw5gGM8b8x/jfG/8b43xj/s76fOh/wET34Vcb/xvjfGP8b435j3G9OvWXcb4z7jXG6MU43xudGO2qMz43xuTE+Z9/UJeXnlJ/Xd594KC+nfJzyoV9o9AuN/prRXzPGv8b41+i3Gf0io/022m+jX2T0i4x+kdEvMtp3o303xrFG/8joHxntvX7Hvfj99uL324vfby9+v734nfbi98uL3y8vfr+8+P3y4vfLHxfc8ECDDtFH+5fkR5IfSX4k/iTxJ4k/SdpBxsvGeNkYL+ucyOL3zYvfNy9+17z4XfPid82L3zUvftf8ET3YSWIniZ0kdpL4kaTcknLL+ORJB+WWlFtSbkm5JeWWlFtSbkm5JX4l8SuJXSZ2mfiVxK8k5ZzYaVLeiV+hv2b014z5BWN+wZhfMOYXLPEviX/Jzy7wL4l/KfxK4UcKP1L4EfrVxvyDMZ6zwk8U9abwD4WdFXZW2BnzFcZ8hTEPYcxDGPMQVtgF40Ur7IJxozFuNMaNRr/V6Lca/VYr7KOwj8I+Cn9S2ElhJ4WdFHZS+BPmQ4x5ECvso7CPwj4KeyjsoSjvoryL8i7KtSinopyKcirKh/kV6/VdK/4mn5t61tSz5v0be27S28TfxN/YWZOOlt048yGu74iGT861n2ToMGDCEhfhFs8Xz+U3nH61b/kVp3/t9KudfqvTf3T6j05/0bXv6noD4mW9ybXP6lLjQJ0P+0j4TfhN+EO4g5xxLf/lrCc5/S1nncGZ93f6U0477swHO/PBznywa5/EUOnBPzj+gH2Hyf63+d1yPS/5j9B+6vkdcl0zvmBfVrIva+gwYMEW9V7s3xoib8gb8oa86l/QH2afVwbrNJyXNORa9TDo7wX9NPalDr9r6affEPQbgvWDoP8Q+p4h+Q7wUn4vmKfhXKTkXKTk/J35ueyEksOvRakcQvs0Z9vrggrfvGfznk18Ws/NoH6k9jUn3+sl3+Ml3+PNsTQfAyYs0T5KTvv2MimnpJySckrKJymfpHyS8knWMfN8+vQeSXkl65jJ+mWyfpmsX7K/O5P1y2T9Mlm/TNYvk/XLZP0yWbdM1i2Tdctk3TJZt2TfeCbrlsm6ZbJumaxbJuOtZL0yGXcl65bJ+CsZfyXjrmTclYy7kvFWMr5if1rqPNNH0ttfOOKRvSTjrWS8laxfJuuXfJ84DJiwIHrkh5L1y2T9Mpl3TfxJMo5L1i2TeaRk3TJZt2T/9hA9Gz0bPRs9Gz0bPdgj48Fk/TIZ/6VhV4zzknqd1Os07IrxXjLeS+p7Ms5L6n0ybkrGOck6ZDr6Wc9in2CyT3DokHDkB/O1Sb886ZeznzCT+dXEDyTzn3yXMCQc5U+/OJk3y6D88dP6/afHAxWe/nLS/036q0k/LunHJf22pF/GfvohctgZfinpZ/H9xDBhQcJjT6wLJetCybpQFvlH/yzpnyX9s6R/lkX+0U/LIh8Le9K+7yH6sKvCrminkn5d0q9L1qOSfl2yDpWsQyXzsFn4wcLfFXZY+D3Wp9g/n0m/LOmX8f3uEP34EfpdSb8rtZ9rSLz4k8KfFP6j8B/0x5J+V7LOxXfCQ4PS39Trpjya8mjKg/UxvifOpP+WrJNlUw6sc2STz00+N/nb5GdTLxu7Y30tGz/N+lp2fPeJH7/cvH/z/k09pV+Y9AtL30m8H5SHCQs+efbXDjc80MTiWvlb+JtifqTYB8C+1Dm+7aW3WGcp6mtR34pxZjE+ZN/p+8GkIfs5k/2Xk20lKt6mXW36PU272rSrTbvatKdNe9q0o0072syT8R1tNvMcre+u5gcCdF/nAr6Dvx+pj029a+pbU9+acVFTb7o+uYMc6Wa8xD6+ZP9bco5Xco7X9S4vvmGLL79Lv5t0qe8phwcadBgwYUHp03fvQ/QFegI9gZ5AT6An0BPoSfQkepJ0JfoSfYm+RF+iL9GX6Cv0FfoKfYW+Ql/zvHnePG/0N/pbejf5tMmnTT5t8mnznvo+pPS7UI/ffaVT33sU+92K/W7Ffrdiv9tQ8ctei/1qxX61Yr9asU+t2CdW7BMr9oEV+8CKfWBD6THiM8rNKDej3LS/pvhuuPjOt/i+d7jhgQYlH7yn2vfS7yO9nzXkehNuJ/ye6z0Cew3sVftViv0qxX6VYr9KsQ+l2IdS7D8p9pUU+0mGyPv3HHnKMbD3wN4Dew/sPbD3oJ4F+RfkX5B/gT0Edh/YfVBOQTkFdh/YfWD3gd0H5RfYd2DXgV0H5RPYtdZDh8gV8RfxF3qa+KkHQT0I6kFgx4EdB3Yc1Iv47IH6kdiF+lHFuXvFuXtDgw4DJiyIvoW+hb6FPuxJ470h8thX4u/0Pd2Q+LG7xO40LzpEHvtL7C6xu8SeknqY2JXmMYv9PsU5gnMgKeEpx6Qck/qY9ZH4KZ+kfIr8KPKjyIciH4r0F+kv0l+kW/2qObiUa+pFYy8te1k6j2bYourBwj8uracOFU7zM8V39+8AN/G1Z8MNv/sOpcd4bjzXus8cZCVqXeMdaAUdBlT8+k5rSLjDc+Xf0jz+HDCj8GpX34EbUO/35UPzvi2737RXfFf/DgiALarebtqrTXu1aa827dWmndq0T5xnP0SuCC972Pou6x0oAImvkWvkmvgaOeXf1rr6cMEND1S69H3UELnN9Sb8gfYReUNeds95jsV5jsV5jsV5jsV5jkPkHDn52a116yF6Aj2BnkBPoCfQQ37v/K7Rq/Zta595cY5icX7icMENDzToUOnRfMx8pkV43ufwPof3OaSL9nfT/u6DfdAOb9rhfb50Yhea35hjf5DDPrS+PCTeIp5CD/ZysJeDnRzs5GAnB7s+jXwj38jLj2/Dfgz7MezHsB/NexTnTg4DSo+Rj5qHGH730U++aj5ijjH6yHPsiXq/qfebes/vN8yBEQtueCByhhx2FcgFdq/9s8MNJU/7y/6iYl/RUPpoRzZ+fjflq31p1/uqnI/OT5xjpV98R/sX7qhY/ZVDP+9Q7kfzPHPww4IHKpzmbeaAB67VLznaLz3kWuV+gmv6Q4f+D/uL7mhC5XBo5w7t3EnSnehN0pukV+Ow0u/vPRZEH/HRXh7ayaP1uSFyTvggfBBfEE/wPElf8bzQV+grwjXhyGfNtwxJn/zj0fxv6Xf6Hg806DBgQuRlP4d2mN+peAdXQPQs9Cz0LPTIH52ivDUPM0TfRh/lr3HhOwADom+jh3Isyo927hTlV5ST5q2Lc0qHBzoMmLBgi6qnpnNphugx9KicTedODtFn6DP0GfocfY4+R5+jz9Hn6HP0OfocfY6+QF+gL9AT6An0BPKBfCCfyCXpSMIn8SbhCr2F3iJcEa657u9a8el7raHi0frY0GFAwpN++iFGf8MYxxr9BqOfZvQfbJEO2nn2zw2/+wkL6r3oD7CfrthPV+yHK/bDFfvhiv1gxX6wYj9Ysf+r7KD/UL6H8jP0G/luvJf25xT7MoYJpUfzvcOAes440Bj/sU+j2KcxRB47ZrzFvoti30Wx76JYvy/W74v1+2L9vli3L9bti3X5Yl2+WG8v1tuL9fZivb1Yby/W24dKV2EfRX0q6k9RDwr7LOSb8E05NfbU2FNjT409ab249DubQ/JT68dD9MjvmPZbF+fPDJHDDho7aPxJUw46Z2VIOiiPpjya8mjKo/ErjV9p/ErjTxp/0uRH408af9L4k8afNH6k8SON/2jsr/Efjb9o/AXzZdb4icZP0L5bYy+089bYS2Mvjb00dtLUg8ZeGnth/MW6+xD5Jhx2oe9F54CdH1xwi2pv9Hupjy4qfxx/6/hZx89yzk25zrsbFlR89Fd8EZ75Qde+0jk4J+F3LTnmfZxxrtMO87s+5WUfFb6Ip4hH8/pDnifPi/uqP6559+F3nbCg5LFjzv8tzv8tzv8tzv8tzv0tzvkdGkTuEP584dFvyMluHbt17NWxV8fevMk/nQ875H5wn/fFzhw7c+zLsS/Hvhz7cuzKsStnPOvYl2Nfrv0dQ+It9BR6KC/Gv67zst4BQhB5+Z/AHjnneGjwe17iItwinOyWc42L84yL84yL84yL84yL84yL84yL84yL84yL84yL84yL84yLc4yLc4yLc4yL84uL84uL84uHyB/kD/IHeUPeSIehx9Bj6DH0GHqM9zL0GfocfY4+R1+gL9AnfxTab3PJ++kc9+K85aH0Uo+Defxg3j6Yrw/m5WOTLuN9gvcI0s84gd95Ks5bLs6luZRdBO0a+y2GCkf/Oeg/B/NYQT866EcH/eig/xz0n4P+c9BvDvrNQb856DcH/eag3xz0m4N+c9BvDvrNwTwZ5+kU5+nMQSjoc8IF+igPff9W+p3iR+SS+JPwSfgk/iT+RG+iJ9GT6Cn0FHr6I3rIb/xg0A+IIr/pD0RTL5nnCp0LMTToUHqacmjKgf5E0E8I2v3ATwZ+LWiHg3Y4aIfZNzMkHPaH/wv8SNLP5PyhYl9Gsb+i2FfxNv6LytdkfjC173m44ffcoMOACQtKL/OI6aRH+6HfRjWIvoW+hb6FvoW+hb6Nvk34TfhN+E14I7wTrxOvE68Tr6PH0ePocfQ4eoJ46yN6C72F3kJvobfQW+gt9BZ6Gz2NnkaP7DK1D6vYhzE88Hsu/ay3JOsWnPdUnPc0NKjwWu8v1tlnYVfvRXvOOnmxTj5Uumn/Cv9ejAdL562/iXJo0GGITfgmXKOnCd+E7y98woIv34rxXumc9JlQ/2jQYUDp0f6wIXoMOUPOkDPkDDlDzpBz4lc+F/24Yp2X88urWOct1nmL9oJzzd9Eukg+LvKRdd1iPrwYnxbj0WI8WoxHi3ltzucq9g0U+waKfQPF+VrF+VrF+VrF+Voz8RWQa96H+cpivrKYryz8SeFPinnHMsrPKD+dL1CcizXkWvWq9F1Bcc740GFA5Rf1pBw7ceJx7IJ106K/zO/CFb8LNyxI+EV48ol5ymI9tQI7CuyH9dXSPqniXK/hgughn1l/5ffoqlh/LdZfi3XXYp21WE8t+gkVlEdQHqyTFuukxTpp0Y/gXLAq+ulFveZ37oYbHmjQYcCEBdHH+zKuLca1xXigGNcW/qPwG0U7V7Rzxfi2GN8W44NifFCMD4rxbTFOKMYJxTiB8+WL8+WH6KNeM94sxgXFeKAYDzR+gfPOivPOJnsMuqhy4NyyIffzu48e9TuafRLNehTnzE82KhzrRc38UTN/1MwfNfNHTX1u5o+aet3U66ZeN+uHnJ9WnJ9WnJ82JNwm3CbcIZzKo5k/asafrf3Xw4TffcmzvtD0c9m3c+ncd+77d/9Ag+h39JO/Rv4a+Wv5PSf+IlwTT6O/0d/IN/Lku77zKs5tm2PzfnDBDRMqvGMHOk/kmpH8S+NPGn/S+I/Gf7T2WQ4TEp5ywT9wLvaQcPsLh17KCT/RzMexD2qo+4wfmvWDZj6/WQ9v5tOacUMzbmjGDc18OvunhhseKH3Mg3OeWXFud3Ge2SX21F841e+mfvM7i8U5X815XcMND3SYkPCvHb505Bw5R+7Z1xA5R86Re/5ziHwj18g18T77ac4Ja84Ja84Ja84Ja84Fu9zcR6/WrS+L563wm/Cb9G3Cax1rqPQc9B/yRd9VzPGLL51H69Tz86QtPvuanyXl+o2fbu7/FF7rrpfPnpr1smHAFJPrZzfXG/dHPVe706xvNetYl8a1ce1c58cDpV/2eb268uPo/JSh4iveU98TXSrfj8ZhQ4VTO3d5FA67OpofHBpU+jUP03wP33wXfd3as+fmO+jrZl672MxrNr8r3nync8l9rdtevv5bu/zKJc91jvzVonJyfTfV/C7Urb6vvbitVeha4+DbSimfEntLtT+d+k6+OR+7U/MJl1xrvbHZd9uci9qci3qr7/MDc5zji6+5xt/OcXxPrt+63TX3t954+cbxY+4GR25+dWXGMz0/91Hi9OeGreev3zbVIXX9xuNTHdbTs9/80NCe3H796Mv33cRUj61wIf06r+My9xJL4d48f89xeC+eU9J73j7knmPLnryV4vVXX4b+9LhJTvNMl0vpj7f/o2db20/kfuv98+3juXzfd/QcU/TkNR4dch2KN19/7vKtd8xprfmo/b89xwm95+XKpwqlu1LprVJ8/dbvmt8ZHir+Tp6//tbN5DduvnzzFHMKbIuvX/I4etZ55xk+lsj9t5+s+b3GnuNuHu3tQ3581/7O3ZxTXl/+8Ptj86s79sLpvOXLN/96e0lvnm96VS2+fXxD6cn33V4vjc966Zzfnl8o0P33/Ue/E/gfXzve76R70Urk+VvP7rdie7nlZ6f39cr99r6O+PrF09t65TS/i1KPb1/O9Lp+T269/sz0tvYLv9984eWWvv2+V5le1rPTLf86fHZ+zfvl6z5vXeV2nt88wuXbV9az3eLJu+zmUumL9z1gb50z3nNczZMP2dHls6ud7/yex/e+aYo/X3/r8u3Tm9NwS+HePPWcivvq2a63H+ryfVdz+fpBQ+6X3qPefNnt5L9+zvCV02zfGLnbir30zHEw8fjWTy/fOQiXbxx4Kbs+Ohfq8vV3hyHKTm71/gWcdB79/u2lS995+2/mFN9n//MzKk/O3j6zy7ePso/WdWb3eb30eOq5fg/xNnOqjyfe+P3y7bMbTj9iTgd+9ejoHPDhy585BqZEnr/vuKY5fH7m5OuHTfMX0kN8+n3z19y9+/X2+T4GTFjis4vhEg98dnnqrcc+IlfoQX+iP9H/2u2hc98Jp/yvt347rC32R91Xe3GqeI+3HjXUe9f7PniInjc/O0Sf7Og286SneT/Kr976zesGPLn+yb76rVc8JixIOL1P/5xr2Vv/Evnnz4bIP/seSu6d/zpcXC/pf/sIHiW3ZOe9lM+NHfTb9375+htD0rVlnzqveuhQ9tLyn6cP7/W+o3iUfpMd6/fKhotr2VO//U6P0muH68Nz4nnzsI/ftfQ5+eiqt/32QQ15r7cP9FHhQ/VD45hHhXvjlqH9oNIRlMfb5/2IfBI+kS+lK4jn7X8e8p5J+tK5T74V9lGko3j/4v1L9UTnSg9lzzrH+ZFr5N945pFr+Ruduzwk/iZfZa+3lJ6+YYkbHu4b4V75XgbXzy6HKT47Mo1D2vS78ENTuDcPOawDFW6jX/0c03cVw+nnDZ+fGHI/kWvJvd/RGO4fVLi3f3NIet93qUP0yQ+bzokd7gUV75tfeNR7vH2KQ+ea933rCUPy0UnPW0d4lJzaJ9N5pkP0Oe/t6FV/wPQ7bsMyyHUr/W+eb3gOlP4g/4L8k92avgcY9seE0qN2x7RPf8j7JPG8fYNDJxzpfedsDElnorfIlzdOGZK/bz/60PX+b53tUel65yUMW+GadDX6mvJ583hD7PKtQw0LuVI5tNKj8yOHyp/1c+6rHui8yMcWlY61FO9aKte10PPm5x+lT+3wkPBB+CRcEk52v97+7Z6f817i+qh0yf/Oz3lvqHi38m1t0vvORXjU/bOgymsd0vf2Lbfp3MdHhXv7TR95frjmfYz3MOXrUn/I1jvP9lHhQ+W01C+w9eaXHpUO7HMF7xPGfeea+IL3eN+DDMl3jaeG0pPoe+P6R8I717L/laQzSaf6B/ftZeeriKfIB/nhIdfyX6sovyIfqrmv+rOadDbl16S3DWIXTbrkh+eYPMLLn+yf/NvW+HW26ekaO9xL77uX9G6NA2aYw33VI32HMJS/1fcBwwVlx9q/P0QeP7vxs/vNP/RsA1R86reb9tkPlU/7kI6jeqt94cMNZc9b7fwcf8d90mfEY8rPjV/dTno1Tpzj8AwqvPrVcwzeR6XfSYfG90OFf9+tPSqfNK6bn22X/iTdKfvc6m/OMXcL6n4R/s03DuXHdqGvfx8VHnvYLfvd+K/dh2vnOggnv6TfZxwSL3Zyfqpn56d8ObTTh3b6vPnGoezhaDxwc1/pOUv1k/H0kPuqB2cpnWfJT54VPE/CF1R7pPm+R+Rkt2crv89WOZ1NurC3s1VOZ6vcNR84lJ86h3Qd5d+hXT8a58wxf9J/iufET/t+8GeH9vvg17SPvvndvmFyX37/vH0Fw6Xn6m9eks+OPP7waB5lGJDn5AN+8YTs9qi/ecl7BHpCdnyCfKWdZp7jknxI1YODvzuZhKN8sFftGx8SX5H/xXtXEg77aLXXBzs9tKsH/3Va9dV+KlfT/MHQRZWP9nc/hpjcl93YT+Wtfc9D9Czlry3kNX4xox21pXLSeaKzqiN71f7kR4XXeMV0TuZQ/tDwbzqHcqh8NvyZaTwzxyVK30lY3Je96nzGR8Vvsg+dkzh0roPnSfiCnx7lu+HvjH6k0X/UeXuPGyr9Gu/McYpcUy74PcPfWahdt0BO4yAz+o2m8fhQ+oL0pezAkniT8Nidzn8bqn3U+WxD2aH2S7cxnzmUHuxR54E9GlR82Kf2Pw8LOdUja9UDo501/KbRnmpf7VD56oxrXOPwIfflt/1nXMvOHXv1XxA+kFe++q+Rk/1pvv3Rxc39A2UPTv/QsV/X/O0cq/gTVc6+VU5O/8836aTf59ixb+Wva75vjlNUuEN42mM/qkdO/88Z//gpwvEepvbKaa/dVB5uqo9uyOM/3VQf3UgP7blbok/1yxnnuBMv9un0Fz1Ir+YP5/hGnhvXsgdnHOO0104/0RnPOOMYx096ym874xdPtZOexIPfdNp3p7/oGVyrPjntvNM/9MJ+sGPXeH2oeErtkVfC+og8+aJx/VDv0dhRq95rH/Aj92XPQbuvfbJDtRvxk7+Kn+RC80KXauf1O5rD4Dq+a+lZSXj5k1gqz6C9j63+kn6Hcyh7iy2/EBv9+NvY6N3Jtco96D/q9y6H6GHcrt+VHDpMwqv/E4xfwlSeYcjRzoeRDiM/8LeBvw1Xeeocske9p5NPvrjehLeP0s94PVz1IVztQsTvo+LHnoP2Pmjfta+2LRjfBH41UvYT+NFgXB3YZSTllpQb7bv22w5ll0E7H0V6i/LQ/OZQ8thnFPmq9QzT/tKeY0R1zfgl8LPa1zmUXQb9gWi1o8F4O396v8ROk35q0j9N/Gwy7s5ffeS+0pP42aTfmvQPUusulkvlnJrvvEyeq16l1v9uM6Z8SvoFiT/NjTzzSXlkHzpXbRhcqxx0rtmQdJ/iud4/6QekIUe7n/hD/V7w7CLReEr7Uocqv2R8k/jNxM7S5VeS+SHt4xzKL6Tm14cKF8iFyifxk4m9ZfK+JbvVuVGPXKvctV/z8UCHhOc9S34iC73M2yTjYu3XHB4oO07sKJmvSc2fz2dRP2ii/EQxj1P0Lwu/V7TT9Qvkk/tJePm1ov3WPs5HhacdryU7qaV+i/ZrDo1r/0i4gMS3En1FOOJZqhfFfI9+z3So/kkxHq8t/1fMgxZ2WlvlX5t48Ku11S+qQzq1DnQp+9D+yMcjqny1/7GtmJ8sV/tWjjx2WIxzyoPw8jvalzhUubK+M+Ra9byY59F+wKHqQ+X6qPCMayr9I/dlv6V1dGM9Z45V3VD6mV9k/dQKOy3a12IcXvixwt6acUz/ZP9Nf7F/qif90/v0T/Wh6S/2z7jvyDv3VQ+a8XQzntbvjj4m5Ln8k/bbPXJNerbyl3UY60082Edv9GEfvYNr5XPTP2zGz6zXmM7FelR8Wgecz/Q+Ek71o0322rYg70V/sWl3m/5iG/lEv7FNdttaD57P+BSPyW9qP9xsZ+G9sLN2yol+YzOf0672oRlfa9/bUHbVzDM2/cWmP9iMZxo/2Ck77ZRd6HdRhwmJr3g/2sfGv3VTTo1erccY6zDGust83sf189eufWPD1x8ahvjy1bVvbBjw2dVl6Vp+yvU7j8PXD3KdvzVMwr33mOHPgQYVXv7Gtd9rmLCkV+2i6/cfH/X8oEf9M9f5UsOW3rfvaHgk//ZhPiqc2sH5TFF61Y+6vTLy4e0vHCIXyGl94/baeB/N/7rO5xmW5Ip41T456wyu37MapuJRP9xZb5hh3oa6r3m7S4XT71Y9lni4//zEDAcX5Frltd7345cLee0jGJqIHo0bL5WepXX6O6xcCq9+trMuMJQ+zeMOFa/WaYeET54nz1W+ayu/lvrjl6RL/uLyfNzQofS+ffhD5et65508BpT+tz//UeGNdBvpNuSwi6X2aT5HNRhQ+jQfcik7WOofzba3H+Q+76t9UUOlW/O/Q+nT/pAhz2XfS/34S/vIc4fEE5SzxqF3FPFbUOGS8kvKX/sXZjpA8SbyiZ2886AeFa7It0JfoafOR6VP/X9fzf3mfmOPrfqz1F8fGnzh9k/5vdVvv5Q9b/W3hjzXe2/NizjrFHfUpPfeS+ndWgf2rX7UpRHOuV+El5/ZmgcZKhx+SucEDWUn+ygftvZvXQb3Q+EO6TtfeN7PeD+1W5foN8Krn+6sRwylz2W/rEu4fmdseCDv836XYpiER5+TT0H+qJ3yjX/T730NVT76va4heiK5bp6rfuwkn7GznZST5t+GPFe92kk5Ffmgfv8csy596sdftuSa52rfLuUPdsvOdhv3nWtHLglH/NqP6Oen9z74UfafOesWwxSd50H44DoJn1zLjo/mOy7ll84ivPrfMz3WotLJOsSlyutgV0frXnNM/IZcKz+O5i8uSedBHvs7+MFDu3hMdnLULxo65L7s5mj+7FLlezQPcYm8y/8ezUMMeS57P07+ap+AH+ztaF7iUuV4Yn9UOK0/OOsMQ10nclpvHUpO87+uc4GGvJfmKVz7qYdqL9mX6TqPZsh7F/lGu3yK9yjev2XPh/b4YIem+a9hirIjnW/zyHPjvnMtf63zWx4lv+TPTOunww15nlzLLmx9csqnWegU9d76XatL2lM76s/pd6UeJX+I7xCf5hcuVc/tqDzM1E7pd56Gxn35Uf3e0hB9+DH9LtGj0old6feDHg3quea7nPUF1+/0DFVe5uQf7axhd+akl3ZWv7sz280pnyAftD/a9bs5jzyXHViQv4F88t5a/3f9Ts2j4sXOWG9ww96seJ9aUP0Z1h3c6BdakZ4iH4vyKeyjKOcmHdgj6w6uc1WG6r9Zk2+a53DDT5r6/274Q50L8qj00Q47ftEZB7j2B16qvulcj0fuy1+59l8NeV6EL+6rXWW9wp3xgtMPde0jcN/Eq3WHIdeqn679fu6aHxsaVLz4Rdd+rCHPle+sQ1wW8vKv+l2NR4XTvr9ZNliQ+7yPyR/rdzdmtCg7c+0PcNe6mDt26/hJ17jy/huEC56jX/No81h6sVunP+jal3pJvKF21JPwjEM8yU/N0w4lp+8LLnlv2mEvyhf/6CV/qnNQHrmmXBmXOPbn9PN0Hskj4Zz7wTXv2/JrTnusczUeSzzcV7hbjX9iQeVTYD+xZC+xkNP8mLO+4KwrXK8hO4ktewjNw16qXsRRPYujesA6gbNOMPyeS89BHj/K/L0zD3+pfkeE8i2iuK/yC9o35uGHLRJ/Ej/99UjSoXXRIXKbcORjbsJvwm/C8965PzniI//yoOeg5yB/kD+k9yBvyBlyRrxGPEZ4Ix7yS+sLl7LDYFzBOsE1a+VL4oeYr59ltSMmz+VvUvOoQ92nn5/aV3Kp8kntB7m9YuVLal7LmY8fSg/j1tQ81h3FKT+T+Yakv5+mdiBd9sY8uSfjuAz0aN+jJ+1Jkq/6/YOh6qfO4R/KT+hc/aHspbSfe5ji5lrlynz00EXJM8/sOhdguD6WqHLjOxLXd/5DpYv55Ev5w1oqN31n/4ieIpz6fbVJp9aPvej31k6ui+dqfwq/Xvjv0vzgpcqljsq7GM8X4yh9V/8offRzi/5JGfmifRBDpZtxVuG/i3FUOe/POKqceJ14nXzwT5739kaO/A7ZNd8luL57fywouSD94YRLrsknxvd85+QVxB/Nfdk13ys43ys489tD7q/vfkLk1E9h/tsLP1DU96LeVlIOiV0l76n9tl5F+RXxF/EX70c/h3nxIeEoD+oB3z/MsrSeN3rxC0U/vOgHFfVG38s/Kh7tO78k/dQrfff+iDz23Nhjy377p/Jr+vlNfeN7Cuc7Cuc7ijke7CcW8kV42UkzL9Fa5xm6qPrbS/ndtF+t76oug2vlT9OetfYjeW/04tea9k3frT9uSHgjnOy8mX9lPn+OK1N8tItNfW3m7Vr7PoY85z13oZ/3ZRzSu0gP+ap9dnP8mfRof503836tdfgh9w/3SSf+oBnH9CGfGAc3496mn9eneN5cq970Ub1p5gP5TmS6MYrfSA9+pY34jXzCn7S+ixzyPHlOfmh/lTfjH31ff8l8TjOP2Ix79HseQ/mjGTmJQTji1f6+OebtB5GnnJjPbu3Dcr5Dud4Je6Z/2YzL+T7Nm/5mB+USpC9IX5A+/BjfsznfrQyRc65JZ5A/+LfGvzX+je9ahuhP5BI57I15zqZ/1fSv+A5miHwhR7kzb9Vahx4SDjtg3oHvZ4YHOuS5/FrTP2v6Z3xvM8focZ98o//V9L+a/lfT72r8bdPvavpbTT+q6T/x/c6QcE686nd0Yv+JnSR2ktgn44Fm3NpJPUnKISkHxrOsP82xf4Qj35nPa8a7zbxeM0/MetWQcOR7kr+0E3w/PQyYsCDh1R9o5gu7qJ9Ffhf5XPjlwg8W+c64m++c5phC4qd+aZ/KkPDkO+PxZv2mmSdq7VsdEj/1rsivIh9Yz+mi/jf21LwX7Rfrdd6M11m3m+1WG0r/+27/1l6tFw8Ncv/V4zkOMSH333tcvvTET/PiQ4MKv5DXOtAck0h49GieKvS7PMP4QfTlR+QTvaRb81azbUzPtT9rPvOXXrUrwfdUc1yi9GndJ/R7NEPSpe+E5/hEyatfOMcnSs87H3R49Fzrv0Pp0zh+jkUkfHO/pVfzVMH64ByX6FByTj7JTwffSwXfRw0XVLoDPVr3me1y3Eef+oeh35153JBwlKv8auj3Y4a8T+R3jb5S+oL8TuJNyjuxG/mn0O+RPH739T5JepL0JO+bpEvjwWAddLgg4SknfT87RC92mbyP/NmQcE66HP2OHHanfZJD0hOkJwiPfSX5k+SP5kGGhKfc5OeGpKMIX4THXuTnLinnpJwT+0ns553D/Eg8LbmiHIpyKMpB/eXQ76w8bnigQeSxm6KeFOVYlKPWU4bEe9BLOWrdbohe7Lko16JctZ8l9Hsuj4Qz4qG8yr9r5CivorwKP1GUW1FOmmca/q/pPJIkCGEg+KUFGpD+/7GlKmtiDhn04IU3IvFK+1GRT6U8c471ZL9cTHhpV6p+9hJu5FORS0UelfrAeW4R+5363mlfO/W1007Sbj9GTh05deTTkYf1/Zj5f8a/yKkjn44cOnLo9ft+w/iX+tSpT5361KlPHXl02odOvWLeI8Z+5MD9HjH/Rx6detSpRx35dOpRp/3syKkjn0796dSfTv3p1J+OnDry6cinU28aOYz0Z4PzKDo+/Bf+zDM84Q0brvxPOR7sv4gx7x/jbsfdiX8n30++3/h3Y66YK/Z/8ab8DNZXxBHOcIUnvGGFcZ90c8/z5JyG+IWxn3wZyZeRfOGcl0g6WRcVYy/5M1bsrcQn+cT6j5hwvsRr5/+d/5OPI/k4ko8ZDwzO/4ixl/wdyd+MEwb3A0/upYqxd3/2Eo/kP3ooTvSxiLFfsV+x14lHJ72d8Dr2I7cZucyUO86/iSe84c8+/s/IhfWtx8hjRg4zcpiRw5w/e/En5XVGPjNymZEL56PEuI+cOHcjxj3tQs7hnJzDObmne6KPRcfu4Zd4f4kX62LiDfH/ixy5dyvGfurFF/l8kQvn20/u556RcdPIOGnsyH3H/Um9OMmnjG8G+3Batv8Re8y3Tu7X6noA7tKvj/S3o5IPRflCD9abjW7y68t45mO9+Wz2xc5JOb7cIz2816zZJ/Iq1nmlJnlD2tfifMKptMvRh3Gi/0LH1xvS7zTryzrOHn4h+Y1+P5Hy2eyL6rg79pJPmfde3pXULNT95039uak/N/XnRo/RTX24qQ8357nEGZ6wwjZZp7mD8+B3nIRHv3N5L+yRdZM3inQ9ujm/cD/Gb3rn3uFuzuPdbf2IouUgNcSfyXjuZl9EarucnsM86eY+gLig+znR5uwP6D300Pn5Zrsu93kPXST8nOe/Oc//uPO/25dXykj/Tb5c6t3jDRsyX8n7332jT+gx9rhHfNHvLM6YycdLPbnoOe68Sy2uEeY7cr3J18s4OO8Md97j7byv23lXV+wfLddiHilu6HbqceW7x2vigfifc+oXvcIi8a+UJ97fFV2f9Rwz7pm3iTvEv5Vw2I+9OSeud3rxb8c/ztlJXTP+se9y0Y8r3nynPEYvkJ5pJlz2Y7TdQjis8zyOmJOem/gyf7g57y11cSMkPqxjX/TGih7n69rBgW6vb9Z/b9Zrbyd/euZ/zvvcrKveXtSDZt867wiLJ/+7vxQdP/SHisgn55nzLnCrOGBmXql3gXHHOpOuP+Ce9aKb9R8Vl9D5XllfULGZ0O4LvZKPjFPEhpPv9Jd6f/aa1I9Hx7P+kPfjjHkRDvPz+tsT//werEk47LdV5tuV+bauY4Qr3PjDumJlfpx3SDvvkHbe0TT5zjpaZR5YmfdV5k+VeVBlfF8Z3+ZdS9HtU9617Mq4S2q4B3Q7o/csR2h/BveAH+Oe8wRSlw05L6prH47XYP6qbTjCod/Lu4si6Zqcf8g7gmbBi9nvSWvVDPlNzie8ahx7flegtV3ncBb9W96LE92/vVkkclmce39ELov50atFyDf3pbUNZ/9yvkLVdEGX87wH0KquBV0utd2FmfGltrNGyP+0o1YgajKeqazDVtZdi3euO3pYO3pMtVrn9DTv+ZoxV+hyo+sWkHlq55y1rlvY3eDe26vuHq/ouoTdL87RSHEbZvYVte1g/74VM+1+Ry+bDq77O/oz2xtUIu+diM5/D8jM/H+5997Z937V3eVIHaT9zz5yR4+dMtj/Z5+tcw+kfb9jSgvtK3ei7keYbbPnOaL0/Ik6d2Veu/M54sep/ti8mDXeNV+6RbXLU63MZ/dL8RX1Xq65Frx2J0Vfoi7mmiq3ZkOt30ythr7xtahxtKjxh9l2v6V/WFQ/IOrcy+PRexBivh+tE5nt/+8gPh4nmOTL1f0TUfobzM/ur+6LmMRXAwhT9ezR/aqoe6iixlfmNyH+l8YV4o09rWeLqjeP/Uc++L158zh9nXj0xX6X82/43oaIPIfXF8Wb/6U3c+rWxxjmdLo17YQ6j/Y4R0O1+6LWV0Xdgxbb6RnWI2I6Hi8XL9zOh9fKON+H360Tp8vFsF5acVn+b7rh8viaS+f/0MFMU3qCxPOj803qghq6nA4teJq6byB+lrvUBDkc39Odei3+2N4dE/O0/F4pdrl90xTyye9piFqHnXoNftu+Hgg1de9Y/CyH4fttYsV+k07rrTO/Cy1n36CE2Ld+OfGSL+qBH99v/5maZ4jUh6kCJI4/10fp7zzQ6Z5SbCrKA3Pjj8+Zi8f16LUKLgdPzC4Xb1a7p6n5v0h8phRkmXv/2OadmDWPE9vlYfpdOce+bd7Dcps6oCEeysH0PW+zHH/r/RTJt9d9WZ5Ss4P54r8mOOayfOf9iIcG5ma7fXh0fZm+Dwp/5gNd3qbf/YANXX/F2LP8xNj/Yu/E3o2/5L/fBzE74br+zEo++lwPxN8x8C/pqkF6asx8Rz4aYMDEZ5Bev88B427j/0y6Z9I9KS++Pwp3+LN/wwoJf474M+LP/HGG8TfxnjP+zvg341/SM5OemfTML+6S7ynPNZO+lIuifXlMPq/k80r+pjz4PQ/4M1dI+F/Sofk8zPfE/5v5nnh/K/z+wrj/Vhh3+0filXpbX8qh9AXB3/8J58T/G/spT5pHQezvlE+dazIbe2f+SHxO/E+98TkkeELy5SQfT8rpTfm48e8mH27kdlNPLu1H3bXD2Fs3jP3k000+3cj3ph7d1KPU2/SDUw8AhbGffLon/yddN/l0b+wnnfcmfjfuk9574z75eivuK+4r7pMvN/l+K+FX/KnEv+LfL/8ij5vyeFPfb8eflM/buKvUz0p5reR/pV5Wym+l/FbKb6U+VspxjdhPea60a5VyXTP2I9dKOamVcCPHihwrcqyU+4o8K+W/IsdKPU1/5HNhMO7Pj3EfeVXkVZFTRU6Vcl2RS0UuFblU5FGRR0UeVT93CSfyqMijkv+VfE8/5fNo8Ib5P/nUyadOe9ZpDzr1odN+depDJ/86+dfJv/RH1cm/Tr3o1ItO+9HJ194/2j+fUzNpN6UJPpzhCr9wQ+Ti820w7k7MtEvN+EbXtU5IeIN61uPGHvXL78KIac877XmnPfe5NfiFJ4w78qUZxz9+cf/F/Rf35E+nf+j0Cz2/+JP0zaSL8ZmY70nfPPlOe9Iz6WQ+JP7sJz5J90y65018btzfuK/Er2KmX/c9dfgz3xD/ma9Mv+sCCX/THvjdFvj7jjutP8IvxP894452tA/jgT7Jj0N56hM537i/KQdpFzvtYqe967RznfbH53imXu9wOV1/I+Zxf8x3p3v5/AhsaP/XH+PBZX2+MO4r7ivuK+467lyfl8+hiDPhMy9Y3lec0ubr+v1G6S6HK/NTkf8ZZyzfCzVv7BHOXG6HH+N+xR7zt6UBrUl7KXWDjocU1ZrT8lxnuTxIjZ79tV5z0+3W8vlCXZL925D+RHpFFT89o22z76vqEYk//l+k+1vMa6VmTvH9/N66uJw/ot19jIN0/Qsz43gZcUf/Jf1quKP9+/xe8uNm/KhrXtNknPS8iZnyiN4s0/kr/ViO36Yd/Pzuquny8Pn9CZF2QHqWHI+z3c5IH5LyT/p/HI7fZRQZ17zok36/Bzj1/AX54PfxTLfX0nfi+NTyeEN6TPjOeEh6Phwvn1d+7Lhryi96L8SPePicqLjdP4h236wLfFq5edx/jPf17PKAX+j2QHoUjrkOZtYzpNcgdDykvwD/6Pf3H/2+9BRg7vjfLq+PH/72WfASj658d72WHoIv3NDp296nN93OPp78f+KO9I2/G3suR9v76CbxGKyr7EF91X1/3DPv556/eOM+6Rvl9kr3x+3PHG6/X257XKD715hZP9E9acdzHtIzaef2ZHy4J+VZ94Yd3qK/0/1evi/Xm72+xXfG8bqHiv0m3X5vR5fYaf+k9s72P9qrVy1I37ew/zHO131I/t87dDnfH+Mu3SMcMO7a7aDuqTm8TX14rpGHLsCYjHO2DnyKOoAByY+zKD9nuT94zj3OfCT9h35nn408D+V3+33Yx/tHuJd5pK6nOf53E9/L+PyR8nQr5sTr9uB7I+/6cz8lfpD8ynx1Z964i/51V+RdtGPb+0tmzId89buBIuNa7g+YlP9mnr/Tz+v8uMPvL9+/hXl/2GedS+d59T/nM8Xh7+ePebeeiT4h9pbTday/xDx/4YCFfdqN1wx63Mk5NrHyvb6Y474af8nPk3oscfv/QXvFOQ6R8dgZpFf7/xc233fsM185ujohTsaLum7n8Cft6aPlJ/Kd9urRcjqTefCZO/a369OZ5w//aK+lzs/pmIyjz6IeHd/PF1nv0rW8A12uz2I97NH1+3Wr7q/PRzt0PuR3PtZVjxQHQtL3MQ95xR37m3XuR7czZ0d+ungP3Q5r+1r+aR8aMn64l/5c+72QdkLk/3I+3aIdvVk30v5r6PzQMYVhrj/sfxMz7f31fRyRecEt2qGb8fz1exmm6+lt6qf2FbFHP3+b+eht5lnaRlY49cc6lpbDQse//J6NSL+vZCxYcHkcp/2/z9wD96wzlloI8yzssx6hZbIvJJwa/E+799gxN+EzT6rB/KfSH1X6GxEz7UcN2uEarGdV6kEN5gFaRsP+2j/i7/r973asBuW5rK/evDG7Hpb1wYjH7dUT58Z9rTDxastby2sOZzIu0fO1f+GFxHtSX8v6083+Efdr4G6dkHzO+m5ZX7l44/+duL8bFvKatNM1mVe/UZTLZ2lgDZFv+slH14NajI/LerfF7w8z5a6snwLiH/3fGyUX7i/5vC7pXKzTaDmPcCv/F+VtVcJlv6EW83B1ByP0/xn3alkPM/2VqlO4frT7j/FcSaG2ST+g5Tu+H9L/sW71SD58rDuJfC+3fy/2rr+P5Lfv6U+9Kuf+SixIuGl/SgqAoNuLkkITSP3btGu1k6+bcUn5PT5xx5z6tlkXfKS8bNbla7OeU1l/fzyw/0LKx2H9oE7qvzqO8MIbM+X10F/rmV/MrJdW9tukxm9Byov1n0Ls7YO784c/rHfxnr3Ieoloc+YBZT2fIvOuV0ooR3fRXt1FvO7yvELLlZB13UfkfpmnV8YzvI8unoR3qFc35eGyX1I6yGOyX6dlPv9frMtUMU6urMtXMY+trHc/kp+1iH+tuF/Iq9hv03E13J3YP7RzdZBfJV7KEEi5zDpnZb2xsp6n5TP8ZXzGu8cm7Uwznq9m/0LbWH/hhCtm8rXZT9ByGP+v8SPuF+2gNNmbh3KRdYjyPTHxxl55/MS7q1Du3qzM9bj/mF+LZVJO9eAiZD1K1zyxR/8qdYt8Zz29fR9EZHzyeEd4YeHfjT+sV7fP55sL97Vxx7pk+7y62JZ7p9/StVF/H+zv9GA89bLVclC2FizcsV/cg/Wgtn4yk3imHxId38G+oB4Y5P+a2Kc/6tHzR+wlfpP9rp6Mw8SYXQ6eK8tHDwHy/8z3Rbz9LodJPkz2L8QvPOEN8f+r2Ce9k/3aV4wW4bEequW0Ga7Q3xflSO+1Hoi/emAhdHz3cjl6rj0O0TukNt8/jzse3T/pWSyHQ3kcPhAAlR6dav+gx7vaZld7NrzhK06vr2jW3BW2qXMfcIcnxF7C8bshptoD8cQe4UzvHwwVZ+x53Unc+b5/ZsLt+K97BeZe4RfGXuIvPTIw9vqEdq+HDOH9Md9vw8p3/LNeLTjCGa7wCx3/NcinNcifNcjPNUiH3x0xR+yNGa7wC+NuxN2Iuxl3c4SxPxP+jLsZdyvfv/h/Eq8Teyf+Uj70sITp9YHxRufX8WNfW6sm5Ntp/PW5UZP80MQC7gvPhJTH18E2RH51kDv9gRl7O/aO41WF3Fv3GEyHM/yOtKh73iLlVMfbbtjQ8df5D/+/vE6kVR2XPw2XTT0cYm7LU8fblM/Dej/Ewmw9wyLpHkV980u60PEfrL/p1L/GFcMnhUzPj8xpHtubzBdMuX+/s/4Bx2WJjw=="
_ADULT_IDS_GLOBAL = None


def _load_adult_ids():
    global _ADULT_IDS_GLOBAL
    if _ADULT_IDS_GLOBAL is None:
        try:
            raw = zlib.decompress(base64.b64decode(_ADULT_ID_BLOB)).decode('ascii', 'ignore')
            _ADULT_IDS_GLOBAL = set(raw.split())
        except Exception:
            _ADULT_IDS_GLOBAL = set()
    return _ADULT_IDS_GLOBAL


def _is_adult_class_opt(name, val):
    try:
        if str(val or "").strip() in ADULT_TIDS:
            return True
        nm = str(name or "").strip()
        for w in ADULT_NAMES:
            if w in nm:
                return True
    except Exception:
        pass
    return False


def _is_adult_title(name):
    # V2.1: 禁用标题关键词猜测，正常影片只按站点成人子分类 ID 精确判定
    return False


SHOW_LIMIT = 24
SEARCH_LIMIT = 24
GENRE_LIMIT = 36

# ===================== 分类（站点导航 + 官方分类索引原序, 共 7 类） =====================
CLASSES = [
    {"type_id": "2", "type_name": "电影"},
    {"type_id": "3", "type_name": "电视剧"},
    {"type_id": "5", "type_name": "动漫"},
    {"type_id": "4", "type_name": "综艺"},
    {"type_id": "1", "type_name": "短剧"},
    {"type_id": "19", "type_name": "体育赛事"},
    {"type_id": "20", "type_name": "AI制作"},
]

# 站点各主分类筛选面板 2026-12-25 实测原序（分类行「全部」已按壳子契约置首）
_CLASS_OPTIONS = {
    "2": [
        ("全部", ""),
        ("动作片", "13"), ("喜剧片", "14"), ("爱情片", "15"), ("科幻片", "16"),
        ("恐怖片", "21"), ("剧情片", "22"), ("悬疑片", "23"), ("惊悚片", "24"),
        ("犯罪片", "25"), ("奇幻片", "26"), ("冒险片", "27"), ("战争片", "28"),
        ("历史片", "29"), ("灾难片", "30"), ("纪录片", "31"), ("动画片", "32"),
        ("家庭片", "33"), ("音乐片", "34"), ("西部片", "35"), ("电视电影", "36"),
        ("影视解说", "37"), ("预告片", "38"),
        ("4K电影", "41"), ("其他电影", "42"),
    ],
    "3": [
        ("全部", ""),
        ("内地剧", "43"), ("香港剧", "44"), ("台湾剧", "45"), ("韩剧", "46"),
        ("日剧", "47"), ("欧美剧", "48"), ("东南亚剧", "49"), ("纪录剧集", "50"),
        ("其他剧集", "51"),
    ],
    "5": [
        ("全部", ""),
        ("中国动漫", "17"), ("日本动漫", "18"), ("欧美动漫", "52"), ("韩国动漫", "53"),
        ("少儿动漫", "54"), ("动画电影", "55"), ("漫剧", "56"), ("其他动漫", "57"),
    ],
    "4": [
        ("全部", ""),
        ("大陆综艺", "58"), ("香港综艺", "59"), ("台湾综艺", "60"), ("韩国综艺", "61"),
        ("日本综艺", "62"), ("欧美综艺", "63"), ("演唱会", "64"), ("其他综艺", "65"),
    ],
    "1": [
        ("全部", ""),
        ("古装仙侠短剧", "6"), ("年代穿越短剧", "7"), ("脑洞悬疑短剧", "8"),
        ("现代都市短剧", "9"), ("女频恋爱短剧", "10"), ("反转爽剧", "11"),
        ("其他短剧", "12"),
    ],
    "19": [
        ("全部", ""),
        ("足球", "67"), ("篮球", "68"), ("台球", "69"), ("其他赛事", "70"), ("网球", "71"),
    ],
    "20": [
        ("全部", ""),
        ("AI漫剧", "72"),
    ],
}

_AREA_OPTIONS = [
    ("全部", ""), ("中国大陆", "zhongguodalu"), ("美国", "meiguo"), ("日本", "riben"),
    ("中国香港", "zhongguoxianggang"), ("英国", "yingguo"), ("韩国", "hanguo"),
    ("法国", "faguo"), ("中国台湾", "zhongguotaiwan"), ("加拿大", "jianada"),
    ("德国", "deguo"), ("印度", "yindu"), ("意大利", "yidali"), ("泰国", "taiguo"),
    ("西班牙", "xibanya"), ("澳大利亚", "aodaliya"), ("俄罗斯", "eluosi"),
    ("菲律宾", "feilvbin"), ("新加坡", "xinjiapo"), ("印度尼西亚", "yindunixiya"),
    ("马来西亚", "malaixiya"), ("越南", "yuenan"),
]

_YEAR_OPTIONS = [("全部", "")] + [(str(y), str(y)) for y in range(2026, 2014, -1)]

_GENRE_OPTIONS = [
    ("全部题材 ↗", ""), ("剧情", "juqing"), ("喜剧", "xiju"), ("足球", "zuqiu"),
    ("影视解说", "yingshijieshuo"), ("爱情", "aiqing"), ("动作", "dongzuo"),
    ("篮球", "lanqiu"), ("现代都市短剧", "xiandaidushiduanju"), ("惊悚", "jingsong"),
    ("动画", "donghua"), ("恐怖", "kongbu"), ("犯罪", "fanzui"),
    ("古装仙侠短剧", "guzhuangxianxiaduanju"), ("悬疑", "xuanyi"),
]

_LANG_OPTIONS = [
    ("全部", ""), ("普通话", "putonghua"), ("英语", "yingyu"), ("日语", "riyu"),
    ("粤语", "yueyu"), ("韩语", "hanyu"), ("法语", "fayu"), ("西班牙语", "xibanyayu"),
    ("德语", "deyu"), ("泰语", "taiyu"), ("意大利语", "yidaliyu"), ("俄语", "eyu"),
    ("印地语", "yindiyu"), ("菲律宾语", "feilvbinyu"), ("葡萄牙语", "putaoyayu"),
    ("阿拉伯语", "alaboyu"), ("波兰语", "bolanyu"), ("瑞典语", "ruidianyu"),
    ("印度尼西亚语", "yindunixiyayu"), ("土耳其语", "tuerqiyu"), ("丹麦语", "danmaiyu"),
    ("泰米尔语", "taimieryu"), ("荷兰语", "helanyu"), ("泰卢固语", "tailuguyu"),
    ("挪威语", "nuoweiyu"), ("越南语", "yuenanyu"), ("波斯语", "bosiyu"),
    ("无对白", "wuduibai"),
]


def _opts(pairs):
    return [{"n": n, "v": v} for n, v in pairs]


def _fallback_filters():
    out = {}
    for c in CLASSES:
        tid = c["type_id"]
        out[tid] = [
            {"key": "class", "name": "分类", "value": _opts(_CLASS_OPTIONS.get(tid, [("全部", "")]))},
            {"key": "area", "name": "地区", "value": _opts(_AREA_OPTIONS)},
            {"key": "year", "name": "年份", "value": _opts(_YEAR_OPTIONS)},
            {"key": "genre", "name": "题材", "value": _opts(_GENRE_OPTIONS)},
            {"key": "lang", "name": "语言", "value": _opts(_LANG_OPTIONS)},
        ]
    return out


# ===================== 通用清洗 / 解析工具 =====================
def _clean(s):
    try:
        s = _html.unescape(str(s or ""))
        s = re.sub(r'\s+', ' ', s).strip()
        return s
    except Exception:
        return ""


def _strip_tags(s):
    try:
        s = str(s or "")
        s = re.sub(r'<br\s*/?>', ' ', s, flags=re.I)
        s = re.sub(r'<[^>]+>', '', s)
        return _html.unescape(s)
    except Exception:
        return ""


def _clean_text(s):
    return _clean(_strip_tags(s))


def _int(s, default=0):
    try:
        m = re.search(r'-?\d+', str(s or '').replace(',', ''))
        return int(m.group(0)) if m else default
    except Exception:
        return default


def _attr(attrs, name):
    try:
        m = re.search(r'\b' + re.escape(name) + r'\s*=\s*["\']([^"\']*)["\']',
                      str(attrs or ''), re.I)
        return _html.unescape(m.group(1)) if m else ""
    except Exception:
        return ""


def _has_class(attrs, cls):
    try:
        return bool(re.search(r'class\s*=\s*["\'][^"\']*\b' + re.escape(cls) + r'\b',
                              str(attrs or ''), re.I))
    except Exception:
        return False


def _join_names(v):
    try:
        parts = [x.strip() for x in re.split(r'[，,/、;；]+', str(v or '')) if x.strip()]
        out = []
        for p in parts:
            if p not in out:
                out.append(p)
        return ', '.join(out)
    except Exception:
        return ''


def _unescape_js(s):
    try:
        s = str(s or '')
        def _u(m):
            try:
                return chr(int(m.group(1), 16))
            except Exception:
                return m.group(0)
        s = re.sub(r'%u([0-9a-fA-F]{4})', _u, s)
        return urllib.parse.unquote(s)
    except Exception:
        return str(s or '')


def _decode_player_url(raw, encrypt):
    s = str(raw or "").strip()
    enc = str(encrypt if encrypt is not None else "0").strip()
    try:
        if enc == "1":
            return _unescape_js(s)
        if enc == "2":
            pad = '=' * ((4 - len(s) % 4) % 4)
            try:
                dec = base64.b64decode(s + pad).decode('utf-8', 'ignore')
            except Exception:
                dec = base64.b64decode(s + pad).decode('latin-1', 'ignore')
            return _unescape_js(dec)
    except Exception:
        pass
    return s


# 卡片
_RE_CARD = re.compile(
    r'<article\b[^>]*class\s*=\s*["\'][^"\']*\bfilm-card\b[^"\']*["\'][^>]*>([\s\S]*?)</article>',
    re.I)
_RE_IMG_TAG = re.compile(r'<img\b([^>]*)>', re.I)
_RE_H3_A = re.compile(r'<h3\b[^>]*>[\s\S]*?<a\b[^>]*>([\s\S]*?)</a>', re.I)
_RE_STATUS = re.compile(
    r'<span\b[^>]*class\s*=\s*["\'][^"\']*\bfilm-status\b[^"\']*["\'][^>]*>([\s\S]*?)</span>',
    re.I)
_RE_DETAIL_ID = re.compile(r'/voddetail/(\d+)\.html', re.I)
_RE_PAGE_COUNT = re.compile(r'第\s*\d+\s*/\s*(\d+)\s*页')
_RE_TITLE = re.compile(r'<title\b[^>]*>([\s\S]*?)</title>', re.I)
_RE_LAST_HREF = re.compile(r'<a\b([^>]*)>\s*末页\s*</a>', re.I)
_RE_VODPLAY = re.compile(r'/vodplay/(\d+)-(\d+)-(\d+)\.html', re.I)


class Spider(_BaseSpider):

    def getName(self):
        return NAME

    # ===================== 生命周期 =====================
    def init(self, extend=""):
        try:
            self.extend = json.loads(extend) if extend else {}
        except Exception:
            self.extend = {}
        self.site_url = HOST
        self._m51_sess = None
        self._filters_cache = None
        self._filters_warm_started = False
        self._filters_lock = threading.Lock()
        self._player_cache = {}
        self._last_search_ts = 0.0
        self._adult_extra = set()
        self._adult_lock = threading.Lock()
        self._adult_last_refresh = 0.0
        self._adult_warm_started = False
        self._total_cache = {}
        self._total_cache_lock = threading.Lock()
        self.log("init: host=%s ua=Chrome126" % self.site_url)

    def destroy(self):
        try:
            if getattr(self, '_m51_sess', None) is not None:
                try:
                    self._m51_sess.close()
                except Exception:
                    pass
            self._m51_sess = None
            self._player_cache = {}
        except Exception:
            pass

    def close(self):
        self.destroy()

    def localProxy(self, param):
        return [200, "image/jpeg", b"", ""]

    def isVideoFormat(self, url):
        try:
            u = str(url or "").lower()
            return (".m3u8" in u or ".m3u" in u or ".mp4" in u or ".flv" in u)
        except Exception:
            return False

    def manualVideoCheck(self):
        return False

    def log(self, *a, **kw):
        try:
            print("[meili51]", *a)
        except Exception:
            pass

    def _ensure(self):
        if not hasattr(self, '_m51_sess'):
            self.init("")

    # ===================== 网络层 =====================
    def _get_session(self):
        self._ensure()
        if getattr(self, '_m51_sess', None) is not None:
            return self._m51_sess
        try:
            import requests
        except Exception as e:
            self.log("requests import FAIL:", e)
            return None
        try:
            s = requests.Session()
            s.headers.update({
                "User-Agent": UA,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "zh-CN,zh;q=0.9",
                "Connection": "keep-alive",
            })
            adapter = requests.adapters.HTTPAdapter(
                pool_connections=8, pool_maxsize=8, max_retries=0)
            s.mount('http://', adapter)
            s.mount('https://', adapter)
            self._m51_sess = s
        except Exception as e:
            self.log("session init FAIL:", e)
            self._m51_sess = None
        return self._m51_sess

    def _reset_session(self):
        try:
            if getattr(self, '_m51_sess', None) is not None:
                self._m51_sess.close()
        except Exception:
            pass
        self._m51_sess = None

    def _abs_url(self, url):
        u = str(url or "").strip()
        if not u:
            return ""
        if u.startswith("//"):
            u = "https:" + u
        if u.startswith("http://") or u.startswith("https://"):
            return u
        if u.startswith("/"):
            return self.site_url + u
        return urllib.parse.urljoin(self.site_url + "/", u)

    def _get_html(self, url, tries=4, timeout=20):
        """站内页面 GET（无 Referer；失败重试，绝不抛异常）"""
        self._ensure()
        full = self._abs_url(url)
        last_err = ""
        for attempt in range(max(1, tries)):
            s = self._get_session()
            if s is None:
                return ""
            try:
                r = s.get(full, timeout=timeout, allow_redirects=True)
                try:
                    r.encoding = 'utf-8'
                except Exception:
                    pass
                text = r.text or ''
                code = getattr(r, 'status_code', 0)
                if code == 200 and text.strip():
                    return text
                last_err = "status=%s len=%d" % (code, len(text))
                if code in (403, 404, 408, 429, 500, 502, 503, 504):
                    # 站内搜索页/冷门页偶发瞬时 404「页面走丢了」, 重试可恢复, 不能当死链直接返回
                    time.sleep(0.9 + 0.8 * attempt)
                else:
                    time.sleep(0.4 + 0.4 * attempt)
            except Exception as e:
                last_err = "%s: %s" % (type(e).__name__, str(e)[:100])
                time.sleep(0.6 + 0.6 * attempt)
        self.log("GET FAIL %s -> %s" % (full[:120], last_err))
        return ""

    def _mirror_urls(self, url):
        """jimaoys 节点互为镜像(78-99 可用, 个别节点会被 WAF 临时 403/503),
        失败时按节点轮换同 path 的其它镜像, 不改写 path/query。"""
        try:
            p = urllib.parse.urlsplit(url)
            m = re.match(r'^jimaoys(\d+)\.com$', p.hostname or '', re.I)
            if not m:
                return [url]
            orig = int(m.group(1))
            order = [95, 96, 97, 98, 99, 78, 83, 82, 81, 80, 79, 84, 85, 86, 87, 88, 89, 90, 91, 92, 93, 94]
            nums = [orig] + [n for n in order if n != orig]
            return [urllib.parse.urlunsplit((p.scheme, 'jimaoys%d.com' % n, p.path, p.query, p.fragment)) for n in nums]
        except Exception:
            return [url]

    def _stream_get(self, url, tries=4, timeout=25):
        """CDN 直链/外链播放器 GET: 仅 Chrome UA, 绝不带 Referer;
        对 jimaoys 镜像节点 403/503 自动换节点重试(不把 94 等坏节点当死链)。"""
        self._ensure()
        full = self._abs_url(url)
        mirrors = self._mirror_urls(full)
        max_attempts = max(1, tries)
        if len(mirrors) > 1:
            max_attempts = max(max_attempts, min(len(mirrors), 6))
        last_err = ""
        try:
            import requests as _requests
        except Exception:
            _requests = None
        for attempt in range(max_attempts):
            target = mirrors[attempt % len(mirrors)] if mirrors else full
            if _requests is None:
                s = self._get_session()
                if s is None:
                    return None
                getter = lambda: s.get(target, headers={"User-Agent": UA}, timeout=timeout, allow_redirects=True)
            else:
                getter = lambda: _requests.get(target, headers={"User-Agent": UA}, timeout=timeout, allow_redirects=True)
            try:
                r = getter()
                try:
                    r.encoding = 'utf-8'
                except Exception:
                    pass
                text = r.text or ''
                code = getattr(r, 'status_code', 0)
                if code == 200 and text:
                    low = text[:300].lower()
                    if 'access_denied' in low and len(text) < 500:
                        last_err = "access_denied body"
                    else:
                        return r
                else:
                    last_err = "status=%s len=%d" % (code, len(text))
                if code in (403, 408, 429, 500, 502, 503, 504):
                    time.sleep(0.45 + 0.35 * attempt)
                else:
                    time.sleep(0.3 + 0.3 * attempt)
            except Exception as e:
                last_err = "%s: %s" % (type(e).__name__, str(e)[:100])
                time.sleep(0.5 + 0.4 * attempt)
        self.log("STREAM GET FAIL %s -> %s" % (full[:120], last_err))
        return None

    # ===================== 首页筛选面板（运行时解析 + 静态兜底 + 缓存） =====================
    def _filter_value(self, key, href, text):
        try:
            href = _html.unescape(str(href or ""))
            text = _clean_text(text)
            if key in ("area", "year", "lang"):
                if text == "全部" or not href:
                    return ""
                path = urllib.parse.urlsplit(self._abs_url(href)).path
                if '/vodshow/' in path:
                    tail = path.split('/vodshow/', 1)[1]
                    tail = tail.split('.html')[0]
                    tokens = tail.split('-')
                    idx = {'area': 1, 'lang': 4, 'year': 11}.get(key, -1)
                    if 0 <= idx < len(tokens) and tokens[idx]:
                        return urllib.parse.unquote(tokens[idx]).strip()
                if '/vodtype/' in path:
                    tail = path.split('/vodtype/', 1)[1].split('.html')[0]
                    tokens = tail.split('-')
                    # 兼容 /vodtype/2-1/area/x 已被上面 /vodshow 处理; 此处仅兜底
                    if key == 'year':
                        m = re.search(r'year/([^/]+)', path)
                        if m:
                            return urllib.parse.unquote(m.group(1))
                    if key == 'area':
                        m = re.search(r'area/([^/]+)', path)
                        if m:
                            return urllib.parse.unquote(m.group(1))
                    if key == 'lang':
                        m = re.search(r'lang/([^/]+)', path)
                        if m:
                            return urllib.parse.unquote(m.group(1))
                if key == 'year':
                    m = re.search(r'([0-9]{4})\.html$', path)
                    if m:
                        return m.group(1)
                return ""
            if key == "class":
                if text == "全部" or not href:
                    return ""
                m = re.search(r'/vodshow/(\d+)-', href) or re.search(r'/vodtype/(\d+)\.html', href)
                return m.group(1) if m else ""
            if key == "genre":
                if not href or text.startswith("全部"):
                    return ""
                path = urllib.parse.urlsplit(self._abs_url(href)).path
                if path == '/genre.html' or '/genre/' not in path:
                    return ""
                slug = path.split('/genre/', 1)[1].split('.html')[0].strip('/')
                return urllib.parse.unquote(slug)
        except Exception:
            return ""
        return ""

    def _parse_filter_rows(self, html):
        try:
            ms = re.search(
                r'<section\b[^>]*class\s*=\s*["\'][^"\']*\bfilters\b[^"\']*["\'][^>]*>([\s\S]*?)</section>',
                html or '', re.I)
            if not ms:
                return None
            sec = ms.group(1)
            starts = [m.start() for m in re.finditer(
                r'<div\b[^>]*class\s*=\s*["\'][^"\']*\bfilter-row\b[^"\']*["\'][^>]*>', sec, re.I)]
            if not starts:
                return None
            rows = []
            for i, st in enumerate(starts):
                en = starts[i + 1] if i + 1 < len(starts) else len(sec)
                block = sec[st:en]
                mname = re.search(r'<strong\b[^>]*>([\s\S]*?)</strong>', block, re.I)
                if not mname:
                    continue
                row_name = _clean_text(mname.group(1))
                key = {"分类": "class", "地区": "area", "年份": "year",
                       "题材": "genre", "语言": "lang"}.get(row_name)
                if not key:
                    continue
                opts = []
                seen = set()
                for am in re.finditer(r'<a\b([^>]*)>([\s\S]*?)</a>', block, re.I):
                    attrs, inner = am.group(1), am.group(2)
                    href = _attr(attrs, "href")
                    if not href:
                        continue
                    name = _clean_text(inner)
                    if not name:
                        continue
                    val = self._filter_value(key, href, name)
                    nkey = (name, val)
                    if nkey in seen:
                        continue
                    seen.add(nkey)
                    opts.append({"n": name, "v": val})
                if not opts:
                    continue
                if key == "class":
                    # 成人/伦理子分类无条件剔除(伦理片/写真热舞/擦边短剧)
                    opts = [x for x in opts if not _is_adult_class_opt(x.get("n"), x.get("v"))]
                    if not opts:
                        continue
                    # TVBox 首项默认选中: 将站点排在最后的「全部」提到首位, 其余子类原序不变
                    all_items = [x for x in opts if x["v"] == "" and x["n"] == "全部"]
                    rest = [x for x in opts if not (x["v"] == "" and x["n"] == "全部")]
                    opts = (all_items[:1] or [{"n": "全部", "v": ""}]) + rest
                rows.append({"key": key, "name": row_name, "value": opts})
            return rows if rows else None
        except Exception as e:
            self.log("parse filter rows ERR:", e)
            return None

    def _warm_filters_async(self):
        if getattr(self, '_filters_warm_started', False):
            return
        self._filters_warm_started = True

        def worker():
            out = {}
            try:
                import requests as _rq
                for c in CLASSES:
                    tid = c["type_id"]
                    try:
                        s = _rq.Session()
                        s.headers.update({"User-Agent": UA, "Accept-Language": "zh-CN,zh;q=0.9"})
                        r = s.get(HOST + "/vodtype/" + tid + ".html",
                                  timeout=(4.0, 8.0), allow_redirects=True)
                        try:
                            r.encoding = 'utf-8'
                        except Exception:
                            pass
                        groups = self._parse_filter_rows(r.text or '')
                        if groups:
                            out[tid] = groups
                        s.close()
                    except Exception as e:
                        self.log("warm filters tid=%s ERR: %s" % (tid, str(e)[:80]))
            except Exception as e:
                self.log("warm filters import ERR:", e)
            try:
                if out:
                    merged = _fallback_filters()
                    for tid, groups in out.items():
                        merged[tid] = groups
                    with self._filters_lock:
                        self._filters_cache = merged
                    self.log("filters refreshed tids=%s" % ",".join(sorted(out.keys())))
            except Exception as e:
                self.log("warm filters merge ERR:", e)

        try:
            t = threading.Thread(target=worker)
            t.daemon = True
            t.start()
        except Exception as e:
            self.log("warm filters thread ERR:", e)

    # ===================== 成人/伦理片剔除（全站列表/搜索/详情统一拦截） =====================
    def _is_adult_id(self, vid):
        try:
            sid = str(vid or '').strip()
            if not sid:
                return False
            if sid in _load_adult_ids():
                return True
            extra = getattr(self, '_adult_extra', None)
            return bool(extra and sid in extra)
        except Exception:
            return False

    def _is_adult_video(self, v):
        try:
            # 严格精确：仅成人子分类(39/40/66) ID 判定，绝不按标题关键词误杀正常影片
            return self._is_adult_id(v.get("vod_id"))
        except Exception:
            return False

    def _filter_adult(self, videos):
        try:
            return [v for v in (videos or []) if not self._is_adult_video(v)]
        except Exception:
            return videos or []

    def _harvest_adult_ids(self, html):
        try:
            for c in self._extract_cards(html):
                vid = str(c.get("vod_id") or "").strip()
                if vid:
                    with self._adult_lock:
                        self._adult_extra.add(vid)
        except Exception:
            pass

    def _refresh_adult_ids(self, pages=2):
        """从三个成人子分类最新页增量刷新 ID（新上传的成人片实时拦截）"""
        try:
            now = time.time()
            if now - getattr(self, '_adult_last_refresh', 0.0) < 60:
                return
            self._adult_last_refresh = now
            for tid in ADULT_TIDS:
                for pg in range(1, pages + 1):
                    u = self.site_url + "/vodtype/" + tid + (".html" if pg <= 1 else "-%d.html" % pg)
                    h = self._get_html(u, tries=2, timeout=18)
                    if h:
                        self._harvest_adult_ids(h)
        except Exception as e:
            self.log("refresh adult ids ERR:", e)

    def _warm_adult_ids_async(self):
        # V2.2: 每 60s 允许再次后台刷新（修复 V2/V2.1 只启动一次导致增量永不执行的问题）
        try:
            now = time.time()
            if now - getattr(self, '_adult_last_refresh', 0.0) < 60:
                return
            if getattr(self, '_adult_warm_started', False):
                return
            self._adult_warm_started = True
        except Exception:
            return

        def worker():
            try:
                self._refresh_adult_ids(pages=2)
            except Exception as e:
                self.log("warm adult ids ERR:", e)
            finally:
                self._adult_warm_started = False

        try:
            t = threading.Thread(target=worker)
            t.daemon = True
            t.start()
        except Exception:
            self._adult_warm_started = False

    # ===================== 实时总数辅助（成人子分类扣除，TTL 45s 内不重复抓） =====================
    def _cache_get(self, key, ttl=45):
        try:
            with self._total_cache_lock:
                hit = self._total_cache.get(key)
                if hit and (time.time() - hit[0]) < ttl:
                    return hit[1]
        except Exception:
            pass
        return None

    def _cache_set(self, key, val):
        try:
            with self._total_cache_lock:
                self._total_cache[key] = (time.time(), val)
        except Exception:
            pass

    def _excluded_child_display_total(self, tid):
        key = ("disp", str(tid))
        hit = self._cache_get(key, 45)
        if hit is not None:
            return hit
        h = self._get_html(self.site_url + "/vodtype/" + str(tid) + ".html", tries=4, timeout=25)
        if not h:
            return None
        self._harvest_adult_ids(h)
        dt = self._display_total(h)
        if dt is not None:
            self._cache_set(key, dt)
        return dt

    def _excluded_display_sum(self, base_tid):
        children = ADULT_RELATED.get(str(base_tid), ())
        if not children:
            return 0
        total, ok = 0, False
        for c in children:
            dt = self._excluded_child_display_total(c)
            if dt is not None:
                total += dt
                ok = True
        return total if ok else 0

    def _tail_total_for(self, tid, ext, limit=SHOW_LIMIT):
        """按站点分页条尾页实抓算某 tid+筛选 的原始总数（不扣成人）"""
        ext2 = self._norm_ext(ext)
        ext2.pop("class", None)
        ext2.pop("genre", None)
        key = ("tail", str(tid), json.dumps(ext2, sort_keys=True, ensure_ascii=False), limit)
        hit = self._cache_get(key, 45)
        if hit is not None:
            return hit
        url = self._build_category_url(tid, ext2, 1)
        html = self._get_html(url, tries=4, timeout=25)
        pc = self._pagecount(html) if html else 1
        if pc < 1:
            pc = 1
        if pc <= 1:
            total = len(self._extract_cards(html)) if html else 0
        else:
            tail_url = self._build_category_url(tid, ext2, pc)
            tail_html = self._get_html(tail_url, tries=4, timeout=25)
            if tail_html:
                tail_n = len(self._extract_cards(tail_html))
            else:
                tail_n = limit
            total = (pc - 1) * limit + tail_n
        out = {"total": total, "pagecount": pc}
        self._cache_set(key, out)
        return out

    def _adult_filtered_total(self, base_tid, ext):
        children = ADULT_RELATED.get(str(base_tid), ())
        if not children:
            return 0
        ext2 = self._norm_ext(ext)
        ext2.pop("class", None)
        ext2.pop("genre", None)
        results = {}

        def work(c):
            try:
                results[c] = _int(self._tail_total_for(c, ext2).get("total"), 0)
            except Exception:
                results[c] = 0

        threads = []
        for c in children:
            t = threading.Thread(target=work, args=(c,))
            t.daemon = True
            t.start()
            threads.append(t)
        for t in threads:
            t.join(timeout=22)
        return sum(results.values())

    # ===================== 卡片解析 =====================
    def _extract_cards(self, html):
        videos = []
        seen = set()
        if not html:
            return videos
        for m in _RE_CARD.finditer(html):
            blk = m.group(1)
            hm = _RE_DETAIL_ID.search(blk)
            if not hm:
                continue
            vid = hm.group(1)
            if vid in seen:
                continue
            seen.add(vid)
            tm = _RE_H3_A.search(blk)
            name = _clean_text(tm.group(1)) if tm else ""
            pic = ""
            im = _RE_IMG_TAG.search(blk)
            if im:
                attrs = im.group(1)
                pic = _attr(attrs, "src") or _attr(attrs, "data-original") or _attr(attrs, "data-src")
            if not name:
                ma = re.search(r'<img\b[^>]*alt\s*=\s*["\']([^"\']*)["\']', blk, re.I)
                name = _clean(_attr(ma.group(0), "alt")) if ma else ""
            if not name:
                name = "影片" + vid
            if not pic:
                pic = DEFAULT_PIC
            elif pic.startswith("//"):
                pic = "https:" + pic
            elif pic.startswith("/"):
                pic = HOST + pic
            rm = _RE_STATUS.search(blk)
            remark = _clean_text(rm.group(1)) if rm else ""
            videos.append({
                "vod_id": vid,
                "vod_name": name[:120],
                "vod_pic": pic,
                "vod_remarks": remark,
                "vod_subtitle": "",
            })
        return videos

    # ===================== 分页/总数 =====================
    def _pagecount(self, html):
        try:
            if not html:
                return 1
            m = _RE_PAGE_COUNT.search(html)
            if m:
                n = _int(m.group(1), 1)
                return n if n >= 1 else 1
            lm = _RE_LAST_HREF.search(html)
            if lm:
                href = _attr(lm.group(1), "href")
                m2 = re.search(r'-(\d+)\.html(?:\?|$)', href) or re.search(r'/(\d+)/?$', href)
                if m2:
                    n = _int(m2.group(1), 1)
                    return n if n >= 1 else 1
            return 1
        except Exception:
            return 1

    def _display_total(self, html):
        """站点标题里明确显示的总数: 共N部 / （N部）"""
        try:
            mt = _RE_TITLE.search(html or "")
            if not mt:
                return None
            title = _clean_text(mt.group(1))
            m = re.search(r'共\s*([\d,]+)\s*部', title)
            if not m:
                m = re.search(r'[（(]\s*([\d,]+)\s*部\s*[）)]', title)
            if m:
                return _int(m.group(1), 0)
        except Exception:
            pass
        return None

    def _extract_last_page_digits(self, html):
        try:
            m = _RE_PAGE_COUNT.search(html or '')
            if m:
                return _int(m.group(1), 1)
            lm = _RE_LAST_HREF.search(html or '')
            if lm:
                href = _attr(lm.group(1), "href")
                mm = re.search(r'-(\d+)\.html', href)
                if mm:
                    return _int(mm.group(1), 1)
        except Exception:
            pass
        return 1

    # ===================== 分类/筛选 URL 构造 =====================
    def _norm_ext(self, extend):
        if isinstance(extend, str):
            try:
                extend = json.loads(extend)
            except Exception:
                extend = {}
        if not isinstance(extend, dict):
            extend = {}
        out = {}
        for k, v in extend.items():
            sv = str(v if v is not None else "").strip()
            if sv in ("", "全部", "全部题材 ↗", "全部题材"):
                continue
            out[str(k)] = sv
        return out

    def _build_category_url(self, tid, ext, page):
        ext = ext or {}
        page = max(1, _int(page, 1))
        genre = str(ext.get("genre") or "").strip()
        if genre:
            slug = urllib.parse.quote(genre, safe='')
            if page <= 1:
                return self.site_url + "/genre/" + slug + ".html"
            return self.site_url + "/genre/" + slug + "-" + str(page) + ".html"
        base_tid = str(ext.get("class") or tid or "").strip()
        if not re.match(r'^\d+$', base_tid):
            m = re.search(r'(\d+)', str(tid or ''))
            base_tid = m.group(1) if m else "1"
        area = str(ext.get("area") or "").strip()
        lang = str(ext.get("lang") or "").strip()
        year = str(ext.get("year") or "").strip()
        if not area and not lang and not year:
            if page <= 1:
                return self.site_url + "/vodtype/" + base_tid + ".html"
            return self.site_url + "/vodtype/" + base_tid + "-" + str(page) + ".html"
        url = self.site_url + "/vodtype/" + base_tid + "-" + str(page)
        if area:
            url += "/area/" + urllib.parse.quote(area, safe='')
        if lang:
            url += "/lang/" + urllib.parse.quote(lang, safe='')
        if year:
            url += "/year/" + urllib.parse.quote(year, safe='')
        return url + ".html"

    def _build_search_url(self, keyword, page):
        kw = urllib.parse.quote(str(keyword or "").strip(), safe='')
        return self.site_url + "/vodsearch/" + kw + "----------" + str(page) + "---.html"

    # ===================== 契约方法: 首页 =====================
    def homeContent(self, filter=False):
        try:
            # 首屏零网络：立即返回实测静态筛选面板，同时后台线程拉取线上面板刷新
            self._ensure()
            self._warm_filters_async()
            self._warm_adult_ids_async()
            filters = None
            try:
                with self._filters_lock:
                    filters = self._filters_cache
            except Exception:
                filters = None
            if not isinstance(filters, dict) or not filters:
                filters = _fallback_filters()
            return {"class": [dict(c) for c in CLASSES], "filters": filters}
        except Exception as e:
            self.log("homeContent ERR:", e)
            return {"class": [dict(c) for c in CLASSES], "filters": _fallback_filters()}

    def homeVideoContent(self):
        try:
            self._ensure()
            self._warm_adult_ids_async()
            html = self._get_html(self.site_url + "/", tries=4, timeout=25)
            videos = self._extract_cards(html)
            if not videos:
                html2 = self._get_html(self.site_url + "/vod/index.html", tries=3, timeout=25)
                videos = self._extract_cards(html2)
            raw_n = len(videos)
            videos = self._filter_adult(videos)
            self.log("home cards=%d (剔除成人 %d)" % (len(videos), raw_n - len(videos)))
            return {"list": videos}
        except Exception as e:
            self.log("homeVideoContent ERR:", e)
            return {"list": []}

    # ===================== 契约方法: 分类/筛选 =====================
    def categoryContent(self, tid, pg, filter=False, extend=None):
        try:
            self._ensure()
            page = max(1, _int(pg, 1))
            ext = self._norm_ext(extend)
            self._warm_adult_ids_async()
            genre = str(ext.get("genre") or "").strip()
            limit = GENRE_LIMIT if genre else SHOW_LIMIT
            base_tid = str(ext.get("class") or tid or "").strip()
            if str(tid) in ADULT_TIDS or base_tid in ADULT_TIDS:
                self.log("category BLOCK adult tid=%s ext=%s" % (tid, ext))
                return {"list": [], "page": 1, "pagecount": 1,
                        "limit": limit, "total": 0}
            url = self._build_category_url(tid, ext, page)
            self.log("category tid=%s page=%s ext=%s url=%s" % (tid, page, ext, url))
            html = self._get_html(url, tries=4, timeout=25)
            raw_videos = self._extract_cards(html)
            videos = self._filter_adult(raw_videos)
            pagecount = self._pagecount(html) if html else 1
            if pagecount < 1:
                pagecount = 1

            shown_total = self._display_total(html) if html else None
            raw_total = None
            if shown_total is not None and shown_total > 0:
                raw_total = shown_total
            elif raw_videos:
                if pagecount <= 1:
                    raw_total = len(raw_videos) if page == 1 else (page - 1) * limit + len(raw_videos)
                elif page == pagecount:
                    raw_total = (pagecount - 1) * limit + len(raw_videos)
                else:
                    tail_url = self._build_category_url(tid, ext, pagecount)
                    tail_html = self._get_html(tail_url, tries=3, timeout=25)
                    if tail_html:
                        tail_cards = self._extract_cards(tail_html)
                        tail_n = len(tail_cards)
                    else:
                        tail_n = len(raw_videos)
                        self.log("  tail fetch FAIL page=%s, fallback tail_n=%d" % (pagecount, tail_n))
                    raw_total = (pagecount - 1) * limit + tail_n
            else:
                raw_total = 0

            total = raw_total or 0
            # 父分类(电影/短剧)混有成人子分类内容: 展示总数实时扣除对应成人子分类总数
            if not genre and base_tid in ADULT_RELATED:
                if shown_total is not None and shown_total > 0:
                    total = max(0, shown_total - self._excluded_display_sum(base_tid))
                elif total > 0:
                    adult_n = self._adult_filtered_total(base_tid, ext)
                    total = max(0, total - adult_n)
                    self.log("  adult subcats deducted=%d clean_total=%d" % (adult_n, total))

            # 若筛选页/尾页当前为空但标题有显示总数(例如翻过末页), total 保留显示数; 否则空页给 0/既有总数
            if total is None:
                total = 0
            self.log("  cards=%d(raw=%d) pagecount=%d total=%s limit=%d" % (
                len(videos), len(raw_videos), pagecount, total, limit))
            return {"list": videos, "page": page, "pagecount": pagecount,
                    "limit": limit, "total": total}
        except Exception as e:
            self.log("categoryContent ERR:", e)
            return {"list": [], "page": 1, "pagecount": 1,
                    "limit": SHOW_LIMIT, "total": 0}

    # ===================== 契约方法: 搜索 =====================
    def _search_fetch(self, kw, page):
        now = time.time()
        gap = 0.5 - (now - getattr(self, '_last_search_ts', 0.0))
        if gap > 0:
            time.sleep(gap)
        self._last_search_ts = time.time()
        url = self._build_search_url(kw, page)
        html = self._get_html(url, tries=5, timeout=28)
        return html, self._extract_cards(html)

    def _search_once(self, key, pg):
        page = max(1, _int(pg, 1))
        kw = str(key or "").strip()
        if not kw:
            return {"list": [], "page": 1, "pagecount": 1,
                    "limit": SEARCH_LIMIT, "total": 0}
        self._warm_adult_ids_async()
        html, raw_videos = self._search_fetch(kw, page)
        videos = self._filter_adult(raw_videos)
        pagecount = self._pagecount(html) if html else 1
        if pagecount < 1:
            pagecount = 1
        if not raw_videos:
            return {"list": [], "page": page, "pagecount": pagecount,
                    "limit": SEARCH_LIMIT, "total": 0}
        if pagecount <= 1:
            total = len(videos) if page == 1 else 0
        elif page == pagecount:
            total = (pagecount - 1) * SEARCH_LIMIT + len(raw_videos)
        else:
            tail_url = self._build_search_url(kw, pagecount)
            tail_html = self._get_html(tail_url, tries=4, timeout=28)
            if tail_html:
                tail_n = len(self._extract_cards(tail_html))
            else:
                tail_n = len(raw_videos)
                self.log("  search tail FAIL page=%s fallback tail_n=%d" % (pagecount, tail_n))
            total = (pagecount - 1) * SEARCH_LIMIT + tail_n
        self.log("search kw=%s page=%s cards=%d(raw=%d) pagecount=%d total=%d" % (
            kw, page, len(videos), len(raw_videos), pagecount, total))
        return {"list": videos, "page": page, "pagecount": pagecount,
                "limit": SEARCH_LIMIT, "total": total}

    def searchContent(self, key, quick=False, pg="1"):
        try:
            self._ensure()
            return self._search_once(key, pg)
        except Exception as e:
            self.log("searchContent ERR:", e)
            return {"list": [], "page": 1, "pagecount": 1,
                    "limit": SEARCH_LIMIT, "total": 0}

    def searchContentPage(self, key, quick=False, pg="1"):
        return self.searchContent(key, quick, pg)

    # ===================== 详情解析工具 =====================
    def _parse_chip_nav(self, block):
        out = []
        for am in re.finditer(r'<a\b([^>]*)>([\s\S]*?)</a>', block or '', re.I):
            attrs, inner = am.group(1), am.group(2)
            if not _has_class(attrs, "chip"):
                continue
            out.append({"href": _attr(attrs, "href"), "text": _clean_text(inner)})
        return out

    def _parse_credits(self, html):
        meta = {}
        m = re.search(
            r'<dl\b[^>]*class\s*=\s*["\'][^"\']*\bcredits\b[^"\']*["\'][^>]*>([\s\S]*?)</dl>',
            html or '', re.I)
        if not m:
            return meta
        blk = m.group(1)
        for dm in re.finditer(r'<div\b[^>]*>(.*?)</div>', blk, re.I | re.S):
            inner = dm.group(1)
            lm = re.search(r'<dt\b[^>]*>([\s\S]*?)</dt>', inner, re.I)
            vm = re.search(r'<dd\b[^>]*>([\s\S]*?)</dd>', inner, re.I)
            if not lm or not vm:
                continue
            label = _clean_text(lm.group(1)).rstrip("：:")
            rawval = vm.group(1)
            # V2.3: 必须取整个 <dd> 的完整文本（纯文本 + <a> 混排），不能只取 <a> 文本，
            # 否则会漏掉未加链接的导演/演员（如 1978 版《西游记》导演只省 池广一夫、演员只省 3 人）。
            val = _clean_text(rawval)
            if label in ("导演", "演员", "主演"):
                val = _join_names(val)
            if label and val:
                meta[label] = val
        return meta

    def _parse_line_tabs(self, html):
        out = []
        if not html:
            return out
        mb = re.search(
            r'<nav\b[^>]*class\s*=\s*["\'][^"\']*\bline-tabs\b[^"\']*["\'][^>]*>([\s\S]*?)</nav>',
            html, re.I)
        scan = mb.group(1) if mb else html
        seen_sid = set()
        for am in re.finditer(r'<a\b([^>]*)>([\s\S]*?)</a>', scan, re.I):
            attrs, inner = am.group(1), am.group(2)
            if not _has_class(attrs, "line-tab"):
                continue
            href = _attr(attrs, "href")
            hm = _RE_VODPLAY.search(href)
            if not hm:
                continue
            vid, sid, nid = hm.group(1), hm.group(2), hm.group(3)
            if sid in seen_sid:
                continue
            seen_sid.add(sid)
            nm = re.search(
                r'<span\b[^>]*class\s*=\s*["\'][^"\']*\bline-tab-name\b[^"\']*["\'][^>]*>([\s\S]*?)</span>',
                inner, re.I)
            if nm:
                name = _clean_text(nm.group(1))
            else:
                name = _clean_text(inner)
                name = re.sub(r'\s*\d+\s*$', '', name).strip()
            cm = re.search(
                r'<span\b[^>]*class\s*=\s*["\'][^"\']*\bline-tab-count\b[^"\']*["\'][^>]*>([\s\S]*?)</span>',
                inner, re.I)
            count = _int(_clean_text(cm.group(1)), 0) if cm else 0
            active = bool(re.search(r'class\s*=\s*["\'][^"\']*\bactive\b', attrs, re.I))
            out.append({
                "name": name or ("线路" + sid),
                "sid": sid,
                "vid": vid,
                "href": "/vodplay/%s-%s-1.html" % (vid, sid),
                "count": count,
                "active": active,
            })
        return out

    def _parse_episodes(self, html, sid_filter=None):
        out = []
        seen = set()
        if not html:
            return out
        for am in re.finditer(r'<a\b([^>]*)>([\s\S]*?)</a>', html, re.I):
            attrs, inner = am.group(1), am.group(2)
            if not _has_class(attrs, "episode"):
                continue
            href = _attr(attrs, "href")
            hm = _RE_VODPLAY.search(href)
            if not hm:
                continue
            vid, sid, nid = hm.group(1), hm.group(2), hm.group(3)
            if sid_filter is not None and str(sid) != str(sid_filter):
                continue
            label = _clean_text(inner)
            if not label:
                continue
            key = (sid, nid)
            if key in seen:
                continue
            seen.add(key)
            out.append({
                "label": label,
                "href": "/vodplay/%s-%s-%s.html" % (vid, sid, nid),
                "vid": vid,
                "sid": sid,
                "nid": nid,
            })
        return out

    def _fetch_line_episodes(self, vid, tab, active_sid, detail_eps):
        sid = tab["sid"]
        if str(sid) == str(active_sid) and detail_eps:
            return detail_eps
        url = self._abs_url(tab["href"])
        for attempt in range(2):
            page = self._get_html(url, tries=3, timeout=25)
            eps = self._parse_episodes(page, sid)
            if not eps:
                eps = self._parse_episodes(page)
            if eps:
                return eps
            time.sleep(0.5 + attempt * 0.5)
        # 线路页偶发失败时, 用站点 line-tab-count 与当前线路选集一一换 sid 兜底
        cnt = _int(tab.get("count"), 0)
        if cnt and detail_eps and cnt == len(detail_eps):
            out = []
            for ep in detail_eps:
                out.append({
                    "label": ep["label"],
                    "href": "/vodplay/%s-%s-%s.html" % (vid, sid, ep["nid"]),
                    "vid": vid,
                    "sid": sid,
                    "nid": ep["nid"],
                })
            return out
        return []

    # ===================== 契约方法: 详情 =====================
    def detailContent(self, ids):
        try:
            self._ensure()
            raw = ""
            if isinstance(ids, (list, tuple)) and ids:
                raw = str(ids[0])
            elif ids:
                raw = str(ids)
            raw = raw.strip()
            if not raw:
                return {"list": []}
            vm = re.search(r'/voddetail/(\d+)\.html', raw)
            if vm:
                vid = vm.group(1)
            else:
                vm2 = re.search(r'(\d+)', raw)
                vid = vm2.group(1) if vm2 else raw
            detail_url = self.site_url + "/voddetail/" + vid + ".html"
            self.log("detail: %s" % detail_url)
            if self._is_adult_id(vid):
                self.log("detail BLOCK adult vid=%s" % vid)
                return {"list": []}
            html = self._get_html(detail_url, tries=4, timeout=25)
            if not html:
                return {"list": []}

            # 片名
            name = ""
            mh = re.search(r'<h1\b[^>]*>([\s\S]*?)</h1>', html, re.I)
            if mh:
                name = _clean_text(mh.group(1))
            if not name:
                mt = _RE_TITLE.search(html)
                if mt:
                    name = _clean_text(mt.group(1)).split('免费')[0].strip('《》 ')
            name = name or vid

            # 封面
            pic = ""
            mp = re.search(
                r'<div\b[^>]*class\s*=\s*["\'][^"\']*\bdetail-poster\b[^"\']*["\'][^>]*>([\s\S]*?)</div>',
                html, re.I)
            if mp:
                im = _RE_IMG_TAG.search(mp.group(1))
                if im:
                    pic = _attr(im.group(1), "src") or _attr(im.group(1), "data-original") or _attr(im.group(1), "data-src")
            if not pic:
                mo = re.search(r'<meta\b[^>]*property\s*=\s*["\']og:image["\'][^>]*content\s*=\s*["\']([^"\']+)["\']', html, re.I)
                if not mo:
                    mo = re.search(r'<meta\b[^>]*content\s*=\s*["\']([^"\']+)["\'][^>]*property\s*=\s*["\']og:image["\']', html, re.I)
                if mo:
                    pic = mo.group(1)
            if not pic:
                pic = DEFAULT_PIC
            elif pic.startswith("//"):
                pic = "https:" + pic
            elif pic.startswith("/"):
                pic = self.site_url + pic

            # 别名 + 更新时间 -> vod_subtitle
            alt = ""
            ma = re.search(
                r'<p\b[^>]*class\s*=\s*["\'][^"\']*\bdetail-subtitle\b[^"\']*["\'][^>]*>([\s\S]*?)</p>',
                html, re.I)
            if ma:
                alt = _clean_text(ma.group(1))
            update_at = ""
            mu = re.search(
                r'<p\b[^>]*class\s*=\s*["\'][^"\']*\bnf-dateupdate\b[^"\']*["\'][^>]*>([\s\S]*?)</p>',
                html, re.I)
            if mu:
                update_at = _clean_text(mu.group(1))
            if not update_at:
                mm = re.search(r'<meta\b[^>]*name\s*=\s*["\']dateUpdate["\'][^>]*content\s*=\s*["\']([^"\']+)["\']', html, re.I)
                if mm:
                    update_at = "更新时间：" + mm.group(1)
            # 按站点详情 DOM 可见顺序：更新时间 -> 别名（如 更新时间：2026-12-25 · 西游记（1978））
            sub_parts = []
            if update_at:
                sub_parts.append(update_at)
            if alt:
                sub_parts.append(alt)
            subtitle = " · ".join(sub_parts)

            # 评分
            score = ""
            ms = re.search(
                r'<span\b[^>]*class\s*=\s*["\'][^"\']*\bscore-badge\b[^"\']*["\'][^>]*>\s*([0-9]+(?:\.[0-9]+)?)',
                html, re.I)
            if ms:
                score = ms.group(1)
            if not score:
                ms2 = re.search(r'"ratingValue"\s*:\s*"([0-9]+(?:\.[0-9]+)?)"', html)
                if ms2:
                    score = ms2.group(1)
            if score in ("0", "0.0"):
                score = ""

            # chip-nav: 分类/年份/地区/语言/状态 + 同题材标签
            category_name, year, area, lang_chip, remarks = "", "", "", "", ""
            category_tid = ""
            tags = []
            mc = re.search(
                r'<div\b[^>]*class\s*=\s*["\'][^"\']*\bchip-nav\b[^"\']*["\'][^>]*>([\s\S]*?)</div>',
                html, re.I)
            if mc:
                main_chip_block = mc.group(1)
                for chip in self._parse_chip_nav(main_chip_block):
                    href, text = chip["href"], chip["text"]
                    if '/vodtype/' in href:
                        if not category_name:
                            category_name = text
                            mtid = re.search(r'/vodtype/(\d+)\.html', href)
                            category_tid = mtid.group(1) if mtid else ""
                    elif '/vodshow/' in href:
                        path = urllib.parse.urlsplit(self._abs_url(href)).path
                        tail = path.split('/vodshow/', 1)[1].split('.html')[0]
                        tokens = tail.split('-')
                        if len(tokens) >= 12:
                            if tokens[11] and not year:
                                year = text if re.fullmatch(r'\d{4}', text) else urllib.parse.unquote(tokens[11])
                            elif tokens[1] and not area:
                                area = text or urllib.parse.unquote(tokens[1])
                            elif tokens[4] and not lang_chip:
                                lang_chip = text or urllib.parse.unquote(tokens[4])
                        if not year and re.fullmatch(r'\d{4}', text):
                            year = text
                ma2 = re.search(
                    r'<span\b[^>]*class\s*=\s*["\'][^"\']*\baccent\b[^"\']*["\'][^>]*>([\s\S]*?)</span>',
                    main_chip_block, re.I)
                if ma2:
                    remarks = _clean_text(ma2.group(1))
            if category_tid in ADULT_TIDS or _is_adult_class_opt(category_name, category_tid):
                self.log("detail BLOCK adult category=%s vid=%s" % (category_name, vid))
                return {"list": []}
            # SAME TAG 板块的题材标签（按真实 section 块定位, 避免跨 section 误取主 chip-nav）
            tags = []
            for sm in re.finditer(r'<section\b[^>]*>([\s\S]*?)</section>', html, re.I):
                sec_inner = sm.group(1)
                if ('SAME TAG' not in sec_inner and '同题材' not in sec_inner):
                    continue
                tb = re.search(
                    r'<div\b[^>]*class\s*=\s*["\'][^"\']*\bchip-nav\b[^"\']*["\'][^>]*>([\s\S]*?)</div>',
                    sec_inner, re.I)
                if tb:
                    for sm2 in re.finditer(
                            r'<span\b[^>]*class\s*=\s*["\'][^"\']*\bchip\b[^"\']*["\'][^>]*>([\s\S]*?)</span>',
                            tb.group(1), re.I):
                        t = _clean_text(sm2.group(1))
                        if t:
                            tags.append(t)
                break

            credits = self._parse_credits(html)
            director = credits.get("导演", "")
            actor = credits.get("演员", "") or credits.get("主演", "")
            lang_credit = credits.get("语言", "")
            if not lang_chip:
                lang_chip = lang_credit
            if not year:
                me = re.search(r'THE\s+STORY\s*/\s*(\d{4})', html, re.I)
                if me:
                    year = me.group(1)
            if not area:
                area = ""

            # 简介：section.story p 全文优先，detail-summary 兜底
            intro = ""
            ms2 = re.search(
                r'<section\b[^>]*class\s*=\s*["\'][^"\']*\bstory\b[^"\']*["\'][^>]*>([\s\S]*?)</section>',
                html, re.I)
            if ms2:
                paras = re.findall(r'<p\b[^>]*>([\s\S]*?)</p>', ms2.group(1), re.I)
                if paras:
                    intro = _clean(" ".join(_strip_tags(p) for p in paras))
                else:
                    intro = _clean(_strip_tags(ms2.group(1)))
            if not intro:
                ms3 = re.search(
                    r'<p\b[^>]*class\s*=\s*["\'][^"\']*\bdetail-summary\b[^"\']*["\'][^>]*>([\s\S]*?)</p>',
                    html, re.I)
                if ms3:
                    intro = _clean(_strip_tags(ms3.group(1)))
            if intro in ("暂无简介", "暂无介绍", "暂无"):
                intro = ""
            content = INTRO_PREFIX + ("\n" + intro if intro else "")

            # 线路与选集
            tabs = self._parse_line_tabs(html)
            active_sid = ""
            for t in tabs:
                if t.get("active"):
                    active_sid = t["sid"]
                    break
            if not active_sid and tabs:
                active_sid = tabs[0]["sid"]
            detail_eps = self._parse_episodes(html, active_sid) if active_sid else []
            if not detail_eps and tabs:
                detail_eps = self._parse_episodes(html)

            play_from = []
            play_urls = []
            boot_lines = self._fetch_boot_lines(vid, detail_eps, tabs) if (tabs and detail_eps) else []
            if boot_lines:
                # 站点“高速播放器”内嵌播放器的线路选择层: 智能线路 + 线路1..N
                # 严格按 share-boot.sources 原序与 label 落成 TVBox 线路, 每集按线路 id 精确播放
                for src in boot_lines:
                    line_id = str(src.get("id") or "").strip()
                    if not line_id:
                        continue
                    line_name = src.get("label") or ("智能线路" if line_id == "smart" else line_id)
                    ep_strs = []
                    used = set()
                    for ep in detail_eps:
                        nid = str(ep.get("nid") or "").strip()
                        if not nid:
                            continue
                        token = "%s|/vodplay/%s-2-%s.html" % (line_id, vid, nid)
                        if token in used:
                            continue
                        used.add(token)
                        ep_strs.append("%s$%s" % (ep["label"], token))
                    if not ep_strs:
                        continue
                    play_from.append(line_name)
                    play_urls.append("#".join(ep_strs))
                self.log("  boot lines=%d: %s" % (len(play_from), ",".join(play_from)))
            if not play_from and tabs:
                for t in tabs:
                    eps = self._fetch_line_episodes(vid, t, active_sid, detail_eps)
                    if not eps:
                        self.log("  line %s sid=%s episodes empty" % (t.get("name"), t.get("sid")))
                        continue
                    ep_strs = []
                    used = set()
                    for ep in eps:
                        token = ep["href"]
                        if token in used:
                            continue
                        used.add(token)
                        ep_strs.append("%s$%s" % (ep["label"], token))
                    play_from.append(t["name"])
                    play_urls.append("#".join(ep_strs))
            elif not play_from and not tabs:
                # 极端兜底：无 line-tabs 时按详情页 episode 链默认单线
                all_eps = self._parse_episodes(html)
                if all_eps:
                    play_from.append("默认线路")
                    play_urls.append("#".join("%s$%s" % (e["label"], e["href"]) for e in all_eps))

            if not play_from:
                self.log("  detail no play lines: %s" % detail_url)
                # 仍返回详情元信息? 按契约详情 list 可无 play; 交壳子嗅探无意义; 给空
                return {"list": []}

            if not remarks:
                remarks = "%d条线路" % len(play_from)

            vclass_items = []
            if category_name:
                vclass_items.append(category_name)
            for t in tags:
                if t not in vclass_items:
                    vclass_items.append(t)
            vclass = ",".join(vclass_items)

            return {"list": [{
                "vod_id": vid,
                "vod_name": name,
                "vod_pic": pic,
                "vod_content": content,
                "vod_actor": actor,
                "vod_director": director,
                "vod_year": year,
                "vod_area": area,
                "vod_class": vclass,
                "vod_lang": lang_chip,
                "vod_score": score,
                "vod_subtitle": subtitle,
                "vod_remarks": remarks,
                "vod_play_from": "$$$".join(play_from),
                "vod_play_url": "$$$".join(play_urls),
            }]}
        except Exception as e:
            self.log("detailContent ERR:", e)
            return {"list": []}

    # ===================== 播放解析 =====================
    def _extract_player(self, html):
        try:
            m = re.search(r'player_aaaa\s*=\s*', html or '')
            if not m:
                return {}
            i = html.find('{', m.end())
            if i < 0:
                return {}
            depth, in_str, esc = 0, False, False
            for j in range(i, len(html)):
                c = html[j]
                if in_str:
                    if esc:
                        esc = False
                    elif c == '\\':
                        esc = True
                    elif c == '"':
                        in_str = False
                    continue
                if c == '"':
                    in_str = True
                elif c == '{':
                    depth += 1
                elif c == '}':
                    depth -= 1
                    if depth == 0:
                        raw = html[i:j + 1]
                        try:
                            return json.loads(raw)
                        except Exception as e:
                            self.log("player JSON parse FAIL:", e)
                            return {}
        except Exception as e:
            self.log("extract_player ERR:", e)
        return {}

    def _extract_boot_list(self, page_html):
        """解析 /s/<hash> 外链播放器页内嵌 share-boot 的 sources 原序对象列表"""
        try:
            if not page_html:
                return []
            m = re.search(
                r'<script\b[^>]*id\s*=\s*["\']share-boot["\'][^>]*>([\s\S]*?)</script>',
                page_html, re.I)
            if not m:
                m = re.search(
                    r'<script\b[^>]*share-boot[^>]*>([\s\S]*?)</script>',
                    page_html, re.I)
            if not m:
                return []
            raw = _html.unescape(m.group(1)).strip()
            try:
                boot = json.loads(raw)
            except Exception:
                raw2 = raw.replace('\\/', '/')
                boot = json.loads(raw2)
            srcs = boot.get("sources") if isinstance(boot, dict) else None
            out = []
            if isinstance(srcs, list):
                for idx, x in enumerate(srcs):
                    if not isinstance(x, dict):
                        continue
                    u = str(x.get("url") or "").strip()
                    if not u:
                        continue
                    sid = str(x.get("id") or "").strip()
                    if not sid:
                        mm = re.search(r'/(?:lines/)?(smart|line\d+)\.m3u8', u)
                        sid = mm.group(1) if mm else ("line%d" % (idx + 1))
                    label = _clean(x.get("label") or x.get("name") or "")
                    out.append({"id": sid, "label": label, "url": u})
            return out
        except Exception as e:
            self.log("boot list ERR:", e)
            return []

    def _extract_boot_sources(self, page_html):
        return [x["url"] for x in self._extract_boot_list(page_html)]

    def _fetch_boot_lines(self, vid, detail_eps, tabs):
        """从第一集 sid2 播放页 -> /s/<hash> -> share-boot 取线路名/顺序/源 URL"""
        try:
            if not detail_eps or not tabs:
                return []
            has_sid2 = any(str(t.get("sid")) == "2" for t in tabs)
            if not has_sid2:
                return []
            nid = str(detail_eps[0].get("nid") or "1").strip() or "1"
            play_url = self.site_url + "/vodplay/%s-2-%s.html" % (vid, nid)
            for attempt in range(2):
                html = self._get_html(play_url, tries=3, timeout=25)
                conf = self._extract_player(html)
                raw_play = _decode_player_url(conf.get("url", ""), conf.get("encrypt", 0)) if conf else ""
                if raw_play:
                    raw_play = self._abs_url(raw_play)
                    low_path = urllib.parse.urlsplit(raw_play).path.lower()
                    if '/s/' in low_path or not any(low_path.endswith(e) for e in ('.m3u8', '.m3u', '.mp4', '.flv')):
                        pr = self._stream_get(raw_play, tries=4, timeout=25)
                        page = (pr.text or '') if pr is not None else ''
                        srcs = self._extract_boot_list(page)
                        if srcs:
                            self.log("  boot fetch lines=%d raw=%s" % (len(srcs), raw_play[:100]))
                            return srcs
                time.sleep(0.4 + 0.4 * attempt)
        except Exception as e:
            self.log("fetch boot lines ERR:", e)
        return []

    def _resolve_m3u8(self, candidate_url):
        """探测候选直链: 媒体/母带 m3u8 均返回可播绝对 URL; 失败返回空"""
        try:
            r = self._stream_get(candidate_url, tries=4, timeout=25)
            if r is None:
                return ""
            text = (r.text or '').strip()
            final_url = getattr(r, 'url', '') or candidate_url
            ctype = (r.headers.get('content-type') or '').lower()
            if not text:
                return ""
            if '#EXTM3U' not in text[:200].upper():
                # 可能不是 m3u8(HTML/JSON); 若页面内嵌 share-boot 交 caller 不处理
                return ""
            if '#EXT-X-STREAM-INF' in text:
                # 母带: 按契约解析首条子流并绝对化; 优先探测首条可访问子流
                lines = [x.strip() for x in text.splitlines() if x.strip()]
                child_lines = []
                for ln in lines:
                    if ln.startswith('#') or ln.startswith('//'):
                        if ln.startswith('//'):
                            child_lines.append('https:' + ln)
                        continue
                    child_lines.append(ln)
                if not child_lines:
                    return ""
                first_ok = ""
                for child in child_lines[:4]:
                    abs_child = urllib.parse.urljoin(final_url, child)
                    cr = self._stream_get(abs_child, tries=2, timeout=20)
                    if cr is not None and '#EXTM3U' in (cr.text or '')[:200].upper():
                        return getattr(cr, 'url', '') or abs_child
                    if not first_ok:
                        first_ok = abs_child
                    time.sleep(0.2)
                return first_ok
            # 媒体 m3u8: 直接返回最终 URL (保持 UA-only)
            return final_url
        except Exception as e:
            self.log("resolve m3u8 ERR %s -> %s" % (str(candidate_url)[:100], str(e)[:100]))
            return ""

    def _resolve_media(self, raw_url, from_flag=""):
        try:
            raw_url = self._abs_url(raw_url)
            if not raw_url:
                return ""
            lower = urllib.parse.urlsplit(raw_url).path.lower()
            from_low = str(from_flag or '').lower()
            candidates = []
            # 外链播放器页: jlplayer / /s/<hash> 或非媒体页面 -> 取 share-boot sources 原序
            if ('/s/' in lower or from_low in ('jlplayer',) or
                    not any(lower.endswith(ext) for ext in ('.m3u8', '.m3u', '.mp4', '.flv'))):
                sr = self._stream_get(raw_url, tries=4, timeout=25)
                page = (sr.text or '') if sr is not None else ''
                srcs = self._extract_boot_sources(page)
                if srcs:
                    candidates.extend(srcs)
                    self.log("  boot sources=%d" % len(srcs))
                # 若页面本身其实是 m3u8 或直链, 也加入候选
                if not candidates:
                    candidates.append(raw_url)
            else:
                candidates.append(raw_url)
            # 去重保序
            uniq = []
            for u in candidates:
                au = self._abs_url(u)
                if au and au not in uniq:
                    uniq.append(au)
            for cand in uniq:
                media = self._resolve_m3u8(cand)
                if media:
                    self.log("  media=%s" % media[:160])
                    return media
            # 兜底: smart 线路全部镜像都抽风时, 同 hash 的 line1/line2 仍可播
            mh = re.search(r'/public/playback/([0-9a-fA-F]+)/smart\.m3u8', raw_url)
            if mh:
                hsh = mh.group(1)
                for ln in ('line1', 'line2'):
                    bu = 'https://jimaoys83.com/public/playback/%s/lines/%s.m3u8' % (hsh, ln)
                    media = self._resolve_m3u8(bu)
                    if media:
                        self.log("  smart fallback %s -> %s" % (ln, media[:160]))
                        return media
            return ""
        except Exception as e:
            self.log("resolve media ERR:", e)
            return ""

    def _resolve_line_media(self, raw_play, want_line):
        """按 share-boot 的线路 id (smart/line1..lineN) 精确解析对应 m3u8, 绝不回落到其它线路"""
        try:
            want = str(want_line or "").strip()
            if not want:
                return ""
            raw_play = self._abs_url(raw_play)
            if not raw_play:
                return ""
            path = urllib.parse.urlsplit(raw_play).path
            hsh = ""
            mh = re.search(r'/public/playback/([0-9a-fA-F]{16,})/', path, re.I)
            if mh:
                hsh = mh.group(1)
            if not hsh:
                m2 = re.search(r'/s/([0-9a-fA-F]{16,})', path, re.I)
                if m2:
                    hsh = m2.group(1)
            cands = []
            is_page = ('/s/' in path) or (not any(path.lower().endswith(e) for e in ('.m3u8', '.m3u', '.mp4', '.flv')))
            if is_page:
                pr = self._stream_get(raw_play, tries=4, timeout=25)
                page = (pr.text or '') if pr is not None else ''
                objs = self._extract_boot_list(page)
                for o in objs:
                    if str(o.get("id") or "") == want:
                        cands.append(o.get("url"))
                        break
                if not cands and objs:
                    want_label = "智能线路" if want == "smart" else ("线路" + want.replace("line", ""))
                    for o in objs:
                        if _clean(o.get("label")) == want_label:
                            cands.append(o.get("url"))
                            break
            else:
                if want == "smart":
                    cands.append(raw_play)
            if hsh:
                if want == "smart":
                    cands.append("https://jimaoys95.com/public/playback/%s/smart.m3u8" % hsh)
                else:
                    cands.append("https://jimaoys83.com/public/playback/%s/lines/%s.m3u8" % (hsh, want))
            uniq = []
            for c in cands:
                au = self._abs_url(c)
                if au and au not in uniq:
                    uniq.append(au)
            for c in uniq:
                media = self._resolve_m3u8(c)
                if media:
                    self.log("  line=%s media=%s" % (want, media[:160]))
                    return media
            self.log("  line=%s no media, tried=%s" % (want, " | ".join(uniq)[:220]))
            return ""
        except Exception as e:
            self.log("resolve line media ERR:", e)
            return ""

    def playerContent(self, flag, id, vipFlags=None):
        play_page_url = ""
        try:
            self._ensure()
            if isinstance(id, dict):
                id = id.get('url') or id.get('playUrl') or ''
            raw = str(id or '').strip()
            if not raw:
                return {"parse": 1, "playUrl": "", "url": "",
                        "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}
            # 线路 token: line_id|/vodplay/<vid>-2-<nid>.html
            want_line = ""
            if '|' in raw:
                lft, rgt = raw.split('|', 1)
                lft, rgt = lft.strip(), rgt.strip()
                if re.match(r'^(smart|line\d+)$', lft) and rgt:
                    want_line = lft
                    raw = rgt
            # 成人片直链播放拦截
            if '/vodplay/' in raw:
                pm0 = _RE_VODPLAY.search(raw)
                if pm0 and self._is_adult_id(pm0.group(1)):
                    self.log("player BLOCK adult vid=%s" % pm0.group(1))
                    return {"parse": 1, "playUrl": "", "url": raw,
                            "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}
            # 直链标识直接按播放页 URL 处理
            if '/vodplay/' in raw:
                pm = _RE_VODPLAY.search(raw)
                play_page_url = self._abs_url(raw if raw.startswith('http') else '/vodplay/' + raw.split('/vodplay/', 1)[1])
            elif re.match(r'^\d+-\d+-\d+\.html$', raw):
                play_page_url = self.site_url + "/vodplay/" + raw
            elif raw.startswith('http://') or raw.startswith('https://'):
                # 兼容外部直接传已解析 URL
                play_page_url = raw
            else:
                play_page_url = self._abs_url(raw)

            # 检查播放缓存
            cache_key = (str(flag or ''), want_line, raw)
            now = time.time()
            cache = getattr(self, '_player_cache', {}) or {}
            hit = cache.get(cache_key)
            if hit and (now - hit[0]) < 600:
                return {"parse": 0, "playUrl": "", "url": hit[1],
                        "header": {"User-Agent": UA}}

            if '/vodplay/' not in play_page_url:
                # 不是播放页(可能收到了已解析直链), 尝试直接探测
                media = self._resolve_media(play_page_url, flag)
                if media:
                    return {"parse": 0, "playUrl": "", "url": media,
                            "header": {"User-Agent": UA}}
                return {"parse": 1, "playUrl": "", "url": play_page_url,
                        "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}

            self.log("player: %s flag=%s want_line=%s" % (play_page_url, flag, want_line))
            html = self._get_html(play_page_url, tries=4, timeout=25)
            conf = self._extract_player(html)
            if not conf:
                self.log("  player_aaaa missing")
                return {"parse": 1, "playUrl": "", "url": play_page_url,
                        "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}
            enc = conf.get("encrypt", 0)
            raw_play = _decode_player_url(conf.get("url", ""), enc)
            from_flag = str(conf.get("from") or "").strip()
            if not raw_play:
                self.log("  player url empty")
                return {"parse": 1, "playUrl": "", "url": play_page_url,
                        "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}
            if want_line:
                media = self._resolve_line_media(raw_play, want_line)
            else:
                media = self._resolve_media(raw_play, from_flag)
            if media:
                try:
                    if not hasattr(self, '_player_cache') or not isinstance(self._player_cache, dict):
                        self._player_cache = {}
                    self._player_cache[cache_key] = (time.time(), media)
                except Exception:
                    pass
                self.log("  => parse:0 from=%s line=%s url=%s" % (from_flag, want_line or "-", media[:160]))
                return {"parse": 0, "playUrl": "", "url": media,
                        "header": {"User-Agent": UA}}
            self.log("  no media resolved, fallback parse:1")
            return {"parse": 1, "playUrl": "", "url": play_page_url,
                    "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}
        except Exception as e:
            self.log("playerContent ERR:", e)
            try:
                return {"parse": 1, "playUrl": "", "url": play_page_url,
                        "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}
            except Exception:
                return {"parse": 1, "playUrl": "", "url": "",
                        "header": {"User-Agent": UA}}
