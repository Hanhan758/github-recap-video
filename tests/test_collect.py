"""全部使用模拟响应，无需 gh、GitHub 账号或网络。"""

import io
import json
import subprocess
import sys
import unittest
from contextlib import redirect_stderr
from datetime import date
from pathlib import Path
from unittest.mock import Mock, mock_open, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/github-recap-video/scripts"))
import collect

END = date(2024, 1, 2)
CLI = ["--user", "demo", "--year", "2024", "--as-of", str(END), "--out", "example.json"]


def repo(name, **extra):
    return {
        "nameWithOwner": name,
        "visibility": "PUBLIC",
        "isPrivate": False,
        "stargazerCount": 2,
        "forkCount": 1,
        **extra,
    }


def page(*nodes, cursor=None):
    return {"nodes": nodes, "pageInfo": {"hasNextPage": bool(cursor), "endCursor": cursor}}


def event(day=1, **extra):
    return {"occurredAt": f"2024-01-{day:02}T12:00:00Z", "isRestricted": False, **extra}


def commits(*groups, total=None):
    return {
        "totalRepositoriesWithContributedCommits": len(groups) if total is None else total,
        "commitContributionsByRepository": [
            {"repository": r, "contributions": p} for r, p in groups
        ],
    }


def answer(**fields):
    return Mock(stdout=json.dumps({"data": {"user": {"login": "Demo", **fields}}}).encode())


def activity(data):
    return answer(contributionsCollection=data)


def events(*nodes, cursor=None):
    return activity({"rows": page(*nodes, cursor=cursor)})


class TestCollect(unittest.TestCase):
    @patch.object(collect.subprocess, "run")
    def test_public_only_pagination_and_distinct_projects(self, run):
        own = repo("Demo/lib", description="https://invalid.example/?key=private-text")
        external = repo("other/lib")
        private = repo("demo/hidden", isPrivate=True, visibility="PRIVATE")
        unknown = repo("demo/unclear", visibility=None)
        pr = event(item={"id": "pr", "repository": external})
        run.side_effect = [
            answer(rows=page(own, external, private, unknown, cursor="next-repo")),
            answer(rows=page(own, repo("demo/idle"), repo("demo/lib?key=private-text"))),
            activity(
                commits(
                    (
                        own,
                        page(
                            event(commitCount=4), event(commitCount=4), event(day=3, commitCount=9)
                        ),
                    ),
                    (external, page(event(day=2, commitCount=2))),
                    (private, page(event(commitCount=100))),
                    (unknown, page(event(commitCount=100))),
                )
            ),
            events(pr, cursor="next-pr"),
            events(pr, event(isRestricted=True, item={"id": "blocked", "repository": own})),
            events(event(item={"id": "issue", "repository": repo("OTHER/lib")}), None),
            events(event(day=2, item={"id": "pr", "repository": external})),
            events(event(item=own), event(item=private), event(item=unknown)),
        ]
        data = collect.collect("demo", 2024, END)
        self.assertEqual(
            data["metrics"], {"commits": 6, "prs": 1, "issues": 1, "reviews": 1, "created": 1}
        )
        self.assertEqual(data["daily"], {"2024-01-01": 7, "2024-01-02": 3})
        self.assertEqual(
            data["repositories"],
            [
                {"name": "demo/idle", "visibility": "public", "stars": 2, "forks": 1},
                {"name": "Demo/lib", "visibility": "public", "stars": 2, "forks": 1},
            ],
        )
        self.assertCountEqual([p["repo"] for p in data["projects"]], ["Demo/lib", "other/lib"])
        self.assertNotIn("partial", data)
        self.assertNotRegex(json.dumps(data), r"private-text|hidden|unclear|blocked")
        requests = [json.loads(call.kwargs["input"]) for call in run.call_args_list]
        self.assertEqual(requests[1]["variables"]["cursor"], "next-repo")
        self.assertEqual(requests[4]["variables"]["cursor"], "next-pr")
        self.assertIn("ownerAffiliations: [OWNER]", requests[0]["query"])
        self.assertIn("visibility: PUBLIC", requests[0]["query"])
        for request in requests:
            self.assertTrue(request["query"].strip().startswith("query("))
            self.assertNotRegex(request["query"], r"description|contributionCalendar|url|body")

    @patch.object(collect.subprocess, "run")
    def test_utc_boundaries_and_unknown_visibility(self, run):
        r = repo("dev-team/view")
        run.side_effect = [
            answer(
                rows=page(
                    {"nameWithOwner": "demo/missing"}, repo("demo/internal", visibility="INTERNAL")
                )
            ),
            activity(
                commits(
                    (
                        r,
                        page(
                            event(occurredAt="2024-01-01T00:01:00+08:00", commitCount=50),
                            event(occurredAt="2023-12-31T23:01:00-05:00", commitCount=2),
                            event(occurredAt="2024-01-02T23:01:00-05:00", commitCount=50),
                            event(day=2, commitCount=50, isRestricted=None),
                            None,
                        ),
                    )
                )
            ),
            events(event(item={"repository": r})),
            events(event(item={"id": "issue", "repository": repo("dev/hidden", isPrivate=None)})),
            events(),
            events(),
        ]
        data = collect.collect("demo", 2024, END)
        self.assertEqual(data["daily"], {"2024-01-01": 2, "2024-01-02": 0})
        self.assertEqual(data["repositories"], [])
        self.assertEqual([p["repo"] for p in data["projects"]], ["dev-team/view"])
        self.assertTrue(data["partial"])

    @patch.object(collect.subprocess, "run")
    def test_split_commits_and_mark_incomplete_results(self, run):
        r = repo("other/work")
        run.side_effect = [
            answer(rows=page()),
            activity(commits((r, page(event(commitCount=999), cursor="more")))),
            activity(commits((r, page(event(commitCount=3))))),
            activity(commits((r, page(event(day=2, commitCount=6))), total=2)),
            events(),
            events(),
            events(),
            events(),
        ]
        data = collect.collect("demo", 2024, END)
        self.assertEqual(data["metrics"]["commits"], 9)
        self.assertTrue(data["partial"])
        self.assertIn("不完整", data["calendar_note"])
        ranges = [json.loads(c.kwargs["input"])["variables"] for c in run.call_args_list]
        self.assertEqual(ranges[2]["end"], "2024-01-01T23:59:59Z")
        self.assertEqual(ranges[3]["start"], "2024-01-02T00:00:00Z")

    @patch.object(collect.subprocess, "run")
    def test_cli_uses_exclusive_output_and_reports_calendar_scope(self, run):
        run.side_effect = [
            answer(rows=page()),
            activity(commits()),
            events(),
            events(),
            events(),
            events(),
        ]
        stderr = io.StringIO()
        with (
            patch.object(Path, "exists", return_value=False),
            patch.object(Path, "is_symlink", return_value=False),
            patch.object(Path, "open", mock_open()) as write,
            redirect_stderr(stderr),
        ):
            collect.main(CLI)
        write.assert_called_once_with("x", encoding="utf-8")
        data = json.loads("".join(c.args[0] for c in write.return_value.write.call_args_list))
        self.assertEqual(data["calendar_kind"], "public_events")
        self.assertIn(data["calendar_note"], stderr.getvalue())
        self.assertEqual(data["projects"], [])

    @patch.object(collect.subprocess, "run")
    def test_no_output_after_failure_or_repeated_cursor(self, run):
        repeated = answer(rows=page(cursor="again"))
        for replies in (
            [subprocess.TimeoutExpired("gh", 60)],
            [Mock(stdout=b'{"errors":[{"message":"sensitive"}]}')],
            [Mock(stdout=b"sensitive")],
            [repeated, repeated],
        ):
            run.side_effect = replies
            stderr = io.StringIO()
            with (
                patch.object(Path, "exists", return_value=False),
                patch.object(Path, "open") as write,
                redirect_stderr(stderr),
                self.assertRaises(SystemExit),
            ):
                collect.main(CLI)
            write.assert_not_called()
            self.assertNotIn("sensitive", stderr.getvalue())

    @patch.object(collect.subprocess, "run")
    def test_invalid_input_and_overwrite_rejected_before_network(self, run):
        for user, year, end in [
            ("demo", 9999, None),
            ("demo", 2023, END),
            ("bad?key=value", 2024, END),
            ("ghp_example", 2024, END),
        ]:
            with self.assertRaises(ValueError):
                collect.collect(user, year, end)
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            collect.main(CLI[:-1] + [__file__])
        for login in ["a", "a" * 39, "a-1-b", "dev-team_acme"]:
            self.assertTrue(collect.valid_login(login))
        for login in ["a" * 40, "-demo", "demo-", "foo--bar", "a/b", "a_b", "data@example.org"]:
            self.assertFalse(collect.valid_login(login))
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
