import { useEffect, useState } from 'react'
import { ArrowUpRight, Pause, Play, Save, Terminal } from 'lucide-react'
import type { DramaTask, StudioData, TaskOptions, Settings, PromptTemplateFile } from '../../types'
import { provider } from '../../data/provider'
import { request, taskPath } from '../../data/httpProvider'
import { stepNames } from '../../components/Steps'
import PathCopy from '../../components/PathCopy'
import HfUploadButton from '../../components/HfUploadButton'
import BatchForm from './BatchForm'
import DeleteTaskButton from './DeleteTaskButton'
import RunSteps from './RunSteps'
import ModelFields from '../settings/ModelFields'
import StepCards from './StepCards'
import { TaskStatus } from './TaskLobby'

function Logs({ id, running }: { id: string; running: boolean }) {
  const [lines, setLines] = useState('')
  const [error, setError] = useState('')
  useEffect(() => {
    let after: Record<string, number> = {}
    let active = true
    let timer: ReturnType<typeof setTimeout>
    async function read() {
      try {
        const data = await request<{ entries: { relPath: string; text: string }[]; after: Record<string, number> }>(
          taskPath(id) + '/logs?' + new URLSearchParams({ after: JSON.stringify(after) }))
        if (!active) return
        after = data.after
        setLines(previous => (previous + data.entries.map(e => '\n' + e.relPath + '\n' + e.text).join('')).slice(-100000))
      } catch (e) { if (active) setError((e as Error).message) }
      if (active && running) timer = setTimeout(read, 1800)
    }
    setLines('')
    void read()
    return () => { active = false; clearTimeout(timer) }
  }, [id, running])
  return <pre className="console-log">{error || lines.trim() || '等待阶段日志…'}</pre>
}

type Navigate = (id: string, step?: number) => void

function Console({ task, files, defaults, open, refresh, onDelete }: { task: DramaTask; defaults: Settings; files: PromptTemplateFile[]; open: Navigate; refresh: () => Promise<void>; onDelete: () => Promise<void> }) {
  const [options, setOptions] = useState<TaskOptions>()
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const job = task.job ?? {}
  const running = task.status === 'running'
  const current = task.external?.step ?? job.currentStep ?? job.completedStep ?? 0
  const elapsed = Math.floor((job.elapsedSeconds ?? task.external?.elapsedSeconds ?? 0) + (running && job.segmentStarted ? Date.now() / 1000 - job.segmentStarted : 0))
  const base = taskPath(task.id)
  useEffect(() => {
    if (task.batch) request<TaskOptions>(base + '/options').then(setOptions).catch(e => setMessage(e.message))
  }, [base, !!task.batch])
  async function saveOptions(backfill = true) {
    if (!options) return task.status
    const saved = await request<{ status: DramaTask['status'] }>(base + '/options' + (backfill ? '' : '?backfill=false'), 'PUT', options)
    return saved.status
  }
  async function action(path: string, mode?: string) {
    setBusy(true)
    setMessage('')
    try {
      const status = path === 'stop' ? task.status : await saveOptions()
      if (path === 'resume') {
        if (status !== 'running' && status !== 'complete') await request(base + '/resume', 'POST', { mode })
      } else if (path !== 'options') await request(base + '/' + path, 'POST')
      await refresh()
      if (path === 'options') setMessage('已保存本任务设置。')
    } catch (e) { setMessage((e as Error).message) }
    finally { setBusy(false) }
  }
  return <article className="panel task-console">
    <header><div><div className="heading-line"><h2>{task.title}</h2><TaskStatus status={task.status} /></div>
      <PathCopy path={task.sourceFile || task.relPath} show /></div>
      <button className="btn small" onClick={() => open(task.id)}>进入工作台 <ArrowUpRight size={14} /></button></header>
    <p className="console-coverage">整季规划 {task.plannedEpisodes ?? 0} 集 · 剧本已导出 {task.packageRange || '0 集'} · 首帧已齐 {task.frameRange || '0 集'}</p>
    <p className="console-metrics">{task.status === 'paused' ? (job.interrupted ? '已暂停于 ' : '已停靠在 ') : ''}Step {current} · {stepNames[current - 1] ?? '准备中'}　/　{Math.floor(elapsed / 60)} 分 {elapsed % 60} 秒
      {task.status === 'paused' && '　请检查产物后继续'}</p>
    <div className="console-actions">
      {job.delivery && <><PathCopy path={job.delivery} show />
        <a className="btn small" href={'/api/' + base + '/delivery-download'} download>下载交付包</a></>}
      <HfUploadButton task={task} delivery={job.delivery} />
      {running && <button className="btn small" disabled={busy} onClick={() => action('stop')}><Pause /> 暂停任务</button>}
      {options && !running && <>
        <button className="btn small" disabled={busy} onClick={() => action('options')}><Save /> 保存本任务设置</button>
        {task.status !== 'complete' && <>
          <button className="btn small primary" disabled={busy} onClick={() => action('resume','next')}><Play /> 继续下一步</button>
          <button className="btn small" disabled={busy} onClick={() => action('resume','pause')}>继续至下一个暂停点</button>
          <button className="btn small" disabled={busy} onClick={() => action('resume','all')}>跑完剩余全部</button></>}
      </>}
      <DeleteTaskButton onDelete={onDelete} />
    </div>
    {(message || task.error) && <p className="notice" role="status">{message || task.error}</p>}
    {task.batch && <RunSteps id={task.id} running={running} refresh={refresh} beforeRun={async () => { await saveOptions(false) }} />}
    <details className="form-section"><summary><Terminal size={15} /> 运行日志</summary><Logs id={task.id} running={running} /></details>
    {task.external && <StepCards plan={{}} update={() => {}} settings={defaults} provider={task.imageProvider === 'gpt' ? 'gpt' : 'codex'}
      files={files} prompts={{}} changePrompts={() => {}} progress={task.steps} running open={n => open(task.id,n)} />}
    {options && task.batch && <>
      <details className="form-section"><summary>本任务 Notes</summary><textarea disabled={running} aria-label="本任务改编指导" rows={5} value={options.notes} onChange={e => setOptions({...options, notes:e.target.value})} /></details>
      <details className="form-section"><summary>本任务默认模型与参数</summary><fieldset className="console-options" disabled={running || busy}>
        {(['script','codex','gpt'] as const).map(group => <details key={group} className="inline-fold"><summary>{group}</summary>
          <ModelFields group={group} taskLevel settings={options.settings} update={settings => setOptions({...options,settings})} /></details>)}
      </fieldset></details>
      <StepCards plan={options} update={patch => setOptions({...options,...patch})} settings={options.settings} provider={task.batch.imageProvider}
        files={files} prompts={options.prompts} changePrompts={prompts => setOptions({...options,prompts})} progress={task.steps}
        running={running || busy} open={n => open(task.id,n)} />
    </>}
  </article>
}

export default function AutomationPage({ data, open, refresh, deleteTask }: { data: StudioData; open: Navigate; refresh: () => Promise<void>; deleteTask: (id: string) => Promise<void> }) {
  const managed = data.tasks.filter(t => t.batch || t.external)
  const archived = data.tasks.filter(t => !t.batch && !t.external)
  const [page,setPage] = useState<'new'|'console'>(managed.length ? 'console' : 'new')
  const [formKey,clearForm] = useState(0)
  const [selected,select] = useState(managed[0]?.id ?? '')
  const [archive,selectArchive] = useState(archived[0]?.id ?? '')
  const [message,setMessage] = useState('')
  const [busy,setBusy] = useState(false)
  const active = managed.find(t => t.id === selected) ?? managed[0]
  const picked = archived.find(t => t.id === archive) ?? archived[0]
  return <section className="page automation"><header className="page-heading"><div><h1>自动化任务</h1><p>从服务器原著启动制作，按步骤停靠与续跑。</p></div></header>
    <nav className="tabs"><button className={page === 'new' ? 'active' : ''} onClick={() => setPage('new')}>新建制作任务</button>
      <button className={page === 'console' ? 'active' : ''} onClick={() => setPage('console')}>任务控制台 · {managed.length}</button></nav>
    <div hidden={page !== 'new'}><BatchForm key={formKey} files={data.templates} settings={data.settings} start={async input => {
      const id = await provider.startTask(input); await refresh(); select(id); clearForm(n=>n+1); setPage('console')
    }} /></div>
    {page === 'console' && <section className="consoles">
      {managed.length > 0 && <label className="field console-select"><span>制作任务</span><select value={active?.id} onChange={e => select(e.target.value)}>
        {managed.map(t => <option key={t.id} value={t.id}>{t.title} · {t.id}</option>)}</select></label>}
      {active && <Console key={active.id} task={active} defaults={data.settings} files={data.templates} open={open} refresh={refresh}
        onDelete={async () => {
          await deleteTask(active.id)
          const next = managed.find(t => t.id !== active.id)
          select(next?.id ?? '')
          if (!next) setPage('new')
        }} />}
      {picked && <section className="panel archive-picker"><h3>接管历史任务</h3><div className="source-path">
        <select aria-label="历史任务" value={picked.id} onChange={e => selectArchive(e.target.value)}>{archived.map(t =>
          <option key={t.id} value={t.id}>{t.title} · {t.id} · {t.scriptStage}</option>)}</select>
        <button type="button" className="btn" disabled={busy} onClick={async () => {
          setBusy(true); setMessage('')
          try { await request(taskPath(picked.id) + '/takeover','POST'); await refresh(); select(picked.id) }
          catch(e) { setMessage((e as Error).message) } finally { setBusy(false) }
        }}>接管到控制台</button></div><PathCopy path={picked.relPath} show />{message && <p className="error">{message}</p>}</section>}
    </section>}
  </section>
}
