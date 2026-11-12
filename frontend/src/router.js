import { createRouter, createWebHistory } from 'vue-router'
import Dashboard from './views/Dashboard.vue'
import Offers from './views/Offers.vue'
import OfferDetail from './views/OfferDetail.vue'
import EntrySheets from './views/EntrySheets.vue'
import EntrySheet from './views/EntrySheet.vue'
import Settings from './views/Settings.vue'

export default createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'dashboard', component: Dashboard },
    { path: '/offers', name: 'offers', component: Offers },
    { path: '/offers/:id/:tab(research|notes|messages)?', name: 'offer', component: OfferDetail, props: true },
    { path: '/entry-sheets', name: 'entry-sheets', component: EntrySheets },
    { path: '/entry-sheets/:id', name: 'entry-sheet', component: EntrySheet, props: true },
    { path: '/settings', name: 'settings', component: Settings },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
})
