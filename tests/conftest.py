"""Shared pytest configuration and session-level initialization fixtures."""

from __future__ import annotations

import pytest

from src.db.session import init_db


@pytest.fixture(scope="session", autouse=True)
def ensure_database_schema() -> None:
    """Initialize relational SQLite schema before any tests or module fixtures run."""
    init_db()
