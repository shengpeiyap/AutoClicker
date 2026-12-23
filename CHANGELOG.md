# Changelog

## 1.2.0 — 2026-12-23

- The scheduled task list is now saved and reloaded on the next launch, without starting by itself.
- Tasks reconnect only to a certain window match, and can be reconnected by hand.
- Added task import/export for moving the list to another computer.
- Linked the Android version in the README.

## 1.1.0 — 2026-12-22

- Added scheduled tasks: click buttons or replay a recording in chosen windows on a timer, once the user is idle, then restore focus and cursor (F9).
- Tasks can be reordered by priority; due clicks in one window share a single switch.
- Added a click-through status badge and start/stop tones.
- Starting by button at the current cursor position now counts down 3 seconds.
- Fixed the UI slowing down during long recordings, stray release events in recordings, two runs overlapping after a quick restart, silent hook installation failure, and keys staying held when closing during playback.
- Fixed the broken build command in README.

## 1.0.2 — 2026-10-27

- Applied the bundled mouse icon to the main and recording windows at runtime, in addition to the executable file icon.

## 1.0.1 — 2026-10-27

- Added an always-on-top option for the main window.
- Minimized the main window before keyboard automation so simulated keys go to the previously active application.
- Increased the recording panel size and split its controls across two rows.
- Added virtual-key and scan-code selection for recorded playback.
- Documented the unsigned Windows build warning.

## 1.0.0 — 2026-10-26

- Initial public release.
- Timed mouse clicks and repeated keyboard input with configurable intervals and run counts.
- Screen coordinate picker with DPI-aware coordinates.
- Keyboard input supports virtual-key and scan-code modes.
- Records mouse movement, clicks, drags, key presses, releases, and hold durations.
- Looped playback, JSON import/export, compact main window, and separate recording panel.
