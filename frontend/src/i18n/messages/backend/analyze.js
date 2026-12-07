// Backend analyze codes (analyze.*): AI 分析 of the 消息 and 邮件 tabs. Key = code without the "analyze." prefix.
// Shown as t('backend.analyze.<key>', params).
export default {
  zh: {
    no_items: '这家公司还没有消息或邮件可以分析',
    empty: 'AI 没有给出分析结果，请重试',
    not_found: '这家公司还没有 AI 分析',
    running: '这家公司正在分析中，请稍候',
    all_running: '全局分析正在进行中',
    failed: '分析失败：{error}',
    schedule_not_found: '这个日程已经不在分析里了（分析可能刚刚重新生成），请刷新页面',
    action_not_found: '这项待办已经不在分析里了（分析可能刚刚重新生成），请刷新页面',
    action_no_due: '这项待办没有日期，无法加入日程',
  },
  en: {
    no_items: 'This company has no messages or mail to analyze yet',
    empty: 'The AI returned no analysis. Please try again',
    not_found: 'This company has no AI analysis yet',
    running: 'This company is being analyzed right now, please wait',
    all_running: 'The analysis of all companies is already running',
    failed: 'Analysis failed: {error}',
    schedule_not_found: 'This schedule is no longer in the analysis (it may have just been regenerated). Please reload the page',
    action_not_found: 'This to-do is no longer in the analysis (it may have just been regenerated). Please reload the page',
    action_no_due: 'This to-do has no date, so it cannot go on the calendar',
  },
  ja: {
    no_items: 'この企業には分析できるメッセージやメールがまだありません',
    empty: 'AI が分析結果を返しませんでした。もう一度お試しください',
    not_found: 'この企業の AI 分析はまだありません',
    running: 'この企業は現在分析中です。しばらくお待ちください',
    all_running: '全社の分析はすでに実行中です',
    failed: '分析に失敗しました：{error}',
    schedule_not_found: 'この日程は分析に含まれていません（再分析された可能性があります）。ページを再読み込みしてください',
    action_not_found: 'このやることは分析に含まれていません（再分析された可能性があります）。ページを再読み込みしてください',
    action_no_due: 'このやることには日付がないため、日程に追加できません',
  },
}
