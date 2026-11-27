"""Apply an edited authoring stage with scriptpipe's scene resolver, assembler and exporter."""
from scriptpipe.export import export_season
from scriptpipe.checks import check_episode
from scriptpipe.long_checks import check_long_plan, check_long_season, check_opening, check_scene, resolve_scene
from scriptpipe.long_pipeline import assemble_episode, asset_catalog, compact_episode, merge_opening, prepare_episodes, scene_assets, sync_scene_plan
from scriptpipe.reading import _season_bounds
from videopipe.inputs import load_config
from .files import ROOT, manifest, read, write_json
from .records import episode_of, script_path


def production(task, ep):
    file = task.package / "episodes" / (ep or "ep01") / "production.yaml"
    return load_config(file if file.exists() else ROOT / "configs/b200.yaml")


def episode_plan(task, outline, change=None):
    eid = outline["id"]
    change = change or {}
    plan = change.get(eid + "_plan") or manifest(script_path(task, eid + "_plan"))
    if not plan:
        return {}
    opening = change.get(eid + "_opening") or manifest(script_path(task, eid + "_opening"))
    if opening:
        plan = merge_opening(plan, opening, task.script_state["brief"]["opening_duration_range_seconds"])
    return {**plan, "title": outline["title"], "synopsis": outline["summary"],
            "start_state": outline["start_state"], "end_state": outline["end_state"]}


def resolved_scene(raw, scene, config):
    if "events" in scene:
        return resolve_scene(raw, scene, language=config.script.language)
    # Older productions store the complete shots and sometimes the original global numbering.
    anchor = raw.get("anchor_shot_id") or raw["shots"][0]["id"]
    return {**raw, "anchor_shot_id": anchor}


def current_payload(task, node, historical):
    payload = dict(historical)
    eid = episode_of(node)
    outline = next((e for e in task.season.get("episodes", []) if e["id"] == eid), None)
    if not outline:
        return payload
    if "episode_plan" in payload:
        payload["episode_plan"] = outline
    if "asset_catalog" in payload:
        payload["asset_catalog"] = asset_catalog(task.season)
    if node.endswith("_plan") and "opening" in payload:
        payload["opening"] = manifest(script_path(task, eid + "_opening"))
    if node.endswith("_review") and "episode" in payload:
        draft = manifest(script_path(task, eid + "_draft"))
        if draft:
            payload["episode"] = compact_episode(draft)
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
    if node == "season":
        brief = task.script_state.get("brief", {})
        prepare_episodes(data["episodes"], brief.get("episode_count"), brief.get("target_episode_duration_seconds"))
    if node == "seasons":
        _season_bounds(data, len(manifest(task.script / "source.paragraphs.json")))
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
    reports = read(task.script / "episode_reviews.json", [])
    quality = read(task.script / "quality.json", {})
    if node == "season_review":
        quality["model_review"] = candidate
    else:
        ep = episode_of(node)
        reports = [r for r in reports if r["episode_id"] != ep]
        reports.append({"episode_id": ep, "review": candidate,
                        "issues": [{**i, "episode_id": ep} for i in candidate.get("issues", [])]})
        reports.sort(key=lambda r: r["episode_id"])
        write_json(task.script / "episode_reviews.json", reports)
    quality.update(episode_reviews=reports, llm_review="reported")
    issues = (quality.get("structural_issues", []) + quality.get("model_review", {}).get("issues", [])
              + [i for r in reports for i in r["issues"]])
    quality["open_errors"] = [i for i in issues if i.get("severity") == "error"]
    write_json(task.script / "quality.json", quality)
    if (task.package / "overview.json").is_file():
        write_json(task.package / "quality.json", quality)


def apply_script(task, node, candidate, directory):
    target = script_path(task, node)
    if not target:
        raise ValueError("此归档没有对应的 scriptpipe 阶段文件")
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
    episodes = [drafts.get(ep["id"]) or read(task.script / "drafts" / (ep["id"] + ".json")) or
                read(task.package / "episodes" / ep["id"] / "storyboard.json") for ep in season.get("episodes", [])]
    exported = False
    if rebuilding:
        waiting.extend(ep["id"] + "_draft" for ep, draft in zip(season["episodes"], episodes) if not draft and ep["id"] != eid)
    if rebuilding and not waiting and episodes and all(episodes):
        # Stage text first so a failed export never damages the currently published package.
        staging = directory / "export"
        checks = check_long_season(episodes, season, config=config)
        overview = export_season(season, episodes, staging, config)
        quality = dict(read(task.script / "quality.json", {}))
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
        write_json(task.script / "quality.json", quality)
        write_json(task.script / "checks/assembled.json", checks)
        exported = True
    write_json(target, candidate)
    for ep, draft in drafts.items():
        write_json(task.script / "drafts" / (ep + ".json"), draft)
        if ep in plans:
            write_json(task.script / "assembled_plans" / (ep + ".json"), plans[ep])
    if node.endswith("_review"):
        publish_review(task, node, candidate)
    return {"exported": exported, "waiting": waiting}
