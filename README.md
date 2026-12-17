# AI Hardware Hub

AI 硬件产品库 + 新闻时间线。收录国内外在售 / 概念的 AI 硬件，按开发者类型和产品类型分类，支持搜索，每个产品详情页附带按时间倒序的动态新闻时间线。

## 架构

```
数据层   src/data/products.json + news.json（Git 即数据库）
管道层   GitHub Actions 定时采集 → Grok(xAI) 翻译/打标/去重/摘要 → 写回 JSON
展示层   Astro 静态站 → GitHub Pages
```

## 数据模型

### 产品 products.json
```json
{
  "slug": "humane-ai-pin",
  "name": "Humane AI Pin",
  "developer": "Humane",
  "developerType": "venture",        // platform|consumer|venture|indie
  "productType": "pendant",          // glasses|pendant|recorder|translator|companion|toy|earbuds|wearable
  "status": "released",              // released|concept
  "releaseDate": "2024-04-11",
  "price": "$699 + $24/月订阅",
  "cover": "",                        // 图片 URL，空则前端渲染渐变占位
  "website": "https://humane.com",
  "crowdfunding": "",
  "summary": "一句话简介",
  "description": "多段详细描述",
  "tags": ["AI 助手", "可穿戴"]
}
```

### 新闻 news.json
```json
{
  "id": "n-001",
  "title": "标题",
  "date": "2024-04-11",
  "source": "The Verge",
  "url": "https://...",
  "product": "humane-ai-pin",   // 关联产品 slug，可为空
  "type": "发布",                 // 发布|评测|融资|收购|采访|舆论|更新
  "summary": "中文摘要"
}
```

## 分类映射

### 开发者类型 developerType（按「主业基因」判断，一个公司只归一类）

| key | 名称 | 判断标准 |
|---|---|---|
| `platform` | 模型/平台大厂 | 主业是大模型/AI 平台，硬件是模型入口（OpenAI、字节豆包、百度、阿里、Google、讯飞） |
| `consumer` | 消费电子/硬件厂商 | 主业是硬件，AI 赋能现有产品（苹果、三星、小米、华为、Meta、索尼、Anker、韶音、漫步者） |
| `venture` | AI 明星创业公司 | 为 AI 硬件而生的新公司，创始人有大厂/知名背景或大额融资（Humane、Rabbit、Limitless、Friend） |
| `indie` | 独立新锐/众筹起家 | 为 AI 硬件而生的草根团队，靠众筹/社媒让单品出圈（Plaud、时空壶、Omi、LOOI） |

> 打标时边界产品（Meta、讯飞、小米等）按产品母体的主业判断，必要时人工纠偏。

### 产品类型 productType（按市场主流品类，不强制统一维度）

- `glasses` AI 眼镜 · `earbuds` AI 耳机 · `recorder` AI 录音 · `translator` AI 翻译 · `ring` 智能戒指 · `pendant` AI 挂件/随身助手 · `robot` AI 机器人 · `toy` AI 玩具/教育 · `other` 其他

## 本地开发

```bash
npm install
npm run dev      # http://localhost:4321
npm run build    # 产出 dist/
```

## 数据说明

当前 products.json / news.json 为**示例数据**（真实产品与事件，约截止 2025 年），新闻 URL 使用媒体主题页作为可信占位，采集管道上线后会自动填充精确文章链接并持续更新。

## 下一步（规划中）

- [ ] 采集管道：GitHub Actions cron 抓 RSS / Kickstarter / 新闻源
- [ ] Grok 接入：xAI API 翻译成中文、打标、去重、摘要、状态变更检测
- [ ] 部署：GitHub Pages + 自动构建
