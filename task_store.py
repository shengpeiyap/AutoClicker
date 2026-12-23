"""Scheduled tasks and how they are kept between launches."""

from __future__ import annotations

import json
import os
from typing import NamedTuple

EVENT_KINDS = ("key_down", "key_up", "mouse_move", "mouse_down", "mouse_up")
BUTTONS = ("左鍵", "右鍵", "中鍵")


class Task(NamedTuple):
    """One scheduled job: click a button, or replay a recording, in a window."""
    hwnd: int  # 0 while not connected to a window
    title: str
    minutes: float
    click: tuple[int, int] | None = None  # client coordinates
    events: tuple = ()  # recorded events with client coordinates
    exe: str = ""  # program name, window class and client size identify
    cls: str = ""  # the same window again after a restart
    size: tuple[int, int] = (0, 0)
    problem: str = ""  # why it is not connected

    def label(self) -> str:
        what = (f"點擊 ({self.click[0]}, {self.click[1]})" if self.click
                else f"回放 {len(self.events)} 個動作")
        state = "" if self.hwnd else f"【未連接：{self.problem}】"
        return f"{state}每 {self.minutes:g} 分鐘　{what}　—　{self.title[:40]}"


def default_path() -> str:
    return os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "AutoClicker", "tasks.json")


def validate_events(events) -> list[dict]:
    """Check recorded events from a file, converting numbers in place."""
    if not isinstance(events, list) or any(not isinstance(e, dict) for e in events):
        raise ValueError("檔案的動作資料格式不正確。")
    for e in events:
        if not isinstance(e.get("t"), (int, float)) or not 0 <= e["t"] < float("inf"):
            raise ValueError("檔案的動作時間格式不正確。")
        if e.get("kind") not in EVENT_KINDS:
            raise ValueError("檔案含未知動作類型。")
        if e["kind"].startswith("key_"):
            e["vk"] = int(e["vk"])
            if not 0 <= e["vk"] <= 255:
                raise ValueError("檔案含無效按鍵。")
            e.setdefault("name", f"VK {e['vk']:02X}")
            continue
        if "x" not in e or "y" not in e:
            raise ValueError("檔案含無效滑鼠座標。")
        e["x"], e["y"] = int(e["x"]), int(e["y"])
        if e["kind"] != "mouse_move" and e.get("button") not in BUTTONS:
            raise ValueError("檔案含無效滑鼠按鍵。")
    return events


def save(path: str, tasks: list[Task], settings: dict) -> None:
    """Write atomically, so a crash cannot leave a half-written file."""
    data = {"version": 1, "settings": settings,
            "tasks": [{key: value for key, value in task._asdict().items() if key not in ("hwnd", "problem")}
                      for task in tasks]}
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temporary = path + ".tmp"
    with open(temporary, "w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False)
    os.replace(temporary, path)


def load(path: str) -> tuple[list[Task], dict]:
    """Saved tasks, all unconnected. Raises OSError or ValueError."""
    if not os.path.exists(path):
        return [], {}
    with open(path, encoding="utf-8") as file:
        data = json.load(file)
    try:
        tasks = []
        for item in data["tasks"]:
            minutes = float(item["minutes"])
            if not 0.1 <= minutes <= 1440:
                raise ValueError("任務間隔超出範圍。")
            click = None if item["click"] is None else (int(item["click"][0]), int(item["click"][1]))
            events = tuple(validate_events(item["events"]))
            if click is None and not events:
                raise ValueError("任務沒有任何動作。")
            tasks.append(Task(0, str(item["title"]), minutes, click, events, str(item["exe"]),
                              str(item["cls"]), (int(item["size"][0]), int(item["size"][1]))))
        return tasks, dict(data["settings"])
    except (KeyError, TypeError, IndexError, AttributeError, OverflowError) as exc:
        raise ValueError(f"任務清單格式不正確：{exc!r}") from exc
