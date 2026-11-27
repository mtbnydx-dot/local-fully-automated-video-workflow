# DramaFlow Studio

在仓库根目录运行。适配服务使用项目的 Python 虚拟环境，前端开发服务器将 `/api` 转发到本机 8786 端口。

```bash
.venv/bin/python -m pip install -r studio/server/requirements.txt
npm --prefix studio/web ci
npm --prefix studio/web run build
.venv/bin/python -m uvicorn studio.server.app:app --host 127.0.0.1 --port 8786
```

打开 http://127.0.0.1:8786 查看工作台。开发前端时，在另一个终端运行 `npm --prefix studio/web run dev`，打开 http://127.0.0.1:5173。

- 大厅读取 `runs/scriptpipe`、`runs/imagepipe` 中记录的制作包路径以及季级交付目录。点开调用可查看磁盘中的完整请求、响应、worker 指令和图片。
- 批量任务调用仓库现有的 `scriptpipe` 和 `imagepipe`。DeepSeek 和 GPT Image 沿用仓库的 `.env` 配置。Codex 图像 worker 使用当前用户已登录的 `codex` 命令。
- 单节点的请求、候选产物和旧版保存在 `runs/studio/<任务>/revisions/<节点>/`。采用后更新实际剧本包或图像槽位。如果上游剧本改变了事件编号，界面会列出需要重跑的分镜。
- 模型默认参数保存在 `runs/studio/settings.json`。Prompt 工坊直接修改对应模板，旧内容位于 `studio/server/prompt_backups/`。批量任务和单节点重跑的后台输出保存在各自目录的 `worker.log`。
