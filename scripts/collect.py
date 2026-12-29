#!/usr/bin/env python3
"""AI 硬件统一采集：发现新产品 + 跟踪已有产品 + 生成舆论洞察。

轨道 A（新产品发现，筛）：
  抓核心媒体 RSS + Google News 宽关键词 + 众筹平台（Kickstarter/Indiegogo）
  → 关键词粗筛 → DeepSeek 识别新产品并打标（含价格、介绍）

轨道 B（已有产品跟踪，搜）：
  对每个已收录产品，用 Google News 搜「产品名 + 品牌」→ DeepSeek 生成新闻 + 状态检测

轨道 C（舆论洞察）：
  对每个有新闻的产品，DeepSeek 总结其舆论动向，写入 product.insight

用法：
  python scripts/collect.py            # 正常采集并写回
  python scripts/collect.py --dry-run  # 只打印，不写文件
"""

import hashlib
import json
import os
import re
import sys
import time
from datetime import datetime, timezone, timedelta
from urllib.parse import quote, urlparse

import feedparser
import requests

API_URL = "https://api.deepseek.com/chat/completions"
MODEL = "deepseek-chat"
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PRODUCTS_PATH = os.path.join(BASE_DIR, "..", "src", "data", "products.json")
NEWS_PATH = os.path.join(BASE_DIR, "..", "src", "data", "news.json")
META_PATH = os.path.join(BASE_DIR, "..", "src", "data", "meta.json")
SEEN_LINKS_PATH = os.path.join(BASE_DIR, "..", "src", "data", "seen_links.json")

# ---------------- 数据源 ----------------

# Google News RSS 构造（也用于 site: 搜索替代失效的官方 RSS）
def _gn(query, hl="en-US", gl="US", ceid="US:en"):
    return f"https://news.google.com/rss/search?q={quote(query)}&hl={hl}&gl={gl}&ceid={ceid}"

# 核心媒体 RSS（轨道 A：全量抓后筛）
# 注：36氪、机器之心、极客公园、雷科技、智东西的官方 RSS 已失效，改用 Google News 的 site: 搜索
MEDIA_RSS = [
    # —— 国外（RSS 直抓）——
    ("The Verge", "https://www.theverge.com/rss/index.xml"),
    ("TechCrunch", "https://techcrunch.com/feed/"),
    ("Engadget", "https://www.engadget.com/rss.xml"),
    ("9to5Mac", "https://9to5mac.com/feed/"),
    ("9to5Google", "https://9to5google.com/feed/"),
    ("XDA", "https://www.xda-developers.com/feed/"),
    ("Wired", "https://www.wired.com/feed/rss"),
    ("Ars Technica", "https://feeds.arstechnica.com/arstechnica/index"),
    ("CNET", "https://www.cnet.com/rss/news/"),
    ("Digital Trends", "https://www.digitaltrends.com/feed/"),
    ("TechRadar", "https://www.techradar.com/feeds.xml"),
    ("Tom's Guide", "https://www.tomsguide.com/feeds.xml"),
    ("Tom's Hardware", "https://www.tomshardware.com/feeds/all"),
    ("Android Authority", "https://www.androidauthority.com/feed/"),
    ("Android Central", "https://www.androidcentral.com/feeds.xml"),
    ("MacRumors", "https://feeds.macrumors.com/MacRumors-All"),
    ("ZDNet", "https://www.zdnet.com/news/rss.xml"),
    ("VentureBeat", "https://venturebeat.com/feed/"),
    ("Gizmodo", "https://gizmodo.com/rss"),
    ("Mashable", "https://mashable.com/feed"),
    ("SlashGear", "https://www.slashgear.com/feed/"),
    ("PhoneArena", "https://www.phonearena.com/feed"),
    ("Hackaday", "https://hackaday.com/blog/feed/"),
    ("Liliputing", "https://liliputing.com/feed/"),
    ("The Information", "https://www.theinformation.com/feed"),
    # —— 国内（RSS 直抓）——
    ("爱范儿", "https://www.ifanr.com/feed"),
    ("量子位", "https://www.qbitai.com/feed"),
    ("IT之家", "https://www.ithome.com/rss/"),
    ("雷峰网", "https://www.leiphone.com/feed"),
    ("钛媒体", "https://www.tmtpost.com/rss.xml"),
    ("少数派", "https://sspai.com/feed"),
    ("InfoQ", "https://www.infoq.cn/feed"),
    # —— 国内（RSS 失效，改用 Google News site: 搜索）——
    ("36氪", _gn("site:36kr.com AI 硬件 OR 智能眼镜 OR AI 耳机", "zh-CN", "CN", "CN:zh-Hans")),
    ("机器之心", _gn("site:jiqizhixin.com AI 硬件 OR 具身智能 OR 可穿戴", "zh-CN", "CN", "CN:zh-Hans")),
    ("极客公园", _gn("site:geekpark.net AI 硬件 OR AI 眼镜 OR AI 耳机", "zh-CN", "CN", "CN:zh-Hans")),
    ("雷科技", _gn("site:leikeji.com AI OR 智能硬件 OR 可穿戴", "zh-CN", "CN", "CN:zh-Hans")),
    ("智东西", _gn("site:zhidx.com AI OR 智能硬件", "zh-CN", "CN", "CN:zh-Hans")),
]

DISCOVERY_QUERIES = [
    ("AI hardware", "en-US", "US", "US:en"),
    ("AI smart glasses", "en-US", "US", "US:en"),
    ("AI earbuds", "en-US", "US", "US:en"),
    ("AI smart ring", "en-US", "US", "US:en"),
    ("AI companion robot", "en-US", "US", "US:en"),
    ("AI wearable", "en-US", "US", "US:en"),
    ("AI 眼镜", "zh-CN", "CN", "CN:zh-Hans"),
    ("AI 耳机", "zh-CN", "CN", "CN:zh-Hans"),
    ("智能戒指", "zh-CN", "CN", "CN:zh-Hans"),
    ("AI 机器人", "zh-CN", "CN", "CN:zh-Hans"),
    ("AI 硬件", "zh-CN", "CN", "CN:zh-Hans"),
    ("AI recorder", "en-US", "US", "US:en"),
    ("AI translator", "en-US", "US", "US:en"),
    ("AI toy", "en-US", "US", "US:en"),
    ("AI pendant", "en-US", "US", "US:en"),
    ("AI 录音", "zh-CN", "CN", "CN:zh-Hans"),
    ("AI 翻译机", "zh-CN", "CN", "CN:zh-Hans"),
    ("AI 玩具", "zh-CN", "CN", "CN:zh-Hans"),
    ("AI 陪伴", "zh-CN", "CN", "CN:zh-Hans"),
]

# 众筹平台（轨道 A：概念/新产品）
# 注意：Kickstarter/Indiegogo 的官方 RSS 和 API 都被 Cloudflare 拦截（403），
# 只能通过 Google News site: 搜索间接抓（被媒体报道过的众筹项目）。
# 用宽泛词「AI/GPT/LLM」而非固定品类词，避免漏掉眼镜/戒指之外的 AI 新品
# （美甲机、NAS、桌面 CNC、AI 掌机等）；when:30d 配合每 6 小时采集，近 30 天一般 <100 条能取全。
CROWDFUNDING_RSS = [
    ("Kickstarter", _gn("site:kickstarter.com AI OR GPT OR LLM when:30d", "en-US", "US", "US:en")),
    ("Indiegogo", _gn("site:indiegogo.com AI OR GPT OR LLM when:30d", "en-US", "US", "US:en")),
]

AI_TERMS = ["ai", "artificial intelligence", "smart", "intelligent", "gpt", "llm", "大模型", "智能", "智慧"]
HARDWARE_TERMS = [
    "glass", "earbud", "headphone", "ring", "robot", "wearable", "pendant",
    "recorder", "translat", "companion", "watch", "band", "speaker", "toy",
    "眼镜", "耳机", "戒指", "机器人", "可穿戴", "挂件", "翻译", "录音",
    "陪伴", "音箱", "手表", "手环", "玩具", "头显", "胸针",
]

# ---------------- Prompt ----------------

DISCOVER_SYSTEM = (
    "你是 AI 硬件产品编辑。判断一条新闻是否介绍了一个「消费级 AI 硬件产品」，"
    "并提取/打标产品信息。\n"
    "消费级 AI 硬件指：AI 眼镜、AI 耳机、智能戒指、AI 录音笔/转录设备、AI 翻译设备、"
    "AI 挂件/随身助手、AI 陪伴机器人、AI 玩具/教育、AI 手表/手环、AI 音箱等。\n"
    "明确排除：汽车/自动驾驶、纯软件/大模型、传统手机/PC/平板、芯片、服务器、"
    "VR/MR 头显（Apple Vision Pro、Meta Quest 等）、"
    "没有 AI 功能的纯 AR 观影/投屏眼镜（BirdBath 巨幕眼镜，如 XREAL Air、Rokid Max、雷鸟 Air、魅族 StarV View）、"
    "普通蓝牙耳机、普通智能手表。\n"
    "硬标准：产品必须真的具备 AI 能力（接入大模型/语音助手、摄像头多模态识别、AI 转写翻译、AI 健康/教练、AI 陪伴等）。\n"
    "重要：必须是「具体产品」——有明确的品牌/厂商和具体型号/系列名（如「钉钉 DingTalk A1」「Ray-Ban Meta 智能眼镜」），"
    "不能用「XX 公司 AI 助理硬件」「XX 智能眼镜」这类描述性叫法；新闻没给出具体产品型号就 relevant=false。"
    "如果新闻只是泛泛讨论一类产品（如「AI 陪伴机器人兴起」「AI 录音耳机盘点」）"
    "而没有具体品牌和产品名，relevant 应为 false。\n"
    "价格、发布日期只能提取新闻中明确提到的信息，禁止凭记忆编造，未提及就留空。\n"
    "只输出 JSON（不要 markdown 代码块、不要解释），格式：\n"
    '{"relevant": true/false, "name": "产品名", "model": "型号/版本（无明显型号则填产品名）", '
    '"developer": "开发者/公司", "developer_type": "platform|consumer|venture|indie", '
    '"product_type": "glasses|earbuds|recorder|translator|ring|pendant|robot|toy|wearable|other", '
    '"status": "released|concept", "release_date": "产品发布时间（如 2024、2024-06，新闻未提及则空）", "price": "价格（如 $199、¥1199，未提及则填空）", '
    '"summary": "一句话产品简介（40-60字）", "description": "4-5 段完整中文介绍，段落之间用 \\n\\n 分隔：背景与定位、形态与设计、核心功能与技术亮点、使用场景与体验、市场表现与评价（每段 80-140 字）", '
    '"website": "官网 URL 或空"}\n'
    "developer_type：platform=模型/平台大厂(OpenAI/字节/百度/阿里/Google/讯飞/Meta)，"
    "consumer=消费电子/硬件厂商(苹果/三星/小米/华为/索尼/Anker/韶音/漫步者)，"
    "venture=AI明星创业公司(知名创始人/大额融资)，indie=独立新锐/众筹起家。\n"
    "status：released=已发布/在售，concept=概念/原型/众筹中。"
)

TRACK_SYSTEM = (
    "你是 AI 硬件资讯编辑。给定一条新闻和一个产品（名称+品牌），判断新闻是否是该产品的动态。\n"
    "只输出 JSON（不要 markdown 代码块），格式：\n"
    '{"relevant": true/false, "title_zh": "中文标题", "summary_zh": "一句话中文摘要", '
    '"type": "发布|评测|融资|收购|采访|舆论|更新", '
    '"official_name": "如果新闻里出现了该产品的官方正式名称/型号，填该名称；否则空字符串"}\n'
    "如果新闻与该产品无关，relevant 为 false。"
)

ALIAS_SYSTEM = (
    "你是 AI 硬件产品检索专家。给定一个用描述性名称命名的 AI 硬件占位条目，"
    "生成用于搜索其后续动态/官方名称的关键词。\n"
    "只输出 JSON（不要 markdown 代码块），格式：\n"
    '{"aliases": ["关键词1", "关键词2"]}\n'
    "要求 2-5 个：包含「品牌 + 可能的官方型号/英文名」（不确定就只写「品牌 + AI 硬件」类泛词）、中英文写法；不要编造不存在的型号。"
)

INSIGHT_SYSTEM = (
    "你是 AI 硬件分析师。给定一个产品及其近期新闻，总结舆论动向。\n"
    "只输出 JSON（不要 markdown 代码块），格式：\n"
    '{"sentiment": "偏正面|偏负面|中性|争议", "summary": "2-3 句舆论总结，概括评价、争议点和趋势"}'
)

PRICE_SYSTEM = (
    "你是 AI 硬件价格分析师。给定一个产品和几条相关新闻，提取该产品的售价。\n"
    "只输出 JSON（不要 markdown 代码块），格式：\n"
    '{"price": "价格（含货币符号，如 $299、¥1199；找不到则空字符串）"}'
)

WEBSITE_SYSTEM = (
    "你是 AI 硬件产品专家。给出一批产品，输出每个产品的官网或商品购买链接。\n"
    "只输出 JSON 数组（不要 markdown），每个元素：\n"
    '{"name":"产品名","website":"官网 URL（只输出你确定存在的，如 https://www.example.com；不确定则空字符串）"}\n'
    "只输出真实存在的官网域名，不要编造。"
)

WEBSITE_SEARCH_SYSTEM = (
    "你是 AI 硬件产品专家。给定一个产品和几条搜索结果，提取该产品的官网或商品链接。\n"
    "如果搜索结果能推断出官网（如新闻提到官网域名），用之；否则结合你的知识输出你确定存在的官网；"
    "都不确定则空字符串。\n"
    "只输出 JSON（不要 markdown），格式：\n"
    '{"website": "官网 URL（如 https://www.example.com，不确定则空字符串）"}'
)

BACKFILL_SYSTEM = (
    "你是 AI 硬件产品库专家。列出你已知的消费级 AI 硬件产品（2023 年至今）。\n"
    "只输出 JSON 数组（不要 markdown 代码块、不要解释），每个元素：\n"
    '{"name":"产品名","developer":"开发者/公司","developer_type":"platform|consumer|venture|indie",'
    '"product_type":"glasses|earbuds|recorder|translator|ring|pendant|robot|toy|wearable|other",'
    '"status":"released|concept","release_date":"发布年份或日期（如 2024、2024-06，不确定则空）",'
    '"price":"价格（如 $199、¥999，未提及则空）","summary":"一句话简介"}\n'
    "developer_type：platform=模型/平台大厂(OpenAI/字节/百度/阿里/Google/讯飞/Meta)，"
    "consumer=消费电子/硬件厂商(苹果/三星/小米/华为/索尼/Anker/韶音/漫步者)，"
    "venture=AI明星创业公司(知名创始人/大额融资)，indie=独立新锐/众筹起家。\n"
    "硬标准：只列「具备明确 AI 能力」的产品（接入大模型/语音助手/摄像头多模态识别/AI 转写翻译/AI 健康/陪伴等）；"
    "排除纯 AR 观影/投屏眼镜（如雷鸟 Air、XREAL Air、Rokid Max、魅族 StarV View）、普通蓝牙耳机、普通智能手表、VR 头显。\n"
    "产品名必须具体到官方型号/系列名（如「小米 AI 眼镜」「讯飞 SR702」「索尼 ICD-TX660」），严禁「品牌+品类」式泛称。\n"
    "严禁以下编造模式：① 给同一品牌按品类批量凑数（如「OpenAI AI 耳机/录音/玩具/翻译」各一个、日期价格全相同）；"
    "② 给同一型号编造连续代际（如「ICD-TX660F1/F2/…/F20」「学习机 1代/2代/3代」）；③ 统一日期统一价格的模板化批量输出；"
    "④ 给同一产品编造「教育版/海外版/消费版/充电盒AI版」等版本变体后缀凑数（如「Loona 教育版」「Rokid 海外版」）——只有官方确实存在的版本型号（如「Xiaomi Smart Band 8 Pro」）才算，拿不准就不列。\n"
    "价格与日期不确定就留空，不要编造。只列真实存在、有据可查的产品，宁可少列也不要凑数。"
)


# ---------------- 工具函数 ----------------

def normalize(s):
    """规范化字符串用于去重：小写、去掉空格和标点，保留中英文和数字"""
    return re.sub(r"[\s\-_()（）【】\[\]·.、,，:：/]+", "", (s or "").lower())


# 品牌中英文归一化表：标准名 → 别名（中英文/简称，全部归一到标准名）。
# 用途：去重前把「华为/Huawei」「科大讯飞/iFlytek/讯飞」这类写法归一，
# 避免同一个产品因品牌中英文写法不同而漏判（backfill 与 discover 两条轨道品牌写法不一致）。
# 只做「同一品牌的语言/简称归一」，不做子品牌归母（redmi→小米、soundcore→安克 不归，防误判）。
BRAND_ALIASES = {
    "华为": ["huawei"],
    "小米": ["xiaomi"],
    "三星": ["samsung"],
    "苹果": ["apple"],
    "索尼": ["sony"],
    "谷歌": ["google"],
    "科大讯飞": ["iflytek", "讯飞"],
    "字节跳动": ["bytedance", "字节"],
    "阿里巴巴": ["alibaba", "阿里", "千问", "qwen", "通义"],
    "百度": ["baidu", "小度", "文心"],
    "腾讯": ["tencent"],
    "网易": ["netease", "有道", "youdao"],
    "亚马逊": ["amazon"],
    "微软": ["microsoft"],
    "安克": ["anker", "安克创新"],
    "韶音": ["shokz", "aftershokz"],
    "漫步者": ["edifier"],
    "时空壶": ["timekettle"],
    "雷鸟": ["rayneo", "thunderbird"],
    "摩托罗拉": ["motorola", "moto"],
    "联想": ["lenovo"],
    "魅族": ["meizu"],
    "荣耀": ["honor"],
    "一加": ["oneplus"],
    "真我": ["realme"],
    "努比亚": ["nubia"],
}


def canonical_developer(developer):
    """把品牌写法归一到标准名（华为/Huawei→华为），用于去重前比较。未命中则原样返回。"""
    d = (developer or "").strip()
    if not d:
        return ""
    nd = normalize(d)
    for std, aliases in BRAND_ALIASES.items():
        for a in [std] + list(aliases):
            na = normalize(a)
            if not na:
                continue
            # 精确匹配，或 developer 以该品牌开头（处理「小米（Xiaomi）」「Meta × EssilorLuxottica」）
            if nd == na or (len(na) >= 2 and nd.startswith(na)):
                return std
    return d


def slugify(name):
    """生成 URL slug：小写，连续非字母数字（含中文/空格/标点）压成一个连字符，去首尾"""
    return re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")


def is_chinese(s):
    return any("一" <= ch <= "鿿" for ch in (s or ""))


def norm_release_date(s):
    """规范化发布日期为 YYYY-MM-DD（缺月补 01，缺日补 01）"""
    s = (s or "").strip()
    if re.match(r"^\d{4}-\d{2}-\d{2}$", s):
        return s
    if re.match(r"^\d{4}-\d{2}$", s):
        return s + "-01"
    if re.match(r"^\d{4}$", s):
        return s + "-01-01"
    return ""


# 写入前质量校验：过滤传闻、无品牌、泛称
RUMOR_HINTS = ["传闻", "据传", "爆料", "疑似", "rumor", "reportedly", "或推出", "或将"]
GENERIC_CATEGORY_HINTS = [
    "智能眼镜", "ai眼镜", "ai耳机", "智能戒指", "ai戒指", "录音耳机", "翻译机",
    "陪伴机器人", "ai挂件", "随身设备", "ai硬件", "智能手环", "智能手表", "词典笔",
    "玩具", "学习机", "故事机", "闹钟", "早教机", "儿童手表", "学伴机", "随身助手",
    "录音笔", "录音卡", "录音豆", "翻译", "耳机", "眼镜", "戒指", "手表", "手环",
    "挂件", "机器人", "音箱", "鼠标",
    # 子品牌/助手词（去掉不影响具体型号判断）
    "小度", "天猫精灵", "豆包", "夸克", "小爱", "星火", "文心", "通义", "混元", "讯飞", "iflytek",
]

VALID_PRODUCT_TYPES = {
    "glasses", "earbuds", "recorder", "translator", "ring", "pendant", "robot", "toy", "wearable", "other",
}
VALID_DEVELOPER_TYPES = {"platform", "consumer", "venture", "indie"}


def validate_product(name, developer, product_type, developer_type, summary=""):
    """校验产品是否可信的具体产品，返回 (ok, reason)"""
    name = (name or "").strip()
    developer = (developer or "").strip()
    # 1. 缺名称或品牌
    if not name or not developer:
        return False, "缺名称或品牌"
    # 2. 传闻
    low = name.lower()
    if any(w in low for w in RUMOR_HINTS):
        return False, "传闻"
    # 2.5 非 AI 硬件：纯 AR 观影/投屏眼镜、VR/MR 头显
    if re.search(r"观影|巨幕|投屏|头显|birdbath|vision\s*pro|quest|虚拟现实|(?<![a-z])vr(?![a-z])|(?<![a-z])mr(?![a-z])", low):
        return False, "非 AI 硬件（AR/VR 观影类）"
    # 2.5b 描述里只有观影/投屏、提不到任何 AI 能力
    if summary and re.search(r"观影|巨幕|投屏", summary) and not re.search(
            r"AI|智能|语音|助手|模型|翻译|识别", summary, re.I):
        return False, "非 AI 硬件（观影/投屏类）"
    # 2.6 描述性泛称名：以「硬件/设备/产品/方案」结尾（如「钉钉AI助理硬件」）
    if re.search(r"(硬件|设备|产品|方案)$", name):
        return False, "泛称（描述性名称）"
    # 2.7 描述性名称含「的」（如「带摄像头的AI耳机」）
    if "的" in name:
        return False, "泛称（描述性名称）"
    # 2.8 代际编号编造：型号带 F1~F20 / 第N代 / N代 等批量代际后缀
    if re.search(r"f\d{1,2}$", low) or re.search(r"第[一二三四五六七八九十\d]+代", name) or re.search(r"[2-9]\s*代$", name):
        return False, "代际编号编造"
    # 3. 无品牌（developer 是"未知/未披露"等）
    if any(w in developer for w in ("未知", "未披露", "Unknown", "未提及")):
        return False, "无品牌"
    # 4. 泛称：name 去掉品类词后只剩品牌名本身 / 纯品类词
    stripped = name
    for w in GENERIC_CATEGORY_HINTS:
        stripped = stripped.lower().replace(w, "")
    # 去掉常见连接词和空格
    stripped = re.sub(r"[\s\-_()（）【】\[\]·.、,，:：/]", "", stripped)
    if len(stripped) <= 1:
        return False, "泛称（纯品类词）"
    # 注：「品牌+品类」泛称（如「小米AI玩具」「影目科技智能眼镜」）不在此硬拦——因为「小米AI眼镜」「Vilo智能戒指」
    # 「讯飞翻译机4.0」这类品牌+品类命名也是真实官方名，硬拦会误杀；这类问题由 audit.py 定期扫描提示、人工判断。
    # 5. 字段合法性
    if product_type not in VALID_PRODUCT_TYPES:
        return False, f"非法产品类型 {product_type}"
    if developer_type not in VALID_DEVELOPER_TYPES:
        return False, f"非法开发者类型 {developer_type}"
    return True, ""


# 同款判定：品牌完全相同 + 型号信号相同 → 视为同一产品。
# 原则「宁漏勿误」：只判高置信的同款，纯中文品类词（录音卡/词典笔/学习机）不做自动合并，
# 因为「科大讯飞 AI 录音卡」vs「讯飞 AI 录音笔」这类是不同产品，型号信号缺失时不冒进。
_MODEL_STOPWORDS = {"ai", "smart", "open", "source", "opensource", "diy", "智能", "语音"}


def _model_signal(name, developer):
    """提取英文/数字型号信号（须含字母才有效），用于可靠同款判定；无则返回空字符串"""
    s = normalize(name)
    dev = normalize(developer)
    if dev and dev in s:
        s = s.replace(dev, "", 1)
    parts = re.findall(r"[a-z]+|\d+", s)
    parts = [p for p in parts if p not in _MODEL_STOPWORDS]
    joined = "".join(parts)
    # 纯数字（如「2」「40」）区分度不足，可能只是品类词里的代际数字，不可靠
    if not re.search(r"[a-z]", joined):
        return ""
    return joined


def find_duplicate_product(name, developer, product_type, products):
    """在现有产品里找疑似同款（同产品不同写法），返回已有产品；没有返回 None。

    判定顺序（宁漏勿误）：
    1. 品牌完全相同 + 名字完全相同 → 同款
    2. 品牌完全相同 + 一方名字就是另一方品牌（Friend vs Friend 吊坠）→ 同款
    3. 品牌完全相同 + 英文/数字型号信号相同（HeyPCB Aura vs Aura 开源智能戒指）→ 同款
    品牌不同（科大讯飞 vs 讯飞、小米 vs 小度）或型号信号缺失（纯中文品类词）→ 不自动合并，
    交给 audit 软提示 + 人工兜底。
    """
    dev = canonical_developer(developer)
    nn = normalize(name)
    sig = _model_signal(name, developer)
    for p in products:
        if p.get("productType") != product_type:
            continue
        pdev = canonical_developer(p.get("developer", ""))
        pn = normalize(p.get("name", ""))
        # 品牌（归一化后）都已知且不同 → 绝不判重（防「小米AI眼镜」vs「小度AI眼镜」误判）
        if dev and pdev and dev != pdev:
            continue
        # 完全同名
        if nn == pn:
            return p
        # 一方名字就是另一方品牌（Friend vs Friend 吊坠）
        if (pn and pn == dev) or (nn and nn == pdev):
            return p
        # 英文/数字型号信号相同（HeyPCB Aura vs Aura 开源智能戒指）
        psig = _model_signal(p.get("name", ""), p.get("developer", ""))
        if sig and psig and sig == psig:
            return p
    return None


def product_search_query(p):
    """产品跟踪的搜索词；占位条目（placeholder）带上 aliases 做 OR 查询"""
    dev = (p.get("developer") or "").strip()
    aliases = p.get("aliases") or []
    if aliases:
        terms = []
        for a in [p.get("name", "")] + list(aliases):
            base = a if (dev and dev.lower() in a.lower()) else f"{dev} {a}".strip()
            if base:
                terms.append(f'"{base}"')
        return " OR ".join(terms)
    return f"{dev} {p.get('name', '')}".strip()


def looks_like_placeholder(name):
    """名字是不是描述性占位名（没具体型号），如「OpenAI 与 Jony Ive 合作设备」「XX 随身设备」"""
    name = name or ""
    if not name.strip():
        return True
    return bool(re.search(r"的|设备|硬件|合作|概念|传闻|未命名|首款|新品|产品$|方案$", name))


def is_placeholder(p):
    return bool(p.get("placeholder")) or looks_like_placeholder(p.get("name", ""))


def find_placeholder_match(name, developer, products):
    """新发现的产品名是否就是某个占位条目（用 aliases 匹配），是则返回该条目"""
    n = normalize(name)
    dn = canonical_developer(developer)
    for p in products:
        if not is_placeholder(p):
            continue
        pd = canonical_developer(p.get("developer", ""))
        if dn and pd and dn != pd:
            continue
        for a in list(p.get("aliases") or []) + [p.get("name", "")]:
            an = normalize(a)
            if an and (an in n or n in an):
                return p
    return None


def strip_html(s):
    """去掉 HTML 标签与常见实体，返回纯文本（Google News RSS 的 title/summary 常带 <a> 等标签，且可能被截断成不完整标签）"""
    s = s or ""
    s = re.sub(r"<[^>]*>", "", s)  # 去掉完整标签
    if "<" in s:                    # 残留被截断的不完整标签，只保留 < 之前的内容
        s = s.split("<")[0]
    s = (s.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
          .replace("&quot;", '"').replace("&#39;", "'").replace("&nbsp;", " "))
    return s.strip()


def clean_date(entry):
    t = entry.get("published_parsed") or entry.get("updated_parsed")
    if t:
        return time.strftime("%Y-%m-%d", t)
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _dkey(d):
    """把 releaseDate（如 '2026-09-17' / '2024' / ''）转成可比较的整数，用于排序"""
    m = re.match(r"(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?", (d or "").strip())
    if not m:
        return 0
    return int(m.group(1)) * 10000 + int(m.group(2) or 1) * 100 + int(m.group(3) or 1)


def entry_source(entry, fallback):
    src = entry.get("source")
    if src:
        title = src.get("title") if isinstance(src, dict) else getattr(src, "title", None)
        if title:
            return title
    return fallback


def call_deepseek(messages, temperature=0.2):
    resp = requests.post(
        API_URL,
        headers={
            "Authorization": f"Bearer {os.environ['DEEPSEEK_API_KEY']}",
            "Content-Type": "application/json",
        },
        json={"model": MODEL, "messages": messages, "temperature": temperature},
        timeout=90,
    )
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"]


def parse_json(content):
    content = (content or "").strip()
    m = re.search(r"\{.*\}", content, re.S)
    return json.loads(m.group(0) if m else content)


def parse_json_array(content):
    content = (content or "").strip()
    m = re.search(r"\[.*\]", content, re.S)
    return json.loads(m.group(0) if m else content)


def is_ai_hardware(title, summary):
    text = f"{title} {summary}".lower()
    return any(k in text for k in AI_TERMS) and any(k in text for k in HARDWARE_TERMS)


def fetch_entries(rss_sources, per_source=8):
    """抓取多个 RSS 源，返回 [{source,title,summary,link,date}]"""
    entries = []
    for source_name, url in rss_sources:
        try:
            feed = feedparser.parse(url)
        except Exception as e:
            print(f"  [warn] 抓取失败 {source_name}: {e}")
            continue
        for entry in feed.entries[:per_source]:
            link = entry.get("link", "")
            if not link:
                continue
            entries.append({
                "source": entry_source(entry, source_name),
                "title": strip_html(entry.get("title", "")),
                "summary": strip_html(entry.get("summary", "") or "")[:1500],
                "link": link,
                "date": clean_date(entry),
            })
    return entries


# ---------------- 轨道 A：发现新产品 ----------------

def discover_products(products, news, seen_models, product_slugs, dry_run):
    existing_urls = {n.get("url", "") for n in news}
    # 已处理过的链接（避免近 1 年查询每轮重复调 DeepSeek）
    try:
        seen_links = set(json.load(open(SEEN_LINKS_PATH, encoding="utf-8")))
    except Exception:
        seen_links = set()
    existing_urls |= seen_links

    # 数据源：媒体 RSS（最新）+ 媒体 site: 搜索（近一年）+ Google News 宽关键词 + 众筹
    sources = list(MEDIA_RSS)
    # 为每个 RSS 直抓的媒体，额外加 Google News site: 搜索（when:1y）覆盖近一年历史
    # （RSS 只含最新几十条，近一年历史靠 site: 搜索补）
    CN_DOMAINS = {"ifanr.com", "qbitai.com", "ithome.com", "leiphone.com", "tmtpost.com",
                  "sspai.com", "infoq.cn", "geekpark.net", "36kr.com", "jiqizhixin.com",
                  "leikeji.com", "zhidx.com"}
    for name, url in MEDIA_RSS:
        if "news.google.com" in url:
            continue  # 已经是 site: 搜索
        domain = urlparse(url).netloc.replace("www.", "")
        if not domain:
            continue
        if domain in CN_DOMAINS:
            sources.append((f"{name} 1y", _gn(f"site:{domain} AI OR 智能 OR 可穿戴 when:1y",
                                              "zh-CN", "CN", "CN:zh-Hans")))
        else:
            sources.append((f"{name} 1y", _gn(f"site:{domain} AI OR smart OR wearable when:1y",
                                              "en-US", "US", "US:en")))
    for name, hl, gl, ceid in DISCOVERY_QUERIES:
        sources.append((f"GN:{name}", _gn(name, hl, gl, ceid)))
        sources.append((f"GN:{name} 1y", _gn(f"{name} when:1y", hl, gl, ceid)))
    sources += CROWDFUNDING_RSS

    entries = fetch_entries(sources, per_source=50)
    all_cands = [
        e for e in entries
        if e["link"] not in existing_urls and is_ai_hardware(e["title"], e["summary"])
    ]
    # 众筹条目优先保留（否则会被媒体新闻占满 30 条上限挤掉）
    crowd, others = [], []
    for e in all_cands:
        if e["source"].lower().startswith(("kickstarter", "indiegogo")):
            crowd.append(e)
        else:
            others.append(e)
    candidates = crowd[:25] + others[:75]
    # 同一条目可能被多个查询命中，按标题去重
    seen_titles = set()
    uniq = []
    for e in candidates:
        tk = (e["title"] or "").strip().lower()
        if tk in seen_titles:
            continue
        seen_titles.add(tk)
        uniq.append(e)
    candidates = uniq
    print(f"[轨道A] 候选新产品新闻：{len(all_cands)} 条（众筹 {len(crowd)} 条，取 {len(candidates)} 条分析）")

    new_products = []
    for c in candidates:
        try:
            user = (
                f"新闻来源：{c['source']}\n标题：{c['title']}\n摘要：{c['summary']}\n"
                f"（这条新闻是否介绍了一个新的消费级 AI 硬件产品？如果是，提取产品信息）"
            )
            data = parse_json(call_deepseek([
                {"role": "system", "content": DISCOVER_SYSTEM},
                {"role": "user", "content": user},
            ]))
            if not data.get("relevant") or not data.get("name"):
                continue

            name = data.get("name", "")
            developer = data.get("developer", "")
            ok, reason = validate_product(name, developer, data.get("product_type", "other"), data.get("developer_type", "indie"), data.get("summary", ""))
            if not ok:
                print(f"  [跳过] {reason}：{name}")
                continue
            ph = find_placeholder_match(name, developer, products)
            if ph:
                old = ph["name"]
                ph["name"] = name
                ph["aliases"] = list(dict.fromkeys((ph.get("aliases") or []) + [old]))
                ph["placeholder"] = False
                if data.get("summary") and len(data.get("summary", "")) > len(ph.get("summary") or ""):
                    ph["summary"] = data["summary"]
                if data.get("description"):
                    ph["description"] = data["description"]
                if data.get("website") and not ph.get("website"):
                    ph["website"] = data["website"]
                if data.get("price") and ph.get("price") in ("", "未公布"):
                    ph["price"] = data["price"]
                rd = norm_release_date(data.get("release_date", ""))
                if rd and not ph.get("releaseDate"):
                    ph["releaseDate"] = rd
                print(f"  [升级] {old} → {name}")
                continue
            dup = find_duplicate_product(name, developer, data.get("product_type", "other"), products + new_products)
            if dup:
                print(f"  [跳过] 疑似重复：{name} ≈ {dup['name']}")
                continue
            key = normalize(name)
            if key in seen_models:
                print(f"  [跳过] 已收录：{name}（{seen_models[key]}）")
                continue

            slug = slugify(name)
            if not slug or slug in product_slugs:
                slug = f"{slug or 'product'}-{hashlib.md5(name.encode()).hexdigest()[:6]}"
            price = (data.get("price") or "").strip() or "未公布"
            status = data.get("status", "released")
            product = {
                "slug": slug,
                "name": name,
                "developer": developer,
                "developerType": data.get("developer_type", "indie"),
                "productType": data.get("product_type", "other"),
                "status": status,
                "releaseDate": norm_release_date(data.get("release_date", "")),
                "price": price,
                "cover": "",
                "website": data.get("website", ""),
                "crowdfunding": c["link"] if c["source"].startswith("Kickstarter") or c["source"].startswith("Indiegogo") else "",
                "summary": data.get("summary", ""),
                "description": data.get("description", "") or data.get("summary", ""),
                "tags": [],
                "insight": None,
            }
            new_products.append(product)
            product_slugs.add(slug)
            seen_models[key] = slug
            print(f"  [新产品] {name}（{product['productType']} / {product['developerType']} / {price}）")
        except Exception as e:
            print(f"  [warn] 处理失败 {c['title'][:40]}: {e}")

    seen_links.update(c["link"] for c in candidates)
    if not dry_run:
        os.makedirs(os.path.dirname(SEEN_LINKS_PATH), exist_ok=True)
        json.dump(sorted(seen_links), open(SEEN_LINKS_PATH, "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)

    return new_products


# ---------------- 轨道 B：跟踪已有产品 ----------------

def _core_name(p):
    """产品名去掉品牌前缀后的核心词（用于快速命中判断）"""
    name = (p.get("name") or "").strip()
    dev = (p.get("developer") or "").strip()
    if dev and name.lower().startswith(dev.lower()) and len(name) > len(dev):
        core = name[len(dev):].strip()
        if len(core) >= 2:
            return core
    return name


def quick_hit(p, title):
    """中文标题直接含产品名核心词 → 可跳过 DeepSeek 直接判定相关"""
    t = (title or "").strip()
    if not t or not is_chinese(t):
        return False
    core = _core_name(p)
    name = (p.get("name") or "").strip()
    return (core and core in t) or (name and name in t)


def _guess_type(title):
    t = title or ""
    if re.search(r"发布|推出|上市|开售|开启|定价|售价|亮相", t):
        return "发布"
    if re.search(r"评测|体验|上手|开箱", t):
        return "评测"
    if re.search(r"融资|收购|投资", t):
        return "融资"
    return "舆论"


def track_products(products, news, product_slugs, dry_run):
    existing_urls = {n.get("url", "") for n in news}
    existing_titles = {n.get("title", "") for n in news}
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    # 零新闻产品优先补新闻，内部：没试过（lastTracked 空）的优先、新品优先；有新闻产品也持续跟踪，按最久没跟踪轮换
    has_news = {n.get("product", "") for n in news}
    zero_news = [p for p in products if p["slug"] not in has_news]
    with_news = [p for p in products if p["slug"] in has_news]
    zero_news.sort(key=lambda x: (bool(x.get("lastTracked")), -_dkey(x.get("releaseDate", ""))))
    with_news.sort(key=lambda x: x.get("lastTracked", "") or "")
    # 每轮：零新闻 40 个 + 有新闻 20 个，保证两类产品都被持续跟踪
    candidates = zero_news[:40] + with_news[:20]

    new_news = []
    status_changes = []

    for p in candidates:
        # 无论是否搜到新闻都标记本轮已跟踪，避免「搜不到」的产品永久占住名额
        p["lastTracked"] = today
        # 占位条目：自动生成搜索别名（只生成一次，写回 aliases）
        if is_placeholder(p) and not p.get("aliases"):
            try:
                gen = parse_json(call_deepseek([
                    {"role": "system", "content": ALIAS_SYSTEM},
                    {"role": "user", "content": f"产品：{p['name']}（{p.get('developer', '')}）\n简介：{p.get('summary', '')}"},
                ]))
                als = [str(a).strip() for a in (gen.get("aliases") or []) if str(a).strip()][:5]
                if als:
                    p["aliases"] = als
                p["placeholder"] = True
                print(f"  [别名] {p['name']} → {als}")
            except Exception as e:
                print(f"  [warn] 别名生成失败 {p['name']}: {e}")
        # 构造搜索词：品牌 + 产品名（占位条目用 aliases）
        query = product_search_query(p)
        if is_chinese(query):
            url = _gn(query, "zh-CN", "CN", "CN:zh-Hans")
        else:
            url = _gn(query)
        try:
            feed = feedparser.parse(url)
        except Exception as e:
            print(f"  [warn] 搜索失败 {query}: {e}")
            continue

        count = 0
        for entry in feed.entries[:3]:
            link = entry.get("link", "")
            title = strip_html(entry.get("title", "") or "")
            # 双重去重：同 url（同源同文）或同标题（跨源转载）都跳过
            if not link or link in existing_urls or title in existing_titles:
                continue
            summary = strip_html(entry.get("summary", "") or "")[:1200]
            # 快速路径：中文标题直接含产品名核心词 → 跳过 DeepSeek，直接采（省成本、防漏判）
            if quick_hit(p, title):
                new_news.append({
                    "id": "n-" + hashlib.md5(link.encode()).hexdigest()[:10],
                    "title": title,
                    "date": clean_date(entry),
                    "source": entry_source(entry, "Google News"),
                    "url": link,
                    "product": p["slug"],
                    "type": _guess_type(title),
                    "summary": (summary or title)[:200],
                })
                count += 1
                existing_urls.add(link)
                existing_titles.add(title)
                continue
            try:
                hint = "（该产品目前是描述性占位名，若新闻出现官方正式名称/型号请填 official_name）\n" if is_placeholder(p) else ""
                user = (
                    f"产品：{p['name']}（{p['developer']}）{hint}\n\n"
                    f"新闻来源：{entry_source(entry, 'Google News')}\n标题：{title}\n摘要：{summary}"
                )
                data = parse_json(call_deepseek([
                    {"role": "system", "content": TRACK_SYSTEM},
                    {"role": "user", "content": user},
                ]))
                if not data.get("relevant"):
                    continue

                official = (data.get("official_name") or "").strip()
                if official and is_placeholder(p) and official != p["name"]:
                    old = p["name"]
                    p["name"] = official
                    p["aliases"] = list(dict.fromkeys((p.get("aliases") or []) + [old]))
                    p["placeholder"] = False
                    print(f"  [更名] {old} → {official}")

                new_news.append({
                    "id": "n-" + hashlib.md5(link.encode()).hexdigest()[:10],
                    "title": data.get("title_zh") or title,
                    "date": clean_date(entry),
                    "source": entry_source(entry, "Google News"),
                    "url": link,
                    "product": p["slug"],
                    "type": data.get("type", "舆论"),
                    "summary": data.get("summary_zh", ""),
                })
                count += 1
                existing_urls.add(link)
                existing_titles.add(title)
                # 状态变更：有「发布」新闻且当前 concept → released
                if data.get("type") == "发布" and p.get("status") == "concept":
                    p["status"] = "released"
                    p["releaseDate"] = p.get("releaseDate") or clean_date(entry)
                    status_changes.append(p["name"])
            except Exception as e:
                print(f"  [warn] 处理失败 {title[:30]}: {e}")

        if count:
            p["lastTracked"] = today
            print(f"  [跟踪] {p['name']}：+{count} 条新闻")

    return new_news, status_changes


# ---------------- 轨道 C：舆论洞察 ----------------

def generate_insights(products, news, dry_run):
    by_product = {}
    for n in news:
        by_product.setdefault(n.get("product", ""), []).append(n)

    count = 0
    for p in products:
        items = by_product.get(p["slug"], [])
        if not items:
            continue
        # 取最近 8 条新闻
        recent = sorted(items, key=lambda x: x.get("date", ""), reverse=True)[:8]
        news_text = "\n".join(f"- [{n['date']}] {n['type']}：{n['title']}（{n['summary']}）" for n in recent)
        try:
            data = parse_json(call_deepseek([
                {"role": "system", "content": INSIGHT_SYSTEM},
                {"role": "user", "content": f"产品：{p['name']}（{p['developer']}）\n近期新闻：\n{news_text}"},
            ]))
            p["insight"] = {
                "sentiment": data.get("sentiment", "中性"),
                "summary": data.get("summary", ""),
            }
            count += 1
            print(f"  [洞察] {p['name']}：{data.get('sentiment', '')}")
        except Exception as e:
            print(f"  [warn] 洞察生成失败 {p['name']}: {e}")

    return count


# ---------------- 轨道 D：价格补全 ----------------

def track_prices(products, dry_run):
    """为「已发布但价格未公布」的产品补价格"""
    count = 0
    for p in products:
        if p.get("status") != "released":
            continue
        if p.get("price") and p["price"] != "未公布":
            continue
        if is_chinese(p["name"]):
            query = f"{p['name']} 价格"
            url = _gn(query, "zh-CN", "CN", "CN:zh-Hans")
        else:
            query = f"{p.get('developer', '')} {p['name']} price"
            url = _gn(query)
        try:
            feed = feedparser.parse(url)
        except Exception as e:
            print(f"  [warn] 价格搜索失败 {p['name']}: {e}")
            continue
        entries = feed.entries[:3]
        if not entries:
            continue
        news_text = "\n".join(
            f"- {e.get('title', '')}：{(e.get('summary', '') or '')[:300]}" for e in entries
        )
        try:
            data = parse_json(call_deepseek([
                {"role": "system", "content": PRICE_SYSTEM},
                {"role": "user", "content": f"产品：{p['name']}（{p['developer']}）\n相关新闻：\n{news_text}"},
            ]))
            price = (data.get("price") or "").strip()
            if price and price != "未公布":
                p["price"] = price
                count += 1
                print(f"  [价格] {p['name']} → {price}")
        except Exception as e:
            print(f"  [warn] 价格提取失败 {p['name']}: {e}")
    return count


# ---------------- 轨道 F：官网补全 ----------------

def track_websites(products, dry_run):
    """为缺官网的产品补官网：品牌映射 → DeepSeek 批量 → 搜索轮换兜底"""
    empty = [p for p in products if not p.get("website") or not p["website"].startswith("http")]
    if not empty:
        return 0
    # 1) 品牌域名映射（确定性，立即可用）
    try:
        from websites import apply_brand_sites
        brand_count = apply_brand_sites(products)
        if brand_count:
            print(f"  [官网] 品牌映射补 {brand_count} 个")
    except Exception as e:
        print(f"  [warn] 品牌映射失败: {e}")
    empty = [p for p in products if not p.get("website") or not p["website"].startswith("http")]
    if not empty:
        return 0
    # 2) DeepSeek 批量知识补全（每次最多 50 个，按 lastWebsiteTracked 轮换）
    batch = sorted(empty, key=lambda x: x.get("lastWebsiteTracked", ""))[:50]
    count = 0
    by_name = {}
    for i in range(0, len(batch), 25):
        part = batch[i:i + 25]
        names = "\n".join(f"- {p['name']}（{p.get('developer', '')}）" for p in part)
        try:
            content = call_deepseek([
                {"role": "system", "content": WEBSITE_SYSTEM},
                {"role": "user", "content": "请为这些产品输出官网链接：\n" + names},
            ], temperature=0)
            for it in parse_json_array(content):
                nm = (it.get("name") or "").strip()
                if nm:
                    by_name[nm] = (it.get("website") or "").strip()
        except Exception as e:
            print(f"  [warn] 官网批量 {e}")
    for p in batch:
        p["lastWebsiteTracked"] = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        url = by_name.get(p["name"].strip(), "")
        if not url:
            for nm, u in by_name.items():
                if nm and (nm in p["name"] or p["name"] in nm):
                    url = u
                    break
        if url.startswith("http") and len(url) > 12:
            p["website"] = url
            count += 1
            print(f"  [官网] {p['name']} → {url}")
    # 3) 搜索轮换兜底（剩余缺官网的，每次 30 个）
    empty = [p for p in products if not p.get("website") or not p["website"].startswith("http")]
    if not empty:
        print(f"  [官网] 共补 {count} 个，已全部补齐")
        return count
    candidates = sorted(empty, key=lambda x: x.get("lastWebsiteTracked", ""))[:30]
    count = 0
    for p in candidates:
        p["lastWebsiteTracked"] = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        try:
            if is_chinese(p["name"]):
                query = f"{p['name']} 官网"
                url = _gn(query, "zh-CN", "CN", "CN:zh-Hans")
            else:
                query = f"{p.get('developer', '')} {p['name']} official website"
                url = _gn(query)
            feed = feedparser.parse(url)
            entries = feed.entries[:3]
            texts = "\n".join(f"- {e.get('title', '')}（来源：{entry_source(e, '')}）" for e in entries) if entries else ""
            data = parse_json(call_deepseek([
                {"role": "system", "content": WEBSITE_SEARCH_SYSTEM},
                {"role": "user", "content": f"产品：{p['name']}（{p['developer']}）\n搜索结果：\n{texts}"},
            ], temperature=0))
            website = (data.get("website") or "").strip()
            if website.startswith("http") and len(website) > 12:
                p["website"] = website
                count += 1
                print(f"  [官网] {p['name']} → {website}")
        except Exception as e:
            print(f"  [warn] 官网 {p['name'][:20]}: {e}")
    print(f"  [官网] 共补 {count} 个（剩余缺官网 {len(empty) - len(candidates)} 个，下次继续）")
    return count


# ---------------- 轨道 G：封面图补全 ----------------

def track_covers(products, dry_run, limit=20):
    """为缺封面的产品补封面图 URL（官网优先 + 百度兜底，抓到后 AI 审查，每次限流 20 个）"""
    try:
        from covers import find_cover
    except Exception as e:
        print(f"  [warn] 封面模块不可用: {e}")
        return 0
    empty = [p for p in products if not (p.get("cover") or "").startswith("http")]
    if not empty:
        return 0
    batch = empty[:limit]
    count = 0
    for p in batch:
        try:
            url, src = find_cover(p)
            if url:
                p["cover"] = url
                count += 1
                print(f"  [封面] {p.get('name', '')} → [{src}] {url[:60]}")
        except Exception as e:
            print(f"  [warn] 封面 {p.get('name', '')[:20]}: {e}")
        time.sleep(0.3)
    print(f"  [封面] 本轮补 {count} 个（剩余缺封面 {len(empty) - len(batch)} 个）")
    return count


# ---------------- 轨道 E：历史产品补全 ----------------

def backfill_products(products, seen_models, product_slugs, dry_run):
    """让 DeepSeek 按品类列出 2023 年以来的历史产品，批量入库；已存在则补发布日期"""
    categories = [
        ("AI 眼镜 / 智能眼镜", "glasses"),
        ("AI 耳机", "earbuds"),
        ("智能戒指", "ring"),
        ("AI 录音笔 / 转录设备", "recorder"),
        ("AI 翻译设备", "translator"),
        ("AI 挂件 / 随身助手", "pendant"),
        ("AI 陪伴机器人 / 桌面宠物", "robot"),
        ("AI 玩具 / 教育", "toy"),
        ("AI 手表 / 手环", "wearable"),
    ]
    new_products = []
    for cat_name, cat_key in categories:
        try:
            content = call_deepseek([
                {"role": "system", "content": BACKFILL_SYSTEM},
                {"role": "user", "content": f"请列出 2023 年以来发布的「{cat_name}」类消费级 AI 硬件产品，尽量全（至少 15 个，只列真实存在的知名产品）"},
            ], temperature=0)
            items = parse_json_array(content)
            added = 0
            for item in items:
                name = (item.get("name") or "").strip()
                developer = (item.get("developer") or "").strip()
                ok, reason = validate_product(name, developer, item.get("product_type", cat_key), item.get("developer_type", "indie"), item.get("summary", ""))
                if not ok:
                    continue
                dup = find_duplicate_product(name, developer, item.get("product_type", cat_key), products + new_products)
                if dup:
                    continue
                key = normalize(name)
                if key in seen_models:
                    # 已存在：补发布日期（如果空）
                    existing_slug = seen_models[key]
                    for p in products:
                        if p["slug"] == existing_slug and not p.get("releaseDate"):
                            p["releaseDate"] = norm_release_date(item.get("release_date", ""))
                    continue
                slug = slugify(name)
                if not slug or slug in product_slugs:
                    slug = f"{slug or 'product'}-{hashlib.md5(name.encode()).hexdigest()[:6]}"
                product = {
                    "slug": slug,
                    "name": name,
                    "developer": developer,
                    "developerType": item.get("developer_type", "indie"),
                    "productType": item.get("product_type", cat_key),
                    "status": item.get("status", "released"),
                    "releaseDate": norm_release_date(item.get("release_date", "")),
                    "price": (item.get("price") or "").strip() or "未公布",
                    "cover": "",
                    "website": "",
                    "crowdfunding": "",
                    "summary": item.get("summary", ""),
                    "description": item.get("summary", ""),
                    "tags": [],
                    "insight": None,
                }
                new_products.append(product)
                product_slugs.add(slug)
                seen_models[key] = slug
                added += 1
            print(f"  [补全] {cat_name}：+{added} 个")
        except Exception as e:
            print(f"  [warn] {cat_name} 补全失败: {e}")
    return new_products


# ---------------- 主流程 ----------------

def main():
    dry_run = "--dry-run" in sys.argv
    with open(PRODUCTS_PATH, encoding="utf-8") as f:
        products = json.load(f)
    with open(NEWS_PATH, encoding="utf-8") as f:
        news = json.load(f)

    # 自动标记描述性占位名（placeholder）——后续新闻出现官方名时会自动升级
    for p in products:
        if not p.get("placeholder") and looks_like_placeholder(p.get("name", "")):
            p["placeholder"] = True

    product_slugs = {p["slug"] for p in products}
    seen_models = {normalize(p.get("name", "")): p["slug"] for p in products}

    if "--backfill" in sys.argv:
        print("=" * 50)
        print("轨道 E：历史产品补全")
        backfill_new = backfill_products(products, seen_models, product_slugs, dry_run)
    else:
        backfill_new = []

    print("=" * 50)
    print("轨道 A：发现新产品")
    new_products = discover_products(products, news, seen_models, product_slugs, dry_run)

    print("=" * 50)
    print("轨道 B：跟踪已有产品")
    new_news, status_changes = track_products(products, news, product_slugs, dry_run)

    print("=" * 50)
    print("轨道 C：舆论洞察")
    insight_count = generate_insights(products, news, dry_run)

    print("=" * 50)
    print("轨道 D：价格补全")
    price_count = track_prices(products, dry_run)

    print("=" * 50)
    print("轨道 F：官网补全")
    website_count = track_websites(products, dry_run)

    print("=" * 50)
    print("轨道 G：封面补全")
    cover_count = track_covers(products, dry_run)

    print("=" * 50)
    print(f"汇总：补全 {len(backfill_new)}，新产品 {len(new_products)}，新新闻 {len(new_news)}，状态变更 {len(status_changes)}，洞察 {insight_count}，价格 {price_count}，官网 {website_count}，封面 {cover_count}")

    if dry_run:
        print("[dry-run] 未写入")
        return

    # 把补全和新产品合并进 products
    if backfill_new or new_products:
        products.extend(backfill_new)
        products.extend(new_products)

    # 写回 products（内容没变化时 git 不会产生 diff，安全）
    with open(PRODUCTS_PATH, "w", encoding="utf-8") as f:
        json.dump(products, f, ensure_ascii=False, indent=2)

    # 写回 news
    merged_news = news + new_news
    merged_news.sort(key=lambda x: x.get("date", ""), reverse=True)
    with open(NEWS_PATH, "w", encoding="utf-8") as f:
        json.dump(merged_news, f, ensure_ascii=False, indent=2)

    # 写回 meta（最新更新时间，北京时间）
    beijing = timezone(timedelta(hours=8))
    meta = {"lastUpdated": datetime.now(beijing).strftime("%Y-%m-%d %H:%M")}
    with open(META_PATH, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False)

    print(f"已写入：产品 {len(products)} 个，新闻 {len(news) + len(new_news)} 条")


if __name__ == "__main__":
    main()
