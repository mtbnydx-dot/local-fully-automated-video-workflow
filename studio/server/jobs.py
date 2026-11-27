"""Launch the existing CLIs and feed native Codex workers their pending image requests."""
import json
import re
import subprocess
import sys
import time
from pathlib import Path

import yaml
from imagepipe.cli import _load_config
from imagepipe.models import ImageConfig
from imagepipe.tool_bridge import pending_requests
from scriptpipe.batch import parse_episode_range
from .files import ROOT, STORE, now, project_file, read, write_json
from .schema import Batch


def launch(directory, *args):
    with (directory / "worker.log").open("a") as log:
        subprocess.Popen([sys.executable, "-m", "studio.server.worker", *args], cwd=ROOT,
                         stdout=log, stderr=subprocess.STDOUT, start_new_session=True)


def start_batch(batch: Batch):
    if batch.episodes:
        selected = parse_episode_range(batch.episodes)
        if int(selected[-1][2:]) > batch.episodeCount:
            raise ValueError("生图集数超出本季范围")
    if batch.scope == "chapters" and batch.chapterLast < batch.chapterFirst:
        raise ValueError("结束章需大于等于起始章")
    image_config(batch.imageProvider, batch.settings)
    slug = re.sub(r"[^\w-]+", "-", batch.title.strip()).strip("-") or "drama"
    key = f"{slug}-{time.time_ns()}"
    directory = STORE / key
    if batch.sourceText is None:
        source = project_file(batch.sourceFile, {".md", ".txt"})
        directory.mkdir(parents=True)
    else:
        directory.mkdir(parents=True)
        source = directory / (Path(batch.sourceFile).stem + ".txt")
        source.write_text(batch.sourceText, encoding="utf-8")
    write_json(directory / "batch.json", batch.model_dump(exclude={"sourceText"}) | {"sourceFile": str(source)})
    write_json(directory / "job.json", {"status": "running", "phase": "scriptpipe", "startedAt": now()})
    launch(directory, "batch", key)
    return key


def image_config(provider, settings):
    config = _load_config(ROOT / ("configs/imagepipe_codex.yaml" if provider == "codex" else "configs/imagepipe.yaml"), provider)
    if provider == "codex":
        config.scheduler.max_active_jobs = settings.codex.max_active_jobs
        config.continuity["auto_scene_anchors"] = settings.codex.auto_scene_anchors
    else:
        gpt = settings.gpt
        config.generation = config.generation.model_copy(update=gpt.model_dump(include={"model", "quality", "complexity", "native_width", "native_height"}))
        config.scheduler.images_per_minute = gpt.images_per_minute
        config.api.max_reference_images = gpt.max_reference_images
    config.api.env_file = str((ROOT / config.api.env_file).resolve())
    return ImageConfig.model_validate(config.model_dump())


def run_images(command, run, codex=None):
    if codex is None:
        subprocess.run(command, cwd=ROOT, check=True)
        return
    process = subprocess.Popen(command, cwd=ROOT)
    workers = {}
    assigned = set()
    try:
        while process.poll() is None:
            for worker in list(workers):
                proc, assets = workers[worker]
                if proc.poll() is None:
                    continue
                del workers[worker]
                missing = [asset for asset in assets if not (run / "responses" / (asset + ".json")).exists()]
                if missing:
                    log = (worker / "stderr.log").read_text() if (worker / "stderr.log").exists() else ""
                    raise RuntimeError(f"Codex {worker.name} 未返回 {', '.join(missing)}。{log[-1200:]} 日志 {worker}")
            pending = [item["asset_id"] for item in pending_requests(run) if item["asset_id"] not in assigned]
            if pending:
                handoff = run / "studio_handoff.json"
                write_json(handoff, {"run_dir": str(run), "remaining_asset_ids": pending})
                prepared = subprocess.check_output([sys.executable, str(ROOT / "scripts/prepare_codex_image_jobs.py"),
                    str(handoff), "--output", str(run / "cli_workers"), "--jobs-per-worker", str(codex.jobs_per_worker),
                    "--model", codex.model, "--effort", codex.effort], cwd=ROOT, text=True)
                for item in json.loads(prepared)["new_workers"]:
                    path = Path(item["command_path"])
                    workers[path.parent] = (subprocess.Popen(["bash", str(path)], cwd=ROOT), item["asset_ids"])
                    assigned.update(item["asset_ids"])
            time.sleep(1)
        if process.returncode:
            raise RuntimeError(f"imagepipe 退出码 {process.returncode}，见 {run}/report.json")
        for proc, _ in workers.values():
            proc.wait()
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait()
        for proc, _ in workers.values():
            if proc.poll() is None:
                proc.terminate()
                proc.wait()


def run_batch(task):
    data = Batch.model_validate(read(task.store / "batch.json"))
    script = data.settings.script
    command = [sys.executable, "-m", "scriptpipe", "--source", data.sourceFile, "--output", str(task.script),
               "--delivery", str(task.package), "--episodes", str(data.episodeCount), "--episode-minutes", str(data.episodeMinutes),
               "--model", script.model, "--reasoning-effort", script.reasoning_effort, "--max-tokens", str(script.max_tokens),
               "--concurrency", str(script.concurrency), "--long-review", script.long_review]
    if data.scope == "book":
        command += ["--whole-book", str(data.seasonNumber)]
    elif data.scope == "chapters":
        command += ["--chapters", str(data.chapterFirst), str(data.chapterLast)]
    if script.stop_after:
        command += ["--stop-after", script.stop_after]
    subprocess.run(command, cwd=ROOT, check=True)
    if script.stop_after:
        return
    write_json(task.store / "job.json", {"status": "running", "phase": "imagepipe"})
    run = ROOT / "runs/imagepipe" / task.id / data.imageProvider
    config = image_config(data.imageProvider, data.settings)
    path = task.store / "image.yaml"
    path.write_text(yaml.safe_dump(config.model_dump(), allow_unicode=True, sort_keys=False))
    command = [sys.executable, "-m", "imagepipe", "run", str(task.package), "--provider", data.imageProvider,
               "--config", str(path), "--output", str(run)]
    if data.episodes:
        command += ["--episodes", data.episodes]
    run_images(command, run, data.settings.codex if data.imageProvider == "codex" else None)
