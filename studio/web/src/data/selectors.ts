import type { DeepSeekCall, ImageAsset, SceneDesignShot, TaskDetail, Trace } from '../types'

export const stages = {
  reading: '原著阅读',
  season: '季级规划',
  openings: '开场编剧',
  plans: '分场规划',
  drafts: '分镜装配',
  review: '校验审阅',
  exported: '制作包导出',
} as const
export const kinds = { deepseek_llm: 'DS v4.1', codex_cli: 'Codex CLI', gpt_image: 'GPT Image', local: '本地产物' }
export const statuses = { success: '成功', retry: '重试通过', failed: '失败' }
export const purposes: Record<string, string> = {
  character_identity: '身份图',
  character_identity_and_wardrobe: '服装图',
  location_continuity_reference: '场景图',
  prop_continuity_reference: '道具图',
  first_frame: '首帧',
}
export function currentRecord(detail: TaskDetail, nodeId: string): Trace {
  return detail.records.find((record) => record.id === detail.activeVersions[nodeId])!
}
export function currentImage(detail: TaskDetail, asset: ImageAsset) {
  const record = currentRecord(detail, asset.asset_id)
  return 'outputImage' in record && record.outputImage ? record.outputImage : asset.media
}
export function sceneShots(detail: TaskDetail, record: DeepSeekCall) {
  const episode = detail.episodes.find((ep) => ep.id === record.episodeId)!
  const shots = episode.shots.filter((shot) => shot.scene_id === record.nodeId)
  // Scene calls number their shots locally. The assembled episode gives them their final IDs.
  return (record.responseJson.shots as SceneDesignShot[]).map((design, i) => ({
    ...shots[i],
    duration: design.duration,
    visual_en: design.visual_en,
    camera_en: design.camera_en,
    soundscape_en: design.soundscape_en,
    first_frame_prompt_en: design.first_frame_prompt_en,
  }))
}
export function relatedNodes(detail: TaskDetail, nodeId: string, direction: 'up' | 'down') {
  const found = new Set<string>()
  const stack = [nodeId]
  while (stack.length) {
    const id = stack.pop()!
    const neighbors =
      direction === 'up'
        ? detail.dependencies[id]
        : Object.keys(detail.dependencies).filter((key) => detail.dependencies[key].includes(id))
    for (const next of neighbors) {
      if (!found.has(next)) {
        found.add(next)
        stack.push(next)
      }
    }
  }
  return found
}
export function formattedDate(date: string) {
  return new Intl.DateTimeFormat('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }).format(new Date(date))
}
