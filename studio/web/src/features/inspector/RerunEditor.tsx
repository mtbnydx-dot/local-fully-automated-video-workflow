import { useState } from 'react'
import { LoaderCircle, Play, X } from 'lucide-react'
import type { CallKind, MediaRef, Params, RerunInput, Settings, TaskDetail, Trace } from '../../types'
import PathCopy from '../../components/PathCopy'
import { relatedNodes } from '../../data/selectors'
import { Choice, Field } from '../settings/ModelFields'

function attachments(record: Trace): MediaRef[] {
  if (record.kind === 'gpt_image' || record.kind === 'qwen_image') return record.referencedImages
  if (record.kind !== 'codex_cli') return []
  const paths = record.toolArgs.referenced_image_paths as string[] | undefined
  const options = [...record.referenceSheets, ...record.referencedImages]
  return (paths ?? []).map((path, index) => ({
    ...(options.find((media) => media.path === path) ?? record.referencedImages[index]),
    path,
  }))
}

export default function RerunEditor({
  record,
  detail,
  settings,
  run,
}: {
  record: Trace
  detail: TaskDetail
  settings: Settings
  run: (input: RerunInput) => Promise<void>
}) {
  const defaultImage = record.kind === 'qwen_image' || record.kind === 'local'
  const ds = record.kind === 'deepseek_llm'
  const initial = ds
    ? record.systemTemplate
    : record.kind === 'codex_cli'
      ? record.toolArgsPrompt
      : record.compiledPrompt!
  const [prompt, setPrompt] = useState(initial)
  const [kind, setKind] = useState<CallKind>(ds ? 'deepseek_llm' : record.kind === 'gpt_image' ? 'gpt_image' : 'codex_cli')
  const [model, setModel] = useState(defaultImage || record.model === 'Codex CLI' ? settings.codex.model : record.model)
  const [params, setParams] = useState<Params>(
    ds ? { reasoning_effort: settings.script.reasoning_effort, max_tokens: settings.script.max_tokens, ...record.params } : defaultImage ? { effort: settings.codex.effort } : record.params,
  )
  const [skill, setSkill] = useState(ds ? record.systemSkill : '')
  const [payload, setPayload] = useState(ds ? JSON.stringify(record.rerunPayload ?? record.userPayload, null, 2) : '')
  const [inputs, setInputs] = useState(() => record.kind === 'local'
    ? (record.referencedImages ?? []).filter(ref => ref.url)
    : attachments(record))
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const downstream = relatedNodes(detail, record.nodeId, 'down')
  const pool = detail.assets
    .filter((a) => a.media.url && a.asset_id !== record.nodeId && !downstream.has(a.asset_id))
    .map((a) => a.media)
  const limit = kind === 'codex_cli' ? 5 : settings.gpt.max_reference_images
  function engine(next: 'codex_cli' | 'gpt_image') {
    setKind(next)
    if (next === 'codex_cli') {
      setModel(settings.codex.model)
      setParams({ effort: settings.codex.effort })
    } else {
      const g = settings.gpt
      setModel(g.model)
      setParams({ size: g.native_width + 'x' + g.native_height, quality: g.quality, complexity: g.complexity })
    }
  }
  async function submit(event: React.FormEvent) {
    event.preventDefault()
    setError('')
    let userPayload: unknown = {}
    if (ds) {
      try {
        userPayload = JSON.parse(payload)
      } catch {
        setError('User Payload 需要是有效的 JSON。')
        return
      }
    }
    setBusy(true)
    try {
      await run({ kind, model, prompt, params, systemSkill: skill, userPayload, attachments: inputs })
    } catch (e) {
      setError(String(e))
      setBusy(false)
    }
  }
  return (
    <form className="rerun-form" onSubmit={submit}>
      <p className="notice">仅重跑当前节点。新产物写入独立版本目录，采用后更新制作包。</p>
      <div className="form-grid">
        {!ds && (
          <Field wide label="图像引擎">
            <select value={kind} onChange={(e) => engine(e.target.value as 'codex_cli' | 'gpt_image')}>
              <option value="codex_cli">Codex CLI</option>
              <option value="gpt_image">GPT Image API</option>
            </select>
          </Field>
        )}
        <Field wide label="单次模型">
          <input className="mono" required value={model} onChange={(e) => setModel(e.target.value)} />
        </Field>
        {ds ? (
          <>
            <Choice
              label="推理强度"
              value={String(params.reasoning_effort)}
              options={['low', 'high', 'max']}
              change={(v) => setParams({ ...params, reasoning_effort: v })}
            />
            <Field label="温度 temperature">
              <input type="number" min={0} max={2} step="0.1" value={Number(params.temperature ?? 0.7)}
                onChange={e => setParams({ ...params, temperature: Number(e.target.value) })} />
            </Field>
            <Field label="最大输出 tokens">
              <input
                type="number"
                required
                min={1}
                value={Number(params.max_tokens) || ''}
                onChange={(e) => setParams({ ...params, max_tokens: Number(e.target.value) })}
              />
            </Field>
          </>
        ) : kind === 'codex_cli' ? (
          <Choice
            label="推理强度"
            value={String(params.effort)}
            options={['low', 'medium', 'high']}
            change={(effort) => setParams({ ...params, effort })}
          />
        ) : (
          <>
            <Choice
              label="画质"
              value={String(params.quality)}
              options={['auto', 'low', 'medium', 'high', 'xhigh', 'max']}
              change={(quality) => setParams({ ...params, quality })}
            />
            <Choice
              label="复杂度"
              value={String(params.complexity)}
              options={['low', 'medium', 'high']}
              change={(complexity) => setParams({ ...params, complexity })}
            />
            <Field label="图像尺寸">
              <input
                required
                value={String(params.size)}
                onChange={(e) => setParams({ ...params, size: e.target.value })}
              />
            </Field>
          </>
        )}
      </div>
      <Field label={ds ? '阶段 Prompt' : '图像 Prompt'}>
        <textarea required spellCheck={false} value={prompt} onChange={(e) => setPrompt(e.target.value)} />
      </Field>
      {ds ? (
        <>
          <details className="request-fold">
            <summary>编剧技能 · System</summary>
            <textarea aria-label="System Skill" value={skill} onChange={(e) => setSkill(e.target.value)} />
          </details>
          <details className="request-fold">
            <summary>User Payload JSON</summary>
            <textarea
              aria-label="User Payload JSON"
              value={payload}
              onChange={(e) => setPayload(e.target.value)}
            />
          </details>
        </>
      ) : (
        <>
          <h3 className="subheading">
            输入附件{' '}
            <small>
              {kind === 'codex_cli' && inputs.length > 5 ? inputs.length + ' 张 · 提交时自动拼板' : inputs.length + '/' + limit + ' · 拼板计作一张'}
            </small>
          </h3>
          <div className="attachment-list">
            {inputs.map((m, i) => (
              <div key={m.path}>
                <img src={m.thumbUrl ?? m.url} alt={m.label} title={m.relPath} /><PathCopy path={m.relPath} />
                <span>
                  {i + 1} · {m.label}
                </span>
                <button
                  type="button"
                  className="icon-button"
                  aria-label={'移除 ' + m.label}
                  onClick={() => setInputs(inputs.filter((_, ix) => ix !== i))}
                >
                  <X />
                </button>
              </div>
            ))}
          </div>
          <select
            aria-label="添加参考图"
            value=""
            disabled={inputs.length >= limit}
            onChange={(e) => setInputs([...inputs, pool.find((m) => m.url === e.target.value)!])}
          >
            <option value="">添加参考图…</option>
            {pool
              .filter((m) => !inputs.some((input) => input.url === m.url))
              .map((m) => (
                <option value={m.url} key={m.url}>
                  {m.label} · {m.assetIds[0]}
                </option>
              ))}
          </select>
        </>
      )}
      <details className="request-fold">
        <summary>受影响的下游节点 · {downstream.size}</summary>
        <div className="node-list">
          {downstream.size ? (
            [...downstream].map((id) => <code key={id}>{id}</code>)
          ) : (
            <small>当前节点没有下游产物。</small>
          )}
        </div>
      </details>
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
      <button type="submit" disabled={busy} className="btn primary full">
        {busy ? <LoaderCircle /> : <Play />}
        {busy ? '正在提交…' : '执行重跑并落盘'}
      </button>
    </form>
  )
}
