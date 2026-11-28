"""Apply an edited authoring stage with scriptpipe's scene resolver, assembler and exporter."""
from scriptpipe.export import export_season
from scriptpipe.checks import check_episode
from scriptpipe.long_checks import check_long_plan, check_long_season, check_opening, check_scene, resolve_scene
from scriptpipe.long_pipeline import assemble_episode, asset_catalog, compact_episode, merge_opening, prepare_episodes, production_brief, scene_assets, source_excerpt, sync_scene_plan
from scriptpipe.reading import _season_bounds, season_window
from videopipe.inputs import load_config
from .files import ROOT, manifest, read, text_file, write_json
from .schema import settings
from videopipe.prompts import template_text
from .steps import episode_of, script_path, script_template


def production(task, ep):
    file = task.package / "episodes" / (ep or "ep01") / "production.yaml"
    return load_config(file if file.exists() else ROOT / "configs/b200.yaml")


def episode_draft(task, eid):
    return manifest(task.work / "drafts" / (eid + ".json")) or manifest(task.package / "episodes" / eid / "storyboard.json")


def episode_shot(shot):
    if "story_events" in shot:
        return shot
    events = []
    if action := shot.get("beat_zh") or shot.get("action_start_zh"):
        events.append({"action_zh": action})
    events.extend(shot.get("dialogue", []))
    return {**shot, "story_events": [{"id": str(i), **event} for i, event in enumerate(events)]}


def review_input(task, outline):
    eid = outline["id"]
    draft = episode_draft(task, eid)
    if not draft:
        plan = manifest(task.work / "plans" / (eid + ".json"))
        shots = []
        for path in sorted((task.work / "scenes" / eid).glob("*.json")):
            shots.extend({"scene_id": path.stem, **s} for s in manifest(path).get("shots", []))
        draft = {"id": eid, "title": outline.get("title", eid), "available_plan": plan or outline, "shots": shots}
    return {**draft, "shots": [episode_shot(s) for s in draft["shots"]]}


def review_evidence(task, outline):
    episode = review_input(task, outline)
    return {**episode, "shots": [{k: s[k] for k in ("id", "scene_id", "location_id", "story_events") if k in s}
                                for s in episode["shots"]]}


def board_scenes(draft):
    scenes = {}
    for shot in draft.get("shots", []):
        sid = shot.get("scene_id") or draft["id"]
        s = scenes.setdefault(sid, {"id": sid, "location_id": shot.get("location_id", ""), "time_of_day": shot.get("time_of_day", ""),
                                    "characters": [], "prop_ids": [], "events": []})
        for key in ("characters", "prop_ids"):
            for ref in shot.get(key, []):
                if ref not in s[key]:
                    s[key].append(ref)
        events = shot.get("story_events") or ([{"action_zh": shot.get("beat_zh", "")}] + shot.get("dialogue", []))
        s["events"].extend({"id": f"{shot['id']}_ev{i:03}", **event} for i, event in enumerate(events, 1))
    return scenes


def episode_plan(task, outline, change=None):
    eid = outline["id"]
    change = change or {}
    plan = change.get(eid + "_plan") or manifest(script_path(task, eid + "_plan"))
    draft = episode_draft(task, eid)
    if not plan:
        scenes = board_scenes(draft)
        if not scenes:
            return {}
        plan = {"id": eid, "scenes": list(scenes.values())}
    elif draft and any("events" not in scene for scene in plan["scenes"]):
        archived = board_scenes(draft)
        plan = {**plan, "scenes": [archived.get(s["id"], {}) | s for s in plan["scenes"]]}
    opening = change.get(eid + "_opening") or manifest(script_path(task, eid + "_opening"))
    if opening:
        plan = merge_opening(plan, opening, task.script_state.get("brief", {}).get("opening_duration_range_seconds", [5, 10]))
    return {**plan, "title": outline["title"], "synopsis": outline.get("summary", ""),
            "start_state": outline.get("start_state", ""), "end_state": outline.get("end_state", "")}


def resolved_scene(raw, scene, config):
    if "events" in scene and raw.get("shots") and "character_ids" in raw["shots"][0]:
        return resolve_scene(raw, scene, language=config.script.language)
    # Older productions store the complete shots and sometimes the original global numbering.
    anchor = raw.get("anchor_shot_id") or raw["shots"][0]["id"]
    return {**raw, "anchor_shot_id": anchor}


def current_payload(task, node, historical):
    payload = dict(historical)
    eid = episode_of(node)
    outline = next((e for e in task.season.get("episodes", []) if e["id"] == eid), None)
    if (task.store / "notes.md").exists() and "editor_notes" in payload:
        payload["editor_notes"] = text_file(task.store / "notes.md")
    if node == "season" and "source_scope" in payload and payload["source_scope"] != manifest(task.work / "reading/scope.json"):
        latest = rebuild_record(task, {"nodeId": node}, [], None)["userPayload"]
        for key in ("source_paragraphs", "source_maps", "source_scope"):
            payload.pop(key, None)
            if key in latest:
                payload[key] = latest[key]
    if "source_maps" in payload:
        maps = []
        for entry in payload["source_maps"]:
            lo, hi = entry["source_range"]
            for prefix in ("source_maps", "source_paragraphs"):
                saved = manifest(task.work / "reading" / f"{prefix}_{lo}_{hi}.json")
                if saved:
                    entry = {**entry, "material_map": saved["material_map"]}
                    break
            maps.append(entry)
        payload["source_maps"] = maps
    if node == "season_review":
        payload["season_plan"] = {k:task.season.get(k) for k in ("title", "logline", "episodes")}
        payload["episodes"] = [review_evidence(task, e) for e in task.season["episodes"]]
    if not outline:
        return payload
    if "episode_plan" in payload:
        payload["episode_plan"] = outline
    if "asset_catalog" in payload:
        payload["asset_catalog"] = asset_catalog(task.season)
    if node.endswith("_plan") and "opening" in payload:
        payload["opening"] = manifest(script_path(task, eid + "_opening"))
    if node.endswith("_review") and "episode" in payload:
        payload["episode"] = compact_episode(review_input(task, outline))
    if "_scene" in node and "scene" in payload:
        scene = next((s for s in episode_plan(task, outline).get("scenes", []) if s["id"] == node), None)
        if scene:
            payload["scene"] = scene
            if "assets" in payload and "events" in scene:
                payload["assets"] = scene_assets(task.season, scene)
    return payload


def check_candidate(task, node, data):
    eid = episode_of(node)
    season = task.season
    if script_path(task, node) is None:
        return []
    if node == "season":
        brief = task.script_state.get("brief", {})
        prepare_episodes(data["episodes"], brief.get("episode_count"), brief.get("target_episode_duration_seconds"))
    if node == "seasons":
        _season_bounds(data, len(manifest(task.work / "source.paragraphs.json")))
    if node.startswith(("source_paragraphs_", "source_maps_")) and not data.get("material_map", "").strip():
        return [{"code": "material_map", "severity": "error", "message": "阅读结果缺少 material_map"}]
    if not eid:
        return []
    outline = next(e for e in season["episodes"] if e["id"] == eid)
    if node == eid:
        return check_episode(data, season, config=production(task, eid))
    if node.endswith("_opening"):
        return check_opening(data, season, outline)
    if node.endswith("_plan"):
        # Older authoring plans carry beats rather than the current formal event schema.
        old = manifest(script_path(task, node))
        if old and "beats" in old["scenes"][0] and "events" not in old["scenes"][0]:
            return [] if data.get("id") == eid and data.get("scenes") else [{"severity": "error", "message": "缺少本集分场规划"}]
        return check_long_plan(data, season, outline, opening=manifest(script_path(task, eid + "_opening")) or None)
    if "_scene" in node:
        scene = next(s for s in episode_plan(task, outline)["scenes"] if s["id"] == node)
        config = production(task, eid)
        return check_scene(resolved_scene(data, scene, config), scene, outline, season, config=config)
    return []


def publish_review(task, node, candidate):
    reports = read(task.work / "episode_reviews.json", [])
    quality = read(task.work / "quality.json") or manifest(task.package / "quality.json").copy()
    if node == "season_review":
        quality["model_review"] = candidate
    else:
        ep = episode_of(node)
        reports = [r for r in reports if r["episode_id"] != ep]
        reports.append({"episode_id": ep, "review": candidate,
                        "issues": [{**i, "episode_id": ep} for i in candidate.get("issues", [])]})
        reports.sort(key=lambda r: r["episode_id"])
        write_json(task.work / "episode_reviews.json", reports)
    quality.update(episode_reviews=reports, llm_review="reported")
    issues = (quality.get("structural_issues", []) + quality.get("model_review", {}).get("issues", [])
              + [i for r in reports for i in r["issues"]])
    quality["open_errors"] = [i for i in issues if i.get("severity") == "error"]
    write_json(task.work / "quality.json", quality)
    if (task.package / "overview.json").is_file():
        write_json(task.package / "quality.json", quality)


def apply_script(task, node, candidate, directory):
    target = script_path(task, node)
    if target is None:
        write_json(task.store / "replays" / (node + ".json"), candidate)
        return {"replayOnly": True}
    season = candidate if node == "season" else task.season
    eid = episode_of(node)
    affected = [ep for ep in season.get("episodes", []) if not eid or ep["id"] == eid]
    rebuilding = node in ("season", eid) or node.endswith(("_opening", "_plan")) or "_scene" in node
    drafts, plans, waiting = {}, {}, []
    config = production(task, eid)
    for outline in affected if rebuilding else []:
        ep = outline["id"]
        if node == ep:
            drafts[ep] = candidate
            continue
        try:
            plan = episode_plan(task, outline, {node: candidate})
            if not plan:
                waiting.append(ep + "_plan")
                continue
            scenes = []
            for descriptor in plan["scenes"]:
                sid = descriptor["id"]
                raw = candidate if node == sid else read(script_path(task, sid))
                if not raw:
                    shots = [s for s in episode_draft(task, ep).get("shots", []) if s.get("scene_id") == sid]
                    if shots:
                        raw = {"episode_id": ep, "scene_id": sid, "shots": shots,
                               "anchor_shot_id": shots[0].get("scene_anchor_shot_id") or shots[0]["id"]}
                if not raw:
                    waiting.append(sid)
                    break
                try:
                    scenes.append(resolved_scene(raw, descriptor, config))
                except (KeyError, ValueError, TypeError):
                    waiting.append(sid)
                    break
            else:
                draft = assemble_episode(plan, scenes)
                sync_scene_plan(draft, plan)
                drafts[ep], plans[ep] = draft, plan
        except (KeyError, ValueError, IndexError) as exc:
            waiting.append(f"{ep} · {exc}")
    episodes = [drafts.get(ep["id"]) or read(task.work / "drafts" / (ep["id"] + ".json")) or
                read(task.package / "episodes" / ep["id"] / "storyboard.json") for ep in season.get("episodes", [])]
    exported = False
    if rebuilding:
        waiting.extend(ep["id"] + "_draft" for ep, draft in zip(season["episodes"], episodes) if not draft and ep["id"] != eid)
    if rebuilding and not waiting and episodes and all(episodes):
        # Stage text first so a failed export never damages the currently published package.
        staging = directory / "export"
        checks = check_long_season(episodes, season, config=config)
        overview = export_season(season, episodes, staging, config, prompt_overrides=manifest(task.store / "prompts.json"))
        quality = dict(read(task.work / "quality.json", {}))
        reports = [i for i in quality.get("open_errors", []) if i in quality.get("model_review", {}).get("issues", [])
                   or any(i in r.get("issues", []) for r in quality.get("episode_reviews", []))]
        quality.update(structural_issues=checks, open_errors=reports + [i for i in checks if i["severity"] == "error"])
        if quality["open_errors"]:
            overview["status"] = "needs_text_revision_images_pending"
            write_json(staging / "overview.json", overview)
        write_json(staging / "quality.json", quality)
        for file in staging.rglob("*"):
            if file.is_file():
                dest = task.package / file.relative_to(staging)
                dest.parent.mkdir(parents=True, exist_ok=True)
                file.replace(dest)
        write_json(task.work / "quality.json", quality)
        write_json(task.work / "checks/assembled.json", checks)
        exported = True
    if node == "seasons" and (number := task.script_state.get("reading", {}).get("whole_book_season")):
        first, last, context = season_window(candidate, number, target)
        write_json(task.work / "reading/scope.json", {"source_range": [first + 1, last], **context})
    write_json(target, candidate)
    for ep, draft in drafts.items():
        write_json(task.work / "drafts" / (ep + ".json"), draft)
        if ep in plans:
            write_json(task.work / "assembled_plans" / (ep + ".json"), plans[ep])
    if node.endswith("_review"):
        publish_review(task, node, candidate)
    return {"exported": exported, "waiting": waiting}


def rebuild_record(task, row, paths, scene_id):
    node = row["nodeId"]
    eid = episode_of(node)
    season = task.season
    outlines = season.get("episodes", [])
    outline = next((e for e in outlines if e["id"] == eid), {})
    draft = episode_draft(task, eid) if eid else {}
    saved = read(paths[0], {}) if paths else {}
    if scene_id and "scene_id" not in saved:
        shots = [s for s in saved.get("shots", []) if s.get("scene_id") == scene_id]
        saved = {"episode_id": eid, "scene_id": scene_id, "shots": shots,
                 "anchor_shot_id": (shots[0].get("scene_anchor_shot_id") or shots[0]["id"]) if shots else ""}
    brief = production_brief(production(task, eid)) | task.script_state.get("brief", {})
    duration = outline.get("target_duration_seconds") or next((e.get("target_duration_seconds") for e in outlines), None)
    brief.setdefault("episode_count", len(outlines) or None)
    brief.setdefault("target_episode_duration_seconds", duration)
    brief.setdefault("target_season_duration_seconds", sum(e.get("target_duration_seconds") or 0 for e in outlines) or None)
    brief.setdefault("opening_duration_range_seconds", [5, min(10, brief["maximum_requested_duration_seconds"])])
    notes = text_file(task.store / "notes.md")
    payload = {"editor_notes": notes}
    paragraphs = manifest(task.work / "source.paragraphs.json")
    scope = manifest(task.work / "reading/scope.json")
    if node == "season" or node == "seasons" or node.startswith(("source_paragraphs_", "source_maps_")):
        first, last = scope.get("source_range", [1, len(paragraphs)])
        if node == "seasons":
            first, last = 1, len(paragraphs)
        if node.startswith("source_"):
            first, last = map(int, node.split("_")[-2:])
        maps = []
        if not node.startswith("source_paragraphs_"):
            for path in (task.work / "reading").glob("source_*.json"):
                if path.stem == node:
                    continue
                lo, hi = map(int, path.stem.split("_")[-2:])
                if first <= lo <= hi <= last:
                    maps.append({"source_range": [lo, hi], "material_map": manifest(path)["material_map"]})
        if maps:
            selected = []
            for item in sorted(maps, key=lambda m: (m["source_range"][0], -m["source_range"][1])):
                if not selected or item["source_range"][0] > selected[-1]["source_range"][1]:
                    selected.append(item)
            payload["source_maps"] = selected
        elif paragraphs:
            payload["source_paragraphs"] = paragraphs[first-1:last]
        else:
            payload.update(existing_season=season, material=text_file(task.package / "treatment.md") or text_file(task.work / "source.cleaned.txt"))
        if not node.startswith("source_"):
            payload.update(brief={k: brief[k] for k in ("episode_count", "target_episode_duration_seconds", "target_season_duration_seconds", "dialogue_language")})
            if node == "season":
                payload["source_scope"] = scope
    elif node == "season_review":
        payload.update(season_plan={"title": season["title"], "logline": season.get("logline", ""), "episodes": outlines},
                       episodes=[review_evidence(task, e) for e in outlines])
    elif node.endswith("_review"):
        payload.update(episode_plan=outline, episode=compact_episode(review_input(task, outline)))
    elif node.endswith(("_plan", "_opening")):
        excerpt = source_excerpt(outline, paragraphs, scope.get("source_range")) if paragraphs and outline.get("source_ranges") else []
        payload.update(episode_plan=outline, asset_catalog=asset_catalog(season), source_excerpt=excerpt,
                       brief={k: brief[k] for k in ("opening_duration_range_seconds", "dialogue_language", "maximum_requested_duration_seconds")})
        if not excerpt:
            payload["existing_episode"] = draft or saved
        if node.endswith("_plan"):
            payload["opening"] = manifest(script_path(task, eid + "_opening"))
            payload["brief"]["target_episode_duration_seconds"] = outline.get("target_duration_seconds", duration)
    else:
        scene = next(s for s in episode_plan(task, outline)["scenes"] if s["id"] == node)
        payload.update(episode_id=eid, scene=scene, assets=scene_assets(season, scene) if "events" in scene else asset_catalog(season),
                       brief={k: brief[k] for k in ("width", "height", "dialogue_language", "maximum_requested_duration_seconds", "non_diegetic_music", "on_screen_text")})
    overrides = manifest(task.store / "prompts.json")
    options = manifest(task.store / "batch.json").get("settings", {}).get("script") or settings().script.model_dump()
    template = script_template(node)
    checks = sorted((task.work / "checks").glob(f"*{node}_v*.json"))
    params = {k: options[k] for k in ("reasoning_effort", "max_tokens")}
    if node.endswith("_review"):
        params["temperature"] = 0.3
    return row | dict(systemSkill=template_text(ROOT / "skills/short-drama-writing/SKILL.md", overrides),
        systemTemplate=template_text(ROOT / template, overrides), templatePath=template, userPayload=payload,
        responseJson=saved, model=options["model"], params=params,
        checkIssues=read(checks[-1], []) if checks else [], usage={}, reasoningChars=0)
