import { createRouter, createWebHistory } from 'vue-router'
import Dashboard from './views/Dashboard.vue'
import Offers from './views/Offers.vue'
import OfferDetail from './views/OfferDetail.vue'

export default createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'dashboard', component: Dashboard },
    { path: '/offers', name: 'offers', component: Offers },
    { path: '/offers/:id', name: 'offer', component: OfferDetail, props: true },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
})
