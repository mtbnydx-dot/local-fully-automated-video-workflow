"""Join CLI runs by their recorded package paths, including exported episode batches."""
from dataclasses import dataclass, field
from pathlib import Path

from fastapi import HTTPException
from scriptpipe.batch import format_episode_range

from .steps import SCRIPT_STEPS, archived_step, progress
from .files import ROOT, STORE, iso, manifest, media, relative


@dataclass
class Task:
    id: str
    package: Path
    script: Path | None = None
    images: list[Path] = field(default_factory=list)
    exports: list[Path] = field(default_factory=list)

    @property
    def store(self):
        return STORE / self.id

    @property
    def work(self):
        return self.script or self.store / "script"

    @property
    def season(self):
        season = manifest(self.work / "season.json") or manifest(self.package / "season.json")
        if not season:
            return {}
        return {**season, **{group: [{**item, "name": item.get("name") or item["id"],
                    **({"wardrobes": item.get("wardrobes", []), "dramatic_profile_zh": item.get("dramatic_profile_zh", "")} if group == "characters" else {})}
                    for item in season.get(group, [])] for group in ("characters", "locations", "props")}}

    @property
    def script_state(self):
        return manifest(self.script / "run.json") if self.script else {}

    @property
    def slots(self):
        index = manifest(self.package / "image_slots.json")
        return index.get("shared_assets", []) + index.get("first_frames", [])

    @property
    def revisions(self):
        return self.store / "revisions"


def recorded_path(value):
    path = (ROOT / value).resolve()
    if path.exists() or path.is_relative_to(ROOT):
        return path
    for base in ("projects", "materials", "deliveries", "runs", "examples"):
        if base in path.parts:
            return ROOT.joinpath(*path.parts[path.parts.index(base):])
    return path


def discover():
    by_package = {}
    result = {}
    for path in sorted((ROOT / "runs/scriptpipe").glob("*/run.json")):
        run = path.parent
        package = recorded_path(manifest(path).get("delivery") or run / "delivery")
        row = Task(run.name, package, run)
        result[row.id] = row
        by_package[package] = row
    for path in sorted(STORE.glob("*/batch.json")):
        key = path.parent.name
        if key not in result:
            batch = manifest(path)
            run = batch.get("scriptRunDir", str(ROOT / "runs/scriptpipe" / key))
            row = Task(key, recorded_path(batch.get("deliveryDir") or ROOT / "projects" / key), Path(run) if run else None)
            result[key] = by_package[row.package] = row

    image_root = ROOT / "runs/imagepipe"
    image_plans = [*image_root.glob("*/*/tasks.json"), *image_root.glob("*/*/*/tasks.json")]
    for path in sorted(image_plans, key=lambda p: p.stat().st_mtime):
        plan = manifest(path)
        package = recorded_path(plan["package_root"])
        if (package / "image_slots.json").is_file() and not (package / "season.json").is_file():
            package = next((p for p in package.parents if (p / "season.json").is_file()), package)
        row = by_package.get(package)
        if row is None:
            key = path.relative_to(image_root).parts[0]
            row = Task(key if key not in result else package.name, package)
            result[row.id] = by_package[package] = row
        run = path.parent
        row.images.append(run)
        for source in ("batch.json", "final_result.json"):
            destination = manifest(run / source).get("delivery")
            if destination:
                export = recorded_path(destination)
                if export.is_dir() and export != row.package and export not in row.exports:
                    row.exports.append(export)
    rewrites = [(path.parents[2].name, ROOT / manifest(path)["output"])
                for path in STORE.glob("*/rewrites/*/job.json") if manifest(path)["status"] == "complete"]
    known = set(by_package) | {p for row in result.values() for p in row.exports} | {p for _, p in rewrites}
    for base in ("projects", "materials", "deliveries"):
        for file in sorted((ROOT / base).glob("*/overview.json")):
            package = file.parent
            if package not in known and (package / "season.json").is_file() and package.name not in result:
                result[package.name] = Task(package.name, package)
                known.add(package)
    for owner, output in rewrites:
        if owner in result and output.is_dir() and output not in result[owner].exports:
            result[owner].exports.append(output)
    return result


def task_for(key):
    task = discover().get(key)
    if task is None:
        raise HTTPException(404, "任务不存在")
    return task


def summary(task, index=None, live=None):
    run = task.script_state
    batch = manifest(task.store / "batch.json")
    job = manifest(task.store / "job.json")
    head = manifest(task.package / "overview.json")
    season = task.season
    slots = task.slots
    shared = [s for s in slots if s.get("purpose") != "first_frame"]
    frames = [s for s in slots if s.get("purpose") == "first_frame"]
    ready = {s["asset_id"] for s in slots if (task.package / s["path"]).is_file()}
    exported = [e["id"] for e in head.get("episodes", []) if (task.package / e["package"]).is_file()]
    frame_episodes = {s["episode_id"] for s in frames}
    incomplete = {s["episode_id"] for s in frames if s["asset_id"] not in ready}
    complete_frames = frame_episodes - incomplete
    source = batch.get("sourceFile") or run.get("source", "")
    stage = SCRIPT_STEPS[max(archived_step(task), 1) - 1]
    image = task.images[-1] if task.images else None
    provider = manifest(image / "tasks.json")["config"].get("provider", "qwen") if image else batch.get("imageProvider", "codex")
    status = job.get("status") or ("failed" if run.get("status") == "failed" else
             "complete" if slots and len(ready) == len(slots) else "pending")
    paths = [task.package / "overview.json", task.store / "job.json", task.store / "updated",
             *(r / "state.json" for r in task.images)]
    if task.script:
        paths.append(task.script / "run.json")
    latest = max((p.stat().st_mtime for p in paths if p.exists()), default=ROOT.stat().st_mtime)
    covers = [media(task.package / s["path"], s["asset_id"], [s["asset_id"]]) for s in
              [s for s in frames + shared if s["asset_id"] in ready][:3]]
    steps = []
    if live and not job:
        from .records import call_index
        index = index or call_index(task)
        records = [r for r in index.rows.values() if r["status"] == "running" and
                   ((r["step"] < 8) == (live["module"] == "scriptpipe"))]
        step = max(records, key=lambda r: r["startedAt"])["step"] if records else (1 if live["module"] == "scriptpipe" else 8)
        live = {k: live[k] for k in ("pid", "elapsedSeconds")} | {"step": step}
    else:
        live = None
    if index or job or live:
        from .records import call_index
        steps = progress(task, index or call_index(task), ready, job or ({"status": "running", "currentStep": live["step"], "completedStep": live["step"] - 1} if live else {}))
    if live and not job:
        status = "running"
    return dict(steps=steps, external=live, id=task.id, title=batch.get("title") or season.get("title") or head.get("title") or task.id,
                sourceFile=relative(recorded_path(source)) if source else "", relPath=relative(task.package if task.package.exists() else task.work),
                exportPaths=[relative(p) for p in task.exports], packageEpisodes=exported, packageRange=format_episode_range(exported),
                frameRange=format_episode_range([ep for ep in exported if ep in complete_frames]),
                plannedEpisodes=len(season.get("episodes", [])),
                job=job, episodeCount=len(season.get("episodes", [])) or batch.get("episodeCount") or 0,
                scriptStage=stage, imageProvider=provider, status=status, error=job.get("error") or run.get("error"),
                phase=job.get("phase", ""), logline=season.get("logline", ""), covers=[c["thumbUrl"] for c in covers], coverMedia=covers,
                scriptModel=run.get("model") or batch.get("settings", {}).get("script", {}).get("model", ""),
                scopeLabel="S%02d" % (batch.get("seasonNumber", 1) if batch.get("scope") == "book" else
                                      run.get("reading", {}).get("whole_book_season") or 1),
                sharedAssetProgress={"done": sum(s["asset_id"] in ready for s in shared), "total": len(shared)},
                firstFrameProgress={"done": sum(s["asset_id"] in ready for s in frames), "total": len(frames)},
                scriptRunDir=str(task.script) if task.script else None, deliveryDir=str(task.package),
                imageRunDir=str(image) if image else None,
                codexWorkersDir=str(image / "cli_workers") if image and (image / "cli_workers").is_dir() else None,
                updatedAt=iso(latest), **({"batch": batch} if batch else {}))
