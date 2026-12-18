#!/usr/bin/env python3
"""产品库质量审计：只读扫描 products.json，输出问题清单（不修改数据）。

检查项：
  - 描述性泛称名（以「硬件/设备/产品/方案」结尾，如「钉钉AI助理硬件」）
  - 疑似非 AI（观影/巨幕/投屏/头显等纯 AR/VR 类）
  - 缺封面 / 缺官网 / 缺发布日期
  - 已发布但无价格
  - 描述过短（< 80 字）
  - 重复产品名

用法：python scripts/audit.py
"""

import json
import os
import re
from collections import defaultdict

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PRODUCTS_PATH = os.path.join(BASE_DIR, "..", "src", "data", "products.json")


def normalize(s):
    return re.sub(r"[\s\-_()（）【】\[\]·.、,，:：/]+", "", (s or "").lower())


def main():
    ps = json.load(open(PRODUCTS_PATH, encoding="utf-8"))
    issues = defaultdict(list)
    for p in ps:
        name = p.get("name") or ""
        low = name.lower()
        if re.search(r"(硬件|设备|产品|方案)$", name):
            issues["描述性泛称名"].append(name)
        if re.search(r"观影|巨幕|投屏|头显|birdbath|vision\s*pro|quest", low):
            issues["疑似非 AI（AR/VR 观影）"].append(name)
        if not (p.get("developer") or "").strip():
            issues["缺厂商"].append(name)
        if not (p.get("cover") or "").startswith("http"):
            issues["缺封面"].append(name)
        if not (p.get("website") or "").startswith("http"):
            issues["缺官网"].append(name)
        if not p.get("releaseDate"):
            issues["缺发布日期"].append(name)
        if p.get("status") == "released" and (p.get("price") or "") in ("", "未公布", "价格未公布"):
            issues["已发布但无价格"].append(name)
        if len(p.get("description") or "") < 80:
            issues["描述过短(<80字)"].append(name)

    dup = defaultdict(list)
    for p in ps:
        dup[normalize(p.get("name") or "")].append(p.get("name") or "")
    dups = [v for v in dup.values() if len(v) > 1]

    print(f"产品总数 {len(ps)}")
    for k, v in issues.items():
        print(f"- {k}: {len(v)}")
        if v:
            print("    " + "、".join(v[:8]) + (" …" if len(v) > 8 else ""))
    print(f"- 重复产品名: {len(dups)}")
    for d in dups[:5]:
        print("    " + " / ".join(d))


if __name__ == "__main__":
    main()
