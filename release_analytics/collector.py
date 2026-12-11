"""Сбор данных из GitHub API в локальную базу."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from .database import Database
from .github_client import GitHubAPIError, GitHubClient, RateLimitExceeded

log = logging.getLogger(__name__)


@dataclass
class CollectionResult:
    repo_full_name: str
    status: str  # success | partial
    releases: int = 0
    issues: int = 0
    pull_requests: int = 0
    requests_made: int = 0
    message: str = ""


def collect_repository(
    client: GitHubClient, db: Database, full_name: str, max_pages: int | None = None
) -> CollectionResult:
    """Загружает репозиторий, релизы и обращения.

    Каждая страница сохраняется в отдельной транзакции. Если лимит запросов
    закончился, уже загруженные данные остаются в базе, а повторный запуск
    продолжит сбор с момента последнего обновлённого обращения.
    """
    run_id = db.start_run(full_name)
    result = CollectionResult(repo_full_name=full_name, status="success")
    requests_before = client.requests_made
    try:
        repo = client.get_repository(full_name)
        result.repo_full_name = repo["full_name"]
        repo_id = db.upsert_repository(repo)
        log.info("Репозиторий %s (id=%s)", repo["full_name"], repo_id)

        for page in client.iter_release_pages(full_name):
            result.releases += db.upsert_releases(repo_id, page)
        log.info("Релизов загружено: %d", result.releases)

        since = db.last_issue_update(repo_id)
        if since:
            log.info("Продолжение сбора обращений с %s", since)
        pages = 0
        for page in client.iter_issue_pages(full_name, since=since, max_pages=max_pages):
            pages += 1
            n_issues, n_prs = db.upsert_issues(repo_id, page)
            result.issues += n_issues
            result.pull_requests += n_prs
            if pages % 10 == 0:
                log.info(
                    "Страниц: %d, обращений: %d, PR: %d (осталось запросов: %s)",
                    pages, result.issues, result.pull_requests, client.rate_limit_remaining,
                )
        if max_pages is not None and pages >= max_pages:
            result.status = "partial"
            result.message = f"Достигнут лимит страниц ({max_pages}); повторный запуск продолжит сбор"
    except RateLimitExceeded as exc:
        result.status = "partial"
        result.message = f"{exc}. Повторный запуск продолжит сбор с места остановки"
        log.warning(result.message)
    except GitHubAPIError as exc:
        db.finish_run(run_id, "failed", result.releases, result.issues + result.pull_requests,
                      client.requests_made - requests_before, str(exc))
        raise

    result.requests_made = client.requests_made - requests_before
    db.finish_run(run_id, result.status, result.releases, result.issues + result.pull_requests,
                  result.requests_made, result.message or None)
    return result
