# Offer Tracker

[日本語](README.md) · **中文** · [English](README.en.md)

在自己电脑上运行的 Web 应用，把求职中收到的 Offer（スカウト）集中管理在一处。

## 安装与启动

需要先安装 [Git](https://git-scm.com/) 和 [Google Chrome](https://www.google.com/chrome/)。Python 和 Node.js 不用自己装，启动脚本会自动准备。

**macOS**（终端）

```bash
git clone https://github.com/henntaidesu/offerTracker.git && cd offerTracker && ./mac-start.sh
```

**Windows**（命令提示符或 PowerShell）

```bat
cmd /c "git clone https://github.com/henntaidesu/offerTracker.git && cd offerTracker && windows-start.bat"
```

首次启动要几分钟。启动完成后在浏览器打开 **<http://localhost:10010>**，按「欢迎使用」界面选好语言和学历即可开始。

以后再启动时，运行 `offerTracker` 文件夹里的 `mac-start.sh` / `windows-start.bat`。详细说明见手册[第 3 章](docs/getting-started.zh-CN.md#3-启动退出与更新)。

![概览（仪表盘）](docs/images/getting-started/16-dashboard.png)

## 主要功能

- **Offer 管理**：列表、详情、状态与进展、图片 / 视频、备注
- **求职网站同步**：从 OfferBox、TechOffer 导入 Offer 和消息，在应用里回复、接受・辞退
- **AI**（DeepSeek 或 ChatGPT）：公司背调与评分、整理待办、起草回复、视频 / 音频总结、面谈提问
- **邮件**：Gmail 收发，自动按公司分配
- **日程**：面试和截止日期提醒，与 Google / iCloud 日历双向同步
- **エントリーシート**：基础版和各公司专用版
- 所有数据保存在本机（SQLite）；界面语言：日本語 / 中文 / English；支持 macOS / Windows

## 使用手册

带截图的完整说明在 **[使用手册](docs/getting-started.zh-CN.md)**，可以直接在 GitHub 上阅读；应用左侧菜单的「使用手册」页面也是同样的内容。

| 想做的事 | 看哪一章 |
|---|---|
| 安装、启动、退出、更新应用 | [第 2 章 事先准备](docs/getting-started.zh-CN.md#2-事先准备)、[第 3 章 启动、退出与更新](docs/getting-started.zh-CN.md#3-启动退出与更新) |
| 弄清楚界面上每个菜单去哪里 | [第 5 章 界面总览](docs/getting-started.zh-CN.md#5-界面总览) |
| 连接 AI、求职网站、邮箱、日历 | [第 6 章 设置](docs/getting-started.zh-CN.md#6-设置) |
| 把 Offer 加进来（同步或手动） | [第 7 章 添加 Offer](docs/getting-started.zh-CN.md#7-添加-offer) |
| 查找、筛选、比较所有 Offer | [第 8 章 Offer 列表](docs/getting-started.zh-CN.md#8-offer-列表) |
| 管理一家公司的状态、日程、资料、备注 | [第 9 章 Offer 详情页](docs/getting-started.zh-CN.md#9-offer-详情页) |
| 让 AI 调查公司、整理消息里的待办 | [第 10 章 AI 功能](docs/getting-started.zh-CN.md#10-ai-功能) |
| 收发邮件、让 AI 起草回复 | [第 11 章 邮件](docs/getting-started.zh-CN.md#11-邮件) |
| 看所有公司的日程、设置提醒 | [第 12 章 日历与提醒](docs/getting-started.zh-CN.md#12-日历与提醒) |
| 一眼看清整体进度 | [第 13 章 概览（仪表盘）](docs/getting-started.zh-CN.md#13-概览仪表盘) |
| 写 ES、为每家公司准备专用版本 | [第 14 章 ES 报名表](docs/getting-started.zh-CN.md#14-es-报名表) |
| 准备面试时的反向提问 | [第 15 章 面谈提问](docs/getting-started.zh-CN.md#15-面谈提问) |
| 备份、迁移、清空数据 | [第 16 章 数据存放位置与备份](docs/getting-started.zh-CN.md#16-数据存放位置与备份) |
| 遇到问题 | [第 17 章 常见问题（FAQ）](docs/getting-started.zh-CN.md#17-常见问题faq) |

<details>
<summary>完整目录</summary>

1. [本手册的使用方法](docs/getting-started.zh-CN.md#1-本手册的使用方法)
    - [1-1 最短上手路线](docs/getting-started.zh-CN.md#1-1-最短上手路线)
    - [1-2 各章内容一览](docs/getting-started.zh-CN.md#1-2-各章内容一览)
    - [1-3 本手册的写法约定](docs/getting-started.zh-CN.md#1-3-本手册的写法约定)
2. [事先准备](docs/getting-started.zh-CN.md#2-事先准备)
    - [2-1 必需的东西](docs/getting-started.zh-CN.md#2-1-必需的东西)
    - [2-2 按需准备的东西](docs/getting-started.zh-CN.md#2-2-按需准备的东西)
    - [2-3 获取应用](docs/getting-started.zh-CN.md#2-3-获取应用)
3. [启动、退出与更新](docs/getting-started.zh-CN.md#3-启动退出与更新)
    - [3-1 启动](docs/getting-started.zh-CN.md#3-1-启动)
    - [3-2 启动失败时](docs/getting-started.zh-CN.md#3-2-启动失败时)
    - [3-3 退出](docs/getting-started.zh-CN.md#3-3-退出)
    - [3-4 更新应用](docs/getting-started.zh-CN.md#3-4-更新应用)
    - [3-5 可选的环境变量](docs/getting-started.zh-CN.md#3-5-可选的环境变量)
    - [3-6 安全注意事项](docs/getting-started.zh-CN.md#3-6-安全注意事项)
4. [首次设置](docs/getting-started.zh-CN.md#4-首次设置)
    - [4-1 界面上的内容](docs/getting-started.zh-CN.md#4-1-界面上的内容)
    - [4-2 操作步骤](docs/getting-started.zh-CN.md#4-2-操作步骤)
    - [4-3 可能遇到的情况](docs/getting-started.zh-CN.md#4-3-可能遇到的情况)
    - [4-4 设置完成之后](docs/getting-started.zh-CN.md#4-4-设置完成之后)
5. [界面总览](docs/getting-started.zh-CN.md#5-界面总览)
    - [5-1 侧边栏的组成](docs/getting-started.zh-CN.md#5-1-侧边栏的组成)
    - [5-2 导航项一览](docs/getting-started.zh-CN.md#5-2-导航项一览)
    - [5-3 导航项上的角标](docs/getting-started.zh-CN.md#5-3-导航项上的角标)
    - [5-4 收起和展开侧边栏](docs/getting-started.zh-CN.md#5-4-收起和展开侧边栏)
    - [5-5 「新增 Offer」按钮](docs/getting-started.zh-CN.md#5-5-新增-offer按钮)
    - [5-6 新版本提示框](docs/getting-started.zh-CN.md#5-6-新版本提示框)
    - [5-7 窗口很窄时](docs/getting-started.zh-CN.md#5-7-窗口很窄时)
    - [5-8 右下角的提示](docs/getting-started.zh-CN.md#5-8-右下角的提示)
    - [5-9 确认对话框](docs/getting-started.zh-CN.md#5-9-确认对话框)
    - [5-10 使用手册页的用法](docs/getting-started.zh-CN.md#5-10-使用手册页的用法)
6. [设置](docs/getting-started.zh-CN.md#6-设置)
    - [6-1 打开设置页与保存规则](docs/getting-started.zh-CN.md#6-1-打开设置页与保存规则)
    - [6-2 常规](docs/getting-started.zh-CN.md#6-2-常规)
    - [6-3 求职网站](docs/getting-started.zh-CN.md#6-3-求职网站)
    - [6-4 Gmail 邮箱](docs/getting-started.zh-CN.md#6-4-gmail-邮箱)
    - [6-5 日历同步](docs/getting-started.zh-CN.md#6-5-日历同步)
    - [6-6 AI 模型](docs/getting-started.zh-CN.md#6-6-ai-模型)
    - [6-7 系统管理](docs/getting-started.zh-CN.md#6-7-系统管理)
    - [6-8 Slack 通知](docs/getting-started.zh-CN.md#6-8-slack-通知)
7. [添加 Offer](docs/getting-started.zh-CN.md#7-添加-offer)
    - [7-1 从求职网站同步（OfferBox / TechOffer）](docs/getting-started.zh-CN.md#7-1-从求职网站同步offerbox--techoffer)
    - [7-2 手动添加](docs/getting-started.zh-CN.md#7-2-手动添加)
8. [Offer 列表](docs/getting-started.zh-CN.md#8-offer-列表)
    - [8-1 筛选与排序](docs/getting-started.zh-CN.md#8-1-筛选与排序)
    - [8-2 表格的每一列](docs/getting-started.zh-CN.md#8-2-表格的每一列)
9. [Offer 详情页](docs/getting-started.zh-CN.md#9-offer-详情页)
    - [9-1 如何打开与页面结构](docs/getting-started.zh-CN.md#9-1-如何打开与页面结构)
    - [9-2 头部信息与按钮](docs/getting-started.zh-CN.md#9-2-头部信息与按钮)
    - [9-3 选考状态](docs/getting-started.zh-CN.md#9-3-选考状态)
    - [9-4 标签页一览](docs/getting-started.zh-CN.md#9-4-标签页一览)
    - [9-5 概览标签](docs/getting-started.zh-CN.md#9-5-概览标签)
    - [9-6 日程标签](docs/getting-started.zh-CN.md#9-6-日程标签)
    - [9-7 图片 / 视频标签](docs/getting-started.zh-CN.md#9-7-图片--视频标签)
    - [9-8 备注标签](docs/getting-started.zh-CN.md#9-8-备注标签)
    - [9-9 在求职网站上接受或辞退 Offer](docs/getting-started.zh-CN.md#9-9-在求职网站上接受或辞退-offer)
10. [AI 功能](docs/getting-started.zh-CN.md#10-ai-功能)
    - [10-1 使用前提](docs/getting-started.zh-CN.md#10-1-使用前提)
    - [10-2 公司背调](docs/getting-started.zh-CN.md#10-2-公司背调)
    - [10-3 AI 分析](docs/getting-started.zh-CN.md#10-3-ai-分析)
    - [10-4 消息标签](docs/getting-started.zh-CN.md#10-4-消息标签)
    - [10-5 视频与音频分析](docs/getting-started.zh-CN.md#10-5-视频与音频分析)
    - [10-6 自动处理](docs/getting-started.zh-CN.md#10-6-自动处理)
    - [10-7 AI 出错时怎么办](docs/getting-started.zh-CN.md#10-7-ai-出错时怎么办)
11. [邮件](docs/getting-started.zh-CN.md#11-邮件)
    - [11-1 使用前提](docs/getting-started.zh-CN.md#11-1-使用前提)
    - [11-2 获取邮件](docs/getting-started.zh-CN.md#11-2-获取邮件)
    - [11-3 获取邮件会不会改动 Gmail](docs/getting-started.zh-CN.md#11-3-获取邮件会不会改动-gmail)
    - [11-4 邮件页的布局](docs/getting-started.zh-CN.md#11-4-邮件页的布局)
    - [11-5 把邮件分配到公司](docs/getting-started.zh-CN.md#11-5-把邮件分配到公司)
    - [11-6 Offer 详情里的邮件](docs/getting-started.zh-CN.md#11-6-offer-详情里的邮件)
    - [11-7 回复、转发与写邮件](docs/getting-started.zh-CN.md#11-7-回复转发与写邮件)
    - [11-8 用 AI 回复和起草](docs/getting-started.zh-CN.md#11-8-用-ai-回复和起草)
    - [11-9 定时发送与发件箱](docs/getting-started.zh-CN.md#11-9-定时发送与发件箱)
    - [11-10 回复求职网站上的消息](docs/getting-started.zh-CN.md#11-10-回复求职网站上的消息)
    - [11-11 AI 学习写信习惯](docs/getting-started.zh-CN.md#11-11-ai-学习写信习惯)
    - [11-12 注意事项](docs/getting-started.zh-CN.md#11-12-注意事项)
12. [日历与提醒](docs/getting-started.zh-CN.md#12-日历与提醒)
    - [12-1 打开日历与页面布局](docs/getting-started.zh-CN.md#12-1-打开日历与页面布局)
    - [12-2 查看某一天和某个日程](docs/getting-started.zh-CN.md#12-2-查看某一天和某个日程)
    - [12-3 在日历页添加、编辑和删除日程](docs/getting-started.zh-CN.md#12-3-在日历页添加编辑和删除日程)
    - [12-4 提醒与桌面通知](docs/getting-started.zh-CN.md#12-4-提醒与桌面通知)
    - [12-5 与外部日历同步后的行为](docs/getting-started.zh-CN.md#12-5-与外部日历同步后的行为)
13. [概览（仪表盘）](docs/getting-started.zh-CN.md#13-概览仪表盘)
    - [13-1 需要处理的公司](docs/getting-started.zh-CN.md#13-1-需要处理的公司)
    - [13-2 五个数字卡片](docs/getting-started.zh-CN.md#13-2-五个数字卡片)
    - [13-3 状态分布](docs/getting-started.zh-CN.md#13-3-状态分布)
    - [13-4 每月收到 Offer](docs/getting-started.zh-CN.md#13-4-每月收到-offer)
    - [13-5 来源效果](docs/getting-started.zh-CN.md#13-5-来源效果)
    - [13-6 即将到来的日程](docs/getting-started.zh-CN.md#13-6-即将到来的日程)
    - [13-7 回复截止](docs/getting-started.zh-CN.md#13-7-回复截止)
    - [13-8 待办行动](docs/getting-started.zh-CN.md#13-8-待办行动)
14. [ES 报名表](docs/getting-started.zh-CN.md#14-es-报名表)
    - [14-1 基础版与公司专用版的关系](docs/getting-started.zh-CN.md#14-1-基础版与公司专用版的关系)
    - [14-2 「ES 报名表」页的布局](docs/getting-started.zh-CN.md#14-2-es-报名表页的布局)
    - [14-3 填写与自动保存](docs/getting-started.zh-CN.md#14-3-填写与自动保存)
    - [14-4 「基本信息」分区](docs/getting-started.zh-CN.md#14-4-基本信息分区)
    - [14-5 「学历」分区](docs/getting-started.zh-CN.md#14-5-学历分区)
    - [14-6 「其他内容」分区](docs/getting-started.zh-CN.md#14-6-其他内容分区)
    - [14-7 卡片的添加、改名、排序与删除](docs/getting-started.zh-CN.md#14-7-卡片的添加改名排序与删除)
    - [14-8 在 Offer 详情页创建公司专用版](docs/getting-started.zh-CN.md#14-8-在-offer-详情页创建公司专用版)
    - [14-9 公司专用版的编辑界面](docs/getting-started.zh-CN.md#14-9-公司专用版的编辑界面)
    - [14-10 对照基础版与还原](docs/getting-started.zh-CN.md#14-10-对照基础版与还原)
    - [14-11 添加和删除本公司专用模块](docs/getting-started.zh-CN.md#14-11-添加和删除本公司专用模块)
    - [14-12 用 AI 按公司改写](docs/getting-started.zh-CN.md#14-12-用-ai-按公司改写)
    - [14-13 删除与重新创建公司专用版](docs/getting-started.zh-CN.md#14-13-删除与重新创建公司专用版)
    - [14-14 注意事项](docs/getting-started.zh-CN.md#14-14-注意事项)
15. [面谈提问](docs/getting-started.zh-CN.md#15-面谈提问)
    - [15-1 打开方式](docs/getting-started.zh-CN.md#15-1-打开方式)
    - [15-2 页面布局](docs/getting-started.zh-CN.md#15-2-页面布局)
    - [15-3 通用问题与公司专属问题](docs/getting-started.zh-CN.md#15-3-通用问题与公司专属问题)
    - [15-4 载入推荐问题](docs/getting-started.zh-CN.md#15-4-载入推荐问题)
    - [15-5 添加问题](docs/getting-started.zh-CN.md#15-5-添加问题)
    - [15-6 编辑、标为重点、复制与删除](docs/getting-started.zh-CN.md#15-6-编辑标为重点复制与删除)
    - [15-7 按范围查看：通用问题与公司专属问题](docs/getting-started.zh-CN.md#15-7-按范围查看通用问题与公司专属问题)
    - [15-8 搜索与筛选](docs/getting-started.zh-CN.md#15-8-搜索与筛选)
    - [15-9 问题的排列顺序](docs/getting-started.zh-CN.md#15-9-问题的排列顺序)
    - [15-10 用 AI 根据公司背调生成专属问题](docs/getting-started.zh-CN.md#15-10-用-ai-根据公司背调生成专属问题)
    - [15-11 记录对方的回答](docs/getting-started.zh-CN.md#15-11-记录对方的回答)
    - [15-12 注意事项](docs/getting-started.zh-CN.md#15-12-注意事项)
16. [数据存放位置与备份](docs/getting-started.zh-CN.md#16-数据存放位置与备份)
    - [16-1 数据保存在哪里](docs/getting-started.zh-CN.md#16-1-数据保存在哪里)
    - [16-2 data 文件夹里有什么](docs/getting-started.zh-CN.md#16-2-data-文件夹里有什么)
    - [16-3 备份](docs/getting-started.zh-CN.md#16-3-备份)
    - [16-4 从备份恢复](docs/getting-started.zh-CN.md#16-4-从备份恢复)
    - [16-5 迁移到另一台电脑或另一个文件夹](docs/getting-started.zh-CN.md#16-5-迁移到另一台电脑或另一个文件夹)
    - [16-6 重置（清空全部数据）](docs/getting-started.zh-CN.md#16-6-重置清空全部数据)
    - [16-7 隐私注意事项](docs/getting-started.zh-CN.md#16-7-隐私注意事项)
17. [常见问题（FAQ）](docs/getting-started.zh-CN.md#17-常见问题faq)
    - [17-1 启动与更新](docs/getting-started.zh-CN.md#17-1-启动与更新)
    - [17-2 首次设置与界面](docs/getting-started.zh-CN.md#17-2-首次设置与界面)
    - [17-3 AI 配置](docs/getting-started.zh-CN.md#17-3-ai-配置)
    - [17-4 同步 Offer](docs/getting-started.zh-CN.md#17-4-同步-offer)
    - [17-5 Offer 列表与详情](docs/getting-started.zh-CN.md#17-5-offer-列表与详情)
    - [17-6 公司背调与 AI 分析](docs/getting-started.zh-CN.md#17-6-公司背调与-ai-分析)
    - [17-7 邮件](docs/getting-started.zh-CN.md#17-7-邮件)
    - [17-8 日历与提醒](docs/getting-started.zh-CN.md#17-8-日历与提醒)
    - [17-9 ES 报名表与面谈提问](docs/getting-started.zh-CN.md#17-9-es-报名表与面谈提问)

</details>

## 注意事项

- 求职网站密码、Gmail 应用专用密码、API Key 等以**明文**保存在本机数据库。不要在共用电脑上保存，不要公开 `backend/data` 文件夹
- 默认只有运行应用的这台电脑能打开它。在「设置」→「系统管理」开启「允许其他设备访问」后，同一网络的其他设备也能打开；应用没有登录密码，请只在可信的网络中开启
- 本应用是个人使用的非官方工具，与 OfferBox、TechOffer 等服务无关。请先确认各网站的使用条款，自行承担使用责任
- AI 的分析和背调结果仅供参考，重要信息请以公司的通知为准
- 开发者：前端 Vue 3 + Vite，后端 Python / FastAPI，数据库 SQLite；运行时 <http://localhost:10011/docs> 可查看全部 API
