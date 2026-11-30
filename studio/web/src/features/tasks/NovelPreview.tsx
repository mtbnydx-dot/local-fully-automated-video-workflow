import { useEffect, useState } from 'react'
import { request } from '../../data/httpProvider'
import type { BatchInput } from '../../types'

interface Chapter { index: number; title: string; charCount: number; startParagraph: number; endParagraph: number }
interface Preview {
  totalChars: number; totalParagraphs: number; chapterCount: number; defaultWindowEndChapter: number
  defaultWindowChars: number; chapters: Chapter[]
}
interface Span { startChapter: number; endChapter: number; startParagraph: number; endParagraph: number; charCount: number }
interface Analysis {
  status: 'idle' | 'running' | 'complete' | 'failed'; error?: string
  seasons?: (Span & { seasonNumber: number; logline: string })[]
  chunks?: (Span & { summary: string })[]
}
type Selection = Pick<BatchInput, 'scope' | 'chapterFirst' | 'chapterLast' | 'seasonNumber'>
const chars = (n: number) => n >= 10000 ? (n / 10000).toFixed(1) + ' 万字' : n.toLocaleString() + ' 字'
const range = (span: Span) => span.startChapter === span.endChapter
  ? '第 ' + span.startChapter + ' 章' : '第 ' + span.startChapter + '–' + span.endChapter + ' 章'

export default function NovelPreview({ input, select }: { input: BatchInput; select: (value: Partial<Selection>) => void }) {
  const [info, setInfo] = useState<Preview>()
  const [analysis, setAnalysis] = useState<Analysis>()
  const [busy, setBusy] = useState(false)
  const [open, setOpen] = useState(false)
  const [chapter, setChapter] = useState(0)
  const [sample, setSample] = useState('')
  const [error, setError] = useState('')
  const path = input.sourceFile.trim()
  const maxTokens = input.stepConfigs?.[1]?.max_tokens ?? input.settings.script.max_tokens
  const query = new URLSearchParams({ path, max_tokens: String(maxTokens) }).toString()
  const analysisPath = 'fs/novel-analyze?' + new URLSearchParams({ path })

  useEffect(() => {
    let active = true
    const timer = setTimeout(() => {
      setError('')
      request<Preview>('fs/novel-preview?' + query)
        .then(v => { if (active) setInfo(v) }).catch(e => { if (active) { setInfo(undefined); setError(e.message) } })
    }, 150)
    return () => { active = false; clearTimeout(timer) }
  }, [query])

  useEffect(() => {
    if (!info) return
    let active = true
    request<Analysis>(analysisPath).then(v => { if (active) setAnalysis(v) }).catch(e => { if (active) setError(e.message) })
    return () => { active = false }
  }, [analysisPath, info])

  useEffect(() => {
    if (analysis?.status !== 'running') return
    let active = true
    const timer = setTimeout(() => {
      request<Analysis>(analysisPath).then(v => { if (active) setAnalysis(v) }).catch(e => { if (active) setError(e.message) })
    }, 2200)
    return () => { active = false; clearTimeout(timer) }
  }, [analysis, analysisPath])

  useEffect(() => {
    if (!chapter || !open) return
    let active = true
    setSample('')
    request<{ text: string }>('fs/novel-chapter?' + query + '&chapter=' + chapter)
      .then(v => { if (active) setSample(v.text) }).catch(e => { if (active) setError(e.message) })
    return () => { active = false }
  }, [chapter, query, open])

  async function analyze() {
    setBusy(true); setError('')
    try {
      setAnalysis(await request<Analysis>('fs/novel-analyze', 'POST', {
        path, model: input.stepConfigs?.[1]?.model ?? input.settings.script.model,
        reasoning_effort: input.stepConfigs?.[1]?.reasoning_effort ?? input.settings.script.reasoning_effort,
      }))
    } catch (e) { setError((e as Error).message) }
    finally { setBusy(false) }
  }
  const selected = info?.chapters.filter(c => c.index >= input.chapterFirst && c.index <= input.chapterLast) ?? []
  return <section className="field wide" aria-label="原著预览">
    {error && <p className="error" role="alert">{error}</p>}
    {info && <>
      <p className="notice"><strong>原著预览</strong>　{chars(info.totalChars)} · {info.chapterCount} 章 ·
        默认单窗约覆盖第 1–{info.defaultWindowEndChapter} 章（{chars(info.defaultWindowChars)}）</p>
      {input.scope === 'chapters' && <small>所选范围共 {selected.length} 章 / {chars(selected.reduce((n, c) => n + c.charCount, 0))}</small>}
      <details className="inline-fold" onToggle={e => setOpen(e.currentTarget.open)}><summary>章节目录与正文抽看</summary>
        {open && <div className="field"><select aria-label="章节目录" size={Math.min(info.chapterCount + 1, 8)}
          value={chapter} onChange={e => setChapter(Number(e.target.value))}>
          <option value={0} disabled>选择章节查看正文</option>
          {info.chapters.map(c => <option key={c.index} value={c.index}>{c.index} · {c.title} · {chars(c.charCount)}</option>)}
        </select>
          {chapter > 0 && <><div className="console-actions">
            <button type="button" className="btn small" onClick={() => select({ scope: 'chapters', chapterFirst: chapter,
              chapterLast: Math.min(info.chapterCount, Math.max(chapter, input.chapterLast)) })}>设为起始章</button>
            <button type="button" className="btn small" onClick={() => select({ scope: 'chapters', chapterLast: chapter,
              chapterFirst: Math.min(chapter, input.chapterFirst) })}>设为结束章</button>
          </div><pre className="trace-text">{sample || '正在读取正文…'}</pre></>}
        </div>}
      </details>
      {analysis && analysis.status !== 'complete' && <div className="console-actions">
        <button type="button" className="btn small" disabled={busy || analysis.status === 'running'} onClick={analyze}>
          {analysis.status === 'running' ? 'AI 正在梳理全书…' : 'AI 梳理情节与分季建议'}</button>
        {analysis.error && <span className="error">{analysis.error}</span>}
      </div>}
      {analysis?.status === 'complete' && <>
        <h3>AI 分季建议</h3>
        {analysis.seasons?.map(s => <article className="panel section-pad" key={s.seasonNumber}>
          <div className="heading-line"><b>第 {s.seasonNumber} 季</b><small>{range(s)} · {chars(s.charCount)}</small>
            <button type="button" className="btn small" onClick={() => select({ scope: 'book', seasonNumber: s.seasonNumber })}>选用此季</button></div>
          <p>{s.logline}</p></article>)}
        <details className="inline-fold"><summary>分块情节摘要 · {analysis.chunks?.length} 块</summary>
          {analysis.chunks?.map(c => <details key={c.startParagraph} className="inline-fold">
            <summary>{range(c)} · 段落 {c.startParagraph}–{c.endParagraph}</summary><pre className="trace-text">{c.summary}</pre></details>)}
        </details>
      </>}
    </>}
  </section>
}
