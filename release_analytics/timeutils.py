"""Работа с временными метками в формате GitHub API (ISO 8601, UTC)."""

from datetime import datetime, timezone

ISO_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


def parse_ts(value: str) -> datetime:
    return datetime.strptime(value, ISO_FORMAT).replace(tzinfo=timezone.utc)


def format_ts(value: datetime) -> str:
    return value.astimezone(timezone.utc).strftime(ISO_FORMAT)


def utc_now() -> str:
    return format_ts(datetime.now(timezone.utc))
