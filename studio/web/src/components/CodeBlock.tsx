import { useState, type ReactNode } from 'react'
import { Braces, Check, Copy, FileCode2, ScanSearch, WrapText } from 'lucide-react'

function Highlight({ text, query }: { text: string; query: string }) {
  if (!query) return <>{text}</>
  const parts: ReactNode[] = []
  const lower = text.toLowerCase()
  let start = 0
  let index = lower.indexOf(query.toLowerCase())
  while (index !== -1) {
    parts.push(text.slice(start, index), <mark key={index}>{text.slice(index, index + query.length)}</mark>)
    start = index + query.length
    index = lower.indexOf(query.toLowerCase(), start)
  }
  return (
    <>
      {parts}
      {text.slice(start)}
    </>
  )
}

function JsonNode({
  name,
  value,
  query,
  root = false,
}: {
  name: string
  value: unknown
  query: string
  root?: boolean
}) {
  const [open, setOpen] = useState(root)
  const matches =
    query &&
    JSON.stringify({ [name]: value })
      .toLowerCase()
      .includes(query.toLowerCase())
  if (value === null || typeof value !== 'object') {
    return (
      <div className="json-line">
        <span className="json-key">
          <Highlight text={name} query={query} />
        </span>
        {'  '}
        <Highlight text={JSON.stringify(value)} query={query} />
      </div>
    )
  }
  const entries = Object.entries(value)
  const expanded = open || !!matches
  return (
    <div className="json-node">
      <button type="button" onClick={() => setOpen(!open)} aria-expanded={expanded}>
        <span>{expanded ? '▾' : '▸'}</span> {name}{' '}
        <em>{Array.isArray(value) ? '[' + entries.length + ']' : '{' + entries.length + '}'}</em>
      </button>
      {expanded && (
        <div className="json-children">
          {entries.map(([key, child]) => (
            <JsonNode key={key} name={key} value={child} query={query} />
          ))}
        </div>
      )}
    </div>
  )
}

export function CodeBlock({ title, value }: { title: string; value: unknown }) {
  const [search, setSearch] = useState(false)
  const [query, setQuery] = useState('')
  const [wrap, setWrap] = useState(true)
  const [tree, setTree] = useState(false)
  const [copied, setCopied] = useState(false)
  const text = typeof value === 'string' ? value : JSON.stringify(value, null, 2)
  const object = value !== null && typeof value === 'object'
  return (
    <section className="code-block">
      <div className="code-head">
        <span>
          <FileCode2 size={14} />
          {title}
        </span>
        <div className="code-actions">
          {object && (
            <button
              title="切换 JSON 树"
              aria-label="切换 JSON 树"
              aria-pressed={tree}
              onClick={() => setTree(!tree)}
            >
              <Braces />
            </button>
          )}
          <button
            title="搜索内容"
            aria-label="搜索内容"
            aria-pressed={search}
            onClick={() => {
              setSearch(!search)
              setQuery('')
            }}
          >
            <ScanSearch />
          </button>
          <button title="切换折行" aria-label="切换折行" aria-pressed={wrap} onClick={() => setWrap(!wrap)}>
            <WrapText />
          </button>
          <button
            title="复制全文"
            aria-label="复制全文"
            onClick={async () => {
              await navigator.clipboard.writeText(text)
              setCopied(true)
              setTimeout(() => setCopied(false), 1200)
            }}
          >
            {copied ? <Check /> : <Copy />}
          </button>
        </div>
      </div>
      {search && (
        <div className="code-search">
          <input
            autoFocus
            aria-label="检索关键词"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="检索关键词"
          />
          {query && <small>{text.toLowerCase().split(query.toLowerCase()).length - 1} 处</small>}
        </div>
      )}
      {object && tree ? (
        <div className={'code-scroll json-tree ' + (wrap ? 'wrap' : '')}>
          <JsonNode name="root" value={value} query={query} root />
        </div>
      ) : (
        <pre className={'code-scroll ' + (wrap ? 'wrap' : '')}>
          <Highlight text={text} query={query} />
        </pre>
      )}
    </section>
  )
}
