import { useEffect, useState } from 'react'
import { request } from '../../data/httpProvider'
import { DiffView } from '../../components/DiffView'
import { ImagePreview } from '../../components/Media'
import PathCopy from '../../components/PathCopy'
import { HfUploadStatus } from '../../components/HfUploadButton'
import { Field } from '../settings/ModelFields'
import { shotEvents, shotStory } from '../../data/selectors'
import type { HfUpload, MediaRef, NativeShot, RewriteShot } from '../../types'

const labels = { running_script:'LLM 正在改写', paused_after_script:'待人工确认', running_images:'Codex CLI 生图中',
  packaging:'正在导出', complete:'已交付', failed:'失败' }
interface Job { id:string; episode:string; status:keyof typeof labels; scope:string; notes:string; shotIds:string[]
  startedAt:string; elapsedSeconds:number; segmentStarted?:number; output:string; error?:string; archive?:string; syncedAt?:string; hfUpload?:HfUpload }
interface Result { job:Job; workPath:string; log:string; traces:string[]; changes:string[]; summary:unknown
  before:RewriteShot[]; after:RewriteShot[]; h3Overrides?:Record<string,string>; files:string[]; command?:string
  sharedImages?:{before:MediaRef;after:MediaRef}[] }

function ShotEditor({shot,custom,save,busy}:{shot:RewriteShot;custom?:string;save:(raw:NativeShot,h3:string|null)=>void;busy:boolean}) {
  const [raw,setRaw]=useState(shot.raw)
  const [manual,setManual]=useState(custom!==undefined)
  const [h3,setH3]=useState(custom ?? shot.h3)
  const rows=shotEvents(raw)
  function changeEvent(index:number,value:string) {
    const event=rows[index]
    const next=rows.map((v,i)=>i===index ? {...v,...('action_zh' in v ? {action_zh:value} : {text_zh:value})} : v)
    const dialogue=[...(raw.dialogue ?? [])]
    if ('text_zh' in event) {
      const line=rows.slice(0,index).filter(v=>'text_zh' in v).length
      dialogue[line]={...dialogue[line],text_zh:value}
    }
    setRaw({...raw,story_events:next,dialogue})
  }
  return <details className="form-section shot-editor"><summary>人工微调本镜</summary>
    {rows.map((event,i)=><Field key={i} label={event.action_zh !== undefined ? '中文动作' : '对白 · '+event.speaker_id}>
      <textarea rows={2} value={event.action_zh ?? event.text_zh ?? ''} onChange={e=>changeEvent(i,e.target.value)} /></Field>)}
    <Field label="动态画面 visual_en"><textarea rows={3} value={raw.visual_en} onChange={e=>setRaw({...raw,visual_en:e.target.value})} /></Field>
    <Field label="首帧 Prompt"><textarea rows={4} value={raw.first_frame_prompt_en} onChange={e=>setRaw({...raw,first_frame_prompt_en:e.target.value})} /></Field>
    <label className="checkbox-line"><input type="checkbox" checked={manual} onChange={e=>setManual(e.target.checked)} />手动覆盖编译后的 H3 Prompt</label>
    {manual && <textarea aria-label="手动 H3 Prompt" rows={7} value={h3} onChange={e=>setH3(e.target.value)} />}
    <button className="btn small" disabled={busy} onClick={()=>save(raw,manual?h3:null)}>保存本镜并重新编译</button>
  </details>
}

export default function RewriteHistory({base,initial}:{base:string;initial:string}) {
  const [jobs,setJobs]=useState<Job[]>([])
  const [rid,select]=useState(initial)
  const [result,setResult]=useState<Result>()
  const [shotId,selectShot]=useState('')
  const [revision,refresh]=useState(0)
  const [busy,setBusy]=useState(false)
  const [message,setMessage]=useState('')
  const [trace,setTrace]=useState<{path:string;text:string}>()
  const [syncing,setSyncing]=useState(false)
  const url=base+'/rewrites/'+rid
  useEffect(()=>{
    let active=true
    request<Job[]>(base+'/rewrites').then(rows=>{if(active){setJobs(rows);select(id=>id || rows[0]?.id || '')}}).catch(e=>{if(active)setMessage(e.message)})
    return ()=>{active=false}
  },[base])
  useEffect(()=>{
    if (!rid) return
    let active=true
    let timer:ReturnType<typeof setTimeout>
    async function load(){
      try {
        const value=await request<Result>(url)
        if(!active)return
        setResult(value)
        setJobs(list=>[value.job,...list.filter(j=>j.id!==rid)].sort((a,b)=>b.id.localeCompare(a.id)))
        if(value.job.segmentStarted || value.job.hfUpload?.status==='running')timer=setTimeout(load,2200)
      }catch(e){if(active)setMessage((e as Error).message)}
    }
    void load()
    return ()=>{active=false;clearTimeout(timer)}
  },[url,rid,revision])
  async function act(path:string,method='POST',body?:unknown) {
    setBusy(true);setMessage('')
    try {
      await request(url+'/'+path,method,body)
      if(path==='candidate')setMessage('已保存，分镜与制作包已重新编译。')
      refresh(n=>n+1)
    } catch(e){setMessage((e as Error).message)} finally {setBusy(false);setSyncing(false)}
  }
  const r=result?.job.id===rid ? result : undefined
  const job=r?.job
  const selected=shotId || r?.changes[0] || job?.shotIds[0]
  const old=r?.before.find(s=>s.id===selected), edited=r?.after.find(s=>s.id===selected)
  return <section className="panel rewrite-history"><h2>改写记录与交付</h2>
    {!jobs.length && !rid && <p className="empty">本集尚无改写记录。</p>}
    {jobs.length>0 && <div className="rewrite-runs">{jobs.map(j=><button key={j.id} className={rid===j.id?'active':''} onClick={()=>{
      select(j.id);selectShot('');setTrace(undefined);setMessage('');setSyncing(false)
    }}><strong>{labels[j.status]}</strong><span>{j.scope==='episode'?'整集':j.shotIds.length+' 镜'} · {new Date(j.startedAt).toLocaleString('zh-CN')}</span>
      <small>{j.notes}</small></button>)}</div>}
    {message && <p className="notice" role="status">{message}</p>}
    {r && job && <><div className="rewrite-job-line"><b className="tag">{labels[job.status]}</b><small>
      {Math.floor(job.elapsedSeconds+(job.segmentStarted ? Date.now()/1000-job.segmentStarted : 0))} 秒</small><PathCopy path={r.workPath} show /></div>
      <p>{job.notes}</p>{job.error && <p className="error">{job.error}</p>}
      {job.status==='complete' && <div className="delivery-box"><h3>独立单集剧本包</h3><PathCopy path={job.output} show />
        <div className="run-command"><code>{r.command}</code><button className="text-button" onClick={()=>navigator.clipboard.writeText(r.command!)}>复制命令</button></div>
        <div className="console-actions"><button className="btn small" disabled={busy} onClick={()=>act('archive')}>{busy?'处理中…':'打包为 .tar.gz'}</button>
          <button className="btn small" disabled={busy || job.hfUpload?.status==='running'} onClick={()=>act('hf-upload')}>
            {job.hfUpload?.status==='running'?'上传中…':'上传到 HF'}</button>
          {job.archive && <PathCopy path={job.archive} show />}
          {!syncing && <button className="btn small" disabled={busy} onClick={()=>setSyncing(true)}>同步回写到原主项目包</button>}
          {syncing && <><span>将覆盖原包本集文本与本次重画图片。</span><button className="btn small primary" disabled={busy} onClick={()=>act('sync')}>确认回写本集</button>
            <button className="text-button" onClick={()=>setSyncing(false)}>取消</button></>}
          {job.syncedAt && <small>已回写 · {new Date(job.syncedAt).toLocaleString('zh-CN')}</small>}</div>
        {job.hfUpload && <HfUploadStatus upload={job.hfUpload} />}</div>}
      {!!r.summary && <p className="rewrite-summary">{typeof r.summary==='string' ? r.summary : JSON.stringify(r.summary,null,2)}</p>}
      {r.after.length>0 && <><label className="field"><span>逐镜改写对照</span><select value={selected} onChange={e=>selectShot(e.target.value)}>
        {r.after.map(s=><option value={s.id} key={s.id}>{s.id} · {s.scene}{r.changes.includes(s.id)?' · 有改动':''}</option>)}</select></label>
        {old && edited && <><div className="compare-frames">{[old,edited].map((item,i)=><figure key={i}><figcaption>{i?'候选首帧':'原版首帧'}</figcaption>
          {item.frame.url ? <ImagePreview image={item.frame} /> : <div className="empty">等待生成图片 <PathCopy path={item.frame.relPath} /></div>}</figure>)}</div>
          {[['中文动作与对白',shotStory(old.raw),shotStory(edited.raw)],['英文首帧 Prompt',old.raw.first_frame_prompt_en,edited.raw.first_frame_prompt_en],
            ['编译后 H3 Prompt',old.h3,edited.h3]].map(([name,a,b],i)=><details className="inline-fold" open={i===0} key={name}><summary>{name}</summary>
              <DiffView before={a} after={b} labels={['原版','候选版']} /></details>)}
          {job.status==='paused_after_script' && job.shotIds.includes(edited.id) && <ShotEditor key={edited.id+revision} shot={edited}
            custom={r.h3Overrides?.[edited.id]} busy={busy} save={(shot,h3)=>act('candidate','PUT',{shot,h3})} />}</>}
        {job.status==='paused_after_script' && <button className="btn primary" disabled={busy} onClick={()=>act('continue')}>确认并由 Codex CLI 生成图片与打包</button>}
      </>}
      {r.sharedImages?.map(pair=><details className="inline-fold" key={pair.after.path}><summary>共享图改画 · {pair.after.label}</summary>
        <div className="compare-frames"><ImagePreview image={pair.before} /><ImagePreview image={pair.after} /></div></details>)}
      <details className="form-section" open={!r.after.length}><summary>运行日志</summary><pre className="console-log">{r.log || '等待日志…'}</pre></details>
      <details className="form-section"><summary>完整模型调用与产物文件</summary>
        {[...r.traces,...r.files].map(p=><div className="rewrite-file" key={p}><PathCopy path={p} show />
          <button className="text-button" onClick={()=>request<{text:string}>(url+'/trace?'+new URLSearchParams({path:p})).then(v=>setTrace({path:p,text:v.text})).catch(e=>setMessage(e.message))}>查看</button></div>)}
        {trace && <div><PathCopy path={trace.path} show /><pre className="trace-text">{trace.text}</pre></div>}
      </details>
    </>}
  </section>
}
