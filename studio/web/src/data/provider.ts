import type { BatchInput, RerunInput, Settings, StudioData } from '../types'
export { mockProvider as provider } from './mockProvider'

export interface DataProvider {
  load(): Promise<StudioData>
  startTask(input: BatchInput): Promise<string>
  saveTemplate(path: string, content: string): Promise<void>
  saveSettings(settings: Settings): Promise<void>
  rerun(taskId: string, recordId: string, input: RerunInput): Promise<string>
  adoptVersion(taskId: string, recordId: string): Promise<void>
}
