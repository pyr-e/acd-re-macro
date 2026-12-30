"""YouTube-style dark framing GUI for ACD:RE Macro v0.3.

Features a unified always-on-top dark frame with a true 1280x720 physical-pixel
transparent cutout for Roblox (clicks pass straight through; zero HWND embedding),
mouse-release drag auto-align, dedicated Debug window, Lobby Route Recorder (F7)
with Back to Spawn reset, Auto-Reconnect, and Discord Webhooks.
"""

from __future__ import annotations

import ctypes
import json
import time
from datetime import datetime
from typing import Optional

import customtkinter as ctk

from core.config import (
    APP_NAME,
    APP_VERSION,
    BOTTOM_BAR_HEIGHT,
    DRAG_ALIGN_DEBOUNCE_MS,
    DRAG_MOUSE_POLL_MS,
    LOBBY_AREAS,
    PANIC_HOTKEY_LABEL,
    PLAY_DIFFICULTIES,
    PLAY_STAGES,
    PLAY_STORIES,
    RAID_DIFFICULTIES,
    RAID_MODES,
    CAVERN_DIFFICULTIES,
    CAVERN_TYPES,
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
    TRANSPARENT_KEY,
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
from core.vision import detect_template_in_box, list_templates
from core.webhook import COLOR_ERROR, COLOR_INFO, COLOR_WARNING, DiscordWebhookNotifier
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
        self.geometry("480x580")
        self.minsize(420, 480)
        self.attributes("-topmost", True)
        self.configure(fg_color="#0f1218")
        self.protocol("WM_DELETE_WINDOW", self.hide)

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
            text="Test Detect",
            width=86,
            height=28,
            corner_radius=6,
            fg_color="#2563eb",
            hover_color="#1d4ed8",
            font=ctk.CTkFont(size=11, weight="bold"),
            command=lambda: master._test_template_detection(self._template_var.get()),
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

    def update_detect_badge(self, text: str, color: str = "#94a3b8") -> None:
        self._detect_badge.configure(text=text, text_color=color)

    def hide(self) -> None:
        self.withdraw()

    def update_telemetry(
        self,
        info: Optional[WindowInfo],
        cutout_pos: tuple[int, int],
        gui_geom: tuple[int, int, int, int],
        last_action: str,
    ) -> None:
        cx, cy = cutout_pos
        gx, gy, gw, gh = gui_geom
        if info is None:
            text = (
                f"Roblox State : Not detected\n"
                f"Inner Canvas : --\n"
                f"Outer Window : --\n"
                f"Frame Cutout : ({cx}, {cy}) target {ROBLOX_TARGET_WIDTH}x{ROBLOX_TARGET_HEIGHT}\n"
                f"GUI Window   : {gw}x{gh} @ ({gx}, {gy})\n"
                f"Last Action  : {last_action}"
            )
        else:
            text = (
                f"Roblox State : {info.state}\n"
                f"Inner Canvas : {info.client_width}x{info.client_height} @ ({info.client_x}, {info.client_y})\n"
                f"Outer Window : {info.width}x{info.height} @ ({info.x}, {info.y})\n"
                f"Frame Cutout : ({cx}, {cy}) target {ROBLOX_TARGET_WIDTH}x{ROBLOX_TARGET_HEIGHT}\n"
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
        self._polling = True
        self._drag_align_job: Optional[str] = None
        self._last_cutout_pos: Optional[tuple[int, int]] = None
        self._last_info: Optional[WindowInfo] = None
        self._last_action = "Ready"
        self._log_history: list[str] = []
        self._debug_window: Optional[DebugWindow] = None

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

        self._mode_opts_frame = ctk.CTkFrame(lobby_card, fg_color="transparent")
        self._mode_opts_frame.pack(fill="x", padx=12, pady=(0, 10))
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

        # ── Future Unit Slots Placeholder ──────────────────────────────
        slots_card = ctk.CTkFrame(parent, fg_color="#1c212e", corner_radius=8)
        slots_card.pack(fill="both", expand=True, padx=12, pady=(0, 12))

        ctk.CTkLabel(
            slots_card,
            text="FUTURE MODULES",
            font=ctk.CTkFont(size=10, weight="bold"),
            text_color="#64748b",
            anchor="w",
        ).pack(fill="x", padx=12, pady=(10, 8))

        for slot_name in (
            "Unit Slots & Placement",
            "Stage / Difficulty Config",
        ):
            slot = ctk.CTkFrame(
                slots_card,
                fg_color="#141824",
                corner_radius=6,
                border_width=1,
                border_color="#262d3f",
                height=38,
            )
            slot.pack(fill="x", padx=12, pady=(0, 8))
            slot.pack_propagate(False)
            ctk.CTkLabel(
                slot,
                text=slot_name,
                font=ctk.CTkFont(size=11),
                text_color="#64748b",
                anchor="w",
            ).pack(fill="both", expand=True, padx=10)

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
        label: str,
        variable: ctk.StringVar,
        values: list[str],
    ) -> None:
        row = ctk.CTkFrame(self._mode_opts_frame, fg_color="transparent")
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
            command=lambda _v: self._persist_settings(),
            height=26,
            fg_color="#262e40",
            button_color="#334155",
            button_hover_color="#475569",
            font=ctk.CTkFont(size=11),
        ).grid(row=0, column=1, sticky="ew")

    def _rebuild_mode_options(self) -> None:
        for child in self._mode_opts_frame.winfo_children():
            child.destroy()
        dest = self._dest_var.get()
        if dest == "Play":
            self._add_mode_dropdown("Story", self._play_story_var, PLAY_STORIES)
            self._add_mode_dropdown("Stage", self._play_stage_var, PLAY_STAGES)
            self._add_mode_dropdown("Difficulty", self._play_diff_var, PLAY_DIFFICULTIES)
        elif dest == "Raid":
            self._add_mode_dropdown("Raid", self._raid_mode_var, RAID_MODES)
            self._add_mode_dropdown("Difficulty", self._raid_diff_var, RAID_DIFFICULTIES)
        elif dest == "Caverns":
            self._add_mode_dropdown("Element", self._cavern_type_var, CAVERN_TYPES)
            self._add_mode_dropdown("Difficulty", self._cavern_diff_var, CAVERN_DIFFICULTIES)
        elif dest == "Artifact Rift":
            self._add_mode_dropdown(
                "Difficulty",
                self._rift_diff_var,
                list(RIFT_DIFFICULTY_CLICKS.keys()),
            )
            self._add_mode_dropdown(
                "Top Orbs",
                self._rift_top_orbs_var,
                list(RIFT_TOP_ORB_PRESETS.keys()),
            )
            self._add_mode_dropdown(
                "7-Orb Bar",
                self._rift_seven_orbs_var,
                RIFT_SEVEN_ORB_OPTIONS,
            )

    def _persist_settings(self) -> None:
        self._settings.update(
            {
                "selected_destination": self._dest_var.get(),
                "reconnect_enabled": bool(self._reconnect_var.get()),
                "private_server_url": self._server_url_entry.get().strip(),
                "webhook_enabled": bool(self._webhook_var.get()),
                "webhook_url": self._webhook_url_entry.get().strip(),
                **self._get_menu_options(),
            }
        )
        _save_settings(self._settings)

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

    def test_auto_reconnect(self) -> None:
        """Manual test trigger from the Debug window (bypasses enabled switch)."""
        self._apply_reconnect_settings()
        url = self._server_url_entry.get().strip()
        if not url:
            self._log("Test Reconnect: enter a private server link first.")
            return
        ok, message = launch_roblox_silent(url)
        self._log(f"Test Reconnect: {message}" if ok else f"Test Reconnect failed: {message}")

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
        self._debug_window.update_telemetry(
            self._last_info,
            pos,
            gui_geom,
            self._last_action,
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
        if self._navigator.is_recording:
            self._navigator.stop_recording()
        self._navigator.stop_replay()
        self._hotkey.stop()
        self._engine.stop(reason="Closing")
        self.destroy()
