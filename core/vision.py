"""OpenCV template-matching scaffold ready for expansion in v0.2+."""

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
