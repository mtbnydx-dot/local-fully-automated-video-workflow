from pathlib import Path
import shutil
import tempfile
import unittest

from PIL import Image

from videopipe.inputs import load_package
from videopipe.media import finalize, run_ffmpeg
from videopipe.models import MediaConfig, PipelineConfig, Shot, SubtitleConfig
from videopipe.pipeline import Production
from videopipe.subtitles import create_subtitles, write_ass


class SubtitleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_original_chinese_and_punctuation_are_kept_with_observed_word_times(self):
        shot = Shot(id="s1", duration=4, prompt="She says <d>[Chinese] 等等，我来了！</d>")
        transcript = {"status": "complete", "segments": [{
            "start": 0.5, "end": 2, "text": "等等我来了", "words": [
                {"start": 0.6, "end": 0.9, "word": "等等", "probability": 0.9},
                {"start": 1.1, "end": 1.8, "word": "我来了", "probability": 0.95},
            ],
        }]}
        result = create_subtitles([shot], transcript, self.root)
        self.assertEqual(result["status"], "complete")
        data = Path(result["path"]).read_text(encoding="utf-8-sig")
        self.assertIn("00:00:00,600 --> 00:00:01,800", data)
        self.assertIn("等等，我来了！", data)
        self.assertNotIn("[Chinese]", data)
        self.assertEqual(shot.prompt, "She says <d>[Chinese] 等等，我来了！</d>")

    def test_missing_dialogue_keeps_script_text_with_explicit_fallback_timing(self):
        shot = Shot(id="s1", duration=4, prompt="<d>[English] Wait.</d> <d>[English] Come back.</d>")
        result = create_subtitles([shot], {"status": "complete", "segments": [
            {"start": 0.5, "end": 1.0, "text": "Wait"},
        ]}, self.root)
        self.assertEqual(result["status"], "complete")
        self.assertEqual(result["timing"], "mixed")
        self.assertEqual(len(result["fallback"]), 1)
        self.assertIn("Come back", Path(result["path"]).read_text(encoding="utf-8-sig"))
        self.assertEqual(result["fallback"][0]["start"], 1.0)
        self.assertEqual(result["fallback"][0]["end"], 4.0)

    def test_fuzzy_alignment_handles_chinese_homophones_digits_and_overlapping_words(self):
        shot = Shot(id="s1", duration=5,
                    prompt="<d>[Chinese] 我告诉你，他九点会来的吗？</d> <d>[Chinese] 快点走！</d>")
        transcript = {"status": "complete", "segments": [{
            "start": 0.4, "end": 4.2, "text": "我告诉你她9点会来的嘛快点走", "words": [
                {"start": 0.4, "end": 0.9, "word": "我告诉", "probability": 0.9},
                # Slight Whisper timestamp overlap (0.88 < 0.9) and homophone/digit substitutions.
                {"start": 0.88, "end": 1.4, "word": "你她", "probability": 0.9},
                {"start": 1.4, "end": 2.0, "word": "9点会", "probability": 0.9},
                {"start": 2.0, "end": 2.7, "word": "来的嘛", "probability": 0.9},
                {"start": 3.1, "end": 3.9, "word": "快点走", "probability": 0.9},
            ],
        }]}
        result = create_subtitles([shot], transcript, self.root)
        self.assertEqual(result["timing"], "asr")
        self.assertEqual(len(result["matched"]), 2)
        self.assertAlmostEqual(result["matched"][0]["start"], 0.4, places=2)
        self.assertAlmostEqual(result["matched"][0]["end"], 2.7, places=2)
        self.assertAlmostEqual(result["matched"][1]["start"], 3.1, places=2)
        self.assertAlmostEqual(result["matched"][1]["end"], 3.9, places=2)

    def test_fuzzy_alignment_handles_english_contractions_and_prevents_zero_duration_cues(self):
        shot = Shot(id="s1", duration=4,
                    prompt="<d>[English] Don't touch that contract!</d> <d>[English] Leave now.</d>")
        transcript = {"status": "complete", "segments": [{
            "start": 0.5, "end": 4.5, "text": "Do not touch that contract Leave now", "words": [
                {"start": 0.5, "end": 0.7, "word": "Do", "probability": 0.9},
                {"start": 0.7, "end": 0.9, "word": "not", "probability": 0.9},
                {"start": 0.9, "end": 1.2, "word": "touch", "probability": 0.9},
                {"start": 1.2, "end": 1.5, "word": "that", "probability": 0.9},
                {"start": 1.5, "end": 4.0, "word": "contract", "probability": 0.9},
                # Straddles shot_end after cursor already reached 4.0: must not produce a 0s cue.
                {"start": 3.9, "end": 4.3, "word": "Leave", "probability": 0.9},
                {"start": 4.3, "end": 4.5, "word": "now", "probability": 0.9},
            ],
        }]}
        result = create_subtitles([shot], transcript, self.root)
        self.assertEqual(result["status"], "complete")
        lines = result["matched"] + result["fallback"]
        self.assertTrue(all(line["end"] > line["start"] for line in lines))
        self.assertEqual(len(lines), 2)

    def test_blank_lines_and_ass_special_characters_are_preserved_without_truncation(self):
        shot = Shot(id="s1", duration=4,
                    prompt="<d>[English] First {tag} line\n\nSecond \\N line</d>")
        result = create_subtitles([shot], {"status": "disabled", "segments": []}, self.root)
        srt_path = Path(result["path"])
        self.assertNotIn("\n\nSecond", srt_path.read_text(encoding="utf-8"))
        ass_path = write_ass(srt_path, self.root / "episode.ass", SubtitleConfig(burn=True, size=0.12, max_lines=3), 576, 1024)
        ass_text = ass_path.read_text(encoding="utf-8")
        self.assertIn(r"\{tag\}", ass_text)
        self.assertIn("Second", ass_text)
        self.assertIn("\\\u200bN", ass_text)
        # Bottom margin is clamped non-negative even when size * max_lines > height / 3.
        style_line = next(line for line in ass_text.splitlines() if line.startswith("Style:"))
        self.assertGreaterEqual(int(style_line.split(",")[21]), 0)

    def test_english_abbreviations_hyphens_and_clause_breaks_layout_cleanly(self):
        srt = self.root / "english.srt"
        srt.write_text(
            "1\n00:00:00,000 --> 00:00:04,000\n"
            "Mr. Ross, Dr. Chen said the U.S. deal is a twenty-four-hour emergency.\n",
            encoding="utf-8",
        )
        ass_path = write_ass(srt, self.root / "english.ass", SubtitleConfig(burn=True, max_lines=2), 576, 1024)
        cues = [line.split(",", 9)[9] for line in ass_path.read_text(encoding="utf-8").splitlines()
                if line.startswith("Dialogue:")]
        # Must not isolate "Mr.", "Dr.", or "U.S." at the end of a cue, and keeps hyphenated words intact.
        self.assertFalse(any(cue.rstrip().endswith(("Mr.", "Dr.", "U.S.")) for cue in cues), cues)
        lines = [part for cue in cues for part in cue.split(r"\N")]
        self.assertTrue(any("Mr. Ross," in part for part in lines), lines)
        self.assertTrue(any("Dr. Chen" in part for part in lines), lines)
        self.assertTrue(any("twenty-four-hour" in part for part in lines), lines)

        # Punctuation break is preferred over mid-clause word break in English.
        clause_srt = self.root / "clause.srt"
        clause_srt.write_text(
            "1\n00:00:00,000 --> 00:00:03,000\nI told you, this contract is mine.\n",
            encoding="utf-8",
        )
        clause_ass = write_ass(clause_srt, self.root / "clause.ass", SubtitleConfig(burn=True, max_lines=2), 576, 1024)
        clause_cues = [line.split(",", 9)[9] for line in clause_ass.read_text(encoding="utf-8").splitlines()
                       if line.startswith("Dialogue:")]
        self.assertEqual(clause_cues, [r"I told you,\Nthis contract is mine."])

    def test_finalize_burns_subtitles_when_path_contains_apostrophe_and_relocated_run_delivers(self):
        quote_dir = self.root / "King's [ep1]"
        quote_dir.mkdir()
        draft = quote_dir / "draft.mp4"
        run_ffmpeg([
            "-loglevel", "error", "-f", "lavfi", "-i", "color=c=black:s=144x256:r=24",
            "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", "0.5",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(draft),
        ])
        srt = quote_dir / "episode.srt"
        srt.write_text("1\n00:00:00,000 --> 00:00:00,500\nDon't move!\n", encoding="utf-8")
        style = SubtitleConfig(burn=True)
        ass = write_ass(srt, quote_dir / "episode.ass", style, 144, 256)
        final = finalize(draft, quote_dir / "final.mp4", MediaConfig(width=144, height=256, upscale="none"),
                         subtitles=ass, fonts=style.font_path.parent)
        self.assertTrue(final.is_file())

        # Verify Production stores relative subtitle path so delivery still succeeds after moving run_dir.
        pkg_dir = self.root / "pkg"
        pkg_dir.mkdir()
        (pkg_dir / "script.md").write_text("# Test\nHello.", encoding="utf-8")
        Image.new("RGB", (144, 256), "navy").save(pkg_dir / "ref.png")
        manifest = pkg_dir / "package.json"
        manifest.write_text(
            '{"title": "Move test", "script": "script.md", "shots": ['
            '{"id": "s1", "prompt": "Hello <d>[English] Watch out!</d>", '
            '"reference_images": ["ref.png"], "width": 144, "height": 256, "duration": 0.5, "fps": 24}]}',
            encoding="utf-8",
        )
        config = PipelineConfig.model_validate({
            "generator": "cpu", "workers": 1, "human_approval": True,
            "review": {"sample_frames": 2},
            "media": {"width": 144, "height": 256, "upscale": "none"},
            "subtitles": {"burn": True},
        })
        run_a = self.root / "run-a"
        state = Production.create(load_package(manifest), config, run_a).run()
        self.assertEqual(state["status"], "awaiting_approval")
        self.assertFalse(Path(state["audio"]["subtitles"]["path"]).is_absolute())
        run_b = self.root / "run-b"
        shutil.move(str(run_a), str(run_b))
        delivered = Production(run_b).approve()
        self.assertEqual(delivered["status"], "complete")
        self.assertTrue(delivered["delivery"]["burned_subtitles"])


if __name__ == "__main__":
    unittest.main()
