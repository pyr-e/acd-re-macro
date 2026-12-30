"""YouTube-style dark framing GUI for ACD:RE Macro v0.1.

Features a unified dark frame with a transparent 1280x720 top-left cutout for
Roblox (clicks pass straight through; zero HWND embedding).
"""

from __future__ import annotations

import customtkinter as ctk

from core.config import (
    APP_NAME,
    APP_VERSION,
    BOTTOM_BAR_HEIGHT,
    PANIC_HOTKEY_LABEL,
    RIGHT_PANEL_WIDTH,
    ROBLOX_TARGET_HEIGHT,
    ROBLOX_TARGET_WIDTH,
    ROBLOX_TARGET_X,
    ROBLOX_TARGET_Y,
    TRANSPARENT_KEY,
    WINDOW_POLL_INTERVAL_MS,
    WINDOW_TITLE,
)
from core.hotkey_handler import GlobalHotkeyHandler
from core.macro_engine import MacroEngine
from core.window_manager import (
    WindowInfo,
    WindowState,
    find_roblox_window,
    resize_and_align_roblox,
)

STATE_COLORS = {
    WindowState.FLOATING.value: "#4ade80",
    WindowState.MAXIMIZED.value: "#fbbf24",
    WindowState.FULLSCREEN.value: "#f97316",
    WindowState.MINIMIZED.value: "#94a3b8",
}


class MacroApp(ctk.CTk):
    """Unified dark framing controller with a click-through Roblox cutout."""

    def __init__(self) -> None:
        super().__init__()

        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("dark-blue")

        self.title(WINDOW_TITLE)
        total_w = ROBLOX_TARGET_WIDTH + RIGHT_PANEL_WIDTH
        total_h = ROBLOX_TARGET_HEIGHT + BOTTOM_BAR_HEIGHT
        self.geometry(f"{total_w}x{total_h}+{ROBLOX_TARGET_X}+{ROBLOX_TARGET_Y}")
        self.resizable(False, False)

        # Make chroma-key pixels fully transparent and click-through on Windows
        self.configure(fg_color=TRANSPARENT_KEY)
        self.attributes("-transparentcolor", TRANSPARENT_KEY)
        self.attributes("-topmost", True)

        # Core components
        self._engine = MacroEngine(on_status=self._schedule_status_update)
        self._hotkey = GlobalHotkeyHandler(on_panic=self._on_panic_hotkey)
        self._polling = True
        self._topmost_var = ctk.BooleanVar(value=True)

        self._build_ui()
        self._hotkey.start()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        # Start periodic Roblox window detection
        self._poll_roblox_window()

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

        # Right side panel: Macro controls & future slot/module space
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

        # Bottom bar: Window state, macro status, Start/Stop, Align Roblox, F8 indicator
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
        header.pack(fill="x", padx=14, pady=(14, 8))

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

        # Macro controls card
        controls_card = ctk.CTkFrame(parent, fg_color="#1c212e", corner_radius=8)
        controls_card.pack(fill="x", padx=12, pady=(4, 10))

        ctk.CTkLabel(
            controls_card,
            text="MACRO CONTROLS",
            font=ctk.CTkFont(size=10, weight="bold"),
            text_color="#64748b",
            anchor="w",
        ).pack(fill="x", padx=12, pady=(10, 6))

        self._side_toggle_btn = ctk.CTkButton(
            controls_card,
            text="Start Macro",
            height=34,
            corner_radius=6,
            fg_color="#16a34a",
            hover_color="#15803d",
            font=ctk.CTkFont(size=12, weight="bold"),
            command=self._toggle_macro,
        )
        self._side_toggle_btn.pack(fill="x", padx=12, pady=(0, 8))

        self._side_align_btn = ctk.CTkButton(
            controls_card,
            text=f"Align Roblox ({ROBLOX_TARGET_WIDTH}x{ROBLOX_TARGET_HEIGHT})",
            height=32,
            corner_radius=6,
            fg_color="#334155",
            hover_color="#475569",
            font=ctk.CTkFont(size=12),
            command=self._resize_roblox,
        )
        self._side_align_btn.pack(fill="x", padx=12, pady=(0, 10))

        pin_row = ctk.CTkFrame(controls_card, fg_color="transparent")
        pin_row.pack(fill="x", padx=12, pady=(0, 10))

        ctk.CTkSwitch(
            pin_row,
            text="Keep Frame On Top",
            variable=self._topmost_var,
            command=self._toggle_topmost,
            font=ctk.CTkFont(size=12),
            text_color="#cbd5e1",
        ).pack(side="left")

        # Canvas info card
        info_card = ctk.CTkFrame(parent, fg_color="#1c212e", corner_radius=8)
        info_card.pack(fill="x", padx=12, pady=(0, 10))

        ctk.CTkLabel(
            info_card,
            text="CANVAS READOUT",
            font=ctk.CTkFont(size=10, weight="bold"),
            text_color="#64748b",
            anchor="w",
        ).pack(fill="x", padx=12, pady=(10, 4))

        self._canvas_label = ctk.CTkLabel(
            info_card,
            text="Target: 1280x720 inner canvas\nActual: --",
            font=ctk.CTkFont(size=11),
            text_color="#cbd5e1",
            justify="left",
            anchor="w",
        )
        self._canvas_label.pack(fill="x", padx=12, pady=(0, 10))

        # Future slots / modules placeholder space
        modules_card = ctk.CTkFrame(parent, fg_color="#1c212e", corner_radius=8)
        modules_card.pack(fill="both", expand=True, padx=12, pady=(0, 12))

        ctk.CTkLabel(
            modules_card,
            text="SLOTS & MODULES",
            font=ctk.CTkFont(size=10, weight="bold"),
            text_color="#64748b",
            anchor="w",
        ).pack(fill="x", padx=12, pady=(10, 8))

        for slot_name in (
            "Unit Slots (Coming Soon)",
            "Stage / Lobby Automation",
            "Auto-Reconnect Module",
            "Discord Webhook Alerts",
        ):
            slot = ctk.CTkFrame(
                modules_card,
                fg_color="#141824",
                corner_radius=6,
                border_width=1,
                border_color="#262d3f",
                height=42,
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
        # Left side: Window state & macro status readouts
        status_group = ctk.CTkFrame(parent, fg_color="transparent")
        status_group.pack(side="left", fill="y", padx=14, pady=8)

        self._roblox_label = ctk.CTkLabel(
            status_group,
            text="Roblox: Checking...",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color="#cbd5e1",
            anchor="w",
        )
        self._roblox_label.pack(anchor="w")

        self._status_label = ctk.CTkLabel(
            status_group,
            text="Status: Idle",
            font=ctk.CTkFont(size=11),
            text_color="#94a3b8",
            anchor="w",
        )
        self._status_label.pack(anchor="w")

        # Right side: F8 kill-switch indicator, Align Roblox, Start/Stop
        actions_group = ctk.CTkFrame(parent, fg_color="transparent")
        actions_group.pack(side="right", fill="y", padx=14, pady=12)

        self._kill_badge = ctk.CTkLabel(
            actions_group,
            text=f"{PANIC_HOTKEY_LABEL}: KILL-SWITCH",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color="#fbbf24",
            fg_color="#2c210e",
            corner_radius=6,
            padx=10,
            pady=4,
        )
        self._kill_badge.pack(side="left", padx=(0, 12))

        self._align_btn = ctk.CTkButton(
            actions_group,
            text="Align Roblox",
            width=120,
            height=34,
            corner_radius=6,
            fg_color="#334155",
            hover_color="#475569",
            font=ctk.CTkFont(size=12, weight="bold"),
            command=self._resize_roblox,
        )
        self._align_btn.pack(side="left", padx=(0, 8))

        self._toggle_btn = ctk.CTkButton(
            actions_group,
            text="Start",
            width=110,
            height=34,
            corner_radius=6,
            fg_color="#16a34a",
            hover_color="#15803d",
            font=ctk.CTkFont(size=12, weight="bold"),
            command=self._toggle_macro,
        )
        self._toggle_btn.pack(side="left")

    def _toggle_topmost(self) -> None:
        self.attributes("-topmost", bool(self._topmost_var.get()))

    def _toggle_macro(self) -> None:
        if self._engine.is_running:
            self._engine.stop(reason="Stopped by user")
            self._set_running_button_state(False)
        else:
            self._engine.start()
            self._set_running_button_state(True)

    def _resize_roblox(self) -> None:
        self.update_idletasks()
        target_x = self._cutout.winfo_rootx()
        target_y = self._cutout.winfo_rooty()
        ok, message, info = resize_and_align_roblox(
            x=target_x,
            y=target_y,
            width=ROBLOX_TARGET_WIDTH,
            height=ROBLOX_TARGET_HEIGHT,
        )
        self._update_status_text(message)
        self._update_roblox_label(info)
        if not ok:
            self._roblox_label.configure(text_color="#f87171")

    def _on_panic_hotkey(self) -> None:
        """Called from pynput listener thread when F8 is pressed."""
        stopped = self._engine.stop(reason=f"PANIC STOP ({PANIC_HOTKEY_LABEL})")
        self.after(0, lambda: self._handle_panic_ui(stopped))

    def _handle_panic_ui(self, stopped: bool) -> None:
        self._set_running_button_state(False)
        if stopped:
            self._update_status_text(f"PANIC STOP ({PANIC_HOTKEY_LABEL})")
        else:
            self._update_status_text(f"{PANIC_HOTKEY_LABEL} pressed (already idle)")

    def _set_running_button_state(self, running: bool) -> None:
        if running:
            self._toggle_btn.configure(
                text="Stop",
                fg_color="#dc2626",
                hover_color="#b91c1c",
            )
            self._side_toggle_btn.configure(
                text="Stop Macro",
                fg_color="#dc2626",
                hover_color="#b91c1c",
            )
        else:
            self._toggle_btn.configure(
                text="Start",
                fg_color="#16a34a",
                hover_color="#15803d",
            )
            self._side_toggle_btn.configure(
                text="Start Macro",
                fg_color="#16a34a",
                hover_color="#15803d",
            )

    def _schedule_status_update(self, message: str) -> None:
        self.after(0, lambda: self._update_status_text(message))

    def _update_status_text(self, message: str) -> None:
        self._status_label.configure(text=f"Status: {message}")

    def _update_roblox_label(self, info: WindowInfo | None) -> None:
        if info is None:
            self._roblox_label.configure(
                text="Roblox: Not detected",
                text_color="#f87171",
            )
            self._canvas_label.configure(
                text=f"Target: {ROBLOX_TARGET_WIDTH}x{ROBLOX_TARGET_HEIGHT} inner canvas\nActual: Not detected"
            )
            return

        color = STATE_COLORS.get(info.state, "#4ade80")
        self._roblox_label.configure(
            text=f"Roblox: {info.state} ({info.client_width}x{info.client_height} @ {info.client_x},{info.client_y})",
            text_color=color,
        )
        self._canvas_label.configure(
            text=(
                f"Target: {ROBLOX_TARGET_WIDTH}x{ROBLOX_TARGET_HEIGHT} inner canvas\n"
                f"Actual: {info.client_width}x{info.client_height} ({info.state})"
            )
        )

    def _poll_roblox_window(self) -> None:
        if not self._polling:
            return
        info = find_roblox_window()
        self._update_roblox_label(info)
        self.after(WINDOW_POLL_INTERVAL_MS, self._poll_roblox_window)

    def _on_close(self) -> None:
        self._polling = False
        self._hotkey.stop()
        self._engine.stop(reason="Closing")
        self.destroy()
