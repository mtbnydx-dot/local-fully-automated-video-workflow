import type { StepProgress } from '../types'

import definitions from '../../../steps.json'
export const stepNames = definitions.map(s => s.name)
export const states = { skipped: '已跳过', failed: '失败', done: '已完成', running: '运行中', paused: '已停靠', partial: '部分完成', pending: '待执行' }

export function StepStrip({ steps = [], active, select }: { steps?: StepProgress[]; active?: number; select?: (n: number) => void }) {
  return <nav className="step-strip" aria-label="制作步骤">{stepNames.map((name, i) => {
    const n = i + 1
    const step = steps.find(s => s.number === n)
    const status = states[step?.status ?? 'pending']
    const content = <><small>{n < 8 ? 'SCRIPT' : 'IMAGE'} · {String(n).padStart(2, '0')}</small><strong>{name}</strong>
      <span>{status}{!!step?.total && ' · ' + step.done + '/' + step.total}</span></>
    const style = 'step-cell ' + (step?.status ?? 'pending') + (active === n ? ' selected' : '')
    return select ? <button type="button" className={style} key={n} aria-current={active === n ? 'step' : undefined}
      onClick={() => select(n)}>{content}</button> : <div className={style} key={n}>{content}</div>
  })}</nav>
}
