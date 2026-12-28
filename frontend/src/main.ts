import { createApp } from 'vue'
import App from './App.vue'
import { ReviewWorkbench } from './features/review'

if (import.meta.env.MODE === 'review-demo') {
  document.title = '代码评审工作台'
  createApp(ReviewWorkbench).mount('#app')
} else {
  void import('./router').then(({ default: router }) => {
    createApp(App).use(router).mount('#app')
  })
}
