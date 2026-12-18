#!/usr/bin/env python3
"""产品封面图补全（v2）：官网优先 + 百度图片搜索兜底，只存 URL 不下载。

对每个缺 cover（或 --force）的产品：
  1) 官网抓图：请求 product.website，解析 og:image / <img>，优先「文件名或 alt 含产品名 token
     或产品形态词」的图，过滤 logo/icon/wordmark/svg，验证可访问
  2) 百度图片搜索兜底：过滤素材/新闻配图类标题、UGC/电商/门户来源，优先专业媒体与官网域名
  3) 校验可访问（content-type 为图片）后写入 cover

用法：
  python scripts/covers.py                     # 补全所有缺封面的产品
  python scripts/covers.py --limit 20          # 只处理 20 个
  python scripts/covers.py --force             # 覆盖已有封面（全量重抓）
  python scripts/covers.py --force --product BubblePal   # 只重抓名字包含该关键词的产品
"""

import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urljoin, urlparse

import requests

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PRODUCTS_PATH = os.path.join(BASE_DIR, "..", "src", "data", "products.json")

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
}
BAIDU_HEADERS = {**HEADERS, "Referer": "https://image.baidu.com/"}

BAD_WORDS = ["logo", "图标", "矢量", "免抠", "素材", "表情包", "icon", "png图片", "下载",
             "简笔画", "手绘", "壁纸", "插画", "矢量图", "海报", "广告", "banner"]

# 图片文件名/路径中的坏标记（官网抓图时直接跳过）
BAD_IMG_TOKENS = ["logo", "icon", "favicon", "wordmark", "sprite", "placeholder",
                  "avatar", "loading", "spinner", "qrcode", "wechat", "share"]

# 新闻配图/非产品图标题（百度兜底时直接排除）
TITLE_BAD = ["生产一线", "工厂", "流水线", "生产线", "车间", "记者", "摄)", "摄影",
             "直播", "销售额", "发布会现场", "展台", "翻车", "召回", "路透",
             "stock photo", "shutterstock", "getty"]

# 带水印 / 低质量 UGC 或电商图源（重度降权）
BAD_HOSTS = ["zhihu", "xiaohongshu", "xhscdn", "weibo", "csdn", "douyin", "bilibili",
             "hdslb", "smzdm", "toutiao", "weixin", "jianshu", "360doc", "51cto",
             "taobao", "tmall", "jd.com", "pinduoduo", "1688", "xianyu", "dangdang",
             "京东", "淘宝", "天猫", "拼多多", "闲鱼", "苏宁", "shutterstock",
             "gettyimages", "dreamstime", "123rf", "vecteezy"]

# 聚合/UGC 平台（中度降权：质量参差、常带水印）
MEH_HOSTS = ["mbd.baidu.com", "baijiahao.baidu.com", "sohu.com", "163.com", "qq.com",
             "zhuanlan", "toutiao", "sina.com", "ifeng.com", "huxiu", "tmtpost"]

# 专业科技媒体 / 官方来源（加权）
GOOD_HOSTS = ["vrtuoluo", "ithome", "leikeji", "ifanr", "36kr", "pconline", "zol.com",
              "cnbeta", "theverge", "engadget", "techcrunch", "arstechnica",
              "9to5mac", "9to5google", "xda-developers", "wired.com", "cnet.com",
              "digitaltrends", "nowre.com", "yankodesign", "geeky-gadgets",
              "apple.com", "samsung.com", "huawei.com", "xiaomi.com", "meta.com",
              "google.com", "sony.com", "garmin.com"]

# 产品类型英文词（官网图匹配用）
TYPE_WORDS = {
    "glasses": ["glasses", "glass", "eyewear"],
    "earbuds": ["earbud", "buds", "headphone", "earphone", "headset"],
    "ring": ["ring"],
    "pendant": ["pendant", "necklace", "locket", "clip"],
    "recorder": ["recorder", "note", "pin", "mic"],
    "translator": ["translat", "translator"],
    "robot": ["robot", "bot"],
    "toy": ["toy", "plush", "pal"],
    "wearable": ["watch", "band", "strap"],
    "other": [],
}


def norm_img(u):
    import html as _html
    u = _html.unescape((u or "").strip())
    if u.startswith("//"):
        u = "https:" + u
    return u


def img_ok(url):
    """确认图片 URL 可访问且返回图片。"""
    try:
        r = requests.get(url, headers=HEADERS, timeout=10, stream=True)
        ct = (r.headers.get("content-type") or "").lower()
        ok = r.status_code == 200 and ("image" in ct or url.lower().split("?")[0].endswith(
            (".jpg", ".jpeg", ".png", ".webp")))
        r.close()
        return ok
    except Exception:
        return False


def name_tokens(product):
    name = (product.get("name") or "").strip()
    dev = (product.get("developer") or "").strip()
    toks = []
    for t in re.split(r"[\s\-_/×|（）()、，,]+", name):
        t = t.strip().lower()
        if len(t) >= 3 and re.search(r"[a-z0-9]", t):
            toks.append(t)
    for t in re.split(r"[\s×/]+", dev):
        t = t.strip().lower()
        if len(t) >= 3 and re.search(r"[a-z0-9]", t):
            toks.append(t)
    # 去掉过于泛化的词
    toks = [t for t in toks if t not in ("ai", "pro", "max", "mini", "plus", "the", "智能", "的")]
    return list(dict.fromkeys(toks))


# ---------------- 官网产品页查找 ----------------

NON_PRODUCT_PATH = re.compile(
    r"(news|blog|press|support|help|cart|login|search|about|contact|legal|privacy|"
    r"terms|careers|investor|sitemap|warranty|repair|trade-in|compare)", re.I)

_SITEMAP_CACHE = {}


def _dkey(d):
    """把 releaseDate（如 '2026-09-17' / '2024' / ''）转成可比较的整数，用于排序。"""
    m = re.match(r"(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?", (d or "").strip())
    if not m:
        return 0
    return int(m.group(1)) * 10000 + int(m.group(2) or 1) * 100 + int(m.group(3) or 1)


def _match_tokens(product):
    """产品页 URL 匹配用 token：产品名英文 token + slug 拼音 token + 型号数字，去掉品牌词和泛化词。"""
    dev = (product.get("developer") or "").lower()
    toks = set(name_tokens(product))
    name = (product.get("name") or "").lower()
    for m in re.findall(r"\d+", name):
        toks.add(m)
    slug = (product.get("slug") or "").lower()
    for t in re.split(r"[^a-z0-9]+", slug):
        if len(t) >= 2:
            toks.add(t)
    toks = {t for t in toks if t and t != dev and t not in
            ("ai", "pro", "max", "mini", "plus", "the", "for", "and", "with", "gen", "series")}
    return toks


def _score_path(path, toks):
    """按 path 分段打分：token 作为完整段 +2，段前缀 +1，段内子串 +0.5。"""
    segs = [s for s in re.split(r"[/\-_.]+", path) if s]
    s = 0.0
    for t in toks:
        if t in segs:
            s += 2
        elif any(seg.startswith(t) for seg in segs):
            s += 1
        elif any(t in seg for seg in segs):
            s += 0.5
    return s


def fetch_sitemap_urls(origin):
    """解析官网 sitemap.xml（含 index 递归一层），返回所有页面 URL。"""
    if origin in _SITEMAP_CACHE:
        return _SITEMAP_CACHE[origin]
    base = origin.rstrip("/")
    try:
        r = requests.get(base + "/sitemap.xml", headers=HEADERS, timeout=12)
        if r.status_code != 200:
            _SITEMAP_CACHE[origin] = []
            return []
        txt = r.text
    except Exception:
        _SITEMAP_CACHE[origin] = []
        return []

    locs = re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", txt)
    if "<sitemapindex" in txt:
        all_urls = []
        for sub in locs[:60]:
            try:
                r2 = requests.get(sub, headers=HEADERS, timeout=12)
                if r2.status_code == 200:
                    all_urls += re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", r2.text)
            except Exception:
                continue
        out = list(dict.fromkeys(all_urls))
    else:
        out = list(dict.fromkeys(locs))
    _SITEMAP_CACHE[origin] = out
    return out


def find_product_page(product):
    """找产品的精确官网产品页 URL；找不到返回空串。

    顺序：website 已是产品页 → sitemap 匹配 → 官网首页找含产品名的链接。
    """
    site = (product.get("website") or "").strip()
    if not site.startswith("http"):
        return ""
    path = urlparse(site).path or "/"
    # 已是产品页（非品牌首页 / 非语言首页）
    if not re.match(r"^/([a-z]{2}(-[a-z]{2})?)?/?$", path):
        return site

    toks = _match_tokens(product)
    if not toks:
        return ""

    # 1) sitemap 匹配
    origin = f"{urlparse(site).scheme}://{urlparse(site).netloc}"
    urls = fetch_sitemap_urls(origin)
    if urls:
        scored = []
        for u in urls:
            p = urlparse(u).path.lower()
            if not p or p == "/":
                continue
            if NON_PRODUCT_PATH.search(p):
                continue
            s = _score_path(p, toks)
            if s > 0:
                scored.append((s, -len(p), u))
        if scored:
            scored.sort(reverse=True)
            return scored[0][2]

    # 2) 官网首页找含产品名的链接（覆盖 sitemap 为空/失效的中小品牌）
    try:
        r = requests.get(site, headers=HEADERS, timeout=12)
        if r.status_code < 400:
            html = r.text[:800000]
            best = ""
            best_s = 0
            for m in re.findall(r'<a[^>]+href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', html, re.S):
                href, text = m
                hay = (href + " " + text).lower()
                s = sum(1 for t in toks if t in hay)
                if s > best_s:
                    best_s = s
                    best = urljoin(site, href.strip())
            if best and best_s >= 2:
                return best
    except Exception:
        pass
    return ""


def pick_website_image(site, product):
    """官网抓图：返回官网产品页里最像「该产品主图」的图片 URL，找不到返回 ''。"""
    if not site.startswith("http"):
        return ""
    try:
        r = requests.get(site, headers=HEADERS, timeout=12)
        if r.status_code >= 400:
            return ""
        html = r.text[:800000]
    except Exception:
        return ""

    dev_low = (product.get("developer") or "").lower()
    toks = [t for t in name_tokens(product) if t not in dev_low]
    type_words = TYPE_WORDS.get(product.get("productType") or "", [])

    cands = []
    # og:image / twitter:image
    for m in re.findall(
            r'<meta[^>]+(?:property|name)=["\'](?:og:image|twitter:image)(?::url)?["\'][^>]+'
            r'content=["\']([^"\']+)', html):
        cands.append((norm_img(urljoin(site, m)), "og"))
    # img 标签（src / data-src / srcset 取第一个）
    for tag in re.findall(r'<img[^>]*>', html):
        m = re.search(r'(?:src|data-src|data-original|srcset)=["\']([^"\']+)["\']', tag)
        if not m:
            continue
        u = m.group(1).split(",")[0].strip().split(" ")[0]
        alt = ""
        am = re.search(r'alt=["\']([^"\']*)["\']', tag)
        if am:
            alt = am.group(1).lower()
        cands.append((norm_img(urljoin(site, u)), alt))

    scored = []
    seen = set()
    for u, alt in cands:
        if not u.startswith("http") or u in seen:
            continue
        seen.add(u)
        low = u.lower()
        hay = low + " " + alt
        # 跳过 svg / 图标 / logo 类（路径任意段命中都跳过，如 /assets/product-icon/）
        if re.search(r"\.svg(\?|$)", low):
            continue
        path = low.split("?")[0]
        if any(b in path for b in BAD_IMG_TOKENS):
            continue
        if any(b in alt for b in BAD_IMG_TOKENS):
            continue
        s = 0
        for t in toks:
            if t in hay:
                s += 5
        for w in type_words:
            if w in hay:
                s += 3
        if not toks and not type_words:
            s += 1
        # 尺寸参数 w= / width= 大的略加分（避免 256px 小图）
        wm = re.search(r"[?&](?:w|width|wid)=(\d+)", low)
        if wm and int(wm.group(1)) >= 600:
            s += 2
        if s > 0:
            scored.append((s, u))

    scored.sort(key=lambda x: -x[0])
    checked = 0
    for s, u in scored:
        if checked >= 5:
            break
        checked += 1
        if img_ok(u):
            return u
    return ""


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
                     headers=BAIDU_HEADERS, timeout=15)
    r.raise_for_status()
    j = json.loads(r.text.replace("\\'", "'"))
    return [d for d in j.get("data", []) if d]


def pick_image(items, product):
    name = (product.get("name") or "").strip()
    tokens = name_tokens(product)

    site_host = ""
    try:
        from urllib.parse import urlparse
        site_host = urlparse(product.get("website") or "").netloc.lower()
    except Exception:
        pass

    def score(it):
        title = (it.get("fromPageTitleEnc") or "").lower()
        host = (it.get("fromURLHost") or "").lower()
        if any(w in title or w in host for w in BAD_WORDS):
            return -10
        if any(w in title for w in TITLE_BAD):
            return -10
        s = 0
        for kw in tokens:
            if kw in title:
                s += 2
        if name.lower() and name.lower() in title:
            s += 3
        if host and any(h in host for h in BAD_HOSTS):
            s -= 6
        elif host and any(h in host for h in GOOD_HOSTS):
            s += 3
        elif host and any(h in host for h in MEH_HOSTS):
            s -= 2
        if site_host and host and site_host in host:
            s += 4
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
            if not re.search(r"\.(jpg|jpeg|png|webp)", url, re.I):
                continue
        scored.append((score(it), url))
    if not scored:
        return ""
    scored.sort(key=lambda x: x[0], reverse=True)
    for s, url in scored[:3]:
        if s >= 0 and img_ok(url):
            return url
    return ""


# ---------------- AI 封面审查（DeepSeek 视觉模型） ----------------

REVIEW_API_URL = "https://api.deepseek.com/chat/completions"
REVIEW_MODEL = "deepseek-flash"
REVIEW_SYSTEM = (
    "你是 AI 硬件产品库的图片审查员。给定一个产品名和一张封面图，判断这张图是不是「该产品本身的"
    "商品图/产品图/官方渲染图/清晰实拍图」。\n"
    "判否（ok=false）的情况：图片主体是其他产品或无关物品、新闻/发布会现场照、生产车间/流水线、"
    "人物合影、Logo/图标/示意图、无关配图、型号明显不对（如图是手表但产品是戒指/耳机/眼镜）。\n"
    "只输出 JSON，不要任何其他文字：{\"ok\": true或false, \"reason\": \"一句话理由\"}"
)


def _parse_json(text):
    m = re.search(r"\{[^{}]*\}", (text or "").strip(), re.S)
    if m:
        try:
            return json.loads(m.group(0))
        except Exception:
            pass
    try:
        return json.loads(text or "")
    except Exception:
        return None


def judge_cover(name, image_url):
    """用 DeepSeek 视觉模型判断封面图是否是该产品的产品图。

    返回 (ok, reason)：ok=True 准确、False 不准、None 判断失败（此时采用图，不因审查故障丢图）。
    """
    key = os.environ.get("DEEPSEEK_API_KEY", "")
    if not key or not (image_url or "").startswith("http"):
        return None, ""
    payload = {
        "model": REVIEW_MODEL,
        "messages": [
            {"role": "system", "content": REVIEW_SYSTEM},
            {"role": "user", "content": [
                {"type": "text", "text": f"产品名：{name}\n请判断下面这张封面图是不是这个产品的产品图。"},
                {"type": "image_url", "image_url": {"url": image_url}},
            ]},
        ],
        "temperature": 0,
    }
    headers = {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
    }
    try:
        r = requests.post(REVIEW_API_URL, json=payload, headers=headers, timeout=60)
        r.raise_for_status()
        content = r.json()["choices"][0]["message"]["content"]
        data = _parse_json(content)
        if not data or "ok" not in data:
            return None, ""
        return bool(data.get("ok")), (data.get("reason") or "").strip()
    except Exception:
        return None, ""


def find_cover(p):
    # 1) 官网产品页优先（先找精确产品页 URL，再抓 og:image），抓到后 AI 审查
    page = find_product_page(p)
    if page:
        url = pick_website_image(page, p)
        if url:
            ok, reason = judge_cover(p.get("name", ""), url)
            if ok is not False:
                return url, "官网"
    # 2) 百度兜底，抓到后 AI 审查，不准的丢弃
    name = p.get("name", "")
    dev = (p.get("developer") or "").strip()
    query = f"{name} {dev}".strip() if dev and dev.lower() not in name.lower() else name
    url = ""
    try:
        items = search_images(query)
        url = pick_image(items, p)
        if not url:
            items = search_images(name)
            url = pick_image(items, p)
    except Exception:
        url = ""
    if url:
        ok, reason = judge_cover(name, url)
        if ok is False:
            print(f"  [审查] {name} 图不准（{reason}）→ 丢弃")
            return "", "百度"
        return url, "百度"
    return "", "百度"


def main():
    limit = None
    if "--limit" in sys.argv:
        limit = int(sys.argv[sys.argv.index("--limit") + 1])
    force = "--force" in sys.argv
    product_kw = None
    if "--product" in sys.argv:
        product_kw = sys.argv[sys.argv.index("--product") + 1].lower()

    products = json.load(open(PRODUCTS_PATH, encoding="utf-8"))
    todo = [p for p in products if force or not (p.get("cover") or "").startswith("http")]
    if product_kw:
        todo = [p for p in todo if product_kw in (p.get("name") or "").lower()]
    if limit:
        todo = todo[:limit]
    print(f"待补封面 {len(todo)} 个")

    ok, fail = 0, 0
    workers = int(os.environ.get("COVERS_WORKERS", "6"))
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(find_cover, p): (i, p) for i, p in enumerate(todo, 1)}
        for fut in as_completed(futs):
            i, p = futs[fut]
            name = p.get("name", "")
            try:
                url, src = fut.result()
                if url:
                    p["cover"] = url
                    ok += 1
                    print(f"  [{i}/{len(todo)}] {name} → [{src}] {url[:85]}")
                else:
                    fail += 1
                    print(f"  [{i}/{len(todo)}] {name} 未找到")
            except Exception as e:
                fail += 1
                print(f"  [{i}/{len(todo)}] {name} 失败: {e}")
            done = ok + fail
            if done and done % 20 == 0:
                json.dump(products, open(PRODUCTS_PATH, "w", encoding="utf-8"), ensure_ascii=False, indent=2)

    json.dump(products, open(PRODUCTS_PATH, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(f"完成：补 {ok} 个，失败/未找到 {fail} 个")


if __name__ == "__main__":
    main()
