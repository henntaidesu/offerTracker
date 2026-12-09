# Offer Tracker 入门指南

[日本語](getting-started.ja.md) · **中文** · [English](getting-started.en.md)

本指南面向第一次使用 Offer Tracker 的用户，配合截图按顺序介绍 **启动 → 首次设置 → 各项配置 → 添加 Offer**。

> [!NOTE]
> 所有截图都使用说明用的示例数据拍摄，出现的公司名和日程均为虚构。截图是日语界面，切换成中文后按钮的位置相同。

## 目录

1. [本指南的使用方法](#1-本指南的使用方法)
2. [事先准备](#2-事先准备)
3. [启动应用](#3-启动应用)
4. [首次设置（语言和学历）](#4-首次设置语言和学历)
5. [在设置页连接各项服务](#5-在设置页连接各项服务)
6. [添加 Offer](#6-添加-offer)
7. [日常使用](#7-日常使用)
8. [数据存放位置与备份](#8-数据存放位置与备份)
9. [常见问题（FAQ）](#9-常见问题faq)

---

## 1. 本指南的使用方法

大约需要 **15–30 分钟**。必须完成的只有「启动」和「首次设置」，其余按你要用的功能来配置即可。

| 步骤 | 必需 / 可选 | 完成后可以 |
|---|---|---|
| 启动应用 | **必需** | — |
| 首次设置（语言、学历） | **必需** | 开始使用应用 |
| AI 模型（DeepSeek 或 ChatGPT） | 推荐 | 公司背调、消息和邮件的 AI 分析、解析日程、生成面谈提问 |
| 求职网站（OfferBox / TechOffer） | 可选 | 自动导入 Offer、定时同步 |
| Gmail 邮箱 | 可选 | 导入收到的邮件并按公司分配 |
| 日历同步（Google / iCloud） | 可选 | 面试等日程与日历应用双向同步 |

---

## 2. 事先准备

### 必需

| 需要 | 用途 | 获取方式 |
|---|---|---|
| Python **3.10 及以上** | 运行后端 | <https://www.python.org/downloads/>（macOS 也可以用 `brew install python@3.12`） |
| Node.js（含 npm） | 运行界面（前端） | <https://nodejs.org/> |
| Google Chrome | 与 OfferBox / TechOffer 同步时使用 | <https://www.google.com/chrome/> |

> [!TIP]
> 如果拿到的是打包好的程序（`OfferManager.exe`），不需要安装 Python 和 Node.js，请直接看 [3-3](#3-3-打包版offermanagerexe)。

### 按需准备

| 准备 | 对应功能 |
|---|---|
| DeepSeek 的 API Key，**或** ChatGPT 账号 | AI 功能（公司背调、AI 分析等） |
| OfferBox / TechOffer 账号 | 同步 Offer |
| Gmail 的「应用专用密码」（Google 账号需要开启两步验证） | 导入邮件 |
| Google Cloud 的 OAuth 客户端，或 Apple 的「App 专用密码」 | 日历同步 |

---

## 3. 启动应用

启动后，后端（`http://localhost:10011`）和前端（`http://localhost:10010`）会同时运行。**第一次启动需要几分钟安装依赖。**

### 3-1. macOS

1. 打开终端，进入项目文件夹。
2. 运行下面的命令。

   ```bash
   ./mac-start.sh
   ```

3. 终端出现下面的内容即表示启动完成。

   ```text
   ========================================
     Frontend:  http://localhost:10010
     Backend :  http://localhost:10011  (API docs: /docs)
     Press Ctrl+C to stop both.
   ========================================
   ```

4. 在浏览器中打开 **<http://localhost:10010>**。

> [!NOTE]
> 第一次运行会在项目里创建 Python 虚拟环境（`.venv`）并自动安装所需的包。如果提示「Python 3.10+ not found」，请先安装 Python 3.10 及以上版本再运行。

### 3-2. Windows

1. 双击项目文件夹里的 **`windows-start.bat`**。
2. 黑色窗口里出现 `Frontend: http://localhost:10010` 即表示启动完成。
3. 在浏览器中打开 **<http://localhost:10010>**。

### 3-3. 打包版（OfferManager.exe）

双击 `OfferManager.exe`，然后在浏览器中打开 **<http://127.0.0.1:10010>**。

### 3-4. 退出

在启动用的终端（黑色窗口）里按 **Ctrl + C**，或直接关闭窗口，前端和后端都会停止。

> [!IMPORTANT]
> 「定时同步」「定时获取邮件」「自动 AI 分析」等自动处理**只在应用运行期间**工作。

---

## 4. 首次设置（语言和学历）

第一次打开应用时会显示下面的「欢迎使用」界面。完成这里的设置之前，其他页面都无法使用。

![首次设置界面](images/getting-started/01-setup.png)

### 步骤

![选好语言和学历后的界面](images/getting-started/02-setup-selected.png)

1. 选择**语言**（日本語 / 中文 / English）。点击后界面语言会立即切换。这里选的语言同时用作界面语言和 **AI 输出语言**（AI 分析、公司背调、解析日程等结果的语言）。
2. 选择**学历**（学士 / 修士 / 博士）。公司背调时按学历选取对应的初任给来比较薪资。
3. 点击 **「开始使用」**。

会弹出确认框，确认内容后点击 **「确定」**。

![语言确认框](images/getting-started/03-setup-confirm.png)

> [!TIP]
> 语言和学历之后随时可以在「设置」的「常规」里修改（[5-1](#5-1-常规语言学历最想去的公司)）。

显示「设置完成」并打开概览（仪表盘）页面，首次设置就完成了。

![首次设置刚完成时的概览页](images/getting-started/04-dashboard-first.png)

---

## 5. 在设置页连接各项服务

在左侧菜单中打开 **「设置」**。

![左侧菜单的「设置」](images/getting-started/05-settings.png)

> [!TIP]
> 设置页的输入框在输入后点击框外（或按 Enter 键）就会**自动保存**，保存后右下角会显示「已保存」。

### 5-1. 常规（语言、学历、最想去的公司）

![常规设置](images/getting-started/06-settings-general.png)

| 项目 | 说明 |
|---|---|
| ① 界面语言 | 界面的语言，点击立即切换（只保存在当前浏览器）。 |
| ② AI 输出语言 | AI 分析、公司背调、解析日程等结果使用的语言。修改时会弹出确认框。已有的结果保持原来的语言，重新分析后才会换成新语言。 |
| ③ 学历 | 公司背调时用来比较的初任给学历档位。 |
| 最想去的公司 | 输入公司名并点「保存」后，以该公司的背调评分为 **100**，其他公司的评分按比例换算显示（可选）。 |

### 5-2. AI 模型（推荐）

使用公司背调、AI 分析等功能需要先配置 AI。可以选 **DeepSeek（API Key）** 或 **ChatGPT（用账号登录）** 其中之一。

![AI 模型设置](images/getting-started/07-settings-ai.png)

1. 在 **使用的 AI** 中选择「DeepSeek」或「ChatGPT」。
2. 配置认证信息。
   - **DeepSeek**：在 [DeepSeek 开放平台](https://platform.deepseek.com/) 创建 API Key，粘贴到「API Key」栏（以 `sk-` 开头）。DeepSeek 按量计费，需要先充值。
   - **ChatGPT**：点「登录 ChatGPT」，在打开的页面用自己的 ChatGPT 账号登录。完成后会显示「登录成功」和账号名。
3. 选择**模型**。配置 API Key（或登录）之后才能获取模型列表；没有显示时点「刷新列表」。
4. 点右上角的 **「测试」**，「对话」和「联网搜索」都打上 ✓ 即配置完成。

> [!NOTE]
> 尚未配置时，会像图中那样用红字显示「这个 AI 还没有配置」。填写 API Key 或登录后就会消失。

#### 自动处理开关

| 项目 | 开启后 |
|---|---|
| 自动分析邮件 | 导入新消息或新邮件时自动运行 AI 分析。 |
| 自动公司背调 | 开启之后新增的 Offer 会自动做公司背调（之前的 Offer 可以在「Offer 列表」用「批量背调」）。 |

> [!NOTE]
> 公司背调要联网搜索，每次需要几分钟，并会产生 API 费用。建议先保持开关关闭，在 Offer 详情页一家一家试着用。

### 5-3. 求职网站（OfferBox / TechOffer）

![求职网站设置](images/getting-started/08-settings-sites.png)

| 项目 | 说明 |
|---|---|
| 账号 / 密码 | 填写后同步时会自动登录。**只手动同步的话可以留空**（每次同步都在 Chrome 窗口里自己登录）。 |
| 定时同步 | 选择「每 30 分钟」到「每 24 小时」后会在后台自动同步。定时同步不显示窗口，所以**必须保存账号和密码**。 |

> [!CAUTION]
> 保存的密码会原样（不加密）存放在本机的数据库里。共用电脑请不要保存。

### 5-4. Gmail 邮箱（可选）

以**只读**方式导入 Gmail 收件箱，不会删除、移动邮件，也不会把邮件标为已读。

![Gmail 邮箱设置（展开了「如何获取应用专用密码」）](images/getting-started/09-settings-gmail.png)

**创建应用专用密码**

1. 在 [Google 账号 → 安全性](https://myaccount.google.com/security) 开启**两步验证**。
2. 在[应用专用密码](https://myaccount.google.com/apppasswords)页面新建一个应用专用密码，记下显示的 **16 位密码**。

**在应用里设置**

1. **账号** 填写 Gmail 地址。
2. **密码** 填写上面创建的**应用专用密码**（不是 Google 账号密码）。
3. 点右上角的 **「测试连接」**，显示「连接成功，可以读取邮件了」即完成。

接着在左侧菜单打开 **「邮件」**，点 **「首次获取」** 导入收件箱里的邮件。之后点「获取新邮件」只导入上次之后新收到的邮件。打开设置页的「定时获取」会自动获取新邮件（**第一次请手动获取**）。

> [!TIP]
> 连接不上时，请确认 Gmail 设置里已经启用 IMAP。

### 5-5. 日历同步（可选）

把面试、说明会、截止日期等日程与 Google 日历或 Apple 日历（iCloud）双向同步。

![日历同步设置](images/getting-started/10-settings-calendar.png)

**Google 日历**

1. 在 [Google Cloud 控制台](https://console.cloud.google.com/apis/credentials) 创建项目，并启用 [Google Calendar API](https://console.cloud.google.com/apis/library/calendar-json.googleapis.com)。
2. 在「OAuth 同意屏幕」选择「外部」，把自己的 Google 账号加为**测试用户**。
3. 在「凭据」→「创建凭据」→「OAuth 客户端 ID」中，应用类型选 **「桌面应用」** 并创建。
4. 把生成的 **客户端 ID** 和 **客户端密钥** 填进应用，点「连接 Google 日历」完成认证。

> [!IMPORTANT]
> 认证后 Google 会跳回本应用，所以请用 **`localhost` 或 `127.0.0.1` 的地址**打开应用。

**Apple 日历（iCloud）**

1. 登录 [Apple 账户](https://account.apple.com/account/manage)，在「登录与安全」→「App 专用密码」中生成新密码（需要开启双重认证）。
2. 填写 **Apple ID** 和 `xxxx-xxxx-xxxx-xxxx` 格式的 **App 专用密码**，点「连接 iCloud 日历」。

连接后可以选择同步到哪个日历，以及「定时同步」的间隔。

---

## 6. 添加 Offer

添加 Offer 有两种方式。

### 6-1. 从求职网站同步（OfferBox / TechOffer）

1. 在左侧菜单打开 **「Offer 列表」**。
2. 点右上角的 **「⟳ 从 OfferBox 同步」** 或 **「⟳ 从 TechOffer 同步」**（图中 ①）。

![Offer 列表和同步按钮](images/getting-started/14-offers-list.png)

3. 会打开一个同步用的 Chrome 窗口，请在这个窗口里登录网站（设置里保存了账号时会自动登录）。
4. 登录后会自动读取并保存 Offer，完成后窗口关闭，列表随即更新。

![同步对话框（等待登录）](images/getting-started/21-sync-dialog.png)

> [!TIP]
> - 同步时可以点「后台运行」关闭对话框，继续做别的事。
> - 同一个 Offer 不会重复添加。之后再同步时，会添加新的 Offer，并更新已有 Offer 的截止日期和网站上的状态。你自己编辑的备注等内容不会被覆盖。
> - 同步用的 Chrome 使用与平时不同的配置运行。

### 6-2. 手动添加

求职网站以外的 Offer（公司直接联系等）需要手动添加。

1. 点左侧菜单下方的 **「＋ 新增 Offer」**。

   ![「新增 Offer」按钮](images/getting-started/11-add-offer-button.png)

2. 在表单中填写内容后点 **「保存」**。必填的只有 **公司**。

   ![新增 Offer 表单](images/getting-started/12-offer-form.png)

| 主要项目 | 说明 |
|---|---|
| 来源 | OfferBox / TechOffer 等渠道，汇总到概览页的「来源效果」。 |
| 公司性质 | 想去 / 关注 / 练手，可以在列表中用来筛选。 |
| 回复截止 | 显示在概览页的「回复截止」。 |
| 下一步行动 / 行动日期 | 显示在概览页的「待办行动」。 |
| 意向度 | 用 ★ 1–5 评分。 |

保存后会打开该 Offer 的详情页。

---

## 7. 日常使用

### Offer 详情页

![Offer 详情页](images/getting-started/13-offer-detail.png)

1. **选考状态**：用「下一步：选考中 →」按钮推进状态（考虑中 → 选考中 → 暂挂 → 内定）。拒绝、被拒绝、结束等在右上角的按钮中选择。每次变更会自动记入「进展记录」。
2. **标签页**：在 概览 / 日程 / 公司背调 / AI 分析 / 消息 / 邮件 / 图片・视频 / 备注 之间切换。

#### 添加日程

在「日程」标签页点 **「添加日程」**，可以登记面试、说明会、截止日期等。登记的日程也会显示在日历和概览页，并在开始前提醒。

![日程标签页](images/getting-started/18-offer-schedule.png)

#### 运行公司背调

在「公司背调」标签页，AI 会联网调查这家公司的待遇、工作环境、口碑等，生成**带 0–100 分评分的报告**（需要先[配置 AI](#5-2-ai-模型推荐)）。

### 概览（仪表盘）

可以一览全部数量、各状态的分布、每月收到数、来源效果、即将到来的日程、回复截止和待办行动。

![概览页](images/getting-started/16-dashboard.png)

### 日历

按月查看所有公司的面试、说明会、截止日期。点 **「开启桌面通知」** 后，会在日程开始前通过电脑通知提醒你。

![日历页](images/getting-started/17-calendar.png)

### Offer 列表的看板视图

在「Offer 列表」右上角切换到 **「看板」**，卡片按状态分列排开，拖动即可推进状态。

![看板视图](images/getting-started/15-offers-board.png)

### 邮件

还没配置 Gmail 时会像图中那样显示提示，从「去设置」完成 [Gmail 邮箱设置](#5-4-gmail-邮箱可选) 即可。导入的邮件会按公司分配（也可以自动分配），并显示在 Offer 详情的「邮件」标签页。

![邮件页（未配置 Gmail 时）](images/getting-started/19-mail-not-configured.png)

### エントリーシート与面谈提问

- **エントリーシート**：在「基础版」中填写基本信息、学历、自己PR 等通用内容，再为每家公司创建「特化版」分别修改。输入内容会自动保存。
- **面谈提问**：为面试中的「有什么想问的吗？」整理问题（逆質問），也可以根据公司背调结果生成针对该公司的问题。

![エントリーシート页](images/getting-started/20-entry-sheet.png)

---

## 8. 数据存放位置与备份

所有数据都只保存在你自己的电脑里。

| 启动方式 | 数据存放位置 |
|---|---|
| `mac-start.sh` / `windows-start.bat` | 项目里的 `backend/data/`（数据库是 `backend/data/offers.db`） |
| `OfferManager.exe` | 与 `OfferManager.exe` 同目录的 `data/` |

- **备份**：先退出应用，再把上面的 `data` 文件夹整个复制一份。
- `data` 文件夹里也包含保存的密码和 API Key。**请不要交给别人，也不要公开到网上。**

---

## 9. 常见问题（FAQ）

| 现象 | 处理 |
|---|---|
| 启动时提示「Python 3.10+ not found」（macOS） | 安装 Python 3.10 及以上版本（例：`brew install python@3.12`）。 |
| 启动时提示「npm not found」 | 安装 Node.js。 |
| 浏览器里打不开页面 | 确认终端里显示了 `Frontend: http://localhost:10010`。如果没有，请查看错误信息，退出后重新启动。 |
| 选错了语言 | 在「设置」→「常规」的「界面语言」和「AI 输出语言」中修改（[5-1](#5-1-常规语言学历最想去的公司)）。 |
| 显示「这个 AI 还没有配置」 | 在设置的「AI 模型」中填写 API Key，或登录 ChatGPT（[5-2](#5-2-ai-模型推荐)）。 |
| ChatGPT 登录失败 | 登录会用到电脑的 1455 或 1457 端口。如果其他应用（如 Codex）的登录页面开着，请先关闭再重试。 |
| Gmail「测试连接」失败 | 确认填的是**应用专用密码**而不是 Google 账号密码，并且 Gmail 已启用 IMAP。 |
| 点同步按钮后 Chrome 没打开 / 同步失败 | 确认已安装 Google Chrome。详细原因记录在 `backend/data/<网站名>_sync.log`（例：`offerbox_sync.log`）。 |
| 定时同步没有运行 | 定时同步不显示窗口，需要在设置的「求职网站」中保存账号和密码；而且只在应用运行期间执行。 |
| Google 日历认证后页面打不开 | 用 `localhost` 或 `127.0.0.1` 的地址打开应用后再重新连接。 |

---

更详细的功能说明请看 [README](../README.zh-CN.md)。
