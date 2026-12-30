"""Global panic hotkey listener using pynput.

Fires even when Roblox (or another application) has focus.
"""

from __future__ import annotations

from typing import Callable, Optional

from pynput import keyboard


class GlobalHotkeyHandler:
    """Listens globally for the F8 panic kill-switch."""

    def __init__(self, on_panic: Callable[[], None]) -> None:
        self._on_panic = on_panic
        self._listener: Optional[keyboard.Listener] = None

    def start(self) -> None:
        if self._listener is not None and self._listener.is_alive():
            return
        self._listener = keyboard.Listener(on_press=self._handle_press)
        self._listener.daemon = True
        self._listener.start()

    def stop(self) -> None:
        if self._listener is not None:
            self._listener.stop()
            self._listener = None

    def _handle_press(self, key: keyboard.Key | keyboard.KeyCode) -> None:
        if key == keyboard.Key.f8:
            self._on_panic()
