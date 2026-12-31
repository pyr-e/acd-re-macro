"""Auto-reconnect foundation for Roblox private servers.

Supports silent launching via Windows `roblox://` protocol URIs (no browser
tab opened) for classic `privateServerLinkCode` URLs, newer `/share?code=...`
URLs, or raw `roblox://` URIs.
"""

from __future__ import annotations

import os
import re
import subprocess
import threading
import time
from typing import Callable, Optional
from urllib.parse import parse_qs, urlparse

from core.window_manager import WindowInfo, find_roblox_window


def build_roblox_launch_uri(url: str) -> Optional[str]:
    """Convert a Roblox private server URL into a direct `roblox://` protocol URI.

    Supported inputs:
    - Raw `roblox://...` URI (returned as-is)
    - Classic link: `https://www.roblox.com/games/<placeId>/...?privateServerLinkCode=<code>`
    - Share link:   `https://www.roblox.com/share?code=<code>&type=Server`
    """
    raw = url.strip()
    if not raw:
        return None
    if raw.lower().startswith("roblox://"):
        return raw

    parsed = urlparse(raw)
    qs = parse_qs(parsed.query)

    # Classic private server link
    match = re.search(r"/games/(\d+)", parsed.path)
    link_code = qs.get("privateServerLinkCode", [None])[0]
    if match and link_code:
        place_id = match.group(1)
        return f"roblox://placeID={place_id}&linkCode={link_code}"

    # Newer Roblox share link
    share_code = qs.get("code", [None])[0]
    share_type = qs.get("type", ["Server"])[0]
    if "/share" in parsed.path.lower() and share_code:
        return f"roblox://navigation/share_links?code={share_code}&type={share_type}"

    # Fallback: plain game link without private server code
    if match:
        return f"roblox://placeID={match.group(1)}"

    return None


def kill_roblox_processes(wait_seconds: float = 1.5) -> bool:
    """Force-close any running RobloxPlayerBeta.exe so roblox:// relaunches cleanly."""
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        res = subprocess.run(
            ["taskkill", "/F", "/IM", "RobloxPlayerBeta.exe"],
            capture_output=True,
            text=True,
            creationflags=flags,
            timeout=5,
        )
        if res.returncode == 0:
            time.sleep(wait_seconds)
            return True
    except Exception:
        pass
    return False


def launch_roblox_silent(url: str, force_restart: bool = True) -> tuple[bool, str]:
    """Launch Roblox directly via `roblox://` without opening a web browser.

    When `force_restart` is True, closes any running Roblox instance first so
    Windows does not silently ignore the new protocol URI.
    """
    uri = build_roblox_launch_uri(url)
    if not uri:
        return (
            False,
            "Unrecognized Roblox private server link format (expected /games/<id>?privateServerLinkCode=... or /share?code=...).",
        )
    closed_existing = False
    if force_restart:
        closed_existing = kill_roblox_processes(wait_seconds=1.5)
    try:
        os.startfile(uri)  # type: ignore[attr-defined]
        note = " (closed running instance first)" if closed_existing else ""
        return True, f"Launched silently via {uri.split('&')[0]}...{note}"
    except Exception as exc:
        return False, f"Failed to launch roblox:// URI: {exc}"


class AutoReconnectManager:
    """Monitors Roblox presence and handles silent private server relaunching."""

    def __init__(
        self,
        private_server_url: str = "",
        enabled: bool = False,
        missing_grace_seconds: float = 8.0,
        relaunch_timeout_seconds: float = 45.0,
        on_log: Optional[Callable[[str], None]] = None,
        on_reconnected: Optional[Callable[[], None]] = None,
    ) -> None:
        self.private_server_url = private_server_url.strip()
        self.enabled = bool(enabled)
        self.missing_grace_seconds = missing_grace_seconds
        self.relaunch_timeout_seconds = relaunch_timeout_seconds
        self._on_log = on_log
        self._on_reconnected = on_reconnected

        self._missing_since: Optional[float] = None
        self._reconnecting = False
        self._stop_event = threading.Event()
        self._lock = threading.Lock()

    def configure(self, private_server_url: str, enabled: bool) -> None:
        self.private_server_url = private_server_url.strip()
        self.enabled = bool(enabled)
        if not self.enabled:
            self._missing_since = None

    @property
    def is_reconnecting(self) -> bool:
        with self._lock:
            return self._reconnecting

    def cancel(self) -> None:
        self._stop_event.set()
        self._missing_since = None

    def _log(self, message: str) -> None:
        if self._on_log is not None:
            self._on_log(message)

    def check_disconnected(self, info: Optional[WindowInfo]) -> bool:
        """Return True if Roblox appears disconnected or missing past grace period."""
        if not self.enabled:
            self._missing_since = None
            return False

        # Hook for future OpenCV disconnect-popup check inside info.client_* region.
        if info is not None:
            self._missing_since = None
            return False

        now = time.monotonic()
        if self._missing_since is None:
            self._missing_since = now
            return False

        return (now - self._missing_since) >= self.missing_grace_seconds

    def trigger_relaunch(self) -> bool:
        """Launch the configured private server silently on a background thread."""
        if not self.enabled:
            return False
        if not self.private_server_url:
            self._log("Auto-reconnect skipped: no private server URL configured.")
            return False

        with self._lock:
            if self._reconnecting:
                return False
            self._reconnecting = True
            self._stop_event.clear()

        thread = threading.Thread(target=self._relaunch_worker, daemon=True)
        thread.start()
        return True

    def _relaunch_worker(self) -> None:
        try:
            ok, message = launch_roblox_silent(self.private_server_url)
            self._log(f"Auto-reconnect: {message}")
            if not ok:
                return

            deadline = time.monotonic() + self.relaunch_timeout_seconds
            while not self._stop_event.is_set() and time.monotonic() < deadline:
                info = find_roblox_window()
                if info is not None:
                    self._log("Auto-reconnect: Roblox window detected.")
                    self._missing_since = None
                    time.sleep(2.0)
                    if self._on_reconnected is not None:
                        self._on_reconnected()
                    return
                self._stop_event.wait(1.0)

            if not self._stop_event.is_set():
                self._log("Auto-reconnect timed out waiting for Roblox window.")
        finally:
            with self._lock:
                self._reconnecting = False
