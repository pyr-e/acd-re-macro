"""Unit Manager presets, storage, and step runner for ACD:RE Macro v0.4.

Presets are keyed by map name (decoupled from difficulty/mode) and stored in
`unit_presets.json`. Each unit action automatically clicks TOP_RIGHT_POS to
close any open unit GUI and clear hover enlargement, except while actively
polling `maxedout.png` where it parks move-only until maxed and then clicks.
"""

from __future__ import annotations

import ctypes
import json
import threading
import time
from pathlib import Path
from typing import Any, Callable, Optional

from pynput import keyboard

from core.config import (
    MAXED_POLL_INTERVAL,
    TOP_RIGHT_POS,
    UNIT_PRESETS_FILE,
    UNIT_SLOT_COUNT,
)

ACTION_TYPES: list[str] = [
    "place",
    "upgrade_top",
    "upgrade_bottom",
    "auto_upgrade_top",
    "auto_upgrade_bottom",
    "wait",
    "sell",
]

ACTION_LABELS: dict[str, str] = {
    "place": "Place",
    "upgrade_top": "Upgrade Top",
    "upgrade_bottom": "Upgrade Bottom",
    "auto_upgrade_top": "Auto-Up Top",
    "auto_upgrade_bottom": "Auto-Up Bottom",
    "wait": "Wait",
    "sell": "Sell",
}

LABEL_TO_ACTION: dict[str, str] = {v: k for k, v in ACTION_LABELS.items()}

KEYBIND_FIELDS: list[tuple[str, str]] = [
    ("upgrade_top", "Upgrade Top"),
    ("upgrade_bottom", "Upgrade Bottom"),
    ("auto_upgrade_top", "Auto-Up Top"),
    ("auto_upgrade_bottom", "Auto-Up Bottom"),
    ("sell", "Sell"),
]

DEFAULT_KEYBINDS: dict[str, str] = {k: "" for k, _ in KEYBIND_FIELDS}

UNIT_ACTION_SETTLE = 0.22
KEY_HOLD_DURATION = 0.05
CLICK_HOLD_DURATION = 0.04


def default_slot_caps() -> dict[str, int]:
    return {str(i): 1 for i in range(1, UNIT_SLOT_COUNT + 1)}


def load_unit_presets(path: Path = UNIT_PRESETS_FILE) -> dict[str, dict[str, Any]]:
    """Load all map unit presets from disk."""
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_unit_presets(
    presets: dict[str, dict[str, Any]],
    path: Path = UNIT_PRESETS_FILE,
) -> None:
    """Persist all map unit presets to disk."""
    path.write_text(json.dumps(presets, indent=2), encoding="utf-8")


def _normalize_preset_dict(raw: Any) -> dict[str, Any]:
    caps = default_slot_caps()
    if isinstance(raw, dict) and isinstance(raw.get("slot_caps"), dict):
        for i in range(1, UNIT_SLOT_COUNT + 1):
            key = str(i)
            try:
                caps[key] = max(0, int(raw["slot_caps"].get(key, 1)))
            except Exception:
                caps[key] = 1
    steps = list(raw.get("steps", [])) if isinstance(raw, dict) else []
    return {"slot_caps": caps, "steps": steps}


def _get_map_bucket(
    presets: dict[str, Any],
    map_name: str,
) -> dict[str, dict[str, Any]]:
    """Return normalized `{preset_name: preset}` dict for `map_name`."""
    raw = presets.get(map_name)
    if not isinstance(raw, dict) or not raw:
        return {}
    return {
        str(name): _normalize_preset_dict(data)
        for name, data in raw.items()
        if isinstance(data, dict)
    }


def list_preset_names(presets: dict[str, Any], map_name: str) -> list[str]:
    """Return sorted named presets saved for `map_name` (empty list if none)."""
    bucket = _get_map_bucket(presets, map_name)
    return sorted(bucket.keys())


def get_map_preset(
    presets: dict[str, Any],
    map_name: str,
    preset_name: str,
) -> dict[str, Any]:
    """Return a normalized copy of `preset_name` for `map_name` (or empty preset)."""
    bucket = _get_map_bucket(presets, map_name)
    if preset_name in bucket:
        return _normalize_preset_dict(bucket[preset_name])
    return _normalize_preset_dict({})


def set_map_preset(
    presets: dict[str, Any],
    map_name: str,
    preset_name: str,
    data: dict[str, Any],
) -> bool:
    """Save `data` under `presets[map_name][preset_name]` cleanly."""
    clean_name = preset_name.strip()
    if not clean_name:
        return False
    bucket = _get_map_bucket(presets, map_name)
    bucket[clean_name] = _normalize_preset_dict(data)
    presets[map_name] = bucket
    return True


def rename_map_preset(
    presets: dict[str, Any],
    map_name: str,
    old_name: str,
    new_name: str,
) -> tuple[bool, str]:
    """Rename `old_name` to `new_name` under `map_name`."""
    clean_new = new_name.strip()
    if not clean_new:
        return False, "Preset name cannot be empty."
    bucket = _get_map_bucket(presets, map_name)
    if old_name not in bucket:
        return False, f"Preset '{old_name}' not found."
    if clean_new == old_name:
        return False, "Name is unchanged."
    if clean_new in bucket:
        return False, f"Preset '{clean_new}' already exists."
    bucket[clean_new] = bucket.pop(old_name)
    presets[map_name] = bucket
    return True, f"Renamed '{old_name}' to '{clean_new}'."


def delete_map_preset(
    presets: dict[str, Any],
    map_name: str,
    preset_name: str,
) -> bool:
    """Delete `preset_name` under `map_name`; return True if removed."""
    bucket = _get_map_bucket(presets, map_name)
    if preset_name not in bucket:
        return False
    del bucket[preset_name]
    if bucket:
        presets[map_name] = bucket
    else:
        presets.pop(map_name, None)
    return True


def get_placed_units(steps: list[dict[str, Any]]) -> list[tuple[int, int, int, int]]:
    """Return list of (unit_number_1based, x, y, slot) for all Place steps."""
    units: list[tuple[int, int, int, int]] = []
    for step in steps:
        if step.get("action") == "place":
            units.append(
                (
                    len(units) + 1,
                    int(step.get("x", 0)),
                    int(step.get("y", 0)),
                    int(step.get("slot", 1)),
                )
            )
    return units


def format_step(step: dict[str, Any], index: int, place_rank: Optional[int] = None) -> str:
    """Format a unit preset step into a compact readable line."""
    action = str(step.get("action", ""))
    label = ACTION_LABELS.get(action, action)
    if action == "place":
        tag = f"  -> Unit #{place_rank}" if place_rank else ""
        return (
            f"#{index}  {label:<15} Slot {step.get('slot', 1)}  "
            f"@ ({step.get('x', 0)}, {step.get('y', 0)}){tag}"
        )
    if action in ("upgrade_top", "upgrade_bottom"):
        target = f"Unit #{step.get('unit', 1)}"
        mode = "Until MAX" if step.get("until_max") else f"x{step.get('times', 1)}"
        return f"#{index}  {label:<15} {target}  ({mode})"
    if action in ("auto_upgrade_top", "auto_upgrade_bottom"):
        target = f"Unit #{step.get('unit', 1)}"
        suffix = "  (Until MAX)" if step.get("wait_max") else ""
        return f"#{index}  {label:<15} {target}{suffix}"
    if action == "sell":
        return f"#{index}  {label:<15} Unit #{step.get('unit', 1)}"
    if action == "wait":
        return f"#{index}  {label:<15} {float(step.get('seconds', 1.0)):.1f}s"
    return f"#{index}  {label}"


def move_cursor_abs(x: int, y: int) -> None:
    """Move cursor directly to screen coordinates (x, y) without clicking."""
    ctypes.windll.user32.SetCursorPos(int(x), int(y))


def click_abs(x: int, y: int) -> None:
    """Move to screen coordinates (x, y) and perform a deliberate left click."""
    user32 = ctypes.windll.user32
    MOUSEEVENTF_MOVE = 0x0001
    MOUSEEVENTF_LEFTDOWN = 0x0002
    MOUSEEVENTF_LEFTUP = 0x0004
    user32.SetCursorPos(int(x), int(y))
    time.sleep(0.03)
    user32.mouse_event(MOUSEEVENTF_MOVE, 1, 0, 0, 0)
    time.sleep(0.01)
    user32.mouse_event(MOUSEEVENTF_MOVE, -1, 0, 0, 0)
    time.sleep(0.06)
    user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    time.sleep(CLICK_HOLD_DURATION)
    user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)


def _resolve_key(name: str) -> Optional[keyboard.Key | str]:
    clean = name.strip().lower()
    if not clean:
        return None
    special = {
        "space": keyboard.Key.space,
        "enter": keyboard.Key.enter,
        "tab": keyboard.Key.tab,
        "esc": keyboard.Key.esc,
        "shift": keyboard.Key.shift,
        "ctrl": keyboard.Key.ctrl,
        "alt": keyboard.Key.alt,
    }
    if clean in special:
        return special[clean]
    if len(clean) == 1:
        return clean
    return None


def _tap_key(kb: keyboard.Controller, name: str) -> bool:
    key_obj = _resolve_key(name)
    if key_obj is None:
        return False
    kb.press(key_obj)
    time.sleep(KEY_HOLD_DURATION)
    kb.release(key_obj)
    return True


def _interruptible_sleep(
    seconds: float,
    stop_event: threading.Event,
    should_abort: Callable[[], bool],
) -> bool:
    """Sleep up to `seconds`; return True if interrupted by stop or abort."""
    deadline = time.monotonic() + max(0.0, seconds)
    while time.monotonic() < deadline:
        if stop_event.is_set() or should_abort():
            return True
        remaining = deadline - time.monotonic()
        stop_event.wait(min(0.1, remaining))
    return stop_event.is_set() or should_abort()


def run_unit_preset(
    preset: dict[str, Any],
    keybinds: dict[str, str],
    canvas_origin: tuple[int, int],
    stop_event: threading.Event,
    should_abort: Callable[[], bool],
    check_maxed_out: Callable[[], bool],
    on_log: Optional[Callable[[str], None]] = None,
) -> bool:
    """Execute a map's unit preset inside the 1280x720 Roblox canvas.

    Returns True if all steps finished normally, False if stopped or aborted
    (e.g. by F8 or match-end `rewards.png`).
    """
    steps: list[dict[str, Any]] = list(preset.get("steps", []))
    if not steps:
        return True

    slot_caps: dict[str, int] = preset.get("slot_caps", default_slot_caps())
    placed_counts: dict[int, int] = {}
    placed_coords: dict[int, tuple[int, int]] = {}
    ox, oy = canvas_origin
    top_right_abs = (ox + TOP_RIGHT_POS[0], oy + TOP_RIGHT_POS[1])
    kb = keyboard.Controller()

    def _log(msg: str) -> None:
        if on_log is not None:
            on_log(msg)

    unit_counter = 0
    for idx, step in enumerate(steps, start=1):
        if stop_event.is_set() or should_abort():
            return False

        action = str(step.get("action", ""))
        if action == "wait":
            secs = float(step.get("seconds", 1.0))
            _log(f"Units: step #{idx} wait {secs:.1f}s")
            if _interruptible_sleep(secs, stop_event, should_abort):
                return False
            continue

        if action == "place":
            slot = int(step.get("slot", 1))
            cap = int(slot_caps.get(str(slot), 1))
            current = placed_counts.get(slot, 0)
            unit_counter += 1
            rx, ry = int(step.get("x", 0)), int(step.get("y", 0))
            placed_coords[unit_counter] = (rx, ry)

            if current >= cap:
                _log(f"Units: step #{idx} skipped Slot {slot} (cap {cap} reached).")
                continue

            _log(f"Units: placing Slot {slot} as Unit #{unit_counter} @ ({rx}, {ry})")
            if not _tap_key(kb, str(slot)):
                _log(f"Units: invalid slot '{slot}'.")
                continue
            if _interruptible_sleep(0.12, stop_event, should_abort):
                return False
            click_abs(ox + rx, oy + ry)
            placed_counts[slot] = current + 1
            if _interruptible_sleep(UNIT_ACTION_SETTLE, stop_event, should_abort):
                return False
            click_abs(*top_right_abs)
            if _interruptible_sleep(0.12, stop_event, should_abort):
                return False
            continue

        unit_num = int(step.get("unit", 1))
        coords = placed_coords.get(unit_num)
        if coords is None:
            _log(f"Units: step #{idx} skipped — Unit #{unit_num} has no placement coords.")
            continue
        ux, uy = ox + coords[0], oy + coords[1]

        if action in ("auto_upgrade_top", "auto_upgrade_bottom", "sell"):
            key_name = str(keybinds.get(action, "")).strip()
            if not key_name:
                _log(f"Units: step #{idx} skipped — keybind '{ACTION_LABELS[action]}' is blank.")
                continue
            wait_for_max = (
                action in ("auto_upgrade_top", "auto_upgrade_bottom")
                and bool(step.get("wait_max", False))
            )
            _log(
                f"Units: {ACTION_LABELS[action]} Unit #{unit_num}"
                + (" (Until MAX)" if wait_for_max else "")
            )
            click_abs(ux, uy)
            if _interruptible_sleep(0.15, stop_event, should_abort):
                return False
            _tap_key(kb, key_name)
            if _interruptible_sleep(UNIT_ACTION_SETTLE, stop_event, should_abort):
                return False

            if wait_for_max:
                # Move-only park clears hover enlargement while keeping the unit GUI open
                move_cursor_abs(*top_right_abs)
                while not (stop_event.is_set() or should_abort()):
                    if check_maxed_out():
                        _log(f"Units: Unit #{unit_num} reached MAXED OUT.")
                        break
                    if _interruptible_sleep(MAXED_POLL_INTERVAL, stop_event, should_abort):
                        return False
                if stop_event.is_set() or should_abort():
                    return False

            click_abs(*top_right_abs)
            if _interruptible_sleep(0.12, stop_event, should_abort):
                return False
            continue

        if action in ("upgrade_top", "upgrade_bottom"):
            key_name = str(keybinds.get(action, "")).strip()
            if not key_name:
                _log(f"Units: step #{idx} skipped — keybind '{ACTION_LABELS[action]}' is blank.")
                continue
            until_max = bool(step.get("until_max", False))
            times = max(1, int(step.get("times", 1)))
            _log(
                f"Units: {ACTION_LABELS[action]} Unit #{unit_num} "
                f"({'Until MAX' if until_max else f'x{times}'})"
            )
            click_abs(ux, uy)
            if _interruptible_sleep(0.15, stop_event, should_abort):
                return False

            if until_max:
                # Park move-only so the unit GUI stays open while polling maxedout.png
                move_cursor_abs(*top_right_abs)
                while not (stop_event.is_set() or should_abort()):
                    if check_maxed_out():
                        _log(f"Units: Unit #{unit_num} is MAXED OUT.")
                        break
                    _tap_key(kb, key_name)
                    if _interruptible_sleep(MAXED_POLL_INTERVAL, stop_event, should_abort):
                        return False
            else:
                for _ in range(times):
                    if stop_event.is_set() or should_abort():
                        return False
                    _tap_key(kb, key_name)
                    if _interruptible_sleep(0.18, stop_event, should_abort):
                        return False

            if stop_event.is_set() or should_abort():
                return False
            click_abs(*top_right_abs)
            if _interruptible_sleep(0.12, stop_event, should_abort):
                return False
            continue

    return not (stop_event.is_set() or should_abort())
