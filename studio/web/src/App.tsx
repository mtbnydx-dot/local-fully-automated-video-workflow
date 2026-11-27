import { useEffect, useState } from 'react'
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
  Plus,
  SlidersHorizontal,
} from 'lucide-react'
import { provider } from './data/provider'
import type { OpenRecord, StudioData } from './types'
import BatchDialog from './features/tasks/BatchDialog'
import TaskLobby from './features/tasks/TaskLobby'
import Workspace from './features/workspace/Workspace'
import PromptWorkshop from './features/prompts/PromptWorkshop'
import SettingsPage from './features/settings/SettingsPage'
import Inspector, { type InspectorTab } from './features/inspector/Inspector'

const pages = [
  { id: 'tasks', title: '任务大厅', icon: LayoutGrid },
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
  const [batch, setBatch] = useState(false)
  const [inspect, setInspect] = useState<{ id: string; tab: InspectorTab } | null>(null)
  const [notice, setNotice] = useState('')
  const refresh = async () => setData(await provider.load())
  useEffect(() => {
    void provider
      .load()
      .then((snapshot) => {
        setTaskId(snapshot.tasks[0].task.id)
        setData(snapshot)
      })
      .catch((e) => setError(String(e)))
  }, [])
  const simulating = data?.tasks.some((d) => d.task.batch && d.task.status === 'running')
  useEffect(() => {
    if (!simulating) return
    const timer = window.setInterval(() => {
      void refresh()
    }, 1000)
    return () => clearInterval(timer)
  }, [simulating])
  useEffect(() => {
    if (!notice) return
    const timer = setTimeout(() => setNotice(''), 3000)
    return () => clearTimeout(timer)
  }, [notice])
  if (!data) return <main className="loading">{error || '正在打开 DramaFlow Studio…'}</main>
  const detail = data.tasks.find((d) => d.task.id === taskId)!
  const record = inspect && detail.records.find((r) => r.id === inspect.id)
  function navigate(next: Page) {
    setPage(next)
    setInspect(null)
    window.scrollTo(0, 0)
  }
  function openTask(id: string) {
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
            {data.tasks.map((d) => (
              <option key={d.task.id} value={d.task.id}>
                {d.task.title}
              </option>
            ))}
          </select>
          <ChevronDown size={13} />
        </div>
        <div className="top-actions">
          <span className="global-engines">
            <i />
            DS v4.1 <b>·</b> {detail.task.imageProvider === 'codex' ? 'Codex CLI' : 'GPT Image'}
          </span>
          <button className="btn primary new-batch" onClick={() => setBatch(true)}>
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
            <b>本地演示</b>
            <small>更改保存在当前会话</small>
          </div>
        </div>
      </aside>
      <main className="main">
        {page === 'tasks' && <TaskLobby tasks={data.tasks} open={openTask} />}
        {page === 'workspace' && (
          <Workspace key={taskId} detail={detail} open={open} closeInspector={() => setInspect(null)} />
        )}
        {page === 'prompts' && (
          <PromptWorkshop
            files={data.templates}
            save={async (path, value) => {
              await provider.saveTemplate(path, value)
              await refresh()
              setNotice('模板已保存到当前会话')
            }}
          />
        )}
        {page === 'settings' && (
          <SettingsPage
            value={data.settings}
            onSave={async (value) => {
              await provider.saveSettings(value)
              await refresh()
              setNotice('默认参数已保存')
            }}
          />
        )}
      </main>
      {batch && (
        <BatchDialog
          settings={data.settings}
          onClose={() => setBatch(false)}
          start={async (input) => {
            const id = await provider.startTask(input)
            await refresh()
            setTaskId(id)
            setBatch(false)
            navigate('tasks')
            setNotice('批量任务已启动 · 模拟运行')
          }}
        />
      )}
      {record && inspect && (
        <Inspector
          detail={detail}
          record={record}
          settings={data.settings}
          tab={inspect.tab}
          open={open}
          close={() => setInspect(null)}
          run={async (input) => {
            const id = await provider.rerun(taskId, record.id, input)
            await refresh()
            open(id, 'result')
            setNotice('模拟版本已生成，可与原版对比')
          }}
          adopt={async () => {
            await provider.adoptVersion(taskId, record.id)
            await refresh()
            setNotice('已采用 v' + record.version)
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
