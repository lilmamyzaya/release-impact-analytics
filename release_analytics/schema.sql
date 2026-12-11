-- Схема локальной базы данных (SQLite).
-- Все временные метки хранятся в UTC в формате ISO 8601: 2024-01-31T12:00:00Z,
-- поэтому их можно сравнивать как строки и передавать в julianday().

CREATE TABLE IF NOT EXISTS repositories (
    id            INTEGER PRIMARY KEY,          -- id репозитория в GitHub
    full_name     TEXT    NOT NULL UNIQUE COLLATE NOCASE,
    description   TEXT,
    html_url      TEXT,
    language      TEXT,
    stars         INTEGER NOT NULL DEFAULT 0,
    forks         INTEGER NOT NULL DEFAULT 0,
    open_issues   INTEGER NOT NULL DEFAULT 0,
    created_at    TEXT    NOT NULL,
    fetched_at    TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS releases (
    id             INTEGER PRIMARY KEY,         -- id релиза в GitHub
    repo_id        INTEGER NOT NULL REFERENCES repositories(id) ON DELETE CASCADE,
    tag_name       TEXT    NOT NULL,
    name           TEXT,
    author_login   TEXT,
    is_draft       INTEGER NOT NULL CHECK (is_draft IN (0, 1)),
    is_prerelease  INTEGER NOT NULL CHECK (is_prerelease IN (0, 1)),
    created_at     TEXT,
    published_at   TEXT,
    body_length    INTEGER NOT NULL DEFAULT 0
);

-- Endpoint /issues в GitHub возвращает и обращения (issues), и pull requests.
-- Они хранятся в одной таблице и различаются флагом is_pull_request.
CREATE TABLE IF NOT EXISTS issues (
    id                  INTEGER PRIMARY KEY,    -- id обращения в GitHub
    repo_id             INTEGER NOT NULL REFERENCES repositories(id) ON DELETE CASCADE,
    number              INTEGER NOT NULL,
    title               TEXT    NOT NULL,
    state               TEXT    NOT NULL CHECK (state IN ('open', 'closed')),
    state_reason        TEXT,
    is_pull_request     INTEGER NOT NULL CHECK (is_pull_request IN (0, 1)),
    author_login        TEXT,
    author_association  TEXT,
    comments            INTEGER NOT NULL DEFAULT 0,
    created_at          TEXT    NOT NULL,
    updated_at          TEXT    NOT NULL,
    closed_at           TEXT,
    UNIQUE (repo_id, number)
);

CREATE TABLE IF NOT EXISTS labels (
    id       INTEGER PRIMARY KEY,               -- id метки в GitHub
    repo_id  INTEGER NOT NULL REFERENCES repositories(id) ON DELETE CASCADE,
    name     TEXT    NOT NULL,
    color    TEXT
);

CREATE TABLE IF NOT EXISTS issue_labels (
    issue_id  INTEGER NOT NULL REFERENCES issues(id) ON DELETE CASCADE,
    label_id  INTEGER NOT NULL REFERENCES labels(id) ON DELETE CASCADE,
    PRIMARY KEY (issue_id, label_id)
);

CREATE TABLE IF NOT EXISTS collection_runs (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    repo_full_name   TEXT    NOT NULL,
    started_at       TEXT    NOT NULL,
    finished_at      TEXT,
    status           TEXT    NOT NULL CHECK (status IN ('running', 'success', 'partial', 'failed')),
    releases_fetched INTEGER NOT NULL DEFAULT 0,
    issues_fetched   INTEGER NOT NULL DEFAULT 0,
    requests_made    INTEGER NOT NULL DEFAULT 0,
    message          TEXT
);

CREATE INDEX IF NOT EXISTS idx_releases_repo_published ON releases (repo_id, published_at);
CREATE INDEX IF NOT EXISTS idx_issues_repo_created     ON issues (repo_id, is_pull_request, created_at);
CREATE INDEX IF NOT EXISTS idx_issues_repo_updated     ON issues (repo_id, updated_at);
CREATE INDEX IF NOT EXISTS idx_labels_repo             ON labels (repo_id);
CREATE INDEX IF NOT EXISTS idx_issue_labels_label      ON issue_labels (label_id);

CREATE VIEW IF NOT EXISTS v_user_issues AS
    SELECT * FROM issues WHERE is_pull_request = 0;

CREATE VIEW IF NOT EXISTS v_stable_releases AS
    SELECT * FROM releases
    WHERE is_draft = 0 AND is_prerelease = 0 AND published_at IS NOT NULL;
