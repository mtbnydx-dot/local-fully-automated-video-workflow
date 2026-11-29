import argparse
import asyncio
import json
from typing import Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from .artifacts import detail
from .catalog import discover, summary, task_for
from .files import IMAGE_EXTENSIONS, TEXT_EXTENSIONS, ROOT, STORE, browse, project_file, relative, save_template, templates, thumbnail, write_json
from .jobs import delete_task, image_config, resume, save_edits, start_batch, start_steps, stop, task_edits
from .hf import router as hf_router
from .novels import router as novel_router
from .live import active_runs, take_over
from .records import call_index
from .rewrites import router as rewrite_router
from .schema import Batch, Edit, Resume, RunSteps, Settings, TaskEdits, settings
from .trials import codex_status, image_trial, last_trial, script_trial
from .scripts import current_payload
from .versions import adopt, rerun_nodes, start_revision

app = FastAPI(title="DramaFlow Studio")
app.add_middleware(GZipMiddleware, minimum_size=2048, compresslevel=3)
app.include_router(rewrite_router)
app.include_router(hf_router)
app.include_router(novel_router)
app.get("/api/dry-run/last")(last_trial)
app.post("/api/dry-run/script")(script_trial)
app.post("/api/dry-run/image")(image_trial)
app.post("/api/dry-run/codex/check")(codex_status)


def bad_input(request, exc):
    return JSONResponse(status_code=400, content={"detail": str(exc)})


for error in (ValueError, argparse.ArgumentTypeError):
    app.add_exception_handler(error, bad_input)


@app.exception_handler(FileNotFoundError)
def missing_file(request, exc):
    return JSONResponse(status_code=404, content={"detail": f"文件不存在 · {exc}"})


@app.get("/api/tasks")
def tasks():
    all_tasks = discover()
    live = active_runs(all_tasks.values())
    return sorted((summary(t, live=live.get(t.id)) for t in all_tasks.values()), key=lambda t: t["updatedAt"], reverse=True)


@app.post("/api/tasks/start", status_code=202)
def start(batch: Batch):
    return {"id": start_batch(batch)}


@app.get("/api/tasks/{key}")
def get_task(key: str, episode: str | None = None):
    task = task_for(key)
    return detail(task, episode, active_runs([task]).get(key))


@app.get("/api/tasks/{key}/calls")
def calls(key: str):
    return list(call_index(task_for(key)).rows.values())


@app.get("/api/tasks/{key}/calls/{record}")
def call(key: str, record: str):
    task = task_for(key)
    index = call_index(task)
    if record not in index.rows:
        raise HTTPException(404, "调用不存在")
    node = index.rows[record]["nodeId"]
    versions = [index.full(k) for k, row in index.rows.items() if row["nodeId"] == node]
    if any(p.parent.name != node for p in task.revisions.glob("*/active.json")):
        for version in versions:
            if version["kind"] == "deepseek_llm":
                version["rerunPayload"] = current_payload(task, node, version["userPayload"])
    return versions


@app.post("/api/tasks/{key}/rerun/{kind}", status_code=202)
def rerun(key: str, kind: Literal["script", "image"], edit: Edit):
    try:
        return {"id": start_revision(task_for(key), edit, kind)}
    except KeyError as exc:
        raise HTTPException(400, f"请求中缺少节点或参数 {exc}") from exc


class Downstream(BaseModel):
    nodes: list[str]


@app.post("/api/tasks/{key}/rerun-downstream", status_code=202)
def rerun_downstream(key: str, data: Downstream):
    return rerun_nodes(task_for(key), data.nodes)


class Selection(BaseModel):
    recordId: str


@app.post("/api/tasks/{key}/adopt")
def select(key: str, body: Selection):
    try:
        return adopt(task_for(key), body.recordId)
    except KeyError as exc:
        raise HTTPException(400, f"归档缺少节点或字段 {exc}") from exc


@app.get("/api/media")
def get_media(path: str, w: int | None = Query(default=None, ge=1, le=4096), fmt: Literal["webp"] = "webp", v: str = ""):
    image = project_file(path, IMAGE_EXTENSIONS)
    return FileResponse(thumbnail(image, w) if w else image,
                        headers={"Cache-Control": "public, max-age=31536000, immutable" if w or v else "no-cache"})


@app.get("/api/fs")
def filesystem(path: str = ".", suffixes: str = ""):
    return browse(path, {s.strip().lower() for s in suffixes.split(",") if s.strip()})


@app.get("/api/fs/text")
def get_text(path: str):
    file = project_file(path, TEXT_EXTENSIONS)
    return {"relPath": relative(file), "text": file.read_text(encoding="utf-8-sig")}


@app.get("/api/tasks/{key}/options")
def options(key: str):
    return task_edits(task_for(key))


@app.put("/api/tasks/{key}/options")
def edit_options(key: str, data: TaskEdits, backfill: bool = True):
    return {"saved": True, "status": save_edits(task_for(key), data, resume_backfill=backfill)}


@app.post("/api/tasks/{key}/resume", status_code=202)
def continue_task(key: str, data: Resume):
    resume(task_for(key), data.mode, data.stopAt)
    return {"id": key}


@app.post("/api/tasks/{key}/takeover")
def takeover_task(key: str):
    take_over(task_for(key))
    return {"id": key}


@app.post("/api/tasks/{key}/run-steps", status_code=202)
def custom_steps(key: str, data: RunSteps):
    start_steps(task_for(key), data)
    return {"id": key}


@app.post("/api/tasks/{key}/stop")
def stop_task(key: str):
    stop(task_for(key))
    return {"id": key}


@app.delete("/api/tasks/{key}")
def remove_task(key: str):
    return delete_task(task_for(key))


@app.get("/api/tasks/{key}/logs")
def logs(key: str, after: str = "{}"):
    task = task_for(key)
    positions = json.loads(after)
    sources = [task.store / "worker.log", task.work / "api/events.jsonl", *(r / "events.jsonl" for r in task.images)]
    entries = []
    for file in sources:
        if not file.is_file():
            continue
        name = relative(file)
        size = file.stat().st_size
        offset = positions.get(name, max(0, size - 8192))
        if size != offset:
            with file.open("rb") as log:
                log.seek(offset)
                chunk = log.read(65536)
                entries.append({"relPath": name, "text": chunk.decode("utf-8", "replace")})
                offset = log.tell()
        positions[name] = offset
    return {"entries": entries, "after": positions}


@app.get("/api/prompts")
def get_prompts():
    return templates()


class Template(BaseModel):
    content: str


@app.put("/api/prompts/{path:path}")
def put_prompt(path: str, body: Template):
    save_template(path, body.content)
    return {"path": path}


@app.get("/api/settings")
def defaults():
    return settings()


@app.put("/api/settings")
def put_defaults(body: Settings):
    image_config("gpt", body)
    write_json(STORE / "settings.json", body.model_dump())
    return body


@app.get("/api/tasks/{key}/events")
def events(key: str, request: Request):
    task = task_for(key)
    sources = [run / "events.jsonl" for run in task.images]
    if task.script:
        sources.append(task.script / "api/events.jsonl")
    for provider in ("codex", "gpt"):
        path = ROOT / "runs/imagepipe" / key / provider / "events.jsonl"
        if path not in sources:
            sources.append(path)

    def files():
        stages = (ROOT / "runs/imagepipe" / key).glob("*/step*/events.jsonl")
        return [*dict.fromkeys([*sources, *stages]), *task.revisions.glob("*/*/api/events.jsonl"), *task.revisions.glob("*/*/image/events.jsonl")]

    async def stream():
        offsets = {p: p.stat().st_size for p in files() if p.is_file()}
        markers = [task.store / "job.json", task.store / "updated"]
        last = [p.stat().st_mtime_ns if p.exists() else 0 for p in markers]
        yield "event: ready\ndata: {}\n\n"
        while not await request.is_disconnected():
            for path in files():
                if not path.is_file() or path.stat().st_size == offsets.get(path, 0):
                    continue
                with path.open("rb") as log:
                    log.seek(offsets.get(path, 0))
                    for line in log:
                        if not line.endswith(b"\n"):
                            break
                        offsets[path] = log.tell()
                        yield "data: " + line.decode().strip() + "\n\n"
            stamp = [p.stat().st_mtime_ns if p.exists() else 0 for p in markers]
            if stamp != last:
                last = stamp
                yield 'data: {"event":"studio_updated"}\n\n'
            await asyncio.sleep(1)
    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


dist = ROOT / "studio/web/dist"
if dist.is_dir():
    app.mount("/", StaticFiles(directory=dist, html=True), name="studio")
