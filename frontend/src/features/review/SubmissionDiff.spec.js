// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { reactive } from 'vue'
import { routeLocationKey } from 'vue-router'
import { currentActor } from '../platform'
import ReviewWorkbench from './ReviewWorkbench.vue'

let page
const selection = { submission_id: 's2', file_id: 'f1' }
const response = (payload, status = 200) => new Response(JSON.stringify(payload), { status })

async function open(reference, report, status) {
  currentActor.value = { role_id: 'teacher', permissions: ['grade.write'] }
  const route = reactive({ query: { ...selection } })
  const fetch = vi.fn()
    .mockResolvedValueOnce(response({
      assignment_id: 'a1', student_id: 'u1', revision: 2, files: [{ file_id: 'f1', name: 'src/main.py', kind: 'code' }],
    }))
    .mockResolvedValueOnce(response({ title: '边缘检测', reference_file_id: reference }))
    .mockResolvedValueOnce(response(report, status))
  vi.stubGlobal('fetch', fetch)
  page = mount(ReviewWorkbench, {
    props: { authenticated: true },
    global: { provide: { [routeLocationKey]: route }, stubs: { RouterLink: true } },
  })
  await flushPromises()
  expect(page.find('textarea').exists()).toBe(false)
  expect(page.text()).toContain('src/main.py')
  await page.get('.compare-reference').trigger('click')
  await flushPromises()
  const [url, init] = fetch.mock.calls[2]
  expect(url).toBe('/api/reviews/diff')
  expect(JSON.parse(init.body)).toEqual(reference ? { ...selection, reference_file_id: reference } : selection)
  return route
}

afterEach(() => {
  page?.unmount()
  currentActor.value = null
  vi.unstubAllGlobals()
})

it('labels changes and clears previous code on version changes', async () => {
  const route = await open('ref', {
    status: 'completed', summary: '共 1 行新增，1 行删除。', added: 1, removed: 1, truncated: true,
    diff: ['--- 参考实现', '+++ src/main.py', '@@ -1 +1 @@', '-x=1', '+x=2'],
  })
  expect(page.text()).toContain('1000')
  expect(page.get('.removed').text()).toBe('-x=1')
  expect(page.get('.added').text()).toBe('+x=2')
  route.query = { ...selection, submission_id: 's3' }
  await flushPromises()
  expect(page.text()).not.toContain('x=2')
})

it('distinguishes missing reference from identical code', async () => {
  await open(null, { status: 'no_reference', diff: [], summary: '未指定参考文件，无法比较。' })
  expect(page.text()).toContain('未指定参考文件')
  expect(page.find('pre').exists()).toBe(false)
})

it('shows identical files without a diff listing', async () => {
  await open('ref', { status: 'completed', diff: [], summary: '共 0 行新增，0 行删除。', added: 0, removed: 0 })
  expect(page.text()).toContain('没有行差异')
})

it('reports revoked access without showing code', async () => {
  await open('ref', { error: { message: '无权查看参考文件' } }, 404)
  expect(page.get('[role="alert"]').text()).toContain('无权查看参考文件')
  expect(page.find('pre').exists()).toBe(false)
})

it('runs static review against the exact file without including reference or text', async () => {
  const route = await open('ref', { status: 'completed', diff: [], summary: '无差异', added: 0, removed: 0 })
  fetch.mockResolvedValueOnce(response({
    ...selection, review_id: 'review-2', findings: [], rule_version: '1.0', summary: '静态检查完成',
  }))
  await page.get('.actions button').trigger('click')
  await flushPromises()
  const [url, init] = fetch.mock.calls[3]
  expect(url).toBe('/api/reviews')
  expect(JSON.parse(init.body)).toEqual(selection)
  route.query = { ...selection, tab: 'ask' }
  await flushPromises()
  route.query = { ...selection, tab: 'review' }
  await flushPromises()
  expect(fetch).toHaveBeenCalledTimes(4)
  expect(page.text()).toContain('review-2')
})

it.each([
  ['student', selection],
  ['teacher', { submission_id: 's2' }],
])('shows a clear message for an inaccessible or incomplete link (%s)', async (role, query) => {
  currentActor.value = { role_id: role, permissions: role === 'teacher' ? ['grade.write'] : [] }
  vi.stubGlobal('fetch', vi.fn())
  page = mount(ReviewWorkbench, {
    props: { authenticated: true },
    global: { provide: { [routeLocationKey]: { query } }, stubs: { RouterLink: true } },
  })
  expect(page.find('textarea').exists()).toBe(false)
  expect(page.get('[role="alert"]').text()).toContain('作业')
  expect(fetch).not.toHaveBeenCalled()
})
