import { useEffect, useState } from 'react'
import { ChevronRight, File, Folder } from 'lucide-react'
import { request } from '../data/httpProvider'
import { Dialog } from './Dialog'

interface Entry { name: string; relPath: string; size: number; modified: string }
interface Listing { breadcrumbs: Entry[]; directories: Entry[]; files: Entry[] }
export const textSuffixes = '.txt,.md'
export const imageSuffixes = '.png,.jpg,.jpeg,.webp'

export default function ServerFiles({ title, suffixes, select, close }: {
  title: string; suffixes: string; select: (path: string) => void; close: () => void
}) {
  const [path, setPath] = useState('materials')
  const [list, setList] = useState<Listing>()
  const [error, setError] = useState('')
  useEffect(() => {
    let active = true
    setList(undefined)
    setError('')
    request<Listing>('fs?' + new URLSearchParams({ path, suffixes })).then(data => {
      if (active) setList(data)
    }).catch(e => { if (active) setError(e.message) })
    return () => { active = false }
  }, [path, suffixes])
  return <Dialog title={title} onClose={close} className="file-dialog">
    <div className="file-browser">
      <nav aria-label="服务器目录">{(list?.breadcrumbs ?? [{ name: '仓库根目录', relPath: '.' }]).map(c =>
        <button type="button" key={c.relPath} onClick={() => setPath(c.relPath)}>{c.name}<ChevronRight size={13} /></button>)}</nav>
      {error && <p className="error">{error}</p>}
      {!list && !error && <p className="muted">读取目录中…</p>}
      {list?.directories.map(d => <button type="button" className="file-entry" key={d.relPath} onClick={() => setPath(d.relPath)} title={d.relPath}>
        <Folder size={17} /><strong>{d.name}</strong><ChevronRight size={14} /></button>)}
      {list?.files.map(f => <button type="button" className="file-entry" key={f.relPath} title={f.relPath} onClick={() => { select(f.relPath); close() }}>
        <File size={16} /><strong>{f.name}</strong><small>{(f.size / 1024).toFixed(1)} KB · {new Date(f.modified).toLocaleDateString()}</small></button>)}
      {list && !list.files.length && !list.directories.length && <p className="empty">此目录没有匹配文件。</p>}
    </div>
  </Dialog>
}
