#!/usr/bin/env python3
"""规范化产品 slug：压缩连续连字符，并同步 news 的 product 关联。

用法：
    python3 scripts/normalize_slugs.py            # dry-run，只打印不写回
    python3 scripts/normalize_slugs.py --apply    # 写回 products.json / news.json

与 collect.py 的 slugify 保持同一规则：小写、连续非字母数字压成一个连字符、去首尾。
仅重算「slug 含连续连字符（--）」的产品，重算后若与其它 slug 冲突则追加 name 的 md5 后缀保证唯一。
"""
import json
import re
import hashlib
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "src", "data")
PRODUCTS = os.path.join(DATA, "products.json")
NEWS = os.path.join(DATA, "news.json")


def slugify(name):
    return re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def main():
    apply = "--apply" in sys.argv
    products = load(PRODUCTS)
    news = load(NEWS)

    dirty = [p for p in products if re.search(r"-{2,}", p.get("slug", ""))]
    clean = [p for p in products if not re.search(r"-{2,}", p.get("slug", ""))]
    used = {p["slug"] for p in clean}
    mapping = {}

    for p in dirty:
        name = p.get("name", "")
        base = slugify(name) or "product"
        if base not in used:
            final = base
        else:
            h = hashlib.md5(name.encode()).hexdigest()[:6]
            final = f"{base}-{h}"
            i = 2
            while final in used:
                final = f"{base}-{h}-{i}"
                i += 1
        used.add(final)
        mapping[p["slug"]] = final

    changed = {o: n for o, n in mapping.items() if o != n}
    print(f"待重算产品数: {len(mapping)}，实际变化: {len(changed)}")
    for old, new in changed.items():
        print(f"  {old!r} -> {new!r}")

    affected_news = sum(1 for n in news if n.get("product") in mapping)
    print(f"受影响 news 条数: {affected_news}")

    if not apply:
        print("\n[dry-run] 未写回。加 --apply 正式执行。")
        return

    for p in products:
        if p["slug"] in mapping:
            p["slug"] = mapping[p["slug"]]
    for n in news:
        if n.get("product") in mapping:
            n["product"] = mapping[n["product"]]

    with open(PRODUCTS, "w", encoding="utf-8") as f:
        json.dump(products, f, ensure_ascii=False, indent=2)
    with open(NEWS, "w", encoding="utf-8") as f:
        json.dump(news, f, ensure_ascii=False, indent=2)
    print(f"\n已写回 products.json / news.json（重算 {len(mapping)} 个 slug）")


if __name__ == "__main__":
    main()
