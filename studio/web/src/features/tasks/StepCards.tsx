import { useState } from 'react'
import { ArrowUpRight, BookOpen, Flag, Images, Settings2 } from 'lucide-react'
import definitions from '../../../../steps.json'
import { states } from '../../components/Steps'
import type { ImageEngine, PromptTemplateFile, Settings, StepOverride, StepPlan, StepProgress } from '../../types'
import ModelFields, { Field } from '../settings/ModelFields'
import TaskPrompts from './TaskPrompts'

type Props = {
  plan: StepPlan; update: (patch: StepPlan) => void; settings: Settings; provider: ImageEngine
  files: PromptTemplateFile[]; prompts: Record<string, string>; changePrompts: (value: Record<string, string>) => void
  progress?: StepProgress[]; running?: boolean; open?: (step: number) => void
}

export default function StepCards({ plan, update, settings, provider, files, prompts, changePrompts, progress, running, open }: Props) {
  const [expanded, expand] = useState<number>()
  const { stepConfigs = {}, skippedSteps = [], pauseSteps = [] } = plan
  function configure(n: number, config: StepOverride) {
    const next = { ...stepConfigs }
    if (Object.keys(config).length) next[n] = config
    else delete next[n]
    update({ stepConfigs: next })
  }
  function toggleSkip(n: number) {
    const next = new Set(skippedSteps)
    if (next.has(n)) {
      for (let i = n < 8 ? n : 8; i <= n; i++) next.delete(i)
    } else {
      for (let i = n; i <= (n < 8 ? n : 11); i++) next.add(i)
    }
    update({ skippedSteps: [...next].sort((a,b) => a-b), pauseSteps: pauseSteps.filter(i => !next.has(i)) })
  }
  return <div className="step-plan">
    {pauseSteps.length > 0 && <button type="button" className="text-button" disabled={running} onClick={() => update({ pauseSteps: [] })}>清空暂停点 · 跑完全流程</button>}
    {[false, true].map(images => <section key={String(images)} className="plan-group">
      <header className="plan-heading">{images ? <Images size={18} /> : <BookOpen size={18} />}<h3>{images ? 'Image 图像阶段' : 'Script 剧本阶段'}</h3>
        <small>{images ? 'Step 8–11' : 'Step 1–7'}</small></header>
      {!images && <details className="plan-skill"><summary>通用编剧规则 · SKILL.md</summary><fieldset disabled={running}>
        <TaskPrompts files={files.filter(f => f.path.endsWith('/SKILL.md'))} overrides={prompts} change={changePrompts} /></fieldset></details>}
      {definitions.map((step, i) => {
        const n = i + 1
        if ((n > 7) !== images) return null
        const override = stepConfigs[n] ?? {}
        const engine = override.provider ?? provider
        const group = images ? engine : 'script'
        const effective = { ...settings, [group]: { ...settings[group], ...override } }
        const baseline = settings[group]
        const paused = pauseSteps.includes(n), skipped = skippedSteps.includes(n)
        const row = progress?.find(s => s.number === n)
        const state = skipped ? '已跳过' : row ? states[row.status === 'skipped' ? 'pending' : row.status] : paused ? '暂停点' : '将执行'
        const count = step.templates.filter(path => path in (override.prompts ?? {}) || path in prompts).length
        const config = effective[group]
        const model = n === 7 ? '本地 H3 编译' : config.model
        const details = n === 7 ? '' : !images ? [effective.script.reasoning_effort, effective.script.max_tokens + ' tokens',
          '并发 ' + effective.script.concurrency, ...(override.temperature === undefined ? [] : ['T ' + override.temperature])].join(' · ') :
          engine === 'codex' ? 'Codex CLI · ' + [effective.codex.effort, effective.codex.jobs_per_worker + '/worker', '并发 ' + effective.codex.max_active_jobs].join(' · ') :
          'GPT Image · ' + [effective.gpt.quality, effective.gpt.complexity, effective.gpt.native_width + '×' + effective.gpt.native_height, effective.gpt.images_per_minute + '/min'].join(' · ')
        const secs = row?.elapsedSeconds
        return <article key={n} className={'plan-step' + (skipped ? ' is-skipped' : '')}>
          <div className="plan-row"><div className="plan-identity"><small>STEP {String(n).padStart(2,'0')}</small>
            {open ? <button type="button" className="step-link" onClick={() => open(n)}>{step.name} <ArrowUpRight size={13} /></button> : <strong>{step.name}</strong>}
            <span>{step.output}</span></div>
            <div className="plan-state"><b className={'tag ' + (skipped ? 'skipped' : row?.status ?? '')}>{state}</b>
              {row && <small>{row.done}/{row.total} · {secs == null ? '—' : Math.round(secs) + ' 秒'}</small>}</div></div>
          <div className="step-settings"><code>{model}</code><small>{details}</small><small>{count ? count + ' 项 Prompt 覆盖' : '继承 Prompt'}</small></div>
          <div className="plan-actions">
            <button className="text-button" type="button" aria-expanded={expanded === n} onClick={() => expand(expanded === n ? undefined : n)}><Settings2 size={14} />{expanded === n ? '收起配置' : '配置本步'}</button>
            <button className={'text-button' + (paused ? ' marked' : '')} type="button" aria-pressed={paused} disabled={running || skipped}
              onClick={() => update({ pauseSteps: paused ? pauseSteps.filter(v => v !== n) : [...pauseSteps, n].sort((a,b) => a-b) })}><Flag size={13} />{paused ? '已设暂停点' : '执行到此暂停'}</button>
            {(n === 6 || images) && <button type="button" className="text-button" disabled={running} title={images ? '跳过此层会同时跳过后续层，启用会同时启用前置层' : '启用后生成 LLM 审阅报告'} onClick={() => toggleSkip(n)}>{skipped ? '启用本步' : '跳过本步'}</button>}
          </div>
          {expanded === n && <fieldset className="step-editor" disabled={running}>
            {images && <Field label="此步图像引擎"><select value={engine} onChange={e => {
              const chosen = e.target.value as ImageEngine
              configure(n, { ...(override.prompts && {prompts: override.prompts}), ...(chosen !== provider && {provider: chosen}) })
            }}><option value="codex">Codex CLI</option><option value="gpt">GPT Image API</option></select></Field>}
            {n !== 7 && <ModelFields taskLevel stepLevel group={group} settings={effective} update={next => {
              const diff = Object.fromEntries(Object.entries(next[group]).filter(([key, val]) => key in baseline && val !== baseline[key as keyof typeof baseline]))
              configure(n, { ...diff, ...(override.provider && {provider: engine}), ...(override.prompts && {prompts: override.prompts}),
                ...(override.temperature !== undefined && {temperature: override.temperature}) })
            }} />}
            {n < 7 && <Field label="温度 temperature"><input type="number" min="0" max="2" step=".05" placeholder="使用阶段默认值" value={override.temperature ?? ''}
              onChange={e => { const next = {...override}; if (e.target.value === '') delete next.temperature; else next.temperature = Number(e.target.value); configure(n,next) }} /></Field>}
            <TaskPrompts files={files.filter(f => step.templates.includes(f.path)).map(f => ({...f, content: prompts[f.path] ?? f.content}))}
              overrides={override.prompts ?? {}} change={v => { const next = {...override}; if (Object.keys(v).length) next.prompts=v; else delete next.prompts; configure(n,next) }} />
            {Object.keys(override).length > 0 && <button type="button" className="text-button" onClick={() => configure(n,{})}>清除此步覆盖</button>}
          </fieldset>}
        </article>
      })}
    </section>)}
  </div>
}
