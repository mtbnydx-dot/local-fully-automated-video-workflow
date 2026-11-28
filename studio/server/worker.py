import sys
import time
import traceback

from .catalog import discover
from .files import read, write_json
from .jobs import run_batch
from .versions import generate


def main():
    mode, key, *rest = sys.argv[1:]
    task = discover()[key]
    if mode == "downstream":
        import subprocess
        for node, record in read(task.store / "downstream" / rest[0] / "nodes.json"):
            folder = task.revisions / node / record.removeprefix("rev:")
            with (folder / "worker.log").open("a") as log:
                subprocess.run([sys.executable, "-m", "studio.server.worker", "revision", key, node, folder.name],
                               stdout=log, stderr=subprocess.STDOUT)
        return
    started = time.monotonic()
    batch = mode == "batch"
    directory = task.store if batch else task.revisions / rest[0] / rest[1]
    status_file = directory / ("job.json" if batch else "record.json")
    try:
        if batch:
            run_batch(task)
        else:
            record = read(status_file)
            if record["status"] == "pending":
                write_json(status_file, record | {"status": "running"})
                (task.store / "updated").touch()
            generate(task, directory)
        update = {"status": ("complete" if read(status_file)["completedStep"] == 11 else "paused") if batch else "success"}
    except Exception as exc:
        traceback.print_exc()
        update = {"status": "failed", "error": str(exc)}
        if batch and task.script_state.get("error"):
            update["error"] = task.script_state["error"]
    saved = read(status_file)
    elapsed = (saved.get("elapsedSeconds", 0) if batch else 0) + time.monotonic() - started
    write_json(status_file, saved | update | {"elapsedSeconds": round(elapsed, 2)})
    (task.store / "updated").touch()


if __name__ == "__main__":
    main()
