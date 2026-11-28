"""Launch the existing CLIs and feed native Codex workers their pending image requests."""
import json
import os
import signal
import re
import subprocess
import sys
import time
from pathlib import Path

from dataclasses import asdict
from imagepipe.cli import _load_config
from imagepipe.models import ImageConfig, ImageTask
from imagepipe.plan import compile_plan
from scriptpipe.batch import parse_episode_range
from .files import ROOT, STORE, TEXT_EXTENSIONS, manifest, now, project_file, read, relative, template_paths, text_file, write_json
from .schema import Batch, TaskEdits
from .steps import SCRIPT_STEPS, image_step


def launch(directory, *args):
    with (directory / "worker.log").open("a") as log:
        return subprocess.Popen([sys.executable, "-u", "-m", "studio.server.worker", *args], cwd=ROOT,
                         stdout=log, stderr=subprocess.STDOUT, start_new_session=True)


def start_batch(batch: Batch):
    if batch.episodes:
        selected = parse_episode_range(batch.episodes)
        if int(selected[-1][2:]) > batch.episodeCount:
            raise ValueError("生图集数超出本季范围")
    if batch.scope == "chapters" and batch.chapterLast < batch.chapterFirst:
        raise ValueError("结束章需大于等于起始章")
    validate_edits(batch, batch.imageProvider)
    slug = re.sub(r"[^\w-]+", "-", batch.title.strip()).strip("-") or "drama"
    key = f"{slug}-{time.time_ns()}"
    directory = STORE / key
    if batch.sourceText is None:
        source = project_file(batch.sourceFile, TEXT_EXTENSIONS)
        directory.mkdir(parents=True)
    else:
        directory.mkdir(parents=True)
        source = directory / (Path(batch.sourceFile).stem + ".txt")
        source.write_text(batch.sourceText, encoding="utf-8")
    stop = batch.settings.script.stop_after
    target = batch.stopAt or (SCRIPT_STEPS.index(stop) + 1 if stop else 11)
    write_json(directory / "batch.json", batch.model_dump(exclude={"sourceText", "prompts", "notes"}) | {
        "sourceFile": relative(source), "stopAt": target, "notesPath": relative(directory / "notes.md"),
        "promptsPath": relative(directory / "prompts.json")})
    (directory / "notes.md").write_text(batch.notes, encoding="utf-8")
    write_json(directory / "prompts.json", batch.prompts)
    start_segment(directory, target, {"completedStep": 0, "startedAt": now(), "elapsedSeconds": 0})
    return key


def validate_edits(data, provider):
    unknown = data.prompts.keys() - template_paths().keys()
    if unknown:
        raise ValueError("未知任务模板 " + ", ".join(unknown))
    image_config(provider, data.settings)


def task_edits(task):
    batch = read(task.store / "batch.json")
    if not batch:
        raise ValueError("请选择自动化任务")
    return dict(notes=text_file(task.store / "notes.md"), prompts=manifest(task.store / "prompts.json"),
                settings=batch["settings"])


def save_edits(task, data: TaskEdits):
    batch = read(task.store / "batch.json")
    if not batch:
        raise ValueError("请选择自动化任务")
    validate_edits(data, batch["imageProvider"])
    write_json(task.store / "prompts.json", data.prompts)
    (task.store / "notes.md").write_text(data.notes, encoding="utf-8")
    write_json(task.store / "batch.json", batch | {"settings": data.settings.model_dump(), "notesPath": relative(task.store / "notes.md")})


def start_segment(directory, target, job):
    write_json(directory / "job.json", job | {"status": "running", "targetStep": target, "phase": "",
               "segmentStarted": time.time(), "currentStep": min(11, job["completedStep"] + 1), "error": None})
    process = launch(directory, "batch", directory.name)
    (directory / "worker.pid").write_text(str(process.pid))


def resume(task, target):
    job = read(task.store / "job.json", {})
    if not job or job.get("status") == "running":
        raise ValueError("请选择已停靠的自动化任务")
    if "completedStep" not in job:
        stop = manifest(task.store / "batch.json")["settings"]["script"]["stop_after"]
        job["completedStep"] = SCRIPT_STEPS.index(stop) + 1 if stop else (11 if job["status"] == "complete" else 0)
    if target <= job["completedStep"]:
        raise ValueError("续跑终点须在已完成步骤之后")
    start_segment(task.store, target, job)


def stop(task):
    job = read(task.store / "job.json", {})
    if not job:
        from .live import pause_external
        pause_external(task)
        return
    if job.get("status") != "running":
        raise ValueError("该任务当前没有运行中的后台进程")
    if job.get("phase") == "scriptpipe":
        from .catalog import summary
        step = next(s["number"] for s in summary(task)["steps"] if s["status"] == "running")
        job.update(currentStep=step, completedStep=step-1)
    pid = int((task.store / "worker.pid").read_text())
    try:
        os.killpg(pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    elapsed = job.get("elapsedSeconds", 0) + time.time() - job["segmentStarted"]
    write_json(task.store / "job.json", job | {"status": "paused", "interrupted": True, "elapsedSeconds": round(elapsed, 2)})
    (task.store / "updated").touch()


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
    worker_dir = run / "cli_workers"
    if (worker_dir / "jobs.json").exists():
        worker_dir = run / f"cli_workers_{time.time_ns()}"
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
            states = manifest(run / "state.json").get("tasks", {})
            pending = [asset for asset, state in states.items() if state["status"] == "waiting_for_tool"
                       and asset not in assigned and not (run / "responses" / (asset + ".json")).is_file()]
            if pending:
                handoff = run / "studio_handoff.json"
                write_json(handoff, {"run_dir": str(run), "remaining_asset_ids": pending})
                prepared = subprocess.check_output([sys.executable, str(ROOT / "scripts/prepare_codex_image_jobs.py"),
                    str(handoff), "--output", str(worker_dir), "--jobs-per-worker", str(codex.jobs_per_worker),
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


def run_script(task, data, target):
    script = data.settings.script
    saved = manifest(task.store / "batch.json")
    cwd = saved.get("scriptCwd", ROOT)
    if "scriptArgs" in saved:
        args = iter(saved["scriptArgs"])
        command = [sys.executable, "-m", "scriptpipe"]
        for arg in args:
            if arg in {"--model", "--reasoning-effort", "--max-tokens", "--concurrency", "--long-review", "--stop-after", "--notes", "--prompt-overrides"}:
                next(args)
            else:
                command.append(arg)
    else:
        command = [sys.executable, "-m", "scriptpipe", "--source", data.sourceFile, "--output", str(task.script),
                   "--delivery", str(task.package), "--episodes", str(data.episodeCount), "--episode-minutes", str(data.episodeMinutes)]
        if data.scope == "book":
            command += ["--whole-book", str(data.seasonNumber)]
        elif data.scope == "chapters":
            command += ["--chapters", str(data.chapterFirst), str(data.chapterLast)]
    command += ["--model", script.model, "--reasoning-effort", script.reasoning_effort, "--max-tokens", str(script.max_tokens),
                "--concurrency", str(script.concurrency), "--long-review", script.long_review]
    if target < 7:
        command += ["--stop-after", SCRIPT_STEPS[target - 1]]
    if (task.store / "notes.md").exists():
        command += ["--notes", str(task.store / "notes.md")]
    if (task.store / "prompts.json").exists():
        command += ["--prompt-overrides", str(task.store / "prompts.json")]
    subprocess.run(command, cwd=cwd, check=True)


def run_batch(task):
    data = Batch.model_validate(read(task.store / "batch.json"))
    job_file = task.store / "job.json"
    job = read(job_file)
    target = job["targetStep"]
    completed = job["completedStep"]
    if completed < 7:
        job.update(phase="scriptpipe", interrupted=False)
        write_json(job_file, job)
        run_script(task, data, min(target, 7))
        completed = min(target, 7)
        job.update(completedStep=completed, currentStep=completed)
        write_json(job_file, job)
    if target <= 7:
        return
    config = image_config(data.imageProvider, data.settings)
    episodes = parse_episode_range(data.episodes) if data.episodes else None
    plan = compile_plan(task.package, config, episodes, prompt_overrides=manifest(task.store / "prompts.json"))
    slots = {s["asset_id"]: s for s in task.slots}
    tasks = {t.asset_id: t for t in plan.tasks}
    levels = {k: image_step(slots[k], t.reference_ids, slots) for k, t in tasks.items()}
    for step in range(max(8, completed + 1), target + 1):
        job.update(phase="imagepipe", currentStep=step, interrupted=False)
        write_json(job_file, job)
        chosen = {k for k, level in levels.items() if level == step}
        stack = list(chosen)
        while stack:
            for ref in tasks[stack.pop()].reference_ids:
                if ref not in chosen:
                    chosen.add(ref)
                    stack.append(ref)
        if chosen:
            run = ROOT / "runs/imagepipe" / task.id / data.imageProvider / f"step{step:02d}"
            write_json(run / "tasks.json", {"package_root": str(task.package), "config": config.model_dump(),
                "tasks": [asdict(t) for t in plan.tasks if t.asset_id in chosen],
                "copies": [asdict(c) for c in plan.copies if c.asset_id in chosen]})
            run_images([sys.executable, "-m", "imagepipe", "resume", str(run)], run,
                       data.settings.codex if data.imageProvider == "codex" else None)
        job["completedStep"] = step
        write_json(job_file, job)


def single_image(directory, package, node, prompt, paths, config, codex=None):
    refs = [ImageTask(f"input-{i}", "reference", "", [], str(path), 0) for i, path in enumerate(paths)]
    item = ImageTask(node, "edit" if refs else "text", prompt, [r.asset_id for r in refs], str(directory / "output.png"), 0)
    run = directory / "image"
    write_json(run / "tasks.json", {"package_root": str(package), "tasks": [asdict(t) for t in [*refs, item]],
                                    "copies": [], "config": config.model_dump()})
    try:
        run_images([sys.executable, "-m", "imagepipe", "resume", str(run)], run, codex)
    finally:
        state = read(run / "state.json", {}).get("tasks", {}).get(node, {})
        if state.get("error"):
            raise RuntimeError(state["error"])
    return state
