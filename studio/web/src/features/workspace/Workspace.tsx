import { useState } from 'react'
import { BookOpen, Columns3, Film, FolderOpen, Images, Layers3, ListTree, ScrollText } from 'lucide-react'
import type { OpenRecord, TaskDetail } from '../../types'
import { stages } from '../../data/selectors'
import { BatchSummary, TaskStatus } from '../tasks/TaskLobby'
import ImageAssets from './ImageAssets'
import ScriptPipeline from './ScriptPipeline'
import SeasonOverview from './SeasonOverview'
import Storyboard from './Storyboard'
import Timeline from './Timeline'

const episodeTabs = [
  { id: 'script', title: 'Script 流水线', icon: ScrollText },
  { id: 'images', title: 'Image 资产与首帧', icon: Images },
  { id: 'board', title: '分镜图文对照', icon: Columns3 },
  { id: 'calls', title: '调用时间线', icon: ListTree },
]
const seasonTabs = [
  { id: 'overview', title: '剧集设定', icon: BookOpen },
  { id: 'images', title: '共享参考图库', icon: Images },
  { id: 'calls', title: '调用时间线', icon: ListTree },
]

export default function Workspace({
  detail,
  open,
  closeInspector,
}: {
  detail: TaskDetail
  open: OpenRecord
  closeInspector: () => void
}) {
  const [selected, setSelected] = useState('season')
  const [tab, setTab] = useState('overview')
  const { task } = detail
  const episode = detail.episodes.find((e) => e.id === selected)
  const tabs = episode ? episodeTabs : seasonTabs
  function selectEpisode(id: string) {
    closeInspector()
    setSelected(id)
    setTab(id === 'season' ? 'overview' : episode && tab !== 'overview' ? tab : 'script')
  }
  return (
    <section className="page workspace">
      <header className="page-heading">
        <div>
          <div className="heading-line">
            <h1>{task.title}</h1>
            <TaskStatus status={task.status} />
          </div>
          <p>
            <Film size={15} />
            {task.scopeLabel} · {task.episodeCount} 集<span className="separator">/</span>
            {episode ? episode.title : '剧集工作台'}
          </p>
        </div>
      </header>
      <nav className="episode-strip" aria-label="集数切换">
        <button className={selected === 'season' ? 'active' : ''} onClick={() => selectEpisode('season')}>
          <Layers3 size={16} />
          季级总览
        </button>
        {detail.episodes.map((ep) => (
          <button
            className={selected === ep.id ? 'active' : ''}
            key={ep.id}
            onClick={() => selectEpisode(ep.id)}
            title={ep.title}
          >
            <i className={'script-dot ' + (task.batch && task.status === 'running' ? 'running' : '')} />
            <b>{ep.id}</b>
            <small>
              {ep.frameProgress.done}/{ep.frameProgress.total}
            </small>
          </button>
        ))}
      </nav>
      <div className="tabs workspace-tabs">
        {tabs.map(({ id, title, icon: Icon }) => (
          <button
            key={id}
            className={tab === id ? 'active' : ''}
            onClick={() => {
              setTab(id)
              closeInspector()
            }}
          >
            <Icon size={16} />
            {title}
          </button>
        ))}
      </div>
      {tab === 'calls' ? (
        <Timeline key={selected} detail={detail} episode={episode?.id} open={open} />
      ) : task.batch ? (
        <>
          <BatchSummary task={task} />
          <p className="empty">当前阶段 · {stages[task.scriptStage]}。可在季级调用时间线查看本次模拟请求。</p>
        </>
      ) : episode && !episode.hasSample ? (
        <section className="panel section-pad">
          <header className="section-title">
            <FolderOpen />
            <h2>{episode.title}</h2>
          </header>
          <p>{episode.synopsis}</p>
          <p className="muted">本集收录大纲。完整的制作样本见 ep01、ep02。</p>
        </section>
      ) : tab === 'images' ? (
        <ImageAssets key={selected} detail={detail} episode={episode?.id} open={open} />
      ) : episode && tab === 'script' ? (
        <ScriptPipeline key={selected} detail={detail} episode={episode} open={open} />
      ) : episode && tab === 'board' ? (
        <Storyboard detail={detail} episode={episode} open={open} />
      ) : (
        <SeasonOverview detail={detail} selectEpisode={selectEpisode} open={open} />
      )}
    </section>
  )
}
