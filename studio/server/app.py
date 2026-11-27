import argparse
import asyncio
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from .artifacts import detail
from .catalog import discover, summary
from .files import IMAGE_EXTENSIONS, ROOT, STORE, project_file, save_template, templates, write_json
from .jobs import image_config, start_batch
from .records import CallIndex
from .schema import Batch, Edit, Settings, settings
from .scripts import current_payload
from .versions import adopt, start_revision

app = FastAPI(title="DramaFlow Studio")


def task_for(key):
    task = discover().get(key)
    if task is None:
        raise HTTPException(404, "任务不存在")
    return task


def bad_input(request, exc):
    return JSONResponse(status_code=400, content={"detail": str(exc)})


for error in (ValueError, argparse.ArgumentTypeError):
    app.add_exception_handler(error, bad_input)


@app.exception_handler(FileNotFoundError)
def missing_file(request, exc):
    return JSONResponse(status_code=404, content={"detail": f"文件不存在 · {exc}"})


@app.get("/api/tasks")
def tasks():
    return sorted((summary(t) for t in discover().values()), key=lambda t: t["updatedAt"], reverse=True)


@app.post("/api/tasks/start", status_code=202)
def start(batch: Batch):
    return {"id": start_batch(batch)}


@app.get("/api/tasks/{key}")
def get_task(key: str, episode: str | None = None):
    return detail(task_for(key), episode)


@app.get("/api/tasks/{key}/calls")
def calls(key: str):
    return list(CallIndex(task_for(key)).rows.values())


@app.get("/api/tasks/{key}/calls/{record}")
def call(key: str, record: str):
    task = task_for(key)
    index = CallIndex(task)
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


class Selection(BaseModel):
    recordId: str


@app.post("/api/tasks/{key}/adopt")
def select(key: str, body: Selection):
    try:
        return adopt(task_for(key), body.recordId)
    except KeyError as exc:
        raise HTTPException(400, f"归档缺少节点或字段 {exc}") from exc


@app.get("/api/media")
def get_media(path: str):
    return FileResponse(project_file(path, IMAGE_EXTENSIONS))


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
        return [*sources, *task.revisions.glob("*/*/api/events.jsonl"), *task.revisions.glob("*/*/image/events.jsonl")]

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
