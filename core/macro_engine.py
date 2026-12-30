"""Thread-safe macro worker loop and startup sequence for ACD:RE Macro v0.2."""

from __future__ import annotations

import threading
from typing import Callable, Optional

from core.config import (
    ENGINE_TICK_INTERVAL,
    LOBBY_SETTLE_DELAY,
    SPAWN_RESET_SETTLE_DELAY,
)
from core.window_manager import WindowInfo, find_roblox_window


class MacroEngine:
    """Thread-safe macro loop controlled by GUI Start/Stop and global F8."""

    def __init__(
        self,
        on_status: Callable[[str], None],
        on_log: Optional[Callable[[str], None]] = None,
        on_tick_info: Optional[Callable[[Optional[WindowInfo]], None]] = None,
        on_launch_roblox: Optional[Callable[[], bool]] = None,
        on_align_roblox: Optional[Callable[[], None]] = None,
        on_check_lobby: Optional[Callable[[Optional[WindowInfo]], bool]] = None,
        on_run_spawn_reset: Optional[Callable[[], bool]] = None,
        on_run_destination: Optional[Callable[[], bool]] = None,
    ) -> None:
        self._on_status = on_status
        self._on_log = on_log
        self._on_tick_info = on_tick_info
        self._on_launch_roblox = on_launch_roblox
        self._on_align_roblox = on_align_roblox
        self._on_check_lobby = on_check_lobby
        self._on_run_spawn_reset = on_run_spawn_reset
        self._on_run_destination = on_run_destination

        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()

    @property
    def is_running(self) -> bool:
        with self._lock:
            return self._thread is not None and self._thread.is_alive()

    def _log(self, message: str) -> None:
        if self._on_log is not None:
            self._on_log(message)

    def start(self) -> bool:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return False
            self._stop_event.clear()
            self._thread = threading.Thread(target=self._run_loop, daemon=True)
            self._thread.start()
        self._on_status("Starting...")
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

    def _run_startup_sequence(self) -> bool:
        """Run clean startup flow: launch -> align -> lobby check -> spawn reset -> destination."""
        # 1. Check if Roblox is already open; launch private server URL if configured
        info = find_roblox_window()
        if info is None:
            launched = False
            if self._on_launch_roblox is not None:
                launched = bool(self._on_launch_roblox())
            if launched:
                self._on_status("Launching Roblox...")
                self._log("Startup: Roblox not found, launching private server URL.")
            else:
                self._on_status("Waiting for Roblox...")
                self._log("Startup: waiting for Roblox window.")

            while not self._stop_event.is_set():
                info = find_roblox_window()
                if info is not None:
                    break
                self._stop_event.wait(0.75)

        if self._stop_event.is_set():
            return False

        # 2. Align Roblox inner 1280x720 canvas inside the transparent cutout
        self._on_status("Aligning Roblox...")
        if self._on_align_roblox is not None:
            self._on_align_roblox()
        if self._stop_event.wait(0.4):
            return False

        # 3. Wait until lobby UI is confirmed (or settle delay when no templates exist yet)
        self._on_status("Waiting for lobby UI...")
        while not self._stop_event.is_set():
            info = find_roblox_window()
            if info is None:
                self._on_status("Waiting for Roblox...")
                self._stop_event.wait(0.75)
                continue
            if self._on_check_lobby is None or self._on_check_lobby(info):
                break
            self._stop_event.wait(0.6)

        if self._stop_event.is_set():
            return False

        self._log("Startup: lobby ready, settling...")
        if self._stop_event.wait(LOBBY_SETTLE_DELAY):
            return False

        # 4. Run Back to Spawn reset (Settings -> Teleport -> X) if recorded
        if self._on_run_spawn_reset is not None:
            self._on_status("Resetting to spawn...")
            ran_reset = bool(self._on_run_spawn_reset())
            if ran_reset and self._stop_event.wait(SPAWN_RESET_SETTLE_DELAY):
                return False

        # 5. Navigate to selected lobby destination if recorded
        if self._on_run_destination is not None:
            self._on_status("Moving to destination...")
            self._on_run_destination()

        return not self._stop_event.is_set()

    def _run_loop(self) -> None:
        if not self._run_startup_sequence():
            return
        while not self._stop_event.is_set():
            self._tick()
            self._stop_event.wait(ENGINE_TICK_INTERVAL)

    def _tick(self) -> None:
        info = find_roblox_window()
        if self._on_tick_info is not None:
            self._on_tick_info(info)
        if info is None:
            self._on_status("Running (waiting for Roblox)")
        else:
            self._on_status("Running")
