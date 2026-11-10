# Offer Tracker

个人 Offer 管理系统，用于追踪从 TechOffer、OfferBox 等平台收到的 Offer。

- 前端：Vue 3 + Vite + Vue Router（黑色主题，无 UI 库依赖）
- 后端：Python FastAPI
- 数据库：SQLite（默认 `backend/data/offers.db`，可用环境变量 `OFFER_DB` 指定路径）

## 功能

- **概览**：Offer 总数 / 进行中 / 选考中 / 内定、状态分布、每月收到数、来源效果（各平台内定率）、即将到来的日程、回复截止、待办行动
- **Offer 列表**：表格视图（搜索、按状态 / 来源筛选、排序、行内改状态）和看板视图（拖拽卡片切换状态）
- **Offer 详情**：基本信息、意向度评分、一键切换状态、进展时间线（消息、面谈、面试、笔试、内定通知、备注）；状态变更会自动写入时间线；未来时间的记录作为日程显示在概览页

状态流：新收到 → 考虑中 → 面谈 → 选考中 → 内定 → 已接受 / 已拒绝 / 已结束

## 启动

双击 `start.bat`（或在终端运行 `start.bat`）即可：

- 首次运行会自动安装后端 / 前端依赖
- 在同一个窗口中启动后端（http://localhost:10011）和前端（http://localhost:10010），浏览器打开 http://localhost:10010
- 关闭窗口或按 Ctrl+C 即同时停止前后端

API 文档：http://localhost:10011/docs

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
