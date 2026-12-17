#!/usr/bin/env python3
"""抓取 AI 硬件相关新闻（RSS），用 DeepSeek 翻译成中文并打标，写回 src/data/news.json。

用法：
  python scripts/fetch_news.py            # 正常抓取并写回
  python scripts/fetch_news.py --dry-run  # 只打印，不写文件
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
NEWS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src", "data", "news.json")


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
    ("Google News AI 眼镜", _gn("AI 眼镜", "zh-CN", "CN", "CN:zh-Hans")),
    ("Google News AI 耳机", _gn("AI 耳机", "zh-CN", "CN", "CN:zh-Hans")),
    ("Google News 智能戒指", _gn("智能戒指", "zh-CN", "CN", "CN:zh-Hans")),
]

KEYWORDS = [
    "ai", "artificial intelligence", "smart glass", "earbud", "headphone",
    "wearable", "smart ring", "robot", "pendant", "voice record", "translat",
    "companion", "llm", "大模型", "智能眼镜", "智能戒指", "眼镜", "耳机",
    "戒指", "机器人", "可穿戴", "翻译", "录音", "陪伴", "挂件",
]

SYSTEM_PROMPT = (
    "你是 AI 硬件资讯编辑。下面会给出一份「已收录产品列表」和一条新闻。"
    "判断这条新闻是否与列表中某个产品直接相关（该产品的发布、更新、评测、融资、收购、采访、舆论等动态）。"
    "只输出 JSON（不要 markdown 代码块、不要解释），字段："
    '{"relevant": true 或 false, "product": "关联的产品 slug（都不相关则为空字符串）", '
    '"title_zh": "中文标题", "summary_zh": "一句话中文摘要", '
    '"type": "发布|评测|融资|收购|采访|舆论|更新"}'
    "如果新闻与列表中任何产品都不相关，relevant 为 false。"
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
        timeout=60,
    )
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"]


def parse_json(content):
    content = (content or "").strip()
    m = re.search(r"\{.*\}", content, re.S)
    return json.loads(m.group(0) if m else content)


def is_ai_hardware(title, summary):
    return any(k in f"{title} {summary}".lower() for k in KEYWORDS)


def main():
    dry_run = "--dry-run" in sys.argv
    with open(NEWS_PATH, encoding="utf-8") as f:
        existing = json.load(f)
    existing_urls = {n.get("url", "") for n in existing}

    # 读产品列表，构建给 DeepSeek 判断用的产品清单
    products_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src", "data", "products.json")
    with open(products_path, encoding="utf-8") as f:
        products = json.load(f)
    product_list = "\n".join(f"- {p['slug']} | {p['name']} | {p['developer']}" for p in products)
    valid_slugs = {p["slug"] for p in products}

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

    print(f"候选 AI 硬件新闻：{len(candidates)} 条")
    if not candidates:
        print("无新增")
        return

    new_items = []
    for c in candidates[:20]:  # 每次最多处理 20 条，控制成本
        try:
            user = (
                f"已收录产品列表：\n{product_list}\n\n"
                f"新闻来源：{c['source']}\n原标题：{c['title']}\n摘要：{c['summary']}"
            )
            data = parse_json(call_deepseek([
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user},
            ]))
            if not data.get("relevant") or data.get("product") not in valid_slugs:
                continue
            new_items.append({
                "id": "n-" + hashlib.md5(c["link"].encode()).hexdigest()[:10],
                "title": data.get("title_zh") or c["title"],
                "date": c["date"],
                "source": c["source"],
                "url": c["link"],
                "product": data.get("product", ""),
                "type": data.get("type", "舆论"),
                "summary": data.get("summary_zh", ""),
            })
            print(f"  + {new_items[-1]['date']} [{new_items[-1]['type']}] {new_items[-1]['title']}")
        except Exception as e:
            print(f"[warn] 处理失败 {c['title'][:40]}: {e}")

    if not new_items:
        print("无新增有效条目")
        return

    merged = existing + new_items
    merged.sort(key=lambda x: x.get("date", ""), reverse=True)

    if dry_run:
        print(f"[dry-run] 将新增 {len(new_items)} 条（未写入）")
        return

    with open(NEWS_PATH, "w", encoding="utf-8") as f:
        json.dump(merged, f, ensure_ascii=False, indent=2)
    print(f"已写入 {len(new_items)} 条，总数 {len(merged)}")


if __name__ == "__main__":
    main()
