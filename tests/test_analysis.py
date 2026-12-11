import unittest
from datetime import datetime, timedelta, timezone

from release_analytics.analysis import (
    classify_change,
    describe,
    parse_version,
    run_analysis,
)
from release_analytics.database import Database
from release_analytics.report import render_report
from release_analytics.timeutils import format_ts

BASE = datetime(2024, 1, 1, tzinfo=timezone.utc)


def ts(days: float) -> str:
    return format_ts(BASE + timedelta(days=days))


def release(id_, tag, day, prerelease=False):
    return {"id": id_, "tag_name": tag, "draft": False, "prerelease": prerelease,
            "created_at": ts(day), "published_at": ts(day), "body": "notes"}


def issue(id_, created_day, closed_day=None, pr=False, labels=()):
    item = {
        "id": id_, "number": id_, "title": f"issue {id_}",
        "state": "closed" if closed_day is not None else "open",
        "state_reason": "completed" if closed_day is not None and not pr else None,
        "user": {"login": "user"}, "author_association": "NONE", "comments": 0,
        "created_at": ts(created_day), "updated_at": ts(closed_day or created_day),
        "closed_at": ts(closed_day) if closed_day is not None else None,
        "labels": [{"id": 100 + i, "name": n, "color": "fff"} for i, n in enumerate(labels)],
    }
    if pr:
        item["pull_request"] = {"url": "..."}
    return item


class HelpersTest(unittest.TestCase):
    def test_describe(self):
        s = describe([1, 2, 3, 4, 5])
        self.assertEqual(s.n, 5)
        self.assertAlmostEqual(s.mean, 3)
        self.assertAlmostEqual(s.median, 3)
        self.assertAlmostEqual(s.q1, 2)
        self.assertAlmostEqual(s.q3, 4)
        self.assertIsNone(describe([]))

    def test_versions(self):
        self.assertEqual(parse_version("v1.2.3"), (1, 2, 3))
        self.assertEqual(parse_version("0.28"), (0, 28, 0))
        self.assertIsNone(parse_version("nightly"))
        self.assertEqual(classify_change((1, 2, 3), (2, 0, 0)), "major")
        self.assertEqual(classify_change((1, 2, 3), (1, 3, 0)), "minor")
        self.assertEqual(classify_change((1, 2, 3), (1, 2, 4)), "patch")


class AnalysisTest(unittest.TestCase):
    def setUp(self):
        self.db = Database(":memory:")
        self.db.upsert_repository({"id": 1, "full_name": "demo/repo", "created_at": ts(0)})
        self.db.upsert_releases(1, [
            release(10, "v1.0.0", 30),
            release(11, "v1.1.0", 60),
            release(12, "v1.1.1-rc1", 65, prerelease=True),
            release(13, "v1.1.1", 90),
        ])
        issues = [issue(1, 0, closed_day=2)]                       # граница периода
        issues += [issue(2, 25, labels=["bug"]), issue(3, 31, closed_day=41)]  # вокруг v1.0.0
        issues += [issue(4, 55), issue(5, 61), issue(6, 62, labels=["bug"])]   # вокруг v1.1.0
        issues += [issue(7, 91), issue(8, 92, pr=True)]            # вокруг v1.1.1
        issues += [issue(9, 120)]                                  # граница периода
        self.db.upsert_issues(1, issues)

    def tearDown(self):
        self.db.close()

    def test_windows_and_totals(self):
        result = run_analysis(self.db.conn, "demo/repo", window_days=14)
        self.assertEqual(result.user_issues, 8)
        self.assertEqual(result.pull_requests, 1)
        self.assertEqual(len(result.stable_releases), 3)

        counts = {w.release.tag: (w.before, w.after) for w in result.windows}
        self.assertEqual(counts, {"v1.0.0": (1, 1), "v1.1.0": (1, 2), "v1.1.1": (0, 1)})
        self.assertEqual(result.window_summary.increased, 2)
        self.assertEqual(result.window_summary.unchanged, 1)

        types = {r.tag: r.change_type for r in result.stable_releases}
        self.assertEqual(types, {"v1.0.0": "initial", "v1.1.0": "minor", "v1.1.1": "patch"})
        self.assertEqual(dict(result.top_labels), {"bug": 2})

    def test_upsert_is_idempotent(self):
        self.db.upsert_issues(1, [issue(3, 31, closed_day=41)])
        result = run_analysis(self.db.conn, "demo/repo", window_days=14)
        self.assertEqual(result.user_issues, 8)

    def test_report_renders(self):
        result = run_analysis(self.db.conn, "demo/repo", window_days=14)
        text = render_report(result)
        self.assertIn("demo/repo", text)
        self.assertIn("ВЫВОДЫ", text)


if __name__ == "__main__":
    unittest.main()
