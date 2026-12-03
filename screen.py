"""Shared helpers for capturing real windows on screen (Windows).

Requires (inside .venv):  pip install mss pygetwindow
"""
import ctypes
import ctypes.wintypes
import time
from pathlib import Path

OUT = Path(__file__).resolve().parent / "out"
_dpi_set = False


def name_id(sid):
    """What goes into device names for "XXXX" (自分の学生番号). 2026-12-01: the teacher marked
    ex_6-2 and ex_7-2 "PCの表示名が課題の指示通りに設定できていませんでした"; the worked example
    names the PC pc_0000_01 (four digits), and the user says the 学生番号 is 0000 (the last four
    digits of the 学籍番号 S1234567, which stays in the file names). Set by the environment
    variable PA_NAME_ID (e.g. 0000); without it the names keep the full id as before."""
    import os
    return os.environ.get("PA_NAME_ID") or sid


def check_sid(sid):
    """The student number goes into device names upper case (S1234567; the user, 2026-11-24:
    ex_6-1 was first built with s1234567 and had to be rebuilt). File names are made lower case
    separately (the assignments name them ex_X-Y_kXXXcXXXX.pdf). Returns an error or None."""
    import re
    if re.fullmatch(r"k\d{3}c\d{4}", sid):
        return f"student number must be upper case in device names: use {sid.upper()} (not {sid})"
    return None


def evidence_dir(sid, ex="3-4"):
    """ex_3-4 keeps its original folder name; other assignments get their own folder so their
    manifests do not mix with it. Lower case, like the submission file names."""
    sid = sid.lower()
    return OUT / (f"evidence_{sid}" if ex == "3-4" else f"evidence_ex{ex}_{sid}")


def dpi_aware():
    """Use physical pixels so window rectangles match the capture at 125%/150% scaling."""
    global _dpi_set
    if _dpi_set:
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except (AttributeError, OSError):
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except (AttributeError, OSError):
            pass  # very old Windows: no DPI API, capture still works unscaled
    _dpi_set = True


def find_windows(key):
    dpi_aware()
    import pygetwindow as gw

    wins = [w for w in gw.getAllWindows() if key in w.title and w.width > 0 and w.height > 0]
    wins.sort(key=lambda w: w.title != key)  # exact title first
    return wins


def is_locked():
    """True while Windows shows the lock screen (LockApp.exe is the foreground process).

    Seen 2026-10-25: the PC locked itself during a long run; no window can come to the front
    then and screenshots would show the lock screen.
    """
    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return False
    title = ctypes.create_unicode_buffer(256)
    user32.GetWindowTextW(hwnd, title, 256)
    if "ロック画面" in title.value or "lock screen" in title.value.lower():  # seen: "Windows の既定のロック画面"
        return True
    pid = ctypes.wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    handle = kernel32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return False
    try:
        buf = ctypes.create_unicode_buffer(260)
        size = ctypes.wintypes.DWORD(260)
        kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size))
    finally:
        kernel32.CloseHandle(handle)
    return buf.value.lower().endswith("lockapp.exe")


def keep_awake(on=True):
    """Ask Windows not to sleep or turn the display off (and so not lock) while we work."""
    flags = 0x80000000 | (0x00000001 | 0x00000002 if on else 0)  # ES_CONTINUOUS|SYSTEM|DISPLAY
    ctypes.windll.kernel32.SetThreadExecutionState(flags)


def bring_to_front(w, settle=0.2):  # was 0.6 s; it is in front already when this waits (2026-11-25)
    """Bring a pygetwindow window to the foreground. Returns True if it really is in front.

    Windows refuses SetForegroundWindow from a background process (the terminal keeps focus)
    unless this process sent the last input, so send a zero-length mouse move first.
    Not an Alt tap: Alt puts Packet Tracer's menu bar in focus and the next click is lost.
    Right after the switch GetForegroundWindow() can briefly be 0, so poll before deciding.
    """
    user32 = ctypes.windll.user32
    hwnd = w._hWnd
    if is_locked():
        raise RuntimeError("Windows is locked (lock screen): unlock the PC, then run again")
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    if user32.GetForegroundWindow() == hwnd:
        return True  # re-activating after pywinauto is loaded hands focus back to the terminal

    def nudge():
        user32.mouse_event(0x0001, 0, 0, 0, 0)  # MOUSEEVENTF_MOVE by (0, 0)
        user32.SetForegroundWindow(hwnd)

    def attached():
        fg_thread = user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), None)
        me = ctypes.windll.kernel32.GetCurrentThreadId()
        ok = fg_thread not in (0, me) and user32.AttachThreadInput(me, fg_thread, True)
        try:
            user32.BringWindowToTop(hwnd)
            user32.SetForegroundWindow(hwnd)
        finally:
            if ok:
                user32.AttachThreadInput(me, fg_thread, False)

    def min_restore():
        user32.ShowWindow(hwnd, 6)  # SW_MINIMIZE
        time.sleep(0.3)
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE

    for method in (nudge, nudge, attached, min_restore):
        method()
        for _ in range(10):
            time.sleep(0.1)
            if user32.GetForegroundWindow() == hwnd:
                time.sleep(settle)
                return user32.GetForegroundWindow() == hwnd
    return False


def root_window_at(x, y):
    """Top-level window handle under a screen point."""
    user32 = ctypes.windll.user32
    hwnd = user32.WindowFromPoint(ctypes.wintypes.POINT(int(x), int(y)))
    return user32.GetAncestor(hwnd, 2)  # GA_ROOT


def window_titles():
    dpi_aware()
    import pygetwindow as gw

    return sorted({w.title for w in gw.getAllWindows() if w.title})


def safe_name(text):
    return "".join(c if c.isalnum() or c in "_-" else "_" for c in text)


def find_view_rect(pt_window, view_w, view_h):
    """Find the workspace view area inside the Packet Tracer window with UI Automation.

    view_w/view_h come from ipc.appWindow().getMainViewAreaWidth/Height (logical pixels).
    Returns (rect, error, candidates) where rect is a pywinauto rectangle or None.
    """
    from pywinauto import Desktop

    try:
        scale = ctypes.windll.user32.GetDpiForWindow(pt_window._hWnd) / 96.0
    except (AttributeError, OSError):
        scale = 1.0
    top = Desktop(backend="uia").window(handle=pt_window._hWnd)
    candidates = []
    for el in top.descendants():
        try:
            r = el.rectangle()
        except Exception:  # noqa: BLE001, S112 - UIA elements can vanish mid-walk
            continue
        w, h = r.width(), r.height()
        if w < 300 or h < 200:
            continue
        err = min(abs(w - view_w * s) + abs(h - view_h * s) for s in (1.0, scale))
        candidates.append((err, r, el.element_info.control_type, el.element_info.class_name))
    candidates.sort(key=lambda c: c[0])
    if not candidates or candidates[0][0] > 40:
        return None, None, candidates
    return candidates[0][1], candidates[0][0], candidates


def capture_window(key, filename=None, settle=0.4):  # was 1.0 s (2026-11-25)
    """Bring the first window whose title contains `key` to the front and save it as PNG.

    Returns the saved path, or None when no window matches.
    """
    dpi_aware()
    import mss
    import mss.tools

    wins = find_windows(key)
    if not wins:
        return None
    w = wins[0]
    if not bring_to_front(w, settle):
        print("warning: could not bring the window to the front; other windows may be in the shot")

    region = {"left": w.left, "top": w.top, "width": w.width, "height": w.height}
    sct_class = getattr(mss, "MSS", None) or mss.mss
    with sct_class() as sct:
        img = sct.grab(region)
    path = OUT / (filename or f"shot_{safe_name(key)}.png")
    mss.tools.to_png(img.rgb, img.size, output=str(path))
    return path