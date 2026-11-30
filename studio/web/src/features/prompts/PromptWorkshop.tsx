import { useState } from 'react'
import { Braces, FileText, FolderOpen, RotateCcw, Save } from 'lucide-react'
import type { PromptTemplateFile } from '../../types'
import { DiffView } from '../../components/DiffView'

function Editor({
  file,
  save,
}: {
  file: PromptTemplateFile
  save: (path: string, content: string) => Promise<void>
}) {
  const [draft, setDraft] = useState(file.content)
  const [tab, setTab] = useState<'edit' | 'diff'>('edit')
  const variables = [...new Set(draft.match(/\{[a-zA-Z_][\w.]*\}/g) ?? [])]
  return (
    <section className="panel template-editor">
      <header>
        <span className="mono file-title">{file.path}</span>
        <div className="flex gap-2">
          <button className="btn" onClick={() => setDraft(file.original)}>
            <RotateCcw />
            重置
          </button>
          <button
            className="btn primary"
            disabled={draft === file.content}
            onClick={() => void save(file.path, draft)}
          >
            <Save />
            保存
          </button>
        </div>
      </header>
      <div className="tabs">
        <button className={tab === 'edit' ? 'active' : ''} onClick={() => setTab('edit')}>
          编辑模板
        </button>
        <button className={tab === 'diff' ? 'active' : ''} onClick={() => setTab('diff')}>
          修改前后 Diff
        </button>
      </div>
      {variables.length > 0 && (
        <div className="variables">
          <Braces size={15} />
          {variables.map((v) => (
            <button
              key={v}
              onClick={() => {
                setTab('edit')
                requestAnimationFrame(() => {
                  const field = document.querySelector<HTMLTextAreaElement>('#prompt-content')!
                  field.focus()
                  field.setSelectionRange(draft.indexOf(v), draft.indexOf(v) + v.length)
                })
              }}
            >
              {v}
            </button>
          ))}
        </div>
      )}
      {tab === 'edit' ? (
        <textarea
          id="prompt-content"
          aria-label="默认 Prompt 模板"
          spellCheck={false}
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
        />
      ) : (
        <DiffView
          before={draft === file.content ? file.original : file.content}
          after={draft}
          labels={draft === file.content ? ['仓库原版', '当前版本'] : ['保存版本', '编辑版本']}
        />
      )}
    </section>
  )
}

export default function PromptWorkshop({
  files,
  save,
}: {
  files: PromptTemplateFile[]
  save: (path: string, content: string) => Promise<void>
}) {
  const [path, setPath] = useState(files[0].path)
  return (
    <section className="page">
      <header className="page-heading">
        <div>
          <h1>Prompt 工坊</h1>
          <p>{files.length} 份默认模板 · 保存时备份旧版</p>
        </div>
      </header>
      <div className="workshop-grid">
        <aside className="panel template-tree">
          {['skills/', 'prompt/script/', 'prompt/image/'].map((prefix) => (
            <details key={prefix} open>
              <summary>
                <FolderOpen size={15} />
                {prefix === 'skills/' ? '编剧技能' : prefix}
              </summary>
              {files
                .filter((f) => f.path.startsWith(prefix))
                .map((file) => (
                  <button
                    key={file.path}
                    className={path === file.path ? 'active' : ''}
                    title={file.path}
                    onClick={() => setPath(file.path)}
                  >
                    <FileText size={14} />
                    <span>{file.path.split('/').pop()}</span>
                  </button>
                ))}
            </details>
          ))}
        </aside>
        <Editor key={path} file={files.find((f) => f.path === path)!} save={save} />
      </div>
    </section>
  )
}
