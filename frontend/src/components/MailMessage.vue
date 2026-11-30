<script setup>
import { computed, ref } from 'vue'
import { linkParts, ownSubject } from '../mailThread'

// One card of the mail timeline: a stored mail, or a message that was cut out of the conversation quoted inside one
const props = defineProps({
  node: { type: Object, required: true },
  flash: { type: Boolean, default: false },
})
const emit = defineEmits(['unassign', 'goto', 'read'])

// the text is shown in full; a long one can be folded up to 6 lines
const LONG_CHARS = 420
const LONG_LINES = 8
const open = ref(true)
const showRaw = ref(false)

const long = computed(() => props.node.text.length > LONG_CHARS || props.node.text.split('\n').length > LONG_LINES)
const text = computed(() => linkParts(props.node.text))
const raw = computed(() => (showRaw.value ? linkParts(props.node.raw) : []))
const subject = computed(() => ownSubject(props.node))
const initial = computed(() => [...(props.node.name || '')].find((c) => /[\p{L}\p{N}]/u.test(c)) ?? '?')
// the day is in the heading above, so the card carries only the time of day (a date without a time shows nothing)
const clock = computed(() => {
  const hm = props.node.at?.slice(11, 16)
  return hm && hm !== '00:00' ? hm : ''
})
const fromTime = computed(() => (props.node.source?.at ?? '').replace('T', ' ').slice(0, 16))
</script>

<template>
  <li :id="`mail-${node.key}`" class="msg" :class="{ mine: node.mine, cut: node.derived, unread: node.unread, flash }">
    <span class="dot" />
    <article class="card box" @click="node.unread && emit('read')">
      <header class="head">
        <span class="avatar">{{ initial }}</span>
        <div class="who">
          <span class="name">{{ node.name || $t('mail.card.unknownSender') }}</span>
          <span v-if="node.addr && node.addr !== node.name" class="addr muted">{{ node.addr }}</span>
        </div>
        <button v-if="node.unread" type="button" class="unread-tag" :title="$t('mail.card.markRead')" @click.stop="emit('read')">
          {{ $t('mail.card.unread') }}
        </button>
        <span class="tag kind" :title="node.derived ? $t('mail.card.quotedTip') : ''">
          {{ node.mine ? $t('mail.card.mine') : node.derived ? $t('mail.card.quoted') : $t('mail.card.received') }}
        </span>
        <span class="when num muted">{{ clock || (node.derived ? $t('mail.card.noTime') : '') }}</span>
      </header>

      <div v-if="subject" class="subject">{{ subject }}</div>
      <div v-if="node.text" class="text" :class="{ clamp: long && !open }">
        <template v-for="(p, i) in text" :key="i"><a v-if="i % 2" :href="p" target="_blank" rel="noopener noreferrer">{{ p }}</a><template v-else>{{ p }}</template></template>
      </div>
      <div v-else-if="!node.derived" class="text muted">{{ $t('mail.row.noBody') }}</div>
      <button v-if="long" type="button" class="btn ghost sm more" @click="open = !open">
        {{ open ? $t('mail.card.collapse') : $t('mail.card.expand') }}
      </button>

      <footer class="foot">
        <button v-if="node.derived" type="button" class="link" @click="emit('goto', node.mailId)">
          {{ $t('mail.card.from', { time: fromTime }) }}
        </button>
        <template v-else>
          <span v-if="node.threadCount" class="muted">{{ $t('mail.card.threads', { n: node.threadCount }) }}</span>
          <button v-if="node.threadCount" type="button" class="btn ghost sm" @click="showRaw = !showRaw">
            {{ showRaw ? $t('mail.card.hideRaw') : $t('mail.card.showRaw') }}
          </button>
          <button type="button" class="btn ghost sm" @click="emit('unassign')">{{ $t('mail.row.unassign') }}</button>
        </template>
      </footer>

      <div v-if="showRaw" class="raw">
        <template v-for="(p, i) in raw" :key="i"><a v-if="i % 2" :href="p" target="_blank" rel="noopener noreferrer">{{ p }}</a><template v-else>{{ p }}</template></template>
      </div>
    </article>
  </li>
</template>

<style scoped>
.msg { position: relative; margin-bottom: 10px; }
.box { padding: 12px 14px 8px; transition: border-color .3s, box-shadow .3s; }
.msg.flash .box { border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-soft); }
/* unread: an accent edge on the card, a filled accent dot on the rail and an "unread" pill; a click on the card clears it */
.msg.unread .box { box-shadow: inset 3px 0 0 var(--accent); }
.msg.unread .dot { background: var(--accent); box-shadow: 0 0 0 3px var(--bg), 0 0 0 5px var(--accent-soft); }
.unread-tag {
  flex: none; height: 18px; padding: 0 8px; border: 0; border-radius: 999px; background: var(--accent); color: #fff;
  font: 600 11px var(--font); cursor: pointer;
}
.unread-tag:hover { background: #4a7cf0; }
.msg.mine .box { border-color: color-mix(in srgb, var(--accent) 40%, var(--border)); background: color-mix(in srgb, var(--accent) 5%, var(--surface)); }

/* the dot on the timeline rail; a hollow one marks a message that was cut out of a quote */
.dot {
  position: absolute; left: -24px; top: 17px; width: 10px; height: 10px; border-radius: 50%;
  background: var(--text-2); box-shadow: 0 0 0 3px var(--bg);
}
.msg.mine .dot { background: var(--accent); }
.msg.cut .dot { background: var(--bg); box-shadow: 0 0 0 3px var(--bg), inset 0 0 0 2px var(--muted); }
.msg.cut.mine .dot { box-shadow: 0 0 0 3px var(--bg), inset 0 0 0 2px var(--accent); }

.head { display: flex; align-items: center; gap: 10px; min-width: 0; }
.avatar {
  flex: none; width: 28px; height: 28px; border-radius: 50%; display: grid; place-items: center;
  background: var(--surface-3); color: var(--text-2); font: 600 12px var(--font);
}
.msg.mine .avatar { background: var(--accent-soft); color: var(--accent); }
.who { display: flex; align-items: baseline; gap: 8px; min-width: 0; flex: 1; }
.name { font-size: 13px; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; min-width: 0; }
.addr { font-size: 12px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; min-width: 0; }
.kind { flex: none; font-size: 11px; padding: 0 7px; }
.msg.mine .kind { background: var(--accent-soft); color: var(--accent); }
.msg.cut:not(.mine) .kind { background: transparent; box-shadow: inset 0 0 0 1px var(--border-strong); }
.when { flex: none; font-size: 12px; min-width: 40px; text-align: right; }

.subject { margin-top: 8px; font-size: 14px; font-weight: 500; overflow-wrap: anywhere; }
.text { margin-top: 8px; font-size: 13px; line-height: 1.75; white-space: pre-wrap; overflow-wrap: anywhere; }
.text.clamp { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 6; line-clamp: 6; overflow: hidden; }
.text a, .raw a { color: var(--accent); }
.text a:hover, .raw a:hover { text-decoration: underline; }
.more { margin: 2px 0 0 -8px; }

.foot { display: flex; align-items: center; justify-content: flex-end; gap: 6px; margin-top: 6px; font-size: 12px; min-height: 28px; }
.foot .muted { margin-right: auto; }
.link { margin-right: auto; padding: 0; border: 0; background: none; color: var(--muted); font: 12px var(--font); cursor: pointer; }
.link:hover { color: var(--accent); text-decoration: underline; }

.raw {
  margin: 4px 0 4px; padding: 10px 12px; border-radius: var(--radius-sm); background: var(--surface-2);
  font-size: 12.5px; line-height: 1.7; white-space: pre-wrap; overflow-wrap: anywhere; max-height: 360px; overflow-y: auto;
}
</style>
