import taskUrl from '../mock/tasks.json?url'
import templateText from '../mock/templates.json'
import type { DataProvider } from './provider'
import type {
  BatchInput,
  CodexCall,
  DeepSeekCall,
  DramaTask,
  EpisodeArtifact,
  GptCall,
  MediaRef,
  RerunInput,
  SceneDesignShot,
  ScriptStage,
  SeasonArtifact,
  Settings,
  StudioData,
  TaskDetail,
  Trace,
} from '../types'
import { sceneShots, stages } from './selectors'

const defaults: Settings = {
  script: {
    model: 'deepseek-v4.1-flash',
    reasoning_effort: 'high',
    concurrency: 20,
    max_tokens: 393216,
    stop_after: '',
    long_review: 'off',
  },
  codex: {
    model: 'gpt-6.1-sol',
    effort: 'high',
    jobs_per_worker: 5,
    max_active_jobs: 16,
    auto_scene_anchors: true,
  },
  gpt: {
    model: 'gpt-image-2.6-sunburst',
    quality: 'max',
    complexity: 'high',
    native_width: 1152,
    native_height: 2048,
    images_per_minute: 105,
    max_reference_images: 16,
  },
}
let data: Omit<StudioData, 'tasks'> & { tasks: TaskDetail<Trace>[] }
const starts = new Map<string, number>()
const stageOrder = Object.keys(stages) as ScriptStage[]

async function load() {
  if (!data) {
    const response = await fetch(taskUrl)
    const tasks: TaskDetail<Trace>[] = await response.json()
    if (!Array.isArray(tasks) || !tasks.every((item) => item.task && Array.isArray(item.records))) {
      throw new Error('演示数据缺少任务或调用列表')
    }
    data = {
      tasks,
      settings: defaults,
      templates: Object.entries(templateText).map(([path, content]) => ({ path, content, original: content })),
    }
  }
  for (const [id, time] of starts) advanceBatch(data.tasks.find((row) => row.task.id === id)!, time)
  return { ...data, tasks: data.tasks.map(d => d.task) }
}

function advanceBatch(detail: TaskDetail, started: number) {
  const task = detail.task
  const stop = task.batch!.settings.script.stop_after
  const end = stop ? stageOrder.indexOf(stop as ScriptStage) : stageOrder.length - 1
  const step = Math.floor((Date.now() - started) / 2200)
  task.scriptStage = stageOrder[Math.min(step, end)]
  const imageStep = Math.max(0, step - end)
  if (!stop && imageStep > 0) {
    task.sharedAssetProgress.done = 1
    let remaining = Math.min(
      task.firstFrameProgress.total,
      Math.ceil(((imageStep - 1) * task.firstFrameProgress.total) / 2),
    )
    task.firstFrameProgress.done = remaining
    for (const episode of detail.episodes) {
      episode.frameProgress.done = Math.min(episode.frameProgress.total, remaining)
      remaining -= episode.frameProgress.done
    }
  }
  if (step >= end + (stop ? 1 : 3)) {
    task.status = 'complete'
    starts.delete(task.id)
  }
}

async function startTask(input: BatchInput) {
  const episodeCount = input.episodeCount ?? 0
  let first = 1,
    last = episodeCount
  if (input.episodes.trim()) {
    const range = /^(?:ep)?(\d+)(?:-(?:ep)?(\d+))?$/i.exec(input.episodes.trim())
    if (!range) throw new Error('集数范围可填写 ep01-ep02 或单集编号。')
    first = Number(range[1])
    last = Number(range[2] ?? range[1])
    if (first < 1 || last < first || (episodeCount && last > episodeCount)) throw new Error('生图集数范围需在目标集数以内。')
  }
  const imagesPlanned = !input.settings.script.stop_after
  const id = crypto.randomUUID()
  const now = new Date().toISOString()
  const task: DramaTask = {
    id,
    title: input.title,
    sourceFile: input.sourceFile,
    episodeCount,
    imageProvider: input.imageProvider,
    scriptStage: 'reading',
    status: 'running',
    updatedAt: now,
    sharedAssetProgress: { done: 0, total: imagesPlanned ? 1 : 0 },
    firstFrameProgress: { done: 0, total: imagesPlanned ? last - first + 1 : 0 },
    covers: [],
    scopeLabel: 'S' + String(input.scope === 'book' ? input.seasonNumber : 1).padStart(2, '0'),
    batch: input,
    logline: input.sourceFile,
    scriptRunDir: null,
    deliveryDir: null,
    imageRunDir: null,
    codexWorkersDir: null,
  }
  const episodes: EpisodeArtifact[] = Array.from({ length: episodeCount }, (_, i) => ({
    id: 'ep' + String(i + 1).padStart(2, '0'),
    title: '第 ' + (i + 1) + ' 集',
    synopsis: '',
    script: '',
    shots: [],
    packageShots: [],
    sceneIds: [],
    shotCount: 0,
    duration: input.episodeMinutes * 60,
    frameProgress: { done: 0, total: imagesPlanned && i + 1 >= first && i + 1 <= last ? 1 : 0 },
    hasSample: false,
  }))
  const template = data.templates.find((file) => file.path.endsWith('long_reader_zh.txt'))!
  const script = input.settings.script
  const reading: DeepSeekCall = {
    kind: 'deepseek_llm',
    origin: 'simulation',
    id: id + '-reading-v1',
    taskId: id,
    nodeId: 'reading',
    label: '原著阅读',
    attempt: 1,
    version: 1,
    status: 'success',
    model: script.model,
    startedAt: now,
    elapsedSeconds: 0,
    files: [],
    params: { reasoning_effort: script.reasoning_effort, max_tokens: script.max_tokens },
    systemSkill: data.templates.find((file) => file.path.endsWith('SKILL.md'))!.content,
    systemTemplate: template.content,
    templatePath: template.path,
    userPayload: input,
    responseJson: { material_map: '模拟排程：' + input.title, source: input.sourceFile },
    reasoningChars: 0,
    usage: {},
    checkIssues: [],
  }
  data.tasks = [
    {
      task,
      season: null,
      episodes,
      assets: [],
      records: [reading],
      activeVersions: { reading: reading.id },
      dependencies: { reading: [] },
    },
    ...data.tasks,
  ]
  starts.set(id, Date.now())
  return id
}

// Produce a visibly distinct local proof using the same frame and subject.
async function proofImage(original: MediaRef, version: number): Promise<MediaRef> {
  const img = new Image()
  img.src = original.url
  await img.decode()
  const canvas = document.createElement('canvas')
  canvas.width = img.naturalWidth
  canvas.height = img.naturalHeight
  const ctx = canvas.getContext('2d')!
  ctx.filter = version % 2 === 0 ? 'sepia(.25) contrast(1.1) saturate(.86)' : 'saturate(.8) brightness(1.08)'
  ctx.drawImage(img, -canvas.width * 0.035, -canvas.height * 0.035, canvas.width * 1.07, canvas.height * 1.07)
  const blob = await new Promise<Blob>((resolve) => canvas.toBlob((result) => resolve(result!), 'image/webp', 0.9))
  return {
    ...original,
    path: 'memory/revisions/v' + version + '/' + original.path.split('/').pop(),
    url: URL.createObjectURL(blob),
  }
}

function scriptResult(source: DeepSeekCall, input: RerunInput) {
  const result = structuredClone(source.responseJson)
  const instruction =
    input.prompt
      .split('\n')
      .filter((line) => line.trim())
      .at(-1) || input.model
  const note = '模拟改稿 · ' + instruction.slice(0, 120)
  if ('shots' in result) {
    const shot = (result.shots as SceneDesignShot[])[0]
    shot.camera_en += '\n' + note
  } else if ('events' in result || 'scenes' in result) {
    const scene = 'events' in result ? result : (result.scenes as Record<string, unknown>[])[0]
    const event = (scene.events as { action_zh?: string; text_zh?: string }[])[0]
    if (event.action_zh) event.action_zh += '\n' + note
    else event.text_zh += '\n' + note
  } else if ('logline' in result) result.logline += '\n' + note
  else if ('summary' in result) result.summary += '\n' + note
  else result.material_map = note
  return result
}

async function rerun(taskId: string, recordId: string, input: RerunInput) {
  const detail = data.tasks.find((row) => row.task.id === taskId)!
  const source = detail.records.find((row) => row.id === recordId)!
  const version =
    1 + Math.max(...detail.records.filter((row) => row.nodeId === source.nodeId).map((row) => row.version))
  const base = {
    id: source.nodeId + '-v' + version,
    taskId,
    episodeId: source.episodeId,
    nodeId: source.nodeId,
    label: source.label,
    version,
    attempt: version,
    model: input.model,
    params: input.params,
    startedAt: new Date().toISOString(),
    elapsedSeconds: 0.65,
    origin: 'simulation' as const,
    status: 'success' as const,
    files: ['memory/revisions/v' + version],
  }
  await new Promise((resolve) => setTimeout(resolve, 650))
  let next: Trace
  if (source.kind === 'deepseek_llm') {
    next = {
      ...source,
      ...base,
      systemSkill: input.systemSkill,
      systemTemplate: input.prompt,
      userPayload: input.userPayload,
      responseJson: scriptResult(source, input),
      error: undefined,
      usage: {},
      reasoningChars: 0,
      checkIssues: [],
    }
  } else {
    const asset = detail.assets.find((item) => item.asset_id === source.nodeId)!
    const outputImage = await proofImage(asset.media, version)
    const inputs = input.attachments
    const refIds = [...new Set(inputs.flatMap((ref) => ref.assetIds))]
    const previousRefs = 'referencedImages' in source ? source.referencedImages ?? [] : []
    const referencedImages = refIds.map(
      (id) =>
        inputs.find(
          (ref) => ref.assetIds.length === 1 && ref.assetIds[0] === id && !ref.path.includes('/reference_sheets/'),
        ) ??
        previousRefs.find((ref) => ref.assetIds.includes(id)) ??
        detail.assets.find((item) => item.asset_id === id)!.media,
    )
    if (input.kind === 'codex_cli') {
      const workerId = 'demo_' + source.nodeId + '_v' + version
      const referenceSheets = inputs.filter(
        (ref) => ref.assetIds.length > 1 || ref.path.includes('/reference_sheets/'),
      )
      const toolArgs = {
        prompt: input.prompt,
        referenced_image_paths: inputs.map((ref) => ref.path),
        transparent_background: false,
      }
      const worker: CodexCall = {
        ...base,
        kind: 'codex_cli',
        workerId,
        outputImage,
        referencedImages,
        referenceSheets,
        toolArgs,
        commandSh:
          'codex exec --ephemeral --model ' +
          input.model +
          ' --enable image_generation -c model_reasoning_effort=' +
          input.params.effort +
          ' --json - < prompt.md',
        workerPromptMd:
          '处理 ' + source.nodeId + '，使用以下 tool_args 发起一次 imagegen，并将产物交给 imagepipe accept。',
        toolArgsPrompt: input.prompt,
        workerJob: { worker_id: workerId, model: input.model, asset_id: source.nodeId, tool_args: toolArgs },
        workerStatusJson: { worker_id: workerId, status: 'simulated', asset_id: source.nodeId },
        receipt: { asset_id: source.nodeId, image_path: outputImage.path },
      }
      next = worker
    } else {
      const gpt: GptCall = {
        ...base,
        kind: 'gpt_image',
        compiledPrompt: input.prompt,
        referencedImages: inputs,
        outputImage,
        size: String(input.params.size),
        quality: String(input.params.quality),
        complexity: String(input.params.complexity),
        requestId: 'demo-' + base.id,
        usage: {},
      }
      next = gpt
    }
  }
  detail.records = [...detail.records, next]
  detail.task.updatedAt = base.startedAt
  return next.id
}

async function adoptVersion(taskId: string, recordId: string) {
  const detail = data.tasks.find((row) => row.task.id === taskId)!
  const record = detail.records.find((row) => row.id === recordId)!
  detail.activeVersions[record.nodeId] = record.id
  if (
    record.kind === 'codex_cli' ||
    record.kind === 'gpt_image' ||
    (record.kind === 'local' && record.outputImage)
  ) {
    const asset = detail.assets.find((item) => item.asset_id === record.nodeId)!
    asset.reference_asset_ids =
      'referencedImages' in record ? [...new Set((record.referencedImages ?? []).flatMap(ref => ref.assetIds))] : []
    detail.dependencies[asset.asset_id] = [
      ...asset.reference_asset_ids,
      ...(asset.scene_id ? [asset.scene_id] : []),
    ]
  } else if (record.kind === 'deepseek_llm' && 'shots' in record.responseJson) {
    const episode = detail.episodes.find((ep) => ep.id === record.episodeId)!
    const replacements = new Map(sceneShots(detail, record).map((shot) => [shot.id, shot]))
    episode.shots = episode.shots.map((shot) => replacements.get(shot.id) ?? shot)
  } else if (record.nodeId === 'season' && record.kind === 'deepseek_llm') {
    Object.assign(detail.season!, record.responseJson as Partial<SeasonArtifact>)
  }
  detail.task.updatedAt = new Date().toISOString()
}

export const mockProvider: DataProvider = {
  load,
  subscribe(id, ready, changed) {
    ready()
    const timer = window.setInterval(() => { if (starts.has(id)) changed() }, 1000)
    return () => clearInterval(timer)
  },
  async listTasks() { return (await load()).tasks },
  startTask,
  rerun,
  async adoptVersion(task, record) { await adoptVersion(task, record); return {} },
  async detail(task) {
    await load()
    return data.tasks.find(d => d.task.id === task)!
  },
  async call(task, id) {
    const records = data.tasks.find(d => d.task.id === task)!.records
    const node = records.find(r => r.id === id)!.nodeId
    return records.filter(r => r.nodeId === node)
  },
  async saveTemplate(path, content) {
    data.templates.find((file) => file.path === path)!.content = content
  },
  async saveSettings(settings) {
    data.settings = settings
  },
}
