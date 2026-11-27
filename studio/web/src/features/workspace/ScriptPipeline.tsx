import { useState } from 'react'
import { ArrowUpRight, Check, ChevronDown, FileJson2, RotateCw } from 'lucide-react'
import { CodeBlock } from '../../components/CodeBlock'
import { currentRecord, sceneShots, statuses } from '../../data/selectors'
import type {
  DeepSeekCall,
  EpisodeArtifact,
  LocalArtifact,
  OpenRecord,
  Shot,
  StoryEvent,
  TaskDetail,
} from '../../types'

export function StoryText({ events, detail }: { events: StoryEvent[]; detail: TaskDetail }) {
  return (
    <div className="story-text">
      {events.map((e) => (
        <p key={e.id}>
          {e.action_zh || (
            <>
              <b>{detail.season!.characters.find((c) => c.id === e.speaker_id)?.name ?? e.speaker_id}</b>　
              {e.text_zh}
            </>
          )}
        </p>
      ))}
    </div>
  )
}

export function ShotFields({ shot, detail }: { shot: Shot; detail: TaskDetail }) {
  return (
    <div className="shot-detail">
      <StoryText events={shot.story_events} detail={detail} />
      <dl className="english-fields">
        {[
          ['画面', shot.visual_en],
          ['摄影', shot.camera_en],
          ['声音', shot.soundscape_en],
          ['首帧', shot.first_frame_prompt_en],
        ].map(([label, text]) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd>{text}</dd>
          </div>
        ))}
      </dl>
    </div>
  )
}

function Actions({
  id,
  editId = id,
  open,
  local = false,
}: {
  id: string
  editId?: string
  open: OpenRecord
  local?: boolean
}) {
  return (
    <div className="node-actions">
      <button onClick={() => open(id, local ? 'result' : 'request')}>
        <FileJson2 />
        {local ? '查看本地产物' : '查看完整调用'}
      </button>
      <button onClick={() => open(editId, 'edit')}>
        <RotateCw />
        {local ? '改上游 Prompt' : '改 Prompt 重跑'}
      </button>
    </div>
  )
}

export default function ScriptPipeline({
  episode,
  detail,
  open,
}: {
  episode: EpisodeArtifact
  detail: TaskDetail
  open: OpenRecord
}) {
  const [expanded, setExpanded] = useState(0)
  const id = episode.id
  const steps = [
    { node: id + '_opening', code: 'P2a', title: '开场编剧', file: 'openings/' + id + '.json' },
    { node: id + '_plan', code: 'P2b', title: '分场规划', file: 'plans/' + id + '.json' },
    { node: episode.sceneIds[0], code: 'P3', title: '逐场分镜', file: 'scenes/' + id + '/' },
    { node: id + '_draft', code: '', title: '装配剧本', file: 'drafts/' + id + '.json' },
    { node: id + '_review', code: '', title: '校验与审阅', file: 'reviews/' + id + '_0.json' },
  ]
  const opening = currentRecord(detail, id + '_opening') as DeepSeekCall
  const plan = currentRecord(detail, id + '_plan') as DeepSeekCall
  const checks = currentRecord(detail, id + '_quality') as LocalArtifact
  const scenes = plan.responseJson.scenes as { id: string; location_id: string; events: StoryEvent[] }[]
  const failures = detail.records.filter((r) => r.episodeId === episode.id && r.status === 'failed')
  return (
    <div className="pipeline">
      {steps.map(({ node, code, title, file }, i) => {
        const record = currentRecord(detail, node)
        return (
          <section className={'pipeline-step ' + (expanded === i ? 'expanded' : '')} key={node}>
            <button
              className="step-toggle"
              onClick={() => setExpanded(expanded === i ? -1 : i)}
              aria-expanded={expanded === i}
            >
              <span className="step-check">
                <Check size={13} />
              </span>
              <span className="step-title">
                {code && <small>{code}</small>}
                {title}
              </span>
              <span className="step-file">{file}</span>
              <ChevronDown size={16} />
            </button>
            {expanded === i && (
              <div className="step-body">
                <Actions
                  id={record.id}
                  editId={record.kind === 'local' ? detail.activeVersions[record.upstream[0]] : record.id}
                  local={record.kind === 'local'}
                  open={open}
                />
                {i === 0 && (
                  <>
                    <h3>{episode.title} · 开场</h3>
                    <StoryText events={opening.responseJson.events as StoryEvent[]} detail={detail} />
                  </>
                )}
                {i === 1 &&
                  scenes.map((sc) => (
                    <details className="scene-fold" key={sc.id} open={sc === scenes[0]}>
                      <summary>
                        {sc.id}
                        <span>{detail.season!.locations.find((l) => l.id === sc.location_id)?.name}</span>
                      </summary>
                      <StoryText events={sc.events} detail={detail} />
                    </details>
                  ))}
                {i === 2 &&
                  episode.sceneIds.map((sid, ix) => {
                    const rec = currentRecord(detail, sid) as DeepSeekCall
                    const shots = sceneShots(detail, rec)
                    return (
                      <details key={sid} className="scene-fold" open={ix === 0}>
                        <summary>
                          {sid}
                          <span>
                            {shots.length} 镜 ·{' '}
                            {detail.season!.locations.find((l) => l.id === shots[0].location_id)?.name}
                          </span>
                        </summary>
                        <Actions id={rec.id} open={open} />
                        {shots.map((s) => (
                          <details className="shot-fold" key={s.id} open={shots.length === 1}>
                            <summary>
                              {s.id} · {s.duration}s
                            </summary>
                            <ShotFields shot={s} detail={detail} />
                          </details>
                        ))}
                      </details>
                    )
                  })}
                {i === 3 && (
                  <>
                    <CodeBlock title="script.md" value={episode.script} />
                    <CodeBlock
                      title="package.json"
                      value={{ title: episode.title, script: 'script.md', shots: episode.packageShots }}
                    />
                  </>
                )}
                {i === 4 && (
                  <>
                    {failures.map((r) => (
                      <button className="issue-row" key={r.id} onClick={() => open(r.id, 'result')}>
                        {statuses[r.status]} · v{r.version} · {r.error}
                        <ArrowUpRight size={15} />
                      </button>
                    ))}
                    {Object.entries(checks.contents).map(([file, value]) => (
                      <details className="scene-fold" key={file}>
                        <summary>{file}</summary>
                        <CodeBlock title={file} value={value} />
                      </details>
                    ))}
                  </>
                )}
              </div>
            )}
          </section>
        )
      })}
    </div>
  )
}
