import { useEffect, useRef, useState } from 'react'
import {
  BookOpenText,
  Check,
  ChevronDown,
  Clapperboard,
  FolderKanban,
  Layers3,
  LayoutGrid,
  Monitor,
  PanelLeftClose,
  PanelLeftOpen,
  Plus, Workflow,
  SlidersHorizontal,
} from 'lucide-react'
import { provider } from './data/provider'
import { request, taskPath } from './data/httpProvider'
import type { OpenRecord, StudioData, TaskDetail, Trace } from './types'
import AutomationPage from './features/tasks/AutomationPage'
import TaskLobby, { engineNames } from './features/tasks/TaskLobby'
import Workspace from './features/workspace/Workspace'
import PromptWorkshop from './features/prompts/PromptWorkshop'
import SettingsPage from './features/settings/SettingsPage'
import Inspector, { type InspectorTab } from './features/inspector/Inspector'

const pages = [
  { id: 'tasks', title: '任务大厅', icon: LayoutGrid },
  { id: 'automation', title: '自动化任务', icon: Workflow },
  { id: 'workspace', title: '剧集工作台', icon: FolderKanban },
  { id: 'prompts', title: 'Prompt 工坊', icon: BookOpenText },
  { id: 'settings', title: '模型与默认参数', icon: SlidersHorizontal },
] as const
type Page = (typeof pages)[number]['id']

export default function App() {
  const [data, setData] = useState<StudioData | null>(null)
  const [error, setError] = useState('')
  const [page, setPage] = useState<Page>('tasks')
  const [taskId, setTaskId] = useState('')
  const [folded, setFolded] = useState(false)
  const refreshDetail = useRef<() => void>(() => {})
  const [inspect, setInspect] = useState<{ id: string; tab: InspectorTab } | null>(null)
  const [notice, setNotice] = useState('')
  const [detail, setDetail] = useState<TaskDetail | null>(null)
  const [episode, setEpisode] = useState('season')
  const [initialStep, setInitialStep] = useState<number>()
  const [versions, setVersions] = useState<Trace[]>([])
  const [revision, setRevision] = useState(0)
  async function refresh(deletedId?: string) {
    const snapshot = await provider.load()
    setData(snapshot)
    if (deletedId === taskId) {
      setTaskId(snapshot.tasks.find(t => t.id !== deletedId)?.id ?? '')
      setDetail(null)
      setInspect(null)
      setEpisode('season')
      setInitialStep(undefined)
    }
  }
  async function deleteTask(id: string) {
    const { removed } = await request<{ removed: string[] }>(taskPath(id), 'DELETE')
    await refresh(id)
    setNotice(removed.length ? '任务工作目录已删除' : '此条目来自保留的原著或交付目录')
  }
  function report(e: unknown) { setError(e instanceof Error ? e.message : String(e)) }
  useEffect(() => {
    provider.load().then(snapshot => {
      setData(snapshot)
      setTaskId(snapshot.tasks[0]?.id ?? '')
    }).catch(report)
  }, [])
  const running = data?.tasks.some(t => t.status === 'running')
  useEffect(() => {
    if (page !== 'automation' && (page !== 'tasks' || !running)) return
    const timer = window.setInterval(() => { provider.listTasks().then(tasks =>
      setData(previous => previous && { ...previous, tasks })).catch(report) }, 4000)
    return () => clearInterval(timer)
  }, [page, running])
  useEffect(() => {
    if (page !== 'workspace' || !taskId) return
    let active = true
    let loading = false
    let pending = false
    let timer = 0
    async function update() {
      if (loading) { pending = true; return }
      loading = true
      try {
        const next = await provider.detail(taskId, episode)
        if (active) {
          setDetail(next)
          setData(previous => previous && { ...previous, tasks: previous.tasks.map(t => t.id === taskId ? next.task : t) })
        }
      } catch (e) { if (active) report(e) }
      finally {
        loading = false
        if (pending && active) { pending = false; schedule() }
      }
    }
    function schedule() {
      if (!timer) timer = window.setTimeout(() => { timer = 0; void update() }, 1000)
    }
    refreshDetail.current = schedule
    void update()
    return () => { active = false; clearTimeout(timer) }
  }, [page, taskId, episode, revision])
  useEffect(() => {
    if (page !== 'workspace' || !taskId) return
    return provider.subscribe(taskId, () => {}, () => refreshDetail.current())
  }, [page, taskId])
  const recordId = inspect?.id
  const callState = detail?.records.find(r => r.id === recordId)?.status
  const liveDetail = callState === 'running' ? detail : null
  useEffect(() => {
    if (!recordId) { setVersions([]); return }
    let active = true
    provider.call(taskId, recordId).then(next => { if (active) setVersions(next) }).catch(e => { if (active) report(e) })
    return () => { active = false }
  }, [taskId, recordId, callState, liveDetail, revision])
  useEffect(() => {
    if (!notice) return
    const timer = setTimeout(() => setNotice(''), 4500)
    return () => clearTimeout(timer)
  }, [notice])
  if (!data) return <main className="loading">{error || '正在打开 DramaFlow Studio…'}</main>
  const selectedTask = data.tasks.find(t => t.id === taskId)
  const record = versions.find(r => r.id === recordId)
  function navigate(next: Page) {
    setPage(next)
    setInspect(null)
    window.scrollTo(0, 0)
  }
  function openTask(id: string, step?: number) {
    setInitialStep(step)
    setDetail(null)
    setEpisode('season')
    setTaskId(id)
    navigate('workspace')
  }
  const open: OpenRecord = (id, tab = 'request') => setInspect({ id, tab })
  return (
    <div className={'app-shell ' + (folded ? 'sidebar-folded' : '')}>
      <header className="topbar">
        <button className="brand" onClick={() => navigate('tasks')} aria-label="DramaFlow Studio 任务大厅">
          <span className="brand-icon">
            <Clapperboard size={20} />
          </span>
          <strong>
            DramaFlow <em>Studio</em>
          </strong>
        </button>
        <div className="task-picker">
          <Layers3 size={15} />
          <select aria-label="快速切换剧集" value={taskId} onChange={(e) => openTask(e.target.value)}>
            {data.tasks.map((task) => (
              <option key={task.id} value={task.id}>
                {task.title}{data.tasks.filter(t => t.title === task.title).length > 1 ? ' · ' + task.id : ''}
              </option>
            ))}
          </select>
          <ChevronDown size={13} />
        </div>
        <div className="top-actions">
          <span className="global-engines">
            <i />
            {selectedTask?.scriptModel || '本地剧本'} <b>·</b> {engineNames[selectedTask?.imageProvider ?? 'codex']}
          </span>
          <button className="btn primary new-batch" onClick={() => navigate('automation')}>
            <Plus size={16} />
            新建批量任务
          </button>
        </div>
      </header>
      <aside className="sidebar">
        <div className="nav-heading">
          <span>工作空间</span>
          <button
            className="icon-button"
            aria-label={folded ? '展开导航' : '折叠导航'}
            onClick={() => setFolded(!folded)}
          >
            {folded ? <PanelLeftOpen /> : <PanelLeftClose />}
          </button>
        </div>
        <nav aria-label="主导航">
          {pages.map(({ id, title, icon: Icon }) => (
            <button title={title} className={page === id ? 'active' : ''} key={id} onClick={() => navigate(id)}>
              <Icon size={18} />
              <span>{title}</span>
            </button>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <span className="monitor-tile">
            <Monitor size={18} />
          </span>
          <div>
            <b>本地制作服务</b>
            <small>已连接工作目录</small>
          </div>
        </div>
      </aside>
      <main className="main">
        {page === 'tasks' && <TaskLobby tasks={data.tasks} open={openTask} deleteTask={deleteTask} />}
        {page === 'automation' && <AutomationPage data={data} refresh={refresh} open={openTask} deleteTask={deleteTask} />}
        {error && <p className="error" role="alert">{error} <button className="text-button" onClick={() => setError('')}>关闭</button></p>}
        {page === 'workspace' && (detail?.task.id === taskId
          ? <Workspace initialStep={initialStep} key={taskId} detail={detail} selected={episode} setSelected={setEpisode} open={open} closeInspector={() => setInspect(null)} refresh={() => setRevision(v => v + 1)} />
          : <p className="empty">{taskId ? '正在读取制作归档…' : '新建批量任务后即可查看制作进度。'}</p>)}
        {page === 'prompts' && (
          <PromptWorkshop
            files={data.templates}
            save={async (path, value) => {
              try {
                await provider.saveTemplate(path, value)
                await refresh()
                setNotice('模板已保存，旧版已备份')
              } catch (e) { report(e) }
            }}
          />
        )}
        {page === 'settings' && (
          <SettingsPage
            files={data.templates} value={data.settings}
            onSave={async (value) => {
              try {
                await provider.saveSettings(value)
                await refresh()
                setNotice('默认参数已保存')
              } catch (e) { report(e) }
            }}
          />
        )}
      </main>
      {record && inspect && detail && (
        <Inspector
          detail={detail}
          record={record}
          versions={versions}
          changed={() => setRevision(v => v + 1)}
          settings={data.settings}
          tab={inspect.tab}
          open={open}
          close={() => setInspect(null)}
          run={async (input) => {
            const id = await provider.rerun(taskId, record.id, input)
            setRevision(v => v + 1)
            open(id, 'result')
            setNotice('重跑已提交，产物会写入新版本')
          }}
          adopt={async () => {
            try {
              const result = await provider.adoptVersion(taskId, record.id)
              setRevision(v => v + 1)
              setNotice('已采用 v' + record.version + (result.waiting?.length ? ' · 待重跑 ' + result.waiting.join('、') : result.exported ? ' · 制作包已更新' : ''))
            } catch (e) { report(e) }
          }}
        />
      )}
      {notice && (
        <div className="toast" role="status">
          <Check size={16} />
          {notice}
        </div>
      )}
    </div>
  )
}
