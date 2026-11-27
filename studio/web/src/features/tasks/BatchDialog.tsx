import { useState } from 'react'
import { BookOpen, FolderOpen, Images, Play } from 'lucide-react'
import { Dialog } from '../../components/Dialog'
import ModelFields, { Field } from '../settings/ModelFields'
import type { BatchInput, ImageEngine, Settings } from '../../types'

export default function BatchDialog({
  settings,
  onClose,
  start,
}: {
  settings: Settings
  onClose: () => void
  start: (batch: BatchInput) => Promise<void>
}) {
  const [input, setInput] = useState<BatchInput>({
    title: '',
    sourceFile: '',
    scope: 'window',
    chapterFirst: 1,
    chapterLast: 10,
    seasonNumber: 1,
    episodeCount: 6,
    episodeMinutes: 2,
    imageProvider: 'codex',
    episodes: '',
    settings,
  })
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  function set<K extends keyof BatchInput>(key: K, value: BatchInput[K]) {
    setInput({ ...input, [key]: value })
  }
  return (
    <Dialog title="新建批量任务" onClose={onClose} className="batch-dialog">
      <form
        onSubmit={async (e) => {
          e.preventDefault()
          setBusy(true)
          try {
            await start(input)
          } catch (error) {
            setError((error as Error).message)
            setBusy(false)
          }
        }}
      >
        <div className="dialog-scroll">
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
                <label className="btn">
                  <FolderOpen />
                  选择文件
                  <input
                    type="file"
                    accept=".txt,.md,text/plain"
                    onChange={async (e) => {
                      const f = e.target.files?.[0]
                      if (f) {
                        const sourceText = await f.text()
                        setInput(current => ({ ...current, sourceFile: f.name, sourceText }))
                      }
                    }}
                  />
                </label>
              </div>
            </div>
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
            <Field label="目标集数">
              <input
                required
                type="number"
                min={1}
                value={input.episodeCount || ''}
                onChange={(e) => set('episodeCount', Number(e.target.value))}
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
          </div>
          <details className="form-section">
            <summary>
              <BookOpen size={17} />
              剧本参数 <small>DeepSeek v4.1</small>
            </summary>
            <ModelFields settings={input.settings} update={(v) => set('settings', v)} group="script" />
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
                placeholder="全部集数，或 ep01-ep02"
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
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
        </div>
        <footer className="dialog-footer">
          <small>任务将在本机后台执行</small>
          <button type="button" className="btn" onClick={onClose}>
            取消
          </button>
          <button className="btn primary" disabled={busy}>
            <Play />
            启动批量任务
          </button>
        </footer>
      </form>
    </Dialog>
  )
}
