"""Thread-safe macro worker loop and startup sequence for ACD:RE Macro v0.4."""

from __future__ import annotations

import threading
import time
from typing import Callable, Optional

from core.config import (
    ENGINE_TICK_INTERVAL,
    LOBBY_DETECT_TIMEOUT,
    LOBBY_MAX_RELAUNCHES,
    LOBBY_SETTLE_DELAY,
    REWARDS_POLL_INTERVAL,
    ROBLOX_TARGET_HEIGHT,
    ROBLOX_TARGET_WIDTH,
    SPAWN_RESET_SETTLE_DELAY,
)
from core.window_manager import WindowInfo, find_roblox_window


class MacroEngine:
    """Thread-safe macro loop controlled by GUI Start/Stop and global F8."""

    def __init__(
        self,
        on_status: Callable[[str], None],
        on_log: Optional[Callable[[str], None]] = None,
        on_error: Optional[Callable[[str], None]] = None,
        on_tick_info: Optional[Callable[[Optional[WindowInfo]], None]] = None,
        on_launch_roblox: Optional[Callable[[], bool]] = None,
        on_align_roblox: Optional[Callable[[], None]] = None,
        get_cutout_origin: Optional[Callable[[], tuple[int, int]]] = None,
        on_check_lobby: Optional[Callable[[Optional[WindowInfo]], bool]] = None,
        on_run_spawn_reset: Optional[Callable[[], bool]] = None,
        on_run_destination: Optional[Callable[[], bool]] = None,
        on_wait_ready: Optional[Callable[[threading.Event], bool]] = None,
        on_check_rewards: Optional[Callable[[], bool]] = None,
        on_run_unit_preset: Optional[Callable[[threading.Event, Callable[[], bool]], bool]] = None,
        on_handle_match_end: Optional[Callable[[threading.Event], bool]] = None,
    ) -> None:
        self._on_status = on_status
        self._on_log = on_log
        self._on_error = on_error
        self._on_tick_info = on_tick_info
        self._on_launch_roblox = on_launch_roblox
        self._on_align_roblox = on_align_roblox
        self._get_cutout_origin = get_cutout_origin
        self._on_check_lobby = on_check_lobby
        self._on_run_spawn_reset = on_run_spawn_reset
        self._on_run_destination = on_run_destination
        self._on_wait_ready = on_wait_ready
        self._on_check_rewards = on_check_rewards
        self._on_run_unit_preset = on_run_unit_preset
        self._on_handle_match_end = on_handle_match_end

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

    def _error(self, message: str) -> None:
        if self._on_error is not None:
            self._on_error(message)
        else:
            self._log(f"ERROR: {message}")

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
        """Run clean startup flow: launch -> align -> lobby check (timeout + retry) -> reset -> destination."""
        relaunch_attempt = 0

        while not self._stop_event.is_set():
            # 1. Check if Roblox is already open; launch private server URL if configured
            info = find_roblox_window()
            if info is None or relaunch_attempt > 0:
                launched = False
                if self._on_launch_roblox is not None:
                    launched = bool(self._on_launch_roblox())
                if launched:
                    self._on_status(
                        "Launching Roblox..."
                        if relaunch_attempt == 0
                        else f"Relaunching ({relaunch_attempt}/{LOBBY_MAX_RELAUNCHES})..."
                    )
                    self._log(
                        "Startup: launching private server URL."
                        if relaunch_attempt == 0
                        else f"Startup: relaunch attempt {relaunch_attempt}/{LOBBY_MAX_RELAUNCHES}."
                    )
                else:
                    self._on_status("Waiting for Roblox...")
                    self._log("Startup: waiting for Roblox window.")

                while not self._stop_event.is_set():
                    info = find_roblox_window()
                    if info is not None:
                        break
                    self._stop_event.wait(0.75)

                # Let a freshly launched Roblox window finish initializing/resizing
                # before aligning so it doesn't override the first align.
                if self._stop_event.wait(5.0):
                    return False

            if self._stop_event.is_set():
                return False

            # 2. Single loop: verify exact (x, y, 1280, 720) alignment, then poll for lobby.png
            deadline = time.monotonic() + LOBBY_DETECT_TIMEOUT
            last_align_retry = 0.0
            lobby_found = False

            while not self._stop_event.is_set():
                info = find_roblox_window()
                if info is None:
                    self._on_status("Waiting for Roblox...")
                    self._stop_event.wait(0.75)
                    continue

                size_ok = (
                    info.client_width == ROBLOX_TARGET_WIDTH
                    and info.client_height == ROBLOX_TARGET_HEIGHT
                )
                pos_ok = True
                if self._get_cutout_origin is not None:
                    cx, cy = self._get_cutout_origin()
                    pos_ok = abs(info.client_x - cx) <= 2 and abs(info.client_y - cy) <= 2

                if self._on_align_roblox is not None and not (size_ok and pos_ok):
                    if (time.monotonic() - last_align_retry) >= 1.5:
                        self._on_status("Aligning Roblox...")
                        self._on_align_roblox()
                        last_align_retry = time.monotonic()
                    if self._stop_event.wait(0.5):
                        return False
                    continue

                self._on_status("Waiting for lobby UI...")
                if self._on_check_lobby is None or self._on_check_lobby(info):
                    lobby_found = True
                    break
                if time.monotonic() >= deadline:
                    break
                self._stop_event.wait(0.6)

            if self._stop_event.is_set():
                return False

            if lobby_found:
                break

            # Unified error path: missing, unreadable, or timed out
            if relaunch_attempt < LOBBY_MAX_RELAUNCHES and self._on_launch_roblox is not None:
                relaunch_attempt += 1
                self._error(
                    f"lobby.png missing, unreadable, or not detected within "
                    f"{int(LOBBY_DETECT_TIMEOUT)}s — relaunching "
                    f"(attempt {relaunch_attempt}/{LOBBY_MAX_RELAUNCHES})."
                )
                continue

            self._error(
                f"lobby.png missing, unreadable, or not detected within "
                f"{int(LOBBY_DETECT_TIMEOUT)}s after {relaunch_attempt} relaunch(es) — stopping cleanly."
            )
            self._on_status("Stopped (lobby timeout)")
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

        # 5. Navigate to selected lobby destination + baked menu flow
        if self._on_run_destination is not None:
            self._on_status("Moving to destination...")
            self._on_run_destination()

        return not self._stop_event.is_set()

    def _run_loop(self) -> None:
        if not self._run_startup_sequence():
            return

        # In-game loop: wait for Ready -> run Unit Manager while polling rewards.png ->
        # handle end screen (top-right clear + HSV outcome + Discord + Replay) -> repeat.
        if self._on_check_rewards is None and self._on_wait_ready is None:
            while not self._stop_event.is_set():
                self._tick()
                self._stop_event.wait(ENGINE_TICK_INTERVAL)
            return

        while not self._stop_event.is_set():
            if self._on_wait_ready is not None:
                self._on_status("Waiting for Ready...")
                self._on_wait_ready(self._stop_event)
                if self._stop_event.is_set():
                    return

            rewards_seen = threading.Event()
            watcher_stop = threading.Event()

            def _watch_rewards() -> None:
                while not self._stop_event.is_set() and not watcher_stop.is_set():
                    if self._on_check_rewards is not None and self._on_check_rewards():
                        rewards_seen.set()
                        return
                    watcher_stop.wait(REWARDS_POLL_INTERVAL)

            watcher: Optional[threading.Thread] = None
            if self._on_check_rewards is not None:
                watcher = threading.Thread(target=_watch_rewards, daemon=True)
                watcher.start()

            try:
                if self._on_run_unit_preset is not None:
                    self._on_status("Running Unit Manager...")
                    self._on_run_unit_preset(self._stop_event, rewards_seen.is_set)

                # Keep watching for match-end rewards.png after unit steps finish
                while not self._stop_event.is_set() and not rewards_seen.is_set():
                    self._tick()
                    self._on_status("In match (watching Rewards)...")
                    if watcher is None:
                        break
                    self._stop_event.wait(ENGINE_TICK_INTERVAL)
            finally:
                watcher_stop.set()
                if watcher is not None:
                    watcher.join(timeout=1.5)

            if self._stop_event.is_set():
                return

            if rewards_seen.is_set() and self._on_handle_match_end is not None:
                self._on_status("Match ended — checking outcome...")
                should_continue = bool(self._on_handle_match_end(self._stop_event))
                if not should_continue:
                    return
            else:
                self._stop_event.wait(ENGINE_TICK_INTERVAL)

    def _tick(self) -> None:
        info = find_roblox_window()
        if self._on_tick_info is not None:
            self._on_tick_info(info)
        if info is None:
            self._on_status("Running (waiting for Roblox)")
        else:
            self._on_status("Running")
