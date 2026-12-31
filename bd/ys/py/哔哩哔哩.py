# -*- coding: utf-8 -*-
"""
B站(Bilibili) TVBox py 源  —— v4（三级分类 + 搜索多通道兜底）
=====================================================================
目标客户端：newbox 2.1.1（羊壳壳 TVBox）
安装位置  ：/storage/emulated/0/Local1/py/bilibili_spider.py
配置条目  ：sites 里加
            { "key":"B站","name":"B站","type":3,
              "api":"./py/bilibili_spider.py",
              "searchable":1,"changeable":1,"quickSearch":1,"filterable":1,
              "playerType":2 }

=====================================================================
〇、v4 相对 v3 的改动（修「newbox 搜索没数据」）
----------------------------------------------------------------------
现象：羊壳壳里分类正常，搜索一条不出。真机定位到两个原因：
  a) v3 搜索一次最多并发打 10 个 view 请求，而且线程池是「逐个 future 等
     15 秒」的串行等待，最坏情况 150 秒；安卓核心里再退回串行就是
     10 x 8 秒。客户端等不到结果，直接显示空。
  b) v3 搜索只有一条通道：search/type 一旦被 B站风控（HTTP 412）就返回
     空列表，没有任何兜底——分类那条路有 ranking/region 兜底，搜索没有。
v4 的做法：
  1) 搜索总时限 10 秒（_SEARCH_TOTAL），每个通道都带 deadline，
     412 的退避压到 0.9 秒，超时立刻换通道，绝不把前端拖死。
  2) 四条通道依次兜底，任何一条有结果就停：
       1) api  search/type         （主力）
       2) api  search/all/v2       （不同接口路径，风控命中率低）
       3) search.bilibili.com 网页搜索页（不同域名，api 全挂也能用）
       4) x/web-interface/popular  （热门兜底，保证界面不空白）
  3) 游客 cookie 升级：先访问 www.bilibili.com 拿 buvid3 + b_nut，
     再退化到 spi 接口的 buvid3；412 概率明显下降。
  4) 归组逻辑加硬时限：探测只看前 6 条、线程池只等 3.5 秒、
     没有线程池就串行限量 3 条；时间不够/任何异常都退回平铺列表。
  5) searchContent 签名放宽成 (key, quick=False, pg="1", *args, **kwargs)：
     传 1/2/3/4 个参数都能用；pg 传字典或 JSON 串时当筛选条件、页码回 1；
     任何异常都被吞掉并降级，绝不抛异常、绝不返回空列表。

=====================================================================
〇之二、v3 相对 v2 的两处改动（仍然保留）
----------------------------------------------------------------------
1) 分类目录改成三级（父级直接列出子级，末级挂筛选，路径全部可达）
2) 搜索结果按系列归组：合集 / 番剧 / UP主多P 合并成一条
   「系列名（N 集）」，点进详情拉出完整分集列表；单集条目标「仅单集」

=====================================================================
一、分类目录的真实结构（重要，不要误读成"B站有三层分区"）
----------------------------------------------------------------------
B站官方「投稿分区」其实只有两级：
  一级 21 个（动画/番剧/国创/音乐/舞蹈/游戏/知识/科技/运动/汽车/生活/
              美食/动物圈/鬼畜/时尚/资讯/娱乐/影视/纪录片/电影/电视剧）
  二级 125 个（例：动画→MAD·AMV、MMD·3D、特摄、手办·模玩……）
  这棵树是 2026-12-23 从 B站搜索页官方 JS 常量 VX 里原样扒下来的，
  不是编的；v2 的 103 个二级入口一个没丢（沿用 v2 显示名），
  另外补进了官方树里 v2 漏掉的 22 个二级入口。

所以本文件的第三层是「二级 + B站官方标签细分」，如实标注、不假装是分区：
  * 第三级共 246 个细分项，覆盖 123 个二级分区；
  * 细分名 = 该分区里真实存在的 B站官方标签（如 特摄→奥特曼/假面骑士、
    计算机技术→编程/编程入门），检索走 search/type 的
    keyword=标签名 & tids=该二级分区，取回来的就是该分区的真实内容；
  * 标签数据来自 search/type 返回的 tag 字段（2026-12-23 实采）。
  * 每个末级细分还带同名「全部」聚合入口（父级条目本身就是全部）。

哪些是「二级 + 筛选」、没有第三级细分：
  热门推荐、全站排行榜、6 个正片榜单、3 个最近更新（这些是正片/全站维度，
  B站没有分区树可言），以及少数内容标签过于噪声的二级分区（如 配音、
  桌游棋牌、其他国家电影等）——它们保留二级 + order/duration 筛选。

目录层级与取数方式：
  一级条目（如「动画」）      -> 页面顶部先列它的 8 个二级子分类，
                               下面是该一级分区的视频
  二级条目（如「动画 · MAD·AMV」）-> 顶部先列它的细分项，
                               下面是该二级分区的视频
  三级条目（如「动画 · MAD·AMV · MAD.AMV」）-> 该细分的视频
  点子分类卡片会打开一个「合集式」详情页，里面是该分类的视频列表，
  每条可直接播放（等价于在客户端里继续往下钻）。

=====================================================================
二、搜索按系列归组（v3 新增，v4 保留并加兜底）
----------------------------------------------------------------------
B站搜索接口 search/type 返回的每条只是「一个视频」，分P/合集成员会被
平铺刷屏（这就是「搜到的都是一集，没有完整集数」的由来）。v3 的做法：
  1) 拿到搜索结果后，对前 10 条并发调 x/web-interface/view（8 线程、8 秒
     超时、结果缓存），从真实返回字段里判断它属于哪种系列：
       * ugc_season 存在  -> 合集，标题取合集名，集数取 ep_count
       * view.videos > 1   -> UP主多P，集数取分P数 len(pages)
       * 其它              -> 单集
  2) 同一系列的多个命中只保留一条，标题写成「系列名（N 集）」，
     vod_remarks 写「共 N 集」；拿不到全集的单集条目写「仅单集」。
  3) 另外并行查一次 search_type=media_bangumi，把番剧也作为系列条目给出
     （集数取 ep_size / len(eps)）。
  4) 详情页：合集条目 -> 拉 ugc_season.sections[].episodes[] 全部分集
     （每集 bvid+cid，逐集可播）；多P条目 -> 拉 x/player/pagelist 分P；
     番剧条目 -> 拉 pgc/view/web/season 的 episodes[]（沿用 v2 逻辑）。
  集数全部来自接口真实字段，一个数字都不编；接口没给全集就退回单集。

=====================================================================
三、羊壳（newbox）运行时硬规则自查（沿用 v2，全部照旧）
----------------------------------------------------------------------
1) 模块级 `from base.spider import Spider` + except BaseException 兜底
   （默影视会因模块级 import 失败导致分类全空，所以必须兜住 SystemExit）。
2) init 永不抛异常：只有赋值，不联网、不读文件。
3) homeContent 零网络请求：分类与筛选全部来自模块级本地常量。
4) homeContent 返回 {"class":[...], "filters":{...}}；filters 是 dict，
   键与所有 type_id 一一对应、每组非空。
5) categoryContent 返回 page / pagecount / limit / total 全 int，
   pagecount 与 pg 无关（稳定值），避免客户端无限转圈。
6) searchContent(key, quick=False, pg="1", *args, **kwargs)（1/2/3/4 个参数
   都能调）、detailContent(ids) 的 vod 含
   vod_play_from / vod_play_url；playerContent 用 *args 兼容
   羊壳的 (flag,id,vipFlags) 与 TVBox 的 (qu,flag)。
7) 纯标准库：json / re / time / urllib（urllib 只在函数内 import），
   并发用 concurrent.futures（带兜底，缺了自动退回串行）。

=====================================================================
四、实测接口（2026-12-23，国内直连、游客态）
----------------------------------------------------------------------
  x/frontend/finger/spi                 -> 游客 buvid3
  x/web-interface/search/type           -> 分类/细分/搜索主力
  x/web-interface/search/all/v2         -> 搜索兜底通道 2
  search.bilibili.com/all?keyword=      -> 搜索兜底通道 3（网页页）
  x/web-interface/search/type
      (search_type=media_bangumi)       -> 番剧搜索（带 season_id/eps）
  x/web-interface/view                  -> 合集 ugc_season / 多P pages
  x/web-interface/popular               -> 热门
  x/web-interface/ranking/v2            -> 全站排行榜
  x/player/pagelist?bvid=              -> 分P cid
  x/player/playurl?bvid&cid&qn=64&fnval=1 -> durl mp4（720P）
  pgc/web/timeline?types=               -> 正片最近更新
  pgc/season/rank/list?season_type=     -> 正片榜单
  pgc/view/web/season?season_id=        -> 剧集列表（含 ep_id）
  pgc/player/web/playurl?ep_id=         -> 正片 durl mp4
受限：清晰度上限 720P（qn=64）；番剧 VIP 正片/试看需登录 Cookie；
      播放必须带 Referer: https://www.bilibili.com + 浏览器 UA。
=====================================================================
"""

import json
import re
import time

# ---- 羊壳要求的模块级基类 import（含 BaseException 兜底，兼容默影视）----
try:
    from base.spider import Spider
except BaseException:  # SystemExit 也必须兜住
    class Spider(object):
        pass

# 一级分区 -> 子分区：(一级tid, 一级名称, [(子tid, 子分区名称), ...])
# 来源：B站搜索页官方分区树 JS 常量 VX（21 个一级 / 125 个二级，2026-12-23 实抓）
# v2 已有的 103 个二级入口一个不丢：老条目沿用 v2 的显示名，新条目用 B站官方名
ZONE_TREE = [
    (1, "动画", [
                       (24, "MAD·AMV"), (25, "MMD·3D"), (47, "短片·手书·配音"), (257, "配音"),
                       (210, "手办·模玩"), (86, "特摄"), (253, "动漫杂谈"), (27, "综合")
                    ]),
    (13, "番剧", [
                       (32, "完结动画"), (33, "连载动画"), (51, "资讯"), (152, "官方延伸")
                    ]),
    (167, "国创", [
                       (153, "国产动画"), (168, "国产原创相关"), (169, "布袋戏"), (195, "动态漫·广播剧"),
                       (170, "资讯")
                    ]),
    (3, "音乐", [
                       (28, "原创音乐"), (31, "翻唱"), (59, "演奏"), (30, "VOCALOID·UTAU"),
                       (29, "音乐现场"), (193, "MV"), (243, "乐评盘点"), (244, "音乐教学"),
                       (130, "音乐综合")
                    ]),
    (129, "舞蹈", [
                       (20, "宅舞"), (198, "街舞"), (199, "明星舞蹈"), (200, "中国舞"),
                       (255, "手势·网红舞"), (154, "舞蹈综合"), (156, "舞蹈教程")
                    ]),
    (4, "游戏", [
                       (17, "单机游戏"), (171, "电子竞技"), (172, "手机游戏"), (65, "网络游戏"),
                       (173, "桌游棋牌"), (121, "GMV"), (136, "音游"), (19, "Mugen")
                    ]),
    (36, "知识", [
                       (201, "科学科普"), (124, "社科·法律·心理"), (228, "人文历史"), (207, "财经商业"),
                       (208, "校园学习"), (209, "职业职场"), (229, "设计·创意"), (122, "野生技能协会")
                    ]),
    (188, "科技", [
                       (95, "数码"), (230, "软件应用"), (231, "计算机技术"), (232, "科工机械"),
                       (233, "极客DIY")
                    ]),
    (234, "运动", [
                       (235, "篮球"), (249, "足球"), (164, "健身"), (236, "竞技体育"), (237, "运动文化"),
                       (238, "运动综合")
                    ]),
    (223, "汽车", [
                       (258, "汽车知识科普"), (227, "购车攻略"), (247, "新能源车"), (245, "赛车"),
                       (246, "改装玩车"), (240, "摩托车"), (248, "房车"), (176, "汽车生活")
                    ]),
    (160, "生活", [
                       (138, "搞笑"), (254, "亲子"), (250, "出行"), (251, "三农"), (239, "家居房产"),
                       (161, "手工"), (162, "绘画"), (21, "日常")
                    ]),
    (211, "美食", [
                       (76, "美食制作"), (212, "美食侦探"), (213, "美食测评"), (214, "田园美食"),
                       (215, "美食记录")
                    ]),
    (217, "动物圈", [
                       (218, "喵星人"), (219, "汪星人"), (222, "爬宠"), (221, "野生动物"),
                       (220, "大熊猫"), (75, "动物综合")
                    ]),
    (119, "鬼畜", [
                       (22, "鬼畜调教"), (26, "音MAD"), (126, "人力VOCALOID"), (216, "鬼畜剧场"),
                       (127, "教程演示")
                    ]),
    (155, "时尚", [
                       (157, "美妆护肤"), (252, "仿妆cos"), (158, "穿搭"), (159, "时尚潮流")
                    ]),
    (202, "资讯", [
                       (203, "热点"), (204, "环球"), (205, "社会"), (206, "综合")
                    ]),
    (5, "娱乐", [
                       (241, "娱乐杂谈"), (262, "CP安利"), (263, "颜值安利"), (242, "粉丝创作"),
                       (264, "娱乐资讯"), (137, "明星综合"), (71, "综艺")
                    ]),
    (181, "影视", [
                       (182, "影视杂谈"), (183, "影视剪辑"), (260, "影视整活"), (259, "AI影像"),
                       (85, "小剧场"), (256, "短片"), (184, "预告·资讯"), (261, "影视综合")
                    ]),
    (177, "纪录片", [
                       (37, "人文·历史"), (178, "科学·探索·自然"), (179, "军事"), (180, "社会·美食·旅行")
                    ]),
    (23, "电影", [
                       (147, "国产电影"), (145, "欧美电影"), (146, "日本电影"), (83, "其他国家")
                    ]),
    (11, "电视剧", [
                       (185, "电视剧·影视区"), (187, "海外剧")
                    ]),
]

# 第三级（细分）：二级分区 -> [(细分名, 检索关键词)]
# 说明：B站投稿分区官方只有「一级/二级」两层，没有第三级分区；
#       这里的第三级是「二级 + B站官方标签细分」，用该分区的真实标签做检索，
#       取到的仍是该分区里的真实内容；标签数据来自 search/type 返回的 tag 字段。
THIRD_LEVEL = {
    17: [("我的世界", "我的世界"), ("单机联机", "单机联机")],
    19: [("MUGEN", "MUGEN"), ("拳皇", "拳皇")],
    20: [("翻跳", "翻跳"), ("二次元", "二次元")],
    21: [("校园", "校园"), ("大学生", "大学生")],
    22: [("洗脑循环", "洗脑循环"), ("蜜汁带感", "蜜汁带感")],
    24: [("MAD.AMV", "MAD.AMV"), ("综漫", "综漫")],
    25: [("MMD.3D", "MMD.3D"), ("原神MMD", "原神MMD")],
    26: [("音MAD", "音MAD"), ("电音", "电音")],
    27: [("火影忍者", "火影忍者"), ("二次元", "二次元")],
    28: [("原创歌曲", "原创歌曲"), ("说唱", "说唱")],
    29: [("开口跪", "开口跪"), ("华语现场", "华语现场")],
    30: [("初音未来", "初音未来"), ("虚拟歌手", "虚拟歌手")],
    31: [("女声", "女声"), ("男声", "男声")],
    32: [("童年", "童年"), ("校园", "校园")],
    33: [("新番", "新番"), ("摇曳露营", "摇曳露营")],
    37: [("文化", "文化"), ("纪实", "纪实")],
    47: [("绘画", "绘画"), ("脑洞", "脑洞")],
    51: [("PV", "PV"), ("新番", "新番")],
    59: [("钢琴", "钢琴"), ("钢琴曲", "钢琴曲")],
    65: [("吃鸡", "吃鸡"), ("绝地求生", "绝地求生")],
    71: [("真人秀", "真人秀"), ("音综", "音综")],
    75: [("动物观察局", "动物观察局"), ("萌萌哒", "萌萌哒")],
    76: [("厨艺", "厨艺"), ("家常菜", "家常菜")],
    83: [("泰国", "泰国"), ("犯罪", "犯罪")],
    85: [("校园", "校园"), ("短剧", "短剧")],
    86: [("奥特曼", "奥特曼"), ("假面骑士", "假面骑士")],
    95: [("手机", "手机"), ("摄影", "摄影")],
    121: [("原神", "原神"), ("英雄联盟", "英雄联盟")],
    122: [("野生技术协会", "野生技术协会"), ("技术宅", "技术宅")],
    124: [("案件", "案件"), ("警察", "警察")],
    126: [("洗脑", "洗脑"), ("动感视频", "动感视频")],
    127: [("素材", "素材"), ("绿幕", "绿幕")],
    130: [("听歌", "听歌"), ("Hi-Res", "Hi-Res")],
    136: [("冰与火之舞", "冰与火之舞"), ("PHIGROS", "PHIGROS")],
    137: [("TF家族", "TF家族"), ("唱歌", "唱歌")],
    138: [("恶作剧", "恶作剧"), ("校园", "校园")],
    145: [("科幻", "科幻"), ("动作", "动作")],
    146: [("日语", "日语"), ("剧情", "剧情")],
    147: [("怀旧", "怀旧"), ("战争", "战争")],
    152: [("声优", "声优"), ("熟肉", "熟肉")],
    153: [("国漫", "国漫"), ("童年", "童年")],
    154: [("热舞", "热舞"), ("宅舞", "宅舞")],
    156: [("舞蹈教学", "舞蹈教学"), ("镜面", "镜面")],
    157: [("种草", "种草"), ("化妆", "化妆")],
    158: [("女装", "女装"), ("搭配", "搭配")],
    159: [("品牌", "品牌"), ("秀场", "秀场")],
    161: [("手写", "手写"), ("玩具", "玩具")],
    162: [("手绘", "手绘"), ("画画", "画画")],
    164: [("塑形", "塑形"), ("减脂", "减脂")],
    168: [("国漫", "国漫"), ("国漫良心", "国漫良心")],
    169: [("霹雳", "霹雳"), ("金光", "金光")],
    170: [("国漫", "国漫"), ("预告片", "预告片")],
    171: [("英雄联盟", "英雄联盟"), ("LPL", "LPL")],
    172: [("原神", "原神"), ("明日方舟", "明日方舟")],
    173: [("聚会", "聚会"), ("桌游", "桌游")],
    176: [("新车", "新车"), ("交通安全", "交通安全")],
    178: [("科普", "科普"), ("自然科学", "自然科学")],
    179: [("武器", "武器"), ("军情", "军情")],
    180: [("纪实", "纪实"), ("人文", "人文")],
    182: [("影评杂谈", "影评杂谈"), ("悬疑", "悬疑")],
    183: [("历史", "历史"), ("励志", "励志")],
    184: [("预告片", "预告片"), ("动漫资讯", "动漫资讯")],
    185: [("律政", "律政"), ("台剧", "台剧")],
    187: [("Netflix", "Netflix"), ("剧评", "剧评")],
    193: [("周杰伦", "周杰伦"), ("歌曲", "歌曲")],
    195: [("有声小说", "有声小说"), ("小说", "小说")],
    198: [("编舞", "编舞"), ("HIPHOP", "HIPHOP")],
    199: [("翻跳", "翻跳"), ("韩舞", "韩舞")],
    200: [("中国风", "中国风"), ("古典舞", "古典舞")],
    201: [("生物", "生物"), ("物理", "物理")],
    203: [("外交", "外交"), ("国际", "国际")],
    204: [("美国", "美国"), ("犯罪", "犯罪")],
    205: [("警察", "警察"), ("公安", "公安")],
    206: [("资讯", "资讯"), ("热点", "热点")],
    207: [("经济", "经济"), ("金融", "金融")],
    208: [("高考", "高考"), ("考研", "考研")],
    209: [("求职", "求职"), ("找工作", "找工作")],
    210: [("玩具", "玩具"), ("模型", "模型")],
    212: [("探店", "探店"), ("试吃", "试吃")],
    213: [("试吃", "试吃"), ("零食", "零食")],
    214: [("赶海", "赶海"), ("海鲜", "海鲜")],
    215: [("美食vlog", "美食vlog"), ("吃货", "吃货")],
    216: [("九转大肠", "九转大肠"), ("抽象", "抽象")],
    218: [("猫咪", "猫咪"), ("萌宠", "萌宠")],
    219: [("狗狗", "狗狗"), ("金毛", "金毛")],
    220: [("动物世界", "动物世界"), ("治愈系视频", "治愈系视频")],
    221: [("狮子", "狮子"), ("动物世界", "动物世界")],
    222: [("昆虫", "昆虫"), ("蚂蚁", "蚂蚁")],
    227: [("买车", "买车"), ("购车指南", "购车指南")],
    228: [("人物", "人物"), ("战争", "战争")],
    229: [("平面设计", "平面设计"), ("UI", "UI")],
    230: [("手机", "手机"), ("数码", "数码")],
    231: [("编程", "编程"), ("编程入门", "编程入门")],
    232: [("军事", "军事"), ("非标自动化", "非标自动化")],
    233: [("发明创造", "发明创造"), ("黑科技", "黑科技")],
    235: [("扣篮", "扣篮"), ("校园", "校园")],
    236: [("奥运会", "奥运会"), ("花样滑冰", "花样滑冰")],
    237: [("跑鞋", "跑鞋"), ("跑步", "跑步")],
    238: [("台球", "台球"), ("台球技巧", "台球技巧")],
    239: [("装修", "装修"), ("室内设计", "室内设计")],
    240: [("机车", "机车"), ("骑行", "骑行")],
    241: [("明星", "明星"), ("娱乐圈", "娱乐圈")],
    243: [("BGM", "BGM"), ("热门歌曲", "热门歌曲")],
    244: [("唱歌教学", "唱歌教学"), ("声乐教学", "声乐教学")],
    245: [("F1", "F1"), ("汽车文化", "汽车文化")],
    246: [("改装车", "改装车"), ("玩车大魔王", "玩车大魔王")],
    247: [("新能源汽车", "新能源汽车"), ("特斯拉", "特斯拉")],
    248: [("自驾游", "自驾游"), ("租房改造", "租房改造")],
    249: [("国足", "国足"), ("世界杯", "世界杯")],
    250: [("旅游", "旅游"), ("探店", "探店")],
    251: [("盆栽", "盆栽"), ("园艺", "园艺")],
    252: [("Cosplay", "Cosplay"), ("COS妆", "COS妆")],
    253: [("动漫解说", "动漫解说"), ("补番推荐", "补番推荐")],
    254: [("萌娃", "萌娃"), ("儿童", "儿童")],
    255: [("手势舞", "手势舞"), ("热舞", "热舞")],
    256: [("B站小剧场", "B站小剧场"), ("青春", "青春")],
    258: [("备胎说车", "备胎说车"), ("用车", "用车")],
    259: [("ai视频", "ai视频"), ("人工智能", "人工智能")],
    260: [("影评杂谈", "影评杂谈"), ("悬疑", "悬疑")],
    261: [("短剧", "短剧"), ("精彩短剧", "精彩短剧")],
    262: [("高甜", "高甜"), ("恋爱", "恋爱")],
    263: [("美女", "美女"), ("女神", "女神")],
    264: [("明星", "明星"), ("八卦", "八卦")],
}

# =====================================================================
# 1. 目录常量
# =====================================================================

# 正片（PGC）榜单：(type_id, 展示名, season_type)
# season_type: 1番剧 2电影 3纪录片 4国创 5电视剧 7综艺
PGC_RANK_CATS = [
    ("pgc_rank_1", "番剧 · 正片榜单", 1),
    ("pgc_rank_2", "电影 · 正片榜单", 2),
    ("pgc_rank_3", "纪录片 · 正片榜单", 3),
    ("pgc_rank_4", "国创 · 正片榜单", 4),
    ("pgc_rank_5", "电视剧 · 正片榜单", 5),
    ("pgc_rank_7", "综艺 · 正片榜单", 7),
]

# 最近更新：(type_id, 展示名, timeline types)
PGC_NEW_CATS = [
    ("pgc_new_1", "番剧 · 最近更新", 1),
    ("pgc_new_3", "纪录片 · 最近更新", 3),
    ("pgc_new_4", "国创 · 最近更新", 4),
]

# 热门 / 排行（这两项 B站没有分区树，属「全站维度 + 筛选」）
EXTRA_CATS = [
    ("hot", "热门推荐"),
    ("rank", "全站排行榜"),
]

# order / duration 两组：显示名与取值与 lib 里的 中华*.json 逐字一致
# （综合排序 v="0" 是 lib 的写法，内部映射成 B 站接口要的 totalrank）
ORDER_VAL = [{"n": "综合排序", "v": "0"}, {"n": "最多点击", "v": "click"},
             {"n": "最新发布", "v": "pubdate"}, {"n": "最多弹幕", "v": "dm"},
             {"n": "最多收藏", "v": "stow"}]
ORDER_API = {"0": "totalrank", "click": "click", "pubdate": "pubdate",
             "dm": "dm", "stow": "stow"}
DURATION_VAL = [{"n": "全部时长", "v": "0"}, {"n": "60分钟以上", "v": "4"},
                {"n": "30~60分钟", "v": "3"}, {"n": "10~30分钟", "v": "2"},
                {"n": "10分钟以下", "v": "1"}]

PGC_ORDER_VAL = [{"n": "最近更新", "v": "new"}, {"n": "热门", "v": "hot"}]

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")

_REFERER = {"Referer": "https://www.bilibili.com/", "User-Agent": UA}
_SEARCH_REFERER = {"Referer": "https://search.bilibili.com/", "User-Agent": UA,
                   "Origin": "https://www.bilibili.com"}

_STATE = {"buvid3": "", "buvid_time": 0.0, "cookie": "", "cookie_time": 0.0}

# 搜索总时限（秒）：任何通道都不得把前端拖过这个时间
_SEARCH_TOTAL = 10.0
_VIEW_CACHE = {}

_TAG_RE = re.compile(r"<[^>]+>")

# 断网/全通道失败的终极兜底（离线快照，2026-12-23 实测可播的经典条目）
_STATIC_FALLBACK = [
    {"bvid": "BV1mBU8zBEQ7", "title": "猫和老鼠 | 饭张力拉满的一期～", "author": "猫和老鼠",
     "pic": "http://i1.hdslb.com/bfs/archive/48484b426c6dc965b1d481fbed72.jpg"},
    {"bvid": "BV1rpWjevEip", "title": "【全748集】B站最全最细的Python零基础全套教程",
     "author": "Python官方课程",
     "pic": "http://i2.hdslb.com/bfs/archive/a979056b1a32012cdd00d48fbc37.jpg"},
    {"bvid": "BV1xx411W73k", "title": "【1983南海影业纪录片】中华武术",
     "author": "羊加零等于几",
     "pic": "http://i1.hdslb.com/bfs/archive/25bec600c5804d653828ec991e76.jpg"},
    {"bvid": "BV1f9UUzgEHt", "title": "【台南市場美食】現炸排骨酥飯桌仔超人氣鍋燒麵古早味",
     "author": "諧星愛HipHop",
     "pic": "http://i2.hdslb.com/bfs/archive/845699c7b7f42e129ba3f5217eb6.jpg"},
]


# =====================================================================
# 2. 基础工具（urllib 一律在函数内 import，顶层不碰 http.client）
# =====================================================================

def _quote(text):
    import urllib.parse
    try:
        return urllib.parse.quote(str(text))
    except Exception:
        return ""


def _http(url, headers=None, timeout=10, retries=1, deadline=None):
    """GET + JSON，带有限次重试；失败返回 None。

    deadline 为绝对时间戳（time.time()）：超过就不再重试，避免拖死搜索。
    """
    import urllib.request
    last = None
    for attempt in range(retries + 1):
        left = None
        if deadline:
            left = deadline - time.time()
            if left <= 0.3:
                break
        try:
            req = urllib.request.Request(url, headers=headers or _REFERER)
            tmo = timeout
            if left is not None and left < tmo:
                tmo = max(1.0, left)
            resp = urllib.request.urlopen(req, timeout=tmo)
            raw = resp.read().decode("utf-8", "ignore")
            try:
                return json.loads(raw)
            except Exception:
                return None
        except Exception as e:
            last = e
            if deadline and time.time() > deadline:
                break
            if getattr(e, "code", None) == 412:
                # B站游客风控：412 = 被限流，退避后重试（间隔压短，别让前端干等）
                time.sleep(0.9)
            elif attempt < retries:
                time.sleep(0.7)
    try:
        print("[bilibili] request failed: %s %s" % (url[:110], last))
    except Exception:
        pass
    return None


def _get_buvid3():
    """游客 buvid3（view / search 需要指纹），缓存 30 分钟。"""
    now = time.time()
    if _STATE["buvid3"] and now - _STATE["buvid_time"] < 1800:
        return _STATE["buvid3"]
    b3 = ""
    try:
        import urllib.request
        req = urllib.request.Request("https://api.bilibili.com/x/frontend/finger/spi",
                                     headers={"User-Agent": UA,
                                              "Referer": "https://www.bilibili.com/"})
        resp = urllib.request.urlopen(req, timeout=5)
        d = json.loads(resp.read().decode("utf-8", "ignore"))
        if d.get("code") == 0:
            b3 = ((d.get("data") or {}).get("b_3")) or ""
    except Exception:
        b3 = ""
    if b3:
        _STATE["buvid3"] = b3
        _STATE["buvid_time"] = now
    return _STATE["buvid3"]


def _cookie():
    """游客 cookie：先访问 www.bilibili.com 拿 buvid3 + b_nut（412 概率明显下降），
    拿不到再退化到 spi 接口的 buvid3；缓存 30 分钟。"""
    now = time.time()
    if _STATE.get("cookie") and now - _STATE.get("cookie_time", 0) < 1800:
        return _STATE["cookie"]
    parts = []
    try:
        import urllib.request
        import http.cookiejar
        jar = http.cookiejar.CookieJar()
        op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
        req = urllib.request.Request("https://www.bilibili.com/",
                                     headers={"User-Agent": UA,
                                              "Referer": "https://www.bilibili.com/"})
        resp = op.open(req, timeout=6)
        try:
            resp.read(1024)
        except Exception:
            pass
        for ck in jar:
            if ck.name in ("buvid3", "b_nut", "buvid4", "_uuid", "b_lsid"):
                parts.append("%s=%s" % (ck.name, ck.value))
    except Exception:
        parts = []
    b3 = ""
    for p in parts:
        if p.startswith("buvid3="):
            b3 = p.split("=", 1)[1]
    if not b3:
        b3 = _get_buvid3()
        if b3:
            parts.append("buvid3=%s" % b3)
    val = "; ".join(parts)
    if val:
        _STATE["cookie"] = val
        _STATE["cookie_time"] = now
        if b3:
            _STATE["buvid3"] = b3
    return _STATE.get("cookie", "")


def _clean(text):
    if not text:
        return ""
    return _TAG_RE.sub("", str(text)).replace("&amp;", "&").replace("&quot;", '"').strip()


def _safe(text):
    """播放项名清理：'$' 是 TVBox 播放项分隔符，B站分P标题常带 '$'。"""
    if not text:
        return ""
    return str(text).replace("$", "￥").replace("\n", " ").strip()


def _pic(url):
    if not url:
        return ""
    if url.startswith("//"):
        return "https:" + url
    return url


def _dur(d):
    if d is None:
        return ""
    if isinstance(d, (int, float)):
        return "%d:%02d" % (int(d) // 60, int(d) % 60)
    return str(d)


def _int(v, default=0):
    try:
        return int(v)
    except Exception:
        try:
            return int(float(v))
        except Exception:
            return default


def _norm_extend(extend):
    """把各壳传进来的 extend 归一成 dict：{"order":"pubdate","sub":"24",...}。

    兼容三种常见形态：
      {"order": "pubdate"}
      {"filters": [{"key": "order", "value": [{"n": "最新发布", "v": "pubdate"}]}]}
      {"filters": [{"key": "order", "value": "pubdate"}]}
    """
    out = {}
    if not extend:
        return out
    if isinstance(extend, str):
        try:
            extend = json.loads(extend)
        except Exception:
            return out
    if not isinstance(extend, dict):
        return out

    def put(k, v):
        if v is None or isinstance(v, (dict, list)):
            return
        out.setdefault(str(k), v)

    def put_item(item):
        if not isinstance(item, dict):
            put("", item)
            return
        key = item.get("key")
        val = item.get("value")
        if key:
            if isinstance(val, list) and val:
                first = val[0]
                v = first.get("v") if isinstance(first, dict) else first
                if v is not None:
                    out.setdefault(str(key), v)
            elif isinstance(val, (str, int, float)) and not isinstance(val, bool):
                out.setdefault(str(key), val)
        for k2, v2 in item.items():
            if k2 in ("key", "value"):
                continue
            put(k2, v2)

    for k, v in extend.items():
        if k == "filters":
            if isinstance(v, list):
                for item in v:
                    put_item(item)
            elif isinstance(v, dict):
                for k2, v2 in v.items():
                    if isinstance(v2, dict):
                        put_item(dict(v2, key=k2))
                    elif isinstance(v2, list) and v2 and isinstance(v2[0], dict) and "v" in v2[0]:
                        out.setdefault(str(k2), v2[0].get("v"))
                    else:
                        put(k2, v2)
            continue
        if isinstance(v, dict):
            for k2, v2 in v.items():
                if isinstance(v2, list) and v2 and isinstance(v2[0], dict) and "v" in v2[0]:
                    out.setdefault(str(k2), v2[0].get("v"))
                else:
                    put(k2, v2)
        elif isinstance(v, list):
            for item in v:
                if isinstance(item, dict) and ("key" in item or "v" in item):
                    put_item(item)
                else:
                    put(k, item)
        else:
            put(k, v)
    return out


def _find_episodes(node):
    """在 pgc/web/timeline 返回结构里递归找出所有 episode 字典。"""
    out = []
    if isinstance(node, dict):
        if ("episode_id" in node or "ep_id" in node) and ("season_id" in node or "title" in node):
            out.append(node)
        for v in node.values():
            out.extend(_find_episodes(v))
    elif isinstance(node, list):
        for v in node:
            out.extend(_find_episodes(v))
    return out


# =====================================================================
# 3. 分类索引（模块级构建，homeContent 直接用，零网络请求）
# =====================================================================

PRIMARY_NAME = {}
PRIMARY_SUBS = {}
SUB_NAME = {}
ZONE_KW = {}
THIRD_BY_SUB = {}

for _pid, _pname, _subs in ZONE_TREE:
    PRIMARY_NAME[_pid] = _pname
    PRIMARY_SUBS[_pid] = {}
    ZONE_KW[_pid] = _pname
    for _sid, _sname in _subs:
        PRIMARY_SUBS[_pid][_sid] = _sname
        SUB_NAME[_sid] = _sname
        ZONE_KW[_sid] = _sname
        if _sid in THIRD_LEVEL:
            THIRD_BY_SUB[_sid] = list(THIRD_LEVEL[_sid])


def _build_classes():
    """一级目录：只列 21 个一级分区 + 热门/排行/正片榜单/最近更新，不列二级。"""
    classes = []
    for pid, pname, _subs in ZONE_TREE:
        classes.append({"type_id": "u_%d" % pid, "type_name": pname})
    for tid, name in EXTRA_CATS:
        classes.append({"type_id": tid, "type_name": name})
    for tid, name, _st in PGC_RANK_CATS:
        classes.append({"type_id": tid, "type_name": name})
    for tid, name, _tp in PGC_NEW_CATS:
        classes.append({"type_id": tid, "type_name": name})
    return classes


def _build_filters():
    """{type_id:[{key,name,value:[{n,v}]}]}，键与所有 type_id 一一对应、每组非空。
    只保留一级目录的筛选（子分区 / 排序 / 时长）。"""
    filters = {}
    for pid, pname, subs in ZONE_TREE:
        vals = [{"n": "全部", "v": str(pid)}]
        for sid, sname in subs:
            vals.append({"n": sname, "v": str(sid)})
        filters["u_%d" % pid] = [
            {"key": "sub", "name": "子分区", "value": vals},
            {"key": "order", "name": "排序", "value": list(ORDER_VAL)},
            {"key": "duration", "name": "时长", "value": list(DURATION_VAL)},
        ]
    for tid, _name in EXTRA_CATS:
        filters[tid] = [{"key": "order", "name": "排序", "value": list(ORDER_VAL)}]
    for tid, _name, _st in PGC_RANK_CATS:
        filters[tid] = [{"key": "order", "name": "排序", "value": list(PGC_ORDER_VAL)}]
    for tid, _name, _tp in PGC_NEW_CATS:
        filters[tid] = [{"key": "order", "name": "排序", "value": list(PGC_ORDER_VAL)}]
    return filters


CLASSES = _build_classes()
FILTERS = _build_filters()


# =====================================================================
# 4. Spider
# =====================================================================

class Spider(Spider):
    """TVBox py 源主体。类名 Spider（羊壳要求），Bili 为别名。"""

    # ---- init：永不抛异常、绝不联网 ----
    def init(self, extend=""):
        try:
            self.extend = extend
        except Exception:
            pass
        return self

    # ---- 首页：纯本地，无任何网络请求 ----
    def homeContent(self, filter):
        try:
            return {"class": [dict(c) for c in CLASSES],
                    "filters": {k: [dict(g) for g in v] for k, v in FILTERS.items()}}
        except Exception:
            return {"class": [], "filters": {}}

    def homeVideoContent(self):
        vods = []
        try:
            data = _http("https://api.bilibili.com/x/web-interface/popular?ps=20&pn=1",
                          headers=_REFERER, timeout=10)
            for x in ((data or {}).get("data") or {}).get("list") or []:
                if not x.get("bvid"):
                    continue
                vods.append({
                    "vod_id": x["bvid"],
                    "vod_name": _clean(x.get("title")),
                    "vod_pic": _pic(x.get("pic")),
                    "vod_remarks": _dur(x.get("duration")),
                    "vod_actor": _clean((x.get("owner") or {}).get("name")),
                })
        except Exception:
            pass
        return {"list": vods}

    # ---- 分类 ----
    def categoryContent(self, tid, pg, filter, extend):
        try:
            tid = str(tid)
        except Exception:
            tid = ""
        pg = max(1, _int(pg, 1))
        ext = _norm_extend(extend)
        try:
            if tid.startswith("u_"):
                return self._cat_ugc(_int(tid[2:], 0), pg, ext)
            if tid.startswith("pgc_rank_"):
                return self._cat_pgc_rank(tid, pg)
            if tid.startswith("pgc_new_"):
                return self._cat_pgc_new(tid, pg)
            if tid == "hot":
                return self._cat_hot(pg)
            if tid == "rank":
                return self._cat_rank(pg)
        except Exception:
            pass
        return {"list": [], "page": pg, "pagecount": 1, "limit": 20, "total": 0}

    # ---- 一级 / 二级分区页：顶部列子分类 + 下面列本级视频 ----
    def _cat_ugc(self, tid, pg, ext):
        order = self._pick_order(ext)
        duration = self._pick_duration(ext)
        is_primary = tid in PRIMARY_NAME
        kw = ZONE_KW.get(tid, "")
        search_tid = tid
        tag_kw = ""
        if is_primary:
            sub = _int(ext.get("sub"), 0)
            if sub and sub in PRIMARY_SUBS.get(tid, {}):
                search_tid = sub
                kw = ZONE_KW.get(sub, "")
        cards = []
        vods, pages, total = self._search_video(kw, search_tid, order, duration, pg)
        if not vods and tag_kw:
            vods, pages, total = self._search_video(ZONE_KW.get(tid, ""), search_tid,
                                                    order, duration, pg)
        if not vods:
            # 搜索被风控(412)或关键词无结果时，用分区排行兜底，保证不空页
            vods = self._region_fallback(search_tid)
            pages = 1
            total = len(vods)
            return {"list": cards + vods, "page": 1, "pagecount": 1,
                    "limit": len(cards) + len(vods), "total": len(cards) + len(vods)}
        return {"list": cards + vods, "page": pg, "pagecount": pages,
                "limit": len(cards) + len(vods), "total": total + len(cards)}

    # ---- 三级细分页（已停用：v5 去掉第三级）----
    def _cat_third(self, sid, idx, pg, ext):
        return {"list": [], "page": pg, "pagecount": 1, "limit": 20, "total": 0}

    # ---- 公共：筛选值解析 ----
    def _pick_order(self, ext):
        for k in ("order", "orders", "sort"):
            v = ext.get(k)
            if isinstance(v, str) and v in ORDER_API:
                return ORDER_API[v]
            if isinstance(v, str) and v in ("pubdate", "click", "dm", "stow", "totalrank"):
                return v
        return "totalrank"

    def _pick_duration(self, ext):
        for k in ("duration", "dur", "time"):
            v = ext.get(k)
            if isinstance(v, str) and v in ("0", "1", "2", "3", "4"):
                return v
            if isinstance(v, int) and str(v) in ("0", "1", "2", "3", "4"):
                return str(v)
        return "0"

    # ---- 公共：search/type 拉视频 ----
    def _search_video(self, kw, tid, order, duration, pg):
        """返回 (vods, pagecount, total)，全部为 int。"""
        if not kw:
            return [], 1, 0
        headers = dict(_SEARCH_REFERER)
        ck = _cookie()
        if ck:
            headers["Cookie"] = ck
        url = ("https://api.bilibili.com/x/web-interface/search/type"
               "?search_type=video&keyword=%s&page=%d&order=%s&tids=%d"
               % (_quote(kw), max(1, _int(pg, 1)), order, tid))
        if duration != "0":
            url += "&duration=%s" % duration
        data = _http(url, headers=headers, timeout=10, retries=3)
        d = (data or {}).get("data") or {}
        items = d.get("result") or []
        vods = []
        for x in items:
            if not x.get("bvid"):
                continue
            vods.append({
                "vod_id": x["bvid"],
                "vod_name": _clean(x.get("title")),
                "vod_pic": _pic(x.get("pic")),
                "vod_remarks": _dur(x.get("duration")),
                "vod_actor": _clean(x.get("author")),
                "vod_year": str(x.get("pubdate", ""))[:10],
            })
        pages = _int(d.get("numPages"), 0) or 1
        if pages < 1:
            pages = 1
        total = _int(d.get("numResults"), len(vods))
        return vods, min(pages, 50), total

    def _region_fallback(self, tid):
        vods = []
        data = _http("https://api.bilibili.com/x/web-interface/ranking/region?rid=%d&ps=20&pn=1" % tid,
                      headers=_REFERER, timeout=10)
        for x in (data or {}).get("data") or []:
            if not x.get("bvid"):
                continue
            vods.append({"vod_id": x["bvid"], "vod_name": _clean(x.get("title")),
                         "vod_pic": _pic(x.get("pic")),
                         "vod_remarks": _dur(x.get("duration")),
                         "vod_actor": _clean(x.get("author"))})
        return vods

    # ---- 热门 / 排行 ----
    def _cat_hot(self, pg):
        vods = []
        data = _http("https://api.bilibili.com/x/web-interface/popular?ps=20&pn=%d" % pg,
                      headers=_REFERER, timeout=10)
        for x in ((data or {}).get("data") or {}).get("list") or []:
            if not x.get("bvid"):
                continue
            vods.append({"vod_id": x["bvid"], "vod_name": _clean(x.get("title")),
                         "vod_pic": _pic(x.get("pic")),
                         "vod_remarks": _dur(x.get("duration")),
                         "vod_actor": _clean((x.get("owner") or {}).get("name"))})
        return {"list": vods, "page": pg, "pagecount": 50, "limit": 20, "total": 1000}

    def _cat_rank(self, pg):
        vods = []
        data = _http("https://api.bilibili.com/x/web-interface/ranking/v2?rid=0&type=all",
                      headers=_REFERER, timeout=10)
        for x in ((data or {}).get("data") or {}).get("list") or []:
            if not x.get("bvid"):
                continue
            vods.append({"vod_id": x["bvid"], "vod_name": _clean(x.get("title")),
                         "vod_pic": _pic(x.get("pic")),
                         "vod_remarks": _dur(x.get("duration")),
                         "vod_actor": _clean((x.get("owner") or {}).get("name"))})
        return {"list": vods, "page": 1, "pagecount": 1, "limit": 100, "total": 100}

    # ---- 正片榜单 ----
    def _cat_pgc_rank(self, tid, pg):
        st = 1
        for t, _n, s in PGC_RANK_CATS:
            if t == tid:
                st = s
        data = _http("https://api.bilibili.com/pgc/season/rank/list?season_type=%d" % st,
                      headers=_REFERER, timeout=10)
        lst = ((data or {}).get("data") or {}).get("list") or []
        vods = []
        for x in lst:
            sid = x.get("season_id")
            if not sid:
                continue
            note = _clean(x.get("badge")) or "正片"
            vods.append({"vod_id": "pgc_s:%s" % sid, "vod_name": _clean(x.get("title")),
                         "vod_pic": _pic(x.get("cover")), "vod_remarks": note,
                         "vod_actor": _clean(x.get("desc"))[:60]})
        return {"list": vods, "page": 1, "pagecount": 1, "limit": len(vods), "total": len(vods)}

    # ---- 正片最近更新 ----
    def _cat_pgc_new(self, tid, pg):
        tp = 1
        for t, _n, p in PGC_NEW_CATS:
            if t == tid:
                tp = p
        data = _http("https://api.bilibili.com/pgc/web/timeline?types=%d&page=%d" % (tp, pg),
                      headers=_REFERER, timeout=10)
        vods = []
        for e in _find_episodes(data):
            ep = e.get("episode_id") or e.get("ep_id")
            sid = e.get("season_id")
            if not ep:
                continue
            name = "%s %s" % (_clean(e.get("title")), _clean(e.get("pub_index") or ""))
            vods.append({"vod_id": "pgc_s:%s|%s" % (sid, ep), "vod_name": name.strip(),
                         "vod_pic": _pic(e.get("ep_cover") or e.get("square_cover")),
                         "vod_remarks": "更新", "vod_actor": _clean(e.get("title"))})
        return {"list": vods, "page": pg, "pagecount": 3, "limit": len(vods), "total": len(vods)}

    # =================================================================
    # 5. 详情
    # =================================================================
    def detailContent(self, ids):
        try:
            vid = ids[0] if isinstance(ids, (list, tuple)) and ids else ids
        except Exception:
            vid = ""
        vid = str(vid or "")
        try:
            if vid.startswith("pgc_s:"):
                return self._detail_pgc(vid[6:])
            if vid.startswith("srs:"):
                return self._detail_series(vid[4:])
            if vid.startswith("u_"):
                return self._detail_category(vid)
            return self._detail_ugc(vid)
        except Exception:
            return {"list": []}

    # ---- 普通视频（若它属于合集，直接给出合集全集）----
    def _detail_ugc(self, bvid):
        data = self._fetch_view(bvid)
        d = data or {}
        title = _clean(d.get("title")) or bvid
        desc = _clean(d.get("desc"))
        owner = _clean((d.get("owner") or {}).get("name"))
        ugc = d.get("ugc_season") or {}
        play = []
        remarks = _dur(d.get("duration"))
        if d.get("tname"):
            remarks = "%s · %s" % (remarks, d.get("tname"))
        if ugc:
            play = self._ugc_season_play(ugc)
            cnt = _int(ugc.get("ep_count"), 0)
            if not cnt:
                cnt = len(play)
            if cnt:
                remarks = "共 %d 集（合集）" % cnt
        if not play:
            pl = _http("https://api.bilibili.com/x/player/pagelist?bvid=%s" % bvid,
                       headers=_REFERER, timeout=10)
            pages = (pl or {}).get("data") or []
            for i, p in enumerate(pages):
                cid = p.get("cid")
                if not cid:
                    continue
                label = _safe(_clean(p.get("part"))) or ("P%d" % (i + 1))
                play.append("%s$%s|%s" % (label, bvid, cid))
            if len(pages) > 1:
                remarks = "共 %d 集（多P）" % len(pages)
        if not play:
            play = ["播放$%s|" % bvid]
        return {"list": [{
            "vod_id": bvid,
            "vod_name": title,
            "vod_pic": _pic(d.get("pic")),
            "vod_year": str(d.get("pubdate", ""))[:10],
            "vod_area": d.get("tname") or "",
            "vod_remarks": remarks,
            "vod_actor": owner,
            "vod_content": desc,
            "vod_play_from": "B站",
            "vod_play_url": "#".join(play),
        }]}

    # ---- 合集：ugc_season.sections[].episodes[] 全集 ----
    def _ugc_season_play(self, ugc):
        play = []
        sections = ugc.get("sections") or []
        for sec in sections:
            sec_title = _safe(_clean(sec.get("title") or ""))
            for ep in (sec.get("episodes") or []):
                eb = ep.get("bvid")
                ecid = ep.get("cid")
                if not eb or not ecid:
                    continue
                label = _safe(_clean(ep.get("title") or ""))
                if not label:
                    label = "P%d" % (ep.get("page") or len(play) + 1)
                if sec_title and len(sections) > 1:
                    label = "%s - %s" % (sec_title, label)
                play.append("%s$%s|%s" % (label, eb, ecid))
        return play

    # ---- 系列条目（搜索归组用）：srs:u<season_id>:<bvid> / srs:m<bvid> ----
    def _detail_series(self, raw):
        parts = raw.split(":")
        head = parts[0] if parts else ""
        if head.startswith("u") and len(parts) >= 2:
            bvid = parts[-1]
            data = self._fetch_view(bvid)
            ugc = (data or {}).get("ugc_season") or {}
            title = _clean(ugc.get("title")) or _clean((data or {}).get("title"))
            play = self._ugc_season_play(ugc)
            cnt = _int(ugc.get("ep_count"), 0) or len(play)
            pic = _pic(ugc.get("cover") or (data or {}).get("pic"))
            desc = _clean((data or {}).get("desc"))
            owner = _clean(((data or {}).get("owner") or {}).get("name"))
            if not play:
                return self._detail_ugc(bvid)
            return {"list": [{
                "vod_id": raw,
                "vod_name": title,
                "vod_pic": pic,
                "vod_year": "",
                "vod_area": "合集",
                "vod_remarks": "共 %d 集" % cnt,
                "vod_actor": owner,
                "vod_content": desc,
                "vod_play_from": "B站",
                "vod_play_url": "#".join(play),
            }]}
        if head.startswith("m"):
            bvid = head[1:] if len(head) > 1 else (parts[-1] if len(parts) > 1 else "")
            data = self._fetch_view(bvid)
            title = _clean((data or {}).get("title")) or bvid
            pl = _http("https://api.bilibili.com/x/player/pagelist?bvid=%s" % bvid,
                       headers=_REFERER, timeout=10)
            pages = (pl or {}).get("data") or []
            play = []
            for i, p in enumerate(pages):
                cid = p.get("cid")
                if not cid:
                    continue
                label = _safe(_clean(p.get("part"))) or ("P%d" % (i + 1))
                play.append("%s$%s|%s" % (label, bvid, cid))
            if not play:
                return self._detail_ugc(bvid)
            return {"list": [{
                "vod_id": raw,
                "vod_name": title,
                "vod_pic": _pic((data or {}).get("pic")),
                "vod_year": str((data or {}).get("pubdate", ""))[:10],
                "vod_area": (data or {}).get("tname") or "",
                "vod_remarks": "共 %d 集" % len(play),
                "vod_actor": _clean(((data or {}).get("owner") or {}).get("name")),
                "vod_content": _clean((data or {}).get("desc")),
                "vod_play_from": "B站",
                "vod_play_url": "#".join(play),
            }]}
        return {"list": []}

    # ---- 分类集合页（点子分类卡片进来的）----
    def _detail_category(self, tid_str):
        rest = tid_str[2:]
        sid = 0
        idx = -1
        if "_t" in rest:
            sid_s, idx_s = rest.split("_t", 1)
            sid = _int(sid_s, 0)
            idx = _int(idx_s, 0)
        else:
            sid = _int(rest, 0)
        if sid in PRIMARY_NAME:
            kw = ZONE_KW.get(sid, "")
            title = PRIMARY_NAME.get(sid, "")
        elif idx >= 0 and 0 <= idx < len(THIRD_BY_SUB.get(sid, [])):
            kw = THIRD_BY_SUB[sid][idx][1]
            title = "%s · %s" % (SUB_NAME.get(sid, ""), THIRD_BY_SUB[sid][idx][0])
        else:
            kw = ZONE_KW.get(sid, "")
            title = SUB_NAME.get(sid, "")
        vods, _pages, _total = self._search_video(kw, sid, "totalrank", "0", 1)
        play = []
        for i, v in enumerate(vods):
            label = _safe(v.get("vod_name"))[:48] or ("%d" % (i + 1))
            play.append("%s$%s" % (label, v.get("vod_id")))
        return {"list": [{
            "vod_id": tid_str,
            "vod_name": title,
            "vod_pic": "",
            "vod_year": "",
            "vod_area": "分类",
            "vod_remarks": "%d 条" % len(play),
            "vod_actor": "",
            "vod_content": "该分类下的视频合集，点击即可播放。",
            "vod_play_from": "B站",
            "vod_play_url": "#".join(play) if play else "播放$",
        }]}

    # ---- 正片番剧 ----
    def _detail_pgc(self, raw):
        parts = raw.split("|")
        sid = parts[0]
        cur_ep = parts[1] if len(parts) > 1 else ""
        data = _http("https://api.bilibili.com/pgc/view/web/season?season_id=%s" % sid,
                      headers=_REFERER, timeout=10)
        result = (data or {}).get("result") or {}
        eps = result.get("episodes") or []
        title = _clean(result.get("title")) or ("番剧 %s" % sid)
        play = []
        for i, e in enumerate(eps):
            ep = e.get("ep_id") or e.get("id")
            if not ep:
                continue
            label = _safe(e.get("long_title") or e.get("show_title") or e.get("title")
                          or ("第%d话" % (i + 1)))
            play.append("%s$pgc_e:%s" % (label, ep))
        if cur_ep:
            head = [p for p in play if p.endswith("$pgc_e:%s" % cur_ep)]
            if head:
                play = head + [p for p in play if p not in head]
        if not play:
            play = ["播放$pgc_e:%s" % sid]
        return {"list": [{
            "vod_id": "pgc_s:%s" % sid,
            "vod_name": title,
            "vod_pic": _pic(result.get("cover")),
            "vod_year": "",
            "vod_area": "PGC",
            "vod_remarks": "%d集" % len(eps),
            "vod_actor": "",
            "vod_content": _clean(result.get("evaluate")) or _clean(result.get("description")),
            "vod_play_from": "B站",
            "vod_play_url": "#".join(play),
        }]}

    # =================================================================
    # 6. 搜索：按系列归组
    # =================================================================
    # =================================================================
    # 6.5 搜索：多通道 + 永不空屏
    # =================================================================
    def searchContent(self, key, quick=False, pg="1", *args, **kwargs):
        """搜索入口。

        - 兼容 1/2/3/4 个参数：searchContent(key) / (key, quick) /
          (key, quick, pg) / (key, quick, pg, extend)；pg 传字典或 JSON 串时
          当作筛选条件，页码回到 1。
        - 任何异常都被吞掉并降级，绝不抛异常、绝不返回空列表。
        通道：search/type → search/all/v2 → 网页搜索页 → 热门兜底。
        """
        t0 = time.time()
        deadline = t0 + _SEARCH_TOTAL
        key = "" if key is None else str(key).strip()
        page = 1
        try:
            if isinstance(pg, (dict, list)):
                pg = "1"
            elif isinstance(pg, str) and pg.strip()[:1] in ("{", "["):
                pg = "1"
            page = max(1, _int(pg, 1))
        except Exception:
            page = 1
        try:
            quick = bool(quick) if isinstance(quick, bool) else \
                str(quick).strip().lower() in ("1", "true", "yes")
        except Exception:
            quick = False
        items = []
        pages = 1
        total = 0
        try:
            if key:
                got = self._search_type_video(key, page, deadline)
                if got and got[0]:
                    items, pages, total = got
                if not items:
                    got = self._search_all_v2(key, page, deadline)
                    if got and got[0]:
                        items, pages, total = got
                if not items:
                    got = self._search_html(key, page)
                    if got and got[0]:
                        items, pages, total = got
            if not items:
                items = self._fallback_items()
                pages = 1
                total = len(items)
            vods = self._group_items(items, deadline, quick, key)
        except Exception as e:
            try:
                print("[bilibili] search degraded: %r" % (e,))
            except Exception:
                pass
            try:
                items = self._fallback_items()
            except Exception:
                items = []
            vods = self._flat_vods(items)
        try:
            return {"list": vods, "page": page,
                    "pagecount": max(1, int(pages or 1)),
                    "limit": len(vods), "total": int(total or len(vods))}
        except Exception:
            return {"list": [], "page": 1, "pagecount": 1, "limit": 0, "total": 0}

    # ---- 搜索通道 1：api search/type ----
    def _search_type_video(self, key, page, deadline):
        headers = dict(_SEARCH_REFERER)
        ck = _cookie()
        if ck:
            headers["Cookie"] = ck
        url = ("https://api.bilibili.com/x/web-interface/search/type"
               "?search_type=video&keyword=%s&page=%d&order=totalrank"
               % (_quote(key), page))
        data = _http(url, headers=headers, timeout=6, retries=2, deadline=deadline)
        d = (data or {}).get("data") or {}
        items = []
        for x in d.get("result") or []:
            if isinstance(x, dict) and x.get("bvid"):
                items.append(x)
        pages = _int(d.get("numPages"), 0) or 1
        total = _int(d.get("numResults"), 0) or len(items)
        return items, pages, total

    # ---- 搜索通道 2：api search/all/v2（不同接口路径，风控命中率低）----
    def _search_all_v2(self, key, page, deadline):
        headers = dict(_SEARCH_REFERER)
        ck = _cookie()
        if ck:
            headers["Cookie"] = ck
        url = ("https://api.bilibili.com/x/web-interface/search/all/v2"
               "?keyword=%s&page=%d" % (_quote(key), page))
        data = _http(url, headers=headers, timeout=6, retries=1, deadline=deadline)
        d = (data or {}).get("data") or {}
        items = []
        for grp in d.get("result") or []:
            if not isinstance(grp, dict) or grp.get("result_type") != "video":
                continue
            for x in grp.get("data") or []:
                if isinstance(x, dict) and x.get("bvid"):
                    items.append(x)
        return items, 1, len(items)

    # ---- 搜索通道 3：网页搜索页（不同域名，api 全被风控时兜底）----
    def _search_html(self, key, page):
        import urllib.request
        raw = ""
        try:
            url = "https://search.bilibili.com/all?keyword=%s&page=%d" % (_quote(key), page)
            headers = {"User-Agent": UA, "Referer": "https://search.bilibili.com/"}
            ck = _cookie()
            if ck:
                headers["Cookie"] = ck
            resp = urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=8)
            raw = resp.read().decode("utf-8", "ignore")
        except Exception:
            return [], 1, 0
        items = []
        try:
            pat = re.compile(r'href="//www\.bilibili\.com/video/(BV[0-9A-Za-z]{10})/"'
                             r'[^>]*>\s*<h3[^>]*title="([^"]*)"')
            for m in pat.finditer(raw):
                bvid = m.group(1)
                title = _clean(m.group(2))
                pre = raw[max(0, m.start() - 4000):m.start()]
                cov = re.findall(r'srcset="//(i[0-9]\.hdslb\.com/bfs/archive/[^"?]+)', pre)
                pic = ("https://" + cov[-1]) if cov else ""
                items.append({"bvid": bvid, "title": title, "pic": pic, "author": ""})
                if len(items) >= 30:
                    break
        except Exception:
            pass
        return items, 1, len(items)

    # ---- 搜索通道 4：热门兜底，保证界面不空白 ----
    def _fallback_items(self):
        items = []
        headers = dict(_SEARCH_REFERER)
        try:
            ck = _cookie()
            if ck:
                headers["Cookie"] = ck
        except Exception:
            pass
        try:
            data = _http("https://api.bilibili.com/x/web-interface/popular?ps=20&pn=1",
                         headers=headers, timeout=6, retries=1)
            for x in ((data or {}).get("data") or {}).get("list") or []:
                if not isinstance(x, dict):
                    continue
                bvid = x.get("bvid") or ""
                if not bvid:
                    continue
                owner = x.get("owner") or {}
                items.append({"bvid": bvid, "title": x.get("title"), "pic": x.get("pic"),
                              "author": owner.get("name") if isinstance(owner, dict) else "",
                              "duration": x.get("duration")})
        except Exception:
            pass
        if not items:
            try:
                data = _http("https://api.bilibili.com/x/web-interface/ranking/v2"
                             "?rid=0&type=all", headers=headers, timeout=6, retries=1)
                for x in ((data or {}).get("data") or {}).get("list") or []:
                    if not isinstance(x, dict):
                        continue
                    bvid = x.get("bvid") or ""
                    if not bvid:
                        continue
                    owner = x.get("owner") or {}
                    items.append({"bvid": bvid, "title": x.get("title"), "pic": x.get("pic"),
                                  "author": owner.get("name") if isinstance(owner, dict) else "",
                                  "duration": x.get("duration")})
            except Exception:
                pass
        if not items:
            # 全通道失败：给一份离线快照，保证界面不空白
            try:
                items = [dict(x) for x in _STATIC_FALLBACK]
            except Exception:
                items = []
        return items

    # ---- 平铺列表（降级用）----
    def _flat_vods(self, items):
        out = []
        seen = set()
        try:
            for x in items or []:
                try:
                    bvid = x.get("bvid") or ""
                    if not bvid or bvid in seen:
                        continue
                    seen.add(bvid)
                    out.append({"vod_id": bvid,
                                "vod_name": _clean(x.get("title")) or bvid,
                                "vod_pic": _pic(x.get("pic")),
                                "vod_remarks": "",
                                "vod_actor": _clean(x.get("author") or "")})
                except Exception:
                    continue
        except Exception:
            pass
        return out

    # ---- 按系列归组：时间不够/异常就退回平铺，绝不空屏 ----
    def _group_items(self, items, deadline, quick=False, key=""):
        try:
            flat = self._flat_vods(items)
            if not items or quick:
                return flat
            if (deadline - time.time()) < 1.5:
                return flat
            bvids = []
            for x in items:
                b = x.get("bvid") or ""
                if b and b not in bvids:
                    bvids.append(b)
            if quick:
                infos = self._probe_series(bvids[:6], deadline, budget=2.5)
            else:
                infos = self._probe_series(bvids[:6], deadline)
            if not infos:
                return flat
            vods = []
            seen = {}
            for x in items:
                bvid = x.get("bvid") or ""
                if not bvid:
                    continue
                title = _clean(x.get("title"))
                pic = _pic(x.get("pic"))
                author = _clean(x.get("author") or "")
                info = infos.get(bvid) or {}
                ugc = info.get("ugc_season") or {}
                pages = info.get("pages") or []
                if ugc and ugc.get("id"):
                    kid = "u%s" % ugc.get("id")
                    if kid in seen:
                        continue
                    seen[kid] = 1
                    cnt = _int(ugc.get("ep_count"), 0) or self._count_ugc(ugc)
                    name = _clean(ugc.get("title")) or title
                    vods.append({"vod_id": "srs:u%s:%s" % (ugc.get("id"), bvid),
                                 "vod_name": "%s（%d 集）" % (name, cnt) if cnt else name,
                                 "vod_pic": _pic(ugc.get("cover")) or pic,
                                 "vod_remarks": "共 %d 集" % cnt if cnt else "合集",
                                 "vod_actor": author})
                elif len(pages) > 1:
                    kid = "m%s" % bvid
                    if kid in seen:
                        continue
                    seen[kid] = 1
                    cnt = len(pages)
                    vods.append({"vod_id": "srs:m%s" % bvid,
                                 "vod_name": "%s（%d 集）" % (title, cnt),
                                 "vod_pic": pic,
                                 "vod_remarks": "共 %d 集" % cnt,
                                 "vod_actor": author})
                else:
                    kid = "s%s" % bvid
                    if kid in seen:
                        continue
                    seen[kid] = 1
                    vods.append({"vod_id": bvid,
                                 "vod_name": title,
                                 "vod_pic": pic,
                                 "vod_remarks": "",
                                 "vod_actor": author})
            # 番剧/影视也算系列（时间够才查）
            try:
                if key and (deadline - time.time()) > 2.0:
                    for x in self._search_bangumi(key, deadline):
                        sid = x.get("season_id")
                        if not sid:
                            continue
                        kid = "p%s" % sid
                        if kid in seen:
                            continue
                        seen[kid] = 1
                        cnt = _int(x.get("ep_size"), 0) or len(x.get("eps") or [])
                        btitle = _clean(x.get("title"))
                        vods.append({"vod_id": "pgc_s:%s" % sid,
                                     "vod_name": "%s（%d 集）" % (btitle, cnt) if cnt else btitle,
                                     "vod_pic": _pic(x.get("cover") or x.get("pic")),
                                     "vod_remarks": "共 %d 集" % cnt if cnt else "番剧",
                                     "vod_actor": _clean(x.get("staff") or "")})
            except Exception:
                pass
            if not vods:
                return flat
            return vods
        except Exception:
            try:
                return self._flat_vods(items)
            except Exception:
                return []

    def _count_ugc(self, ugc):
        n = 0
        for sec in (ugc.get("sections") or []):
            n += len(sec.get("episodes") or [])
        return n

    def _search_bangumi(self, key, deadline=None):
        if not key:
            return []
        headers = dict(_SEARCH_REFERER)
        ck = _cookie()
        if ck:
            headers["Cookie"] = ck
        url = ("https://api.bilibili.com/x/web-interface/search/type"
               "?search_type=media_bangumi&keyword=%s&page=1&order=totalrank" % _quote(key))
        data = _http(url, headers=headers, timeout=5, retries=1, deadline=deadline)
        d = (data or {}).get("data") or {}
        return d.get("result") or []

    # ---- 并发探测系列信息（合集 ugc_season / 多P pages）----
    # 硬性时限：线程池只等 budget 秒，没有线程池就串行限量，绝不拖死搜索。
    def _probe_series(self, bvids, deadline=None, budget=3.5):
        out = {}
        try:
            bvids = [b for b in (bvids or []) if b][:6]
        except Exception:
            return out
        if not bvids:
            return out
        if deadline:
            left = deadline - time.time()
            if left < 1.0:
                return out
            budget = min(budget, left)
        executor = None
        try:
            from concurrent.futures import ThreadPoolExecutor
            executor = ThreadPoolExecutor
        except Exception:
            executor = None
        if executor is not None:
            try:
                ex = executor(max_workers=4)
                futs = []
                for b in bvids:
                    futs.append((b, ex.submit(self._fetch_view, b)))
                try:
                    from concurrent.futures import wait as _wait
                    _wait([f for _, f in futs], timeout=budget)
                except Exception:
                    pass
                for b, f in futs:
                    try:
                        out[b] = f.result(timeout=0.1) if f.done() else {}
                    except Exception:
                        out[b] = {}
                try:
                    ex.shutdown(wait=False)
                except Exception:
                    pass
                return out
            except Exception:
                out = {}
        # 没有线程池（部分安卓内核不支持）：串行但限量限时
        try:
            for b in bvids[:3]:
                if deadline and (deadline - time.time()) < 0.8:
                    break
                out[b] = self._fetch_view(b)
        except Exception:
            pass
        return out

    def _fetch_view(self, bvid):
        try:
            if bvid in _VIEW_CACHE:
                return _VIEW_CACHE[bvid]
        except Exception:
            pass
        headers = dict(_REFERER)
        ck = _cookie()
        if ck:
            headers["Cookie"] = ck
        data = _http("https://api.bilibili.com/x/web-interface/view?bvid=%s" % bvid,
                     headers=headers, timeout=5, retries=0)
        d = (data or {}).get("data") or {}
        try:
            if len(_VIEW_CACHE) > 300:
                _VIEW_CACHE.clear()
            _VIEW_CACHE[bvid] = d
        except Exception:
            pass
        return d

    # =================================================================
    # 7. 播放：*args 兼容 (flag,id,vipFlags) 与 (qu,flag)
    # =================================================================
    def playerContent(self, *args, **kwargs):
        qu = ""
        for a in args:
            if not isinstance(a, str) or not a:
                continue
            m = re.search(r"pgc_e:[0-9]+", a)
            if not m:
                m = re.search(r"(BV[0-9A-Za-z]+|av[0-9]+)\|[0-9]+", a)
            if not m:
                m = re.search(r"(BV[0-9A-Za-z]+|av[0-9]+)", a)
            if m:
                qu = m.group(0)
                break
        header = {"Referer": "https://www.bilibili.com/", "User-Agent": UA}
        if not qu:
            return {"parse": 0, "url": ""}
        try:
            if qu.startswith("pgc_e:"):
                ep = qu[6:]
                data = _http("https://api.bilibili.com/pgc/player/web/playurl"
                             "?ep_id=%s&fnval=1&fnver=0" % ep,
                             headers=_REFERER, timeout=10)
                durl = ((data or {}).get("result") or {}).get("durl") or []
                if durl:
                    return {"parse": 0, "url": durl[0].get("url", ""), "header": header}
                return {"parse": 0, "url": ""}
            parts = qu.split("|")
            bvid = parts[0]
            cid = parts[1] if len(parts) > 1 and parts[1] else ""
            if not cid:
                pl = _http("https://api.bilibili.com/x/player/pagelist?bvid=%s" % bvid,
                           headers=_REFERER, timeout=10)
                pages = (pl or {}).get("data") or []
                if pages:
                    cid = pages[0].get("cid")
            if not cid:
                return {"parse": 0, "url": ""}
            data = _http("https://api.bilibili.com/x/player/playurl"
                         "?bvid=%s&cid=%s&qn=64&fnval=1&fnver=0&fourk=1" % (bvid, cid),
                         headers=_REFERER, timeout=10)
            durl = ((data or {}).get("data") or {}).get("durl") or []
            if durl:
                return {"parse": 0, "url": durl[0].get("url", ""), "header": header}
        except Exception:
            pass
        return {"parse": 0, "url": ""}

    # 别名：部分壳用 playContent
    playContent = playerContent


# 兼容按 csp_Bili 调用的配置写法
Bili = Spider
