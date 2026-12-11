"""Настройки проекта по умолчанию."""

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent

DEFAULT_REPO = "encode/httpx"
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "github_activity.db"
DEFAULT_REPORT_PATH = PROJECT_ROOT / "reports" / "report.txt"
DEFAULT_FIGURES_DIR = PROJECT_ROOT / "reports" / "figures"
DEFAULT_WINDOW_DAYS = 14

GITHUB_API_URL = "https://api.github.com"
GITHUB_API_VERSION = "2022-11-28"
PER_PAGE = 100


def github_token() -> str | None:
    """Персональный токен GitHub из переменной окружения GITHUB_TOKEN (необязателен)."""
    return os.environ.get("GITHUB_TOKEN") or None
