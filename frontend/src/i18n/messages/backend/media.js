// Backend media codes (media.*): AI 分析 of an image, video or audio file on the 图片 tab. Key = code without the "media." prefix.
// Shown as t('backend.media.<key>', params).
export default {
  zh: {
    not_media: '这种文件不能分析',
    running: '这个文件正在分析中，请稍候',
    image_unreadable: '无法读取这张图片：{detail}',
    no_audio: '这个视频没有声音，无法转写',
    no_speech: '视频里没有识别出说话内容',
    decode_failed: '无法读取这个视频：{detail}',
    download_failed: '语音识别模型下载失败（需要能访问 huggingface.co）：{detail}',
    failed: '分析失败：{detail}',
  },
  en: {
    not_media: 'This kind of file cannot be analyzed',
    running: 'This file is being analyzed right now, please wait',
    image_unreadable: 'Could not read this image: {detail}',
    no_audio: 'This video has no sound to transcribe',
    no_speech: 'No speech was recognized in this video',
    decode_failed: 'Could not read this video: {detail}',
    download_failed: 'The speech recognition model could not be downloaded (huggingface.co must be reachable): {detail}',
    failed: 'Analysis failed: {detail}',
  },
  ja: {
    not_media: 'この種類のファイルは分析できません',
    running: 'このファイルは分析中です。しばらくお待ちください',
    image_unreadable: 'この画像を読み込めません：{detail}',
    no_audio: 'この動画には音声がないため文字起こしできません',
    no_speech: '動画から発話を認識できませんでした',
    decode_failed: 'この動画を読み込めません：{detail}',
    download_failed: '音声認識モデルをダウンロードできませんでした（huggingface.co に接続できる必要があります）：{detail}',
    failed: '分析に失敗しました：{detail}',
  },
}
