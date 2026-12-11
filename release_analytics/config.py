"""Настройки проекта по умолчанию."""

import os
import shutil
import subprocess
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent

DEFAULT_REPO = "microsoft/PowerToys"
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "github_activity.db"
DEFAULT_REPORT_PATH = PROJECT_ROOT / "reports" / "report.txt"
DEFAULT_FIGURES_DIR = PROJECT_ROOT / "reports" / "figures"
DEFAULT_WINDOW_DAYS = 14

GITHUB_API_URL = "https://api.github.com"
GITHUB_API_VERSION = "2022-11-28"
PER_PAGE = 100


def github_token() -> str | None:
    """Токен GitHub: переменная окружения GITHUB_TOKEN или токен авторизованного GitHub CLI."""
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        return token
    if shutil.which("gh") is None:
        return None
    try:
        result = subprocess.run(
            ["gh", "auth", "token"], capture_output=True, text=True, timeout=10, check=False
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout.strip() or None
