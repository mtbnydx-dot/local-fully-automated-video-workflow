import { useEffect, useState } from 'react'
import { ArrowUpRight, Columns3, Film, Layers3, ListTree, Play, ScrollText } from 'lucide-react'
import type { OpenRecord, TaskDetail } from '../../types'
import { StepStrip, stepNames } from '../../components/Steps'
import PathCopy from '../../components/PathCopy'
import HfUploadButton from '../../components/HfUploadButton'
import { request, taskPath } from '../../data/httpProvider'
import { kinds, statuses } from '../../data/selectors'
import { TaskStatus } from '../tasks/TaskLobby'
import ImageAssets from './ImageAssets'
import ScriptPipeline from './ScriptPipeline'
import SeasonOverview from './SeasonOverview'
import Storyboard from './Storyboard'
import Timeline from './Timeline'
import EpisodeRewrite from './EpisodeRewrite'

export default function Workspace({ initialStep, detail, open, closeInspector, selected, setSelected, refresh }: {
  initialStep?: number; selected: string; setSelected: (id: string) => void; detail: TaskDetail; open: OpenRecord; closeInspector: () => void; refresh: () => void
}) {
  const [choice, setChoice] = useState<number | undefined>(initialStep)
  const [rewriteTarget, setRewriteTarget] = useState<string>()
  useEffect(() => {
    if (initialStep && [3,4,5,10,11].includes(initialStep) && detail.episodes[0]) setSelected(detail.episodes[0].id)
  }, [initialStep])
  const [tab, setTab] = useState('stage')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const { task } = detail
  const ep = detail.episodes.find(e => e.id === selected)
  const active = detail.records.filter(r => detail.activeVersions[r.nodeId] === r.id)
  const available = active.filter(r => r.episodeId === ep?.id && (r.status === 'success' || r.status === 'retry')).map(r => r.step ?? 0)
  const step = choice ?? (ep ? [3,4,5,6,7,10,11].find(n => available.includes(n)) ?? 2 : detail.season ? 2 : 1)
  const rows = active.filter(r => r.step === step && (step < 3 || (ep ? r.episodeId === ep.id : !r.episodeId || (step !== 6 && step !== 7))))
  function startRewrite(target?: string) {
    closeInspector(); setRewriteTarget(target); setTab('rewrite')
  }
  function selectEpisode(id: string) {
    setRewriteTarget(undefined)
    closeInspector()
    setSelected(id)
    setChoice(undefined)
    setTab('stage')
  }
  function selectStep(n: number) {
    closeInspector()
    if (!ep && [3,4,5,10,11].includes(n) && detail.episodes.length) setSelected(detail.episodes[0].id)
    setChoice(n)
    setTab('stage')
  }
  async function next() {
    setBusy(true)
    try { await request(taskPath(task.id) + '/resume', 'POST', { mode: 'next' }); refresh() }
    catch (e) { setError((e as Error).message) }
    finally { setBusy(false) }
  }
  return <section className="page workspace"><header className="page-heading"><div>
    <div className="heading-line"><h1>{task.title}</h1><TaskStatus status={task.status} /><PathCopy path={task.relPath} /></div>
    <p><Film size={15} />{task.scopeLabel} · {task.episodeCount} 集<span className="separator">/</span>{ep?.title ?? '整季工作台'}</p>
    </div><div className="console-actions"><HfUploadButton task={task} episode={ep?.id} />
      {task.batch && task.status === 'paused' && <button className="btn primary" disabled={busy} onClick={next}><Play />继续执行下一步</button>}</div></header>
    <nav className="episode-strip" aria-label="集数切换">
      <button className={selected === 'season' ? 'active' : ''} onClick={() => selectEpisode('season')}><Layers3 size={16} />季级总览</button>
      {detail.episodes.map(e => <button key={e.id} title={e.title} className={selected === e.id ? 'active' : ''} onClick={() => selectEpisode(e.id)}>
        <i className="script-dot" /><b>{e.id}</b><small>{e.frameProgress.done}/{e.frameProgress.total}</small></button>)}
    </nav>
    <StepStrip steps={task.steps} active={step} select={selectStep} />
    <div className="tabs workspace-tabs">
      <button className={tab === 'stage' ? 'active' : ''} onClick={() => setTab('stage')}><ScrollText size={16} />Step {step} · {stepNames[step - 1]}</button>
      {ep && <button className={tab === 'board' ? 'active' : ''} onClick={() => setTab('board')}><Columns3 size={16} />分镜图文对照</button>}
      {ep && <button className={tab === 'rewrite' ? 'active' : ''} onClick={() => startRewrite()}>单集审核改写</button>}
      <button className={tab === 'calls' ? 'active' : ''} onClick={() => setTab('calls')}><ListTree size={16} />调用时间线</button>
    </div>
    {(task.error || error) && <p className="error">{error || task.error}</p>}
    {detail.selectedEpisode !== selected ? <p className="empty">正在读取所选范围…</p> :
      tab === 'calls' ? <Timeline key={selected} detail={detail} episode={ep?.id} open={open} /> :
      tab === 'board' && ep ? <Storyboard detail={detail} episode={ep} open={open} rewrite={startRewrite} /> :
      tab === 'rewrite' && ep ? <EpisodeRewrite key={task.id + ep.id} taskId={task.id} ep={ep.id} target={rewriteTarget} /> :
      step >= 8 ? <ImageAssets key={selected + step} detail={detail} episode={ep?.id} step={step} open={open} /> :
      <>
        {rows.length > 0 && <section className="panel stage-rows" aria-label="阶段产物">{rows.map(r => <div key={r.id} title={r.relPath}>
          <button className="stage-name" onClick={() => open(r.id, 'result')}><strong>{r.label}</strong><code>{r.nodeId}</code></button>
          <PathCopy path={r.relPath} /><span className="stage-kind">{r.origin === 'reconstructed' ? '当前模板草稿' : kinds[r.kind]}</span>
          <small className={'state-text ' + r.status}>{statuses[r.status]}</small>
          <button className="text-button" onClick={() => open(r.id, r.kind === 'local' ? 'result' : 'request')}>{r.kind === 'local' ? '查看文件' : '查看请求'} ↗</button>
          {r.kind !== 'local' && <button className="btn small" onClick={() => open(r.id, 'edit')}>{r.status === 'pending' && step === 6 ? '发起审阅' : '改 Prompt 重跑'}</button>}
        </div>)}</section>}
        {step === 2 && detail.season && <SeasonOverview detail={detail} selectEpisode={selectEpisode} open={open} />}
        {step >= 3 && step <= 5 && ep && <ScriptPipeline step={step} detail={detail} episode={ep} />}
        {step === 7 && ep?.script && <article className="panel section-pad readable-script" title={ep.scriptRelPath}><h3>{ep.title}<PathCopy path={ep.scriptRelPath} /></h3><pre>{ep.script}</pre>
          <button className="text-button" onClick={() => setTab('board')}>查看分镜图文对照 <ArrowUpRight size={14} /></button></article>}
        {!rows.length && !(step === 2 && detail.season) && <div className="panel empty">当前范围尚无此步产物。</div>}
      </>}
  </section>
}
