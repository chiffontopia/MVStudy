// @vitest-environment jsdom
import { mount } from '@vue/test-utils'
import { expect, it } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'
import LoginPage from './LoginPage.vue'

it('登录校验为中文，查看密码不会清空内容或提交', async () => {
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/login', component: LoginPage }] })
  await router.push('/login')
  const page = mount(LoginPage, { global: { plugins: [router] } })
  await page.get('form').trigger('submit')
  expect(page.get('[role=alert]').text()).toContain('登录名')
  await page.get('[name=login]').setValue('s01')
  await page.get('form').trigger('submit')
  expect(page.get('[role=alert]').text()).toContain('密码')
  const input = page.get('[name=password]')
  await input.setValue('sample')
  await page.get('button[aria-label="显示密码"]').trigger('click')
  expect(input.attributes('type')).toBe('text')
  await page.get('button[aria-label="隐藏密码"]').trigger('click')
  expect(input.attributes('type')).toBe('password')
  expect(input.element.value).toBe('sample')
  page.unmount()
})
