import { useEffect, useState } from 'react'
import { FolderOpen, Play, Plug, X } from 'lucide-react'
import { request } from '../../data/httpProvider'
import ServerFiles, { imageSuffixes } from '../../components/ServerFiles'
import { CodeBlock } from '../../components/CodeBlock'
import { ImagePreview } from '../../components/Media'
import PathCopy from '../../components/PathCopy'
import type { MediaRef, PromptTemplateFile, Settings } from '../../types'
import { Field } from './ModelFields'

interface TrialResult {
  text?: string; image?: MediaRef; usage?: object; reasoningChars?: number; elapsedSeconds: number
  requestId?: string; error?: string; log?: string; command?: string; relPath?: string
}
interface CodexStatus { available: boolean; version?: string; loggedIn: boolean; message: string }

export default function TrialPanel({ group, settings, files }: { group: keyof Settings; settings: Settings; files: PromptTemplateFile[] }) {
  const [expanded, setExpanded] = useState(false)
  const [prompt, setPrompt] = useState('')
  const [system, setSystem] = useState('')
  const [temperature, setTemperature] = useState(0.7)
  const [refs, setRefs] = useState<string[]>([])
  const [picker, setPicker] = useState(false)
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState<TrialResult>()
  const [check, setCheck] = useState('')
  const [error, setError] = useState('')
  useEffect(() => {
    if (!expanded) return
    let active = true
    request<TrialResult | null>('dry-run/last?provider=' + group).then(last => {
      if (active && last) setResult(last)
    }).catch(e => { if (active) setError(e.message) })
    return () => { active = false }
  }, [expanded, group])
  const script = group === 'script'
  async function run() {
    setBusy(true)
    setResult(undefined)
    setError('')
    try {
      const { codex, gpt } = settings
      const body = script ? { model: settings.script.model, reasoning_effort: settings.script.reasoning_effort, max_tokens: settings.script.max_tokens, temperature, system, user: prompt } :
        { provider: group, model: settings[group].model, prompt, references: refs,
          ...(group === 'codex' ? { effort: codex.effort } : { quality: gpt.quality, complexity: gpt.complexity, size: gpt.native_width + 'x' + gpt.native_height }) }
      setResult(await request<TrialResult>('dry-run/' + (script ? 'script' : 'image'), 'POST', body))
    } catch (e) { setError((e as Error).message) }
    finally { setBusy(false) }
  }
  return <details className="trial-panel" onToggle={e => setExpanded(e.currentTarget.open)}><summary><Play size={15} /> Dry Run · 独立试跑</summary>
    <p className="muted">使用上方当前参数，结果归档到 runs/studio/_dry_run/。</p>
    {group === 'codex' && <><button type="button" className="btn small" onClick={async () => {
      setCheck('检查中…')
      try {
        const s = await request<CodexStatus>('dry-run/codex/check', 'POST')
        setCheck([s.version, s.loggedIn ? '已登录' : '未登录', s.message].filter(Boolean).join(' · '))
      } catch (e) { setCheck((e as Error).message) }
    }}><Plug /> 检查 CLI 与登录</button>{check && <p role="status" className="notice">{check}</p>}</>}
    {script && <>
      <Field label="温度 temperature"><input type="number" min="0" max="2" step="0.1" value={temperature} onChange={e => setTemperature(+e.target.value)} /></Field>
      <Field label="载入 System 模板"><select defaultValue="" onChange={e => setSystem(files.find(f => f.path === e.target.value)?.content ?? '')}>
        <option value="">空白 / 自定义</option>{files.filter(f => f.path.startsWith('prompt/script/')).map(f => <option key={f.path}>{f.path}</option>)}</select></Field>
      <Field label="System Prompt"><textarea rows={3} value={system} onChange={e => setSystem(e.target.value)} /></Field>
    </>}
    <Field label={script ? 'User Prompt · 文本或 JSON' : '图像 Prompt'}><textarea rows={4} value={prompt} onChange={e => setPrompt(e.target.value)} /></Field>
    {!script && <><button type="button" className="btn small" onClick={() => setPicker(true)}><FolderOpen /> 添加服务器参考图</button>
      {refs.map(ref => <div className="trial-ref" key={ref}><PathCopy path={ref} show />
        <button type="button" className="icon-button" aria-label={'移除 ' + ref} onClick={() => setRefs(refs.filter(f => f !== ref))}><X /></button></div>)}</>}
    <button className="btn primary" type="button" disabled={busy || !prompt.trim()} onClick={run}><Play />{busy ? '试跑中…' : '开始独立试跑'}</button>
    {error && <pre className="error">{error}</pre>}
    {result && <div className="trial-result"><b>{result.error ? '试跑失败' : '试跑完成'} · {result.elapsedSeconds}s</b>
      <PathCopy path={result.relPath} show />
      {result.error && <CodeBlock title="引擎错误" value={result.error} />}
      {result.text !== undefined && <CodeBlock title="模型回复" value={result.text} />}
      {result.image && <ImagePreview image={result.image} />}
      {result.requestId && <p>Request ID · {result.requestId}</p>}
      {result.reasoningChars !== undefined && <p>思考字符 · {result.reasoningChars}</p>}
      {result.usage && <CodeBlock title="Token 用量" value={result.usage} />}
      {result.command && <CodeBlock title="worker 命令" value={result.command} />}
      {result.log && <CodeBlock title="worker 日志" value={result.log} />}
    </div>}
    {picker && <ServerFiles title="选择服务器参考图" suffixes={imageSuffixes} close={() => setPicker(false)} select={p => setRefs([...new Set([...refs, p])])} />}
  </details>
}
