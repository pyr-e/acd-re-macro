"""Lightweight timestamped error logger writing to logs/errors.log."""

from __future__ import annotations

import threading
from datetime import datetime

from core.config import ERROR_LOG_FILE, LOGS_DIR

_LOCK = threading.Lock()


def log_error(message: str, level: str = "ERROR") -> None:
    """Append a timestamped warning/error entry to logs/errors.log."""
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{timestamp}] {level.upper()}: {message}\n"
    try:
        with _LOCK:
            LOGS_DIR.mkdir(parents=True, exist_ok=True)
            with ERROR_LOG_FILE.open("a", encoding="utf-8") as fh:
                fh.write(line)
    except Exception:
        # Never crash the macro if the log file cannot be written
        pass
