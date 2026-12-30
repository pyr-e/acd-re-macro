"""Shared configuration constants for ACD:RE Macro v0.2."""

from pathlib import Path

APP_NAME = "ACD:RE Macro"
APP_VERSION = "0.2"
WINDOW_TITLE = f"{APP_NAME} v{APP_VERSION}"

# Base directories
BASE_DIR = Path(__file__).resolve().parent.parent
ROUTES_DIR = BASE_DIR / "routes"
TEMPLATES_DIR = BASE_DIR / "templates"
SETTINGS_FILE = BASE_DIR / "settings.json"

# Target Roblox inner client canvas dimensions and default screen offset (pixels)
ROBLOX_TARGET_WIDTH = 1280
ROBLOX_TARGET_HEIGHT = 720
ROBLOX_TARGET_X = 0
ROBLOX_TARGET_Y = 0

# YouTube-style framing GUI layout dimensions and click-through chroma key
RIGHT_PANEL_WIDTH = 340
BOTTOM_BAR_HEIGHT = 76
TRANSPARENT_KEY = "#010203"

# Accepted executable name substring for reliable window detection on Windows
ROBLOX_PROCESS_NAME = "robloxplayerbeta.exe"
ROBLOX_TITLE_KEYWORDS = ("roblox",)

# Global hotkeys (F6=Replay, F7=Record/Stop, F8=Kill-Switch; avoids Roblox F9-F12)
REPLAY_HOTKEY_LABEL = "F6"
ROUTE_HOTKEY_LABEL = "F7"
PANIC_HOTKEY_LABEL = "F8"

# GUI / engine polling & debounce intervals
WINDOW_POLL_INTERVAL_MS = 1500
DRAG_ALIGN_DEBOUNCE_MS = 120
DRAG_MOUSE_POLL_MS = 80
ENGINE_TICK_INTERVAL = 0.25

# Clean user-facing lobby destination list (main GUI dropdown)
LOBBY_AREAS: list[str] = [
    "Play Area",
    "Raid",
    "Rift",
    "Caverns",
    "Christmas Event",
]

# Developer route guides in routes/ (Debug window recorder dropdown)
ROUTE_GUIDES: dict[str, str] = {
    "Back to Spawn": "back_to_spawn.json",
    "Play Area": "play_area.json",
    "Play Area Menu": "play_area_menu.json",
    "Raid": "raid.json",
    "Raid Menu": "raid_menu.json",
    "Rift": "rift.json",
    "Rift Menu": "rift_menu.json",
    "Caverns": "caverns.json",
    "Caverns Menu": "caverns_menu.json",
    "Christmas Event": "christmas_event.json",
    "Christmas Event Menu": "christmas_event_menu.json",
}

# Kept as an alias so existing imports stay compatible
LOBBY_DESTINATIONS: dict[str, str] = ROUTE_GUIDES

# Default OpenCV template matching threshold (used for lobby / disconnect checks)
DEFAULT_MATCH_THRESHOLD = 0.85

# Startup flow settle delays (seconds)
LOBBY_SETTLE_DELAY = 1.5
SPAWN_RESET_SETTLE_DELAY = 1.2
