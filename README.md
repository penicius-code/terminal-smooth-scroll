# Terminal Smooth Scroll

Smooth, hands-free scrolling for Windows Terminal (PowerShell or any shell running in it). One Python file, no packages, no admin rights.
Version 1.0.0 | Windows 10/11, Python 3, Windows Terminal | Status: built and used on the author's PC (2026-11-13); the automated gesture check was run there, but no pass / fail result was written down

## The problem

The mouse wheel moves Windows Terminal three rows per notch, so long output jumps instead of scrolling. There is no autoscroll and no way to let the text glide past while you read.

## Why it cannot be pixel-smooth

Windows Terminal moves its view by whole rows only. Animated pixel scrolling is [microsoft/terminal issue #1400](https://github.com/microsoft/terminal/issues/1400), open since 2019. So the best a tool can do is step single rows at a perfectly even rate with easing, which is what this script does.

## Gestures

Only when a Windows Terminal window is in front or under the pointer. All other windows are untouched.

| Gesture | Effect |
|---|---|
| Mouse wheel | each notch is spread over 160 ms with an ease-out tail; notches add up into momentum instead of 3-row jumps |
| Ctrl + middle-click | browser-style autoscroll: the click is the anchor, move the mouse above or below it to glide up or down, further = faster; any click or Esc stops |
| Ctrl+Alt + Down / Up | scroll while held, accelerating from 5 to 60 rows/s over 2 s |
| Ctrl+Alt + PgDn / PgUp | hands-free glide on / off (12 rows/s by default); the same key, Esc, any other key or a click stops; the opposite key reverses |
| Ctrl+Alt + `+` / `-` | glide speed faster / slower (remembered in `state.json` next to the script) |

Keyboard gestures need the pointer inside the Terminal window, because wheel input goes to the window under the pointer. If it is elsewhere, the script moves it in for the duration and puts it back afterwards.

## How it works

- Low-level keyboard and mouse hooks (`WH_KEYBOARD_LL`, `WH_MOUSE_LL`) watch for the gestures and swallow them only when the target window class (`CASCADIA_HOSTING_WINDOW_CLASS`) is involved.
- A 200 Hz engine thread turns the active gesture into fractional wheel units (40 units = 1 row at the system's 3 lines per notch) and sends them with `SendInput`, tagged so the hooks ignore the script's own events.
- Terminal adds up the fractions and redraws each time a whole row is reached, which gives evenly timed single-row steps.

```text
terminal-smooth-scroll.py   the script; the CONFIG block at the top holds speeds, animation time, deadzone, window classes
start.cmd                   runs it hidden (pythonw); safe to run twice
stop.cmd                    stops every running copy
startup-install.cmd         adds a shortcut to your Startup folder so it runs at logon
startup-uninstall.cmd       removes that shortcut
test-smooth.py              automated check (see Status)
```

## Requirements

| Requirement | Version | Link |
|---|---|---|
| Windows | 10 or 11 | |
| Python | 3 (3.11 was used); no packages for the script itself | [python.org](https://www.python.org/downloads/) |
| Windows Terminal | 1.25 was used | [Microsoft Store / GitHub](https://github.com/microsoft/terminal) |
| Pillow | only for `test-smooth.py` | `pip install pillow` |

**Terminal setting required:** `"experimental.scrollToZoom": false` in Windows Terminal's `settings.json`. The script sends wheel events while Ctrl is physically held, and Terminal would otherwise treat Ctrl + wheel as font zoom. Zoom still works with Ctrl + `=`, Ctrl + `-` and Ctrl + `0`.

## Install

1. Install Python 3 and set `"experimental.scrollToZoom": false` in Windows Terminal's settings.
2. Download this repository and keep the files together in one folder.
3. Run `start.cmd`. Optional: run `startup-install.cmd` so it starts at logon.

## Uninstall / roll back

1. Run `stop.cmd`.
2. If you used it, run `startup-uninstall.cmd`.
3. Delete the folder. Nothing else is changed on the system; set `scrollToZoom` back if you want Ctrl + wheel zoom again.

## Configuration

Edit the `CONFIG` block at the top of `terminal-smooth-scroll.py`:

| Key | Default | Meaning |
|---|---|---|
| `wheel_anim_ms` | 160 | time over which one wheel notch is spread |
| `mouse_deadzone_px` | 10 | no movement inside this radius around the autoscroll anchor |
| `mouse_rows_per_px` | 0.35 | autoscroll rows per second gained per pixel beyond the deadzone |
| `mouse_max_rows_per_s` | 120 | autoscroll top speed |
| `hold_start_rows_per_s`, `hold_max_rows_per_s`, `hold_ramp_s` | 5, 60, 2.0 | Ctrl+Alt + arrow hold |
| `glide_rows_per_s` | 12 | default glide speed (`+` / `-` change it) |
| `release_decay_ms` | 180 | momentum tail after a hold or glide stops |
| `target_classes` | `CASCADIA_HOSTING_WINDOW_CLASS` | window classes that count as the terminal |

## Status

| What | Result |
|---|---|
| Use | Built and used on the author's PC, 2026-11-13. Tested, not extensively. |
| Automated check | `test-smooth.py` starts the script, opens a throw-away Terminal window with 2,000 lines, simulates a wheel notch, a Ctrl+Alt+PgUp glide with Esc, and a Ctrl + middle-click autoscroll, and compares screenshots. It needs a desktop session (leave mouse and keyboard alone for about 12 s), so it does not run in CI. It was run on the author's PC (its screenshots exist); no pass / fail result was written down. |
| CI | Python syntax and undefined-name check (ruff). |

## Known issues

- Rows, not pixels: see "Why it cannot be pixel-smooth".
- While the script runs, Ctrl + wheel does not zoom (the required setting above).
- Only Windows Terminal is targeted. Other terminals need their window class in `target_classes`, and the row stepping depends on how they handle fractional wheel input.

## Changelog

See [CHANGELOG.md](CHANGELOG.md).

## Credits and licence

MIT, see [LICENSE](LICENSE).

Built with AI assistance (Claude); designed, tested and maintained by me.
