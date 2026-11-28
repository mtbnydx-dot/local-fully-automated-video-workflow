import { ArrowRight, ArrowUpRight, BookOpen, Boxes, MapPin, Users } from 'lucide-react'
import type { OpenRecord, TaskDetail } from '../../types'
import PathCopy from '../../components/PathCopy'
import { CodeBlock } from '../../components/CodeBlock'

export default function SeasonOverview({
  detail,
  selectEpisode,
  open,
}: {
  detail: TaskDetail
  selectEpisode: (id: string) => void
  open: OpenRecord
}) {
  const season = detail.season!
  return (
    <div className="season-overview">
      <section className="panel season-brief" title={season.paths?.season}>
        {detail.task.covers[0] && (
          <img className="season-cover" src={detail.task.covers[0]} alt={season.title + ' 首帧'} title={detail.task.coverMedia?.[0]?.relPath} />
        )}
        <div>
          <header className="section-title">
            <BookOpen />
            <h2>季级设定</h2><PathCopy path={season.paths?.season} />
            {detail.activeVersions.season && (
              <button className="text-button" onClick={() => open(detail.activeVersions.season)}>
                查看规划调用
                <ArrowUpRight />
              </button>
            )}
          </header>
          <p className="season-logline">{season.logline}</p>
          <PathCopy path={detail.task.coverMedia?.[0]?.relPath} />
          <h4>视觉风格</h4>
          <p className="style-text">{season.render_style_en || season.style_en}</p>
        </div>
      </section>
      <section className="panel section-pad">
        <header className="section-title">
          <Users />
          <h2>人物档案</h2>
          <small>{season.characters.length} 人</small>
        </header>
        <div className="cast-grid">
          {season.characters.map((c) => {
            const asset = detail.assets.find(
              (a) => a.purpose === 'character_identity' && a.asset_id === 'identity-' + c.id,
            )
            return (
              <details className="cast-card" key={c.id} title={asset?.relPath || detail.task.relPath}>
                <summary>
                  {asset?.media.url ? (
                    <img loading="lazy" src={asset.media.thumbUrl ?? asset.media.url} title={asset.relPath} alt="" />
                  ) : (
                    <span className="initial">{(c.name || c.id)[0]}</span>
                  )}
                  <span>
                    <b>{c.name}</b>
                    <small>{c.wardrobes?.length ?? 0} 套服装</small>
                  </span>
                </summary>
                <div className="cast-bio">
                  <PathCopy path={asset?.relPath} show />
                  {c.dramatic_profile_zh && <p>{c.dramatic_profile_zh}</p>}
                  <h4>外貌</h4>
                  <p>{c.appearance_en}</p>
                  <h4>声线</h4>
                  <p>{c.voice_en}</p>
                  <h4>服装</h4>
                  {(c.wardrobes ?? []).map((w) => (
                    <p key={w.id}>
                      <b>{w.id}</b> · {w.description_en}
                    </p>
                  ))}
                </div>
              </details>
            )
          })}
        </div>
      </section>
      <div className="season-catalog">
        {[
          { title: '固定场景', icon: MapPin, entries: season.locations ?? [] },
          { title: '关键道具', icon: Boxes, entries: season.props ?? [] },
        ].map(({ title, icon: Icon, entries }) => (
          <details className="panel section-pad" key={title}>
            <summary>
              <Icon size={18} />
              {title}
              <small>{entries.length}</small>
            </summary>
            <dl>
              {entries.map((item) => (
                <div key={item.id} title={season.paths?.season}>
                  <dt>{item.name}<PathCopy path={season.paths?.season} /></dt>
                  <dd>{item.description_en}</dd>
                </div>
              ))}
            </dl>
          </details>
        ))}
      </div>
      <section className="panel">
        <header className="section-title section-pad">
          <h2>分集大纲</h2>
          <small>{season.episodes.length} 集</small>
        </header>
        <div className="table-scroll">
          <table className="outline-table">
            <thead>
              <tr>
                <th>集数</th>
                <th>集名 / 开场钩子</th>
                <th>大纲</th>
              </tr>
            </thead>
            <tbody>
              {season.episodes.map((ep) => (
                <tr key={ep.id} title={season.paths?.season}>
                  <td className="mono">{ep.id}</td>
                  <td>
                    <b>{ep.title}</b>
                    <p>{ep.hook}</p>
                  </td>
                  <td>
                    <details>
                      <summary>展开大纲</summary><PathCopy path={season.paths?.season} />
                      <p>{ep.summary}</p>
                      <h4>起止状态</h4>
                      <p>
                        {ep.start_state} → {ep.end_state}
                      </p>
                      <h4>集尾悬念</h4>
                      <p>{ep.cliffhanger}</p>
                      {ep.source_ranges && (
                        <p>原文段落　{ep.source_ranges.map((pair) => pair.join('–')).join('、')}</p>
                      )}
                    </details>
                    {detail.episodes.some((e) => e.id === ep.id) && (
                      <button className="text-button" onClick={() => selectEpisode(ep.id)}>
                        进入本集
                        <ArrowRight />
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      <details className="panel section-pad source-docs">
        <summary>季级原始文件</summary>
        {Object.entries({ bible: season.season_bible, quality: season.quality, scope: season.scope }).map(([key, value]) =>
          season.paths?.[key] && <div key={key} title={season.paths[key]}><PathCopy path={season.paths[key]} show /><CodeBlock title={season.paths[key].split('/').pop()!} value={value} /></div>)}
      </details>
    </div>
  )
}
