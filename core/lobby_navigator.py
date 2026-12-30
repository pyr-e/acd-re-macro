"""Lobby navigation and F7 JSON route recorder/replayer.

Records keyboard holds/releases (WASD, Space, E, arrow keys, etc.) and
optional clicks inside the 1280x720 Roblox canvas into human-readable JSON
files under `routes/`. Supports simultaneous keys (e.g., W+D or W+Space).
"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Callable, Optional

from pynput import keyboard, mouse

from core.config import (
    LOBBY_DESTINATIONS,
    ROBLOX_TARGET_HEIGHT,
    ROBLOX_TARGET_WIDTH,
    ROUTES_DIR,
)

# Keys ignored during recording (hotkeys / OS control keys)
IGNORED_RECORD_KEYS = {
    keyboard.Key.f6,
    keyboard.Key.f7,
    keyboard.Key.f8,
}

SPECIAL_KEY_MAP: dict[str, keyboard.Key] = {
    "space": keyboard.Key.space,
    "enter": keyboard.Key.enter,
    "tab": keyboard.Key.tab,
    "esc": keyboard.Key.esc,
    "shift": keyboard.Key.shift,
    "shift_l": keyboard.Key.shift_l,
    "shift_r": keyboard.Key.shift_r,
    "ctrl": keyboard.Key.ctrl,
    "ctrl_l": keyboard.Key.ctrl_l,
    "ctrl_r": keyboard.Key.ctrl_r,
    "alt": keyboard.Key.alt,
    "up": keyboard.Key.up,
    "down": keyboard.Key.down,
    "left": keyboard.Key.left,
    "right": keyboard.Key.right,
}

REVERSE_SPECIAL_KEY_MAP: dict[keyboard.Key, str] = {
    v: k for k, v in SPECIAL_KEY_MAP.items()
}


def _serialize_key(key: keyboard.Key | keyboard.KeyCode) -> Optional[str]:
    if isinstance(key, keyboard.Key):
        if key in IGNORED_RECORD_KEYS:
            return None
        return REVERSE_SPECIAL_KEY_MAP.get(key)
    if isinstance(key, keyboard.KeyCode) and key.char:
        return key.char.lower()
    return None


def _deserialize_key(name: str) -> Optional[keyboard.Key | str]:
    lower = name.strip().lower()
    if not lower:
        return None
    if lower in SPECIAL_KEY_MAP:
        return SPECIAL_KEY_MAP[lower]
    if len(lower) == 1:
        return lower
    return None


class LobbyNavigator:
    """Records, stores, and replays JSON movement routes for lobby areas."""

    def __init__(
        self,
        routes_dir: Path = ROUTES_DIR,
        get_canvas_origin: Optional[Callable[[], tuple[int, int]]] = None,
        on_status: Optional[Callable[[str], None]] = None,
    ) -> None:
        self._routes_dir = Path(routes_dir)
        self._routes_dir.mkdir(parents=True, exist_ok=True)
        self._get_canvas_origin = get_canvas_origin or (lambda: (0, 0))
        self._on_status = on_status

        self._kb_listener: Optional[keyboard.Listener] = None
        self._mouse_listener: Optional[mouse.Listener] = None
        self._kb_controller = keyboard.Controller()
        self._mouse_controller = mouse.Controller()

        self._recording = False
        self._record_dest = ""
        self._record_steps: list[dict] = []
        self._last_event_time = 0.0
        self._pressed_keys: set[str] = set()

        self._replay_thread: Optional[threading.Thread] = None
        self._stop_replay_event = threading.Event()
        self._lock = threading.Lock()

    @property
    def destinations(self) -> list[str]:
        return list(LOBBY_DESTINATIONS.keys())

    @property
    def is_recording(self) -> bool:
        with self._lock:
            return self._recording

    @property
    def is_replaying(self) -> bool:
        with self._lock:
            return self._replay_thread is not None and self._replay_thread.is_alive()

    def _emit(self, message: str) -> None:
        if self._on_status is not None:
            self._on_status(message)

    def get_route_path(self, destination: str) -> Path:
        filename = LOBBY_DESTINATIONS.get(
            destination,
            f"{destination.lower().replace(' ', '_')}.json",
        )
        return self._routes_dir / filename

    def get_route_step_count(self, destination: str) -> int:
        path = self.get_route_path(destination)
        if not path.exists():
            return 0
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return len(data.get("steps", []))
            if isinstance(data, list):
                return len(data)
        except Exception:
            return 0
        return 0

    def load_route(self, destination: str) -> list[dict]:
        path = self.get_route_path(destination)
        if not path.exists():
            return []
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                steps = data.get("steps", [])
                return steps if isinstance(steps, list) else []
            if isinstance(data, list):
                return data
        except Exception as exc:
            self._emit(f"Failed to load route '{destination}': {exc}")
        return []

    def save_route(self, destination: str, steps: list[dict]) -> Path:
        path = self.get_route_path(destination)
        payload = {
            "destination": destination,
            "canvas": [ROBLOX_TARGET_WIDTH, ROBLOX_TARGET_HEIGHT],
            "steps": steps,
        }
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return path

    def start_recording(self, destination: str) -> bool:
        """Start recording keyboard & canvas-relative click events."""
        if self.is_replaying:
            self._emit("Stop replay before recording.")
            return False

        with self._lock:
            if self._recording:
                return False
            self._recording = True
            self._record_dest = destination
            self._record_steps = []
            self._pressed_keys = set()
            self._last_event_time = time.monotonic()

        self._kb_listener = keyboard.Listener(
            on_press=self._on_record_key_press,
            on_release=self._on_record_key_release,
        )
        self._mouse_listener = mouse.Listener(on_click=self._on_record_click)
        self._kb_listener.daemon = True
        self._mouse_listener.daemon = True
        self._kb_listener.start()
        self._mouse_listener.start()

        self._emit(f"Recording '{destination}'... (Press F7 to stop & save)")
        return True

    def stop_recording(self) -> tuple[bool, str]:
        """Stop recording and write the captured steps to JSON."""
        with self._lock:
            if not self._recording:
                return False, "Not recording."
            self._recording = False
            dest = self._record_dest
            steps = list(self._record_steps)
            kb_listener = self._kb_listener
            mouse_listener = self._mouse_listener
            self._kb_listener = None
            self._mouse_listener = None

        if kb_listener is not None:
            kb_listener.stop()
        if mouse_listener is not None:
            mouse_listener.stop()

        path = self.save_route(dest, steps)
        msg = f"Saved {len(steps)} steps to routes/{path.name}."
        self._emit(msg)
        return True, msg

    def _next_delay(self) -> float:
        now = time.monotonic()
        delay = max(0.0, round(now - self._last_event_time, 3))
        self._last_event_time = now
        return delay

    def _on_record_key_press(self, key: keyboard.Key | keyboard.KeyCode) -> None:
        if not self._recording:
            return
        name = _serialize_key(key)
        if name is None:
            return
        with self._lock:
            if name in self._pressed_keys:
                return  # Ignore OS key-repeat events while held
            self._pressed_keys.add(name)
            self._record_steps.append(
                {
                    "delay": self._next_delay(),
                    "action": "key_down",
                    "key": name,
                }
            )

    def _on_record_key_release(self, key: keyboard.Key | keyboard.KeyCode) -> None:
        if not self._recording:
            return
        name = _serialize_key(key)
        if name is None:
            return
        with self._lock:
            self._pressed_keys.discard(name)
            self._record_steps.append(
                {
                    "delay": self._next_delay(),
                    "action": "key_up",
                    "key": name,
                }
            )

    def _on_record_click(
        self,
        x: int,
        y: int,
        button: mouse.Button,
        pressed: bool,
    ) -> None:
        if not self._recording or not pressed:
            return
        ox, oy = self._get_canvas_origin()
        rx = int(x - ox)
        ry = int(y - oy)
        # Only record clicks inside the 1280x720 Roblox canvas
        if not (0 <= rx < ROBLOX_TARGET_WIDTH and 0 <= ry < ROBLOX_TARGET_HEIGHT):
            return
        btn_name = "left" if button == mouse.Button.left else "right"
        with self._lock:
            self._record_steps.append(
                {
                    "delay": self._next_delay(),
                    "action": "click",
                    "x": rx,
                    "y": ry,
                    "button": btn_name,
                }
            )

    def replay(self, destination: str) -> bool:
        """Replay the saved JSON route for `destination` in a daemon thread."""
        if self.is_recording:
            self._emit("Stop recording before replaying.")
            return False

        steps = self.load_route(destination)
        if not steps:
            self._emit(f"No route recorded for '{destination}' yet.")
            return False

        # Capture canvas origin on the calling (GUI) thread so Tkinter is never
        # touched from the background replay worker thread.
        origin = self._get_canvas_origin()

        with self._lock:
            if self._replay_thread is not None and self._replay_thread.is_alive():
                return False
            self._stop_replay_event.clear()
            self._replay_thread = threading.Thread(
                target=self._replay_worker,
                args=(destination, steps, origin),
                daemon=True,
            )
            self._replay_thread.start()
        return True

    def stop_replay(self) -> bool:
        """Immediately signal replay to stop and release any held keys."""
        with self._lock:
            was_active = self._replay_thread is not None and self._replay_thread.is_alive()
            self._stop_replay_event.set()
        return was_active

    def _move_cursor_smooth(
        self,
        tx: int,
        ty: int,
        duration: float = 0.22,
        steps: int = 14,
    ) -> bool:
        """Smoothly glide the cursor from its current position to (tx, ty).

        Returns False if replay was stopped mid-move (F8 / Stop).
        """
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        pt = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        sx, sy = pt.x, pt.y

        for i in range(1, steps + 1):
            if self._stop_replay_event.is_set():
                return False
            t = i / steps
            # Ease-out curve for natural deceleration onto the target button
            eased = 1.0 - (1.0 - t) * (1.0 - t)
            nx = int(round(sx + (tx - sx) * eased))
            ny = int(round(sy + (ty - sy) * eased))
            user32.SetCursorPos(nx, ny)
            time.sleep(duration / steps)

        user32.SetCursorPos(int(tx), int(ty))
        return True

    def _roblox_click(self, tx: int, ty: int, button_name: str = "left") -> None:
        """Glide smoothly to the button, hover, press/hold/release, and settle."""
        import ctypes

        user32 = ctypes.windll.user32
        MOUSEEVENTF_MOVE = 0x0001
        down_flag = 0x0002 if button_name == "left" else 0x0008
        up_flag = 0x0004 if button_name == "left" else 0x0010

        # 1. Smoothly move cursor to the button
        if not self._move_cursor_smooth(int(tx), int(ty), duration=0.22, steps=14):
            return

        # 2. Tiny relative mouse_event nudge + hover settle so Roblox highlights the button
        user32.mouse_event(MOUSEEVENTF_MOVE, 1, 0, 0, 0)
        time.sleep(0.02)
        user32.mouse_event(MOUSEEVENTF_MOVE, -1, 0, 0, 0)
        if self._stop_replay_event.wait(0.18):
            return

        # 3. Deliberate press, hold, release
        user32.mouse_event(down_flag, 0, 0, 0, 0)
        time.sleep(0.08)
        user32.mouse_event(up_flag, 0, 0, 0, 0)

        # 4. Post-click settle so Roblox UI animations/menus finish opening
        self._stop_replay_event.wait(0.22)

    def _replay_worker(
        self,
        destination: str,
        steps: list[dict],
        origin: tuple[int, int],
    ) -> None:
        held_keys: list[keyboard.Key | str] = []
        ox, oy = origin
        self._emit(f"Replaying '{destination}' ({len(steps)} steps)...")
        try:
            for step in steps:
                if self._stop_replay_event.is_set():
                    break
                delay = float(step.get("delay", 0.0))
                if delay > 0 and self._stop_replay_event.wait(delay):
                    break

                action = step.get("action")
                if action == "key_down":
                    key_obj = _deserialize_key(str(step.get("key", "")))
                    if key_obj is not None:
                        self._kb_controller.press(key_obj)
                        if key_obj not in held_keys:
                            held_keys.append(key_obj)
                elif action == "key_up":
                    key_obj = _deserialize_key(str(step.get("key", "")))
                    if key_obj is not None:
                        self._kb_controller.release(key_obj)
                        if key_obj in held_keys:
                            held_keys.remove(key_obj)
                elif action == "click":
                    tx = ox + int(step.get("x", 0))
                    ty = oy + int(step.get("y", 0))
                    btn_name = "left" if step.get("button", "left") == "left" else "right"
                    self._roblox_click(tx, ty, btn_name)

            if self._stop_replay_event.is_set():
                self._emit(f"Replay stopped for '{destination}'.")
            else:
                self._emit(f"Replay complete: '{destination}'.")
        finally:
            # Always release every held key so movement never gets stuck
            for key_obj in held_keys:
                try:
                    self._kb_controller.release(key_obj)
                except Exception:
                    pass
