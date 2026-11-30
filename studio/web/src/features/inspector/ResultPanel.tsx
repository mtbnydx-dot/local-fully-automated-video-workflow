import { useState } from 'react'
import { Check, GitCompareArrows } from 'lucide-react'
import PathCopy from '../../components/PathCopy'
import { CodeBlock } from '../../components/CodeBlock'
import { DiffView } from '../../components/DiffView'
import { ImagePreview } from '../../components/Media'
import { ShotFields, StoryText } from '../workspace/ScriptPipeline'
import type { DeepSeekCall, StoryEvent, TaskDetail, Trace } from '../../types'
import { sceneShots } from '../../data/selectors'

function ReadableScript({ record, detail }: { record: DeepSeekCall; detail: TaskDetail }) {
  const result = record.responseJson
  if (Array.isArray(result.shots) && record.status !== 'failed')
    return (
      <>
        {sceneShots(detail, record).map((s) => (
          <details key={s.id} className="scene-fold" open>
            <summary>
              {s.id} · {s.duration}s
            </summary>
            <ShotFields shot={s} detail={detail} />
          </details>
        ))}
      </>
    )
  if (Array.isArray(result.events)) return <StoryText events={result.events as StoryEvent[]} detail={detail} />
  if (Array.isArray(result.scenes))
    return (
      <>
        {(result.scenes as { id: string; events: StoryEvent[] }[]).map((s) => (
          <details className="scene-fold" open key={s.id}>
            <summary>{s.id}</summary>
            <StoryText events={s.events ?? []} detail={detail} />
          </details>
        ))}
      </>
    )
  if (Array.isArray(result.episodes))
    return (
      <div className="story-text">
        <h3>{String(result.title)}</h3>
        <p>{String(result.logline)}</p>
        {(result.episodes as { id: string; title: string; summary: string }[]).map((ep) => (
          <section key={ep.id}>
            <h4>
              {ep.id} · {ep.title}
            </h4>
            <p>{ep.summary}</p>
          </section>
        ))}
      </div>
    )
  if ('summary' in result || Array.isArray(result.issues))
    return <div className="story-text"><p>{String(result.summary ?? '')}</p>
      {(Array.isArray(result.issues) ? result.issues : []).map((issue, i) => <section key={i}>
        <b>{issue.severity} · {issue.code ?? issue.episode_id}</b><p>{issue.message ?? (typeof issue === 'string' ? issue : JSON.stringify(issue))}</p>
        {issue.suggested_fix && <p>{issue.suggested_fix}</p>}</section>)}</div>
  return <CodeBlock title="response.content" value={result} />
}

export default function ResultPanel({
  record,
  versions,
  detail,
  adopt,
}: {
  record: Trace
  versions: Trace[]
  detail: TaskDetail
  adopt: () => void
}) {
  const [raw, setRaw] = useState(false)
  const [compare, setCompare] = useState(record.origin === 'revision' && record.status === 'success' && versions.length > 1)
  const others = versions.filter((row) => row.id !== record.id)
  const [otherId, setOtherId] = useState(others.at(-1)?.id)
  const other = others.find((row) => row.id === otherId)
  const available = (record.status === 'success' || record.status === 'retry') && (!('outputImage' in record) || !!record.outputImage?.url)
  const current = available && detail.activeVersions[record.nodeId] === record.id
  const image = 'outputImage' in record ? record.outputImage : null
  return (
    <>
      <div className="result-toolbar">
        <strong>v{record.version} 产物</strong>
        {current ? (
          <span className="status complete">
            <Check size={12} />
            当前生效
          </span>
        ) : (
          available && (
            <button className="btn small" onClick={adopt}>
              设为当前生效版本
            </button>
          )
        )}
        {others.length > 0 && (
          <button className={'btn small ' + (compare ? 'chosen' : '')} onClick={() => setCompare(!compare)}>
            <GitCompareArrows />
            版本对比
          </button>
        )}
      </div>
      {record.origin === 'revision' && record.status === 'pending' && <p className="notice">候选版本已排队，轮到此节点时开始生成。</p>}
      {record.status === 'running' && <p className="notice">正在调用模型，完成后自动显示产物。</p>}
      {compare && other ? (
        <>
          <label className="compare-choice">
            对照版本
            <select aria-label="对照版本" value={otherId} onChange={(e) => setOtherId(e.target.value)}>
              {others.map((v) => (
                <option key={v.id} value={v.id}>
                  v{v.version}
                </option>
              ))}
            </select>
            <span>与 v{record.version} 对比</span>
          </label>
          {record.kind === 'deepseek_llm' && other.kind === 'deepseek_llm' ? (
            <DiffView
              before={JSON.stringify(other.responseJson, null, 2)}
              after={JSON.stringify(record.responseJson, null, 2)}
              labels={['v' + other.version, 'v' + record.version]}
            />
          ) : (
            image &&
            'outputImage' in other &&
            other.outputImage && (
              <div className="image-compare">
                <figure>
                  <figcaption>v{other.version}</figcaption>
                  <ImagePreview image={other.outputImage} />
                </figure>
                <figure>
                  <figcaption>v{record.version}</figcaption>
                  <ImagePreview image={image} />
                </figure>
              </div>
            )
          )}
        </>
      ) : image?.url ? (
        <ImagePreview image={image} />
      ) : record.kind === 'deepseek_llm' ? (
        <>
          <div className="segment">
            <button className={!raw ? 'selected' : ''} onClick={() => setRaw(false)}>
              剧本阅读
            </button>
            <button className={raw ? 'selected' : ''} onClick={() => setRaw(true)}>
              原始 JSON
            </button>
          </div>
          {raw ? (
            <CodeBlock title="response.content" value={record.responseJson} />
          ) : (
            <ReadableScript record={record} detail={detail} />
          )}
        </>
      ) : null}
      {record.kind === 'deepseek_llm' && record.rawResponse != null && <details className="request-fold"><summary>原始模型响应</summary><CodeBlock title="response.json" value={record.rawResponse} /></details>}
      {record.kind === 'deepseek_llm' && (
        <details className="request-fold" open={record.checkIssues.length > 0}>
          <summary>阶段检查 · {record.checkIssues.length} 条</summary>
          <CodeBlock title="checks" value={record.checkIssues} />
          {record.status === 'failed' && <CodeBlock title="rejected · 原始候选" value={record.responseJson} />}
        </details>
      )}
      {record.kind === 'codex_cli' && (
        <details className="request-fold">
          <summary>Worker 状态与回填回执</summary>
          <CodeBlock title="worker_status.json" value={record.workerStatusJson} />
          {record.workerResult && <CodeBlock title="result.md" value={record.workerResult} />}
          <CodeBlock title="imagepipe accept" value={record.receipt} />
        </details>
      )}
      {(record.kind === 'gpt_image' || record.kind === 'qwen_image') && (
        <CodeBlock title="API 响应元数据" value={record.rawResponse ?? { request_id: record.requestId, usage: record.usage }} />
      )}
      {record.kind === 'local' &&
        Object.entries(record.contents).map(([name, value]) => (
          <details className="request-fold" key={name}>
            <summary>{name}</summary><PathCopy path={record.relPaths?.find(p => p.endsWith('/' + name))} show />
            <CodeBlock title={name} value={value} />
          </details>
        ))}
    </>
  )
}
