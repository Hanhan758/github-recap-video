"""不联网。覆盖统计边界、隐私、字形和跨镜头的绝对时间基准。"""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1] / "skills/github-recap-video"
sys.path.insert(0, str(ROOT / "scripts"))
import itertools

import drawing
import frames
import render
from story import frame_at, prepare, read_json, short_plan, streak


class StoryTests(unittest.TestCase):
    def setUp(self):
        self.data = read_json(ROOT / "assets/demo.json")
        self.entry = {
            "name": "本地清单",
            "summary": "本地归档",
            "scene": "graph",
            "visibility": "private",
        }

    def test_40_shots_absolute_grid(self):
        starts = [frame_at(i, 128) for i in range(41)]
        self.assertEqual(starts[-1], 4500)
        self.assertEqual({b - a for a, b in itertools.pairwise(starts)}, {112, 113})
        self.assertLessEqual(
            max(abs(frame_at(i, 113.7) - i * 14400 / 113.7) for i in range(90)), 0.5
        )

    def test_private_requires_its_own_input(self):
        public = prepare(self.data)
        mixed = prepare(self.data, {"projects": [self.entry]})
        self.assertFalse(public["private"])
        self.assertTrue(mixed["private"])
        self.assertEqual(len(mixed["shots"]), len(public["shots"]) + 2)
        self.assertEqual(mixed["daily"], public["daily"])
        self.assertEqual(mixed["shots"][-1], public["shots"][-1])
        self.assertNotIn("本地清单", str(short_plan(public)))
        self.data["projects"].append(self.entry)
        with self.assertRaises(ValueError):
            prepare(self.data)

    def test_unlabelled_repositories_are_refused(self):
        for value in ("private", "unknown", None):
            self.data["repositories"][0]["visibility"] = value
            with self.assertRaises(ValueError):
                prepare(self.data)

    def test_sensitive_summary_is_not_logged(self):
        self.entry["summary"] = "contact me at example@example.invalid"
        with self.assertRaises(ValueError) as failure:
            prepare(self.data, {"projects": [self.entry]})
        self.assertNotIn("@", str(failure.exception))

    def test_limit_does_not_change_denominator(self):
        plan = prepare(self.data, limit=1)
        self.assertEqual(sum(s[0] == "project" for s in plan["shots"]), 1)
        self.assertEqual(plan["shots"][-1][2], 6)
        self.assertEqual(len(plan["daily"]), 365)

    def test_case_insensitive_repo_aliases(self):
        self.data["projects"].append(dict(self.data["projects"][0], repo="DEMO-LAB/POCKET"))
        with self.assertRaises(ValueError):
            prepare(self.data)

    def test_reject_inconsistent_events(self):
        self.data["metrics"]["commits"] += 1
        with self.assertRaises(ValueError):
            prepare(self.data)

    def test_out_of_period(self):
        self.data["daily"]["2026-01-01"] = 3
        with self.assertRaises(ValueError):
            prepare(self.data)

    def test_leap_day_and_streak(self):
        item = {
            "account": "demo",
            "year": 2024,
            "as_of": "2024-03-03",
            "daily": {"2024-02-28": 2, "2024-02-29": 5, "2024-03-01": 1, "2024-03-03": 7},
        }
        d = prepare(item)
        self.assertEqual(streak(d["daily"]), (3, "2024-02-28", "2024-03-01"))
        self.assertEqual(d["daily"]["2024-03-02"], 0)

    def test_existing_output(self):
        with patch.object(Path, "exists", return_value=True), self.assertRaises(FileExistsError):
            render.check_output(Path("demo.mp4"), ".mp4")

    def test_preview_all_shots(self):
        try:
            face = drawing.fonts()
        except ValueError as e:
            self.skipTest(str(e))
        config = prepare(self.data, {"projects": [self.entry]})
        render.preview(config, face)
        index = next(i for i, row in enumerate(config["shots"]) if row[0] == "project")
        boxes = []
        for offset in [10, 85]:
            _, labels = frames.frame(config, face, config["starts"][index] + offset)
            boxes.append([box for box, title in labels if title])
        self.assertEqual(boxes[0], boxes[1])
        self.assertEqual(len(boxes[0]), 1)
