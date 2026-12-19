"""原创轻快放克器乐。每两小节对应一镜，音色全部由振荡器和噪声合成。"""

import wave
from pathlib import Path

import numpy as np

_RATE = 48_000
_TAU = 2 * np.pi

# MIDI 音高。低音、吉他按弦和用于旋律的和弦音与经过音。
_CHORDS = {
    "D": (38, (54, 57, 62, 64), (62, 66, 69, 71, 74, 76, 78)),
    "G": (31, (54, 59, 62, 67), (59, 62, 67, 69, 71, 74, 78)),
    "A": (33, (55, 59, 61, 64), (61, 64, 69, 71, 73, 76, 79)),
    "B": (35, (54, 57, 62, 66), (59, 62, 66, 69, 71, 73, 74)),
    "F": (42, (52, 57, 61, 66), (61, 64, 66, 69, 73, 76, 78)),
    "E": (40, (55, 59, 62, 66), (59, 62, 64, 66, 67, 71, 74)),
    "X": (40, (52, 56, 59, 62), (59, 62, 64, 66, 68, 71, 74)),
}
_FORM = [
    "DG",
    "FA",
    "BF",
    "GA",
    "DB",
    "EA",
    "GF",
    "XA",
    "DF",
    "BG",
    "EF",
    "GA",
    "FD",
    "GB",
    "EA",
    "GA",
    "DG",
    "EA",
    "BG",
    "FA",
    "DG",
    "FB",
    "GE",
    "XA",
]

# 每小节的落点以四分音符为单位，数字串逐位选取该和弦的旋律音。
_PHRASES = (
    ((0, 0.5, 0.75, 1.5, 2.75, 3.25), "234654"),
    ((0, 0.75, 1.5, 2.75, 3.5), "43242"),
    ((0, 1, 1.5, 2.5, 3), "42102"),
    ((0, 1.25, 1.5, 2, 2.75), "41245"),
    ((0, 0.75, 1.5, 2.5, 3.25), "24542"),
    ((0, 0.5, 1, 1.75, 3), "12342"),
    ((0, 1.5, 2.25, 3), "4212"),
    ((0, 0.75, 1.5, 2.75, 3.5), "21234"),
)


def _clock(seconds):
    return np.arange(round(seconds * _RATE), dtype=np.float32) / _RATE


def _envelope(t, attack=0.004, release=0.045):
    # 淡入淡出均以零点起止，防止短促音符在接缝处爆音。
    ramp = np.minimum(t / attack, (t[-1] - t) / release)
    return 0.5 - 0.5 * np.cos(np.pi * np.clip(ramp, 0, 1))


def _tone(voice, pitch, seconds):
    t = _clock(seconds)
    phase = _TAU * 440 * 2 ** ((pitch - 69) / 12) * t
    s, e = np.sin, np.exp
    if voice == "bass":
        p = phase + 0.33 * (1 - e(-82 * t))
        y = s(p) + 0.53 * s(2 * p + 0.21) * e(-3 * t) + 0.31 * s(3 * p) * e(-7 * t)
        y = np.tanh(y + 0.24 * s(5 * p) * e(-19 * t)) * e(-1.9 * t)
    elif voice == "guitar":
        # 拨弦位置和拾音位置决定各次泛音的相对强弱。
        y = sum(
            s(1.19 * k)
            * s(0.47 * k)
            * s(k * phase * (1 + 0.00003 * k * k))
            * e(-(3 + 3 * k) * t)
            / k**0.81
            for k in range(1, 10)
        )
        y = np.tanh(1.9 * y)
    elif voice == "flute":
        p = phase + 0.18 * s(_TAU * 5.3 * t) * np.minimum(t * 6, 1)
        y = (s(p) + 0.16 * s(2 * p) + 0.05 * s(3 * p)) * e(-1.2 * t)
    elif voice == "mallet":
        y = s(phase) * e(-6 * t) + 0.35 * s(3.98 * phase) * e(-18 * t)
    elif voice == "brass":
        p = phase - 0.56 * (1 - e(-70 * t))
        y = np.tanh(s(p) + 0.52 * s(2 * p) + 0.26 * s(3 * p) + 0.14 * s(4 * p)) * e(-1.6 * t)
    else:  # 钢鼓，音头稍亮、音尾轻颤。
        p = phase + 0.11 * s(_TAU * 5 * t)
        y = (s(p + 0.43 * s(2 * p) * e(-23 * t)) + 0.3 * s(1.994 * p) * e(-7 * t)) * e(-3.7 * t)
    return y * _envelope(t, 0.015 if voice in ("flute", "brass") else 0.004)


def _percussion(rng):
    t = _clock(0.32)
    p = _TAU * (66 * t + 1.63 * (1 - np.exp(-t / 0.026)))
    kick = np.tanh(1.34 * np.sin(p) + 0.23 * np.sin(1.92 * p)) * np.exp(-13 * t)
    hand = (np.sin(175 * _TAU * t) + 0.54 * np.sin(276 * _TAU * t)) * np.exp(-27 * t)

    def sand(width, lag):
        kernel = np.hanning(width)
        x = np.convolve(rng.standard_normal(len(t)), kernel, "same")
        y = x - np.roll(x, lag)
        return y / y.std()

    # 相隔几毫秒的三次掌声，沙锤另用圆滑的起音。
    clap = (
        sand(28, 21)
        * sum(np.exp(-np.maximum(t - d, 0) * 33) * (t >= d) for d in (0, 0.009, 0.018))
        * 0.28
    )
    hat = sand(11, 4) * np.exp(-t * 23)
    shaker = sand(10, 3) * np.exp(-(((t - 0.038) / 0.031) ** 2))
    return [x * _envelope(t) for x in (kick, hand, clap, hat, shaker)]


def _shot(index, count, bpm, rng):
    # 从绝对拍点取整，避免小数 BPM 在长片中逐镜积累误差。
    beat = 60 / bpm
    first = index * 8

    def frame(q):
        return round(_RATE * (first + q) * 60 / bpm)

    start = frame(0)
    audio = np.zeros((frame(8) - start, 2), dtype=np.float32)

    def play(q, sound, gain, pan=0):
        offset = frame(q) - start
        dst = audio[offset : offset + len(sound)]
        stereo = np.sqrt([1 - pan, 1 + pan]) * gain
        dst += sound[: len(dst), None] * stereo

    shift = 2 if count >= 10 and index >= count - max(2, count // 6) else 0

    def note(q, voice, pitch, duration, gain, pan=0):
        sound = _tone(voice, pitch + shift, duration * beat)
        play(q, sound, gain * rng.uniform(0.95, 1.04), pan)

    kick, hand, clap, hat, shaker = _percussion(rng)
    ending = index == count - 1
    pair = "AD" if ending else _FORM[index % len(_FORM)]
    light = index % 8 == 5 and not ending
    for bar, chord in enumerate(pair):
        q = 4 * bar
        low, chord_notes, melody = _CHORDS[chord]
        if ending and bar:
            play(q, kick, 1.13)
            play(q, clap, 0.45)
            note(q, "bass", low, 2.6, 0.81)
            for i, pitch in enumerate(chord_notes):
                note(q, "brass", pitch, 1.65, 0.15, 0.24 * i - 0.36)
            for i, pitch in enumerate((62, 66, 69, 74, 78)):
                note(q + i * 0.106, "steel", pitch, 2, 0.28, 0.23 * i - 0.46)
            break

        for i in range(4):
            if not light or i % 2 == 0:
                play(q + i, kick, 1.12 if q + i == 0 else 0.82)
            if i % 2:
                play(q + i + 0.015, clap, 0.44, 0.08)
                play(q + i + 0.008, hand, 0.24, -0.14)
            play(q + i + 0.51, hat, 0.10 if light else 0.13, 0.47)
            play(q + i + 0.22, shaker, rng.uniform(0.028, 0.052), -0.59)
            play(q + i + 0.73, shaker, 0.048, -0.26)
        if bar:
            play(q + 3.76, shaker, 0.071, -0.47)
            for i in range(1 + index % 3):
                play(q + 3 + i * 0.25, hand, 0.26 + i * 0.05, 0.33 * (-1) ** i)
        elif index % 2 == 0:
            play(q, hat, 0.185, -0.35)
        else:
            play(q, hand, 0.37, 0.12)

        bass = ((0, 0, 0.69), (1, 12, 0.32), (1.5, 7, 0.4), (2.25, 0, 0.56), (3.5, 7, 0.34))
        if (index + bar) % 2:
            bass = ((0, 0, 0.84), (1.5, 7, 0.43), (2.5, 12, 0.31), (3.25, 0, 0.46))
        for u, step, duration in bass:
            note(q + u, "bass", low + step, duration, 0.78 if not step else 0.6)
        hits = (0.5, 1.25, 1.5, 2.5, 3.5) if not bar else (0.5, 1.5, 2.75, 3.25)
        for h, u in enumerate(hits):
            for i, pitch in enumerate(chord_notes):
                offset = 0.009 * (i if h % 2 else 3 - i)
                note(q + u + offset, "guitar", pitch, 0.28, 0.235, -0.59)
                if not light:
                    note(q + u + offset + 0.029, "guitar", pitch + 0.05, 0.23, 0.126, 0.76)
            note(q + u + 0.018, "guitar", chord_notes[h % 4] + 12, 0.25, 0.185, 0.53)

        voice = ("steel", "flute", "mallet", "brass", "steel", "mallet", "flute", "steel")[
            index % 8
        ]
        if index % 4 == 2 and bar:
            voice = "steel"
        times, contour = _PHRASES[(2 * index + bar + index // 4) % len(_PHRASES)]
        for i, (u, step) in enumerate(zip(times, contour)):
            length = min(0.81, (times + (3.94,))[i + 1] - u - 0.026)
            pitch = melody[int(step)]
            volume = 0.42 if voice == "flute" else 0.54
            note(
                q + u, voice, pitch, length, volume * (1 if i == 0 else 0.9), 0.24 if bar else -0.18
            )
            note(q + u, "mallet", pitch - 12, length, 0.22, -0.21)
            if length > 0.5 and index % 4 != 1:
                note(q + u + 0.018, "steel", pitch + 12, length, 0.104, 0.42)

    # 短房间反射，缓和相邻镜头的接缝；只在内存中保留一镜。
    for seconds, gain_l, gain_r in (
        (0.027, 0.14, 0.045),
        (0.051, 0.035, 0.13),
        (0.128, 0.08, 0.07),
    ):
        delay = round(seconds * _RATE)
        audio[delay:] += audio[:-delay, ::-1] * np.array([gain_l, gain_r], dtype=np.float32)
    fade = round(_RATE * (0.36 if ending else 0.029))
    audio[-fade:] *= np.linspace(1, 0, fade)[:, None]
    level = 0.199 if light else 0.235
    return 0.76 * np.tanh(audio * level / np.sqrt(np.mean(audio**2)))


def synthesize(path: Path, shots: int, bpm: float = 128.0, beats: int = 8) -> None:
    """新建 48 kHz、16 位双声道 WAV。每镜 8 拍，拒绝覆盖已有文件。"""
    if type(shots) is not int or not 3 <= shots <= 90:
        raise ValueError("镜头数量必须是 3 到 90 的整数")
    if type(beats) is not int or beats != 8:
        raise ValueError("每镜固定 8 拍")
    if not isinstance(bpm, (int, float)) or not 90 <= bpm <= 160:
        raise ValueError("BPM 必须在 90 到 160 之间")
    rng = np.random.default_rng(12848)
    frames = round(_RATE * shots * beats * 60 / bpm)
    with Path(path).open("xb") as stream, wave.open(stream, "wb") as output:
        output.setparams((2, 2, _RATE, frames, "NONE", ""))
        for index in range(shots):
            signal = _shot(index, shots, bpm, rng)
            output.writeframesraw(np.rint(signal * 32767).astype("<i2").tobytes())
