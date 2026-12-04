import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from PIL import Image

from videopipe.inputs import load_package
from videopipe.media import inspect_video, run_ffmpeg
from videopipe.models import PipelineConfig, SubtitleConfig
from videopipe.pipeline import Production


class FakeComfyHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, value, status=200):
        data = json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        if self.path == "/upload/image":
            self.reply({"name": "uploaded.bin", "subfolder": "", "type": "input"})
        elif self.path == "/prompt":
            graph = json.loads(body)["prompt"]
            stage = "upscale" if any(node["class_type"] == "UpscaleModelLoader" for node in graph.values()) else "generate"
            with self.server.lock:
                self.server.counter += 1
                self.server.in_flight += 1
                self.server.max_concurrent = max(self.server.max_concurrent, self.server.in_flight)
                prompt_id = f"job-{self.server.counter}"
                self.server.stages.append(stage)
                gate = self.server.generate_gate if stage == "generate" and self.server.counter == 2 else None
            if gate is not None:
                gate.wait(timeout=5)
            self.reply({"prompt_id": prompt_id, "node_errors": {}})
        else:
            self.reply({}, 404)

    def do_GET(self):
        route = urlsplit(self.path)
        if route.path.startswith("/history/"):
            prompt_id = route.path.rsplit("/", 1)[-1]
            gate = self.server.history_gate
            if gate is not None:
                gate.wait(timeout=5)
            with self.server.lock:
                if prompt_id not in self.server.completed_ids:
                    self.server.completed_ids.add(prompt_id)
                    self.server.in_flight = max(0, self.server.in_flight - 1)
            self.reply({prompt_id: {
                "status": {"status_str": "success", "completed": True},
                "outputs": {"save": {"images": [{"filename": f"{prompt_id}.mp4", "subfolder": "", "type": "output"}]}},
            }})
        elif route.path == "/view":
            data = self.server.video
            self.send_response(200)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        else:
            self.reply({}, 404)


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "script.md").write_text("# Two shots of a blue cup\nWide shot, then close-up.")
        Image.new("RGB", (160, 96), "teal").save(self.root / "reference.png")
        self.manifest = self.root / "package.json"
        self.data = {"title": "Test film", "script": "script.md", "shots": [
            {"id": name, "prompt": f"A blue cup, {name}", "reference_images": ["reference.png"],
             "width": 160, "height": 96, "duration": 0.25, "fps": 24}
            for name in ("wide", "close")
        ]}
        self.manifest.write_text(json.dumps(self.data))
        self.package = load_package(self.manifest)
        self.config = PipelineConfig.model_validate({
            "generator": "cpu", "workers": 2, "human_approval": False, "review": {"sample_frames": 2},
            "media": {"width": 160, "height": 96, "upscale": "lanczos", "upscale_factor": 2},
        })
        self.run_dir = self.root / "run"

    def test_full_run_repairs_only_rejected_shots_then_upscales_before_assembly(self):
        self.config.review.reject_once = ["wide"]
        state = Production.create(self.package, self.config, self.run_dir).run()
        self.assertEqual(state["status"], "complete")
        self.assertEqual([state["shots"][key]["attempts"] for key in ("wide", "close")], [2, 1])
        self.assertEqual(state["assembly_version"], 1)
        info = inspect_video(self.run_dir / state["final"])
        self.assertEqual((info.width, info.height), (320, 192))
        self.assertAlmostEqual(info.duration, 0.5, delta=0.1)
        run_ffmpeg(["-v", "error", "-i", str(self.run_dir / state["final"]), "-f", "null", "-"])
        self.assertEqual(Production(self.run_dir).run()["shots"], state["shots"])

    def test_approval_and_targeted_retry_preserve_previous_delivery(self):
        self.config.human_approval = True
        state = Production.create(self.package, self.config, self.run_dir).run()
        self.assertEqual(state["status"], "awaiting_approval")
        self.assertNotIn("final", state)
        state = Production(self.run_dir).approve()
        old_final = self.run_dir / state["final"]
        old_bytes = old_final.read_bytes()
        production = Production(self.run_dir)
        production.retry(["close"], feedback="Please make another take")
        state = production.run(auto_approve=True)
        self.assertEqual(state["shots"]["wide"]["attempts"], 1)
        self.assertEqual(state["shots"]["close"]["attempts"], 2)
        self.assertNotEqual(old_final, self.run_dir / state["final"])
        self.assertEqual(old_bytes, old_final.read_bytes())
        params = json.loads((self.run_dir / "shots/close/attempt-002/shot.json").read_text())
        self.assertEqual(params["prompt"], "A blue cup, close")
        self.assertEqual(state["shots"]["close"]["budget_used"], 2)

    def test_burned_subtitles_stay_within_three_lines_inside_the_lower_third(self):
        for shot in self.package.shots:
            shot.width, shot.height, shot.duration = 144, 256, 1
        self.package.shots[0].prompt += (" <d>[Chinese] 我告诉你，这份合同上的每一个字都是我亲手写的，"
                                         "你以为改掉一个数字就没人发现吗？董事会明天上午九点开会，你最好想清楚该怎么解释。</d>")
        self.config.media.width, self.config.media.height = 144, 256
        self.config.subtitles = SubtitleConfig(burn=True)
        state = Production.create(self.package, self.config, self.run_dir).run()
        final = self.run_dir / state["final"]
        self.assertTrue(state["delivery"]["burned_subtitles"])
        cues = [line.split(",", 9)[9] for line in final.with_name("episode.ass").read_text(encoding="utf-8").splitlines()
                if line.startswith("Dialogue:")]
        self.assertGreater(len(cues), 1)
        self.assertTrue(all(len(cue.split(r"\N")) <= 3 and cue.endswith(("，", "？", "。")) for cue in cues))

    def _start_fake_comfy(self, video_bytes: bytes, *, generate_gate: threading.Event | None = None,
                          history_gate: threading.Event | None = None):
        server = ThreadingHTTPServer(("127.0.0.1", 0), FakeComfyHandler)
        server.lock = threading.Lock()
        server.counter = 0
        server.in_flight = 0
        server.max_concurrent = 0
        server.completed_ids = set()
        server.stages = []
        server.video = video_bytes
        server.generate_gate = generate_gate
        server.history_gate = history_gate
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        return server, f"http://127.0.0.1:{server.server_port}"

    def test_generate_and_retries_run_before_upscales_without_switching_back(self):
        sample = self.root / "sample.mp4"
        run_ffmpeg([
            "-loglevel", "error", "-f", "lavfi", "-i", "color=c=teal:s=96x64:r=24",
            "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", "0.25",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(sample),
        ])
        video_bytes = sample.read_bytes()
        first_reviews_done = threading.Event()
        servers, urls = zip(*(self._start_fake_comfy(video_bytes, generate_gate=first_reviews_done) for _ in range(2)))
        manifest = self.root / "four-shots.json"
        manifest.write_text(json.dumps({"title": "Batch order", "script": "script.md", "shots": [
            {"id": f"s{i}", "prompt": f"A blue cup, shot {i}", "reference_images": ["reference.png"],
             "width": 96, "height": 64, "duration": 0.25, "fps": 24}
            for i in range(1, 5)
        ]}))
        config = PipelineConfig.model_validate({
            "generator": "comfyui", "workers": 2, "human_approval": False,
            "comfyui": {"urls": list(urls), "poll_interval": 0.01, "timeout": 10},
            "review": {"backend": "cpu", "sample_frames": 2, "reject_once": ["s1"]},
            "asr": {"enabled": False},
            "media": {"width": 96, "height": 64, "upscale": "comfyui", "upscale_factor": 2},
        })
        production = Production.create(load_package(manifest), config, self.root / "comfy-run")
        save = production._save

        def release_after_first_reviews():
            save()
            shots = production.state["shots"]
            if (shots["s1"]["takes"] and shots["s1"]["takes"][0]["status"] == "reviewed"
                    and shots["s2"].get("selection")):
                first_reviews_done.set()

        production._save = release_after_first_reviews
        state = production.run()
        self.assertTrue(first_reviews_done.is_set())
        self.assertEqual(state["status"], "complete")
        self.assertEqual(state["shots"]["s1"]["attempts"], 2)
        events = [json.loads(line) for line in (self.root / "comfy-run/events.jsonl").read_text().splitlines()]
        started = [(e["stage"], e["shot"], e["take"]) for e in events
                   if e["event"] == "stage_started" and e["stage"] in {"generate", "upscale"}]
        first_upscale = next(i for i, (stage, _, _) in enumerate(started) if stage == "upscale")
        expected_generates = {("generate", f"s{i}", 1) for i in range(1, 5)} | {("generate", "s1", 2)}
        self.assertEqual(set(started[:first_upscale]), expected_generates)
        for server in servers:
            # Each GPU transitions from generate to upscale at most once, never flipping back to generate.
            switches_back = sum(1 for a, b in zip(server.stages, server.stages[1:])
                                if a == "upscale" and b == "generate")
            self.assertEqual(switches_back, 0, server.stages)

    def test_generator_affinity_prefers_warm_same_stage_then_unused_then_switch(self):
        config = PipelineConfig.model_validate({
            "generator": "comfyui", "workers": 3, "human_approval": False,
            "comfyui": {"urls": ["http://127.0.0.1:8188", "http://127.0.0.1:8189", "http://127.0.0.1:8190"]},
            "review": {"backend": "cpu", "sample_frames": 2},
            "asr": {"enabled": False},
            "media": {"width": 96, "height": 64, "upscale": "comfyui", "upscale_factor": 2},
        })
        for shot in self.package.shots:
            shot.width, shot.height = 96, 64
        production = Production.create(self.package, config, self.root / "affinity-run")
        self.addCleanup(production.events.close)
        production._generator_stages = ["upscale", "generate", None]
        busy: set[int] = set()
        # Warm matching GPU (slot 1) is selected before unused GPU (slot 2) or opposite-stage GPU (slot 0).
        self.assertEqual(production._acquire_generator(busy, "generate"), 1)
        self.assertEqual(production._acquire_generator(busy, "generate"), 2)
        self.assertEqual(production._acquire_generator(busy, "upscale"), 0)
        busy.clear()
        self.assertEqual(production._acquire_generator(busy, "upscale"), 0)
        self.assertEqual(production._acquire_generator(busy, "generate"), 1)

    def test_tail_review_rejection_does_not_evict_warm_generate_gpu(self):
        sample = self.root / "tail-sample.mp4"
        run_ffmpeg([
            "-loglevel", "error", "-f", "lavfi", "-i", "color=c=teal:s=96x64:r=24",
            "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", "0.25",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(sample),
        ])
        servers, urls = zip(*(self._start_fake_comfy(sample.read_bytes()) for _ in range(2)))
        manifest = self.root / "tail-shots.json"
        manifest.write_text(json.dumps({"title": "Tail review", "script": "script.md", "shots": [
            {"id": f"s{i}", "prompt": f"A blue cup, shot {i}", "reference_images": ["reference.png"],
             "width": 96, "height": 64, "duration": 0.25, "fps": 24}
            for i in range(1, 5)
        ]}))
        config = PipelineConfig.model_validate({
            "generator": "comfyui", "workers": 2, "human_approval": False,
            "comfyui": {"urls": list(urls), "poll_interval": 0.01, "timeout": 10},
            "review": {"backend": "cpu", "sample_frames": 2, "reject_once": ["s3", "s4"]},
            "asr": {"enabled": False},
            "media": {"width": 96, "height": 64, "upscale": "comfyui", "upscale_factor": 2},
        })
        production = Production.create(load_package(manifest), config, self.root / "tail-run")
        state = production.run()
        self.assertEqual(state["status"], "complete")
        for server in servers:
            switches_back = sum(1 for a, b in zip(server.stages, server.stages[1:])
                                if a == "upscale" and b == "generate")
            self.assertEqual(switches_back, 0, server.stages)

    def test_resumed_comfy_job_pins_its_recorded_gpu_slot(self):
        sample = self.root / "resume-sample.mp4"
        run_ffmpeg([
            "-loglevel", "error", "-f", "lavfi", "-i", "color=c=teal:s=96x64:r=24",
            "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", "0.25",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(sample),
        ])
        resume_gate = threading.Event()
        server0, url0 = self._start_fake_comfy(sample.read_bytes())
        server1, url1 = self._start_fake_comfy(sample.read_bytes(), history_gate=resume_gate)
        config = PipelineConfig.model_validate({
            "generator": "comfyui", "workers": 2, "human_approval": False,
            "comfyui": {"urls": [url0, url1], "poll_interval": 0.01, "timeout": 10},
            "review": {"backend": "cpu", "sample_frames": 2},
            "asr": {"enabled": False},
            "media": {"width": 96, "height": 64, "upscale": "comfyui", "upscale_factor": 2},
        })
        for shot in self.package.shots:
            shot.width, shot.height = 96, 64
        run_dir = self.root / "resume-pin-run"
        production = Production.create(self.package, config, run_dir)
        # Simulate shot "wide" mid-generation on slot 1 (url1) before process restart.
        take = production._new_take(self.package.shots[0])
        prompt_dir = production._take_folder(self.package.shots[0], take)
        prompt_dir.mkdir(parents=True, exist_ok=True)
        (prompt_dir / "prompt.json").write_text(json.dumps({"prompt_id": "resumed-1", "url": url1}), encoding="utf-8")
        server1.in_flight = 1
        production.events.close()

        resumed = Production(run_dir)
        # Release server1 only after slot 0 has already received "close" (proving server1 wasn't double-booked).
        orig_save = resumed._save

        def check_and_release():
            orig_save()
            if server0.counter >= 1:
                resume_gate.set()

        resumed._save = check_and_release
        state = resumed.run()
        self.assertEqual(state["status"], "complete")
        self.assertEqual(server1.max_concurrent, 1)
        self.assertGreaterEqual(server0.counter, 1)


if __name__ == "__main__":
    unittest.main()
