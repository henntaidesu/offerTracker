# Offer Tracker

**语言 / Language / 言語:** 中文 · [English](README.en.md) · [日本語](README.ja.md)

个人 Offer 管理系统，用于追踪从 TechOffer、OfferBox 等平台收到的 Offer。

- 前端：Vue 3 + Vite + Vue Router（黑色主题，无 UI 库依赖）
- 后端：Python FastAPI
- 数据库：SQLite（默认 `backend/data/offers.db`，可用环境变量 `OFFER_DB` 指定路径）

## 功能

- **概览**：Offer 总数 / 进行中 / 选考中 / 内定、状态分布、每月收到数、来源效果（各平台内定率）、即将到来的日程、回复截止、待办行动
- **Offer 列表**：表格视图（搜索、按状态 / 来源筛选、排序、行内改状态）和看板视图（拖拽卡片切换状态）
- **Offer 详情**：基本信息、意向度评分、一键切换状态、进展时间线（消息、面谈、面试、笔试、内定通知、备注）；状态变更会自动写入时间线；未来时间的记录作为日程显示在概览页
- **エントリーシート**：参照索尼等公司的表单，**每份 ES 自带一套标准内容**（基本信息、学历、语言能力、自己PR / 研究 / 志望动机、编程与资格、备注，全部非必填，定义在 `backend/app/es_standard.py`），已有 ES 启动时自动补齐；标准内容不能删除或改措辞，没有字数限制；**学历**和**自己PR・志望动机**分区里的模块（自己PR、研究テーマ・概要、志望動機、プログラミング言語）都是可管理的卡片：可改名、删除、拖动排序，分区底部的虚线「添加模块」用来添加（名称自己写，生成一个正文框）；新建 ES 默认带齐这些卡片。长文本框高度随内容自动伸缩；另可添加各公司特有的自定义设问（单行 / 长文本 / 单选 / 多选 / 分区标题 / 分组）。按公司建立**版本**（如「索尼版」「三菱版」，可从已有版本复制起步），每个版本有自己的状态、提出期限，并可**关联 Offer**（Offer 详情页会列出关联的版本）。所有回答框**输入后自动保存**（显示字数，不设上限）；点「保存全部修改」会给当前版本留下一条带时间的**保存记录**，可在「保存记录」里查看、恢复（恢复前自动备份当前内容）或删除

- **公司背调（DeepSeek）**：详情页「公司背调」卡片一键生成报告；列表页「批量背调」会对进行中、尚未背调的公司逐个调查，表格中显示背调评分并可按其排序
  - 就职信息：平均年收、职位年收、月薪 / 初任给、奖金、月均加班、有休取得率、离职率 / 勤续年数、平均年龄、远程制度、福利
  - 量化评分：6 个维度各 0–10 分，按权重加权为 0–100 总分（S ≥ 90，A ≥ 80，B ≥ 65，C ≥ 50，其余 D）——薪资待遇 25%、工作生活平衡 20%、经营稳定性 20%、前景与个人成长 15%、口碑与企业文化 15%、外国人友好度 5%；没有依据的维度不计入总分（不再默认 5 分），报告显示「数据依据」占比
  - 客观指标计分（标「数据」）：薪资按厚生劳动省《令和7年赁金构造基本统计调查》新卒初任给（大学卒 262,300 円 / 大学院卒 299,000 円）比较（基本给 + 手当 + 住宅补贴）× 12 + 基本给 × 赏与月数，平均水平 7 分，+12% 满分，固定残業代不计、赏与未知按 4 个月；工作生活平衡按月均加班、年间休日、有休取得率，经营稳定性按离职率、平均勤续、员工数，口碑按 5 分制口碑评分，各自按锚点线性插值后取平均。锚点校准为横河レンタ・リース水平（年休 127 天、加班 15.9h、有休 72%、离职率 2%、勤续 17.4 年、870 人、口碑 3.7–4.0）约 90 分；参数在 `backend/app/research.py` 的 `METRICS` / `SALARY_BASELINE` / `SALARY_SCORE_SLOPE`。前景与外国人友好度（以及缺少指标时的其他维度）由 DeepSeek 按写明的评分标准判断（标「AI」）
  - 已同步的募集要项与企业消息会作为一手资料一起发给 DeepSeek；有 OfferBox 结构化薪资表时，月薪、基本给、固定残業代直接取自募集要项
  - 薪资以卡片显示：月薪总额、基本给 + 手当（对比新卒平均）、赏与月数、预估首年年收、住房支援、对比新卒基准
  - 另含公司概况、财务、口碑、优点 / 风险、面谈时建议确认的问题；报告按公司名保存，同名公司的多条 Offer 共用一份
  - 联网检索：用 Google 搜索（通过本机 Chrome，无需额外 Key；遇到 Google 人机验证时会弹出 Chrome 窗口，手动完成即可），自动识别并爬取公司官网（会社概要、採用、福利厚生、数字で見る等），再抓取 Mynavi、OpenWork、就活会議、転職会議、エン評判等页面；DeepSeek 先逐页提取事实，再汇总成报告，正文中的 [n] 链接到来源网页。住房支援（社宅、住宅手当）只采用网页中有出处的信息；报告会判定是否为派遣 / SES 公司并给出依据。搜索结果缓存一天（`backend/data/search_cache`），请求有间隔限制；被搜索引擎限流时会报错，请稍后重试。一次背调约 1–5 分钟，在后台运行

状态流：新收到 → 考虑中 → 面谈 → 选考中 → 内定 → 已接受 / 已拒绝 / 已结束

## 从 OfferBox / TechOffer 同步

在「Offer 列表」页点击「从 OfferBox 同步」或「从 TechOffer 同步」：

1. 系统弹出一个真实的 Chrome 窗口（独立的浏览器配置，保存在 `backend/data/*_profile`）
2. 在窗口中手动登录（每次同步都由你登录，系统不保存密码或登录会话文件）
3. 登录后自动读取 Offer 列表，写入数据库后关闭窗口

- 只读取 Offer 列表页，不打开消息 / Offer 详情页（不会标记已读），不点击任何按钮
- 按网站上的企业 / Offer ID 去重：新的 Offer 自动新增并记入时间线；已有的 Offer 更新回复截止日期和网站状态
- 网站状态变化时，只有在你没手动改过状态的情况下才自动更新本地状态；备注等你编辑过的内容不会被覆盖
- 出错时查看 `backend/data/<来源>_sync.log`

## 启动

双击 `start.bat`（或在终端运行 `start.bat`）即可：

- 首次运行会自动安装后端 / 前端依赖
- 在同一个窗口中启动后端（http://localhost:10011）和前端（http://localhost:10010），浏览器打开 http://localhost:10010
- 关闭窗口或按 Ctrl+C 即同时停止前后端

API 文档：http://localhost:10011/docs

### DeepSeek 配置

在 [DeepSeek 开放平台](https://platform.deepseek.com/) 创建 API Key，然后任选一种方式配置：

- 在前端「设置」页填写（保存在本地数据库 `backend/data/offers.db`，立即生效）
- 或设置环境变量 `DEEPSEEK_API_KEY`（优先于设置页，需重启后端）

背调模型可在「设置」页的「DeepSeek 模型」下拉框中选择，列表由 DeepSeek 接口（`GET /models`）实时获取，需先配置 API Key。环境变量 `DEEPSEEK_MODEL` 只作为尚未在设置页选择时的默认值；`DEEPSEEK_BASE_URL` 可选（默认 `https://api.deepseek.com`）。

## API

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/offers?q=&status=a,b&source=&sort=` | 列表（sort: updated / received / deadline / salary / rating） |
| POST | `/api/offers` | 新增 |
| GET | `/api/offers/{id}` | 详情（含时间线） |
| PATCH | `/api/offers/{id}` | 部分更新 |
| DELETE | `/api/offers/{id}` | 删除（连同时间线） |
| POST | `/api/offers/{id}/events` | 添加进展记录 |
| DELETE | `/api/events/{id}` | 删除进展记录 |
| GET | `/api/stats` | 概览统计 |
| GET | `/api/research/meta` | 背调配置状态、评分维度与权重 |
| GET / POST | `/api/offers/{id}/research` | 读取 / 生成该 Offer 公司的背调报告 |
| GET / POST / DELETE | `/api/research/batch?refresh=` | 批量背调：进度 / 开始（refresh=true 重做已有报告）/ 停止 |
| GET / POST | `/api/entry-sheets` | ES 列表（含各版本概要）/ 新建（基本信息 + 设问） |
| GET / PUT / DELETE | `/api/entry-sheets/{id}` | 详情（设问、版本、各版本当前回答）/ 更新标题与设问（带 id 的设问保留已有回答；标准设问不可修改）/ 删除 |
| POST / PUT / PATCH / DELETE | `/api/entry-sheets/{id}/cards`, `/cards/order`, `/cards/{cid}` | 学历卡片：添加 / 排序 / 改名 / 删除（返回完整设问列表） |
| POST | `/api/entry-sheets/{id}/versions` | 新建版本（`copy_from` 可复制另一版本的当前回答） |
| PATCH / DELETE | `/api/entry-sheets/{id}/versions/{vid}` | 改名 / 关联 Offer（`offer_id`）/ 状态 / 期限；删除版本 |
| PUT | `/api/entry-sheets/{id}/versions/{vid}/answers/{qid}` | 保存某设问的回答（自动保存，直接覆盖当前内容） |
| GET / POST | `/api/entry-sheets/{id}/versions/{vid}/snapshots` | 保存记录列表 / 新建（保存全部修改，内容无变化则拒绝） |
| GET / DELETE | `/api/entry-sheets/{id}/versions/{vid}/snapshots/{sid}` | 查看某条记录的全部回答 / 删除 |
| POST | `/api/entry-sheets/{id}/versions/{vid}/snapshots/{sid}/restore` | 恢复为该记录（先把当前内容备份成一条记录） |
