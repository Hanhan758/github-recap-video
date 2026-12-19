#!/usr/bin/env python3
"""在本地制作节拍同步的项目年报。所有可见文本均取自经过筛选的数据和内置标签。"""

import argparse
import itertools
import json
import os
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np
from drawing import fonts
from frames import frame
from music import synthesize
from PIL import Image
from story import FPS, frame_at, prepare, read_json, short_plan


def check_output(path, suffix):
    if path.suffix.lower() != suffix or not path.parent.is_dir():
        raise ValueError(f"请在已有目录中指定 {suffix} 文件")
    if path.exists() or path.is_symlink():
        raise FileExistsError("拒绝覆盖，请换用新的文件名")
    if Path(__file__).resolve().parents[1] in path.resolve().parents:
        raise ValueError("输出应在技能目录之外")


def preview(story, typography, dest=None):
    n = len(story["shots"])
    cols = min(n, 4)
    if dest:
        check_output(dest, ".png")
        sheet = Image.new("RGB", (cols * 480, ((n + cols - 1) // cols) * 270))
    for i in range(n):
        idx = frame_at(i + 0.72, story["bpm"])
        im, labels = frame(story, typography, idx)
        if not any(title for _, title in labels):
            raise ValueError(f"第 {i + 1} 镜缺少标题")
        for k, (box, _) in enumerate(labels):
            l, t, r, b = box
            for (a, c, d, e), _ in labels[k + 1 :]:
                if min(r, d) > max(l, a) + 1 and min(b, e) > max(t, c) + 1:
                    raise ValueError(f"第 {i + 1} 镜文字重叠，请缩短说明")
        if dest:
            sheet.paste(
                im.resize((480, 270), Image.Resampling.LANCZOS),
                (480 * (i % cols), 270 * (i // cols)),
            )
    if dest:
        with dest.open("xb") as out:
            sheet.save(out, format="PNG")


def spectrum(path, frames):
    bands = np.unique(np.geomspace(1, 430, 46).astype(int))
    rows = []
    with wave.open(str(path)) as audio:
        while raw := audio.readframes(48000):
            mono = np.frombuffer(raw, "<i2").reshape(-1, 2).mean(1)
            mono = np.pad(mono, (0, -len(mono) % 1600)).reshape(-1, 1600)
            power = abs(np.fft.rfft(mono * np.hanning(1600))) ** 2
            rows.extend(
                np.array([power[:, l:r].mean(axis=1) for l, r in itertools.pairwise(bands)]).T
            )
    rows = np.array(rows)[:frames]
    return np.clip((rows / np.maximum(1, np.percentile(rows, 95, axis=0))) ** 0.25, 0, 1)


def encode(story, typography, dest):
    check_output(dest, ".mp4")
    if not shutil.which("ffmpeg"):
        raise ValueError("请先安装带 libx264 和 AAC 的 FFmpeg")
    plan = short_plan(story)
    scratch = Path(tempfile.mkdtemp(prefix="recap-"))
    print(f"临时音轨目录 {scratch}", file=sys.stderr)
    wav = scratch / "score.wav"
    synthesize(wav, plan["shots"], story["bpm"])
    levels = spectrum(wav, plan["frames"])
    args = [
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        "-n",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        "1920x1080",
        "-r",
        str(FPS),
        "-i",
        "pipe:0",
        "-i",
        str(wav),
        "-map",
        "0:v:0",
        "-map",
        "1:a:0",
        "-vf",
        "scale=in_range=full:out_range=tv:out_color_matrix=bt709,format=yuv420p",
        "-color_range",
        "tv",
        "-colorspace",
        "bt709",
        "-color_primaries",
        "bt709",
        "-color_trc",
        "bt709",
        "-c:v",
        "libx264",
        "-crf",
        "14",
        "-preset",
        "fast",
        "-g",
        "60",
        "-c:a",
        "aac",
        "-ar",
        "48000",
        "-b:a",
        "256k",
        "-movflags",
        "+faststart",
        str(dest.absolute()),
    ]
    with subprocess.Popen(args, stdin=subprocess.PIPE) as ff:
        for i in range(plan["frames"]):
            im, _ = frame(story, typography, i, levels[i])
            ff.stdin.write(im.tobytes())
        ff.stdin.close()
        if ff.wait() != 0:
            raise ValueError("FFmpeg 编码失败，请检查编码器与可用磁盘空间")


def check_titles(story, face, movie):
    """逐镜取第 2、6 拍，比较压缩后标题和同一输入、同一字体的预期像素。"""
    movie = movie.resolve(strict=True)
    if not movie.is_file():
        raise ValueError("需要本地 MP4 文件")
    positions = [
        frame_at(i + part, story["bpm"])
        for i in range(len(story["shots"]))
        for part in (0.25, 0.75)
    ]
    selection = "+".join(f"eq(n,{n})" for n in positions)
    args = [
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        "-xerror",
        "-protocol_whitelist",
        "file,pipe",
        "-i",
        str(movie),
        "-map",
        "0:v:0",
        "-an",
        "-vf",
        f"select='{selection}',scale=1920:1080,format=gray",
        "-fps_mode",
        "passthrough",
        "-f",
        "rawvideo",
        "pipe:1",
    ]
    scores = []
    with subprocess.Popen(args, stdout=subprocess.PIPE) as stream:
        for idx in positions:
            row = stream.stdout.read(1920 * 1080)
            if len(row) != 1920 * 1080:
                raise ValueError("标题采样帧数不足，核对输入、BPM 和片长")
            decoded = np.frombuffer(row, np.uint8).reshape((1080, 1920))
            im, labels = frame(story, face, idx)
            boxes = [box for box, main in labels if main]
            if not boxes:
                raise ValueError(f"第 {idx} 帧找不到标题框")
            matches = []
            for l, t, r, b in boxes:
                patch = np.asarray(im.crop((l, t, r, b)), dtype="f") @ np.array(
                    [0.2126, 0.7152, 0.0722]
                )
                seen = decoded[t:b, l:r]
                if min(patch.std(), seen.std()) < 1:
                    matches.append(0.0)
                else:
                    matches.append(float(np.corrcoef(patch.ravel(), seen.ravel())[0, 1]))
            scores.append(min(matches))
        if stream.wait() != 0:
            raise ValueError("视频解码失败")
    flags = [n for n, score in zip(positions, scores) if score < 0.98]
    print(
        json.dumps(
            {
                "samples": len(scores),
                "min_similarity": round(min(scores), 5),
                "review_frames": flags,
            }
        )
    )
    if flags:
        raise ValueError("标题像素与模板差异较大，请查看标记帧，核对字体和输入数据")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input", type=Path)
    ap.add_argument("--private", type=Path, help="显式加入独立、已脱敏的私有简介 JSON")
    ap.add_argument("--bpm", default=128.0, type=float)
    ap.add_argument("--limit", type=int, help="按输入顺序取前 N 个公开项目，不改变统计")
    ap.add_argument("--font", type=Path)
    ap.add_argument("--font-index", type=int, default=0)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--plan", action="store_true")
    mode.add_argument("--preview", type=Path)
    mode.add_argument("--out", type=Path)
    mode.add_argument("--check-titles", type=Path, help="逐镜对比成片和预期标题，不执行 OCR")
    args = ap.parse_args()
    try:
        local = read_json(args.private) if args.private else None
        if local is not None and os.name == "posix":
            os.umask(0o077)
        story = prepare(read_json(args.input), local, args.bpm, args.limit)
        plan = short_plan(story)
        if args.plan:
            print(json.dumps(plan, ensure_ascii=False, indent=2))
            return
        face = fonts(args.font, args.font_index)
        if args.check_titles:
            return check_titles(story, face, args.check_titles)
        preview(story, face, args.preview)
        if args.out:
            encode(story, face, args.out)
        plan.pop("timeline")
        print(json.dumps(plan, ensure_ascii=False))
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        ArithmeticError,
        subprocess.SubprocessError,
    ) as error:
        ap.error(str(error))


if __name__ == "__main__":
    main()
