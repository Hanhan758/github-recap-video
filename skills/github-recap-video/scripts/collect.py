#!/usr/bin/env python3
"""用已登录的 gh 只读采集 GitHub.com 公开贡献。仅依赖 Python 标准库。"""

import argparse
import json
import re
import subprocess
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

# 个人账号可含单个连字符。GitHub.com 的企业托管账号还可带短码后缀。
LOGIN = re.compile(r"[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*(?:_[A-Za-z0-9]{3,8})?")
TOKEN = re.compile(r"gh[pousr]_|github_pat_", re.IGNORECASE)
LABELS = {"commits": "提交", "prs": "PR", "issues": "Issue", "reviews": "评审", "created": "建库"}
EVENTS = {
    "prs": ("pullRequestContributions", "pullRequest"),
    "issues": ("issueContributions", "issue"),
    "reviews": ("pullRequestReviewContributions", "pullRequest"),
    "created": ("repositoryContributions", "repository"),
}
REPO = "nameWithOwner visibility isPrivate"
WINDOW = "contributionsCollection(from: $start, to: $end)"
COMMITS = """
query($login: String!, $start: DateTime!, $end: DateTime!) {
  user(login: $login) {
    login
    contributionsCollection(from: $start, to: $end) {
      totalRepositoriesWithContributedCommits
      commitContributionsByRepository(maxRepositories: 100) {
        repository { nameWithOwner visibility isPrivate }
        contributions(first: 100) {
          nodes { occurredAt isRestricted commitCount }
          pageInfo { hasNextPage }
        }
      }
    }
  }
}
"""


def query(login, document, **variables):
    # 仅走标准输入。禁止将可能含私有内容的 API 响应或 gh 诊断信息输出到日志。
    payload = {"query": document, "variables": {"login": login, **variables}}
    result = subprocess.run(
        ["gh", "api", "graphql", "--hostname", "github.com", "--input", "-"],
        input=json.dumps(payload).encode(),
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        check=True,
        timeout=60,
    )
    response = json.loads(result.stdout)
    if response.get("errors") or response["data"]["user"]["login"].lower() != login.lower():
        raise ValueError
    return response["data"]["user"]


def window(start, end):
    return {"start": f"{start}T00:00:00Z", "end": f"{end}T23:59:59Z"}


def pages(login, kind, **dates):
    args = "$login: String!, $cursor: String"
    if kind == "repositories":
        field = "repositories(visibility: PUBLIC, ownerAffiliations: [OWNER], "
        fields = REPO + " stargazerCount forkCount"
    else:
        args += ", $start: DateTime!, $end: DateTime!"
        connection, item = EVENTS[kind]
        field = connection + "("
        info = REPO if kind == "created" else f"id repository {{ {REPO} }}"
        fields = f"occurredAt isRestricted item: {item} {{ {info} }}"
    rows = f"""rows: {field}first: 100, after: $cursor) {{
      nodes {{ {fields} }}
      pageInfo {{ hasNextPage endCursor }}
    }}"""
    body = f"{WINDOW} {{ {rows} }}" if dates else rows
    document = f"query({args}) {{ user(login: $login) {{ login {body} }} }}"
    cursor = None
    visited = set()
    while True:
        user = query(login, document, cursor=cursor, **dates)
        page = (user["contributionsCollection"] if dates else user)["rows"]
        yield from page["nodes"]
        info = page["pageInfo"]
        if info["hasNextPage"] is False:
            return
        cursor = info["endCursor"]
        if info["hasNextPage"] is not True or not cursor or cursor in visited:
            raise ValueError
        visited.add(cursor)


def count(value):
    if type(value) is not int or value < 0:
        raise ValueError
    return value


def valid_login(login):
    return len(login) <= 39 and LOGIN.fullmatch(login) and not TOKEN.search(login)


def public_name(repo):
    if not repo or repo.get("visibility") != "PUBLIC" or repo.get("isPrivate") is not False:
        return None
    name = repo.get("nameWithOwner") or ""
    owner, _, slug = name.partition("/")
    if (
        valid_login(owner)
        and re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", slug)
        and not TOKEN.search(slug)
    ):
        return name
    return None


def collect(login, year, as_of=None):
    today = datetime.now(timezone.utc).date()
    start = date(year, 1, 1)
    end = as_of or min(today, date(year, 12, 31))
    if not valid_login(login):
        raise ValueError("请输入有效的 GitHub 用户名。")
    if not start <= end <= today or end.year != year:
        raise ValueError("截止日须在指定年份内，且不晚于今天（UTC）。")

    owned = {}
    for repo in pages(login, "repositories"):
        name = public_name(repo)
        if name and name.split("/")[0].lower() == login.lower():
            owned[name.lower()] = {
                "name": name,
                "visibility": "public",
                "stars": count(repo["stargazerCount"]),
                "forks": count(repo["forkCount"]),
            }

    daily = {(start + timedelta(days=i)).isoformat(): 0 for i in range((end - start).days + 1)}
    metrics = dict.fromkeys(LABELS, 0)
    activity = defaultdict(Counter)
    names = {}
    seen = set()
    partial = False

    def record(kind, event, repo):
        nonlocal partial
        name = public_name(repo)
        if not name or not event or event.get("isRestricted") is not False:
            return
        key = name.lower()
        timestamp = datetime.fromisoformat(event["occurredAt"].replace("Z", "+00:00"))
        if timestamp.tzinfo is None:
            raise ValueError
        day = timestamp.astimezone(timezone.utc).date().isoformat()
        if day not in daily:
            return
        # 同一仓库每天只有一条提交汇总。评审按 GitHub 返回的每个 PR 的最近一次计算。
        if kind == "commits":
            identity, amount = (key, day), count(event["commitCount"])
        else:
            identity, amount = (key if kind == "created" else event["item"].get("id")), 1
        if not identity:
            partial = True
            return
        if not amount or (kind, identity) in seen:
            return
        seen.add((kind, identity))
        names.setdefault(key, name)
        activity[key][kind] += amount
        metrics[kind] += amount
        daily[day] += amount

    def commits(first, last):
        nonlocal partial
        data = query(login, COMMITS, **window(first, last))["contributionsCollection"]
        groups = data["commitContributionsByRepository"]
        total = count(data["totalRepositoriesWithContributedCommits"])
        # 分仓列表没有游标。按完整 UTC 日切分，父区间数据不再计入。
        overflow = any(g["contributions"]["pageInfo"]["hasNextPage"] for g in groups)
        if (overflow or (len(groups) >= 100 and total > len(groups))) and first < last:
            mid = first + (last - first) // 2
            commits(first, mid)
            commits(mid + timedelta(days=1), last)
            return
        partial |= overflow or total > len(groups)
        for group in groups:
            for event in group["contributions"]["nodes"]:
                record("commits", event, group["repository"])

    commits(start, end)
    for kind in EVENTS:
        for event in pages(login, kind, **window(start, end)):
            item = event.get("item") if event else None
            if item:
                record(kind, event, item if kind == "created" else item.get("repository"))

    projects = []
    for key in sorted(activity, key=lambda k: (-sum(activity[k].values()), k)):
        summary = " · ".join(
            f"{label} {activity[key][k]}" for k, label in LABELS.items() if activity[key][k]
        )
        projects.append(
            {
                "name": names[key],
                "repo": names[key],
                "summary": summary,
                "visibility": "public",
                "scene": "board",
            }
        )
    note = "按 GitHub 公开贡献重建，可能少于个人主页。"
    report = {
        "year": year,
        "as_of": end.isoformat(),
        "account": login,
        "title": "项目年报",
        "daily": daily,
        "calendar_kind": "public_events",
        "calendar_note": note,
        "metrics": metrics,
        "repositories": [owned[k] for k in sorted(owned)],
        "projects": projects,
    }
    if partial:
        report.update(partial=True, calendar_note=note + "接口返回不完整，仅统计可核验部分。")
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--user", required=True, help="GitHub.com 用户名，不含 @")
    parser.add_argument("--year", required=True, metavar="YYYY")
    parser.add_argument(
        "--as-of", metavar="YYYY-MM-DD", help="含当日，默认取指定年末与 UTC 今天中较早者"
    )
    parser.add_argument("--out", required=True, type=Path, help="新建 UTF-8 JSON 文件，拒绝覆盖")
    args = parser.parse_args(argv)
    if not re.fullmatch(r"[0-9]{4}", args.year):
        parser.error("年份须为四位数字。")
    if args.as_of is not None and not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", args.as_of):
        parser.error("截止日请使用 YYYY-MM-DD 格式。")
    if args.out.exists() or args.out.is_symlink():
        parser.error("输出文件已存在，拒绝覆盖。")
    try:
        end = date.fromisoformat(args.as_of) if args.as_of else None
        report = collect(args.user, int(args.year), end)
    except FileNotFoundError:
        parser.error("找不到 gh。请安装 GitHub CLI 并登录 GitHub.com。")
    except subprocess.TimeoutExpired:
        parser.error("GitHub 请求超时，请检查网络后重试。")
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError, AttributeError):
        parser.error("采集失败。请检查账号、年份、截止日（UTC）、gh 登录状态及网络。")
    try:
        with args.out.open("x", encoding="utf-8") as output:
            json.dump(report, output, ensure_ascii=False, indent=2)
            output.write("\n")
    except OSError:
        parser.error("无法新建或写入输出文件，请检查目标目录和文件名。")
    print(report["calendar_note"], file=sys.stderr)


if __name__ == "__main__":
    main()
