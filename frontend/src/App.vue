<script setup>
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import OfferForm from './components/OfferForm.vue'
import { toasts } from './toast'

const router = useRouter()
const showNew = ref(false)

function onCreated(offer) {
  showNew.value = false
  router.push(`/offers/${offer.id}`)
}
</script>

<template>
  <div class="shell">
    <aside class="side">
      <div class="brand">
        <span class="logo">◆</span>
        <span>Offer Tracker</span>
      </div>
      <nav>
        <RouterLink to="/" class="nav" exact-active-class="on">
          <span class="ico">▦</span><span>概览</span>
        </RouterLink>
        <RouterLink to="/offers" class="nav" active-class="on">
          <span class="ico">☰</span><span>Offer 列表</span>
        </RouterLink>
        <RouterLink to="/settings" class="nav" active-class="on">
          <span class="ico">⚙</span><span>设置</span>
        </RouterLink>
      </nav>
      <button class="btn primary new" @click="showNew = true">＋ 新增 Offer</button>
    </aside>

    <main class="main">
      <RouterView />
    </main>

    <OfferForm v-if="showNew" @close="showNew = false" @saved="onCreated" />

    <div class="toasts">
      <TransitionGroup name="toast">
        <div v-for="t in toasts" :key="t.id" class="toast" :class="t.type">{{ t.message }}</div>
      </TransitionGroup>
    </div>
  </div>
</template>

<style scoped>
.shell { display: flex; min-height: 100vh; }
.side {
  position: sticky; top: 0; height: 100vh;
  width: 220px; flex-shrink: 0;
  display: flex; flex-direction: column; gap: 6px;
  padding: 20px 14px;
  background: var(--surface);
  border-right: 1px solid var(--border);
}
.brand { display: flex; align-items: center; gap: 10px; font-weight: 700; font-size: 15px; padding: 4px 10px 18px; }
.logo { color: var(--accent); font-size: 18px; }
nav { display: flex; flex-direction: column; gap: 2px; }
.nav {
  display: flex; align-items: center; gap: 10px;
  height: 36px; padding: 0 10px; border-radius: var(--radius-sm);
  color: var(--text-2); font-weight: 500;
}
.nav:hover { background: var(--surface-2); color: var(--text); }
.nav.on { background: var(--accent-soft); color: var(--text); }
.nav.on .ico { color: var(--accent); }
.ico { width: 16px; text-align: center; color: var(--muted); }
.new { margin-top: auto; }
.main { flex: 1; min-width: 0; }

.toasts { position: fixed; right: 20px; bottom: 20px; z-index: 100; display: flex; flex-direction: column; gap: 8px; }
.toast {
  min-width: 200px; max-width: 360px; padding: 10px 14px;
  background: var(--surface-3); border: 1px solid var(--border-strong);
  border-left: 3px solid var(--ok); border-radius: var(--radius-sm);
  box-shadow: 0 10px 30px rgba(0, 0, 0, .5); font-size: 13px;
}
.toast.err { border-left-color: var(--danger); }
.toast-enter-from, .toast-leave-to { opacity: 0; transform: translateY(8px); }
.toast-enter-active, .toast-leave-active { transition: all .2s; }

@media (max-width: 760px) {
  .shell { flex-direction: column; }
  .side {
    position: sticky; z-index: 10; height: auto; width: 100%;
    flex-direction: row; align-items: center; padding: 10px 16px;
    border-right: 0; border-bottom: 1px solid var(--border);
  }
  .brand { padding: 0 8px 0 0; }
  .brand span:last-child { display: none; }
  nav { flex-direction: row; }
  .new { margin: 0 0 0 auto; padding: 0 10px; }
}
</style>
