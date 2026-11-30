import type { BatchInput, DramaTask, RerunInput, Settings, StudioData, TaskDetail, Trace } from '../types'
export { httpProvider as provider } from './httpProvider'

export interface DataProvider {
  subscribe(taskId: string, ready: () => void, changed: () => void): () => void
  listTasks(): Promise<DramaTask[]>
  load(): Promise<StudioData>
  detail(taskId: string, episode?: string): Promise<TaskDetail>
  call(taskId: string, recordId: string): Promise<Trace[]>
  startTask(input: BatchInput): Promise<string>
  saveTemplate(path: string, content: string): Promise<void>
  saveSettings(settings: Settings): Promise<void>
  rerun(taskId: string, recordId: string, input: RerunInput): Promise<string>
  adoptVersion(taskId: string, recordId: string): Promise<{ exported?: boolean; waiting?: string[] }>
}
