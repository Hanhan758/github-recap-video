"""用合成帧差与 RMS 序列检验单次错峰、复核提示及防覆盖。"""

import io
import json
import sys
import unittest
from contextlib import redirect_stdout
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/github-recap-video/scripts"))
import verify


class VerifyTests(unittest.TestCase):
    def setUp(self):
        self.report = {"errors": [], "review": [], "cuts": [], "downbeats": [], "video": {}}

    def test_half_up_from_absolute_time(self):
        self.assertEqual([verify.frame_at(i, 128) for i in range(5)], [0, 113, 225, 338, 450])
        self.assertEqual(verify.frame_at(7, Fraction("113.7")), 887)

    def test_single_late_cut(self):
        changes = np.ones(450)
        changes[[113, 228, 338]] = 45
        verify.measure_cuts(changes, 4, 128, self.report)
        self.assertEqual([c["offset_frames"] for c in self.report["cuts"]], [0, 3, 0])
        self.assertEqual(len(self.report["errors"]), 1)

    def test_single_early_downbeat(self):
        levels = np.zeros(3000)
        for i in [0, 750, 1480, 2250]:
            levels[i : i + 10] = 0.3
        verify.measure_downbeats(levels, 4, 128, self.report)
        self.assertEqual([d["offset_ms"] for d in self.report["downbeats"]], [0, 0, -100, 0])
        self.assertIsNone(self.report["downbeats"][0]["gain_db"])
        self.assertEqual(len(self.report["errors"]), 1)

    def test_ambiguous_signals_need_review(self):
        verify.measure_cuts(np.zeros(225), 2, 128, self.report)
        verify.measure_downbeats(np.full(1500, 0.2), 2, 128, self.report)
        self.assertEqual(self.report["video"]["still_frame_ranges"], [[0, 224]])
        self.assertFalse(self.report["cuts"][0]["clear"])
        self.assertFalse(self.report["downbeats"][1]["clear"])
        self.assertTrue(self.report["review"])
        self.assertFalse(self.report["errors"])

    def test_packet_gap_despite_correct_average_fps(self):
        video = {
            "index": 0,
            "codec_type": "video",
            "codec_name": "h264",
            "width": 160,
            "height": 90,
            "pix_fmt": "yuv420p",
            "color_range": "tv",
            "color_space": "bt709",
            "start_time": 0,
            "duration": 0.1,
            "avg_frame_rate": "30/1",
        }
        audio = {
            "index": 1,
            "codec_type": "audio",
            "codec_name": "aac",
            "channels": 2,
            "sample_rate": "48000",
            "start_time": 0,
            "duration": 0.1,
        }
        packets = [{"stream_index": 0, "pts_time": t} for t in (0, 2 / 30, 1 / 30)]
        packets += [{"stream_index": 1, "pts_time": i * 1024 / 48000} for i in range(-1, 5)]
        self.report.update(expected_frames=3, expected_samples=4800)
        args = SimpleNamespace(width=160, height=90)
        with patch.object(verify.subprocess, "check_output") as probe:
            probe.side_effect = lambda _: json.dumps(
                {"streams": [video, audio], "packets": packets}
            )
            verify.probe("test.mp4", args, self.report)
            self.assertFalse(self.report["errors"])
            packets[2]["pts_time"] += 0.01
            verify.probe("test.mp4", args, self.report)
        self.assertEqual(len(self.report["errors"]), 1)

    def test_sheet_samples_first_and_last_frames(self):
        frames = [bytes([i]) * (verify.W * verify.H * 3) for i in range(31)]
        with patch.object(verify, "decode", return_value=frames):
            _, sheet = verify.video_frames(None, len(frames), True)
        self.assertEqual(sheet.getpixel((0, 0)), (0, 0, 0))
        self.assertEqual(sheet.getpixel((sheet.width - 1, sheet.height - 19)), (30, 30, 30))

    def test_reject_existing_sheet_before_probing(self):
        stdout = io.StringIO()
        with (
            patch.object(sys, "argv", ["verify.py", __file__, "--shots", "2", "--sheet", __file__]),
            patch.object(verify, "probe") as probe,
            redirect_stdout(stdout),
        ):
            self.assertNotEqual(verify.main(), 0)
        probe.assert_not_called()
        self.assertFalse(json.loads(stdout.getvalue())["ok"])


if __name__ == "__main__":
    unittest.main()
