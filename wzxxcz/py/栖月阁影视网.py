# coding=utf-8
"""
栖月阁影视网 (www.tzanli.com) TVBox Python 爬虫
====================================================
站点形态: MacCMS conch 模板 (1975) + cdndefend SHA1-PoW 盾 + /mobile/ 路由
分类: 电影 / 电视剧 / 综艺片 / 动漫片 / 短剧大全 / 预告片 / 体育赛事 / 电影解说
       (分类筛选组“分类”可切换各主类下的子分类；福利片成人子类按全站合规铁律剔除)
筛选: 分类(子类) / 类型 / 地区 / 年份 / 语言 / 字母 / 排序(按最新、按最热、按评分)
详情: /mobile/ob/<id>.html，片名/状态/主演/导演/年份/地区/类型/时长/上映/语言/更新/简介
播放: /mobile/play/<vid>-<sid>-<nid>.html 内嵌 player_aaaa
      from=gsm3u8/bfzym3u8/lzm3u8/liangzi/gsyun 五类线路全部实时解析为可播 m3u8；
      gsyun 分享页取 vid 直链，liangzi 分享页取 main 签名直链，其余直链 master 解析到首条子流；
      直链失败时再动态读 playerconfig.js / static/player/<from>.js 的解析站前缀兜底。
数量: 分类/筛选页从页面 .hl-total 的 JS 实时读取精确总数；分页页头读取总页数；
      父类电影实时扣除福利片同条件总数；所有列表实时现抓，网站更新即同步。
简介: INTRO_PREFIX 强制拼在最前，一字不改。
成人: 福利片(fulipian) 子类删除，全量 ID 快照(zlib+base64)精准过滤首页/分类/搜索/详情。
"""
import re
import sys
import json
import time
import base64
import zlib
import hashlib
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

            def fetch(self, url, headers=None, **kw):
                timeout = kw.pop('timeout', 20)
                if self._session is None:
                    self._session = _rq.Session()
                    self._session.verify = False
                r = self._session.get(url, headers=headers, timeout=timeout, **kw)
                r.encoding = 'utf-8'
                return r

            def log(self, *a, **kw):
                try:
                    print("[tzanli]", *a)
                except Exception:
                    pass
    except Exception:
        class _BaseSpider:
            def __init__(self):
                pass

            def log(self, *a, **kw):
                pass


HOST = "https://www.tzanli.com"
NAME = "栖月阁影视网"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
DEFAULT_PIC = HOST + "/template/1975/asset/images/load.gif"

INTRO_PREFIX = "🍊小橙子为您介绍剧情👉请不要相信视频中的广告，以免上当受骗！"

SHOW_LIMIT = 36
SEARCH_LIMIT = 12
ADULT_SLUG = "fulipian"
ADULT_NAME = "福利片"
ADULT_TOTAL_FALLBACK = 5361

# 主分类顺序与站点首页分类区块原序一致（福利片不进入分类墙）
CLASSES = [
    ("dianying", "电影"),
    ("dianshiju", "电视剧"),
    ("zongyipian", "综艺片"),
    ("dongmanpian", "动漫片"),
    ("duanjudaquan", "短剧大全"),
    ("yugaopian", "预告片"),
    ("tiyusaishi", "体育赛事"),
    ("dianyingjieshuo", "电影解说"),
]
_CLASS_NAMES = dict(CLASSES)

# 福利片(成人子类)全量 ID 快照: 5361 个，只按站点子分类归属精确拦截，不猜标题
_ADULT_ID_BLOB = "eNo1ndGVxCAIRVvZEkABTf+NrbzL/AwnGUWjqPhATIu7/C8tVl3IeWSfikfWV1+TOP3kFbtJrnzEPusMlqeTmMf5i+/baz9y61aTOP107s0muVaTXf1U1z/IbfLYQTpf7vBHIrPJOtas946AbMiCKMlV6S9lv/S7OqV9YU2OJeS9vN/3vvYRy1fQvdHM7vnSROL722lXT3XyioSe3JtkdeVv5un/XkM0CZXXpJlFvRZ85HEXOV1QWFf3blXw7l2dYX2v6R45dSGdb0VX4r6G0Ev3ru6y26z9eEG6Er6Wnrbpv5XN077dGdxyiPGyk1h+n8jSy3X0cnXrvjp1dV8LdHuec8qaqFnf7xrSSe7Zn4hSfirofEtJvrVXk+omr1r97VW3O67q676ts7u8uuad0ra5SNfzLEnBeeK3m6jDm2TXJfv73k83efkTLlg3Tzq1i62//fh3ytN93WQ92d35JLtfPuHx9/Rk5OVb9brzPZV1mzWXV6Xafo0Kns6Xqu7uYRH12ilJ0hnWa6cm1Y3V5LH2eu3TZLW4PanZ9p78E9nW/Z6fOqA/RTXbr28feWn+dvf+q/X75t0pn6Dcl8/eJ4nnS/mE5r5+3/bVa0GRbHI9IJ0ynqA9kvs7TVJPr9qQ/ugVL2cTf+35SN1X7BsUEoZXxCfyGcQhC7IhAUlIQcjendNEXJ4sQ17z2GvqJt9+o0qVD0hReTWdr009+9vrjcsmedW6+TU5b/J5ta6dFFRDqPWh1odaH2p9qPWh1odaH2p9qPWBy4HLhcuFy4XLhcuFy4XLhcudprvdR9XSY683PpHqrnoDSE9PFiGHb998u3rzfvTmpwb5XrGv1/xNVt2pLbue1mLT5KqLA3ELNdbSf6/pDk1XIl/QgkpSDqmAKOU1pew5uYmktUeliLi8Js8WlCf0PYByWrdopZonWqlopaKVilZqqXu1blHM2K/pHon+6J5MafkYQgckrBPWCeuEdcI6YZ10QNIBIxM5bd3tee/H6Ogx9tpTH/0GuGtQLobMWrRgMdT0tGnBq0GyswfX2v2ZvUy0DL75wangm1/2Oj7i1r2Sb0brBeVWT2tPjnt+CU2jry4v6XuqXkwfebPXE5s3CTWzl7S/780pncHP7pTvI97L/XkL7T5vUuipqxfhns8+NaTGStbtyvfQPqTsKS9LT9XkrcDexe7qWf99SvWYfvNsT/ePeBcUWrybzFNCCnIgF/KJ9JBp4pAFgcuFy4XLhcuFy4XLhcsHlw8uH1yoYEuyCFw+uHxw+eDywSV5mbxMXhasC9YF64J1wbpgXbAuuBRcCi4HLgcuBy5J9iR7kn0a0ucJZg4zh9mC2YLLoi6bJJskQZKgvCBlkDIoISg2KIhubEVCdSF7kv2No6dduGkU3/pE1H92e9V+a5RS2tbXvgl7QZ5Av67pblz3LWt/PRN096/XG9lP3iter6mv9JWre7qJpq6ypYW2554szWdPZ9Q4um/U/O3vrf2ayFqJ6mVXqthTGbQI79TT/np62kj51cz3BDok85rube3+BrOZz75WlFavyU26H17K6pZfvdZBXKR7rMl5w9A3SXYvtG9U9qLobwH7RLSKunQU/6T2PtJN0KQgAXlN5/drKWjSSa6ap4n+k97TREP062HxdAtVfks7fMpI9UB/E1jXpbW29/JNu7e/fbXQ+pv4Up3TU0JPea9X3rcnpFffXgO2iEovCfRbaM+B8LSGdD88NapLf1VKyCv9deKVBiF98H2kKp+ueqbUpkdaTJv094VavsntCn4tps504Zou+jP7w14Xl/5bqu4jrk7tNefpDy11vs+PbKlUizUOyapWD57CoRZcrcnt15tq8iWVuMniv1ainuijXWwl0dzzSM89TZTBSy+9l6zFEtJy2UleDQtyJN56eop1saZ2W9ubXiHdBOb9ZChDJmVIZEF2k9aXuqe74+x9emtkT2FpLeEpxk3eevKYvXV5m7S17j9jerLdGqBIj4A37fdnvg1cl7B3HohSes/s1kO8VRVTzd4yeCFd7JI+b0si/FT17uk3XlWXvV8/vKF4e/n83t6uID2Kn2q6m3jqPzeN27cUPel57dkp32r2Wv6r1vwf6blcpHjZJHtsinSS7ElOpFmnFMisnvVbkXis37bvQ4c+rbi8xbNF6uuiWupyd812d8cj3orSk53+hrfn4smTKWjPTBSQT6TH++f6lDcf9Ri7tzWWRzSDNdkQKQSthr42qlbFniR1dV8b7Qvpzd3Ty/XSXR2Qq59eUV2lLR3ltUNvW1oF7PJ2qwAiF/KJBP916/aI7bFC5zSZp4IcSM8ar0+VXVrQm3075SuvR2OrSMrwFDVI12zlUWO9WaBbfvVnPmHr7n8Ko77de14S0YDtES6e/Q1vBHUS0yT+CPPZvbyM1rOeiiSVODbzi5aC16usVYtmDYia7ildAUlIQQ7kQloD/NQ5T1p+GSY7rDVIvq2FKNiPhRTyp1h3K70RlCxZa5PBWD4/zQUHnj0ZG02w3rK50JqphFHBluueOyjdZhGGp4mLfR9PU4KkfLPUrbNIcrVMbGbFmRy/gmgZ3DnMNiRoT15Spae48p9BHKIdii0K6mLffN2t+9RJVx+1kqi9DPkuxbb0vLlNW5Mnu4eO01JeQbFHY3O5FNab2tJo0e//KP1931t2rRf9l72748nX4RvYyq49Gjz5akCSbvKnqGp7fKdmudn1kB2Fx5KC0pCzxfZqq83YHt+VvITLwDDBLmvztTGESgQdEGzj51NmP3b59qD0UPMkkEIhNjZNsNheaTK2Vlj1kmbVZiQvQ2b9/pvsaGQ+XHr4PgVro9fxDfMf48GcL3LtIldOEqNYaVZ3UppEf28yGFwk5Z+atUWDSiDehnhLKwGi6bW4ha/JhiwI63QLXy/XPUTf1EMGbVDX7Unu7fNbrvvlkeqnl5n0GPu4pzpoJ1ybZbeltTNIGEzKXqoFDz3dRCN8f4x3ATZvAg464JBEOykt+u+pJ7KDTDTpDE+eQ8rskjrZmyalpPRDeWdeXnbecGEgaOZ7uZMqHdrlsJlM8kkvT6k//TQv2eJLM66BfdRHb33tqSRdk0CnhHXRATVcKKjogOKLpquSCk5jpcRUXdxPZNfkeFa3Uo93DcozrFO9cjascwjlxbA2+qjb7O3bqaAGV+R8XzfkWyzYBzQAppeUICXxzeHzNNmjZ42756UDji3EOxHhx+XNQ5sMLUSPzYji1nwdKPl+KG/TBFO6JpZYI4qbNpvP3MMF1rNajBq6+KIlgT7Tgl3QW54FfTwm8FzzH+WtYdbf4JpDjsDNJk5D9kDvvT1PTkHaVz1ZpILDWlCgAMyumc/6UGhPw5PynBFQk2+4TBI+0yhoRqpRuoZ9ShPoJz7FVOsr7T5zno4E+sLlMkjumacLSYhDFqTXnJDW9RZr+ki71v7PeCI7onj5hotIXWT+Mh5uTfbJR0E05E3+o6suA+EyGi+D5CLQF9m9DPsb/IeU3yBJTBJ4ttA+1csnJcUy22iuO4C3B/D2AAUe0NBk+k3B9Bodmr21oXoiqw74ArH5tS59dOmjSzdeOkf74tYctJRr7/QWvg8M8LvsmXsc3d7EtBoIsFTU8wgzZqk7n3at537Kl8aT9PJzteifo+mwcakuPQVLnryS67xMh9KvT+SWYDLeNwPorUcF4alF/00yaqwtLe8p/DnkE+np8O2S1JtLk85ZmmbO2yV0lZbA8LOEjT4iqVvb9FLg3yM920TbBd7TW377P2sjVoMBXaW6jY48IoWgSqP47UF7LshPPfZ2gS36pc3yI0ZLTHuqearbtUljSCI8rU8YxNJLzSj19tPNLNGQ3pQFCt690juoHr5vxPQgWUIBXHa1XkVViTjMg6VaM5wqUkjwario50gmcS0aT1X59HIhIZoE3t5FWsLTKvprd+/tm9Bxa33Ap0rpB9LjoZZmht6xd+mvjTUBat/xFrN+eovalulttZJfS63bQKtpBFzpwt+nfHYXm0kt81qnnwbRY6Vcs8YjgrETqNOl25QLfO9VTdK6FsYa/mvo4xEDE9dk/DpfnQoIVCisTa6IynuEJE4SJ4mTpLujCSnhuVrJf0/Gfz2YmywIKY3s9oG4HMglu0EWZHhKSczg5Zl8PI2ucZP/Jgn5DphODqGgpKByCBkKLkXKImVNSspDh/ZhFpQX80SGIGXCOmGd2BiGy6ZmGwmhdaVydHby9We+5hhAij6S8HVKmmeTclOCkdL5z3npFDQl+JhL9NK/IeSjq5YppU8SusPvR0rNyU5dGk3Tf8rnRYbjPG0ARY1NzWf5FDJJ+ULtjWJKn5ldk/8jwlFCKR/ZvBTRhr8JevIdpNQgDiHJQfM4pDwXQoZLSmFrUYuXjFRN200mw0L3pvRC3Rqe3eS9P6X0hGdSekgh+KaCTJXaV7UyxMtFhjX/wYUm2DTBpgkAgb5NS2gYdhLERjvhRy6EfEYltP6lB0nukEnpkAVRhkXzaDg1mZcGIQPNOk0AXvAJJGlSAGDki3kiCRC3RkAT/kMK1tYM5r8nsi8qsVrtLaeR13w08rJorIWArYHfaLNFY6EIPm0yIbPZIqUNT32Y34KQ4U7KDVGVXBsV2aRESEKbaQS8HQP1dKTA+VoBbp19QYYZ/yFujoBJ5W9CCTSd/3g6uxD+Q158U3nazDfM5qORM6chHTlzUNsP4cMy8jlt5siZ03TSPJoUCxEmCoaa0S5CY5rAhfb0aU8GrCEvKASPXAjMEDC7s9ShugclFNlpLAypnyGDDaCICNvW3JpyzRCZJ7LTD0Y/GNLaiEtDxZrEn2JFBoRPKtUjwUsk2egOYxwZvSLl5O25JuWihMV/zChGHxl9ZKMv0UeGtBotb7S8OczoAGOg45rxYU36jE419d/TRocZXGh5M7gwCRhDBtDiE66xZvRfEIIL6nC/efnxUkPmkRKR+nq1728yLy8EJP+ikY2CfEmZpEySjHWnKAiLmPbvTSi2yFfkK2pWFFRwibEcwCy7N6f/rvapTWC2Yfb7b7Jr8c6pi/Ny8bTIvsi+qMSiEgsuWLm1L37EeOnDjE9xsjulO1y07L7dhJJgX7mXRr40svYkzRNmNiUsEOQBkh0yL8lO/13NWRdL/SMkEY75dD7KoyGxhF7tKZvAc2p2SEkXa9fa5NMeXaPqHkndxez/cqugNs8I8xDPWhjsNencKNTQg+6G5QcV/IJD39AQvYG8hGbMK2ytCRnosUB6AumJmhLggvSgVty2/70JIjdJEAZZRppQAqKBQn4jKCEoISiBz5RdpglcAi4Bl4BLzIfBJeGScKED8MgCkm0yNQv0EJghkYGHBqP4bkQjEA3MgBed6AZJwqiZwcUmA8zoFdSftw3HFC148aJSXZxUrmwoeXGVuChYF83qETJ8UyUyILtyvmqfDqzV9NEemzd9tOkj9Ky76aP9y0BBhwyI4kYU0eQeIQMS2QrdkyfN3j3bkJJe2XTHpjtQzB6BNVKHmvYIrJG6jdRtpA4z/N2IDbrbIyTZUwKsIzEZ0MgbwujfjH5tk/KirV20tbvpzc1A33TqplP39DudKk2uCaXbZKeCrk3hfN+iU9Hd7qJTF526xr5C3y76dlHrWREWXYw++AjZ6eLF5LHoKtTCi1p4Fz2G++FFSbwoiY9MeWRgBpupZNEPqIUXtfAu+mHRAWvsAcjSQpYWsrSQJRTPu5AlFM+7Yp4oPceqAJc9hOwa9qc0wR9srUdYSRbr5pGwt+UGXFgNeWjIQ0MeGvLQkAfF+tCeh/Y8tOehPQ/CcBCGg+p+EIaDMBwa+dDIRzvaJvA88DzwPDA7MDtUaZTSS/ZL9kv2O59C9ltoM3AZ+Dv5L6luzn+UULAuWBesC9ZF9iJfka8mHzXb/Ld5ogO06W0Cs4BZUAkw8TUVDJgF2ZN8Sb4k34Ln4r/Ff2v+o4IL1guedL92110zsm+yb7Jvsu+xDiQ7YbIbzJAXtiaHrclha3LYmjwCT4eZw8zJjsmAbcsjZNeKcNiTHEfcHHFzxM0RN/Yrh/3KYddzHHFzxI090GEPdNgDHfZAZ43UGTV7U9CTNbSZw67nOHLG5uew+Tmz+UGVfoRKIGCOgLG9OmyvjiMobIUOW6HDVugRWCMozghwRoAzApwR4IwA9kfHkQJHChwpYAd28ME6juzKnNAlkK/YV7VMtAUcLsgnG6rDzvQR8iGtjrQ60soG7gi5bDIWHLIjrY60+vQm8unIJ7uz40ikNmlNyI5gOoLJxu+w8XuE0hFMtoGPwAUBYzd4HFnCmH8MCbERhu7+BdjxXtKpRqeCRx6jb42+Zb09KPn4zDY5kAuZguCCfOI08gg8a17CE2EwhMGYPHCJO4ZMGDLBbvCwGzz2qzVckAm2nYdt5yNwQWiN/jP6j63eMfqPHd8xJh02foeN32Hjd4xuNKSObedh23nYdh62nYdt5zGEz5g/2YQeQwaNecnofmNeYjN5MLkeQwrYWh62loet5WFreQwpYIf5CFyQAkOS2XYCoj9iJGHOmjUO28sxmyQUxJzFBvWwQT1sUB+BC1MXNujDdvWwXT1sV48h7Nq1vuEq22ciKMUOs9jK1vfNS/IxPbGxPThNJjJYbElLBu0mCYHZgdmBmQS6tEFtAsAuga7ximAnXBiD5U0oQr4iX5GvyFdjQKBYjlawXS22q8V2tTB2P0L2Q/YYAxAZggwYu9nYlizLTcgwBoucelJsatVmFS12piXDbROyb/JtMmzK25Q3+YIMQYaYCpJPVuerYdFAPv9hXWXrXN9vq8d/iwouylukXJQ32Q3WRkqjJYyUBk/cZz6832SQaUKG8dORt08yGRfb42J7XHccJ+hUdsklEL3JeI1fyAczsn9k12RVly6WIbUJXOjpS0+zny7208V+uthP16Wn2VYX2+q6iCm762J3XRcxxWxcF2G4CMPNcSSCJ1JwkYKLFFys3BfZvcjuRXZxpqmL7LaFePXuf/wZ4IKE3D1P8MTOdZEXnFQemQrCE3m5yMtFXmQFbgIXpFzW4z5Q4PgewAXv6IsQYR2ou+CJLOEdXReRuojUxRHlIlkXybqI/kX0L6J/N+a8yWdDyG7ks6kL+RA3TNF1Ebf7cwsjH6J/PnxAtIrWYQYDFqnDDIZ/a11OLlw83C4j4DICLiPgIAznjGs32RHog0AfJquDXB/k+txJ+VEeGb7xJSYD/c4ZjpoOP0gyQHIdJPkgyQdJPkjyQYQPInzOVJfs9O0Zh3SE9iCmhznrjKcM0nqQ1oO0HqT15OSjWKT17CFw2eNvAxcE8yCYB8E8CCZOk3UQzINgglLVQTCPtuqR04307aFvz+8lPBHMg2AeBPMgmGwDHyE7EnmQSJ2CaYNf424pDaI1KzLQ7wdRPIjiYeY7SORBIg+iCLZWB4mUV2dbc8cJXBmKDi8ksqTyP4Lz/zdJ4IkonvE2l7Eb6/9LQk8XPV1Ut+jpOpPkQODJKC7EtO5UiezIZzHhynLejm7jYQpP+r3o96LfCzEt5t1CWgtpLcS0kM/SYabMbp7etdIEP0J2OryYiWo+EzGt8Spjbi2EthDaQlrrV0/yIYqFKI4TQCGDtYen4G+hmo90Y7VPPkkQokKIapy2zhwB4djFfK0NoXQkpJAQHA6rbFzi4ImgFIJSCEoxddXvCAjZketk/cs7T2KWTB6JLCWTRyJSySSXSFYiWclcN07SILpVCFghYHMKppD5pOOSiSVZIhOpS6QukbpE6hKpS6QukbpE6hKpSybHRPjGWzIRvmTRT07kSP98O7VJQvcn3Z90f9L97ay3vgStj3GXY9tSydo4zjtJ9yfdn0xByRSUiGIyBWVMsdQMicwYh8qLPwNJ6LERm5weYyZKhCgRomQSSJbIZEJKJqQcX00mpGSJTJbI3PMpcEGuQcgfgQsdl9NxNi9hjUQmEplIZCKRiUQmEplIZPp8GFzGS4/hOzoKPoKc38yaU32BfAbyGchnIJiBYAaCGQhmfOPrRz4kMpHIRCKDNS4QxUAUA1EMRDEQxUAUBwMMRDEQxThTM7Ijg4EMBgIm3wqPTSWwANS4HGHvKOwdFeOhyGqIvaNi2gWpw95R2DsKe0fNdIG9o7B36LyTpJyUiCmGjsLQURg6CkNHYegoDB2FoaMwdBSGjsLCUVg4CgtHYeEoLByFMQMf1tQZo96kTeVZYeVH1ifCeZruQMAwXxTmi8IVpLBiFOaLwgekwsdbqzgtMORClBJXkMLnuTBYFJaK2pNvzg4gKL8+kh9Z2nBBUDBK1EZCQEcK20TNio5torBNFLaJwtmksLa8mlGlO2cc4DLO+ExW2F4Kg0XhUFLYLQbXL+wWhcGisFQUlorCUlGcNSlsL4XtpbC9FLaXwvbCofj8HZzGWaEwbRSmjdoIykZQZoXF2F0bQdkIyo6pPDyRF0wwtZmzcHWpzZyFx0tt5qzNnLWZs/aafJTOZLWZrPCiqb2nuuTDHd6nA+YgCTMYppTClFKYUjh01YR6MoNhSiFmQBO4MIPhdtPufRC4MFHv8TNmot544gmtbw9TXAURKawDhXWgsA4UZoHCLFBrMiCfa84fIZ8bn+BZ6jALFPaAwh5Q2AMKe4CiUYjADInELFCYBQqzQM10MWsjZoHCLFAYjgp7R43uhj2gsAfUHBnCWFMYAgpDQGGeKSwAhQWgsAAUmH+B8hc+QwXYX6OUAvZz2j9/RwEw5BQ4LR6YTeCCLK01TppkR6QA9AtAvwD0S2YI+7SOtTrJf0jB+j3Bmn4Hn6/xLwefL/D5wuJQWBxqtHQsDrVAl2d2A5gvgPkCmC8Q+QKRL6D4AopXfA0RKgEXbAy1OKoikKtd0D+clucwr3iCyBeIfIHIF4h8gcgXVoXCqlBYFQqrQmFVKKwKBVpfoPUFTI9nahPyIZjA9AVMX45gzkjFjlDYEdqJFUI++h3YvIDNxwOsgPcLeP83dYHyF7h+geuXMw9iaihMDQWWXoDoBYhegOgFel6g54UFoLAAFBaAwgJQAzoB/RfQfwH9Fy5chQWgfM6AIyFg/gXmX/hkFJh/gfmXc8b2TOcgBfhSlSMFPkJE9zszmE9PI7t4cpUzg2EIKBy6CtC+AO0L0L4Gi531D9C+DCkAuy98vsqQXVy/ag7iYUcoQ4QnWgPe+7+9BRB+AeEXEH4B4RcQfgHhFxB+2RhgkRcg/ALCL0wUhYmixmUaE0UNPCwTRe8NeUJ6QOsLtL5A6wu0vkDrC7S+QOsLtL5Gm8FuUdgtCrtFYbeo0W1sguwQdEO+Pw15kR3JApEvEPkCkS8czwrbRGGbKGwTZfMNCBi2icI2UdgmCttE4THf0BIBCPgP4QODLzzHCsNDYXgoDA+F4aGwOBQWh8LiUFgcClNDYWPIb85o0u/A9DUosSG0mBoKU0NhYyhsDIWNobAxFDaGwsYwh/vKRmiZfuecG0h+guTnHGKbU9Eg+TrKL8Lpros7PEFMJn6Izuo1mU8hw0cJH/k4tYGNIbEx5BzzwMaQ2BiS6Tc2MQNssu85wkrpnOkFZ08A9vw4T6mTIE1gHWQPsi+qS6wIAPYE1Uxc1BKcPcHZ8xvn/015m/I2XDZcpv82+TjKCPiegO8J6p74tCWoe37TAT6H5sjAmWV8SttlEGbG07xcEA4F0uR4v+Wlse7IEgFcsBUktoLEVpA6WtGESuiQ0J6vBVJPIPUEUs/fSSzkBetA4jzHwZwmVOKSHXnBOpAT9IZ96hxMTbD01GmrJnxRwaxgVjAjngdGgsRIkBgJEiNBYiT4nQ6SkaBPr5ESQQFgTwD2BGBPAPYEYM+LvGA5SCwHieUgsRykznM1gQvBuDAgJAaExICQMiD4oEYJ6p6g7gnqnqDuCdyewO15ETDMCYk5ITEnJOaExJyQmBMSc0LemLNz5EMUAeYTYD4B5vMikeDzCT6f4PMJPp93as0RwTsNOYLJOJqYK1gVEvQ8Qc85LNmEAAuIKfB+Au8n8H4C7+cdKUdogffz/j6FCiK0HEb7Zs46Zwjl0f0A7AnAnpgFErNAYhbIg0BjHcgzzO4EloLLnQ+DC3J9kGsw/wTzTzD/FNjvgftvEsUpAd8T8D2B1BMUPEHB2wEGQnkIykE0gI4T6DiBjhPoOIGOE+g4i28AQU6g4zZfQcjOwCsGHihxghInKHGCEjc+DKE8vg/MuBFvCNkPtmTBtb8ZDMw4wYwTzDgJuZNAxwl0nIDFDZlByMdwAttOsO0EM+5NOgSeDIRiBFRM6Xwf4x0YO4FkEyw2wWITLDYBQhIsNsFiU7BrB9ziP1oe+DSBT5NdZIKUJkhpJm0NLpzgwindrUPg8JLWTVoXJSOF0z4lFHkBU00w1QRTzaSVkmkmmWYyhycZyolNQUomD/DWBG9N8NbMORtP04G3Jngrp8JywNQEb03w1gRvzaQ3k95MJo+cxpogiD7/UQKiAeyawK6ZE7cJ0Qd2TWDXBHbNnDZjOIG3Zk4r7Y0VKgmyQxKmErDKBIT9zYqgrwn6msCubPW6nuRjjgR2TcGuxtc6Y3PtyReIVPyiqG0IAX/ofmDXBFpNoNWMia/IccUpFugx8ftNMFWOeDYh+xyLPZNkSiAlox/4NEEZE1wxwU0TpDRBShNsNAFFE1A0AUUTNDQBIhN/7wQGTWDQBAZNYNAEBiXkThMyICi4YT+JoiB6OujpOV0J8JngmAmAmTHHxCdoCt0BgJnBkhXT7z4FXSJqJIQAUTSP0MI1J5USgC9B9hIQL4ElE0fMBH/JxXnmmT9xqEzAlQRcScCVBFxJwJUEVVGk146xo3NZ4+BBTJImcKFZF83KQa7EESWBdhJ3zgQySSCTBDLJUXHWsKaRgUwSyCRx0kwwnQTTSTCdBNNJfDUTaCeBdhJoJ/HVTHCUBEdJcJQER0m8MxPvzATvyUWPAfsk3pm5CDQqJKMB9iSGqUOIocHUDLSTQDsJtJP4XCYIT05v4nOZ4CEJHpLgIYmPRAKLpE+Ujgmdykj1qQRdDIqTuIgmYE4C5iTnzhIgJAFCEhQnHSECzElcLxMUJ0FxEhQnQXHSCc46uhSgTOJ6mWAzCTaTgDKJ62VyBi6BaBKIJoFoEvwlcWJMYJgEhklgmASGSfCXcfpJ8JcEf+HQeBPyIeVASQmUlIKSOsIoLxFM/CMTpCZBanLCMIHUpM/XIpjgNpyAbQIXBBN8KfHVTGCmFMz0+CNSgCQJSJITrxKgJwF6EqAnHTEF70nwngTvyQnKBN6T4D0J3pPgPQnekx01SgeklB3IJIFMEshkPOrmFMUc3UoAogQgGstI2oQBRfSBhBJn0gQZSpChnC0wx8Fs9MiJcAgWlGBBEyU1wYISLChtAhkzK/7iCTBIBAL51rldH69qNLkkXmwT8iF8oDiJz+WYphIwJwFzEjAnAXMSMCcF5nTAIDIgkcA3+WtPZj7gm/ylZOYDvkngmwS3wSMk8YFMQhx0zeYbWlBiNlQANglgkwA2CWCTADYJYJN4iia4TYLbJLhNgtukDU+Gmk13MNQAZRJQJgFlEhgmbYQWWRr8ZaJF4+MZQCYBFhRgQYnnZgIJJZBQAgklkFACCaW8TzuQo2LlApIEXogBOhIAIYF/ZICABAhIgIAECEiAgMQ3ga83XFjHGO/x/aKTkcHg6RTrEzB7QyjIKcjJMB/tUxfyLQpaE6lJT2AJAZYQeBoGkEIAiwSwSACLBLBIAIsE9qMAFglQlfimlYzyjHoa+Q7MDszOvITZgRnxjEFHAjwk8JYM8JC4xDhb8w1JviRfki/5lCI78eQAQgIgJABCAiAkAEKIQtml0wQEJM75jxjCwBsBvBHAGwG8EcAbAbwRwBsBvBHgGgGuEcAUgVdgAFPMqAo2KgFMEcAUAUwRwBQBTBHAFAFMEXg9BqBMCJTxgSUDnCFYFAOAIUBOAuQkgBQCSCGAFAJIIUAPAvQg7vSmwoiMFT/Y8Acb/mDDH2z4gw1/sOEPdvqBc2AAbwS4RuAHGIeuwh0wcAcMoIEAGgiggcAdMHAHDECLALQgYl0TuCBngBZxOAxqWACwzgU+gnHov0P/4TEYeAzGmZQJM4QPV8HAVTBwFQxcBQMHx8BjMM6eJ5jRxTgOEjavCTzpYvwHA//BwH8wADsC/8H4BbdGMA+CifNjyPnxrdKEIxeitO439WQOOcwheBoGu/LA0zDwNAw8DQNPwwBjCTCWAGMJMJYAY4kzIoWUC3Fpc7P+qx8hRh0Chh9g4AcY+AEGfoBxkDpcE+MgfHgoBh6KgYdi4KEYeCi+WsOFGRP4JthwKBCuyEexBiElooi/4iNEoRSIECieAYASwD4BmBPAMAEME8AwgQdf4MEXgDIBDBO47oXi4vgcRwkc+QJQ5hFKRzQAZQJQJgBlAlAmAGUCUCbAiQKcKIQT9W6efHQx8GngdBc1/9HF+AEq4LkIPOnioouLLuZI4kQoiULKCykH7wl874hy1ATWdCq+d4FTYeBUGPULX0gFbWpN9ulNJ7tPiFDlAycKkKEAewqwp8ATL5L5JX+BX8hAj+F0FwBEAUAUIEN9OwSEDHQcOFGAE4VwoqdH0gE4rAU4UYATTVCtACcKcKIAJwpwosjJTv+BDAXI0KAx4xpMuKiGIMhHj4H+BOhPgP4E6E+A/gToT4D+BOhP4HQXOR2HDALfBA5ygU9bjBYkiOYpEuTDG21CSA8IGzFhXJnEG3hZZ8xdAY4SeGsF3loBqjKRrwJUJUBVAv+zwOMs5toQTqcHcEoAp8SsR8ApAZwSwCkBnBJ4lQXuZAG4EqAqitauKz60kZYjmP8WMICQAHhRrHgRmNHkwDABDIN3ZhPqQkyuEVO8ygI0JkBjHmuYTZP7FFuEyZxomVTCOFeOoyKIRIDNBF5egZdX4OWF4a+JQ8gwETjpFTzVAk+1wFMtOFofuHAFCE/gwhUTqRdQNHDhCly4AvQnOD4feKpxEUoTsrNO47AWOKwFMFPgyRVYxwNPrsCTK/DkCjy5Ak+uwDct8E0LfNMC37TANy04Ux+4qAVn6gNPtdg5YfPIgGThyRV4cgUn7AM3tMANLXBD2601rz7KLdxUKIeHLK+LoCI+R0A2E/wWl/jQ8hYTy2JiWUwsj3wQgyzIZAgRmaYCd7LFzLCY1pZawg9z8kJdXvJmaif3CeTYLx08xIEwHE8SB9dwAAb3iXOpFdbZkjpbUmf76FjHDaO1YbQ2WaT7jird0UGwFdMhNh+rgnHyy9ivGPsVY1NhbCqMrYmxYzB2DIbp1KRt22b9M9RlQ1029GRD7TXUXsMCZ1jgDPuYoeEaxiiTimoct1lzOc4YfA2dz1C+DK1rjt0b6o/J+b+JkrA2mvrh5SbeL6d8DI9yw6PcmHeNtcNYO4y1w1g7jLXDWDuMtcNYOwwbg2FjMFYSYyUxVhJjJTFsDKiFTeCScHGyE+4St2hj6THMEHNowFiBDLXCWIiMhcimw1mIjIXIWIiIy98ELgsutBILkbEQGQ7UBspvoPxG+APDj9qwTRjLkmGbMGwThm3CcBA3TBSW0/LE8cTiYNgmjHXMMAsYZgHDLGCYBYil/ohmU8M6YFgHDEuFYakwvMYNr3HDa9wwXxjmC8Nr3LB3GPYOY6E13LCNZdBYBo1lkLDUSZjoxmvgUnDhOhwsDsbqaxgeDFuIYQsxvM0Nb3PDMmJ4mxsGEsPb3FinjXXaWKcN64exXBtrFVHlc6LKm7xyfZB8Yza1vScYCU92iG/aoyNA2gzHT6ImJtEPk7CHTfCxzgkOuYhleQnaN7cMFYExNRnPUMMQQEzDnJiGBq5v4PrGKmrC9R0o1ydeggHTGzC9AcwbwDzBDL3Qoc1jIrYqA6AoQelzItUTKz6JFZ/EmM+JMU80+iRkfBIyvvEv8t2JwEkSxA1Q1IQ5dhDZvtDryqT8+N+52uVC4EJwSHnYtBJMdhqZKZ3I6n32agLId4N8d+rCVALcR9zzJAp6TqB04zYPkwr+GgC55hD3L3B5r3+Kccb9Y/sSOrwXTCJwBuHIg+DkQajyIHB5EMY8iOgduJYGccEDD4YgdHgQazyINR6EIw9dTCJCYP3iv+K/4r+a/yihKOFQwqGEQwlHd4JouggicwdxuoMY3kEM7yC+dxDfOxT0ex32okFM7SDsdhDqOoh/HcTGDgJmNyF7UJegLsJ79p4Mi5oRlF54ZBDc2oiQYMTdCmJOO+vmm1JpXQK6x6IlBDo9tT43WDMvF/rLupCPlA6By/DcyX0MpHSDkNJJ6RuiDIcOP3T4oZG1qe97I/iP7AItAleCvvcoIMkVLR/FfgwLFKVl3EGSEPJR+aSVtCI04SU162XwSet8u5aeThKcxLq8dEhHe8tLQVpJnIAq7wlZCoQhcp46vvDpuzYWl3L2y1AFgxbsnU3f/Ul3BNXlcg5Mmf2SfHR4THm0bvANaoJgvDfifCFithkrm7HSuwJdVpMcrVddFrVe1LqNl7ogTdkXHSALahD8Mghb2WRDAiJmfoccyIWImTO4nH7vSfwtBwJ6ujfF2hlcstz17JsIpgryPSSkbvGZxvfZnWuzuKCJ2+S4efGbkWNMAlbzpArKdBMEawyCNYbuLH0dEJNhsiMMxre3VaHjzUuyiD/YxEU0XVxNHqFIheri1FOR4fdEyuTlHrIJZsh/i5TOk1OQU5Ck4EqVbqxf2YUZN6JukCAOXUKKJAk5LINkWGRYDpkkeinHsyakNF6GngSmNlE+QXp93VlBDi+VRHBY4/IOISX5hGc11q8kSUPKWajJFiGlFN2+ElZPQRJOvXEDShD3LojyF9x106C7Miwy6HRJw+X6BobalddAk81/PG0ySNiv87Wy2DbpJj8CfRvFTkhBLnOInqSOBLGgguhPTYAe1S4EIwkFI1l9r1Ow7XRIQR7PDqVHyugBlMIgQvrSaiWBl70CXTn1iryZ6Co+2CPSOEMxJt5Tr/36z1jqDkmu/tMo5sR7cNQ9OJ0eHChv0k3Aqe9HasiBKKU2TX1LLU9qVh2ZfUvkJmU79iiknphpSxOc+AtO/AXWiOCQXnAEq6FKMWNC4uBK6ODKenUubnpUvhSWEJiUA9tnCF1+kiCspGGULmjLlSC2zNtNnOhrXd6SFb99MUxEGVxoRZO+9OKTev5Ii8Ym6vO+CqjySG/ZHmnp2YTe3MTc3MTc3MTcbLIhyiBz1yN7SEG68iisizCnffnBEPG8MGvPTUlP8iSeEtp9hWb3hVmqkraWTZQkqZKa560jVGLx36IuCy7yeOlLqhyyIK09LYHMfePNBwyj8py7u6TI901qKl2t2+5dvFQLXuETr2+OWMuk3Nc2dRMcTbhNPhExOzTyETbzyOI/1fNoxmyiJHTAkZX0keJl8CSLypYytI9sRE0ktDK8v6cwiEOUXaPjkcV/1nK9pcg/gZTM9zZGgxKe8uPsa8B56gF7Qt4GWwhPS/IRs4J1wVpIfpPFOArydRefpF3aP/K91EUTRz6CmgsOT10XHEb7xgiV1xv+l6FhXv13AHZnbIp173Y1PW1eqvLaoDaG9PGfPkXnaJuohE1Dblp+8w2bb9DhTN0t0aSP7In1zHzKoFjcPdcpZeshegqmPL3sCqp1579pZGVvRaIHen/01WFQTXLJJFc8BU/zMghX06wJTLRnwiXS+Vb0oNWhlXVD5OWlMKtNAJdNKJStkC2dUoJSbQLVE/8FKdU8BN3YxPrYTLGbKbanIK7h1EjV3KoLNHuVcYZMtenmPTXSLaKUQnE2p/Y3x9k3R8E3x9I35651NYU0XDLQcRxI3hxa3Ryy3Byy3Byd7Cs6U09UQn5rfdODUrbjWXvXtk60OY/XU1YxM+hJ5srXHgIUtzZbhpNKo1oXhE6BRuWwZhznM87xGSEtN8dKjHg6TkhEJ3zh5pBJH2Htz8Qnf+OT35VXdmZMbr3roA1bT7pjLLQFfus05+O0E96EXO3FW9lrXqr/UrEwdCoQovKE5W0ccDd+xhs/40V87yYOkeuldNqNG+hmAWsAmgybJJudm4ZvckcVga+b8NKH6Eomnf5tItaLBmFmx02yrwRVreUA2A6HXImtdQy/ro2T2HspnqHrcFy3C8sW2axDZ4gdo0Tf39A8Q16Bj9ThcjgnA/mIkyEw3DER9hL0kSQgWDuTQDo5TxPRjXhkQuTxGFwE+X/fqqlr69sXtxDsLaDc8UR4raWFbzEvLealpY3DIxoILgF7RDVzFmg+rM9dC1jSDNZPyaXwXazLYrS5wbQNawWZpwv5lESagAvokaCxOU8I+agENXOZGprARcLnOjTehDsh1ZsuIKvJgug/nQ3su/4uF2HOfZhzpaRDeDl3V5aade7g0oBtMlFkHLIg2GGLJDVJjJt9hpDEuUCMEPySs8UtGYsrN3oDN3eMkWQ6NXg5UY4mhKauq/8k3i0MhPUvAs/XRAHiZfI0Qem5iG9RpTVHJ78L+SDK59RMC1+TIEjLjNsZzBfyMTb5D0zOZrxvvPv4FJtxq6YjKH0P3+Q2XIgKItx6k4//5sJch3T2IyeVhcP2CqFpb2VWzUImnyZcW642CzwNt7TKxd1Pawu+WVyA2vYmEXp6a8PfF0B3kiWN7ImXcEVgpjcxy1pGKFonFG1PxgvCf9yFhnszwWed4LNO8NlGJ7l9aS67hKc0eCcoqBPO04nV6YSfdJZrJ9Sg17jgTex9gWpOdHgnkJwTtc1/UduKG4+0l3HiGvlE8yGEkRMFyIn748T96bD+PHG5kTYxTqwdJ+CPE/DHCfjjCvjTBC+axIgss4cTWsaJ6uJcI+cEoWnHLL3c1GVTXdlhnXXaCS7hBJdwQio48QucWArOGX7nDL+XcynZ3EO1uBuQVZRD/44G6Bzedw7aOwftueF6c8O1knBJkZaQ0v7WOQ3vnIb3+l0rRSP7hAPh5kXnU5zmcarrdJXTt85NQj6R6rl+1b65kXJDeMmnGJ9ifAp3dyUXYebHvUICoB/hAAP3c6WQGv/dZvURZkOOdc6BQefAoHMCz7l6z0eR4Libc9zNubHY59RbalPRJPCtmMtfSUIFD7fQETCNo2lNMLJSAtfgcp7LOUbmWVRQbkWOHtKEl3xKzd1dFJsUlDZXGXJbgnQpjrg0EeugupvLsDZXbmwiYnIEOTV7930TvORrN/4MYyPa1GXPzRQ2TwCfhyBlY6xhMXUucEDOcM13XPMdP3jHAd7xkXccvR1Hb8e123OQPRudQR8W3zeHEBeElxyq5maREJbncdE8hIo91UFdhUek4xHpuEL2f5DDf8UT2ozgFMeTy/GzcvylHH8px1/KcanyuZURNybHcclxXHJ8lDzmfvRNsXROSMlw/Era4wWg/KCYTQY+hfAxsakEakzQK7HgMgrd+ibluCeMkoiCLMEMeiyYr4OWD0PLMwoiGm/I0tS60MV3ObnbeFzsuZlXfbtREjca4Eay8LRoov+o2eZunc3FTpu66LJ13UC7IanrQtUESwiIc1tekyKIHlf2SQoWMr+YXxbr0ZIZohUrgyxIQBJS3BTokAUB31VKF77bBzQ6pcvzqPdOG5IQ/cdK6axxLpW/7XGQja1Ha5yxqplMN44/Qx+DGCI7HusRDgKO2dgxG7uxFBizsK6M1n3QwdnOIboUVwtfx7A5MvW57H/Suh4hnyB14xq5Nl4eiCya8pcysCfjShHjShHj+ggDpzXueDBwor4Z27lDu18eLfN25NFqR7ByWwc+fDJ40g7zaBthXIxgXIxg3IFgxOU3osobwcKNSKHGUmcsdTZ7WAJ5GKEDjMgDRgQBIwSAsUU07AjGcUXjuKJxGskAIo1DGMaJDuOsguH72gb+gCSk8O/pgvDANEbc0yJlJOfGOOPSZsORr0ln2DrL3T41epL+0lcmKp/UgyYOWWzOZ49uMsiogki5Id69m59NfbLVWyJ66YLpjTvsmyzIFqDh4BqSJePWc5wxXgPouknsxYY53biW3WRVF6QQkIQcTvEGJvqx1BNC+huC1esrjF/FNcYbEpCEHEx2GxIQ/Wc/k11AMHYL7Fd8KZm+C3IAoIdcTDAyyCzBIppGdY+Yi+hpC6xqI92GjMnOuYN5Q3Qjc+kuc+cEs4e+yHsPK+IQoU2fWsna4UmowUBXB9Kw3QdK/LW7v4hDFmRDAgCsrQOfKn9lDlp9TZOLHICzBg0bP3PIhgyoBsT2FUjbBX47mCEWZIA68Pl1RRoNvYoLp5cAfHHB+bB3dEM2kRGk0XNBgYMIXqGF3UdX/igiDoQYGFYOpFMumSgagVwQQHS5A3q7TTX4LmuLNeD9ervnpdf3rZcLNw1IQgpyRT4DYS3IByQ7NsWEKGVrM43hdlcdHVxpsgTsHsHDcssUGegYogyNR0MW2OiBNOv32ecf0hpRlw=="

# 站点筛选面板逐分类实读快照（运行时页面计数/列表仍全部现抓；福利片已剔除）
_STATIC_FILTERS = json.loads(r'''{"dianying":[{"key":"sub","name":"分类","value":[{"n":"全部","v":""},{"n":"动作片","v":"dongzuopian"},{"n":"喜剧片","v":"xijupian"},{"n":"爱情片","v":"aiqingpian"},{"n":"科幻片","v":"kehuanpian"},{"n":"恐怖片","v":"kongbupian"},{"n":"剧情片","v":"juqingpian"},{"n":"战争片","v":"zhanzhengpian"},{"n":"动画片","v":"donghuapian"},{"n":"纪录片","v":"jilupian"}]},{"key":"class","name":"类型","value":[{"n":"全部","v":""},{"n":"喜剧","v":"喜剧"},{"n":"爱情","v":"爱情"},{"n":"恐怖","v":"恐怖"},{"n":"动作","v":"动作"},{"n":"科幻","v":"科幻"},{"n":"剧情","v":"剧情"},{"n":"战争","v":"战争"},{"n":"警匪","v":"警匪"},{"n":"犯罪","v":"犯罪"},{"n":"动画","v":"动画"},{"n":"奇幻","v":"奇幻"},{"n":"武侠","v":"武侠"},{"n":"冒险","v":"冒险"},{"n":"枪战","v":"枪战"},{"n":"恐怖","v":"恐怖"},{"n":"悬疑","v":"悬疑"},{"n":"惊悚","v":"惊悚"},{"n":"经典","v":"经典"},{"n":"青春","v":"青春"},{"n":"文艺","v":"文艺"},{"n":"微电影","v":"微电影"},{"n":"古装","v":"古装"},{"n":"历史","v":"历史"},{"n":"运动","v":"运动"},{"n":"农村","v":"农村"},{"n":"儿童","v":"儿童"},{"n":"网络电影","v":"网络电影"}]},{"key":"area","name":"地区","value":[{"n":"全部","v":""},{"n":"大陆","v":"大陆"},{"n":"香港","v":"香港"},{"n":"台湾","v":"台湾"},{"n":"美国","v":"美国"},{"n":"法国","v":"法国"},{"n":"英国","v":"英国"},{"n":"日本","v":"日本"},{"n":"韩国","v":"韩国"},{"n":"德国","v":"德国"},{"n":"泰国","v":"泰国"},{"n":"印度","v":"印度"},{"n":"意大利","v":"意大利"},{"n":"西班牙","v":"西班牙"},{"n":"加拿大","v":"加拿大"},{"n":"其他","v":"其他"}]},{"key":"year","name":"年份","value":[{"n":"全部","v":""},{"n":"2027","v":"2027"},{"n":"2026","v":"2026"},{"n":"2025","v":"2025"},{"n":"2024","v":"2024"},{"n":"2023","v":"2023"},{"n":"2022","v":"2022"},{"n":"2021","v":"2021"},{"n":"2020","v":"2020"},{"n":"2019","v":"2019"},{"n":"2018","v":"2018"},{"n":"2017","v":"2017"},{"n":"2016","v":"2016"},{"n":"2015","v":"2015"},{"n":"2014","v":"2014"},{"n":"2013","v":"2013"},{"n":"2012","v":"2012"},{"n":"2011","v":"2011"},{"n":"2010","v":"2010"},{"n":"2009","v":"2009"},{"n":"2008","v":"2008"},{"n":"2007","v":"2007"},{"n":"2006","v":"2006"},{"n":"2005","v":"2005"},{"n":"2004","v":"2004"},{"n":"2003","v":"2003"},{"n":"2002","v":"2002"},{"n":"2001","v":"2001"},{"n":"2000","v":"2000"}]},{"key":"lang","name":"语言","value":[{"n":"全部","v":""},{"n":"国语","v":"国语"},{"n":"英语","v":"英语"},{"n":"粤语","v":"粤语"},{"n":"闽南语","v":"闽南语"},{"n":"韩语","v":"韩语"},{"n":"日语","v":"日语"},{"n":"法语","v":"法语"},{"n":"德语","v":"德语"},{"n":"其它","v":"其它"}]},{"key":"letter","name":"字母","value":[{"n":"全部","v":""},{"n":"A","v":"A"},{"n":"B","v":"B"},{"n":"C","v":"C"},{"n":"D","v":"D"},{"n":"E","v":"E"},{"n":"F","v":"F"},{"n":"G","v":"G"},{"n":"H","v":"H"},{"n":"I","v":"I"},{"n":"J","v":"J"},{"n":"K","v":"K"},{"n":"L","v":"L"},{"n":"M","v":"M"},{"n":"N","v":"N"},{"n":"O","v":"O"},{"n":"P","v":"P"},{"n":"Q","v":"Q"},{"n":"R","v":"R"},{"n":"S","v":"S"},{"n":"T","v":"T"},{"n":"U","v":"U"},{"n":"V","v":"V"},{"n":"W","v":"W"},{"n":"X","v":"X"},{"n":"Y","v":"Y"},{"n":"Z","v":"Z"},{"n":"0-9","v":"0-9"}]},{"key":"by","name":"排序","value":[{"n":"按最新","v":"time"},{"n":"按最热","v":"hits"},{"n":"按评分","v":"score"}]}],"dianshiju":[{"key":"sub","name":"分类","value":[{"n":"全部","v":""},{"n":"国产剧","v":"guochanju"},{"n":"香港剧","v":"xianggangju"},{"n":"台湾剧","v":"taiwanju"},{"n":"欧美剧","v":"oumeiju"},{"n":"日本剧","v":"ribenju"},{"n":"韩国剧","v":"hanguoju"},{"n":"泰国剧","v":"taiguoju"},{"n":"海外剧","v":"haiwaiju"}]},{"key":"class","name":"类型","value":[{"n":"全部","v":""},{"n":"古装","v":"古装"},{"n":"战争","v":"战争"},{"n":"青春偶像","v":"青春偶像"},{"n":"喜剧","v":"喜剧"},{"n":"家庭","v":"家庭"},{"n":"犯罪","v":"犯罪"},{"n":"动作","v":"动作"},{"n":"奇幻","v":"奇幻"},{"n":"剧情","v":"剧情"},{"n":"历史","v":"历史"},{"n":"经典","v":"经典"},{"n":"乡村","v":"乡村"},{"n":"情景","v":"情景"},{"n":"商战","v":"商战"},{"n":"网剧","v":"网剧"},{"n":"其他","v":"其他"}]},{"key":"area","name":"地区","value":[{"n":"全部","v":""},{"n":"内地","v":"内地"},{"n":"韩国","v":"韩国"},{"n":"香港","v":"香港"},{"n":"台湾","v":"台湾"},{"n":"日本","v":"日本"},{"n":"美国","v":"美国"},{"n":"泰国","v":"泰国"},{"n":"英国","v":"英国"},{"n":"新加坡","v":"新加坡"},{"n":"其他","v":"其他"}]},{"key":"year","name":"年份","value":[{"n":"全部","v":""},{"n":"2027","v":"2027"},{"n":"2026","v":"2026"},{"n":"2025","v":"2025"},{"n":"2024","v":"2024"},{"n":"2023","v":"2023"},{"n":"2022","v":"2022"},{"n":"2021","v":"2021"},{"n":"2020","v":"2020"},{"n":"2019","v":"2019"},{"n":"2018","v":"2018"},{"n":"2017","v":"2017"},{"n":"2016","v":"2016"},{"n":"2015","v":"2015"},{"n":"2014","v":"2014"},{"n":"2013","v":"2013"},{"n":"2012","v":"2012"},{"n":"2011","v":"2011"},{"n":"2010","v":"2010"},{"n":"2009","v":"2009"},{"n":"2008","v":"2008"},{"n":"2007","v":"2007"},{"n":"2006","v":"2006"},{"n":"2005","v":"2005"},{"n":"2004","v":"2004"},{"n":"2003","v":"2003"},{"n":"2002","v":"2002"},{"n":"2001","v":"2001"},{"n":"2000","v":"2000"}]},{"key":"lang","name":"语言","value":[{"n":"全部","v":""},{"n":"国语","v":"国语"},{"n":"英语","v":"英语"},{"n":"粤语","v":"粤语"},{"n":"闽南语","v":"闽南语"},{"n":"韩语","v":"韩语"},{"n":"日语","v":"日语"},{"n":"其它","v":"其它"}]},{"key":"letter","name":"字母","value":[{"n":"全部","v":""},{"n":"A","v":"A"},{"n":"B","v":"B"},{"n":"C","v":"C"},{"n":"D","v":"D"},{"n":"E","v":"E"},{"n":"F","v":"F"},{"n":"G","v":"G"},{"n":"H","v":"H"},{"n":"I","v":"I"},{"n":"J","v":"J"},{"n":"K","v":"K"},{"n":"L","v":"L"},{"n":"M","v":"M"},{"n":"N","v":"N"},{"n":"O","v":"O"},{"n":"P","v":"P"},{"n":"Q","v":"Q"},{"n":"R","v":"R"},{"n":"S","v":"S"},{"n":"T","v":"T"},{"n":"U","v":"U"},{"n":"V","v":"V"},{"n":"W","v":"W"},{"n":"X","v":"X"},{"n":"Y","v":"Y"},{"n":"Z","v":"Z"},{"n":"0-9","v":"0-9"}]},{"key":"by","name":"排序","value":[{"n":"按最新","v":"time"},{"n":"按最热","v":"hits"},{"n":"按评分","v":"score"}]}],"zongyipian":[{"key":"sub","name":"分类","value":[{"n":"全部","v":""},{"n":"大陆综艺","v":"daluzongyi"},{"n":"欧美综艺","v":"oumeizongyi"},{"n":"港台综艺","v":"gangtaizongyi"},{"n":"日韩综艺","v":"rihanzongyi"}]},{"key":"class","name":"类型","value":[{"n":"全部","v":""},{"n":"选秀","v":"选秀"},{"n":"情感","v":"情感"},{"n":"访谈","v":"访谈"},{"n":"播报","v":"播报"},{"n":"旅游","v":"旅游"},{"n":"音乐","v":"音乐"},{"n":"美食","v":"美食"},{"n":"纪实","v":"纪实"},{"n":"曲艺","v":"曲艺"},{"n":"生活","v":"生活"},{"n":"游戏互动","v":"游戏互动"},{"n":"财经","v":"财经"},{"n":"求职","v":"求职"}]},{"key":"area","name":"地区","value":[{"n":"全部","v":""},{"n":"内地","v":"内地"},{"n":"港台","v":"港台"},{"n":"日韩","v":"日韩"},{"n":"欧美","v":"欧美"}]},{"key":"year","name":"年份","value":[{"n":"全部","v":""},{"n":"2027","v":"2027"},{"n":"2026","v":"2026"},{"n":"2025","v":"2025"},{"n":"2024","v":"2024"},{"n":"2023","v":"2023"},{"n":"2022","v":"2022"},{"n":"2021","v":"2021"},{"n":"2020","v":"2020"},{"n":"2019","v":"2019"},{"n":"2018","v":"2018"},{"n":"2017","v":"2017"},{"n":"2016","v":"2016"},{"n":"2015","v":"2015"},{"n":"2014","v":"2014"},{"n":"2013","v":"2013"},{"n":"2012","v":"2012"},{"n":"2011","v":"2011"},{"n":"2010","v":"2010"},{"n":"2009","v":"2009"},{"n":"2008","v":"2008"},{"n":"2007","v":"2007"},{"n":"2006","v":"2006"},{"n":"2005","v":"2005"},{"n":"2004","v":"2004"},{"n":"2003","v":"2003"},{"n":"2002","v":"2002"},{"n":"2001","v":"2001"},{"n":"2000","v":"2000"}]},{"key":"lang","name":"语言","value":[{"n":"全部","v":""},{"n":"国语","v":"国语"},{"n":"英语","v":"英语"},{"n":"粤语","v":"粤语"},{"n":"闽南语","v":"闽南语"},{"n":"韩语","v":"韩语"},{"n":"日语","v":"日语"},{"n":"其它","v":"其它"}]},{"key":"letter","name":"字母","value":[{"n":"全部","v":""},{"n":"A","v":"A"},{"n":"B","v":"B"},{"n":"C","v":"C"},{"n":"D","v":"D"},{"n":"E","v":"E"},{"n":"F","v":"F"},{"n":"G","v":"G"},{"n":"H","v":"H"},{"n":"I","v":"I"},{"n":"J","v":"J"},{"n":"K","v":"K"},{"n":"L","v":"L"},{"n":"M","v":"M"},{"n":"N","v":"N"},{"n":"O","v":"O"},{"n":"P","v":"P"},{"n":"Q","v":"Q"},{"n":"R","v":"R"},{"n":"S","v":"S"},{"n":"T","v":"T"},{"n":"U","v":"U"},{"n":"V","v":"V"},{"n":"W","v":"W"},{"n":"X","v":"X"},{"n":"Y","v":"Y"},{"n":"Z","v":"Z"},{"n":"0-9","v":"0-9"}]},{"key":"by","name":"排序","value":[{"n":"按最新","v":"time"},{"n":"按最热","v":"hits"},{"n":"按评分","v":"score"}]}],"dongmanpian":[{"key":"sub","name":"分类","value":[{"n":"全部","v":""},{"n":"国产动漫","v":"guochandongman"},{"n":"日韩动漫","v":"rihandongman"},{"n":"欧美动漫","v":"oumeidongman"},{"n":"港台动漫","v":"gangtaidongman"},{"n":"海外动漫","v":"haiwaidongman"}]},{"key":"class","name":"类型","value":[{"n":"全部","v":""},{"n":"情感","v":"情感"},{"n":"科幻","v":"科幻"},{"n":"热血","v":"热血"},{"n":"推理","v":"推理"},{"n":"搞笑","v":"搞笑"},{"n":"冒险","v":"冒险"},{"n":"萝莉","v":"萝莉"},{"n":"校园","v":"校园"},{"n":"动作","v":"动作"},{"n":"机战","v":"机战"},{"n":"运动","v":"运动"},{"n":"战争","v":"战争"},{"n":"少年","v":"少年"},{"n":"少女","v":"少女"},{"n":"社会","v":"社会"},{"n":"原创","v":"原创"},{"n":"亲子","v":"亲子"},{"n":"益智","v":"益智"},{"n":"励志","v":"励志"},{"n":"其他","v":"其他"}]},{"key":"area","name":"地区","value":[{"n":"全部","v":""},{"n":"国产","v":"国产"},{"n":"日本","v":"日本"},{"n":"欧美","v":"欧美"},{"n":"其他","v":"其他"}]},{"key":"year","name":"年份","value":[{"n":"全部","v":""},{"n":"2027","v":"2027"},{"n":"2026","v":"2026"},{"n":"2025","v":"2025"},{"n":"2024","v":"2024"},{"n":"2023","v":"2023"},{"n":"2022","v":"2022"},{"n":"2021","v":"2021"},{"n":"2020","v":"2020"},{"n":"2019","v":"2019"},{"n":"2018","v":"2018"},{"n":"2017","v":"2017"},{"n":"2016","v":"2016"},{"n":"2015","v":"2015"},{"n":"2014","v":"2014"},{"n":"2013","v":"2013"},{"n":"2012","v":"2012"},{"n":"2011","v":"2011"},{"n":"2010","v":"2010"},{"n":"2009","v":"2009"},{"n":"2008","v":"2008"},{"n":"2007","v":"2007"},{"n":"2006","v":"2006"},{"n":"2005","v":"2005"},{"n":"2004","v":"2004"},{"n":"2003","v":"2003"},{"n":"2002","v":"2002"},{"n":"2001","v":"2001"},{"n":"2000","v":"2000"}]},{"key":"lang","name":"语言","value":[{"n":"全部","v":""},{"n":"国语","v":"国语"},{"n":"英语","v":"英语"},{"n":"粤语","v":"粤语"},{"n":"闽南语","v":"闽南语"},{"n":"韩语","v":"韩语"},{"n":"日语","v":"日语"},{"n":"其它","v":"其它"}]},{"key":"letter","name":"字母","value":[{"n":"全部","v":""},{"n":"A","v":"A"},{"n":"B","v":"B"},{"n":"C","v":"C"},{"n":"D","v":"D"},{"n":"E","v":"E"},{"n":"F","v":"F"},{"n":"G","v":"G"},{"n":"H","v":"H"},{"n":"I","v":"I"},{"n":"J","v":"J"},{"n":"K","v":"K"},{"n":"L","v":"L"},{"n":"M","v":"M"},{"n":"N","v":"N"},{"n":"O","v":"O"},{"n":"P","v":"P"},{"n":"Q","v":"Q"},{"n":"R","v":"R"},{"n":"S","v":"S"},{"n":"T","v":"T"},{"n":"U","v":"U"},{"n":"V","v":"V"},{"n":"W","v":"W"},{"n":"X","v":"X"},{"n":"Y","v":"Y"},{"n":"Z","v":"Z"},{"n":"0-9","v":"0-9"}]},{"key":"by","name":"排序","value":[{"n":"按最新","v":"time"},{"n":"按最热","v":"hits"},{"n":"按评分","v":"score"}]}],"duanjudaquan":[{"key":"sub","name":"分类","value":[{"n":"全部","v":""},{"n":"重生民国","v":"chongshengminguo"},{"n":"穿越年代","v":"chuanyueniandai"},{"n":"现代言情","v":"xiandaiyanqing"},{"n":"反转爽文","v":"fanzhuanshuangwen"},{"n":"女恋总裁","v":"nvlianzongcai"},{"n":"闪婚离婚","v":"shanhunlihun"},{"n":"都市脑洞","v":"dushinaodong"},{"n":"古装仙侠","v":"guzhuangxianxia"}]},{"key":"class","name":"类型","value":[{"n":"全部","v":""},{"n":"穿越","v":"穿越"},{"n":"重生","v":"重生"},{"n":"现代","v":"现代"},{"n":"都市","v":"都市"},{"n":"古装","v":"古装"},{"n":"仙侠","v":"仙侠"},{"n":"剧情","v":"剧情"},{"n":"喜剧","v":"喜剧"},{"n":"纪录","v":"纪录"},{"n":"动画","v":"动画"},{"n":"微电影","v":"微电影"},{"n":"‌综艺衍生","v":"‌综艺衍生"}]},{"key":"area","name":"地区","value":[{"n":"全部","v":""},{"n":"内地","v":"内地"},{"n":"港台","v":"港台"},{"n":"日韩","v":"日韩"},{"n":"欧美","v":"欧美"}]},{"key":"year","name":"年份","value":[{"n":"全部","v":""},{"n":"2027","v":"2027"},{"n":"2026","v":"2026"},{"n":"2025","v":"2025"},{"n":"2024","v":"2024"},{"n":"2023","v":"2023"},{"n":"2022","v":"2022"},{"n":"2021","v":"2021"},{"n":"2020","v":"2020"},{"n":"2019","v":"2019"},{"n":"2018","v":"2018"},{"n":"2017","v":"2017"},{"n":"2016","v":"2016"},{"n":"2015","v":"2015"},{"n":"2014","v":"2014"},{"n":"2013","v":"2013"},{"n":"2012","v":"2012"},{"n":"2011","v":"2011"},{"n":"2010","v":"2010"},{"n":"2009","v":"2009"},{"n":"2008","v":"2008"},{"n":"2007","v":"2007"},{"n":"2006","v":"2006"},{"n":"2005","v":"2005"},{"n":"2004","v":"2004"},{"n":"2003","v":"2003"},{"n":"2002","v":"2002"},{"n":"2001","v":"2001"},{"n":"2000","v":"2000"}]},{"key":"lang","name":"语言","value":[{"n":"全部","v":""},{"n":"国语","v":"国语"},{"n":"英语","v":"英语"},{"n":"粤语","v":"粤语"},{"n":"闽南语","v":"闽南语"},{"n":"韩语","v":"韩语"},{"n":"日语","v":"日语"},{"n":"其它","v":"其它"}]},{"key":"letter","name":"字母","value":[{"n":"全部","v":""},{"n":"A","v":"A"},{"n":"B","v":"B"},{"n":"C","v":"C"},{"n":"D","v":"D"},{"n":"E","v":"E"},{"n":"F","v":"F"},{"n":"G","v":"G"},{"n":"H","v":"H"},{"n":"I","v":"I"},{"n":"J","v":"J"},{"n":"K","v":"K"},{"n":"L","v":"L"},{"n":"M","v":"M"},{"n":"N","v":"N"},{"n":"O","v":"O"},{"n":"P","v":"P"},{"n":"Q","v":"Q"},{"n":"R","v":"R"},{"n":"S","v":"S"},{"n":"T","v":"T"},{"n":"U","v":"U"},{"n":"V","v":"V"},{"n":"W","v":"W"},{"n":"X","v":"X"},{"n":"Y","v":"Y"},{"n":"Z","v":"Z"},{"n":"0-9","v":"0-9"}]},{"key":"by","name":"排序","value":[{"n":"按最新","v":"time"},{"n":"按最热","v":"hits"},{"n":"按评分","v":"score"}]}],"yugaopian":[{"key":"sub","name":"分类","value":[{"n":"全部","v":""}]},{"key":"class","name":"类型","value":[{"n":"全部","v":""},{"n":"情感","v":"情感"},{"n":"科幻","v":"科幻"},{"n":"热血","v":"热血"},{"n":"推理","v":"推理"},{"n":"搞笑","v":"搞笑"},{"n":"冒险","v":"冒险"},{"n":"萝莉","v":"萝莉"},{"n":"校园","v":"校园"},{"n":"动作","v":"动作"},{"n":"机战","v":"机战"},{"n":"运动","v":"运动"},{"n":"战争","v":"战争"},{"n":"少年","v":"少年"},{"n":"少女","v":"少女"},{"n":"社会","v":"社会"},{"n":"原创","v":"原创"},{"n":"亲子","v":"亲子"},{"n":"益智","v":"益智"},{"n":"励志","v":"励志"},{"n":"其他","v":"其他"}]},{"key":"area","name":"地区","value":[{"n":"全部","v":""},{"n":"国产","v":"国产"},{"n":"日本","v":"日本"},{"n":"欧美","v":"欧美"},{"n":"其他","v":"其他"}]},{"key":"year","name":"年份","value":[{"n":"全部","v":""},{"n":"2027","v":"2027"},{"n":"2026","v":"2026"},{"n":"2025","v":"2025"},{"n":"2024","v":"2024"},{"n":"2023","v":"2023"},{"n":"2022","v":"2022"},{"n":"2021","v":"2021"},{"n":"2020","v":"2020"},{"n":"2019","v":"2019"},{"n":"2018","v":"2018"},{"n":"2017","v":"2017"},{"n":"2016","v":"2016"},{"n":"2015","v":"2015"},{"n":"2014","v":"2014"},{"n":"2013","v":"2013"},{"n":"2012","v":"2012"},{"n":"2011","v":"2011"},{"n":"2010","v":"2010"},{"n":"2009","v":"2009"},{"n":"2008","v":"2008"},{"n":"2007","v":"2007"},{"n":"2006","v":"2006"},{"n":"2005","v":"2005"},{"n":"2004","v":"2004"},{"n":"2003","v":"2003"},{"n":"2002","v":"2002"},{"n":"2001","v":"2001"},{"n":"2000","v":"2000"}]},{"key":"lang","name":"语言","value":[{"n":"全部","v":""},{"n":"国语","v":"国语"},{"n":"英语","v":"英语"},{"n":"粤语","v":"粤语"},{"n":"闽南语","v":"闽南语"},{"n":"韩语","v":"韩语"},{"n":"日语","v":"日语"},{"n":"其它","v":"其它"}]},{"key":"letter","name":"字母","value":[{"n":"全部","v":""},{"n":"A","v":"A"},{"n":"B","v":"B"},{"n":"C","v":"C"},{"n":"D","v":"D"},{"n":"E","v":"E"},{"n":"F","v":"F"},{"n":"G","v":"G"},{"n":"H","v":"H"},{"n":"I","v":"I"},{"n":"J","v":"J"},{"n":"K","v":"K"},{"n":"L","v":"L"},{"n":"M","v":"M"},{"n":"N","v":"N"},{"n":"O","v":"O"},{"n":"P","v":"P"},{"n":"Q","v":"Q"},{"n":"R","v":"R"},{"n":"S","v":"S"},{"n":"T","v":"T"},{"n":"U","v":"U"},{"n":"V","v":"V"},{"n":"W","v":"W"},{"n":"X","v":"X"},{"n":"Y","v":"Y"},{"n":"Z","v":"Z"},{"n":"0-9","v":"0-9"}]},{"key":"by","name":"排序","value":[{"n":"按最新","v":"time"},{"n":"按最热","v":"hits"},{"n":"按评分","v":"score"}]}],"tiyusaishi":[{"key":"sub","name":"分类","value":[{"n":"全部","v":""},{"n":"足球","v":"zuqiu"},{"n":"篮球","v":"lanqiu"},{"n":"网球","v":"wangqiu"},{"n":"斯诺克","v":"sinuoke"}]},{"key":"class","name":"类型","value":[{"n":"全部","v":""},{"n":"足球","v":"足球"},{"n":"篮球","v":"篮球"},{"n":"网球","v":"网球"},{"n":"斯诺克","v":"斯诺克"},{"n":"羽毛球","v":"羽毛球"},{"n":"田径","v":"田径"},{"n":"游泳","v":"游泳"},{"n":"武术","v":"武术"},{"n":"竞技","v":"竞技"},{"n":"其他","v":"其他"}]},{"key":"area","name":"地区","value":[{"n":"全部","v":""},{"n":"国产","v":"国产"},{"n":"日本","v":"日本"},{"n":"欧美","v":"欧美"},{"n":"其他","v":"其他"}]},{"key":"year","name":"年份","value":[{"n":"全部","v":""},{"n":"2027","v":"2027"},{"n":"2026","v":"2026"},{"n":"2025","v":"2025"},{"n":"2024","v":"2024"},{"n":"2023","v":"2023"},{"n":"2022","v":"2022"},{"n":"2021","v":"2021"},{"n":"2020","v":"2020"},{"n":"2019","v":"2019"},{"n":"2018","v":"2018"},{"n":"2017","v":"2017"},{"n":"2016","v":"2016"},{"n":"2015","v":"2015"},{"n":"2014","v":"2014"},{"n":"2013","v":"2013"},{"n":"2012","v":"2012"},{"n":"2011","v":"2011"},{"n":"2010","v":"2010"},{"n":"2009","v":"2009"},{"n":"2008","v":"2008"},{"n":"2007","v":"2007"},{"n":"2006","v":"2006"},{"n":"2005","v":"2005"},{"n":"2004","v":"2004"},{"n":"2003","v":"2003"},{"n":"2002","v":"2002"},{"n":"2001","v":"2001"},{"n":"2000","v":"2000"}]},{"key":"lang","name":"语言","value":[{"n":"全部","v":""},{"n":"国语","v":"国语"},{"n":"英语","v":"英语"},{"n":"粤语","v":"粤语"},{"n":"闽南语","v":"闽南语"},{"n":"韩语","v":"韩语"},{"n":"日语","v":"日语"},{"n":"其它","v":"其它"}]},{"key":"letter","name":"字母","value":[{"n":"全部","v":""},{"n":"A","v":"A"},{"n":"B","v":"B"},{"n":"C","v":"C"},{"n":"D","v":"D"},{"n":"E","v":"E"},{"n":"F","v":"F"},{"n":"G","v":"G"},{"n":"H","v":"H"},{"n":"I","v":"I"},{"n":"J","v":"J"},{"n":"K","v":"K"},{"n":"L","v":"L"},{"n":"M","v":"M"},{"n":"N","v":"N"},{"n":"O","v":"O"},{"n":"P","v":"P"},{"n":"Q","v":"Q"},{"n":"R","v":"R"},{"n":"S","v":"S"},{"n":"T","v":"T"},{"n":"U","v":"U"},{"n":"V","v":"V"},{"n":"W","v":"W"},{"n":"X","v":"X"},{"n":"Y","v":"Y"},{"n":"Z","v":"Z"},{"n":"0-9","v":"0-9"}]},{"key":"by","name":"排序","value":[{"n":"按最新","v":"time"},{"n":"按最热","v":"hits"},{"n":"按评分","v":"score"}]}],"dianyingjieshuo":[{"key":"sub","name":"分类","value":[{"n":"全部","v":""}]},{"key":"class","name":"类型","value":[{"n":"全部","v":""},{"n":"喜剧","v":"喜剧"},{"n":"爱情","v":"爱情"},{"n":"恐怖","v":"恐怖"},{"n":"动作","v":"动作"},{"n":"科幻","v":"科幻"},{"n":"剧情","v":"剧情"},{"n":"战争","v":"战争"},{"n":"警匪","v":"警匪"},{"n":"犯罪","v":"犯罪"},{"n":"动画","v":"动画"},{"n":"奇幻","v":"奇幻"},{"n":"武侠","v":"武侠"},{"n":"冒险","v":"冒险"},{"n":"枪战","v":"枪战"},{"n":"恐怖","v":"恐怖"},{"n":"悬疑","v":"悬疑"},{"n":"惊悚","v":"惊悚"},{"n":"经典","v":"经典"},{"n":"青春","v":"青春"},{"n":"文艺","v":"文艺"},{"n":"微电影","v":"微电影"},{"n":"古装","v":"古装"},{"n":"历史","v":"历史"},{"n":"运动","v":"运动"},{"n":"农村","v":"农村"},{"n":"儿童","v":"儿童"},{"n":"网络电影","v":"网络电影"}]},{"key":"area","name":"地区","value":[{"n":"全部","v":""},{"n":"大陆","v":"大陆"},{"n":"香港","v":"香港"},{"n":"台湾","v":"台湾"},{"n":"美国","v":"美国"},{"n":"法国","v":"法国"},{"n":"英国","v":"英国"},{"n":"日本","v":"日本"},{"n":"韩国","v":"韩国"},{"n":"德国","v":"德国"},{"n":"泰国","v":"泰国"},{"n":"印度","v":"印度"},{"n":"意大利","v":"意大利"},{"n":"西班牙","v":"西班牙"},{"n":"加拿大","v":"加拿大"},{"n":"其他","v":"其他"}]},{"key":"year","name":"年份","value":[{"n":"全部","v":""},{"n":"2027","v":"2027"},{"n":"2026","v":"2026"},{"n":"2025","v":"2025"},{"n":"2024","v":"2024"},{"n":"2023","v":"2023"},{"n":"2022","v":"2022"},{"n":"2021","v":"2021"},{"n":"2020","v":"2020"},{"n":"2019","v":"2019"},{"n":"2018","v":"2018"},{"n":"2017","v":"2017"},{"n":"2016","v":"2016"},{"n":"2015","v":"2015"},{"n":"2014","v":"2014"},{"n":"2013","v":"2013"},{"n":"2012","v":"2012"},{"n":"2011","v":"2011"},{"n":"2010","v":"2010"},{"n":"2009","v":"2009"},{"n":"2008","v":"2008"},{"n":"2007","v":"2007"},{"n":"2006","v":"2006"},{"n":"2005","v":"2005"},{"n":"2004","v":"2004"},{"n":"2003","v":"2003"},{"n":"2002","v":"2002"},{"n":"2001","v":"2001"},{"n":"2000","v":"2000"}]},{"key":"lang","name":"语言","value":[{"n":"全部","v":""},{"n":"国语","v":"国语"},{"n":"英语","v":"英语"},{"n":"粤语","v":"粤语"},{"n":"闽南语","v":"闽南语"},{"n":"韩语","v":"韩语"},{"n":"日语","v":"日语"},{"n":"法语","v":"法语"},{"n":"德语","v":"德语"},{"n":"其它","v":"其它"}]},{"key":"letter","name":"字母","value":[{"n":"全部","v":""},{"n":"A","v":"A"},{"n":"B","v":"B"},{"n":"C","v":"C"},{"n":"D","v":"D"},{"n":"E","v":"E"},{"n":"F","v":"F"},{"n":"G","v":"G"},{"n":"H","v":"H"},{"n":"I","v":"I"},{"n":"J","v":"J"},{"n":"K","v":"K"},{"n":"L","v":"L"},{"n":"M","v":"M"},{"n":"N","v":"N"},{"n":"O","v":"O"},{"n":"P","v":"P"},{"n":"Q","v":"Q"},{"n":"R","v":"R"},{"n":"S","v":"S"},{"n":"T","v":"T"},{"n":"U","v":"U"},{"n":"V","v":"V"},{"n":"W","v":"W"},{"n":"X","v":"X"},{"n":"Y","v":"Y"},{"n":"Z","v":"Z"},{"n":"0-9","v":"0-9"}]},{"key":"by","name":"排序","value":[{"n":"按最新","v":"time"},{"n":"按最热","v":"hits"},{"n":"按评分","v":"score"}]}]}''')

_CLASS_SUBS = {}
for _slug, _groups in _STATIC_FILTERS.items():
    _subs = []
    for _g in _groups:
        if _g.get("key") == "sub":
            for _o in _g.get("value", []):
                _v = str(_o.get("v") or "")
                if _v and _v != ADULT_SLUG:
                    _subs.append(_v)
            break
    _CLASS_SUBS[_slug] = _subs

_ADULT_IDS_GLOBAL = None
_ADULT_LOCK = None


def _get_adult_ids():
    global _ADULT_IDS_GLOBAL
    if _ADULT_IDS_GLOBAL is None:
        try:
            raw = zlib.decompress(base64.b64decode(_ADULT_ID_BLOB)).decode("ascii", "ignore")
            _ADULT_IDS_GLOBAL = set(raw.split())
        except Exception:
            _ADULT_IDS_GLOBAL = set()
    return _ADULT_IDS_GLOBAL


# ===================== 基础工具 =====================
def _clean(s):
    if s is None:
        return ""
    s = str(s).replace("\xa0", " ").replace("\u200b", "").replace("\ufeff", "")
    s = _html.unescape(s)
    s = re.sub(r"\s+", " ", s)
    return s.strip()


def _strip_tags(s):
    if s is None:
        return ""
    s = re.sub(r"(?i)<br\s*/?>", "\n", str(s))
    s = re.sub(r"(?i)</p\s*>", "\n", s)
    s = re.sub(r"<[^>]+>", "", s)
    s = _html.unescape(s).replace("\xa0", " ").replace("\u200b", "").replace("\ufeff", "")
    lines = [re.sub(r"[ \t]+", " ", x).strip() for x in s.replace("\r", "\n").split("\n")]
    return "\n".join([x for x in lines if x]).strip()


def _attr(tag, name):
    if not tag:
        return ""
    m = re.search(r'\b' + re.escape(name) + r'\s*=\s*"([^"]*)"', tag, re.I)
    if not m:
        m = re.search(r"\b" + re.escape(name) + r"\s*=\s*'([^']*)'", tag, re.I)
    if not m:
        m = re.search(r'\b' + re.escape(name) + r'\s*=\s*([^\s>]+)', tag, re.I)
    return _clean(_html.unescape(m.group(1))) if m else ""


def _abs_url(u, base=None):
    u = str(u or "").strip().strip('"\'')
    u = _html.unescape(u).replace("\\/", "/")
    if not u:
        return ""
    if u.startswith("//"):
        return "https:" + u
    if u.startswith("http://") or u.startswith("https://"):
        return u
    b = base or (HOST + "/")
    if not b.endswith("/"):
        b = b + "/"
    # 根路径(/xxx)按 origin 解析；相对路径按当前 base 目录解析。
    if u.startswith("/"):
        pr = urllib.parse.urlparse(b)
        return "%s://%s%s" % (pr.scheme or "https", pr.netloc, u)
    return urllib.parse.urljoin(b, u)


def _unescape_js(s):
    s = str(s or "")
    s = s.replace("\\/", "/")
    if "\\u" in s:
        try:
            s = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), s)
        except Exception:
            pass
    return s


def _ul_segment(html, cls_name):
    m = re.search(
        r'<ul\b[^>]*class\s*=\s*["\'][^"\']*\b' + re.escape(cls_name) + r'\b[^"\']*["\'][^>]*>([\s\S]*?)</ul>',
        html or "", re.I)
    return m.group(1) if m else ""


# ===================== 正则 =====================
_RE_LIST_ITEM = re.compile(
    r'<li\b[^>]*class\s*=\s*["\'][^"\']*\bhl-list-item\b[^"\']*["\'][^>]*>([\s\S]*?)</li>',
    re.I)
_RE_PLAY_LINK = re.compile(r'/mobile/play/(\d+)-(\d+)-(\d+)\.html', re.I)
_RE_DETAIL_LINK = re.compile(r'/mobile/ob/(\d+)\.html', re.I)
_RE_TABS_BOX = re.compile(
    r'<div\b[^>]*class\s*=\s*["\'][^"\']*\bhl-tabs-box\b[^"\']*["\'][^>]*>', re.I)


class Spider(_BaseSpider):
    def __init__(self):
        try:
            super().__init__()
        except Exception:
            pass
        self._inited = False

    def getName(self):
        return NAME

    def _init_state(self):
        self.site_url = HOST
        self.extend = {}
        self._tza_sess_obj = None
        self._adult_extra = set()
        self._adult_count_cache = {}
        self._player_cache = {}
        self._home_cache = (0.0, None)
        self._filter_cache = {}
        self._movie_clean_cache = {}
        self._inited = True

    def init(self, extend=""):
        try:
            self._init_state()
            if extend:
                try:
                    self.extend = json.loads(extend)
                except Exception:
                    self.extend = {}
        except Exception as e:
            self.log("init ERR:", e)

    def destroy(self):
        try:
            if getattr(self, "_tza_sess_obj", None) is not None:
                try:
                    self._tza_sess_obj.close()
                except Exception:
                    pass
            self._tza_sess_obj = None
            self._player_cache = {}
            self._home_cache = (0.0, None)
            self._movie_clean_cache = {}
        except Exception:
            pass

    def close(self):
        self.destroy()

    def localProxy(self, param):
        return [200, "image/jpeg", b"", ""]

    def isVideoFormat(self, url):
        try:
            u = str(url or "").strip().lower()
            if u.startswith("http://") or u.startswith("https://"):
                return True
            return (".m3u8" in u or ".m3u" in u or ".mp4" in u or ".flv" in u)
        except Exception:
            return False

    def manualVideoCheck(self):
        return False

    def log(self, *a, **kw):
        try:
            print("[tzanli]", *a)
        except Exception:
            pass

    # ===================== 网络与答题盾 =====================
    def _ensure(self):
        if not getattr(self, "_inited", False):
            self._init_state()
        if getattr(self, "_tza_sess_obj", None) is None:
            import requests
            try:
                import urllib3
                urllib3.disable_warnings()
            except Exception:
                pass
            s = requests.Session()
            s.verify = False
            s.headers.update({
                "User-Agent": UA,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            })
            try:
                adapter = requests.adapters.HTTPAdapter(pool_connections=10, pool_maxsize=10, max_retries=0)
                s.mount("https://", adapter)
                s.mount("http://", adapter)
            except Exception:
                pass
            self._tza_sess_obj = s
        return self._tza_sess_obj

    def _solve_cdndefend(self, html_text, host):
        """解 cdndefend SHA1 PoW: sha1(hex + i) 的 [n1]=0xB0/[n1+1]=0x0B，写 cookie 后重试。"""
        try:
            c = ""
            m = re.search(r"['\"]([0-9A-Fa-f]{32,64})['\"]", html_text or "")
            if m:
                c = m.group(1).upper()
            if not c:
                return False
            cookie_name = "cdndefend_js_cookie"
            mn = re.search(r"['\"]([A-Za-z0-9_]*cdndefend[A-Za-z0-9_]*)\s*=", html_text or "")
            if mn:
                cookie_name = mn.group(1)
            n1 = int(c[0], 16)
            found = -1
            for i in range(3000000):
                d = hashlib.sha1((c + str(i)).encode("utf-8")).digest()
                if d[n1] == 0xB0 and d[n1 + 1] == 0x0B:
                    found = i
                    break
            if found < 0:
                return False
            s = self._ensure()
            s.cookies.set(cookie_name, c + str(found), domain=host, path="/")
            self.log("cdndefend solved i=%d cookie=%s" % (found, cookie_name))
            return True
        except Exception as e:
            self.log("cdndefend solve ERR:", e)
            return False

    def _get_html(self, url, tries=4, timeout=20, headers=None):
        url = _abs_url(url, self.site_url)
        last_status = 0
        for attempt in range(max(1, int(tries))):
            try:
                s = self._ensure()
                h = {"Referer": self.site_url + "/"}
                if headers:
                    h.update(headers)
                r = s.get(url, headers=h, timeout=timeout, verify=False)
                last_status = r.status_code
                text = r.text or ""
                low = text.lower()
                if (r.status_code == 850 or
                        (len(text) < 25000 and "cdndefend_js_cookie" in text and
                         ("a0_0x" in low or "sha1" in low or "0xb0" in low))):
                    host = urllib.parse.urlparse(r.url or url).hostname or "www.tzanli.com"
                    if self._solve_cdndefend(text, host):
                        continue
                if r.status_code == 200 and len(text) > 0:
                    return text
                if r.status_code in (301, 302, 303, 307, 308):
                    continue
            except Exception as e:
                self.log("_get_html ERR(%d) %s: %s" % (attempt + 1, url[:120], e))
            time.sleep(0.35 * (attempt + 1))
        self.log("_get_html FAIL status=%s url=%s" % (last_status, url[:160]))
        return ""

    def _ext_get(self, url, timeout=15, tries=2, headers=None):
        for attempt in range(max(1, int(tries))):
            try:
                s = self._ensure()
                h = {"User-Agent": UA}
                if headers:
                    h.update(headers)
                r = s.get(url, headers=h, timeout=timeout, verify=False, allow_redirects=True)
                if r.status_code == 200 and r.content:
                    return r
            except Exception as e:
                self.log("_ext_get ERR(%d) %s: %s" % (attempt + 1, str(url)[:120], e))
            time.sleep(0.3 * (attempt + 1))
        return None

    # ===================== 盾/成人 ID =====================
    def _adult_ids(self):
        ids = _get_adult_ids()
        try:
            extra = getattr(self, "_adult_extra", None)
            if extra:
                return ids | extra
        except Exception:
            pass
        return ids

    def _is_adult_id(self, vid):
        try:
            return str(vid or "").strip() in self._adult_ids()
        except Exception:
            return False

    def _refresh_adult_latest(self):
        """实时补充福利片最新页新上传的 ID，避免新片漏进父类。"""
        try:
            now = time.time()
            if now - getattr(self, "_adult_last_refresh", 0.0) < 60:
                return
            self._adult_last_refresh = now
            html = self._get_html(self.site_url + "/mobile/mo/fulipian.html", tries=2, timeout=15)
            if not html:
                return
            seg = _ul_segment(html, "hl-vod-list")
            ids = set(re.findall(r"/mobile/ob/(\d+)\.html", seg))
            if ids:
                if not hasattr(self, "_adult_extra") or self._adult_extra is None:
                    self._adult_extra = set()
                self._adult_extra |= ids
                self.log("adult latest ids +%d" % len(ids))
        except Exception as e:
            self.log("adult refresh ERR:", e)

    # ===================== 解析工具 =====================
    def _parse_total(self, html_text):
        try:
            h = html_text or ""
            m = re.search(r"hl-total['\"]\s*\)\s*\.\s*html\s*\(\s*['\"](\d+)['\"]", h)
            if not m:
                m = re.search(r"hl-total[\s\S]{0,80}?\.html\(\s*['\"](\d+)['\"]", h)
            if m:
                return int(m.group(1))
            m = re.search(r'class\s*=\s*["\'][^"\']*\bhl-total\b[^"\']*["\'][^>]*>\s*(\d+)\s*<', h, re.I)
            if m:
                return int(m.group(1))
        except Exception:
            pass
        return None

    def _parse_pagecount(self, html_text):
        try:
            m = re.search(
                r'<div\b[^>]*class\s*=\s*["\'][^"\']*\bhl-page-total\b[^"\']*["\'][^>]*>([\s\S]*?)</div>',
                html_text or "", re.I)
            if m:
                t = _html.unescape(re.sub(r"<[^>]+>", " ", m.group(1)))
                mm = re.search(r"(\d+)\s*/\s*(\d+)\s*页", t)
                if mm:
                    return int(mm.group(2))
        except Exception:
            pass
        return None

    def _parse_card_block(self, block):
        try:
            hm = re.search(r'href\s*=\s*["\'](/mobile/ob/(\d+)\.html)["\']', block, re.I)
            if not hm:
                hm = re.search(r'href\s*=\s*["\']([^"\']*?/mobile/ob/(\d+)\.html)["\']', block, re.I)
            if not hm:
                return None
            vid = hm.group(2) if hm.lastindex and hm.lastindex >= 2 else ""
            if not vid:
                vm = _RE_DETAIL_LINK.search(block)
                if not vm:
                    return None
                vid = vm.group(1)
            # 封面
            pic = ""
            tam = re.search(r'<a\b[^>]*class\s*=\s*["\'][^"\']*\bhl-item-thumb\b[^"\']*["\'][^>]*>', block, re.I)
            if tam:
                pic = _attr(tam.group(0), "data-original") or _attr(tam.group(0), "data-src") or _attr(tam.group(0), "src")
            if not pic:
                im = re.search(r'<img\b[^>]*>', block, re.I)
                if im:
                    pic = _attr(im.group(0), "data-original") or _attr(im.group(0), "data-src") or _attr(im.group(0), "src")
            if not pic:
                pic = DEFAULT_PIC
            else:
                pic = _abs_url(pic)
            # 角标
            rm = re.search(
                r'<span\b[^>]*class\s*=\s*["\'][^"\']*\bremarks\b[^"\']*["\'][^>]*>([\s\S]*?)</span>',
                block, re.I)
            remarks = _clean(rm.group(1)) if rm else ""
            # 片名
            title = ""
            tm = re.search(
                r'<div\b[^>]*class\s*=\s*["\'][^"\']*\bhl-item-title\b[^"\']*["\'][^>]*>([\s\S]*?)</div>',
                block, re.I)
            if tm:
                am = re.search(r'<a\b([^>]*)>([\s\S]*?)</a>', tm.group(1), re.I)
                if am:
                    title = _attr(am.group(1), "title") or _clean(am.group(2))
            if not title and tam:
                title = _attr(tam.group(0), "title")
            if not title:
                am2 = re.search(r'<a\b([^>]*)title\s*=\s*["\']([^"\']+)', block, re.I)
                if am2:
                    title = _clean(am2.group(2))
            if not title:
                return None
            return {
                "vod_id": str(vid),
                "vod_name": title[:100],
                "vod_pic": pic,
                "vod_remarks": remarks,
            }
        except Exception:
            return None

    def _parse_cards(self, segment_html, filter_adult=True):
        out = []
        if not segment_html:
            return out
        seen = set()
        ids_adult = self._adult_ids() if filter_adult else set()
        for m in _RE_LIST_ITEM.finditer(segment_html):
            block = m.group(1)
            card = self._parse_card_block(block)
            if not card:
                continue
            vid = card.get("vod_id")
            if not vid or vid in seen:
                continue
            if filter_adult and vid in ids_adult:
                continue
            seen.add(vid)
            out.append(card)
        return out

    def _page_cards_from_html(self, html_text, container="hl-vod-list", filter_adult=True):
        seg = _ul_segment(html_text, container)
        return self._parse_cards(seg, filter_adult=filter_adult)

    # ===================== 路由/筛选 =====================
    def _build_category_url(self, slug, ext, page=1):
        ext = ext or {}
        parts = ["/mobile/mo/" + str(slug)]
        by = _clean(ext.get("by", ""))
        if by in ("time", "hits", "score"):
            parts += ["by", by]
        for key, seg in (("class", "class"), ("area", "area"), ("year", "year"),
                         ("lang", "lang"), ("letter", "letter")):
            v = _clean(ext.get(key, ""))
            if v:
                parts += [seg, urllib.parse.quote(v, safe="")]
        try:
            pg = int(page or 1)
        except Exception:
            pg = 1
        if pg > 1:
            parts += ["page", str(pg)]
        return self.site_url + "/".join(parts) + ".html"

    def _adult_filtered_count(self, ext):
        """实时抓福利片同筛选条件下的显示总数，用于父类电影扣减。"""
        try:
            ext = ext or {}
            key_parts = []
            for k in ("class", "area", "year", "lang", "letter"):
                key_parts.append(_clean(ext.get(k, "")))
            key = "|".join(key_parts)
            now = time.time()
            cache = getattr(self, "_adult_count_cache", None)
            if cache is None:
                cache = {}
                self._adult_count_cache = cache
            if key in cache and now - cache[key][0] < 60:
                return cache[key][1]
            e2 = {}
            for k in ("class", "area", "year", "lang", "letter"):
                v = _clean(ext.get(k, ""))
                if v:
                    e2[k] = v
            url = self._build_category_url(ADULT_SLUG, e2, 1)
            html = self._get_html(url, tries=2, timeout=15)
            n = self._parse_total(html) if html else None
            if n is None:
                n = ADULT_TOTAL_FALLBACK if not any(e2.values()) else 0
            cache[key] = (now, int(n))
            self.log("adult count(%s)=%s" % (key or "-", n))
            return int(n)
        except Exception as e:
            self.log("adult count ERR:", e)
            return ADULT_TOTAL_FALLBACK if not any((ext or {}).values()) else 0

    def _static_filters(self):
        try:
            return json.loads(json.dumps(_STATIC_FILTERS, ensure_ascii=False))
        except Exception:
            return _STATIC_FILTERS

    # ===================== 契约: 首页 =====================
    def homeContent(self, filter=False):
        try:
            self._ensure()
            classes = [{"type_id": slug, "type_name": name} for slug, name in CLASSES]
            return {"class": classes, "filters": self._static_filters()}
        except Exception as e:
            self.log("homeContent ERR:", e)
            return {"class": [], "filters": {}}

    def homeVideoContent(self):
        try:
            self._ensure()
            self._refresh_adult_latest()
            now = time.time()
            hc = getattr(self, "_home_cache", (0.0, None))
            if hc[1] is not None and now - hc[0] < 60:
                return {"list": hc[1]}
            html = self._get_html(self.site_url + "/", tries=3, timeout=20)
            # 首页所有 hl-vod-list 区块按页面顺序聚合去重（站点首页实读 58 张）
            cards = []
            seen = set()
            for um in re.finditer(
                    r'<ul\b[^>]*class\s*=\s*["\'][^"\']*\bhl-vod-list\b[^"\']*["\'][^>]*>([\s\S]*?)</ul>',
                    html or "", re.I):
                for c in self._parse_cards(um.group(1), filter_adult=True):
                    vid = c.get("vod_id")
                    if vid and vid not in seen:
                        seen.add(vid)
                        cards.append(c)
            self._home_cache = (now, cards)
            self.log("homeVideo cards=%d" % len(cards))
            return {"list": cards}
        except Exception as e:
            self.log("homeVideoContent ERR:", e)
            return {"list": []}

    # ===================== 契约: 分类/筛选 =====================
    def _parent_movie_clean_page(self, ext, page, raw_pages, first_html=None):
        """电影父类剔除福利片后的无重复分页：按原始页顺序洗出干净卡片，每 36 张一页。
        同一筛选条件缓存已洗出的页与未消费卡片，翻页顺序请求即可无缝衔接；
        即使福利片与普通影片混排，也不会重复、漏片或把成人卡片露出来。
        """
        try:
            cache = getattr(self, "_movie_clean_cache", None)
            if cache is None:
                cache = {}
                self._movie_clean_cache = cache
            key_parts = []
            for k in ("by", "class", "area", "year", "lang", "letter"):
                key_parts.append(_clean(ext.get(k, "")))
            key = "|".join(key_parts)
            ent = cache.get(key)
            if ent is None:
                ent = {"next_raw": 1, "pending": [], "pages": {}, "next_page": 1,
                       "raw_pages": max(1, int(raw_pages or 1)), "done": False, "ts": time.time()}
                cache[key] = ent
                if len(cache) > 6:
                    oldest = sorted(cache.keys(), key=lambda k: cache[k].get("ts", 0))[:len(cache) - 6]
                    for ok in oldest:
                        cache.pop(ok, None)
            else:
                ent["raw_pages"] = max(1, int(raw_pages or ent.get("raw_pages") or 1))
                ent["ts"] = time.time()

            failed = 0
            while (not ent["done"]) and (page not in ent["pages"]):
                rp = ent["next_raw"]
                if rp > ent["raw_pages"]:
                    if ent["pending"]:
                        ent["pages"][ent["next_page"]] = ent["pending"][:SHOW_LIMIT]
                        ent["pending"] = ent["pending"][SHOW_LIMIT:]
                        ent["next_page"] += 1
                        if not ent["pending"]:
                            ent["done"] = True
                    else:
                        ent["done"] = True
                    if page not in ent["pages"]:
                        break
                    continue
                if rp == 1 and first_html:
                    h = first_html
                else:
                    u = self._build_category_url("dianying", ext, rp)
                    h = self._get_html(u, tries=2, timeout=20)
                if not h:
                    failed += 1
                    if failed >= 2:
                        break
                    time.sleep(0.25)
                    continue
                failed = 0
                ent["next_raw"] = rp + 1
                raw_cards = self._page_cards_from_html(h, "hl-vod-list", filter_adult=False)
                clean = [c for c in raw_cards if not self._is_adult_id(c.get("vod_id"))]
                ent["pending"].extend(clean)
                while len(ent["pending"]) >= SHOW_LIMIT:
                    ent["pages"][ent["next_page"]] = ent["pending"][:SHOW_LIMIT]
                    ent["pending"] = ent["pending"][SHOW_LIMIT:]
                    ent["next_page"] += 1
                if ent["next_raw"] > ent["raw_pages"]:
                    if ent["pending"]:
                        ent["pages"][ent["next_page"]] = ent["pending"][:SHOW_LIMIT]
                        ent["pending"] = ent["pending"][SHOW_LIMIT:]
                        ent["next_page"] += 1
                    if not ent["pending"]:
                        ent["done"] = True
                if page in ent["pages"]:
                    break
            return ent["pages"].get(page, [])
        except Exception as e:
            self.log("parent movie page ERR:", e)
            return []

    def categoryContent(self, tid, pg, filter, extend):
        page = 1
        try:
            page = int(pg or 1)
            if page < 1:
                page = 1
        except Exception:
            page = 1
        tid = _clean(tid)
        ext = extend if isinstance(extend, dict) else {}
        try:
            self._ensure()
            self._refresh_adult_latest()
            # 成人子类直达拦截
            if tid == ADULT_SLUG:
                self.log("category BLOCK adult tid=%s" % tid)
                return {"list": [], "page": page, "pagecount": 1, "limit": SHOW_LIMIT, "total": 0}
            if tid not in _CLASS_NAMES:
                # 兼容把子分类 slug 当作 tid 传入
                if tid in self._adult_ids() or tid == ADULT_SLUG:
                    return {"list": [], "page": page, "pagecount": 1, "limit": SHOW_LIMIT, "total": 0}
                self.log("category unknown tid=%s" % tid)
                return {"list": [], "page": page, "pagecount": 1, "limit": SHOW_LIMIT, "total": 0}

            sub = _clean(ext.get("sub", ""))
            if sub == ADULT_SLUG:
                self.log("category BLOCK adult sub=%s" % sub)
                return {"list": [], "page": page, "pagecount": 1, "limit": SHOW_LIMIT, "total": 0}
            if sub and sub not in _CLASS_SUBS.get(tid, []):
                sub = ""
            base_slug = sub if sub else tid
            is_parent_movie = (tid == "dianying" and not sub)

            url = self._build_category_url(base_slug, ext, page)
            html = self._get_html(url, tries=3, timeout=22)
            if not html:
                self.log("category EMPTY html tid=%s sub=%s page=%s url=%s" % (tid, sub, page, url[:140]))
                return {"list": [], "page": page, "pagecount": 1, "limit": SHOW_LIMIT, "total": 0}

            raw_cards = self._page_cards_from_html(html, "hl-vod-list", filter_adult=False)
            cards = [c for c in raw_cards if not self._is_adult_id(c.get("vod_id"))]
            raw_total = self._parse_total(html)
            if raw_total is None:
                raw_total = len(raw_cards) if page == 1 else 0
            site_pages = self._parse_pagecount(html)

            # 总数与总页数一律透出站点页面实时值（含 Adult 屏蔽片在站点原始计数内的情况），
            # total/pagecount 与网站完全一致；成人卡片只在列表结果里精确剔除，正常影片零误杀。
            total = int(raw_total)
            if site_pages and site_pages > 0:
                pagecount = int(site_pages)
            else:
                pagecount = max(1, (total + SHOW_LIMIT - 1) // SHOW_LIMIT) if total > 0 else 1
            clean_n = len(cards)

            self.log("category tid=%s sub=%s page=%s raw=%d clean=%d total=%s pagecount=%s url=%s" % (
                tid, sub or "-", page, len(raw_cards), clean_n, total, pagecount, url[:140]))
            return {
                "list": cards,
                "page": page,
                "pagecount": pagecount,
                "limit": SHOW_LIMIT,
                "total": total,
            }
        except Exception as e:
            self.log("categoryContent ERR:", e)
            return {"list": [], "page": page, "pagecount": 1, "limit": SHOW_LIMIT, "total": 0}

    # ===================== 契约: 搜索 =====================
    def searchContent(self, key, quick=False, pg="1"):
        page = 1
        try:
            page = int(pg or 1)
            if page < 1:
                page = 1
        except Exception:
            page = 1
        kw = _clean(key)
        try:
            self._ensure()
            self._refresh_adult_latest()
            if not kw:
                return {"list": [], "page": 1, "pagecount": 1, "limit": SEARCH_LIMIT, "total": 0}
            q = urllib.parse.urlencode({"wd": kw, "page": str(page)})
            url = self.site_url + "/mobile/search/-------------.html?" + q
            html = self._get_html(url, tries=3, timeout=22)
            if not html:
                return {"list": [], "page": page, "pagecount": 1, "limit": SEARCH_LIMIT, "total": 0}
            # 只认搜索结果包裹 hl-one-list，未命中不抓推荐/排行榜假卡
            cards = self._page_cards_from_html(html, "hl-one-list", filter_adult=True)
            total = self._parse_total(html)
            if total is None:
                total = len(cards) if page == 1 else 0
            pagecount = self._parse_pagecount(html) or 1
            self.log("search kw=%s page=%s cards=%d total=%s pagecount=%s" % (kw, page, len(cards), total, pagecount))
            return {"list": cards, "page": page, "pagecount": max(1, int(pagecount)),
                    "limit": SEARCH_LIMIT, "total": int(total)}
        except Exception as e:
            self.log("searchContent ERR:", e)
            return {"list": [], "page": page, "pagecount": 1, "limit": SEARCH_LIMIT, "total": 0}

    def searchContentPage(self, key, quick=False, pg="1"):
        try:
            return self.searchContent(key, quick, pg)
        except Exception as e:
            self.log("searchContentPage ERR:", e)
            try:
                p = int(pg or 1)
            except Exception:
                p = 1
            return {"list": [], "page": p, "pagecount": 1, "limit": SEARCH_LIMIT, "total": 0}

    # ===================== 契约: 详情 =====================
    def _detail_url(self, vid):
        raw = _clean(vid)
        if not raw:
            return ""
        m = re.search(r"/mobile/ob/(\d+)\.html", raw)
        if m:
            return self.site_url + "/mobile/ob/%s.html" % m.group(1)
        m = re.match(r"^(\d+)$", raw)
        if m:
            return self.site_url + "/mobile/ob/%s.html" % m.group(1)
        if "/mobile/play/" in raw or "/mobile/ob/" in raw:
            return _abs_url(raw, self.site_url)
        return self.site_url + "/mobile/ob/%s.html" % urllib.parse.quote(raw, safe="")

    def _parse_detail_lines(self, html_text, vid):
        lines = []
        fl = re.search(
            r'<ul\b[^>]*class\s*=\s*["\'][^"\']*\bhl-from-list\b[^"\']*["\'][^>]*>([\s\S]*?)</ul>',
            html_text or "", re.I)
        if fl:
            for lm in re.finditer(r'<li\b([^>]*)>([\s\S]*?)</li>', fl.group(1), re.I):
                attrs = lm.group(1)
                body = lm.group(2)
                href = _attr(attrs, "data-href") or ""
                sm = _RE_PLAY_LINK.search(href)
                sid = sm.group(2) if sm else ""
                fm = re.search(r'hl-from-([a-z0-9]+)', body, re.I)
                flag = fm.group(1) if fm else ""
                nm = re.search(r'<span\b[^>]*class\s*=\s*["\'][^"\']*hl-from-[^"\']*["\'][^>]*>([\s\S]*?)</span>', body, re.I)
                if not nm:
                    nm = re.search(r'<span\b[^>]*>([\s\S]*?)</span>', body, re.I)
                line_name = _clean(nm.group(1)) if nm else ""
                if not line_name:
                    line_name = "播放%d" % (len(lines) + 1)
                lines.append({"flag": flag, "name": line_name, "sid": sid, "href": href, "episodes": []})

        # 切出所有选集盒，按每个盒首个播放链接的 sid 绑定线路
        box_map = {}
        starts = [m.start() for m in _RE_TABS_BOX.finditer(html_text or "")]
        for i, st in enumerate(starts):
            ed = starts[i + 1] if i + 1 < len(starts) else len(html_text)
            seg = html_text[st:ed]
            eps = []
            seen = set()
            first_sid = ""
            for am in re.finditer(r'<a\b([^>]*)>([\s\S]*?)</a>', seg, re.I):
                attrs = am.group(1)
                hr = _attr(attrs, "href")
                pm = _RE_PLAY_LINK.search(hr)
                if not pm:
                    continue
                if not first_sid:
                    first_sid = pm.group(2)
                full = self.site_url + hr if hr.startswith("/") else _abs_url(hr, self.site_url)
                key = full.split("#")[0]
                if key in seen:
                    continue
                seen.add(key)
                label = _clean(am.group(2)) or _attr(attrs, "title") or ("第%s集" % pm.group(3))
                label = label.replace("$", " ").replace("#", " ").strip()
                eps.append((label, key))
            if first_sid and eps:
                if first_sid not in box_map or len(eps) > len(box_map.get(first_sid, [])):
                    box_map[first_sid] = eps

        for ln in lines:
            sid = ln.get("sid") or ""
            eps = box_map.get(sid)
            if not eps and ln.get("href"):
                pm = _RE_PLAY_LINK.search(ln["href"])
                if pm:
                    full = self.site_url + ln["href"] if ln["href"].startswith("/") else _abs_url(ln["href"], self.site_url)
                    eps = [(("第%s集" % pm.group(3)) if pm.group(3) != "1" else "HD", full.split("#")[0])]
            ln["episodes"] = eps or []

        # 兜底：from-list 缺失时，用页面中出现的播放盒顺序生成线路
        if not lines and box_map:
            for sid, eps in box_map.items():
                lines.append({"flag": "", "name": "播放%d" % (len(lines) + 1),
                              "sid": sid, "href": eps[0][1] if eps else "", "episodes": eps})
        return lines

    def detailContent(self, ids):
        try:
            self._ensure()
            self._refresh_adult_latest()
            vid = ""
            if isinstance(ids, dict):
                vid = ids.get("vod_id") or ids.get("id") or ""
            elif isinstance(ids, (list, tuple)):
                if ids:
                    first = ids[0]
                    if isinstance(first, dict):
                        vid = first.get("vod_id") or first.get("id") or ""
                    else:
                        vid = first
            else:
                vid = ids
            vid = _clean(vid)
            if not vid:
                return {"list": []}
            m = _RE_DETAIL_LINK.search(vid)
            if m:
                vid = m.group(1)
            if self._is_adult_id(vid):
                self.log("detail BLOCK adult vid=%s" % vid)
                return {"list": []}
            url = self._detail_url(vid)
            html = self._get_html(url, tries=3, timeout=22)
            if not html:
                return {"list": []}

            # 标题
            title = ""
            tm = re.search(r'<h2\b[^>]*class\s*=\s*["\'][^"\']*\bhl-dc-title\b[^"\']*["\'][^>]*>([\s\S]*?)</h2>', html, re.I)
            if tm:
                title = _clean(tm.group(1))
            if not title:
                tm = re.search(r"<title>([\s\S]*?)</title>", html, re.I)
                if tm:
                    title = _clean(tm.group(1)).split("-")[0]

            # 封面（详情页 .hl-dc-pic 内是 span.hl-item-thumb[data-original]，不是 a）
            pic = ""
            pidx = html.find("hl-dc-pic")
            seg_pic = html[max(0, pidx - 200):pidx + 3000] if pidx >= 0 else ""
            if seg_pic:
                for tg in re.findall(r'<(?:span|a|img)\b[^>]*>', seg_pic, re.I):
                    if "hl-item-thumb" in tg or tg.lower().startswith("<img"):
                        pic = _attr(tg, "data-original") or _attr(tg, "data-src") or _attr(tg, "src")
                        if pic:
                            break
            if not pic:
                im = re.search(r'<div\b[^>]*class\s*=\s*["\'][^"\']*\bhl-dc-pic\b[^"\']*["\'][^>]*>[\s\S]{0,2000}?<img\b([^>]*)>', html, re.I)
                if im:
                    pic = _attr(im.group(1), "data-original") or _attr(im.group(1), "data-src") or _attr(im.group(1), "src")
            if not pic:
                og = re.search(r'<meta\b[^>]*property\s*=\s*["\']og:image["\'][^>]*content\s*=\s*["\']([^"\']+)', html, re.I)
                if og:
                    pic = og.group(1)
            pic = _abs_url(pic) if pic else DEFAULT_PIC

            # 详情字段 li
            fields = {}
            for lm in re.finditer(r'<li\b[^>]*>([\s\S]*?)</li>', html, re.I):
                block = lm.group(1)
                em = re.search(r'<em\b[^>]*>([\s\S]*?)</em>', block, re.I)
                if not em:
                    continue
                label = _clean(em.group(1)).rstrip("：:")
                if label not in ("片名", "状态", "主演", "导演", "年份", "地区", "类型",
                                 "时长", "上映", "语言", "更新", "简介"):
                    continue
                if label in fields:
                    continue
                rest = block[em.end():]
                if label == "简介":
                    fields[label] = _strip_tags(rest)
                elif label in ("主演", "类型"):
                    vals = [_clean(re.sub(r"<[^>]+>", "", a)) for a in re.findall(r"<a\b[^>]*>([\s\S]*?)</a>", rest, re.I)]
                    vals = [_clean(v) for v in vals if _clean(v)]
                    if vals:
                        fields[label] = vals
                    else:
                        fields[label] = _clean(_strip_tags(rest)).strip("/ ")
                else:
                    fields[label] = _clean(_strip_tags(rest))

            if not title:
                title = _clean(fields.get("片名", ""))
            if not title:
                return {"list": []}

            actor = ", ".join(fields.get("主演") or []) if isinstance(fields.get("主演"), list) else _clean(fields.get("主演", ""))
            classes = fields.get("类型") or []
            if isinstance(classes, list):
                vod_class = " / ".join(classes)
            else:
                vod_class = _clean(classes).strip("/ ")

            # 评分
            score = ""
            sm = re.search(r'<div\b[^>]*class\s*=\s*["\'][^"\']*\bhl-score-nums\b[^"\']*["\'][^>]*>([\s\S]*?)</div>', html, re.I)
            if sm:
                sc = _clean(_strip_tags(sm.group(1)))
                if sc and sc not in ("0", "0.0", "0.00"):
                    score = sc

            raw_intro = (fields.get("简介", "") or "").strip()
            if raw_intro in ("暂无简介，敬请期待", "暂无简介", "暂无介绍", "暂无剧情",
                             "暂无剧情简介", "暂无"):
                raw_intro = ""
            content = (INTRO_PREFIX + "\n" + raw_intro) if raw_intro else INTRO_PREFIX

            # 副标题：站点评分人数 + 额外行(时长/上映/更新)按页面可见顺序拼入 vod_subtitle
            sub_parts = []
            scm = re.search(r'<span\b[^>]*class\s*=\s*["\'][^"\']*\bhl-score-data\b[^"\']*["\'][^>]*>([\s\S]*?)</span>', html, re.I)
            if scm:
                sd = _clean(_strip_tags(scm.group(1)))
                if sd:
                    sub_parts.append(sd)
            if fields.get("时长"):
                sub_parts.append("时长：" + _clean(fields.get("时长")))
            if fields.get("上映"):
                sub_parts.append("上映：" + _clean(fields.get("上映")))
            if fields.get("更新"):
                sub_parts.append("更新：" + _clean(fields.get("更新")))
            subtitle = " · ".join(sub_parts)

            # 线路与选集
            lines = self._parse_detail_lines(html, vid)
            play_from = []
            play_urls = []
            for ln in lines:
                eps = ln.get("episodes") or []
                if not eps:
                    continue
                play_from.append(ln.get("name") or ("播放%d" % (len(play_from) + 1)))
                play_urls.append("#".join("%s$%s" % (lbl, href) for lbl, href in eps))

            vod = {
                "vod_id": str(vid),
                "vod_name": title[:100],
                "vod_pic": pic,
                "vod_content": content,
                "vod_actor": actor,
                "vod_director": re.sub(r"[\s/]+$", "", _clean(fields.get("导演", ""))),
                "vod_score": score,
                "vod_remarks": _clean(fields.get("状态", "")),
                "vod_play_from": "$$$".join(play_from) if play_from else "",
                "vod_play_url": "$$$".join(play_urls) if play_urls else "",
                "vod_class": vod_class,
                "vod_year": _clean(fields.get("年份", "")),
                "vod_area": _clean(fields.get("地区", "")),
                "vod_lang": _clean(fields.get("语言", "")),
                "vod_subtitle": subtitle,
            }
            self.log("detail vid=%s lines=%s from=%s" % (vid, len(play_from), "|".join(play_from)))
            return {"list": [vod]}
        except Exception as e:
            self.log("detailContent ERR:", e)
            return {"list": []}

    # ===================== 契约: 播放 =====================
    def _extract_player(self, html_text):
        try:
            m = re.search(r"player_aaaa\s*=\s*", html_text or "")
            if not m:
                return None
            dec = json.JSONDecoder()
            obj, _ = dec.raw_decode(html_text[m.end():].lstrip())
            if isinstance(obj, dict):
                return obj
        except Exception as e:
            self.log("player_aaaa parse ERR:", e)
        return None

    def _decode_player_url(self, url, encrypt):
        u = _unescape_js(url)
        try:
            enc = int(encrypt or 0)
        except Exception:
            enc = 0
        try:
            if enc == 1:
                u = urllib.parse.unquote(u)
            elif enc == 2:
                pad = "=" * ((4 - len(u) % 4) % 4)
                raw = base64.b64decode(u + pad)
                u = raw.decode("utf-8", "ignore")
                u = urllib.parse.unquote(u)
        except Exception:
            pass
        return _unescape_js(u).strip()

    def _probe_media(self, url, depth=0):
        """GET 验证清单是否可播；master 多码率递归解析到首条子流，返回可播直链。"""
        try:
            url = _abs_url(url)
            if not url:
                return ""
            r = self._ext_get(url, timeout=12, tries=2)
            if r is None:
                return ""
            txt = (r.text or "").lstrip("\ufeff \r\n\t")
            if not txt.startswith("#EXTM3U") and not txt.startswith("#EXT-X-"):
                return ""
            if "#EXT-X-STREAM-INF" in txt and depth < 2:
                lines = txt.splitlines()
                for i, ln in enumerate(lines):
                    if ln.strip().startswith("#EXT-X-STREAM-INF"):
                        for nxt in lines[i + 1:]:
                            nxt = nxt.strip()
                            if not nxt:
                                continue
                            if nxt.startswith("#"):
                                break
                            var = urllib.parse.urljoin(url, nxt)
                            sub = self._probe_media(var, depth + 1)
                            if sub:
                                return sub
                            return var
            return url
        except Exception as e:
            self.log("probe ERR %s: %s" % (str(url)[:120], e))
            return ""

    def _extract_m3u8_from_text(self, text, base_url):
        try:
            t = _unescape_js(text or "")
            cands = []
            # 绝对/协议相对 m3u8
            for m in re.finditer(r'(?:https?:)?//[^\s"\'<>\\]+?\.m3u8(?:\?[^\s"\'<>\\]*)?', t, re.I):
                cands.append(_abs_url(m.group(0), base_url))
            # 相对路径 main/vid
            for key in ("main", "vid", "url", "playUrl"):
                for m in re.finditer(r'(?:const|let|var)\s+' + key + r'\s*=\s*["\']([^"\']+?\.m3u8[^"\']*)["\']', t, re.I):
                    cands.append(_abs_url(m.group(1), base_url))
                    cands.append(_abs_url(m.group(1), base_url))
            # 任何带引号的 .m3u8 路径
            for m in re.finditer(r'["\']([^"\']+?\.m3u8[^"\']*)["\']', t, re.I):
                cands.append(_abs_url(m.group(1), base_url))
            seen = set()
            out = []
            for c in cands:
                if c and c not in seen:
                    seen.add(c)
                    out.append(c)
            return out
        except Exception:
            return []

    def _resolve_share_page(self, url, from_flag=""):
        """gsyun/liangzi/未知 iframe 分享页 -> 内嵌 m3u8 直链。"""
        try:
            page = _abs_url(url)
            if not page:
                return ""
            if from_flag == "gsyun":
                r = self._ext_get(page, timeout=15, tries=2, headers={"Referer": self.site_url + "/"})
                if r is None:
                    return ""
                txt = r.text or ""
                m = re.search(r'(?:const|let|var)\s+vid\s*=\s*["\']([^"\']+)["\']', txt, re.I)
                if m:
                    cands = [_abs_url(m.group(1), page)]
                else:
                    cands = self._extract_m3u8_from_text(txt, page)
                for c in cands:
                    if ".m3u8" in c.lower() or True:
                        ok = self._probe_media(c)
                        if ok:
                            return ok
                return cands[0] if cands else ""
            if from_flag == "liangzi":
                r = self._ext_get(page, timeout=15, tries=2, headers={"Referer": self.site_url + "/"})
                if r is None:
                    return ""
                txt = r.text or ""
                m = re.search(r'var\s+main\s*=\s*["\']([^"\']+)["\']', txt, re.I)
                if not m:
                    m = re.search(r'main\s*[:=]\s*["\']([^"\']+?\.m3u8[^"\']*)["\']', txt, re.I)
                cands = []
                if m:
                    cands.append(_abs_url(m.group(1), page))
                cands += self._extract_m3u8_from_text(txt, page)
                seen = set()
                for c in cands:
                    if not c or c in seen:
                        continue
                    seen.add(c)
                    ok = self._probe_media(c)
                    if ok:
                        return ok
                return cands[0] if cands else ""
            # 其他 iframe 页
            r = self._ext_get(page, timeout=15, tries=2)
            if r is not None:
                for c in self._extract_m3u8_from_text(r.text or "", page):
                    ok = self._probe_media(c)
                    if ok:
                        return ok
        except Exception as e:
            self.log("share resolve ERR %s: %s" % (str(url)[:120], e))
        return ""

    def _parse_playerconfig(self):
        """实时抓 playerconfig.js，解析 player_list 里每个播放器的 ps/parse 前缀。"""
        try:
            now = time.time()
            cache = getattr(self, "_pcfg_cache", None)
            if cache and now - cache[0] < 30:
                return cache[1]
            url = self.site_url + "/static/js/playerconfig.js?_t=%d" % int(now)
            html = self._get_html(url, tries=2, timeout=15)
            out = {}
            if html:
                idx = html.find("MacPlayerConfig.player_list=")
                if idx >= 0:
                    pos = html.find("{", idx)
                    if pos >= 0:
                        try:
                            dec = json.JSONDecoder()
                            pl, _ = dec.raw_decode(html[pos:])
                            if isinstance(pl, dict):
                                out = pl
                        except Exception as e:
                            self.log("player_list parse ERR:", e)
            self._pcfg_cache = (now, out)
            return out
        except Exception as e:
            self.log("playerconfig ERR:", e)
            return {}

    def _resolve_via_parser(self, from_flag, original_url):
        """动态读站点解析配置/播放器脚本，走解析站页面兜底取 m3u8。"""
        try:
            orig = _unescape_js(original_url)
            prefix = ""
            # 1) playerconfig player_list[from].parse
            pcfg = self._parse_playerconfig()
            entry = pcfg.get(from_flag) if isinstance(pcfg, dict) else None
            if isinstance(entry, dict):
                try:
                    ps = str(entry.get("ps", "0")).strip()
                except Exception:
                    ps = "0"
                pp = _unescape_js(str(entry.get("parse") or "")).strip()
                if ps == "1" and pp:
                    prefix = pp
            # 2) static/player/<from>.js 里的解析站 iframe 前缀
            if not prefix and from_flag:
                js = self._get_html(self.site_url + "/static/player/%s.js" % from_flag, tries=2, timeout=12)
                if js:
                    m = re.search(r'https?(?::|\\?:)?(?:\\?/){2}[^"\'\s<>]+?\?url=', js)
                    if m:
                        prefix = _unescape_js(m.group(0))
            if prefix:
                prefix = _unescape_js(prefix)
                if prefix.startswith("//"):
                    prefix = "https:" + prefix
                if "url=" not in prefix:
                    prefix += "?url=" if "?" not in prefix else "&url="
                parse_url = prefix + orig
                r = self._ext_get(parse_url, timeout=15, tries=2, headers={"Referer": self.site_url + "/"})
                if r is not None:
                    cands = self._extract_m3u8_from_text(r.text or "", parse_url)
                    for c in cands:
                        ok = self._probe_media(c)
                        if ok:
                            return ok
                    # 解析页还可能用 url 参数二次跳转
                    for c in cands:
                        if ".m3u8" in c.lower():
                            return c
        except Exception as e:
            self.log("parser fallback ERR %s: %s" % (from_flag, e))
        return ""

    def _resolve_stream(self, from_flag, raw_url, play_page_url=""):
        try:
            u = _unescape_js(raw_url).strip()
            if u.startswith("//"):
                u = "https:" + u
            if not u:
                return ""
            low = u.lower()
            flag = _clean(from_flag).lower()
            # 已知分享页(gsyun/liangzi)先解析成 m3u8
            if flag == "gsyun" or ("gsuus.com/play/" in low and ".m3u8" not in low):
                m = self._resolve_share_page(u, "gsyun")
                if m:
                    return m
            if flag == "liangzi" or ("cdnlz28.com/share/" in low and ".m3u8" not in low):
                m = self._resolve_share_page(u, "liangzi")
                if m:
                    return m
            # 有 .m3u8 的直链（含 bfzym3u8/gsm3u8/lzm3u8 及官网直链）
            if ".m3u8" in low:
                cands = [u]
                # 先按整条 url 探测（站方偶发在 .m3u8 后还拼 /index.m3u8，截断会 404）
                m = re.search(r'https?://[^\s"\'<>]+?\.m3u8(?:\?[^\s"\'<>]*)?', u, re.I)
                if m and m.group(0) not in cands:
                    cands.append(m.group(0))
                for direct in cands:
                    ok = self._probe_media(direct)
                    if ok:
                        return ok
                # 直链失败 -> 动态解析站兜底（解析前缀从实时 playerconfig.js / player js 读取）
                fb = self._resolve_via_parser(flag, u)
                if fb:
                    return fb
                return u
            # 不是 .m3u8：可能是分享页/播放页/解析页
            if flag in ("gsyun", "liangzi") or "/play/" in low or "/share/" in low or "<" not in u:
                m2 = self._resolve_share_page(u, flag)
                if m2:
                    return m2
            # 再尝试解析站兜底
            fb = self._resolve_via_parser(flag, u)
            if fb:
                return fb
            # 最后从页面自身抓 m3u8
            r = self._ext_get(u, timeout=15, tries=2)
            if r is not None:
                for c in self._extract_m3u8_from_text(r.text or "", u):
                    ok = self._probe_media(c)
                    if ok:
                        return ok
                    if ".m3u8" in c.lower():
                        return c
        except Exception as e:
            self.log("resolve stream ERR %s: %s" % (str(raw_url)[:120], e))
        return ""

    def playerContent(self, flag, id, vipFlags=None):
        play_page = ""
        try:
            self._ensure()
            self._refresh_adult_latest()
            if isinstance(id, dict):
                id = id.get("url") or id.get("playUrl") or ""
            raw = _clean(id)
            if not raw:
                return {"parse": 1, "playUrl": "", "url": "",
                        "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}
            m = _RE_PLAY_LINK.search(raw)
            if m and self._is_adult_id(m.group(1)):
                self.log("player BLOCK adult vid=%s" % m.group(1))
                return {"parse": 1, "playUrl": "", "url": "",
                        "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}
            if m:
                play_page = self.site_url + "/mobile/play/%s-%s-%s.html" % (m.group(1), m.group(2), m.group(3))
            elif raw.startswith("http://") or raw.startswith("https://"):
                play_page = raw
            elif raw.startswith("/"):
                play_page = self.site_url + raw
            else:
                play_page = self.site_url + "/" + raw.lstrip("/")

            cache_key = play_page
            now = time.time()
            cache = getattr(self, "_player_cache", None)
            if cache is None:
                cache = {}
                self._player_cache = cache
            hit = cache.get(cache_key)
            if hit and now - hit[0] < 600:
                return {"parse": 0, "playUrl": "", "url": hit[1],
                        "header": {"User-Agent": UA}}

            html = self._get_html(play_page, tries=3, timeout=22)
            conf = self._extract_player(html) if html else None
            if not conf:
                self.log("player no player_aaaa: %s" % play_page[:150])
                # 页面里兜底抓 m3u8
                for c in self._extract_m3u8_from_text(html or "", play_page):
                    ok = self._probe_media(c)
                    if ok:
                        cache[cache_key] = (now, ok)
                        return {"parse": 0, "playUrl": "", "url": ok,
                                "header": {"User-Agent": UA}}
                return {"parse": 1, "playUrl": "", "url": play_page,
                        "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}

            enc = conf.get("encrypt", 0)
            raw_url = self._decode_player_url(conf.get("url", ""), enc)
            from_flag = _clean(conf.get("from", ""))
            if not raw_url:
                return {"parse": 1, "playUrl": "", "url": play_page,
                        "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}

            media = self._resolve_stream(from_flag, raw_url, play_page)
            if media:
                cache[cache_key] = (now, media)
                self.log("player OK from=%s url=%s" % (from_flag, media[:160]))
                return {"parse": 0, "playUrl": "", "url": media,
                        "header": {"User-Agent": UA}}
            self.log("player no media from=%s raw=%s" % (from_flag, raw_url[:140]))
            return {"parse": 1, "playUrl": "", "url": play_page,
                    "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}
        except Exception as e:
            self.log("playerContent ERR:", e)
            try:
                return {"parse": 1, "playUrl": "", "url": play_page,
                        "header": {"User-Agent": UA, "Referer": self.site_url + "/"}}
            except Exception:
                return {"parse": 1, "playUrl": "", "url": "",
                        "header": {"User-Agent": UA}}
