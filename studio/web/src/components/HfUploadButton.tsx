import { useEffect, useState, type FormEvent } from 'react'
import { Upload } from 'lucide-react'
import { request, taskPath } from '../data/httpProvider'
import { Field } from '../features/settings/ModelFields'
import type { DramaTask, HfUpload } from '../types'
import { Dialog } from './Dialog'

const labels = { running: '上传中…', complete: '已上传', failed: '上传失败' }

export function HfUploadStatus({ upload }: { upload: HfUpload }) {
  return <div className="console-actions" role="status">
    <strong className={'status ' + upload.status}>{labels[upload.status]}</strong>
    <small>{upload.repo} · {upload.taskId} · {new Date(upload.updatedAt).toLocaleString('zh-CN')}</small>
    {upload.url && <a className="text-button" href={upload.url} target="_blank" rel="noreferrer">打开 HF 目录 ↗</a>}
    {upload.error && <span className="error">{upload.error}</span>}
  </div>
}

type UploadTarget = { task: DramaTask; episode?: string; delivery?: string }

function UploadDialog({ task, episode, delivery, close }: UploadTarget & { close: () => void }) {
  const fullRange = task.packageRange ?? task.packageEpisodes?.join(',') ?? ''
  const [episodes, setEpisodes] = useState(delivery ? task.job?.deliveryEpisodes?.join(',') ?? '' : episode || task.batch?.episodes || fullRange)
  const name = task.relPath?.startsWith('deliveries/') ? task.relPath.split('/').at(-1)! : task.id
  const range = episodes.trim() === fullRange ? '' : episodes.trim()
  const defaultId = range ? name + '_' + range : name
  const [customId, setCustomId] = useState(delivery?.split('/').at(-1))
  const [repo, setRepo] = useState('OneJz/SD111')
  const [overwrite, setOverwrite] = useState(false)
  const [latest, setLatest] = useState<HfUpload>()
  const [busy, setBusy] = useState(false)
  const [revision, refresh] = useState(0)
  const [error, setError] = useState('')
  const base = taskPath(task.id)

  useEffect(() => {
    let active = true
    let timer: ReturnType<typeof setTimeout>
    async function load() {
      try {
        const [row] = await request<HfUpload[]>(base + '/hf-uploads')
        if (!active) return
        setLatest(row)
        if (row?.status === 'running') timer = setTimeout(load, 2200)
      } catch (e) { if (active) setError((e as Error).message) }
    }
    void load()
    return () => { active = false; clearTimeout(timer) }
  }, [base, revision])

  async function submit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      const upload = await request<HfUpload>(base + '/hf-upload', 'POST', {
        episodes: range || undefined, taskId: (customId ?? defaultId).trim(), repo: repo.trim(), overwrite,
      })
      setLatest(upload)
      refresh(value => value + 1)
    } catch (e) { setError((e as Error).message) }
    finally { setBusy(false) }
  }
  return <Dialog title="上传到 HF" onClose={close}>
    <form onSubmit={submit}><div className="dialog-scroll">
      <div className="form-grid">
        <Field label="集数范围"><input value={episodes} placeholder="全部已导出集数" onChange={e => setEpisodes(e.target.value)} /></Field>
        <Field label="目标 Dataset 仓库"><input required value={repo} onChange={e => setRepo(e.target.value)} /></Field>
        <Field label="任务名 taskId" wide><input required value={customId ?? defaultId} onChange={e => setCustomId(e.target.value)} /></Field>
      </div>
      <label className="checkbox-line"><input type="checkbox" checked={overwrite} onChange={e => setOverwrite(e.target.checked)} />覆盖 HF 上的同名剧本包</label>
      {latest && <><h3>最近一次上传</h3><HfUploadStatus upload={latest} /></>}
      {error && <p className="error" role="alert">{error}</p>}
    </div><footer className="dialog-footer">
      <button type="button" className="btn" onClick={close}>关闭</button>
      <button className="btn primary" disabled={busy || latest?.status === 'running'}><Upload />{latest?.status === 'running' ? '上传中…' : '开始上传'}</button>
    </footer></form>
  </Dialog>
}

export default function HfUploadButton({ task, episode, delivery }: UploadTarget) {
  const [open, setOpen] = useState(false)
  return <><button type="button" className="btn small" onClick={() => setOpen(true)}><Upload />上传到 HF</button>
    {open && <UploadDialog task={task} episode={episode} delivery={delivery} close={() => setOpen(false)} />}</>
}
