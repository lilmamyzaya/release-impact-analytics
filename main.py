"""Точка входа: сбор данных из GitHub API в SQLite и построение отчёта.

Примеры:
    python main.py                          # сбор + анализ для репозитория по умолчанию
    python main.py collect --repo pallets/flask
    python main.py analyze --repo pallets/flask --window 7
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from release_analytics import config
from release_analytics.analysis import NoDataError, run_analysis
from release_analytics.collector import collect_repository
from release_analytics.database import Database
from release_analytics.github_client import GitHubAPIError, GitHubClient
from release_analytics.report import render_report, write_report

log = logging.getLogger("release_analytics")


def cmd_collect(args: argparse.Namespace, db: Database) -> bool:
    token = config.github_token()
    if not token:
        log.warning(
            "Токен GitHub не найден (GITHUB_TOKEN или `gh auth login`): лимит API — 60 запросов в час, "
            "для крупного репозитория сбор займёт много часов"
        )
    client = GitHubClient(token=token, max_wait_seconds=args.max_wait)
    try:
        result = collect_repository(client, db, args.repo, max_pages=args.max_pages)
    except GitHubAPIError as exc:
        log.error("Сбор данных прерван: %s", exc)
        return False
    log.info(
        "Сбор завершён (%s): релизов %d, обращений %d, PR %d, запросов к API %d",
        result.status, result.releases, result.issues, result.pull_requests, result.requests_made,
    )
    return True


def cmd_analyze(args: argparse.Namespace, db: Database) -> bool:
    try:
        result = run_analysis(db.conn, args.repo, args.window)
    except NoDataError as exc:
        log.error("%s", exc)
        return False

    figures = []
    if not args.no_plots:
        from release_analytics.visualization import build_figures

        figures = build_figures(result, args.figures)

    path = write_report(render_report(result, figures), args.output)
    log.info("Отчёт сохранён: %s", path.resolve())
    for figure in figures:
        log.info("График: %s", figure.resolve())
    return True


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--repo", default=config.DEFAULT_REPO,
                        help=f"репозиторий owner/name (по умолчанию {config.DEFAULT_REPO})")
    common.add_argument("--db", type=Path, default=config.DEFAULT_DB_PATH, help="путь к файлу SQLite")

    collect = argparse.ArgumentParser(add_help=False)
    collect.add_argument("--max-pages", type=int, default=None,
                         help="ограничение числа страниц обращений за один запуск")
    collect.add_argument("--max-wait", type=float, default=0,
                         help="сколько секунд можно ждать сброса лимита API (0 — не ждать)")

    analyze = argparse.ArgumentParser(add_help=False)
    analyze.add_argument("--window", type=int, default=config.DEFAULT_WINDOW_DAYS,
                         help="ширина окна до/после релиза, дней")
    analyze.add_argument("--output", type=Path, default=config.DEFAULT_REPORT_PATH, help="путь к txt-отчёту")
    analyze.add_argument("--figures", type=Path, default=config.DEFAULT_FIGURES_DIR, help="папка для графиков")
    analyze.add_argument("--no-plots", action="store_true", help="не строить графики")

    parser = argparse.ArgumentParser(
        description="Сбор и первичный анализ данных о релизах и пользовательских обращениях (GitHub)."
    )
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("collect", parents=[common, collect], help="загрузить данные из GitHub API в базу")
    sub.add_parser("analyze", parents=[common, analyze], help="построить отчёт по данным из базы")
    sub.add_parser("run", parents=[common, collect, analyze], help="сбор и анализ (по умолчанию)")
    return parser


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command is None:
        args = parser.parse_args(["run", *(argv if argv is not None else sys.argv[1:])])

    with Database(args.db) as db:
        log.info("База данных: %s", Path(args.db).resolve())
        if args.command == "collect":
            return 0 if cmd_collect(args, db) else 1
        if args.command == "analyze":
            return 0 if cmd_analyze(args, db) else 1

        collected = cmd_collect(args, db)
        if not collected and db.get_repository(args.repo) is None:
            return 1
        if not collected:
            log.warning("Анализ строится по ранее сохранённым в базе данным")
        return 0 if cmd_analyze(args, db) else 1


if __name__ == "__main__":
    sys.exit(main())
