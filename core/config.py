"""Shared configuration constants for ACD:RE Macro v0.1."""

APP_NAME = "ACD:RE Macro"
APP_VERSION = "0.1"
WINDOW_TITLE = f"{APP_NAME} v{APP_VERSION}"

# Target Roblox inner client canvas dimensions and default screen offset (pixels)
ROBLOX_TARGET_WIDTH = 1280
ROBLOX_TARGET_HEIGHT = 720
ROBLOX_TARGET_X = 0
ROBLOX_TARGET_Y = 0

# YouTube-style framing GUI layout dimensions and click-through chroma key
RIGHT_PANEL_WIDTH = 280
BOTTOM_BAR_HEIGHT = 60
TRANSPARENT_KEY = "#010203"

# Accepted executable name substring for reliable window detection on Windows
ROBLOX_PROCESS_NAME = "robloxplayerbeta.exe"
ROBLOX_TITLE_KEYWORDS = ("roblox",)

# Global panic kill-switch key
PANIC_HOTKEY_LABEL = "F8"

# GUI / engine polling intervals (ms / seconds)
WINDOW_POLL_INTERVAL_MS = 1500
ENGINE_TICK_INTERVAL = 0.25

# Default OpenCV template matching threshold (used in future versions)
DEFAULT_MATCH_THRESHOLD = 0.85
