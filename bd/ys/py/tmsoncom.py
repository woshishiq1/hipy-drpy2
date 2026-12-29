# -*- coding: utf-8 -*-
# webgen 自动生成 py 源: tmson.com (https://tmson.com, 站型 maccms)
# 探测请求 14 次; 诊断词 webdiag; 规则烘焙于 CONFIG, ext 可覆盖 host/search_template
# 探测质量标记: search-blocked
# 精简: 只保留本站特征 maccms,generic,direct, 裁剪 115 个无关单元
CONFIG = {'name': 'tmson.com', 'host': 'https://tmson.com', 'home_url': 'https://tmson.com/', 'ua': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36', 'site_type': 'maccms', 'classes': [{'type_id': 'https://tmson.com/vodtype/20.html', 'type_name': '电影', 'page_template': 'https://tmson.com/vodtype/{pg}.html'}, {'type_id': 'https://tmson.com/vodtype/21.html', 'type_name': '电视剧', 'page_template': 'https://tmson.com/vodshow/21--------{pg}---.html'}, {'type_id': 'https://tmson.com/vodtype/22.html', 'type_name': '综艺', 'page_template': 'https://tmson.com/vodshow/22--------{pg}---.html'}, {'type_id': 'https://tmson.com/vodtype/23.html', 'type_name': '动漫', 'page_template': 'https://tmson.com/vodshow/23--------{pg}---.html'}, {'type_id': 'https://tmson.com/vodtype/24.html', 'type_name': '短剧', 'page_template': 'https://tmson.com/vodshow/24--------{pg}---.html'}, {'type_id': 'https://tmson.com/vodtype/25.html', 'type_name': '动作片', 'page_template': 'https://tmson.com/vodshow/25--------{pg}---.html'}, {'type_id': 'https://tmson.com/vodtype/26.html', 'type_name': '喜剧片', 'page_template': 'https://tmson.com/vodshow/26--------{pg}---.html'}, {'type_id': 'https://tmson.com/vodtype/27.html', 'type_name': '爱情片', 'page_template': 'https://tmson.com/vodshow/27--------{pg}---.html'}, {'type_id': 'https://tmson.com/vodtype/28.html', 'type_name': '科幻片', 'page_template': 'https://tmson.com/vodshow/28--------{pg}---.html'}, {'type_id': 'https://tmson.com/vodtype/29.html', 'type_name': '恐怖片', 'page_template': 'https://tmson.com/vodshow/29--------{pg}---.html'}, {'type_id': 'https://tmson.com/vodtype/30.html', 'type_name': '剧情片', 'page_template': 'https://tmson.com/vodshow/30--------{pg}---.html'}, {'type_id': 'https://tmson.com/vodtype/31.html', 'type_name': '战争片', 'page_template': 'https://tmson.com/vodshow/31--------{pg}---.html'}, {'type_id': 'https://tmson.com/vodtype/32.html', 'type_name': '纪录片', 'page_template': 'https://tmson.com/vodshow/32--------{pg}---.html'}, {'type_id': 'https://tmson.com/vodtype/33.html', 'type_name': '悬疑片', 'page_template': 'https://tmson.com/vodshow/33--------{pg}---.html'}, {'type_id': 'https://tmson.com/vodtype/34.html', 'type_name': '动画片', 'page_template': 'https://tmson.com/vodshow/34--------{pg}---.html'}, {'type_id': 'https://tmson.com/vodtype/35.html', 'type_name': '犯罪片', 'page_template': 'https://tmson.com/vodshow/35--------{pg}---.html'}, {'type_id': 'https://tmson.com/vodtype/36.html', 'type_name': '奇幻片', 'page_template': 'https://tmson.com/vodshow/36--------{pg}---.html'}, {'type_id': 'https://tmson.com/vodtype/37.html', 'type_name': '邵氏电影', 'page_template': 'https://tmson.com/vodshow/37--------{pg}---.html'}, {'type_id': 'https://tmson.com/vodtype/38.html', 'type_name': 'Netflix电影', 'page_template': 'https://tmson.com/vodshow/38--------{pg}---.html'}, {'type_id': 'https://tmson.com/vodtype/39.html', 'type_name': '国产剧', 'page_template': 'https://tmson.com/vodshow/39--------{pg}---.html'}, {'type_id': 'https://tmson.com/vodtype/40.html', 'type_name': '香港剧', 'page_template': 'https://tmson.com/vodshow/40--------{pg}---.html'}, {'type_id': 'https://tmson.com/vodtype/41.html', 'type_name': '台湾剧', 'page_template': 'https://tmson.com/vodshow/41--------{pg}---.html'}, {'type_id': 'https://tmson.com/vodtype/42.html', 'type_name': '美国剧', 'page_template': 'https://tmson.com/vodshow/42--------{pg}---.html'}, {'type_id': 'https://tmson.com/vodtype/43.html', 'type_name': '韩国剧', 'page_template': 'https://tmson.com/vodshow/43--------{pg}---.html'}, {'type_id': 'https://tmson.com/vodtype/44.html', 'type_name': '日本剧', 'page_template': 'https://tmson.com/vodshow/44--------{pg}---.html'}, {'type_id': 'https://tmson.com/vodtype/45.html', 'type_name': '海外剧', 'page_template': 'https://tmson.com/vodshow/45--------{pg}---.html'}, {'type_id': 'https://tmson.com/vodtype/46.html', 'type_name': '泰剧', 'page_template': 'https://tmson.com/vodshow/46--------{pg}---.html'}, {'type_id': 'https://tmson.com/vodtype/47.html', 'type_name': 'Netflix自制剧', 'page_template': 'https://tmson.com/vodshow/47--------{pg}---.html'}, {'type_id': 'https://tmson.com/vodtype/48.html', 'type_name': '大陆综艺', 'page_template': 'https://tmson.com/vodshow/48--------{pg}---.html'}, {'type_id': 'https://tmson.com/vodtype/49.html', 'type_name': '日韩综艺', 'page_template': 'https://tmson.com/vodshow/49--------{pg}---.html'}, {'type_id': 'https://tmson.com/vodtype/50.html', 'type_name': '港台综艺', 'page_template': 'https://tmson.com/vodshow/50--------{pg}---.html'}, {'type_id': 'https://tmson.com/vodtype/51.html', 'type_name': '欧美综艺', 'page_template': 'https://tmson.com/vodshow/51--------{pg}---.html'}, {'type_id': 'https://tmson.com/vodtype/52.html', 'type_name': '国产动漫', 'page_template': 'https://tmson.com/vodshow/52--------{pg}---.html'}, {'type_id': 'https://tmson.com/vodtype/53.html', 'type_name': '日韩动漫', 'page_template': 'https://tmson.com/vodshow/53--------{pg}---.html'}, {'type_id': 'https://tmson.com/vodtype/54.html', 'type_name': '欧美动漫', 'page_template': 'https://tmson.com/vodshow/54--------{pg}---.html'}, {'type_id': 'https://tmson.com/vodtype/55.html', 'type_name': '港台动漫', 'page_template': 'https://tmson.com/vodshow/55--------{pg}---.html'}, {'type_id': 'https://tmson.com/vodtype/56.html', 'type_name': '海外动漫', 'page_template': 'https://tmson.com/vodshow/56--------{pg}---.html'}, {'type_id': 'https://tmson.com/vodtype/57.html', 'type_name': '现代都市', 'page_template': 'https://tmson.com/vodshow/57--------{pg}---.html'}, {'type_id': 'https://tmson.com/vodtype/58.html', 'type_name': '古装仙侠', 'page_template': 'https://tmson.com/vodshow/58--------{pg}---.html'}, {'type_id': 'https://tmson.com/vodtype/59.html', 'type_name': '年代穿越', 'page_template': 'https://tmson.com/vodshow/59--------{pg}---.html'}, {'type_id': 'https://tmson.com/vodtype/60.html', 'type_name': '脑洞悬疑', 'page_template': 'https://tmson.com/vodshow/60--------{pg}---.html'}, {'type_id': 'https://tmson.com/vodtype/61.html', 'type_name': '反转爽剧', 'page_template': 'https://tmson.com/vodshow/61--------{pg}---.html'}, {'type_id': 'https://tmson.com/vodtype/62.html', 'type_name': '女频恋爱', 'page_template': 'https://tmson.com/vodshow/62--------{pg}---.html'}, {'type_id': 'https://tmson.com/vodtype/63.html', 'type_name': '有声动漫', 'page_template': 'https://tmson.com/vodshow/63--------{pg}---.html'}, {'type_id': 'https://tmson.com/label/ranking.html', 'type_name': '排行榜', 'page_template': 'https://tmson.com/label/ranking-{pg}.html'}], 'search_template': '', 'search_candidates': ['https://tmson.com/search/-------------.html?wd={key}', 'https://tmson.com/vodsearch/{key}----------{pg}---.html', 'https://tmson.com/index.php/vod/search/wd/{key}/page/{pg}.html', 'https://tmson.com/vod/search.html?wd={key}', 'https://tmson.com/index.php/vod/search.html?wd={key}', 'https://tmson.com/search.html?wd={key}'], 'pic_aes_key': '', 'filters': {}, 'hosts': [], 'display_name': 'tmson.com', 'post181': 0}
CK98="__COOKIE__"; UA98="__UA__"; CK_HOST98="tmson.com"
import re
import json
import base64
import hashlib as _hashlib
import html as _html
import time as _time
from urllib.parse import urljoin, urlparse, quote, unquote
_NAV_BLACK = ("首页", "登录", "注册", "下载", "APP", "app", "留言", "求片", "收藏",
       "历史", "会员", "充值", "关于", "联系", "帮助", "公告", "客户端",
       "手机版", "电脑版", "设为首页", "加入收藏", "网站地图", "RSS",
       "更多", "查看更多", "全部", "查看全部", "展开", "收起", "上一页",
       "下一页", "尾页", "末页", "Sign in", "Login", "Register", "Home")
_CARD_EXCLUDE = re.compile(
  r"(vodtype|vodshow|vodsearch|vodplay|/type/|/category|/categories|/class|"
  r"/search|/tag/|/tags/|/list|login|register|user/|member|gbook|rss|"
  r"javascript:|ticket|redirect|/u/|space\.|passport|/genre/|/lists?/|"
  r"/channel/|/channels/|/pornstars?/|/actress|/photos?/|/personal/|"
  r"/studios?/|/sponsors?/|/producers?/|/labels?/|/networks?/|"
  r"/c/[^/]+/?$|/cat/[^/]+/?$)", re.I)
_DETAIL_HINT = re.compile(
  r"(voddetail|/detail|/movie/|/video/|/vod/|/archives/|/post/|/show/|/watch/|"
  r"/subject/|/v/ac\d|/bangumi/|/play/|/episode|/\d+\.html|/[^/]+-\d+/?$)", re.I)
_EP_TEXT = re.compile(
  r"(第\s*\d+\s*[集期话回]|EP\s*\d+|Episode\s*\d+|^E\d{1,3}$|^\d{1,4}$|"
  r"正片|全集|HD|蓝光|高清|上集|下集|上篇|下篇|Part\s*\d+)", re.I)
_PLAY_HREF = re.compile(
  r"(vodplay|/play/|/player|/watch|play\.html|/episode|/video/|/v/ac\d|"
  r"episode[-_/]\d|/ep[-_/]?\d)", re.I)
_PLAY_BTN = re.compile(
  r"^(立即播放|立即观看|立即收看|马上播放|马上观看|开始播放|在线播放|"
  r"点击播放|播放正片|免费观看|免费播放|Watch Now|Play Now|"
  r"▶.*|播放|Play)$", re.I)
_PEOPLE_SEG = re.compile(
  r"(?:vod)?(?:actor|director|role|cast|person|people|star)s?[-_]?\d*", re.I)
_SEARCH_SEG = re.compile(r"(?:vod)?search[-_]?\d*", re.I)
_PEOPLE_CN = ("演员", "导演", "角色", "明星", "人物")
def _is_people_path(href):
  for seg in urlparse(href or "").path.split("/"):
    seg = seg.rsplit(".", 1)[0].lower()
    if seg and (_PEOPLE_SEG.fullmatch(seg)
          or any(t in seg for t in _PEOPLE_CN)):
      return True
  return False
def _is_search_path(href):
  for seg in urlparse(href or "").path.split("/"):
    seg = seg.rsplit(".", 1)[0].lower()
    if seg and (_SEARCH_SEG.fullmatch(seg) or seg == "搜索"): return True
  return False
def _clean(s):
  s = _html.unescape(str(s or ""))
  s = s.replace('\\"', '"').replace("\\/", "/")
  s = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), s)
  s = s.strip('\\" ')
  s = re.sub(r"<[^>]+>", " ", s)
  return re.sub(r"\s+", " ", s).strip()
def _attr(attrs, name):
  m = re.search(r"\b" + re.escape(name) + r"\s*=\s*([\"'])(.*?)\1", attrs, re.I | re.S)
  if m: return _html.unescape(m.group(2)).strip()
  m = re.search(r"\b" + re.escape(name) + r"\s*=\s*([^\s>]+)", attrs, re.I)
  return _html.unescape(m.group(1)).strip() if m else ""
def _abs(base, href):
  href = (href or "").strip()
  if not href or href.startswith(("javascript:", "mailto:", "tel:", "#")): return ""
  if href.startswith("//"): return urlparse(base).scheme + ":" + href
  return urljoin(base, href)
def _reg_domain(host):
  h = (host or "").strip().lower().split("@")[-1].split(":")[0].strip(".")
  if not h or re.fullmatch(r"[\d.]+", h): return h
  parts = h.split(".")
  if len(parts) >= 3 and len(parts[-1]) == 2 and parts[-2] in (
      "com", "net", "org", "gov", "edu", "ac", "co"):
    return ".".join(parts[-3:])
  return ".".join(parts[-2:]) if len(parts) >= 2 else h
def _same_site_host(a, b):
  ra, rb = _reg_domain(a), _reg_domain(b)
  return bool(ra) and ra == rb
def _upgrade_pic_https(pic, host):
  pic = str(pic or "")
  if pic.startswith("http://") and str(host or "").startswith("https://") \
      and _same_site_host(urlparse(pic).netloc,
                urlparse(host).netloc):
    return "https://" + pic[len("http://"):]
  return pic
def _srcset_best(srcset):
  best, best_w = "", -1
  for part in re.split(r",(?=\s*https?://|\s*/|\s*[\w.-]+/)", srcset or ""):
    bits = part.strip().split()
    if not bits: continue
    w = 0
    for b in bits[1:]:
      m = re.fullmatch(r"(\d+)w", b)
      if m: w = int(m.group(1))
    if w and w <= 800 and w > best_w:
      best, best_w = bits[0], w
    elif not best: best = bits[0]
  return best
def _pick_img(inner, base):
  cands = []
  for m in re.finditer(r"<img\b([^>]*)>", inner, re.I | re.S):
    attrs = m.group(1)
    for name in ("data-src", "data-original", "data-lazy-src", "data-lazy",
          "data-lazyload", "data-echo", "data-url", "data-cover",
          "data-cover-url", "data-poster", "data-poster-url",
          "data-img", "data-thumb", "data-thumbnail",
          "data-thumb-url", "data-pic", "data-image",
          "data-image-url", "data-bg", "data-bg-image",
          "data-background", "data-actualsrc", "data-actual",
          "data-full", "data-large", "data-preview",
          "data-still", "data-screenshot", "data-srcset",
          "srcset", "src"):
      v = _attr(attrs, name)
      if not v or v.startswith("data:"): continue
      if name.endswith("srcset"):
        v = _srcset_best(v)
        if not v: continue
      if re.search(r"(loading|loader|blank|placeholder|lazy\.|spacer|1x1|"
            r"icon|logo|avatar|sprite|default[-_]?pic)", v, re.I):
        continue
      score = 3 if name.startswith("data-") else 1
      if name.endswith("srcset"):
        score += 2
      wm = re.search(r'\bwidth\s*=\s*["\']?(\d+)', attrs, re.I)
      if wm and int(wm.group(1)) >= 120:
        score += 1
      if re.search(r"\.(jpg|jpeg|png|webp)(\?|$)", v, re.I):
        score += 1
      cands.append((score, _abs(base, v)))
      break
  if cands:
    cands.sort(key=lambda t: -t[0])
    return cands[0][1]
  for m in re.finditer(r"<(?!img\b)[a-zA-Z][\w-]*\b([^>]*)>", inner, re.I | re.S):
    attrs = m.group(1)
    for name in ("data-original", "data-cover", "data-cover-url",
          "data-poster", "data-poster-url",
          "data-src", "data-lazy-src", "data-lazy",
          "data-lazyload", "data-echo",
          "data-img", "data-thumb", "data-thumbnail",
          "data-thumb-url", "data-pic", "data-image",
          "data-image-url", "data-url", "data-bg",
          "data-bg-image", "data-background",
          "data-actualsrc", "data-actual", "data-preview"):
      v = _attr(attrs, name)
      if not v or v.startswith("data:"): continue
      _bgm = re.match(r"url\([\"']?([^\"')]+)", v, re.I)
      if _bgm: v = _bgm.group(1)
      if re.search(r"(loading|blank|placeholder|spacer|1x1|icon|logo|"
            r"avatar|sprite|default[-_]?pic)", v, re.I):
        continue
      if name not in ("data-original", "data-cover", "data-cover-url",
              "data-poster", "data-poster-url",
              "data-thumbnail", "data-thumb-url") \
          and not re.search(r"\.(jpg|jpeg|png|webp|gif)(\?|$)", v, re.I):
        continue
      return _abs(base, v)
  bm = re.search(r"background(?:-image)?\s*:\s*url\([\"']?([^\"')]+)", inner, re.I)
  if bm and not bm.group(1).startswith("data:") and not re.search(
      r"(icon|logo|placeholder|blank)", bm.group(1), re.I):
    return _abs(base, bm.group(1))
  sm = re.search(r"<source\b[^>]*(?:data-srcset|srcset)\s*=\s*[\"']([^\"']+)",
         inner, re.I)
  if sm:
    v = _srcset_best(sm.group(1))
    if v and not v.startswith("data:"): return _abs(base, v)
  vm = re.search(r"<video\b[^>]*\bposter\s*=\s*[\"']([^\"']+)", inner, re.I)
  if vm and not vm.group(1).startswith("data:") and not re.search(
      r"(icon|logo|placeholder|blank|loader)", vm.group(1), re.I):
    return _abs(base, vm.group(1))
  return ""
def _attr_img(attrs, base):
  for name in ("data-original", "data-cover", "data-cover-url",
        "data-poster", "data-poster-url", "data-thumbnail",
        "data-src", "data-lazy-src", "data-lazy",
        "data-lazyload", "data-echo"):
    v = _attr(attrs, name)
    if not v or v.startswith("data:"): continue
    if re.search(r"(loading|loader|blank|placeholder|spacer|1x1)", v, re.I): continue
    if name in ("data-src", "data-lazy-src", "data-lazy",
          "data-lazyload", "data-echo") \
        and not re.search(r"\.(jpg|jpeg|png|webp|gif)(\?|$)", v, re.I):
      continue
    return _abs(base, v)
  bm = re.search(r"background(?:-image)?\s*:\s*url\([\"']?([^\"')]+)", attrs, re.I)
  if bm and not bm.group(1).startswith("data:"): return _abs(base, bm.group(1))
  return ""
def _norm(html_text):
  text = html_text or ""
  if text.count('\\"') > 50:
    text = text.replace('\\"', '"').replace("\\/", "/")
    text = text.strip().strip('"')
  return text
def _unesc(s):
  s = str(s or "")
  s = s.replace("\\u002F", "/").replace("\\u002f", "/")
  s = s.replace("\\/", "/").replace('\\"', "").replace("\\'", "")
  return s.strip().strip('\\"\' ')
def _json_str(s):
  try:
    return json.loads('"' + str(s).replace('"', '\\"') + '"')
  except (ValueError, TypeError):
    return _unesc(s)
def _script_links(html_text, base):
  out = []
  text = html_text or ""
  for m in re.finditer(r'"(?:href|url|link|detailUrl|playUrl)"\s*:\s*"([^"]{2,300})"', text):
    raw = _unesc(m.group(1))
    if not raw or raw.startswith(("javascript:", "data:", "#")): continue
    if re.search(r"\.(css|js|png|jpg|jpeg|gif|svg|ico|woff2?)(\?|$)", raw, re.I): continue
    href = _abs(base, raw)
    if not href or any(t in href for t in ("/+", "+/", "${", "{{")) or href.endswith("+"):
      continue
    win = text[max(0, m.start() - 500):m.end() + 500]
    title = ""
    tm = re.search(r'"(?:title|name|vod_name|videoTitle)"\s*:\s*"([^"]{2,120})"', win)
    if tm: title = _clean(_json_str(tm.group(1)))
    img = ""
    im = re.search(r'"(?:cover|pic|poster|image|img|thumbnail|vod_pic)"\s*:\s*"([^"]{5,300})"', win)
    if im: img = _abs(base, _unesc(im.group(1)))
    out.append({"href": href, "text": title, "title": title,
          "img": img, "mined": 1})
  return out
_NAV_CONTAINER = re.compile(
  r"(nav|menu|header|sidebar|topbar|navbar|categor|channel[-_]?list|"
  r"cat[-_]?list|main[-_]?nav|site[-_]?nav)", re.I)
_FOOT_CONTAINER = re.compile(r"(footer|foot[-_]?link|bottom[-_]?nav)", re.I)
_REL_CONTAINER = re.compile(
  r"(related|recommend|similar|guess[-_]?you|also[-_]?like|more[-_]?like|"
  r"more[-_]?videos?|up[-_]?next|you[-_]?may|hot[-_]?list|rank[-_]?list|"
  r"toplist|sidebar|相关|推荐|猜你|同类|热门视频|排行榜|侧栏)", re.I)
_VOID_TAGS = frozenset(("img", "br", "hr", "input", "meta", "link", "source",
            "area", "base", "col", "embed", "track", "wbr"))
def _link_contexts(html_text):
  events = []
  for m in re.finditer(r"<(/?)([a-zA-Z][\w-]*)\b([^>]*)>", html_text or ""):
    events.append((m.start(), m.group(1) == "/", m.group(2).lower(),
           m.group(3) or ""))
  contexts = []
  stack = []
  ei = 0
  for m in re.finditer(r"<a\b", html_text or "", re.I):
    while ei < len(events) and events[ei][0] < m.start():
      _pos, closing, tag, attrs = events[ei]
      ei += 1
      if closing:
        for i in range(len(stack) - 1, -1, -1):
          if stack[i][0] == tag:
            del stack[i:]
            break
      elif tag not in _VOID_TAGS and not attrs.rstrip().endswith("/"):
        ident = _attr(attrs, "class") + " " + _attr(attrs, "id")
        nav = tag in ("nav", "header") or bool(
          _NAV_CONTAINER.search(ident))
        foot = tag == "footer" or bool(_FOOT_CONTAINER.search(ident))
        rel = bool(_REL_CONTAINER.search(ident))
        stack.append((tag, nav, foot, rel))
    contexts.append((m.start(),
            1 if any(x[1] for x in stack) else 0,
            1 if any(x[2] for x in stack) else 0,
            1 if any(x[3] for x in stack) else 0))
  return contexts
def parse_links(html_text, base):
  html_text = _norm(html_text)
  out = []
  contexts = _link_contexts(html_text)
  ci = 0
  for m in re.finditer(r"<a\b([^>]*)>(.*?)</a>", html_text or "", re.I | re.S):
    in_nav = in_foot = in_rel = 0
    while ci < len(contexts) and contexts[ci][0] < m.start():
      ci += 1
    if ci < len(contexts) and contexts[ci][0] == m.start():
      in_nav, in_foot, in_rel = contexts[ci][1], contexts[ci][2], contexts[ci][3]
    attrs, inner = m.group(1), m.group(2)
    href = _abs(base, _unesc(_attr(attrs, "href")))
    if not href or any(t in href for t in ("/+", "+/", "${", "{{")) or href.endswith("+"):
      continue
    img_alt = ""
    im = re.search(r"<img\b([^>]*)>", inner, re.I | re.S)
    if im: img_alt = _attr(im.group(1), "alt")
    img = _pick_img(inner, base) or _attr_img(attrs, base)
    if not img:
      _prev_end = html_text.rfind("</a>", 0, m.start())
      _win = html_text[max(0, _prev_end, m.start() - 900):m.start()]
      img = _pick_img(_win, base)
      if not img:
        _next_a = html_text.find("<a", m.end())
        _win2 = html_text[m.end():(_next_a if _next_a > 0
                     else m.end() + 400)]
        img = _pick_img(_win2, base)
    out.append({
      "href": href,
      "text": _clean(inner),
      "title": _clean(_attr(attrs, "title") or img_alt),
      "img": img,
      "nav": in_nav, "foot": in_foot, "rel": in_rel,
    })
  seen = {x["href"] for x in out}
  for lk in _script_links(html_text, base):
    if lk["href"] not in seen:
      out.append(lk)
      seen.add(lk["href"])
  return out
_FUNC_TITLES = frozenset((
  "观看记录", "历史记录", "播放记录", "最近观看", "继续观看", "历史",
  "免费", "首页", "榜单", "排行", "排行榜", "分类", "全部分类", "搜索",
  "登录", "注册", "我的", "收藏", "我的收藏", "下载", "APP", "app",
  "短剧", "电影", "电视剧", "综艺", "动漫", "纪录片", "全部", "更多",
  "推荐", "热门", "最新", "热播", "精选", "会员", "充值", "签到",
  "关注", "消息", "设置", "帮助", "反馈", "分享", "猜你喜欢",
  "为你推荐", "专题", "直播", "体育", "音乐", "少儿", "片单",
  "最新上线", "热播电影", "热播电视剧", "最新电影", "最新电视剧",
  "热门推荐", "精彩推荐", "正在热播", "即将上线", "本周热门",
  "今日更新", "最近更新", "新片速递", "口碑佳作"))
_FUNC_PATH = re.compile(
  r"/(history|record|records|free|rank|ranking|search|login|register|"
  r"user|mine|collect|favorite|favourite|download|app|vip|member|"
  r"setting|settings|message|notice)(/|\.|$)", re.I)
_ICON_PIC = re.compile(
  r"(icon|logo|avatar|placeholder|default[-_]?pic|blank|sprite|"
  r"\.svg(\?|$))", re.I)
def _is_icon_pic(pic):
  return bool(pic and _ICON_PIC.search(urlparse(pic).path))
def _card_title_ok(title):
  if len(title) < 2 or title in _NAV_BLACK or title in _FUNC_TITLES: return False
  if _PLAY_BTN.match(title.strip(" ▶")): return False
  _rest = re.sub(r"(立即播放|立即观看|马上播放|马上观看|开始播放|在线播放|"
         r"点击播放|播放正片|免费观看|▶)", "", title).strip(" -·|")
  if _rest != title and (len(_rest) < 2
             or re.fullmatch(r"[\d\-:./ ]+", _rest)):
    return False
  if re.fullmatch(r"[\d\-:./ ]+", title): return False
  if re.search(r"^(首页|登录|注册|下载|更多|查看|广告|推广)", title): return False
  if re.search(r"\d+\s*(Videos|videos|影片|部|个视频)$", title): return False
  if re.fullmatch(r"(avatar|icon|logo|banner)\w*", title, re.I): return False
  return True
def extract_cards(html_text, base, limit=60):
  _wp180 = wp_cards180(html_text, base, limit)
  if len(_wp180) >= 3 and sum(1 for c in _wp180 if c["vod_pic"]) \
      >= max(2, len(_wp180) // 2):
    return _wp180[:limit]
  base_host = urlparse(base).netloc
  cand = {}
  order = []
  for lk in parse_links(html_text, base):
    href = lk["href"]
    if _CARD_EXCLUDE.search(href): continue
    if _is_people_path(href) or _is_search_path(href): continue
    if _FUNC_PATH.search(urlparse(href).path): continue
    _segs = [s for s in urlparse(href).path.split("/") if s]
    if len(_segs) >= 3 and all(s.isdigit() for s in _segs[1:]): continue
    host = urlparse(href).netloc
    same = host == base_host or host.endswith("." + base_host) or base_host.endswith("." + host)
    detailish = bool(_DETAIL_HINT.search(href))
    if not same and not detailish: continue
    eff_img = "" if _is_icon_pic(lk["img"]) else lk["img"]
    if not eff_img and not detailish: continue
    title = lk["title"] or lk["text"]
    title = re.sub(r"(更新至.*|全\d+集.*|已完结.*)$", "", title).strip()
    if not _card_title_ok(title):
      if href not in cand: continue
      title = cand[href]["vod_name"]
    remark = ""
    rm = re.search(r"(更新至[^\s]{1,12}|全\d+集|已完结|完结|HD|4K|蓝光|高清|TC|抢先版|"
           r"Episode\s*\d+|EP\d+)", lk["text"] + " " + lk["title"], re.I)
    if rm and rm.group(1) not in title: remark = rm.group(1)
    score = (2 if eff_img else 0) + (2 if detailish else 0) + (1 if same else 0)
    if href in cand:
      c = cand[href]
      if not c["vod_pic"] and eff_img: c["vod_pic"] = eff_img
      if len(title) > len(c["vod_name"]): c["vod_name"] = title[:80]
      if not c["vod_remarks"] and remark: c["vod_remarks"] = remark
      c["_score"] = max(c["_score"], score)
      continue
    cand[href] = {"vod_id": href, "vod_name": title[:80],
           "vod_pic": eff_img, "vod_remarks": remark, "_score": score}
    order.append(href)
  _noimg = [cand[h]["vod_name"] for h in order if not cand[h]["vod_pic"]]
  if len(_noimg) >= 2:
    for h in order:
      c = cand[h]
      if c["vod_pic"] or len(c["vod_name"]) < 4: continue
      if any(t != c["vod_name"] and t.startswith(c["vod_name"][:4])
         for t in _noimg):
        c["_score"] -= 3
  _pic_count = {}
  for h in order:
    if cand[h]["vod_pic"]:
      _pic_count[cand[h]["vod_pic"]] = \
        _pic_count.get(cand[h]["vod_pic"], 0) + 1
  for h in order:
    c = cand[h]
    if c["vod_pic"] and _pic_count.get(c["vod_pic"], 0) >= 3:
      c["vod_pic"] = ""
      c["_score"] -= 3
  _seen_tp, _dedup = set(), []
  for h in order:
    c = cand[h]
    key = (c["vod_name"], c["vod_pic"])
    if c["vod_pic"] and key in _seen_tp: continue
    _seen_tp.add(key)
    _dedup.append(h)
  order = _dedup
  pat_count = {}
  for href in order:
    pat = re.sub(r"\d+", "#", urlparse(href).path)
    pat = re.sub(r"/[^/]{12,}$", "/#", pat)
    pat_count[pat] = pat_count.get(pat, 0) + 1
  _pos = {h: i for i, h in enumerate(order)}
  if len(order) >= 10 and pat_count and max(pat_count.values()) >= 5:
    order = [h for h in order
        if cand[h]["vod_pic"]
        or pat_count.get(re.sub(r"/[^/]{12,}$", "/#",
                    re.sub(r"\d+", "#",
                        urlparse(h).path)), 0) >= 3]
  ranked = sorted(order, key=lambda h: (
    0 if pat_count.get(re.sub(r"/[^/]{12,}$", "/#",
                 re.sub(r"\d+", "#", urlparse(h).path)), 0) >= 3 else 1,
    -cand[h]["_score"], _pos[h]))
  out = []
  for href in ranked[:limit]:
    c = dict(cand[href])
    c.pop("_score", None)
    out.append(c)
  if len(out) < 5:
    seen = {c["vod_id"] for c in out}
    for c in embedded_cards(html_text, base, limit):
      if c["vod_id"] not in seen:
        out.append(c)
        seen.add(c["vod_id"])
  return out[:limit]
_DETAIL_PATH = re.compile(
  r"(/watch/|/detail|/post/|/posts/|/subject/|/video/|/episode|/play/|"
  r"voddetail|vodplay|/v/ac\d|/bangumi/play|"
  r"/(?:book|movie|film|vod|series|show|drama)/\d)", re.I)
_CN_NUM = {"零": 0, "一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6,
     "七": 7, "八": 8, "九": 9, "十": 10, "百": 100}
def _cn_to_int(t):
  n, cur = 0, 0
  for ch in t:
    v = _CN_NUM.get(ch)
    if v is None: return None
    if v >= 10:
      n += (cur or 1) * v
      cur = 0
    else:
      cur = v
  return n + cur
def _ep_num(text):
  m = re.search(r"[Ss](\d{1,2})[Ee](\d{1,4})", text)
  if m: return int(m.group(1)) * 10000 + int(m.group(2))
  m = re.search(r"(?:第\s*|EP\s*|Episode\s*|E)(\d{1,4})", text, re.I)
  if m: return int(m.group(1))
  m = re.search(r"第([零一二三四五六七八九十百]+)[集期话回]", text)
  if m: return _cn_to_int(m.group(1))
  if re.fullmatch(r"\d{1,4}", text.strip()): return int(text.strip())
  return None
_PAN_RULES = (
  ("quark", "夸克", re.compile(r"^https?://(?:pan\.)?quark\.cn/s/", re.I)),
  ("115", "115", re.compile(r"^https?://(?:[a-z0-9-]+\.)?(?:115\.com|115cdn\.com|anxia\.com)/s/", re.I)),
  ("ali", "阿里", re.compile(r"^https?://(?:www\.)?(?:alipan\.com|aliyundrive\.com)/s/", re.I)),
  ("baidu", "百度", re.compile(r"^https?://pan\.baidu\.com/(?:s/|share/init)", re.I)),
  ("uc", "UC", re.compile(r"^https?://(?:drive|fast)\.uc\.cn/s/", re.I)),
  ("xunlei", "迅雷", re.compile(r"^https?://pan\.xunlei\.com/s/", re.I)),
  ("magnet", "磁力", re.compile(r"^magnet:\?xt=", re.I)),
  ("ed2k", "电驴", re.compile(r"^ed2k://", re.I)),
  ("thunder", "迅雷下载", re.compile(r"^thunder://", re.I)),
)
_PAN_ORDER = [r[0] for r in _PAN_RULES]
_PAN_LABEL = dict((r[0], r[1]) for r in _PAN_RULES)
_AUDIO_EXT = re.compile(r"\.(mp3|flac|m4a|aac|ogg|wav|opus)(\?|#|$)", re.I)
_VIDEO_EXT = re.compile(r"\.(m3u8|mp4|mkv|flv|mov|webm|avi)(\?|#|$)", re.I)
_CODE_RE = re.compile(r"(?:提取码|访问码|分享码|提取密码)\s*[:：]?\s*([A-Za-z0-9]{4,8})")
def pan_kind(url):
  u = str(url or "").strip()
  if u.lower().startswith("push://"): u = u[7:]
  for kind, _label, pat in _PAN_RULES:
    if pat.search(u): return kind
  return ""
def _b64_maybe_url(s):
  s = str(s or "").strip()
  if len(s) < 12 or not re.fullmatch(r"[A-Za-z0-9+/=_-]+", s): return ""
  try:
    pad = "=" * (-len(s) % 4)
    dec = base64.urlsafe_b64decode(s + pad).decode("utf-8", "ignore")
  except Exception:
    return ""
  return dec if re.match(r"(https?://|magnet:|ed2k://)", dec, re.I) else ""
def unwrap_jump(url):
  orig = str(url or "").strip()
  u = orig
  for _ in range(3):
    if pan_kind(u): return u
    nxt = ""
    try:
      p = urlparse(u)
    except ValueError:
      break
    if re.search(r"/(jump|redirect|goto|out|link|go)(/|$|\?)", p.path, re.I):
      tail = re.sub(r"^.*/(?:jump|redirect|goto|out|link|go)/", "",
             p.path, flags=re.I)
      cand = unquote(tail)
      nxt = cand if re.match(r"(https?://|magnet:|ed2k://)", cand, re.I) \
        else _b64_maybe_url(cand)
    if not nxt and p.query:
      from urllib.parse import parse_qsl
      for k, v in parse_qsl(p.query):
        if k.lower() in ("url", "u", "target", "to", "redirect",
                "redirect_url", "link", "goto", "out",
                "href", "jump"):
          cand = unquote(v)
          for _i in range(2):
            if re.match(r"(https?://|magnet:|ed2k://)", cand, re.I): break
            cand = unquote(cand)
          nxt = cand if re.match(
            r"(https?://|magnet:|ed2k://)", cand, re.I) \
            else _b64_maybe_url(cand)
          if nxt: break
    if not nxt or nxt == u: break
    u = nxt
  return u if pan_kind(u) else orig
def normalize_pan(url, code=""):
  u = unwrap_jump(str(url or "").strip().strip("\"'<>"))
  u = u.rstrip("),;，。")
  kind = pan_kind(u)
  if kind == "115":
    u = re.sub(r"^(https?://)(?:[a-z0-9-]+\.)?115cdn\.com",
         r"\g<1>115.com", u, flags=re.I)
  if kind == "thunder":
    inner = _b64_maybe_url(u[10:])
    if inner:
      inner = re.sub(r"^AA|ZZ$", "", inner)
      if pan_kind(inner) or inner.startswith("http"): u, kind = inner, pan_kind(inner)
  if code and kind in ("quark", "115", "ali", "baidu", "uc", "xunlei"):
    if not re.search(r"[?&](pwd|password)=", u, re.I):
      param = "password" if kind == "115" else "pwd"
      u += ("&" if "?" in u else "?") + param + "=" + code
  return u
_YEAR_NAME = re.compile(r"^(?:19|20)\d{2}(?:年)?$")
def _is_year_name(text):
  return bool(_YEAR_NAME.match(_clean(text or "")))
def _pan_ep_name(text, label):
  name = _clean(text or "")
  if _is_year_name(name): return ""
  name = _CODE_RE.sub("", name).strip(" -:：|")
  name = re.sub(r"(夸克网盘|百度网盘|阿里云盘|115网盘|UC网盘|迅雷云盘|"
         r"网盘|云盘|点击下载|立即下载|下载地址|资源地址|下载|"
         r"夸克|百度|阿里|迅雷|磁力|电驴|链接|115|"
         r"quark|baidu|alipan)", "",
         name, flags=re.I).strip(" -:：|")
  if not name: return ""
  if len(name) > 30: name = name[:30].strip(" -:：|")
  if re.fullmatch(r"(下载|资源|链接|地址|正片|播放|查看|打开)", name): return "正片" if name == "正片" else ""
  return name
_LINE_CODE_MAP = {
  "lzm3u8": "量子云", "lz": "量子云", "ffm3u8": "非凡云", "ff": "非凡云",
  "bfm3u8": "暴风云", "bf": "暴风云", "jsm3u8": "极速云", "js": "极速云",
  "snm3u8": "索尼云", "sn": "索尼云", "ukm3u8": "U酷云", "uk": "U酷云",
  "wjm3u8": "无尽云", "wj": "无尽云", "bdm3u8": "百度云", "bd": "百度云",
  "kbm3u8": "快播云", "kb": "快播云", "gsm3u8": "光速云", "gs": "光速云",
  "hhm3u8": "豪华云", "hh": "豪华云", "jinyingm3u8": "金鹰云",
  "qsvip": "奇速VIP", "qq": "腾讯视频", "iqiyi": "爱奇艺",
  "youku": "优酷", "mgtv": "芒果TV", "bilibili": "哔哩哔哩",
  "sohu": "搜狐视频", "pptv": "PPTV", "letv": "乐视",
  "ckplayer": "CK播放", "dplayer": "DPlayer", "artplayer": "ArtPlayer",
  "bfzy": "暴风云", "lzzy": "量子云", "ffzy": "非凡云", "jszy": "极速云",
  "snzy": "索尼云", "ukzy": "U酷云", "wjzy": "无尽云", "bdzy": "百度云",
  "kbzy": "快播云", "gszy": "光速云", "hhzy": "豪华云", "jyzy": "金鹰云",
  "bfyun": "暴风云", "lzyun": "量子云", "ffyun": "非凡云",
}
_LINE_BLACK = frozenset((
  "内容简介", "剧情简介", "影片简介", "视频简介", "简介", "详情", "介绍",
  "影片信息", "视频信息", "基本信息", "相关推荐", "相关视频", "猜你喜欢",
  "热门推荐", "为你推荐", "同类推荐", "导航", "菜单", "首页", "返回首页",
  "beranda", "home", "information", "info", "details", "detail",
  "description", "synopsis", "overview", "about", "menu", "navigation",
  "related", "related videos", "recommended", "you may also like",
  "screenshots", "screenshot", "剧照", "截图", "海报", "poster"))
_LINE_NAV_TOKENS = frozenset((
  "首页", "电影", "电视剧", "连续剧", "综艺", "动漫", "漫剧", "纪录片",
  "短剧", "直播", "体育", "音乐", "少儿", "热门", "最新", "排行",
  "分类", "搜索", "登录", "注册", "会员", "下载", "home", "movies",
  "movie", "tv", "shows", "anime", "live", "sports", "music"))
def _is_nav_string(name):
  toks = [t for t in re.split(r"[\s|/·>»]+", str(name or "").strip()) if t]
  if len(toks) < 3: return False
  hits = sum(1 for t in toks if t.lower() in _LINE_NAV_TOKENS)
  return hits >= 3 and hits >= len(toks) * 0.6
_LINE_GENERIC = re.compile(
  r"^(线路|line|source|server|播放线路|播放源|默认线路|默认|播放|"
  r"在线播放|正片|选集|播放列表|全部|未知)\s*\d*$", re.I)
_LINE_REMARKS = re.compile(
  r"(\d+\s*集全|全剧集|已完结|更新至|更新中|连载中|共\s*\d+\s*集|"
  r"\d+\s*集\b|第\s*\d+\s*[集期话]|全集$|完结|连载至|更新到|"
  r"抢先版|花絮|预告片)")
_LINE_RANK = re.compile(
  r"^(\S{1,12}\s+)?\d{1,3}\s*[.、]\s*\S{2,}$")
def clean_line_name(name):
  n = _clean(str(name or ""))
  n = re.sub(r"[\$#]+", "", n).strip(" -:：|·")
  n = re.sub(r"\s*[（(]\d+\s*集?[)）]$", "", n).strip()
  if not n or len(n) > 24 or n.isdigit() or _is_year_name(n): return ""
  if n.lower() in _LINE_BLACK or _is_nav_string(n): return ""
  if re.search(r"(评论|收藏|分享|点赞|关注|举报)", n): return ""
  if _LINE_REMARKS.search(n) or _LINE_RANK.match(n): return ""
  if _LINE_GENERIC.match(n): return ""
  mapped = _LINE_CODE_MAP.get(n.lower())
  if mapped: return mapped
  if re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{1,15}", n):
    base = n.lower()
    for _suf in ("m3u8", "zy", "yun", "cloud"):
      if base.endswith(_suf) and len(base) > len(_suf):
        cand = _LINE_CODE_MAP.get(base) or _LINE_CODE_MAP.get(
          base[:-len(_suf)])
        if cand: return cand
        base = base[:-len(_suf)]
    return _LINE_CODE_MAP.get(base) or n
  return n
def dedupe_line_names(names, single_label="在线播放"):
  cleaned = [clean_line_name(n) for n in names]
  out, seen = [], {}
  for i, n in enumerate(cleaned):
    if not n: n = single_label if len(cleaned) == 1 else "线路%d" % (i + 1)
    if n in seen:
      seen[n] += 1
      n = "%s%d" % (n, seen[n])
    else:
      seen[n] = 1
    out.append(n)
  return out
def extract_line_tab_names(html_text):
  text = html_text or ""
  names, seen = [], set()
  def _add(raw):
    n = clean_line_name(raw)
    if n and n not in seen and not re.search(
        r"第\s*\d+\s*[集期话]|^EP\s*\d+$|^E\d{1,3}$", n, re.I):
      seen.add(n)
      names.append(n)
  for m in re.finditer(r"<div[^>]*class=\"[^\"]*\bplaylist\b[^\"]*\"[^>]*>",
            text, re.I):
    seg = text[m.end():m.end() + 2500]
    hm = re.search(r"<h[34][^>]*>(.*?)</h[34]>", seg, re.I | re.S)
    if hm: _add(re.sub(r"<[^>]+>", " ", hm.group(1)))
  if names: return names[:20]
  _strong = (r"<(a|button|li|span|div|h3|h4)[^>]*"
       r"(?:class|id|data-toggle|role)\s*=\s*\"[^\"]*"
       r"(?:tab|playlist|source|server|playfrom|vod-play)"
       r"[^\"]*\"[^>]*>(.*?)</\1>")
  _weak = (r"<(a|button|li|span|div|h3|h4)[^>]*"
      r"(?:class|id)\s*=\s*\"(?:[^\"]*[-_\s])?lines?"
      r"(?:[-_\s][^\"]*)?\"[^>]*>(.*?)</\1>")
  for pat in (_strong, _weak):
    for m in re.finditer(pat, text, re.I | re.S):
      tag = m.group(0)[:m.group(0).find(">") + 1]
      if re.search(r"(rank|recommend|related|guess|hotlist|"
            r"toplist|sidebar|top-line|bottom-line|line-dot)",
            tag, re.I):
        continue
      if re.search(r"href\s*=\s*\"[^\"]*(voddetail|/detail|/movie/|"
            r"/book/|/video/)", tag, re.I):
        continue
      if "<img" in m.group(2).lower(): continue
      _add(re.sub(r"<[^>]+>", " ", m.group(2)))
    if names: return names[:20]
  for m in re.finditer(
      r"<a[^>]+href\s*=\s*\"#(?:playlist|play|source|server|line)"
      r"[^\"]*\"[^>]*>(.*?)</a>", text, re.I | re.S):
    _add(re.sub(r"<[^>]+>", " ", m.group(1)))
  return names[:20]
def extract_pan_links(html_text, base):
  text = _unesc(_norm(html_text).replace("\\/", "/"))
  found = {}
  order = []
  def _add(raw, name="", code=""):
    raw = normalize_pan(raw, code)
    kind = pan_kind(raw)
    if not kind: return
    key = re.sub(r"[?&](pwd|password)=[^&]*", "", raw, flags=re.I)
    if key in found:
      old = found[key]
      if not re.search(r"[?&](pwd|password)=", old["raw"], re.I) \
          and re.search(r"[?&](pwd|password)=", raw, re.I):
        old["raw"] = raw
      if not old["name"] and name: old["name"] = name
      return
    found[key] = {"kind": kind, "raw": raw,
           "name": _pan_ep_name(name, _PAN_LABEL[kind])}
    order.append(key)
  _items180 = [m.start() for m in re.finditer(r"pan-link-item", text)]
  for _ii180, _pos180 in enumerate(_items180):
    _end180 = (_items180[_ii180 + 1] if _ii180 + 1 < len(_items180)
         else min(len(text), _pos180 + 1200))
    _seg180 = text[_pos180:min(_end180, _pos180 + 1200)]
    _tm180 = re.search(r"pan-link-title[^>]*>(.*?)</", _seg180, re.S)
    _title180 = _clean(_tm180.group(1)) if _tm180 else ""
    for _um180 in re.finditer(
        r"(magnet:\?xt=[^\s\"'<>]+|ed2k://[^\s\"'<>]+"
        r"|thunder://[^\s\"'<>]+|https?://[^\s\"'<>]+)",
        _seg180, re.I):
      _raw180 = _um180.group(1).rstrip("),;，。")
      if not pan_kind(unwrap_jump(_raw180)): continue
      _win180 = _seg180[_um180.end():_um180.end() + 240]
      _cm180 = _CODE_RE.search(_win180)
      _add(_raw180, _title180, _cm180.group(1) if _cm180 else "")
      break
  for lk in parse_links(html_text, base):
    href = lk["href"]
    if pan_kind(unwrap_jump(href)):
      _m = _CODE_RE.search((lk.get("text") or "") + " "
                + (lk.get("title") or ""))
      _add(href, lk.get("text") or lk.get("title") or "",
        _m.group(1) if _m else "")
  for m in re.finditer(
      r"(magnet:\?xt=[^\s\"'<>]+|ed2k://[^\s\"'<>]+|thunder://[^\s\"'<>]+"
      r"|https?://[^\s\"'<>]+)", text, re.I):
    raw = m.group(1).rstrip("),;，。")
    if not pan_kind(unwrap_jump(raw)): continue
    win = text[m.end():m.end() + 240]
    _cut = min([i for i in (win.find("<a "), win.find("http"),
                win.find("magnet:")) if i >= 0] or [len(win)])
    _m = _CODE_RE.search(win[:_cut])
    _add(raw, "", _m.group(1) if _m else "")
  groups = {}
  for key in order:
    item = found[key]
    groups.setdefault(item["kind"], []).append(item)
  lines = []
  for kind in _PAN_ORDER:
    items = groups.get(kind) or []
    if not items: continue
    eps = []
    for i, item in enumerate(items[:200], 1):
      name = item["name"] or ("推送" if len(items) == 1
                  else "资源%d" % i)
      eps.append({"name": name, "url": "push://" + item["raw"]})
    lines.append({"from": _PAN_LABEL[kind], "pan": kind, "eps": eps})
  return lines
def pan_locked180(html_text):
  text = _norm(html_text)
  if not text: return 0
  _pan_mark = ("pan-link-item" in text or "pan-group" in text
        or "pan-lock" in text)
  _lock = ("pan-lock" in text or "登录后可查看完整网盘链接" in text
      or "登录后查看网盘" in text
      or ("登录后可见" in text and "网盘" in text))
  if not (_pan_mark and _lock): return 0
  return max(1, text.count("pan-link-item"))
def data_link_servers180(html_text):
  return []
def jump_template180(html_text):
  return ""
def wp_cards180(html_text, base, limit=60):
  return []
def extract_play_lines(html_text, base, detail_url):
  groups = {}
  order = []
  seen = set()
  audios = []
  pan_lines = extract_pan_links(html_text, base)
  for lk in parse_links(html_text, base):
    href, text = lk["href"], (lk["text"] or lk["title"]).strip()
    if href in seen or href == detail_url: continue
    if lk.get("rel"): continue
    if pan_kind(unwrap_jump(href)):
      seen.add(href)
      continue
    if _AUDIO_EXT.search(href):
      seen.add(href)
      audios.append({"name": text[:30] if text and len(text) <= 30
             else "音频%d" % (len(audios) + 1),
             "url": href})
      continue
    if re.search(r"(vodtype|vodshow|vodsearch|login|register|/genre/|/category|"
          r"/categories|/lists?/|/tags?/|/channel|watch-party|/auth/|/party|"
          r"/links\?|/index/links|/ad[sx]?/|redirect|"
          r"[?&](search|keyword|wd|q)=|/search[/?])", href, re.I):
      continue
    if re.fullmatch(r"(all episodes|全部集数|全部剧集|episode list|选集|"
            r"random|随机)", text, re.I):
      continue
    _seg178 = urlparse(href).path.rstrip("/").rsplit("/", 1)[-1]
    if not re.search(r"\d", _seg178) and (
        text in ("回家的路", "加入我们", "关于我们", "回到首页",
            "联系我们", "用户中心", "关于本站", "加入收藏")
        or re.fullmatch(
          r"(goHome|joinUs|aboutMe|aboutUs|contactUs|home|"
          r"about|join|contact|login|register|help|index)",
          _seg178, re.I)):
      continue
    if urlparse(href).path == urlparse(detail_url).path: continue
    is_play = bool(_PLAY_HREF.search(href)) or bool(
      _VIDEO_EXT.search(href))
    is_ep = bool(_EP_TEXT.search(text)) and len(text) <= 24
    is_btn = bool(_PLAY_BTN.search(text))
    if not (is_play or is_btn or (is_ep and not _DETAIL_PATH.search(href))): continue
    if lk.get("img") and len(text) > 24 and not is_btn: continue
    if _LINE_REMARKS.search(text) and not re.fullmatch(
        r"第\s*\d+\s*[集期话]", text):
      continue
    if not is_btn: seen.add(href)
    sid = "1"
    sm = re.search(r"-(\d+)-(\d+)(?:\.html|/|$)", urlparse(href).path)
    if sm:
      sid = sm.group(1)
    else:
      qm = re.search(r"[?&](?:sid|source|server|line)=(\w+)", href)
      if qm:
        sid = qm.group(1)
      elif is_btn:
        sid = "btn"
      else:
        pat = re.sub(r"\d+", "#", urlparse(href).path)
        pat = re.sub(r"/[^/]{16,}$", "/#", pat)
        sid = pat
    name = text if (text and len(text) <= 24) else ""
    if is_btn: name = "正片"
    if sid not in groups:
      groups[sid] = []
      order.append(sid)
    groups[sid].append({"name": name, "url": href})
  _player_cfg = bool(re.search(
    r"(MacPlayer|player_aaaa|DPlayer|Artplayer|artplayer|ckplayer|"
    r"jwplayer|videojs|\.m3u8|og:video)", html_text or "", re.I))
  _tab_names = extract_line_tab_names(html_text)
  def _ep_like(ep):
    return (_ep_num(ep["name"]) is not None
        or ep["name"] in ("正片", "HD", "蓝光", "高清", "全集",
                 "上集", "下集")
        or bool(_PLAY_HREF.search(ep["url"]))
        or bool(_VIDEO_EXT.search(ep["url"])))
  _drop_sids = set()
  _single_fake = []
  for _sid in order:
    _eps = groups[_sid]
    if len(_eps) >= 6:
      _title = sum(1 for ep in _eps
            if _ep_num(ep["name"]) is None
            and (len(ep["name"]) > 12 or not ep["name"]
               or re.search(r"\d+\s*(分钟|min|sec|秒)|"
                     r"\b(1080p|720p|480p|4K)\b",
                     ep["name"], re.I)))
      _play = sum(1 for ep in _eps if _PLAY_HREF.search(ep["url"])
            and not re.search(r"/video\.", ep["url"]))
      _detail = sum(1 for ep in _eps
             if _DETAIL_PATH.search(ep["url"])
             or re.search(r"/video\.", ep["url"]))
      if _title >= len(_eps) * 0.7 and _play < len(_eps) * 0.3 \
          and _detail >= len(_eps) * 0.5:
        _drop_sids.add(_sid)
    elif len(_eps) == 1 and not _ep_like(_eps[0]): _single_fake.append(_sid)
  if len(_single_fake) >= 5 and order and \
      len(_single_fake) >= len(order) * 0.6:
    _drop_sids.update(_single_fake)
  lines = []
  for sid in order:
    if sid in _drop_sids: continue
    eps = [ep for ep in groups[sid]
       if not (pan_lines and _is_year_name(ep["name"]))]
    if not eps: continue
    if pan_lines:
      _direct = any(_VIDEO_EXT.search(ep["url"]) for ep in eps)
      _ep_nums = sum(1 for ep in eps
             if _ep_num(ep["name"]) is not None
             and not _is_year_name(ep["name"]))
      _parse_ev = _player_cfg or (
        len(eps) >= 2 and _ep_nums >= len(eps)
        and any(re.search(r"vodplay|/play/", ep["url"], re.I)
            for ep in eps))
      if not (_direct or _parse_ev): continue
    if len(eps) == 1 and sid != "btn" and not _PLAY_HREF.search(eps[0]["url"]) \
        and _ep_num(eps[0]["name"]) is None and eps[0]["name"] not in ("正片",):
      continue
    _by_url = {}
    for ep in eps:
      _old = _by_url.get(ep["url"])
      if _old is None or (_old["name"] in ("正片", "")
                and ep["name"] not in ("正片", "")):
        _by_url[ep["url"]] = ep
    eps = [ep for ep in eps if _by_url.get(ep["url"]) is ep]
    nums = [_ep_num(ep["name"]) for ep in eps]
    if len(eps) > 1 and sum(1 for n in nums if n is not None) >= len(eps) * 0.6:
      eps = [ep for _, ep in sorted(
        enumerate(eps),
        key=lambda t: (0, nums[t[0]], t[0]) if nums[t[0]] is not None
        else (1, 0, t[0]))]
    eps = eps[:1000]
    seen_name, uniq = set(), []
    for ep in eps:
      key = ep["name"] or ep["url"]
      if key in seen_name and len(eps) > 3: continue
      seen_name.add(key)
      uniq.append(ep)
    eps = uniq
    for i, ep in enumerate(eps, 1):
      if not ep["name"]: ep["name"] = "第%02d集" % i
    _lname = ""
    if str(sid).isdigit() and 1 <= int(sid) <= len(_tab_names):
      _lname = _tab_names[int(sid) - 1]
    elif "/" not in str(sid) and "." not in str(sid) \
        and clean_line_name(sid):
      _lname = clean_line_name(sid)
    elif len(lines) < len(_tab_names): _lname = _tab_names[len(lines)]
    lines.append({"from": _lname, "eps": eps})
  _dn = dedupe_line_names([l["from"] for l in lines])
  for _i, _l in enumerate(lines): _l["from"] = _dn[_i]
  if audios: lines.append({"from": "音频", "eps": audios[:500]})
  _dl180 = data_link_servers180(html_text)
  if len(_dl180) >= 2:
    _tpl180 = jump_template180(html_text)
    _b64_180 = base64.urlsafe_b64encode(
      _tpl180.encode("utf-8")).decode("ascii").rstrip("=") \
      if _tpl180 else ""
    _dl_lines180 = [{"from": s["label"],
            "eps": [{"name": "正片",
                 "url": "datalink180|" + s["hex"]
                 + "|" + _b64_180}]}
            for s in _dl180]
    lines = _dl_lines180 + [
      l for l in lines
      if any(_VIDEO_EXT.search(ep["url"]) for ep in l["eps"])]
  lines.extend(pan_lines)
  return lines
def _decode_player_url(url, encrypt):
  url = str(url or "")
  try:
    enc = int(encrypt or 0)
  except (TypeError, ValueError):
    enc = 0
  if enc == 2:
    try:
      url = base64.b64decode(url).decode("utf-8", "ignore")
    except (ValueError, UnicodeDecodeError):
      pass
  if enc in (1, 2):
    url = re.sub(r"%u([0-9a-fA-F]{4})",
           lambda m: chr(int(m.group(1), 16)), url)
    url = unquote(url)
  return url.strip()
def _unpack_packer(text):
  return ""
def _packer_script_urls(html_text, base):
  return []
def media_definitions172(html_text, base):
  return []
def cdnline_pair178(html_text, base):
  return None
def sniff_play(html_text, base):
  text = _unesc(_norm(html_text).replace("\\/", "/"))
  _unpacked = _unpack_packer(text)
  if _unpacked: text = text + "\n" + "\n".join(_unpacked)
  _cdn178 = cdnline_pair178(text, base)
  if _cdn178:
    return {"kind": "direct", "url": _cdn178[0],
        "from": "cdnline178", "alts": _cdn178[1:3]}
  _md172 = media_definitions172(text, base)
  if _md172:
    return {"kind": "direct", "url": _md172[0]["url"],
        "from": "mediaDefinitions172",
        "alts": [e["url"] for e in _md172[1:]]}
  for var in ("player_aaaa", "player_data", "playerconfig", "playerConfig"):
    m = re.search(var + r"\s*=\s*(\{)", text)
    if not m: continue
    frag = _balanced(text, m.start(1))
    if not frag: continue
    try:
      obj = json.loads(frag)
    except ValueError:
      continue
    if not isinstance(obj, dict): continue
    url = _decode_player_url(obj.get("url"), obj.get("encrypt"))
    frm = str(obj.get("from") or "")
    if pan_kind(unwrap_jump(url)):
      return {"kind": "push", "url": "push://" + normalize_pan(url),
          "from": frm or "pan"}
    if url and not url.startswith("http") and _VIDEO_EXT.search(url): url = _abs(base, url)
    if _VIDEO_EXT.search(url): return {"kind": "direct", "url": url, "from": frm}
    if _AUDIO_EXT.search(url): return {"kind": "audio", "url": _abs(base, url), "from": frm}
    if url.startswith("http"): return {"kind": "parse", "url": url, "from": frm}
    if url: return {"kind": "token", "url": url, "from": frm}
  for pat in (r"property=[\"']og:video(?::url|:secure_url)?[\"'][^>]*"
        r"content=[\"']([^\"']+)",
        r"content=[\"']([^\"']+)[\"'][^>]*property=[\"']"
        r"og:video(?::url|:secure_url)?[\"']",
        r"name=[\"']twitter:player:stream[\"'][^>]*"
        r"content=[\"']([^\"']+)"):
    m = re.search(pat, text, re.I)
    if m:
      url = _abs(base, _unesc(m.group(1)))
      if url and _VIDEO_EXT.search(url):
        return {"kind": "direct", "url": url, "from": "og-video"}
      if url and url.startswith("http"):
        return {"kind": "parse", "url": url, "from": "og-video"}
  for pat in (r"(?:new\s+(?:DPlayer|Artplayer|ArtPlayer)|video\s*:\s*\{[^}]*?)"
        r"url\s*:\s*[\"']([^\"']+)[\"']",
        r"(?:ckplayer|jwplayer|videojs|MacPlayer)[\s\S]{0,400}?"
        r"(?:file|source|src|url)\s*[:=]\s*[\"']([^\"']+)[\"']",
        r"sources\s*:\s*\[\s*\{[^}]*?src\s*:\s*[\"']([^\"']+)[\"']",
        r"(?:loadSource|source)\s*[:\(]\s*[\"']([^\"']+)[\"']",
        r"mediaDefinitions[\s\S]{0,600}?videoUrl\s*:\s*[\"']([^\"']+)[\"']",
        r"flashvars[\s\S]{0,800}?(?:videoUrl|mediaUrl)\s*[:=]\s*[\"']([^\"']+)[\"']"):
    for m in re.finditer(pat, text, re.I):
      url = _abs(base, _unesc(m.group(1)))
      if url and _VIDEO_EXT.search(url):
        return {"kind": "direct", "url": url, "from": "player-config"}
      if url and _AUDIO_EXT.search(url):
        return {"kind": "audio", "url": url, "from": "player-config"}
      if url and url.startswith("http") and "player" in url:
        return {"kind": "parse", "url": url, "from": "player-config"}
  for pat in (r"setVideo(?:UrlHigh|UrlLow|HLS|Url)\s*\(\s*[\"']([^\"']+)[\"']",
        r"html5player\.[\w]+\s*\(\s*[\"']([^\"']+\.(?:mp4|m3u8)[^\"']*)[\"']",
        r"\"contentUrl\"\s*:\s*\"([^\"]+)\"",
        r"\"embedUrl\"\s*:\s*\"([^\"]+)\"",
        r"name=[\"']twitter:player[\"'][^>]*content=[\"']([^\"']+)",
        r"content=[\"']([^\"']+)[\"'][^>]*name=[\"']twitter:player[\"']",
        r"[\"']?(?:quality_\d+p|video_\d+p|hls|manifestUrl|"
        r"playbackUrl|streamUrl|dashUrl)[\"']?\s*[:=]\s*[\"']([^\"']+)[\"']"):
    for m in re.finditer(pat, text, re.I):
      url = _abs(base, _unesc(m.group(1)))
      if url and _VIDEO_EXT.search(url):
        return {"kind": "direct", "url": url, "from": "tube-player"}
      if url and url.startswith("http") and re.search(
          r"(player|embed)", url, re.I):
        return {"kind": "parse", "url": url, "from": "tube-embed"}
  for field in ("playUrl", "play_url", "videoUrl", "video_url", "hlsUrl",
         "m3u8", "streamUrl", "file", "src", "url"):
    for m in re.finditer(r'"' + field + r'"\s*:\s*"([^"]+)"', text):
      url = _unesc(m.group(1))
      if _VIDEO_EXT.search(url) and url.startswith("http"):
        return {"kind": "direct", "url": url, "from": "json-" + field}
      if _AUDIO_EXT.search(url) and url.startswith("http"):
        return {"kind": "audio", "url": url, "from": "json-" + field}
  for m in re.finditer(r"<(?:video|audio|source)\b([^>]*)>", text, re.I | re.S):
    for attr in ("src", "data-src", "data-url"):
      v = _abs(base, _unesc(_attr(m.group(1), attr)))
      if v and _VIDEO_EXT.search(v):
        return {"kind": "direct", "url": v, "from": "video-tag"}
      if v and _AUDIO_EXT.search(v): return {"kind": "audio", "url": v, "from": "audio-tag"}
  for ext in ("m3u8", "mp4", "mkv", "flv", "webm", "mov"):
    urls = []
    for m in re.finditer(r"https?://[^\s\"'<>|]+\." + ext + r"(?:\?[^\s\"'<>]*)?", text, re.I):
      u = m.group(0).rstrip("\\,;)")
      if re.search(r"(/ads?/|banner|promo|preroll|vast|preview|trailer)",
            u, re.I):
        continue
      if u not in urls: urls.append(u)
    if urls:
      def _q(u):
        for i, tag in enumerate(("1080", "720", "480", "360")):
          if tag in u: return i
        return 9
      urls.sort(key=_q)
      return {"kind": "direct", "url": urls[0], "from": "regex-" + ext,
          "alts": urls[1:3]}
  for m in re.finditer(r"[\"'=\s|](/[^\s\"'<>|]+\.(?:m3u8|mp4)(?:\?[^\s\"'<>|]*)?)",
            text, re.I):
    u = _abs(base, m.group(1).rstrip("\\,;)"))
    if u and not re.search(r"(/ads?/|banner|promo|preroll|preview|trailer)",
               u, re.I):
      return {"kind": "direct", "url": u, "from": "relative-stream"}
  _pscripts = _packer_script_urls(html_text, base)
  if _pscripts:
    return {"kind": "packer-script", "url": _pscripts[0],
        "from": "packer-script", "alts": _pscripts[1:3]}
  _emb = re.search(r"(?:player\.bilibili\.com/player\.html\?[^\s\"'<>]*"
          r"bvid=(BV[\w]+)|bilibili\.com/video/(BV[\w]+))", text, re.I)
  if _emb and re.search(r"(iframe|embed|player|og:video)", text, re.I):
    return {"kind": "parse",
        "url": "https://www.bilibili.com/video/"
           + (_emb.group(1) or _emb.group(2)),
        "from": "bilibili-embed"}
  _emb = re.search(r"youtube(?:-nocookie)?\.com/embed/([\w-]{6,})", text, re.I)
  if _emb:
    return {"kind": "parse",
        "url": "https://www.youtube.com/watch?v=" + _emb.group(1),
        "from": "youtube-embed"}
  _iframes = []
  for m in re.finditer(r"<iframe\b([^>]*)>", text, re.I | re.S):
    src = _abs(base, _unesc(_attr(m.group(1), "src") or _attr(m.group(1), "data-src")))
    if src and not re.search(r"(google|facebook|twitter|analytics|recaptcha|"
                r"doubleclick|adsystem|adserver|/ads?/)", src, re.I):
      _score = 2 if re.search(r"(player|embed|video|play)", src, re.I) else 0
      _iframes.append((_score, src))
  if _iframes:
    _iframes.sort(key=lambda t: -t[0])
    return {"kind": "parse", "url": _iframes[0][1], "from": "iframe",
        "alts": [u for _, u in _iframes[1:3]]}
  if re.search(r"(MacPlayer|DPlayer|Artplayer|video-js|<video\b|jwplayer|plyr|"
        r"bilibili-player|acfun.*player|player-container)", text, re.I):
    return {"kind": "parse", "url": base, "from": "player-page"}
  return {"kind": "empty", "url": "", "from": ""}
def shield_kind(html_text):
  low = _norm(html_text).lower()
  if not low: return ""
  if re.search(r"(just a moment|cf-chl[-_]|challenges\.cloudflare\.com|"
        r"checking your browser before accessing|"
        r"verify you are human.{0,80}cloudflare|"
        r"cloudflare.{0,80}(security check|challenge|ray id))", low):
    return "cloudflare-challenge"
  if re.search(r"(attention required.{0,80}cloudflare|"
        r"sorry, you have been blocked.{0,120}cloudflare|"
        r"cloudflare.{0,80}(blocked|error 10\d\d))", low):
    return "cloudflare-block"
  if "ddos-guard" in low or "ddos guard" in low: return "ddos-guard"
  if re.search(r"(sucuri website firewall|access denied - sucuri)", low): return "sucuri"
  if re.search(r"(incapsula incident|imperva.{0,60}(blocked|challenge))", low):
    return "imperva"
  if re.search(r"(akamai.{0,60}(reference #|access denied)|"
        r"reference #\d+\.[0-9a-f]+\.[0-9a-f]+)", low):
    return "akamai"
  return ""
def js_cookie_pairs(html_text):
  pairs = []
  for m in re.finditer(r"document\.cookie\s*=\s*([\"'])(.*?)\1",
            html_text or "", re.I | re.S):
    first = m.group(2).split(";")[0].strip()
    if "=" in first:
      name, value = first.split("=", 1)
      name, value = name.strip(), value.strip()
      if re.fullmatch(r"[\w\-\.]+", name) and value: pairs.append((name, value))
  return pairs
def is_js_cookie_challenge(html_text):
  text = html_text or ""
  if not text or len(text) > 8000: return False
  if not js_cookie_pairs(text): return False
  return bool(re.search(r"(location\.reload|window\.location|"
             r"location\.href|location\.replace|"
             r"document\.location)", text, re.I))
def _balanced(text, start):
  pairs = {"{": "}", "[": "]"}
  if start >= len(text) or text[start] not in pairs: return ""
  stack, instr, esc = [], "", False
  for i in range(start, min(len(text), start + 2000000)):
    ch = text[i]
    if instr:
      if esc:
        esc = False
      elif ch == "\\":
        esc = True
      elif ch == instr: instr = ""
      continue
    if ch in ("'", '"'):
      instr = ch
    elif ch in pairs:
      stack.append(pairs[ch])
    elif stack and ch == stack[-1]:
      stack.pop()
      if not stack: return text[start:i + 1]
  return ""
def detail_meta(html_text, base):
  text = html_text or ""
  name = ""
  m = re.search(r"<h1\b[^>]*>(.*?)</h1>", text, re.I | re.S)
  if m: name = _clean(m.group(1))
  if not name or re.search(r"(登录|注册|login|sign in)", name, re.I):
    name = ""
    for pat in (r"property=[\"']og:title[\"'][^>]*content=[\"']([^\"']+)",
          r"content=[\"']([^\"']+)[\"'][^>]*property=[\"']og:title"):
      m = re.search(pat, text, re.I)
      if m:
        name = _clean(m.group(1))
        break
  if not name:
    m = re.search(r"<title[^>]*>(.*?)</title>", text, re.I | re.S)
    if m: name = re.split(r"[-_|]", _clean(m.group(1)))[0].strip()
  if name.startswith("http") or re.search(r"(登录|注册)$", name): name = ""
  pic = ""
  for pat in (r"property=[\"']og:image[\"'][^>]*content=[\"']([^\"']+)",
        r"content=[\"']([^\"']+)[\"'][^>]*property=[\"']og:image",
        r"name=[\"']twitter:image[\"'][^>]*content=[\"']([^\"']+)",
        r"content=[\"']([^\"']+)[\"'][^>]*name=[\"']twitter:image"):
    m = re.search(pat, text, re.I)
    if m and not re.search(r"(icon|logo|avatar|placeholder)", m.group(1), re.I):
      pic = _abs(base, m.group(1))
      break
  desc = ""
  for pat in (r"name=[\"']description[\"'][^>]*content=[\"']([^\"']+)",
        r"content=[\"']([^\"']+)[\"'][^>]*name=[\"']description",
        r"property=[\"']og:description[\"'][^>]*content=[\"']([^\"']+)"):
    m = re.search(pat, text, re.I)
    if m:
      desc = _clean(m.group(1))[:500]
      break
  year = ""
  ym = re.search(r"(?:年份|上映|发行|year)[^0-9]{0,12}((?:19|20)\d{2})",
         _clean(text[:30000]), re.I)
  if not ym: ym = re.search(r"\b((?:19|20)\d{2})\b", name + " " + desc)
  if ym: year = ym.group(1)
  clean_text = _clean(text[:60000])
  def _label(labels, limit=80):
    for lab in labels:
      m = re.search(lab + r"[:：]\s*([^|/]{1,120}?)(?:\s{2,}|$|"
             r"(?:导演|主演|演员|地区|语言|年份|类型|简介|豆瓣评分|评分)[:：])",
             clean_text)
      if m:
        v = _clean(m.group(1)).strip(" ,，、")
        if v and len(v) <= limit: return v
    return ""
  score = ""
  sm = re.search(r"(?:豆瓣评分|评分|score)[:：]?\s*([0-9]+(?:\.[0-9]+)?)",
         clean_text, re.I)
  if sm: score = sm.group(1)
  return {"vod_name": name[:80], "vod_pic": pic, "vod_content": desc,
      "vod_year": year,
      "vod_actor": _label(("主演", "演员", "actor")),
      "vod_director": _label(("导演", "director")),
      "vod_area": _label(("地区", "国家", "area"), 40),
      "vod_lang": _label(("语言", "lang"), 40),
      "vod_score": score}

import threading as _threading
import time as _time
import requests as _requests
try:
  from base.spider import Spider as _BaseSpider
except Exception:
  class _BaseSpider(object):
    def init(self, extend=""):
      pass
class Spider(_BaseSpider):
  def __init__(self):
    self.cfg = dict(CONFIG)
    self.host = self.cfg.get("host", "")
    self._tls = _threading.local()
    self._lock = _threading.Lock()
    self._cache = {}
    self._render_cls = None
    self._render_dead = False
    self._render_fail = 0
    self._render_cool_until = 0
    self._rendered_urls = set()
    self._last_err = ""
    self._page_sig = {}
    self._healed = False
    self._shield_cookie = ""
    self._shield_ua = ""
    _ck180 = str((globals().get("CK98")))
    _ua180 = str((globals().get("UA98")))
    if _ck180 and _ck180 != "__COOK" + "IE__": self._shield_cookie = _ck180
    if _ua180 and _ua180 != "__U" + "A__": self._shield_ua = _ua180
    self._ck_host180 = str((globals().get("CK_HOST98")))
    self._cookie_jar = None
    self._seed_lock = _threading.Lock()
    self._seeded_at = 0
  def getName(self):
    return (self.cfg.get("display_name") or self.cfg.get("name")
        or "webgen")
  def localProxy(self, params):
    return self.proxy(params)
  def isVideoFormat(self, url):
    return bool(_VIDEO_EXT.search(str((url)))
          or re.search(r"\.(m3u8|mp4|mkv|flv|mov|webm)(\?|#|$)",
                str((url)), re.I))
  def manualVideoCheck(self):
    return False
  def destroy(self):
    with self._lock: self._cache.clear()
  def getDependence(self):
    return []
  def action(self, action):
    return ""
  def init(self, extend=""):
    if extend:
      try:
        ext = json.loads(extend) if isinstance(extend, str) else extend
        if isinstance(ext, dict):
          for k in ("host", "search_template", "name",
               "display_name"):
            if ext.get(k): self.cfg[k] = str(ext[k])
          if ext.get("hosts") and isinstance(ext["hosts"], list):
            self.cfg["hosts"] = [str(x) for x in ext["hosts"]
                      if str(x).startswith("http")]
          self.host = self.cfg.get("host", self.host)
      except (ValueError, TypeError):
        pass
  def _seed_cookies(self):
    with self._seed_lock:
      if _time.time() - self._seeded_at < 600: return
      self._seeded_at = _time.time()
      try:
        self._session().get(
          self.host + "/",
          headers={"User-Agent": self.cfg.get("ua", "")},
          timeout=8)
      except Exception:
        pass
  def proxy(self, params):
    url = str(((params or {}).get("url")))
    if url.startswith("//"): url = "https:" + url
    url = _upgrade_pic_https(url, self.host)
    if not url.startswith("http"): return [404, "text/plain", ""]
    _ref = str(((params or {}).get("referer"))) or (self.host + "/")
    try:
      r = None
      for _try in range(2):
        try:
          r = self._session().get(
            url, headers={"User-Agent": self.cfg.get("ua", ""),
                   "Referer": _ref}, timeout=10)
        except _requests.RequestException:
          r = None
        if r is not None and r.status_code == 200 and r.content: break
        if _try == 0: self._seed_cookies()
      if r is None or r.status_code != 200 or not r.content: return [404, "text/plain", ""]
      content = r.content
      _key = self.cfg.get("pic_aes_key") or ""
      if _key and not content[:3] == b"\xff\xd8\xff" \
          and not content[:4] == b"\x89PNG":
        try:
          try:
            from Crypto.Cipher import AES as _AES
            _dec = _AES.new(_key.encode(), _AES.MODE_ECB).decrypt(
              content[:len(content) // 16 * 16])
          except ImportError:
            _dec = aes_ecb_decrypt(content, _key.encode())
          if _dec and 0 < _dec[-1] <= 16: _dec = _dec[:-_dec[-1]]
          try:
            _b64 = base64.b64decode(
              _dec.strip(), validate=False)
            if _b64[:3] == b"\xff\xd8\xff" or _b64[:4] == b"\x89PNG" \
                or _b64[:4] == b"RIFF":
              _dec = _b64
          except Exception:
            pass
          if _dec[:3] == b"\xff\xd8\xff" or _dec[:4] == b"\x89PNG" \
              or _dec[:4] == b"RIFF":
            content = _dec
        except Exception:
          pass
      if content[:3] == b"\xff\xd8\xff":
        mime = "image/jpeg"
      elif content[:4] == b"\x89PNG":
        mime = "image/png"
      elif content[:4] == b"RIFF":
        mime = "image/webp"
      else:
        mime = r.headers.get("Content-Type", "image/jpeg").split(";")[0]
      return [200, mime, content]
    except _requests.RequestException as e:
      self._last_err = "pic-proxy:" + type(e).__name__
      return [404, "text/plain", ""]
  def _session(self):
    sess = getattr(self._tls, "sess", None)
    if sess is None:
      sess = _requests.Session()
      with self._lock:
        if self._cookie_jar is None:
          self._cookie_jar = sess.cookies
        else:
          sess.cookies = self._cookie_jar
      self._tls.sess = sess
    return sess
  def _pic(self, pic):
    if not pic: return pic
    if pic.startswith("//"): pic = "https:" + pic
    pic = _upgrade_pic_https(pic, self.host)
    for _pat, _repl in (([])):
      try:
        pic = re.sub(_pat, _repl, pic)
      except re.error:
        pass
    pass
    proxy_url = getattr(super(), "proxyUrl", None)
    if callable(proxy_url):
      try:
        return proxy_url({"url": pic, "referer": self.host + "/"})
      except Exception:
        return pic
    return pic
  def _fix_pics(self, cards):
    for c in cards or []:
      if isinstance(c, dict) and c.get("vod_pic"): c["vod_pic"] = self._pic(c["vod_pic"])
    if self._is_pan_site():
      cards = [self._pan_folder_card(c) for c in (cards or [])
          if isinstance(c, dict)]
    return cards
  def _ck_host_ok180(self, url):
    try:
      hn = ((urlparse(url).hostname)).lower()
      ref = ((self._ck_host180 or urlparse(self.host).hostname)).lower()
      if not hn or not ref: return False
      root = ".".join(ref.split(".")[-2:])
      return hn == ref or hn == root or hn.endswith("." + root)
    except Exception:
      return False
  def _ck_headers180(self, url, headers):
    h = dict(headers or {})
    if self._shield_cookie and self._ck_host_ok180(url):
      if not h.get("Cookie"): h["Cookie"] = self._shield_cookie
      if self._shield_ua: h["User-Agent"] = self._shield_ua
    return h
  def _decode180(self, r):
    raw = (getattr(r, "content", b""))
    if not raw: return ""
    m = re.search(rb"charset\s*=\s*[\"']?([\w\-]+)",
           raw[:4096], re.I)
    enc = m.group(1).decode("ascii", "ignore").lower() if m else ""
    if enc in ("gb2312", "gbk", "gb18030"): return raw.decode("gb18030", "ignore")
    try:
      return raw.decode("utf-8")
    except UnicodeDecodeError:
      return raw.decode("gb18030", "ignore")
  def _datalink_play180(self, play_id):
    return {"parse": 1, "url": self.host + "/", "header": {}}
  def _render_html(self, url, timeout_ms=None):
    return ""
  def _renderable(self, url):
    return False
    low = url.lower()
    if re.search(r"\.(json|m3u8|mp4|xml|txt)(\?|$)", low): return False
    if "suggest" in low: return False
    return True
  def _get(self, url):
    if not url: return ""
    ttl = 600 if re.search(r"\.(js|json)(\?|$)", url, re.I) else 120
    with self._lock:
      hit = self._cache.get(url)
      if hit and _time.time() - hit[0] < ttl: return hit[1]
    text = self._get_uncached(url)
    pass
    if text and shield_kind(text): return ""
    if text:
      with self._lock:
        if len(self._cache) > 60: self._cache.clear()
        self._cache[url] = (_time.time(), text)
    return text
  def _get_uncached(self, url):
    if self._shield_cookie and url.startswith("http") \
        and self._ck_host_ok180(url):
      _h = {"User-Agent": self._shield_ua or self.cfg.get("ua", ""),
         "Referer": self.host + "/",
         "Cookie": self._shield_cookie}
      _t = self._get_direct(url, _h)
      if _t and not shield_kind(_t): return _t
      pass
    if self._renderable(url):
      rendered = self._render_html(url)
      if rendered: return rendered
    headers = self._ck_headers180(url, {
      "User-Agent": self.cfg.get("ua", ""),
      "Referer": self.host + "/"})
    fetch = getattr(super(), "fetch", None)
    if callable(fetch):
      for args, kw in (((url,), {"headers": headers}), ((url, headers), {}), ((url,), {})):
        try:
          r = fetch(*args, **kw)
        except TypeError:
          continue
        except Exception:
          break
        text = getattr(r, "text", None)
        if isinstance(text, str) and shield_kind(text): break
        if isinstance(text, str):
          if is_js_cookie_challenge(text):
            _pairs = js_cookie_pairs(text)
            _host = (urlparse(url).hostname)
            for _n, _v in _pairs:
              try:
                self._session().cookies.set(_n, _v, domain=_host, path="/")
              except Exception:
                pass
            _h2 = dict(headers)
            _h2["Cookie"] = "; ".join("%s=%s" % p for p in _pairs)
            _direct = self._get_direct(url, _h2)
            if _direct and not is_js_cookie_challenge(_direct): return _direct
            self._last_err = "js-cookie-challenge"
          if text.count("\ufffd") > 20:
            direct = self._get_direct(url, headers)
            if direct: return direct
          return text
        if isinstance(r, str): return r
        if isinstance(r, dict): return str((r.get("content") or r.get("text")))
        break
    _direct180 = self._get_direct(url, headers)
    return "" if shield_kind(_direct180) else _direct180
  def _get_direct(self, url, headers=None):
    headers = headers or {"User-Agent": self.cfg.get("ua", ""),
               "Referer": self.host + "/"}
    _urls = [url]
    for _h in (self.cfg.get("hosts") or []):
      _h = str(_h).rstrip("/")
      if _h and url.startswith(self.host) and _h != self.host:
        _urls.append(_h + url[len(self.host):])
    for _try, _url in enumerate(_urls[:3]):
      _text = self._get_direct_once(_url, headers,
                     12 if _try == 0 else 6)
      if _text:
        if _try: self._note_final(url, _url)
        return _text
    return ""
  def _get_direct_once(self, url, headers, timeout, _retried=False):
    try:
      r = self._session().get(url, headers=headers, timeout=timeout)
      if r.status_code >= 500:
        self._last_err = "http-%d" % r.status_code
        return ""
      self._note_final(url, r.url)
      text = self._decode180(r)
      if not _retried and is_js_cookie_challenge(text):
        _host = (urlparse(r.url).hostname)
        for _n, _v in js_cookie_pairs(text):
          try:
            self._session().cookies.set(_n, _v, domain=_host, path="/")
          except Exception:
            pass
        return self._get_direct_once(url, headers, timeout, _retried=True)
      return text
    except _requests.RequestException:
      return ""
  def _note_final(self, req_url, final_url):
    try:
      old = urlparse(self.host)
      new = urlparse((final_url))
      if not new.netloc or new.netloc == old.netloc: return
      def _reg(h):
        parts = h.split(".")
        return ".".join(parts[-2:]) if len(parts) >= 2 else h
      if _reg(new.netloc) != _reg(old.netloc): return
      new_host = "%s://%s" % (new.scheme or old.scheme, new.netloc)
      for c in self.cfg.get("classes", []):
        for k in ("type_id", "page_template"):
          v = str((c.get(k)))
          if v.startswith(self.host): c[k] = new_host + v[len(self.host):]
      tmpl = str((self.cfg.get("search_template")))
      if tmpl.startswith(self.host):
        self.cfg["search_template"] = new_host + tmpl[len(self.host):]
      self.host = new_host
      self.cfg["host"] = new_host
    except Exception as e:
      self._last_err = "host-drift:" + type(e).__name__
  def _heal_classes(self, html_text):
    pass
  def _post(self, url, data):
    headers = {"User-Agent": self.cfg.get("ua", ""), "Referer": self.host + "/"}
    post = getattr(super(), "post", None)
    if callable(post):
      try:
        r = post(url, data=data, headers=headers)
        text = getattr(r, "text", None)
        if isinstance(text, str) and text: return text
      except Exception:
        pass
    try:
      r = self._session().post(url, data=data, headers=headers, timeout=12)
      return self._decode180(r)
    except _requests.RequestException:
      return ""
  def _diag_card(self):
    c = self.cfg
    summary = ("站型=%s 分类=%d 搜索=%s host=%s render_fail=%d "
         "cache=%d last_err=%s" % (
           c.get("site_type", "?"),
           len(c.get("classes", [])),
           "有" if c.get("search_template")
           or c.get("search_candidates") else "无",
           self.host, self._render_fail,
           len(self._cache), self._last_err))
    return {"vod_id": "webdiag",
        "vod_name": "[webdiag] " + (c.get("display_name")
                      or c.get("name", "")),
        "vod_pic": "", "vod_remarks": summary[:120],
        "vod_content": summary}
  def _home_url(self):
    return (self.cfg.get("home_url"))
  def liveContent(self, url=""):
    return ""
    return (self._get(url or self._home_url()))
  def _is_pan_site(self):
    return ((False)
        or (False))
  @staticmethod
  def _pan_dec(text):
    return {}
  def _pan_drill(self, tid):
    return {"page": 1, "pagecount": 1, "limit": 0, "total": 0, "list": []}
  def _detail_pan(self, payload):
    return {"list": []}
  def _get_business172(self, url, kind):
    text = self._get(url)
    return text
    for _try in range(3):
      ok = False
      if text:
        if kind == "list":
          ok = len(extract_cards(text, url, 60)) >= 1
        else:
          ok = bool(media_definitions172(text, url)) or \
            sniff_play(text, url)["kind"] in (
              "direct", "audio", "push", "packer-script")
      if ok: return text
      text = self._get_uncached(url)
      if text:
        with self._lock: self._cache[url] = (_time.time(), text)
    return text
  def homeContent(self, filter=False):
    pass
    pass
    html_text = self._get_business172(self._home_url(), "list")
    lst = extract_cards(html_text, self._home_url(), 30) if html_text else []
    pass
    out = {"class": self.cfg.get("classes", []),
       "list": self._fix_pics(lst)}
    pass
    return out
  def homeVideoContent(self):
    pass
    pass
    pass
    html_text = self._get(self._home_url())
    return {"list": self._fix_pics(
      extract_cards(html_text, self._home_url(), 30) if html_text else [])}
  def categoryContent(self, tid, pg, filter=False, extend=None):
    try:
      pg = max(1, int(pg))
    except (TypeError, ValueError):
      pg = 1
    if str((tid)).startswith("folder|"):
      return self._pan_drill(tid) if pg == 1 else {
        "page": pg, "pagecount": 1, "limit": 0, "total": 0,
        "list": []}
    pass
    pass
    pass
    pass
    tmpl = ""
    for c in self.cfg.get("classes", []):
      if c.get("type_id") == tid:
        tmpl = c.get("page_template", "")
        break
    if extend and isinstance(extend, dict) \
        and self.cfg.get("filters"):
      for _k, _v in extend.items():
        if _v in (None, ""): continue
        for _attr in ("tid", "tmpl"):
          _u = tid if _attr == "tid" else tmpl
          if not _u: continue
          if re.search(r"[?&]" + re.escape(str(_k)) + r"=", _u):
            _u = re.sub(r"([?&]" + re.escape(str(_k)) + r"=)[^&]*",
                  r"\g<1>" + quote(str(_v), safe=""), _u)
          else:
            _u = _u + ("&" if "?" in _u else "?") + \
              quote(str(_k), safe="") + "=" + quote(str(_v), safe="")
          if _attr == "tid":
            tid = _u
          else:
            tmpl = _u
    if pg == 1:
      url = tid
    elif tmpl:
      url = tmpl.replace("{pg}", str(pg))
    elif "{pg}" in str(tid):
      url = str(tid).replace("{pg}", str(pg))
    else:
      sep = "&" if "?" in tid else "?"
      url = tid + sep + "page=%d" % pg
    html_text = self._get_business172(url, "list")
    lst = extract_cards(html_text, url, 60) if html_text else []
    sig = frozenset(c["vod_id"] for c in lst)
    prev = self._page_sig.get(str(tid))
    dup = bool(sig and prev and len(sig & prev) >= max(3, len(sig) * 0.8)
         and pg > 1)
    self._page_sig[str(tid)] = sig
    return {"page": pg, "pagecount": pg if (dup or not lst) else pg + 1,
        "limit": len(lst), "total": 9999 if lst else 0,
        "list": self._fix_pics(lst)}
  def detailContent(self, ids):
    vod_id = ids[0] if isinstance(ids, (list, tuple)) and ids else str((ids))
    if vod_id == "webdiag":
      d = self._diag_card()
      d.update({"vod_play_from": "诊断", "vod_play_url": "摘要$webdiag"})
      return {"list": [d]}
    if vod_id.startswith("pan|"): return self._detail_pan(self._pan_dec(vod_id[4:]))
    if vod_id.startswith("folder|"): return self._detail_pan(self._pan_dec(vod_id[7:]))
    pass
    pass
    pass
    pass
    html_text = self._get_business172(vod_id, "detail")
    if not html_text: return {"list": []}
    meta = detail_meta(html_text, vod_id)
    _dl180 = ([])
    if len(_dl180) >= 2:
      _tpl180 = jump_template180(html_text)
      _b64_180 = base64.urlsafe_b64encode(
        _tpl180.encode("utf-8")).decode("ascii").rstrip("=") \
        if _tpl180 else ""
      _lines180 = [{"from": s["label"],
             "eps": [{"name": "正片",
                 "url": "datalink180|" + s["hex"]
                 + "|" + _b64_180}]}
            for s in _dl180]
      _lines180 += extract_pan_links(html_text, vod_id)
      return {"list": [{
        "vod_id": vod_id,
        "vod_name": meta["vod_name"] or vod_id,
        "vod_pic": self._pic(meta["vod_pic"]),
        "vod_year": meta["vod_year"],
        "vod_actor": meta.get("vod_actor", ""),
        "vod_director": meta.get("vod_director", ""),
        "vod_area": meta.get("vod_area", ""),
        "vod_lang": meta.get("vod_lang", ""),
        "vod_score": meta.get("vod_score", ""),
        "vod_content": meta["vod_content"], "vod_remarks": "",
        "vod_play_from": "$$$".join(l["from"] for l in _lines180),
        "vod_play_url": "$$$".join(
          "#".join("%s$%s" % (ep["name"], ep["url"])
              for ep in l["eps"]) for l in _lines180)}]}
    _md172 = ([])
    if _md172:
      _eps172 = [{"name": (e["quality"] + "p" if e["quality"]
                and not e["quality"].endswith("p")
                else e["quality"] or "正片"),
            "url": vod_id + ("&" if "?" in vod_id else "?")
            + "md172=" + (e["quality"] or "best")}
           for e in _md172]
      _lines172 = [{"from": "在线播放", "eps": _eps172}] + \
        extract_pan_links(html_text, vod_id)
      return {"list": [{
        "vod_id": vod_id,
        "vod_name": meta["vod_name"] or vod_id,
        "vod_pic": self._pic(meta["vod_pic"]),
        "vod_year": meta["vod_year"],
        "vod_actor": meta.get("vod_actor", ""),
        "vod_director": meta.get("vod_director", ""),
        "vod_area": meta.get("vod_area", ""),
        "vod_lang": meta.get("vod_lang", ""),
        "vod_score": meta.get("vod_score", ""),
        "vod_content": meta["vod_content"], "vod_remarks": "",
        "vod_play_from": "$$$".join(l["from"] for l in _lines172),
        "vod_play_url": "$$$".join(
          "#".join("%s$%s" % (ep["name"], ep["url"])
              for ep in l["eps"]) for l in _lines172)}]}
    _sniff0 = sniff_play(html_text, vod_id)
    _pan0 = extract_pan_links(html_text, vod_id)
    if _sniff0["kind"] in ("direct", "packer-script", "audio"):
      _tabs0 = extract_line_tab_names(html_text)
      lines = [{"from": "音频" if _sniff0["kind"] == "audio"
           else (_tabs0[0] if _tabs0 else "在线播放"),
           "eps": [{"name": "正片", "url": vod_id}]}] + _pan0
    else:
      lines = extract_play_lines(html_text, vod_id, vod_id)
      pass
      pass
      pass
      if not lines and _sniff0["kind"] in ("parse", "push"):
        _tabs1 = extract_line_tab_names(html_text)
        lines = [{"from": _tabs1[0] if _tabs1 else "在线播放",
             "eps": [{"name": "正片", "url": vod_id}]}]
    _remarks180 = ""
    if not lines:
      _locked180 = pan_locked180(html_text)
      if _locked180:
        lines = [{"from": "网盘资源（需登录）",
             "eps": [{"name": "登录后查看（共%d条）"
                 % _locked180,
                 "url": "login-locked"}]}]
        _remarks180 = ("网盘链接需登录，共%d条；登录后用刷新"
               "验证烘焙，再重新打开详情" % _locked180)
    play_from, play_url = [], []
    for line in lines:
      play_from.append(line["from"])
      play_url.append("#".join(
        "%s$%s" % (ep["name"].replace("$", "").replace("#", ""),
              ep["url"] if ep["url"].startswith(
                ("push://", "pics://", "novel://"))
              else ep["url"].split("#")[0])
        for ep in line["eps"]))
    vod = {"vod_id": vod_id, "vod_name": meta["vod_name"] or vod_id,
       "vod_pic": self._pic(meta["vod_pic"]), "vod_year": meta["vod_year"],
       "vod_actor": meta.get("vod_actor", ""),
       "vod_director": meta.get("vod_director", ""),
       "vod_area": meta.get("vod_area", ""),
       "vod_lang": meta.get("vod_lang", ""),
       "vod_score": meta.get("vod_score", ""),
       "vod_content": meta["vod_content"],
       "vod_remarks": _remarks180,
       "vod_play_from": "$$$".join(play_from),
       "vod_play_url": "$$$".join(play_url)}
    return {"list": [vod]}
  def searchContent(self, key, quick=False, pg=1):
    key = str((key)).strip()
    if key == "webdiag":
      return {"list": [self._diag_card()], "page": 1, "pagecount": 1,
          "limit": 1, "total": 1}
    try:
      pg = max(1, int(pg))
    except (TypeError, ValueError):
      pg = 1
    pass
    pass
    pass
    pass
    tmpls = []
    if self.cfg.get("search_template"): tmpls.append(self.cfg["search_template"])
    for _t in ((self.cfg.get("search_candidates"))):
      if _t not in tmpls: tmpls.append(_t)
    if not tmpls or not key:
      return {"list": [], "page": 1, "pagecount": 1, "limit": 0, "total": 0}
    lst, url, html_text = [], "", ""
    _fallback = []
    for tmpl in tmpls[:2 if quick else 4]:
      if tmpl.startswith("POST|") and self.cfg.get("post181"):
        _, url, field = tmpl.split("|", 2)
        html_text = self._post(url, {field.split("=", 1)[0]: key})
      else:
        url = tmpl.replace("{key}", quote(key)).replace("{pg}", str(pg))
        html_text = self._get(url)
      if not html_text: continue
      _cur = []
      _cur = extract_cards(html_text, url, 60)
      if _cur and any(key in c.get("vod_name", "") for c in _cur):
        lst = _cur
        break
      if _cur and not _fallback: _fallback = _cur
    if not lst: lst = _fallback
    if lst and key:
      lst = sorted(lst, key=lambda c: 0 if key in c.get("vod_name", "")
            else 1)
    if quick: lst = lst[:20]
    return {"list": self._fix_pics(lst), "page": pg,
        "pagecount": pg + 1 if lst else pg,
        "limit": len(lst), "total": len(lst)}
  def _stream_alive(self, url, referer):
    key = "alive:" + url
    with self._lock:
      hit = self._cache.get(key)
      if hit and _time.time() - hit[0] < 600: return hit[1] == "1"
    alive = True
    try:
      r = _requests.Session().get(
        url, headers={"User-Agent": self._shield_ua
               or self.cfg.get("ua", ""),
               "Referer": referer, "Range": "bytes=0-1023"},
        timeout=3, stream=True)
      r.close()
      if r.status_code in (403, 404, 410): alive = False
    except _requests.RequestException:
      alive = True
    with self._lock: self._cache[key] = (_time.time(), "1" if alive else "0")
    return alive
  def _render_sniff_play(self, play_id):
    return None
  def playerContent(self, flag, id, vipFlags=None):
    play_id = str((id))
    if play_id == "webdiag": return {"parse": 1, "url": self.host + "/", "header": {}}
    if play_id == "login-locked":
      return {"parse": 1, "url": self.host + "/user/login/",
          "header": {"User-Agent":
               self._shield_ua or self.cfg.get("ua", "")}}
    if play_id.startswith(("datalink180|", "supjavlink|")):
      return self._datalink_play180(play_id)
    if play_id.startswith("nextaes|") and \
        (({})).get("kind") == "nextaes":
      _parts = play_id.split("|", 2)
      if len(_parts) == 3:
        _obj = self._nextaes_post(
          "/u/vod/parse/url",
          {"Url": _parts[2], "PlayerCode": _parts[1]})
        _url = str(((_obj or {}).get("Url"))) \
          if isinstance(_obj, dict) else ""
        if _url.startswith("http"):
          return {"parse": 0, "url": _url,
              "header": {
                "User-Agent": self.cfg.get("ua", ""),
                "Referer": self.host + "/"}}
      return {"parse": 1, "url": self.host + "/", "header": {}}
    _mdm172 = (None)
    if _mdm172:
      _detail172 = re.sub(r"([?&])md172=[^&#]*&?", r"\1", play_id)
      _detail172 = _detail172.rstrip("?&")
      _want172 = _mdm172.group(1)
      _html172 = self._get_business172(_detail172, "detail")
      _defs172 = media_definitions172(_html172, _detail172) \
        if _html172 else []
      _pick172 = None
      for _e172 in _defs172:
        if _e172["quality"] == _want172:
          _pick172 = _e172
          break
      if _pick172 is None and _defs172: _pick172 = _defs172[0]
      if _pick172:
        return {"parse": 0, "url": _pick172["url"],
            "header": {"User-Agent": self.cfg.get("ua", ""),
                 "Referer": _detail172}}
      return {"parse": 1, "url": _detail172,
          "header": {"User-Agent": self.cfg.get("ua", ""),
               "Referer": self.host + "/"}}
    pass
    if play_id.startswith("push:"):
      raw = play_id[5:].lstrip("/")
      return {"parse": 0, "url": "push:" + normalize_pan(raw),
          "header": {}}
    if pan_kind(unwrap_jump(play_id)):
      return {"parse": 0,
          "url": "push:" + normalize_pan(play_id),
          "header": {}}
    if _VIDEO_EXT.search(play_id) or _AUDIO_EXT.search(play_id) \
        or re.match(r"(rtmp|rtsp)://", play_id, re.I) \
        or re.search(r"\.m3u(\?|#|$)", play_id, re.I):
      return {"parse": 0, "url": play_id,
          "header": {"User-Agent": self.cfg.get("ua", ""),
               "Referer": self.host + "/"}}
    pass
    html_text = self._get(play_id)
    if html_text:
      sniff = sniff_play(html_text, play_id)
      if sniff["kind"] == "push":
        raw = sniff["url"][7:] if sniff["url"].startswith(
          "push://") else sniff["url"]
        return {"parse": 0, "url": "push:" + normalize_pan(raw),
            "header": {}}
      if sniff["kind"] == "audio":
        return {"parse": 0, "url": sniff["url"],
            "header": {"User-Agent": self.cfg.get("ua", ""),
                 "Referer": play_id}}
      if sniff["kind"] == "direct":
        url = sniff["url"]
        _alive178 = ""
        for alt in ([url] + list(sniff.get("alts") or [])):
          if self._stream_alive(alt, play_id):
            _alive178 = alt
            break
        if _alive178:
          return {"parse": 0, "url": _alive178,
              "header": {"User-Agent": self.cfg.get("ua", ""),
                   "Referer": play_id}}
        _dead178 = set([url] + list(sniff.get("alts") or []))
        _rend178 = self._render_sniff_play(play_id)
        if _rend178 and not (_rend178.get("parse") == 0
                  and _rend178.get("url") in _dead178):
          return _rend178
        return {"parse": 1, "url": play_id,
            "header": {"User-Agent": self.cfg.get("ua", ""),
                 "Referer": play_id}}
      if sniff["kind"] == "parse" and sniff.get("from") == "iframe" \
          and sniff["url"] != play_id:
        cur, seen = sniff["url"], {play_id}
        for _depth in range(2):
          if cur in seen: break
          seen.add(cur)
          ihtml = self._get(cur)
          isniff = sniff_play(ihtml, cur) if ihtml else {"kind": "empty"}
          if isniff.get("kind") == "direct":
            return {"parse": 0, "url": isniff["url"],
                "header": {"User-Agent": self.cfg.get("ua", ""),
                     "Referer": cur}}
          if isniff.get("kind") == "parse" and isniff.get("from") == "iframe" \
              and isniff["url"] != cur:
            cur = isniff["url"]
            continue
          break
        _fb = {"parse": 1, "url": cur,
            "header": {"User-Agent": self.cfg.get("ua", ""),
                 "Referer": play_id}}
        return self._render_sniff_play(play_id) or _fb
      if sniff["kind"] == "packer-script":
        for _su in [sniff["url"]] + list(sniff.get("alts") or []):
          _stext = self._get(_su)
          _ssniff = sniff_play(_stext, _su) if _stext else {"kind": "empty"}
          if _ssniff.get("kind") == "direct":
            return {"parse": 0, "url": _ssniff["url"],
                "header": {"User-Agent": self.cfg.get("ua", ""),
                     "Referer": play_id}}
      if sniff["kind"] == "parse" and sniff["url"] != play_id:
        if sniff.get("from") in ("bilibili-embed",
                    "youtube-embed"):
          return {"parse": 1, "url": sniff["url"],
              "header": {"User-Agent":
                   self.cfg.get("ua", ""),
                   "Referer": play_id}}
        _fb = {"parse": 1, "url": sniff["url"],
            "header": {"User-Agent": self.cfg.get("ua", ""),
                 "Referer": play_id}}
        return self._render_sniff_play(play_id) or _fb
    _fb = {"parse": 1, "url": play_id,
        "header": {"User-Agent": self.cfg.get("ua", ""),
             "Referer": self.host + "/"}}
    return self._render_sniff_play(play_id) or _fb

# v92 渲染桥: 固定回环端口+token烘焙, 不落桥文件
BRIDGE_TOKEN92="0e4928dc66ae4f61b65852b613693573"
def bridge_cfg85():
    return {"port":29876,"token":BRIDGE_TOKEN92}
def bridge_cfg86():
    return bridge_cfg85()
