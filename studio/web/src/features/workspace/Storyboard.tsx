import { RotateCw } from 'lucide-react'
import { CodeBlock } from '../../components/CodeBlock'
import { MediaGallery } from '../../components/Media'
import { currentImage, currentRecord } from '../../data/selectors'
import { StoryText } from './ScriptPipeline'
import type { EpisodeArtifact, OpenRecord, TaskDetail } from '../../types'

export default function Storyboard({
  detail,
  episode,
  open,
}: {
  detail: TaskDetail
  episode: EpisodeArtifact
  open: OpenRecord
}) {
  return (
    <section className="panel storyboard">
      <header className="section-title">
        <h2>分镜图文对照</h2>
        <small>
          {episode.shotCount} 镜 · {episode.duration}s
        </small>
      </header>
      {episode.shots.map((shot, index) => {
        const pkg = episode.packageShots[index]
        const [first, ...refs] = pkg.asset_bindings.map(
          (b) => detail.assets.find((a) => a.asset_id === b.asset_id)!,
        )
        const record = currentRecord(detail, first.asset_id)
        return (
          <article className="storyboard-row" key={shot.id}>
            <button className="story-frame" onClick={() => open(record.id, 'result')}>
              <img src={currentImage(detail, first).url} alt={shot.id + ' 首帧'} loading="lazy" />
            </button>
            <div className="storyboard-text">
              <header>
                <strong className="mono">{shot.id}</strong>
                <span className="tag">{shot.duration}s</span>
                <small>{shot.scene_id}</small>
                <button className="btn small" onClick={() => open(record.id, 'edit')}>
                  <RotateCw />
                  重画
                </button>
              </header>
              <StoryText events={shot.story_events} detail={detail} />
              <details className="inline-fold">
                <summary>编译后的 H3 Prompt</summary>
                <CodeBlock title="package.json · prompt" value={pkg.prompt} />
              </details>
              <details className="inline-fold">
                <summary>绑定参考图 · {refs.length}</summary>
                <MediaGallery images={refs.map((a) => currentImage(detail, a))} />
              </details>
            </div>
          </article>
        )
      })}
    </section>
  )
}
