import { createRouter, createWebHistory } from 'vue-router'

const router = createRouter({
  history: createWebHistory(),
  scrollBehavior: (to, from, savedPosition) => savedPosition ?? (to.path === from.path ? false : { top: 0 }),
  routes: [
    { path: '/', redirect: { name: 'beijing' } },
    {
      path: '/market',
      name: 'dashboard',
      component: () => import('@/views/DashboardView.vue'),
      meta: { title: '金县市场对照', eyebrow: 'MARKET INTELLIGENCE', index: '01' },
    },
    {
      path: '/beijing',
      name: 'beijing',
      component: () => import('@/views/BeijingView.vue'),
      meta: { title: '北京历史估值', eyebrow: 'BEIJING HOUSING', index: '08' },
    },
    {
      path: '/valuation',
      name: 'valuation',
      component: () => import('@/views/ValuationView.vue'),
      meta: { title: '智能估值', eyebrow: 'VALUATION STUDIO', index: '02' },
    },
    {
      path: '/investment',
      name: 'investment',
      component: () => import('@/views/InvestmentView.vue'),
      meta: { title: '投资决策', eyebrow: 'INVESTMENT UNDERWRITING', index: '03' },
    },
    {
      path: '/agent',
      name: 'agent',
      component: () => import('@/views/AgentView.vue'),
      meta: { title: 'AI 顾问', eyebrow: 'AGENT WORKSPACE', index: '04' },
    },
    {
      path: '/knowledge',
      name: 'knowledge',
      component: () => import('@/views/KnowledgeView.vue'),
      meta: { title: '知识库', eyebrow: 'RAG KNOWLEDGE BASE', index: '05' },
    },
    {
      path: '/vision',
      name: 'vision',
      component: () => import('@/views/VisionView.vue'),
      meta: { title: '图像分析', eyebrow: 'MULTIMODAL VISION', index: '06' },
    },
    {
      path: '/research',
      name: 'research',
      component: () => import('@/views/ResearchView.vue'),
      meta: { title: '研究实验室', eyebrow: 'MODEL RESEARCH', index: '07' },
    },
    { path: '/:pathMatch(.*)*', redirect: { name: 'beijing' } },
  ],
})

router.afterEach((to) => {
  document.title = `${String(to.meta.title ?? 'HouseMind AI')} · HouseMind AI`
})

export default router
