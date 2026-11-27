import { diffLines } from 'diff'

export function DiffView({
  before,
  after,
  labels = ['保存版本', '编辑版本'],
}: {
  before: string
  after: string
  labels?: [string, string]
}) {
  const changes = diffLines(before, after)
  const visible = changes.map((change) => {
    const lines = change.value.split('\n')
    if (change.added || change.removed || changes.length === 1 || lines.length < 10) return change
    return {
      ...change,
      value: [...lines.slice(0, 3), `··· ${lines.length - 6} 行相同 ···`, ...lines.slice(-3)].join('\n'),
    }
  })
  return (
    <div className="diff-view">
      {[0, 1].map((side) => (
        <div key={side}>
          <strong>{labels[side]}</strong>
          <pre>
            {visible.map((change, i) => {
              if ((side === 0 && change.added) || (side === 1 && change.removed)) return null
              return (
                <span className={change.added ? 'added' : change.removed ? 'removed' : ''} key={i}>
                  {change.value}
                </span>
              )
            })}
          </pre>
        </div>
      ))}
    </div>
  )
}
