"""Click once inside another window, then give focus and cursor back.

For programs that ignore background messages, so the click has to be real input.
"""

from __future__ import annotations

import ctypes
import os
import time
from contextlib import contextmanager
from ctypes import wintypes
from typing import Callable, NamedTuple

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

GA_ROOT = 2
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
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


EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
user32.EnumWindows.argtypes = [EnumWindowsProc, wintypes.LPARAM]
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                ctypes.POINTER(wintypes.DWORD)]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]


class Target(NamedTuple):
    hwnd: int
    x: int  # client coordinates, so the window may be moved afterwards
    y: int
    title: str


def window_at(screen_x: int, screen_y: int) -> int | None:
    """Top-level window under a screen point."""
    return user32.GetAncestor(user32.WindowFromPoint(wintypes.POINT(screen_x, screen_y)), GA_ROOT)


def title_of(hwnd: int) -> str:
    title = ctypes.create_unicode_buffer(256)
    user32.GetWindowTextW(hwnd, title, len(title))
    return title.value or "（無標題視窗）"


def program_of(hwnd: int) -> str:
    """File name of the program that owns a window, or "" if it cannot be read."""
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    process = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if not process:
        return ""
    try:
        path = ctypes.create_unicode_buffer(1024)
        length = wintypes.DWORD(len(path))
        if not kernel32.QueryFullProcessImageNameW(process, 0, path, ctypes.byref(length)):
            return ""
        return os.path.basename(path.value).lower()
    finally:
        kernel32.CloseHandle(process)


def class_of(hwnd: int) -> str:
    name = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, name, len(name))
    return name.value


def client_size(hwnd: int) -> tuple[int, int]:
    """(0, 0) while minimized, when the real size is not available."""
    rect = wintypes.RECT()
    if user32.IsIconic(hwnd) or not user32.GetClientRect(hwnd, ctypes.byref(rect)):
        return 0, 0
    return rect.right, rect.bottom


def visible_windows() -> list[int]:
    found = []

    def collect(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            found.append(hwnd)
        return True

    user32.EnumWindows(EnumWindowsProc(collect), 0)
    return found


def identity(hwnd: int) -> dict:
    """What is saved to recognise this window after a restart."""
    return {"exe": program_of(hwnd), "cls": class_of(hwnd), "size": client_size(hwnd)}


def find_window(title: str, exe: str, cls: str, size: tuple[int, int]) -> tuple[int, str]:
    """(window, "") only for a single certain match, otherwise (0, reason)."""
    same_kind = [hwnd for hwnd in visible_windows()
                 if class_of(hwnd) == cls and not is_own(hwnd) and program_of(hwnd) == exe]
    if not same_kind:
        return 0, "程式未開啟"
    matches = [hwnd for hwnd in same_kind if title_of(hwnd) == title]
    if not matches:
        return 0, "視窗標題不同"
    if len(matches) > 1:
        return 0, "有多個相同視窗"
    current = client_size(matches[0])
    if (0, 0) not in (current, size) and current != size:
        return 0, "視窗大小改變"
    return matches[0], ""


def screen_point(hwnd: int, x: int, y: int) -> tuple[int, int]:
    point = wintypes.POINT(x, y)
    user32.ClientToScreen(hwnd, ctypes.byref(point))
    return point.x, point.y


def target_at(screen_x: int, screen_y: int) -> Target | None:
    hwnd = window_at(screen_x, screen_y)
    if not hwnd:
        return None
    point = wintypes.POINT(screen_x, screen_y)
    user32.ScreenToClient(hwnd, ctypes.byref(point))
    return Target(hwnd, point.x, point.y, title_of(hwnd))


def require_on_top(hwnd: int, x: int, y: int) -> None:
    """Never click something that happens to be on top of the target."""
    if window_at(x, y) != hwnd:
        raise OSError("點擊位置被其他視窗擋住，或超出目標視窗")


def require_foreground(hwnd: int) -> None:
    if user32.GetForegroundWindow() != hwnd:
        raise OSError("目標視窗失去焦點")


def is_own(hwnd: int) -> bool:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value == os.getpid()


def exists(target) -> bool:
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


@contextmanager
def visit(hwnd: int):
    """Bring a window forward for the block, then give focus and cursor back.

    Raises OSError without running the block if it cannot be brought forward.
    """
    previous = user32.GetForegroundWindow()
    cursor = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(cursor))
    minimized = bool(user32.IsIconic(hwnd))
    if minimized:
        user32.ShowWindow(hwnd, SW_RESTORE)
        time.sleep(0.4)
    try:
        if not focus(hwnd):
            raise OSError("Windows 不允許切換到目標視窗")
        time.sleep(0.2)
        yield
        time.sleep(0.1)
    finally:
        user32.SetCursorPos(cursor.x, cursor.y)
        if minimized:
            user32.ShowWindow(hwnd, SW_MINIMIZE)
        if previous and previous != hwnd:
            focus(previous)


def click_batch(targets: list[Target], press: Callable[[], None], release: Callable[[], None],
                cancelled: Callable[[], bool] = lambda: False) -> list[str | None]:
    """Click several buttons of one window in a single visit.

    Returns one entry per target: None if clicked, otherwise why it was not.
    Raises OSError if the window cannot be brought forward at all.
    """
    results: list[str | None] = ["已取消"] * len(targets)
    with visit(targets[0].hwnd):
        for index, target in enumerate(targets):
            if cancelled():
                break
            if index:
                time.sleep(0.3)  # let the program react to the previous click
            try:
                x, y = screen_point(target.hwnd, target.x, target.y)
                require_on_top(target.hwnd, x, y)
            except OSError as exc:
                results[index] = str(exc)
                continue
            user32.SetCursorPos(x, y)
            time.sleep(0.15)  # games read the cursor once per frame
            press()
            try:
                time.sleep(0.08)
            finally:
                release()
            results[index] = None
    return results
