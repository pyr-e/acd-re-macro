# ACD:RE Macro (v0.1)

Standalone Python macro shell for **Roblox (Anime Crossover Defense:RE)**.  
Runs as a YouTube-style dark-mode `customtkinter` frame with a transparent click-through cutout for Roblox (does not embed Roblox HWNDs).

## v0.1 Features
- **3-state Roblox window handler (`core/window_manager.py`):** Detects `Fullscreen`, `Maximized`, `Floating`, and `Minimized`, exits true fullscreen (`F11`) if detected, calls `SW_RESTORE` when maximized/minimized, and sizes by the exact `1280x720` inner game canvas accounting for Windows title bar and invisible DWM borders (`AdjustWindowRectEx`).
- **YouTube-style framing GUI (`gui/app.py`):** Unified dark frame with a transparent `1280x720` top-left click-through cutout, right side panel for macro controls and future slot/module space, and a bottom bar with window state readout, macro status, Start/Stop, Align Roblox, and `F8` kill-switch indicator.
- **Global panic hotkey:** Pressing **`F8`** immediately stops the running macro loop even when Roblox has focus.
- **Modular layout:** Clean separation between UI, window manager, hotkey handler, engine loop, and an OpenCV template-matching scaffold (`core/vision.py`).

## Project Structure
```text
acd-re-macro/
├── main.py                  # Entry point
├── requirements.txt         # Dependencies
├── README.md
├── core/
│   ├── __init__.py          # Version ("0.1")
│   ├── config.py            # Dimensions, layout, polling, hotkey constants
│   ├── window_manager.py    # Win32 state detection & exact 1280x720 canvas alignment
│   ├── hotkey_handler.py    # Global F8 kill-switch listener (pynput)
│   ├── vision.py            # OpenCV + mss template-matching scaffold
│   └── macro_engine.py      # Minimal thread-safe Start/Stop worker loop
└── gui/
    ├── __init__.py
    └── app.py               # YouTube-style dark-mode customtkinter framing UI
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
