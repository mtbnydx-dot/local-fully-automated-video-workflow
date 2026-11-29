"""Find independently started production CLIs by their recorded run or package path."""
import os
import signal
from pathlib import Path
import subprocess

from scriptpipe.batch import format_episode_range
from .catalog import summary
from .files import ROOT, now, read, relative, write_json
from .steps import archived_step
from .records import call_index
from .schema import Batch, settings


def active_runs(tasks):
    paths = {}
    for task in tasks:
        if task.script:
            paths[task.script] = task.id
        for path in [task.package, *task.images]:
            paths[path] = task.id
    result = {}
    lines = subprocess.check_output(["ps", "-u", str(os.getuid()), "-o", "pid=,etimes=,args="], text=True)
    for line in lines.splitlines():
        if " -m scriptpipe " not in line and " -m imagepipe " not in line:
            continue
        pid, elapsed, _ = line.split(None, 2)
        proc = Path("/proc") / pid
        try:
            args = (proc / "cmdline").read_bytes().decode().strip("\0").split("\0")
            cwd = (proc / "cwd").readlink()
        except FileNotFoundError:
            continue
        if "-m" not in args:
            continue
        mod = args.index("-m") + 1
        module = args[mod]
        if module == "scriptpipe" and "--output" in args:
            path = args[args.index("--output") + 1]
        elif module == "imagepipe" and args[mod+1] in ("run", "resume"):
            path = args[args.index("--output") + 1] if "--output" in args else args[mod+2]
        else:
            continue
        key = paths.get((cwd / path).resolve())
        if key:
            result[key] = dict(pid=int(pid), elapsedSeconds=int(elapsed), module=module, args=args[mod+1:], cwd=str(cwd))
    return result


def pause_external(task):
    live = active_runs([task]).get(task.id)
    if not live:
        raise ValueError("该任务当前没有运行中的 CLI")
    take_over(task, live)


def take_over(task, live=None):
    if (task.store / "batch.json").exists():
        raise ValueError("该任务已在控制台中")
    if live is None and active_runs([task]):
        raise ValueError("请先暂停运行中的 CLI")
    info = summary(task, call_index(task), live)
    args = live["args"] if live else []
    cwd = Path(live["cwd"]) if live else ROOT
    run = task.script_state
    reading = run.get("reading", {})
    brief = run.get("brief", {})
    chapters = reading.get("chapters") or [1, 1]
    options = settings()
    options.script.model = run.get("model") or options.script.model
    options.script.reasoning_effort = run.get("planning_effort") or options.script.reasoning_effort
    options.script.max_tokens = reading.get("max_tokens") or options.script.max_tokens
    options.script.long_review = run.get("long_review", "off")
    if "--concurrency" in args:
        options.script.concurrency = int(args[args.index("--concurrency") + 1])
    episodes = ""
    if live and live["module"] == "imagepipe":
        if "--episodes" in args:
            episodes = args[args.index("--episodes") + 1]
        elif args[0] == "resume":
            chosen = read(cwd / args[1] / "batch.json", {}).get("episode_ids", [])
            if chosen:
                episodes = format_episode_range(chosen)
    data = Batch(title=info["title"], sourceFile=info["sourceFile"] or info["relPath"],
                 scope="chapters" if reading.get("chapters") else "book" if reading.get("whole_book_season") else "window",
                 chapterFirst=chapters[0], chapterLast=chapters[1], seasonNumber=reading.get("whole_book_season") or 1,
                 episodeCount=info["episodeCount"] or None, episodeMinutes=(brief.get("target_episode_duration_seconds") or 60)/60,
                 imageProvider="gpt" if info["imageProvider"] == "gpt" else "codex", settings=options,
                 scriptEpisodes=args[args.index("--only-episodes") + 1] if "--only-episodes" in args else "",
                 episodes=episodes, skippedSteps=[6] if options.script.long_review == "off" else [])
    task.store.mkdir(parents=True, exist_ok=True)
    write_json(task.store / "batch.json", data.model_dump(exclude={"notes", "prompts", "sourceText"}, exclude_none=True) |
               {"deliveryDir": str(task.package), "scriptRunDir": str(task.work),
                "notesPath": relative(task.store / "notes.md"),
                "archivedBrief": brief, **({"scriptArgs": args, "scriptCwd": str(cwd)} if live and live["module"] == "scriptpipe" else {})})
    notes = (cwd / args[args.index("--notes")+1]).read_text() if "--notes" in args else ""
    (task.store / "notes.md").write_text(notes, encoding="utf-8")
    prompts = read(cwd / args[args.index("--prompt-overrides")+1]) if "--prompt-overrides" in args else {}
    write_json(task.store / "prompts.json", prompts)
    if live:
        os.kill(live["pid"], signal.SIGTERM)
        current = info["external"]["step"]
        finished = set(range(1, current))
    else:
        last = archived_step(task)
        finished = set(range(1, last + 1))
        finished.update(s["number"] for s in info["steps"] if s["number"] >= 8 and s["status"] == "done")
        current = max(finished, default=0)
    finished -= set(data.skippedSteps)
    status = "complete" if len(finished) + len(data.skippedSteps) == 11 else "paused"
    write_json(task.store / "job.json", {"status": status, "interrupted": bool(live), "elapsedSeconds": live["elapsedSeconds"] if live else 0,
               "currentStep": current, "completedStep": max(finished, default=0), "completedSteps": sorted(finished),
               "startedAt": run.get("started_at") or now(), "targetStep": 11})
