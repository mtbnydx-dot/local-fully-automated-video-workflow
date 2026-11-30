import { useEffect, useState } from 'react'
import { Play } from 'lucide-react'
import { request, taskPath } from '../../data/httpProvider'
import PathCopy from '../../components/PathCopy'
import { ImageLightbox } from '../../components/Media'
import { Field } from '../settings/ModelFields'
import RewriteHistory from './RewriteHistory'
import type { MediaRef, RewriteShot } from '../../types'
import { shotStory } from '../../data/selectors'

interface Source {
  shots: RewriteShot[]; shared: MediaRef[]; anchors: Record<string,string>; sources: string[]
  prompt: string; model: string; effort: string; codexModel: string; codexEffort: string
}
function RewriteForm({ source, base, target, ep, taskId, created }: {
  source: Source; base: string; ep: string; taskId: string; target?: string; created: (id: string) => void
}) {
  const [scope,setScope] = useState<'shots'|'episode'>(target ? 'shots' : 'episode')
  const [selected,select] = useState<string[]>(target ? [target] : [])
  const [notes,setNotes] = useState('')
  const [shotNotes,setShotNotes] = useState<Record<string,string>>({})
  const [sharedNotes,setShared] = useState<Record<string,string>>({})
  const [redraw,setRedraw] = useState('changed')
  const [follow,setFollow] = useState(true)
  const [pause,setPause] = useState(true)
  const [model,setModel] = useState(source.model)
  const [effort,setEffort] = useState(source.effort)
  const [codex,setCodex] = useState(source.codexModel)
  const [codexEffort,setCodexEffort] = useState(source.codexEffort)
  const [prompt,setPrompt] = useState(source.prompt)
  const [output,setOutput] = useState('')
  const [zoom,setZoom] = useState<MediaRef>()
  const [busy,setBusy] = useState(false)
  const [error,setError] = useState('')
  const ids = scope === 'episode' ? source.shots.map(s => s.id) : selected
  const anchorCount = ids.filter(id => source.anchors[id] === id).length
  return <form className="panel rewrite-form" onSubmit={async e => {
    e.preventDefault(); setBusy(true); setError('')
    try {
      const r = await request<{id:string}>(base + '/rewrites','POST',{ scope,shotIds:ids,notes,
        shotNotes:Object.fromEntries(Object.entries(shotNotes).filter(([k,v]) => ids.includes(k) && v.trim())), sharedNotes, redraw,
        followAnchors:follow,pauseAfterScript:pause,model,reasoning_effort:effort,codexModel:codex,codexEffort,prompt,outputName:output })
      created(r.id)
    } catch(e) { setError((e as Error).message) } finally { setBusy(false) }
  }}>
    <header className="heading-line"><h2>审核意见与改写范围</h2><small>{ep} · {source.shots.length} 镜</small></header>
    <div className="segment"><button type="button" className={scope === 'shots' ? 'selected' : ''} onClick={() => setScope('shots')}>指定分镜</button>
      <button type="button" className={scope === 'episode' ? 'selected' : ''} onClick={() => setScope('episode')}>整集改写</button></div>
    <Field label="本集总体审核意见"><textarea rows={3} placeholder="希望调整哪些对白、动作、画面或节奏？" value={notes} onChange={e => setNotes(e.target.value)} /></Field>
    <details className="form-section" open={scope === 'shots'} key={scope}><summary>目标分镜 · {ids.length}/{source.shots.length}</summary>
      <div className="rewrite-picks">{source.shots.map(s => {
        const chosen = ids.includes(s.id), anchor = source.anchors[s.id] === s.id
        return <div className={'rewrite-pick' + (chosen ? ' picked' : '')} key={s.id}>
          <input type="checkbox" aria-label={'选择 ' + s.id} checked={chosen} disabled={scope === 'episode'} onChange={() => select(chosen ? selected.filter(id => id !== s.id) : [...selected,s.id])} />
          <button type="button" className="pick-image" title={s.frame.relPath} disabled={!s.frame.url} onClick={() => setZoom(s.frame)}>
            {s.frame.url ? <img src={s.frame.thumbUrl} loading="lazy" alt={s.id} /> : '待生图'}</button>
          <div><strong>{s.id}</strong> <small>{s.scene} · {anchor ? '场景锚帧' : '跟随 ' + source.anchors[s.id]}</small> <PathCopy path={s.frame.relPath} />
            <p title={shotStory(s.raw)}>{shotStory(s.raw)}</p>
            {chosen && <input aria-label={s.id + ' 修改意见'} placeholder="逐镜修改意见（选填）" value={shotNotes[s.id] ?? ''} onChange={e => setShotNotes({...shotNotes,[s.id]:e.target.value})} />}</div>
        </div>
      })}</div></details>
    <div className="form-grid"><Field label="首帧重画策略"><select value={redraw} onChange={e => setRedraw(e.target.value)}>
      <option value="changed">重画有改动的分镜</option><option value="all">{scope === 'episode' ? '重画本集全部首帧' : '重画全部勾选镜头'}</option><option value="none">沿用现有首帧</option></select></Field>
      <Field label="执行模式"><select value={pause ? 'pause' : 'auto'} onChange={e => setPause(e.target.value === 'pause')}>
        <option value="pause">LLM 改写后暂停，人工确认再出图</option><option value="auto">全自动改写、出图并交付</option></select></Field></div>
    <label className="checkbox-line"><input type="checkbox" checked={follow} disabled={redraw === 'none'} onChange={e => setFollow(e.target.checked)} />
      锚帧改动时联动重画同场跟随首帧{anchorCount > 0 && ' · 已选 ' + anchorCount + ' 个锚帧'}</label>
    <details className="form-section"><summary>重画共享参考图 · 已选 {Object.keys(sharedNotes).length}/{source.shared.length}</summary>
      <div className="rewrite-picks">{source.shared.map(m => {
        const key = m.assetIds[0], checked = key in sharedNotes
        return <div className="rewrite-pick" key={key}><input type="checkbox" aria-label={'重画 ' + key} checked={checked} onChange={() => {
          const next = {...sharedNotes}; if (checked) delete next[key]; else next[key]=''; setShared(next)
        }} /><button type="button" className="pick-image" disabled={!m.url} title={m.relPath} onClick={() => setZoom(m)}>{m.url && <img src={m.thumbUrl} alt={key} loading="lazy" />}</button>
        <div><strong>{key}</strong> <PathCopy path={m.relPath} />{checked && <input aria-label={key + ' 图片修改说明'} placeholder="图片修改说明" value={sharedNotes[key]} onChange={e => setShared({...sharedNotes,[key]:e.target.value})} />}</div></div>
      })}</div></details>
    <details className="form-section"><summary>模型与 Prompt · {model} / {codex}</summary><div className="form-grid">
      <Field label="LLM 模型"><input required value={model} onChange={e => setModel(e.target.value)} /></Field>
      <Field label="LLM 推理强度"><select value={effort} onChange={e => setEffort(e.target.value)}>{['low','high','max'].map(x => <option key={x}>{x}</option>)}</select></Field>
      <Field label="Codex CLI 模型"><input required value={codex} onChange={e => setCodex(e.target.value)} /></Field>
      <Field label="Codex effort"><select value={codexEffort} onChange={e => setCodexEffort(e.target.value)}>{['low','medium','high'].map(x => <option key={x}>{x}</option>)}</select></Field>
      <Field label="本次改写 Prompt" wide><textarea rows={8} required value={prompt} onChange={e => setPrompt(e.target.value)} /></Field>
    </div></details>
    <Field label="独立交付目录"><input value={output} placeholder={'deliveries/' + taskId + '_' + ep + '_rewrite_年月日_时分秒'} onChange={e => setOutput(e.target.value)} /></Field>
    <details className="form-section"><summary>最终剧本包输入</summary>{source.sources.map(p => <div key={p}><PathCopy path={p} show /></div>)}</details>
    {error && <p className="error" role="alert">{error}</p>}
    <footer className="dialog-footer"><button className="btn primary" disabled={busy || !ids.length}><Play /> 发起独立改写</button></footer>
    {zoom && <ImageLightbox image={zoom} close={() => setZoom(undefined)} />}
  </form>
}

export default function EpisodeRewrite({taskId,ep,target}: {taskId:string;ep:string;target?:string}) {
  const base = taskPath(taskId) + '/episodes/' + ep
  const [source,setSource] = useState<Source>()
  const [error,setError] = useState('')
  const [tab,setTab] = useState<'form'|'history'>('form')
  const [record,setRecord] = useState('')
  useEffect(() => {
    let active = true
    request<Source>(base+'/rewrite-input').then(v => { if (active) setSource(v) }).catch(e => { if (active) setError(e.message) })
    return () => { active=false }
  },[base])
  if (error) return <div className="panel empty">{error}</div>
  if (!source) return <p className="empty">正在读取最终剧本包…</p>
  return <section className="episode-rewrite"><nav className="segment"><button className={tab==='form'?'selected':''} onClick={() => setTab('form')}>改写配置</button>
    <button className={tab==='history'?'selected':''} onClick={() => setTab('history')}>改写记录与交付</button></nav>
    <div hidden={tab!=='form'}><RewriteForm source={source} base={base} ep={ep} taskId={taskId} target={target} created={id => {setRecord(id);setTab('history')}} /></div>
    {tab==='history' && <RewriteHistory base={base} initial={record} />}
  </section>
}
