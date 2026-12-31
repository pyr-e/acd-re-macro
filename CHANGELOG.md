# Changelog

All notable changes to **ACD:RE Macro** are documented here, newest version first.

## v0.4 — 2026-12-31
### Added
- **Unit Manager (`core/unit_manager.py`, `gui/app.py`):** Dedicated popup window with editable step-by-step workflows saved per map in `unit_presets.json` (decoupled from difficulty/mode):
  - **Slots `1–7`** max placement caps per map preset.
  - **Global click-to-set keybinds** (saved in `settings.json`, blank by default): Upgrade Top Path, Upgrade Bottom Path, Auto-Upgrade Top Path, Auto-Upgrade Bottom Path, and Sell (`Place` uses left click).
  - Step types: `Place` (with `Pick` click-to-capture inside the `1280x720` cutout), `Upgrade Top` / `Upgrade Bottom` (count or `Until MAX`), `Auto-Up Top` / `Auto-Up Bottom`, `Wait Until MAX`, `Wait`, and `Sell`.
  - Follow-up steps reference placed units (`Unit #1`, `Unit #2`, ...) so coordinates never need to be picked twice.
  - Automatically clicks **`(1261, 15)`** (baked from `top_right_pos.json`) after every unit action to close open unit GUIs and clear hover enlargement; parks move-only while actively polling `maxedout.png`, then clicks `(1261, 15)` once maxed.
- **In-Game Loop & HSV End-Screen Detection (`core/vision.py`, `core/macro_engine.py`):**
  - Detects and clicks `templates/ready.png` at match start.
  - Continuously polls `templates/rewards.png` throughout every in-game step so premature match ends immediately abort the running Unit Manager step.
  - On `rewards.png` match: clicks `(1261, 15)` to dismiss any open unit GUI, captures a fresh live BGR frame, anchors a centered `320×100px` crop band above `Rewards`, converts to HSV (`S > 120, V > 120`), and compares vivid red (`H 0–10` / `170–180`) = **Defeat** vs. vivid yellow/orange (`H 15–38`) = **Victory**.
  - Auto-clicks **Replay** at baked **`(605, 559)`** (`pos_replay.json`) by default (`pos_back_to_lobby.json` `(819, 554)` also baked as constant).
  - Added `templates/maxedout.png` polling helper for `Until MAX` and `Wait Until MAX`.
- **Match Stats & Outcome Alerts (`gui/app.py`, `core/webhook.py`):** Added **Wins / Losses / Win Rate** tiles (with `Reset`) to the main sidebar (persisted in `settings.json`), plus distinct green **Victory** and red **Defeat** Discord webhook embeds.
- **Debug Window Tools (`gui/app.py`):**
  - **Refresh** button beside **Test Detect** to re-scan `templates/` without restarting.
  - **Test HSV** button below **Test Detect** to test Victory vs. Defeat detection in isolation (shows outcome, pixel counts, and crop box).
  - Live **`x, y` cursor readout** relative to the `1280x720` Roblox cutout inside telemetry.
- **Challenge Rift (`core/config.py`, `core/menu_macros.py`):** Added **Challenge Rift** to `LOBBY_AREAS`, locked `routes/challenge_rift.json` in `PROTECTED_WALK_ROUTES`, and baked its single menu click **`(506, 443)`**.

### Fixed
- **`Test Reconnect` & Relaunch (`core/reconnect.py`, `gui/app.py`):** Force-closes any running `RobloxPlayerBeta.exe` (with a short `1.5s` exit wait) before firing `roblox://` via `os.startfile`, and runs `Test Reconnect` on a background thread so the GUI stays responsive whether Roblox is open or closed.

### Changed
- Bumped application version from `v0.3` → `v0.4` across `core/config.py`, `core/__init__.py`, `main.py`, `core/macro_engine.py`, `core/menu_macros.py`, `core/vision.py`, `gui/app.py`, and `README.md`.

### Removed
- Removed temporary baked click JSONs from `routes/`: `pos_replay.json`, `pos_back_to_lobby.json`, `top_right_pos.json`, and `challenge_rift_menu.json`.

## v0.3 — 2026-12-30
### Added
- **Integrated Menu Navigation (`core/menu_macros.py`):** Dynamic mode dropdowns inside **Lobby Navigation** (persisted in `settings.json`) for:
  - **Play (Story):** Story (with auto-scroll for Shibuya City, Streets of Rome, Flame City), Stage (`1`, `2`, `3`, `Infinity`), Difficulty (`Normal`, `Hard`, `Extreme`, `Nightmare`), and Select & Start.
  - **Raid:** `Double Dungeon` / `Hell Dimension`, Difficulty (`Normal`, `Hard`, `Extreme`, `Hell`), and Select & Start.
  - **Caverns:** All 10 elements (with auto-scroll for Ice, Lightning, Spirit), Difficulty (`Normal`, `Hard`, `Nightmare`, reusing Raid's difficulty slots), and Select & Start.
  - **Artifact Rift:** Difficulty arrow (`Easy` / `Moderate` / `Hard`), top 3-orb mix-and-match presets, 7-orb bar (`None` / `7 Normal` / `7 Legendary`), and Enter.
- **OpenCV Lobby Detection & Debug Tester (`core/vision.py`):** Startup polls `templates/lobby.png` strictly inside the `1280x720` cutout box (60 s timeout, up to 2 capped relaunches). Added an **Image Detection Test** card in the Debug window.
- **Scroll Wheel Recording & Replay (`core/lobby_navigator.py`):** Records and replays mouse-wheel scrolling inside the `1280x720` Roblox canvas.
- **Custom Guide Manager & Progress Tracking (`gui/app.py`):** Added **`+ New`** and **`Delete`** custom JSON guide controls in the Debug Route Guide Recorder with automatic `✓` / `○` recorded indicators and an `X/Y recorded` badge.
- **Dedicated Error Log (`core/error_logger.py`):** Writes timestamped warnings, errors, and timeouts to `logs/errors.log` (gitignored).

### Changed
- Renamed **`Play Area`** → **`Play`**, and **`Rift`** → **`Artifact Rift`** (`routes/rift.json` → `routes/artifact_rift.json`) to keep it separate from future Challenge Rift.
- Locked all 6 finished Step 1 routes (`Back to Spawn`, `Play`, `Raid`, `Artifact Rift`, `Caverns`, `Christmas Event`) out of the Debug Route Guide Recorder dropdown to prevent accidental overwrite or deletion.
- Prepended `Settings -> Teleport -> Close X` to the start of `routes/back_to_spawn.json` so the reset sequence runs at both ends.
- Trimmed click overhead in `core/lobby_navigator.py` and subtracted pre/post click overhead from recorded delays so replay stays beat-locked (hover settle tuned to `90 ms`).
- Replaced the duplicate startup align step with a single `(x, y, 1280, 720)` verification loop in `core/macro_engine.py`, plus a `5.0 s` settle wait after launching Roblox.
- Renamed template screenshots to `templates/lobby.png` and `templates/disconnect.png`.

### Removed
- Removed placeholder `*_menu.json` guide entries and temporary individual menu JSON files now consolidated into `core/menu_macros.py`.

## v0.2
### Added
- Always-on-top YouTube-style dark-mode `customtkinter` framing GUI (`1280x720` click-through cutout, `340px` right panel, `76px` bottom bar).
- 3-state Win32 Roblox window handler (`core/window_manager.py`): `F11` fullscreen exit, `SW_RESTORE` polling, exact `AdjustWindowRectEx` + DWM canvas alignment, and drag auto-align after mouse release.
- Global hotkeys (`core/hotkey_handler.py`): **`F6`** Replay, **`F7`** Record/Stop, **`F8`** Kill-Switch.
- Debug window with live telemetry, event log, and Route Guide Recorder (`core/lobby_navigator.py`).
- Silent `roblox://` private server launcher (`core/reconnect.py`).
- Discord webhook embed notifier (`core/webhook.py`) with **Send Test**.
