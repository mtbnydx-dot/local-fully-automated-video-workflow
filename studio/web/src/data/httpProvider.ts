import type { BatchInput, DramaTask, PromptTemplateFile, Settings, TaskDetail, Trace } from '../types'
import type { DataProvider } from './provider'

async function request<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  const response = await fetch('/api/' + path, {
    method,
    ...(body === undefined ? {} : { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
  })
  if (!response.ok) {
    const error = await response.json().catch(() => ({}))
    throw new Error(typeof error.detail === 'string' ? error.detail : error.detail?.[0]?.msg ?? response.statusText)
  }
  return response.json()
}

const taskPath = (id: string) => 'tasks/' + encodeURIComponent(id)
export const httpProvider: DataProvider = {
  subscribe(id, ready, changed) {
    const stream = new EventSource('/api/' + taskPath(id) + '/events')
    stream.addEventListener('ready', ready)
    stream.onmessage = changed
    stream.onerror = changed
    return () => stream.close()
  },
  listTasks: () => request<DramaTask[]>('tasks'),
  async load() {
    const [tasks, templates, settings] = await Promise.all([
      this.listTasks(), request<PromptTemplateFile[]>('prompts'), request<Settings>('settings'),
    ])
    return { tasks, templates, settings }
  },
  detail: (id, episode) => request<TaskDetail>(taskPath(id) + (episode ? '?episode=' + encodeURIComponent(episode) : '')),
  call: (id, rec) => request<Trace[]>(taskPath(id) + '/calls/' + encodeURIComponent(rec)),
  startTask: async (input: BatchInput) => (await request<{ id: string }>('tasks/start', 'POST', input)).id,
  saveTemplate: (path, content) => request('prompts/' + path, 'PUT', { content }),
  saveSettings: (value) => request('settings', 'PUT', value),
  rerun: async (id, recordId, edit) => (await request<{ id: string }>(
    taskPath(id) + '/rerun/' + (edit.kind === 'deepseek_llm' ? 'script' : 'image'), 'POST', { ...edit, recordId },
  )).id,
  adoptVersion: (id, recordId) => request(taskPath(id) + '/adopt', 'POST', { recordId }),
}
