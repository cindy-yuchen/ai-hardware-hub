#!/usr/bin/env python3
"""AI 审查封面图：用 DeepSeek 视觉模型（deepseek-flash）判断封面图是否是该产品的产品图，
不准的清空 cover（前端回退 emoji 占位）。

用法：
  python scripts/review_ai.py              # 审查所有百度图产品
  python scripts/review_ai.py --all        # 审查所有有封面图的产品（含官网图）
  python scripts/review_ai.py --limit 20   # 只审查前 20 个（测试用）
  python scripts/review_ai.py --dry-run    # 只判断、不写回

依赖环境变量 DEEPSEEK_API_KEY（本地测试时手动导出；云端由 GitHub Secrets 注入）。
"""

import json
import os
import re
import sys
import time

import requests

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PRODUCTS_PATH = os.path.join(BASE_DIR, "..", "src", "data", "products.json")

API_URL = "https://api.deepseek.com/chat/completions"
MODEL = "deepseek-flash"

SYSTEM = (
    "你是 AI 硬件产品库的图片审查员。给定一个产品名和一张封面图，判断这张图是不是「该产品本身的"
    "商品图/产品图/官方渲染图/清晰实拍图」。\n"
    "判否（ok=false）的情况：图片主体是其他产品或无关物品、新闻/发布会现场照、生产车间/流水线、"
    "人物合影、Logo/图标/示意图、无关配图、型号明显不对（如图是手表但产品是戒指/耳机/眼镜）。\n"
    "只输出 JSON，不要任何其他文字：{\"ok\": true或false, \"reason\": \"一句话理由\"}"
)


def parse_json(text):
    """从模型返回里提取 JSON（兼容 markdown 代码块包裹）。"""
    text = (text or "").strip()
    m = re.search(r"\{[^{}]*\}", text, re.S)
    if m:
        try:
            return json.loads(m.group(0))
        except Exception:
            pass
    try:
        return json.loads(text)
    except Exception:
        return None


def judge(name, image_url):
    """调用视觉模型判断封面图是否是该产品的产品图，返回 (ok, reason)。"""
    payload = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": [
                {"type": "text", "text": f"产品名：{name}\n请判断下面这张封面图是不是这个产品的产品图。"},
                {"type": "image_url", "image_url": {"url": image_url}},
            ]},
        ],
        "temperature": 0,
    }
    headers = {
        "Authorization": f"Bearer {os.environ['DEEPSEEK_API_KEY']}",
        "Content-Type": "application/json",
    }
    r = requests.post(API_URL, json=payload, headers=headers, timeout=60)
    r.raise_for_status()
    content = r.json()["choices"][0]["message"]["content"]
    data = parse_json(content)
    if not data or "ok" not in data:
        return None, (content or "")[:100]
    return bool(data.get("ok")), (data.get("reason") or "").strip()


def main():
    dry_run = "--dry-run" in sys.argv
    all_imgs = "--all" in sys.argv
    limit = None
    if "--limit" in sys.argv:
        limit = int(sys.argv[sys.argv.index("--limit") + 1])

    products = json.load(open(PRODUCTS_PATH, encoding="utf-8"))
    if all_imgs:
        todo = [p for p in products if (p.get("cover") or "").startswith("http")]
    else:
        todo = [p for p in products if "baidu.com" in (p.get("cover") or "")]
    if limit:
        todo = todo[:limit]
    print(f"待审查 {len(todo)} 个产品（model={MODEL}，dry_run={dry_run}）")

    ok, bad, fail = 0, 0, 0
    bad_list = []
    for i, p in enumerate(todo, 1):
        name = p.get("name", "")
        cover = p.get("cover", "")
        try:
            res, reason = judge(name, cover)
        except Exception as e:
            fail += 1
            print(f"  [{i}/{len(todo)}] {name} 调用失败: {e}")
            time.sleep(0.5)
            continue
        if res is True:
            ok += 1
            print(f"  [{i}/{len(todo)}] {name} ✅")
        elif res is False:
            bad += 1
            bad_list.append(p["slug"])
            if not dry_run:
                p["cover"] = ""
            print(f"  [{i}/{len(todo)}] {name} ❌ {reason}")
        else:
            fail += 1
            print(f"  [{i}/{len(todo)}] {name} 解析失败: {reason}")
        time.sleep(0.3)
        if not dry_run and i % 20 == 0:
            json.dump(products, open(PRODUCTS_PATH, "w", encoding="utf-8"),
                      ensure_ascii=False, indent=2)

    if not dry_run:
        json.dump(products, open(PRODUCTS_PATH, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(f"完成：通过 {ok} ｜ 不准清空 {bad} ｜ 失败 {fail}")

    if bad_list:
        print("清空的 slug：")
        print(json.dumps(bad_list, ensure_ascii=False))


if __name__ == "__main__":
    main()
