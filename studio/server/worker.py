import sys
import time
import traceback

from .catalog import discover
from .files import read, write_json
from .jobs import run_batch
from .versions import generate


def main():
    mode, key, *rest = sys.argv[1:]
    if mode == "novel":
        import asyncio
        from .files import ROOT
        from .novels import analyze
        asyncio.run(analyze(ROOT / key))
        return
    task = discover()[key]
    if mode in ("hf-upload", "hf-rewrite"):
        from .hf import run_upload
        run_upload(task, mode, *rest)
        return
    if mode == "rewrite":
        from .rewrites import run_rewrite
        run_rewrite(task, *rest)
        return
    if mode == "downstream":
        import subprocess
        for node, record in read(task.store / "downstream" / rest[0] / "nodes.json"):
            folder = task.revisions / node / record.removeprefix("rev:")
            with (folder / "worker.log").open("a") as log:
                subprocess.run([sys.executable, "-m", "studio.server.worker", "revision", key, node, folder.name],
                               stdout=log, stderr=subprocess.STDOUT)
        return
    started = time.monotonic()
    batch = mode in ("batch", "steps")
    directory = task.store if batch else task.revisions / rest[0] / rest[1]
    status_file = directory / ("job.json" if batch else "record.json")
    try:
        if batch:
            status = run_batch(task, custom=mode == "steps")
        else:
            record = read(status_file)
            if record["status"] == "pending":
                write_json(status_file, record | {"status": "running"})
                (task.store / "updated").touch()
            generate(task, directory)
        update = {"status": status if batch else "success"}
    except Exception as exc:
        traceback.print_exc()
        update = {"status": "failed", "error": str(exc)}
        if batch and read(status_file).get("phase") == "scriptpipe" and task.script_state.get("error"):
            update["error"] = task.script_state["error"]
    saved = read(status_file)
    if batch and saved.get("stepStarted"):
        key = str(saved["currentStep"])
        times = saved.setdefault("stepSeconds", {})
        times[key] = round(times.get(key, 0) + time.time() - saved["stepStarted"], 2)
        saved["stepStarted"] = None
    elapsed = (saved.get("elapsedSeconds", 0) if batch else 0) + time.monotonic() - started
    write_json(status_file, saved | update | {"elapsedSeconds": round(elapsed, 2)})
    (task.store / "updated").touch()


if __name__ == "__main__":
    main()
