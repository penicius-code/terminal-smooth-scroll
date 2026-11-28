# Automated check for terminal-smooth-scroll.py: starts the script, opens a
# throw-away Windows Terminal window with 2000 lines and simulates the three
# gestures (wheel notch, Ctrl+Alt+PgUp glide + Esc, Ctrl+middle-click autoscroll
# + click). Leave the mouse and keyboard alone while it runs (~12 s).
import ctypes, ctypes.wintypes as w, subprocess, sys, time, os
from PIL import ImageGrab, ImageChops

HERE = os.path.dirname(os.path.abspath(__file__))
user32 = ctypes.windll.user32
user32.FindWindowW.restype = ctypes.c_void_p
user32.FindWindowW.argtypes = [w.LPCWSTR, w.LPCWSTR]
user32.SetForegroundWindow.argtypes = [ctypes.c_void_p]
user32.GetClientRect.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
user32.ClientToScreen.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
user32.PostMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))

MOUSEEVENTF_MOVE, MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP = 0x0001, 0x0002, 0x0004
MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP, MOUSEEVENTF_WHEEL = 0x0020, 0x0040, 0x0800
KEYEVENTF_KEYUP = 0x0002
VK_CONTROL, VK_MENU, VK_PRIOR, VK_ESCAPE = 0x11, 0x12, 0x21, 0x1B

class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", w.LONG), ("dy", w.LONG), ("mouseData", w.DWORD), ("dwFlags", w.DWORD), ("time", w.DWORD), ("dwExtraInfo", ctypes.c_void_p)]
class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", w.WORD), ("wScan", w.WORD), ("dwFlags", w.DWORD), ("time", w.DWORD), ("dwExtraInfo", ctypes.c_void_p)]
class _U(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]
class INPUT(ctypes.Structure):
    _fields_ = [("type", w.DWORD), ("u", _U)]
def send(*inputs):
    arr = (INPUT * len(inputs))(*inputs)
    if user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT)) != len(inputs): raise RuntimeError("SendInput failed")
def mouse(flags, data=0):
    i = INPUT(); i.type = 0; i.u.mi = MOUSEINPUT(0, 0, data, flags, 0, None); return i
def key(vk, up=False):
    i = INPUT(); i.type = 1; i.u.ki = KEYBDINPUT(vk, 0, KEYEVENTF_KEYUP if up else 0, 0, None); return i
def move_to(x, y):
    user32.SetCursorPos(int(x), int(y)); send(mouse(MOUSEEVENTF_MOVE, 0))
class RECT(ctypes.Structure):
    _fields_ = [("l", w.LONG), ("t", w.LONG), ("r", w.LONG), ("b", w.LONG)]
def client_rect_screen(hwnd):
    rc = RECT(); user32.GetClientRect(hwnd, ctypes.byref(rc))
    pt = w.POINT(0, 0); user32.ClientToScreen(hwnd, ctypes.byref(pt))
    return (pt.x, pt.y, pt.x + rc.r, pt.y + rc.b)
def grab(box):
    l, t, r, b = box; h = b - t
    return ImageGrab.grab(bbox=(l + 4, t + 50, r - 4, t + int(h * 0.85)), all_screens=True)
def differs(a, b):
    # compare only bright text pixels: the terminal window is translucent and
    # whatever changes behind it must not count as scrolling
    # (only the left column with the "LINE n" text is looked at)
    box = (0, 0, 150, a.height)
    ta = a.crop(box).convert("L").point(lambda p: 255 if p > 150 else 0)
    tb = b.crop(box).convert("L").point(lambda p: 255 if p > 150 else 0)
    changed = sum(1 for v in ImageChops.difference(ta, tb).getdata() if v)
    return changed > 800   # same view ~300 px of antialiasing noise, 1 row ~650, 3 rows ~1900

import tkinter
backdrop = tkinter.Tk()
backdrop.overrideredirect(True)
backdrop.configure(bg="black")
backdrop.geometry("%dx%d+%d+%d" % (user32.GetSystemMetrics(78), user32.GetSystemMetrics(79),
                                   user32.GetSystemMetrics(76), user32.GetSystemMetrics(77)))
backdrop.update()
def wait(seconds):
    end = time.perf_counter() + seconds
    while time.perf_counter() < end:
        backdrop.update()
        time.sleep(0.02)

proc = subprocess.Popen([sys.executable, "-I", os.path.join(HERE, "terminal-smooth-scroll.py")],
                        stderr=subprocess.PIPE, text=True)
wait(1.0)
if proc.poll() is not None:
    print("FAIL: script exited early:", proc.stderr.read()); sys.exit(2)

title = "SMOOTH-TEST-%d" % os.getpid()
subprocess.Popen(["wt.exe", "-w", "new", "nt", "--title", title, "--suppressApplicationTitle",
                  "cmd", "/k", "for /L %i in (1,1,2000) do @echo LINE %i"])
hwnd = 0
for _ in range(60):
    hwnd = user32.FindWindowW(None, title)
    if hwnd: break
    wait(0.25)
if not hwnd:
    proc.terminate(); print("FAIL: window not found"); sys.exit(2)
wait(4.0)
user32.SetForegroundWindow(hwnd); wait(0.5)
box = client_rect_screen(hwnd)
cx, cy = (box[0] + box[2]) // 2, (box[1] + box[3]) // 2
move_to(cx, cy); wait(0.3)
results = {}
shots = {}

# 1. one physical-style wheel notch up -> smoothed over ~160 ms, 3 rows in the end
base = grab(box)
send(mouse(MOUSEEVENTF_WHEEL, 120)); wait(0.6)
a = grab(box)
results["wheel notch scrolled"] = differs(base, a)
shots["wheel"] = a

# 2. Ctrl+Alt+PgUp glide (modifiers stay held for a second, as a person does), then Esc
send(key(VK_CONTROL), key(VK_MENU)); wait(0.05)
send(key(VK_PRIOR)); send(key(VK_PRIOR, up=True))
wait(1.0); g1 = grab(box)
send(key(VK_MENU, up=True), key(VK_CONTROL, up=True))
wait(1.0); g2 = grab(box)
results["glide keeps moving"] = differs(a, g1) and differs(g1, g2)
send(key(VK_ESCAPE)); send(key(VK_ESCAPE, up=True)); wait(0.7)
e1 = grab(box); wait(0.8); e2 = grab(box)
results["Esc stops glide"] = not differs(e1, e2)
shots["glide"] = g2; shots["glide_1"] = g1; shots["esc_1"] = e1; shots["esc_2"] = e2

# 3. Ctrl + middle-click autoscroll with Ctrl held the whole time, cursor 90 px
#    above the anchor, then a left click (Ctrl released only afterwards)
move_to(cx, cy); wait(0.2)
send(key(VK_CONTROL)); wait(0.05)
send(mouse(MOUSEEVENTF_MIDDLEDOWN)); wait(0.05); send(mouse(MOUSEEVENTF_MIDDLEUP)); wait(0.05)
for i in range(1, 10):
    move_to(cx, cy - i * 10); wait(0.02)
wait(0.8); m1 = grab(box); wait(0.8); m2 = grab(box)
results["mouse autoscroll moves"] = differs(e2, m1) and differs(m1, m2)
send(mouse(MOUSEEVENTF_LEFTDOWN)); send(mouse(MOUSEEVENTF_LEFTUP)); wait(0.7)
s1 = grab(box); wait(0.8); s2 = grab(box)
send(key(VK_CONTROL, up=True))
results["click stops autoscroll"] = not differs(s1, s2)
shots["mouse"] = m2; shots["mouse_1"] = m1; shots["stop_1"] = s1; shots["stop_2"] = s2

# 4. back to the bottom: the view must look exactly like the start, which it
#    would not if any gesture had changed the font size (Ctrl+wheel zoom)
move_to(cx, cy); wait(0.2)
for _ in range(12):
    send(mouse(MOUSEEVENTF_WHEEL, (-120 * 30) & 0xFFFFFFFF)); wait(0.05)
wait(2.5)
final = grab(box)
results["no zoom, view back to start"] = not differs(base, final)
shots["final"] = final
user32.PostMessageW(hwnd, 0x0010, 0, 0)
proc.terminate()
backdrop.destroy()
out = os.path.join(HERE, "test-shots"); os.makedirs(out, exist_ok=True)
base.save(os.path.join(out, "base.png"))
for k, im in shots.items(): im.save(os.path.join(out, k + ".png"))
ok = all(results.values())
for k, v in results.items(): print("%-26s: %s" % (k, v))
print("script stderr:", proc.stderr.read().strip() or "(none)")
sys.exit(0 if ok else 1)
