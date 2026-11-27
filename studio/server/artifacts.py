from collections import defaultdict

from .catalog import summary
from .files import manifest, media, text_file
from .records import CallIndex


def episode_shot(shot):
    if "story_events" in shot:
        return shot
    events = []
    if action := shot.get("beat_zh") or shot.get("action_start_zh"):
        events.append({"action_zh": action})
    events.extend(shot.get("dialogue", []))
    return {**shot, "story_events": [{"id": str(i), **event} for i, event in enumerate(events)]}


def detail(task, selected=None):
    index = CallIndex(task)
    season = task.season
    if season:
        season = {**season, "season_bible": text_file(task.package / "season_bible.md"),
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
        assets.append({**slot, "title": title, "media": media(target, title, [key]),
                       "mode": plan.get("mode", "reference"), "status": "completed" if exists else "pending",
                       "reference_asset_ids": [ref for ref in index.dependencies[key] if ref in index.slots]})
    metrics = {ep["id"]: ep for ep in manifest(task.package / "overview.json").get("episodes", [])}
    episodes = []
    for outline in (season or {}).get("episodes", []):
        eid = outline["id"]
        directory = task.package / "episodes" / eid
        stats = metrics.get(eid, {})
        ep = dict(id=eid, title=outline.get("title", eid), synopsis=outline.get("summary", ""),
                  shotCount=stats.get("shot_count", 0), duration=stats.get("planned_duration_seconds", 0),
                  frameProgress={"done": sum(frames[eid]), "total": len(frames[eid])},
                  shots=[], packageShots=[], sceneIds=[], script="", hasSample=True)
        if eid == selected:
            draft = manifest(directory / "storyboard.json") or (manifest(task.script / "drafts" / (eid + ".json")) if task.script else {})
            shots = [episode_shot(s) for s in draft.get("shots", [])]
            ep.update(shots=shots, script=text_file(directory / "script.md"), packageShots=manifest(directory / "package.json").get("shots", []),
                      sceneIds=list(dict.fromkeys([s["scene_id"] for s in shots] + [n for n in index.active if n.startswith(eid + "_scene")])),
                      shotCount=len(shots), duration=round(sum(s["duration"] for s in shots), 2))
            if task.script:
                ep.update(opening=manifest(task.script / "openings" / (eid + ".json")),
                          plan=manifest(task.script / "plans" / (eid + ".json")))
        episodes.append(ep)
    return dict(task=summary(task), season=season or None, episodes=episodes, assets=assets,
                records=list(index.rows.values()), activeVersions=index.active, dependencies=index.dependencies)
