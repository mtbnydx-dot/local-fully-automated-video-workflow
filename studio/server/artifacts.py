from collections import defaultdict

from .catalog import summary
from .files import manifest, media, relative, text_file
from .records import call_index
from .scripts import episode_draft, episode_shot


def detail(task, selected=None, live=None):
    index = call_index(task)
    season = task.season
    if season:
        docs = {"season": task.work / "season.json" if (task.work / "season.json").is_file() else task.package / "season.json",
                "bible": task.package / "season_bible.md", "quality": task.package / "quality.json", "scope": task.work / "reading/scope.json"}
        season = {**season, "paths": {key: relative(path) for key, path in docs.items() if path.is_file()}, "season_bible": text_file(task.package / "season_bible.md"),
                  "quality": manifest(task.package / "quality.json"),
                  "scope": manifest(task.script / "reading/scope.json") if task.script else {}}
    assets, frames = [], defaultdict(list)
    for key, slot in index.slots.items():
        target = task.package / slot["path"]
        exists = target.is_file()
        ep = slot.get("episode_id")
        if ep:
            frames[ep].append(exists)
            if ep != selected:
                continue
        title = index.slot_title(slot)
        plan = index.plans.get(key, {})
        assets.append({**slot, "relPath": relative(target), "step": index.image_steps[key], "title": title, "media": media(target, title, [key], index.originals.get(key)),
                       "mode": plan.get("mode", "reference"), "status": "completed" if exists else "pending",
                       "reference_asset_ids": [ref for ref in index.dependencies[key] if ref in index.slots]})
    metrics = {ep["id"]: ep for ep in manifest(task.package / "overview.json").get("episodes", [])}
    episodes = []
    for outline in (season or {}).get("episodes", []):
        eid = outline["id"]
        directory = task.package / "episodes" / eid
        stats = metrics.get(eid, {})
        ep = dict(relPath=relative(directory if directory.is_dir() else task.work / "drafts" / (eid + ".json")), id=eid, title=outline.get("title", eid), synopsis=outline.get("summary", ""),
                  shotCount=stats.get("shot_count", 0), duration=stats.get("planned_duration_seconds", 0),
                  frameProgress={"done": sum(frames[eid]), "total": len(frames[eid])},
                  shots=[], packageShots=[], sceneIds=[], script="", hasSample=True)
        if eid == selected:
            draft = episode_draft(task, eid)
            shots = [episode_shot(s) for s in draft.get("shots", [])]
            ep.update(scriptRelPath=relative(directory / "script.md"), shots=shots, script=text_file(directory / "script.md"), packageShots=manifest(directory / "package.json").get("shots", []),
                      sceneIds=list(dict.fromkeys([s["scene_id"] for s in shots] + [n for n in index.active if n.startswith(eid + "_scene")])),
                      shotCount=len(shots), duration=round(sum(s["duration"] for s in shots), 2))
            if task.work.exists():
                ep.update(opening=manifest(task.work / "openings" / (eid + ".json")),
                          plan=manifest(task.work / "plans" / (eid + ".json")))
        episodes.append(ep)
    return dict(selectedEpisode=selected, task=summary(task, index, live), season=season or None, episodes=episodes, assets=assets,
                records=list(index.rows.values()), activeVersions=index.active, dependencies=index.dependencies)
