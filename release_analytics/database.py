"""Слой хранения данных: локальная база SQLite."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any, Iterable

from .timeutils import utc_now

SCHEMA_PATH = Path(__file__).with_name("schema.sql")


def connect(db_path: str | Path) -> sqlite3.Connection:
    """Открывает (или создаёт) базу и применяет схему."""
    if str(db_path) != ":memory:":
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    return conn


class Database:
    def __init__(self, db_path: str | Path):
        self.path = db_path
        self.conn = connect(db_path)

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> "Database":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    # --- репозитории -------------------------------------------------------

    def upsert_repository(self, data: dict[str, Any]) -> int:
        with self.conn:
            self.conn.execute(
                """
                INSERT INTO repositories (id, full_name, description, html_url, language,
                                          stars, forks, open_issues, created_at, fetched_at)
                VALUES (:id, :full_name, :description, :html_url, :language,
                        :stars, :forks, :open_issues, :created_at, :fetched_at)
                ON CONFLICT(id) DO UPDATE SET
                    full_name   = excluded.full_name,
                    description = excluded.description,
                    html_url    = excluded.html_url,
                    language    = excluded.language,
                    stars       = excluded.stars,
                    forks       = excluded.forks,
                    open_issues = excluded.open_issues,
                    fetched_at  = excluded.fetched_at
                """,
                {
                    "id": data["id"],
                    "full_name": data["full_name"],
                    "description": data.get("description"),
                    "html_url": data.get("html_url"),
                    "language": data.get("language"),
                    "stars": data.get("stargazers_count", 0),
                    "forks": data.get("forks_count", 0),
                    "open_issues": data.get("open_issues_count", 0),
                    "created_at": data["created_at"],
                    "fetched_at": utc_now(),
                },
            )
        return int(data["id"])

    def get_repository(self, full_name: str) -> sqlite3.Row | None:
        return self.conn.execute(
            "SELECT * FROM repositories WHERE full_name = ?", (full_name,)
        ).fetchone()

    # --- релизы ------------------------------------------------------------

    def upsert_releases(self, repo_id: int, items: Iterable[dict[str, Any]]) -> int:
        rows = [
            {
                "id": r["id"],
                "repo_id": repo_id,
                "tag_name": r["tag_name"],
                "name": r.get("name"),
                "author_login": (r.get("author") or {}).get("login"),
                "is_draft": int(bool(r.get("draft"))),
                "is_prerelease": int(bool(r.get("prerelease"))),
                "created_at": r.get("created_at"),
                "published_at": r.get("published_at"),
                "body_length": len(r.get("body") or ""),
            }
            for r in items
        ]
        with self.conn:
            self.conn.executemany(
                """
                INSERT INTO releases (id, repo_id, tag_name, name, author_login, is_draft,
                                      is_prerelease, created_at, published_at, body_length)
                VALUES (:id, :repo_id, :tag_name, :name, :author_login, :is_draft,
                        :is_prerelease, :created_at, :published_at, :body_length)
                ON CONFLICT(id) DO UPDATE SET
                    tag_name      = excluded.tag_name,
                    name          = excluded.name,
                    is_draft      = excluded.is_draft,
                    is_prerelease = excluded.is_prerelease,
                    published_at  = excluded.published_at,
                    body_length   = excluded.body_length
                """,
                rows,
            )
        return len(rows)

    # --- обращения и pull requests -----------------------------------------

    def upsert_issues(self, repo_id: int, items: Iterable[dict[str, Any]]) -> tuple[int, int]:
        """Сохраняет страницу ответа /issues. Возвращает (число issues, число PR)."""
        n_issues = n_prs = 0
        with self.conn:
            for item in items:
                is_pr = "pull_request" in item
                n_prs += is_pr
                n_issues += not is_pr
                self.conn.execute(
                    """
                    INSERT INTO issues (id, repo_id, number, title, state, state_reason,
                                        is_pull_request, author_login, author_association,
                                        comments, created_at, updated_at, closed_at)
                    VALUES (:id, :repo_id, :number, :title, :state, :state_reason,
                            :is_pull_request, :author_login, :author_association,
                            :comments, :created_at, :updated_at, :closed_at)
                    ON CONFLICT(id) DO UPDATE SET
                        title              = excluded.title,
                        state              = excluded.state,
                        state_reason       = excluded.state_reason,
                        author_association = excluded.author_association,
                        comments           = excluded.comments,
                        updated_at         = excluded.updated_at,
                        closed_at          = excluded.closed_at
                    """,
                    {
                        "id": item["id"],
                        "repo_id": repo_id,
                        "number": item["number"],
                        "title": item.get("title") or "",
                        "state": item["state"],
                        "state_reason": item.get("state_reason"),
                        "is_pull_request": int(is_pr),
                        "author_login": (item.get("user") or {}).get("login"),
                        "author_association": item.get("author_association"),
                        "comments": item.get("comments", 0),
                        "created_at": item["created_at"],
                        "updated_at": item["updated_at"],
                        "closed_at": item.get("closed_at"),
                    },
                )
                self._replace_issue_labels(repo_id, item["id"], item.get("labels") or [])
        return n_issues, n_prs

    def _replace_issue_labels(self, repo_id: int, issue_id: int, labels: list[Any]) -> None:
        self.conn.execute("DELETE FROM issue_labels WHERE issue_id = ?", (issue_id,))
        for label in labels:
            if not isinstance(label, dict) or "id" not in label:
                continue
            self.conn.execute(
                """
                INSERT INTO labels (id, repo_id, name, color) VALUES (?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET name = excluded.name, color = excluded.color
                """,
                (label["id"], repo_id, label["name"], label.get("color")),
            )
            self.conn.execute(
                "INSERT OR IGNORE INTO issue_labels (issue_id, label_id) VALUES (?, ?)",
                (issue_id, label["id"]),
            )

    def last_issue_update(self, repo_id: int) -> str | None:
        """Время последнего обновления среди сохранённых обращений — точка продолжения сбора."""
        row = self.conn.execute(
            "SELECT MAX(updated_at) FROM issues WHERE repo_id = ?", (repo_id,)
        ).fetchone()
        return row[0]

    # --- журнал запусков сбора ---------------------------------------------

    def start_run(self, repo_full_name: str) -> int:
        with self.conn:
            cur = self.conn.execute(
                "INSERT INTO collection_runs (repo_full_name, started_at, status) VALUES (?, ?, 'running')",
                (repo_full_name, utc_now()),
            )
        return int(cur.lastrowid)

    def finish_run(
        self,
        run_id: int,
        status: str,
        releases_fetched: int,
        issues_fetched: int,
        requests_made: int,
        message: str | None = None,
    ) -> None:
        with self.conn:
            self.conn.execute(
                """
                UPDATE collection_runs
                SET finished_at = ?, status = ?, releases_fetched = ?, issues_fetched = ?,
                    requests_made = ?, message = ?
                WHERE id = ?
                """,
                (utc_now(), status, releases_fetched, issues_fetched, requests_made, message, run_id),
            )

    def last_run(self, repo_full_name: str) -> sqlite3.Row | None:
        return self.conn.execute(
            """
            SELECT * FROM collection_runs
            WHERE repo_full_name = ? COLLATE NOCASE AND status IN ('success', 'partial')
            ORDER BY id DESC LIMIT 1
            """,
            (repo_full_name,),
        ).fetchone()
