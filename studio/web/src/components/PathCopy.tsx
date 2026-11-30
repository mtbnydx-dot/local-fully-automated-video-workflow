import { useState } from 'react'
import { Check, Copy } from 'lucide-react'

export default function PathCopy({ path, show = false }: { path?: string; show?: boolean }) {
  const [copied, setCopied] = useState(false)
  if (!path) return null
  return <span className={'path-copy' + (show ? ' with-path' : '')} title={path}>
    {show && <code>{path}</code>}
    <button type="button" aria-label={'复制路径 ' + path} title={'复制路径 · ' + path}
      onClick={async e => {
        e.stopPropagation()
        await navigator.clipboard.writeText(path)
        setCopied(true)
        window.setTimeout(() => setCopied(false), 1200)
      }}>{copied ? <Check size={13} /> : <Copy size={13} />}</button>
  </span>
}
