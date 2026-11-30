export type ScriptStage = 'reading' | 'season' | 'openings' | 'plans' | 'drafts' | 'review' | 'exported'
export type ImageEngine = 'codex' | 'gpt'
export type CallKind = 'deepseek_llm' | 'codex_cli' | 'gpt_image'
export type Params = Record<string, string | number | boolean>
export type Progress = { done: number; total: number }
export interface StepProgress extends Progress {
  number: number
  elapsedSeconds?: number | null
  status: 'done' | 'running' | 'paused' | 'partial' | 'pending' | 'skipped' | 'failed'
}
export type StepOverride = Partial<Pick<Settings['script'], 'model' | 'reasoning_effort' | 'max_tokens' | 'concurrency'> &
  Pick<Settings['codex'], 'effort' | 'jobs_per_worker' | 'max_active_jobs'> &
  Pick<Settings['gpt'], 'quality' | 'complexity' | 'native_width' | 'native_height' | 'images_per_minute'>> &
  { temperature?: number; provider?: ImageEngine; prompts?: Record<string, string> }
export interface StepPlan { stepConfigs?: Record<number, StepOverride>; pauseSteps?: number[]; skippedSteps?: number[] }
export interface TaskOptions extends StepPlan { notes: string; settings: Settings; prompts: Record<string, string> }
export interface Settings {
  script: {
    model: string
    reasoning_effort: string
    concurrency: number
    max_tokens: number
    stop_after: string
    long_review: string
  }
  codex: {
    model: string
    effort: string
    jobs_per_worker: number
    max_active_jobs: number
    auto_scene_anchors: boolean
  }
  gpt: {
    model: string
    quality: string
    complexity: string
    native_width: number
    native_height: number
    images_per_minute: number
    max_reference_images: number
  }
}
export interface BatchInput extends StepPlan {
  title: string
  sourceFile: string
  stopAt?: number
  notes?: string
  prompts?: Record<string, string>
  sourceText?: string
  scope: 'window' | 'chapters' | 'book'
  chapterFirst: number
  chapterLast: number
  seasonNumber: number
  episodeCount?: number | null
  episodeMinutes: number
  imageProvider: ImageEngine
  scriptEpisodes?: string
  episodes: string
  settings: Settings
}
export interface DramaTask {
  id: string
  title: string
  sourceFile: string
  episodeCount: number
  packageEpisodes?: string[]
  packageRange?: string
  frameRange?: string
  plannedEpisodes?: number
  scriptStage: ScriptStage
  imageProvider: ImageEngine | 'qwen'
  relPath?: string
  steps?: StepProgress[]
  job?: { completedSteps?: number[]; currentStep?: number; completedStep?: number; targetStep?: number; elapsedSeconds?: number; segmentStarted?: number; interrupted?: boolean; delivery?: string; deliveryEpisodes?: string[] }
  external?: { pid: number; step: number; elapsedSeconds: number }
  sharedAssetProgress: Progress
  firstFrameProgress: Progress
  status: 'running' | 'complete' | 'pending' | 'failed' | 'paused'
  phase?: string
  error?: string
  updatedAt: string
  scriptModel?: string
  scriptRunDir: string | null
  deliveryDir: string | null
  imageRunDir: string | null
  codexWorkersDir: string | null
  logline: string
  covers: string[]
  coverMedia?: MediaRef[]
  scopeLabel: string
  batch?: BatchInput
}
export interface HfUpload {
  status: 'running' | 'complete' | 'failed'
  taskId: string
  repo: string
  url: string | null
  error: string | null
  updatedAt: string
}
export interface Character {
  id: string
  name: string
  appearance_en: string
  voice_en: string
  dramatic_profile_zh?: string
  wardrobes: { id: string; description_en: string }[]
}
export interface PlaceOrProp {
  id: string
  name: string
  description_en: string
}
export interface Outline {
  id: string
  title: string
  hook: string
  summary: string
  cliffhanger: string
  start_state: string
  end_state: string
  source_ranges?: [number, number][]
  required_events?: string[]
}
export interface SeasonArtifact {
  paths?: Record<string, string>
  title: string
  logline: string
  style_en: string
  render_style_en?: string
  characters: Character[]
  locations: PlaceOrProp[]
  props: PlaceOrProp[]
  episodes: Outline[]
  season_bible: string
  quality: unknown
  scope: unknown
}
export interface StoryEvent {
  id: string
  action_zh?: string
  speaker_id?: string
  text_zh?: string
  voiceover?: boolean
}
export interface Shot {
  id: string
  scene_id: string
  location_id: string
  time_of_day: string
  duration: number
  characters: { id: string; wardrobe_id: string }[]
  prop_ids: string[]
  story_events: StoryEvent[]
  dialogue: { speaker_id: string; text_zh: string; delivery_en: string }[]
  visual_en: string
  camera_en: string
  soundscape_en: string
  first_frame_prompt_en: string
  scene_anchor_shot_id: string
}
export interface PackageShot {
  id: string
  prompt: string
  duration: number
  seed: number
  asset_bindings: { asset_id: string; path: string; role: string; prompt_ref: string }[]
}
export interface SceneDesignShot extends Pick<
  Shot,
  'duration' | 'camera_en' | 'visual_en' | 'soundscape_en' | 'first_frame_prompt_en'
> {
  id: string
  character_ids: string[]
  prop_ids: string[]
  event_refs: { event_id: string; delivery_en?: string }[]
}
export interface EpisodeArtifact {
  scriptRelPath?: string
  relPath?: string
  id: string
  title: string
  synopsis: string
  script: string
  shots: Shot[]
  packageShots: PackageShot[]
  sceneIds: string[]
  shotCount: number
  frameProgress: Progress
  duration: number
  opening?: { events?: StoryEvent[] }
  plan?: { scenes?: { id: string; location_id: string; events?: StoryEvent[]; beats?: unknown[] }[] }
  hasSample: boolean
}
export interface MediaRef {
  relPath?: string
  thumbUrl?: string
  originalUrl?: string
  originalRelPath?: string
  url: string
  label: string
  path: string
  assetIds: string[]
}
export interface ImageAsset {
  relPath?: string
  step?: number
  asset_id: string
  purpose: string
  path: string
  title: string
  media: MediaRef
  prompt_en: string
  episode_id?: string
  shot_id?: string
  scene_id?: string
  scene_anchor_shot_id?: string
  reference_asset_ids: string[]
  mode: string
  status: string
}
interface RecordBase {
  relPath?: string
  replayOnly?: boolean
  relPaths?: string[]
  step?: number
  id: string
  taskId: string
  episodeId?: string
  nodeId: string
  label: string
  attempt: number
  version: number
  status: 'success' | 'retry' | 'failed' | 'running' | 'pending'
  model: string
  params: Params
  startedAt: string
  elapsedSeconds: number
  error?: string
  origin: 'archive' | 'revision' | 'sample' | 'simulation' | 'reconstructed'
  files: string[]
}
export interface DeepSeekCall extends RecordBase {
  kind: 'deepseek_llm'
  rawRequest?: unknown
  rawResponse?: unknown
  rerunPayload?: unknown
  earlierAttempts?: DeepSeekCall[]
  systemSkill: string
  systemTemplate: string
  templatePath: string
  userPayload: unknown
  responseJson: Record<string, unknown>
  usage: Record<string, number>
  reasoningChars: number
  checkIssues: { code: string; message: string; severity: string }[]
}
export interface CodexCall extends RecordBase {
  kind: 'codex_cli'
  workerId: string
  commandSh: string
  workerPromptMd: string
  toolArgsPrompt: string
  referencedImages: MediaRef[]
  referenceSheets: MediaRef[]
  outputImage: MediaRef
  toolArgs: Record<string, unknown>
  workerResult?: string
  workerJob: unknown
  workerStatusJson: unknown
  receipt: unknown
}
export interface GptCall extends RecordBase {
  kind: 'gpt_image' | 'qwen_image'
  rawRequest?: unknown
  rawResponse?: unknown
  compiledPrompt: string
  referencedImages: MediaRef[]
  outputImage: MediaRef
  size: string
  quality: string
  complexity: string
  requestId: string
  usage: Record<string, number>
}
export type CallRecord = DeepSeekCall | CodexCall | GptCall
export interface LocalArtifact extends RecordBase {
  kind: 'local'
  referencedImages?: MediaRef[]
  contents: Record<string, unknown>
  upstream: string[]
  compiledPrompt?: string
  outputImage?: MediaRef
}
export type Trace = CallRecord | LocalArtifact
export type TraceHeader = RecordBase & { kind: Trace['kind']; workerId?: string }
export interface TaskDetail<R extends TraceHeader = TraceHeader> {
  selectedEpisode?: string
  task: DramaTask
  season: SeasonArtifact | null
  episodes: EpisodeArtifact[]
  assets: ImageAsset[]
  records: R[]
  activeVersions: Record<string, string>
  dependencies: Record<string, string[]>
}
export interface PromptTemplateFile {
  path: string
  content: string
  original: string
}
export interface StudioData {
  tasks: DramaTask[]
  templates: PromptTemplateFile[]
  settings: Settings
}
export interface RerunInput {
  kind: CallKind
  model: string
  prompt: string
  params: Params
  systemSkill: string
  userPayload: unknown
  attachments: MediaRef[]
}
export type OpenRecord = (id: string, tab?: 'request' | 'result' | 'edit') => void

export interface NativeShot {
  id: string; scene_id: string; first_frame_prompt_en: string; visual_en: string
  story_events?: StoryEvent[]; dialogue?: StoryEvent[]; beat_zh?: string; action_start_zh?: string
}
export interface RewriteShot { id: string; scene: string; raw: NativeShot; h3: string; frame: MediaRef }
