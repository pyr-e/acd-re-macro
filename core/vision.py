"""OpenCV template-matching & HSV end-screen outcome detection for ACD:RE Macro v0.4."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import cv2
import mss
import numpy as np

from core.config import DEFAULT_MATCH_THRESHOLD, TEMPLATES_DIR


@dataclass(frozen=True)
class MatchResult:
    found: bool
    confidence: float
    x: int
    y: int
    width: int
    height: int


@dataclass(frozen=True)
class OutcomeResult:
    outcome: str  # "victory", "defeat", or "unknown"
    rewards_found: bool
    rewards_confidence: float
    red_pixels: int
    yellow_pixels: int
    crop_box: tuple[int, int, int, int]  # (x1, y1, x2, y2) within captured frame


# HSV thresholds for Victory (yellow/orange) vs. Defeat (red) title text above Rewards
HSV_MIN_SAT = 120
HSV_MIN_VAL = 120
HSV_RED_LOWER_1 = np.array([0, HSV_MIN_SAT, HSV_MIN_VAL], dtype=np.uint8)
HSV_RED_UPPER_1 = np.array([10, 255, 255], dtype=np.uint8)
HSV_RED_LOWER_2 = np.array([170, HSV_MIN_SAT, HSV_MIN_VAL], dtype=np.uint8)
HSV_RED_UPPER_2 = np.array([180, 255, 255], dtype=np.uint8)
HSV_YELLOW_LOWER = np.array([15, HSV_MIN_SAT, HSV_MIN_VAL], dtype=np.uint8)
HSV_YELLOW_UPPER = np.array([38, 255, 255], dtype=np.uint8)
HSV_MIN_OUTCOME_PIXELS = 150

# Crop band anchored directly above matched rewards.png (measured on 1280x720 end screen:
# Rewards y≈274..294, Defeat!/Victory title y≈86..140, x≈499..785)
OUTCOME_BAND_HALF_WIDTH = 160
OUTCOME_BAND_TOP_OFFSET = 205
OUTCOME_BAND_BOTTOM_OFFSET = 120


def list_templates(templates_dir: Path = TEMPLATES_DIR) -> list[str]:
    """Return sorted PNG template filenames available in templates/."""
    if not templates_dir.exists():
        return []
    return sorted(p.name for p in templates_dir.glob("*.png"))


def capture_region(x: int, y: int, width: int, height: int) -> np.ndarray:
    """Capture a screen region as a BGR numpy array for OpenCV."""
    monitor = {"left": int(x), "top": int(y), "width": int(width), "height": int(height)}
    with mss.mss() as sct:
        raw = np.array(sct.grab(monitor))
    return cv2.cvtColor(raw, cv2.COLOR_BGRA2BGR)


def find_template(
    screen_bgr: np.ndarray,
    template_path: str | Path,
    threshold: float = DEFAULT_MATCH_THRESHOLD,
) -> Optional[MatchResult]:
    """Run normalized cross-correlation template matching on a BGR frame."""
    template = cv2.imread(str(template_path), cv2.IMREAD_COLOR)
    if template is None:
        raise FileNotFoundError(f"Template image not found or unreadable: {template_path}")

    th, tw = template.shape[:2]
    sh, sw = screen_bgr.shape[:2]
    if th > sh or tw > sw:
        return None

    result = cv2.matchTemplate(screen_bgr, template, cv2.TM_CCOEFF_NORMED)
    _min_val, max_val, _min_loc, max_loc = cv2.minMaxLoc(result)

    return MatchResult(
        found=bool(max_val >= threshold),
        confidence=float(max_val),
        x=int(max_loc[0]),
        y=int(max_loc[1]),
        width=int(tw),
        height=int(th),
    )


def detect_template_in_box(
    template_path: str | Path,
    box_x: int,
    box_y: int,
    box_w: int,
    box_h: int,
    threshold: float = DEFAULT_MATCH_THRESHOLD,
) -> Optional[MatchResult]:
    """Capture ONLY the Roblox canvas box and search for `template_path` inside it."""
    frame_bgr = capture_region(box_x, box_y, box_w, box_h)
    return find_template(frame_bgr, template_path, threshold=threshold)


def classify_outcome_hsv(
    frame_bgr: np.ndarray,
    rewards_match: MatchResult,
    min_pixels: int = HSV_MIN_OUTCOME_PIXELS,
) -> OutcomeResult:
    """Classify Victory vs. Defeat by counting vivid red vs. yellow/orange pixels above Rewards."""
    sh, sw = frame_bgr.shape[:2]
    cx = rewards_match.x + rewards_match.width // 2
    x1 = max(0, cx - OUTCOME_BAND_HALF_WIDTH)
    x2 = min(sw, cx + OUTCOME_BAND_HALF_WIDTH)
    y1 = max(0, rewards_match.y - OUTCOME_BAND_TOP_OFFSET)
    y2 = max(0, rewards_match.y - OUTCOME_BAND_BOTTOM_OFFSET)

    if x2 <= x1 or y2 <= y1:
        return OutcomeResult(
            outcome="unknown",
            rewards_found=rewards_match.found,
            rewards_confidence=rewards_match.confidence,
            red_pixels=0,
            yellow_pixels=0,
            crop_box=(x1, y1, x2, y2),
        )

    crop_bgr = frame_bgr[y1:y2, x1:x2]
    hsv = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2HSV)

    red_mask = cv2.bitwise_or(
        cv2.inRange(hsv, HSV_RED_LOWER_1, HSV_RED_UPPER_1),
        cv2.inRange(hsv, HSV_RED_LOWER_2, HSV_RED_UPPER_2),
    )
    yellow_mask = cv2.inRange(hsv, HSV_YELLOW_LOWER, HSV_YELLOW_UPPER)

    red_px = int(cv2.countNonZero(red_mask))
    yellow_px = int(cv2.countNonZero(yellow_mask))

    if yellow_px > red_px and yellow_px >= min_pixels:
        outcome = "victory"
    elif red_px > yellow_px and red_px >= min_pixels:
        outcome = "defeat"
    else:
        outcome = "unknown"

    return OutcomeResult(
        outcome=outcome,
        rewards_found=rewards_match.found,
        rewards_confidence=rewards_match.confidence,
        red_pixels=red_px,
        yellow_pixels=yellow_px,
        crop_box=(x1, y1, x2, y2),
    )


def detect_end_outcome_in_box(
    rewards_template_path: str | Path,
    box_x: int,
    box_y: int,
    box_w: int,
    box_h: int,
    threshold: float = DEFAULT_MATCH_THRESHOLD,
) -> OutcomeResult:
    """Capture one live BGR frame, detect rewards.png, and classify Victory vs. Defeat via HSV."""
    frame_bgr = capture_region(box_x, box_y, box_w, box_h)
    match = find_template(frame_bgr, rewards_template_path, threshold=threshold)
    if match is None or not match.found:
        return OutcomeResult(
            outcome="unknown",
            rewards_found=False,
            rewards_confidence=0.0 if match is None else match.confidence,
            red_pixels=0,
            yellow_pixels=0,
            crop_box=(0, 0, 0, 0),
        )
    return classify_outcome_hsv(frame_bgr, match)
