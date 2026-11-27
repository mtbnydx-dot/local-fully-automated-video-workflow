"""Join CLI runs by their recorded package paths, including exported episode batches."""
from dataclasses import dataclass, field
from pathlib import Path

from .files import ROOT, STORE, iso, manifest, media, read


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
    def season(self):
        return (manifest(self.script / "season.json") if self.script else {}) or manifest(self.package / "season.json")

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


def discover():
    by_package = {}
    result = {}
    for path in sorted((ROOT / "runs/scriptpipe").glob("*/run.json")):
        run = path.parent
        package = Path(manifest(path).get("delivery") or run / "delivery").resolve()
        row = Task(run.name, package, run)
        result[row.id] = row
        by_package[package] = row
    for path in sorted(STORE.glob("*/batch.json")):
        key = path.parent.name
        if key not in result:
            row = Task(key, ROOT / "projects" / key, ROOT / "runs/scriptpipe" / key)
            result[key] = by_package[row.package] = row

    image_root = ROOT / "runs/imagepipe"
    image_plans = [*image_root.glob("*/*/tasks.json"), *image_root.glob("*/*/*/tasks.json")]
    for path in sorted(image_plans, key=lambda p: p.stat().st_mtime):
        plan = manifest(path)
        package = Path(plan["package_root"]).resolve()
        if (package / "image_slots.json").is_file() and not (package / "season.json").is_file():
            package = next((p for p in package.parents if (p / "season.json").is_file()), package)
        row = by_package.get(package)
        if row is None:
            key = path.relative_to(image_root).parts[0]
            row = Task(key if key not in result else package.name, package)
            result[row.id] = by_package[package] = row
        run = path.parent
        provider = plan["config"].get("provider", "")
        if provider in ("codex", "gpt"):
            row.images.append(run)
        for source in ("batch.json", "final_result.json"):
            destination = manifest(run / source).get("delivery")
            if destination:
                export = Path(destination).resolve()
                if export.is_dir() and export != row.package and export not in row.exports:
                    row.exports.append(export)
    known = set(by_package) | {p for row in result.values() for p in row.exports}
    for base in ("projects", "materials", "deliveries"):
        for file in sorted((ROOT / base).glob("*/overview.json")):
            package = file.parent
            if package not in known and (package / "season.json").is_file() and package.name not in result:
                result[package.name] = Task(package.name, package)
                known.add(package)
    return result


def summary(task):
    run = task.script_state
    batch = manifest(task.store / "batch.json")
    job = manifest(task.store / "job.json")
    head = manifest(task.package / "overview.json")
    season = task.season
    slots = task.slots
    shared = [s for s in slots if s.get("purpose") != "first_frame"]
    frames = [s for s in slots if s.get("purpose") == "first_frame"]
    ready = {s["asset_id"] for s in slots if (task.package / s["path"]).is_file()}
    source = batch.get("sourceFile") or run.get("source", "")
    stage = "reading"
    if season:
        stage = "season"
    if task.script:
        for name in ("openings", "plans", "drafts", "reviews"):
            if (task.script / name).is_dir():
                stage = "review" if name == "reviews" else name
    if head:
        stage = "exported"
    image = task.images[-1] if task.images else None
    provider = manifest(image / "tasks.json")["config"]["provider"] if image else batch.get("imageProvider", "codex")
    status = job.get("status") or ("failed" if run.get("status") == "failed" else
             "complete" if slots and len(ready) == len(slots) else "pending")
    paths = [task.package / "overview.json", task.store / "job.json", task.store / "updated",
             *(r / "state.json" for r in task.images)]
    if task.script:
        paths.append(task.script / "run.json")
    latest = max((p.stat().st_mtime for p in paths if p.exists()), default=ROOT.stat().st_mtime)
    covers = [media(task.package / s["path"], "", [])["url"] for s in
              [s for s in frames + shared if s["asset_id"] in ready][:3]]
    return dict(id=task.id, title=batch.get("title") or season.get("title") or head.get("title") or task.id,
                sourceFile=source, episodeCount=len(season.get("episodes", [])) or batch.get("episodeCount", 0),
                scriptStage=stage, imageProvider=provider, status=status, error=job.get("error") or run.get("error"),
                phase=job.get("phase", ""), logline=season.get("logline", ""), covers=covers,
                scriptModel=run.get("model") or batch.get("settings", {}).get("script", {}).get("model", ""),
                scopeLabel="S%02d" % (batch.get("seasonNumber", 1) if batch.get("scope") == "book" else
                                      run.get("reading", {}).get("whole_book_season") or 1),
                sharedAssetProgress={"done": sum(s["asset_id"] in ready for s in shared), "total": len(shared)},
                firstFrameProgress={"done": sum(s["asset_id"] in ready for s in frames), "total": len(frames)},
                scriptRunDir=str(task.script) if task.script else None, deliveryDir=str(task.package),
                imageRunDir=str(image) if image else None,
                codexWorkersDir=str(image / "cli_workers") if image and (image / "cli_workers").is_dir() else None,
                updatedAt=iso(latest), **({"batch": batch} if batch else {}))
