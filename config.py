"""Runtime settings, resolved once from the environment.

Every value has a default that works on a laptop with no configuration at
all, so the project runs from a fresh checkout without a settings file.

Example:
    Run a visible browser at a walkable pace while you debug a task::

        SLOW_MO_MS=300 uvicorn app:app
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

_TRUTHY = frozenset({"1", "true", "yes", "on"})


def _env_bool(name: str, default: bool) -> bool:
    """Read a boolean from the environment.

    Args:
        name: Variable name.
        default: Value returned when the variable is unset or blank.

    Returns:
        True for "1", "true", "yes" or "on" in any case, False for anything
        else that is set, and ``default`` when it is not set.
    """
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in _TRUTHY


def _env_int(name: str, default: int) -> int:
    """Read an integer from the environment.

    Args:
        name: Variable name.
        default: Value returned when the variable is unset or blank.

    Returns:
        The parsed integer.

    Raises:
        ValueError: If the variable is set to something that is not an integer.
    """
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return int(raw)


@dataclass(frozen=True)
class Settings:
    """Configuration for the app and the worker.

    Attributes:
        headless: Run the browser without a window. False by default because
            watching the browser is how you learn what a task does.
        slow_mo_ms: Milliseconds Playwright waits between actions. Useful when
            you want to follow a task with your own eyes.
        browser_channel: Playwright channel name, for example "chrome" to use
            the Chrome already installed on the machine. Empty means the
            Chromium that ``playwright install`` downloaded.
        base_url: How the app is reachable from inside the worker. The stub
            gate page is loaded through this, so the worker needs an absolute
            URL rather than a relative one.
        db_path: SQLite file holding jobs and cached results.
        runs_dir: Directory for screenshots taken by a job.
        nav_timeout_ms: Ceiling on any single Playwright action. A page that
            needs longer than this is usually a page you should not automate.
    """

    headless: bool = field(default_factory=lambda: _env_bool("HEADLESS", False))
    slow_mo_ms: int = field(default_factory=lambda: _env_int("SLOW_MO_MS", 0))
    browser_channel: str = field(
        default_factory=lambda: os.getenv("BROWSER_CHANNEL", "").strip()
    )
    base_url: str = field(
        default_factory=lambda: os.getenv("BASE_URL", "http://127.0.0.1:8000").rstrip("/")
    )
    db_path: Path = field(default_factory=lambda: Path(os.getenv("DB_PATH", "pilotfish.db")))
    runs_dir: Path = field(default_factory=lambda: Path(os.getenv("RUNS_DIR", "runs")))
    nav_timeout_ms: int = field(default_factory=lambda: _env_int("NAV_TIMEOUT_MS", 30000))

    def channel_or_none(self) -> str | None:
        """Return the browser channel, or None when none is configured.

        Playwright treats an empty string as a channel name, which fails at
        launch with a confusing error, so the empty case has to become None.

        Returns:
            The configured channel, or None.
        """
        return self.browser_channel or None


settings = Settings()
