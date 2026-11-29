import { useState, type FormEvent } from 'react'
import { Play } from 'lucide-react'
import { stepNames } from '../../components/Steps'
import { request, taskPath } from '../../data/httpProvider'
import { Field } from '../settings/ModelFields'

const presets = [
  { label: '仅补剧本 Step 3–7', steps: [3, 4, 5, 6, 7] },
  { label: '仅补共享参考图 Step 8–9', steps: [8, 9] },
  { label: '补图到首帧 Step 8–11', steps: [8, 9, 10, 11] },
]

export default function RunSteps({ id, running, refresh, beforeRun }: {
  id: string; running: boolean; refresh: () => Promise<void>; beforeRun?: () => Promise<void>
}) {
  const [steps, setSteps] = useState<number[]>([])
  const [episodes, setEpisodes] = useState('')
  const [overwrite, setOverwrite] = useState(false)
  const [exportDelivery, setExportDelivery] = useState(false)
  const [deliveryName, setDeliveryName] = useState('')
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  function select(next: number[]) {
    if (next.includes(11) !== steps.includes(11)) setExportDelivery(next.includes(11))
    setSteps(next)
  }
  async function run(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    setMessage('')
    try {
      await beforeRun?.()
      await request(taskPath(id) + '/run-steps', 'POST', {
        steps, episodes: episodes.trim(), overwrite, exportDelivery, deliveryName: deliveryName.trim(),
      })
      setMessage('已启动，可在运行日志查看进度。')
      await refresh()
    } catch (e) { setMessage((e as Error).message) }
    finally { setBusy(false) }
  }
  return <form className="form-section" onSubmit={run}>
    <h3>自定义执行</h3>
    <fieldset className="console-options" disabled={running || busy}>
      <div className="console-actions">{presets.map(p => <button type="button" key={p.label} className="btn small"
        onClick={() => select(p.steps)}>{p.label}</button>)}</div>
      <div className="custom-step-list">{stepNames.map((name, i) => <label key={name} className="checkbox-line">
        <input type="checkbox" checked={steps.includes(i + 1)} onChange={e => select(e.target.checked
          ? [...steps, i + 1].sort((a, b) => a - b) : steps.filter(n => n !== i + 1))} />{i + 1} · {name}
      </label>)}</div>
      <Field label="目标集数范围"><input placeholder="全部集数，或 ep05,ep08-ep12" value={episodes} onChange={e => setEpisodes(e.target.value)} /></Field>
      <label className="checkbox-line"><input type="checkbox" checked={overwrite}
        onChange={e => setOverwrite(e.target.checked)} />覆盖已有产物（清除所选步骤缓存后重跑）</label>
      <label className="checkbox-line"><input type="checkbox" checked={exportDelivery}
        onChange={e => setExportDelivery(e.target.checked)} />执行完成后导出独立剧本包到 deliveries/</label>
      {exportDelivery && <Field label="交付目录名"><input placeholder="默认使用任务名和集数范围" value={deliveryName}
        onChange={e => setDeliveryName(e.target.value)} /></Field>}
      <button className="btn primary" disabled={!steps.length}><Play />按所选范围执行</button>
    </fieldset>
    {message && <p className="notice" role="status">{message}</p>}
  </form>
}
