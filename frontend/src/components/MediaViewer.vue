<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { api, codeMessage } from '../api'
import { toast } from '../toast'
import { formatFullTime } from '../constants'
import Modal from './Modal.vue'
import ReplyDialog from './ReplyDialog.vue'
import { analyses, loadAnalysis } from '../analysis'
import { docKind, editKind, isDoc } from '../docTypes'
import OfficeEditor from './OfficeEditor.vue'
import DocPreview from './DocPreview.vue'

// a file of the 图片 tab: the picture or the player, its AI 分析 (a video: local transcript + what the AI makes of it;
// a picture: what the AI reads in it), and the 删除 of the file. es: a 其他资料 file of the entry sheet page instead,
// which can also be a document (PDF, Word, ...): shown like the DocViewer, its text read for the AI
const props = defineProps({
  media: { type: Object, required: true },
  offer: { type: Object, default: null }, // the company: what the video asks the user to do goes among its to-dos
  groups: { type: Array, default: () => [] },
  autostart: Boolean, // start the analysis right away when the file has none yet
  es: Boolean,
})
const emit = defineEmits(['close', 'move', 'analyzed', 'delete', 'saved', 'persona']) // saved: what the server answered to an edited .docx / .xlsx
// persona: a screenshot of an 適性検査 (its answers read) asks for the 人物像 of its whole group (PersonaDialog)
const { t } = useI18n()

const POLL_MS = 1500
const calls = props.es
  ? { url: api.esFileUrl, open: api.openEsFile, save: api.saveEsFileContent, get: api.getEsFileAnalysis, analyze: api.analyzeEsFile, stop: api.stopEsFileAnalysis, review: api.reviewEsFile }
  : { url: api.imageUrl, open: api.openImage, save: api.saveImageContent, get: api.getMediaAnalysis, analyze: api.analyzeMedia, stop: api.stopMediaAnalysis, review: api.reviewMedia }

const player = ref(null)
const analysis = ref(null) // GET /images/{id}/analysis
const whisperModel = ref('') // the speech model a new run would use (settings page)
const tab = ref('result')
const starting = ref(false)

const job = computed(() => analysis.value?.job)
const result = computed(() => analysis.value?.result)
const transcript = computed(() => analysis.value?.transcript ?? [])
const actions = computed(() => result.value?.actions ?? [])
const mailing = ref(null) // the to-do the AI mail dialog is open for
// the to-do of the AI 分析 a point of the video became (the same title, from this file)
const todoOf = (x) => props.offer && analyses[props.offer.id]?.actions.find((a) => a.source === 'media' && a.ref_id === props.media.id && a.title === x.title)
const isAudio = computed(() => props.media.mime.startsWith('audio/'))
const isImage = computed(() => props.media.mime.startsWith('image/'))
const isDocument = computed(() => isDoc(props.media.mime))
const kind = computed(() => (isDocument.value ? docKind(props.media.mime) : ''))
const inline = computed(() => kind.value === 'pdf' || kind.value === 'text') // the browser shows these itself
// a picture or a document: one AI call, its result carries the text read (no transcript, no timestamps)
const textual = computed(() => isImage.value || isDocument.value)
const textLabel = computed(() => (isDocument.value ? 'entrySheet.files.tabText' : 'offerDetail.media.tabText'))
// 面试评分 (interview.py): a recording of an interview scored as an interviewer would, apart from its AI 分析
const review = computed(() => analysis.value?.review)
const reviewErrorText = computed(() => analysis.value?.review_error && codeMessage(analysis.value.review_error.code, analysis.value.review_error.params))
const grade = (score) => (score == null ? '' : score >= 80 ? 'good' : score >= 65 ? 'fair' : 'poor')

const editable = computed(() => !!editKind(props.media.mime))
const editing = ref(false)
const version = ref(0) // raised by a save: the preview reads the file again
const saveEdit = (blob) => calls.save(props.media.id, blob)
function onSaved(answer) {
  version.value++
  emit('saved', answer)
}

const opening = ref(false)
async function openLocal() {
  opening.value = true
  try {
    await calls.open(props.media.id)
    toast(t('offerDetail.docs.opened'))
  } catch (e) {
    toast(e.message, 'err')
  } finally {
    opening.value = false
  }
}

let timer = null
async function load() {
  clearTimeout(timer)
  try {
    const was = analysis.value
    analysis.value = await calls.get(props.media.id)
    if (was?.job?.kind === 'review' && !analysis.value.job) tab.value = 'review'
    else if (was?.job && !analysis.value.job && analysis.value.result) {
      emit('analyzed', props.media.id)
      if (props.offer) loadAnalysis(props.offer.id) // its to-dos were just added
    }
  } catch (e) {
    toast(e.message, 'err')
    return
  }
  if (job.value) timer = setTimeout(load, POLL_MS)
}

onMounted(async () => {
  if (props.offer && !(props.offer.id in analyses)) loadAnalysis(props.offer.id)
  load().then(() => {
    if (props.autostart && analysis.value && !job.value && !result.value) analyze()
  })
  try {
    whisperModel.value = (await api.getSettings()).whisper_model
  } catch {}
})
onBeforeUnmount(() => clearTimeout(timer))
watch(() => props.media.id, () => {
  analysis.value = null
  tab.value = 'result'
  load()
})

async function analyze(full = false) {
  starting.value = true
  try {
    analysis.value = await calls.analyze(props.media.id, full)
    toast(t('offerDetail.media.started'))
    load()
  } catch (e) {
    toast(e.message, 'err')
  } finally {
    starting.value = false
  }
}

// full: transcribe again first; the review is saved apart, the AI 分析 stays as it is
async function startReview(full = false) {
  starting.value = true
  try {
    analysis.value = await calls.review(props.media.id, full)
    toast(t('offerDetail.review.started'))
    tab.value = 'review'
    load()
  } catch (e) {
    toast(e.message, 'err')
  } finally {
    starting.value = false
  }
}

async function stop() {
  try {
    analysis.value = await calls.stop(props.media.id)
    // the AI call cannot be cut off: the run ends when it answers, and that answer is not saved
    toast(t(['analyze', 'review'].includes(analysis.value.job?.stage) ? 'offerDetail.media.stopping' : 'offerDetail.media.stopped'))
    load()
  } catch (e) {
    toast(e.message, 'err')
  }
}

const stageText = computed(() => job.value && t(`offerDetail.media.stage.${job.value.stage}`, { model: job.value.model }))
const percent = computed(() => (job.value?.progress == null ? null : Math.round(job.value.progress * 100)))
const errorText = computed(() => analysis.value?.error && codeMessage(analysis.value.error.code, analysis.value.error.params))

function clock(sec) {
  const s = Math.floor(sec ?? 0)
  const mmss = `${Math.floor((s / 60) % 60)}:${String(s % 60).padStart(2, '0')}`
  return s >= 3600 ? `${Math.floor(s / 3600)}:${mmss.padStart(5, '0')}` : mmss
}

function seek(sec) {
  if (sec == null || !player.value) return
  player.value.currentTime = sec
  player.value.play().catch(() => {})
}

async function copyTranscript() {
  const text = textual.value ? result.value?.text ?? '' : transcript.value.map((s) => `[${clock(s.start)}] ${s.text}`).join('\n')
  try {
    await navigator.clipboard.writeText(text)
    toast(t(textual.value ? 'offerDetail.media.copiedText' : 'offerDetail.media.copied'))
  } catch (e) {
    toast(e.message, 'err')
  }
}
</script>

<template>
  <Modal :title="media.name || '—'" width="1180px" @close="emit('close')">
    <div class="layout">
      <div class="left">
        <template v-if="isDocument">
          <iframe v-if="inline" class="frame" :src="calls.url(media.id)" :title="media.name" />
          <div v-else-if="editable" class="frame doc">
            <DocPreview v-if="!editing" :file="media" :url="calls.url(media.id)" :version="version" class="fill" />
          </div>
          <div v-else class="none">
            <span class="ext" :class="kind">{{ kind.toUpperCase() }}</span>
            <p class="muted">{{ $t('offerDetail.docs.noPreview') }}</p>
          </div>
        </template>
        <a v-else-if="isImage" class="pic" :href="calls.url(media.id)" target="_blank" rel="noopener" :title="$t('offerDetail.media.openFull')">
          <img :src="calls.url(media.id)" :alt="media.name" />
        </a>
        <audio v-else-if="isAudio" ref="player" class="audio" :src="calls.url(media.id)" controls preload="metadata" />
        <video v-else ref="player" class="video" :src="calls.url(media.id)" controls preload="metadata" />
        <div class="bar">
          <a class="open" :href="calls.url(media.id)" target="_blank" rel="noopener">↗ {{ media.name || media.id }}</a>
          <template v-if="isDocument">
            <button v-if="editable" class="btn primary sm" @click="editing = true">✎ {{ $t('offerDetail.docs.edit') }}</button>
            <button class="btn ghost sm" :disabled="opening" @click="openLocal">{{ $t('offerDetail.docs.openLocal') }}</button>
            <a class="btn ghost sm" :href="`${calls.url(media.id)}?download=1`">{{ $t('offerDetail.docs.download') }}</a>
          </template>
          <label v-if="groups.length" class="move">{{ $t('offerDetail.images.moveTo') }}
            <select class="select" :value="media.group_id ?? ''" @change="emit('move', $event.target.value ? Number($event.target.value) : null)">
              <option value="">{{ $t('offerDetail.images.ungrouped') }}</option>
              <option v-for="g in groups" :key="g.id" :value="g.id">{{ g.name }}</option>
            </select>
          </label>
          <button class="btn danger sm del" @click="emit('delete')">{{ $t('common.delete') }}</button>
        </div>
      </div>

      <div class="right">
        <div v-if="!analysis" class="muted small">…</div>

        <!-- a run under way -->
        <div v-else-if="job" class="running">
          <div class="run-head">
            <span class="spin" aria-hidden="true" />
            <span>{{ stageText }}</span>
            <span v-if="percent != null" class="num muted">{{ percent }}%</span>
            <button class="btn ghost sm stop" @click="stop">{{ $t('offerDetail.media.stop') }}</button>
          </div>
          <div class="progress" :class="{ indeterminate: percent == null }"><i :style="percent != null ? { width: percent + '%' } : null" /></div>
        </div>

        <!-- nothing analyzed yet -->
        <div v-else-if="!result && !transcript.length" class="start">
          <p v-if="errorText" class="error">{{ $t('offerDetail.media.failed') }}：{{ errorText }}</p>
          <p v-if="reviewErrorText" class="error">{{ $t('offerDetail.review.failed') }}：{{ reviewErrorText }}</p>
          <p class="muted small">
            {{ isDocument ? $t('entrySheet.files.docIntro')
              : isImage ? $t(es ? 'entrySheet.files.imageIntro' : 'offerDetail.media.imageIntro')
              : $t('offerDetail.media.intro', { model: whisperModel || '…' }) }}
            <template v-if="es">{{ $t('entrySheet.files.aiNote') }}</template>
          </p>
          <div class="start-ops">
            <button class="btn primary" :disabled="starting" @click="analyze()">✦ {{ $t('offerDetail.media.analyze') }}</button>
            <button v-if="!textual" class="btn" :disabled="starting" :title="$t('offerDetail.review.buttonTitle')" @click="startReview()">
              ✦ {{ $t('offerDetail.review.button') }}
            </button>
          </div>
        </div>

        <template v-else>
          <p v-if="errorText" class="error">
            {{ $t('offerDetail.media.failed') }}：{{ errorText }}
            <span v-if="transcript.length" class="muted"> · {{ $t('offerDetail.media.transcriptKept') }}</span>
          </p>
          <div class="right-head">
            <div class="seg">
              <button type="button" :class="{ on: tab === 'result' }" @click="tab = 'result'">{{ $t('offerDetail.media.tabResult') }}</button>
              <button v-if="textual" type="button" :class="{ on: tab === 'transcript' }" @click="tab = 'transcript'">{{ $t(textLabel) }}</button>
              <button v-else type="button" :class="{ on: tab === 'transcript' }" @click="tab = 'transcript'">
                {{ $t('offerDetail.media.tabTranscript') }} <span class="num muted">{{ transcript.length }}</span>
              </button>
              <button v-if="!textual" type="button" :class="{ on: tab === 'review' }" @click="tab = 'review'">
                {{ $t('offerDetail.review.tab') }} <span v-if="review?.interview && review.score != null" class="num muted">{{ review.score }}</span>
              </button>
            </div>
            <div v-if="tab === 'review'" class="actions">
              <button v-if="review" class="btn sm" :disabled="starting || !transcript.length" :title="$t('offerDetail.review.reviewAgainHint')" @click="startReview()">
                ↻ {{ $t('offerDetail.review.reviewAgain') }}
              </button>
            </div>
            <div v-else-if="textual" class="actions">
              <button class="btn sm" :disabled="starting" @click="analyze()">↻ {{ $t('offerDetail.media.reanalyze') }}</button>
            </div>
            <div v-else class="actions">
              <button class="btn sm" :disabled="starting || !transcript.length" :title="$t('offerDetail.media.reanalyzeHint')" @click="analyze()">
                ↻ {{ $t('offerDetail.media.reanalyze') }}
              </button>
              <button class="btn ghost sm" :disabled="starting" :title="$t('offerDetail.media.retranscribeHint')" @click="analyze(true)">
                {{ $t('offerDetail.media.retranscribe') }}
              </button>
            </div>
          </div>

          <div v-if="tab === 'result'" class="result">
            <template v-if="result">
              <div class="summary">
                <span v-if="result.kind" class="badge">{{ result.kind }}</span>
                <p>{{ result.summary }}</p>
              </div>
              <section v-if="!es && result.answers?.length" class="test">
                <span>{{ $t('offerDetail.media.answersFound', { n: result.answers.length }) }}</span>
                <button class="btn primary sm" @click="emit('persona')">✦ {{ $t('offerDetail.media.openPersona') }}</button>
              </section>
              <section v-if="actions.length" class="todo">
                <h4>{{ $t('offerDetail.media.actions') }}</h4>
                <ul class="points">
                  <li v-for="(x, i) in actions" :key="i">
                    <button v-if="x.at != null" class="time num" :title="$t('offerDetail.media.seekHint')" @click="seek(x.at)">{{ x.time }}</button>
                    <div class="todo-body">
                      <div><b>{{ x.title }}</b><span v-if="x.due" class="num muted"> · {{ x.due }}</span><span v-if="x.detail"> — {{ x.detail }}</span></div>
                      <div v-if="todoOf(x)" class="todo-ops">
                        <span class="muted small">✓ {{ $t('offerDetail.media.actionsAdded') }}</span>
                        <button v-if="x.kind === 'contact' && !todoOf(x).confirmed_at" class="btn primary sm" @click="mailing = todoOf(x).id">✦ {{ $t('offerDetail.media.writeMail') }}</button>
                      </div>
                    </div>
                  </li>
                </ul>
              </section>
              <section v-if="result.points.length">
                <h4>{{ $t('offerDetail.media.points') }}</h4>
                <ul class="points">
                  <li v-for="(p, i) in result.points" :key="i">
                    <button v-if="p.at != null" class="time num" :title="$t('offerDetail.media.seekHint')" @click="seek(p.at)">{{ p.time }}</button>
                    <div><b>{{ p.title }}</b><span v-if="p.detail"> — {{ p.detail }}</span></div>
                  </li>
                </ul>
              </section>
              <section v-if="result.uses?.length">
                <h4>{{ $t('offerDetail.media.uses') }}</h4>
                <ul class="list"><li v-for="(x, i) in result.uses" :key="i">{{ x }}</li></ul>
              </section>
              <section v-if="result.tips.length">
                <h4>{{ $t('offerDetail.media.tips') }}</h4>
                <ul class="list"><li v-for="(x, i) in result.tips" :key="i">{{ x }}</li></ul>
              </section>
              <section v-if="result.questions.length">
                <h4>{{ $t('offerDetail.media.questions') }}</h4>
                <ul class="list"><li v-for="(x, i) in result.questions" :key="i">{{ x }}</li></ul>
              </section>
              <p class="meta muted">
                {{ textual
                  ? $t('offerDetail.media.metaImage', { model: analysis.model, time: formatFullTime(analysis.created_at) })
                  : $t('offerDetail.media.meta', { whisper: analysis.whisper_model, model: analysis.model, time: formatFullTime(analysis.created_at) }) }}
              </p>
            </template>
          </div>

          <div v-else-if="tab === 'review'" class="result">
            <p v-if="reviewErrorText" class="error">{{ $t('offerDetail.review.failed') }}：{{ reviewErrorText }}</p>
            <div v-if="!review" class="start">
              <p class="muted small">{{ $t(offer ? 'offerDetail.review.intro' : 'offerDetail.review.introEs') }}</p>
              <button class="btn primary" :disabled="starting" @click="startReview()">✦ {{ $t('offerDetail.review.start') }}</button>
            </div>
            <p v-else-if="!review.interview" class="muted">{{ $t('offerDetail.review.notInterview') }}</p>
            <template v-else>
              <div class="score-head">
                <div class="score" :class="grade(review.score)">
                  <b class="num">{{ review.score ?? '—' }}</b><span class="muted small">/100</span>
                </div>
                <div class="verdict">
                  <b v-if="review.verdict">{{ review.verdict }}</b>
                  <p>{{ review.summary }}</p>
                </div>
              </div>
              <section v-if="review.dimensions.length">
                <h4>{{ $t('offerDetail.review.dimensions') }}</h4>
                <ul class="dims">
                  <li v-for="(d, i) in review.dimensions" :key="i">
                    <div class="dim-head">
                      <b>{{ d.name }}</b>
                      <span v-if="d.score" class="meter" :aria-label="`${d.score} / 5`"><i v-for="n in 5" :key="n" :class="{ on: n <= d.score }" /></span>
                      <span v-if="d.score" class="num muted small">{{ d.score }}/5</span>
                    </div>
                    <div v-if="d.detail" class="detail">{{ d.detail }}</div>
                  </li>
                </ul>
              </section>
              <section v-if="review.weaknesses.length" class="weak">
                <h4>{{ $t('offerDetail.review.weaknesses') }}</h4>
                <ul class="points">
                  <li v-for="(w, i) in review.weaknesses" :key="i">
                    <button v-if="w.at != null" class="time num" :title="$t('offerDetail.media.seekHint')" @click="seek(w.at)">{{ w.time }}</button>
                    <div>
                      <div><b>{{ w.title }}</b><span v-if="w.detail"> — {{ w.detail }}</span></div>
                      <div v-if="w.fix" class="fix">{{ $t('offerDetail.review.fix') }}{{ w.fix }}</div>
                    </div>
                  </li>
                </ul>
              </section>
              <section v-if="review.qa.length">
                <h4>{{ $t('offerDetail.review.qa') }}</h4>
                <ul class="points qa">
                  <li v-for="(q, i) in review.qa" :key="i">
                    <button v-if="q.at != null" class="time num" :title="$t('offerDetail.media.seekHint')" @click="seek(q.at)">{{ q.time }}</button>
                    <div class="qa-body">
                      <div class="dim-head">
                        <b>{{ q.question }}</b>
                        <span v-if="q.score" class="meter" :aria-label="`${q.score} / 5`"><i v-for="n in 5" :key="n" :class="{ on: n <= q.score }" /></span>
                      </div>
                      <div v-if="q.answer" class="detail">{{ $t('offerDetail.review.answer') }}{{ q.answer }}</div>
                      <div v-if="q.comment">{{ q.comment }}</div>
                      <details v-if="q.better" class="better">
                        <summary>{{ $t('offerDetail.review.better') }}</summary>
                        <p>{{ q.better }}</p>
                      </details>
                    </div>
                  </li>
                </ul>
              </section>
              <section v-if="review.strengths.length">
                <h4>{{ $t('offerDetail.review.strengths') }}</h4>
                <ul class="points">
                  <li v-for="(s, i) in review.strengths" :key="i">
                    <button v-if="s.at != null" class="time num" :title="$t('offerDetail.media.seekHint')" @click="seek(s.at)">{{ s.time }}</button>
                    <div><b>{{ s.title }}</b><span v-if="s.detail"> — {{ s.detail }}</span></div>
                  </li>
                </ul>
              </section>
              <section v-if="review.next.length">
                <h4>{{ $t('offerDetail.review.next') }}</h4>
                <ul class="list"><li v-for="(x, i) in review.next" :key="i">{{ x }}</li></ul>
              </section>
              <p class="meta muted">{{ $t('offerDetail.review.meta', { model: analysis.review_model, time: formatFullTime(analysis.review_at) }) }}</p>
            </template>
          </div>

          <div v-else-if="textual" class="transcript">
            <div class="tr-head muted small">
              <button class="btn ghost sm" :disabled="!result?.text" @click="copyTranscript">{{ $t('offerDetail.media.copyText') }}</button>
            </div>
            <p v-if="result?.text" class="ocr">{{ result.text }}</p>
            <p v-else class="muted small">{{ $t('offerDetail.media.noText') }}</p>
          </div>

          <div v-else class="transcript">
            <div class="tr-head muted small">
              <span v-if="analysis.language">{{ $t('offerDetail.media.lang', { lang: analysis.language }) }}</span>
              <span v-if="analysis.duration">{{ $t('offerDetail.media.duration', { time: clock(analysis.duration) }) }}</span>
              <button class="btn ghost sm" @click="copyTranscript">{{ $t('offerDetail.media.copy') }}</button>
            </div>
            <p v-for="(s, i) in transcript" :key="i" class="line">
              <button class="time num" :title="$t('offerDetail.media.seekHint')" @click="seek(s.start)">{{ clock(s.start) }}</button>
              <span>{{ s.text }}</span>
            </p>
          </div>
        </template>
      </div>
    </div>
    <OfficeEditor
      v-if="editing" :file="media" :url="calls.url(media.id)" :save="saveEdit" @close="editing = false" @saved="onSaved"
    />
    <ReplyDialog v-if="mailing && offer" :offer-id="offer.id" :company="offer.company" kind="mail" :action-id="mailing" @close="mailing = null" />
  </Modal>
</template>

<style scoped>
.layout { display: grid; grid-template-columns: minmax(0, 1.25fr) minmax(0, 1fr); gap: 18px; align-items: start; }
@media (max-width: 900px) { .layout { grid-template-columns: 1fr; } }
.left { position: sticky; top: 0; display: flex; flex-direction: column; gap: 10px; }
.video { width: 100%; max-height: 70vh; background: #000; border-radius: var(--radius-sm); }
.audio { width: 100%; }
.pic { display: block; border-radius: var(--radius-sm); overflow: hidden; background: var(--surface-2); cursor: zoom-in; }
.pic img { display: block; width: 100%; max-height: 70vh; object-fit: contain; }
.frame { width: 100%; height: 70vh; border: 1px solid var(--border); border-radius: var(--radius-sm); background: #fff; }
.frame.doc { border: 0; background: none; }
.fill { width: 100%; height: 100%; }
.none {
  display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 12px;
  min-height: 280px; padding: 24px; border: 1px dashed var(--border-strong); border-radius: var(--radius-sm); text-align: center;
}
.none p { margin: 0; font-size: 13px; }
.ext { padding: 6px 12px; border-radius: 6px; font: 700 14px var(--font); color: #fff; background: var(--muted); }
.ext.word { background: #2b579a; }
.ext.excel { background: #217346; }
.ext.ppt { background: #c43e1c; }
.bar { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; font-size: 13px; }
.open { flex: 1; color: var(--text-2); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; min-width: 0; }
.open:hover { color: var(--text); text-decoration: underline; }
.move { display: flex; align-items: center; gap: 6px; color: var(--text-2); white-space: nowrap; flex-shrink: 0; }
.move .select { height: 28px; font-size: 13px; }
.del { flex-shrink: 0; }

.right { display: flex; flex-direction: column; gap: 12px; min-width: 0; max-height: 72vh; overflow-y: auto; padding-right: 4px; }
.small { font-size: 12px; }
.error { margin: 0; color: var(--danger); font-size: 13px; line-height: 1.6; }
.start { display: flex; flex-direction: column; align-items: flex-start; gap: 12px; }
.start p { margin: 0; line-height: 1.7; }

.running { display: flex; flex-direction: column; gap: 10px; }
.run-head { display: flex; align-items: center; gap: 8px; font-size: 13px; }
.stop { margin-left: auto; }
.spin { width: 12px; height: 12px; border: 2px solid var(--border-strong); border-top-color: var(--accent); border-radius: 50%; animation: spin 0.8s linear infinite; }
.progress { height: 4px; border-radius: 2px; background: var(--surface-3); overflow: hidden; }
.progress i { display: block; height: 100%; background: var(--accent); transition: width 0.4s; }
.progress.indeterminate i { width: 30%; animation: slide 1.2s ease-in-out infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
@keyframes slide { from { transform: translateX(-100%); } to { transform: translateX(340%); } }

.right-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; }
.seg button { padding: 4px 12px; font-size: 13px; }
.actions { display: flex; gap: 4px; }

.result { display: flex; flex-direction: column; gap: 14px; font-size: 13px; line-height: 1.7; }
.summary { display: flex; flex-direction: column; align-items: flex-start; gap: 6px; }
.summary p { margin: 0; }
section h4 { margin: 0 0 6px; font-size: 13px; color: var(--text-2); font-weight: 600; }
.points, .list { margin: 0; padding: 0; list-style: none; display: flex; flex-direction: column; gap: 6px; }
.points li { display: flex; gap: 8px; align-items: baseline; }
.list li { padding-left: 14px; position: relative; }
.list li::before { content: '·'; position: absolute; left: 4px; color: var(--muted); }
.meta { margin: 0; font-size: 12px; }
.todo { padding: 10px 12px; border: 1px solid var(--accent); border-radius: var(--radius-sm); background: var(--accent-soft); }
.test { display: flex; align-items: center; justify-content: space-between; gap: 10px; padding: 8px 12px; border: 1px solid var(--accent); border-radius: var(--radius-sm); background: var(--accent-soft); }
.todo-body { display: flex; flex-direction: column; gap: 4px; min-width: 0; }
.todo-ops { display: flex; align-items: center; gap: 8px; }

.time {
  flex: none; border: 0; background: var(--accent-soft); color: var(--accent); border-radius: 4px; padding: 0 6px;
  font-size: 12px; line-height: 20px; cursor: pointer;
}
.time:hover { background: var(--accent); color: #fff; }
.transcript { display: flex; flex-direction: column; gap: 4px; font-size: 13px; line-height: 1.7; }
.tr-head { display: flex; align-items: center; gap: 12px; margin-bottom: 4px; }
.tr-head .btn { margin-left: auto; }
.line { margin: 0; display: flex; gap: 8px; align-items: baseline; }

.start-ops { display: flex; gap: 8px; flex-wrap: wrap; }
.score-head { display: flex; gap: 14px; align-items: flex-start; }
.score { flex: none; display: flex; align-items: baseline; gap: 2px; padding: 6px 12px; border-radius: var(--radius-sm); background: var(--surface-2); }
.score b { font-size: 28px; line-height: 1.1; }
.score.good b { color: var(--ok); }
.score.fair b { color: var(--warn); }
.score.poor b { color: var(--danger); }
.verdict { display: flex; flex-direction: column; gap: 4px; min-width: 0; }
.verdict p { margin: 0; }
.dims { margin: 0; padding: 0; list-style: none; display: flex; flex-direction: column; gap: 8px; }
.dim-head { display: flex; align-items: center; gap: 10px; }
.meter { display: inline-flex; gap: 3px; margin-left: auto; flex: none; }
.meter i { width: 16px; height: 6px; border-radius: 3px; background: var(--surface-3); }
.meter i.on { background: var(--accent); }
.detail { color: var(--text-2); }
.weak { padding: 10px 12px; border: 1px solid var(--danger); border-radius: var(--radius-sm); background: var(--danger-soft); }
.fix { margin-top: 2px; color: var(--text); }
.qa li { padding-bottom: 6px; border-bottom: 1px solid var(--border); }
.qa li:last-child { border-bottom: 0; }
.qa-body { display: flex; flex-direction: column; gap: 2px; min-width: 0; flex: 1; }
.better summary { cursor: pointer; color: var(--accent); font-size: 12px; }
.better p { margin: 4px 0 0; white-space: pre-wrap; }
.ocr { margin: 0; white-space: pre-wrap; word-break: break-word; }
</style>
