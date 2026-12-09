// views/Guide.vue: the 使用手册 page (the guide itself is docs/getting-started.<lang>.md).
export default {
  zh: {
    toc: '目录',
    close: '关闭',
    loadFailed: '使用手册加载失败：{message}',
    alert: { note: '说明', tip: '提示', important: '重要', warning: '警告', caution: '注意' },
  },
  en: {
    toc: 'Contents',
    close: 'Close',
    loadFailed: 'Could not load the user guide: {message}',
    alert: { note: 'Note', tip: 'Tip', important: 'Important', warning: 'Warning', caution: 'Caution' },
  },
  ja: {
    toc: '目次',
    close: '閉じる',
    loadFailed: '使い方ガイドを読み込めませんでした：{message}',
    alert: { note: 'メモ', tip: 'ヒント', important: '重要', warning: '警告', caution: '注意' },
  },
}
