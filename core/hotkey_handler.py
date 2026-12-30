"""Global hotkey listener using pynput.

Fires even when Roblox (or another application) has focus:
- F6: Replay the selected route guide
- F7: Toggle lobby route recording
- F8: Immediate panic kill-switch (stops macro & route replay)
"""

from __future__ import annotations

from typing import Callable, Optional

from pynput import keyboard


class GlobalHotkeyHandler:
    """Listens globally for F6 (replay), F7 (record), and F8 (kill-switch)."""

    def __init__(
        self,
        on_panic: Callable[[], None],
        on_record_toggle: Optional[Callable[[], None]] = None,
        on_replay: Optional[Callable[[], None]] = None,
    ) -> None:
        self._on_panic = on_panic
        self._on_record_toggle = on_record_toggle
        self._on_replay = on_replay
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
        elif key == keyboard.Key.f7 and self._on_record_toggle is not None:
            self._on_record_toggle()
        elif key == keyboard.Key.f6 and self._on_replay is not None:
            self._on_replay()
