"""Win32 window detection, state reporting, and exact canvas alignment for Roblox.

Keeps Roblox completely separate from the macro GUI (no HWND embedding).
"""

from __future__ import annotations

import ctypes
import time
from ctypes import wintypes
from dataclasses import dataclass
from enum import Enum
from typing import Optional

from core.config import (
    ROBLOX_PROCESS_NAME,
    ROBLOX_TARGET_HEIGHT,
    ROBLOX_TARGET_WIDTH,
    ROBLOX_TARGET_X,
    ROBLOX_TARGET_Y,
    ROBLOX_TITLE_KEYWORDS,
    WINDOW_TITLE,
)

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
dwmapi = ctypes.windll.dwmapi

SW_RESTORE = 9
SWP_NOZORDER = 0x0004
SWP_FRAMECHANGED = 0x0020
SWP_SHOWWINDOW = 0x0040
GWL_STYLE = -16
GWL_EXSTYLE = -20
MONITOR_DEFAULTTONEAREST = 2
DWMWA_EXTENDED_FRAME_BOUNDS = 9
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

VK_F11 = 0x7A
VK_LBUTTON = 0x01
KEYEVENTF_KEYUP = 0x0002

WS_CAPTION = 0x00C00000
WS_THICKFRAME = 0x00040000

EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


class MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
    ]


class WindowState(str, Enum):
    FULLSCREEN = "Fullscreen"
    MAXIMIZED = "Maximized"
    FLOATING = "Floating"
    MINIMIZED = "Minimized"


@dataclass(frozen=True)
class WindowInfo:
    hwnd: int
    title: str
    x: int
    y: int
    width: int
    height: int
    state: str = WindowState.FLOATING.value
    client_x: int = 0
    client_y: int = 0
    client_width: int = 0
    client_height: int = 0


def is_left_mouse_down() -> bool:
    """Return True if the physical/logical left mouse button is currently held."""
    try:
        return bool(user32.GetAsyncKeyState(VK_LBUTTON) & 0x8000)
    except Exception:
        return False


def _get_window_text(hwnd: int) -> str:
    length = user32.GetWindowTextLengthW(hwnd)
    if length <= 0:
        return ""
    buffer = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buffer, length + 1)
    return buffer.value.strip()


def _get_process_image_name(hwnd: int) -> str:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if not pid.value:
        return ""

    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if not handle:
        return ""

    try:
        size = wintypes.DWORD(1024)
        buffer = ctypes.create_unicode_buffer(size.value)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            return buffer.value.lower()
        return ""
    finally:
        kernel32.CloseHandle(handle)


def _get_window_rect_raw(hwnd: int) -> wintypes.RECT:
    rect = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    return rect


def _get_window_rect(hwnd: int) -> tuple[int, int, int, int]:
    rect = _get_window_rect_raw(hwnd)
    return rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top


def _get_dwm_frame_bounds(hwnd: int) -> Optional[wintypes.RECT]:
    rect = wintypes.RECT()
    hr = dwmapi.DwmGetWindowAttribute(
        hwnd,
        DWMWA_EXTENDED_FRAME_BOUNDS,
        ctypes.byref(rect),
        ctypes.sizeof(rect),
    )
    if hr == 0:
        return rect
    return None


def _get_client_rect_screen(hwnd: int) -> tuple[int, int, int, int]:
    """Return (screen_x, screen_y, width, height) of the inner client canvas."""
    rect = wintypes.RECT()
    if not user32.GetClientRect(hwnd, ctypes.byref(rect)):
        return 0, 0, 0, 0
    origin = wintypes.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(origin))
    return origin.x, origin.y, rect.right - rect.left, rect.bottom - rect.top


def _get_monitor_rect(hwnd: int) -> Optional[wintypes.RECT]:
    hmon = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
    if not hmon:
        return None
    mi = MONITORINFO()
    mi.cbSize = ctypes.sizeof(MONITORINFO)
    if user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
        return mi.rcMonitor
    return None


def detect_window_state(hwnd: int) -> str:
    """Detect whether the window is Fullscreen, Maximized, Floating, or Minimized."""
    if user32.IsIconic(hwnd):
        return WindowState.MINIMIZED.value
    if user32.IsZoomed(hwnd):
        return WindowState.MAXIMIZED.value

    style = user32.GetWindowLongW(hwnd, GWL_STYLE)
    has_caption = bool(style & WS_CAPTION)
    if not has_caption:
        # Borderless/true fullscreen Roblox windows have no title bar (WS_CAPTION)
        return WindowState.FULLSCREEN.value

    mon = _get_monitor_rect(hwnd)
    win = _get_window_rect_raw(hwnd)
    if mon is not None:
        tol = 2
        covers_monitor = (
            win.left <= mon.left + tol
            and win.top <= mon.top + tol
            and win.right >= mon.right - tol
            and win.bottom >= mon.bottom - tol
        )
        if covers_monitor:
            return WindowState.FULLSCREEN.value

    return WindowState.FLOATING.value


def _focus_window(hwnd: int) -> None:
    """Reliably bring a window to the foreground on Windows (even from a topmost GUI)."""
    fg_hwnd = user32.GetForegroundWindow()
    if fg_hwnd == hwnd:
        return
    fg_tid = user32.GetWindowThreadProcessId(fg_hwnd, None) if fg_hwnd else 0
    cur_tid = kernel32.GetCurrentThreadId()
    attached = False
    if fg_tid and fg_tid != cur_tid:
        attached = bool(user32.AttachThreadInput(cur_tid, fg_tid, True))
    try:
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
    finally:
        if attached:
            user32.AttachThreadInput(cur_tid, fg_tid, False)


def _send_f11(hwnd: int) -> None:
    """Focus Roblox and send F11 with its real hardware scan code."""
    _focus_window(hwnd)
    time.sleep(0.08)
    scan = user32.MapVirtualKeyW(VK_F11, 0)
    user32.keybd_event(VK_F11, scan, 0, 0)
    time.sleep(0.06)
    user32.keybd_event(VK_F11, scan, KEYEVENTF_KEYUP, 0)


def _compute_outer_rect_for_client(
    hwnd: int,
    client_x: int,
    client_y: int,
    client_width: int,
    client_height: int,
) -> tuple[int, int, int, int]:
    """Compute outer window (x, y, w, h) for the requested inner client canvas.

    Uses AdjustWindowRectEx for the title bar and window frame, then accounts
    for invisible DWM shadow borders via DwmGetWindowAttribute.
    """
    style = user32.GetWindowLongW(hwnd, GWL_STYLE)
    ex_style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)

    rect = wintypes.RECT(0, 0, int(client_width), int(client_height))
    ok = user32.AdjustWindowRectEx(ctypes.byref(rect), style, False, ex_style)
    if not ok:
        return int(client_x), int(client_y), int(client_width), int(client_height)

    win_rect = _get_window_rect_raw(hwnd)
    dwm_rect = _get_dwm_frame_bounds(hwnd)
    if dwm_rect is not None:
        invisible_left = max(0, dwm_rect.left - win_rect.left)
        invisible_top = max(0, dwm_rect.top - win_rect.top)
    else:
        invisible_left = invisible_top = 0

    outer_w = rect.right - rect.left
    outer_h = rect.bottom - rect.top
    outer_x = int(client_x) + rect.left - invisible_left
    outer_y = int(client_y) + rect.top - invisible_top
    return outer_x, outer_y, outer_w, outer_h


def _build_window_info(hwnd: int, title: str) -> WindowInfo:
    x, y, width, height = _get_window_rect(hwnd)
    cx, cy, cw, ch = _get_client_rect_screen(hwnd)
    state = detect_window_state(hwnd)
    return WindowInfo(
        hwnd=int(hwnd),
        title=title,
        x=x,
        y=y,
        width=width,
        height=height,
        state=state,
        client_x=cx,
        client_y=cy,
        client_width=cw,
        client_height=ch,
    )


def find_roblox_window() -> Optional[WindowInfo]:
    """Return WindowInfo for the visible Roblox client window, or None."""
    matches: list[WindowInfo] = []

    def _callback(hwnd: int, _lparam: int) -> bool:
        if not user32.IsWindowVisible(hwnd):
            return True

        title = _get_window_text(hwnd)
        if not title or title == WINDOW_TITLE:
            return True

        title_lower = title.lower()
        proc_path = _get_process_image_name(hwnd)

        is_roblox_proc = ROBLOX_PROCESS_NAME in proc_path
        is_exact_title = title_lower in ROBLOX_TITLE_KEYWORDS

        if is_roblox_proc or is_exact_title:
            is_minimized = bool(user32.IsIconic(hwnd))
            _, _, width, height = _get_window_rect(hwnd)
            if is_minimized or (width > 100 and height > 100):
                info = _build_window_info(hwnd, title)
                if is_roblox_proc:
                    matches.insert(0, info)
                else:
                    matches.append(info)
        return True

    user32.EnumWindows(EnumWindowsProc(_callback), 0)
    return matches[0] if matches else None


def resize_and_align_roblox(
    x: int = ROBLOX_TARGET_X,
    y: int = ROBLOX_TARGET_Y,
    width: int = ROBLOX_TARGET_WIDTH,
    height: int = ROBLOX_TARGET_HEIGHT,
) -> tuple[bool, str, Optional[WindowInfo]]:
    """Restore Roblox to Floating if needed and align its inner client canvas to exact size."""
    info = find_roblox_window()
    if info is None:
        return False, "Roblox window not found.", None

    hwnd = info.hwnd
    initial_state = detect_window_state(hwnd)
    actions: list[str] = []

    # 1. Exit true fullscreen via F11 and confirm Windows leaves fullscreen bounds
    if initial_state == WindowState.FULLSCREEN.value:
        actions.append("exited Fullscreen (F11)")
        _send_f11(hwnd)
        deadline = time.monotonic() + 1.4
        while time.monotonic() < deadline:
            time.sleep(0.08)
            if detect_window_state(hwnd) != WindowState.FULLSCREEN.value:
                break

    # 2. Restore if maximized or minimized and explicitly poll until cleared
    current_state = detect_window_state(hwnd)
    if current_state in (WindowState.MAXIMIZED.value, WindowState.MINIMIZED.value):
        actions.append(f"restored from {current_state}")
        user32.ShowWindow(hwnd, SW_RESTORE)
        deadline = time.monotonic() + 0.9
        while time.monotonic() < deadline:
            if not user32.IsZoomed(hwnd) and not user32.IsIconic(hwnd):
                break
            time.sleep(0.05)
        time.sleep(0.06)

    # 3. Compute outer frame size for the exact inner client canvas using AdjustWindowRectEx + DWM bounds
    outer_x, outer_y, outer_w, outer_h = _compute_outer_rect_for_client(
        hwnd, x, y, width, height
    )
    ok = bool(
        user32.SetWindowPos(
            hwnd,
            0,
            outer_x,
            outer_y,
            outer_w,
            outer_h,
            SWP_NOZORDER | SWP_SHOWWINDOW | SWP_FRAMECHANGED,
        )
    )
    if not ok:
        return False, "Failed to move/resize Roblox window.", _build_window_info(hwnd, info.title)

    # 4. Fine-tune pass against actual ClientToScreen / GetClientRect so inner canvas is exact
    cx, cy, cw, ch = _get_client_rect_screen(hwnd)
    dx = int(x) - cx
    dy = int(y) - cy
    dw = int(width) - cw
    dh = int(height) - ch
    if dx != 0 or dy != 0 or dw != 0 or dh != 0:
        rx, ry, rw, rh = _get_window_rect(hwnd)
        user32.SetWindowPos(
            hwnd,
            0,
            rx + dx,
            ry + dy,
            rw + dw,
            rh + dh,
            SWP_NOZORDER | SWP_SHOWWINDOW,
        )

    updated = _build_window_info(hwnd, info.title)
    prefix = f" ({', '.join(actions)})" if actions else ""
    msg = (
        f"Aligned canvas {updated.client_width}x{updated.client_height} "
        f"at ({updated.client_x}, {updated.client_y}){prefix}."
    )
    return True, msg, updated
