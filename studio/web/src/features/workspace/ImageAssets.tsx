import { useState } from 'react'
import { GitBranch, Images } from 'lucide-react'
import { purposes, relatedNodes } from '../../data/selectors'
import PathCopy from '../../components/PathCopy'
import type { OpenRecord, TaskDetail } from '../../types'

export default function ImageAssets({
  detail,
  episode, step,
  open,
}: {
  detail: TaskDetail
  step: number
  episode?: string
  open: OpenRecord
}) {
  const [hover, setHover] = useState('')
  const [selected, setSelected] = useState('')
  const [filter, setFilter] = useState('全部')
  const node = hover || selected
  const up = node ? relatedNodes(detail, node, 'up') : new Set<string>()
  const down = node ? relatedNodes(detail, node, 'down') : new Set<string>()
  const frames = detail.assets.filter((a) => a.purpose === 'first_frame' && a.episode_id === episode)
  const used = new Set(frames.flatMap((a) => [...relatedNodes(detail, a.asset_id, 'up')]))
  const assets = detail.assets.filter(a => a.step === step && (step >= 10 ? a.episode_id === episode : !episode || !frames.length || used.has(a.asset_id)))
  const groups = [...new Set(assets.map(a => a.purpose))].map(key => ({
    name: purposes[key] || key, assets: assets.filter(a => a.purpose === key),
  }))
  return (
    <section className="assets-section">
      <header className="section-title">
        <Images />
        <h2>{episode ? '资产与首帧' : '全季共享图库'}</h2>
        <small>{assets.length} 张</small>
      </header>
      <div className="gallery-toolbar">
        <div className="segment">
          <button className={filter === '全部' ? 'selected' : ''} onClick={() => setFilter('全部')}>
            全部
          </button>
          {groups.map((g) => (
            <button key={g.name} className={filter === g.name ? 'selected' : ''} onClick={() => setFilter(g.name)}>
              {g.name}
            </button>
          ))}
        </div>
        <span className="dag-legend">
          <i />
          上游依赖
          <b />
          下游受影响
        </span>
      </div>
      {groups
        .filter((g) => (filter === '全部' || filter === g.name) && g.assets.length > 0)
        .map((g) => (
          <section className="gallery-group" key={g.name}>
            <h3>
              {g.name}
              <small>{g.assets.length}</small>
            </h3>
            <div className="asset-grid">
              {g.assets.map((a) => {
                const id = a.asset_id
                const relation =
                  node === id ? 'focused' : up.has(id) ? 'upstream' : down.has(id) ? 'downstream' : ''
                const parents = a.reference_asset_ids.map(
                  (ref) => detail.assets.find((item) => item.asset_id === ref)?.title ?? ref,
                )
                return (
                  <div key={id} className="asset-wrap" title={a.relPath}><button
                    className={'asset-tile ' + relation}
                    onMouseEnter={() => setHover(id)}
                    onMouseLeave={() => setHover('')}
                    onFocus={() => setHover(id)}
                    onBlur={() => setHover('')}
                    onClick={() => {
                      setSelected(id)
                      open(detail.activeVersions[id], 'result')
                    }}
                  >
                    <div className="asset-picture">
                      {a.media.url ? <img loading="lazy" src={a.media.thumbUrl ?? a.media.url} alt={a.title} /> : <Images size={24} aria-label="待生成" />}
                      <span>{a.shot_id || purposes[a.purpose]}</span>
                    </div>
                    <strong>{a.title}</strong>
                    <small title={parents.join('、')}>
                      <GitBranch size={12} />
                      {a.purpose === 'character_identity_and_wardrobe'
                        ? (parents[0] ?? '人物') + ' → 服装'
                        : a.scene_id || (parents.length ? parents.length + ' 张参考图' : '基础素材')}
                    </small>
                  </button><PathCopy path={a.relPath} /></div>
                )
              })}
            </div>
          </section>
        ))}
      {!assets.length && <div className="panel empty">本集范围内暂无图像槽位。</div>}
    </section>
  )
}
