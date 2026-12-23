"""Windows desktop auto clicker and action recorder (standard library only)."""

from __future__ import annotations

import ctypes
import json
import os
import queue
import sys
import threading
import time
import tkinter as tk
import winsound
from ctypes import wintypes
from tkinter import filedialog, messagebox, ttk

import task_store
import window_click
from task_store import Task


def resource_path(relative_path: str) -> str:
    """Resolve a bundled asset in source mode and in a PyInstaller executable."""
    bundle_dir = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(bundle_dir, relative_path)


user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
user32.SetWindowsHookExW.restype = ctypes.c_void_p
user32.SetWindowsHookExW.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD]
user32.CallNextHookEx.restype = ctypes.c_ssize_t
user32.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
user32.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]
user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
user32.GetMessageW.restype = wintypes.BOOL
user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(ctypes.c_void_p), ctypes.c_int]
user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
WH_KEYBOARD_LL = 13
WH_MOUSE_LL = 14
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105
WM_MOUSEMOVE = 0x0200
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
WM_RBUTTONDOWN = 0x0204
WM_RBUTTONUP = 0x0205
WM_MBUTTONDOWN = 0x0207
WM_MBUTTONUP = 0x0208
LLKHF_INJECTED = 0x10
LLMHF_INJECTED = 0x01
INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_SCANCODE = 0x0008
KEYEVENTF_EXTENDEDKEY = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
VK_F6 = 0x75
VK_F7 = 0x76
VK_F8 = 0x77
VK_F9 = 0x78
VK_ESCAPE = 0x1B
START_DELAY_SECONDS = 3
RETRY_SECONDS = 30
BATCH_WINDOW_SECONDS = 2  # clicks due this close share one window switch
UI_POLL_MS = 10
GWL_EXSTYLE = -20
WS_EX_TRANSPARENT = 0x00000020  # mouse input passes through to what is below
WS_EX_TOOLWINDOW = 0x00000080  # no taskbar button
WS_EX_NOACTIVATE = 0x08000000  # never takes keyboard focus


class POINT(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


user32.WindowFromPoint.argtypes = [POINT]
user32.WindowFromPoint.restype = wintypes.HWND
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.LONG]


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("vkCode", wintypes.DWORD), ("scanCode", wintypes.DWORD),
                ("flags", wintypes.DWORD), ("time", wintypes.DWORD),
                ("dwExtraInfo", ctypes.c_size_t)]


class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("pt", POINT), ("mouseData", wintypes.DWORD),
                ("flags", wintypes.DWORD), ("time", wintypes.DWORD),
                ("dwExtraInfo", ctypes.c_size_t)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG),
                ("mouseData", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD),
                ("dwExtraInfo", ctypes.c_size_t)]


class INPUTUNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", INPUTUNION)]


def send_key(vk: int, method: str = "虛擬鍵碼") -> None:
    send_key_event(vk, True, method)
    send_key_event(vk, False, method)


def send_key_event(vk: int, down: bool, method: str = "虛擬鍵碼") -> None:
    if method == "掃描碼":
        scan = int(user32.MapVirtualKeyW(vk, 4))  # MAPVK_VK_TO_VSC_EX
        if not scan:
            raise ValueError(f"無法將按鍵 {key_name(vk)} 轉換為掃描碼。")
        flags = KEYEVENTF_SCANCODE
        if scan & 0xFF00:
            flags |= KEYEVENTF_EXTENDEDKEY
        if not down:
            flags |= KEYEVENTF_KEYUP
        item = INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(0, scan & 0xFF, flags, 0, 0))
    else:
        flags = 0 if down else KEYEVENTF_KEYUP
        item = INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(vk, 0, flags, 0, 0))
    user32.SendInput(1, ctypes.cast(ctypes.byref(item), ctypes.POINTER(ctypes.c_void_p)), ctypes.sizeof(INPUT))


MOUSE_FLAGS = {
    "左鍵": (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP),
    "右鍵": (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP),
    "中鍵": (MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP),
}


def send_mouse_event(button: str, down: bool, x: int | None = None, y: int | None = None) -> None:
    if x is not None and y is not None:
        user32.SetCursorPos(x, y)
    flag = MOUSE_FLAGS[button][0 if down else 1]
    item = INPUT(type=INPUT_MOUSE, mi=MOUSEINPUT(0, 0, 0, flag, 0, 0))
    user32.SendInput(1, ctypes.cast(ctypes.byref(item), ctypes.POINTER(ctypes.c_void_p)), ctypes.sizeof(INPUT))


def send_click(button: str, x: int | None = None, y: int | None = None) -> None:
    if x is not None and y is not None:
        user32.SetCursorPos(x, y)
    send_mouse_event(button, True)
    send_mouse_event(button, False)


def send_mouse_move(x: int, y: int) -> None:
    user32.SetCursorPos(x, y)


def key_name(vk: int) -> str:
    scan = user32.MapVirtualKeyW(vk, 0) << 16
    buf = ctypes.create_unicode_buffer(80)
    if user32.GetKeyNameTextW(scan, buf, len(buf)):
        return buf.value
    return f"VK {vk:02X}"


def is_own_window(x: int, y: int) -> bool:
    """Whether the screen point belongs to a window of this process."""
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(user32.WindowFromPoint(POINT(x, y)), ctypes.byref(pid))
    return pid.value == os.getpid()


def enable_dpi_awareness() -> None:
    """Keep hook coordinates and SetCursorPos coordinates in physical pixels."""
    try:
        set_context = user32.SetProcessDpiAwarenessContext
        set_context.argtypes = [ctypes.c_void_p]
        set_context.restype = wintypes.BOOL
        if set_context(ctypes.c_void_p(-4)):  # PER_MONITOR_AWARE_V2
            return
    except (AttributeError, OSError):
        pass
    try:
        shcore = ctypes.windll.shcore
        shcore.SetProcessDpiAwareness(2)  # PER_MONITOR_AWARE
        return
    except (AttributeError, OSError):
        pass
    try:
        user32.SetProcessDPIAware()
    except (AttributeError, OSError):
        pass


class HookThread(threading.Thread):
    """Owns Windows low-level hooks and forwards physical input to the UI."""
    def __init__(self, callback):
        super().__init__(daemon=True)
        self.callback = callback
        self.ready = threading.Event()
        self.failed = False
        self._keyboard_proc = None
        self._mouse_proc = None
        self.thread_id = 0

    def run(self):
        self.thread_id = kernel32.GetCurrentThreadId()
        pointer = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
        self.pressed_keys = set()

        def keyboard(ncode, wparam, lparam):
            if ncode >= 0 and wparam in (WM_KEYDOWN, WM_SYSKEYDOWN, WM_KEYUP, WM_SYSKEYUP):
                event = ctypes.cast(lparam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                if not event.flags & LLKHF_INJECTED:
                    vk = int(event.vkCode)
                    if wparam in (WM_KEYDOWN, WM_SYSKEYDOWN):
                        if vk not in self.pressed_keys:
                            self.pressed_keys.add(vk)
                            self.callback("key_down", vk, None, None)
                    elif vk in self.pressed_keys:
                        self.pressed_keys.discard(vk)
                        self.callback("key_up", vk, None, None)
            return user32.CallNextHookEx(None, ncode, wparam, lparam)

        def mouse(ncode, wparam, lparam):
            messages = {
                WM_LBUTTONDOWN: ("mouse_down", "左鍵"), WM_LBUTTONUP: ("mouse_up", "左鍵"),
                WM_RBUTTONDOWN: ("mouse_down", "右鍵"), WM_RBUTTONUP: ("mouse_up", "右鍵"),
                WM_MBUTTONDOWN: ("mouse_down", "中鍵"), WM_MBUTTONUP: ("mouse_up", "中鍵"),
                WM_MOUSEMOVE: ("mouse_move", ""),
            }
            if ncode >= 0 and wparam in messages:
                event = ctypes.cast(lparam, ctypes.POINTER(MSLLHOOKSTRUCT)).contents
                if not event.flags & LLMHF_INJECTED:
                    kind, value = messages[wparam]
                    self.callback(kind, value, int(event.pt.x), int(event.pt.y))
            return user32.CallNextHookEx(None, ncode, wparam, lparam)

        self._keyboard_proc = pointer(keyboard)
        self._mouse_proc = pointer(mouse)
        kernel32.GetModuleHandleW.restype = ctypes.c_void_p
        module = kernel32.GetModuleHandleW(None)
        k_hook = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._keyboard_proc, module, 0)
        m_hook = user32.SetWindowsHookExW(WH_MOUSE_LL, self._mouse_proc, module, 0)
        if not k_hook or not m_hook:
            self.failed = True
            if k_hook:
                user32.UnhookWindowsHookEx(k_hook)
            if m_hook:
                user32.UnhookWindowsHookEx(m_hook)
            self.ready.set()
            return
        self.ready.set()
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
        user32.UnhookWindowsHookEx(k_hook)
        user32.UnhookWindowsHookEx(m_hook)

    def stop(self):
        if self.thread_id:
            user32.PostThreadMessageW(self.thread_id, 0x0012, 0, 0)


def beep(started: bool) -> None:
    """High tone for start, low tone for stop, without blocking the UI."""
    threading.Thread(target=winsound.Beep, args=(1200 if started else 600, 120), daemon=True).start()


class StatusOverlay:
    """Screen-corner badge shown while something runs, even if the app is hidden."""
    def __init__(self, root):
        self.window = window = tk.Toplevel(root)
        window.overrideredirect(True)
        window.attributes("-alpha", 0.0)  # stays mapped; showing it never moves focus
        window.attributes("-topmost", True)
        self.label = tk.Label(window, bg="#b3261e", fg="white", justify="left", padx=12, pady=6,
                              font=("Microsoft JhengHei UI", 11, "bold"))
        self.label.pack()
        window.update_idletasks()
        hwnd = int(window.wm_frame(), 16)
        style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE,
                              style | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE)

    def show(self, text):
        if not text:
            self.window.attributes("-alpha", 0.0)
            return
        self.label.configure(text=text)
        self.window.update_idletasks()
        x = self.window.winfo_screenwidth() - self.label.winfo_reqwidth() - 16
        self.window.geometry(f"+{x}+16")
        self.window.attributes("-topmost", True)
        self.window.attributes("-alpha", 0.9)


class AutoClickerApp:
    def __init__(self, root):
        self.root = root
        root.title("自動點擊")
        self.app_icon_path = resource_path("mouse.ico")
        root.iconbitmap(self.app_icon_path)
        root.geometry("800x760")
        root.minsize(720, 720)
        self.run_mode = None  # None (idle), "clicker" or "playback"
        self.stop_event = None  # one per run, so an old worker can never be revived
        self.inbox = queue.SimpleQueue()  # hook and worker threads -> Tk thread
        self.held_in_recording = set()
        self.listed_count = 0
        self.recording = False
        self.events = []
        self.started_at = 0.0
        self.pick_position = False
        self.pick_for_schedule = False
        self.tasks = []
        self.tasks_path = task_store.default_path()
        self.pick_task_index = None  # task being reconnected
        self.recording_window = None  # (hwnd, title, client origin x, y)
        self.physical_presses = 0
        self.last_move_recorded = 0.0
        self.last_move_point = None
        self.loop_count = tk.StringVar(value="0")
        self.worker = None
        self.record_window = None
        self.record_button = None
        self.play_button = None
        self.event_list = None
        self.keep_on_top = tk.BooleanVar(value=False)
        self.keyboard_mode_minimized = False
        self.record_window_was_visible = False
        self.hook = HookThread(self.queue_input)
        self.hook.start()
        self.hook.ready.wait(2)
        self._build_ui()
        self.overlay = StatusOverlay(root)
        self.load_tasks()
        self.shown_state = (None, False)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.poll_id = root.after(UI_POLL_MS, self.poll_inbox)
        if self.hook.failed:
            messagebox.showerror("輸入監聽失敗", "無法安裝鍵盤/滑鼠監聽。請重新啟動程式，或檢查 Windows 權限。")

    def _build_ui(self):
        outer = ttk.Frame(self.root, padding=14)
        outer.pack(fill="both", expand=True)
        ttk.Label(outer, text="自動點擊", font=("Microsoft JhengHei UI", 18, "bold")).pack(anchor="w")
        header = ttk.Frame(outer)
        header.pack(fill="x", pady=(2, 12))
        ttk.Label(header, text="F6 開始/停止自動操作　·　F7 錄製　·　F8 播放/停止回放　·　F9 定時任務", foreground="#555").pack(side="left")
        ttk.Checkbutton(header, text="主窗口保持最前", variable=self.keep_on_top,
                        command=self.apply_topmost).pack(side="right")

        click = ttk.LabelFrame(outer, text="自動操作", padding=10)
        click.pack(fill="x", pady=(0, 10))
        row = ttk.Frame(click); row.pack(fill="x", pady=3)
        self.action_row = row
        ttk.Label(row, text="操作").pack(side="left")
        self.action = tk.StringVar(value="滑鼠點擊")
        ttk.Combobox(row, textvariable=self.action, values=("滑鼠點擊", "鍵盤按鍵"), state="readonly", width=12).pack(side="left", padx=(8, 18))
        self.mouse_button_label = ttk.Label(row, text="滑鼠按鈕")
        self.mouse_button_label.pack(side="left")
        self.button = tk.StringVar(value="左鍵")
        self.button_box = ttk.Combobox(row, textvariable=self.button, values=("左鍵", "右鍵", "中鍵"), state="readonly", width=8)
        self.button_box.pack(side="left", padx=8)
        self.key_label = ttk.Label(row, text="鍵盤按鍵")
        self.key_label.pack(side="left", padx=(8, 0))
        self.key = tk.StringVar(value="空白鍵")
        self.key_box = ttk.Combobox(row, textvariable=self.key, values=("空白鍵", "Enter", "Tab", "A", "B", "C", "D", "E", "F", "G", "H", "I", "J", "K", "L", "M", "N", "O", "P", "Q", "R", "S", "T", "U", "V", "W", "X", "Y", "Z", "F1", "F2", "F3", "F4", "F5", "F8", "F9", "F10", "F11", "F12"), state="readonly", width=10)
        self.key_box.pack(side="left", padx=8)
        self.key_method_label = ttk.Label(row, text="輸入方式")
        self.key_method = tk.StringVar(value="虛擬鍵碼")
        self.key_method_box = ttk.Combobox(row, textvariable=self.key_method,
            values=("虛擬鍵碼", "掃描碼"), state="readonly", width=10)
        self.key_method_box.pack(side="left", padx=8)
        self.action.trace_add("write", lambda *_: self.update_action_controls())

        row = ttk.Frame(click); row.pack(fill="x", pady=5)
        self.interval_row = row
        ttk.Label(row, text="間隔").pack(side="left")
        self.time_vars = []
        for label, maximum in (("小時", 999), ("分鐘", 59), ("秒", 59), ("毫秒", 999)):
            var = tk.StringVar(value="0" if label != "毫秒" else "100")
            self.time_vars.append(var)
            ttk.Spinbox(row, from_=0, to=maximum, increment=1, textvariable=var, width=6).pack(side="left", padx=(8, 3))
            ttk.Label(row, text=label).pack(side="left", padx=(0, 8))
        location = ttk.Frame(click); location.pack(fill="x", pady=(0, 4))
        self.location_frame = location
        ttk.Label(location, text="點擊位置").pack(side="left")
        self.position_mode = tk.StringVar(value="目前游標位置")
        ttk.Radiobutton(location, text="目前游標位置", variable=self.position_mode, value="目前游標位置").pack(side="left", padx=(8, 10))
        ttk.Radiobutton(location, text="指定座標", variable=self.position_mode, value="指定座標").pack(side="left")
        ttk.Label(location, text="X").pack(side="left", padx=(12, 3))
        self.x_var = tk.StringVar(value="0")
        ttk.Entry(location, textvariable=self.x_var, width=9).pack(side="left")
        ttk.Label(location, text="Y").pack(side="left", padx=(8, 3))
        self.y_var = tk.StringVar(value="0")
        ttk.Entry(location, textvariable=self.y_var, width=9).pack(side="left")
        ttk.Button(location, text="從螢幕選取…", command=self.begin_pick_position).pack(side="left", padx=(10, 0))

        repeat_row = ttk.Frame(click); repeat_row.pack(fill="x", pady=(0, 4))
        ttk.Label(repeat_row, text="執行次數（0＝持續到停止）").pack(side="left")
        self.action_repeat_count = tk.StringVar(value="0")
        ttk.Spinbox(repeat_row, from_=0, to=999999, increment=1,
                    textvariable=self.action_repeat_count, width=10).pack(side="left", padx=8)

        buttons = ttk.Frame(click); buttons.pack(fill="x", pady=(8, 0))
        self.action_buttons = buttons
        self.run_button = ttk.Button(buttons, text="開始自動操作 (F6)", command=self.clicker_button_pressed)
        self.run_button.pack(side="left")
        ttk.Label(buttons, text="開始後按 F6 可停止。", foreground="#555").pack(side="left", padx=10)

        schedule = ttk.LabelFrame(outer, text="定時任務（切到目標視窗執行，再切回來）", padding=10)
        schedule.pack(fill="x", pady=(0, 10))
        row = ttk.Frame(schedule); row.pack(fill="x")
        ttk.Label(row, text="新任務每隔").pack(side="left")
        self.schedule_minutes = tk.StringVar(value="10")
        ttk.Entry(row, textvariable=self.schedule_minutes, width=7).pack(side="left", padx=4)
        ttk.Label(row, text="分鐘").pack(side="left")
        ttk.Button(row, text="新增點擊任務…", command=self.begin_pick_target).pack(side="left", padx=(12, 0))
        ttk.Button(row, text="匯出任務…", command=self.export_tasks).pack(side="right")
        ttk.Button(row, text="匯入任務…", command=self.import_tasks).pack(side="right", padx=4)
        ttk.Label(row, text="越上面越優先", foreground="#555").pack(side="left", padx=10)
        self.task_list = tk.Listbox(schedule, height=4, selectmode="browse")
        self.task_list.pack(fill="x", pady=8)
        row = ttk.Frame(schedule); row.pack(fill="x")
        ttk.Button(row, text="移除選取", command=self.remove_task).pack(side="left")
        ttk.Button(row, text="重新連接", command=self.begin_reconnect).pack(side="left", padx=(4, 0))
        ttk.Button(row, text="上移", width=5, command=lambda: self.move_task(-1)).pack(side="left", padx=(4, 0))
        ttk.Button(row, text="下移", width=5, command=lambda: self.move_task(1)).pack(side="left", padx=(4, 0))
        ttk.Label(row, text="閒置").pack(side="left", padx=(12, 0))
        self.idle_seconds = tk.StringVar(value="3")
        ttk.Entry(row, textvariable=self.idle_seconds, width=5).pack(side="left", padx=4)
        ttk.Label(row, text="秒後才執行").pack(side="left")
        self.schedule_button = ttk.Button(row, text="開始定時任務 (F9)", command=self.toggle_schedule)
        self.schedule_button.pack(side="right")

        record_access = ttk.LabelFrame(outer, text="錄製與回放", padding=10)
        record_access.pack(fill="x", pady=(0, 10))
        ttk.Button(record_access, text="開啟錄製與回放面板…",
                   command=self.open_recording_window).pack(side="left")
        ttk.Label(record_access, text="錄製清單、播放輪數與匯入/匯出。",
                  foreground="#555").pack(side="left", padx=10)
        self.status = tk.StringVar(value="就緒。F7 可在遊戲保持前景時開始/停止錄製。")
        ttk.Label(outer, textvariable=self.status, relief="sunken", anchor="w", padding=5).pack(fill="x", pady=(10, 0))
        self.update_action_controls()

    def open_recording_window(self):
        if self.record_window is not None and self.record_window.winfo_exists():
            self.record_window.deiconify()
            self.record_window.lift()
            self.refresh_events()
            return
        window = tk.Toplevel(self.root)
        self.record_window = window
        window.title("錄製與回放")
        window.iconbitmap(self.app_icon_path)
        window.geometry("920x600")
        window.minsize(780, 500)
        window.attributes("-topmost", bool(self.keep_on_top.get()))
        window.protocol("WM_DELETE_WINDOW", self.hide_recording_window)
        outer = ttk.Frame(window, padding=12)
        outer.pack(fill="both", expand=True)
        ttk.Label(outer, text="錄製與回放", font=("Microsoft JhengHei UI", 16, "bold")).pack(anchor="w")
        ttk.Label(outer, text="F7 開始/停止錄製　·　F8 開始/停止回放；快捷鍵可在遊戲保持前景時使用。",
                  foreground="#555").pack(anchor="w", pady=(2, 10))
        toolbar = ttk.Frame(outer)
        toolbar.pack(fill="x", pady=(0, 8))
        action_bar = ttk.Frame(toolbar)
        action_bar.pack(fill="x", pady=(0, 6))
        self.record_button = ttk.Button(action_bar,
            text="停止錄製 (F7)" if self.recording else "開始錄製 (F7)", command=self.toggle_recording)
        self.record_button.pack(side="left")
        self.play_button = ttk.Button(action_bar,
            text="停止播放 (F8)" if self.run_mode == "playback" else "循環播放 (F8)",
            command=self.toggle_playback)
        self.play_button.pack(side="left", padx=6)
        ttk.Button(action_bar, text="清除", command=self.clear_recording).pack(side="left")
        ttk.Button(action_bar, text="匯入…", command=self.import_recording).pack(side="right", padx=6)
        ttk.Button(action_bar, text="匯出…", command=self.export_recording).pack(side="right")
        settings_bar = ttk.Frame(toolbar)
        settings_bar.pack(fill="x")
        ttk.Label(settings_bar, text="播放輪數（0＝持續到停止）").pack(side="left")
        ttk.Spinbox(settings_bar, from_=0, to=999999, increment=1,
                    textvariable=self.loop_count, width=8).pack(side="left", padx=(6, 18))
        ttk.Label(settings_bar, text="鍵盤回放方式").pack(side="left")
        self.record_key_method_box = ttk.Combobox(settings_bar, textvariable=self.key_method,
            values=("虛擬鍵碼", "掃描碼"), state="readonly", width=10)
        self.record_key_method_box.pack(side="left", padx=6)
        schedule_bar = ttk.Frame(toolbar)
        schedule_bar.pack(fill="x", pady=(6, 0))
        ttk.Label(schedule_bar, text="定時回放：每隔").pack(side="left")
        ttk.Entry(schedule_bar, textvariable=self.schedule_minutes, width=7).pack(side="left", padx=4)
        ttk.Label(schedule_bar, text="分鐘").pack(side="left")
        ttk.Button(schedule_bar, text="把目前錄製加入定時任務",
                   command=self.add_replay_task).pack(side="left", padx=(12, 0))
        self.event_list = tk.Listbox(outer, height=18, font=("Consolas", 10), selectmode="browse")
        self.event_list.pack(fill="both", expand=True)
        self.refresh_events()

    def hide_recording_window(self):
        if self.record_window is not None and self.record_window.winfo_exists():
            self.record_window.withdraw()

    def apply_topmost(self):
        topmost = bool(self.keep_on_top.get())
        self.root.attributes("-topmost", topmost)
        if self.record_window is not None and self.record_window.winfo_exists():
            self.record_window.attributes("-topmost", topmost)

    def restore_keyboard_window(self):
        if self.keyboard_mode_minimized:
            self.keyboard_mode_minimized = False
            self.root.deiconify()
            self.root.lift()
            if (self.record_window_was_visible and self.record_window is not None
                    and self.record_window.winfo_exists()):
                self.record_window.deiconify()
                self.record_window.lift()
            self.record_window_was_visible = False

    def update_action_controls(self):
        mouse = self.action.get() == "滑鼠點擊"
        if mouse:
            self.key_label.pack_forget()
            self.key_box.pack_forget()
            self.key_method_label.pack_forget()
            self.key_method_box.pack_forget()
            self.mouse_button_label.pack(side="left")
            self.button_box.pack(side="left", padx=8, after=self.mouse_button_label)
            self.location_frame.pack(fill="x", pady=(0, 4), before=self.action_buttons)
        else:
            self.mouse_button_label.pack_forget()
            self.button_box.pack_forget()
            self.key_label.pack(side="left", padx=(8, 0))
            self.key_box.pack(side="left", padx=8, after=self.key_label)
            self.key_method_label.pack(side="left", padx=(8, 0))
            self.key_method_box.pack(side="left", padx=8, after=self.key_method_label)
            self.location_frame.pack_forget()

    def interval_seconds(self):
        h, m, s, ms = (int(v.get()) for v in self.time_vars)
        return h * 3600 + m * 60 + s + ms / 1000

    def stop_run(self):
        if self.stop_event is not None:
            self.stop_event.set()
        self.run_mode = None
        self.run_button.configure(text="開始自動操作 (F6)")
        self.schedule_button.configure(text="開始定時任務 (F9)")
        if self.play_button is not None and self.play_button.winfo_exists():
            self.play_button.configure(text="循環播放 (F8)")
        self.restore_keyboard_window()

    def finish_run(self, stop, message):
        """Report a worker's end, unless a newer run has replaced it."""
        if stop is self.stop_event:
            self.stop_run()
            self.status.set(message)

    def clicker_button_pressed(self):
        # The cursor is still over this button, so give the user time to move it;
        # otherwise the first simulated click would stop the run again.
        at_cursor = self.action.get() == "滑鼠點擊" and self.position_mode.get() == "目前游標位置"
        self.toggle_clicker(START_DELAY_SECONDS if at_cursor else 0)

    def toggle_clicker(self, delay=0):
        if self.run_mode == "schedule":
            self.status.set("定時任務進行中，請先按 F9 停止。")
            return
        if self.run_mode is not None:
            self.stop_run()
            self.status.set("自動操作或回放已停止。")
            return
        try:
            interval = self.interval_seconds()
            if interval <= 0:
                raise ValueError("間隔必須大於 0 毫秒。")
            repeats = int(self.action_repeat_count.get())
            if repeats < 0:
                raise ValueError("執行次數請輸入 0 或正整數。")
            if self.position_mode.get() == "指定座標":
                x, y = int(self.x_var.get()), int(self.y_var.get())
            else:
                x = y = None
        except ValueError as exc:
            messagebox.showerror("設定錯誤", str(exc) or "時間或座標格式不正確。")
            return
        stop = self.stop_event = threading.Event()
        self.run_mode = "clicker"
        self.run_button.configure(text="停止自動操作 (F6)")
        self.status.set("自動操作執行中。按 F6 可停止。")
        action = self.action.get()
        worker = self.worker = threading.Thread(target=self.click_loop,
            args=(stop, delay, interval, x, y, action, self.button.get(), self.key.get(),
                  repeats, self.key_method.get()), daemon=True)
        if action == "鍵盤按鍵":
            # Return focus to the previously active application so simulated
            # keys cannot be typed into this tool's controls.
            self.keyboard_mode_minimized = True
            if self.record_window is not None and self.record_window.winfo_exists():
                self.record_window_was_visible = self.record_window.state() != "withdrawn"
                self.record_window.withdraw()
            self.root.iconify()
            self.root.after(150, lambda: None if stop.is_set() else worker.start())
        else:
            worker.start()

    @staticmethod
    def wait_until(stop, deadline, step):
        """Sleep until the perf_counter deadline; False if the run was stopped."""
        while not stop.is_set():
            remaining = deadline - time.perf_counter()
            if remaining <= 0:
                return True
            time.sleep(min(remaining, step))
        return False

    def post(self, function, *args):
        """Run a function on the Tk thread; safe to call from any thread."""
        self.inbox.put(("call", function, args))

    def click_loop(self, stop, delay, interval, x, y, action, button, key_name_value, repeats, key_method):
        count = 0
        message = "自動操作已停止。"
        try:
            for seconds in range(delay, 0, -1):
                self.post(self.show_countdown, stop, seconds)
                if not self.wait_until(stop, time.perf_counter() + 1, 0.05):
                    return
            if delay:
                self.post(self.show_countdown, stop, 0)
            deadline = time.perf_counter()
            while not stop.is_set():
                if action == "滑鼠點擊":
                    send_click(button, x, y)
                else:
                    mapping = {"空白鍵": 0x20, "Enter": 0x0D, "Tab": 0x09}
                    vk = mapping.get(key_name_value, ord(key_name_value) if len(key_name_value) == 1 else 0x70 + int(key_name_value[1:]) - 1)
                    send_key(vk, key_method)
                count += 1
                if repeats and count >= repeats:
                    message = f"自動操作完成，共執行 {count} 次。"
                    break
                deadline += interval
                self.wait_until(stop, deadline, 0.05)
        except (OSError, ValueError) as exc:
            message = f"自動操作失敗：{exc}"
        finally:
            self.post(self.finish_run, stop, message)

    def show_countdown(self, stop, seconds):
        if stop is not self.stop_event or stop.is_set():
            return
        self.status.set(f"{seconds} 秒後開始，請把游標移到目標位置。按 F6 可取消。" if seconds
                        else "自動操作執行中。按 F6 可停止。")

    def begin_pick_position(self):
        if self.action.get() != "滑鼠點擊":
            return
        self.pick_position = True
        self.pick_for_schedule = False
        self.status.set("請在螢幕上點一下目標位置；按 Esc 可取消。")

    def set_picked_position(self, x, y):
        self.x_var.set(str(x))
        self.y_var.set(str(y))
        self.position_mode.set("指定座標")
        self.status.set(f"已選取座標 ({x}, {y})；也可直接編輯 X、Y。")

    def queue_input(self, kind, value, x, y):
        # Runs inside the low-level hook: only enqueue, so input is never delayed.
        if kind in ("key_down", "mouse_down"):
            self.physical_presses += 1
        self.inbox.put(("input", time.perf_counter(), kind, value, x, y))

    def poll_inbox(self):
        # Reschedule first so a handler that opens a dialog does not stall the queue.
        self.poll_id = self.root.after(UI_POLL_MS, self.poll_inbox)
        try:
            while not self.inbox.empty():
                item = self.inbox.get()
                if item[0] == "input":
                    self.on_input(*item[1:])
                else:
                    item[1](*item[2])
        finally:
            self.append_new_events()
            self.update_indicator()

    def update_indicator(self):
        state = (self.run_mode, self.recording)
        if state == self.shown_state:
            return
        previous_mode, was_recording = self.shown_state
        self.shown_state = state
        lines = []
        if self.run_mode == "clicker":
            lines.append("● 自動操作中　F6 停止")
        elif self.run_mode == "playback":
            lines.append("● 回放中　F8 停止")
        elif self.run_mode == "schedule":
            lines.append("● 定時任務中　F9 停止")
        if self.recording:
            lines.append("● 錄製中　F7 停止")
        self.overlay.show("\n".join(lines))
        started = ((self.run_mode is not None and self.run_mode != previous_mode)
                   or (self.recording and not was_recording))
        beep(started)

    def new_task_minutes(self):
        try:
            minutes = float(self.schedule_minutes.get())
            if not 0.1 <= minutes <= 1440:
                raise ValueError
        except ValueError:
            messagebox.showerror("設定錯誤", "間隔請輸入 0.1 到 1440 分鐘。")
            return None
        return minutes

    def add_task(self, task):
        self.tasks.append(task)
        self.task_list.insert(tk.END, task.label())
        self.status.set(f"已新增任務，共 {len(self.tasks)} 個。按 F9 開始。")
        self.save_tasks()

    def show_tasks(self, selected=None):
        self.task_list.delete(0, tk.END)
        for task in self.tasks:
            self.task_list.insert(tk.END, task.label())
        if selected is not None:
            self.task_list.selection_set(selected)
            self.task_list.see(selected)

    def settings(self):
        return {"idle": self.idle_seconds.get(), "minutes": self.schedule_minutes.get(),
                "key_method": self.key_method.get()}

    def save_tasks(self):
        try:
            task_store.save(self.tasks_path, self.tasks, self.settings())
        except OSError as exc:
            self.status.set(f"任務清單儲存失敗：{exc}")

    def load_tasks(self):
        try:
            tasks, settings = task_store.load(self.tasks_path)
        except (OSError, ValueError) as exc:
            # Keep the unreadable file instead of overwriting it at the next save.
            try:
                os.replace(self.tasks_path, self.tasks_path + ".bad")
            except OSError:
                pass
            self.status.set("任務清單讀取失敗，原檔案已另存為 tasks.json.bad。")
            messagebox.showwarning("任務清單讀取失敗", str(exc))
            return
        self.apply_settings(settings)
        self.tasks = tasks
        self.connect_tasks()
        if tasks:
            connected = sum(bool(task.hwnd) for task in self.tasks)
            self.status.set(f"已載入 {len(tasks)} 個任務，{connected} 個已連接。按 F9 開始。")

    def apply_settings(self, settings):
        for key, variable in (("idle", self.idle_seconds), ("minutes", self.schedule_minutes),
                              ("key_method", self.key_method)):
            if isinstance(settings.get(key), str):
                variable.set(settings[key])

    def export_tasks(self):
        if not self.tasks:
            messagebox.showinfo("沒有任務", "請先新增任務再匯出。")
            return
        path = filedialog.asksaveasfilename(defaultextension=".json", initialfile="AutoClicker-tasks.json",
                                            filetypes=(("JSON 檔案", "*.json"),))
        if not path:
            return
        try:
            task_store.save(path, self.tasks, self.settings())
        except OSError as exc:
            messagebox.showerror("匯出失敗", str(exc))
            return
        self.status.set(f"已匯出 {len(self.tasks)} 個任務。")

    def import_tasks(self):
        if self.run_mode == "schedule":
            self.status.set("定時任務進行中，請先按 F9 停止再匯入。")
            return
        path = filedialog.askopenfilename(filetypes=(("JSON 檔案", "*.json"),))
        if not path:
            return
        try:
            tasks, settings = task_store.load(path)
        except (OSError, ValueError) as exc:
            messagebox.showerror("匯入失敗", str(exc))
            return
        if not tasks:
            messagebox.showerror("匯入失敗", "檔案裡沒有任務。")
            return
        replace = True
        if self.tasks:
            replace = messagebox.askyesnocancel(
                "匯入任務", f"要取代目前的 {len(self.tasks)} 個任務嗎？\n\n是：取代　否：加在後面")
            if replace is None:
                return
        if replace:
            self.apply_settings(settings)
            self.tasks = tasks
        else:
            self.tasks = self.tasks + tasks
        self.connect_tasks()
        self.save_tasks()
        missing = sum(not task.hwnd for task in self.tasks)
        note = f"，{missing} 個未連接，請開啟目標程式或按「重新連接」" if missing else ""
        self.status.set(f"已匯入 {len(tasks)} 個任務{note}。")

    def connect_tasks(self):
        """Find the windows of tasks that have none, or whose window has closed."""
        for index, task in enumerate(self.tasks):
            if task.hwnd and window_click.exists(task):
                continue
            hwnd, problem = window_click.find_window(task.title, task.exe, task.cls, task.size)
            self.tasks[index] = task._replace(hwnd=hwnd, problem=problem)
        self.show_tasks()

    def begin_reconnect(self):
        selected = self.task_list.curselection()
        if self.run_mode == "schedule" or not selected:
            self.status.set("請先停止定時任務，再選取要重新連接的項目。")
            return
        self.pick_position = True
        self.pick_for_schedule = True
        self.pick_task_index = selected[0]
        what = "該按鈕" if self.tasks[selected[0]].click else "目標視窗（例如標題列）"
        self.status.set(f"切到目標程式，點一下{what}（這一下會真的點到）；按 Esc 取消。")

    def remove_task(self):
        selected = self.task_list.curselection()
        if self.run_mode == "schedule" or not selected:
            self.status.set("請先停止定時任務，再選取要移除的項目。")
            return
        del self.tasks[selected[0]]
        self.task_list.delete(selected[0])
        self.save_tasks()

    def move_task(self, step):
        selected = self.task_list.curselection()
        if self.run_mode == "schedule" or not selected:
            self.status.set("請先停止定時任務，再選取要移動的項目。")
            return
        old = selected[0]
        new = old + step
        if not 0 <= new < len(self.tasks):
            return
        task = self.tasks.pop(old)
        self.tasks.insert(new, task)
        self.task_list.delete(old)
        self.task_list.insert(new, task.label())
        self.task_list.selection_set(new)
        self.task_list.see(new)
        self.save_tasks()

    def begin_pick_target(self):
        if self.run_mode == "schedule":
            self.status.set("定時任務進行中，請先按 F9 停止再新增。")
            return
        if self.new_task_minutes() is None:
            return
        self.pick_position = True
        self.pick_for_schedule = True
        self.pick_task_index = None
        self.status.set("切到目標程式，點一下要定時點擊的按鈕（這一下會真的點到）；按 Esc 取消。")

    def set_schedule_target(self, x, y):
        index, self.pick_task_index = self.pick_task_index, None
        target = None if is_own_window(x, y) else window_click.target_at(x, y)
        minutes = self.new_task_minutes() if index is None else self.tasks[index].minutes
        if target is None or minutes is None:
            self.status.set("沒有選到其他程式的視窗，請重新操作。")
            return
        found = {"hwnd": target.hwnd, "title": target.title, "problem": "",
                 **window_click.identity(target.hwnd)}
        if index is None:
            self.add_task(Task(minutes=minutes, click=(target.x, target.y), **found))
            return
        task = self.tasks[index]
        message = "已重新連接任務。"
        if task.click:
            found["click"] = (target.x, target.y)
        elif (0, 0) not in (task.size, found.get("size", (0, 0))) and task.size != found.get("size"):
            # Recorded positions are pixels, so they only fit the original size.
            message = (f"已重新連接，但視窗大小與錄製時不同（原為 {task.size[0]}×{task.size[1]}），"
                       "回放位置可能偏掉，建議調回原大小或重錄。")
            found["size"] = task.size
        self.tasks[index] = task._replace(**found)
        self.show_tasks(index)
        self.status.set(message)
        self.save_tasks()

    def remember_window(self, kind, x, y):
        """Note which window a recording was made in, for scheduled replay."""
        if self.recording_window is not None:
            return
        if kind == "mouse_down":
            hwnd = window_click.window_at(x, y)
        else:
            hwnd = window_click.user32.GetForegroundWindow()
        if hwnd and not window_click.is_own(hwnd):
            origin = window_click.screen_point(hwnd, 0, 0)
            self.recording_window = (hwnd, window_click.title_of(hwnd), *origin)

    def add_replay_task(self):
        if self.run_mode == "schedule" or self.recording:
            self.status.set("請先停止錄製與定時任務。")
            return
        minutes = self.new_task_minutes()
        if minutes is None:
            return
        if not self.events or self.recording_window is None:
            messagebox.showinfo("無法加入", "請先清除，再在目標程式裡錄一段含點擊或按鍵的操作。"
                                "匯入的錄製沒有視窗資訊，需要重新錄製。")
            return
        hwnd, title, left, top = self.recording_window
        start = self.events[0]["t"]
        events = []
        for event in self.events:
            copy = {**event, "t": max(0.0, event["t"] - start)}
            if "x" in copy:
                copy["x"], copy["y"] = copy["x"] - left, copy["y"] - top
            events.append(copy)
        self.add_task(Task(hwnd, title, minutes, events=tuple(events), **window_click.identity(hwnd)))

    def toggle_schedule(self):
        if self.run_mode == "schedule":
            self.stop_run()
            self.status.set("定時任務已停止。")
            return
        if self.run_mode is not None or self.recording:
            self.status.set("請先停止目前的自動操作、回放或錄製，再開始定時任務。")
            return
        self.connect_tasks()  # programs may have been opened or closed since last time
        tasks = [task for task in self.tasks if task.hwnd]
        if not tasks:
            messagebox.showerror("沒有可執行的任務",
                                 "請先新增任務；未連接的任務請開啟目標程式，或選取後按「重新連接」。")
            return
        try:
            idle = float(self.idle_seconds.get())
            if not 0 <= idle <= 600:
                raise ValueError
        except ValueError:
            messagebox.showerror("設定錯誤", "閒置請輸入 0 到 600 秒。")
            return
        stop = self.stop_event = threading.Event()
        self.run_mode = "schedule"
        self.schedule_button.configure(text="停止定時任務 (F9)")
        skipped = len(self.tasks) - len(tasks)
        note = f"，{skipped} 個未連接已略過" if skipped else ""
        self.status.set(f"定時任務已開始（{len(tasks)} 個{note}），閒置 {idle:g} 秒後執行。")
        self.save_tasks()
        self.worker = threading.Thread(target=self.schedule_loop,
                                       args=(stop, tasks, idle, self.key_method.get()), daemon=True)
        self.worker.start()

    def schedule_loop(self, stop, tasks, idle, key_method):
        now = time.perf_counter()
        queue_ = [[now, order, task] for order, task in enumerate(tasks)]  # [due, order, task]
        message = "定時任務已停止。"
        try:
            while not stop.is_set():
                queue_ = [item for item in queue_ if window_click.exists(item[2])]
                if not queue_:
                    message = "目標視窗都已關閉，定時任務停止。"
                    break
                now = time.perf_counter()
                due = [entry for entry in queue_ if entry[0] <= now]
                if not due:
                    soonest = min(entry[0] for entry in queue_)
                    self.wait_until(stop, min(soonest, now + 1), 0.2)
                    continue
                if not window_click.user_is_idle(idle):
                    stop.wait(0.2)
                    continue
                item = min(due, key=lambda entry: entry[1])  # list order is the priority
                task = item[2]
                batch = [item]
                if task.click:
                    batch = sorted((entry for entry in queue_
                                    if entry[2].click and entry[2].hwnd == task.hwnd
                                    and entry[0] <= now + BATCH_WINDOW_SECONDS), key=lambda entry: entry[1])
                try:
                    if task.click:
                        results = window_click.click_batch(
                            [window_click.Target(e[2].hwnd, *e[2].click, e[2].title) for e in batch],
                            lambda: send_mouse_event("左鍵", True), lambda: send_mouse_event("左鍵", False),
                            stop.is_set)
                    else:
                        self.replay_in_window(stop, task, key_method)
                        results = [None]
                except (OSError, ValueError) as exc:
                    results = [str(exc)] * len(batch)
                finished = time.perf_counter()
                for entry, error in zip(batch, results):
                    seconds = entry[2].minutes * 60
                    entry[0] = finished + (seconds if error is None else min(seconds, RETRY_SECONDS))
                if stop.is_set():
                    break
                errors = [error for error in results if error]
                result = f"已執行 {len(results) - len(errors)} 個"
                if errors:
                    result += f"，{len(errors)} 個未完成：{errors[0]}"
                next_due = min(entry[0] for entry in queue_) - time.perf_counter()
                clock = time.strftime("%H:%M:%S", time.localtime(time.time() + max(0, next_due)))
                self.post(self.show_schedule_status, stop,
                          f"{task.title[:20]}：{result}。下一個任務約 {clock}。")
        finally:
            self.post(self.finish_run, stop, message)

    def replay_in_window(self, stop, task, key_method):
        held_keys, held_buttons = set(), set()
        with window_click.visit(task.hwnd):
            presses = self.physical_presses
            start = time.perf_counter()
            try:
                for event in task.events:
                    if not self.wait_until(stop, start + event["t"], 0.02):
                        return
                    if self.physical_presses != presses:
                        raise OSError("偵測到你在操作鍵盤或滑鼠，回放中止")
                    kind = event["kind"]
                    if kind.startswith("mouse_"):
                        x, y = window_click.screen_point(task.hwnd, event["x"], event["y"])
                        if kind == "mouse_move":
                            send_mouse_move(x, y)
                        elif kind == "mouse_down":
                            window_click.require_on_top(task.hwnd, x, y)
                            send_mouse_move(x, y)
                            time.sleep(0.05)
                            held_buttons.add(event["button"])
                            send_mouse_event(event["button"], True)
                        else:
                            send_mouse_event(event["button"], False, x, y)
                            held_buttons.discard(event["button"])
                    elif kind == "key_down":
                        window_click.require_foreground(task.hwnd)
                        held_keys.add(event["vk"])
                        send_key_event(event["vk"], True, key_method)
                    else:
                        send_key_event(event["vk"], False, key_method)
                        held_keys.discard(event["vk"])
            finally:
                for vk in held_keys:
                    send_key_event(vk, False, key_method)
                for button in held_buttons:
                    send_mouse_event(button, False)

    def show_schedule_status(self, stop, text):
        if stop is self.stop_event and not stop.is_set():
            self.status.set(text)

    def on_input(self, when, kind, value, x, y):
        if kind == "key_down" and value in (VK_F6, VK_F7, VK_F8, VK_F9):
            if value == VK_F6:
                self.toggle_clicker()
            elif value == VK_F7:
                self.toggle_recording(when)
            elif value == VK_F9:
                self.toggle_schedule()
            else:
                self.toggle_playback()
            return
        if kind == "key_down" and value == VK_ESCAPE and self.pick_position:
            self.pick_position = False
            self.status.set("已取消選取座標。")
            return
        if kind == "mouse_down" and self.pick_position:
            self.pick_position = False
            if self.pick_for_schedule:
                self.set_schedule_target(x, y)
            else:
                self.set_picked_position(x, y)
            return
        if self.recording:
            self.record_input(when, kind, value, x, y)

    def record_input(self, when, kind, value, x, y):
        elapsed = max(0.0, when - self.started_at)
        if kind == "mouse_move":
            point = (x, y)
            if when - self.last_move_recorded < 0.015 or point == self.last_move_point:
                return
            self.last_move_recorded, self.last_move_point = when, point
        else:
            # Keep a release only if its press was recorded. This drops F6/F7/F8
            # releases and clicks on this tool's own windows.
            held = (kind.split("_")[0], value)
            if kind.endswith("_down"):
                if kind == "mouse_down" and is_own_window(x, y):
                    return
                self.held_in_recording.add(held)
                self.remember_window(kind, x, y)
            elif held in self.held_in_recording:
                self.held_in_recording.discard(held)
            else:
                return
        if kind.startswith("mouse_"):
            event = {"t": elapsed, "kind": kind, "x": x, "y": y}
            if kind != "mouse_move":
                event["button"] = value
        else:
            event = {"t": elapsed, "kind": kind, "vk": value, "name": key_name(value)}
        self.events.append(event)

    def toggle_recording(self, when=None):
        self.recording = not self.recording
        if self.recording:
            self.started_at = time.perf_counter() if when is None else when
            self.held_in_recording.clear()
            self.last_move_recorded = 0.0
            self.last_move_point = None
            if self.record_button is not None and self.record_button.winfo_exists():
                self.record_button.configure(text="停止錄製 (F7)")
            self.status.set("正在錄製鍵盤按鍵/長按及滑鼠移動/點擊/拖曳。F6～F9 不會被記錄。")
        else:
            if self.record_button is not None and self.record_button.winfo_exists():
                self.record_button.configure(text="開始錄製 (F7)")
            self.status.set(f"錄製完成，共 {len(self.events)} 個動作。")

    def refresh_events(self):
        """Rebuild the whole list (after opening, clearing or importing)."""
        self.listed_count = 0
        if self.event_list is not None and self.event_list.winfo_exists():
            self.event_list.delete(0, tk.END)
        self.append_new_events()

    def append_new_events(self):
        if self.event_list is None or not self.event_list.winfo_exists():
            return
        for event in self.events[self.listed_count:]:
            stamp = f"{event['t']:8.3f}s"
            if event["kind"].startswith("key_"):
                action = "按下" if event["kind"] == "key_down" else "放開"
                desc = f"鍵盤　{action} {event['name']}"
            elif event["kind"] != "mouse_move":
                action = "按下" if event["kind"] == "mouse_down" else "放開"
                desc = f"滑鼠　{action} {event['button']}　({event['x']}, {event['y']})"
            else:
                desc = f"滑鼠移動　({event['x']}, {event['y']})"
            self.event_list.insert(tk.END, f"{stamp}  {desc}")
        self.listed_count = len(self.events)

    def clear_recording(self):
        self.recording = False
        self.held_in_recording.clear()
        self.recording_window = None
        self.events.clear()
        if self.record_button is not None and self.record_button.winfo_exists():
            self.record_button.configure(text="開始錄製 (F7)")
        self.refresh_events()
        self.status.set("錄製已清除。")

    def play_recording(self):
        if self.run_mode is not None:
            return
        if not self.events:
            messagebox.showinfo("沒有錄製內容", "請先錄製一些滑鼠或鍵盤動作。")
            return
        try:
            loops = int(self.loop_count.get())
            if loops < 0:
                raise ValueError
        except ValueError:
            messagebox.showerror("輪數錯誤", "播放輪數請輸入 0 或正整數。")
            return
        stop = self.stop_event = threading.Event()
        self.run_mode = "playback"
        self.status.set("正在循環播放。按 F8 或 F6 可停止。")
        self.run_button.configure(text="停止播放 (F8)")
        if self.play_button is not None and self.play_button.winfo_exists():
            self.play_button.configure(text="停止播放 (F8)")
        snapshot = [dict(event) for event in self.events]
        key_method = self.key_method.get()
        self.worker = threading.Thread(target=self.play_loop, args=(stop, snapshot, loops, key_method), daemon=True)
        self.worker.start()

    def toggle_playback(self):
        if self.run_mode is None:
            self.play_recording()
        elif self.run_mode == "playback":
            self.stop_run()
            self.status.set("回放已停止。")

    def play_loop(self, stop, events, loops, key_method):
        loop_index = 0
        held_keys = set()
        held_buttons = set()
        message = "回放已停止。"
        try:
            while not stop.is_set() and (loops == 0 or loop_index < loops):
                start = time.perf_counter()
                for event in events:
                    if not self.wait_until(stop, start + event["t"], 0.02):
                        break
                    kind = event["kind"]
                    if kind == "mouse_move":
                        send_mouse_move(event["x"], event["y"])
                    elif kind in ("mouse_down", "mouse_up"):
                        down = kind == "mouse_down"
                        send_mouse_event(event["button"], down, event["x"], event["y"])
                        (held_buttons.add if down else held_buttons.discard)(event["button"])
                    else:
                        down = kind == "key_down"
                        send_key_event(event["vk"], down, key_method)
                        (held_keys.add if down else held_keys.discard)(event["vk"])
                else:
                    loop_index += 1
            if loops and loop_index >= loops:
                message = f"錄製播放完成，共 {loop_index} 輪。"
        except (OSError, ValueError) as exc:
            message = f"回放失敗：{exc}"
        finally:
            for vk in held_keys:
                send_key_event(vk, False, key_method)
            for button in held_buttons:
                send_mouse_event(button, False)
            self.post(self.finish_run, stop, message)

    def export_recording(self):
        path = filedialog.asksaveasfilename(defaultextension=".json", filetypes=(("JSON 檔案", "*.json"),))
        if path:
            with open(path, "w", encoding="utf-8") as file:
                json.dump({"version": 2, "events": self.events}, file, ensure_ascii=False, indent=2)
            self.status.set(f"已匯出 {len(self.events)} 個動作。")

    def import_recording(self):
        path = filedialog.askopenfilename(filetypes=(("JSON 檔案", "*.json"),))
        if not path:
            return
        try:
            with open(path, encoding="utf-8") as file:
                data = json.load(file)
            events = data["events"]
            if not isinstance(events, list) or any(not isinstance(e, dict) for e in events):
                raise ValueError("檔案的動作資料格式不正確。")
            if any(e.get("kind") in ("key", "mouse") for e in events):
                expanded = []
                for old in events:
                    if old.get("kind") == "key":
                        base = {"t": float(old["t"]), "kind": "key_down", "vk": int(old["vk"]),
                                "name": old.get("name", key_name(int(old["vk"]))) }
                        expanded.extend((base, {**base, "kind": "key_up"}))
                    elif old.get("kind") == "mouse":
                        base = {"t": float(old["t"]), "x": int(old["x"]), "y": int(old["y"]),
                                "button": old["button"]}
                        expanded.extend(({**base, "kind": "mouse_down"}, {**base, "kind": "mouse_up"}))
                    else:
                        expanded.append(old)
                events = expanded
            task_store.validate_events(events)
            self.events = events
            self.recording_window = None
            self.refresh_events()
            self.status.set(f"已匯入 {len(self.events)} 個動作。")
        except (OSError, ValueError, KeyError, TypeError, AttributeError, json.JSONDecodeError) as exc:
            messagebox.showerror("匯入失敗", str(exc))

    def close(self):
        if self.stop_event is not None:
            self.stop_event.set()
        if self.worker is not None and self.worker.is_alive():
            self.worker.join(timeout=1)
        self.run_mode = None
        self.recording = False
        self.pick_position = False
        self.save_tasks()
        self.root.after_cancel(self.poll_id)
        self.hook.stop()
        self.root.destroy()


if __name__ == "__main__":
    enable_dpi_awareness()
    app_root = tk.Tk()
    AutoClickerApp(app_root)
    app_root.mainloop()
