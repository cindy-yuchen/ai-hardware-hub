#!/usr/bin/env python3
"""统一采集：从媒体发现新产品 + 追踪已有产品动态。

流程：
  抓 RSS → 关键词粗筛 → DeepSeek 逐条判断
    ├─ 已有产品 → 生成新闻（关联 slug）+ 状态变更检测（概念→发布）
    └─ 新产品   → 打标分类 → 加入 products.json + 生成首条新闻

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
from datetime import datetime, timezone
from urllib.parse import quote

import feedparser
import requests

API_URL = "https://api.deepseek.com/chat/completions"
MODEL = "deepseek-chat"
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PRODUCTS_PATH = os.path.join(BASE_DIR, "..", "src", "data", "products.json")
NEWS_PATH = os.path.join(BASE_DIR, "..", "src", "data", "news.json")


def _gn(query, hl="en-US", gl="US", ceid="US:en"):
    return f"https://news.google.com/rss/search?q={quote(query)}&hl={hl}&gl={gl}&ceid={ceid}"


RSS_SOURCES = [
    ("The Verge", "https://www.theverge.com/rss/index.xml"),
    ("TechCrunch", "https://techcrunch.com/feed/"),
    ("Engadget", "https://www.engadget.com/rss.xml"),
    ("9to5Mac", "https://9to5mac.com/feed/"),
    ("XDA", "https://www.xda-developers.com/feed/"),
    ("Wired", "https://www.wired.com/feed/rss"),
    ("Ars Technica", "https://feeds.arstechnica.com/arstechnica/index"),
    ("Google News AI hardware", _gn("AI hardware")),
    ("Google News smart glasses", _gn("AI smart glasses")),
    ("Google News AI earbuds", _gn("AI earbuds")),
    ("Google News AI ring", _gn("AI smart ring")),
    ("Google News AI robot", _gn("AI companion robot")),
    ("Google News AI 眼镜", _gn("AI 眼镜", "zh-CN", "CN", "CN:zh-Hans")),
    ("Google News AI 耳机", _gn("AI 耳机", "zh-CN", "CN", "CN:zh-Hans")),
    ("Google News 智能戒指", _gn("智能戒指", "zh-CN", "CN", "CN:zh-Hans")),
    ("Google News 智能眼镜", _gn("智能眼镜", "zh-CN", "CN", "CN:zh-Hans")),
]

AI_TERMS = ["ai", "artificial intelligence", "smart", "intelligent", "gpt", "llm", "大模型", "智能", "智慧"]
HARDWARE_TERMS = [
    "glass", "earbud", "headphone", "ring", "robot", "wearable", "pendant",
    "recorder", "translat", "companion", "watch", "band", "speaker", "toy",
    "眼镜", "耳机", "戒指", "机器人", "可穿戴", "挂件", "翻译", "录音",
    "陪伴", "音箱", "手表", "手环", "玩具", "头显", "胸针",
]

SYSTEM_PROMPT = (
    "你是 AI 硬件资讯编辑。给定「已收录产品列表」和一条新闻，完成判断。\n"
    "1. 判断新闻是否与「消费级 AI 硬件产品」相关：AI 眼镜、AI 耳机、智能戒指、"
    "AI 录音笔/转录设备、AI 翻译设备、AI 挂件/随身助手、AI 陪伴机器人、AI 玩具/教育、"
    "AI 手表/手环、AI 音箱等。明确排除：汽车/自动驾驶、纯软件/大模型、传统手机/PC/平板、芯片、服务器、"
    "VR/MR 头显（如 Apple Vision Pro、Meta Quest）。\n"
    "2. 如果相关，判断主角产品是「已有产品」（在列表里）还是「新产品」（列表里没有）。"
    "同一产品可能被多篇报道提及、称呼不同（如「AI 眼镜」与「智能眼镜」），应识别为同一产品。\n"
    "3. 只输出 JSON（不要 markdown 代码块、不要解释），格式：\n"
    '{"relevant": true/false, "existing_slug": "已有产品 slug（新产品或无关则为空字符串）", '
    '"new_product": {"slug":"英文短slug","name":"产品名","model":"型号/版本（如 Ear Note、Plaud One、Vilo Ring；无明显型号则填产品名）","developer":"开发者/公司",'
    '"developer_type":"platform|consumer|venture|indie","product_type":"glasses|earbuds|recorder|translator|ring|pendant|robot|toy|other",'
    '"status":"released|concept","summary":"一句话产品简介","website":"官网或空"} 或 null, '
    '"title_zh": "新闻中文标题", "summary_zh": "一句话中文摘要", '
    '"news_type": "发布|评测|融资|收购|采访|舆论|更新"}\n'
    "developer_type 判断：platform=模型/平台大厂(OpenAI/字节/百度/阿里/Google/讯飞)，"
    "consumer=消费电子/硬件厂商(苹果/三星/小米/华为/索尼/Meta/Anker/韶音/漫步者)，"
    "venture=AI明星创业公司(知名创始人/大额融资)，indie=独立新锐/众筹起家。\n"
    "status：released=已发布/在售，concept=概念/原型/众筹中。"
)


def clean_date(entry):
    t = entry.get("published_parsed") or entry.get("updated_parsed")
    if t:
        return time.strftime("%Y-%m-%d", t)
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def call_deepseek(messages):
    resp = requests.post(
        API_URL,
        headers={
            "Authorization": f"Bearer {os.environ['DEEPSEEK_API_KEY']}",
            "Content-Type": "application/json",
        },
        json={"model": MODEL, "messages": messages, "temperature": 0.2},
        timeout=90,
    )
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"]


def parse_json(content):
    content = (content or "").strip()
    m = re.search(r"\{.*\}", content, re.S)
    return json.loads(m.group(0) if m else content)


def is_ai_hardware(title, summary):
    text = f"{title} {summary}".lower()
    return any(k in text for k in AI_TERMS) and any(k in text for k in HARDWARE_TERMS)


def normalize(s):
    """规范化字符串用于去重：小写、去掉空格和标点，保留中英文和数字"""
    return re.sub(r"[\s\-_()（）【】\[\]·.、,，:：/]+", "", (s or "").lower())


def main():
    dry_run = "--dry-run" in sys.argv
    with open(PRODUCTS_PATH, encoding="utf-8") as f:
        products = json.load(f)
    with open(NEWS_PATH, encoding="utf-8") as f:
        news = json.load(f)

    existing_urls = {n.get("url", "") for n in news}
    product_slugs = {p["slug"] for p in products}
    product_list = "\n".join(f"- {p['slug']} | {p['name']} | {p['developer']}" for p in products)
    seen_models = {(normalize(p.get("developer", "")), normalize(p.get("name", ""))): p["slug"] for p in products}

    candidates = []
    for source_name, url in RSS_SOURCES:
        try:
            feed = feedparser.parse(url)
        except Exception as e:
            print(f"[warn] 抓取失败 {source_name}: {e}")
            continue
        for entry in feed.entries[:10]:
            title = entry.get("title", "")
            summary = (entry.get("summary", "") or "")[:1500]
            link = entry.get("link", "")
            if not link or link in existing_urls:
                continue
            if not is_ai_hardware(title, summary):
                continue
            candidates.append({
                "source": source_name,
                "title": title,
                "summary": summary,
                "link": link,
                "date": clean_date(entry),
            })

    print(f"候选新闻：{len(candidates)} 条")
    if not candidates:
        print("无新增")
        return

    new_products = []
    new_news = []
    status_changes = []

    for c in candidates[:30]:  # 每次最多处理 30 条，控制成本
        try:
            user = (
                f"已收录产品列表：\n{product_list}\n\n"
                f"新闻来源：{c['source']}\n原标题：{c['title']}\n摘要：{c['summary']}"
            )
            data = parse_json(call_deepseek([
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user},
            ]))
            if not data.get("relevant"):
                continue

            news_slug = data.get("existing_slug", "") or ""
            np_ = data.get("new_product")

            # 新产品 → 用「品牌 + 型号」去重后入库
            if np_ and np_.get("name"):
                model = np_.get("model") or np_.get("name")
                key = (normalize(np_.get("developer", "")), normalize(model))
                if key in seen_models:
                    news_slug = seen_models[key]
                    print(f"  [合并] {np_['name']} → {news_slug}")
                else:
                    slug = (np_.get("slug") or "").strip().lower() or hashlib.md5(np_["name"].encode()).hexdigest()[:8]
                    slug = re.sub(r"[^a-z0-9-]", "-", slug).strip("-")
                    if not slug or slug in product_slugs:
                        slug = f"{slug}-{hashlib.md5(np_['name'].encode()).hexdigest()[:4]}"
                    product = {
                        "slug": slug,
                        "name": np_.get("name", c["title"]),
                        "developer": np_.get("developer", ""),
                        "developerType": np_.get("developer_type", "indie"),
                        "productType": np_.get("product_type", "other"),
                        "status": np_.get("status", "released"),
                        "releaseDate": c["date"] if np_.get("status") == "released" else "",
                        "price": "未公布",
                        "cover": "",
                        "website": np_.get("website", ""),
                        "crowdfunding": "",
                        "summary": np_.get("summary", ""),
                        "description": np_.get("summary", ""),
                        "tags": [],
                    }
                    new_products.append(product)
                    product_slugs.add(slug)
                    seen_models[key] = slug
                    product_list += f"\n- {slug} | {product['name']} | {product['developer']}"
                    news_slug = slug
                    print(f"  [新产品] {product['name']}（{product['productType']} / {product['developerType']}）")

            # 已有产品 → 新闻 + 状态检测
            if news_slug and news_slug in product_slugs:
                # 状态变更检测：有「发布」新闻且当前 concept → released
                for p in products:
                    if p["slug"] == news_slug and data.get("news_type") == "发布" and p.get("status") == "concept":
                        p["status"] = "released"
                        p["releaseDate"] = p.get("releaseDate") or c["date"]
                        status_changes.append(p["name"])
                        break

                new_news.append({
                    "id": "n-" + hashlib.md5(c["link"].encode()).hexdigest()[:10],
                    "title": data.get("title_zh") or c["title"],
                    "date": c["date"],
                    "source": c["source"],
                    "url": c["link"],
                    "product": news_slug,
                    "type": data.get("news_type", "舆论"),
                    "summary": data.get("summary_zh", ""),
                })
                print(f"  [新闻] {new_news[-1]['date']} [{new_news[-1]['type']}] {new_news[-1]['title'][:40]}")
        except Exception as e:
            print(f"[warn] 处理失败 {c['title'][:40]}: {e}")

    if not new_products and not new_news:
        print("无新增产品/新闻")
        return

    print(f"\n汇总：新产品 {len(new_products)} 个，新新闻 {len(new_news)} 条，状态变更 {len(status_changes)} 个")

    if dry_run:
        print("[dry-run] 未写入")
        return

    if new_products:
        merged_products = products + new_products
        with open(PRODUCTS_PATH, "w", encoding="utf-8") as f:
            json.dump(merged_products, f, ensure_ascii=False, indent=2)

    if new_news:
        merged_news = news + new_news
        merged_news.sort(key=lambda x: x.get("date", ""), reverse=True)
        with open(NEWS_PATH, "w", encoding="utf-8") as f:
            json.dump(merged_news, f, ensure_ascii=False, indent=2)

    print(f"已写入：产品 {len(products)} → {len(products) + len(new_products)}，新闻 {len(news)} → {len(news) + len(new_news)}")


if __name__ == "__main__":
    main()
