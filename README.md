# ACD:RE Macro (v0.4)

Standalone Windows Python macro for **Roblox (Anime Crossover Defense:RE)**.  
Runs as an always-on-top dark-mode `customtkinter` frame with a transparent `1280x720` click-through cutout for Roblox.

For version-by-version release notes, see [CHANGELOG.md](CHANGELOG.md).

## What It Does
- **Exact Window Framing:** Detects fullscreen/maximized/minimized Roblox windows, aligns the inner `1280x720` canvas inside the cutout, and re-aligns automatically when you drag the frame.
- **Lobby & Mode Navigation:** Pick **Play (Story)**, **Raid**, **Caverns**, **Artifact Rift**, **Challenge Rift**, or **Christmas Event** with mode-specific dropdowns saved in `settings.json`.
- **Unit Manager:** Map-tied presets (`unit_presets.json`, decoupled from difficulty/mode) with Slots `1–7` max placement caps, global configurable keybinds (blank by default), click-to-capture placement coordinates, `Wait Until MAX` (`maxedout.png`), and automatic top-right GUI reset after every action.
- **In-Game Detection & Auto-Replay:** Waits for `ready.png`, continuously polls `rewards.png` (interrupting unit steps on early match end), clears any open GUI, classifies Victory vs. Defeat via HSV color check, tracks **Wins / Losses / Win Rate**, sends colored Discord embeds, and clicks **Replay**.
- **Debug Tools, Reconnect & Safety:** Template **Refresh**, isolated **Test HSV**, live cursor `x, y` readout, custom guide recorder (`F6` Replay, `F7` Record/Stop, `F8` Kill-Switch), force-restart silent `roblox://` private-server reconnect, and `logs/errors.log`.

## Project Structure
```text
acd-re-macro/
├── main.py             # Entry point
├── requirements.txt
├── README.md
├── CHANGELOG.md        # Release history (newest first)
├── routes/             # Locked Step 1 walk routes & custom guides
├── templates/          # OpenCV PNG crops (lobby, disconnect, ready, rewards, maxedout)
├── logs/               # Timestamped error log (auto-created, gitignored)
├── core/               # Window manager, menu macros, unit manager, vision, reconnect, webhook, engine
└── gui/                # Always-on-top framing UI, Debug window & Unit Manager popup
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
