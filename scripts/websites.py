#!/usr/bin/env python3
"""补全产品官网/商品链接。

两层策略：
  1) 品牌域名映射（确定性，无需 API）：developer / name 命中知名品牌关键词 → 直接填官网。
  2) DeepSeek 批量知识补全（需要 DEEPSEEK_API_KEY）：对剩余产品每批 25 个，凭知识输出官网；不确定则空。

用法：
  python scripts/websites.py                 # 品牌映射 + DeepSeek 批量补全
  python scripts/websites.py --no-deepseek  # 只跑品牌映射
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

# 品牌关键词 → 官网首页（按关键词长度降序匹配）
BRAND_SITES = {
    # 大厂 / 平台
    "apple": "https://www.apple.com",
    "苹果": "https://www.apple.com",
    "samsung": "https://www.samsung.com",
    "三星": "https://www.samsung.com",
    "huawei": "https://consumer.huawei.com",
    "华为": "https://consumer.huawei.com",
    "xiaomi": "https://www.mi.com",
    "小米": "https://www.mi.com",
    "meta": "https://www.meta.com",
    "google": "https://store.google.com",
    "谷歌": "https://store.google.com",
    "microsoft": "https://www.microsoft.com",
    "微软": "https://www.microsoft.com",
    "amazon": "https://www.amazon.com",
    "亚马逊": "https://www.amazon.com",
    "alexa": "https://www.amazon.com",
    "sony": "https://www.sony.com",
    "索尼": "https://www.sony.com",
    "lg": "https://www.lg.com",
    "panasonic": "https://www.panasonic.com",
    "松下": "https://www.panasonic.com",
    "philips": "https://www.philips.com",
    "飞利浦": "https://www.philips.com",
    "lenovo": "https://www.lenovo.com",
    "联想": "https://www.lenovo.com",
    "bose": "https://www.bose.com",
    "jbl": "https://www.jbl.com",
    "motorola": "https://www.motorola.com",
    "摩托罗拉": "https://www.motorola.com",
    "honor": "https://www.honor.com",
    "荣耀": "https://www.honor.com",
    "oppo": "https://www.oppo.com",
    "vivo": "https://www.vivo.com",
    "meizu": "https://www.meizu.com",
    "魅族": "https://www.meizu.com",
    "casio": "https://www.casio.com",
    "卡西欧": "https://www.casio.com",
    "garmin": "https://www.garmin.com",
    "佳明": "https://www.garmin.com",
    "zepp": "https://www.zepp.com",
    "华米": "https://www.zepp.com",
    "iflytek": "https://www.iflytek.com",
    "科大讯飞": "https://www.iflytek.com",
    "讯飞": "https://www.iflytek.com",
    "百度": "https://www.baidu.com",
    "baidu": "https://www.baidu.com",
    "小度": "https://xiaodu.baidu.com",
    "xiaodu": "https://xiaodu.baidu.com",
    "字节跳动": "https://www.bytedance.com",
    "字节": "https://www.bytedance.com",
    "bytedance": "https://www.bytedance.com",
    "youdao": "https://www.youdao.com",
    "有道": "https://www.youdao.com",
    "小天才": "https://www.okii.com",
    "readboy": "https://www.readboy.com",
    "读书郎": "https://www.readboy.com",
    "步步高": "https://www.eebbk.com",
    "openai": "https://openai.com",
    # 消费电子 / 硬件品牌
    "anker": "https://www.anker.com",
    "安克": "https://www.anker.com",
    "eufy": "https://www.eufy.com",
    "shokz": "https://www.shokz.com",
    "韶音": "https://www.shokz.com",
    "edifier": "https://www.edifier.com",
    "漫步者": "https://www.edifier.com",
    "1more": "https://www.1more.com",
    "万魔": "https://www.1more.com",
    "ray-ban": "https://www.ray-ban.com",
    "rayban": "https://www.ray-ban.com",
    "雷朋": "https://www.ray-ban.com",
    "oakley": "https://www.oakley.com",
    "nothing": "https://nothing.tech",
    "ezviz": "https://www.ezviz.com",
    "萤石": "https://www.ezviz.com",
    # AI 硬件创业公司
    "xreal": "https://www.xreal.com",
    "nreal": "https://www.xreal.com",
    "rokid": "https://www.rokid.com",
    "乐奇": "https://www.rokid.com",
    "inmo": "https://www.inmo.tech",
    "影目": "https://www.inmo.tech",
    "rayneo": "https://www.rayneo.cn",
    "雷鸟": "https://www.rayneo.cn",
    "even realities": "https://www.evenrealities.com",
    "brilliant labs": "https://brilliant.xyz",
    "vuzix": "https://www.vuzix.com",
    "rabbit": "https://www.rabbit.tech",
    "humane": "https://humane.com",
    "plaud": "https://www.plaud.ai",
    "limitless": "https://www.limitless.ai",
    "oura": "https://ouraring.com",
    "ringconn": "https://www.ringconn.com",
    "timekettle": "https://www.timekettle.co",
    "时空壶": "https://www.timekettle.co",
    "pocketalk": "https://pocketalk.com",
    "vasco": "https://vasco-electronics.com",
    "living.ai": "https://living.ai",
    "living ai": "https://living.ai",
    "keyi tech": "https://www.keyirobot.com",
    "可以科技": "https://www.keyirobot.com",
    "folotoy": "https://www.folotoy.com",
    "miko": "https://www.miko.ai",
    "tozo": "https://www.tozo.com",
    "baseus": "https://www.baseus.com",
    "倍思": "https://www.baseus.com",
    "ugreen": "https://www.ugreen.com",
    "绿联": "https://www.ugreen.com",
    "soundcore": "https://www.soundcore.com",
    "elgato": "https://www.elgato.com",
    "insta360": "https://www.insta360.com",
    "影石": "https://www.insta360.com",
    "dji": "https://www.dji.com",
    "大疆": "https://www.dji.com",
}


def match_brand(text):
    t = (text or "").lower()
    for kw in sorted(BRAND_SITES, key=len, reverse=True):
        if kw in t:
            return BRAND_SITES[kw]
    return ""


def apply_brand_sites(products):
    count = 0
    for p in products:
        if (p.get("website") or "").startswith("http"):
            continue
        url = match_brand(p.get("developer", "")) or match_brand(p.get("name", ""))
        if url:
            p["website"] = url
            count += 1
            print(f"  [品牌] {p['name']} → {url}")
    return count


WEBSITE_SYSTEM = (
    "你是 AI 硬件产品专家。给定一批产品（名称+品牌），输出每个产品的官方网站或商品页链接。\n"
    "要求：\n"
    "- 只输出你有把握的真实 URL（以 https:// 开头）；不确定就填空字符串，不要编造。\n"
    "- 优先品牌官网或该产品的官方产品页；不确定具体产品页时给品牌官网即可。\n"
    "只输出 JSON 数组（不要 markdown 代码块），每个元素：\n"
    '{"name": "产品名（与输入完全一致）", "website": "https://..."}'
)


def call_deepseek(messages, temperature=0):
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


def enrich_with_deepseek(products, batch_size=25):
    empty = [p for p in products if not (p.get("website") or "").startswith("http")]
    count = 0
    for i in range(0, len(empty), batch_size):
        batch = empty[i:i + batch_size]
        names = "\n".join(f"- {p['name']}（{p.get('developer', '')}）" for p in batch)
        try:
            content = call_deepseek([
                {"role": "system", "content": WEBSITE_SYSTEM},
                {"role": "user", "content": "请为这些产品输出官网链接：\n" + names},
            ])
            items = parse_json_array(content)
        except Exception as e:
            print(f"  批次 {i//batch_size + 1} 失败: {e}")
            continue
        by_name = {}
        for it in items:
            nm = (it.get("name") or "").strip()
            if nm:
                by_name[nm] = (it.get("website") or "").strip()
        for p in batch:
            url = by_name.get(p["name"].strip(), "")
            if not url:
                for nm, u in by_name.items():
                    if nm and (nm in p["name"] or p["name"] in nm):
                        url = u
                        break
            if url.startswith("http") and len(url) > 12:
                p["website"] = url
                count += 1
                print(f"  [AI] {p['name']} → {url}")
        time.sleep(1)
    return count


def main():
    use_deepseek = "--no-deepseek" not in sys.argv
    products = json.load(open(PRODUCTS_PATH, encoding="utf-8"))

    before = sum(1 for p in products if (p.get("website") or "").startswith("http"))
    print(f"当前有官网：{before}/{len(products)}")
    c1 = apply_brand_sites(products)
    print(f"品牌映射补 {c1} 个")
    c2 = 0
    if use_deepseek and os.environ.get("DEEPSEEK_API_KEY"):
        c2 = enrich_with_deepseek(products)
        print(f"DeepSeek 批量补 {c2} 个")
    elif use_deepseek:
        print("无 DEEPSEEK_API_KEY，跳过 AI 补全")

    json.dump(products, open(PRODUCTS_PATH, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    after = sum(1 for p in products if (p.get("website") or "").startswith("http"))
    print(f"完成：有官网 {after}/{len(products)}")


if __name__ == "__main__":
    main()
