// Backend timeline codes (events.*) written by the backend for manual / status actions and snapshots.
// Key = code without the "events." prefix. Shown as t('backend.events.<key>', params).
// status / from / to hold status keys (new, reviewing, ...): the frontend translates them to labels.
export default {
  zh: {
    created: '录入 Offer（{status}）',
    status_changed: '状态：{from} → {to}',
    next_action: '{text}',
    next_done: '已完成：{text}',
    schedule_added: '日程：{title}',
    snapshot_before_restore: '恢复前自动备份',
  },
  en: {
    created: 'Offer added ({status})',
    status_changed: 'Status: {from} → {to}',
    next_action: '{text}',
    next_done: 'Done: {text}',
    schedule_added: 'Schedule: {title}',
    snapshot_before_restore: 'Automatic backup before restore',
  },
  ja: {
    created: 'Offer を登録（{status}）',
    status_changed: 'ステータス：{from} → {to}',
    next_action: '{text}',
    next_done: '完了：{text}',
    schedule_added: '日程：{title}',
    snapshot_before_restore: '復元前の自動バックアップ',
  },
};
