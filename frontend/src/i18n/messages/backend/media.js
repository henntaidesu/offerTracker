// Backend media codes (media.*): 视频分析 of a video or audio file on the 图片 tab. Key = code without the "media." prefix.
// Shown as t('backend.media.<key>', params).
export default {
  zh: {
    not_media: '这不是视频或音频文件',
    running: '这个视频正在分析中，请稍候',
    no_audio: '这个视频没有声音，无法转写',
    no_speech: '视频里没有识别出说话内容',
    decode_failed: '无法读取这个视频：{detail}',
    download_failed: '语音识别模型下载失败（需要能访问 huggingface.co）：{detail}',
    failed: '分析失败：{detail}',
  },
  en: {
    not_media: 'This is not a video or audio file',
    running: 'This video is being analyzed right now, please wait',
    no_audio: 'This video has no sound to transcribe',
    no_speech: 'No speech was recognized in this video',
    decode_failed: 'Could not read this video: {detail}',
    download_failed: 'The speech recognition model could not be downloaded (huggingface.co must be reachable): {detail}',
    failed: 'Analysis failed: {detail}',
  },
  ja: {
    not_media: '動画・音声ファイルではありません',
    running: 'この動画は分析中です。しばらくお待ちください',
    no_audio: 'この動画には音声がないため文字起こしできません',
    no_speech: '動画から発話を認識できませんでした',
    decode_failed: 'この動画を読み込めません：{detail}',
    download_failed: '音声認識モデルをダウンロードできませんでした（huggingface.co に接続できる必要があります）：{detail}',
    failed: '分析に失敗しました：{detail}',
  },
}
