"""Write drama once, design each scene, and compile the image/video handoff."""

from __future__ import annotations

import asyncio
import json
import math
from datetime import datetime, timezone
from pathlib import Path

from videopipe.inputs import load_config
from videopipe.models import PipelineConfig

from .export import episode_shot, export_season
from .llm import DEFAULT_MAX_TOKENS, GLMClient, write_json
from .reading import CONTEXT_TOKENS, prepare_source, stage_prompts
from .long_checks import check_long_plan, check_long_season, check_opening, check_scene, resolve_scene


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def compact_episode(episode: dict) -> dict:
    """Keep the actual shot evidence needed for story and production review."""
    fields = ("id", "scene_id", "location_id", "time_of_day", "characters", "prop_ids",
              "duration", "visual_en", "camera_en", "soundscape_en",
              "first_frame_prompt_en", "acceptance_en", "dialogue", "reference_priority", "non_diegetic_music_en",
              "story_events", "event_refs")
    return {**{k: v for k, v in episode.items() if k != "shots"},
            "shots": [{k: s[k] for k in fields if k in s} for s in episode.get("shots", [])]}


def production_brief(config: PipelineConfig) -> dict:
    return {
        "maximum_duration_seconds": config.comfyui.maximum_duration_seconds,
        "maximum_requested_duration_seconds": (config.comfyui.maximum_requested_duration(config.media.fps)
                                               if config.generator == "comfyui" else config.comfyui.maximum_duration_seconds),
        "width": config.media.width, "height": config.media.height, "fps": config.media.fps,
        "duration_rule": "Choose duration from the scene's dialogue, action and pacing within the configured workflow limit.",
        "dialogue_language": config.script.language,
        "language": "Chinese narrative fields; dialogue in the project's language or the specified line language; English production descriptions.",
        "non_diegetic_music": config.script.non_diegetic_music,
        "on_screen_text": config.script.on_screen_text,
    }


async def collect(tasks):
    """Let independent calls save their work even when another call fails."""
    results = await asyncio.gather(*tasks, return_exceptions=True)
    errors = [result for result in results if isinstance(result, BaseException)]
    if errors:
        raise RuntimeError("; ".join(str(error) for error in errors))
    return results


def story_evidence(episode: dict) -> dict:
    """Keep the actual ordered drama, without repeating art direction or dialogue."""
    fields = ("id", "scene_id", "location_id", "story_events")
    return {**{key: value for key, value in episode.items() if key != "shots"},
            "shots": [{key: shot[key] for key in fields} for shot in episode["shots"]]}


def selected_outlines(season, episode_ids):
    outlines = season["episodes"]
    if episode_ids is None:
        return outlines
    selected = set(episode_ids)
    missing = selected.difference(plan["id"] for plan in outlines)
    if missing:
        raise ValueError("Episodes outside the season plan: " + ", ".join(sorted(missing)))
    return [plan for plan in outlines if plan["id"] in selected]


async def run_long(source_path: Path, out: Path, client: GLMClient, *,
                   episode_count: int | None = None, episode_minutes: float | None = None,
                   only_episodes: list[str] | None = None,
                   chapters: tuple[int, int] | None = None, whole_book_season: int | None = None,
                   context_tokens: int = CONTEXT_TOKENS,
                   production_config: Path | None = None, notes_path: Path | None = None,
                   delivery: Path | None = None, stop_after: str | None = None, rerun_stage: bool = False,
                   review_reasoning_effort: str | None = None, long_review: str = "off",
                   prompt_overrides: dict[str, str] | None = None, temperature: float | None = None) -> dict:
    client.temperature_override = temperature
    state_file = out / "run.json"
    previous = read_json(state_file) if state_file.exists() else {}
    if previous.get("brief"):
        old_brief = previous["brief"]
        if episode_count is None:
            episode_count = old_brief["episode_count"]
        if episode_minutes is None and old_brief.get("target_episode_duration_seconds") is not None:
            episode_minutes = old_brief["target_episode_duration_seconds"] / 60
    if episode_count is not None and episode_count < 1:
        raise ValueError("episode_count must be positive")
    if episode_minutes is not None and (not math.isfinite(episode_minutes) or episode_minutes <= 0):
        raise ValueError("episode_minutes must be positive and finite")
    if long_review not in ("off", "report"):
        raise ValueError("long_review must be off or report")
    if whole_book_season is not None and (whole_book_season < 1 or chapters is not None):
        raise ValueError("Choose either a chapter range or a positive whole-book season number")
    review_reasoning_effort = review_reasoning_effort or client.reasoning_effort
    config = load_config(production_config or Path("configs/b200.yaml"))
    out.mkdir(parents=True, exist_ok=True)
    delivery = delivery or out / "delivery"
    brief = {
        **production_brief(config),
        "episode_count": episode_count,
        "target_episode_duration_seconds": episode_minutes * 60 if episode_minutes is not None else None,
        "target_season_duration_seconds": episode_count * episode_minutes * 60 if episode_count and episode_minutes else None,
    }
    brief["opening_duration_range_seconds"] = [5, min(10, brief["maximum_requested_duration_seconds"])]
    if brief["opening_duration_range_seconds"][1] < 5:
        raise ValueError("Long-form openings require a workflow that supports a clip of at least 5 seconds")
    reading = {"chapters": list(chapters) if chapters else None, "whole_book_season": whole_book_season,
               "context_tokens": context_tokens, "max_tokens": getattr(client, "max_tokens", DEFAULT_MAX_TOKENS)}
    # A Studio resume keeps the original reading window while later calls use the edited output budget.
    if previous.get("reading"):
        reading["max_tokens"] = previous["reading"]["max_tokens"]
    state = {"source": str(source_path.resolve()), "model": client.model,
             "endpoint": client.endpoint, "mode": "long_form", "brief": brief, "reading": reading,
             "planning_effort": client.reasoning_effort, "writing_effort": client.reasoning_effort,
             "review_effort": review_reasoning_effort, "long_review": long_review,
             "delivery": str(delivery.resolve()), "status": "running",
             "started_at": datetime.now(timezone.utc).isoformat()}
    stage_season = next((p for p in (out / "season.json", delivery / "season.json") if p.is_file()), None)
    rerun = stop_after if rerun_stage else None
    saved_season = read_json(stage_season) if stage_season and rerun != "season" else None
    cached_stage = stop_after == "season" and saved_season is not None
    if saved_season and stop_after in ("openings", "plans") and not rerun:
        cached_stage = all((out / stop_after / (p["id"] + ".json")).is_file()
                           for p in selected_outlines(saved_season, only_episodes))
    needs_drafts = stop_after not in ("reading", "season", "openings", "plans")

    def draft_path(eid):
        draft = out / "drafts" / (eid + ".json")
        return draft if draft.is_file() else delivery / "episodes" / eid / "storyboard.json"

    # Imported Studio tasks can start at a saved plan or storyboard without their upstream calls.
    from_cache = False
    if needs_drafts and saved_season:
        pending = [p for p in selected_outlines(saved_season, only_episodes)
                   if rerun == "drafts" or not draft_path(p["id"]).is_file()]
        if rerun == "exported":
            pending = []  # Export all available drafts; later outlines can still be unwritten.
        from_cache = all((out / "plans" / (p["id"] + ".json")).is_file() for p in pending)
    resume_stage = from_cache and stop_after in ("drafts", "review", "exported")
    if previous and not resume_stage:
        legacy_scope_change = "reading" not in previous and (chapters or whole_book_season)
        same_brief = previous.get("brief") == brief
        if cached_stage or rerun:
            # Legacy runs store additional creative-brief fields; a cached text stage only needs its original scope.
            same_brief = all(previous.get("brief", {}).get(k) == brief[k]
                             for k in ("episode_count", "target_episode_duration_seconds"))
        if (previous.get("source") != state["source"] or not same_brief
                or previous.get("reading", reading) != reading or legacy_scope_change):
            raise ValueError("Use a new output directory for a different source, prompt schema or duration plan")
    if (resume_stage or cached_stage) and previous:
        for field in ("brief", "reading", "source"):
            if field in previous:
                state[field] = previous[field]
    if previous:
        state["started_at"] = previous["started_at"]
    write_json(state_file, state)
    prompt = stage_prompts(prompt_overrides)
    notes = notes_path.read_text(encoding="utf-8") if notes_path else ""
    write_json(out / "creative_brief.json", state["brief"])

    def pause(stage):
        if stop_after != stage:
            return False
        state.update(status=f"{stage}_complete", stage=stage)
        write_json(state_file, state)
        client.event("stage_complete", stage=stage)
        return True

    async def checked(name, template, payload, destination, validate, *, overwrite=False):
        if not overwrite and destination.exists():
            cached = read_json(destination)
            if not any(issue["severity"] == "error" for issue in validate(cached)):
                return cached
        feedback = []
        candidate = None
        for attempt in range(3):
            data = {**payload}
            if feedback:
                data.update(previous_invalid_result=candidate, required_corrections=feedback)
            candidate = await client.complete(f"{name}_v{attempt}", prompt(template), data)
            issues = validate(candidate)
            write_json(out / "checks" / f"{name}_v{attempt}.json", issues)
            feedback = [issue for issue in issues if issue["severity"] == "error"]
            if not feedback:
                write_json(destination, candidate)
                return candidate
            write_json(out / "rejected" / f"{name}_v{attempt}.json", candidate)
        raise ValueError(f"{name} still has {len(feedback)} concrete structural errors")

    async def reviewed(name, template, payload, destination):
        input_path = out / "review_inputs" / destination.name
        if rerun != "review" and destination.exists() and input_path.exists() and read_json(input_path) == payload:
            return read_json(destination)
        review = await client.complete(name, prompt(template), payload,
                                       temperature=0.3, reasoning_effort=review_reasoning_effort)
        write_json(destination, review)
        write_json(input_path, payload)
        return review

    async def author():
        season_path = out / "season.json"
        scope_path = out / "reading/scope.json"
        if saved_season and rerun != "reading" and (out / "source.paragraphs.json").is_file():
            paragraphs = read_json(out / "source.paragraphs.json")
            bounds = read_json(scope_path)["source_range"] if scope_path.exists() else [1, len(paragraphs)]
            if pause("reading"):
                return None
            season = saved_season
        else:
            planning_input = {"brief": {key: brief[key] for key in (
                "episode_count", "target_episode_duration_seconds", "target_season_duration_seconds", "dialogue_language")},
                "editor_notes": notes}
            handoff = out / "reading/season_input.json"
            if handoff.is_file() and rerun != "reading":
                paragraphs = read_json(out / "source.paragraphs.json")
                material = {"source_scope": read_json(scope_path)}
                ranges = read_json(handoff)
                if ranges:
                    maps = []
                    for first, last in ranges:
                        path = out / "reading" / f"source_maps_{first}_{last}.json"
                        if not path.is_file():
                            path = out / "reading" / f"source_paragraphs_{first}_{last}.json"
                        maps.append({"source_range": [first, last], "material_map": read_json(path)["material_map"]})
                    material["source_maps"] = maps
                else:
                    first, last = material["source_scope"]["source_range"]
                    material["source_paragraphs"] = paragraphs[first - 1:last]
            else:
                paragraphs, material = await prepare_source(
                    source_path, out, client, prompt, planning_input, chapters=chapters, whole_book_season=whole_book_season,
                    context_tokens=context_tokens, max_tokens=reading["max_tokens"], rerun_stage=rerun)
                if stop_after == "reading":
                    write_json(handoff, [m["source_range"] for m in material.get("source_maps", [])])
            bounds = material["source_scope"]["source_range"]
            if pause("reading"):
                return None
            season = saved_season or await client.complete("long_season", prompt("long_season_plan_zh"), {**planning_input, **material})
        plans = season["episodes"]
        prepare_episodes(plans, episode_count, brief["target_episode_duration_seconds"])
        state.update(episode_count=len(plans), target_season_duration_seconds=sum(p["target_duration_seconds"] for p in plans))
        excerpts = {}
        if rerun == "season" or not season_path.exists():
            excerpts = {plan["id"]: source_excerpt(plan, paragraphs, bounds) for plan in plans}
            write_json(season_path, season)
        if pause("season"):
            return None

        plans = selected_outlines(season, only_episodes)
        if needs_drafts and rerun != "drafts":
            plans = [p for p in plans if not draft_path(p["id"]).is_file()]
        catalog = asset_catalog(season)

        opening_estimate = sum(brief["opening_duration_range_seconds"]) / 2

        async def plan_episode(plan):
            excerpt = excerpts[plan["id"]] if excerpts else source_excerpt(plan, paragraphs, bounds)
            opening = await checked(f"{plan['id']}_opening", "long_episode_opening_zh", {
                "episode_plan": plan, "source_excerpt": excerpt, "asset_catalog": catalog,
                "brief": {key: brief[key] for key in ("opening_duration_range_seconds", "dialogue_language",
                                                       "maximum_requested_duration_seconds")},
                "editor_notes": notes,
            }, out / "openings" / f"{plan['id']}.json",
                lambda candidate: check_opening(candidate, season, plan), overwrite=rerun == "openings")
            if stop_after == "openings":
                return
            destination = out / "plans" / f"{plan['id']}.json"
            result = await checked(f"{plan['id']}_plan", "long_episode_plan_zh", {
                "episode_plan": plan, "source_excerpt": excerpt, "asset_catalog": catalog,
                "opening": opening,
                "brief": {"target_episode_duration_seconds": plan["target_duration_seconds"],
                          "target_body_duration_seconds": plan["target_duration_seconds"] - opening_estimate,
                          **{key: brief[key] for key in ("dialogue_language", "maximum_requested_duration_seconds",
                                                         "opening_duration_range_seconds")}},
                "editor_notes": notes,
            }, destination, lambda candidate: check_long_plan(candidate, season, plan, opening=opening, require_targets=True),
                overwrite=rerun == "plans")
            result = merge_opening(result, opening, brief["opening_duration_range_seconds"])
            result.update({key: plan[key] for key in ("title", "start_state", "end_state")},
                          synopsis=plan["summary"], target_duration_seconds=plan["target_duration_seconds"])
            return result

        detailed_plans = await collect([plan_episode(plan) for plan in plans])
        if pause("openings"):
            return None
        if pause("plans"):
            return None

        await write_episodes(season, detailed_plans)
        return season

    async def write_episodes(season, detailed_plans):
        async def write_scene(plan, scene_plan):
            resolved = None
            opening_estimate = sum(brief["opening_duration_range_seconds"]) / 2
            destination = out / "scenes" / plan["id"] / (scene_plan["id"] + ".json")
            legacy = "beats" in scene_plan and "events" not in scene_plan
            if legacy and rerun != "drafts" and destination.is_file():
                saved = read_json(destination)
                if "event_refs" not in saved["shots"][0]:
                    anchor = scene_plan.get("anchor_shot_number", 1) - scene_plan.get("first_shot_number", 1)
                    return saved | {"shots": [episode_shot(s) for s in saved["shots"]],
                                    "anchor_shot_id": saved["shots"][anchor]["id"]}

            def validate(candidate):
                nonlocal resolved
                try:
                    scene = scene_plan | {"events": candidate["events"]} if legacy else scene_plan
                    resolved = resolve_scene(candidate, scene, language=config.script.language)
                except (ValueError, KeyError, TypeError) as exc:
                    return [{"severity": "error", "code": "scene_event_reference",
                             "episode_id": plan["id"], "shot_id": "", "message": str(exc),
                             "suggested_fix": "Use the scene's event IDs once in order, its registered cast, and the P3 field format."}]
                return check_scene(resolved, scene, plan, season, config=config)

            scene_target = scene_plan.get("target_duration_seconds")
            if not isinstance(scene_target, (int, float)) or scene_target <= 0:
                scene_target = plan["target_duration_seconds"] - (opening_estimate if scene_plan.get("opening") else 0)
            if scene_plan.get("opening"):
                scene_target += opening_estimate
            await checked(f"{plan['id']}_{scene_plan['id']}", "long_scene_write_zh", {
                "episode_id": plan["id"], "scene": scene_plan, "assets": scene_assets(season, scene_plan | {"events": scene_plan.get("events", [])}),
                "brief": {key: brief[key] for key in ("width", "height", "dialogue_language",
                                                       "maximum_requested_duration_seconds",
                                                       "non_diegetic_music", "on_screen_text")}
                | {"target_episode_duration_seconds": plan["target_duration_seconds"],
                   "target_scene_duration_seconds": scene_target},
                "editor_notes": notes,
            }, destination, validate, overwrite=rerun == "drafts")
            return resolved

        scenes = await collect([write_scene(plan, scene) for plan in detailed_plans for scene in plan["scenes"]])
        by_scene = {(scene["episode_id"], scene["scene_id"]): scene for scene in scenes}
        for plan in detailed_plans:
            episode = assemble_episode(plan, [by_scene[plan["id"], scene["id"]] for scene in plan["scenes"]])
            sync_scene_plan(episode, plan)
            write_json(out / "drafts" / f"{plan['id']}.json", episode)
            write_json(out / "assembled_plans" / f"{plan['id']}.json", plan)

    def load_drafts(plans):
        episodes = []
        for plan in plans:
            path = draft_path(plan["id"])
            if rerun == "exported" and only_episodes and plan["id"] not in only_episodes:
                published = delivery / "episodes" / plan["id"] / "storyboard.json"
                if published.is_file():
                    path = published
            episode = read_json(path)
            episode["shots"] = [episode_shot(shot) for shot in episode["shots"]]
            episodes.append(episode)
        return episodes

    try:
        if rerun == "exported" and not saved_season:
            raise ValueError("导出剧本包需要已生成的整季规划 season.json")
        if cached_stage:
            if not (out / "season.json").is_file():
                write_json(out / "season.json", saved_season)
            state["episode_count"] = len(saved_season["episodes"])
            pause(stop_after)
            return state
        if from_cache:
            season = saved_season
            detail = []
            for outline in pending:
                path = out / "plans" / (outline["id"] + ".json")
                plan = read_json(path)
                opening = out / "openings" / path.name
                if opening.is_file():
                    plan = merge_opening(plan, read_json(opening), brief["opening_duration_range_seconds"])
                plan.update({k: outline[k] for k in ("title", "start_state", "end_state")},
                            synopsis=outline["summary"], target_duration_seconds=outline.get("target_duration_seconds"))
                detail.append(plan)
            await write_episodes(season, detail)
        else:
            season = await author()
            if season is None:
                return state
        plans = selected_outlines(season, only_episodes)
        exporting = stop_after in (None, "exported")
        export_plans = [p for p in season["episodes"] if draft_path(p["id"]).is_file()] if exporting else plans
        exported_episodes = load_drafts(export_plans)
        if rerun == "exported" and not exported_episodes:
            raise ValueError("没有可导出的分集草稿")
        selection = {p["id"] for p in plans}
        episodes = [ep for ep in exported_episodes if ep["id"] in selection]
        checks = check_long_season(exported_episodes, season, config=config, episode_ids=[p["id"] for p in export_plans])
        write_json(out / "checks" / "assembled.json", checks)
        if pause("drafts"):
            return state

        quality_path = out / "quality.json"
        previous_quality = read_json(quality_path) if quality_path.is_file() else {}
        if not previous_quality and (rerun == "exported" or (rerun == "review" and only_episodes)):
            published = delivery / "quality.json"
            previous_quality = read_json(published) if published.is_file() else {}
        reviews = {r["episode_id"]: r for r in previous_quality.get("episode_reviews", [])}
        season_review = previous_quality.get("model_review", {})
        full_season = len(plans) == len(season["episodes"])
        reviewed_for_export = (stop_after == "exported" and selection <= reviews.keys()
                               and (not full_season or season_review))
        if long_review == "report" and rerun != "exported" and not reviewed_for_export:
            async def review_episode(plan, episode):
                review = await reviewed(f"{episode['id']}_review_0", "long_episode_review_zh", {
                    "episode_plan": plan, "episode": compact_episode(episode), "editor_notes": notes,
                }, out / "reviews" / f"{episode['id']}_0.json")
                return {"episode_id": episode["id"], "review": review,
                        "issues": [{**issue, "episode_id": episode["id"]} for issue in review.get("issues", [])]}

            for row in await collect([review_episode(p, ep) for p, ep in zip(plans, episodes)]):
                reviews[row["episode_id"]] = row
            if full_season and (rerun != "review" or only_episodes is None):
                season_review = await reviewed("season_review_0", "long_season_review_zh", {
                    "season_plan": {"title": season["title"], "logline": season.get("logline", ""), "episodes": plans},
                    "episodes": [story_evidence(episode) for episode in episodes], "editor_notes": notes,
                }, out / "reviews" / "season_0.json")
        local_reviews = [reviews[p["id"]] for p in season["episodes"] if p["id"] in reviews]
        if not exporting and not full_season:
            checks = [i for i in previous_quality.get("structural_issues", [])
                      if i.get("episode_id") and i["episode_id"] not in selection] + checks
        write_json(out / "episode_reviews.json", local_reviews)
        quality = {"status": "text_complete_images_pending", "structural_issues": checks,
                   "llm_review": "reported" if local_reviews or season_review else "skipped",
                   "episode_reviews": local_reviews, "model_review": season_review,
                   "open_errors": [issue for issue in checks + season_review.get("issues", [])
                                   + [issue for review in local_reviews for issue in review["issues"]]
                                   if issue["severity"] == "error"],
                   "scope": "Actual text/package checks only; no images, audio or video generated."}
        write_json(quality_path, quality)
        if pause("review"):
            if (delivery / "overview.json").is_file():
                write_json(delivery / "quality.json", quality)
            return state
        summary = export_season(season, exported_episodes, delivery, config, prompt_overrides=prompt_overrides,
                                rewrite_episodes=selection if rerun == "exported" and only_episodes else None)
        write_json(delivery / "quality.json", quality)
        if quality["open_errors"]:
            summary["status"] = "needs_text_revision_images_pending"
            write_json(delivery / "overview.json", summary)
        if stop_after == "exported":
            state["stage"] = "exported"
        state.update(status="needs_text_revision" if quality["open_errors"] else "text_ready",
                     finished_at=datetime.now(timezone.utc).isoformat(), summary=summary)
        write_json(state_file, state)
        client.event("export_finished", status=state["status"], output=str(delivery))
        return state
    except Exception as exc:
        state.update(status="failed", error=str(exc).replace(client.key, "[REDACTED]"))
        write_json(state_file, state)
        raise


def prepare_episodes(plans: list[dict], episode_count: int | None, fixed_seconds: float | None) -> None:
    if not plans or (episode_count is not None and len(plans) != episode_count):
        raise ValueError("Season must contain the requested episodes")
    for number, plan in enumerate(plans, 1):
        plan["id"] = f"ep{number:02}"
        seconds = fixed_seconds if fixed_seconds is not None else plan.get("target_duration_seconds")
        if type(seconds) not in (int, float) or not math.isfinite(seconds) or seconds <= 0:
            raise ValueError(f"{plan['id']}: target_duration_seconds must be positive")
        plan["target_duration_seconds"] = seconds


def source_excerpt(plan: dict, paragraphs: list[dict], bounds=None) -> list[dict]:
    """Resolve P1 selections in source order, keeping the selected original text."""
    ranges = plan.get("source_ranges")
    if not isinstance(ranges, list) or not ranges:
        raise ValueError(f"{plan['id']}: source_ranges must contain paragraph ranges")
    for pair in ranges:
        if (not isinstance(pair, list) or len(pair) != 2
                or any(type(number) is not int for number in pair)):
            raise ValueError(f"{plan['id']}: source_ranges entries must be [start, end] integers")
    first, last = bounds or (1, len(paragraphs))
    result, previous_end = [], first - 1
    # P1 may list a flashback after a later passage; extraction follows source order.
    for start, end in sorted(ranges):
        if not previous_end < start <= end <= last:
            raise ValueError(f"{plan['id']}: source_ranges must be nonoverlapping and within the numbered source")
        result.extend(paragraphs[start - 1:end])
        previous_end = end
    return result


def asset_catalog(season: dict) -> dict:
    """Give the dramatist an inventory without repeated visual descriptions."""
    return {
        "characters": [{"id": item["id"], "name": item["name"],
                        "dramatic_profile_zh": item["dramatic_profile_zh"],
                        "wardrobe_ids": [wardrobe["id"] for wardrobe in item["wardrobes"]]}
                       for item in season["characters"]],
        **{key: [{"id": item["id"], "name": item["name"]} for item in season[key]]
           for key in ("locations", "props")},
    }


def scene_assets(season: dict, scene: dict) -> dict:
    """Include the scene's visual assets and voices, including off-screen speakers."""
    wardrobes = {member["id"]: member["wardrobe_id"] for member in scene["characters"]}
    speakers = {event["speaker_id"] for event in scene["events"] if "speaker_id" in event}
    characters = [{**item, "wardrobes": [wardrobe for wardrobe in item["wardrobes"]
                                         if wardrobe["id"] == wardrobes.get(item["id"])]}
                  for item in season["characters"] if item["id"] in wardrobes or item["id"] in speakers]
    return {"style_en": season["style_en"], "characters": characters,
            "locations": [item for item in season["locations"] if item["id"] == scene["location_id"]],
            "props": [item for item in season["props"] if item["id"] in scene["prop_ids"]]}


def merge_opening(plan: dict, opening: dict, duration_range: list[float]) -> dict:
    """Join the two authors' events while preserving one continuous physical scene."""
    first_scene = {key: opening[key] for key in ("location_id", "time_of_day", "characters", "prop_ids", "events")}
    first_scene.update(id=f"{plan['id']}_scene01", opening={
        "event_ids": [event["id"] for event in opening["events"]],
        "duration_range_seconds": duration_range,
    })
    remaining = plan["scenes"]
    if remaining[0]["id"] == first_scene["id"]:
        continuation = remaining[0]
        first_scene.update(characters=continuation["characters"], prop_ids=continuation["prop_ids"],
                           events=opening["events"] + continuation["events"],
                           target_duration_seconds=continuation.get("target_duration_seconds"))
        remaining = remaining[1:]
    return {**plan, "scenes": [first_scene, *remaining]}


def assemble_episode(plan: dict, scenes: list[dict]) -> dict:
    """Assign final episode IDs after writers choose each scene's shot count."""
    episode = {key: plan[key] for key in ("id", "title", "synopsis", "start_state", "end_state")}
    episode["shots"] = []
    for scene in scenes:
        first = len(episode["shots"]) + 1
        ids = {shot["id"]: f"{plan['id']}_s{first + index:03}" for index, shot in enumerate(scene["shots"])}
        anchor = ids[scene["anchor_shot_id"]]
        episode["shots"].extend({**shot, "id": ids[shot["id"]], "scene_anchor_shot_id": anchor}
                                for shot in scene["shots"])
    return episode


def sync_scene_plan(episode: dict, plan: dict) -> None:
    """Record actual shot ranges after scene assembly."""
    for scene in plan["scenes"]:
        members = [(index, shot) for index, shot in enumerate(episode["shots"], 1) if shot["scene_id"] == scene["id"]]
        ids = {shot["id"]: index for index, shot in members}
        anchor = members[0][1]["scene_anchor_shot_id"]
        scene.update(first_shot_number=members[0][0], last_shot_number=members[-1][0], anchor_shot_number=ids[anchor])
