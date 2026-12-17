#!/usr/bin/env python3
"""产品封面图补全：用百度图片搜索获取产品图 URL（只存 URL，不下载）。

对每个缺 cover 的产品：
  1) 百度图片搜索「产品名 品牌」
  2) 过滤掉 logo / 图标 / 素材类结果
  3) 优先标题包含产品名/品牌关键词的结果，取 middleURL（百度图片 CDN，约 500px，支持外链）

用法：
  python scripts/covers.py            # 补全所有缺封面的产品
  python scripts/covers.py --limit 20 # 只处理 20 个
  python scripts/covers.py --force    # 覆盖已有封面
"""

import json
import os
import re
import sys
import time

import requests

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PRODUCTS_PATH = os.path.join(BASE_DIR, "..", "src", "data", "products.json")

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Referer": "https://image.baidu.com/",
}

BAD_WORDS = ["logo", "图标", "矢量", "免抠", "素材", "表情包", "icon", "png图片", "下载",
             "简笔画", "手绘", "壁纸", "插画", "矢量图", "海报", "广告", "banner"]

# 带水印 / 低质量 UGC 或电商图源（重度降权）
BAD_HOSTS = ["zhihu", "xiaohongshu", "xhscdn", "weibo", "csdn", "douyin", "bilibili",
             "hdslb", "smzdm", "toutiao", "weixin", "jianshu", "360doc", "51cto",
             "taobao", "tmall", "jd.com", "pinduoduo", "1688", "xianyu", "dangdang",
             "京东", "淘宝", "天猫", "拼多多", "闲鱼", "苏宁"]

# 聚合/UGC 平台（中度降权：质量参差、常带水印）
MEH_HOSTS = ["mbd.baidu.com", "baijiahao.baidu.com", "sohu.com", "163.com", "qq.com",
             "zhuanlan", "toutiao"]

# 专业科技媒体 / 官方来源（加权）
GOOD_HOSTS = ["vrtuoluo", "ithome", "leikeji", "ifanr", "36kr", "pconline", "zol.com",
              "cnbeta", "theverge", "engadget", "techcrunch", "arstechnica",
              "9to5mac", "9to5google", "xda-developers", "wired.com", "cnet.com",
              "digitaltrends", "nowre.com", "sina.com", "ifeng.com", "yankodesign",
              "geeky-gadgets", "engadget.com", "apple.com", "samsung.com", "huawei.com",
              "xiaomi.com", "meta.com", "google.com", "sony.com", "garmin.com"]


def search_images(query, rn=20):
    params = {
        "tn": "resultjson_com", "logid": "1", "ipn": "rj", "ct": "201326592",
        "is": "", "fp": "result", "word": query, "queryWord": query, "cl": "2",
        "lm": "-1", "ie": "utf-8", "oe": "utf-8", "adpicid": "", "st": "-1",
        "z": "", "ic": "", "hd": "", "latest": "", "copyright": "", "s": "",
        "se": "", "tab": "", "width": "", "height": "", "face": "0", "istype": "2",
        "qc": "", "nc": "1", "expermode": "", "nojc": "", "isAsync": "",
        "pn": "0", "rn": str(rn), "gsm": "1e", "time": "", "t": "1",
    }
    r = requests.get("https://image.baidu.com/search/acjson", params=params,
                     headers=HEADERS, timeout=15)
    r.raise_for_status()
    j = json.loads(r.text.replace("\\'", "'"))
    return [d for d in j.get("data", []) if d]


def pick_image(items, product):
    name = (product.get("name") or "").strip()
    dev = (product.get("developer") or "").strip()

    # 关键词：产品名拆出的英文/中文 token（长度 >= 2）
    tokens = [t for t in re.split(r"[\s\-_/×|（）()、，,]+", name) if len(t) >= 2]
    brand_tokens = [t for t in re.split(r"[\s×/]+", dev) if len(t) >= 2]
    keywords = tokens + brand_tokens

    def score(it):
        title = (it.get("fromPageTitleEnc") or "").lower()
        host = (it.get("fromURLHost") or "").lower()
        if any(w in title or w in host for w in BAD_WORDS):
            return -10
        s = 0
        for kw in keywords:
            if kw.lower() in title:
                s += 2
        # 名字全称命中优先
        if name.lower() and name.lower() in title:
            s += 3
        # 来源域名：专业媒体/官网加分，UGC/电商重降，聚合平台中降
        if host and any(h in host for h in BAD_HOSTS):
            s -= 6
        elif host and any(h in host for h in GOOD_HOSTS):
            s += 3
        elif host and any(h in host for h in MEH_HOSTS):
            s -= 2
        # 命中产品官网域名额外加分
        site_host = ""
        try:
            from urllib.parse import urlparse
            site_host = urlparse(product.get("website") or "").netloc.lower()
        except Exception:
            pass
        if site_host and host and site_host in host:
            s += 4
        # 尺寸与比例：卡片为 16:9 裁剪，横图更友好；太小或无尺寸信息略降
        try:
            w = int(it.get("width") or 0)
            h = int(it.get("height") or 0)
            if w and h:
                ratio = w / h
                if 1.1 <= ratio <= 2.2:
                    s += 1
                elif ratio < 0.7:
                    s -= 2
                if min(w, h) < 250:
                    s -= 2
        except Exception:
            pass
        return s

    scored = []
    for it in items:
        url = (it.get("middleURL") or it.get("thumbURL") or "").strip()
        if not url.startswith("http"):
            continue
        if "img" not in url and "baidu" not in url:
            # 也接受其他来源的直接图片 URL
            if not re.search(r"\.(jpg|jpeg|png|webp)", url, re.I):
                continue
        scored.append((score(it), url, it.get("fromPageTitleEnc", "")))
    if not scored:
        return ""
    scored.sort(key=lambda x: x[0], reverse=True)
    best = scored[0]
    if best[0] < 0:
        return ""
    return best[1]


def main():
    limit = None
    if "--limit" in sys.argv:
        limit = int(sys.argv[sys.argv.index("--limit") + 1])
    force = "--force" in sys.argv

    products = json.load(open(PRODUCTS_PATH, encoding="utf-8"))
    todo = [p for p in products if force or not (p.get("cover") or "").startswith("http")]
    if limit:
        todo = todo[:limit]
    print(f"待补封面 {len(todo)} 个")

    ok, fail = 0, 0
    for i, p in enumerate(todo, 1):
        name = p.get("name", "")
        dev = (p.get("developer") or "").strip()
        # 查询词：产品名 + 品牌（如果产品名里没包含品牌）
        query = f"{name} {dev}".strip() if dev and dev.lower() not in name.lower() else name
        try:
            items = search_images(query)
            url = pick_image(items, p)
            if not url:
                # 兜底：仅用产品名再搜一次
                items = search_images(name)
                url = pick_image(items, p)
            if url:
                p["cover"] = url
                ok += 1
                print(f"  [{i}/{len(todo)}] {name} → {url[:80]}")
            else:
                fail += 1
                print(f"  [{i}/{len(todo)}] {name} 未找到")
        except Exception as e:
            fail += 1
            print(f"  [{i}/{len(todo)}] {name} 失败: {e}")
        time.sleep(0.4)
        if i % 20 == 0:
            json.dump(products, open(PRODUCTS_PATH, "w", encoding="utf-8"), ensure_ascii=False, indent=2)

    json.dump(products, open(PRODUCTS_PATH, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(f"完成：补 {ok} 个，失败/未找到 {fail} 个")


if __name__ == "__main__":
    main()
