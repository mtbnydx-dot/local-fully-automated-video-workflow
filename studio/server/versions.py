import asyncio
import time
from pathlib import Path

from imagepipe.delivery import copy_asset
from imagepipe.plan import compile_plan
from scriptpipe.llm import DEFAULT_ENDPOINT, DEFAULT_KEY_NAME, GLMClient, load_key
from .files import IMAGE_EXTENSIONS, ROOT, manifest, media, now, project_file, read, relative, write_json
from .jobs import image_config, launch, single_image
from .records import call_index, SEP, script_path, script_record
from .schema import CodexOptions, Edit, ScriptOptions, Settings, settings
from .scripts import apply_script, check_candidate, current_payload


def freeze_original(index, node):
    folder = index.task.revisions / node / "original"
    if (folder / "record.json").exists():
        return
    original = index.full(index.active[node])
    output = original.get("outputImage")
    if output and output["url"]:
        copy_asset(output["path"], folder / "original.png")
        original["outputImage"] = media(folder / "original.png", output["label"], [node])
    if node in index.slots:
        target = index.task.package / index.slots[node]["path"]
        if target.is_file():
            copy_asset(target, folder / "target.png")
    else:
        target = script_path(index.task, node)
        if target and target.is_file():
            write_json(folder / "candidate.json", read(target))
        elif original.get("responseJson"):
            write_json(folder / "candidate.json", original["responseJson"])
    write_json(folder / "record.json", original)


def start_revision(task, edit: Edit, kind, index=None, launch_now=True):
    index = index or call_index(task)
    source = index.rows[edit.recordId]
    node = source["nodeId"]
    script = kind == "script"
    if script != (edit.kind == "deepseek_llm") or (script and source["kind"] != "deepseek_llm") or (not script and node not in index.slots):
        raise ValueError("调用与所选节点类型不匹配")
    batch = manifest(task.store / "batch.json")
    options = Settings.model_validate(batch["settings"]) if batch else settings()
    if script:
        options.script = ScriptOptions(**(options.script.model_dump() | edit.params | {"model": edit.model}))
    elif edit.kind == "codex_cli":
        options.codex = CodexOptions(**(options.codex.model_dump() | edit.params | {"model": edit.model}))
    else:
        width, height = map(int, str(edit.params["size"]).split("x"))
        options.gpt = type(options.gpt)(**(options.gpt.model_dump() | edit.params | {
            "model": edit.model, "native_width": width, "native_height": height}))
        image_config("gpt", options)
    if edit.kind == "gpt_image" and len(edit.attachments) > options.gpt.max_reference_images:
        raise ValueError("输入参考图超过所选图像引擎的上限")
    inputs = [(a, project_file(a.path, IMAGE_EXTENSIONS)) for a in edit.attachments]
    stamp = str(time.time_ns())
    directory = task.revisions / node / stamp
    freeze_original(index, node)
    attachments = []
    for i, (a, path) in enumerate(inputs, 1):
        target = directory / "inputs" / f"{i:02d}-{path.name}"
        copy_asset(path, target)
        attachments.append(media(target, a.label, a.assetIds))
    key = "rev:" + stamp
    row = source | dict(id=key, kind=edit.kind, origin="revision", version=index.versions[node]+1, attempt=1, model=edit.model,
                         startedAt=now(), status="running" if launch_now else "pending", error=None, params=edit.params, elapsedSeconds=0, files=[str(directory)], relPath=relative(directory))
    write_json(directory / "edit.json", edit.model_dump() | {"attachments": attachments})
    write_json(directory / "settings.json", options.model_dump())
    write_json(directory / "record.json", row)
    (task.store / "updated").touch()
    if launch_now:
        launch(directory, "revision", task.id, node, stamp)
    return key


def generate(task, directory):
    edit = read(directory / "edit.json")
    row = read(directory / "record.json")
    options = Settings.model_validate(read(directory / "settings.json"))
    node = row["nodeId"]
    if edit["kind"] == "deepseek_llm":
        script = options.script
        async def call():
            client = GLMClient(load_key(ROOT / ".env", "GLMKEY" if script.model.startswith("glm") else DEFAULT_KEY_NAME),
                               directory / "api", task.script_state.get("endpoint") or DEFAULT_ENDPOINT, script.model,
                               1, script.reasoning_effort, max_tokens=script.max_tokens)
            client.prompt_overrides = manifest(task.store / "prompts.json")
            try:
                system = edit["systemSkill"] + SEP + edit["prompt"] if edit["systemSkill"] else edit["prompt"]
                return await client.complete(node, system, edit["userPayload"], temperature=edit["params"].get("temperature", 0.7))
            finally:
                await client.close()
        try:
            candidate = asyncio.run(call())
            try:
                issues = check_candidate(task, node, candidate)
            except (ValueError, KeyError, TypeError, IndexError, StopIteration) as exc:
                issues = [{"code": "stage_output", "severity": "error", "message": str(exc) or "阶段结构与当前制作计划不符"}]
            write_json(directory / "candidate.json", candidate)
            write_json(directory / "checks" / (node + ".json"), issues)
            if errors := [i["message"] for i in issues if i["severity"] == "error"]:
                raise ValueError("；".join(errors))
        finally:
            calls = sorted((directory / "api").glob("*.request.json"))
            if calls:
                result = script_record(row, calls[-1], node, directory)
                if len(calls) > 1:
                    result["earlierAttempts"] = [script_record(row, p, node, directory) for p in calls[:-1]]
                result["files"] = list(map(str, sorted((directory / "api").glob("*.json"))))
                write_json(directory / "result.json", result)
        return
    provider = "codex" if edit["kind"] == "codex_cli" else "gpt"
    config = image_config(provider, options)
    single_image(directory, task.package, node, edit["prompt"], [r["path"] for r in edit["attachments"]], config,
                 options.codex if provider == "codex" else None)


def publish_image(task, index, node, source, selected, delivery=None):
    slot = index.slots[node]
    canonical = task.package / slot["path"]
    targets = set()
    for package in [task.package, *task.exports]:
        slots = manifest(package / "image_slots.json")
        for item in slots.get("shared_assets", []) + slots.get("first_frames", []):
            if item["asset_id"] == node:
                targets.add(package / item["path"])
        if slot["purpose"] != "first_frame":
            for path in (package / "episodes").glob("*/image_slots.json"):
                targets.update(path.parent / s["path"] for s in manifest(path).get("slots", [])
                               if s.get("source_asset_id") == node)
    # A later CLI resume reads the canonical run original before the delivery target.
    owner = None
    for run in reversed(task.images):
        items = manifest(run / "tasks.json")["tasks"]
        entry = next((t for t in items if t["asset_id"] == node), None)
        if entry:
            owner = run
            targets.add(Path(entry["target_path"]))
            break
    # Publish a fresh inode so future CLI writes can never change the saved version.
    temporary = canonical.with_name("." + canonical.name + ".studio.tmp")
    copy_asset(delivery or source, temporary)
    temporary.replace(canonical)
    for target in targets:
        copy_asset(canonical, target, hardlink=True)
    if owner:
        original = owner / "originals" / (node + ".png")
        if delivery:
            temporary = original.with_suffix(".studio.tmp")
            copy_asset(source, temporary)
            temporary.replace(original)
        else:
            copy_asset(canonical, original, hardlink=True)
        state = read(owner / "state.json", {})
        if node in state.get("tasks", {}):
            state["tasks"][node].update(status="completed", original=str(original), path=entry["target_path"], studio_version=selected)
            write_json(owner / "state.json", state)


def adopt(task, key):
    index = call_index(task)
    row = index.rows[key]
    node = row["nodeId"]
    if row["status"] not in ("retry", "success"):
        raise ValueError("只有成功生成的版本可以采用")
    if index.active[node] == key:
        return {}
    freeze_original(index, node)
    original = task.revisions / node / "original"
    frozen = read(original / "record.json")
    directory = index.sources[key][1] if row["origin"] == "revision" else original
    full = index.full(key)
    result = {}
    active = {"id": key}
    if node in index.slots:
        output = full["outputImage"]
        source = project_file(output["path"], IMAGE_EXTENSIONS)
        delivery = original / "target.png" if key == frozen["id"] and (original / "target.png").exists() else None
        publish_image(task, index, node, source, key, delivery)
        if row["origin"] == "revision":
            refs = [asset for image in read(directory / "edit.json")["attachments"] for asset in image["assetIds"]]
            scene = index.slots[node].get("scene_id")
            active["references"] = list(dict.fromkeys(refs + ([scene] if scene else [])))
    else:
        candidate = read(directory / "candidate.json") if row["origin"] == "revision" or key == frozen["id"] else full["responseJson"]
        if candidate is None:
            raise ValueError("归档中没有可采用的剧本产物")
        result = apply_script(task, node, candidate, directory)
    write_json(task.revisions / node / "active.json", active)
    (task.store / "updated").touch()
    return result


def rerun_nodes(task, nodes):
    index = call_index(task)
    batch = manifest(task.store / "batch.json")
    options = Settings.model_validate(batch["settings"]) if batch else settings()
    created, errors, plans = [], {}, {}
    for node in dict.fromkeys(nodes):
        try:
            record = index.rows[index.active[node]]
            if node in index.slots and record["origin"] == "revision":
                saved = read(index.sources[record["id"]][1] / "edit.json")
                refs = []
                for ref in saved["attachments"]:
                    keys = [k for k in ref["assetIds"] if k in index.slots]
                    refs.extend([media(task.package / index.slots[k]["path"], index.slot_title(index.slots[k]), [k]) for k in keys] or [ref])
                edit = Edit.model_validate(saved | {"recordId": record["id"], "attachments": refs})
                kind = "image"
            elif node in index.slots:
                provider = batch.get("imageProvider", "gpt" if record["kind"] == "gpt_image" else "codex")
                if provider not in plans:
                    plan = compile_plan(task.package, image_config(provider, options), prompt_overrides=manifest(task.store / "prompts.json"))
                    plans[provider] = {t.asset_id: t for t in plan.tasks}
                item = plans[provider][node]
                inputs = [media(task.package / index.slots[k]["path"], index.slot_title(index.slots[k]), [k]) for k in item.reference_ids]
                params = ({"effort": options.codex.effort} if provider == "codex" else
                          {"size": f"{options.gpt.native_width}x{options.gpt.native_height}", "quality": options.gpt.quality, "complexity": options.gpt.complexity})
                edit = Edit(recordId=record["id"], kind="codex_cli" if provider == "codex" else "gpt_image", model=getattr(options, provider).model,
                            prompt=item.prompt, params=params, attachments=inputs)
                kind = "image"
            elif record["kind"] == "deepseek_llm":
                full = index.full(record["id"])
                edit = Edit(recordId=full["id"], kind=full["kind"], model=full["model"], prompt=full["systemTemplate"],
                            systemSkill=full["systemSkill"], params=full["params"], userPayload=current_payload(task, node, full["userPayload"]))
                kind = "script"
            else:
                raise ValueError("本地装配节点随上游产物更新")
            key = start_revision(task, edit, kind, index, launch_now=False)
            created.append((node, key))
        except (ValueError, KeyError, FileNotFoundError) as exc:
            errors[node] = str(exc)
    if created:
        stamp = str(time.time_ns())
        folder = task.store / "downstream" / stamp
        write_json(folder / "nodes.json", created)
        launch(folder, "downstream", task.id, stamp)
    return {"ids": [key for _, key in created], "errors": errors}
