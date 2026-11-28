import { CodeBlock } from '../../components/CodeBlock'
import type {
  EpisodeArtifact,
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
              <b>{detail.season?.characters.find((c) => c.id === e.speaker_id)?.name ?? e.speaker_id}</b>　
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

export default function ScriptPipeline({ step, episode, detail }: { step: number; episode: EpisodeArtifact; detail: TaskDetail }) {
  if (step === 3 && episode.opening?.events?.length)
    return <section className="panel section-pad"><h3>{episode.title} · 开场</h3><StoryText events={episode.opening.events} detail={detail} /></section>
  if (step === 4 && episode.plan?.scenes?.length)
    return <section className="panel section-pad">{episode.plan.scenes.map((scene, i) =>
      <details className="scene-fold" key={scene.id} open={i === 0}>
        <summary>{scene.id}<span>{detail.season?.locations?.find(l => l.id === scene.location_id)?.name}</span></summary>
        <StoryText events={scene.events ?? []} detail={detail} />
        {scene.beats && <CodeBlock title="剧情节拍" value={scene.beats} />}
      </details>)}</section>
  if (step === 5 && episode.shots.length)
    return <section className="panel section-pad">{episode.sceneIds.map((sid, i) =>
      <details className="scene-fold" key={sid} open={i === 0}><summary>{sid}</summary>
        {episode.shots.filter(s => s.scene_id === sid).map(s => <details className="shot-fold" key={s.id}>
          <summary>{s.id} · {s.duration}s</summary><ShotFields shot={s} detail={detail} /></details>)}
      </details>)}</section>
  return null
}
