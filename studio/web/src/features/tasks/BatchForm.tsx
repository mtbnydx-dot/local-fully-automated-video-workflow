import { useState } from 'react'
import { BookOpen, FolderOpen, Images, Play } from 'lucide-react'
import ServerFiles, { textSuffixes } from '../../components/ServerFiles'
import { request } from '../../data/httpProvider'
import StepCards from './StepCards'
import NovelPreview from './NovelPreview'
import ModelFields, { Field } from '../settings/ModelFields'
import type { BatchInput, ImageEngine, PromptTemplateFile, Settings } from '../../types'

export default function BatchForm({
  settings,
  files,
  start,
}: {
  settings: Settings
  files: PromptTemplateFile[]
  start: (batch: BatchInput) => Promise<void>
}) {
  const stop = ['reading','season','openings','plans','drafts','review','exported'].indexOf(settings.script.stop_after) + 1
  const [input, setInput] = useState<BatchInput>({
    title: '',
    sourceFile: '', notes: '', prompts: {},
    stepConfigs: {}, pauseSteps: stop ? [stop] : [], skippedSteps: settings.script.long_review === 'off' ? [6] : [],
    scope: 'window',
    chapterFirst: 1,
    chapterLast: 10,
    seasonNumber: 1,
    episodeCount: null,
    scriptEpisodes: '',
    episodeMinutes: 2,
    imageProvider: 'codex',
    episodes: '',
    settings,
  })
  const [picker, setPicker] = useState<'source' | 'notes' | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  function set<K extends keyof BatchInput>(key: K, value: BatchInput[K]) {
    setInput({ ...input, [key]: value })
  }
  return (
    <section className="panel batch-form">
      <h2>新建制作任务</h2>
      <form
        onSubmit={async (e) => {
          e.preventDefault()
          setError('')
          setBusy(true)
          try {
            await start(input)
          } catch (error) {
            setError((error as Error).message)
          } finally { setBusy(false) }
        }}
      >
        <div>
          <div className="form-grid">
            <Field label="剧名" wide>
              <input
                autoFocus
                required
                placeholder="输入剧名"
                value={input.title}
                onChange={(e) => set('title', e.target.value)}
              />
            </Field>
            <div className="field wide">
              <label htmlFor="source-path">原著文本</label>
              <div className="source-path">
                <input
                  id="source-path"
                  required
                  value={input.sourceFile}
                  onChange={(e) => setInput({ ...input, sourceFile: e.target.value, sourceText: undefined })}
                  placeholder="materials/原著.txt"
                />
                <button type="button" className="btn" onClick={() => setPicker('source')}><FolderOpen /> 服务器选取</button>
              </div>
            </div>
            {input.sourceFile.trim() && <NovelPreview key={input.sourceFile} input={input}
              select={patch => setInput(current => ({ ...current, ...patch }))} />}
            <Field label="改编指导 · Notes" wide>
              <textarea rows={4} value={input.notes} onChange={e => set('notes', e.target.value)} placeholder="人物、节奏、改写方向…" />
            </Field>
            <button type="button" className="text-button" onClick={() => setPicker('notes')}><FolderOpen size={15} /> 从服务器载入 Notes</button>
            <Field label="原著范围" wide>
              <select value={input.scope} onChange={(e) => set('scope', e.target.value as BatchInput['scope'])}>
                <option value="window">默认单窗</option>
                <option value="chapters">指定章节范围</option>
                <option value="book">全书第 N 季</option>
              </select>
            </Field>
            {input.scope === 'chapters' && (
              <>
                <Field label="起始章">
                  <input
                    required
                    type="number"
                    min={1}
                    value={input.chapterFirst}
                    onChange={(e) => set('chapterFirst', Number(e.target.value))}
                  />
                </Field>
                <Field label="结束章">
                  <input
                    required
                    type="number"
                    min={input.chapterFirst}
                    value={input.chapterLast}
                    onChange={(e) => set('chapterLast', Number(e.target.value))}
                  />
                </Field>
              </>
            )}
            {input.scope === 'book' && (
              <Field label="季数">
                <input
                  required
                  type="number"
                  min={1}
                  value={input.seasonNumber}
                  onChange={(e) => set('seasonNumber', Number(e.target.value))}
                />
              </Field>
            )}
            <Field label="整季目标集数">
              <input
                type="number"
                min={1}
                placeholder="留空由模型分集"
                value={input.episodeCount || ''}
                onChange={(e) => set('episodeCount', e.target.value ? Number(e.target.value) : null)}
              />
            </Field>
            <Field label="单集时长（分钟）">
              <input
                required
                type="number"
                min={0.1}
                step="any"
                value={input.episodeMinutes || ''}
                onChange={(e) => set('episodeMinutes', Number(e.target.value))}
              />
            </Field>
            <Field label="剧本制作集数范围" wide>
              <input placeholder="全部集数，或 ep01-ep10,ep15" value={input.scriptEpisodes ?? ''}
                onChange={e => set('scriptEpisodes', e.target.value)} />
            </Field>
          </div>
          <details className="form-section">
            <summary>
              <BookOpen size={17} />
              剧本参数 <small>DeepSeek v4.1</small>
            </summary>
            <ModelFields settings={input.settings} update={(v) => set('settings', v)} group="script" taskLevel />
          </details>
          <section className="form-section">
            <h3>
              <Images size={17} />
              图像引擎
            </h3>
            <div className="segment engine-select">
              {(['codex', 'gpt'] as const).map((id) => (
                <button
                  type="button"
                  className={input.imageProvider === id ? 'selected' : ''}
                  key={id}
                  onClick={() => set('imageProvider', id as ImageEngine)}
                >
                  {id === 'codex' ? 'Codex CLI · 主引擎' : 'GPT Image API · 备用'}
                </button>
              ))}
            </div>
            <Field label="生图集数范围">
              <input
                placeholder="全部已导出剧集，或 ep01-ep10,ep15"
                value={input.episodes}
                onChange={(e) => set('episodes', e.target.value)}
              />
            </Field>
            <details className="form-section">
              <summary>
                引擎参数 <small>{input.settings[input.imageProvider].model}</small>
              </summary>
              <ModelFields
                settings={input.settings}
                update={(v) => set('settings', v)}
                group={input.imageProvider}
              />
            </details>
          </section>
          <StepCards plan={input} update={patch => setInput(v => ({...v,...patch}))} settings={input.settings} provider={input.imageProvider}
            files={files} prompts={input.prompts ?? {}} changePrompts={v => set('prompts',v)} />
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
        </div>
        <footer className="dialog-footer">
          <small>在开发机后台执行</small>
          <button className="btn primary" disabled={busy}>
            <Play />
            启动批量任务
          </button>
        </footer>
      </form>
      {picker && <ServerFiles title={picker === 'source' ? '选择服务器原著' : '选择改编指导'} suffixes={textSuffixes} close={() => setPicker(null)}
        select={path => {
          if (picker === 'source') set('sourceFile', path)
          else request<{ text: string }>('fs/text?' + new URLSearchParams({ path })).then(r => setInput(v => ({ ...v, notes: r.text }))).catch(e => setError(e.message))
        }} />}
    </section>
  )
}
