// Backend 写信习惯 codes (style.*, mail_style.py). Key = code without the "style." prefix.
// Shown as t('backend.style.<key>', params).
export default {
  zh: {
    nothing: '还没有可以学习的材料：先获取一次邮件（会读取 Gmail 的「已发送」），或用 AI 回复发出几封邮件',
    empty: 'AI 没有总结出习惯，请稍后再试',
    failed: '学习失败：{error}',
  },
  en: {
    nothing: 'Nothing to learn from yet: fetch mail once (Gmail’s Sent folder is read too), or send a few AI replies',
    empty: 'The AI found no habits to note. Please try again later',
    failed: 'Learning failed: {error}',
  },
  ja: {
    nothing: 'まだ学習できる材料がありません。一度メールを取得する（Gmail の「送信済み」も読み込みます）か、AI 返信を何通か送信してください',
    empty: 'AI が習慣をまとめられませんでした。しばらくしてからもう一度お試しください',
    failed: '学習に失敗しました：{error}',
  },
}
