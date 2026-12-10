# Offer Tracker

**日本語** · [中文](README.zh-CN.md) · [English](README.en.md)

就活で届くオファー（スカウト）を一か所で管理する、自分のパソコンで動く Web アプリです。

## インストールと起動

先に [Git](https://git-scm.com/) と [Google Chrome](https://www.google.com/chrome/) をインストールしてください。Python と Node.js は起動スクリプトが用意します。

**macOS**（ターミナル）

```bash
git clone https://github.com/henntaidesu/offerTracker.git && cd offerTracker && ./mac-start.sh
```

**Windows**（コマンドプロンプトまたは PowerShell）

```bat
cmd /c "git clone https://github.com/henntaidesu/offerTracker.git && cd offerTracker && windows-start.bat"
```

初回の起動には数分かかります。起動したらブラウザで **<http://localhost:10010>** を開き、「ようこそ」画面で言語と学歴を選べば使い始められます。

次回からは `offerTracker` フォルダの `mac-start.sh` / `windows-start.bat` を実行します。詳しくはガイドの[第 3 章](docs/getting-started.ja.md#3-起動終了更新)を参照してください。

![概要（ダッシュボード）](docs/images/getting-started/16-dashboard.png)

## 主な機能

- **オファー管理**：一覧、詳細、ステータスと進捗、画像 / 動画、メモ
- **就活サイト同期**：OfferBox・TechOffer からオファーとメッセージを取り込み、アプリから返信・承認・辞退
- **AI**（DeepSeek または ChatGPT）：企業調査とスコア、やることの洗い出し、返信の下書き、動画 / 音声の要約、逆質問
- **メール**：Gmail の送受信と企業ごとの自動振り分け
- **日程**：面接や締め切りの通知、Google / iCloud カレンダーとの双方向同期
- **エントリーシート**：基本版と企業ごとの版
- データはすべて手元のパソコンに保存（SQLite）。画面の言語は日本語 / 中文 / English。macOS / Windows に対応

## 使い方ガイド

スクリーンショット付きの詳しい説明は **[使い方ガイド](docs/getting-started.ja.md)** にあり、GitHub 上でそのまま読めます。アプリの左メニューの「使い方ガイド」ページでも同じ内容を読めます。

| やりたいこと | 読む章 |
|---|---|
| アプリのインストール・起動・終了・更新 | [第 2 章 事前準備](docs/getting-started.ja.md#2-事前準備)、[第 3 章 起動・終了・更新](docs/getting-started.ja.md#3-起動終了更新) |
| 画面の各メニューがどこにつながっているかを知る | [第 5 章 画面の全体像](docs/getting-started.ja.md#5-画面の全体像) |
| AI・就活サイト・メール・カレンダーを連携する | [第 6 章 設定](docs/getting-started.ja.md#6-設定) |
| Offer を登録する（同期または手動） | [第 7 章 Offer の追加](docs/getting-started.ja.md#7-offer-の追加) |
| すべての Offer を探す・絞り込む・比較する | [第 8 章 Offer 一覧](docs/getting-started.ja.md#8-offer-一覧) |
| 1 社のステータス・日程・資料・メモを管理する | [第 9 章 Offer 詳細ページ](docs/getting-started.ja.md#9-offer-詳細ページ) |
| AI に企業を調べさせる、メッセージから ToDo を整理させる | [第 10 章 AI 機能](docs/getting-started.ja.md#10-ai-機能) |
| メールを送受信する、AI に返信を下書きさせる | [第 11 章 メール](docs/getting-started.ja.md#11-メール) |
| 全企業の日程を見る、リマインドを設定する | [第 12 章 カレンダーとリマインド](docs/getting-started.ja.md#12-カレンダーとリマインド) |
| 全体の進捗をひと目で把握する | [第 13 章 概要（ダッシュボード）](docs/getting-started.ja.md#13-概要ダッシュボード) |
| ES を書く、企業ごとの専用版を用意する | [第 14 章 エントリーシート](docs/getting-started.ja.md#14-エントリーシート) |
| 面接での逆質問を準備する | [第 15 章 逆質問](docs/getting-started.ja.md#15-逆質問) |
| データのバックアップ・移行・消去 | [第 16 章 データの保存場所とバックアップ](docs/getting-started.ja.md#16-データの保存場所とバックアップ) |
| 困ったとき | [第 17 章 よくある質問（FAQ）](docs/getting-started.ja.md#17-よくある質問faq) |

<details>
<summary>目次をすべて表示</summary>

1. [このガイドの使い方](docs/getting-started.ja.md#1-このガイドの使い方)
    - [1-1 最短の利用開始ルート](docs/getting-started.ja.md#1-1-最短の利用開始ルート)
    - [1-2 各章の内容一覧](docs/getting-started.ja.md#1-2-各章の内容一覧)
    - [1-3 このガイドの表記ルール](docs/getting-started.ja.md#1-3-このガイドの表記ルール)
2. [事前準備](docs/getting-started.ja.md#2-事前準備)
    - [2-1 必要なもの](docs/getting-started.ja.md#2-1-必要なもの)
    - [2-2 必要に応じて用意するもの](docs/getting-started.ja.md#2-2-必要に応じて用意するもの)
    - [2-3 アプリの入手](docs/getting-started.ja.md#2-3-アプリの入手)
3. [起動・終了・更新](docs/getting-started.ja.md#3-起動終了更新)
    - [3-1 起動する](docs/getting-started.ja.md#3-1-起動する)
    - [3-2 起動に失敗したとき](docs/getting-started.ja.md#3-2-起動に失敗したとき)
    - [3-3 終了する](docs/getting-started.ja.md#3-3-終了する)
    - [3-4 アプリを更新する](docs/getting-started.ja.md#3-4-アプリを更新する)
    - [3-5 任意の環境変数](docs/getting-started.ja.md#3-5-任意の環境変数)
    - [3-6 セキュリティ上の注意](docs/getting-started.ja.md#3-6-セキュリティ上の注意)
4. [初回設定](docs/getting-started.ja.md#4-初回設定)
    - [4-1 画面の内容](docs/getting-started.ja.md#4-1-画面の内容)
    - [4-2 操作手順](docs/getting-started.ja.md#4-2-操作手順)
    - [4-3 起こりうること](docs/getting-started.ja.md#4-3-起こりうること)
    - [4-4 設定が終わったら](docs/getting-started.ja.md#4-4-設定が終わったら)
5. [画面の全体像](docs/getting-started.ja.md#5-画面の全体像)
    - [5-1 サイドバーの構成](docs/getting-started.ja.md#5-1-サイドバーの構成)
    - [5-2 ナビゲーション項目一覧](docs/getting-started.ja.md#5-2-ナビゲーション項目一覧)
    - [5-3 ナビゲーション項目のバッジ](docs/getting-started.ja.md#5-3-ナビゲーション項目のバッジ)
    - [5-4 サイドバーを閉じる・開く](docs/getting-started.ja.md#5-4-サイドバーを閉じる開く)
    - [5-5 「Offer を追加」ボタン](docs/getting-started.ja.md#5-5-offer-を追加ボタン)
    - [5-6 新バージョンのお知らせ](docs/getting-started.ja.md#5-6-新バージョンのお知らせ)
    - [5-7 ウィンドウが狭いとき](docs/getting-started.ja.md#5-7-ウィンドウが狭いとき)
    - [5-8 右下に出るメッセージ](docs/getting-started.ja.md#5-8-右下に出るメッセージ)
    - [5-9 確認ダイアログ](docs/getting-started.ja.md#5-9-確認ダイアログ)
    - [5-10 使い方ガイドページの使い方](docs/getting-started.ja.md#5-10-使い方ガイドページの使い方)
6. [設定](docs/getting-started.ja.md#6-設定)
    - [6-1 設定ページの開き方と保存のルール](docs/getting-started.ja.md#6-1-設定ページの開き方と保存のルール)
    - [6-2 一般](docs/getting-started.ja.md#6-2-一般)
    - [6-3 就活サイト](docs/getting-started.ja.md#6-3-就活サイト)
    - [6-4 Gmail](docs/getting-started.ja.md#6-4-gmail)
    - [6-5 カレンダー同期](docs/getting-started.ja.md#6-5-カレンダー同期)
    - [6-6 AI モデル](docs/getting-started.ja.md#6-6-ai-モデル)
    - [6-7 システム管理](docs/getting-started.ja.md#6-7-システム管理)
    - [6-8 Slack 通知](docs/getting-started.ja.md#6-8-slack-通知)
7. [Offer の追加](docs/getting-started.ja.md#7-offer-の追加)
    - [7-1 就活サイトから同期（OfferBox / TechOffer）](docs/getting-started.ja.md#7-1-就活サイトから同期offerbox--techoffer)
    - [7-2 手動で追加](docs/getting-started.ja.md#7-2-手動で追加)
8. [Offer 一覧](docs/getting-started.ja.md#8-offer-一覧)
    - [8-1 絞り込みと並べ替え](docs/getting-started.ja.md#8-1-絞り込みと並べ替え)
    - [8-2 表の各列](docs/getting-started.ja.md#8-2-表の各列)
9. [Offer 詳細ページ](docs/getting-started.ja.md#9-offer-詳細ページ)
    - [9-1 開き方とページ構成](docs/getting-started.ja.md#9-1-開き方とページ構成)
    - [9-2 ヘッダーの情報とボタン](docs/getting-started.ja.md#9-2-ヘッダーの情報とボタン)
    - [9-3 選考ステータス](docs/getting-started.ja.md#9-3-選考ステータス)
    - [9-4 タブ一覧](docs/getting-started.ja.md#9-4-タブ一覧)
    - [9-5 概要タブ](docs/getting-started.ja.md#9-5-概要タブ)
    - [9-6 日程タブ](docs/getting-started.ja.md#9-6-日程タブ)
    - [9-7 画像 / 動画タブ](docs/getting-started.ja.md#9-7-画像--動画タブ)
    - [9-8 メモタブ](docs/getting-started.ja.md#9-8-メモタブ)
    - [9-9 就活サイトでオファーを承認・辞退する](docs/getting-started.ja.md#9-9-就活サイトでオファーを承認辞退する)
10. [AI 機能](docs/getting-started.ja.md#10-ai-機能)
    - [10-1 使う前に](docs/getting-started.ja.md#10-1-使う前に)
    - [10-2 企業調査](docs/getting-started.ja.md#10-2-企業調査)
    - [10-3 AI 分析](docs/getting-started.ja.md#10-3-ai-分析)
    - [10-4 メッセージタブ](docs/getting-started.ja.md#10-4-メッセージタブ)
    - [10-5 動画・音声の分析](docs/getting-started.ja.md#10-5-動画音声の分析)
    - [10-6 自動処理](docs/getting-started.ja.md#10-6-自動処理)
    - [10-7 AI でエラーが起きたとき](docs/getting-started.ja.md#10-7-ai-でエラーが起きたとき)
11. [メール](docs/getting-started.ja.md#11-メール)
    - [11-1 使用の前提](docs/getting-started.ja.md#11-1-使用の前提)
    - [11-2 メールの取得](docs/getting-started.ja.md#11-2-メールの取得)
    - [11-3 メールの取得で Gmail は変わるか](docs/getting-started.ja.md#11-3-メールの取得で-gmail-は変わるか)
    - [11-4 メールページのレイアウト](docs/getting-started.ja.md#11-4-メールページのレイアウト)
    - [11-5 メールを企業に振り分ける](docs/getting-started.ja.md#11-5-メールを企業に振り分ける)
    - [11-6 Offer 詳細のメール](docs/getting-started.ja.md#11-6-offer-詳細のメール)
    - [11-7 返信・転送・メール作成](docs/getting-started.ja.md#11-7-返信転送メール作成)
    - [11-8 AI で返信・下書きする](docs/getting-started.ja.md#11-8-ai-で返信下書きする)
    - [11-9 日時指定送信と送信トレイ](docs/getting-started.ja.md#11-9-日時指定送信と送信トレイ)
    - [11-10 就活サイトのメッセージに返信する](docs/getting-started.ja.md#11-10-就活サイトのメッセージに返信する)
    - [11-11 AI による書き方の習慣の学習](docs/getting-started.ja.md#11-11-ai-による書き方の習慣の学習)
    - [11-12 注意事項](docs/getting-started.ja.md#11-12-注意事項)
12. [カレンダーとリマインド](docs/getting-started.ja.md#12-カレンダーとリマインド)
    - [12-1 カレンダーを開く・ページのレイアウト](docs/getting-started.ja.md#12-1-カレンダーを開くページのレイアウト)
    - [12-2 ある日・ある日程を確認する](docs/getting-started.ja.md#12-2-ある日ある日程を確認する)
    - [12-3 カレンダーページで日程を追加・編集・削除する](docs/getting-started.ja.md#12-3-カレンダーページで日程を追加編集削除する)
    - [12-4 リマインドとデスクトップ通知](docs/getting-started.ja.md#12-4-リマインドとデスクトップ通知)
    - [12-5 外部カレンダーと同期した後の動作](docs/getting-started.ja.md#12-5-外部カレンダーと同期した後の動作)
13. [概要（ダッシュボード）](docs/getting-started.ja.md#13-概要ダッシュボード)
    - [13-1 対応が必要な企業](docs/getting-started.ja.md#13-1-対応が必要な企業)
    - [13-2 5 つの数字カード](docs/getting-started.ja.md#13-2-5-つの数字カード)
    - [13-3 ステータス別](docs/getting-started.ja.md#13-3-ステータス別)
    - [13-4 月別の Offer 受領数](docs/getting-started.ja.md#13-4-月別の-offer-受領数)
    - [13-5 応募経路別の成果](docs/getting-started.ja.md#13-5-応募経路別の成果)
    - [13-6 今後の予定](docs/getting-started.ja.md#13-6-今後の予定)
    - [13-7 回答期限](docs/getting-started.ja.md#13-7-回答期限)
    - [13-8 次のアクション](docs/getting-started.ja.md#13-8-次のアクション)
14. [エントリーシート](docs/getting-started.ja.md#14-エントリーシート)
    - [14-1 基本版と企業専用版の関係](docs/getting-started.ja.md#14-1-基本版と企業専用版の関係)
    - [14-2 「エントリーシート」ページのレイアウト](docs/getting-started.ja.md#14-2-エントリーシートページのレイアウト)
    - [14-3 入力と自動保存](docs/getting-started.ja.md#14-3-入力と自動保存)
    - [14-4 「基本情報」セクション](docs/getting-started.ja.md#14-4-基本情報セクション)
    - [14-5 「学歴」セクション](docs/getting-started.ja.md#14-5-学歴セクション)
    - [14-6 「その他の内容」セクション](docs/getting-started.ja.md#14-6-その他の内容セクション)
    - [14-7 カードの追加・名前変更・並べ替え・削除](docs/getting-started.ja.md#14-7-カードの追加名前変更並べ替え削除)
    - [14-8 Offer 詳細ページで企業専用版を作成する](docs/getting-started.ja.md#14-8-offer-詳細ページで企業専用版を作成する)
    - [14-9 企業専用版の編集画面](docs/getting-started.ja.md#14-9-企業専用版の編集画面)
    - [14-10 基本版との比較と復元](docs/getting-started.ja.md#14-10-基本版との比較と復元)
    - [14-11 この企業専用モジュールの追加と削除](docs/getting-started.ja.md#14-11-この企業専用モジュールの追加と削除)
    - [14-12 AI で企業に合わせて書き直す](docs/getting-started.ja.md#14-12-ai-で企業に合わせて書き直す)
    - [14-13 企業専用版の削除と再作成](docs/getting-started.ja.md#14-13-企業専用版の削除と再作成)
    - [14-14 注意事項](docs/getting-started.ja.md#14-14-注意事項)
15. [逆質問](docs/getting-started.ja.md#15-逆質問)
    - [15-1 開き方](docs/getting-started.ja.md#15-1-開き方)
    - [15-2 画面構成](docs/getting-started.ja.md#15-2-画面構成)
    - [15-3 共通の質問と企業向けの質問](docs/getting-started.ja.md#15-3-共通の質問と企業向けの質問)
    - [15-4 おすすめの質問を読み込む](docs/getting-started.ja.md#15-4-おすすめの質問を読み込む)
    - [15-5 質問を追加する](docs/getting-started.ja.md#15-5-質問を追加する)
    - [15-6 編集・重要の印・コピー・削除](docs/getting-started.ja.md#15-6-編集重要の印コピー削除)
    - [15-7 範囲で表示：共通の質問と企業向けの質問](docs/getting-started.ja.md#15-7-範囲で表示共通の質問と企業向けの質問)
    - [15-8 検索と絞り込み](docs/getting-started.ja.md#15-8-検索と絞り込み)
    - [15-9 質問の並び順](docs/getting-started.ja.md#15-9-質問の並び順)
    - [15-10 AI で企業調査から企業向けの質問を作成する](docs/getting-started.ja.md#15-10-ai-で企業調査から企業向けの質問を作成する)
    - [15-11 相手の回答を記録する](docs/getting-started.ja.md#15-11-相手の回答を記録する)
    - [15-12 注意事項](docs/getting-started.ja.md#15-12-注意事項)
16. [データの保存場所とバックアップ](docs/getting-started.ja.md#16-データの保存場所とバックアップ)
    - [16-1 データの保存場所](docs/getting-started.ja.md#16-1-データの保存場所)
    - [16-2 data フォルダの中身](docs/getting-started.ja.md#16-2-data-フォルダの中身)
    - [16-3 バックアップ](docs/getting-started.ja.md#16-3-バックアップ)
    - [16-4 バックアップから復元する](docs/getting-started.ja.md#16-4-バックアップから復元する)
    - [16-5 別のパソコンや別のフォルダへ移行する](docs/getting-started.ja.md#16-5-別のパソコンや別のフォルダへ移行する)
    - [16-6 リセット（すべてのデータを消去）](docs/getting-started.ja.md#16-6-リセットすべてのデータを消去)
    - [16-7 プライバシーに関する注意](docs/getting-started.ja.md#16-7-プライバシーに関する注意)
17. [よくある質問（FAQ）](docs/getting-started.ja.md#17-よくある質問faq)
    - [17-1 起動と更新](docs/getting-started.ja.md#17-1-起動と更新)
    - [17-2 初回設定と画面](docs/getting-started.ja.md#17-2-初回設定と画面)
    - [17-3 AI の設定](docs/getting-started.ja.md#17-3-ai-の設定)
    - [17-4 Offer の同期](docs/getting-started.ja.md#17-4-offer-の同期)
    - [17-5 Offer 一覧と詳細](docs/getting-started.ja.md#17-5-offer-一覧と詳細)
    - [17-6 企業調査と AI 分析](docs/getting-started.ja.md#17-6-企業調査と-ai-分析)
    - [17-7 メール](docs/getting-started.ja.md#17-7-メール)
    - [17-8 カレンダーとリマインド](docs/getting-started.ja.md#17-8-カレンダーとリマインド)
    - [17-9 エントリーシートと逆質問](docs/getting-started.ja.md#17-9-エントリーシートと逆質問)

</details>

## 注意事項

- 就活サイトのパスワード、Gmail のアプリパスワード、API キーなどはローカルのデータベースに**平文**で保存されます。共用のパソコンには保存せず、`backend/data` フォルダを人に渡したり公開したりしないでください
- 初期状態では、アプリを実行しているパソコンでしか開けません。「設定」→「システム管理」で「他の端末からのアクセスを許可」をオンにすると、同じネットワークのほかの端末からも開けます。アプリにはログインパスワードがないため、信頼できるネットワークでだけオンにしてください
- 個人で使うための非公式ツールで、OfferBox・TechOffer などのサービスとは関係ありません。各サイトの利用規約を確認のうえ、自己責任でお使いください
- AI の分析や企業調査の結果は参考情報です。重要な情報は企業からの連絡で確認してください
- 開発者向け：フロントエンド Vue 3 + Vite、バックエンド Python / FastAPI、データベース SQLite。起動中は <http://localhost:10011/docs> ですべての API を確認できます
