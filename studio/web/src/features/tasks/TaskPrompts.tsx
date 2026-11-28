import { useState } from 'react'
import type { PromptTemplateFile } from '../../types'
import { Field } from '../settings/ModelFields'

export default function TaskPrompts({ files, overrides, change }: {
  files: PromptTemplateFile[]; overrides: Record<string, string>; change: (value: Record<string, string>) => void
}) {
  const [path, setPath] = useState(files.find(f => f.path.includes('long_season_plan'))?.path ?? files[0]?.path)
  const file = files.find(f => f.path === path)
  if (!file) return null
  function reset() {
    const next = { ...overrides }
    delete next[path]
    change(next)
  }
  return <div className="task-prompts"><Field label="本任务模板">
    <select value={path} onChange={e => setPath(e.target.value)}>{files.map(f =>
      <option key={f.path}>{f.path}</option>)}</select></Field>
    <textarea aria-label="本任务 Prompt" spellCheck={false} value={overrides[path] ?? file.content}
      onChange={e => e.target.value === file.content ? reset() : change({ ...overrides, [path]: e.target.value })} />
    {path in overrides && <button type="button" className="text-button" onClick={reset}>恢复使用仓库模板</button>}
  </div>
}
