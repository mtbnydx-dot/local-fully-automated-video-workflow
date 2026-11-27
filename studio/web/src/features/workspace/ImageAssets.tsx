import { useState } from 'react'
import { GitBranch, Images } from 'lucide-react'
import { currentImage, currentRecord, purposes, relatedNodes } from '../../data/selectors'
import type { ImageAsset, OpenRecord, TaskDetail } from '../../types'

export default function ImageAssets({
  detail,
  episode,
  open,
}: {
  detail: TaskDetail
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
  const shared = detail.assets.filter((a) => a.purpose !== 'first_frame' && (!episode || used.has(a.asset_id)))
  const followsAnchor = (a: ImageAsset) => a.reference_asset_ids.some((id) => id.startsWith('first-frame-'))
  const groups = episode
    ? [
        { name: '共享参考图', assets: shared },
        { name: '场景锚帧', assets: frames.filter((a) => !followsAnchor(a)) },
        { name: '跟随首帧', assets: frames.filter(followsAnchor) },
      ]
    : [
        'character_identity',
        'character_identity_and_wardrobe',
        'location_continuity_reference',
        'prop_continuity_reference',
      ].map((key) => ({
        name: purposes[key],
        assets: shared.filter((a) => a.purpose === key),
      }))
  return (
    <section className="assets-section">
      <header className="section-title">
        <Images />
        <h2>{episode ? '资产与首帧' : '全季共享图库'}</h2>
        <small>{shared.length + frames.length} 张</small>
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
                  (ref) => detail.assets.find((item) => item.asset_id === ref)!.title,
                )
                return (
                  <button
                    key={id}
                    className={'asset-tile ' + relation}
                    onMouseEnter={() => setHover(id)}
                    onMouseLeave={() => setHover('')}
                    onFocus={() => setHover(id)}
                    onBlur={() => setHover('')}
                    onClick={() => {
                      setSelected(id)
                      open(currentRecord(detail, id).id, 'result')
                    }}
                  >
                    <div className="asset-picture">
                      <img loading="lazy" src={currentImage(detail, a).url} alt={a.title} />
                      <span>{a.shot_id || purposes[a.purpose]}</span>
                    </div>
                    <strong>{a.title}</strong>
                    <small title={parents.join('、')}>
                      <GitBranch size={12} />
                      {a.purpose === 'character_identity_and_wardrobe'
                        ? parents[0] + ' → 服装'
                        : a.scene_id || (parents.length ? parents.length + ' 张参考图' : '基础素材')}
                    </small>
                  </button>
                )
              })}
            </div>
          </section>
        ))}
      {!shared.length && !frames.length && <div className="panel empty">本剧尚未收录图像样本。</div>}
    </section>
  )
}
