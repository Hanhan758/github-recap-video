"""检查音乐模块的样本数、拍点与文件保护，不在磁盘上留测试音频。"""

import importlib.util
import io
import unittest
import wave
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import patch

import numpy as np

_SOURCE = Path(__file__).resolve().parents[1] / "skills/github-recap-video/scripts/music.py"
_SPEC = importlib.util.spec_from_file_location("recap_music", _SOURCE)
music = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(music)


def _render(shots, bpm=128.0):
    buffer = io.BytesIO()
    with patch.object(Path, "open", return_value=nullcontext(buffer)) as create:
        music.synthesize(Path("music.wav"), shots, bpm)
        create.assert_called_once_with("xb")
    buffer.seek(0)
    with wave.open(buffer, "rb") as wav:
        size = round(48_000 * shots * 8 * 60 / bpm)
        params = (wav.getframerate(), wav.getnchannels(), wav.getsampwidth(), wav.getnframes())
        if params != (48_000, 2, 2, size):
            raise AssertionError(f"WAV 格式或长度异常：{params}")
        return (
            np.frombuffer(wav.readframes(size), dtype="<i2").astype(float).reshape(size, 2) / 32768
        )


class MusicTests(unittest.TestCase):
    def test_fractional_tempo_and_downbeats(self):
        """小数速度不能逐镜累积误差，镜头开端和最后一小节需有重音。"""
        shots, bpm = 7, 113.7
        audio = _render(shots, bpm)
        self.assertLess(np.abs(audio).max(), 10 ** (-1.5 / 20))
        self.assertGreater(np.std(audio[:, 0] - audio[:, 1]), 0.005)
        self.assertGreater(np.mean(audio[:2880] ** 2), 0.01)
        for beat in [*range(8, shots * 8, 8), shots * 8 - 4]:
            cut = round(48_000 * beat * 60 / bpm)
            before = np.mean(audio[cut - 3360 : cut - 480] ** 2)
            after = np.mean(audio[cut + 240 : cut + 3120] ** 2)
            self.assertGreater(after, 3 * before, f"第 {beat} 拍重音过弱")
        self.assertLess(np.max(np.abs(audio[-240:])), 0.001)

    def test_supported_tempos(self):
        for bpm in (90, 128, 160):
            with self.subTest(bpm=bpm):
                self.assertGreater(_render(3, bpm).std(), 0.1)

    def test_reject_invalid_arguments_before_writing(self):
        with patch.object(Path, "open") as create:
            for args in [(2,), (91,), (4.2,), (3, 89), (4, 161), (4, float("nan")), (3, 128, 4)]:
                with self.subTest(args=args), self.assertRaises(ValueError):
                    music.synthesize(Path("invalid.wav"), *args)
            create.assert_not_called()

    def test_existing_file_is_not_replaced(self):
        with patch.object(Path, "open", side_effect=FileExistsError) as create:
            with self.assertRaises(FileExistsError):
                music.synthesize(Path("already-there.wav"), 3)
            create.assert_called_once_with("xb")
