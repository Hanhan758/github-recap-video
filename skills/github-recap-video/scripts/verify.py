"""核对 30 fps、每镜八拍的成片。硬切偏差超过 1 帧、首拍附近明显瞬态偏差超过
50 ms 或技术检查失败时返回非零。review 列出需复核的片段，音乐节奏和视觉效果仍需人工确认。"""

import argparse
import json
import math
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

FPS, RATE = 30, 48_000
W, H = 320, 180
HOP = RATE // 200  # 每 5 ms 计算一次双声道 RMS


def frame_at(i, bpm):
    return int(Fraction(i * 8 * 60 * FPS) / bpm + Fraction(1, 2))


def probe(movie, args, report):
    entries = (
        "stream=index,codec_type,start_time,codec_name,sample_rate,channels,width,height,"
        "color_range,color_space,avg_frame_rate,pix_fmt,duration:packet=stream_index,pts_time"
    )
    data = json.loads(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-protocol_whitelist",
                "file,pipe",
                "-show_entries",
                entries,
                "-of",
                "json",
                movie,
            ]
        )
    )
    expected = {
        "video": {
            "codec_name": "h264",
            "width": args.width,
            "height": args.height,
            "pix_fmt": "yuv420p",
            "color_range": "tv",
            "color_space": "bt709",
            "avg_frame_rate": "30/1",
        },
        "audio": {"codec_name": "aac", "channels": 2, "sample_rate": "48000"},
    }
    errors = report["errors"]
    for kind, fields in expected.items():
        streams = [s for s in data["streams"] if s["codec_type"] == kind]
        if len(streams) != 1:
            raise ValueError(f"需要恰好一条 {kind} 轨道")
        stream = report[kind] = streams[0]
        for field, value in fields.items():
            if stream.get(field) != value:
                errors.append(f"{kind}.{field} 应为 {value}，实测 {stream.get(field)}")
        if abs(float(stream["start_time"])) > 0.001:
            errors.append(f"{kind} 起始时间偏离零点超过 1 ms")
        # H.264 的 B 帧可能乱序。AAC 编码延迟会产生负时间戳的首包。
        pts = sorted(
            float(p["pts_time"]) for p in data["packets"] if p["stream_index"] == stream["index"]
        )
        if kind == "video":
            if not pts or any(abs(t - i / FPS) > 0.001 for i, t in enumerate(pts)):
                errors.append("视频时间戳偏离 30 fps 网格超过 1 ms")
            if abs(float(stream["duration"]) - report["expected_frames"] / FPS) > 0.001:
                errors.append("视频时长与计划帧数不符")
        else:
            if not pts or np.any(np.abs(np.diff(pts) - 1024 / RATE) > 0.001):
                errors.append("AAC 时间戳不连续")
            if abs(float(stream["duration"]) * RATE - report["expected_samples"]) > 1024:
                errors.append("音轨时长偏差超过一个 AAC 帧")


def decode(movie, options, size):
    command = [
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        "-xerror",
        "-protocol_whitelist",
        "file,pipe",
        "-i",
        movie,
        *options,
        "pipe:1",
    ]
    with subprocess.Popen(command, stdout=subprocess.PIPE) as process:
        while chunk := process.stdout.read(size):
            yield chunk
        if process.wait():
            raise ValueError(f"{options[1]} 完整解码失败")


def video_frames(movie, count, sheet):
    scale = f"scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2"
    options = [
        "-map",
        "0:v:0",
        "-vf",
        scale,
        "-fps_mode",
        "passthrough",
        "-pix_fmt",
        "rgb24",
        "-f",
        "rawvideo",
    ]
    canvas = Image.new("RGB", (4 * W, 4 * (H + 18))) if sheet else None
    picks = np.linspace(0, count - 1, 16, dtype=int)
    previous = None
    changes = []
    for i, chunk in enumerate(decode(movie, options, W * H * 3)):
        current = np.frombuffer(chunk, np.uint8).astype(np.int16)
        changes.append(0.0 if previous is None else float(np.abs(current - previous).mean()))
        previous = current
        if canvas is not None and i in picks:
            cell = int(np.searchsorted(picks, i))
            x, y = cell % 4 * W, cell // 4 * (H + 18)
            canvas.paste(Image.frombytes("RGB", (W, H), chunk), (x, y))
            ImageDraw.Draw(canvas).text((x + 4, y + H + 2), f"#{i}   {i / FPS:.3f}s", fill="white")
    return np.array(changes), canvas


def audio_levels(movie, audio):
    options = ["-map", "0:a:0", "-ar", str(RATE), "-ac", "2", "-f", "f32le"]
    samples, peak, levels = 0, 0.0, []
    for chunk in decode(movie, options, RATE * 2 * 4):
        pcm = np.frombuffer(chunk, "<f4").reshape(-1, 2)
        if not np.isfinite(pcm).all():
            raise ValueError("音频含非有限采样值")
        samples += len(pcm)
        peak = max(peak, float(np.abs(pcm).max()))
        windows = pcm[: len(pcm) // HOP * HOP].reshape(-1, HOP * 2)
        levels.extend(np.sqrt(np.mean(windows**2, axis=1)))
    audio.update(samples=samples, peak_dbfs=round(20 * math.log10(max(peak, 1e-12)), 2))
    return np.array(levels)


def measure_cuts(changes, shots, bpm, report):
    # 第 i 项为第 i 帧相对于上一帧的 RGB 平均绝对差。连续约一秒几乎无变化时提示复核。
    edges = np.flatnonzero(np.diff(np.r_[False, changes[1:] < 0.15, False]))
    still = [[int(a), int(b)] for a, b in edges.reshape(-1, 2) if b - a >= FPS - 1]
    report["video"]["still_frame_ranges"] = still
    if still:
        report["review"].append(
            "存在约一秒或更长的近静止段，详见 still_frame_ranges，请检查是否卡帧"
        )
    radius = round(60 * FPS / bpm)
    for i in range(1, shots):
        target = frame_at(i, bpm)
        window = changes[target - radius : target + radius + 1]
        observed = target - radius + int(window.argmax())
        peak = float(changes[observed])
        clear = peak >= max(1.0, 3 * float(np.median(window)))
        offset = observed - target
        report["cuts"].append(
            {
                "shot": i + 1,
                "expected_frame": target,
                "peak_frame": observed,
                "offset_frames": offset,
                "rgb_delta": round(peak, 3),
                "clear": clear,
            }
        )
        if not clear:
            report["review"].append(f"第 {i + 1} 镜附近缺乏明显硬切，请逐帧查看")
        elif abs(offset) > 1:
            report["errors"].append(f"第 {i + 1} 镜硬切偏移 {offset:+d} 帧")


def measure_downbeats(levels, shots, bpm, report):
    # 比较候选点两侧各 10 ms 的音量，仅在首拍附近寻找瞬态，避免把整首歌的平均值当作对齐证据。
    padded = np.pad(levels, (2, 1))
    before = (padded[:-3] + padded[1:-2]) / 2
    after = (padded[2:-1] + padded[3:]) / 2
    rise = after - before
    radius = round(0.4 * 60 * RATE / HOP / float(bpm))
    for i in range(shots):
        target = float(i * 8 * 60 * RATE / bpm / HOP)
        start = max(0, round(target) - radius)
        observed = start + int(rise[start : round(target) + radius + 1].argmax())
        # 片头和静音后缺少可比较的基线，此时只判断绝对增量。
        gain = None
        if observed >= 2 and before[observed] > 1e-6:
            gain = 20 * math.log10(max(float(after[observed]), 1e-6) / float(before[observed]))
        offset = round((observed - target) * 1000 * HOP / RATE, 2)
        clear = (gain is None or gain >= 3) and float(rise[observed]) > 0.01
        report["downbeats"].append(
            {
                "shot": i + 1,
                "peak_ms": observed * 5,
                "offset_ms": offset,
                "rms_rise": round(float(rise[observed]), 4),
                "gain_db": None if gain is None else round(gain, 2),
                "clear": clear,
            }
        )
        if not clear:
            report["review"].append(f"第 {i + 1} 镜首拍附近瞬态较弱，请听辨")
        elif abs(offset) > 50:
            report["errors"].append(f"第 {i + 1} 镜首拍附近瞬态偏移 {offset:+g} ms")


def verify(args, report):
    if not 90 <= args.bpm <= 160 or min(args.shots, args.width, args.height) < 1:
        raise ValueError("BPM 须在 90–160 之间，镜头数和尺寸须为正整数")
    movie = args.movie.resolve(strict=True)
    if not movie.is_file():
        raise ValueError("请指定本地成片文件")
    if args.sheet and (args.sheet.exists() or args.sheet.is_symlink()):
        raise FileExistsError("联系表已存在，拒绝覆盖")
    count = report["expected_frames"] = frame_at(args.shots, args.bpm)
    samples = report["expected_samples"] = round(args.shots * 8 * 60 * RATE / args.bpm)
    probe(movie, args, report)
    changes, canvas = video_frames(movie, count, args.sheet)
    report["video"]["frames"] = len(changes)
    levels = audio_levels(movie, report["audio"])
    if len(changes) != count:
        report["errors"].append(f"计划 {count} 帧，解码得到 {len(changes)} 帧")
    else:
        measure_cuts(changes, args.shots, args.bpm, report)
    if abs(report["audio"]["samples"] - samples) > 1024:
        report["errors"].append("解码样本数偏差超过一个 AAC 帧")
    elif report["audio"]["peak_dbfs"] < -80:
        report["errors"].append("音轨近乎无声")
    else:
        measure_downbeats(levels, args.shots, args.bpm, report)
    if canvas is not None and len(changes) == count:
        with args.sheet.open("xb") as output:
            canvas.save(output, format="PNG")
        report["sheet"] = str(args.sheet)


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def main():
    parser = Parser(description=__doc__)
    parser.add_argument("movie", type=Path)
    parser.add_argument("--shots", type=int, required=True)
    parser.add_argument("--bpm", type=Fraction, default=Fraction(128))
    parser.add_argument("--sheet", type=Path, help="另存 4×4 PNG 联系表，拒绝覆盖")
    parser.add_argument("--width", type=int, default=1920)
    parser.add_argument("--height", type=int, default=1080)
    report = {"errors": [], "review": [], "cuts": [], "downbeats": [], "sheet": None}
    try:
        verify(parser.parse_args(), report)
    except (OSError, ValueError, KeyError, ArithmeticError, subprocess.CalledProcessError) as exc:
        report["errors"].append(str(exc))
    report["ok"] = not report["errors"]
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return int(not report["ok"])


if __name__ == "__main__":
    sys.exit(main())
