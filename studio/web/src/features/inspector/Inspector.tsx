import { useState } from 'react'
import { ChevronsLeftRight, FileJson2, PanelRightClose, PencilLine } from 'lucide-react'
import { formattedDate, kinds, statuses } from '../../data/selectors'
import { CodeBlock } from '../../components/CodeBlock'
import type { OpenRecord, RerunInput, Settings, TaskDetail, Trace } from '../../types'
import PathCopy from '../../components/PathCopy'
import ImpactPanel from './ImpactPanel'
import RequestPanel from './RequestPanel'
import ResultPanel from './ResultPanel'
import RerunEditor from './RerunEditor'

export type InspectorTab = 'request' | 'result' | 'edit'
interface Props {
  detail: TaskDetail
  record: Trace
  versions: Trace[]
  settings: Settings
  tab: InspectorTab
  open: OpenRecord
  close: () => void
  run: (input: RerunInput) => Promise<void>
  changed: () => void
  adopt: () => void
}
export default function Inspector({ detail, record, versions, settings, tab, open, close, run, adopt, changed }: Props) {
  const [width, setWidth] = useState(550)
  const editable = record.status !== 'running' && !(record.origin === 'revision' && record.status === 'pending') && (record.kind !== 'local' || !!record.outputImage)
  return (
    <aside className="inspector" aria-label="调用详情" style={{ width }}>
      <div
        className="resize-handle"
        role="separator"
        aria-label="调整抽屉宽度"
        onPointerDown={(e) => e.currentTarget.setPointerCapture(e.pointerId)}
        onPointerMove={(e) => {
          if (e.currentTarget.hasPointerCapture(e.pointerId))
            setWidth(Math.min(680, Math.max(460, window.innerWidth - e.clientX)))
        }}
      >
        <ChevronsLeftRight size={13} />
      </div>
      <header className="inspector-head">
        <span>
          <FileJson2 size={17} /> 调用详情
        </span>
        <button className="icon-button" aria-label="关闭调用详情" onClick={close}>
          <PanelRightClose />
        </button>
      </header>
      <div className="inspector-scroll">
        <div className="inspector-intro">
          <div className="record-tags">
            <span className="tag blue">{record.kind === 'deepseek_llm' && !record.model.startsWith('deepseek') ? record.model : kinds[record.kind]}</span>
            <span className={'state-text ' + record.status}>{statuses[record.status]}</span>
            <span className="origin">
              {({ archive: '制作归档', reconstructed: '按当前模板重建', revision: '重跑版本', sample: '演示样本', simulation: '模拟运行' } as const)[record.origin]}
            </span>
          </div>
          <h2>{record.label}</h2>
          {record.error && <p className="error">{record.error}</p>}
          <div className="node-id">{record.nodeId}</div><PathCopy path={record.relPath} show />
          {record.replayOnly && <p className="notice">历史 CLI 独有节点，采用的结果保存为本节点的归档版本。</p>}
          {record.origin === 'reconstructed' && <p className="notice">此处的请求草稿由当前模板和上游产物重建。历史原始请求未归档。</p>}
          {!!detail.dependencies[record.nodeId]?.length && <details className="request-fold"><summary>输入来源 · 上游产物</summary><div className="node-list">
            {detail.dependencies[record.nodeId].filter(id => detail.activeVersions[id]).map(id => <button key={id} onClick={() => open(detail.activeVersions[id])}>{id} ↗</button>)}
          </div></details>}
          <div className="record-facts">
            <span>
              模型<b>{record.model}</b>
            </span>
            <span>
              耗时<b>{record.elapsedSeconds} s</b>
            </span>
            {'usage' in record && 'total_tokens' in record.usage && (
              <span>
                Tokens<b>{record.usage.total_tokens.toLocaleString()}</b>
              </span>
            )}
          </div>
          <div className="attempt-row">
            <label>
              Attempt{' '}
              <select aria-label="切换调用版本" value={record.id} onChange={(e) => open(e.target.value, tab)}>
                {versions.map((v) => (
                  <option key={v.id} value={v.id}>
                    v{v.version} · {statuses[v.status]}
                    {detail.activeVersions[v.nodeId] === v.id ? ' · 当前' : ''}
                  </option>
                ))}
              </select>
            </label>
            <small>{formattedDate(record.startedAt)}</small>
          </div>
          <details className="record-meta">
            <summary>调用参数与文件</summary>
            {record.relPaths?.map(p => <PathCopy key={p} path={p} show />)}
            <CodeBlock
              title="运行参数"
              value={{
                ...record.params,
                attempt: record.attempt,
                files: record.files,
                ...('usage' in record ? { usage: record.usage } : {}),
                ...(record.kind === 'deepseek_llm' ? { reasoning_characters: record.reasoningChars } : {}),
              }}
            />
          </details>
        </div>
        <div className="tabs inspector-tabs">
          <button className={tab === 'request' ? 'active' : ''} onClick={() => open(record.id, 'request')}>
            完整请求
          </button>
          <button className={tab === 'result' ? 'active' : ''} onClick={() => open(record.id, 'result')}>
            产物与版本对比
          </button>
          {editable && (
            <button className={tab === 'edit' ? 'active' : ''} onClick={() => open(record.id, 'edit')}>
              <PencilLine size={14} />
              编辑并重跑
            </button>
          )}
        </div>
        <div className="inspector-content" key={record.id}>
          {tab === 'request' ? (
            <RequestPanel detail={detail} record={record} open={open} />
          ) : tab === 'edit' && editable ? (
            <RerunEditor record={record} detail={detail} settings={settings} run={run} />
          ) : (
            <>
              <ResultPanel record={record} detail={detail} versions={versions} adopt={adopt} />
              <ImpactPanel detail={detail} node={record.nodeId} open={open} changed={changed} />
            </>
          )}
        </div>
      </div>
    </aside>
  )
}
