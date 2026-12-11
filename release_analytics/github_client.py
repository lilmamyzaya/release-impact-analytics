"""Клиент GitHub REST API (https://docs.github.com/en/rest).

Используемые endpoints:
  GET /repos/{owner}/{repo}            — сведения о репозитории;
  GET /repos/{owner}/{repo}/releases   — список релизов;
  GET /repos/{owner}/{repo}/issues     — обращения и pull requests.

Постраничная навигация выполняется по заголовку Link, лимиты запросов
отслеживаются по заголовкам x-ratelimit-remaining / x-ratelimit-reset.
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Any, Iterator

import requests

from .config import GITHUB_API_URL, GITHUB_API_VERSION, PER_PAGE

log = logging.getLogger(__name__)

MAX_ATTEMPTS = 4


class GitHubAPIError(RuntimeError):
    pass


class RateLimitExceeded(GitHubAPIError):
    def __init__(self, reset_at: datetime):
        self.reset_at = reset_at
        super().__init__(
            "Исчерпан лимит запросов GitHub API, сброс в "
            f"{reset_at.astimezone().strftime('%H:%M:%S')}"
        )


class GitHubClient:
    def __init__(
        self,
        token: str | None = None,
        base_url: str = GITHUB_API_URL,
        max_wait_seconds: float = 0,
        timeout: float = 30,
        session: requests.Session | None = None,
    ):
        self.base_url = base_url.rstrip("/")
        self.max_wait_seconds = max_wait_seconds
        self.timeout = timeout
        self.session = session or requests.Session()
        self.session.headers.update(
            {
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": GITHUB_API_VERSION,
                "User-Agent": "release-impact-analytics",
            }
        )
        if token:
            self.session.headers["Authorization"] = f"Bearer {token}"
        self.requests_made = 0
        self.rate_limit_remaining: int | None = None

    # --- публичные методы ---------------------------------------------------

    def get_repository(self, full_name: str) -> dict[str, Any]:
        return self._request(f"{self.base_url}/repos/{full_name}").json()

    def iter_release_pages(self, full_name: str) -> Iterator[list[dict[str, Any]]]:
        yield from self.iter_pages(f"/repos/{full_name}/releases", {"per_page": PER_PAGE})

    def iter_issue_pages(
        self, full_name: str, since: str | None = None, max_pages: int | None = None
    ) -> Iterator[list[dict[str, Any]]]:
        """Страницы обращений в порядке возрастания updated_at.

        Такой порядок позволяет продолжить прерванный сбор с параметром since.
        """
        params: dict[str, Any] = {
            "state": "all",
            "sort": "updated",
            "direction": "asc",
            "per_page": PER_PAGE,
        }
        if since:
            params["since"] = since
        yield from self.iter_pages(f"/repos/{full_name}/issues", params, max_pages)

    def iter_pages(
        self, path: str, params: dict[str, Any] | None = None, max_pages: int | None = None
    ) -> Iterator[list[dict[str, Any]]]:
        url: str | None = f"{self.base_url}{path}"
        pages = 0
        while url and (max_pages is None or pages < max_pages):
            response = self._request(url, params)
            pages += 1
            yield response.json()
            url = response.links.get("next", {}).get("url")
            params = None  # URL из заголовка Link уже содержит все параметры

    # --- внутренняя логика --------------------------------------------------

    def _request(self, url: str, params: dict[str, Any] | None = None) -> requests.Response:
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                response = self.session.get(url, params=params, timeout=self.timeout)
            except (requests.ConnectionError, requests.Timeout) as exc:
                if attempt == MAX_ATTEMPTS:
                    raise GitHubAPIError(f"Нет соединения с GitHub API: {exc}") from exc
                self._backoff(attempt, f"сетевая ошибка: {exc}")
                continue

            self.requests_made += 1
            remaining = response.headers.get("x-ratelimit-remaining")
            if remaining is not None:
                self.rate_limit_remaining = int(remaining)

            if response.status_code in (403, 429) and self._is_rate_limited(response):
                reset_at = self._reset_time(response)
                wait = (reset_at - datetime.now(timezone.utc)).total_seconds()
                if wait <= self.max_wait_seconds and attempt < MAX_ATTEMPTS:
                    log.warning("Лимит запросов исчерпан, ожидание %.0f с", wait)
                    time.sleep(max(wait, 0) + 1)
                    continue
                raise RateLimitExceeded(reset_at)

            if response.status_code >= 500 and attempt < MAX_ATTEMPTS:
                self._backoff(attempt, f"HTTP {response.status_code}")
                continue

            if not response.ok:
                raise GitHubAPIError(
                    f"HTTP {response.status_code} для {response.url}: {self._message(response)}"
                )
            return response
        raise GitHubAPIError(f"Не удалось выполнить запрос {url}")

    @staticmethod
    def _backoff(attempt: int, reason: str) -> None:
        delay = 2**attempt
        log.warning("Повтор запроса через %d с (%s)", delay, reason)
        time.sleep(delay)

    @staticmethod
    def _message(response: requests.Response) -> str:
        try:
            return response.json().get("message", "")
        except ValueError:
            return response.text[:200]

    def _is_rate_limited(self, response: requests.Response) -> bool:
        return (
            response.headers.get("x-ratelimit-remaining") == "0"
            or "retry-after" in response.headers
            or "rate limit" in self._message(response).lower()
        )

    @staticmethod
    def _reset_time(response: requests.Response) -> datetime:
        now = datetime.now(timezone.utc)
        if "retry-after" in response.headers:
            return datetime.fromtimestamp(now.timestamp() + int(response.headers["retry-after"]), timezone.utc)
        reset = response.headers.get("x-ratelimit-reset")
        if reset:
            return datetime.fromtimestamp(int(reset), timezone.utc)
        return datetime.fromtimestamp(now.timestamp() + 60, timezone.utc)
