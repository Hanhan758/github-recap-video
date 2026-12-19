"""镜头布局。所有画面在同一个 1920 × 1080 舞台构造。"""

from bisect import bisect_right
from datetime import date
from functools import lru_cache
from math import cos, pi, sin

from drawing import (
    BLUE,
    COLORS,
    INK,
    LILAC,
    LIME,
    MILK,
    MINT,
    ORANGE,
    PINK,
    SIZE,
    Type,
    beat,
    ease,
    glyph,
    ink,
    rect,
    star,
    window,
)
from PIL import Image, ImageDraw
from story import BEATS, FPS

BACKGROUNDS = [INK, LIME, BLUE, PINK, LILAC, MINT, ORANGE]
CHAPTERS = {
    "network": "项目分布",
    "streak": "活跃节奏",
    "intro": "年度回顾",
    "summary": "贡献总览",
    "months": "每月动态",
    "week": "每周节奏",
    "project": "项目演示",
    "calendar": "每日日历",
    "divider": "私有项目",
    "languages": "技术栈",
    "forks": "仓库排行",
    "stars": "仓库排行",
    "outro": "年度回顾",
}
METRIC_TEXT = {
    "commits": "代码提交",
    "prs": "提交 PR",
    "issues": "新建 Issue",
    "reviews": "代码评审",
    "created": "创建仓库",
}


@lru_cache(maxsize=7)
def base(bg):
    im = Image.new("RGB", SIZE, bg)
    d = ImageDraw.Draw(im, "RGBA")
    for y in range(132, 952, 44):
        for x in range(10, 1920, 44):
            d.ellipse(
                (x, y, x + 2, y + 2), fill=(255, 255, 255, 37) if ink(bg) == MILK else (5, 5, 8, 29)
            )
    return im


def chart(im, t, b, values, names, bg):
    rect(im, 77, 317, 1766, 602, INK, 43)
    step = 1642 / len(values)
    top = max(1, max(values))
    for i, (value, name) in enumerate(zip(values, names)):
        x = 135 + (i + 0.5) * step
        h = 346 * value / top * ease((b - i * 0.10) / 1.85)
        c = LIME if value and value == top else [PINK, LILAC, ORANGE, MINT][i % 4]
        w = step * 0.62
        rect(im, x - w / 2 + 9, 804 - h + 10, w, h + 5, BLUE, 9)
        rect(im, x - w / 2, 804 - h, w, h + 5, c, 9)
        t(im, x, 758 - h, value, 47, c, step - 3, "center")
        t(im, x, 863, name, 34, MILK, step - 4, "center")
        if value and value == top and b > 3:
            star(im, x + 30, 704 - h, 17 + 8 * beat(b), MILK, b * 0.2)


def project(im, t, b, data, i, fg):
    window(im, t, data, i, b)
    x = 81 if i % 2 else 1209
    section = "私有项目" if data["visibility"] == "private" else "公开项目"
    t(im, x, 223, section, 42, fg, 442)
    name = data["name"]
    if name == data["repo"] and "/" in name:
        name = name.split("/", 1)[1]
    # 在连字符附近换行，过长时请作者另给短名，避免静默裁掉字尾。
    if glyph(t.spec, name, 112, 631)[1] >= 58:
        t(im, x, 381, name, 112, fg, 631, title=True)
    else:
        breaks = [i + 1 for i, c in enumerate(name[:-1]) if c in "-_ "]
        pos = min(breaks, key=lambda i: abs(i - len(name) / 2), default=len(name) // 2)
        if min(glyph(t.spec, part, 78, 631)[1] for part in (name[:pos], name[pos:])) < 58:
            raise ValueError("请为长仓库名指定简短的项目 name，完整标识留在 repo")
        t(im, x, 334, name[:pos], 78, fg, 631, title=True)
        t(im, x, 427, name[pos:], 78, fg, 631, title=True)
    rect(im, x, 491, 608 * ease(b / 1.03), 5, fg, 2)
    t.lines(im, x, 570, data["summary"], 615, fg)
    if data["visibility"] == "public" and data["repo"] != name:
        t(im, x, 844, data["repo"], 34, fg, 626)
    else:
        t(im, x, 844, "功能示意", 34, fg, 626)


def summary(im, t, b, data, days, note, fg):
    rect(im, 83, 167, 748, 750, INK, 41)
    t(im, 137, 282, "贡献总数", 81, MILK, 623, title=True)
    total = sum(days.values())
    t(im, 125, 514, round(total * ease(b / 1.36)), 273, LIME, 642)
    t(im, 137, 760, f"活跃 {sum(bool(v) for v in days.values())} 天", 72, MILK, 620)
    metrics = [(key, data[key]) for key in METRIC_TEXT if key in data]
    if not metrics:
        t(im, 924, 358, "按日期统计贡献", 63, fg, 840)
        t.lines(im, 924, 508, note, 876, fg)
        return
    height = 614 / len(metrics)
    for i, (key, value) in enumerate(metrics):
        y = 167 + height * i + 48 * (1 - ease((b - 0.15 * i) / 0.78))
        c = [PINK, BLUE, ORANGE, LILAC, MILK][i]
        rect(im, 868, y, 954, height - 13, c, 27, INK)
        t(im, 915, y + (height - 13) / 2, METRIC_TEXT[key], 47, ink(c), 395)
        t(
            im,
            1773,
            y + (height - 13) / 2,
            round(value * ease((b - i * 0.15) / 1.4)),
            min(98, int(height * 0.62)),
            ink(c),
            405,
            "right",
        )
    t(im, 880, 854, note, 34, fg, 942)


def calendar(im, t, b, days):
    rect(im, 80, 300, 1760, 631, INK, 38)
    peak = max(days.values()) or 1
    for i in [1, 5, 10, 15, 20, 25, 31]:
        t(im, 226 + (i - 1) * 51, 351, i, 28, MILK, 63, "center")
    for key, n in days.items():
        dt = date.fromisoformat(key)
        m = dt.month
        d = dt.day
        y = 409 + (m - 1) * 43
        if d == 1:
            t(im, 171, y, f"{m}月", 28, MILK, 72, "right")
        c = "#353642" if n == 0 else (LIME if n == peak else PINK if n >= peak * 0.5 else LILAC)
        h = 29 * ease((b - 0.032 * d - 0.061 * m) / 0.9)
        rect(im, 206 + (d - 1) * 51, y - h / 2, 39, h, c, 5)


def ranked(im, t, b, rows, suffix):
    top = max(1, max(value for _, value in rows))
    step = 590 / len(rows)
    for i, (label, value) in enumerate(rows):
        c = [LIME, PINK, LILAC, ORANGE, MINT, MILK][i]
        y = 322 + i * step
        rect(im, 80, y, 1758, step - 12, c, 25, INK)
        t(im, 130, y + step / 2 - 6, label, 49, INK, 700)
        t(im, 1775, y + step / 2 - 6, str(value) + suffix, 57, INK, 297, "right")
        rect(
            im, 877, y + step / 2 - 24, 540 * value / top * ease((b - 0.15 * i) / 1.6), 32, INK, 12
        )


def milestones(im, t, b, story, kind, name, data, fg):
    if kind == "intro":
        t(im, 80, 273, "GitHub", 131, fg, 795)
        t(im, 78, 497, name, 143, LIME, 825, title=True)
        t(im, 89, 801, "贡献  /  协作  /  项目", 55, MILK, 782)
        for i, ch in enumerate(str(story["year"])):
            x = 993 + (i % 2) * 401
            y = 160 + (i // 2) * 384 + 56 * (1 - ease((b - i * 0.12) / 0.69))
            rect(im, x, y, 378, 359, COLORS[i], 51)
            t(im, x + 189, y + 175, ch, 306, INK, 327, "center")
            star(im, x + 318, y + 61, 25 + 9 * beat(b + i * 0.22), MILK, b * 0.4)
    else:
        rect(im, 95, 167, 1724, 747, INK, 53)
        for i in range(13):
            a = i * pi * 2 / 13 + b * 0.17
            star(
                im,
                960 + 729 * cos(a),
                539 + 295 * sin(a),
                20 + 10 * beat(b + i * 0.12),
                COLORS[i % 5],
                a,
            )
        t(im, 960, 394, name, 108, MILK, 1272, "center", True)
        text = (
            f"{data} 项功能演示"
            if kind == "divider"
            else f"{data} 个公开项目   ·   {sum(bool(v) for v in story['daily'].values())} 个活跃日"
        )
        if kind == "outro":
            picked = sum(
                1 for k, _, v in story["shots"] if k == "project" and v["visibility"] == "public"
            )
            if picked < data:
                text = f"共 {data} 个公开项目   ·   本片精选 {picked} 个"
        t(im, 960, 596, text, 62, LIME, 1185, "center")
        t(
            im,
            960,
            732,
            "本地审阅，未计入公开统计" if kind == "divider" else "@" + story["account"],
            42,
            MILK,
            1024,
            "center",
        )


def frame(story, font, idx, levels=None):
    t = Type(font)
    tick = idx * story["bpm"] / (FPS * 60)
    i = bisect_right(story["starts"], idx) - 1
    b = max(0, tick - i * BEATS)
    kind, title, data = story["shots"][i]
    bg = BACKGROUNDS[i % len(BACKGROUNDS)]
    # 确保切点可见，不以白闪代替过渡。
    im = base(bg).copy()
    fg = ink(bg)
    days = story["daily"]
    if kind in ("intro", "divider", "outro"):
        milestones(im, t, b, story, kind, title, data, fg)
    elif kind == "project":
        project(im, t, b, data, i, fg)
    elif kind == "summary":
        summary(im, t, b, data, days, story["note"], fg)
    else:
        t(im, 82, 207, title, 87, fg, 1090, title=True)
        if kind in ("week", "months"):
            week = kind == "week"
            n = 7 if week else int(story["date"][5:7])
            vals = [0] * n
            for key, v in days.items():
                dt = date.fromisoformat(key)
                vals[dt.weekday() if week else dt.month - 1] += v
            labels = (
                ["周" + x for x in "一二三四五六日"] if week else [f"{m + 1}月" for m in range(n)]
            )
            t(im, 1830, 212, "贡献次数", 44, fg, 590, "right")
            chart(im, t, b, vals, labels, bg)
        elif kind in ("network", "streak"):
            if kind == "network":
                target = len(data)
                own = sum(
                    row["repo"].split("/")[0].casefold() == story["account"].casefold()
                    for row in data
                )
                detail = (
                    f"本人名下 {own} 个   ·   其他账户 {target - own} 个"
                    if all("/" in row["repo"] for row in data)
                    else "按输入清单去重"
                )
                note = "个项目"
            else:
                target, first, last = data
                detail = f"{first}   /   {last}"
                note = "天"
            rect(im, 79, 302, 828, 612, LIME, 42, INK)
            t(im, 493, 540, round(target * ease(b / 1.8)), 262, INK, 700, "center")
            t(im, 493, 792, note, 65, INK, 660, "center")
            rect(im, 934, 302, 906, 612, INK, 42)
            t(im, 1387, 785, detail, 46, MILK, 831, "center")
            # 方块是节奏装饰，项目数量和连续日数只由左侧数字给出。
            for u in range(10):
                h = (150 + 73 * sin(u * 1.08 - b * 2)) * (1 + 0.09 * beat(b))
                rect(im, 1024 + 74 * u, 536 - h / 2, 57, h, COLORS[u % 5], 12)
        elif kind == "calendar":
            t(im, 1830, 211, "每格一天  ·  亮绿为峰值", 40, fg, 696, "right")
            calendar(im, t, b, days)
        elif kind == "languages":
            values, source = data
            t(im, 1830, 211, source, 37, fg, 668, "right")
            ranked(im, t, b, sorted(values.items(), key=lambda x: -x[1]), "%")
        elif kind in ("stars", "forks"):
            col = 1 if kind == "stars" else 2
            unit = "颗星" if col == 1 else "次分叉"
            t(
                im,
                1830,
                211,
                f"{len(data)} 个仓库合计 {sum(v[col] for v in data)} {unit}（快照）",
                42,
                fg,
                666,
                "right",
            )
            ranked(im, t, b, [(row[0].split("/", 1)[1], row[col]) for row in data[:5]], "")
    x = story["date"]
    t(im, 82, 66, "@" + story["account"], 35, fg, 894)
    t(im, 1838, 66, f"{x[:4]}.01.01   /   {x[5:7]}.{x[8:]}", 36, fg, 687, "right")
    label = CHAPTERS[kind]
    if story["private"]:
        label += "  ·  本地审阅"
    if story["partial"]:
        label += "  ·  部分数据"
    t(im, 82, 1006, label, 33, fg, 630)
    t(im, 1838, 1006, f"{i + 1:02} / {len(story['shots']):02}", 30, fg, 210, "right")
    if levels is not None:
        for j, amp in enumerate(levels):
            h = 4 + 20 * float(amp)
            rect(im, 757 + 11 * j, 1006 - h, 6, h * 2, fg, 2)
    rect(im, 1253, 1002, 392 * (i + b / 8) / len(story["shots"]), 8, fg, 4)
    return im, t.labels
