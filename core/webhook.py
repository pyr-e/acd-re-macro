"""Discord webhook notification helper using Python's standard library.

Zero extra dependencies; sends embeds asynchronously on a daemon thread so the
GUI stays responsive.
"""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from datetime import datetime, timezone
from typing import Callable, Optional

from core.config import APP_NAME, APP_VERSION

# Discord embed color accents
COLOR_INFO = 0x3B82F6
COLOR_SUCCESS = 0x22C55E
COLOR_WARNING = 0xF59E0B
COLOR_ERROR = 0xEF4444


class DiscordWebhookNotifier:
    """Manages Discord webhook configuration and async embed delivery."""

    def __init__(
        self,
        url: str = "",
        enabled: bool = False,
        on_result: Optional[Callable[[bool, str], None]] = None,
    ) -> None:
        self.url = url.strip()
        self.enabled = bool(enabled)
        self._on_result = on_result

    def configure(self, url: str, enabled: bool) -> None:
        self.url = url.strip()
        self.enabled = bool(enabled)

    def _emit_result(self, ok: bool, message: str) -> None:
        if self._on_result is not None:
            self._on_result(ok, message)

    def _is_valid_url(self, url: str) -> bool:
        return url.startswith("https://discord.com/api/webhooks/") or url.startswith(
            "https://discordapp.com/api/webhooks/"
        )

    def send(
        self,
        title: str,
        description: str,
        color: int = COLOR_INFO,
        force: bool = False,
    ) -> None:
        """Send an embed to Discord on a background daemon thread."""
        if not force and not self.enabled:
            return

        url = self.url
        if not url:
            if force:
                self._emit_result(False, "Webhook URL is empty.")
            return
        if not self._is_valid_url(url):
            if force:
                self._emit_result(False, "Invalid Discord webhook URL.")
            return

        payload = {
            "username": APP_NAME,
            "embeds": [
                {
                    "title": title,
                    "description": description,
                    "color": color,
                    "footer": {"text": f"{APP_NAME} v{APP_VERSION}"},
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                }
            ],
        }

        thread = threading.Thread(
            target=self._post_payload,
            args=(url, payload),
            daemon=True,
        )
        thread.start()

    def send_test(self) -> None:
        """Send a test embed regardless of the enabled toggle."""
        self.send(
            title="Webhook Connected",
            description=f"Test alert from {APP_NAME} v{APP_VERSION}.",
            color=COLOR_SUCCESS,
            force=True,
        )

    def _post_payload(self, url: str, payload: dict) -> None:
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=data,
            headers={
                "Content-Type": "application/json",
                "User-Agent": f"{APP_NAME}/{APP_VERSION}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=8) as resp:
                if 200 <= resp.status < 300:
                    self._emit_result(True, "Discord alert sent.")
                else:
                    self._emit_result(False, f"Discord HTTP {resp.status}.")
        except urllib.error.HTTPError as exc:
            self._emit_result(False, f"Discord HTTP error {exc.code}.")
        except Exception as exc:
            self._emit_result(False, f"Webhook error: {exc}")
