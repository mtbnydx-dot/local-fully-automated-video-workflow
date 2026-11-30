import { useState } from 'react'
import { ArrowUpRight, Search, Terminal } from 'lucide-react'
import PathCopy from '../../components/PathCopy'
import { formattedDate, kinds, statuses } from '../../data/selectors'
import type { OpenRecord, TaskDetail } from '../../types'

export default function Timeline({
  detail,
  episode,
  open,
}: {
  detail: TaskDetail
  episode?: string
  open: OpenRecord
}) {
  const [kind, setKind] = useState('')
  const [status, setStatus] = useState('')
  const [search, setSearch] = useState('')
  const calls = detail.records.filter(
    (r) => r.kind !== 'local' && r.origin !== 'reconstructed' && (!episode || r.episodeId === episode),
  )
  const visible = calls
    .filter(
      (r) =>
        (!kind || kind === r.kind) &&
        (!status || status === r.status) &&
        [r.nodeId, r.label, r.model, r.id, r.kind === 'codex_cli' ? r.workerId : '', r.error ?? '']
          .join(' ')
          .toLowerCase()
          .includes(search.toLowerCase()),
    )
    .sort((a, b) => b.startedAt.localeCompare(a.startedAt))
  return (
    <section className="panel timeline">
      <header className="section-title">
        <Terminal />
        <h2>调用时间线</h2>
        <small>{visible.length} 次调用</small>
      </header>
      <div className="filters">
        <label className="search-input">
          <Search size={16} />
          <input
            placeholder="搜索节点、模型或 Worker"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </label>
        <select aria-label="调用类型" value={kind} onChange={(e) => setKind(e.target.value)}>
          <option value="">全部类型</option>
          {(['deepseek_llm', 'codex_cli', 'gpt_image', 'qwen_image'] as const).map((k) => (
            <option key={k} value={k}>
              {kinds[k]}
            </option>
          ))}
        </select>
        <select aria-label="调用状态" value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="">全部状态</option>
          {Object.entries(statuses).map(([key, label]) => (
            <option key={key} value={key}>
              {label}
            </option>
          ))}
        </select>
      </div>
      <div className="table-scroll">
        <table>
          <thead>
            <tr>
              <th>调用 / 节点</th>
              <th>类型</th>
              <th>结果</th>
              <th>开始时间</th>
              <th>耗时</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {visible.map((r) => (
              <tr title={r.relPath} key={r.id} onClick={() => open(r.id)}>
                <td>
                  <button
                    className="table-link"
                    onClick={(e) => {
                      e.stopPropagation()
                      open(r.id)
                    }}
                  >
                    {r.label}
                  </button>
                  <small className="mono">
                    {r.nodeId} · v{r.version}
                  </small>
                </td>
                <td>
                  <span className="tag">{r.kind === 'deepseek_llm' && r.model && !r.model.startsWith('deepseek') ? r.model : kinds[r.kind]}</span>
                </td>
                <td>
                  <span className={'state-text ' + r.status}>{statuses[r.status]}</span>
                </td>
                <td>{formattedDate(r.startedAt)}</td>
                <td className="mono">{r.elapsedSeconds}s</td>
                <td>
                  <PathCopy path={r.relPath} /><ArrowUpRight size={15} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!visible.length && <p className="empty">当前筛选下没有调用记录。</p>}
    </section>
  )
}
