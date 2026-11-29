import tempfile
import unittest
from pathlib import Path

from studio.server.jobs import clear_script_outputs


class StudioOverwriteTests(unittest.TestCase):
    def test_clear_only_selected_steps_and_episodes(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            removed = ["reading/seasons.json", "reading/scope.json", "reading/season_input.json",
                       "drafts/ep02.json", "scenes/ep02/scene.json", "assembled_plans/ep02.json",
                       "reviews/ep02_0.json", "review_inputs/ep02_0.json"]
            kept = ["reading/source_paragraphs_1_20.json", "source.paragraphs.json", "plans/ep02.json",
                    "drafts/ep01.json", "scenes/ep01/scene.json", "reviews/ep01_0.json",
                    "reviews/season_0.json", "review_inputs/season_0.json", "quality.json", "season.json"]
            for name in removed + kept:
                path = work / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("{}")
            clear_script_outputs(work, [1, 5, 6], ["ep02"])
            self.assertFalse((work / "scenes/ep02").exists())
            self.assertEqual([p for p in removed + kept if (work / p).exists()], kept)
