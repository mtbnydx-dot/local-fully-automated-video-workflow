import {
  ArrowUpRight,
  Check,
  CircleDot,
  Clock3,
  Film,
  Images,
  Layers3,
  SquarePen,
  Terminal,
} from 'lucide-react'
import PathCopy from '../../components/PathCopy'
import DeleteTaskButton from './DeleteTaskButton'
import type { DramaTask } from '../../types'
import { formattedDate, stages } from '../../data/selectors'

export const engineNames = { codex: 'Codex CLI', gpt: 'GPT Image', qwen: 'Qwen 历史归档' }

export function TaskStatus({ status }: { status: DramaTask['status'] }) {
  const Icon = status === 'complete' ? Check : status === 'running' ? CircleDot : Clock3
  return (
    <span className={'status ' + status}>
      <Icon size={12} />
      {{ complete: '已完成', running: '进行中', pending: '待续作', paused: '已停靠', failed: '失败' }[status]}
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

export default function TaskLobby({ tasks, open, deleteTask }: {
  tasks: DramaTask[]; open: (id: string) => void; deleteTask: (id: string) => Promise<void>
}) {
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
          <article className={'task-card ' + (index === 0 ? 'featured' : 'compact')} key={task.id} title={task.relPath}>
            <div className={'task-cover ' + (task.covers.length > 1 ? 'filmstrip' : '')}>
              {task.covers.length ? task.covers.map((src, i) => <div className="cover-shot" key={src} title={task.coverMedia?.[i]?.relPath}>
                <button className="cover-open" aria-label={'打开' + task.title + '工作台'} onClick={() => open(task.id)}>
                  <img src={src} loading="lazy" alt="" /></button><PathCopy path={task.coverMedia?.[i]?.relPath} />
              </div>) : <button className="cover-open" aria-label={'打开' + task.title + '工作台'} onClick={() => open(task.id)}><Film size={48} /></button>}
            </div>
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
                <PathCopy path={task.relPath} /><button onClick={() => open(task.id)} title={task.relPath}>{task.title}</button>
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
                  {engineNames[task.imageProvider]}
                </span>
              </div>
              <ProductionProgress task={task} />
              <footer>
                <small>
                  <Clock3 size={13} />
                  {formattedDate(task.updatedAt)}
                </small>
                <DeleteTaskButton compact onDelete={() => deleteTask(task.id)} />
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

