# 🤖 AI Hardware Hub

> 收录国内外在售 / 概念的 AI 硬件产品，持续追踪每个产品的动态新闻。
> 数据由定时任务自动采集、AI 打标去重，网站自动部署上线。

## 🔗 链接

| 项目 | 地址 |
|---|---|
| 🌐 **网站** | <https://cindy-yuchen.github.io/ai-hardware-hub/> |
| 📦 **仓库** | <https://github.com/cindy-yuchen/ai-hardware-hub> |

## 🖥️ 网页功能

| 页面 | 说明 |
|---|---|
| **首页** | 统计看板（收录产品 / 已发布 / 概念 / 动态新闻 / 最新更新时间）＋ 最新动态新闻 ＋ 最新产品，两者都支持「3 天 / 7 天 / 30 天」切换 |
| **全部产品** | 大卡片列表（封面 ＋ 开发者 ＋ 品名 ＋ 简介 ＋ 价格 ＋「已发布 / 概念」角标），支持「状态 × 开发者类型」组合筛选 |
| **分类页** | 按产品类型分 10 类，顶部导航一键进入 |
| **搜索** | 导航栏右侧放大镜搜索框，输入回车后跳到「关于「xxx」的搜索结果」页，按产品名 / 公司 / 关键词匹配 |
| **产品详情** | 封面 ＋ 状态标签 ＋ 信息栏（价格 / 官网 / 众筹 / 发布时间）＋ 多段介绍 ＋ 舆论洞察 ＋ 动态新闻时间线（按时间倒序，带来源和超链接） |

每个产品卡片点进去就是详情页，详情页的新闻会随着采集持续增长。

## ⏰ 定时任务（触发时间）

数据采集跑在 GitHub Actions（GitHub 自带的云端机器）上，无需自己的服务器。

| Workflow | 触发时间 | 做什么 |
|---|---|---|
| **Collect AI Hardware** | **每 6 小时自动**（北京时间 02:00 / 08:00 / 14:00 / 20:00） | 全流程采集：发现新产品、追踪已有产品动态、生成舆论洞察、补价格 / 官网 / 封面，写回后自动部署 |
| **Deploy to GitHub Pages** | 每次 push 到 main 自动触发 | 构建 Astro 静态站并发布到 GitHub Pages |
| **Enrich Product Descriptions** | **每天一次**（北京时间 13:00） | 批量扩写产品介绍（只处理描述过短的产品） |
| **Fill Product Websites** | **每天一次**（北京时间 15:00） | 批量补全产品官网链接（只处理缺官网的产品） |
| **Review Cover Images** | **每周一**（北京时间 17:00） | 用 AI 全量审查封面图，清掉不准的 |

> 全部任务都自动跑，日常无需人工操作：采集每 6 小时一次，描述 / 官网每天补全，封面每周审查，跑完自动写回数据、自动部署上线。

## 🛠️ 脚本

脚本都在 `scripts/` 目录，由上面的 workflow 调用（也可本地手动跑）。

| 脚本 | 作用 |
|---|---|
| `collect.py` | **主采集脚本**。一次跑完全部轨道：A 发现新产品 → B 追踪已有产品动态 → C 舆论洞察 → D 价格补全 → F 官网补全 → G 封面补全（含 AI 审查）。写回 `products.json` / `news.json` |
| `covers.py` | 封面图抓取：官网产品页优先 → 百度图片兜底 → 抓到后用 AI 审查，不准的丢弃 |
| `review_ai.py` | 用 DeepSeek 视觉模型独立审查已有封面图，判断「图是不是该产品的产品图」，不准的清空（回退 emoji） |
| `enrich.py` | 批量扩写产品介绍（多段式：背景 / 形态 / 功能 / 场景 / 评价） |
| `websites.py` | 批量补全产品官网链接（品牌映射 ＋ AI 搜索） |
| `audit.py` | 只读质量审计：扫出漏网的泛称、缺价格 / 官网 / 描述等脏数据 |

> 所有脚本通过环境变量 `DEEPSEEK_API_KEY` 调用 DeepSeek（翻译、打标、去重、审查），key 存在 GitHub Secrets 里，不进代码。

## 📡 数据源

采集脚本从三类来源抓数据，全部是公开 RSS / 搜索，不需要爬虫。

### ① 媒体 RSS（37 家，全量抓取后由 AI 筛出 AI 硬件相关）

**国外（25 家）**

The Verge · TechCrunch · Engadget · 9to5Mac · 9to5Google · XDA · Wired · Ars Technica · CNET · Digital Trends · TechRadar · Tom's Guide · Tom's Hardware · Android Authority · Android Central · MacRumors · ZDNet · VentureBeat · Gizmodo · Mashable · SlashGear · PhoneArena · Hackaday · Liliputing · The Information

**国内（12 家）**

爱范儿 · 量子位 · IT之家 · 雷峰网 · 钛媒体 · 少数派 · InfoQ · 36氪 · 机器之心 · 极客公园 · 雷科技 · 智东西

> 36氪、机器之心、极客公园、雷科技、智东西的官方 RSS 已失效，改用 Google News 的 `site:域名` 搜索替代。

### ② Google News 关键词（19 组，按 `when:1y` 近一年检索）

用于**广撒网发现新产品**：

| 语言 | 关键词 |
|---|---|
| 英文 | AI hardware · AI smart glasses · AI earbuds · AI smart ring · AI companion robot · AI wearable · AI recorder · AI translator · AI toy · AI pendant |
| 中文 | AI 眼镜 · AI 耳机 · 智能戒指 · AI 机器人 · AI 硬件 · AI 录音 · AI 翻译机 · AI 玩具 · AI 陪伴 |

### ③ 众筹平台（Google News `site:` 搜索，近 30 天）

概念 / 新品的主要来源：

| 平台 | 查询 |
|---|---|
| Kickstarter | `site:kickstarter.com AI OR GPT OR LLM` |
| Indiegogo | `site:indiegogo.com AI OR GPT OR LLM` |

> Kickstarter / Indiegogo 的官方 RSS 和 API 都被 Cloudflare 拦截（返回 403），只能通过 Google News 间接抓「被媒体报道过的众筹项目」。用宽泛词「AI / GPT / LLM」而非固定品类词，避免漏掉眼镜、戒指之外的 AI 新品（美甲机、NAS、桌面 CNC、AI 掌机等）。

## ⚙️ 数据处理流程（筛选 → 归类 → 去重）

每次采集，数据要过下面几道关卡才会写进库里。

### 1️⃣ 粗筛（关键词）

标题 / 摘要必须**同时**含「AI 词」和「硬件词」，快速排除纯 AI 软件、AI 政策等非硬件内容。

| 类型 | 关键词 |
|---|---|
| AI 词 | ai · smart · intelligent · gpt · llm · 大模型 · 智能 · 智慧 |
| 硬件词 | glass · earbud · ring · robot · wearable · watch · 眼镜 · 耳机 · 戒指 · 机器人… |

### 2️⃣ AI 判断 ＋ 归类（DeepSeek）

对粗筛通过的候选，DeepSeek 判断「是不是新的消费级 AI 硬件」，是则提取并打标：

- 产品名、品牌、价格、状态（已发布 / 概念）
- **开发者类型**（4 类，见下）
- **产品类型**（10 类，见下）

### 3️⃣ 写入前校验（validate_product）

不合格的直接丢弃，进不了库：

- 缺名称或缺品牌
- 传闻（传闻 / 据传 / 爆料 / 疑似 / rumored…）
- 非 AI 硬件（纯 AR 观影 / 投屏眼镜、VR / MR 头显）
- 泛称（「XX 硬件」「带摄像头的 XX」、纯品类词、品牌 ＋ 品类但无具体型号）
- 无品牌（未知 / 未披露）
- 分类不在枚举内

### 4️⃣ 去重

- **产品去重**：名称规范化（小写、去空格标点、保留中英文）后比对——纯名称相同 / 去掉品牌后相同 / 只差「智能、AI、品类词」→ 判定同款合并（如 `Omi` 与 `Omi 挂件`）
- **新闻去重**：同 URL 或同标题只采一次（防同一条新闻被多个产品 / 跨源转载重复收录）
- **链接去重**：`seen_links.json` 记录已处理过的候选链接，近一年查询不会每轮重复调 DeepSeek

### 5️⃣ 占位条目自动改名

描述性名称（如「OpenAI 与 Jony Ive 合作设备」）会标为占位条目，自动生成搜索别名去跟踪新闻；等新闻里出现官方型号名，自动把产品名改成「品牌 ＋ 型号」，slug 不变（详情页链接不断）。

## 🏷️ 分类体系

采集时 AI 按下面两套标准给产品打标（也写在 `collect.py` 的提示词里）。

### 开发者类型（4 类，一个公司只归一类，按「主业基因」判断）

| key | 名称 | 判断标准 |
|---|---|---|
| `platform` | 模型 / 平台大厂 | 主业是大模型 / AI 平台（OpenAI、字节豆包、百度、阿里、Google、讯飞、Meta） |
| `consumer` | 消费电子 / 硬件厂商 | 主业是硬件（苹果、三星、小米、华为、索尼、Anker、韶音、漫步者） |
| `venture` | AI 明星创业公司 | 为 AI 硬件而生的新公司，创始人知名或大额融资（Humane、Rabbit、Limitless、Friend） |
| `indie` | 独立新锐 / 众筹起家 | 草根团队，靠众筹 / 社媒出圈（Plaud、时空壶、Omi、LOOI） |

### 产品类型（10 类，按市场主流品类）

| key | 名称 |
|---|---|
| `glasses` | AI 眼镜 |
| `earbuds` | AI 耳机 |
| `recorder` | AI 录音 |
| `translator` | AI 翻译 |
| `ring` | 智能戒指 |
| `pendant` | AI 挂件 |
| `robot` | AI 机器人 |
| `toy` | AI 玩具 / 教育 |
| `wearable` | 手表手环 |
| `other` | 其他 |

## 🧱 技术栈

- **展示层**：Astro 静态站，部署到 GitHub Pages
- **数据层**：JSON 文件（Git 即数据库，采集脚本直接写回）
- **采集**：GitHub Actions ＋ Python 脚本
- **AI**：DeepSeek（翻译 / 打标 / 去重 / 摘要 / 视觉审查）

## 💻 本地开发

```bash
npm install       # 安装依赖
npm run dev       # 本地预览 http://localhost:4321
npm run build     # 构建静态产物到 dist/
```

数据结构：产品在 `src/data/products.json`，新闻在 `src/data/news.json`，最新更新时间在 `src/data/meta.json`。
