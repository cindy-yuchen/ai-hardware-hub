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
import sys
from collections import defaultdict

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)
PRODUCTS_PATH = os.path.join(BASE_DIR, "..", "src", "data", "products.json")

from collect import canonical_developer, _model_signal


def normalize(s):
    return re.sub(r"[\s\-_()（）【】\[\]·.、,，:：/]+", "", (s or "").lower())


GENERIC_HINTS = ["智能眼镜", "ai眼镜", "ai耳机", "智能戒指", "ai戒指", "录音耳机", "翻译机",
                 "陪伴机器人", "ai挂件", "随身设备", "ai硬件", "智能手环", "智能手表", "词典笔",
                 "玩具", "学习机", "故事机", "闹钟", "早教机", "儿童手表", "学伴机", "随身助手",
                 "录音笔", "录音卡", "录音豆", "翻译", "耳机", "眼镜", "戒指", "手表", "手环",
                 "挂件", "机器人", "音箱", "鼠标",
                 "小度", "天猫精灵", "豆包", "夸克", "小爱", "星火", "文心", "通义", "混元", "讯飞", "iflytek"]


def is_brand_category_generic(name, developer, product_type):
    """「品牌+AI+品类」泛称：去品牌+子品牌+AI+品类词后只剩代际/纯数字/空（AI 眼镜除外）"""
    if product_type == "glasses":
        return False
    s = normalize(name)
    d = normalize(developer)
    if d:
        s = s.replace(d, "", 1)
    s = re.sub(r"ai|smart|智能", "", s)
    for w in GENERIC_HINTS:
        s = s.replace(normalize(w), "")
    s = re.sub(r"第[一二三四五六七八九十\d]+代", "", s)
    s = re.sub(r"[2-9]\s*代", "", s)
    s = re.sub(r"f\d+$", "", s)
    s = re.sub(r"[\s\-_.]+", "", s)
    return not s or re.fullmatch(r"\d+", s)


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
        if re.search(r"f\d{1,2}$", low):
            issues["代际编号编造(F后缀)"].append(name)
        if re.search(r"(教育版|海外版|消费版|国内版|国际版|充电盒\s*AI\s*版)$", name):
            issues["版本变体后缀(疑似编造)"].append(name)
        if is_brand_category_generic(name, p.get("developer") or "", p.get("productType") or ""):
            issues["品牌+AI+品类泛称"].append(name)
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

    # 中英文同款重复：品牌归一化 + 品类 + 型号信号相同（如 华为 FreeBuds Pro 4 vs Huawei FreeBuds Pro 4）
    cn_en = defaultdict(list)
    for p in ps:
        dev = canonical_developer(p.get("developer") or "")
        pt = p.get("productType") or ""
        sig = _model_signal(p.get("name") or "", p.get("developer") or "")
        if sig:
            cn_en[(dev, pt, sig)].append(p.get("name") or "")
    cn_en_dups = {k: v for k, v in cn_en.items() if len(v) > 1}

    # 同型号前缀出现多个 F 代际 → 批量编造
    gen_groups = defaultdict(list)
    for p in ps:
        m = re.search(r"^(.*?)f\d{1,2}$", (p.get("name") or "").lower())
        if m:
            gen_groups[m.group(1)].append(p.get("name") or "")
    fabric = {k: v for k, v in gen_groups.items() if len(v) >= 3}

    print(f"产品总数 {len(ps)}")
    for k, v in issues.items():
        print(f"- {k}: {len(v)}")
        if v:
            print("    " + "、".join(v[:8]) + (" …" if len(v) > 8 else ""))
    print(f"- 重复产品名: {len(dups)}")
    for d in dups[:5]:
        print("    " + " / ".join(d))
    print(f"- 中英文同款重复: {len(cn_en_dups)} 组")
    for k, v in list(cn_en_dups.items())[:10]:
        print("    " + " / ".join(v))
    print(f"- 同型号批量代际编造: {len(fabric)} 组")
    for k, v in list(fabric.items())[:5]:
        print("    " + f"{k}…: " + "、".join(v[:3]) + (f"（共{len(v)}个）" if len(v) > 3 else ""))


if __name__ == "__main__":
    main()
