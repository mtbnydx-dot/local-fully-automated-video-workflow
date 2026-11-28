import { useEffect, useState } from 'react'
import { ArrowUpRight, Pause, Play, Save, Terminal } from 'lucide-react'
import type { DramaTask, StudioData, TaskOptions, PromptTemplateFile } from '../../types'
import { provider } from '../../data/provider'
import { request, taskPath } from '../../data/httpProvider'
import { StepOptions, StepStrip, stepNames } from '../../components/Steps'
import PathCopy from '../../components/PathCopy'
import BatchForm from './BatchForm'
import TaskPrompts from './TaskPrompts'
import ModelFields from '../settings/ModelFields'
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

function Console({ task, files, open, refresh }: { task: DramaTask; files: PromptTemplateFile[]; open: (id: string) => void; refresh: () => Promise<void> }) {
  const [tab, setTab] = useState('日志')
  const [options, setOptions] = useState<TaskOptions>()
  const [target, setTarget] = useState(11)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const job = task.job ?? {}
  const running = task.status === 'running'
  const completed = job.completedStep ?? (task.status === 'complete' ? 11 : 0)
  const current = task.steps?.find(s => s.status === 'running' || s.status === 'paused')?.number ?? task.external?.step ?? job.currentStep ?? completed
  const elapsed = Math.floor((job.elapsedSeconds ?? task.external?.elapsedSeconds ?? 0) + (running && job.segmentStarted ? Date.now() / 1000 - job.segmentStarted : 0))
  const base = taskPath(task.id)
  useEffect(() => {
    if (task.batch) request<TaskOptions>(base + '/options').then(setOptions).catch(e => setMessage(e.message))
  }, [base, !!task.batch])
  async function action(path: string, data?: unknown) {
    setBusy(true)
    setMessage('')
    try {
      await request(base + '/' + path, path === 'options' ? 'PUT' : 'POST', data)
      await refresh()
      if (path === 'options') setMessage('已保存，下次续跑使用当前设置。')
    } catch (e) { setMessage((e as Error).message) }
    finally { setBusy(false) }
  }
  return <article className="panel task-console">
    <header><div><div className="heading-line"><h2>{task.title}</h2><TaskStatus status={task.status} /></div>
      <PathCopy path={task.sourceFile || task.relPath} show /></div>
      <button className="btn small" onClick={() => open(task.id)}>进入工作台 <ArrowUpRight size={14} /></button></header>
    <p className="console-metrics">Step {current} · {stepNames[current - 1] ?? '准备中'}　/　{Math.floor(elapsed / 60)} 分 {elapsed % 60} 秒</p>
    <StepStrip steps={task.steps} />
    <div className="console-actions">
      {running && <button className="btn small" disabled={busy} onClick={() => action('stop')}><Pause /> 停止进程</button>}
      {task.batch && !running && completed < 11 && <>
        <button className="btn small" disabled={busy} onClick={() => action('resume', { stopAt: completed + 1 })}><Play /> 继续下一步</button>
        <select aria-label="续跑终点" value={Math.max(target, completed + 1)} onChange={e => setTarget(+e.target.value)}><StepOptions first={completed + 1} /></select>
        <button className="btn small" disabled={busy} onClick={() => action('resume', { stopAt: Math.max(target, completed + 1) })}>续跑至终点</button>
      </>}
    </div>
    <div className="tabs">{(task.batch ? ['日志', 'Notes', '参数与 Prompt'] : ['日志']).map(t =>
      <button key={t} onClick={() => setTab(t)} className={t === tab ? 'active' : ''}>{t}</button>)}</div>
    {tab === '日志' ? <Logs id={task.id} running={running} /> : options && <fieldset disabled={running || busy} className="console-options">
      {tab === 'Notes' ? <label className="field"><span>本任务改编指导</span><textarea rows={6} value={options.notes} onChange={e => setOptions({ ...options, notes: e.target.value })} /></label> :
        <>{(['script', task.batch!.imageProvider] as const).map(group => <details key={group} className="form-section"><summary>{group} 模型参数</summary>
          <ModelFields group={group} taskLevel settings={options.settings} update={settings => setOptions({ ...options, settings })} /></details>)}
          <TaskPrompts files={files} overrides={options.prompts} change={prompts => setOptions({ ...options, prompts })} /></>}
      <button className="btn small" onClick={() => action('options', options)}><Save /> 保存本任务设置</button>
    </fieldset>}
    {(message || task.error) && <p className="notice" role="status">{message || task.error}</p>}
  </article>
}

export default function AutomationPage({ data, open, refresh }: { data: StudioData; open: (id: string) => void; refresh: () => Promise<void> }) {
  const tasks = data.tasks.filter(t => t.batch || t.status === 'running')
  const [formKey, setFormKey] = useState(0)
  return <section className="page automation"><header className="page-heading"><div><h1>自动化任务</h1><p>从服务器原著启动制作，按步骤停靠与续跑。</p></div></header>
    <div className="automation-layout"><BatchForm key={formKey} files={data.templates} settings={data.settings} start={async input => {
      await provider.startTask(input)
      await refresh()
      setFormKey(n => n + 1)
    }} /><section className="consoles"><h2 className="section-title"><Terminal size={18} /> 任务控制台 <small>{tasks.length}</small></h2>
      {tasks.map(t => <Console key={t.id} task={t} files={data.templates} open={open} refresh={refresh} />)}
      {!tasks.length && <div className="panel empty">启动任务后，这里会显示步骤进度与实时日志。</div>}
    </section></div>
  </section>
}
