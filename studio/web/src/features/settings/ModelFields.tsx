import type { ReactNode } from 'react'
import type { Settings } from '../../types'

export function Field({ label, children, wide = false }: { label: string; children: ReactNode; wide?: boolean }) {
  return (
    <label className={'field' + (wide ? ' wide' : '')}>
      <span>{label}</span>
      {children}
    </label>
  )
}

export function Choice({
  label,
  value,
  options,
  change,
}: {
  label: string
  value: string
  options: string[]
  change: (value: string) => void
}) {
  return (
    <Field label={label}>
      <select value={value} onChange={(e) => change(e.target.value)}>
        {options.map((option) => (
          <option key={option}>{option}</option>
        ))}
      </select>
    </Field>
  )
}

function NumberField({
  label,
  value,
  change,
  max,
}: {
  label: string
  value: number
  change: (value: number) => void
  max?: number
}) {
  return (
    <Field label={label}>
      <input
        type="number"
        min="1"
        max={max}
        required
        value={value || ''}
        onChange={(e) => change(Number(e.target.value))}
      />
    </Field>
  )
}

interface Props {
  settings: Settings
  update: (settings: Settings) => void
  stepLevel?: boolean
  taskLevel?: boolean
  group: keyof Settings
}
export default function ModelFields({ settings, update, group, taskLevel, stepLevel }: Props) {
  function set<K extends keyof Settings>(name: K, patch: Partial<Settings[K]>) {
    update({ ...settings, [name]: { ...settings[name], ...patch } })
  }
  const { script, codex, gpt } = settings
  return (
    <div className="form-grid">
      <Field label="模型名称" wide>
        <input
          className="mono"
          required
          value={settings[group].model}
          onChange={(e) => set(group, { model: e.target.value })}
        />
      </Field>
      {group === 'script' && (
        <>
          <Choice
            label="推理强度"
            value={script.reasoning_effort}
            options={['low', 'high', 'max']}
            change={(reasoning_effort) => set('script', { reasoning_effort })}
          />
          <NumberField
            label="并发请求数"
            value={script.concurrency}
            change={(concurrency) => set('script', { concurrency })}
          />
          <NumberField
            label="最大输出 tokens"
            value={script.max_tokens}
            change={(max_tokens) => set('script', { max_tokens })}
          />
          {!taskLevel && <Field label="默认停止阶段">
            <select value={script.stop_after} onChange={(e) => set('script', { stop_after: e.target.value })}>
              {Object.entries({
                '': '完整流程',
                reading: '原著阅读',
                season: '整季规划',
                openings: '开场',
                plans: '分场规划',
                drafts: '分镜装配',
                review: '审阅',
              }).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </Field>}
          {!taskLevel && <Choice
            label="全剧审读"
            value={script.long_review}
            options={['off', 'report']}
            change={(long_review) => set('script', { long_review })}
          />}
        </>
      )}
      {group === 'codex' && (
        <>
          <Choice
            label="推理强度"
            value={codex.effort}
            options={['low', 'medium', 'high']}
            change={(effort) => set('codex', { effort })}
          />
          <NumberField
            label="每个 Worker 的任务数"
            value={codex.jobs_per_worker}
            max={5}
            change={(jobs_per_worker) => set('codex', { jobs_per_worker })}
          />
          <NumberField
            label="同时在途任务数"
            value={codex.max_active_jobs}
            change={(max_active_jobs) => set('codex', { max_active_jobs })}
          />
          {!stepLevel && <Field label="场景连续性">
            <span className="checkbox-line">
              <input
                type="checkbox"
                checked={codex.auto_scene_anchors}
                onChange={(e) => set('codex', { auto_scene_anchors: e.target.checked })}
              />{' '}
              自动场景锚帧
            </span>
          </Field>}
        </>
      )}
      {group === 'gpt' && (
        <>
          <Choice
            label="画质 quality"
            value={gpt.quality}
            options={['auto', 'low', 'medium', 'high', 'xhigh', 'max']}
            change={(quality) => set('gpt', { quality })}
          />
          <Choice
            label="画面复杂度"
            value={gpt.complexity}
            options={['low', 'medium', 'high']}
            change={(complexity) => set('gpt', { complexity })}
          />
          <NumberField
            label="原生宽度 px"
            value={gpt.native_width}
            change={(native_width) => set('gpt', { native_width })}
          />
          <NumberField
            label="原生高度 px"
            value={gpt.native_height}
            change={(native_height) => set('gpt', { native_height })}
          />
          <NumberField
            label="每分钟图像数"
            value={gpt.images_per_minute}
            change={(images_per_minute) => set('gpt', { images_per_minute })}
          />
          {!stepLevel && <NumberField
            label="最大参考图数"
            value={gpt.max_reference_images}
            max={16}
            change={(max_reference_images) => set('gpt', { max_reference_images })}
          />}
        </>
      )}
    </div>
  )
}
