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

import re

from core.config import (
    LOBBY_DESTINATIONS,
    PROTECTED_WALK_ROUTES,
    ROBLOX_TARGET_HEIGHT,
    ROBLOX_TARGET_WIDTH,
    ROUTE_GUIDES,
    ROUTES_DIR,
)

# Keys ignored during recording (hotkeys / OS control keys)
IGNORED_RECORD_KEYS = {
    keyboard.Key.f6,
    keyboard.Key.f7,
    keyboard.Key.f8,
}

# Tunable click timing constants (seconds) for snappy, Roblox-reliable clicks
CLICK_GLIDE_DURATION = 0.08
CLICK_GLIDE_STEPS = 8
CLICK_NUDGE_SETTLE = 0.01
CLICK_HOVER_SETTLE = 0.09
CLICK_HOLD_DURATION = 0.04
CLICK_POST_SETTLE = 0.05
# Pre-press overhead subtracted from each click's recorded delay
CLICK_PRE_OVERHEAD = CLICK_GLIDE_DURATION + CLICK_NUDGE_SETTLE + CLICK_HOVER_SETTLE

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

    def _load_custom_guides(self) -> dict[str, str]:
        """Discover user-created custom JSON files inside routes/."""
        known_files = set(PROTECTED_WALK_ROUTES.values()) | set(ROUTE_GUIDES.values())
        custom: dict[str, str] = {}
        if not self._routes_dir.exists():
            return custom
        for path in sorted(self._routes_dir.glob("*.json")):
            if path.name in known_files:
                continue
            label = path.stem
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(data, dict) and str(data.get("destination", "")).strip():
                    label = str(data["destination"]).strip()
            except Exception:
                pass
            if label in PROTECTED_WALK_ROUTES or label in ROUTE_GUIDES:
                label = path.stem
            custom[label] = path.name
        return custom

    def list_recorder_guides(self) -> list[str]:
        """Return all built-in recorder guides plus any custom JSON files in routes/."""
        guides = list(ROUTE_GUIDES.keys())
        for label in self._load_custom_guides():
            if label not in guides:
                guides.append(label)
        return guides

    def add_custom_guide(self, raw_name: str) -> tuple[bool, str, str]:
        """Create a new custom JSON route file in routes/ and return (ok, label, msg)."""
        label = raw_name.strip()
        if not label:
            return False, "", "Guide name cannot be empty."
        if label in PROTECTED_WALK_ROUTES:
            return False, "", f"'{label}' is a protected baked walk route."

        slug = re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")
        if not slug:
            return False, "", "Guide name must contain letters or numbers."
        filename = f"{slug}.json"
        if filename in PROTECTED_WALK_ROUTES.values():
            return False, "", f"'{filename}' is a protected baked walk route."

        path = self._routes_dir / filename
        if not path.exists():
            payload = {
                "destination": label,
                "canvas": [ROBLOX_TARGET_WIDTH, ROBLOX_TARGET_HEIGHT],
                "steps": [],
            }
            path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            msg = f"Created custom guide '{label}' (routes/{filename})."
        else:
            msg = f"Selected existing guide '{label}' (routes/{filename})."

        LOBBY_DESTINATIONS[label] = filename
        self._emit(msg)
        return True, label, msg

    def delete_guide(self, label: str) -> tuple[bool, str]:
        """Delete a guide's JSON file from routes/ (refuses protected walk routes)."""
        if label in PROTECTED_WALK_ROUTES:
            msg = f"Cannot delete protected walk route '{label}'."
            self._emit(msg)
            return False, msg

        path = self.get_route_path(label)
        if path.name in PROTECTED_WALK_ROUTES.values():
            msg = f"Cannot delete protected walk route '{label}'."
            self._emit(msg)
            return False, msg

        existed = path.exists()
        if existed:
            path.unlink()
        if label not in ROUTE_GUIDES:
            LOBBY_DESTINATIONS.pop(label, None)
            msg = f"Deleted custom guide '{label}' (routes/{path.name})."
        elif existed:
            msg = f"Cleared recording for '{label}' (routes/{path.name})."
        else:
            msg = f"No saved file to delete for '{label}'."
        self._emit(msg)
        return True, msg

    def get_route_path(self, destination: str) -> Path:
        if destination in LOBBY_DESTINATIONS:
            return self._routes_dir / LOBBY_DESTINATIONS[destination]
        custom = self._load_custom_guides()
        if destination in custom:
            return self._routes_dir / custom[destination]
        slug = re.sub(r"[^a-z0-9]+", "_", destination.lower()).strip("_")
        return self._routes_dir / f"{slug or 'custom'}.json"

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
        self._mouse_listener = mouse.Listener(
            on_click=self._on_record_click,
            on_scroll=self._on_record_scroll,
        )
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

    def _on_record_scroll(
        self,
        x: int,
        y: int,
        dx: int,
        dy: int,
    ) -> None:
        if not self._recording:
            return
        if dx == 0 and dy == 0:
            return
        ox, oy = self._get_canvas_origin()
        rx = int(x - ox)
        ry = int(y - oy)
        # Only record scrolls inside the 1280x720 Roblox canvas
        if not (0 <= rx < ROBLOX_TARGET_WIDTH and 0 <= ry < ROBLOX_TARGET_HEIGHT):
            return
        with self._lock:
            self._record_steps.append(
                {
                    "delay": self._next_delay(),
                    "action": "scroll",
                    "x": rx,
                    "y": ry,
                    "dx": int(dx),
                    "dy": int(dy),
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

    def replay_sequence(
        self,
        destinations: list[str],
        gap_delay: float = 0.2,
    ) -> bool:
        """Chain multiple recorded route guides sequentially in one daemon thread.

        Composes walk routes and modular menu macros seamlessly (e.g.,
        ['Play', 'Play - Story: Hidden Village', 'Play - Stage: 1', ...]).
        Skips empty/missing guides? No—returns False if no valid steps exist.
        """
        if self.is_recording:
            self._emit("Stop recording before replaying.")
            return False

        combined: list[dict] = []
        for idx, dest in enumerate(destinations):
            steps = self.load_route(dest)
            if not steps:
                self._emit(f"Missing route guide '{dest}' in sequence.")
                return False
            if idx > 0 and gap_delay > 0:
                first = dict(steps[0])
                first["delay"] = max(float(first.get("delay", 0.0)), gap_delay)
                combined.append(first)
                combined.extend(steps[1:])
            else:
                combined.extend(steps)

        if not combined:
            self._emit("No steps found in sequence.")
            return False

        origin = self._get_canvas_origin()
        label = " -> ".join(destinations)
        with self._lock:
            if self._replay_thread is not None and self._replay_thread.is_alive():
                return False
            self._stop_replay_event.clear()
            self._replay_thread = threading.Thread(
                target=self._replay_worker,
                args=(label, combined, origin),
                daemon=True,
            )
            self._replay_thread.start()
        return True

    def replay_steps(self, label: str, steps: list[dict]) -> bool:
        """Replay an arbitrary baked list of steps in a daemon thread."""
        if self.is_recording:
            self._emit("Stop recording before replaying.")
            return False
        if not steps:
            return False

        origin = self._get_canvas_origin()
        with self._lock:
            if self._replay_thread is not None and self._replay_thread.is_alive():
                return False
            self._stop_replay_event.clear()
            self._replay_thread = threading.Thread(
                target=self._replay_worker,
                args=(label, steps, origin),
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
        duration: float = CLICK_GLIDE_DURATION,
        steps: int = CLICK_GLIDE_STEPS,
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

        step_delay = duration / max(1, steps)
        for i in range(1, steps + 1):
            if self._stop_replay_event.is_set():
                return False
            t = i / steps
            # Ease-out curve for natural deceleration onto the target button
            eased = 1.0 - (1.0 - t) * (1.0 - t)
            nx = int(round(sx + (tx - sx) * eased))
            ny = int(round(sy + (ty - sy) * eased))
            user32.SetCursorPos(nx, ny)
            time.sleep(step_delay)

        user32.SetCursorPos(int(tx), int(ty))
        return True

    def _roblox_click(self, tx: int, ty: int, button_name: str = "left") -> float:
        """Glide smoothly to the button, hover, press/hold/release, and settle.

        Returns the post-press elapsed time (hold + post-click settle) so the
        replay loop can subtract it from the next step's recorded delay.
        """
        import ctypes

        user32 = ctypes.windll.user32
        MOUSEEVENTF_MOVE = 0x0001
        down_flag = 0x0002 if button_name == "left" else 0x0008
        up_flag = 0x0004 if button_name == "left" else 0x0010

        # 1. Smoothly move cursor to the button
        if not self._move_cursor_smooth(
            int(tx),
            int(ty),
            duration=CLICK_GLIDE_DURATION,
            steps=CLICK_GLIDE_STEPS,
        ):
            return 0.0

        # 2. Tiny relative mouse_event nudge + hover settle so Roblox highlights the button
        user32.mouse_event(MOUSEEVENTF_MOVE, 1, 0, 0, 0)
        time.sleep(CLICK_NUDGE_SETTLE)
        user32.mouse_event(MOUSEEVENTF_MOVE, -1, 0, 0, 0)
        if self._stop_replay_event.wait(CLICK_HOVER_SETTLE):
            return 0.0

        # 3. Deliberate press, hold, release
        post_press_start = time.monotonic()
        user32.mouse_event(down_flag, 0, 0, 0, 0)
        time.sleep(CLICK_HOLD_DURATION)
        user32.mouse_event(up_flag, 0, 0, 0, 0)

        # 4. Brief post-click settle so Roblox UI animations/menus begin opening
        self._stop_replay_event.wait(CLICK_POST_SETTLE)
        return max(0.0, time.monotonic() - post_press_start)

    def _roblox_scroll(self, tx: int, ty: int, dx: int, dy: int) -> None:
        """Move cursor over target ScrollingFrame and dispatch wheel ticks."""
        import ctypes

        user32 = ctypes.windll.user32
        MOUSEEVENTF_WHEEL = 0x0800
        MOUSEEVENTF_HWHEEL = 0x1000
        WHEEL_DELTA = 120

        user32.SetCursorPos(int(tx), int(ty))
        if self._stop_replay_event.wait(0.015):
            return
        if dy != 0:
            user32.mouse_event(MOUSEEVENTF_WHEEL, 0, 0, int(dy * WHEEL_DELTA), 0)
        if dx != 0:
            user32.mouse_event(MOUSEEVENTF_HWHEEL, 0, 0, int(dx * WHEEL_DELTA), 0)

    def _replay_worker(
        self,
        destination: str,
        steps: list[dict],
        origin: tuple[int, int],
    ) -> None:
        held_keys: list[keyboard.Key | str] = []
        ox, oy = origin
        last_post_overhead = 0.0
        self._emit(f"Replaying '{destination}' ({len(steps)} steps)...")
        try:
            for step in steps:
                if self._stop_replay_event.is_set():
                    break
                action = step.get("action")
                delay = float(step.get("delay", 0.0)) - last_post_overhead
                last_post_overhead = 0.0
                if action == "click":
                    delay -= CLICK_PRE_OVERHEAD
                if delay > 0 and self._stop_replay_event.wait(delay):
                    break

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
                    last_post_overhead = self._roblox_click(tx, ty, btn_name)
                elif action == "scroll":
                    tx = ox + int(step.get("x", 0))
                    ty = oy + int(step.get("y", 0))
                    self._roblox_scroll(tx, ty, int(step.get("dx", 0)), int(step.get("dy", 0)))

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
