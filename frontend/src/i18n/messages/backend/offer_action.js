// Backend codes of 承認 / 辞退 on the offer's site (offer_action.*): site_action.py and sync/offer_action.py.
// Key = code without the "offer_action." prefix. Shown as t('backend.offer_action.<key>', params).
export default {
  zh: {
    unsupported: '这家公司不是从 OfferBox 同步来的，不能在这里承認／辞退',
    not_waiting_here: '这个 Offer 现在不是「承認待ち」，不能承認／辞退。可以先同步一次 OfferBox 再看',
    in_progress: '这个 Offer 正在处理中，请等它完成',
    bad_reason: '请选择辞退理由',
    not_waiting: '{site} 上这个 Offer 已经不在等待回复（可能已过期或已处理），什么也没做。请同步一次确认状态',
    form_not_found: '{site} 的页面和预期不一样，没有找到按钮，什么也没提交。页面截图已保存在数据目录里',
    rejected: '{site} 拒绝了这次操作（{status}）',
    unconfirmed: '无法确认 {site} 是否已处理，可能已经生效。请到站点上确认',
  },
  en: {
    unsupported: 'This company was not synced from OfferBox, so it cannot be approved / declined here',
    not_waiting_here: 'This offer is not waiting for an answer, so it cannot be approved / declined. Sync OfferBox to check',
    in_progress: 'This offer is already being answered; wait for it to finish',
    bad_reason: 'Choose a reason for declining',
    not_waiting: 'On {site} this offer no longer waits for an answer (expired or already answered), so nothing was done. Sync to check its status',
    form_not_found: 'The {site} page did not look as expected and its buttons were not found, so nothing was submitted. A screenshot is saved in the data folder',
    rejected: '{site} refused it ({status})',
    unconfirmed: 'Could not confirm that {site} took it; it may have gone through. Check on the site',
  },
  ja: {
    unsupported: 'OfferBox から同期した企業ではないため、ここで承認／辞退できません',
    not_waiting_here: 'このオファーは「承認待ち」ではないため、承認／辞退できません。OfferBox を同期して確認してください',
    in_progress: 'このオファーは処理中です。完了までお待ちください',
    bad_reason: '辞退理由を選択してください',
    not_waiting: '{site} ではこのオファーはすでに返信待ちではありません（期限切れ・処理済み）。何もしていません。同期して状態を確認してください',
    form_not_found: '{site} のページが想定と異なり、ボタンが見つからなかったため何も送信していません。画面のスクリーンショットをデータフォルダに保存しました',
    rejected: '{site} に拒否されました（{status}）',
    unconfirmed: '{site} で処理されたか確認できません。反映済みの可能性があるので、サイトで確認してください',
  },
}
