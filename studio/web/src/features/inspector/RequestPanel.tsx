import { CodeBlock } from '../../components/CodeBlock'
import { MediaGallery } from '../../components/Media'
import type { OpenRecord, TaskDetail, Trace } from '../../types'

export default function RequestPanel({
  record: r,
  detail,
  open,
}: {
  record: Trace
  detail: TaskDetail
  open: OpenRecord
}) {
  if (r.kind === 'deepseek_llm') {
    const request = r.rawRequest ?? {
      model: r.model,
      messages: [
        { role: 'system', content: r.systemSkill + '\n\n# 当前阶段任务\n\n' + r.systemTemplate },
        { role: 'user', content: JSON.stringify(r.userPayload) },
      ],
      ...r.params,
      thinking: { type: 'enabled' },
      stream: true,
      stream_options: { include_usage: true },
    }
    return (
      <>
        <details className="request-fold">
          <summary>System · SKILL.md</summary>
          <CodeBlock title="skills/short-drama-writing/SKILL.md" value={r.systemSkill} />
        </details>
        <details className="request-fold" open>
          <summary>System · 阶段模板</summary>
          <CodeBlock title={r.templatePath} value={r.systemTemplate} />
        </details>
        <details className="request-fold" open>
          <summary>User · Payload JSON</summary>
          <CodeBlock title="messages[1].content" value={r.userPayload} />
        </details>
        {r.earlierAttempts?.map((attempt, i) => <details key={i} className="request-fold"><summary>此前的调用尝试 {i + 1}</summary>
          <CodeBlock title="请求" value={attempt.rawRequest} /><CodeBlock title="响应" value={attempt.rawResponse} />
        </details>)}
        <details className="request-fold">
          <summary>完整请求</summary>
          <CodeBlock title="chat/completions" value={request} />
        </details>
      </>
    )
  }
  if (r.kind === 'local')
    return (
      <>
        <p className="notice">
          {r.outputImage
            ? '这是制作包的图像槽位。下方展示素材路径和编译后的提示词。'
            : '该步骤由本地程序生成。相关模型请求可从下列上游节点打开。'}
        </p>
        {r.compiledPrompt && <CodeBlock title="tasks.json · prompt" value={r.compiledPrompt} />}
        {r.upstream.filter(id => detail.activeVersions[id]).map((id) => (
          <button className="path-link" key={id} onClick={() => open(detail.activeVersions[id])}>
            {id} ↗
          </button>
        ))}
        <CodeBlock title="来源记录" value={r.contents} />
      </>
    )
  return (
    <>
      {r.kind === 'codex_cli' ? (
        <>
          <h3 className="subheading">Codex CLI · {r.workerId}</h3>
          <details className="request-fold">
            <summary>Worker 命令与指令</summary>
            <CodeBlock title="command.sh" value={r.commandSh} />
            <CodeBlock title="prompt.md" value={r.workerPromptMd} />
            <CodeBlock title="jobs.json · 当前任务" value={r.workerJob} />
          </details>
          <CodeBlock title="tool_args.prompt" value={r.toolArgsPrompt} />
          <details className="request-fold">
            <summary>完整工具参数</summary>
            <CodeBlock title="image_gen.imagegen" value={r.toolArgs} />
          </details>
        </>
      ) : (
        <>
          {!r.rawRequest && <small>按该次归档参数还原的请求</small>}
          <CodeBlock title="compiled prompt" value={r.compiledPrompt} />
          <CodeBlock
            title={r.kind === 'qwen_image' ? 'Qwen · 归档任务参数' : r.referencedImages.length ? '/v1/images/edits' : '/v1/images/generations'}
            value={r.rawRequest ?? {
              model: r.model,
              prompt: r.compiledPrompt,
              ...r.params,
              n: 1,
              output_format: 'png',
              background: 'opaque',
              ...(r.referencedImages.length ? { 'image[]': r.referencedImages.map((ref) => ref.path) } : {}),
            }}
          />
        </>
      )}
      <h3 className="subheading">
        输入参考图 <small>{r.referencedImages.length}</small>
      </h3>
      {r.referencedImages.length ? (
        <MediaGallery images={r.referencedImages} />
      ) : (
        <p className="muted">纯文本生图</p>
      )}
      {r.kind === 'codex_cli' && r.referenceSheets.length > 0 && (
        <>
          <h3 className="subheading">
            发送给工具的参考拼板 <small>{r.referenceSheets.length}</small>
          </h3>
          <MediaGallery images={r.referenceSheets} />
        </>
      )}
    </>
  )
}
