<script setup>
import { computed, nextTick, ref, watch } from 'vue'
import { formatDateTime } from '../constants'
import { linkParts, markText, ownSubject } from '../mailThread'
import { aiOf, marksOf } from '../analysis'
import { fileSize, saveAttachment } from '../mailFiles'
import { toast } from '../toast'
import AiDigest from './AiDigest.vue'
import MarkedText from './MarkedText.vue'
import ReplyButton from './ReplyButton.vue'

// A stored mail on the timeline, with the messages cut out of its quoted conversation hanging under it: every level is
// indented one step further and has its own color, joined to the one above by a line
const props = defineProps({
  node: { type: Object, required: true },
  flash: { type: String, default: '' }, // key of the card to light up (a jump from "same as ...")
})
const emit = defineEmits(['goto', 'read', 'unread'])

const LEVEL_COLORS = ['#38bdf8', '#a78bfa', '#2dd4bf', '#f5a524', '#f472b6']
const showRaw = ref(false)

const color = computed(() => LEVEL_COLORS[(props.node.level - 1) % LEVEL_COLORS.length])
const raw = computed(() => (showRaw.value ? linkParts(props.node.raw) : []))
const subject = computed(() => ownSubject(props.node))
const initial = computed(() => [...(props.node.name || '')].find((c) => /[\p{L}\p{N}]/u.test(c)) ?? '?')
// a stored mail sits under its day, so it carries only the time of day; a quoted message shows its own date as well
const clock = computed(() => {
  const at = props.node.at
  if (!at) return ''
  if (props.node.derived) return formatDateTime(at)
  const hm = at.slice(11, 16)
  return hm && hm !== '00:00' ? hm : ''
})
const refTime = computed(() => (props.node.ref?.at ?? '').replace('T', ' ').slice(0, 16))

// a stored mail is folded to what the AI 分析 says about it (or the start of its text, when it says nothing), its quoted
// conversation with it; 展开原文 (or a click anywhere on the folded card but its own buttons) shows it all. A jump to it (or
// to a message quoted in it) opens it
const expanded = ref(false)
const folded = computed(() => !props.node.derived && !expanded.value)
const ai = computed(() => (props.node.derived ? null : aiOf(props.node.mail.offer_id, 'mail', props.node.mailId)))
const holds = (n, key) => n.key === key || (n.children ?? []).some((c) => holds(c, key))
watch(() => props.flash, (key) => { if (key && !props.node.derived && holds(props.node, key)) expanded.value = true }, { immediate: true })
function toggle() {
  expanded.value = !expanded.value
  if (expanded.value && props.node.unread) emit('read')
  if (!expanded.value) active.value = ''
}

// the passages its to-dos and 日程 rest on are marked in the opened text; a click on one of them in the AI box opens the
// mail and scrolls to its passage
const body = computed(() => markText(props.node.text, marksOf(ai.value)))

// its files are not kept here: the server reads them from Gmail on the click
const fetching = ref(null)
async function download(index, name) {
  fetching.value = index
  try {
    await saveAttachment(props.node.mailId, index, name)
  } catch (e) {
    toast(e.message, 'err')
  } finally {
    fetching.value = null
  }
}
const active = ref('')
const box = ref(null)
async function pick(id) {
  if (!expanded.value) toggle()
  active.value = id
  await nextTick()
  box.value?.querySelector(`mark[data-ids~="${id}"]`)?.scrollIntoView({ behavior: 'smooth', block: 'center' })
}
</script>

<template>
  <li
    :id="`mail-${node.key}`" class="msg" :class="{ mine: node.mine, child: node.derived, unread: node.unread, flash: flash === node.key }"
    :style="node.derived ? { '--lv': node.level, '--lc': color } : null"
  >
    <!-- the entry on the timeline: the dot on the rail, then whether it came in or went out, and when -->
    <div v-if="!node.derived" class="stamp">
      <span class="dot" />
      <span class="tag kind" :class="{ me: node.mine }">{{ node.mine ? $t('mail.card.mine') : $t('mail.card.received') }}</span>
      <span v-if="clock" class="num muted">{{ clock }}</span>
      <!-- a read mail of the company can be put back to unread (an unread one has the pill in its head to read it) -->
      <button v-if="!node.unread && !node.mine" type="button" class="btn ghost unread-btn" @click.stop="emit('unread')">
        {{ $t('mail.card.markUnread') }}
      </button>
    </div>
    <article ref="box" class="card box" @click="node.unread && emit('read')">
      <header class="head">
        <span class="avatar">{{ initial }}</span>
        <div class="who">
          <span class="name">{{ node.name || $t('mail.card.unknownSender') }}</span>
          <span v-if="node.addr && node.addr !== node.name" class="addr muted">{{ node.addr }}</span>
        </div>
        <button v-if="node.unread" type="button" class="unread-tag" :title="$t('mail.card.markRead')" @click.stop="emit('read')">
          {{ $t('mail.card.unread') }}
        </button>
        <!-- a message cut out of the quoted conversation has no place on the rail: its own tags and date stay in the head -->
        <template v-if="node.derived">
          <span v-if="node.mine" class="tag kind me">{{ $t('mail.card.mine') }}</span>
          <span class="tag kind lv" :title="$t('mail.card.quotedTip')">{{ $t('mail.card.quoted', { n: node.level }) }}</span>
          <span class="when num muted">{{ clock || $t('mail.card.noTime') }}</span>
        </template>
        <button v-if="!node.derived" type="button" class="btn sm fold" :class="{ on: expanded }" @click.stop="toggle">
          {{ expanded ? `▴ ${$t('analyze.hideOriginal')}` : `▾ ${$t('analyze.showOriginal')}` }}<template v-if="!expanded && node.children?.length"> · {{ $t('mail.card.threads', { n: node.children.length }) }}</template>
        </button>
        <ReplyButton
          v-if="!node.derived && !node.mine" :offer-id="node.mail.offer_id" :company="node.mail.company" kind="mail" :ref-id="node.mailId"
        />
      </header>

      <!-- the AI box's items and its link keep their own clicks (they stop it); a click on the rest opens the mail -->
      <div v-if="folded" class="peek" :title="$t('analyze.showOriginal')" @click.stop="toggle">
        <div v-if="subject" class="subject">{{ subject }}</div>
        <AiDigest v-if="ai" :ai="ai" :offer-id="node.mail.offer_id" :marked="body.found" @pick="pick" />
        <div v-else class="text preview">{{ node.text || node.raw }}</div>
      </div>
      <button v-else-if="node.ref" type="button" class="link same" @click="emit('goto', node.ref.key)">
        {{ $t('mail.card.same', { time: refTime }) }}
      </button>
      <template v-else>
        <div v-if="subject" class="subject">{{ subject }}</div>
        <AiDigest v-if="ai" :ai="ai" :offer-id="node.mail.offer_id" :marked="body.found" :active="active" @pick="pick" />
        <MarkedText v-if="node.text" class="text" :parts="body.parts" :active="active" />
        <div v-else-if="!node.derived" class="text muted">{{ $t('mail.row.noBody') }}</div>
      </template>

      <ul v-if="!node.derived && node.mail.attachments?.length" class="files" @click.stop>
        <li v-for="(f, i) in node.mail.attachments" :key="i">
          <button type="button" class="file" :disabled="fetching === i" :title="$t('mail.row.download')" @click="download(i, f.name)">
            📎 <span class="fname">{{ f.name || '—' }}</span>
            <span class="muted num">{{ fetching === i ? $t('mail.row.downloading') : fileSize(f.size) }}</span>
          </button>
        </li>
      </ul>

      <footer v-if="!folded && !node.derived && node.threadCount" class="foot">
        <span class="muted">{{ $t('mail.card.threads', { n: node.threadCount }) }}</span>
        <button type="button" class="btn ghost sm" @click="showRaw = !showRaw">
          {{ showRaw ? $t('mail.card.hideRaw') : $t('mail.card.showRaw') }}
        </button>
      </footer>

      <div v-if="showRaw && !folded" class="raw">
        <template v-for="(p, i) in raw" :key="i"><a v-if="i % 2" :href="p" target="_blank" rel="noopener noreferrer">{{ p }}</a><template v-else>{{ p }}</template></template>
      </div>
    </article>

    <ul v-if="!folded && node.children?.length" class="thread">
      <MailMessage v-for="c in node.children" :key="c.key" :node="c" :flash="flash" @goto="emit('goto', $event)" />
    </ul>
  </li>
</template>

<style scoped>
.msg { position: relative; margin-bottom: 10px; }
.box { padding: 12px 14px; transition: border-color .3s, box-shadow .3s; }
.msg.flash > .box { border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-soft); }

/* unread: an accent edge on the card, a filled accent dot on the rail and an "unread" pill; a click on the card clears it */
.msg.unread > .box { box-shadow: inset 3px 0 0 var(--accent); }
.msg.unread > .stamp > .dot { background: var(--accent); box-shadow: 0 0 0 3px var(--bg), 0 0 0 5px var(--accent-soft); }
.unread-tag {
  flex: none; height: 18px; padding: 0 8px; border: 0; border-radius: 999px; background: var(--accent); color: #fff;
  font: 600 11px var(--font); cursor: pointer;
}
.unread-tag:hover { background: #4a7cf0; }
.msg.mine > .box { border-color: color-mix(in srgb, var(--accent) 40%, var(--border)); background: color-mix(in srgb, var(--accent) 5%, var(--surface)); }

/* the timeline entry: a line above the card with the dot on the rail, "收到 / 我" and the time of day */
.stamp { position: relative; display: flex; align-items: center; gap: 8px; min-height: 20px; margin-bottom: 6px; font-size: 12px; }
.dot {
  position: absolute; left: -24px; top: 5px; width: 10px; height: 10px; border-radius: 50%;
  background: var(--text-2); box-shadow: 0 0 0 3px var(--bg);
}
.msg.mine > .stamp > .dot { background: var(--accent); }
.unread-btn { height: 20px; padding: 0 8px; font-size: 11px; }

/* the messages cut out of the mail: one step further in per level, each tied to the one above by an elbow of its color */
.thread { list-style: none; margin: 0; padding: 0; }
.child { margin: 12px 0 0 calc(var(--lv) * 28px); }
.child::before {
  content: ''; position: absolute; left: -14px; top: -12px; width: 14px; height: 38px; pointer-events: none;
  border-left: 2px solid var(--lc); border-bottom: 2px solid var(--lc); border-bottom-left-radius: 9px;
}
.child > .box { box-shadow: inset 3px 0 0 var(--lc); padding-bottom: 12px; }
.child.mine > .box { border-color: var(--border); }
.child .avatar { background: color-mix(in srgb, var(--lc) 18%, transparent); color: color-mix(in srgb, var(--lc) 75%, white); }
.kind.lv { background: color-mix(in srgb, var(--lc) 16%, transparent); color: color-mix(in srgb, var(--lc) 75%, white); }

.head { display: flex; align-items: center; gap: 10px; min-width: 0; }
.avatar {
  flex: none; width: 28px; height: 28px; border-radius: 50%; display: grid; place-items: center;
  background: var(--surface-3); color: var(--text-2); font: 600 12px var(--font);
}
.msg.mine > .box .avatar { background: var(--accent-soft); color: var(--accent); }
.who { display: flex; align-items: baseline; gap: 8px; min-width: 0; flex: 1; }
.name { font-size: 13px; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; min-width: 0; }
.addr { font-size: 12px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; min-width: 0; }
.kind { flex: none; font-size: 11px; padding: 0 7px; }
.kind.me { background: var(--accent-soft); color: var(--accent); }
.when { flex: none; font-size: 12px; min-width: 40px; text-align: right; }

/* folded with nothing from the AI: the first lines of the text */
.preview { color: var(--text-2); display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow: hidden; }
.peek { cursor: pointer; }

.subject { margin-top: 8px; font-size: 14px; font-weight: 500; overflow-wrap: anywhere; }
.text { margin-top: 8px; font-size: 13px; line-height: 1.75; white-space: pre-wrap; overflow-wrap: anywhere; }
.text a, .raw a { color: var(--accent); }
.text a:hover, .raw a:hover { text-decoration: underline; }

.foot { display: flex; align-items: center; justify-content: flex-end; gap: 6px; margin: 6px 0 -4px; font-size: 12px; min-height: 28px; }
.foot .muted { margin-right: auto; }
.files { list-style: none; margin: 10px 0 0; padding: 0; display: flex; flex-wrap: wrap; gap: 6px; }
.file {
  display: inline-block; padding: 4px 10px; border: 1px solid var(--border); border-radius: var(--radius-sm);
  background: var(--surface-2); color: var(--text); font: 12.5px var(--font); cursor: pointer; text-align: left;
}
.file:hover:not(:disabled) { border-color: var(--accent); color: var(--accent); }
.file:disabled { cursor: progress; opacity: .7; }
.fname { overflow-wrap: anywhere; }
.link { padding: 0; border: 0; background: none; color: var(--muted); font: 12px var(--font); cursor: pointer; }
.link:hover { color: var(--accent); text-decoration: underline; }
.same { display: block; margin-top: 8px; font-style: italic; }

.raw {
  margin: 4px 0 4px; padding: 10px 12px; border-radius: var(--radius-sm); background: var(--surface-2);
  font-size: 12.5px; line-height: 1.7; white-space: pre-wrap; overflow-wrap: anywhere; max-height: 360px; overflow-y: auto;
}

@media (max-width: 760px) {
  .child { margin-left: calc(var(--lv) * 18px); }
  .child::before { left: -9px; width: 9px; }
}
</style>
