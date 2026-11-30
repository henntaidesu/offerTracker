// Backend mail-fetch codes (mail.*). Key = code without the "mail." prefix.
// Shown as t('backend.mail.<key>', params).
export default {
  zh: {
    connecting: '正在连接 Gmail…',
    reading: '正在读取上次获取之后的新邮件…',
    reading_all: '正在读取收件箱里的全部邮件，邮件多时可能需要几十分钟，可以随时停止，下次会接着读…',
    scanning: '正在检查收件箱… {done}/{total}',
    fetching: '正在读取邮件… {done}/{total}',
    done: '完成：新增 {added} 封，自动分配 {assigned} 封',
    done_none: '完成：没有新邮件',
    cancelled: '已停止：新增 {added} 封，自动分配 {assigned} 封；再点一次会接着读',
    failed: '获取失败：{error}',
  },
  en: {
    connecting: 'Connecting to Gmail…',
    reading: 'Reading the mails that arrived since the last fetch…',
    reading_all: 'Reading every mail in the inbox. A big inbox can take a long time; you can stop at any point and the next fetch carries on…',
    scanning: 'Checking the inbox… {done}/{total}',
    fetching: 'Reading mails… {done}/{total}',
    done: 'Done: {added} new, {assigned} assigned automatically',
    done_none: 'Done: no new mail',
    cancelled: 'Stopped: {added} new, {assigned} assigned automatically; fetch again to carry on',
    failed: 'Fetch failed: {error}',
  },
  ja: {
    connecting: 'Gmail に接続しています…',
    reading: '前回の取得以降に届いたメールを読み込んでいます…',
    reading_all: '受信トレイのすべてのメールを読み込んでいます。メールが多いと時間がかかります。途中で停止しても、次回は続きから読み込みます…',
    scanning: '受信トレイを確認中… {done}/{total}',
    fetching: 'メールを読み込み中… {done}/{total}',
    done: '完了：新規 {added} 件、自動振り分け {assigned} 件',
    done_none: '完了：新しいメールはありません',
    cancelled: '停止しました：新規 {added} 件、自動振り分け {assigned} 件。もう一度取得すると続きから読み込みます',
    failed: '取得に失敗しました：{error}',
  },
}
