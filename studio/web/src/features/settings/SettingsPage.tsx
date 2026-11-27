import { useState } from 'react'
import { BrainCircuit, Terminal, Image as Picture, Save } from 'lucide-react'
import type { Settings } from '../../types'
import ModelFields from './ModelFields'

const groups = [
  { id: 'script', title: 'DeepSeek v4.1', role: '剧本主模型', icon: BrainCircuit },
  { id: 'codex', title: 'Codex CLI', role: '图片主引擎', icon: Terminal },
  { id: 'gpt', title: 'GPT Image API', role: '图片备用引擎', icon: Picture },
] as const

export default function SettingsPage({
  value,
  onSave,
}: {
  value: Settings
  onSave: (value: Settings) => Promise<void>
}) {
  const [draft, setDraft] = useState(value)
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault()
        void onSave(draft)
      }}
      className="page"
    >
      <header className="page-heading">
        <div>
          <h1>模型与默认参数</h1>
          <p>新建批量任务使用这里保存的参数。</p>
        </div>
        <button className="btn primary">
          <Save />
          保存默认参数
        </button>
      </header>
      <div className="settings-grid">
        {groups.map(({ id, title, role, icon: Icon }) => (
          <section className="panel settings-panel" key={id}>
            <header className="section-title">
              <div className="section-symbol">
                <Icon />
              </div>
              <div>
                <h2>{title}</h2>
                <small>{role}</small>
              </div>
            </header>
            <ModelFields group={id} settings={draft} update={setDraft} />
          </section>
        ))}
      </div>
    </form>
  )
}
