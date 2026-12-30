"""Minimal Start/Stop worker loop for v0.1.

Future versions (0.2+) will plug automation steps into `_tick()`.
"""

from __future__ import annotations

import threading
from typing import Callable, Optional

from core.config import ENGINE_TICK_INTERVAL
from core.window_manager import find_roblox_window


class MacroEngine:
    """Thread-safe macro loop controlled by GUI Start/Stop and global F8."""

    def __init__(self, on_status: Callable[[str], None]) -> None:
        self._on_status = on_status
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()

    @property
    def is_running(self) -> bool:
        with self._lock:
            return self._thread is not None and self._thread.is_alive()

    def start(self) -> bool:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return False
            self._stop_event.clear()
            self._thread = threading.Thread(target=self._run_loop, daemon=True)
            self._thread.start()
        self._on_status("Running (idle loop - v0.1)")
        return True

    def stop(self, reason: str = "Stopped") -> bool:
        with self._lock:
            was_running = self._thread is not None and self._thread.is_alive()
            self._stop_event.set()
            thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=1.0)
        if was_running:
            self._on_status(reason)
        return was_running

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            self._tick()
            self._stop_event.wait(ENGINE_TICK_INTERVAL)

    def _tick(self) -> None:
        # v0.1 keeps the loop lightweight: verifies Roblox window presence only.
        info = find_roblox_window()
        if info is None:
            self._on_status("Running - waiting for Roblox window...")
        else:
            self._on_status(f"Running - Roblox active ({info.width}x{info.height})")
