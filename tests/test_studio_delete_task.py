import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from studio.server import catalog, files, jobs


class DeleteTaskTests(unittest.TestCase):
    def test_running_job_removes_work_and_preserves_sources_and_deliveries(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = root / "runs/studio"
            with (patch.multiple(jobs, ROOT=root, STORE=store),
                  patch.object(catalog, "STORE", store), patch.object(files, "ROOT", root)):
                script = root / "runs/scriptpipe/story"
                images = root / "runs/imagepipe/story"
                other_run = root / "runs/imagepipe/alternate/codex"
                project = root / "projects/story"
                keep = [root / "materials/source", root / "deliveries/story", store / "_novels"]
                task = catalog.Task("story", project, script, [images / "gpt", other_run, *keep], [keep[1]])
                for path in [task.store, script, project, *task.images]:
                    path.mkdir(parents=True)
                with subprocess.Popen(["sleep", "10"], start_new_session=True) as process:
                    (task.store / "worker.pid").write_text(str(process.pid))
                    files.write_json(task.store / "job.json", {"status": "running", "segmentStarted": time.time()})
                    result = jobs.delete_task(task)
                    self.assertLess(process.wait(timeout=2), 0)
                removed = [task.store, script, images, other_run, project]
                self.assertEqual(result, {"deleted": "story", "removed": [str(p.relative_to(root)) for p in removed]})
                self.assertTrue(all(not p.exists() for p in removed))
                self.assertTrue(all(p.is_dir() for p in keep))
