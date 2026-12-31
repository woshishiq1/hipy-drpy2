# -*- coding: utf-8 -*-
"""
可可影视手动源（https://www.kkys20.com，MacCMS 改路由）
实访结构（2026-12-30）：
- 分类 /channel/{tid}.html（1电影 2连续剧 3动漫 4综艺纪录 6短剧）
- 筛选列表 /show/{tid}-{类型}-{地区}-{语言}-{年份}-{排序}-{页}.html
- 卡片 div.module-item，封面取第二个 data-original（第一个是 logo 占位）
- 详情 /detail/{id}.html，线路 source-item-label，选集 episode-list
  与线路一一对应，集链接 /play/{id}-{线路}-{集id}.html
- 播放页 playSource.src 为明文 m3u8
- 搜索 /search?k={词}&t={令牌}，令牌从首页搜索链接提取
"""
import html as _html
import http.client
import json
import re
import time
import urllib.parse
import urllib.request
from urllib.parse import quote, urljoin

try:
    from base.spider import Spider as _BaseSpider
except Exception:
    _BaseSpider = object

HOST = 'https://www.kkys20.com'
IMG_HOST = 'https://vres.crw279.com'  # 封面图床，JS resourceDomainChecker 选最快域名
NAME = '可可影视'
UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
      'AppleWebKit/537.36 Chrome/138.0 Safari/537.36')
CLASSES = [('1', '电影'), ('2', '连续剧'), ('3', '动漫'),
           ('4', '综艺纪录'), ('6', '短剧')]
GENRES = {
    '1': ['剧情', '喜剧', '动作', '爱情', '恐怖', '惊悚', '犯罪', '科幻',
          '悬疑', '奇幻', '冒险', '战争', '历史', '古装', '家庭', '传记',
          '武侠', '歌舞', '短片', '动画', '儿童', '职场'],
    '2': ['剧情', '爱情', '喜剧', '犯罪', '悬疑', '古装', '动作', '家庭',
          '惊悚', '奇幻', '美剧', '科幻', '历史', '战争', '韩剧', '武侠',
          '言情', '恐怖', '冒险', '都市', '职场'],
    '3': ['动态漫画', '剧情', '动画', '喜剧', '冒险', '动作', '奇幻',
          '科幻', '儿童', '搞笑', '爱情', '家庭', '短片', '热血', '益智',
          '悬疑', '经典', '校园', 'Anime', '运动', '亲子', '青春', '恋爱',
          '武侠', '惊悚'],
    '4': ['纪录', '真人秀', '记录', '脱口秀', '剧情', '历史', '喜剧',
          '传记', '相声', '节目', '歌舞', '冒险', '运动', 'Season',
          '犯罪', '短片', '搞笑', '晚会'],
    '6': ['王爷太子', '霸道总裁', '屌丝逆袭', '赘婿系列', '重生系列',
          '穿越短剧', '美女总裁', '娇妻系列', '龙王系列', '都市言情',
          '逆袭', '甜宠', '虐恋', '穿越', '重生', '剧情', '科幻', '武侠',
          '爱情', '动作', '战争', '冒险', '其它'],
}
AREAS = ['中国大陆', '中国香港', '中国台湾', '美国', '日本', '韩国', '英国',
         '法国', '德国', '印度', '泰国', '丹麦', '瑞典', '巴西', '加拿大',
         '俄罗斯', '意大利', '比利时', '爱尔兰', '西班牙', '澳大利亚',
         '其他']
AREA_NAMES = {'中国大陆': '大陆', '中国香港': '香港', '中国台湾': '台湾'}
LANGS = ['国语', '粤语', '英语', '日语', '韩语', '法语', '其他']
YEARS = [('2027', '2027'), ('2026', '2026'), ('2025', '2025'),
         ('2024', '2024'), ('2023', '2023'), ('2022', '2022'),
         ('2021', '2021'), ('2020', '2020'), ('2010_2019', '10年代'),
         ('2000_2009', '00年代'), ('1990_1999', '90年代'),
         ('1980_1989', '80年代'), ('0_1979', '更早')]


def _pic_url(pic):
    if not pic:
        return ''
    pic = _html.unescape(pic)
    if pic.startswith('http'):
        return pic
    return IMG_HOST + '/' + pic.lstrip('/')


def _clean(text):
    text = re.sub(r'<[^>]+>', '', str(text or ''))
    return re.sub(r'\s+', ' ', _html.unescape(text)).strip()


class Spider(_BaseSpider):
    def getName(self):
        return NAME

    def init(self, extend=''):
        self.host = HOST
        self._channel = ''
        self._cache = {}
        self._token = ''
        try:
            ext = extend
            if isinstance(ext, str) and ext.strip().startswith('{'):
                ext = json.loads(ext)
            if isinstance(ext, dict):
                ext = ext.get('host') or ext.get('url') or ''
            if isinstance(ext, str) and ext.strip().startswith('http'):
                self.host = ext.strip().rstrip('/')
        except Exception:
            pass
        return None

    def _headers(self):
        return {'User-Agent': UA, 'Referer': self.host + '/',
                'Accept-Language': 'zh-CN,zh;q=0.9'}

    @staticmethod
    def _to_text(resp):
        if resp is None:
            return ''
        if isinstance(resp, str):
            return resp
        if isinstance(resp, (bytes, bytearray)):
            return bytes(resp).decode('utf-8', 'ignore')
        if isinstance(resp, dict):
            for key in ('content', 'text', 'body', 'data'):
                if resp.get(key):
                    return Spider._to_text(resp[key])
            return ''
        for attr in ('text', 'content'):
            val = getattr(resp, attr, None)
            if callable(val):
                try:
                    val = val()
                except Exception:
                    val = None
            if val:
                return Spider._to_text(val)
        return str(resp)

    def _get(self, url):
        hit = self._cache.get(url)
        if hit and time.time() - hit[0] < 300:
            return hit[1]
        text = self._fetch(url)
        if text:
            self._cache[url] = (time.time(), text)
        return text

    def _fetch(self, url):
        if self._channel != 'fetch':
            try:
                import requests
                resp = requests.get(url, headers=self._headers(),
                                    timeout=(3, 15))
                resp.encoding = 'utf-8'
                if resp.text:
                    self._channel = 'requests'
                    return resp.text
            except Exception:
                pass
        fetch = getattr(self, 'fetch', None)
        if callable(fetch):
            try:
                try:
                    resp = fetch(url, headers=self._headers(), timeout=15)
                except TypeError:
                    resp = fetch(url, headers=self._headers())
                text = self._to_text(resp)
                if text:
                    self._channel = 'fetch'
                    return text
            except Exception:
                pass
        for _ in range(2):
            try:
                req = urllib.request.Request(url, headers=self._headers())
                try:
                    raw = urllib.request.urlopen(req, timeout=20).read()
                except http.client.IncompleteRead as e:
                    raw = e.partial
                    if b'</html>' not in raw:
                        continue
                return raw.decode('utf-8', 'ignore')
            except Exception:
                continue
        return ''

    def _cards(self, page):
        cards, seen = [], set()
        for block in (page or '').split('class="module-item"')[1:]:
            m = re.search(r'href="/detail/(\d+)\.html"', block)
            if not m or m.group(1) in seen:
                continue
            pics = [p for p in re.findall(r'data-original="([^"]+)"', block)
                    if 'logo_placeholder' not in p]
            titles = [_clean(t) for t in re.findall(
                r'v-item-title"(?:\s+style="display: none")?>([^<]+)<',
                block)]
            titles = [t for t in titles if t and '可可影视' not in t]
            if not titles:
                continue
            seen.add(m.group(1))
            bottom = re.search(r'v-item-bottom">\s*<span>\s*([^<]+?)\s*</span>',
                               block)
            score = re.search(r'豆瓣:([\d.]+)分', block)
            remarks = _clean(bottom.group(1)) if bottom else ''
            if score:
                remarks = ('豆瓣' + score.group(1) +
                           (' ' + remarks if remarks else ''))
            cards.append({
                'vod_id': m.group(1),
                'vod_name': titles[0].replace('$', '').replace('#', ''),
                'vod_pic': _pic_url(pics[0]) if pics else '',
                'vod_remarks': remarks})
        return cards

    def _filters(self):
        filters = {}
        for tid, _ in CLASSES:
            filters[tid] = [
                {'key': 'class', 'name': '类型', 'value':
                 [{'n': '全部', 'v': ''}] +
                 [{'n': g, 'v': g} for g in GENRES[tid]]},
                {'key': 'area', 'name': '地区', 'value':
                 [{'n': '全部', 'v': ''}] +
                 [{'n': AREA_NAMES.get(a, a), 'v': a} for a in AREAS]},
                {'key': 'lang', 'name': '语言', 'value':
                 [{'n': '全部', 'v': ''}] +
                 [{'n': g, 'v': g} for g in LANGS]},
                {'key': 'year', 'name': '年份', 'value':
                 [{'n': '全部', 'v': ''}] +
                 [{'n': n, 'v': v} for v, n in YEARS]},
                {'key': 'sort', 'name': '排序', 'value':
                 [{'n': '最热', 'v': '3'}, {'n': '综合', 'v': '1'},
                  {'n': '最新', 'v': '2'}, {'n': '评分', 'v': '4'}]},
            ]
        return filters

    def homeContent(self, filter=False):
        try:
            cards = self._cards(self._get(self.host + '/'))
            return {'class': [{'type_id': t, 'type_name': n}
                              for t, n in CLASSES],
                    'filters': self._filters(), 'list': cards[:30]}
        except Exception as e:
            print('[可可影视] home fail', e)
            return {'class': [{'type_id': t, 'type_name': n}
                              for t, n in CLASSES], 'list': []}

    def homeVideoContent(self):
        try:
            return {'list': self._cards(self._get(self.host + '/'))[:30]}
        except Exception:
            return {'list': []}

    def categoryContent(self, tid='', pg='1', filter=False, extend=None):
        try:
            pg = max(1, int(pg or 1))
        except Exception:
            pg = 1
        try:
            tid = str(tid or '1')
            if tid not in dict(CLASSES):
                return {'list': [], 'page': pg, 'pagecount': pg,
                        'limit': 18, 'total': 0}
            ext = extend if isinstance(extend, dict) else {}
            cls = str(ext.get('class') or '')
            area = str(ext.get('area') or '')
            lang = str(ext.get('lang') or '')
            year = str(ext.get('year') or '')
            sort = str(ext.get('sort') or '3')
            if cls not in GENRES[tid]:
                cls = ''
            if area not in AREAS:
                area = ''
            if lang not in LANGS:
                lang = ''
            if year not in dict(YEARS):
                year = ''
            if sort not in ('1', '2', '3', '4'):
                sort = '3'
            path = '/show/%s-%s-%s-%s-%s-%s-%d.html' % (
                tid, quote(cls, safe=''), quote(area, safe=''),
                quote(lang, safe=''), year, sort, pg)
            page = self._get(self.host + path)
            cards = self._cards(page)
            # 站方分页只露下一页链接，没有总页数；有下一页就报 pg+1，
            # APP 会继续翻，翻到没有下一页为止
            pc = pg + 1 if ('-%s-%d.html' % (sort, pg + 1)) in page else pg
            return {'list': cards, 'page': pg, 'pagecount': pc,
                    'limit': len(cards) or 18, 'total': pc * 18}
        except Exception as e:
            print('[可可影视] category fail', tid, e)
            return {'list': [], 'page': pg, 'pagecount': pg,
                    'limit': 18, 'total': 0}

    def detailContent(self, ids=None):
        try:
            vid = ''
            if isinstance(ids, (list, tuple)):
                vid = str(ids[0]) if ids else ''
            elif ids is not None:
                vid = str(ids)
            vid = vid.strip()
            if not vid.isdigit():
                return {'list': []}
            page = self._get('%s/detail/%s.html' % (self.host, vid))
            if not page:
                return {'list': []}
            title = re.search(r'<title>(.*?)(?:-高清|_|-可可影视|$)',
                              page, re.S)
            pics = [p for p in re.findall(r'data-original="([^"]+)"', page)
                    if 'logo_placeholder' not in p]
            desc = re.search(r'name="description" content="([^"]*)"', page)
            lines = [_clean(x) for x in re.findall(
                r'source-item-label">([^<]+)<', page)]
            ep_lists = page.split('class="episode-list"')[1:]
            play_from, play_url = [], []
            for idx, block in enumerate(ep_lists):
                eps = []
                for m in re.finditer(
                        r'href="(/play/[^"]+)"[^>]*class="episode-item"'
                        r'[^>]*>\s*<span>([^<]+)</span>', block):
                    name = _clean(m.group(2)).replace('$', '').replace('#', '')
                    eps.append('%s$%s' % (name or '播放', m.group(1)))
                if eps:
                    name = lines[idx] if idx < len(lines) else \
                        '线路%d' % (idx + 1)
                    play_from.append(name.replace('$', '').replace('#', ''))
                    play_url.append('#'.join(eps))
            if not play_url:
                play_from = ['嗅探']
                play_url = ['播放$/detail/%s.html' % vid]
            return {'list': [{
                'vod_id': vid,
                'vod_name': _clean(title.group(1)) if title else '',
                'vod_pic': _pic_url(pics[0]) if pics else '',
                'vod_content': _clean(desc.group(1)) if desc else '',
                'vod_play_from': '$$$'.join(play_from),
                'vod_play_url': '$$$'.join(play_url)}]}
        except Exception as e:
            print('[可可影视] detail fail', e)
            return {'list': []}

    def _search_token(self):
        if self._token:
            return self._token
        page = self._get(self.host + '/')
        m = re.search(r'/search\?k=[^"]*?&(?:amp;)?t=([^"&]+)', page)
        if m:
            self._token = urllib.parse.unquote(_html.unescape(m.group(1)))
        return self._token

    def searchContent(self, key='', quick=False, pg='1'):
        try:
            pg = max(1, int(pg or 1))
        except Exception:
            pg = 1
        try:
            kw = str(key or '').strip()
            if not kw:
                return {'list': [], 'page': pg, 'pagecount': pg,
                        'limit': 18, 'total': 0}
            token = self._search_token()
            url = '%s/search?k=%s&t=%s' % (
                self.host, quote(kw, safe=''), quote(token, safe=''))
            if pg > 1:
                url += '&page=%d' % pg
            page = self._get(url)
            cards, seen = [], set()
            for block in page.split('class="search-result-item"')[1:]:
                m = re.search(r'href="/detail/(\d+)\.html"', block)
                if not m or m.group(1) in seen:
                    continue
                pics = [p for p in re.findall(
                        r'data-original="([^"]+)"', block)
                        if 'logo_placeholder' not in p]
                alt = re.search(r'alt="([^"]*)"', block)
                name = _clean(alt.group(1)) if alt else ''
                if not name:
                    continue
                seen.add(m.group(1))
                cards.append({
                    'vod_id': m.group(1),
                    'vod_name': name.replace('$', '').replace('#', ''),
                    'vod_pic': _pic_url(pics[0]) if pics else '',
                    'vod_remarks': ''})
            total = re.search(r'找到<span[^>]*>\s*(\d+)\s*</span>', page)
            total_n = int(total.group(1)) if total else len(cards)
            pc = max(pg, (total_n + 17) // 18) if total_n else pg
            return {'list': cards, 'page': pg, 'pagecount': pc,
                    'limit': len(cards) or 18, 'total': total_n}
        except Exception as e:
            print('[可可影视] search fail', e)
            return {'list': [], 'page': pg, 'pagecount': pg,
                    'limit': 18, 'total': 0}

    def playerContent(self, flag='', id='', vipFlags=None):
        raw = str(id or '').strip()
        if raw.startswith('http') and ('.m3u8' in raw or '.mp4' in raw):
            return {'parse': 0, 'playUrl': '', 'url': raw,
                    'header': {'User-Agent': UA,
                               'Referer': self.host + '/'}}
        path = raw if raw.startswith('/') else '/' + raw
        stream = self._play_stream(path)
        if not stream:
            # 个别线路 playSource.src 为空（死线），回详情换其他线路同集试
            m = re.match(r'/play/(\d+)-(\d+)-(\d+)\.html', path)
            if m:
                detail = self._get('%s/detail/%s.html' % (
                    self.host, m.group(1)))
                for ep in re.findall(r'href="(/play/%s-[^"]+)"'
                                     % m.group(1), detail):
                    if ep == path:
                        continue
                    stream = self._play_stream(ep)
                    if stream:
                        break
        if stream:
            return {'parse': 0, 'playUrl': '', 'url': stream,
                    'header': {'User-Agent': UA,
                               'Referer': self.host + '/'}}
        return {'parse': 1, 'playUrl': '', 'url': self.host + path,
                'header': {'User-Agent': UA}}

    def _play_stream(self, path):
        page = self._get(self.host + path)
        m = re.search(r'playSource\s*=\s*\{\s*src:\s*"([^"]+)"', page)
        if not m:
            m = re.search(r'(https?://[^"\'\s<>]+\.m3u8[^"\'\s<>]*)', page)
        if m:
            return _html.unescape(m.group(1)).replace('\\/', '/')
        return ''

    def isVideoFormat(self, url):
        u = str(url or '').lower()
        return '.m3u8' in u or '.mp4' in u

    def manualVideoCheck(self):
        return False

    def destroy(self):
        pass

    def action(self, action=None):
        return {}
