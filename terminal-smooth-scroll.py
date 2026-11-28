#!/usr/bin/env python3
"""
terminal-smooth-scroll.py  -  smooth, hands-free scrolling for Windows Terminal
(PowerShell, Claude Code, any shell running in it). Plain Python 3, no packages.

Windows Terminal can only move the view by whole rows, so "smooth" here means
rows are stepped at a perfectly even rate with easing, instead of 3-row jumps.

What it does while a Windows Terminal window is in front / under the cursor:

  Mouse wheel          every notch is spread over WHEEL_ANIM_MS with an ease-out
                       tail; notches add up (momentum) instead of jumping 3 rows.
  Ctrl + Middle-click  browser-style autoscroll: the click point becomes the
                       anchor, move the mouse above/below it to glide up/down,
                       further = faster. Any click or Esc stops it.
  Ctrl+Alt + Down/Up   scroll while held; starts slow and accelerates.
  Ctrl+Alt + PgDn/PgUp hands-free glide, toggle on/off; press again, Esc or a
                       mouse click stops it; the opposite key reverses.
  Ctrl+Alt + '+' / '-' glide speed faster / slower (remembered in state.json).

All other windows are untouched. Run it with pythonw.exe (see start.cmd) and
stop it with stop.cmd. Edit the CONFIG block to taste.
"""
import ctypes
import ctypes.wintypes as w
import json
import math
import os
import sys
import threading
import time

# ----------------------------------------------------------------- CONFIG --
CONFIG = {
    # window classes that count as "the terminal" (Windows Terminal)
    "target_classes": ["CASCADIA_HOSTING_WINDOW_CLASS"],

    # wheel smoothing
    "wheel_smoothing": True,
    "wheel_anim_ms": 160,        # time over which one notch is spread (ease-out)

    # Ctrl + middle-click autoscroll
    "mouse_autoscroll": True,
    "mouse_deadzone_px": 10,     # no movement inside this radius around the anchor
    "mouse_rows_per_px": 0.35,   # rows per second gained per pixel beyond the deadzone
    "mouse_max_rows_per_s": 120,

    # Ctrl+Alt + arrow hold
    "hold_start_rows_per_s": 5,
    "hold_max_rows_per_s": 60,
    "hold_ramp_s": 2.0,          # seconds from start speed to max speed

    # Ctrl+Alt + PgUp/PgDn glide
    "glide_rows_per_s": 12,      # default; '+'/'-' change it and state.json remembers
    "glide_speed_step": 1.4,
    "glide_min_rows_per_s": 2,
    "glide_max_rows_per_s": 120,

    # feel
    "release_decay_ms": 180,     # momentum tail after a hold/glide stops
    "tick_hz": 200,              # engine rate; rows are emitted as fractional wheel units
}

# virtual keys for the keyboard gestures (Ctrl+Alt is required for all)
VK_DOWN, VK_UP, VK_NEXT, VK_PRIOR = 0x28, 0x26, 0x22, 0x21
VK_OEM_PLUS, VK_OEM_MINUS, VK_ADD, VK_SUBTRACT, VK_ESCAPE = 0xBB, 0xBD, 0x6B, 0x6D, 0x1B
VK_CONTROL, VK_MENU, VK_SHIFT, VK_LWIN, VK_RWIN = 0x11, 0x12, 0x10, 0x5B, 0x5C

# --------------------------------------------------------------- Win32 ------
user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
winmm = ctypes.WinDLL("winmm")

LRESULT = ctypes.c_ssize_t
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, w.WPARAM, w.LPARAM)

user32.SetWindowsHookExW.restype = ctypes.c_void_p
user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, ctypes.c_void_p, w.DWORD]
user32.CallNextHookEx.restype = LRESULT
user32.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, w.WPARAM, w.LPARAM]
user32.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]
user32.GetForegroundWindow.restype = ctypes.c_void_p
user32.WindowFromPoint.restype = ctypes.c_void_p
user32.WindowFromPoint.argtypes = [w.POINT]
user32.GetAncestor.restype = ctypes.c_void_p
user32.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
user32.GetClassNameW.argtypes = [ctypes.c_void_p, w.LPWSTR, ctypes.c_int]
user32.GetClientRect.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
user32.ClientToScreen.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.GetMessageW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint]
user32.PostThreadMessageW.argtypes = [w.DWORD, ctypes.c_uint, w.WPARAM, w.LPARAM]
user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
kernel32.GetModuleHandleW.restype = ctypes.c_void_p
kernel32.GetModuleHandleW.argtypes = [w.LPCWSTR]
kernel32.CreateMutexW.restype = ctypes.c_void_p
kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, w.BOOL, w.LPCWSTR]

WH_KEYBOARD_LL, WH_MOUSE_LL = 13, 14
WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP = 0x100, 0x101, 0x104, 0x105
WM_MOUSEWHEEL, WM_MOUSEHWHEEL = 0x20A, 0x20E
WM_LBUTTONDOWN, WM_LBUTTONUP = 0x201, 0x202
WM_RBUTTONDOWN, WM_RBUTTONUP = 0x204, 0x205
WM_MBUTTONDOWN, WM_MBUTTONUP = 0x207, 0x208
WM_XBUTTONDOWN, WM_XBUTTONUP = 0x20B, 0x20C
BUTTON_DOWNS = {WM_LBUTTONDOWN: WM_LBUTTONUP, WM_RBUTTONDOWN: WM_RBUTTONUP,
                WM_MBUTTONDOWN: WM_MBUTTONUP, WM_XBUTTONDOWN: WM_XBUTTONUP}
GA_ROOT = 2
MOUSEEVENTF_WHEEL = 0x0800
OWN_TAG = 0x53534352  # 'SSCR' - marks wheel input sent by this script


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("vkCode", w.DWORD), ("scanCode", w.DWORD), ("flags", w.DWORD),
                ("time", w.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("pt", w.POINT), ("mouseData", w.DWORD), ("flags", w.DWORD),
                ("time", w.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", w.LONG), ("dy", w.LONG), ("mouseData", w.DWORD), ("dwFlags", w.DWORD),
                ("time", w.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class INPUT(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [("mi", MOUSEINPUT), ("pad", ctypes.c_byte * 32)]
    _anonymous_ = ("u",)
    _fields_ = [("type", w.DWORD), ("u", _U)]


class RECT(ctypes.Structure):
    _fields_ = [("left", w.LONG), ("top", w.LONG), ("right", w.LONG), ("bottom", w.LONG)]


def key_down(vk):
    return (user32.GetAsyncKeyState(vk) & 0x8000) != 0


def window_class(hwnd):
    if not hwnd:
        return ""
    buf = ctypes.create_unicode_buffer(128)
    user32.GetClassNameW(hwnd, buf, 128)
    return buf.value


def is_target(hwnd):
    return window_class(hwnd) in CONFIG["target_classes"]


def root_under_point(x, y):
    hwnd = user32.WindowFromPoint(w.POINT(x, y))
    return user32.GetAncestor(hwnd, GA_ROOT) if hwnd else None


def client_rect_screen(hwnd):
    rc = RECT()
    user32.GetClientRect(hwnd, ctypes.byref(rc))
    pt = w.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(pt))
    return pt.x, pt.y, pt.x + rc.right, pt.y + rc.bottom


def cursor_pos():
    pt = w.POINT()
    user32.GetCursorPos(ctypes.byref(pt))
    return pt.x, pt.y


def wheel_units_per_row():
    lines = w.UINT(3)
    user32.SystemParametersInfoW(0x0068, 0, ctypes.byref(lines), 0)  # SPI_GETWHEELSCROLLLINES
    n = lines.value if 0 < lines.value < 100 else 3
    return 120.0 / n


def send_wheel(units):
    """units: signed int, +120 = one notch up (view moves to older lines)."""
    if units == 0:
        return
    inp = INPUT()
    inp.type = 0
    inp.mi = MOUSEINPUT(0, 0, ctypes.c_uint32(units & 0xFFFFFFFF).value, MOUSEEVENTF_WHEEL, 0, OWN_TAG)
    user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


# --------------------------------------------------------------- state ------
STATE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "state.json")


class Engine:
    """Turns the active gestures into an evenly paced stream of wheel units."""

    def __init__(self):
        self.lock = threading.Lock()
        self.units_per_row = wheel_units_per_row()
        self.glide_speed = CONFIG["glide_rows_per_s"]
        try:
            with open(STATE_FILE, encoding="utf-8") as f:
                self.glide_speed = float(json.load(f).get("glide_rows_per_s", self.glide_speed))
        except Exception:
            pass
        # sources (rows per second; + = up / older lines, - = down / newer lines)
        self.hold_dir = 0            # -1 / 0 / +1
        self.hold_since = 0.0
        self.glide_dir = 0
        self.mouse_anchor = None     # (x, y) while Ctrl+middle autoscroll is on
        self.mouse_swallow_up = None # button-up message to swallow after a stop click
        # wheel animation: remaining units, eased out
        self.anim_remaining = 0.0
        # momentum after a stop
        self.tail_rows_per_s = 0.0
        self.last_rows_per_s = 0.0
        self.acc_units = 0.0
        self.saved_cursor = None     # cursor position to restore after a keyboard gesture
        self.stop = threading.Event()

    # ---- gesture control (called from the hook thread) ----
    def active(self):
        return self.hold_dir or self.glide_dir or self.mouse_anchor is not None

    def save_speed(self):
        try:
            with open(STATE_FILE, "w", encoding="utf-8") as f:
                json.dump({"glide_rows_per_s": self.glide_speed}, f)
        except Exception:
            pass

    def ensure_cursor_in(self, hwnd):
        """Wheel input goes to the window under the cursor: nudge it inside."""
        l, t, r, b = client_rect_screen(hwnd)
        x, y = cursor_pos()
        if l <= x < r and t <= y < b:
            return
        if self.saved_cursor is None:
            self.saved_cursor = (x, y)
        nx = min(max(x, l + 24), r - 24)
        ny = min(max(y, t + 60), b - 24)
        user32.SetCursorPos(nx, ny)

    def restore_cursor(self):
        if self.saved_cursor is not None and not self.active():
            user32.SetCursorPos(*self.saved_cursor)
            self.saved_cursor = None

    def stop_all(self, keep_tail=True):
        with self.lock:
            self.hold_dir = 0
            self.glide_dir = 0
            self.mouse_anchor = None
            self.anim_remaining = 0.0
            if keep_tail:
                self.tail_rows_per_s = self.last_rows_per_s
            else:
                self.tail_rows_per_s = 0.0
        self.restore_cursor()

    # ---- engine loop ----
    def run(self):
        winmm.timeBeginPeriod(1)
        dt_target = 1.0 / CONFIG["tick_hz"]
        last = time.perf_counter()
        decay_tau = CONFIG["release_decay_ms"] / 1000.0 / 3.0
        anim_tau = CONFIG["wheel_anim_ms"] / 1000.0 / 3.0
        while not self.stop.is_set():
            time.sleep(dt_target)
            now = time.perf_counter()
            dt = min(now - last, 0.05)
            last = now
            units = 0.0
            # safety: wheel input lands under the cursor, so never keep going
            # once the cursor is no longer over a terminal window
            if self.active() and not is_target(root_under_point(*cursor_pos())):
                self.stop_all(keep_tail=False)
            with self.lock:
                rows_per_s = 0.0
                if self.hold_dir:
                    frac = min(1.0, (now - self.hold_since) / CONFIG["hold_ramp_s"])
                    s0, s1 = CONFIG["hold_start_rows_per_s"], CONFIG["hold_max_rows_per_s"]
                    rows_per_s += self.hold_dir * (s0 * (s1 / s0) ** frac)   # exponential ramp
                if self.glide_dir:
                    rows_per_s += self.glide_dir * self.glide_speed
                if self.mouse_anchor is not None:
                    _, ay = self.mouse_anchor
                    _, cy = cursor_pos()
                    d = ay - cy  # cursor above the anchor -> positive -> scroll up
                    dz = CONFIG["mouse_deadzone_px"]
                    if abs(d) > dz:
                        v = (abs(d) - dz) * CONFIG["mouse_rows_per_px"]
                        v = min(v, CONFIG["mouse_max_rows_per_s"])
                        rows_per_s += math.copysign(v, d)
                if rows_per_s:
                    self.last_rows_per_s = rows_per_s
                    self.tail_rows_per_s = 0.0
                elif self.tail_rows_per_s:
                    self.tail_rows_per_s *= math.exp(-dt / decay_tau)
                    if abs(self.tail_rows_per_s) < 0.5:
                        self.tail_rows_per_s = 0.0
                    rows_per_s = self.tail_rows_per_s
                    self.last_rows_per_s = 0.0
                units += rows_per_s * dt * self.units_per_row
                if self.anim_remaining:
                    step = self.anim_remaining * (1.0 - math.exp(-dt / anim_tau))
                    if abs(self.anim_remaining - step) < 1.0:
                        step = self.anim_remaining
                    self.anim_remaining -= step
                    units += step
                self.acc_units += units
                whole = int(self.acc_units)
                self.acc_units -= whole
            if whole:
                send_wheel(whole)
        winmm.timeEndPeriod(1)


engine = Engine()

# --------------------------------------------------------------- hooks ------
def keyboard_hook(nCode, wParam, lParam):
    if nCode < 0:
        return user32.CallNextHookEx(None, nCode, wParam, lParam)
    kb = ctypes.cast(lParam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
    vk = kb.vkCode
    down = wParam in (WM_KEYDOWN, WM_SYSKEYDOWN)
    fg = user32.GetForegroundWindow()
    target = is_target(fg)

    # Esc stops everything (swallowed only while something is active)
    if vk == VK_ESCAPE and down and engine.active():
        engine.stop_all(keep_tail=False)
        return 1

    # an active arrow hold owns its arrow key until it is released, even when
    # Ctrl/Alt were let go first (otherwise the release would leak to the shell
    # and the scroll would never stop)
    if vk in (VK_DOWN, VK_UP) and engine.hold_dir == (-1 if vk == VK_DOWN else 1):
        if not down:
            with engine.lock:
                engine.hold_dir = 0
                engine.tail_rows_per_s = engine.last_rows_per_s
            engine.restore_cursor()
        return 1

    ctrl_alt = key_down(VK_CONTROL) and key_down(VK_MENU) and not key_down(VK_SHIFT)
    if target and ctrl_alt:
        if vk in (VK_DOWN, VK_UP):
            d = -1 if vk == VK_DOWN else 1
            with engine.lock:
                if down:
                    if engine.hold_dir != d:
                        engine.hold_dir = d
                        engine.hold_since = time.perf_counter()
                    engine.glide_dir = 0
                else:
                    engine.hold_dir = 0
                    engine.tail_rows_per_s = engine.last_rows_per_s
            if down:
                engine.ensure_cursor_in(fg)
            else:
                engine.restore_cursor()
            return 1
        if vk in (VK_NEXT, VK_PRIOR):
            if down:
                d = -1 if vk == VK_NEXT else 1
                with engine.lock:
                    engine.glide_dir = 0 if engine.glide_dir == d else d
                    engine.hold_dir = 0
                    if not engine.glide_dir:
                        engine.tail_rows_per_s = engine.last_rows_per_s
                if engine.glide_dir:
                    engine.ensure_cursor_in(fg)
                else:
                    engine.restore_cursor()
            return 1
        if vk in (VK_OEM_PLUS, VK_ADD, VK_OEM_MINUS, VK_SUBTRACT):
            if down:
                step = CONFIG["glide_speed_step"]
                with engine.lock:
                    if vk in (VK_OEM_PLUS, VK_ADD):
                        engine.glide_speed = min(CONFIG["glide_max_rows_per_s"], engine.glide_speed * step)
                    else:
                        engine.glide_speed = max(CONFIG["glide_min_rows_per_s"], engine.glide_speed / step)
                engine.save_speed()
            return 1

    # any other real key press ends a hands-free glide; gesture keys pressed
    # without modifiers are swallowed, everything else goes through to the shell
    if down and engine.glide_dir and vk not in (VK_CONTROL, VK_MENU, VK_SHIFT, VK_LWIN, VK_RWIN,
                                                 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5):
        engine.stop_all(keep_tail=False)
        if vk in (VK_NEXT, VK_PRIOR, VK_DOWN, VK_UP):
            return 1
    return user32.CallNextHookEx(None, nCode, wParam, lParam)


def mouse_hook(nCode, wParam, lParam):
    if nCode < 0:
        return user32.CallNextHookEx(None, nCode, wParam, lParam)
    ms = ctypes.cast(lParam, ctypes.POINTER(MSLLHOOKSTRUCT)).contents
    if ms.dwExtraInfo == OWN_TAG:
        return user32.CallNextHookEx(None, nCode, wParam, lParam)

    if wParam == WM_MOUSEWHEEL and CONFIG["wheel_smoothing"]:
        if engine.mouse_anchor is None and is_target(root_under_point(ms.pt.x, ms.pt.y)):
            delta = ctypes.c_int16((ms.mouseData >> 16) & 0xFFFF).value
            with engine.lock:
                engine.anim_remaining += delta
            return 1
        return user32.CallNextHookEx(None, nCode, wParam, lParam)

    if wParam in BUTTON_DOWNS:
        # a click while something is active stops it
        if engine.active():
            if engine.mouse_anchor is not None:
                engine.mouse_swallow_up = BUTTON_DOWNS[wParam]
                engine.stop_all(keep_tail=False)
                return 1           # the stop-click is swallowed (browser behaviour)
            engine.stop_all(keep_tail=False)
            return user32.CallNextHookEx(None, nCode, wParam, lParam)
        # Ctrl + middle-click over the terminal starts autoscroll
        if (wParam == WM_MBUTTONDOWN and CONFIG["mouse_autoscroll"] and key_down(VK_CONTROL)
                and is_target(root_under_point(ms.pt.x, ms.pt.y))):
            with engine.lock:
                engine.mouse_anchor = (ms.pt.x, ms.pt.y)
                engine.hold_dir = 0
                engine.glide_dir = 0
            engine.mouse_swallow_up = WM_MBUTTONUP
            return 1
        return user32.CallNextHookEx(None, nCode, wParam, lParam)

    if wParam in BUTTON_DOWNS.values() and engine.mouse_swallow_up == wParam:
        engine.mouse_swallow_up = None
        return 1

    return user32.CallNextHookEx(None, nCode, wParam, lParam)


def hook_thread():
    kb_proc = HOOKPROC(keyboard_hook)
    ms_proc = HOOKPROC(mouse_hook)
    hmod = kernel32.GetModuleHandleW(None)
    hk = user32.SetWindowsHookExW(WH_KEYBOARD_LL, kb_proc, hmod, 0)
    hm = user32.SetWindowsHookExW(WH_MOUSE_LL, ms_proc, hmod, 0)
    if not hk or not hm:
        sys.stderr.write("hook install failed: %d\n" % ctypes.get_last_error())
        os._exit(2)
    msg = w.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        user32.TranslateMessage(ctypes.byref(msg))
        user32.DispatchMessageW(ctypes.byref(msg))
    user32.UnhookWindowsHookEx(hk)
    user32.UnhookWindowsHookEx(hm)


def main():
    user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    kernel32.CreateMutexW(None, False, "Local\\terminal-smooth-scroll")
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        sys.stderr.write("terminal-smooth-scroll is already running\n")
        return 1
    t = threading.Thread(target=hook_thread, daemon=True)
    t.start()
    try:
        engine.run()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
