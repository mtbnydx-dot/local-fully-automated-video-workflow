import re

SCRIPT_STEPS = ("reading", "season", "openings", "plans", "drafts", "review", "exported")


def image_step(slot, refs, slots):
    if slot.get("purpose") == "first_frame":
        return 11 if any(slots.get(r, {}).get("purpose") == "first_frame" for r in refs) else 10
    return 9 if any(r in slots for r in refs) else 8


def script_step(node):
    if node == "seasons" or node in ("scope", "paragraphs") or node.startswith(("source_maps_", "source_paragraphs_")):
        return 1
    if node == "season":
        return 2
    if node.endswith("_opening"):
        return 3
    if node.endswith("_plan"):
        return 4
    if node.endswith("_export") or node == "export":
        return 7
    if "review" in node or "quality" in node or node == "checks" or node.startswith("editorial_") or re.fullmatch(r"ep\d+_(local|global)_\d+", node):
        return 6
    return 5 if episode_of(node) else 0


def script_template(node):
    names = {1: "reader", 2: "season_plan", 3: "episode_opening", 4: "episode_plan", 6: "episode_review"}
    if node in ("scope", "paragraphs", "checks") or node.endswith("_quality"):
        return None
    name = ("season_review" if node == "season_review" else "season_map" if node == "seasons"
            else "scene_write" if "_scene" in node else names.get(script_step(node)))
    return f"prompt/script/scriptpipe_long_{name}_zh.txt" if name else None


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
    ep = episode_of(node)
    if node in ("season", "long_season"):
        return task.work / "season.json"
    if node == "season_review":
        return task.work / "reviews/season_0.json"
    if ep:
        if node == ep:
            return task.work / "drafts" / (ep + ".json")
        part = node[len(ep) + 1:]
        if part.startswith("scene"):
            return task.work / "scenes" / ep / (node + ".json")
        if part in ("opening", "plan", "draft"):
            return task.work / (part + "s") / (ep + ".json")
        if part == "review":
            return task.work / "reviews" / (ep + "_0.json")
    candidate = task.work / "reading" / (node + ".json")
    if node == "seasons" or re.fullmatch(r"(source_paragraphs|source_maps)_\d+_\d+", node) or candidate.is_file():
        return candidate
    return None


def progress(task, index, ready, job):
    totals = [0] * 12
    done = [0] * 12
    count = len(task.season.get("episodes", []))
    for node, key in index.active.items():
        row = index.rows[key]
        step = index.image_steps.get(node, row["step"])
        if node in index.slots:
            totals[step] += 1
            done[step] += node in ready
        elif row["origin"] != "reconstructed" or row["status"] != "pending":
            totals[step] += 1
            done[step] += row["status"] in ("retry", "success")
    for step in (3, 4):
        totals[step] = max(count, totals[step])
    totals[5] = max(totals[5], index.expected_scenes + count)
    completed = job.get("completedStep", 0)
    current = job.get("currentStep", 0)
    if job.get("phase") == "scriptpipe" and job["status"] == "running":
        current = next((i for i in range(completed + 1, min(7, job["targetStep"]) + 1)
                        if not done[i] or done[i] < totals[i]), min(job["targetStep"], 7))
    paused = current if job.get("interrupted") else completed
    result = []
    for i in range(1, 12):
        if job.get("status") == "paused" and i == paused:
            status = "paused"
        elif job.get("status") == "running" and i == current:
            status = "running"
        elif i <= completed or (done[i] and done[i] == totals[i]):
            status = "done"
        else:
            status = "partial" if done[i] else "pending"
        result.append({"number": i, "done": done[i], "total": totals[i], "status": status})
    return result
