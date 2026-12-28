// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'
import { currentActor } from '../platform'
import ReviewWorkbench from './ReviewWorkbench.vue'

let page
const assignment = { assignment_id: 'a1', class_id: 'c1', title: '边缘检测' }
const rows = [
  { student_id: 's1', submission_id: 'v2', revision: 2, status: 'pending' },
  { student_id: 's2', submission_id: null, revision: null, status: 'missing' },
]
const code = { kind: 'code', encoding: 'utf-8', name: 'src/main.py', file_id: 'f1', byte_size: 10 }
const versions = [
  { submission_id: 'v2', revision: 2, files: [{ ...code, file_id: 'img', kind: 'image' }] },
  { submission_id: 'v1', revision: 1, files: [code, { ...code, file_id: 'bad', encoding: null }] },
]
const json = data => new Response(JSON.stringify(data))
const list = items => json({ items })
const select = async (name, value) => {
  await page.get('#' + name).setValue(value)
  await flushPromises()
}

async function mountPage(teacher = true) {
  currentActor.value = { role_id: teacher ? 'teacher' : 'student', permissions: teacher ? ['grade.write'] : [] }
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ name: 'reviews', path: '/reviews', component: ReviewWorkbench }, { path: '/', component: {} }],
  })
  await router.push('/reviews')
  vi.stubGlobal('fetch', vi.fn())
  page = mount(ReviewWorkbench, { props: { authenticated: true }, global: { plugins: [router] } })
  return router
}

afterEach(() => {
  page?.unmount()
  currentActor.value = null
  vi.unstubAllGlobals()
})

it('opens a selected older source file using the gradebook and the student’s own versions', async () => {
  const router = await mountPage()
  expect(fetch).not.toHaveBeenCalled()
  fetch.mockResolvedValueOnce(list([assignment])).mockResolvedValueOnce(list(rows))
    .mockResolvedValueOnce(list(versions))
    .mockResolvedValueOnce(json({ ...versions[1], assignment_id: 'a1', student_id: 's1' }))
    .mockResolvedValueOnce(json(assignment))
  await page.get('.choose-submission').trigger('click')
  await flushPromises()
  await select('review-assignment', 'a1')
  expect(page.get('#review-student option[value="s2"]').attributes('disabled')).toBeDefined()
  await select('review-student', 's1')
  expect(fetch.mock.calls.map(([url]) => url)).toEqual([
    '/api/assignments?scope=teaching', '/api/assignments/a1/gradebook', '/api/assignments/a1/submissions?student_id=s1',
  ])
  expect(page.get('#review-version').element.value).toBe('v2')
  expect(page.text()).toContain('没有可评审的源码')
  await select('review-version', 'v1')
  expect(page.find('#review-file option[value="bad"]').exists()).toBe(false)
  await select('review-file', 'f1')
  await page.get('.open-submission').trigger('click')
  await flushPromises()
  expect(router.currentRoute.value.query).toEqual({ submission_id: 'v1', file_id: 'f1' })
  expect(page.get('.comparison').text()).toContain('学生 s1')
  expect(page.get('.comparison').text()).toContain('第 1 版')
  expect(page.get('.comparison').text()).toContain('src/main.py')
  expect(page.find('textarea').exists()).toBe(false)
})

it('ignores a late gradebook response after switching assignments', async () => {
  await mountPage()
  let finish
  fetch.mockResolvedValueOnce(list([assignment, { ...assignment, assignment_id: 'a2' }]))
    .mockReturnValueOnce(new Promise(resolve => { finish = resolve }))
    .mockResolvedValueOnce(list([]))
  await page.get('.choose-submission').trigger('click')
  await flushPromises()
  await select('review-assignment', 'a1')
  await select('review-assignment', 'a2')
  finish(list(rows))
  await flushPromises()
  expect(page.find('#review-student option[value="s1"]').exists()).toBe(false)
  expect(page.text()).toContain('暂无提交')
})

it('shows a retry after a failed lookup', async () => {
  await mountPage()
  fetch.mockResolvedValueOnce(new Response('{}', { status: 503 })).mockResolvedValueOnce(list([]))
  await page.get('.choose-submission').trigger('click')
  await flushPromises()
  await page.get('.picker-retry').trigger('click')
  await flushPromises()
  expect(page.text()).toContain('暂无可选作业')
})

it('does not expose the roster to students', async () => {
  await mountPage(false)
  expect(page.find('.choose-submission').exists()).toBe(false)
  expect(fetch).not.toHaveBeenCalled()
})
