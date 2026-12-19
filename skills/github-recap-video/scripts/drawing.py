"""文字、投影与 3D 窗口。没有浏览器、网络或机器专用资源。"""

import os
import platform
import subprocess
from functools import lru_cache
from math import cos, exp, pi, sin
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

SIZE = (1920, 1080)
INK = "#111117"
MILK = "#FAF8EF"
LIME = "#DBFF53"
PINK = "#FF50A0"
BLUE = "#3440FE"
LILAC = "#BBA1FF"
MINT = "#54EDB2"
ORANGE = "#FF722F"
COLORS = [LIME, PINK, LILAC, ORANGE, MINT]
AA = 3


def ink(bg):
    return MILK if bg in (BLUE, INK) else INK


def ease(u):
    return 1 - (1 - max(0, min(1, u))) ** 3


def beat(u):
    return exp(-(((u - round(u)) / 0.17) ** 2))


def fonts(path=None, index=0):
    choices = []
    if path:
        choices.append((path, index))
    else:
        system = platform.system()
        if system == "Darwin":
            root = Path("/System/Library")
            for p in list((root / "Fonts").glob("PingFang.ttc")) + list(
                (root / "AssetsV2").glob("com_apple_MobileAsset_Font*/*/AssetData/PingFang.ttc")
            ):
                choices.append((p, 11))
            choices.append((root / "Fonts/Hiragino Sans GB.ttc", 1))
        elif system == "Windows" and "WINDIR" in os.environ:
            choices.append((Path(os.environ["WINDIR"]) / "Fonts/msyhbd.ttc", 0))
        else:
            try:
                found = subprocess.check_output(
                    ["fc-match", "-f", "%{file}", "sans:lang=zh-cn:weight=bold"],
                    text=True,
                    timeout=4,
                )
                choices.extend([(found, 2), (found, 0)])
            except (OSError, subprocess.SubprocessError):
                pass
            choices.extend([("NotoSansCJK-Bold.ttc", 2), ("NotoSansSC-Bold.ttf", 0)])
    for p, i in choices:
        try:
            f = ImageFont.truetype(str(p), 48, index=i)
            if bytes(f.getmask("项")) != bytes(f.getmask("目")):
                return str(p), i
        except (OSError, ValueError):
            continue
    raise ValueError(
        "未找到中文字体。请使用 --font 传入支持中文的 TTF、OTF 或 TTC，必要时指定 --font-index"
    )


@lru_cache(maxsize=56)
def font(spec, px):
    return ImageFont.truetype(spec[0], px * AA, index=spec[1])


@lru_cache(maxsize=256)
def glyph(spec, s, px, limit):
    # 用原字重与实际字宽排版，保留汉字内白，禁止给文字再加粗描边。
    gap = max(1, px // 29) if any(ord(ch) > 255 for ch in s) else 0
    while px >= 18:
        face = font(spec, px)
        width = face.getlength(s) / AA + gap * (len(s) - 1)
        if width <= limit:
            break
        px = min(px - 1, int(px * limit / width))
    else:
        raise ValueError("文字超过安全区，请缩短标题、账号或说明")
    pad = px * AA
    m = Image.new("L", (int(limit * AA + pad), pad * 2))
    d = ImageDraw.Draw(m)
    x = pad // 3
    if not gap:
        d.text((x, pad), s, font=face, anchor="ls", fill=255)
    else:
        for ch in s:
            d.text((x, pad), ch, font=face, anchor="ls", fill=255)
            x += face.getlength(ch) + gap * AA
    if not m.getbbox():
        raise ValueError("发现空白字形")
    m = m.crop(m.getbbox())
    w, h = round(m.width / AA), round(m.height / AA)
    return m.resize((max(w, 1), max(h, 1)), Image.Resampling.LANCZOS), px


class Type:
    def __init__(self, spec):
        self.spec = spec
        self.labels = []

    def __call__(self, img, x, y, s, px, color, limit, align="left", title=False):
        s = str(s)
        m, size = glyph(self.spec, s, int(px), int(limit))
        x = round(x - {"left": 0, "center": 0.5, "right": 1}[align] * m.width)
        top = round(y - m.height / 2)
        bounds = (x, top, x + m.width, top + m.height)
        if title and size < 58:
            raise ValueError("大标题过长，请另填较短的 name 并把完整仓库名放在 repo")
        if min(x, top, img.width - bounds[2], img.height - bounds[3]) < 0:
            raise ValueError("文字超出画面，请调整文本长度或字体")
        if img.size == SIZE:
            self.labels.append((bounds, title))
        img.paste(color, bounds, m)

    def lines(self, im, x, y, s, width, color):
        for size in (48, 44, 40, 36, 32):
            f = font(self.spec, size)
            parts = []
            line = ""
            for ch in s:
                candidate = line + ch
                if f.getlength(candidate) / AA + len(candidate) * 2 > width:
                    parts.append(line.rstrip())
                    line = ch.lstrip()
                else:
                    line = candidate
            if line.strip():
                parts.append(line.strip())
            if len(parts) <= 3:
                if len(parts) > 1 and len(parts[-1]) < 4 and len(parts[-2]) >= 6:
                    prev = parts[-2]
                    pivots = [n + 1 for n, ch in enumerate(prev) if ch in "。，、 " and n > 3]
                    cut = pivots[-1] if pivots and pivots[-1] < len(prev) - 2 else len(prev) - 4
                    parts[-2:] = [prev[:cut].rstrip(), (prev[cut:] + parts[-1]).strip()]
                for i, part in enumerate(parts):
                    self(im, x, y + 67 * i, part, size, color, width)
                return
        raise ValueError("项目说明超过三行，请精简到一句话")


def rect(im, x, y, w, h, color, r=26, outline=None):
    if w <= 0 or h <= 0:
        return
    ImageDraw.Draw(im).rounded_rectangle(
        (round(x), round(y), round(x + w), round(y + h)),
        round(min(w / 2, h / 2, r)),
        fill=color,
        outline=outline,
        width=4,
    )


def dot(im, x, y, r, color):
    ImageDraw.Draw(im).ellipse((x - r, y - r, x + r, y + r), fill=color)


def star(im, x, y, r, color, u):
    ImageDraw.Draw(im).polygon(
        [
            (
                x + cos(i * pi / 4 + u) * r * (0.3 if i % 2 else 1),
                y + sin(i * pi / 4 + u) * r * (0.3 if i % 2 else 1),
            )
            for i in range(8)
        ],
        color,
    )


def panel(t, mode, b):
    bg = INK if mode in ("voice", "graph", "storage") else MILK
    im = Image.new("RGB", (960, 550), bg)
    d = ImageDraw.Draw(im)
    if mode == "graph":
        for i in range(6):
            a = i * pi / 3 + b * 0.14
            x = 480 + 329 * cos(a)
            y = 275 + 186 * sin(a)
            f = ease(b - i * 0.27)
            d.line(
                (480, 275, 480 + (x - 480) * f, 275 + (y - 275) * f), fill=COLORS[i % 5], width=7
            )
            dot(im, x, y, 48 * f, COLORS[i % 5])
            dot(
                im, 480 + (x - 480) * (b * 0.52 % 1), 275 + (y - 275) * (b * 0.52 % 1), 12 * f, MILK
            )
        dot(im, 480, 275, 92 + beat(b) * 7, LIME)
        t(im, 480, 275, "关联", 54, INK, 152, "center")
    elif mode == "board":
        rect(im, 29, 32, 438, 486, LIME)
        rect(im, 488, 32, 438, 486, LILAC)
        for i, word in enumerate(["整理资料", "推进任务", "复核结果"]):
            y = 122 + i * 146
            rect(im, 61, y - 39, 76, 76, INK, 16)
            if b >= i * 2 + 0.52:
                d.line([(76, y), (95, y + 19), (125, y - 23)], fill=LIME, width=9)
            t(im, 162, y, word, 53, INK, 260)
        for i, h in enumerate([125, 224, 177, 329, 381]):
            h *= ease((b - 0.25 * i) / 2.3)
            rect(im, 526 + i * 75, 470 - h, 54, h, BLUE if i < 4 else INK, 12)
        star(im, 586, 155, 49 + 15 * beat(b), MILK, b * 0.3)
    elif mode == "voice":
        for i in range(56):
            y = 33 + (94 + 25 * beat(b)) * (0.5 + 0.5 * sin(i * 0.29 - b * 3.6)) * (
                1 - abs(i - 28) / 45
            )
            rect(im, 61 + 15 * i, 219 - y, 10, 2 * y, COLORS[(i // 12) % 5], 5)
        dot(im, 480, 434, 67 + beat(b) * 6, PINK)
        d.polygon([(463, 399), (463, 469), (516, 434)], fill=INK)
        d.line((93, 434, 355, 434), fill=MILK, width=6)
        d.line((606, 434, 866, 434), fill=MILK, width=6)
    elif mode == "code":
        d.line((69, 378, 902, 378), INK, 12)
        for i, (x, k) in enumerate([(196, BLUE), (528, PINK)]):
            f = ease((b - 2 * i) / 2.6)
            pts = [(x + u * 275, 378 - 214 * sin(pi * u) ** 2) for u in np.linspace(0, f, 60)]
            d.line(pts, k, 13)
            dot(im, *pts[-1], 24, k)
        t(im, 480, 85, "创建分支    评审    合并", 48, INK, 785, "center")
        for x in [94, 195, 470, 528, 803, 891]:
            dot(im, x, 378, 19, INK)
    elif mode == "words":
        for i, (s, col) in enumerate([("查找", LIME), ("理解", PINK), ("应用", LILAC)]):
            y = 260 + 90 * (1 - ease((b - i * 0.5) / 1.2)) + 20 * sin(b + i)
            rect(im, 57 + i * 288, y - 123, 261, 278, INK, 35)
            rect(im, 48 + i * 288, y - 132, 261, 278, col, 35, INK)
            t(im, 178 + i * 288, y + 4, s, 73, INK, 222, "center")
        rect(im, 60, 464, 844 * ease(b / 6), 18, BLUE, 9)
    elif mode == "storage":
        a = -90 + b * 4
        for col, n in zip(COLORS, [105, 84, 79, 50, 42]):
            d.arc((68, 70, 478, 480), a, a + max(0.01, (n - 3) * ease(b / 2.5)), fill=col, width=75)
            a += n
        for i in range(4):
            rect(
                im,
                546,
                126 + i * 89,
                113 + (207 - i * 31) * (0.5 + 0.5 * sin(b * 1.2 + i)),
                43,
                COLORS[i],
                13,
            )
    return im


def rotate(x, y, z):
    sx, cx, sy, cy, sz, cz = sin(x), cos(x), sin(y), cos(y), sin(z), cos(z)
    return np.array(
        [
            [cz * cy, cz * sy * sx - sz * cx, cz * sy * cx + sz * sx],
            [sz * cy, sz * sy * sx + cz * cx, sz * sy * cx - cz * sx],
            [-sy, cy * sx, cy * cx],
        ]
    )


def surface(im, texture, xyz, center, rotation, scale, thickness, side):
    # 透视除法得到前后两个平面的投影。按相机方向绘制可见侧面。
    w, h = texture.size

    def plane(z):
        vertices = np.array(
            [[-w / 2, -h / 2, z], [w / 2, -h / 2, z], [w / 2, h / 2, z], [-w / 2, h / 2, z]]
        )
        p = (vertices @ rotation.T + xyz) * scale
        return p[:, :2] * (2450 / (2450 - p[:, 2:])) + center

    front = plane(0)
    back = plane(-thickness)
    d = ImageDraw.Draw(im)
    d.polygon([tuple(v) for v in back], side)
    for i in range(4):
        q = [tuple(v) for v in (back[i - 1], back[i], front[i], front[i - 1])]
        d.polygon(q, side, INK, width=3)
    # 齐次坐标把屏幕像素映回移动面板，文字和所有控件共用同一相机。
    left, top = np.floor(front.min(axis=0)).astype(int)
    width, height = np.ceil(front.max(axis=0)).astype(int) - [left, top] + 1
    rows = []
    values = []
    for (x, y), (u, v) in zip(front - [left, top], [(0, 0), (w, 0), (w, h), (0, h)]):
        rows.extend([[x, y, 1, 0, 0, 0, -u * x, -u * y], [0, 0, 0, x, y, 1, -v * x, -v * y]])
        values.extend((u, v))
    matrix = np.linalg.solve(rows, values)
    tex = texture.convert("RGBA").transform(
        (int(width), int(height)),
        Image.Transform.PERSPECTIVE,
        tuple(matrix),
        Image.Resampling.BILINEAR,
    )
    im.paste(tex, (int(left), int(top)), tex)


def window(im, t, project, idx, b):
    sign = 1 if idx % 2 else -1
    center = np.array([1290 if sign == 1 else 630, 540 + 12 * cos(b * 0.85)])
    angle = sign * (-0.34 + 0.16 * sin(0.54 * b + idx) - 0.56 * (1 - ease(b)))
    rotation = rotate(0.16 + 0.066 * sin(b * 0.8), angle, sign * (-0.08 + 0.045 * sin(b * 0.77)))
    scale = 0.915 * (0.83 + 0.17 * ease(b) + 0.018 * beat(b))
    body = Image.new("RGB", (1000, 650), INK)
    for i, c in enumerate([PINK, ORANGE, LIME]):
        dot(body, 44 + 33 * i, 40, 10, c)
    t(body, 535, 40, "功能示意", 30, MILK, 696, "center")
    body.paste(panel(t, project["scene"], b), (20, 80))
    for n, col in enumerate([PINK, LILAC]):
        size = (960, 626)
        offset = rotation @ np.array([sign * (58 - 96 * n), n * 85 - 38, -138 + n * 67])
        surface(
            im,
            Image.new("RGB", size, col),
            offset,
            center,
            rotation @ rotate(0, 0, (0.11 - 0.17 * n) * sign),
            scale,
            32,
            BLUE,
        )
    surface(im, body, np.zeros(3), center, rotation, scale, 48, "#504E72")
    key = Image.new("RGB", (124, 124), LIME)
    star(key, 62, 62, 46, INK, b * 0.28)
    surface(
        im,
        key,
        rotation @ np.array([-432 * sign, -254 - 23 * sin(b), 105]),
        center,
        rotation @ rotate(-0.13, 0.22, sign * 0.26),
        scale,
        25,
        ORANGE,
    )
