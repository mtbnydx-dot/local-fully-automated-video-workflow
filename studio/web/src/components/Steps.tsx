import type { StepProgress } from '../types'

export const stepNames = ['原著阅读', '整季规划', '开场编剧', '分场规划', '分镜与装配', '校验与审阅', '制作包导出', '共享基础素材', '派生共享素材', '场景锚帧', '跟随首帧']
const states = { done: '已完成', running: '运行中', paused: '已停靠', partial: '部分完成', pending: '待执行' }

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

export function StepOptions({ first = 1 }: { first?: number }) {
  return <>{stepNames.map((name, i) => i + 1 >= first &&
    <option key={name} value={i + 1}>{i === 10 ? '跑完全流程 · ' : ''}Step {i + 1} · {name}</option>)}</>
}
