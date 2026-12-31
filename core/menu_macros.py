"""Baked Step 2 menu macro coordinates & step builders for ACD:RE Macro v0.4.

All coordinates are relative to the 1280x720 inner Roblox canvas and were
extracted directly from the recorded menu guides in `routes/`.
"""

from __future__ import annotations

from typing import Any

from core.config import CHALLENGE_RIFT_ENTER_POS

# ── Shared timing defaults (seconds) ─────────────────────────────────────
MENU_CLICK_DELAY = 0.35
MENU_SCROLL_DELAY = 0.28
MENU_DROPDOWN_DELAY = 0.40
SELECT_TO_START_DELAY = 1.60

# ── Shared bottom action buttons ─────────────────────────────────────────
SHARED_SELECT_BUTTON: tuple[int, int] = (485, 508)
SHARED_START_BUTTON: tuple[int, int] = (715, 483)

# ── Play (Story) ─────────────────────────────────────────────────────────
PLAY_STORY_COORDS: dict[str, tuple[int, int]] = {
    "Hidden Village": (291, 237),
    "Marine Lobby": (287, 332),
    "Entertainment District": (290, 425),
    "Soul City": (289, 516),
    # Requires PLAY_STORY_SCROLL_DOWN first:
    "Shibuya City": (287, 262),
    "Streets of Rome": (288, 356),
    "Flame City": (291, 448),
}
PLAY_STORIES_REQUIRING_SCROLL: set[str] = {
    "Shibuya City",
    "Streets of Rome",
    "Flame City",
}
PLAY_STORY_SCROLL_ANCHOR: tuple[int, int] = (406, 198)
PLAY_STORY_SCROLL_TICKS = 4

PLAY_STAGE_COORDS: dict[str, tuple[int, int]] = {
    "1": (476, 439),
    "2": (583, 440),
    "3": (688, 439),
    "Infinity": (792, 439),
}

PLAY_DIFF_DROPDOWN: tuple[int, int] = (779, 378)
PLAY_DIFF_COORDS: dict[str, tuple[int, int]] = {
    "Normal": (780, 261),
    "Hard": (780, 291),
    "Extreme": (779, 319),
    "Nightmare": (787, 347),
}

# ── Raid ─────────────────────────────────────────────────────────────────
RAID_MODE_COORDS: dict[str, tuple[int, int]] = {
    "Double Dungeon": (335, 253),
    "Hell Dimension": (337, 335),
}

RAID_DIFF_DROPDOWN: tuple[int, int] = (508, 307)
RAID_DIFF_COORDS: dict[str, tuple[int, int]] = {
    "Normal": (508, 336),
    "Hard": (508, 359),
    "Extreme": (508, 384),
    "Hell": (509, 409),
}

# ── Elemental Caverns ────────────────────────────────────────────────────
CAVERN_TYPE_COORDS: dict[str, tuple[int, int]] = {
    "Fire": (334, 233),
    "Water": (333, 283),
    "Nature": (334, 327),
    "Wind": (339, 374),
    "Steel": (337, 420),
    "Dark": (336, 469),
    "Light": (335, 504),
    # Requires CAVERN_SCROLL_DOWN first:
    "Ice": (337, 361),
    "Lightning": (338, 405),
    "Spirit": (335, 454),
}
CAVERNS_REQUIRING_SCROLL: set[str] = {
    "Ice",
    "Lightning",
    "Spirit",
}
CAVERN_SCROLL_ANCHOR: tuple[int, int] = (436, 220)
CAVERN_SCROLL_TICKS = 2

# Caverns reuses Raid's difficulty dropdown & slots (Nightmare = Extreme slot).
CAVERN_DIFF_DROPDOWN: tuple[int, int] = RAID_DIFF_DROPDOWN
CAVERN_DIFF_COORDS: dict[str, tuple[int, int]] = {
    "Normal": RAID_DIFF_COORDS["Normal"],
    "Hard": RAID_DIFF_COORDS["Hard"],
    "Nightmare": RAID_DIFF_COORDS["Extreme"],
}

# ── Artifact Rift ────────────────────────────────────────────────────────
RIFT_DIFF_ARROW: tuple[int, int] = (421, 458)
RIFT_DIFFICULTY_CLICKS: dict[str, int] = {
    "Easy": 0,
    "Moderate": 1,
    "Hard": 2,
}
RIFT_ADD_LEGENDARY_ORB: tuple[int, int] = (292, 356)
RIFT_ADD_NORMAL_ORB: tuple[int, int] = (398, 358)
RIFT_ADD_7_LEGENDARY: tuple[int, int] = (562, 364)
RIFT_ADD_7_NORMAL: tuple[int, int] = (744, 364)
RIFT_ENTER: tuple[int, int] = (712, 491)

RIFT_TOP_ORB_PRESETS: dict[str, tuple[int, int]] = {
    # (normal_count, legendary_count)
    "None": (0, 0),
    "1 Normal": (1, 0),
    "2 Normal": (2, 0),
    "3 Normal": (3, 0),
    "1 Legendary": (0, 1),
    "2 Legendary": (0, 2),
    "3 Legendary": (0, 3),
    "2 Normal + 1 Legendary": (2, 1),
    "1 Normal + 2 Legendary": (1, 2),
}
RIFT_SEVEN_ORB_OPTIONS: list[str] = ["None", "7 Normal", "7 Legendary"]


def _click(xy: tuple[int, int], delay: float = MENU_CLICK_DELAY) -> dict[str, Any]:
    return {
        "delay": delay,
        "action": "click",
        "x": int(xy[0]),
        "y": int(xy[1]),
        "button": "left",
    }


def _scroll_down(
    anchor: tuple[int, int],
    ticks: int,
) -> list[dict[str, Any]]:
    steps: list[dict[str, Any]] = [_click(anchor, delay=MENU_CLICK_DELAY)]
    for _ in range(ticks):
        steps.append(
            {
                "delay": MENU_SCROLL_DELAY,
                "action": "scroll",
                "x": int(anchor[0]),
                "y": int(anchor[1]),
                "dx": 0,
                "dy": -1,
            }
        )
    return steps


def _select_and_start() -> list[dict[str, Any]]:
    return [
        _click(SHARED_SELECT_BUTTON, delay=MENU_CLICK_DELAY),
        _click(SHARED_START_BUTTON, delay=SELECT_TO_START_DELAY),
    ]


def build_menu_steps(area: str, options: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Build a seamless list of menu steps for the selected lobby area."""
    opts = options or {}

    if area == "Play":
        story = str(opts.get("play_story", "Hidden Village"))
        stage = str(opts.get("play_stage", "1"))
        diff = str(opts.get("play_diff", "Normal"))

        steps: list[dict[str, Any]] = []
        if story in PLAY_STORIES_REQUIRING_SCROLL:
            steps.extend(_scroll_down(PLAY_STORY_SCROLL_ANCHOR, PLAY_STORY_SCROLL_TICKS))
        if story in PLAY_STORY_COORDS:
            steps.append(_click(PLAY_STORY_COORDS[story]))
        if stage in PLAY_STAGE_COORDS:
            steps.append(_click(PLAY_STAGE_COORDS[stage]))
        steps.append(_click(PLAY_DIFF_DROPDOWN, delay=MENU_DROPDOWN_DELAY))
        if diff in PLAY_DIFF_COORDS:
            steps.append(_click(PLAY_DIFF_COORDS[diff], delay=MENU_DROPDOWN_DELAY))
        steps.extend(_select_and_start())
        return steps

    if area == "Raid":
        mode = str(opts.get("raid_mode", "Double Dungeon"))
        diff = str(opts.get("raid_diff", "Normal"))

        steps = []
        if mode in RAID_MODE_COORDS:
            steps.append(_click(RAID_MODE_COORDS[mode]))
        steps.append(_click(RAID_DIFF_DROPDOWN, delay=MENU_DROPDOWN_DELAY))
        if diff in RAID_DIFF_COORDS:
            steps.append(_click(RAID_DIFF_COORDS[diff], delay=MENU_DROPDOWN_DELAY))
        steps.extend(_select_and_start())
        return steps

    if area == "Caverns":
        element = str(opts.get("cavern_type", "Fire"))
        diff = str(opts.get("cavern_diff", "Normal"))

        steps = []
        if element in CAVERNS_REQUIRING_SCROLL:
            steps.extend(_scroll_down(CAVERN_SCROLL_ANCHOR, CAVERN_SCROLL_TICKS))
        if element in CAVERN_TYPE_COORDS:
            steps.append(_click(CAVERN_TYPE_COORDS[element]))
        steps.append(_click(CAVERN_DIFF_DROPDOWN, delay=MENU_DROPDOWN_DELAY))
        if diff in CAVERN_DIFF_COORDS:
            steps.append(_click(CAVERN_DIFF_COORDS[diff], delay=MENU_DROPDOWN_DELAY))
        steps.extend(_select_and_start())
        return steps

    if area == "Artifact Rift":
        diff = str(opts.get("rift_diff", "Easy"))
        top_preset = str(opts.get("rift_top_orbs", "None"))
        seven_opt = str(opts.get("rift_seven_orbs", "None"))

        steps = []
        clicks = RIFT_DIFFICULTY_CLICKS.get(diff, 0)
        for _ in range(clicks):
            steps.append(_click(RIFT_DIFF_ARROW, delay=MENU_CLICK_DELAY))

        normal_count, leg_count = RIFT_TOP_ORB_PRESETS.get(top_preset, (0, 0))
        for _ in range(normal_count):
            steps.append(_click(RIFT_ADD_NORMAL_ORB, delay=MENU_CLICK_DELAY))
        for _ in range(leg_count):
            steps.append(_click(RIFT_ADD_LEGENDARY_ORB, delay=MENU_CLICK_DELAY))

        if seven_opt == "7 Normal":
            steps.append(_click(RIFT_ADD_7_NORMAL, delay=MENU_CLICK_DELAY))
        elif seven_opt == "7 Legendary":
            steps.append(_click(RIFT_ADD_7_LEGENDARY, delay=MENU_CLICK_DELAY))

        steps.append(_click(RIFT_ENTER, delay=MENU_DROPDOWN_DELAY))
        return steps

    if area == "Challenge Rift":
        return [_click(CHALLENGE_RIFT_ENTER_POS, delay=MENU_DROPDOWN_DELAY)]

    return []
