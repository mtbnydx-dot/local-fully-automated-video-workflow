import { useState } from 'react'

export default function DeleteTaskButton({ onDelete, compact = false }: {
  onDelete: () => Promise<void>; compact?: boolean
}) {
  const [confirming, setConfirming] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function confirm() {
    setBusy(true)
    setError('')
    try {
      await onDelete()
      setConfirming(false)
    } catch (e) { setError((e as Error).message) }
    finally { setBusy(false) }
  }
  if (!confirming) return <button type="button" className={compact ? 'text-button' : 'btn small'}
    onClick={() => setConfirming(true)}>{compact ? '删除' : '删除任务'}</button>
  return <div className="console-actions delete-confirm">
    <span>确认删除工作记录与项目目录？已导出的 deliveries 与原著预读缓存会保留。</span>
    <button type="button" className="btn small" disabled={busy} onClick={confirm}>{busy ? '删除中…' : '确认删除'}</button>
    <button type="button" className="text-button" disabled={busy}
      onClick={() => { setConfirming(false); setError('') }}>取消</button>
    {error && <span className="error" role="alert">{error}</span>}
  </div>
}
