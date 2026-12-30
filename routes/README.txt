Lobby Route Guide Files (JSON)
--------------------------------
Open the Debug window to record & test guides:
  - F6: Replay selected guide
  - F7: Start / Stop recording
  - F8: Global kill-switch (stops macro & replay)

All click coordinates are stored RELATIVE to the 1280x720 inner Roblox canvas.

Guides:
  - back_to_spawn.json         (Settings -> Teleport -> Close X)
  - play_area.json             / play_area_menu.json
  - raid.json                  / raid_menu.json
  - rift.json                  / rift_menu.json
  - caverns.json               / caverns_menu.json
  - christmas_event.json       / christmas_event_menu.json

Each step supports:
  {"delay": 0.25, "action": "key_down", "key": "w"}
  {"delay": 1.40, "action": "key_up", "key": "w"}
  {"delay": 0.10, "action": "click", "x": 640, "y": 360, "button": "left"}
