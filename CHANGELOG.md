# Changelog

All notable changes to **ACD:RE Macro** are documented here, newest version first.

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
