import json, sys

PRODUCTS = 'src/data/products.json'
NEWS = 'src/data/news.json'

products = json.load(open(PRODUCTS, encoding='utf-8'))
news = json.load(open(NEWS, encoding='utf-8'))

groups = [
    {'keep': 'huawei-eyewear-2', 'remove': ['2'], 'patch': {'name': '华为智能眼镜 2'}},
    {'keep': 'freebuds-pro-4', 'remove': ['huawei-freebuds-pro-4'], 'patch': {}},
    {'keep': 'ai-bose', 'remove': ['ai-93f40f', 'bose-ai', 'qwen-ai'], 'patch': {}},
    {'keep': 'nothing-ear-note', 'remove': ['nothing-ai-recording-earbuds', 'nothing-ai-notetaking-earbuds', 'nothing-ai', 'nothing-ear-note-and-essential'],
     'patch': {}},
]

by_slug = {}
for p in products:
    by_slug.setdefault(p['slug'], []).append(p)

dry = '--apply' not in sys.argv
print('===== 合并计划 =====')
for g in groups:
    keep_items = by_slug.get(g['keep'], [])
    print(f"\n[组] 保留 slug={g['keep']} (现名: {keep_items[0]['name'] if keep_items else '??'})")
    if g['patch']:
        print(f"      补丁: {g['patch']}")
    for r in g['remove']:
        rm_items = by_slug.get(r, [])
        if not rm_items:
            print(f"      ⚠️ remove slug 不存在: {r}")
            continue
        for it in rm_items:
            n = len([x for x in news if x.get('product') == r])
            print(f"      - 删 {r} (名: {it['name']}, 新闻 {n} 条)")

if dry:
    print("\n[dry-run] 未写文件。加 --apply 执行。")
    sys.exit(0)

for g in groups:
    for r in g['remove']:
        for x in news:
            if x.get('product') == r:
                x['product'] = g['keep']
for g in groups:
    if g['patch']:
        for p in products:
            if p['slug'] == g['keep']:
                p.update(g['patch'])
remove_slugs = set()
for g in groups:
    remove_slugs.update(g['remove'])
products = [p for p in products if p['slug'] not in remove_slugs]

seen_url = set()
dedup_news = []
removed_news = 0
for x in news:
    u = x.get('url') or x.get('link') or ''
    if u and u in seen_url:
        removed_news += 1
        continue
    if u:
        seen_url.add(u)
    dedup_news.append(x)
news = dedup_news

valid_slugs = {p['slug'] for p in products}
orphan = [x for x in news if x.get('product') not in valid_slugs]

json.dump(products, open(PRODUCTS, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
json.dump(news, open(NEWS, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)

print(f"\n===== 结果 =====\n产品: {len(products)}")
print(f"新闻: {len(news)} (去重移除 {removed_news} 条)")
print(f"断链新闻: {len(orphan)}")
if orphan:
    for x in orphan[:10]:
        print(f"  ⚠️ {x.get('product')} <- {x.get('title','')[:40]}")
