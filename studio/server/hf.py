"""Background uploads of episode deliveries to a Hugging Face dataset."""
import time
import traceback
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel
from starlette.background import BackgroundTask

from imagepipe.models import ImageConfig
from imagepipe.plan import compile_plan
from scriptpipe.batch import export_batch, format_episode_range, parse_episode_range
from scripts.hf_packages import DEFAULT_REPO, inspect_package, push_package, task_name, write_archive
from .catalog import task_for
from .files import ROOT, now, read, relative, write_json
from .jobs import launch
from .rewrites import delivery, episode_task

router = APIRouter(prefix="/api/tasks/{key}")


class UploadRequest(BaseModel):
    taskId: str | None = None
    repo: str = DEFAULT_REPO
    overwrite: bool = False


class TaskUploadRequest(UploadRequest):
    episodes: str | None = None


def upload_record(data, default_name):
    return {"status": "running", "taskId": task_name(data.taskId or default_name), "repo": data.repo,
            "url": None, "error": None, "updatedAt": now()}


@router.post("/episodes/{ep}/rewrites/{rid}/hf-upload", status_code=202)
def upload_rewrite(key: str, ep: str, rid: str, data: UploadRequest = UploadRequest()):
    folder, job, output = delivery(episode_task(key, ep), ep, rid)
    upload = upload_record(data, output.name)
    write_json(folder / "job.json", job | {"hfUpload": upload})
    launch(folder, "hf-rewrite", key, rid, *(["--overwrite"] if data.overwrite else []))
    return upload


@router.get("/hf-uploads")
def uploads(key: str):
    return read(task_for(key).store / "hf_uploads.json", [])


@router.get("/delivery-download")
def download_delivery(key: str):
    job = read(task_for(key).store / "job.json", {})
    if not job.get("delivery"):
        raise HTTPException(404, "本任务尚未导出独立剧本包")
    source = ROOT / job["delivery"]
    _, links = inspect_package(source)
    temporary = TemporaryDirectory()
    path = Path(temporary.name) / (source.name + ".tar")
    write_archive(path, source, source.name, links)
    return FileResponse(path, media_type="application/x-tar", filename=path.name,
                        background=BackgroundTask(temporary.cleanup))


@router.post("/hf-upload", status_code=202)
def upload_task(key: str, data: TaskUploadRequest = TaskUploadRequest()):
    task = task_for(key)
    overview = read(task.package / "overview.json", {})
    available = [ep["id"] for ep in overview.get("episodes", [])]
    if not available:
        raise ValueError("请先导出任务剧本包")
    episodes = parse_episode_range(data.episodes) if data.episodes else available
    missing = set(episodes) - set(available)
    if missing:
        raise ValueError("剧本包缺少所选剧集 " + ", ".join(sorted(missing)))
    deliveries = ROOT / "deliveries"
    independent = task.package.is_relative_to(deliveries)
    name = task.package.name if independent else key
    if episodes != available:
        name += "_" + format_episode_range(episodes)
    upload = upload_record(data, name)
    output = task.package if independent and episodes == available else deliveries / upload["taskId"]
    if output == task.package and episodes != available:
        raise ValueError("请给所选集数指定独立的任务名")
    upload.update(id=str(time.time_ns()), episodes=episodes, directory=relative(output))
    path = task.store / "hf_uploads.json"
    write_json(path, [upload, *read(path, [])])
    launch(task.store, "hf-upload", key, upload["id"], *(["--overwrite"] if data.overwrite else []))
    return upload


def task_delivery(task, upload):
    output = ROOT / upload["directory"]
    episodes = upload["episodes"]
    if output == task.package:
        return output
    existing = read(output / "overview.json")
    if existing:
        source = read(task.package / "overview.json")
        if existing["title"] != source["title"] or [ep["id"] for ep in existing["episodes"]] != episodes:
            raise ValueError("同名交付目录属于其他剧本或集数，请另选任务名")
        return output
    plan = compile_plan(task.package, ImageConfig(), episodes)
    export_batch(task.package, output, episodes, [item.asset_id for item in plan.tasks])
    return output


def run_upload(task, mode, record_id, *flags):
    rewrite = mode == "hf-rewrite"
    path = (task.store / "rewrites" / record_id / "job.json") if rewrite else task.store / "hf_uploads.json"
    saved = read(path)
    upload = saved["hfUpload"] if rewrite else next(row for row in saved if row["id"] == record_id)
    try:
        package = ROOT / saved["output"] if rewrite else task_delivery(task, upload)
        result = push_package(package, repo=upload["repo"], task_id=upload["taskId"], overwrite="--overwrite" in flags)
        upload.update(status="complete", url=result["url"])
    except Exception as exc:
        traceback.print_exc()
        upload.update(status="failed", error=str(exc))
    upload["updatedAt"] = now()
    current = read(path)
    if rewrite:
        current["hfUpload"] = upload
    else:
        next(row for row in current if row["id"] == record_id).update(upload)
    write_json(path, current)
