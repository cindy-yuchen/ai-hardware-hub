#!/usr/bin/env python3
"""生成封面图审核清单 review.html（人工审核百度图，挑出不准的换成 emoji）。

只列出「百度图」产品（官网图是准的、无图本来就要 emoji，都不需要审）。
每个百度图产品一个全局编号，用户在页面上浏览后，把「图不对」的编号发回，
再按 review_map.json（编号 → slug）批量清空 cover。

用法：python scripts/review.py
输出：项目根目录 review.html + scripts/review_map.json
"""

import json
import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(BASE_DIR, "..")
PRODUCTS_PATH = os.path.join(ROOT, "src", "data", "products.json")

TYPE_NAMES = {
    "glasses": "AI 眼镜",
    "earbuds": "AI 耳机",
    "recorder": "AI 录音",
    "translator": "AI 翻译",
    "ring": "智能戒指",
    "pendant": "AI 挂件",
    "robot": "AI 机器人",
    "toy": "AI 玩具",
    "wearable": "手表手环",
    "other": "其他",
}

# 分类展示顺序
TYPE_ORDER = ["glasses", "earbuds", "recorder", "translator", "ring",
              "pendant", "robot", "toy", "wearable", "other"]


def main():
    products = json.load(open(PRODUCTS_PATH, encoding="utf-8"))
    baidu = [p for p in products if "baidu.com" in (p.get("cover") or "")]
    official = [p for p in products if (p.get("cover") or "").startswith("http")
                and "baidu.com" not in (p.get("cover") or "")]
    none = [p for p in products if not (p.get("cover") or "").startswith("http")]

    # 编号 → slug 映射（供批量清空）
    review_map = {}
    for i, p in enumerate(baidu, 1):
        review_map[str(i)] = p["slug"]

    by_type = {}
    for p in baidu:
        by_type.setdefault(p.get("productType", "other"), []).append(p)

    cards_html = []
    idx = 0
    for t in TYPE_ORDER:
        items = by_type.get(t, [])
        if not items:
            continue
        block = [f'<h2 class="group">{TYPE_NAMES.get(t, t)} <span class="cnt">({len(items)})</span></h2>',
                 '<div class="grid">']
        for p in items:
            idx += 1
            name = p.get("name", "")
            dev = p.get("developer", "")
            cover = p.get("cover", "")
            block.append(
                f'<figure class="card" data-no="{idx}" data-slug="{p["slug"]}">'
                f'<img src="{cover}" loading="lazy" referrerpolicy="no-referrer" onerror="this.style.opacity=.15">'
                f'<figcaption><b class="no">{idx}</b> {name}'
                f'<span class="dev">{dev}</span></figcaption></figure>'
            )
        block.append('</div>')
        cards_html.append("\n".join(block))

    html = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>封面图审核清单</title>
<style>
  * {{ box-sizing: border-box; }}
  body {{ font-family: -apple-system, "PingFang SC", "Microsoft YaHei", sans-serif; margin: 0; background: #f5f6f8; color: #1a1a1a; }}
  header {{ position: sticky; top: 0; background: #fff; padding: 16px 24px; border-bottom: 1px solid #e5e7eb; z-index: 10; }}
  header h1 {{ margin: 0 0 6px; font-size: 20px; }}
  header p {{ margin: 0; color: #6b7280; font-size: 13px; }}
  .stats {{ margin: 12px 24px 0; display: flex; gap: 16px; flex-wrap: wrap; font-size: 13px; }}
  .stats b {{ font-size: 16px; }}
  .stats .ok {{ color: #16a34a; }} .stats .bad {{ color: #dc2626; }} .stats .none {{ color: #9ca3af; }}
  .group {{ margin: 28px 24px 12px; font-size: 17px; }}
  .group .cnt {{ color: #9ca3af; font-size: 13px; font-weight: normal; }}
  .grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(180px, 1fr)); gap: 14px; padding: 0 24px; }}
  .card {{ margin: 0; background: #fff; border: 1px solid #e5e7eb; border-radius: 10px; overflow: hidden; }}
  .card img {{ width: 100%; aspect-ratio: 16/10; object-fit: cover; display: block; background: #eee; }}
  figcaption {{ padding: 8px 10px 10px; font-size: 13px; line-height: 1.35; }}
  .no {{ display: inline-block; min-width: 22px; height: 22px; line-height: 22px; text-align: center; background: #111; color: #fff; border-radius: 5px; font-size: 12px; margin-right: 6px; }}
  .dev {{ display: block; color: #9ca3af; font-size: 12px; margin-top: 2px; }}
</style></head>
<body>
<header><h1>封面图审核清单</h1>
<p>只列出「百度图」产品（官网图已确认准、无图产品本来就用 emoji）。请浏览下面卡片，把<b>图不对</b>的<b>编号</b>发回给我，我会批量换成 emoji 占位。</p></header>
<div class="stats">
  <span class="ok">官网图（准）<b>{len(official)}</b></span>
  <span class="bad">百度图（待审）<b>{len(baidu)}</b></span>
  <span class="none">无图（emoji）<b>{len(none)}</b></span>
</div>
{chr(10).join(cards_html)}
</body></html>"""

    out_html = os.path.join(ROOT, "review.html")
    out_map = os.path.join(BASE_DIR, "review_map.json")
    with open(out_html, "w", encoding="utf-8") as f:
        f.write(html)
    json.dump(review_map, open(out_map, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(f"已生成 {out_html}")
    print(f"已生成 {out_map}")
    print(f"统计：官网图 {len(official)} ｜ 百度图待审 {len(baidu)} ｜ 无图 {len(none)}")


if __name__ == "__main__":
    main()
