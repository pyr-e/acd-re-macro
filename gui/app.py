"""YouTube-style dark framing GUI for ACD:RE Macro v0.4.

Features a unified always-on-top dark frame with a true 1280x720 physical-pixel
transparent cutout for Roblox (clicks pass straight through; zero HWND embedding),
mouse-release drag auto-align, dedicated Debug window (Template Refresh, Test HSV,
live cursor readout), Unit Manager popup, Match Stats, Lobby Route Recorder (F7),
Auto-Reconnect, and Discord Webhooks.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import json
import threading
import time
from datetime import datetime
from typing import Optional

import customtkinter as ctk
from pynput import mouse as pynput_mouse

from core.config import (
    APP_NAME,
    APP_VERSION,
    BOTTOM_BAR_HEIGHT,
    DRAG_ALIGN_DEBOUNCE_MS,
    DRAG_MOUSE_POLL_MS,
    END_REPLAY_POS,
    LOBBY_AREAS,
    PANIC_HOTKEY_LABEL,
    PLAY_DIFFICULTIES,
    PLAY_STAGES,
    PLAY_STORIES,
    RAID_DIFFICULTIES,
    RAID_MODES,
    CAVERN_DIFFICULTIES,
    CAVERN_TYPES,
    READY_DETECT_TIMEOUT,
    REPLAY_CLICK_SETTLE,
    RIFT_DIFFICULTY_CLICKS,
    REPLAY_HOTKEY_LABEL,
    RIGHT_PANEL_WIDTH,
    ROBLOX_TARGET_HEIGHT,
    ROBLOX_TARGET_WIDTH,
    ROBLOX_TARGET_X,
    ROBLOX_TARGET_Y,
    ROUTE_GUIDES,
    ROUTE_HOTKEY_LABEL,
    SETTINGS_FILE,
    TEMPLATES_DIR,
    TOP_RIGHT_POS,
    TRANSPARENT_KEY,
    UNIT_MAP_NAMES,
    UNIT_SLOT_COUNT,
    WINDOW_POLL_INTERVAL_MS,
    WINDOW_TITLE,
    DEFAULT_MATCH_THRESHOLD,
)
from core.error_logger import log_error
from core.hotkey_handler import GlobalHotkeyHandler
from core.lobby_navigator import LobbyNavigator
from core.macro_engine import MacroEngine
from core.menu_macros import (
    RIFT_SEVEN_ORB_OPTIONS,
    RIFT_TOP_ORB_PRESETS,
    build_menu_steps,
)
from core.reconnect import AutoReconnectManager, launch_roblox_silent
from core.unit_manager import (
    ACTION_LABELS,
    DEFAULT_KEYBINDS,
    KEYBIND_FIELDS,
    LABEL_TO_ACTION,
    click_abs,
    default_slot_caps,
    delete_map_preset,
    format_step,
    get_map_preset,
    get_placed_units,
    list_preset_names,
    load_unit_presets,
    rename_map_preset,
    run_unit_preset,
    save_unit_presets,
    set_map_preset,
)

NO_PRESETS_LABEL = "(no presets)"
from core.vision import (
    detect_end_outcome_in_box,
    detect_template_in_box,
    list_templates,
)
from core.webhook import (
    COLOR_ERROR,
    COLOR_INFO,
    COLOR_SUCCESS,
    COLOR_WARNING,
    DiscordWebhookNotifier,
)
from core.window_manager import (
    WindowInfo,
    find_roblox_window,
    is_left_mouse_down,
    resize_and_align_roblox,
)


def _enable_dpi_awareness() -> None:
    """Keep Windows DPI scaling from distorting the 1280x720 cutout vs Roblox."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def _load_settings() -> dict:
    if not SETTINGS_FILE.exists():
        return {}
    try:
        data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_settings(data: dict) -> None:
    try:
        SETTINGS_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")
    except Exception:
        pass


class DebugWindow(ctk.CTkToplevel):
    """Separate window for telemetry, route guide recording, and live event logs."""

    def __init__(self, master: "MacroApp") -> None:
        super().__init__(master)
        self.title(f"{APP_NAME} — Debug")
        self.geometry("500x640")
        self.minsize(440, 520)
        self.attributes("-topmost", True)
        self.configure(fg_color="#0f1218")
        self.protocol("WM_DELETE_WINDOW", self.hide)
        self._cursor_job: Optional[str] = None

        telemetry = ctk.CTkFrame(self, fg_color="#1c212e", corner_radius=8)
        telemetry.pack(fill="x", padx=12, pady=(12, 8))

        ctk.CTkLabel(
            telemetry,
            text="WINDOW & CANVAS TELEMETRY",
            font=ctk.CTkFont(size=10, weight="bold"),
            text_color="#64748b",
            anchor="w",
        ).pack(fill="x", padx=12, pady=(10, 4))

        self._telemetry_label = ctk.CTkLabel(
            telemetry,
            text="Waiting for data...",
            font=ctk.CTkFont(family="Consolas", size=11),
            text_color="#e2e8f0",
            justify="left",
            anchor="w",
        )
        self._telemetry_label.pack(fill="x", padx=12, pady=(0, 10))

        # ── Route Guide Recorder (dev tool) ────────────────────────────
        rec_card = ctk.CTkFrame(self, fg_color="#1c212e", corner_radius=8)
        rec_card.pack(fill="x", padx=12, pady=(0, 8))

        ctk.CTkLabel(
            rec_card,
            text="ROUTE GUIDE RECORDER (DEV)",
            font=ctk.CTkFont(size=10, weight="bold"),
            text_color="#64748b",
            anchor="w",
        ).pack(fill="x", padx=12, pady=(10, 6))

        guide_row = ctk.CTkFrame(rec_card, fg_color="transparent")
        guide_row.pack(fill="x", padx=12, pady=(0, 6))
        guide_row.grid_columnconfigure(0, weight=1)

        self._guide_menu = ctk.CTkOptionMenu(
            guide_row,
            values=master._get_recorder_display_guides(),
            variable=master._guide_var,
            command=master._on_guide_changed,
            height=28,
            fg_color="#262e40",
            button_color="#334155",
            button_hover_color="#475569",
        )
        self._guide_menu.grid(row=0, column=0, sticky="ew", padx=(0, 6))

        ctk.CTkButton(
            guide_row,
            text="+ New",
            width=58,
            height=28,
            corner_radius=6,
            fg_color="#16a34a",
            hover_color="#15803d",
            font=ctk.CTkFont(size=11, weight="bold"),
            command=master._add_custom_guide,
        ).grid(row=0, column=1, padx=(0, 4))

        ctk.CTkButton(
            guide_row,
            text="Delete",
            width=58,
            height=28,
            corner_radius=6,
            fg_color="#991b1b",
            hover_color="#7f1d1d",
            font=ctk.CTkFont(size=11, weight="bold"),
            command=master._delete_selected_guide,
        ).grid(row=0, column=2)

        self._route_badge = ctk.CTkLabel(
            rec_card,
            text="Guide: Checking...",
            font=ctk.CTkFont(size=11),
            text_color="#94a3b8",
            anchor="w",
        )
        self._route_badge.pack(fill="x", padx=12, pady=(0, 6))

        btn_row = ctk.CTkFrame(rec_card, fg_color="transparent")
        btn_row.pack(fill="x", padx=12, pady=(0, 10))
        btn_row.grid_columnconfigure(0, weight=1)
        btn_row.grid_columnconfigure(1, weight=1)

        self._record_btn = ctk.CTkButton(
            btn_row,
            text=f"Record ({ROUTE_HOTKEY_LABEL})",
            height=30,
            corner_radius=6,
            fg_color="#334155",
            hover_color="#475569",
            font=ctk.CTkFont(size=11, weight="bold"),
            command=master._toggle_recording,
        )
        self._record_btn.grid(row=0, column=0, sticky="ew", padx=(0, 4))

        self._replay_btn = ctk.CTkButton(
            btn_row,
            text=f"Replay ({REPLAY_HOTKEY_LABEL})",
            height=30,
            corner_radius=6,
            fg_color="#2563eb",
            hover_color="#1d4ed8",
            font=ctk.CTkFont(size=11, weight="bold"),
            command=master._replay_route,
        )
        self._replay_btn.grid(row=0, column=1, sticky="ew", padx=(4, 0))

        # ── Image Detection Test (scans ONLY inside the Roblox cutout box) ──
        det_card = ctk.CTkFrame(self, fg_color="#1c212e", corner_radius=8)
        det_card.pack(fill="x", padx=12, pady=(0, 8))

        ctk.CTkLabel(
            det_card,
            text="IMAGE DETECTION TEST (ROBLOX BOX ONLY)",
            font=ctk.CTkFont(size=10, weight="bold"),
            text_color="#64748b",
            anchor="w",
        ).pack(fill="x", padx=12, pady=(10, 6))

        det_row = ctk.CTkFrame(det_card, fg_color="transparent")
        det_row.pack(fill="x", padx=12, pady=(0, 6))
        det_row.grid_columnconfigure(0, weight=1)

        tpl_names = list_templates(TEMPLATES_DIR) or ["(no PNGs in templates/)"]
        self._template_var = ctk.StringVar(value=tpl_names[0])
        self._template_menu = ctk.CTkOptionMenu(
            det_row,
            values=tpl_names,
            variable=self._template_var,
            height=28,
            fg_color="#262e40",
            button_color="#334155",
            button_hover_color="#475569",
        )
        self._template_menu.grid(row=0, column=0, sticky="ew", padx=(0, 6))

        ctk.CTkButton(
            det_row,
            text="Refresh",
            width=64,
            height=28,
            corner_radius=6,
            fg_color="#334155",
            hover_color="#475569",
            font=ctk.CTkFont(size=11, weight="bold"),
            command=self.refresh_templates,
        ).grid(row=0, column=1, padx=(0, 4))

        ctk.CTkButton(
            det_row,
            text="Test Detect",
            width=86,
            height=28,
            corner_radius=6,
            fg_color="#2563eb",
            hover_color="#1d4ed8",
            font=ctk.CTkFont(size=11, weight="bold"),
            command=lambda: master._test_template_detection(self._template_var.get()),
        ).grid(row=0, column=2)

        hsv_row = ctk.CTkFrame(det_card, fg_color="transparent")
        hsv_row.pack(fill="x", padx=12, pady=(0, 6))
        hsv_row.grid_columnconfigure(0, weight=1)

        self._hsv_badge = ctk.CTkLabel(
            hsv_row,
            text="HSV Outcome: Idle",
            font=ctk.CTkFont(size=11),
            text_color="#94a3b8",
            anchor="w",
        )
        self._hsv_badge.grid(row=0, column=0, sticky="ew", padx=(0, 6))

        ctk.CTkButton(
            hsv_row,
            text="Test HSV",
            width=86,
            height=26,
            corner_radius=6,
            fg_color="#7c3aed",
            hover_color="#6d28d9",
            font=ctk.CTkFont(size=11, weight="bold"),
            command=master._test_hsv_outcome,
        ).grid(row=0, column=1)

        self._detect_badge = ctk.CTkLabel(
            det_card,
            text="Detect: Idle (scans 1280x720 cutout box only)",
            font=ctk.CTkFont(size=11),
            text_color="#94a3b8",
            anchor="w",
        )
        self._detect_badge.pack(fill="x", padx=12, pady=(0, 10))

        log_frame = ctk.CTkFrame(self, fg_color="#1c212e", corner_radius=8)
        log_frame.pack(fill="both", expand=True, padx=12, pady=(0, 12))

        log_header = ctk.CTkFrame(log_frame, fg_color="transparent")
        log_header.pack(fill="x", padx=12, pady=(10, 4))

        ctk.CTkLabel(
            log_header,
            text="EVENT LOG",
            font=ctk.CTkFont(size=10, weight="bold"),
            text_color="#64748b",
            anchor="w",
        ).pack(side="left")

        ctk.CTkButton(
            log_header,
            text="Clear",
            width=56,
            height=22,
            corner_radius=4,
            fg_color="#334155",
            hover_color="#475569",
            font=ctk.CTkFont(size=11),
            command=self._clear_log,
        ).pack(side="right")

        ctk.CTkButton(
            log_header,
            text="Test Reconnect",
            width=110,
            height=22,
            corner_radius=4,
            fg_color="#2563eb",
            hover_color="#1d4ed8",
            font=ctk.CTkFont(size=11),
            command=master.test_auto_reconnect,
        ).pack(side="right", padx=(0, 6))

        self._log_box = ctk.CTkTextbox(
            log_frame,
            font=ctk.CTkFont(family="Consolas", size=11),
            fg_color="#10131a",
            text_color="#cbd5e1",
            state="disabled",
            wrap="word",
        )
        self._log_box.pack(fill="both", expand=True, padx=10, pady=(0, 10))

    def set_recording_state(self, recording: bool) -> None:
        if recording:
            self._record_btn.configure(
                text=f"Stop Rec ({ROUTE_HOTKEY_LABEL})",
                fg_color="#dc2626",
                hover_color="#b91c1c",
            )
        else:
            self._record_btn.configure(
                text=f"Record ({ROUTE_HOTKEY_LABEL})",
                fg_color="#334155",
                hover_color="#475569",
            )

    def update_guide_badge(self, count: int, done: int = 0, total: int = 0) -> None:
        progress = f"  •  {done}/{total} recorded" if total > 0 else ""
        if count > 0:
            self._route_badge.configure(
                text=f"Guide: Saved ({count} steps){progress}",
                text_color="#4ade80",
            )
        else:
            self._route_badge.configure(
                text=f"Guide: Not recorded yet{progress}",
                text_color="#94a3b8",
            )

    def refresh_guide_list(self, values: list[str]) -> None:
        self._guide_menu.configure(values=values)

    def refresh_templates(self) -> None:
        tpl_names = list_templates(TEMPLATES_DIR) or ["(no PNGs in templates/)"]
        current = self._template_var.get()
        self._template_menu.configure(values=tpl_names)
        if current in tpl_names:
            self._template_var.set(current)
        else:
            self._template_var.set(tpl_names[0])
        count = 0 if tpl_names[0].startswith("(") else len(tpl_names)
        self.update_detect_badge(f"Templates refreshed ({count} PNGs).", "#94a3b8")

    def update_detect_badge(self, text: str, color: str = "#94a3b8") -> None:
        self._detect_badge.configure(text=text, text_color=color)

    def update_hsv_badge(self, text: str, color: str = "#94a3b8") -> None:
        self._hsv_badge.configure(text=text, text_color=color)

    def hide(self) -> None:
        if self._cursor_job is not None:
            self.after_cancel(self._cursor_job)
            self._cursor_job = None
        self.withdraw()

    def start_cursor_poll(self) -> None:
        if self._cursor_job is not None:
            self.after_cancel(self._cursor_job)
        self._cursor_job = self.after(120, self._cursor_tick)

    def _cursor_tick(self) -> None:
        if not self.winfo_exists() or self.state() == "withdrawn":
            self._cursor_job = None
            return
        self.master._refresh_debug_telemetry()
        self._cursor_job = self.after(120, self._cursor_tick)

    def update_telemetry(
        self,
        info: Optional[WindowInfo],
        cutout_pos: tuple[int, int],
        gui_geom: tuple[int, int, int, int],
        last_action: str,
        cursor_box_text: str = "--",
    ) -> None:
        cx, cy = cutout_pos
        gx, gy, gw, gh = gui_geom
        if info is None:
            text = (
                f"Roblox State : Not detected\n"
                f"Inner Canvas : --\n"
                f"Outer Window : --\n"
                f"Frame Cutout : ({cx}, {cy}) target {ROBLOX_TARGET_WIDTH}x{ROBLOX_TARGET_HEIGHT}\n"
                f"Cursor (Box) : {cursor_box_text}\n"
                f"GUI Window   : {gw}x{gh} @ ({gx}, {gy})\n"
                f"Last Action  : {last_action}"
            )
        else:
            text = (
                f"Roblox State : {info.state}\n"
                f"Inner Canvas : {info.client_width}x{info.client_height} @ ({info.client_x}, {info.client_y})\n"
                f"Outer Window : {info.width}x{info.height} @ ({info.x}, {info.y})\n"
                f"Frame Cutout : ({cx}, {cy}) target {ROBLOX_TARGET_WIDTH}x{ROBLOX_TARGET_HEIGHT}\n"
                f"Cursor (Box) : {cursor_box_text}\n"
                f"GUI Window   : {gw}x{gh} @ ({gx}, {gy})\n"
                f"Last Action  : {last_action}"
            )
        self._telemetry_label.configure(text=text)

    def append_log(self, line: str) -> None:
        self._log_box.configure(state="normal")
        self._log_box.insert("end", line + "\n")
        self._log_box.see("end")
        self._log_box.configure(state="disabled")

    def _clear_log(self) -> None:
        self._log_box.configure(state="normal")
        self._log_box.delete("1.0", "end")
        self._log_box.configure(state="disabled")


class UnitManagerWindow(ctk.CTkToplevel):
    """Popup editor for map-tied unit presets (Slots 1-7, keybinds, workflow steps)."""

    def __init__(self, master: "MacroApp") -> None:
        super().__init__(master)
        self.title(f"{APP_NAME} — Unit Manager")
        self.geometry("620x680")
        self.minsize(560, 560)
        self.attributes("-topmost", True)
        self.configure(fg_color="#0f1218")
        self.protocol("WM_DELETE_WINDOW", self.hide)

        self._master = master
        self._pick_listener: Optional[pynput_mouse.Listener] = None
        self._capturing_key_for: Optional[str] = None
        self._keybind_btns: dict[str, ctk.CTkButton] = {}
        self._slot_cap_vars: dict[str, ctk.StringVar] = {}
        self._current_steps: list[dict] = []

        # ── Map Preset Header ─────────────────────────────────────────
        top_card = ctk.CTkFrame(self, fg_color="#1c212e", corner_radius=8)
        top_card.pack(fill="x", padx=12, pady=(12, 8))

        ctk.CTkLabel(
            top_card,
            text="MAP PRESET",
            font=ctk.CTkFont(size=10, weight="bold"),
            text_color="#64748b",
            anchor="w",
        ).pack(fill="x", padx=12, pady=(10, 6))

        map_row = ctk.CTkFrame(top_card, fg_color="transparent")
        map_row.pack(fill="x", padx=12, pady=(0, 6))
        map_row.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(
            map_row,
            text="Map",
            width=48,
            font=ctk.CTkFont(size=11),
            text_color="#94a3b8",
            anchor="w",
        ).grid(row=0, column=0, padx=(0, 6), sticky="w")

        initial_map = master._get_active_map_name()
        if initial_map not in UNIT_MAP_NAMES:
            initial_map = UNIT_MAP_NAMES[0]
        self._map_var = ctk.StringVar(value=initial_map)
        self._map_menu = ctk.CTkOptionMenu(
            map_row,
            values=UNIT_MAP_NAMES,
            variable=self._map_var,
            command=lambda _v: self.load_map(self._map_var.get()),
            height=28,
            fg_color="#262e40",
            button_color="#334155",
            button_hover_color="#475569",
        )
        self._map_menu.grid(row=0, column=1, sticky="ew")

        preset_row = ctk.CTkFrame(top_card, fg_color="transparent")
        preset_row.pack(fill="x", padx=12, pady=(0, 10))
        preset_row.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(
            preset_row,
            text="Preset",
            width=48,
            font=ctk.CTkFont(size=11),
            text_color="#94a3b8",
            anchor="w",
        ).grid(row=0, column=0, padx=(0, 6), sticky="w")

        initial_preset = master._get_active_preset_name(initial_map)
        initial_names = list_preset_names(master._unit_presets, initial_map)
        self._preset_var = ctk.StringVar(value=initial_preset or NO_PRESETS_LABEL)
        self._preset_menu = ctk.CTkOptionMenu(
            preset_row,
            values=initial_names or [NO_PRESETS_LABEL],
            variable=self._preset_var,
            command=lambda p: self._on_preset_selected(p),
            height=28,
            fg_color="#262e40",
            button_color="#334155",
            button_hover_color="#475569",
        )
        self._preset_menu.grid(row=0, column=1, sticky="ew", padx=(0, 6))

        ctk.CTkButton(
            preset_row,
            text="+ New",
            width=54,
            height=28,
            corner_radius=6,
            fg_color="#2563eb",
            hover_color="#1d4ed8",
            font=ctk.CTkFont(size=11, weight="bold"),
            command=self._new_preset,
        ).grid(row=0, column=2, padx=(0, 4))

        ctk.CTkButton(
            preset_row,
            text="Rename",
            width=60,
            height=28,
            corner_radius=6,
            fg_color="#334155",
            hover_color="#475569",
            font=ctk.CTkFont(size=11, weight="bold"),
            command=self._rename_current_preset,
        ).grid(row=0, column=3, padx=(0, 4))

        ctk.CTkButton(
            preset_row,
            text="Save",
            width=50,
            height=28,
            corner_radius=6,
            fg_color="#16a34a",
            hover_color="#15803d",
            font=ctk.CTkFont(size=11, weight="bold"),
            command=self._save_current_preset,
        ).grid(row=0, column=4, padx=(0, 4))

        ctk.CTkButton(
            preset_row,
            text="Delete",
            width=54,
            height=28,
            corner_radius=6,
            fg_color="#991b1b",
            hover_color="#7f1d1d",
            font=ctk.CTkFont(size=11, weight="bold"),
            command=self._delete_current_preset,
        ).grid(row=0, column=5)

        # ── Keybinds Strip (blank by default) ─────────────────────────
        kb_card = ctk.CTkFrame(self, fg_color="#1c212e", corner_radius=8)
        kb_card.pack(fill="x", padx=12, pady=(0, 8))

        kb_header = ctk.CTkFrame(kb_card, fg_color="transparent")
        kb_header.pack(fill="x", padx=12, pady=(10, 6))

        ctk.CTkLabel(
            kb_header,
            text="KEYBINDS",
            font=ctk.CTkFont(size=10, weight="bold"),
            text_color="#64748b",
            anchor="w",
        ).pack(side="left")

        ctk.CTkLabel(
            kb_header,
            text="Click to set  ·  Backspace to clear",
            font=ctk.CTkFont(size=10),
            text_color="#64748b",
            anchor="e",
        ).pack(side="right")

        kb_grid = ctk.CTkFrame(kb_card, fg_color="transparent")
        kb_grid.pack(fill="x", padx=12, pady=(0, 10))
        for col, (field_key, label) in enumerate(KEYBIND_FIELDS):
            kb_grid.grid_columnconfigure(col, weight=1)
            ctk.CTkLabel(
                kb_grid,
                text=label,
                font=ctk.CTkFont(size=10),
                text_color="#94a3b8",
            ).grid(row=0, column=col, padx=2, pady=(0, 2))
            btn = ctk.CTkButton(
                kb_grid,
                text=self._format_keybind_label(field_key),
                height=28,
                corner_radius=6,
                fg_color="#121620",
                hover_color="#262e40",
                border_width=1,
                border_color="#2c354a",
                font=ctk.CTkFont(family="Consolas", size=11, weight="bold"),
                command=lambda k=field_key: self._begin_key_capture(k),
            )
            btn.grid(row=1, column=col, sticky="ew", padx=2)
            self._keybind_btns[field_key] = btn

        self.bind("<Key>", self._on_key_capture)

        # ── Slots 1-7 Max Placement Counts ────────────────────────────
        slot_card = ctk.CTkFrame(self, fg_color="#1c212e", corner_radius=8)
        slot_card.pack(fill="x", padx=12, pady=(0, 8))

        ctk.CTkLabel(
            slot_card,
            text="SLOTS 1–7 MAX PLACEMENT COUNT",
            font=ctk.CTkFont(size=10, weight="bold"),
            text_color="#64748b",
            anchor="w",
        ).pack(fill="x", padx=12, pady=(10, 6))

        slot_grid = ctk.CTkFrame(slot_card, fg_color="transparent")
        slot_grid.pack(fill="x", padx=12, pady=(0, 10))
        for i in range(1, UNIT_SLOT_COUNT + 1):
            col = i - 1
            slot_grid.grid_columnconfigure(col, weight=1)
            ctk.CTkLabel(
                slot_grid,
                text=f"Slot {i}",
                font=ctk.CTkFont(size=10),
                text_color="#94a3b8",
            ).grid(row=0, column=col, padx=2, pady=(0, 2))
            var = ctk.StringVar(value="1")
            self._slot_cap_vars[str(i)] = var
            ctk.CTkEntry(
                slot_grid,
                textvariable=var,
                width=44,
                height=26,
                justify="center",
                fg_color="#121620",
                border_color="#2c354a",
                font=ctk.CTkFont(size=11),
            ).grid(row=1, column=col, sticky="ew", padx=2)

        # ── + Add Step Bar (packed bottom-first so it is never clipped) ─
        add_card = ctk.CTkFrame(self, fg_color="#1c212e", corner_radius=8)
        add_card.pack(side="bottom", fill="x", padx=12, pady=(0, 12))

        top_add_row = ctk.CTkFrame(add_card, fg_color="transparent")
        top_add_row.pack(fill="x", padx=12, pady=(10, 6))

        self._action_var = ctk.StringVar(value=ACTION_LABELS["place"])
        ctk.CTkOptionMenu(
            top_add_row,
            values=list(ACTION_LABELS.values()),
            variable=self._action_var,
            command=lambda _v: self._rebuild_add_fields(),
            width=145,
            height=28,
            fg_color="#262e40",
            button_color="#334155",
            button_hover_color="#475569",
            font=ctk.CTkFont(size=11),
        ).pack(side="left", padx=(0, 8))

        self._add_fields = ctk.CTkFrame(top_add_row, fg_color="transparent")
        self._add_fields.pack(side="left", fill="x", expand=True)

        ctk.CTkButton(
            top_add_row,
            text="+",
            width=36,
            height=28,
            corner_radius=6,
            fg_color="#2563eb",
            hover_color="#1d4ed8",
            font=ctk.CTkFont(size=16, weight="bold"),
            command=self._add_step,
        ).pack(side="right", padx=(8, 0))

        self._hint_label = ctk.CTkLabel(
            add_card,
            text="Click 'Pick' then click inside Roblox to fill x, y.",
            font=ctk.CTkFont(size=10),
            text_color="#64748b",
            anchor="w",
        )
        self._hint_label.pack(fill="x", padx=12, pady=(0, 8))

        # ── Ordered Step List ─────────────────────────────────────────
        steps_card = ctk.CTkFrame(self, fg_color="#1c212e", corner_radius=8)
        steps_card.pack(fill="both", expand=True, padx=12, pady=(0, 8))

        header_row = ctk.CTkFrame(steps_card, fg_color="transparent")
        header_row.pack(fill="x", padx=12, pady=(10, 4))
        ctk.CTkLabel(
            header_row,
            text="UNIT MANAGER",
            font=ctk.CTkFont(size=10, weight="bold"),
            text_color="#64748b",
            anchor="w",
        ).pack(side="left")

        self._step_count_label = ctk.CTkLabel(
            header_row,
            text="0 steps",
            font=ctk.CTkFont(size=10),
            text_color="#94a3b8",
        )
        self._step_count_label.pack(side="right")

        self._steps_scroll = ctk.CTkScrollableFrame(
            steps_card,
            height=160,
            fg_color="#10131a",
            corner_radius=6,
        )
        self._steps_scroll.pack(fill="both", expand=True, padx=10, pady=(0, 10))

        # Add-step input vars
        self._add_slot_var = ctk.StringVar(value="1")
        self._add_x_var = ctk.StringVar(value="640")
        self._add_y_var = ctk.StringVar(value="360")
        self._add_unit_var = ctk.StringVar(value="Unit #1")
        self._add_times_var = ctk.StringVar(value="1")
        self._add_until_max_var = ctk.BooleanVar(value=False)
        self._add_wait_var = ctk.StringVar(value="2.0")

        self.load_map(initial_map)

    def _format_keybind_label(self, key: str) -> str:
        val = str(self._master._keybinds.get(key, "")).strip()
        return val.upper() if val else "(blank)"

    def _begin_key_capture(self, field_key: str) -> None:
        self._capturing_key_for = field_key
        for k, btn in self._keybind_btns.items():
            if k == field_key:
                btn.configure(text="Press key...", border_color="#3b82f6")
            else:
                btn.configure(text=self._format_keybind_label(k), border_color="#2c354a")
        self.focus_set()

    def _on_key_capture(self, event) -> None:
        field_key = self._capturing_key_for
        if field_key is None:
            return
        keysym = str(event.keysym).lower()
        if keysym in ("backspace", "delete", "escape"):
            self._master._keybinds[field_key] = ""
        elif keysym in ("shift_l", "shift_r", "control_l", "control_r", "alt_l", "alt_r"):
            return
        else:
            mapped = {
                "return": "enter",
                "space": "space",
                "tab": "tab",
            }.get(keysym, keysym if len(keysym) == 1 else "")
            if not mapped:
                return
            self._master._keybinds[field_key] = mapped
        self._capturing_key_for = None
        for k, btn in self._keybind_btns.items():
            btn.configure(text=self._format_keybind_label(k), border_color="#2c354a")
        self._master._persist_settings()

    def _selected_preset_name(self) -> str:
        val = self._preset_var.get().strip()
        return "" if (not val or val == NO_PRESETS_LABEL) else val

    def _on_preset_selected(self, preset_name: str) -> None:
        if preset_name == NO_PRESETS_LABEL:
            return
        map_name = self._map_var.get()
        self._master._set_active_preset_name(map_name, preset_name)
        self.load_map(map_name, preset_name=preset_name)

    def load_map(self, map_name: str, preset_name: Optional[str] = None) -> None:
        self._map_var.set(map_name)
        names = list_preset_names(self._master._unit_presets, map_name)
        if not names:
            self._preset_menu.configure(values=[NO_PRESETS_LABEL])
            self._preset_var.set(NO_PRESETS_LABEL)
            preset = {"slot_caps": default_slot_caps(), "steps": []}
        else:
            chosen = preset_name or self._master._get_active_preset_name(map_name)
            if chosen not in names:
                chosen = names[0]
            self._preset_menu.configure(values=names)
            self._preset_var.set(chosen)
            preset = get_map_preset(self._master._unit_presets, map_name, preset_name=chosen)
        for i in range(1, UNIT_SLOT_COUNT + 1):
            key = str(i)
            self._slot_cap_vars[key].set(str(preset["slot_caps"].get(key, 1)))
        self._current_steps = list(preset["steps"])
        self._refresh_steps_list()
        self._rebuild_add_fields()

    def _read_slot_caps(self) -> dict[str, int]:
        caps = default_slot_caps()
        for i in range(1, UNIT_SLOT_COUNT + 1):
            key = str(i)
            try:
                caps[key] = max(0, int(self._slot_cap_vars[key].get().strip() or "0"))
            except Exception:
                caps[key] = 1
        return caps

    def _new_preset(self) -> None:
        map_name = self._map_var.get()
        dialog = ctk.CTkInputDialog(
            text=f"New preset name for '{map_name}':",
            title="New Unit Preset",
        )
        raw_name = dialog.get_input()
        if raw_name is None:
            return
        name = raw_name.strip()
        if not name or name == NO_PRESETS_LABEL:
            self._hint_label.configure(text="Enter a valid preset name.", text_color="#f87171")
            return
        existing = list_preset_names(self._master._unit_presets, map_name)
        if name in existing:
            self._hint_label.configure(text=f"Preset '{name}' already exists.", text_color="#f87171")
            return
        set_map_preset(
            self._master._unit_presets,
            map_name,
            name,
            {"slot_caps": default_slot_caps(), "steps": []},
        )
        save_unit_presets(self._master._unit_presets)
        self._master._set_active_preset_name(map_name, name)
        self.load_map(map_name, preset_name=name)
        self._hint_label.configure(
            text=f"Created preset '{name}' for '{map_name}'.",
            text_color="#4ade80",
        )
        self._master._log(f"Created unit preset '{name}' for '{map_name}'.")

    def _rename_current_preset(self) -> None:
        map_name = self._map_var.get()
        old_name = self._selected_preset_name()
        if not old_name:
            self._hint_label.configure(text="Click '+ New' to create a preset first.", text_color="#fbbf24")
            return
        dialog = ctk.CTkInputDialog(
            text=f"Rename '{old_name}' to:",
            title="Rename Unit Preset",
        )
        raw_new = dialog.get_input()
        if raw_new is None:
            return
        new_name = raw_new.strip()
        if new_name == NO_PRESETS_LABEL:
            self._hint_label.configure(text="Enter a valid preset name.", text_color="#f87171")
            return
        ok, msg = rename_map_preset(self._master._unit_presets, map_name, old_name, new_name)
        if not ok:
            self._hint_label.configure(text=msg, text_color="#f87171")
            return
        save_unit_presets(self._master._unit_presets)
        self._master._set_active_preset_name(map_name, new_name)
        self.load_map(map_name, preset_name=new_name)
        self._hint_label.configure(text=msg, text_color="#4ade80")
        self._master._log(f"Unit preset ({map_name}): {msg}")

    def _save_current_preset(self) -> None:
        map_name = self._map_var.get()
        preset_name = self._selected_preset_name()
        if not preset_name:
            self._hint_label.configure(text="Click '+ New' to create a preset first.", text_color="#fbbf24")
            return
        set_map_preset(
            self._master._unit_presets,
            map_name,
            preset_name,
            {
                "slot_caps": self._read_slot_caps(),
                "steps": list(self._current_steps),
            },
        )
        save_unit_presets(self._master._unit_presets)
        self._master._set_active_preset_name(map_name, preset_name)
        names = list_preset_names(self._master._unit_presets, map_name)
        self._preset_menu.configure(values=names)
        self._preset_var.set(preset_name)
        self._master._log(
            f"Unit preset '{preset_name}' saved for '{map_name}' ({len(self._current_steps)} steps)."
        )
        self._hint_label.configure(
            text=f"Saved '{preset_name}' ({len(self._current_steps)} steps).",
            text_color="#4ade80",
        )

    def _delete_current_preset(self) -> None:
        map_name = self._map_var.get()
        preset_name = self._selected_preset_name()
        if not preset_name:
            self._hint_label.configure(text="No preset to delete.", text_color="#94a3b8")
            return
        removed = delete_map_preset(self._master._unit_presets, map_name, preset_name)
        if removed:
            save_unit_presets(self._master._unit_presets)
        next_names = list_preset_names(self._master._unit_presets, map_name)
        next_choice = next_names[0] if next_names else ""
        self._master._set_active_preset_name(map_name, next_choice)
        self.load_map(map_name, preset_name=next_choice or None)
        msg = f"Deleted preset '{preset_name}' for '{map_name}'."
        self._hint_label.configure(text=msg, text_color="#94a3b8")
        self._master._log(msg)

    def _unit_dropdown_values(self) -> list[str]:
        placed = get_placed_units(self._current_steps)
        if not placed:
            return ["(place a unit first)"]
        return [f"Unit #{u}" for u, _x, _y, _s in placed]

    def _rebuild_add_fields(self) -> None:
        for child in self._add_fields.winfo_children():
            child.destroy()
        action = LABEL_TO_ACTION.get(self._action_var.get(), "place")
        if action == "place":
            ctk.CTkOptionMenu(
                self._add_fields,
                values=[str(i) for i in range(1, UNIT_SLOT_COUNT + 1)],
                variable=self._add_slot_var,
                width=52,
                height=28,
                fg_color="#262e40",
                button_color="#334155",
                font=ctk.CTkFont(size=11),
            ).pack(side="left", padx=(0, 4))
            ctk.CTkEntry(
                self._add_fields,
                textvariable=self._add_x_var,
                width=48,
                height=28,
                placeholder_text="x",
                fg_color="#121620",
                border_color="#2c354a",
                font=ctk.CTkFont(size=11),
            ).pack(side="left", padx=(0, 2))
            ctk.CTkEntry(
                self._add_fields,
                textvariable=self._add_y_var,
                width=48,
                height=28,
                placeholder_text="y",
                fg_color="#121620",
                border_color="#2c354a",
                font=ctk.CTkFont(size=11),
            ).pack(side="left", padx=(0, 4))
            ctk.CTkButton(
                self._add_fields,
                text="Pick",
                width=48,
                height=28,
                corner_radius=6,
                fg_color="#334155",
                hover_color="#475569",
                font=ctk.CTkFont(size=11, weight="bold"),
                command=self._start_coord_pick,
            ).pack(side="left")
        elif action in ("upgrade_top", "upgrade_bottom"):
            vals = self._unit_dropdown_values()
            if self._add_unit_var.get() not in vals:
                self._add_unit_var.set(vals[0])
            ctk.CTkOptionMenu(
                self._add_fields,
                values=vals,
                variable=self._add_unit_var,
                width=108,
                height=28,
                fg_color="#262e40",
                button_color="#334155",
                font=ctk.CTkFont(size=11),
            ).pack(side="left", padx=(0, 4))
            ctk.CTkEntry(
                self._add_fields,
                textvariable=self._add_times_var,
                width=38,
                height=28,
                justify="center",
                fg_color="#121620",
                border_color="#2c354a",
                font=ctk.CTkFont(size=11),
            ).pack(side="left", padx=(0, 6))
            ctk.CTkCheckBox(
                self._add_fields,
                text="MAX",
                variable=self._add_until_max_var,
                checkbox_width=16,
                checkbox_height=16,
                width=52,
                font=ctk.CTkFont(size=11),
            ).pack(side="left")
        elif action in ("auto_upgrade_top", "auto_upgrade_bottom"):
            vals = self._unit_dropdown_values()
            if self._add_unit_var.get() not in vals:
                self._add_unit_var.set(vals[0])
            ctk.CTkOptionMenu(
                self._add_fields,
                values=vals,
                variable=self._add_unit_var,
                width=120,
                height=28,
                fg_color="#262e40",
                button_color="#334155",
                font=ctk.CTkFont(size=11),
            ).pack(side="left", padx=(0, 8))
            ctk.CTkCheckBox(
                self._add_fields,
                text="MAX",
                variable=self._add_until_max_var,
                checkbox_width=16,
                checkbox_height=16,
                width=52,
                font=ctk.CTkFont(size=11),
            ).pack(side="left")
        elif action == "sell":
            vals = self._unit_dropdown_values()
            if self._add_unit_var.get() not in vals:
                self._add_unit_var.set(vals[0])
            ctk.CTkOptionMenu(
                self._add_fields,
                values=vals,
                variable=self._add_unit_var,
                width=130,
                height=28,
                fg_color="#262e40",
                button_color="#334155",
                font=ctk.CTkFont(size=11),
            ).pack(side="left")
        elif action == "wait":
            ctk.CTkEntry(
                self._add_fields,
                textvariable=self._add_wait_var,
                width=64,
                height=28,
                justify="center",
                fg_color="#121620",
                border_color="#2c354a",
                font=ctk.CTkFont(size=11),
            ).pack(side="left", padx=(0, 4))
            ctk.CTkLabel(
                self._add_fields,
                text="sec",
                font=ctk.CTkFont(size=11),
                text_color="#94a3b8",
            ).pack(side="left")

    def _start_coord_pick(self) -> None:
        self._stop_coord_pick()
        ox, oy = self._master._get_cutout_origin()
        self._hint_label.configure(
            text="Click once inside the 1280x720 Roblox cutout to capture (x, y)...",
            text_color="#fbbf24",
        )

        def _on_click(x: int, y: int, button: pynput_mouse.Button, pressed: bool) -> None:
            if not pressed or button != pynput_mouse.Button.left:
                return
            rx, ry = int(x - ox), int(y - oy)
            if not (0 <= rx < ROBLOX_TARGET_WIDTH and 0 <= ry < ROBLOX_TARGET_HEIGHT):
                return
            self._stop_coord_pick()
            self.after(0, lambda: self._apply_picked_coords(rx, ry))

        self._pick_listener = pynput_mouse.Listener(on_click=_on_click)
        self._pick_listener.daemon = True
        self._pick_listener.start()

    def _stop_coord_pick(self) -> None:
        if self._pick_listener is not None:
            try:
                self._pick_listener.stop()
            except Exception:
                pass
            self._pick_listener = None

    def _apply_picked_coords(self, rx: int, ry: int) -> None:
        self._add_x_var.set(str(rx))
        self._add_y_var.set(str(ry))
        self._hint_label.configure(
            text=f"Captured ({rx}, {ry}) in 1280x720 box.",
            text_color="#4ade80",
        )

    def _add_step(self) -> None:
        action = LABEL_TO_ACTION.get(self._action_var.get(), "place")
        if action == "place":
            try:
                rx = max(0, min(ROBLOX_TARGET_WIDTH - 1, int(self._add_x_var.get().strip())))
                ry = max(0, min(ROBLOX_TARGET_HEIGHT - 1, int(self._add_y_var.get().strip())))
            except Exception:
                self._hint_label.configure(text="Enter valid integer x, y coords.", text_color="#f87171")
                return
            step = {
                "action": "place",
                "slot": int(self._add_slot_var.get()),
                "x": rx,
                "y": ry,
            }
        elif action == "wait":
            try:
                secs = max(0.1, float(self._add_wait_var.get().strip()))
            except Exception:
                secs = 1.0
            step = {"action": "wait", "seconds": round(secs, 2)}
        else:
            raw_unit = self._add_unit_var.get()
            if not raw_unit.startswith("Unit #"):
                self._hint_label.configure(text="Add a Place step first.", text_color="#fbbf24")
                return
            unit_num = int(raw_unit.replace("Unit #", "").strip())
            if action in ("upgrade_top", "upgrade_bottom"):
                try:
                    times = max(1, int(self._add_times_var.get().strip() or "1"))
                except Exception:
                    times = 1
                step = {
                    "action": action,
                    "unit": unit_num,
                    "times": times,
                    "until_max": bool(self._add_until_max_var.get()),
                }
            elif action in ("auto_upgrade_top", "auto_upgrade_bottom"):
                step = {
                    "action": action,
                    "unit": unit_num,
                    "wait_max": bool(self._add_until_max_var.get()),
                }
            else:
                step = {"action": action, "unit": unit_num}

        self._current_steps.append(step)
        self._refresh_steps_list()
        self._rebuild_add_fields()

    def _move_step(self, idx: int, delta: int) -> None:
        new_idx = idx + delta
        if 0 <= new_idx < len(self._current_steps):
            self._current_steps[idx], self._current_steps[new_idx] = (
                self._current_steps[new_idx],
                self._current_steps[idx],
            )
            self._refresh_steps_list()
            self._rebuild_add_fields()

    def _delete_step(self, idx: int) -> None:
        if 0 <= idx < len(self._current_steps):
            self._current_steps.pop(idx)
            self._refresh_steps_list()
            self._rebuild_add_fields()

    def _refresh_steps_list(self) -> None:
        for child in self._steps_scroll.winfo_children():
            child.destroy()
        self._step_count_label.configure(
            text=f"{len(self._current_steps)} step{'s' if len(self._current_steps) != 1 else ''}"
        )
        if not self._current_steps:
            ctk.CTkLabel(
                self._steps_scroll,
                text="No steps yet. Use '+' below to build this map's workflow.",
                font=ctk.CTkFont(size=11),
                text_color="#64748b",
            ).pack(pady=16)
            return

        place_rank = 0
        for idx, step in enumerate(self._current_steps):
            rank: Optional[int] = None
            if step.get("action") == "place":
                place_rank += 1
                rank = place_rank
            row = ctk.CTkFrame(self._steps_scroll, fg_color="#1c212e", corner_radius=6)
            row.pack(fill="x", pady=2)
            ctk.CTkLabel(
                row,
                text=format_step(step, idx + 1, place_rank=rank),
                font=ctk.CTkFont(family="Consolas", size=11),
                text_color="#e2e8f0",
                anchor="w",
            ).pack(side="left", fill="x", expand=True, padx=(8, 4), pady=5)
            ctk.CTkButton(
                row,
                text="×",
                width=24,
                height=22,
                corner_radius=4,
                fg_color="#991b1b",
                hover_color="#7f1d1d",
                font=ctk.CTkFont(size=11, weight="bold"),
                command=lambda i=idx: self._delete_step(i),
            ).pack(side="right", padx=(2, 6), pady=4)
            ctk.CTkButton(
                row,
                text="↓",
                width=24,
                height=22,
                corner_radius=4,
                fg_color="#334155",
                hover_color="#475569",
                font=ctk.CTkFont(size=11),
                command=lambda i=idx: self._move_step(i, 1),
            ).pack(side="right", padx=2, pady=4)
            ctk.CTkButton(
                row,
                text="↑",
                width=24,
                height=22,
                corner_radius=4,
                fg_color="#334155",
                hover_color="#475569",
                font=ctk.CTkFont(size=11),
                command=lambda i=idx: self._move_step(i, -1),
            ).pack(side="right", padx=2, pady=4)

    def hide(self) -> None:
        self._stop_coord_pick()
        self._capturing_key_for = None
        self.withdraw()


class MacroApp(ctk.CTk):
    """Unified always-on-top dark framing controller with a click-through cutout."""

    def __init__(self) -> None:
        _enable_dpi_awareness()
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("dark-blue")
        # Force 1:1 scaling so cutout matches physical 1280x720 Roblox canvas pixels
        ctk.set_window_scaling(1.0)
        ctk.set_widget_scaling(1.0)

        super().__init__()

        self.title(WINDOW_TITLE)
        total_w = ROBLOX_TARGET_WIDTH + RIGHT_PANEL_WIDTH
        total_h = ROBLOX_TARGET_HEIGHT + BOTTOM_BAR_HEIGHT
        self.minsize(total_w, total_h)
        self.geometry(f"{total_w}x{total_h}+{ROBLOX_TARGET_X}+{ROBLOX_TARGET_Y}")
        self.resizable(False, False)

        # Chroma-key transparent click-through cutout; always stay on top
        self.configure(fg_color=TRANSPARENT_KEY)
        self.attributes("-transparentcolor", TRANSPARENT_KEY)
        self.attributes("-topmost", True)

        self._settings = _load_settings()
        self._unit_presets = load_unit_presets()
        saved_selected_presets = self._settings.get("selected_unit_presets", {})
        self._selected_unit_presets: dict[str, str] = (
            {str(k): str(v) for k, v in saved_selected_presets.items()}
            if isinstance(saved_selected_presets, dict)
            else {}
        )
        saved_kb = self._settings.get("unit_keybinds", {})
        self._keybinds: dict[str, str] = {
            k: str(saved_kb.get(k, "")).strip().lower() if isinstance(saved_kb, dict) else ""
            for k in DEFAULT_KEYBINDS
        }
        self._wins = max(0, int(self._settings.get("wins", 0) or 0))
        self._losses = max(0, int(self._settings.get("losses", 0) or 0))
        self._polling = True
        self._drag_align_job: Optional[str] = None
        self._last_cutout_pos: Optional[tuple[int, int]] = None
        self._last_info: Optional[WindowInfo] = None
        self._last_action = "Ready"
        self._log_history: list[str] = []
        self._debug_window: Optional[DebugWindow] = None
        self._unit_manager_window: Optional[UnitManagerWindow] = None

        # Core modules
        self._webhook = DiscordWebhookNotifier(
            url=self._settings.get("webhook_url", ""),
            enabled=bool(self._settings.get("webhook_enabled", False)),
            on_result=self._on_webhook_result,
        )
        self._reconnect = AutoReconnectManager(
            private_server_url=self._settings.get("private_server_url", ""),
            enabled=bool(self._settings.get("reconnect_enabled", False)),
            on_log=self._log_async,
            on_reconnected=self._on_reconnected_async,
        )
        self._navigator = LobbyNavigator(
            get_canvas_origin=self._get_cutout_origin,
            on_status=self._on_navigator_status_async,
        )
        self._engine = MacroEngine(
            on_status=self._schedule_status_update,
            on_log=self._log_async,
            on_error=self._engine_on_error,
            on_tick_info=self._on_engine_tick_info,
            on_launch_roblox=self._engine_launch_roblox,
            on_align_roblox=self._engine_align_roblox,
            get_cutout_origin=lambda: self._last_cutout_pos or (ROBLOX_TARGET_X, ROBLOX_TARGET_Y),
            on_check_lobby=self._engine_check_lobby,
            on_run_spawn_reset=self._engine_run_spawn_reset,
            on_run_destination=self._engine_run_destination,
            on_wait_ready=self._engine_wait_ready,
            on_check_rewards=self._engine_check_rewards,
            on_run_unit_preset=self._engine_run_unit_preset,
            on_handle_match_end=self._engine_handle_match_end,
        )
        initial_guides = self._get_recorder_guides()
        self._guide_var = ctk.StringVar(
            value=self._format_guide_label(initial_guides[0])
            if initial_guides
            else "(no custom guides)"
        )
        self._hotkey = GlobalHotkeyHandler(
            on_panic=self._on_panic_hotkey,
            on_record_toggle=self._on_record_hotkey,
            on_replay=self._on_replay_hotkey,
        )

        self._build_ui()
        self._refresh_route_badge()
        self._hotkey.start()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        # Auto-align Roblox only after the user releases the mouse from dragging
        self.bind("<Configure>", self._on_window_configure)

        self.after(250, self._init_cutout_pos)
        self._poll_roblox_window()
        self._log(f"{APP_NAME} v{APP_VERSION} initialized (DPI 1:1).")

    def _build_ui(self) -> None:
        self.grid_rowconfigure(0, weight=0, minsize=ROBLOX_TARGET_HEIGHT)
        self.grid_rowconfigure(1, weight=0, minsize=BOTTOM_BAR_HEIGHT)
        self.grid_columnconfigure(0, weight=0, minsize=ROBLOX_TARGET_WIDTH)
        self.grid_columnconfigure(1, weight=0, minsize=RIGHT_PANEL_WIDTH)

        # Top-left 1280x720 transparent click-through cutout for Roblox
        self._cutout = ctk.CTkFrame(
            self,
            width=ROBLOX_TARGET_WIDTH,
            height=ROBLOX_TARGET_HEIGHT,
            corner_radius=0,
            fg_color=TRANSPARENT_KEY,
            border_width=0,
        )
        self._cutout.grid(row=0, column=0, sticky="nsew")
        self._cutout.grid_propagate(False)

        # Right side panel: Settings, Lobby Navigator, Auto-Reconnect, Webhook
        right_panel = ctk.CTkFrame(
            self,
            width=RIGHT_PANEL_WIDTH,
            height=ROBLOX_TARGET_HEIGHT,
            corner_radius=0,
            fg_color="#14171f",
        )
        right_panel.grid(row=0, column=1, sticky="nsew")
        right_panel.grid_propagate(False)
        self._build_right_panel(right_panel)

        # Bottom bar: Clean status + single Start/Stop, Align Roblox, Debug, F8 badge
        bottom_bar = ctk.CTkFrame(
            self,
            width=ROBLOX_TARGET_WIDTH + RIGHT_PANEL_WIDTH,
            height=BOTTOM_BAR_HEIGHT,
            corner_radius=0,
            fg_color="#0f1218",
        )
        bottom_bar.grid(row=1, column=0, columnspan=2, sticky="nsew")
        bottom_bar.grid_propagate(False)
        self._build_bottom_bar(bottom_bar)

    def _build_right_panel(self, parent: ctk.CTkFrame) -> None:
        # Header
        header = ctk.CTkFrame(parent, fg_color="transparent")
        header.pack(fill="x", padx=14, pady=(14, 10))

        ctk.CTkLabel(
            header,
            text=APP_NAME,
            font=ctk.CTkFont(size=16, weight="bold"),
            text_color="#f1f5f9",
        ).pack(side="left")

        ctk.CTkLabel(
            header,
            text=f"v{APP_VERSION}",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color="#94a3b8",
            fg_color="#1e2433",
            corner_radius=6,
            padx=8,
            pady=2,
        ).pack(side="right")

        # ── Lobby Navigation (clean user-facing destination selector) ──
        lobby_card = ctk.CTkFrame(parent, fg_color="#1c212e", corner_radius=8)
        lobby_card.pack(fill="x", padx=12, pady=(0, 10))

        ctk.CTkLabel(
            lobby_card,
            text="LOBBY NAVIGATION",
            font=ctk.CTkFont(size=10, weight="bold"),
            text_color="#64748b",
            anchor="w",
        ).pack(fill="x", padx=12, pady=(10, 6))

        saved_dest = self._settings.get("selected_destination", LOBBY_AREAS[0])
        if saved_dest == "Rift":
            saved_dest = "Artifact Rift"
        if saved_dest not in LOBBY_AREAS:
            saved_dest = LOBBY_AREAS[0]

        self._dest_var = ctk.StringVar(value=saved_dest)
        self._dest_menu = ctk.CTkOptionMenu(
            lobby_card,
            values=LOBBY_AREAS,
            variable=self._dest_var,
            command=self._on_destination_changed,
            height=30,
            fg_color="#262e40",
            button_color="#334155",
            button_hover_color="#475569",
        )
        self._dest_menu.pack(fill="x", padx=12, pady=(0, 8))

        # Mode option state vars (persisted in settings.json)
        self._play_story_var = ctk.StringVar(
            value=self._settings.get("play_story", PLAY_STORIES[0])
        )
        self._play_stage_var = ctk.StringVar(
            value=self._settings.get("play_stage", PLAY_STAGES[0])
        )
        self._play_diff_var = ctk.StringVar(
            value=self._settings.get("play_diff", PLAY_DIFFICULTIES[0])
        )
        self._raid_mode_var = ctk.StringVar(
            value=self._settings.get("raid_mode", RAID_MODES[0])
        )
        self._raid_diff_var = ctk.StringVar(
            value=self._settings.get("raid_diff", RAID_DIFFICULTIES[0])
        )
        self._cavern_type_var = ctk.StringVar(
            value=self._settings.get("cavern_type", CAVERN_TYPES[0])
        )
        self._cavern_diff_var = ctk.StringVar(
            value=self._settings.get("cavern_diff", CAVERN_DIFFICULTIES[0])
        )
        self._rift_diff_var = ctk.StringVar(
            value=self._settings.get("rift_diff", list(RIFT_DIFFICULTY_CLICKS.keys())[0])
        )
        self._rift_top_orbs_var = ctk.StringVar(
            value=self._settings.get("rift_top_orbs", "None")
        )
        self._rift_seven_orbs_var = ctk.StringVar(
            value=self._settings.get("rift_seven_orbs", RIFT_SEVEN_ORB_OPTIONS[0])
        )

        self._mode_opts_frame = ctk.CTkFrame(
            lobby_card,
            fg_color="#1c212e",
            height=90,
        )
        self._mode_opts_frame.pack(fill="x", padx=12, pady=(0, 8))
        self._mode_opts_frame.grid_rowconfigure(0, weight=1)
        self._mode_opts_frame.grid_columnconfigure(0, weight=1)
        self._mode_opts_frame.grid_propagate(False)
        self._rebuild_mode_options()

        # ── Auto-Reconnect ─────────────────────────────────────────────
        reconnect_card = ctk.CTkFrame(parent, fg_color="#1c212e", corner_radius=8)
        reconnect_card.pack(fill="x", padx=12, pady=(0, 10))

        rec_header = ctk.CTkFrame(reconnect_card, fg_color="transparent")
        rec_header.pack(fill="x", padx=12, pady=(10, 6))

        ctk.CTkLabel(
            rec_header,
            text="AUTO-RECONNECT",
            font=ctk.CTkFont(size=10, weight="bold"),
            text_color="#64748b",
        ).pack(side="left")

        self._reconnect_var = ctk.BooleanVar(
            value=bool(self._settings.get("reconnect_enabled", False))
        )
        ctk.CTkSwitch(
            rec_header,
            text="",
            width=36,
            variable=self._reconnect_var,
            command=self._apply_reconnect_settings,
        ).pack(side="right")

        self._server_url_entry = ctk.CTkEntry(
            reconnect_card,
            placeholder_text="Private server link...",
            height=30,
            fg_color="#121620",
            border_color="#2c354a",
            font=ctk.CTkFont(size=11),
        )
        saved_server = self._settings.get("private_server_url", "")
        if saved_server:
            self._server_url_entry.insert(0, saved_server)
        self._server_url_entry.pack(fill="x", padx=12, pady=(0, 10))
        self._server_url_entry.bind("<FocusOut>", lambda _e: self._apply_reconnect_settings())

        # ── Discord Webhook ────────────────────────────────────────────
        webhook_card = ctk.CTkFrame(parent, fg_color="#1c212e", corner_radius=8)
        webhook_card.pack(fill="x", padx=12, pady=(0, 10))

        wh_header = ctk.CTkFrame(webhook_card, fg_color="transparent")
        wh_header.pack(fill="x", padx=12, pady=(10, 6))

        ctk.CTkLabel(
            wh_header,
            text="DISCORD WEBHOOK",
            font=ctk.CTkFont(size=10, weight="bold"),
            text_color="#64748b",
        ).pack(side="left")

        self._webhook_var = ctk.BooleanVar(
            value=bool(self._settings.get("webhook_enabled", False))
        )
        ctk.CTkSwitch(
            wh_header,
            text="",
            width=36,
            variable=self._webhook_var,
            command=self._apply_webhook_settings,
        ).pack(side="right")

        self._webhook_url_entry = ctk.CTkEntry(
            webhook_card,
            placeholder_text="https://discord.com/api/webhooks/...",
            height=30,
            fg_color="#121620",
            border_color="#2c354a",
            font=ctk.CTkFont(size=11),
            show="•",
        )
        saved_wh = self._settings.get("webhook_url", "")
        if saved_wh:
            self._webhook_url_entry.insert(0, saved_wh)
        self._webhook_url_entry.pack(fill="x", padx=12, pady=(0, 6))
        self._webhook_url_entry.bind("<FocusOut>", lambda _e: self._apply_webhook_settings())

        wh_actions = ctk.CTkFrame(webhook_card, fg_color="transparent")
        wh_actions.pack(fill="x", padx=12, pady=(0, 10))

        ctk.CTkButton(
            wh_actions,
            text="Send Test",
            height=28,
            width=96,
            corner_radius=6,
            fg_color="#334155",
            hover_color="#475569",
            font=ctk.CTkFont(size=11, weight="bold"),
            command=self._test_webhook,
        ).pack(side="left")

        self._webhook_status = ctk.CTkLabel(
            wh_actions,
            text="",
            font=ctk.CTkFont(size=10),
            text_color="#94a3b8",
            anchor="e",
        )
        self._webhook_status.pack(side="right", fill="x", expand=True, padx=(8, 0))

        # ── Unit Manager ───────────────────────────────────────────────
        unit_card = ctk.CTkFrame(parent, fg_color="#1c212e", corner_radius=8)
        unit_card.pack(fill="x", padx=12, pady=(0, 10))

        unit_header = ctk.CTkFrame(unit_card, fg_color="transparent")
        unit_header.pack(fill="x", padx=12, pady=(10, 6))

        ctk.CTkLabel(
            unit_header,
            text="UNIT MANAGER",
            font=ctk.CTkFont(size=10, weight="bold"),
            text_color="#64748b",
        ).pack(side="left")

        ctk.CTkButton(
            unit_header,
            text="Edit Units",
            width=82,
            height=24,
            corner_radius=6,
            fg_color="#2563eb",
            hover_color="#1d4ed8",
            font=ctk.CTkFont(size=11, weight="bold"),
            command=self._open_unit_manager,
        ).pack(side="right")

        self._unit_preset_var = ctk.StringVar(value=NO_PRESETS_LABEL)
        unit_preset_row = ctk.CTkFrame(unit_card, fg_color="transparent")
        unit_preset_row.pack(fill="x", padx=12, pady=(0, 4))
        unit_preset_row.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(
            unit_preset_row,
            text="Preset",
            width=46,
            font=ctk.CTkFont(size=11),
            text_color="#94a3b8",
            anchor="w",
        ).grid(row=0, column=0, padx=(0, 6), sticky="w")

        self._unit_preset_menu = ctk.CTkOptionMenu(
            unit_preset_row,
            values=[NO_PRESETS_LABEL],
            variable=self._unit_preset_var,
            command=self._on_sidebar_preset_changed,
            height=26,
            fg_color="#262e40",
            button_color="#334155",
            button_hover_color="#475569",
            font=ctk.CTkFont(size=11),
        )
        self._unit_preset_menu.grid(row=0, column=1, sticky="ew")

        self._unit_summary_label = ctk.CTkLabel(
            unit_card,
            text="",
            font=ctk.CTkFont(size=10),
            text_color="#64748b",
            anchor="w",
        )
        self._unit_summary_label.pack(fill="x", padx=12, pady=(0, 8))
        self._refresh_unit_summary()

        # ── Match Stats (Wins / Losses / Win Rate) ─────────────────────
        stats_card = ctk.CTkFrame(parent, fg_color="#1c212e", corner_radius=8)
        stats_card.pack(fill="x", padx=12, pady=(0, 12))

        stats_header = ctk.CTkFrame(stats_card, fg_color="transparent")
        stats_header.pack(fill="x", padx=12, pady=(10, 6))

        ctk.CTkLabel(
            stats_header,
            text="MATCH STATS",
            font=ctk.CTkFont(size=10, weight="bold"),
            text_color="#64748b",
        ).pack(side="left")

        ctk.CTkButton(
            stats_header,
            text="Reset",
            width=52,
            height=22,
            corner_radius=4,
            fg_color="#334155",
            hover_color="#475569",
            font=ctk.CTkFont(size=10),
            command=self._reset_match_stats,
        ).pack(side="right")

        stats_grid = ctk.CTkFrame(stats_card, fg_color="transparent")
        stats_grid.pack(fill="x", padx=12, pady=(0, 10))
        for col in range(3):
            stats_grid.grid_columnconfigure(col, weight=1)

        self._wins_val_label = self._build_stat_tile(stats_grid, 0, "WINS", "#4ade80")
        self._losses_val_label = self._build_stat_tile(stats_grid, 1, "LOSSES", "#f87171")
        self._winrate_val_label = self._build_stat_tile(stats_grid, 2, "WIN RATE", "#e2e8f0")
        self._refresh_match_stats()

    def _build_bottom_bar(self, parent: ctk.CTkFrame) -> None:
        # Left side: Clean, generous room for both lines
        status_group = ctk.CTkFrame(parent, fg_color="transparent")
        status_group.pack(side="left", fill="y", padx=16, pady=12)

        self._roblox_label = ctk.CTkLabel(
            status_group,
            text="Roblox: Checking...",
            font=ctk.CTkFont(size=13, weight="bold"),
            text_color="#cbd5e1",
            anchor="w",
        )
        self._roblox_label.pack(anchor="w", pady=(0, 2))

        self._status_label = ctk.CTkLabel(
            status_group,
            text="Status: Idle",
            font=ctk.CTkFont(size=12),
            text_color="#94a3b8",
            anchor="w",
        )
        self._status_label.pack(anchor="w")

        # Right side: F8 kill-switch badge, Debug, Align Roblox, Start/Stop
        actions_group = ctk.CTkFrame(parent, fg_color="transparent")
        actions_group.pack(side="right", fill="y", padx=16, pady=18)

        ctk.CTkLabel(
            actions_group,
            text=f"{PANIC_HOTKEY_LABEL}: KILL-SWITCH",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color="#fbbf24",
            fg_color="#2c210e",
            corner_radius=6,
            padx=12,
            pady=6,
        ).pack(side="left", padx=(0, 12))

        self._debug_btn = ctk.CTkButton(
            actions_group,
            text="Debug",
            width=80,
            height=38,
            corner_radius=6,
            fg_color="#1e2433",
            hover_color="#334155",
            font=ctk.CTkFont(size=12),
            command=self._open_debug_window,
        )
        self._debug_btn.pack(side="left", padx=(0, 8))

        self._align_btn = ctk.CTkButton(
            actions_group,
            text="Align Roblox",
            width=120,
            height=38,
            corner_radius=6,
            fg_color="#334155",
            hover_color="#475569",
            font=ctk.CTkFont(size=12, weight="bold"),
            command=lambda: self._resize_roblox(log_action=True),
        )
        self._align_btn.pack(side="left", padx=(0, 8))

        self._toggle_btn = ctk.CTkButton(
            actions_group,
            text="Start",
            width=108,
            height=38,
            corner_radius=6,
            fg_color="#16a34a",
            hover_color="#15803d",
            font=ctk.CTkFont(size=12, weight="bold"),
            command=self._toggle_macro,
        )
        self._toggle_btn.pack(side="left")

    # ── Settings Persistence ──────────────────────────────────────────
    def _get_menu_options(self) -> dict[str, str]:
        return {
            "play_story": self._play_story_var.get(),
            "play_stage": self._play_stage_var.get(),
            "play_diff": self._play_diff_var.get(),
            "raid_mode": self._raid_mode_var.get(),
            "raid_diff": self._raid_diff_var.get(),
            "cavern_type": self._cavern_type_var.get(),
            "cavern_diff": self._cavern_diff_var.get(),
            "rift_diff": self._rift_diff_var.get(),
            "rift_top_orbs": self._rift_top_orbs_var.get(),
            "rift_seven_orbs": self._rift_seven_orbs_var.get(),
        }

    def _add_mode_dropdown(
        self,
        parent: ctk.CTkFrame,
        label: str,
        variable: ctk.StringVar,
        values: list[str],
    ) -> None:
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", pady=(0, 4))
        row.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(
            row,
            text=label,
            width=74,
            font=ctk.CTkFont(size=11),
            text_color="#94a3b8",
            anchor="w",
        ).grid(row=0, column=0, padx=(0, 6), sticky="w")
        ctk.CTkOptionMenu(
            row,
            values=values,
            variable=variable,
            command=lambda _v: (self._persist_settings(), self._refresh_unit_summary()),
            height=26,
            fg_color="#262e40",
            button_color="#334155",
            button_hover_color="#475569",
            font=ctk.CTkFont(size=11),
        ).grid(row=0, column=1, sticky="ew")

    def _init_mode_frames(self) -> None:
        """Pre-build stacked opaque mode frames once for zero-flicker tkraise() switching."""
        self._mode_frames: dict[str, ctk.CTkFrame] = {}

        play_frame = ctk.CTkFrame(self._mode_opts_frame, fg_color="#1c212e")
        self._add_mode_dropdown(play_frame, "Story", self._play_story_var, PLAY_STORIES)
        self._add_mode_dropdown(play_frame, "Stage", self._play_stage_var, PLAY_STAGES)
        self._add_mode_dropdown(play_frame, "Difficulty", self._play_diff_var, PLAY_DIFFICULTIES)
        self._mode_frames["Play"] = play_frame

        raid_frame = ctk.CTkFrame(self._mode_opts_frame, fg_color="#1c212e")
        self._add_mode_dropdown(raid_frame, "Raid", self._raid_mode_var, RAID_MODES)
        self._add_mode_dropdown(raid_frame, "Difficulty", self._raid_diff_var, RAID_DIFFICULTIES)
        self._mode_frames["Raid"] = raid_frame

        cavern_frame = ctk.CTkFrame(self._mode_opts_frame, fg_color="#1c212e")
        self._add_mode_dropdown(cavern_frame, "Element", self._cavern_type_var, CAVERN_TYPES)
        self._add_mode_dropdown(cavern_frame, "Difficulty", self._cavern_diff_var, CAVERN_DIFFICULTIES)
        self._mode_frames["Caverns"] = cavern_frame

        rift_frame = ctk.CTkFrame(self._mode_opts_frame, fg_color="#1c212e")
        self._add_mode_dropdown(
            rift_frame,
            "Difficulty",
            self._rift_diff_var,
            list(RIFT_DIFFICULTY_CLICKS.keys()),
        )
        self._add_mode_dropdown(
            rift_frame,
            "Top Orbs",
            self._rift_top_orbs_var,
            list(RIFT_TOP_ORB_PRESETS.keys()),
        )
        self._add_mode_dropdown(
            rift_frame,
            "7-Orb Bar",
            self._rift_seven_orbs_var,
            RIFT_SEVEN_ORB_OPTIONS,
        )
        self._mode_frames["Artifact Rift"] = rift_frame

        empty_frame = ctk.CTkFrame(self._mode_opts_frame, fg_color="#1c212e")
        self._mode_frames["_empty"] = empty_frame

        for frame in self._mode_frames.values():
            frame.grid(row=0, column=0, sticky="nsew")

    def _rebuild_mode_options(self) -> None:
        if not hasattr(self, "_mode_frames"):
            self._init_mode_frames()
        dest = self._dest_var.get()
        target = self._mode_frames.get(dest, self._mode_frames["_empty"])
        target.tkraise()

    def _persist_settings(self) -> None:
        self._settings.update(
            {
                "selected_destination": self._dest_var.get(),
                "reconnect_enabled": bool(self._reconnect_var.get()),
                "private_server_url": self._server_url_entry.get().strip(),
                "webhook_enabled": bool(self._webhook_var.get()),
                "webhook_url": self._webhook_url_entry.get().strip(),
                "unit_keybinds": dict(self._keybinds),
                "selected_unit_presets": dict(self._selected_unit_presets),
                "wins": self._wins,
                "losses": self._losses,
                **self._get_menu_options(),
            }
        )
        _save_settings(self._settings)

    def _build_stat_tile(
        self,
        parent: ctk.CTkFrame,
        col: int,
        title: str,
        color: str,
    ) -> ctk.CTkLabel:
        tile = ctk.CTkFrame(parent, fg_color="#141824", corner_radius=6)
        tile.grid(row=0, column=col, sticky="ew", padx=3)
        ctk.CTkLabel(
            tile,
            text=title,
            font=ctk.CTkFont(size=9, weight="bold"),
            text_color="#64748b",
        ).pack(pady=(6, 0))
        val = ctk.CTkLabel(
            tile,
            text="0",
            font=ctk.CTkFont(size=15, weight="bold"),
            text_color=color,
        )
        val.pack(pady=(0, 6))
        return val

    def _refresh_match_stats(self) -> None:
        total = self._wins + self._losses
        rate = f"{(self._wins / total) * 100:.0f}%" if total > 0 else "--"
        self._wins_val_label.configure(text=str(self._wins))
        self._losses_val_label.configure(text=str(self._losses))
        self._winrate_val_label.configure(text=rate)

    def _reset_match_stats(self) -> None:
        self._wins = 0
        self._losses = 0
        self._refresh_match_stats()
        self._persist_settings()
        self._log("Match stats reset.")

    def _record_match_outcome(self, outcome: str) -> None:
        if outcome == "victory":
            self._wins += 1
        elif outcome == "defeat":
            self._losses += 1
        self._refresh_match_stats()
        self._persist_settings()

    def _get_active_map_name(self) -> str:
        dest = self._dest_var.get()
        if dest == "Play":
            return self._play_story_var.get()
        if dest == "Raid":
            return self._raid_mode_var.get()
        if dest == "Caverns":
            return self._cavern_type_var.get()
        return dest

    def _get_active_preset_name(self, map_name: str) -> str:
        names = list_preset_names(self._unit_presets, map_name)
        if not names:
            return ""
        chosen = self._selected_unit_presets.get(map_name, "")
        return chosen if chosen in names else names[0]

    def _set_active_preset_name(self, map_name: str, preset_name: str) -> None:
        if preset_name:
            self._selected_unit_presets[map_name] = preset_name
        else:
            self._selected_unit_presets.pop(map_name, None)
        self._persist_settings()
        self._refresh_unit_summary()

    def _on_sidebar_preset_changed(self, preset_name: str) -> None:
        if preset_name == NO_PRESETS_LABEL:
            return
        map_name = self._get_active_map_name()
        self._set_active_preset_name(map_name, preset_name)
        if self._unit_manager_window is not None and self._unit_manager_window.winfo_exists():
            if self._unit_manager_window._map_var.get() == map_name:
                self._unit_manager_window.load_map(map_name, preset_name=preset_name)

    def _refresh_unit_summary(self) -> None:
        if not hasattr(self, "_unit_summary_label"):
            return
        map_name = self._get_active_map_name()
        names = list_preset_names(self._unit_presets, map_name)
        if not names:
            self._unit_preset_menu.configure(values=[NO_PRESETS_LABEL])
            self._unit_preset_var.set(NO_PRESETS_LABEL)
            self._unit_summary_label.configure(text=f"Map: {map_name}  •  0 steps")
            return
        chosen = self._get_active_preset_name(map_name)
        self._unit_preset_menu.configure(values=names)
        self._unit_preset_var.set(chosen)
        preset = get_map_preset(self._unit_presets, map_name, preset_name=chosen)
        n = len(preset["steps"])
        self._unit_summary_label.configure(
            text=f"Map: {map_name}  •  {n} step{'s' if n != 1 else ''}"
        )

    def _open_unit_manager(self) -> None:
        map_name = self._get_active_map_name()
        preset_name = self._get_active_preset_name(map_name)
        if self._unit_manager_window is None or not self._unit_manager_window.winfo_exists():
            self._unit_manager_window = UnitManagerWindow(self)
        else:
            self._unit_manager_window.load_map(map_name, preset_name=preset_name or None)
            self._unit_manager_window.deiconify()
            self._unit_manager_window.lift()

    def _apply_reconnect_settings(self) -> None:
        url = self._server_url_entry.get().strip()
        enabled = bool(self._reconnect_var.get())
        self._reconnect.configure(url, enabled)
        self._persist_settings()
        self._log(f"Auto-reconnect {'enabled' if enabled else 'disabled'}.")

    def _apply_webhook_settings(self) -> None:
        url = self._webhook_url_entry.get().strip()
        enabled = bool(self._webhook_var.get())
        self._webhook.configure(url, enabled)
        self._persist_settings()

    def _test_webhook(self) -> None:
        self._apply_webhook_settings()
        self._webhook_status.configure(text="Sending...", text_color="#94a3b8")
        self._webhook.send_test()

    def _on_webhook_result(self, ok: bool, message: str) -> None:
        def _apply() -> None:
            self._webhook_status.configure(
                text="Sent" if ok else "Failed",
                text_color="#4ade80" if ok else "#f87171",
            )
            self._log(message)

        self.after(0, _apply)

    # ── Drag Auto-Align (waits until mouse button is released) ────────
    def _get_cutout_origin(self) -> tuple[int, int]:
        self.update_idletasks()
        return self._cutout.winfo_rootx(), self._cutout.winfo_rooty()

    def _init_cutout_pos(self) -> None:
        self._last_cutout_pos = self._get_cutout_origin()
        self._refresh_debug_telemetry()

    def _on_window_configure(self, event) -> None:
        if event.widget is not self:
            return
        pos = (self._cutout.winfo_rootx(), self._cutout.winfo_rooty())
        if self._last_cutout_pos is None:
            self._last_cutout_pos = pos
            return
        if pos == self._last_cutout_pos:
            return
        self._last_cutout_pos = pos
        if self._drag_align_job is not None:
            self.after_cancel(self._drag_align_job)
        self._drag_align_job = self.after(
            DRAG_ALIGN_DEBOUNCE_MS,
            self._perform_drag_align,
        )

    def _perform_drag_align(self) -> None:
        # Never interrupt Windows' drag loop while the user is holding the mouse button
        if is_left_mouse_down():
            self._drag_align_job = self.after(
                DRAG_MOUSE_POLL_MS,
                self._perform_drag_align,
            )
            return

        self._drag_align_job = None
        if find_roblox_window() is not None:
            self._resize_roblox(log_action=False)
        else:
            self._refresh_debug_telemetry()

    def _resize_roblox(self, log_action: bool = True) -> None:
        target_x, target_y = self._get_cutout_origin()
        ok, message, info = resize_and_align_roblox(
            x=target_x,
            y=target_y,
            width=ROBLOX_TARGET_WIDTH,
            height=ROBLOX_TARGET_HEIGHT,
        )
        self._last_action = message
        self._last_info = info
        self._update_roblox_label(info)
        if log_action:
            self._log(message)
        elif ok:
            self._refresh_debug_telemetry()

    # ── MacroEngine Startup Flow Callbacks ────────────────────────────
    def _engine_launch_roblox(self) -> bool:
        url = self._server_url_entry.get().strip()
        if not url:
            return False
        ok, message = launch_roblox_silent(url)
        self._log_async(message)
        return ok

    def _engine_align_roblox(self) -> None:
        done = threading_event = __import__("threading").Event()

        def _do() -> None:
            try:
                self._resize_roblox(log_action=True)
            finally:
                done.set()

        self.after(0, _do)
        threading_event.wait(timeout=4.0)

    def _engine_on_error(self, message: str) -> None:
        log_error(message)
        self._log_async(f"ERROR: {message}")
        self._webhook.send("Macro Error", message, COLOR_ERROR)
        if "stopping cleanly" in message.lower():
            self.after(0, lambda: self._set_running_button_state(False))

    def _engine_check_lobby(self, _info: Optional[WindowInfo]) -> bool:
        """Confirm lobby UI is visible inside the 1280x720 cutout box.

        Returns False if lobby.png is missing, unreadable, or not detected yet so
        MacroEngine's unified timeout + capped relaunch path handles all cases.
        """
        lobby_tpl = TEMPLATES_DIR / "lobby.png"
        if not lobby_tpl.exists():
            return False
        origin = self._last_cutout_pos or (ROBLOX_TARGET_X, ROBLOX_TARGET_Y)
        cx, cy = origin
        try:
            res = detect_template_in_box(
                lobby_tpl,
                box_x=cx,
                box_y=cy,
                box_w=ROBLOX_TARGET_WIDTH,
                box_h=ROBLOX_TARGET_HEIGHT,
                threshold=DEFAULT_MATCH_THRESHOLD,
            )
        except Exception as exc:
            log_error(f"Startup lobby check error: {exc}")
            self._log_async(f"Startup: lobby check error: {exc}")
            return False
        if res is not None and res.found:
            self._log_async(
                f"Startup: lobby detected ({res.confidence * 100:.1f}%)."
            )
            return True
        return False

    def _run_route_and_wait(self, destination: str) -> bool:
        if self._navigator.get_route_step_count(destination) <= 0:
            self._log_async(f"Startup: no guide recorded for '{destination}' yet (skipping).")
            return False
        if not self._navigator.replay(destination):
            return False
        while self._navigator.is_replaying and self._engine.is_running:
            time.sleep(0.1)
        return True

    def _engine_run_spawn_reset(self) -> bool:
        return self._run_route_and_wait("Back to Spawn")

    def _engine_run_destination(self) -> bool:
        dest = self._dest_var.get()
        if dest == "Back to Spawn":
            return False
        walked = self._run_route_and_wait(dest)
        if not walked or not self._engine.is_running:
            return walked
        menu_steps = build_menu_steps(dest, self._get_menu_options())
        if menu_steps:
            self._log_async(f"Startup: running baked menu flow for '{dest}' ({len(menu_steps)} steps).")
            if self._navigator.replay_steps(f"{dest} Menu", menu_steps):
                while self._navigator.is_replaying and self._engine.is_running:
                    time.sleep(0.1)
        return True

    def _canvas_origin_safe(self) -> tuple[int, int]:
        return self._last_cutout_pos or (ROBLOX_TARGET_X, ROBLOX_TARGET_Y)

    def _engine_wait_ready(self, stop_event: threading.Event) -> bool:
        ready_tpl = TEMPLATES_DIR / "ready.png"
        if not ready_tpl.exists():
            self._log_async("In-game: ready.png missing — skipping Ready click.")
            return False
        ox, oy = self._canvas_origin_safe()
        deadline = time.monotonic() + READY_DETECT_TIMEOUT
        while not stop_event.is_set() and time.monotonic() < deadline:
            try:
                res = detect_template_in_box(
                    ready_tpl,
                    box_x=ox,
                    box_y=oy,
                    box_w=ROBLOX_TARGET_WIDTH,
                    box_h=ROBLOX_TARGET_HEIGHT,
                    threshold=DEFAULT_MATCH_THRESHOLD,
                )
            except Exception as exc:
                self._log_async(f"In-game: Ready check error: {exc}")
                return False
            if res is not None and res.found:
                tx = ox + res.x + res.width // 2
                ty = oy + res.y + res.height // 2
                self._log_async(f"In-game: Ready detected ({res.confidence * 100:.1f}%) — clicking.")
                click_abs(tx, ty)
                stop_event.wait(0.6)
                return True
            stop_event.wait(0.6)
        self._log_async("In-game: Ready button not detected before timeout — continuing.")
        return False

    def _engine_check_rewards(self) -> bool:
        rewards_tpl = TEMPLATES_DIR / "rewards.png"
        if not rewards_tpl.exists():
            return False
        ox, oy = self._canvas_origin_safe()
        try:
            res = detect_template_in_box(
                rewards_tpl,
                box_x=ox,
                box_y=oy,
                box_w=ROBLOX_TARGET_WIDTH,
                box_h=ROBLOX_TARGET_HEIGHT,
                threshold=DEFAULT_MATCH_THRESHOLD,
            )
            return res is not None and res.found
        except Exception:
            return False

    def _engine_check_maxed_out(self) -> bool:
        maxed_tpl = TEMPLATES_DIR / "maxedout.png"
        if not maxed_tpl.exists():
            return False
        ox, oy = self._canvas_origin_safe()
        try:
            res = detect_template_in_box(
                maxed_tpl,
                box_x=ox,
                box_y=oy,
                box_w=ROBLOX_TARGET_WIDTH,
                box_h=ROBLOX_TARGET_HEIGHT,
                threshold=DEFAULT_MATCH_THRESHOLD,
            )
            return res is not None and res.found
        except Exception:
            return False

    def _engine_run_unit_preset(
        self,
        stop_event: threading.Event,
        should_abort,
    ) -> bool:
        map_name = self._get_active_map_name()
        preset_name = self._get_active_preset_name(map_name)
        if not preset_name:
            self._log_async(f"Units: no preset selected for '{map_name}'.")
            return True
        preset = get_map_preset(self._unit_presets, map_name, preset_name=preset_name)
        if not preset["steps"]:
            self._log_async(f"Units: no steps saved for '{map_name}' ({preset_name}).")
            return True
        self._log_async(f"Units: running '{map_name}' -> '{preset_name}' ({len(preset['steps'])} steps).")
        return run_unit_preset(
            preset=preset,
            keybinds=dict(self._keybinds),
            canvas_origin=self._canvas_origin_safe(),
            stop_event=stop_event,
            should_abort=should_abort,
            check_maxed_out=self._engine_check_maxed_out,
            on_log=self._log_async,
        )

    def _engine_handle_match_end(self, stop_event: threading.Event) -> bool:
        ox, oy = self._canvas_origin_safe()
        # Dismiss any open unit GUI & clear hover before capturing the clean outcome frame
        click_abs(ox + TOP_RIGHT_POS[0], oy + TOP_RIGHT_POS[1])
        if stop_event.wait(0.25):
            return False

        rewards_tpl = TEMPLATES_DIR / "rewards.png"
        outcome = "unknown"
        red_px = 0
        yellow_px = 0
        if rewards_tpl.exists():
            try:
                res = detect_end_outcome_in_box(
                    rewards_tpl,
                    box_x=ox,
                    box_y=oy,
                    box_w=ROBLOX_TARGET_WIDTH,
                    box_h=ROBLOX_TARGET_HEIGHT,
                    threshold=DEFAULT_MATCH_THRESHOLD,
                )
                outcome = res.outcome
                red_px = res.red_pixels
                yellow_px = res.yellow_pixels
            except Exception as exc:
                self._log_async(f"Outcome HSV error: {exc}")

        map_name = self._get_active_map_name()
        self.after(0, lambda o=outcome: self._record_match_outcome(o))

        wins_after = self._wins + (1 if outcome == "victory" else 0)
        losses_after = self._losses + (1 if outcome == "defeat" else 0)
        total = wins_after + losses_after
        rate_str = f"{(wins_after / total) * 100:.0f}%" if total > 0 else "--"
        stats_line = f"W: {wins_after}  |  L: {losses_after}  |  Win Rate: {rate_str}"

        if outcome == "victory":
            self._log_async(f"Match End: VICTORY (yellow={yellow_px}, red={red_px})")
            self._webhook.send(
                "Victory!",
                f"Map: **{map_name}**\n{stats_line}\nHSV pixels — yellow: `{yellow_px}`, red: `{red_px}`",
                COLOR_SUCCESS,
            )
        elif outcome == "defeat":
            self._log_async(f"Match End: DEFEAT (red={red_px}, yellow={yellow_px})")
            self._webhook.send(
                "Defeat",
                f"Map: **{map_name}**\n{stats_line}\nHSV pixels — red: `{red_px}`, yellow: `{yellow_px}`",
                COLOR_ERROR,
            )
        else:
            self._log_async(f"Match End: UNKNOWN (yellow={yellow_px}, red={red_px})")
            self._webhook.send(
                "Match Ended (Unknown)",
                f"Map: **{map_name}**\n{stats_line}\nHSV pixels — yellow: `{yellow_px}`, red: `{red_px}`",
                COLOR_WARNING,
            )

        if stop_event.is_set():
            return False

        # Auto-Replay by default (baked from pos_replay.json)
        self._log_async(f"Clicking Replay @ ({END_REPLAY_POS[0]}, {END_REPLAY_POS[1]}).")
        click_abs(ox + END_REPLAY_POS[0], oy + END_REPLAY_POS[1])
        stop_event.wait(REPLAY_CLICK_SETTLE)
        return not stop_event.is_set()

    # ── Macro Engine & Hotkeys ────────────────────────────────────────
    def _toggle_macro(self) -> None:
        if self._engine.is_running:
            self._navigator.stop_replay()
            self._engine.stop(reason="Stopped")
            self._set_running_button_state(False)
            self._log("Macro stopped by user.")
            self._webhook.send("Macro Stopped", "Stopped by user.", COLOR_INFO)
        else:
            self._apply_reconnect_settings()
            self._apply_webhook_settings()
            self._engine.start()
            self._set_running_button_state(True)
            self._log(f"Macro started (target: {self._dest_var.get()}).")
            self._webhook.send(
                "Macro Started",
                f"Target destination: **{self._dest_var.get()}**.",
                COLOR_INFO,
            )

    def _on_panic_hotkey(self) -> None:
        stopped_engine = self._engine.stop(reason="Stopped (F8)")
        stopped_replay = self._navigator.stop_replay()
        self.after(0, lambda: self._handle_panic_ui(stopped_engine, stopped_replay))

    def _handle_panic_ui(self, stopped_engine: bool, stopped_replay: bool) -> None:
        self._set_running_button_state(False)
        if stopped_engine or stopped_replay:
            self._update_status_text(f"Stopped ({PANIC_HOTKEY_LABEL})")
            self._log(f"PANIC STOP ({PANIC_HOTKEY_LABEL}) triggered.")
            self._webhook.send(
                "Panic Stop (F8)",
                "Macro / route replay halted via global kill-switch.",
                COLOR_WARNING,
            )
        else:
            self._log(f"{PANIC_HOTKEY_LABEL} pressed (already idle).")

    def _on_record_hotkey(self) -> None:
        self.after(0, self._toggle_recording)

    def _on_replay_hotkey(self) -> None:
        self.after(0, self._replay_route)

    def _toggle_recording(self) -> None:
        guide = self._selected_guide_name()
        if self._navigator.is_recording:
            self._navigator.stop_recording()
            if self._debug_window is not None and self._debug_window.winfo_exists():
                self._debug_window.set_recording_state(False)
            self._refresh_guide_dropdown(select_name=guide)
        else:
            if not guide or guide.startswith("("):
                self._log("Click '+ New' first to create a custom guide to record.")
                return
            if self._navigator.start_recording(guide):
                if self._debug_window is not None and self._debug_window.winfo_exists():
                    self._debug_window.set_recording_state(True)

    def _replay_route(self) -> None:
        guide = self._selected_guide_name()
        if not guide or guide.startswith("("):
            self._log("No custom guide selected to replay.")
            return
        self._navigator.replay(guide)

    def _on_destination_changed(self, _value: str) -> None:
        self._rebuild_mode_options()
        self._refresh_unit_summary()
        self._persist_settings()

    @staticmethod
    def _strip_guide_prefix(text: str) -> str:
        if text.startswith(("✓ ", "○ ")):
            return text[2:]
        return text

    def _selected_guide_name(self) -> str:
        return self._strip_guide_prefix(self._guide_var.get())

    def _format_guide_label(self, name: str) -> str:
        mark = "✓" if self._navigator.get_route_step_count(name) > 0 else "○"
        return f"{mark} {name}"

    def _get_recorder_guides(self) -> list[str]:
        return self._navigator.list_recorder_guides()

    def _get_recorder_display_guides(self) -> list[str]:
        guides = self._get_recorder_guides()
        if not guides:
            return ["(no custom guides)"]
        return [self._format_guide_label(g) for g in guides]

    def _refresh_guide_dropdown(self, select_name: Optional[str] = None) -> None:
        guides = self._get_recorder_guides()
        if not guides:
            self._guide_var.set("(no custom guides)")
            if self._debug_window is not None and self._debug_window.winfo_exists():
                self._debug_window.refresh_guide_list(["(no custom guides)"])
            self._refresh_route_badge()
            return
        display_guides = [self._format_guide_label(g) for g in guides]
        target = select_name if (select_name and select_name in guides) else self._selected_guide_name()
        if target not in guides:
            target = guides[0]
        self._guide_var.set(self._format_guide_label(target))
        if self._debug_window is not None and self._debug_window.winfo_exists():
            self._debug_window.refresh_guide_list(display_guides)
        self._refresh_route_badge()

    def _add_custom_guide(self) -> None:
        dialog = ctk.CTkInputDialog(
            text="Enter a name for the new JSON guide:",
            title="Add Custom Guide",
        )
        raw_name = dialog.get_input()
        if raw_name is None:
            return
        ok, label, msg = self._navigator.add_custom_guide(raw_name)
        if not ok:
            self._log(msg)
            return
        self._refresh_guide_dropdown(select_name=label)
        self._log(msg)

    def _delete_selected_guide(self) -> None:
        if self._navigator.is_recording or self._navigator.is_replaying:
            self._log("Stop recording/replay before deleting a guide.")
            return
        guide = self._selected_guide_name()
        ok, msg = self._navigator.delete_guide(guide)
        self._log(msg)
        if not ok:
            return
        self._refresh_guide_dropdown()

    def _on_guide_changed(self, _value: str) -> None:
        self._refresh_route_badge()

    def _refresh_route_badge(self) -> None:
        guide = self._selected_guide_name()
        guides = self._get_recorder_guides()
        done = sum(1 for g in guides if self._navigator.get_route_step_count(g) > 0)
        count = self._navigator.get_route_step_count(guide)
        if self._debug_window is not None and self._debug_window.winfo_exists():
            self._debug_window.update_guide_badge(count, done=done, total=len(guides))

    def _test_template_detection(self, template_name: str) -> None:
        if not template_name or template_name.startswith("("):
            msg = "Detect: No PNG template selected."
            if self._debug_window is not None and self._debug_window.winfo_exists():
                self._debug_window.update_detect_badge(msg, "#fbbf24")
            self._log(msg)
            return

        tpl_path = TEMPLATES_DIR / template_name
        cx, cy = self._get_cutout_origin()
        try:
            res = detect_template_in_box(
                tpl_path,
                box_x=cx,
                box_y=cy,
                box_w=ROBLOX_TARGET_WIDTH,
                box_h=ROBLOX_TARGET_HEIGHT,
                threshold=DEFAULT_MATCH_THRESHOLD,
            )
        except Exception as exc:
            msg = f"Detect error ({template_name}): {exc}"
            if self._debug_window is not None and self._debug_window.winfo_exists():
                self._debug_window.update_detect_badge(msg, "#f87171")
            self._log(msg)
            return

        if res is None:
            msg = f"Detect: {template_name} larger than 1280x720 box."
            color = "#fbbf24"
        elif res.found:
            msg = f"FOUND {template_name} ({res.confidence * 100:.1f}%) @ ({res.x}, {res.y}) in box"
            color = "#4ade80"
        else:
            msg = f"NOT FOUND {template_name} (best {res.confidence * 100:.1f}%)"
            color = "#f87171"

        if self._debug_window is not None and self._debug_window.winfo_exists():
            self._debug_window.update_detect_badge(msg, color)
        self._log(f"{msg} [box=({cx},{cy},{ROBLOX_TARGET_WIDTH}x{ROBLOX_TARGET_HEIGHT})]")

    def _test_hsv_outcome(self) -> None:
        rewards_tpl = TEMPLATES_DIR / "rewards.png"
        if not rewards_tpl.exists():
            msg = "HSV: rewards.png missing in templates/."
            if self._debug_window is not None and self._debug_window.winfo_exists():
                self._debug_window.update_hsv_badge(msg, "#fbbf24")
            self._log(msg)
            return

        cx, cy = self._get_cutout_origin()
        try:
            res = detect_end_outcome_in_box(
                rewards_tpl,
                box_x=cx,
                box_y=cy,
                box_w=ROBLOX_TARGET_WIDTH,
                box_h=ROBLOX_TARGET_HEIGHT,
                threshold=DEFAULT_MATCH_THRESHOLD,
            )
        except Exception as exc:
            msg = f"HSV error: {exc}"
            if self._debug_window is not None and self._debug_window.winfo_exists():
                self._debug_window.update_hsv_badge(msg, "#f87171")
            self._log(msg)
            return

        if not res.rewards_found:
            msg = f"NO REWARDS ({res.rewards_confidence * 100:.1f}%)"
            color = "#94a3b8"
        elif res.outcome == "victory":
            msg = f"VICTORY  (Y={res.yellow_pixels}, R={res.red_pixels})"
            color = "#4ade80"
        elif res.outcome == "defeat":
            msg = f"DEFEAT  (R={res.red_pixels}, Y={res.yellow_pixels})"
            color = "#f87171"
        else:
            msg = f"UNKNOWN  (Y={res.yellow_pixels}, R={res.red_pixels})"
            color = "#fbbf24"

        if self._debug_window is not None and self._debug_window.winfo_exists():
            self._debug_window.update_hsv_badge(msg, color)
        self._log(
            f"Test HSV: {msg} [rewards={res.rewards_confidence * 100:.1f}%, crop={res.crop_box}]"
        )

    def _on_navigator_status_async(self, message: str) -> None:
        self.after(0, lambda: self._handle_navigator_status(message))

    def _handle_navigator_status(self, message: str) -> None:
        self._last_action = message
        self._update_status_text(message)
        self._log(message)

    def _on_engine_tick_info(self, info: Optional[WindowInfo]) -> None:
        if self._reconnect.check_disconnected(info):
            if self._reconnect.trigger_relaunch():
                self._log_async("Disconnect detected — launching auto-reconnect.")
                self._webhook.send(
                    "Disconnect Detected",
                    "Attempting automatic private server relaunch.",
                    COLOR_ERROR,
                )

    def _on_reconnected_async(self) -> None:
        self.after(0, self._handle_reconnected)

    def _handle_reconnected(self) -> None:
        self._log("Roblox reconnected — aligning canvas.")
        self._resize_roblox(log_action=True)
        self._webhook.send(
            "Reconnected",
            "Roblox relaunched and aligned to canvas.",
            COLOR_INFO,
        )

    # ── UI Updates & Debug Window ─────────────────────────────────────
    def _set_running_button_state(self, running: bool) -> None:
        if running:
            self._toggle_btn.configure(
                text="Stop",
                fg_color="#dc2626",
                hover_color="#b91c1c",
            )
        else:
            self._toggle_btn.configure(
                text="Start",
                fg_color="#16a34a",
                hover_color="#15803d",
            )

    def _schedule_status_update(self, message: str) -> None:
        self.after(0, lambda: self._update_status_text(message))

    def _update_status_text(self, message: str) -> None:
        self._status_label.configure(text=f"Status: {message}")

    def _update_roblox_label(self, info: Optional[WindowInfo]) -> None:
        self._last_info = info
        if info is None:
            self._roblox_label.configure(
                text="Roblox: Not found",
                text_color="#f87171",
            )
        else:
            self._roblox_label.configure(
                text="Roblox: Ready",
                text_color="#4ade80",
            )
        self._refresh_debug_telemetry()

    def _open_debug_window(self) -> None:
        if self._debug_window is None or not self._debug_window.winfo_exists():
            self._debug_window = DebugWindow(self)
            for line in self._log_history:
                self._debug_window.append_log(line)
        else:
            self._debug_window.deiconify()
            self._debug_window.lift()
        self._debug_window.set_recording_state(self._navigator.is_recording)
        self._refresh_route_badge()
        self._refresh_debug_telemetry()
        self._debug_window.start_cursor_poll()

    def test_auto_reconnect(self) -> None:
        """Manual test trigger from the Debug window (bypasses enabled switch & force-restarts)."""
        self._apply_reconnect_settings()
        url = self._server_url_entry.get().strip()
        if not url:
            self._log("Test Reconnect: enter a private server link first.")
            return
        self._log("Test Reconnect: restarting Roblox into private server...")

        def _worker() -> None:
            ok, message = launch_roblox_silent(url, force_restart=True)
            self._log_async(
                f"Test Reconnect: {message}" if ok else f"Test Reconnect failed: {message}"
            )

        threading.Thread(target=_worker, daemon=True).start()

    def _refresh_debug_telemetry(self) -> None:
        if self._debug_window is None or not self._debug_window.winfo_exists():
            return
        pos = self._last_cutout_pos or (
            self._cutout.winfo_rootx(),
            self._cutout.winfo_rooty(),
        )
        gui_geom = (
            self.winfo_x(),
            self.winfo_y(),
            self.winfo_width(),
            self.winfo_height(),
        )
        pt = wintypes.POINT()
        ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
        rx = pt.x - pos[0]
        ry = pt.y - pos[1]
        inside = 0 <= rx < ROBLOX_TARGET_WIDTH and 0 <= ry < ROBLOX_TARGET_HEIGHT
        cursor_text = f"({rx}, {ry})" if inside else f"({rx}, {ry}) [outside]"
        self._debug_window.update_telemetry(
            self._last_info,
            pos,
            gui_geom,
            self._last_action,
            cursor_box_text=cursor_text,
        )

    def _log_async(self, message: str) -> None:
        self.after(0, lambda: self._log(message))

    def _log(self, message: str) -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        line = f"[{stamp}] {message}"
        self._log_history.append(line)
        if len(self._log_history) > 250:
            self._log_history = self._log_history[-250:]
        if self._debug_window is not None and self._debug_window.winfo_exists():
            self._debug_window.append_log(line)
        self._refresh_debug_telemetry()

    def _poll_roblox_window(self) -> None:
        if not self._polling:
            return
        info = find_roblox_window()
        self._update_roblox_label(info)
        self.after(WINDOW_POLL_INTERVAL_MS, self._poll_roblox_window)

    def _on_close(self) -> None:
        self._polling = False
        self._persist_settings()
        self._reconnect.cancel()
        if self._unit_manager_window is not None and self._unit_manager_window.winfo_exists():
            self._unit_manager_window.hide()
        if self._navigator.is_recording:
            self._navigator.stop_recording()
        self._navigator.stop_replay()
        self._hotkey.stop()
        self._engine.stop(reason="Closing")
        self.destroy()
