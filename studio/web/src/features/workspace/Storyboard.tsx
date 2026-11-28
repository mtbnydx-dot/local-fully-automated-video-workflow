import { RotateCw } from 'lucide-react'
import { CodeBlock } from '../../components/CodeBlock'
import PathCopy from '../../components/PathCopy'
import { MediaGallery } from '../../components/Media'
import { currentRecord } from '../../data/selectors'
import { StoryText } from './ScriptPipeline'
import type { EpisodeArtifact, OpenRecord, TaskDetail } from '../../types'

export default function Storyboard({
  detail,
  episode,
  open, rewrite,
}: {
  detail: TaskDetail
  episode: EpisodeArtifact
  rewrite: (shot?: string) => void
  open: OpenRecord
}) {
  return (
    <section className="panel storyboard">
      <header className="section-title">
        <h2>分镜图文对照</h2>
        <small>
          {episode.shotCount} 镜 · {episode.duration}s
        </small>
        <button className="btn small" onClick={() => rewrite()}>审核改写本集</button>
      </header>
      {episode.shots.map((shot) => {
        const pkg = episode.packageShots.find(p => p.id === shot.id)
        const first = detail.assets.find(a => a.episode_id === episode.id && a.shot_id === shot.id)
        const refs = first ? detail.assets.filter(a => first.reference_asset_ids.includes(a.asset_id)) : []
        const record = first && currentRecord(detail, first.asset_id)
        return (
          <article className="storyboard-row" key={shot.id} title={first?.relPath || episode.relPath}>
            <button className="story-frame" disabled={!record} onClick={() => record && open(record.id, 'result')}>
              {first?.media.url ? <img src={first.media.thumbUrl ?? first.media.url} alt={shot.id + ' 首帧'} loading="lazy" /> : '待生成首帧'}
            </button>
            <div className="storyboard-text">
              <header>
                <strong className="mono">{shot.id}</strong>
                <span className="tag">{shot.duration}s</span>
                <small>{shot.scene_id}</small><PathCopy path={first?.relPath || episode.relPath} />
                <button className="text-button" onClick={() => rewrite(shot.id)}>改写此镜</button>
                {record && <button className="btn small" onClick={() => open(record.id, 'edit')}>
                  <RotateCw />
                  重画
                </button>}
              </header>
              <StoryText events={shot.story_events} detail={detail} />
              <details className="inline-fold">
                <summary>编译后的 H3 Prompt</summary>
                <CodeBlock title="package.json · prompt" value={pkg?.prompt ?? '待导出'} />
              </details>
              <details className="inline-fold">
                <summary>绑定参考图 · {refs.length}</summary>
                <MediaGallery images={refs.map((a) => a.media)} />
              </details>
            </div>
          </article>
        )
      })}
    </section>
  )
}
