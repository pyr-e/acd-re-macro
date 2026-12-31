"""Shared configuration constants for ACD:RE Macro v0.4."""

from pathlib import Path

APP_NAME = "ACD:RE Macro"
APP_VERSION = "0.4"
WINDOW_TITLE = f"{APP_NAME} v{APP_VERSION}"

# Base directories
BASE_DIR = Path(__file__).resolve().parent.parent
ROUTES_DIR = BASE_DIR / "routes"
TEMPLATES_DIR = BASE_DIR / "templates"
SETTINGS_FILE = BASE_DIR / "settings.json"
UNIT_PRESETS_FILE = BASE_DIR / "unit_presets.json"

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
    "Play",
    "Raid",
    "Artifact Rift",
    "Challenge Rift",
    "Caverns",
    "Christmas Event",
]

# Structured mode options (composed seamlessly on top of lobby walk routes)
PLAY_STORIES: list[str] = [
    "Hidden Village",
    "Marine Lobby",
    "Entertainment District",
    "Soul City",
    "Shibuya City",
    "Streets of Rome",
    "Flame City",
]
PLAY_STAGES: list[str] = ["1", "2", "3", "Infinity"]
PLAY_DIFFICULTIES: list[str] = ["Normal", "Hard", "Extreme", "Nightmare"]

RAID_MODES: list[str] = ["Double Dungeon", "Hell Dimension"]
RAID_DIFFICULTIES: list[str] = ["Normal", "Hard", "Extreme", "Hell"]

CAVERN_TYPES: list[str] = [
    "Fire",
    "Water",
    "Nature",
    "Wind",
    "Steel",
    "Dark",
    "Light",
    "Ice",
    "Lightning",
    "Spirit",
]
CAVERN_DIFFICULTIES: list[str] = ["Normal", "Hard", "Nightmare"]

# Artifact Rift starts on Easy by default; value = clicks on right arrow
RIFT_DIFFICULTY_CLICKS: dict[str, int] = {
    "Easy": 0,
    "Moderate": 1,
    "Hard": 2,
}

# Baked-in Step 1 routes (hidden from the Debug recorder dropdown to prevent
# accidental overwrite — replay still resolves all of them via LOBBY_DESTINATIONS).
PROTECTED_WALK_ROUTES: dict[str, str] = {
    "Back to Spawn": "back_to_spawn.json",
    "Play": "play_area.json",
    "Raid": "raid.json",
    "Artifact Rift": "artifact_rift.json",
    "Challenge Rift": "challenge_rift.json",
    "Caverns": "caverns.json",
    "Christmas Event": "christmas_event.json",
}

# Developer route guides in routes/ (Debug window recorder dropdown).
# All Step 1 walks (including Back to Spawn) and Step 2 menu macros are baked in.
ROUTE_GUIDES: dict[str, str] = {}

# Full lookup used by LobbyNavigator so replay resolves baked + custom routes
LOBBY_DESTINATIONS: dict[str, str] = {**PROTECTED_WALK_ROUTES, **ROUTE_GUIDES}

# Default OpenCV template matching threshold (used for lobby / disconnect checks)
DEFAULT_MATCH_THRESHOLD = 0.85

# Baked in-game / end-screen coordinates (1280x720 Roblox canvas)
# Extracted from recorded JSONs: top_right_pos, pos_replay, pos_back_to_lobby, challenge_rift_menu
TOP_RIGHT_POS: tuple[int, int] = (1261, 15)
END_REPLAY_POS: tuple[int, int] = (605, 559)
END_BACK_TO_LOBBY_POS: tuple[int, int] = (819, 554)
CHALLENGE_RIFT_ENTER_POS: tuple[int, int] = (506, 443)

# Unit Manager (7 unit slots; presets tied to map, decoupled from difficulty/mode)
UNIT_SLOT_COUNT = 7
UNIT_MAP_NAMES: list[str] = (
    list(PLAY_STORIES)
    + list(RAID_MODES)
    + list(CAVERN_TYPES)
    + ["Artifact Rift", "Challenge Rift", "Christmas Event"]
)

# In-game polling timings (seconds)
READY_DETECT_TIMEOUT = 45.0
REWARDS_POLL_INTERVAL = 0.75
MAXED_POLL_INTERVAL = 0.6
REPLAY_CLICK_SETTLE = 1.5

# Startup flow settle delays (seconds) & lobby detection timeout / retries
LOBBY_SETTLE_DELAY = 1.5
SPAWN_RESET_SETTLE_DELAY = 1.2
LOBBY_DETECT_TIMEOUT = 60.0
LOBBY_MAX_RELAUNCHES = 2

# Dedicated timestamped error log (gitignored)
LOGS_DIR = BASE_DIR / "logs"
ERROR_LOG_FILE = LOGS_DIR / "errors.log"
