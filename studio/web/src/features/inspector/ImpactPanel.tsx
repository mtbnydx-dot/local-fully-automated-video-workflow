import { useState } from 'react'
import { request, taskPath } from '../../data/httpProvider'
import { relatedNodes } from '../../data/selectors'
import type { OpenRecord, TaskDetail } from '../../types'

export default function ImpactPanel({ detail, node, open, changed }: { detail: TaskDetail; node: string; open: OpenRecord; changed: () => void }) {
  const [expanded, setExpanded] = useState(false)
  const [selected, setSelected] = useState<string[]>([])
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  const ids = relatedNodes(detail, node, 'down')
  const rows = expanded ? detail.records.filter(r => ids.has(r.nodeId) && detail.activeVersions[r.nodeId] === r.id) : []
  const editable = rows.filter(r => r.kind !== 'local' || (r.step ?? 0) >= 8).map(r => r.nodeId)
  async function rerun() {
    setBusy(true)
    try {
      const data = await request<{ ids: string[]; errors: Record<string, string> }>(taskPath(detail.task.id) + '/rerun-downstream', 'POST', { nodes: selected })
      setMessage('已提交 ' + data.ids.length + ' 个候选版本。' + Object.entries(data.errors).map(([id, error]) => id + ' · ' + error).join('\n'))
      setSelected([])
      changed()
    } catch (e) { setMessage((e as Error).message) }
    finally { setBusy(false) }
  }
  return <details className="request-fold" onToggle={e => setExpanded(e.currentTarget.open)}>
    <summary>受影响的下游节点 · {ids.size}</summary>
    {expanded && <><div className="impact-actions"><button className="text-button" onClick={() => setSelected(selected.length === editable.length ? [] : editable)}>选择 / 清除全部可重跑节点</button>
      <button className="btn small" disabled={!selected.length || busy} onClick={rerun}>重跑选中节点 · {selected.length}</button></div>
      {rows.map(r => <div key={r.id} className="impact-row"><input aria-label={'选择 ' + r.nodeId} type="checkbox" disabled={!editable.includes(r.nodeId)} checked={selected.includes(r.nodeId)}
        onChange={e => setSelected(e.target.checked ? [...selected, r.nodeId] : selected.filter(n => n !== r.nodeId))} />
        <button className="text-button" title={r.relPath} onClick={() => open(r.id)}>{r.nodeId} ↗</button></div>)}
      {!rows.length && <p className="muted">此节点没有下游产物。</p>}{message && <p className="notice">{message}</p>}</>}
  </details>
}
