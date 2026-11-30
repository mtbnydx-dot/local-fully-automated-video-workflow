"""Rewrite one delivered episode and publish an independent B200 package."""
import asyncio
import re
import shlex
import shutil
import time
import traceback
from datetime import datetime
from pathlib import Path
from typing import Literal
from tempfile import TemporaryDirectory

import yaml
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from imagepipe.delivery import copy_asset
from imagepipe.plan import compile_plan
from scriptpipe.batch import export_batch
from scriptpipe.export import episode_shot, export_season
from scriptpipe.llm import DEFAULT_KEY_NAME, GLMClient, load_key
from videopipe.inputs import load_package
from .catalog import discover
from .files import ROOT, manifest, media, now, read, relative, text_file, write_json
from .jobs import image_config, launch, run_image_layer
from .schema import settings
from .steps import image_step

TEMPLATE = ROOT / "prompt/script/scriptpipe_episode_rewrite_zh.txt"
router = APIRouter(prefix="/api/tasks/{key}/episodes/{ep}")


class RewriteRequest(BaseModel):
    scope: Literal["shots", "episode"] = "shots"
    shotIds: list[str] = []
    notes: str = ""
    shotNotes: dict[str, str] = {}
    redraw: Literal["changed", "all", "none"] = "changed"
    followAnchors: bool = True
    sharedNotes: dict[str, str] = {}
    pauseAfterScript: bool = True
    model: str = Field(min_length=1)
    reasoning_effort: Literal["low", "high", "max"] = "high"
    prompt: str = Field(min_length=1)
    codexModel: str = Field(min_length=1)
    codexEffort: Literal["low", "medium", "high"] = "high"
    outputName: str = ""


class CandidateEdit(BaseModel):
    shot: dict
    h3: str | None = None


def episode_task(key, ep):
    task = discover().get(key)
    if task is None or not re.fullmatch(r"ep\d+", ep):
        raise HTTPException(404, "剧集不存在")
    if not (task.package / "episodes" / ep / "storyboard.json").is_file():
        raise HTTPException(404, "本集尚未导出最终剧本包")
    return task


def rewrite_dir(task, ep, rid):
    folder = task.store / "rewrites" / rid
    if not rid.isdecimal() or manifest(folder / "job.json").get("episode") != ep:
        raise HTTPException(404, "改写记录不存在")
    return folder


def by_id(items, key="id"):
    return {item[key]: item for item in items}


def episode_sources(package, ep):
    directory = package / "episodes" / ep
    return [package / "season.json", package / "image_slots.json",
            *(directory / n for n in ("storyboard.json", "script.md", "package.json", "image_slots.json")),
            directory / "production.yaml" if (directory / "production.yaml").exists() else ROOT / "configs/b200.yaml"]


def shot_views(package, ep):
    directory = package / "episodes" / ep
    board = read(directory / "storyboard.json")
    renders = by_id(read(directory / "package.json")["shots"])
    frames = {s["shot_id"]: s for s in read(directory / "image_slots.json")["slots"] if s["purpose"] == "first_frame"}
    rows = []
    for shot in board["shots"]:
        sid = shot["id"]
        slot = frames[sid]
        rows.append({"id": sid, "scene": shot["scene_id"], "raw": shot, "h3": renders[sid]["prompt"],
                     "frame": media(directory / slot["path"], sid, [slot["asset_id"]])})
    return rows


def episode_assets(package, ep, config):
    plan = compile_plan(package, config, [ep])
    index = read(package / "image_slots.json")
    shared = by_id(index["shared_assets"], "asset_id")
    frames = {s["asset_id"]: s["shot_id"] for s in index["first_frames"] if s["episode_id"] == ep}
    used = [shared[t.asset_id] for t in plan.tasks if t.asset_id in shared]
    anchors = {frames[t.asset_id]: next((frames[ref] for ref in t.reference_ids if ref in frames), frames[t.asset_id])
               for t in plan.tasks if t.asset_id in frames}
    return used, anchors


@router.get("/rewrite-input")
def rewrite_input(key: str, ep: str):
    task = episode_task(key, ep)
    defaults = settings()
    shared, anchors = episode_assets(task.package, ep, image_config("codex", defaults))
    return {"shots": shot_views(task.package, ep), "anchors": anchors,
            "shared": [media(task.package / s["path"], s["asset_id"], [s["asset_id"]]) for s in shared],
            "sources": [relative(p) for p in episode_sources(task.package, ep)],
            "prompt": text_file(TEMPLATE), "model": defaults.script.model, "effort": defaults.script.reasoning_effort,
            "codexModel": defaults.codex.model, "codexEffort": defaults.codex.effort}


@router.get("/rewrites")
def history(key: str, ep: str):
    task = episode_task(key, ep)
    jobs = [read(p) for p in sorted((task.store / "rewrites").glob("*/job.json"), reverse=True)]
    return [j for j in jobs if j["episode"] == ep]


@router.post("/rewrites", status_code=202)
def start(key: str, ep: str, data: RewriteRequest):
    task = episode_task(key, ep)
    board = read(task.package / "episodes" / ep / "storyboard.json")
    ids = [s["id"] for s in board["shots"]]
    targets = ids if data.scope == "episode" else list(dict.fromkeys(data.shotIds))
    if not targets or set(targets) - set(ids) or data.shotNotes.keys() - set(targets):
        raise ValueError("请选择本集要改写的镜头")
    if not any(v.strip() for v in [data.notes, *data.shotNotes.values(), *data.sharedNotes.values()]):
        raise ValueError("请填写总体、逐镜或共享图修改意见")
    shared, _ = episode_assets(task.package, ep, image_config("codex", settings()))
    if data.sharedNotes.keys() - {s["asset_id"] for s in shared}:
        raise ValueError("请选择本集使用的共享图")
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    name = data.outputName.strip().removeprefix("deliveries/") or f"{key}_{ep}_rewrite_{stamp}"
    if name in (".", "..") or Path(name).name != name:
        raise ValueError("输出目录名须位于 deliveries 下一级")
    output = ROOT / "deliveries" / name
    if output.exists():
        raise ValueError("输出目录已存在，请另选名称")
    rid = str(time.time_ns())
    folder = task.store / "rewrites" / rid
    write_json(folder / "request.json", data.model_dump() | {"shotIds": targets, "outputName": name})
    write_json(folder / "job.json", {"id": rid, "episode": ep, "scope": data.scope, "shotIds": targets,
               "notes": data.notes or " / ".join([*data.shotNotes.values(), *data.sharedNotes.values()]), "status": "running_script",
               "startedAt": now(), "elapsedSeconds": 0, "segmentStarted": time.time(), "output": relative(output)})
    launch(folder, "rewrite", task.id, rid, "script")
    return {"id": rid}


def copy_production(source, target):
    config = yaml.safe_load(source.read_text())
    portable = False
    for group, key in (("comfyui", "workflow"), ("comfyui", "upscale_workflow"), ("subtitles", "font_file")):
        value = config.get(group, {}).get(key)
        if value:
            file = source.parent / value
            local = Path("production_inputs") / (key + file.suffix)
            copy_asset(file, target.parent / local)
            config[group][key] = str(local)
            portable = True
    if portable:
        target.write_text(yaml.safe_dump(config, allow_unicode=True, sort_keys=False))
    else:
        shutil.copy2(source, target)


def snapshot(package, ep, original, shared):
    for source in episode_sources(package, ep):
        target = original / (source.relative_to(package) if source.is_relative_to(package) else Path("episodes") / ep / "production.yaml")
        target.parent.mkdir(parents=True, exist_ok=True)
        if source.suffix == ".yaml":
            copy_production(source, target)
        else:
            shutil.copy2(source, target)
    slots = read(package / "image_slots.json")
    for slot in [*shared, *(s for s in slots["first_frames"] if s["episode_id"] == ep)]:
        if (package / slot["path"]).is_file():
            copy_asset(package / slot["path"], original / slot["path"])


async def rewrite_script(task, folder, ep, data):
    original = folder / "original"
    shared, _ = episode_assets(task.package, ep, image_config("codex", settings()))
    snapshot(task.package, ep, original, shared)
    season = read(original / "season.json")
    edition = original / "episodes" / ep
    board = read(edition / "storyboard.json")
    episode_season = season | {"episodes": [item for item in season["episodes"] if item["id"] == ep]}
    payload = {"season": episode_season, "storyboard": board, "script": text_file(edition / "script.md"),
               "scope": data.scope, "target_shot_ids": data.shotIds, "review_notes": data.notes,
               "shot_notes": data.shotNotes, "shared_asset_notes": data.sharedNotes,
               "selected_shared_assets": [s for s in shared if s["asset_id"] in data.sharedNotes]}
    client = GLMClient(load_key(ROOT / ".env", "GLMKEY" if data.model.startswith("glm") else DEFAULT_KEY_NAME),
                       folder / "api", model=data.model, concurrency=1, reasoning_effort=data.reasoning_effort,
                       max_tokens=settings().script.max_tokens)
    try:
        answer = await client.complete("episode_rewrite", data.prompt, payload)
    finally:
        await client.close()
    write_json(folder / "answer.json", answer)
    edits = by_id(answer["shots"])
    if set(data.shotIds) - edits.keys():
        raise ValueError("改写结果缺少目标镜头 " + ", ".join(set(data.shotIds) - edits.keys()))
    board["shots"] = [s | edits[s["id"]] if s["id"] in data.shotIds else s for s in board["shots"]]
    compile_candidate(folder, ep, board, {}, answer.get("asset_prompt_updates") or {}, data)


def compile_candidate(folder, ep, board, h3, suggestions, data, candidate=None):
    original = folder / "original"
    candidate = candidate or folder / "candidate"
    epdir = Path("episodes") / ep
    source, dest = original / epdir, candidate / epdir
    before = by_id(read(source / "storyboard.json")["shots"])
    changed = [s["id"] for s in board["shots"] if s != before[s["id"]] or s["id"] in h3]
    store = folder.parents[1]
    prompts = manifest(store / "prompts.json") | manifest(store / "batch.json").get("stepConfigs", {}).get("7", {}).get("prompts", {})
    export_season(read(original / "season.json"), [board | {"shots": [episode_shot(s) for s in board["shots"]]}],
                  candidate, source / "production.yaml", prompt_overrides=prompts)
    write_json(dest / "storyboard.json", board)
    copy_production(source / "production.yaml", dest / "production.yaml")
    old_package, new_package = read(source / "package.json"), read(dest / "package.json")
    archived = by_id(old_package["shots"])
    renders = []
    for generated in new_package["shots"]:
        sid = generated["id"]
        shot = archived[sid]
        if sid in changed:
            shot = shot | {k: generated[k] for k in ("duration", "asset_bindings", "acceptance", "prompt")}
            shot["prompt"] = h3.get(sid, shot["prompt"])
        renders.append(shot)
    write_json(dest / "package.json", old_package | {"shots": renders})
    root_slots = read(candidate / "image_slots.json")
    old_slots = read(original / "image_slots.json")
    old_frames = by_id(old_slots["first_frames"], "asset_id")
    root_slots["first_frames"] = [s if s["shot_id"] in changed else old_frames[s["asset_id"]] for s in root_slots["first_frames"]]
    root_slots["shared_assets"] = old_slots["shared_assets"]
    directives = {aid: "\n".join(dict.fromkeys(filter(None, [note, suggestions.get(aid, "")])))
                  for aid, note in data.sharedNotes.items()}
    for slot in root_slots["shared_assets"]:
        directive = directives.get(slot["asset_id"])
        if directive:
            slot["prompt_en"] = slot.get("prompt_en", "") + "\n" + directive
            if slot.get("wardrobe_description_en"):
                slot["wardrobe_description_en"] += "\n" + directive
    write_json(candidate / "image_slots.json", root_slots)
    local = read(dest / "image_slots.json")
    old_local = by_id(read(source / "image_slots.json")["slots"], "asset_id")
    # Archived H3 bindings can include extra review images beyond the current export template.
    bindings = {b["asset_id"] for s in renders for b in s["asset_bindings"]}
    local_slots = by_id(local["slots"], "asset_id")
    shared = by_id(root_slots["shared_assets"], "asset_id")
    for aid in bindings:
        saved = old_local.get(aid, {})
        item = local_slots.get(aid, saved)
        if aid in shared:
            item = shared[aid] | saved | item | {k: shared[aid][k] for k in ("prompt_en", "wardrobe_description_en") if k in shared[aid]}
        elif item.get("shot_id") not in changed:
            item = saved
        local_slots[aid] = item
    write_json(dest / "image_slots.json", local | {"slots": list(local_slots.values())})
    write_json(folder / "changes.json", {"changed": changed, "h3": h3, "directives": directives})


def generate_images(task, folder, ep, data):
    original, candidate = folder / "original", folder / "candidate"
    options = settings()
    options.codex.model, options.codex.effort = data.codexModel, data.codexEffort
    config = image_config("codex", options)
    plan = compile_plan(candidate, config, [ep], extra_assets=list(data.sharedNotes))
    slots = read(candidate / "image_slots.json")
    catalog = by_id(slots["shared_assets"] + slots["first_frames"], "asset_id")
    changes = read(folder / "changes.json")
    chosen = set(data.sharedNotes)
    frames = {s["asset_id"]: s["shot_id"] for s in slots["first_frames"]}
    if data.redraw != "none":
        targets = set(data.shotIds if data.redraw == "all" else changes["changed"])
        selected = {asset for asset, shot in frames.items() if shot in targets}
        if data.followAnchors:
            selected.update(t.asset_id for t in plan.tasks if t.asset_id in frames and selected.intersection(t.reference_ids))
        chosen.update(selected)
    for item in plan.tasks:
        aid = item.asset_id
        if aid not in chosen:
            path = catalog[aid]["path"]
            source = original / path
            copy_asset(source if source.exists() else task.package / path, item.target_path)
    for level in (8, 9, 10, 11):
        selected = {t.asset_id for t in plan.tasks if t.asset_id in chosen and image_step(catalog[t.asset_id], t.reference_ids, catalog) == level}
        if selected:
            print(f"Step {level} · Codex CLI · {', '.join(sorted(selected))}", flush=True)
            run_image_layer(candidate, plan, selected, config, folder / "image" / f"step{level}", options.codex)
    for item in plan.copies:
        copy_asset(item.source_path, item.target_path)
    write_json(folder / "images.json", {"redrawn": sorted(chosen), "assets": [t.asset_id for t in plan.tasks]})


def publish(folder, ep, output):
    output.mkdir(parents=True, exist_ok=False)
    export_batch(folder / "candidate", output, [ep], read(folder / "images.json")["assets"], hardlink_images=False)
    load_package(output / "episodes" / ep / "package.json")


def run_rewrite(task, rid, phase):
    folder = task.store / "rewrites" / rid
    job_file = folder / "job.json"
    job = read(job_file)
    ep = job["episode"]
    data = RewriteRequest.model_validate(read(folder / "request.json"))
    try:
        if phase == "script":
            print(f"{ep} · {data.model} · 改写 {len(data.shotIds)} 镜", flush=True)
            asyncio.run(rewrite_script(task, folder, ep, data))
        if phase == "script" and data.pauseAfterScript:
            job["status"] = "paused_after_script"
        else:
            job["status"] = "running_images"
            write_json(job_file, job)
            generate_images(task, folder, ep, data)
            job["status"] = "packaging"
            write_json(job_file, job)
            publish(folder, ep, ROOT / job["output"])
            job["status"] = "complete"
            print(f"B200 剧本包已装载 · {job['output']}", flush=True)
    except Exception as exc:
        traceback.print_exc()
        job.update(status="failed", error=str(exc))
    job["elapsedSeconds"] += round(time.time() - job.pop("segmentStarted"), 2)
    write_json(job_file, job)
    (task.store / "updated").touch()


@router.get("/rewrites/{rid}")
def detail(key: str, ep: str, rid: str):
    folder = rewrite_dir(episode_task(key, ep), ep, rid)
    job = read(folder / "job.json")
    trace = [p for p in (folder / "request.json", folder / "answer.json") if p.is_file()]
    trace += [*sorted((folder / "api").glob("*.json")),
             *sorted((folder / "image").glob("step*/requests/*.json")),
             *sorted((folder / "image").glob("step*/cli_workers*/worker*/prompt.md")),
             *sorted((folder / "image").glob("step*/cli_workers*/worker*/result.md")),
             *sorted((folder / "image").glob("step*/responses/*.json"))]
    result = {"job": job, "log": text_file(folder / "worker.log")[-16000:], "workPath": relative(folder),
              "traces": [relative(p) for p in trace], "changes": read(folder / "changes.json", {}).get("changed", []),
              "summary": read(folder / "answer.json", {}).get("change_summary", ""), "before": [], "after": [], "files": []}
    if (folder / "changes.json").is_file():
        result["h3Overrides"] = read(folder / "changes.json")["h3"]
        package = ROOT / job["output"] if job["status"] == "complete" else folder / "candidate"
        result.update(before=shot_views(folder / "original", ep), after=shot_views(package, ep),
                      files=[relative(p) for p in [*episode_sources(package, ep), package / "overview.json", package / "screenplay.md"]])
        if job["status"] == "complete":
            result["command"] = f"videopipe run-season {shlex.quote(job['output'])} --output {shlex.quote('runs/videopipe/' + package.name)}"
            redrawn = set(read(folder / "images.json")["redrawn"])
            result["sharedImages"] = [{"before": media(folder / "original" / s["path"], s["asset_id"]),
                                       "after": media(package / s["path"], s["asset_id"])}
                                      for s in read(package / "image_slots.json")["shared_assets"] if s["asset_id"] in redrawn]
    return result


@router.get("/rewrites/{rid}/trace")
def trace_file(key: str, ep: str, rid: str, path: str):
    folder = rewrite_dir(episode_task(key, ep), ep, rid)
    source = (ROOT / path).resolve()
    job = manifest(folder / "job.json")
    root = ROOT / job["output"]
    published = job["status"] == "complete" and source in [*episode_sources(root, ep), root / "overview.json", root / "screenplay.md"]
    if not (published or (source.is_relative_to(folder) and source.suffix in {".md", ".json", ".yaml"})):
        raise ValueError("请选择本次改写的请求或产物文件")
    return {"text": source.read_text()}


@router.put("/rewrites/{rid}/candidate")
def edit_candidate(key: str, ep: str, rid: str, data: CandidateEdit):
    folder = rewrite_dir(episode_task(key, ep), ep, rid)
    job = read(folder / "job.json")
    sid = data.shot.get("id")
    if job["status"] != "paused_after_script" or sid not in job["shotIds"]:
        raise ValueError("请选择待确认版本中的目标镜头")
    board = read(folder / "candidate" / "episodes" / ep / "storyboard.json")
    board["shots"] = [data.shot if s["id"] == sid else s for s in board["shots"]]
    h3 = read(folder / "changes.json")["h3"]
    if data.h3 is None:
        h3.pop(sid, None)
    else:
        h3[sid] = data.h3
    options = RewriteRequest.model_validate(read(folder / "request.json"))
    try:
        with TemporaryDirectory(dir=folder) as scratch:
            compile_candidate(folder, ep, board, h3, read(folder / "answer.json").get("asset_prompt_updates") or {}, options, Path(scratch))
            shutil.copytree(scratch, folder / "candidate", dirs_exist_ok=True)
    except (KeyError, StopIteration, TypeError) as exc:
        raise ValueError(f"分镜字段或资产 ID 无法编译 · {exc}") from exc
    return {"saved": True}


@router.post("/rewrites/{rid}/continue", status_code=202)
def confirm(key: str, ep: str, rid: str):
    task = episode_task(key, ep)
    folder = rewrite_dir(task, ep, rid)
    job = read(folder / "job.json")
    if job["status"] != "paused_after_script":
        raise ValueError("请选择改写后待确认的版本")
    write_json(folder / "job.json", job | {"status": "running_images", "segmentStarted": time.time()})
    launch(folder, "rewrite", key, rid, "images")
    return {"id": rid}


def delivery(task, ep, rid):
    folder = rewrite_dir(task, ep, rid)
    job = read(folder / "job.json")
    if job["status"] != "complete":
        raise ValueError("请等待独立剧本包生成完成")
    return folder, job, ROOT / job["output"]


@router.post("/rewrites/{rid}/archive")
def archive(key: str, ep: str, rid: str):
    folder, _, output = delivery(episode_task(key, ep), ep, rid)
    path = Path(shutil.make_archive(str(output), "gztar", root_dir=output.parent, base_dir=output.name))
    write_json(folder / "job.json", read(folder / "job.json") | {"archive": relative(path)})
    return {"path": relative(path)}


def replace_file(source, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    pending = destination.with_name("." + destination.name + ".rewrite")
    shutil.copy2(source, pending)
    pending.replace(destination)


@router.post("/rewrites/{rid}/sync")
def sync(key: str, ep: str, rid: str):
    task = episode_task(key, ep)
    folder, _, output = delivery(task, ep, rid)
    package = task.package
    episode = Path("episodes") / ep
    for filename in ("storyboard.json", "script.md", "package.json", "image_slots.json"):
        replace_file(output / episode / filename, package / episode / filename)
    if not (package / episode / "production.yaml").is_file():
        copy_production(output / episode / "production.yaml", package / episode / "production.yaml")
    slots = read(output / "image_slots.json")
    original = read(package / "image_slots.json")
    redrawn = set(read(folder / "images.json")["redrawn"])
    shared = {s["asset_id"]: s for s in slots["shared_assets"] if s["asset_id"] in redrawn}
    for slot in [*shared.values(), *(s for s in slots["first_frames"] if s["asset_id"] in redrawn)]:
        replace_file(output / slot["path"], package / slot["path"])
    for path in (package / "episodes").glob("*/image_slots.json"):
        for slot in read(path)["slots"]:
            aid = slot.get("source_asset_id")
            if aid and (aid in shared or path.parent.name == ep):
                replace_file((path.parent / slot["source_path"]).resolve(), path.parent / slot["path"])
    original["shared_assets"] = [shared.get(s["asset_id"], s) for s in original["shared_assets"]]
    frames = by_id(slots["first_frames"], "asset_id")
    original["first_frames"] = [frames.get(s["asset_id"], s) for s in original["first_frames"]]
    write_json(package / "image_slots.json", original)
    overview = read(package / "overview.json")
    row = read(output / "overview.json")["episodes"][0]
    overview["episodes"] = [e | row if e["id"] == ep else e for e in overview["episodes"]]
    overview["planned_duration_seconds"] = round(sum(e["planned_duration_seconds"] for e in overview["episodes"]), 3)
    write_json(package / "overview.json", overview)
    scripts = [f"# {overview['title']} · 全季剧本", *(text_file(package / e["path"] / "script.md") for e in overview["episodes"])]
    (package / "screenplay.md").write_text("\n\n---\n\n".join(scripts), encoding="utf-8")
    write_json(folder / "job.json", read(folder / "job.json") | {"syncedAt": now()})
    (task.store / "updated").touch()
    return {"path": relative(package / episode)}
