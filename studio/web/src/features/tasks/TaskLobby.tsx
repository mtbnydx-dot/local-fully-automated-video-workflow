import {
  ArrowUpRight,
  Check,
  CircleDot,
  Clock3,
  Film,
  Folder,
  Images,
  Layers3,
  ListChecks,
  SquarePen,
  Terminal,
} from 'lucide-react'
import type { DramaTask } from '../../types'
import { formattedDate, stages } from '../../data/selectors'

export function TaskStatus({ status }: { status: DramaTask['status'] }) {
  const Icon = status === 'complete' ? Check : status === 'running' ? CircleDot : Clock3
  return (
    <span className={'status ' + status}>
      <Icon size={12} />
      {{ complete: '已完成', running: '进行中', pending: '待续作', failed: '失败' }[status]}
    </span>
  )
}

function ProductionProgress({ task }: { task: DramaTask }) {
  const done = task.sharedAssetProgress.done + task.firstFrameProgress.done
  const total = task.sharedAssetProgress.total + task.firstFrameProgress.total
  const index = Object.keys(stages).indexOf(task.scriptStage)
  return (
    <div className="production-progress">
      <div className="progress-group">
        <div className="progress-label">
          <span>
            <SquarePen />
            Script
          </span>
          <strong>{stages[task.scriptStage]}</strong>
        </div>
        <div className="stage-track" aria-label={'剧本阶段：' + stages[task.scriptStage]}>
          {Object.keys(stages).map((key, i) => (
            <i key={key} className={i <= index ? 'filled' : ''} />
          ))}
        </div>
      </div>
      <div
        className="progress-group"
        title={`共享素材 ${task.sharedAssetProgress.done}/${task.sharedAssetProgress.total} · 首帧 ${task.firstFrameProgress.done}/${task.firstFrameProgress.total}`}
      >
        <div className="progress-label">
          <span>
            <Images />
            Image
          </span>
          <strong>
            {done} / {total} 张{total > 0 && ' · ' + Math.round((done / total) * 100) + '%'}
          </strong>
        </div>
        <div className="bar-track">
          <i style={{ width: (total ? (done / total) * 100 : 0) + '%' }} />
        </div>
      </div>
    </div>
  )
}

export default function TaskLobby({ tasks, open }: { tasks: DramaTask[]; open: (id: string) => void }) {
  return (
    <section className="page lobby">
      <header className="page-heading">
        <div>
          <h1>任务大厅</h1>
          <p>
            {tasks.length} 部剧集<span className="separator">/</span>
            {tasks.filter((d) => d.status === 'running').length} 部制作中
          </p>
        </div>
      </header>
      <div className="task-grid">
        {tasks.map((task, index) => (
          <article className={'task-card ' + (index === 0 ? 'featured' : 'compact')} key={task.id}>
            <button
              className={'task-cover ' + (task.covers.length > 1 ? 'filmstrip' : '')}
              aria-label={'打开' + task.title + '工作台'}
              onClick={() => open(task.id)}
            >
              {task.covers.length ? (
                task.covers.map((src) => <img key={src} src={src} alt="" />)
              ) : (
                <Film size={48} />
              )}
            </button>
            <div className="task-body">
              <div className="task-meta">
                <span>
                  <Film size={13} />
                  {task.scopeLabel}
                  <i />
                  {task.episodeCount} 集
                </span>
                <TaskStatus status={task.status} />
              </div>
              <h2>
                <button onClick={() => open(task.id)} title={task.id}>{task.title}</button>
              </h2>
              {tasks.filter(other => other.title === task.title).length > 1 && <small className="mono">{task.id}</small>}
              <p className="logline">{task.logline}</p>
              <div className="engine-line">
                <span>
                  <Layers3 />
                  {task.scriptModel || '本地剧本'}
                </span>
                <span>
                  <Terminal />
                  {task.imageProvider === 'codex' ? 'Codex CLI' : 'GPT Image'}
                </span>
              </div>
              <ProductionProgress task={task} />
              <footer>
                <small>
                  <Clock3 size={13} />
                  {formattedDate(task.updatedAt)}
                </small>
                <button className="enter-task" onClick={() => open(task.id)}>
                  进入工作台
                  <ArrowUpRight size={15} />
                </button>
              </footer>
            </div>
          </article>
        ))}
      </div>
    </section>
  )
}

export function BatchSummary({ task }: { task: DramaTask }) {
  const batch = task.batch!
  return (
    <section className="panel batch-summary">
      <h2>
        <ListChecks /> 批量任务
      </h2>
      <div className="batch-steps">
        {Object.entries(stages).map(([key, stage], i) => (
          <span key={key} className={i <= Object.keys(stages).indexOf(task.scriptStage) ? 'done' : ''}>
            {stage}
          </span>
        ))}
      </div>
      <dl className="kv">
        <dt>
          <Folder size={14} />
          原著
        </dt>
        <dd>{batch.sourceFile}</dd>
        <dt>范围</dt>
        <dd>
          {batch.scope === 'chapters'
            ? '第 ' + batch.chapterFirst + '–' + batch.chapterLast + ' 章'
            : batch.scope === 'book'
              ? '全书 · 第 ' + batch.seasonNumber + ' 季'
              : '默认单窗'}
        </dd>
        <dt>制作计划</dt>
        <dd>
          {batch.episodeCount} 集 · 每集 {batch.episodeMinutes} 分钟
        </dd>
        <dt>模型</dt>
        <dd>
          {batch.settings.script.model} / {batch.settings[batch.imageProvider].model}
        </dd>
        <dt>图像排程</dt>
        <dd>
          {batch.settings.script.stop_after
            ? '在指定剧本阶段停止'
            : `共享素材 ${task.sharedAssetProgress.done}/${task.sharedAssetProgress.total} · 首帧 ${task.firstFrameProgress.done}/${task.firstFrameProgress.total}`}
        </dd>
      </dl>
    </section>
  )
}
