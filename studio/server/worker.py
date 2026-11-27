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
    started = time.monotonic()
    batch = mode == "batch"
    directory = task.store if batch else task.revisions / rest[0] / rest[1]
    status_file = directory / ("job.json" if batch else "record.json")
    try:
        if batch:
            run_batch(task)
        else:
            generate(task, directory)
        update = {"status": "complete" if batch else "success"}
    except Exception as exc:
        traceback.print_exc()
        update = {"status": "failed", "error": str(exc)}
        if batch and task.script_state.get("error"):
            update["error"] = task.script_state["error"]
    write_json(status_file, read(status_file) | update | {"elapsedSeconds": round(time.monotonic() - started, 2)})
    (task.store / "updated").touch()


if __name__ == "__main__":
    main()
