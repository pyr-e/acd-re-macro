# ACD:RE Macro (v0.3)

Standalone Windows Python macro for **Roblox (Anime Crossover Defense:RE)**.  
Runs as an always-on-top dark-mode `customtkinter` frame with a transparent `1280x720` click-through cutout for Roblox.

For version-by-version release notes, see [CHANGELOG.md](CHANGELOG.md).

## What It Does
- **Exact Window Framing:** Detects fullscreen/maximized/minimized Roblox windows, aligns the inner `1280x720` canvas inside the cutout, and re-aligns automatically when you drag the frame.
- **Lobby & Mode Navigation:** Pick **Play (Story)**, **Raid**, **Caverns**, **Artifact Rift**, or **Christmas Event** with mode-specific dropdowns (story, stage, difficulty, orbs) saved in `settings.json`.
- **OpenCV Lobby Verification:** Waits for `templates/lobby.png` inside the `1280x720` box before navigating, with capped silent private-server relaunches on timeout and a Debug **Test Detect** tool.
- **Route Recording & Safety:** Locked Step 1 routes prevent accidental overwrites. Global hotkeys: **`F6`** Replay, **`F7`** Record/Stop custom guides (with scroll support), **`F8`** Kill-Switch.
- **Auto-Reconnect, Webhooks & Error Logs:** Silent `roblox://` private-server launcher, Discord webhook alerts, and timestamped errors written to `logs/errors.log`.

## Project Structure
```text
acd-re-macro/
├── main.py          # Entry point
├── requirements.txt
├── README.md
├── CHANGELOG.md     # Release history (newest first)
├── routes/          # Locked Step 1 walk routes & custom guides
├── templates/       # OpenCV PNG crops (lobby.png, disconnect.png)
├── logs/            # Timestamped error log (auto-created, gitignored)
├── core/            # Window manager, menu macros, navigator, vision, reconnect, webhook, engine
└── gui/             # Always-on-top framing UI + Debug window
```

## Setup & Run (Windows PowerShell)
```powershell
cd E:\Documents\GitHub\acd-re-macro
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python main.py
```

If dependencies are already installed globally, run:
```powershell
cd E:\Documents\GitHub\acd-re-macro
python main.py
```
