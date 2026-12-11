"""Построение графиков по результатам первичного анализа (PNG)."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402

from .analysis import AnalysisResult  # noqa: E402


def build_figures(result: AnalysisResult, out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = [
        _monthly_activity(result, out_dir / "monthly_activity.png"),
        _release_intervals(result, out_dir / "release_intervals.png"),
        _release_windows(result, out_dir / "release_windows.png"),
    ]
    return [p for p in paths if p is not None]


def _monthly_activity(result: AnalysisResult, path: Path) -> Path:
    months = [datetime.strptime(m, "%Y-%m") for m in result.months]
    fig, ax = plt.subplots(figsize=(12, 5))
    ax.bar(months, result.monthly_issues, width=25, color="#4C72B0", label="Новые обращения")
    for i, release in enumerate(result.stable_releases):
        ax.axvline(release.published_at, color="#DD8452", alpha=0.35, linewidth=0.8,
                   label="Стабильный релиз" if i == 0 else None)
    ax.set_title(f"{result.repo['full_name']}: обращения по месяцам и релизы")
    ax.set_ylabel("Обращений в месяц")
    ax.xaxis.set_major_locator(mdates.YearLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.legend()
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)
    return path


def _release_intervals(result: AnalysisResult, path: Path) -> Path | None:
    stable = result.stable_releases
    intervals = [(b.published_at - a.published_at).days for a, b in zip(stable, stable[1:])]
    if not intervals:
        return None
    fig, ax = plt.subplots(figsize=(8, 5))
    ax.hist(intervals, bins=min(20, len(intervals)), color="#55A868", edgecolor="white")
    ax.axvline(result.release_interval_stats.median, color="black", linestyle="--",
               label=f"Медиана = {result.release_interval_stats.median:.0f} дн.")
    ax.set_title("Распределение интервалов между стабильными релизами")
    ax.set_xlabel("Дней между релизами")
    ax.set_ylabel("Количество")
    ax.legend()
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)
    return path


def _release_windows(result: AnalysisResult, path: Path) -> Path | None:
    windows = result.windows[-25:]
    if not windows:
        return None
    x = range(len(windows))
    fig, ax = plt.subplots(figsize=(12, 5))
    ax.bar([i - 0.2 for i in x], [w.before for w in windows], width=0.4, label="До релиза", color="#4C72B0")
    ax.bar([i + 0.2 for i in x], [w.after for w in windows], width=0.4, label="После релиза", color="#C44E52")
    ax.set_xticks(list(x), [w.release.tag for w in windows], rotation=60, ha="right")
    ax.set_title(f"Обращения за {result.window_days} дн. до и после релиза (последние {len(windows)})")
    ax.set_ylabel("Обращений")
    ax.legend()
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)
    return path
