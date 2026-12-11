"""Первичный (описательный) анализ данных о релизах и пользовательских обращениях.

Проверка статистической значимости здесь намеренно не выполняется —
это задача второго этапа (аналитического модуля).
"""

from __future__ import annotations

import re
import sqlite3
import statistics
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Sequence

from .timeutils import format_ts, parse_ts

VERSION_RE = re.compile(r"(\d+)\.(\d+)(?:\.(\d+))?")


# --- описательная статистика ------------------------------------------------


@dataclass(frozen=True)
class DescriptiveStats:
    n: int
    mean: float
    median: float
    std: float
    minimum: float
    q1: float
    q3: float
    maximum: float


def describe(values: Sequence[float]) -> DescriptiveStats | None:
    data = [float(v) for v in values]
    if not data:
        return None
    if len(data) == 1:
        q1 = q3 = data[0]
        std = 0.0
    else:
        q1, _, q3 = statistics.quantiles(data, n=4, method="inclusive")
        std = statistics.stdev(data)
    return DescriptiveStats(
        n=len(data),
        mean=statistics.fmean(data),
        median=statistics.median(data),
        std=std,
        minimum=min(data),
        q1=q1,
        q3=q3,
        maximum=max(data),
    )


def percentile(values: Sequence[float], p: int) -> float | None:
    data = sorted(float(v) for v in values)
    if not data:
        return None
    if len(data) == 1:
        return data[0]
    return statistics.quantiles(data, n=100, method="inclusive")[p - 1]


def pearson(x: Sequence[float], y: Sequence[float]) -> float | None:
    if len(x) < 3 or len(set(x)) < 2 or len(set(y)) < 2:
        return None
    return statistics.correlation(x, y)


# --- релизы -------------------------------------------------------------------


def parse_version(tag: str) -> tuple[int, int, int] | None:
    match = VERSION_RE.search(tag)
    if not match:
        return None
    major, minor, patch = match.groups()
    return int(major), int(minor), int(patch or 0)


def classify_change(previous: tuple[int, int, int] | None, current: tuple[int, int, int] | None) -> str:
    """Тип релиза по семантическому версионированию относительно предыдущей версии."""
    if previous is None or current is None:
        return "unknown"
    if current[0] != previous[0]:
        return "major"
    if current[1] != previous[1]:
        return "minor"
    return "patch"


@dataclass
class Release:
    tag: str
    published_at: datetime
    prerelease: bool
    version: tuple[int, int, int] | None
    change_type: str = "unknown"


def load_releases(conn: sqlite3.Connection, repo_id: int) -> list[Release]:
    rows = conn.execute(
        """
        SELECT tag_name, published_at, is_prerelease FROM releases
        WHERE repo_id = ? AND is_draft = 0 AND published_at IS NOT NULL
        ORDER BY published_at
        """,
        (repo_id,),
    ).fetchall()
    releases = [
        Release(
            tag=r["tag_name"],
            published_at=parse_ts(r["published_at"]),
            prerelease=bool(r["is_prerelease"]),
            version=parse_version(r["tag_name"]),
        )
        for r in rows
    ]
    # Тип изменения определяется по порядку версий, а не дат: так патчи
    # к старым веткам (бэкпорты) не принимаются за мажорные релизы.
    versioned = sorted(
        (r for r in releases if not r.prerelease and r.version), key=lambda r: r.version
    )
    previous = None
    for release in versioned:
        release.change_type = classify_change(previous, release.version) if previous else "initial"
        previous = release.version
    return releases


# --- окна «до / после» релиза ---------------------------------------------------


@dataclass
class ReleaseWindow:
    release: Release
    before: int
    after: int
    overlaps: bool

    @property
    def diff(self) -> int:
        return self.after - self.before

    @property
    def change_pct(self) -> float | None:
        return (self.after - self.before) / self.before * 100 if self.before else None


@dataclass
class WindowSummary:
    n: int
    before: DescriptiveStats | None
    after: DescriptiveStats | None
    diff: DescriptiveStats | None
    increased: int
    decreased: int
    unchanged: int
    mean_change_pct: float | None


def count_user_issues(conn: sqlite3.Connection, repo_id: int, start: datetime, end: datetime) -> int:
    return conn.execute(
        "SELECT COUNT(*) FROM v_user_issues WHERE repo_id = ? AND created_at >= ? AND created_at < ?",
        (repo_id, format_ts(start), format_ts(end)),
    ).fetchone()[0]


def build_release_windows(
    conn: sqlite3.Connection,
    repo_id: int,
    releases: Sequence[Release],
    window_days: int,
    data_start: datetime,
    data_end: datetime,
) -> list[ReleaseWindow]:
    """Число обращений за window_days дней до и после каждого стабильного релиза.

    Релизы, окно которых выходит за период наблюдения, пропускаются,
    иначе одна из половин окна была бы занижена.
    """
    window = timedelta(days=window_days)
    stable = [r for r in releases if not r.prerelease]
    windows = []
    for i, release in enumerate(stable):
        start, end = release.published_at - window, release.published_at + window
        if start < data_start or end > data_end:
            continue
        neighbours = stable[max(i - 1, 0):i] + stable[i + 1:i + 2]
        overlaps = any(abs(n.published_at - release.published_at) < window for n in neighbours)
        windows.append(
            ReleaseWindow(
                release=release,
                before=count_user_issues(conn, repo_id, start, release.published_at),
                after=count_user_issues(conn, repo_id, release.published_at, end),
                overlaps=overlaps,
            )
        )
    return windows


def summarize_windows(windows: Sequence[ReleaseWindow]) -> WindowSummary:
    pct = [w.change_pct for w in windows if w.change_pct is not None]
    return WindowSummary(
        n=len(windows),
        before=describe([w.before for w in windows]),
        after=describe([w.after for w in windows]),
        diff=describe([w.diff for w in windows]),
        increased=sum(w.diff > 0 for w in windows),
        decreased=sum(w.diff < 0 for w in windows),
        unchanged=sum(w.diff == 0 for w in windows),
        mean_change_pct=statistics.fmean(pct) if pct else None,
    )


# --- временные ряды -----------------------------------------------------------


def month_range(start: datetime, end: datetime) -> list[str]:
    months = []
    year, month = start.year, start.month
    while (year, month) <= (end.year, end.month):
        months.append(f"{year:04d}-{month:02d}")
        month += 1
        if month == 13:
            year, month = year + 1, 1
    return months


# --- итоговый результат ------------------------------------------------------


@dataclass
class AnalysisResult:
    repo: dict
    collected_at: str | None
    collection_status: str | None
    period_start: datetime
    period_end: datetime
    window_days: int

    releases: list[Release]
    user_issues: int
    pull_requests: int
    open_issues: int
    closed_issues: int

    release_interval_stats: DescriptiveStats | None
    release_types: Counter
    yearly: list[tuple[str, int, int, int]]  # год, стабильные релизы, обращения, PR

    months: list[str]
    monthly_issues: list[int]
    monthly_releases: list[int]
    monthly_stats: DescriptiveStats | None
    monthly_correlation: float | None

    resolution_stats: DescriptiveStats | None
    resolution_p90: float | None
    state_reasons: list[tuple[str, int]]
    top_labels: list[tuple[str, int]]
    labeled_share: float
    associations: list[tuple[str, int]]

    windows: list[ReleaseWindow]
    window_summary: WindowSummary
    window_summary_isolated: WindowSummary
    window_summary_by_type: dict[str, WindowSummary]

    data_quality: dict[str, int] = field(default_factory=dict)

    @property
    def stable_releases(self) -> list[Release]:
        return [r for r in self.releases if not r.prerelease]


class NoDataError(RuntimeError):
    pass


def run_analysis(conn: sqlite3.Connection, repo_full_name: str, window_days: int) -> AnalysisResult:
    repo_row = conn.execute(
        "SELECT * FROM repositories WHERE full_name = ?", (repo_full_name,)
    ).fetchone()
    if repo_row is None:
        raise NoDataError(f"В базе нет данных по репозиторию {repo_full_name}. Сначала выполните сбор.")
    repo_id = repo_row["id"]

    totals = conn.execute(
        """
        SELECT
            COALESCE(SUM(is_pull_request = 0), 0)                    AS user_issues,
            COALESCE(SUM(is_pull_request = 1), 0)                    AS pull_requests,
            COALESCE(SUM(is_pull_request = 0 AND state = 'open'), 0)   AS open_issues,
            COALESCE(SUM(is_pull_request = 0 AND state = 'closed'), 0) AS closed_issues,
            MIN(created_at) AS first_created,
            MAX(created_at) AS last_created
        FROM issues WHERE repo_id = ?
        """,
        (repo_id,),
    ).fetchone()
    if not totals["user_issues"]:
        raise NoDataError(f"В базе нет обращений по репозиторию {repo_full_name}.")

    period_start = parse_ts(totals["first_created"])
    period_end = parse_ts(totals["last_created"])
    releases = load_releases(conn, repo_id)
    stable = [r for r in releases if not r.prerelease]

    intervals = [
        (b.published_at - a.published_at).total_seconds() / 86400 for a, b in zip(stable, stable[1:])
    ]

    yearly_rows = conn.execute(
        """
        SELECT substr(created_at, 1, 4) AS year,
               SUM(is_pull_request = 0) AS issues,
               SUM(is_pull_request = 1) AS prs
        FROM issues WHERE repo_id = ? GROUP BY year ORDER BY year
        """,
        (repo_id,),
    ).fetchall()
    releases_per_year = Counter(r.published_at.strftime("%Y") for r in stable)
    years = sorted({row["year"] for row in yearly_rows} | set(releases_per_year))
    by_year = {row["year"]: row for row in yearly_rows}
    yearly = [
        (
            y,
            releases_per_year.get(y, 0),
            by_year[y]["issues"] if y in by_year else 0,
            by_year[y]["prs"] if y in by_year else 0,
        )
        for y in years
    ]

    months = month_range(period_start, period_end)
    issues_per_month = dict(
        conn.execute(
            """
            SELECT substr(created_at, 1, 7), COUNT(*) FROM v_user_issues
            WHERE repo_id = ? GROUP BY 1
            """,
            (repo_id,),
        ).fetchall()
    )
    releases_per_month = Counter(r.published_at.strftime("%Y-%m") for r in stable)
    monthly_issues = [issues_per_month.get(m, 0) for m in months]
    monthly_releases = [releases_per_month.get(m, 0) for m in months]

    resolution_days = [
        row[0]
        for row in conn.execute(
            """
            SELECT julianday(closed_at) - julianday(created_at) FROM v_user_issues
            WHERE repo_id = ? AND state = 'closed' AND closed_at IS NOT NULL
              AND closed_at >= created_at
            """,
            (repo_id,),
        )
    ]
    state_reasons = [
        (row[0] or "не указана", row[1])
        for row in conn.execute(
            """
            SELECT state_reason, COUNT(*) FROM v_user_issues
            WHERE repo_id = ? AND state = 'closed' GROUP BY 1 ORDER BY 2 DESC
            """,
            (repo_id,),
        )
    ]
    top_labels = [
        tuple(row)
        for row in conn.execute(
            """
            SELECT l.name, COUNT(*) FROM issue_labels il
            JOIN labels l ON l.id = il.label_id
            JOIN v_user_issues i ON i.id = il.issue_id
            WHERE i.repo_id = ? GROUP BY l.name ORDER BY 2 DESC, 1 LIMIT 10
            """,
            (repo_id,),
        )
    ]
    labeled = conn.execute(
        """
        SELECT COUNT(DISTINCT il.issue_id) FROM issue_labels il
        JOIN v_user_issues i ON i.id = il.issue_id WHERE i.repo_id = ?
        """,
        (repo_id,),
    ).fetchone()[0]
    associations = [
        (row[0] or "не указано", row[1])
        for row in conn.execute(
            """
            SELECT author_association, COUNT(*) FROM v_user_issues
            WHERE repo_id = ? GROUP BY 1 ORDER BY 2 DESC
            """,
            (repo_id,),
        )
    ]

    windows = build_release_windows(conn, repo_id, releases, window_days, period_start, period_end)
    types_order = ["major", "minor", "patch", "initial", "unknown"]
    by_type = {
        t: summarize_windows([w for w in windows if w.release.change_type == t])
        for t in types_order
        if any(w.release.change_type == t for w in windows)
    }

    last_run = conn.execute(
        """
        SELECT finished_at, status FROM collection_runs
        WHERE repo_full_name = ? COLLATE NOCASE AND status IN ('success', 'partial')
        ORDER BY id DESC LIMIT 1
        """,
        (repo_row["full_name"],),
    ).fetchone()

    return AnalysisResult(
        repo=dict(repo_row),
        collected_at=last_run["finished_at"] if last_run else repo_row["fetched_at"],
        collection_status=last_run["status"] if last_run else None,
        period_start=period_start,
        period_end=period_end,
        window_days=window_days,
        releases=releases,
        user_issues=totals["user_issues"],
        pull_requests=totals["pull_requests"],
        open_issues=totals["open_issues"],
        closed_issues=totals["closed_issues"],
        release_interval_stats=describe(intervals),
        release_types=Counter(r.change_type for r in stable),
        yearly=yearly,
        months=months,
        monthly_issues=monthly_issues,
        monthly_releases=monthly_releases,
        monthly_stats=describe(monthly_issues),
        monthly_correlation=pearson(monthly_releases, monthly_issues),
        resolution_stats=describe(resolution_days),
        resolution_p90=percentile(resolution_days, 90),
        state_reasons=state_reasons,
        top_labels=top_labels,
        labeled_share=labeled / totals["user_issues"],
        associations=associations,
        windows=windows,
        window_summary=summarize_windows(windows),
        window_summary_isolated=summarize_windows([w for w in windows if not w.overlaps]),
        window_summary_by_type=by_type,
        data_quality=_data_quality(conn, repo_id, releases),
    )


def _data_quality(conn: sqlite3.Connection, repo_id: int, releases: Sequence[Release]) -> dict[str, int]:
    def scalar(sql: str) -> int:
        return conn.execute(sql, (repo_id,)).fetchone()[0]

    return {
        "Закрытые обращения без даты закрытия": scalar(
            "SELECT COUNT(*) FROM issues WHERE repo_id = ? AND state = 'closed' AND closed_at IS NULL"
        ),
        "Обращения с датой закрытия раньше даты создания": scalar(
            "SELECT COUNT(*) FROM issues WHERE repo_id = ? AND closed_at < created_at"
        ),
        "Обращения без автора (удалённые аккаунты)": scalar(
            "SELECT COUNT(*) FROM issues WHERE repo_id = ? AND author_login IS NULL"
        ),
        "Черновики релизов / релизы без даты публикации": scalar(
            "SELECT COUNT(*) FROM releases WHERE repo_id = ? AND (is_draft = 1 OR published_at IS NULL)"
        ),
        "Релизы с тегом, не соответствующим SemVer": sum(r.version is None for r in releases),
        "Pre-release версии (исключены из анализа окон)": sum(r.prerelease for r in releases),
    }
