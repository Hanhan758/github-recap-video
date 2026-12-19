"""把经过确认的数据转成确定性镜头计划，不读取网络。"""

import json
import math
import re
from datetime import date, timedelta
from pathlib import Path

FPS = 30
BEATS = 8
MODES = ("board", "graph", "voice", "code", "storage", "words")
METRICS = ("commits", "prs", "issues", "reviews", "created")
SENSITIVE = re.compile(
    r"(?:[a-z]:[\\/]|/(?:home|users)/|https?://|[\w.]+@[\w.-]+\.\w+|"
    r"github_pat_|gh[pousr]_|-----BEGIN |(?:password|secret|token|api.key)\s*[:=])",
    re.IGNORECASE,
)


def text(value, field, limit):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f"{field} 须为 1–{limit} 字符的单行文本")
    if not value.isprintable() or SENSITIVE.search(value):
        raise ValueError(f"{field} 含不可见字符或疑似敏感内容，请先脱敏")
    return value.strip()


def count(value):
    if type(value) is not int or not 0 <= value <= 999999999:
        raise ValueError("统计数须为 0 到 999999999 的整数")
    return value


def array(value):
    if not isinstance(value, list) or not all(isinstance(row, dict) for row in value):
        raise TypeError("此字段须为对象数组")
    return value


def read_json(path):
    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError("JSON 含重复字段")
        return obj

    obj = json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=unique)
    if not isinstance(obj, dict):
        raise TypeError("需要 JSON 对象")
    return obj


def project_rows(rows, visibility):
    seen = set()
    result = []
    for r in array(rows):
        if r.get("visibility") != visibility:
            raise ValueError("每个项目必须明确标记 visibility，私有项目只能单独传入")
        name = text(r["name"], "name", 152)
        repo = text(r.get("repo", name), "repo", 152)
        if visibility == "private" and ("/" in name or "repo" in r):
            raise ValueError("私有清单只填写可显示的别名，请省略 repo")
        if (
            visibility == "public"
            and "repo" in r
            and not re.fullmatch(r"[A-Za-z0-9_-]+/[A-Za-z0-9_.-]+", repo)
        ):
            raise ValueError("repo 必须是 owner/name")
        if repo.casefold() in seen:
            raise ValueError("项目重复。请按完整仓库名去重，先排除镜像与备份")
        seen.add(repo.casefold())
        scene = r.get("scene", "board")
        if scene not in MODES:
            raise ValueError(f"scene 仅支持 {', '.join(MODES)}")
        result.append(
            {
                "name": name,
                "summary": text(r["summary"], "summary", 96),
                "scene": scene,
                "visibility": visibility,
                "repo": repo,
            }
        )
    return result


def frame_at(index, bpm):
    return math.floor(index * FPS * BEATS * 60 / bpm + 0.5)


def short_plan(story):
    shots = story["shots"]
    bpm = story["bpm"]
    return {
        "shots": len(shots),
        "bpm": bpm,
        "seconds": round(len(shots) * BEATS * 60 / bpm, 5),
        "frames": frame_at(len(shots), bpm),
        "private": story["private"],
        "scope": story["note"],
        "timeline": [
            {"first_frame": frame_at(i, bpm), "kind": k, "title": t}
            for i, (k, t, _) in enumerate(shots)
        ],
    }


def streak(days):
    """累计连续活跃日，长度相同时保留最早区间。"""
    best = run = 0
    first = last = ""
    for day, value in sorted(days.items()):
        if not run:
            start = day
        run = run + 1 if value > 0 else 0
        if run > best:
            best, first, last = run, start, day
    return best, first, last


def prepare(report, private=None, bpm=128.0, limit=None):
    if not 90 <= bpm <= 160 or not math.isfinite(bpm):
        raise ValueError("BPM 应在 90–160")
    year = report["year"]
    if type(year) is not int or not 1900 <= year <= 9999:
        raise ValueError("年份无效")
    stop = date.fromisoformat(report["as_of"])
    if stop.year != year:
        raise ValueError("as_of 与 year 不匹配")
    if type(report.get("partial", False)) is not bool:
        raise ValueError("partial 应为布尔值")
    account = text(report["account"], "account", 39)
    if not re.fullmatch(r"[A-Za-z0-9][\w-]*", account, re.ASCII):
        raise ValueError("账号名无效")
    note = text(report.get("calendar_note", "按输入的每日贡献统计"), "calendar_note", 72)
    start = date(year, 1, 1)
    days = {(start + timedelta(days=i)).isoformat(): 0 for i in range((stop - start).days + 1)}
    raw = report["daily"]
    if not isinstance(raw, dict) or not raw or raw.keys() - days.keys():
        raise ValueError("daily 为空或日期超出统计期")
    days.update({key: count(val) for key, val in raw.items()})
    metrics = report.get("metrics", {})
    if not isinstance(metrics, dict) or metrics.keys() - set(METRICS):
        raise ValueError("metrics 含未知字段")
    metrics = {key: count(val) for key, val in metrics.items()}
    if report.get("calendar_kind") == "public_events" and sum(metrics.values()) != sum(
        days.values()
    ):
        raise ValueError("公开活动合计与 daily 总数不符")
    repos = []
    seen = set()
    for row in array(report.get("repositories", [])):
        name = text(row["name"], "repository", 145)
        if row.get("visibility") != "public" or not name.lower().startswith(account.lower() + "/"):
            raise ValueError("repositories 只接受账号名下且显式标记 public 的仓库")
        if not re.fullmatch(r"[\w-]+/[\w.-]+", name, re.ASCII) or name.lower() in seen:
            raise ValueError("仓库全名无效或重复")
        seen.add(name.lower())
        repos.append((name, count(row["stars"]), count(row["forks"])))
    public = project_rows(report.get("projects", []), "public")
    local = project_rows(private["projects"], "private") if private is not None else []
    if {v["repo"].casefold() for v in public} & {v["repo"].casefold() for v in local}:
        raise ValueError("同一项目不能同时出现在公开和私有清单")
    if limit is not None and limit < 1:
        raise ValueError("limit 须为正整数")
    shots = [
        ("intro", text(report.get("title", "项目年报"), "title", 32), None),
        ("summary", "贡献总览", metrics),
        ("months", "逐月贡献", None),
    ]
    if public:
        shots.append(("network", "公开参与项目", public))
    for r in public[:limit]:
        shots.append(("project", r["name"], r))
    if local:
        shots.append(("divider", "私有项目选集", len(local)))
        shots.extend(("project", r["name"], r) for r in local)
    shots.extend([("calendar", "贡献日历", None), ("week", "每周节奏", None)])
    if any(days.values()):
        shots.append(("streak", "最长连续活跃", streak(days)))
    languages = report.get("languages", {})
    if not isinstance(languages, dict):
        raise TypeError("languages 须为对象")
    if languages:
        if len(languages) > 6:
            raise ValueError("languages 最多 6 种，请合并其他语言")
        languages = {text(k, "language", 18): count(v) for k, v in languages.items()}
        if sum(languages.values()) != 100:
            raise ValueError("语言百分比总和须为 100")
        shots.append(
            (
                "languages",
                "语言占比",
                (languages, text(report["language_source"], "language_source", 32)),
            )
        )
    if repos:
        shots.append(("stars", "公开仓库星标", sorted(repos, key=lambda x: -x[1])))
        shots.append(("forks", "公开仓库分叉", sorted(repos, key=lambda x: -x[2])))
    shots.append(("outro", "谢谢每一次同行", len(public)))
    if len(shots) > 90:
        raise ValueError("最多 90 镜，请用 --limit 精选公开项目或缩短私有清单")
    return {
        "starts": [frame_at(i, bpm) for i in range(len(shots))],
        "account": account,
        "date": stop.isoformat(),
        "daily": days,
        "year": year,
        "bpm": bpm,
        "shots": shots,
        "private": bool(local),
        "note": note,
        "partial": report.get("partial", False),
    }
