// Backend calendar sync codes (calendar.*, see backend/app/calsync). Key = code without the "calendar." prefix.
// Shown as t('backend.calendar.<key>', params).
export default {
  zh: {
    running: '正在同步…',
    done: '完成：日历中新建 {pushed_new}、更新 {pushed}、删除 {pushed_deleted}；应用中导入 {pulled_new}、更新 {pulled}、删除 {pulled_deleted}；冲突 {conflicts}',
    not_connected: '未同步：还没有连接这个日历',
    no_calendar: '未同步：请先选择要同步的日历',
    auth_failed: '同步失败：日历拒绝了登录，请重新连接',
    failed: '同步失败：{error}',
  },
  en: {
    running: 'Syncing…',
    done: 'Done: calendar {pushed_new} created, {pushed} updated, {pushed_deleted} deleted; app {pulled_new} imported, {pulled} updated, {pulled_deleted} deleted; conflicts: {conflicts}',
    not_connected: 'Not synced: this calendar is not connected',
    no_calendar: 'Not synced: pick the calendar to sync with first',
    auth_failed: 'Sync failed: the calendar refused the sign-in, please connect again',
    failed: 'Sync failed: {error}',
  },
  ja: {
    running: '同期中…',
    done: '完了：カレンダーに作成 {pushed_new}・更新 {pushed}・削除 {pushed_deleted}；アプリに取り込み {pulled_new}・更新 {pulled}・削除 {pulled_deleted}；競合 {conflicts}',
    not_connected: '未同期：このカレンダーはまだ接続されていません',
    no_calendar: '未同期：先に同期するカレンダーを選んでください',
    auth_failed: '同期に失敗しました：カレンダーにサインインを拒否されました。再接続してください',
    failed: '同期に失敗しました：{error}',
  },
}
