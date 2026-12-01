// Backend analyze codes (analyze.*): AI 分析 of the 消息 and 邮件 tabs. Key = code without the "analyze." prefix.
// Shown as t('backend.analyze.<key>', params).
export default {
  zh: {
    no_items: '这家公司还没有消息或邮件可以分析',
    empty: 'AI 没有给出分析结果，请重试',
    not_found: '这家公司还没有 AI 分析',
    action_not_found: '这项待办已经不在分析里了（分析可能刚刚重新生成），请刷新页面',
  },
  en: {
    no_items: 'This company has no messages or mail to analyze yet',
    empty: 'The AI returned no analysis. Please try again',
    not_found: 'This company has no AI analysis yet',
    action_not_found: 'This to-do is no longer in the analysis (it may have just been regenerated). Please reload the page',
  },
  ja: {
    no_items: 'この企業には分析できるメッセージやメールがまだありません',
    empty: 'AI が分析結果を返しませんでした。もう一度お試しください',
    not_found: 'この企業の AI 分析はまだありません',
    action_not_found: 'このやることは分析に含まれていません（再分析された可能性があります）。ページを再読み込みしてください',
  },
}
