#!/usr/bin/env python3
"""产品介绍扩写：把简短的产品 description 扩写成多段完整介绍。

批次调用 DeepSeek，为产品生成：
  - summary: 一句话简介（40-60 字）
  - description: 4-5 段中文介绍（用 \\n\\n 分段），覆盖背景定位 / 形态设计 / 核心功能 / 使用场景 / 市场表现

用法：
  python scripts/enrich.py --limit 12      # 只处理 12 个（测试用）
  python scripts/enrich.py                 # 处理所有简短介绍的产品
"""

import json
import os
import re
import sys
import time

import requests

API_URL = "https://api.deepseek.com/chat/completions"
MODEL = "deepseek-chat"
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PRODUCTS_PATH = os.path.join(BASE_DIR, "..", "src", "data", "products.json")
NEWS_PATH = os.path.join(BASE_DIR, "..", "src", "data", "news.json")

TYPE_LABEL = {
    "glasses": "AI 眼镜", "earbuds": "AI 耳机", "recorder": "AI 录音",
    "translator": "AI 翻译", "ring": "智能戒指", "pendant": "AI 挂件/随身助手",
    "robot": "AI 机器人", "toy": "AI 玩具/教育", "wearable": "智能手表/手环",
    "other": "其他 AI 硬件",
}
DEV_LABEL = {
    "platform": "模型/平台大厂", "consumer": "消费电子/硬件厂商",
    "venture": "AI 明星创业公司", "crowdfunding": "独立新锐/众筹起家",
}

ENRICH_SYSTEM = (
    "你是资深 AI 硬件产品编辑，负责为产品库撰写规范、准确的中文介绍。\n"
    "根据给出的产品信息（名称、厂商、品类、状态、价格、现有简介、相关新闻标题），"
    "为每个产品输出：\n"
    '1) "summary"：一句话简介，40-60 字，点明它是什么、谁做的、最核心的卖点；\n'
    '2) "description"：完整产品介绍，4-5 段，每段 80-140 字，段与段之间用 \\n\\n 分隔。'
    "四到五段依次覆盖：\n"
    "   - 背景与定位（谁做的、为什么做、面向什么用户）；\n"
    "   - 形态与设计（外观、佩戴/摆放方式、材质与交互方式）；\n"
    "   - 核心功能与技术亮点（主要能力、依托的模型/系统、差异化卖点）；\n"
    "   - 使用场景与体验（典型用法、上手感受）；\n"
    "   - 市场表现与评价（价格定位、上市情况、舆论/口碑，仅在有依据时写）。\n"
    "要求：\n"
    "- 只写你有把握的事实；不确定的具体参数（续航、重量、芯片型号等）不要编造，可改为定性描述；\n"
    "- 语气客观克制；\n"
    "- 使用简体中文；产品名保持原名；\n"
    "- 只输出 JSON 数组（不要 markdown 代码块），每个元素：\n"
    '  {"name": "产品名", "summary": "一句话简介", "description": "多段介绍（段落之间用 \\n\\n 分隔）"}'
)


def call_deepseek(messages, temperature=0.3):
    resp = requests.post(
        API_URL,
        headers={
            "Authorization": f"Bearer {os.environ['DEEPSEEK_API_KEY']}",
            "Content-Type": "application/json",
        },
        json={"model": MODEL, "messages": messages, "temperature": temperature},
        timeout=120,
    )
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"]


def parse_json_array(content):
    content = (content or "").strip()
    m = re.search(r"\[.*\]", content, re.S)
    return json.loads(m.group(0) if m else content)


def main():
    limit = None
    if "--limit" in sys.argv:
        limit = int(sys.argv[sys.argv.index("--limit") + 1])
    batch_size = 10
    if "--batch-size" in sys.argv:
        batch_size = int(sys.argv[sys.argv.index("--batch-size") + 1])

    products = json.load(open(PRODUCTS_PATH, encoding="utf-8"))
    news = json.load(open(NEWS_PATH, encoding="utf-8"))

    news_by_slug = {}
    for n in news:
        slug = n.get("product")
        if slug:
            news_by_slug.setdefault(slug, []).append(n.get("title", ""))
    for slug in news_by_slug:
        news_by_slug[slug] = news_by_slug[slug][:5]

    # 待扩写：description 太短（< 150 字）
    todo = [p for p in products if len((p.get("description") or "").strip()) < 150]
    if limit:
        todo = todo[:limit]
    print(f"待扩写 {len(todo)} 个产品")

    updated, failed = 0, 0
    for i in range(0, len(todo), batch_size):
        batch = todo[i:i + batch_size]
        lines = []
        for idx, p in enumerate(batch, 1):
            news_titles = news_by_slug.get(p.get("slug", ""), [])
            lines.append(
                f"{idx}. 产品名：{p.get('name')}\n"
                f"   厂商：{p.get('developer')}\n"
                f"   品类：{TYPE_LABEL.get(p.get('productType'), p.get('productType'))}\n"
                f"   厂商类型：{DEV_LABEL.get(p.get('developerType'), p.get('developerType'))}\n"
                f"   状态：{'已发布' if p.get('status') == 'released' else '概念'}\n"
                f"   发布时间：{p.get('releaseDate') or '未知'}\n"
                f"   价格：{p.get('price') or '未知'}\n"
                f"   现有简介：{p.get('summary') or ''}\n"
                f"   现有描述：{(p.get('description') or '')[:200]}\n"
                f"   相关新闻标题：{' / '.join(news_titles) if news_titles else '无'}"
            )
        user = "请为以下产品生成 summary 和 description：\n\n" + "\n\n".join(lines)
        try:
            content = call_deepseek([
                {"role": "system", "content": ENRICH_SYSTEM},
                {"role": "user", "content": user},
            ])
            items = parse_json_array(content)
        except Exception as e:
            print(f"  批次 {i//batch_size + 1} 失败: {e}")
            failed += len(batch)
            continue

        by_name = {}
        for it in items:
            nm = (it.get("name") or "").strip()
            if nm:
                by_name[nm] = it
        for p in batch:
            it = by_name.get(p.get("name", "").strip())
            if not it:
                # 按包含关系模糊匹配
                for nm, v in by_name.items():
                    if nm and (nm in p.get("name", "") or p.get("name", "") in nm):
                        it = v
                        break
            if not it:
                continue
            desc = (it.get("description") or "").strip()
            summ = (it.get("summary") or "").strip()
            if len(desc) >= 120:
                p["description"] = desc
                if len(summ) >= 15:
                    p["summary"] = summ
                updated += 1
                print(f"  [扩写] {p['name']} → {len(desc)} 字")
        time.sleep(1)

    json.dump(products, open(PRODUCTS_PATH, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(f"完成：扩写 {updated} 个，失败 {failed} 个")


if __name__ == "__main__":
    main()
