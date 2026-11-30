"""Launch the existing CLIs and feed native Codex workers their pending image requests."""
import json
import os
import signal
import shutil
import re
import subprocess
import sys
import time
from pathlib import Path

from dataclasses import asdict
from imagepipe.cli import _load_config
from imagepipe.delivery import copy_asset
from imagepipe.models import ImageConfig, ImageTask
from imagepipe.plan import compile_plan
from scriptpipe.batch import export_batch, format_episode_range, parse_episode_range
from .files import ROOT, STORE, TEXT_EXTENSIONS, manifest, now, project_file, read, relative, template_paths, text_file, write_json
from .schema import Batch, RunSteps, TaskEdits, step_settings, step_prompts
from .steps import SCRIPT_STEPS, archived_step, completed_steps, remaining_steps, image_step
from .novels import reuse_reading


def launch(directory, *args):
    with (directory / "worker.log").open("a") as log:
        return subprocess.Popen([sys.executable, "-u", "-m", "studio.server.worker", *args], cwd=ROOT,
                         stdout=log, stderr=subprocess.STDOUT, start_new_session=True)


def start_batch(batch: Batch):
    for label, value in (("剧本", batch.scriptEpisodes), ("生图", batch.episodes)):
        if value:
            selected = parse_episode_range(value)
            if batch.episodeCount and int(selected[-1][2:]) > batch.episodeCount:
                raise ValueError(f"{label}集数超出本季范围")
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
    plan = plan_fields(batch)
    if "pauseSteps" not in batch.model_fields_set:
        stop = batch.settings.script.stop_after
        plan["pauseSteps"] = [batch.stopAt] if batch.stopAt else ([SCRIPT_STEPS.index(stop) + 1] if stop else [])
    if "skippedSteps" not in batch.model_fields_set and batch.settings.script.long_review == "off":
        plan["skippedSteps"] = [6]
    saved = batch.model_dump(exclude={"sourceText", "prompts", "notes", "stopAt"}) | plan | {
        "sourceFile": relative(source), "notesPath": relative(directory / "notes.md"),
        "promptsPath": relative(directory / "prompts.json")}
    write_json(directory / "batch.json", saved)
    (directory / "notes.md").write_text(batch.notes, encoding="utf-8")
    write_json(directory / "prompts.json", batch.prompts)
    reuse_reading(source, ROOT / "runs/scriptpipe" / key)
    resume_segment(directory, saved, {"completedSteps": [], "completedStep": 0, "startedAt": now(), "elapsedSeconds": 0}, "pause")
    return key


def validate_edits(data, provider):
    unknown = data.prompts.keys() - template_paths().keys()
    if unknown:
        raise ValueError("未知任务模板 " + ", ".join(unknown))
    image_config(provider, data.settings)


def plan_fields(data):
    configs = {str(step): config.model_dump(exclude_defaults=True, exclude_none=True)
               for step, config in data.stepConfigs.items()}
    return {"stepConfigs": {k: v for k, v in configs.items() if v},
            "pauseSteps": data.pauseSteps, "skippedSteps": data.skippedSteps}


def saved_plan(batch):
    return {"stepConfigs": batch.get("stepConfigs", {}),
            "pauseSteps": batch.get("pauseSteps", [batch["stopAt"]] if batch.get("stopAt") else []),
            "skippedSteps": batch.get("skippedSteps", [6] if batch["settings"]["script"]["long_review"] == "off" else [])}


def task_edits(task):
    batch = read(task.store / "batch.json")
    if not batch:
        raise ValueError("请选择自动化任务")
    return dict(notes=text_file(task.store / "notes.md"), prompts=manifest(task.store / "prompts.json"),
                settings=batch["settings"], **saved_plan(batch))


def saved_job(task):
    job = read(task.store / "job.json", {})
    if job and "completedStep" not in job:
        job["completedStep"] = 11 if job["status"] == "complete" else archived_step(task)
    return job


def save_edits(task, data: TaskEdits, *, resume_backfill=True):
    batch = read(task.store / "batch.json")
    job = saved_job(task)
    if not batch or job["status"] == "running":
        raise ValueError("请先停靠任务再保存设置")
    validate_edits(data, batch["imageProvider"])
    old = saved_plan(batch)
    finished = completed_steps(job, old["skippedSteps"])
    plan = old | {k: v for k, v in plan_fields(data).items() if k in data.model_fields_set}
    updated = batch | plan | {"settings": data.settings.model_dump(), "notesPath": relative(task.store / "notes.md")}
    write_json(task.store / "prompts.json", data.prompts)
    (task.store / "notes.md").write_text(data.notes, encoding="utf-8")
    write_json(task.store / "batch.json", updated)
    job["completedSteps"] = sorted(finished)
    pending = remaining_steps(job, updated)
    backfill = [n for n in pending if n in old["skippedSteps"] and
                (job["status"] == "complete" or n <= job["completedStep"])]
    if backfill and resume_backfill:
        resume_segment(task.store, updated, job, "pause", next((n for n in backfill if n in data.pauseSteps), backfill[-1]))
    else:
        if not pending:
            job["status"] = "complete"
        elif job["status"] == "complete":
            job["status"] = "paused"
        write_json(task.store / "job.json", job)
    return read(task.store / "job.json")["status"]


def resume_segment(directory, batch, job, mode, target=None):
    pending = remaining_steps(job, batch)
    if not pending:
        raise ValueError("所有启用步骤均已完成")
    if target is None:
        target = pending[0] if mode == "next" else pending[-1]
        if mode == "pause":
            target = next((n for n in pending if n in batch["pauseSteps"]), target)
    if target < pending[0]:
        raise ValueError("所选终点已完成或已跳过")
    start_segment(directory, job, "batch", pending[0], target)


def start_segment(directory, job, mode, first, target):
    write_json(directory / "job.json", job | {"status": "running", "targetStep": target, "phase": "",
               "segmentStarted": time.time(), "stepStarted": None, "currentStep": first, "error": None})
    process = launch(directory, mode, directory.name)
    (directory / "worker.pid").write_text(str(process.pid))


def start_steps(task, data: RunSteps):
    steps = sorted(set(data.steps))
    ids = parse_episode_range(data.episodes) if data.episodes else None
    name = data.deliveryName.strip()
    if name and (Path(name).name != name or name in (".", "..")):
        raise ValueError("交付包名称须为 deliveries 下的一级目录名")
    job = saved_job(task)
    if not job:
        from .live import take_over
        take_over(task)
        job = saved_job(task)
    if job["status"] == "running":
        raise ValueError("请先暂停当前执行")
    job["customRun"] = {"steps": steps, "episodes": data.episodes, "episodeIds": ids, "overwrite": data.overwrite,
                        "exportDelivery": data.exportDelivery, "deliveryName": name}
    start_segment(task.store, job, "steps", steps[0], steps[-1])


def resume(task, mode, target=None):
    job = saved_job(task)
    if not job or job["status"] == "running":
        raise ValueError("请选择已停靠的自动化任务")
    batch = saved_plan(read(task.store / "batch.json"))
    resume_segment(task.store, batch, job, mode, target)


def stop(task):
    job = read(task.store / "job.json", {})
    if not job:
        from .live import pause_external
        pause_external(task)
        return
    if job.get("status") != "running":
        raise ValueError("该任务当前没有运行中的后台进程")
    pid = int((task.store / "worker.pid").read_text())
    try:
        os.killpg(pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    job = read(task.store / "job.json")
    elapsed = job.get("elapsedSeconds", 0) + time.time() - job["segmentStarted"]
    if job.get("stepStarted"):
        times = job.setdefault("stepSeconds", {})
        key = str(job["currentStep"])
        times[key] = round(times.get(key, 0) + time.time() - job["stepStarted"], 2)
        job["stepStarted"] = None
    write_json(task.store / "job.json", job | {"status": "paused", "interrupted": True, "elapsedSeconds": round(elapsed, 2)})
    (task.store / "updated").touch()


def delete_task(task):
    from .live import active_runs
    job = read(task.store / "job.json", {})
    if job.get("status") == "running" or (not job and task.id in active_runs([task])):
        stop(task)

    images = ROOT / "runs/imagepipe"
    targets = [(STORE, task.store), (ROOT / "runs/scriptpipe", task.script),
               (images, images / task.id), *((images, path) for path in task.images),
               (ROOT / "projects", task.package)]
    removed = []
    for base, path in targets:
        if path is None or not path.is_dir():
            continue
        directory = path.resolve()
        if base not in directory.parents or directory.is_relative_to(STORE / "_novels"):
            continue
        shutil.rmtree(path)
        removed.append(relative(path))
    return {"deleted": task.id, "removed": removed}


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
    blocked = set()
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
                    assigned.difference_update(missing)
                    if "moderation_blocked" in log or "safety_violations" in log:
                        state = manifest(run / "state.json")
                        tasks = state.setdefault("tasks", {})
                        for asset in missing:
                            tasks[asset] = {**tasks.get(asset, {}), "status": "failed", "error": log[-1200:]}
                        write_json(run / "state.json", state)
                        blocked.update(missing)
                        print(f"Codex {worker.name} 安全审核拦截 {', '.join(missing)}，跳过并继续其余任务", flush=True)
                    else:
                        print(f"Codex {worker.name} 未返回 {', '.join(missing)}，重新排队", flush=True)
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
        if blocked:
            raise RuntimeError(f"以下图片被 Codex 安全审核拦截，其余图片已继续完成：{', '.join(sorted(blocked))}")
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait()
        for proc, _ in workers.values():
            if proc.poll() is None:
                proc.terminate()
                proc.wait()


def run_script(task, data, target, script, prompts, temperature, *, overwrite=False):
    saved = manifest(task.store / "batch.json")
    cwd = saved.get("scriptCwd", ROOT)
    if "scriptArgs" in saved:
        args = iter(saved["scriptArgs"])
        command = [sys.executable, "-m", "scriptpipe"]
        for arg in args:
            option, equals, _ = arg.partition("=")
            if option == "--rerun-stage":
                continue
            if option in {"--model", "--reasoning-effort", "--max-tokens", "--concurrency", "--temperature", "--review-reasoning-effort", "--long-review", "--stop-after", "--notes", "--prompt-overrides", "--only-episodes"}:
                if not equals:
                    next(args)
            else:
                command.append(arg)
    else:
        command = [sys.executable, "-m", "scriptpipe", "--source", data.sourceFile, "--output", str(task.work),
                   "--delivery", str(task.package)]
        brief = saved.get("archivedBrief", {"episode_count": data.episodeCount, "target_episode_duration_seconds": data.episodeMinutes * 60})
        if brief.get("episode_count"):
            command += ["--episodes", str(brief["episode_count"])]
        if brief.get("target_episode_duration_seconds"):
            command += ["--episode-minutes", str(brief["target_episode_duration_seconds"] / 60)]
        if task.script_state.get("reading", {}).get("context_tokens"):
            command += ["--context-tokens", str(task.script_state["reading"]["context_tokens"])]
        if data.scope == "book":
            command += ["--whole-book", str(data.seasonNumber)]
        elif data.scope == "chapters":
            command += ["--chapters", str(data.chapterFirst), str(data.chapterLast)]
    command += ["--model", script.model, "--reasoning-effort", script.reasoning_effort, "--max-tokens", str(script.max_tokens),
                "--concurrency", str(script.concurrency), "--long-review", script.long_review]
    command += ["--stop-after", SCRIPT_STEPS[target - 1]]
    if overwrite:
        command.append("--rerun-stage")
    if target >= 3 and data.scriptEpisodes:
        command += ["--only-episodes", data.scriptEpisodes]
    if temperature is not None:
        command += ["--temperature", str(temperature)]
    if (task.store / "notes.md").exists():
        command += ["--notes", str(task.store / "notes.md")]
    if prompts:
        path = task.store / f"step{target:02d}-prompts.json"
        write_json(path, prompts)
        command += ["--prompt-overrides", str(path)]
    subprocess.run(command, cwd=cwd, check=True)


def run_image_layer(package, plan, chosen, config, run, codex):
    if not chosen:
        return
    tasks = {item.asset_id: item for item in plan.tasks}
    needed = set(chosen)
    stack = list(chosen)
    while stack:
        for ref in tasks[stack.pop()].reference_ids:
            if ref not in needed:
                needed.add(ref)
                stack.append(ref)
    copies = [c for c in plan.copies if c.asset_id in needed]
    if all(Path(tasks[aid].target_path).is_file() for aid in needed):
        copy_missing_references(copies, config.asset_copy_mode == "hardlink")
        print(f"复用 {len(needed)} 张已落盘图片", flush=True)
        return
    write_json(run / "tasks.json", {"package_root": str(package), "config": config.model_dump(),
        "tasks": [asdict(t) for t in plan.tasks if t.asset_id in needed],
        "copies": [asdict(c) for c in copies]})
    run_images([sys.executable, "-m", "imagepipe", "resume", str(run)], run, codex)


def copy_missing_references(copies, hardlink=False):
    for item in copies:
        target = Path(item.target_path)
        if not target.is_file():
            copy_asset(Path(item.source_path), target, hardlink=hardlink)


def run_batch(task, *, custom=False):
    saved = read(task.store / "batch.json")
    data = Batch.model_validate(saved | saved_plan(saved))
    job_file = task.store / "job.json"
    job = read(job_file)
    finished = completed_steps(job, data.skippedSteps)
    previously_finished = finished.copy()
    request = job["customRun"] if custom else None
    overwrite = bool(request and request.get("overwrite"))
    if request:
        data.scriptEpisodes = request["episodes"]
        episodes = request["episodeIds"]
        selected = request["steps"]
        script_steps = [s for s in selected if s <= 7]
        steps = selected if overwrite else script_steps[-1:] + [s for s in selected if s >= 8]
        review = 6 in selected
        if overwrite:
            finished.difference_update(selected)
            job.update(completedSteps=sorted(finished), completedStep=max(finished, default=0))
            write_json(job_file, job)
            clear_script_outputs(task.work, script_steps, episodes)
    else:
        episodes = parse_episode_range(data.episodes) if data.episodes else None
        steps = [s for s in remaining_steps(job, saved_plan(saved)) if s <= job["targetStep"]]
        review = 6 not in data.skippedSteps
    for step in steps:
        started = time.time()
        job.update(phase="scriptpipe" if step <= 7 else "imagepipe", currentStep=step, stepStarted=started, interrupted=False)
        write_json(job_file, job)
        scope = (data.scriptEpisodes or "全季") if step in range(3, 8) else "全季"
        if step >= 8:
            scope = format_episode_range(episodes or []) or "全部已导出集"
        print(f"Step {step} · {scope}", flush=True)
        edits = saved.get("stepConfigs", {}).get(str(step), {})
        provider, config = step_settings(saved, step, data.settings)
        prompts = step_prompts(task, step)
        if step <= 7:
            if request and not overwrite:
                for n in script_steps:
                    prompts.update(saved.get("stepConfigs", {}).get(str(n), {}).get("prompts", {}))
            config.script.long_review = "report" if review else "off"
            run_script(task, data, step, config.script, prompts, edits.get("temperature"), overwrite=overwrite)
        else:
            selected_ids = episodes or exported_episodes(task)
            render_step(task, step, selected_ids, provider, config, prompts, custom, overwrite=overwrite)
        # A successful subset rerun restores any step that was already complete for the season.
        done = script_steps if custom and not overwrite and step <= 7 else [step]
        finished.update(n for n in done if not custom or not episodes or n <= 2 or n in previously_finished)
        times = job.setdefault("stepSeconds", {})
        times[str(step)] = round(times.get(str(step), 0) + time.time() - started, 2)
        job.update(completedSteps=sorted(finished), completedStep=max(finished, default=0), stepStarted=None)
        write_json(job_file, job)
    if request and request["exportDelivery"]:
        export_selected(task, job, episodes, request["deliveryName"])
        write_json(job_file, job)
    return "paused" if remaining_steps(job, saved_plan(saved)) else "complete"


def exported_episodes(task):
    return [e["id"] for e in manifest(task.package / "overview.json").get("episodes", [])]


def clear_script_outputs(work, steps, episodes):
    patterns = []
    if 1 in steps:
        patterns += ["reading/seasons.json", "reading/scope.json", "reading/season_input.json"]
    if 2 in steps:
        patterns.append("season.json")
    if 6 in steps and not episodes:
        patterns += ["reviews/season_0.json", "review_inputs/season_0.json", "quality.json"]
    by_step = {3: ["openings/{}.json"], 4: ["plans/{}.json"],
               5: ["scenes/{}", "drafts/{}.json", "assembled_plans/{}.json"],
               6: ["reviews/{}_0.json", "review_inputs/{}_0.json"]}
    for step in steps:
        for template in by_step.get(step, []):
            patterns.extend(template.format(ep) for ep in episodes or ["ep*"])
    for pattern in patterns:
        for path in work.glob(pattern):
            if path.is_dir():
                shutil.rmtree(path)
            else:
                path.unlink()


def render_step(task, step, episodes, provider, config, prompts, custom, *, overwrite=False):
    image = image_config(provider, config)
    plan = compile_plan(task.package, image, episodes, prompt_overrides=prompts)
    slots = {s["asset_id"]: s for s in task.slots}
    chosen = {t.asset_id for t in plan.tasks if image_step(slots[t.asset_id], t.reference_ids, slots) == step}
    if overwrite:
        for item in plan.tasks:
            if item.asset_id in chosen:
                Path(item.target_path).unlink(missing_ok=True)
        # Existing episode copies may share an inode with other episodes.
        for item in plan.copies:
            if item.asset_id in chosen:
                Path(item.target_path).unlink(missing_ok=True)
    # Each custom selection has its own imagepipe state; generated PNGs are shared in the project.
    layer = f"step{step:02d}" + (f"-{time.time_ns()}" if custom else "")
    run = ROOT / "runs/imagepipe" / task.id / provider / layer
    run_image_layer(task.package, plan, chosen, image, run, config.codex if provider == "codex" else None)


def export_selected(task, job, episodes, name):
    available = exported_episodes(task)
    selected = episodes or available
    if not available or set(selected) - set(available):
        print("交付包待导出：请先完成目标集的 Step 7 剧本导出", flush=True)
        return
    plan = compile_plan(task.package, ImageConfig(), selected)
    missing = [item.asset_id for item in plan.tasks if not Path(item.target_path).is_file()]
    if missing:
        print(f"交付包待导出：目标集缺少 {len(missing)} 张图，首个缺图为 {missing[0]}", flush=True)
        return
    output = ROOT / "deliveries" / (name or f"{task.id}_{format_episode_range(selected)}")
    copy_missing_references(plan.copies)
    export_batch(task.package, output, selected, [t.asset_id for t in plan.tasks])
    job.update(delivery=relative(output), deliveryEpisodes=selected)
    print(f"独立剧本包已导出 · {relative(output)}", flush=True)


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
