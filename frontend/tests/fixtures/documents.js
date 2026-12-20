import { createApp, h } from 'vue'
import { createPinia } from 'pinia'
import { createRouter, createMemoryHistory, RouterView } from 'vue-router'
import ElementPlus from 'element-plus'
import 'element-plus/dist/index.css'
import '../../src/styles/main.css'
import Attendance from '../../src/views/Attendance.vue'
import Certificate from '../../src/views/Certificate.vue'
import Submission from '../../src/views/Submission.vue'
import Review from '../../src/views/Review.vue'
import { useUserStore } from '../../src/store/user'

const router = createRouter({ history: createMemoryHistory(), routes: [
  { path: '/', component: { render: () => h('div') } },
  { path: '/attendance', component: Attendance },
  { path: '/certificate', component: Certificate },
  { path: '/submission', component: Submission },
  { path: '/review', component: Review }
] })
const pinia = createPinia()
createApp({ render: () => h(RouterView) }).use(pinia).use(router).use(ElementPlus).mount('#app')
window.documentNavigateTest = async (path, role = 'student') => {
  useUserStore(pinia).info = { student_no: '20260001', name: '演示同学', role, is_external: false }
  await router.push(path)
}
window.fixtureReady = true
