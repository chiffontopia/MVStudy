import { getToken } from '../platform'

export type ParamValue = number | string | boolean
export type ParamRule = {
  type: 'integer' | 'number' | 'string' | 'boolean'
  description?: string
  enum?: string[]
  minLength?: number
  maxLength?: number
  minimum?: number
  maximum?: number
  default?: ParamValue
}
type ParamConstraint = { field: string; message: string } & (
  { kind: 'gt' | 'lte'; other: string } | { kind: 'odd' }
)
export type Algorithm = {
  algorithm_id: string
  algorithm_version: string
  name: string
  input_schema: {
    properties: { params: { properties: Record<string, ParamRule> } }
  }
  timeout_s: number
  param_constraints?: ParamConstraint[]
}
export type Catalog = {
  items: Algorithm[]
  unavailable?: Pick<Algorithm, 'algorithm_id' | 'algorithm_version' | 'name'>[]
}
export type Run = {
  run_id: string
  status: 'queued' | 'running' | 'succeeded' | 'failed'
  outputs: { file_id: string; label: string }[]
  elapsed_ms: number | null
  error: { code: string; message: string } | null
}

const BASE = import.meta.env.VITE_API_URL || ''

/**
 * 14 号票起本域已注册进正式应用，身份与其它域一致走 01 号的 Bearer 凭证。
 * 不再发 X-Actor：后端只在本地测试宿主才认那个请求头，正式应用里它等于未登录。
 */
function authHeaders(): Headers {
  const headers = new Headers()
  const token = getToken()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  return headers
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = authHeaders()
  new Headers(init.headers).forEach((value, key) => headers.set(key, value))
  const response = await fetch(`${BASE}${path}`, { ...init, headers })
  const data = await response.json().catch(() => ({}))
  if (!response.ok) throw new Error(data.error?.message || `请求失败（${response.status}）`)
  return data as T
}

/** A1：取指定案例版本绑定的登记算法；参数由该版本的 case_algorithms 决定。 */
export function listAlgorithms(caseId = 'edge-case', version = 1): Promise<Catalog> {
  return request(`/api/algorithms?case_id=${encodeURIComponent(caseId)}&version=${version}`)
}

export function submitRun(body: {
  case_id: string
  version: number
  class_id?: string
  algorithm_id: string
  algorithm_version: string
  input_file_id: string
  params: Record<string, ParamValue>
}): Promise<{ run_id: string; status: string }> {
  return request('/api/runs', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
}

export function getRun(runId: string, signal?: AbortSignal): Promise<Run> {
  return request(`/api/runs/${encodeURIComponent(runId)}`, { signal, cache: 'no-store' })
}

export function outputUrl(runId: string, fileId: string): string {
  return `${BASE}/api/runs/${encodeURIComponent(runId)}/outputs/${encodeURIComponent(fileId)}`
}

async function fetchImage(url: string, signal?: AbortSignal): Promise<Blob> {
  const response = await fetch(url, { headers: authHeaders(), signal, cache: 'no-store' })
  if (!response.ok) throw new Error(`图片下载失败（${response.status}）`)
  return response.blob()
}

export function fetchInput(fileId: string) {
  return fetchImage(`${BASE}/api/files/${encodeURIComponent(fileId)}`)
}

export function fetchOutput(runId: string, fileId: string, signal?: AbortSignal) {
  return fetchImage(outputUrl(runId, fileId), signal)
}

/** 保留原调用名；正式实验和通用上传共用 F1。 */
export function registerLocalImage(file: File): Promise<{ file_id: string }> {
  const form = new FormData()
  form.append('file', file)
  return request('/api/files', { method: 'POST', body: form })
}
