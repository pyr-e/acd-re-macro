# ACD:RE Macro (v0.2)

Standalone Python macro shell for **Roblox (Anime Crossover Defense:RE)**.  
Runs as an always-on-top, YouTube-style dark-mode `customtkinter` frame with a transparent click-through cutout for Roblox (zero HWND embedding).

## v0.2 Features
- **3-state Roblox window handler (`core/window_manager.py`):** Detects `Fullscreen`, `Maximized`, `Floating`, and `Minimized`, exits true fullscreen (`F11`) if detected, calls `SW_RESTORE` when maximized/minimized, and sizes by the exact `1280x720` inner game canvas accounting for Windows title bar and invisible DWM borders (`AdjustWindowRectEx`).
- **Auto-align on drag:** Dragging the macro frame automatically snaps Roblox back inside the `1280x720` transparent cutout.
- **Clean single-control UI (`gui/app.py`):** Single **Start/Stop**, **Align Roblox**, and **Debug** buttons in the bottom bar alongside the **`F8`** kill-switch badge. Always stays on top (`-topmost`).
- **Dedicated Debug window:** View Roblox window state, inner canvas size/coordinates, outer window rect, cutout position, and a timestamped live event log.
- **Lobby Navigation & `F7` Route Recorder (`core/lobby_navigator.py`):** Select **`Play Area`**, **`Raid`**, **`Rift`**, **`Caverns`**, or **`Christmas Event`**, record WASD/Space/E/arrow keys (and canvas-relative clicks) with **`F7`** to editable JSON files in `routes/`, and replay safely with **`F8`** emergency stop.
- **Auto-Reconnect foundation (`core/reconnect.py`):** Private server URL setting, enable toggle, missing-window detection, relaunch, and auto re-align hook.
- **Discord Webhook notifier (`core/webhook.py`):** Async embed sender using Python's built-in `urllib` with a **Send Test** button (no extra dependencies).

## Project Structure
```text
acd-re-macro/
├── main.py                  # Entry point
├── requirements.txt         # Dependencies
├── README.md
├── routes/                  # Saved JSON lobby routes (F7 recorder)
├── core/
│   ├── __init__.py          # Version ("0.2")
│   ├── config.py            # Constants, destinations, paths, debounce
│   ├── window_manager.py    # Win32 state detection & exact 1280x720 canvas alignment
│   ├── hotkey_handler.py    # Global F8 kill-switch & F7 route recorder hotkeys
│   ├── lobby_navigator.py   # F7 JSON route recorder & safe replayer
│   ├── reconnect.py         # Auto-reconnect foundation for private servers
│   ├── webhook.py           # Discord webhook embed helper (urllib)
│   ├── vision.py            # OpenCV + mss template-matching scaffold
│   └── macro_engine.py      # Thread-safe Start/Stop worker loop
└── gui/
    ├── __init__.py
    └── app.py               # Always-on-top framing UI + Debug window
```

## Setup & Run (Windows PowerShell)
```powershell
cd E:\Documents\GitHub\acd-re-macro
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python main.py
```

If you already have the dependencies installed globally, simply run:
```powershell
cd E:\Documents\GitHub\acd-re-macro
python main.py
```
