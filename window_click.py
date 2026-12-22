"""Click once inside another window, then give focus and cursor back.

For programs that ignore background messages, so the click has to be real input.
"""

from __future__ import annotations

import ctypes
import time
from ctypes import wintypes
from typing import Callable, NamedTuple

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

GA_ROOT = 2
SW_MINIMIZE = 6
SW_RESTORE = 9
VK_MENU = 0x12
KEYEVENTF_KEYUP = 0x0002
# Left, right, middle button, Shift, Ctrl, Alt, both Windows keys
HELD_KEYS = (0x01, 0x02, 0x04, 0x10, 0x11, 0x12, 0x5B, 0x5C)


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


user32.WindowFromPoint.argtypes = [wintypes.POINT]
user32.WindowFromPoint.restype = wintypes.HWND
user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetAncestor.restype = wintypes.HWND
user32.GetForegroundWindow.restype = wintypes.HWND
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.IsWindow.argtypes = [wintypes.HWND]
user32.IsIconic.argtypes = [wintypes.HWND]
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.ScreenToClient.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]


class Target(NamedTuple):
    hwnd: int
    x: int  # client coordinates, so the window may be moved afterwards
    y: int
    title: str


def target_at(screen_x: int, screen_y: int) -> Target | None:
    hwnd = user32.GetAncestor(user32.WindowFromPoint(wintypes.POINT(screen_x, screen_y)), GA_ROOT)
    if not hwnd:
        return None
    point = wintypes.POINT(screen_x, screen_y)
    user32.ScreenToClient(hwnd, ctypes.byref(point))
    title = ctypes.create_unicode_buffer(256)
    user32.GetWindowTextW(hwnd, title, len(title))
    return Target(hwnd, point.x, point.y, title.value or "（無標題視窗）")


def exists(target: Target) -> bool:
    return bool(user32.IsWindow(target.hwnd))


def user_is_idle(seconds: float) -> bool:
    """No keyboard or mouse input for `seconds`, and nothing is being held down."""
    info = LASTINPUTINFO(cbSize=ctypes.sizeof(LASTINPUTINFO))
    if not user32.GetLastInputInfo(ctypes.byref(info)):
        return False
    elapsed = (kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF
    return elapsed >= seconds * 1000 and not any(user32.GetAsyncKeyState(vk) & 0x8000 for vk in HELD_KEYS)


def became_foreground(hwnd: int, timeout: float = 1.0) -> bool:
    """Activation is asynchronous: a busy game can take a while to come forward."""
    deadline = time.perf_counter() + timeout
    while user32.GetForegroundWindow() != hwnd:
        if time.perf_counter() >= deadline:
            return False
        time.sleep(0.02)
    return True


def focus(hwnd: int) -> bool:
    if user32.GetForegroundWindow() == hwnd:
        return True
    # Windows only lets the thread that owns the foreground hand it over.
    current = kernel32.GetCurrentThreadId()
    owner = user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), None)
    attached = bool(owner) and owner != current and user32.AttachThreadInput(current, owner, True)
    try:
        user32.SetForegroundWindow(hwnd)
        if not became_foreground(hwnd):  # an Alt tap unlocks SetForegroundWindow
            user32.keybd_event(VK_MENU, 0, 0, 0)
            user32.keybd_event(VK_MENU, 0, KEYEVENTF_KEYUP, 0)
            user32.SetForegroundWindow(hwnd)
    finally:
        if attached:
            user32.AttachThreadInput(current, owner, False)
    return became_foreground(hwnd)


def click_once(target: Target, press: Callable[[], None], release: Callable[[], None]) -> None:
    """Raise OSError without clicking if the target cannot be brought to the front."""
    previous = user32.GetForegroundWindow()
    cursor = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(cursor))
    minimized = bool(user32.IsIconic(target.hwnd))
    if minimized:
        user32.ShowWindow(target.hwnd, SW_RESTORE)
        time.sleep(0.4)
    try:
        if not focus(target.hwnd):
            raise OSError("Windows 不允許切換到目標視窗")
        time.sleep(0.2)
        point = wintypes.POINT(target.x, target.y)
        user32.ClientToScreen(target.hwnd, ctypes.byref(point))
        # Never click something that happens to be on top of the target.
        if user32.GetAncestor(user32.WindowFromPoint(point), GA_ROOT) != target.hwnd:
            raise OSError("點擊位置被其他視窗擋住，或超出目標視窗")
        user32.SetCursorPos(point.x, point.y)
        time.sleep(0.15)  # games read the cursor once per frame
        press()
        try:
            time.sleep(0.08)
        finally:
            release()
        time.sleep(0.1)
    finally:
        user32.SetCursorPos(cursor.x, cursor.y)
        if minimized:
            user32.ShowWindow(target.hwnd, SW_MINIMIZE)
        if previous and previous != target.hwnd:
            focus(previous)
