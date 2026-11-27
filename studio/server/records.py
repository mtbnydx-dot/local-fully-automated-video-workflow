"""Index call headers. Read full prompts, worker files and model output on selection."""
import json
import re
from collections import Counter, defaultdict
from dataclasses import asdict
from pathlib import Path

from imagepipe.cli import _load_config
from imagepipe.plan import compile_plan
from scriptpipe.llm import parse_json
from .files import ROOT, iso, manifest, media, read, text_file

SEP = "\n\n# 当前阶段任务\n\n"
STAGES = {"opening": "开场编剧", "plan": "分场规划", "draft": "装配剧本", "quality": "校验与审阅", "review": "分集审阅"}


def script_node(name):
    base = re.sub(r"_v\d+$", "", name)
    if base == "long_season":
        return "season"
    if re.match(r"ep\d+_ep\d+_scene", base):
        return base.split("_", 1)[1]
    return re.sub(r"(_review)_\d+$", r"\1", base)


def episode_of(node):
    match = re.match(r"(ep\d+)(?:_|$)", node)
    return match[1] if match else None


def script_path(task, node):
    if not task.script:
        return None
    ep = episode_of(node)
    if node in ("season", "long_season"):
        return task.script / "season.json"
    if node == "season_review":
        return task.script / "reviews/season_0.json"
    if ep:
        if node == ep:
            return task.script / "drafts" / (ep + ".json")
        part = node[len(ep) + 1:]
        if part.startswith("scene"):
            return task.script / "scenes" / ep / (node + ".json")
        if part in ("opening", "plan", "draft"):
            return task.script / (part + "s") / (ep + ".json")
        if part == "review":
            return task.script / "reviews" / (ep + "_0.json")
    candidate = task.script / "reading" / (node + ".json")
    if node == "seasons" or re.fullmatch(r"(source_paragraphs|source_maps)_\d+_\d+", node) or candidate.is_file():
        return candidate
    return None


def record_base(task, node, key, kind, label, status, started, **fields):
    return dict(id=key, taskId=task.id, nodeId=node, kind=kind, label=label, status=status,
                startedAt=started, model="", params={}, elapsedSeconds=0, attempt=1, origin="archive",
                files=[], episodeId=episode_of(node)) | fields


class CallIndex:
    def __init__(self, task):
        self.task = task
        self.rows = {}
        self.sources = {}
        self.active = {}
        self.versions = Counter()
        self.slots = {s["asset_id"]: s for s in task.slots}
        self.dependencies = {key: slot.get("reference_asset_ids", []) for key, slot in self.slots.items()}
        self.plans = {}
        self.names = {item["id"]: item["name"] for group in ("characters", "props", "locations")
                      for item in task.season.get(group, [])}
        self._script_calls()
        self._local_artifacts()
        for key, slot in self.slots.items():
            if slot.get("scene_id") in self.active:
                self.dependencies[key] = [*self.dependencies[key], slot["scene_id"]]
        for run in task.images:
            self._image_calls(run)
        for key, slot in self.slots.items():
            if key not in self.active:
                self.add_asset_file(key, slot)
        for folder in sorted(task.revisions.glob("*/*/record.json")):
            if folder.parent.name == "original":
                continue
            row = read(folder)
            self.add(row, ("revision", folder.parent), activate=False)
        for path in task.revisions.glob("*/active.json"):
            chosen = read(path)
            self.active[path.parent.name] = chosen["id"]
            if "references" in chosen:
                self.dependencies[path.parent.name] = chosen["references"]

    def add(self, row, source, activate=True):
        node = row["nodeId"]
        self.versions[node] += 1
        row.setdefault("version", self.versions[node])
        self.rows[row["id"]] = row
        self.sources[row["id"]] = source
        if activate and (row["status"] in ("success", "retry") or node not in self.active):
            self.active[node] = row["id"]

    def slot_title(self, s):
        if s.get("shot_id"):
            return "镜头 " + s["shot_id"].split("_s")[-1]
        key = s.get("character_id") or s.get("location_id") or s.get("prop_id")
        return self.names.get(key, s["asset_id"]) + (" · " + s["wardrobe_id"] if s.get("wardrobe_id") else "")

    def _script_calls(self):
        if not self.task.script:
            return
        api = self.task.script / "api"
        state = self.task.script_state
        for request in sorted(api.glob("*.request.json"), key=lambda p: p.name.split(".")[-4]):
            parts = request.name.rsplit(".", 4)
            if len(parts) != 5 or not parts[1].isdigit():
                continue
            name, stamp, attempt = parts[:3]
            node = script_node(name)
            base = request.name.removesuffix(".request.json")
            error = api / (base + ".error.json")
            response = api / (base + ".response.json")
            rejected = self.task.script / "rejected" / (name + ".json")
            status = "failed" if error.is_file() or rejected.is_file() else "success" if response.is_file() else "running"
            attempt = int(attempt.removeprefix("attempt"))
            if status == "success" and (attempt > 1 or re.search(r"_v[1-9]\d*$", name)):
                status = "retry"
            stop = error if error.is_file() else response
            duration = max(0, stop.stat().st_mtime - int(stamp) / 1e9) if stop.is_file() else 0
            row = record_base(self.task, node, "ds:" + base, "deepseek_llm", label_for(node), status,
                iso(int(stamp) / 1e9), attempt=attempt, model=state.get("model", ""), elapsedSeconds=round(duration, 2),
                files=[str(request), str(stop)] if stop.exists() else [str(request)])
            self.add(row, ("ds", request, name))
            self.dependencies.setdefault(node, [])

    def _local_artifacts(self):
        task = self.task
        if task.season and "season" not in self.active:
            path = task.package / "season.json"
            if not path.exists() and task.script:
                path = task.script / "season.json"
            self.local("season", [path])
        for ep in task.season.get("episodes", []):
            eid = ep["id"]
            directory = task.package / "episodes" / eid
            draft = directory / "storyboard.json"
            if not draft.exists() and task.script:
                draft = task.script / "drafts" / (eid + ".json")
            scenes = []
            if task.script:
                for part in ("opening", "plan", "review"):
                    node = eid + "_" + part
                    path = script_path(task, node)
                    if path.is_file() and node not in self.active:
                        self.local(node, [path])
                scenes = [p.stem for p in sorted((task.script / "scenes" / eid).glob("*.json"))]
            if not scenes and draft.exists():
                scenes = list(dict.fromkeys(s["scene_id"] for s in manifest(draft).get("shots", []) if s.get("scene_id")))
            for sid in scenes:
                if sid not in self.active:
                    path = script_path(task, sid)
                    self.local(sid, [path if path and path.exists() else draft], scene=sid)
                self.dependencies[sid] = [eid + "_plan"] if eid + "_plan" in self.active else []
            if draft.exists():
                self.local(eid + "_draft", [draft, directory / "script.md", directory / "package.json"], scenes)
            quality = (task.script or task.package) / "quality.json"
            checks = sorted((task.script / "checks").glob(eid + "*.json")) if task.script else []
            if quality.is_file() or checks:
                self.local(eid + "_quality", checks + [quality], [eid + "_draft"] if draft.exists() else [])
            for part, upstream in (("opening", "season"), ("plan", eid + "_opening"), ("review", eid + "_draft")):
                if eid + "_" + part in self.active and upstream in self.active:
                    self.dependencies[eid + "_" + part] = [upstream]

    def local(self, node, paths, deps=(), scene=None):
        paths = [p for p in paths if p and p.is_file()]
        if not paths:
            return
        row = record_base(self.task, node, "file:" + node, "local", label_for(node), "success",
                          iso(paths[0].stat().st_mtime), files=list(map(str, paths)), model="本地产物")
        self.add(row, ("local", paths, scene))
        self.dependencies[node] = list(deps)

    def _image_calls(self, run):
        plan = manifest(run / "tasks.json")
        config = plan["config"]
        codex = config["provider"] == "codex"
        owners = defaultdict(list)
        for file in sorted(run.glob("*worker*/jobs.json"), key=lambda p: p.stat().st_mtime):
            data = manifest(file)
            for asset, owner in data.get("assignments", {}).items():
                owners[asset].append(file.parent / owner)
            if "worker_id" in data:
                for job in data["jobs"]:
                    owners[job["asset_id"]].append(file.parent)
        state = manifest(run / "state.json")
        for item in plan["tasks"]:
            key = item["asset_id"]
            self.plans[key] = item
            self.dependencies[key] = item["reference_ids"]
            slot = self.slots.get(key, {"asset_id": key})
            if slot.get("scene_id") in self.active:
                self.dependencies[key] = [*item["reference_ids"], slot["scene_id"]]
            state_row = state.get("tasks", {}).get(key, {})
            request = run / "requests" / (key + ".json")
            if not owners[key] and not request.is_file() and (state_row.get("reused") or not state_row.get("attempts")):
                continue
            started = state_row.get("submitted_at", state.get("started_at", run.stat().st_mtime))
            status = state_row.get("status")
            status = "success" if status == "completed" else "failed" if status in ("failed", "blocked") else "running"
            base = "img:" + "~".join(run.relative_to(ROOT / "runs/imagepipe").parts) + ":" + key
            workers = owners[key] or [None]
            for i, worker in enumerate(workers, 1):
                older = i < len(workers)
                uid = base + (":" + "~".join(worker.relative_to(run).parts) if older else "")
                model = manifest(worker / "jobs.json").get("model", "Codex CLI") if worker else "Codex CLI" if codex else config["generation"]["model"]
                outcome = status
                if older:
                    jobs = manifest(worker / "worker_status.json").get("jobs", [])
                    accepted = next((j for j in jobs if j.get("asset_id") == key), {})
                    outcome = "success" if accepted.get("status") in ("accepted", "completed") else "failed"
                row = record_base(self.task, key, uid, "codex_cli" if codex else "gpt_image", self.slot_title(slot),
                    outcome, iso(worker.stat().st_mtime if older else started), model=model, episodeId=slot.get("episode_id"),
                    workerId=worker.name if worker else "", attempt=max(i, state_row.get("attempts", 1)),
                    elapsedSeconds=0 if older else state_row.get("job_wall_seconds", 0), error=state_row.get("error"))
                self.add(row, ("image", run, item, state_row, worker, None, older))

    def add_asset_file(self, key, slot):
        target = self.task.package / slot["path"]
        row = record_base(self.task, key, "file:" + key, "local", self.slot_title(slot), "success" if target.exists() else "pending",
                          iso(target.stat().st_mtime if target.exists() else self.task.package.stat().st_mtime),
                          model="素材文件", episodeId=slot.get("episode_id"), files=[str(target)])
        self.add(row, ("asset", target))

    def full(self, key):
        row = dict(self.rows[key])
        node = row["nodeId"]
        source, *args = self.sources[key]
        baseline = self.task.revisions / node / "original" / "record.json"
        frozen = read(baseline)
        if frozen and frozen["id"] == key:
            return frozen
        if source == "revision":
            return full_revision(self, row, args[0])
        if source == "ds":
            return script_record(row, *args, self.task.script)
        if source == "image":
            return image_record(self, row, *args)
        if source == "asset":
            plan = self.plans.get(node, {})
            slot = self.slots[node]
            if not plan:
                config = _load_config(ROOT / "configs/imagepipe_codex.yaml", "codex")
                compiled = compile_plan(self.task.package, config, [slot["episode_id"]] if slot.get("episode_id") else None)
                plan = asdict(next(t for t in compiled.tasks if t.asset_id == node))
            refs = [media(self.task.package / self.slots[k]["path"], self.slot_title(self.slots[k]), [k])
                    for k in plan["reference_ids"]]
            return row | dict(contents={"slot": slot, "task": plan}, upstream=self.dependencies[node], referencedImages=refs,
                              compiledPrompt=plan["prompt"],
                              outputImage=media(args[0], row["label"], [node]))
        paths, scene = args
        contents = {}
        for path in paths:
            value = read(path) if path.suffix == ".json" else text_file(path)
            if scene and "shots" in value:
                value = {**value, "shots": [s for s in value["shots"] if s.get("scene_id", scene) == scene]}
            contents[path.name] = value
        return row | {"contents": contents, "upstream": self.dependencies[node]}


def label_for(node):
    if node == "season":
        return "整季规划"
    ep = episode_of(node)
    part = node[len(ep) + 1:] if ep else node
    return STAGES.get(part, "逐场分镜 · " + part if part.startswith("scene") else node)


def script_record(row, path, name, script):
    request = read(path)
    stem = path.name.removesuffix(".request.json")
    response = read(path.with_name(stem + ".response.json"), {})
    failure = read(path.with_name(stem + ".error.json"), {})
    messages = request["messages"]
    head, sep, tail = messages[0]["content"].partition(SEP)
    content = response.get("content") or failure.get("content") or ""
    try:
        result = parse_json(content)
    except ValueError:
        result = {"content": content}
    try:
        payload = json.loads(messages[1]["content"])
    except (ValueError, IndexError):
        payload = {"content": messages[-1]["content"]}
    checks = read(script / "checks" / (name + ".json"), [])
    return row | dict(systemSkill=head if sep else "", systemTemplate=tail if sep else head, templatePath=name,
        userPayload=payload, responseJson=result, rawRequest=request, rawResponse=response or failure, model=request["model"],
        params={k: request[k] for k in ("max_tokens", "temperature", "reasoning_effort") if k in request},
        checkIssues=checks, usage=response.get("usage") or failure.get("usage") or {},
        error=failure.get("error") or next((c["message"] for c in checks if c.get("severity") == "error"), row.get("error")),
        reasoningChars=response.get("reasoning_characters", 0), elapsedSeconds=response.get("elapsed_seconds", row["elapsedSeconds"]))


def image_record(index, row, run, item, state, worker, refs=None, older=False):
    key = row["nodeId"]
    config = manifest(run / "tasks.json")["config"]
    original = Path(state.get("original") or run / "originals" / (key + ".png"))
    output = media(original, row["label"], [key])
    if refs is None:
        refs = []
        for ref in item["reference_ids"]:
            path = run / "originals" / (ref + ".png")
            if not path.is_file() and ref in index.plans:
                path = Path(index.plans[ref]["target_path"])
            refs.append(media(path, index.slot_title(index.slots.get(ref, {"asset_id": ref})), [ref]))
    if row["kind"] == "gpt_image":
        gen = config["generation"]
        params = dict(quality=gen["quality"], complexity=gen["complexity"], size=f"{gen['native_width']}x{gen['native_height']}")
        sent = read(run / "requests" / (key + ".json"))
        return row | dict(compiledPrompt=item["prompt"], referencedImages=refs, outputImage=output,
            requestId=state.get("request_id", ""), usage=state.get("usage", {}), params=params, rawRequest=sent,
            rawResponse=read(run / "responses" / (key + ".json")), **params)
    req = read(run / "requests" / (key + ".json"), {})
    jobs = manifest(worker / "jobs.json") if worker else {}
    assigned = next((job for job in jobs.get("jobs", []) if job["asset_id"] == key), {})
    args = assigned.get("tool_args") or req.get("tool_args", {"prompt": item["prompt"]})
    paths = args.get("referenced_image_paths", [])
    sheets = []
    if paths and any("reference_sheets" in Path(p).parts for p in paths):
        size, extra = divmod(len(refs), len(paths))
        start = 0
        for i, path in enumerate(paths):
            stop = start + size + (i < extra)
            sheets.append(media(path, f"拼板 {i+1}", [asset for ref in refs[start:stop] for asset in ref["assetIds"]]))
            start = stop
    elif len(paths) == len(refs):
        refs = [media(p, r["label"], r["assetIds"]) for p, r in zip(paths, refs)]
    status = read(worker / "worker_status.json", {}) if worker else {}
    receipt = read(run / "responses" / (key + ".json"), {})
    if older:
        attempt = next((j for j in status.get("jobs", []) if j.get("asset_id") == key), {})
        if not receipt.get("image_path") or receipt["image_path"] != attempt.get("generated_path"):
            output = {"url": "", "path": attempt.get("generated_path", ""), "label": key, "assetIds": [key]}
            receipt = attempt
    return row | dict(toolArgs=args, toolArgsPrompt=args["prompt"], referencedImages=refs, referenceSheets=sheets,
        outputImage=output, workerId=worker.name if worker else "", workerPromptMd=text_file(worker / "prompt.md") if worker else "",
        commandSh=text_file(worker / "command.sh") if worker else "", workerJob=jobs,
        workerStatusJson=status,
        workerResult=text_file(worker / "result.md") if worker else "",
        receipt=receipt, params={"effort": jobs.get("reasoning_effort", "high")},
        files=[str(run / "requests" / (key + ".json")), str(run / "responses" / (key + ".json"))])


def full_revision(index, row, directory):
    result = read(directory / "result.json")
    if result:
        result.update(status=row["status"], version=row["version"], elapsedSeconds=row["elapsedSeconds"])
        if row.get("error"):
            result["error"] = row["error"]
        return result
    edit = read(directory / "edit.json")
    if row["kind"] == "deepseek_llm":
        requests = sorted((directory / "api").glob("*.request.json"))
        if requests:
            return script_record(row, requests[-1], row["nodeId"], directory)
        return row | dict(systemSkill=edit["systemSkill"], systemTemplate=edit["prompt"], templatePath=row["nodeId"],
            userPayload=edit["userPayload"], responseJson={}, checkIssues=read(directory / "checks.json", []), usage={}, reasoningChars=0)
    refs = edit["attachments"]
    out = media(directory / "output.png", row["label"], [row["nodeId"]])
    run = directory / "image"
    plan = manifest(run / "tasks.json")
    if plan:
        node = row["nodeId"]
        state = manifest(run / "state.json").get("tasks", {}).get(node, {})
        owner = manifest(run / "cli_workers/jobs.json").get("assignments", {}).get(node)
        worker = run / "cli_workers" / owner if owner else None
        return image_record(index, row, run, plan["tasks"][-1], state, worker, refs) | {"outputImage": out}
    if row["kind"] == "gpt_image":
        return row | dict(compiledPrompt=edit["prompt"], referencedImages=refs, outputImage=out, requestId="", usage={}, **edit["params"])
    return row | dict(toolArgsPrompt=edit["prompt"], referencedImages=refs, referenceSheets=[], outputImage=out,
                      workerId="", commandSh="", workerPromptMd="", workerJob={}, workerStatusJson={}, receipt={},
                      toolArgs={"prompt": edit["prompt"], "referenced_image_paths": [r["path"] for r in refs]})
