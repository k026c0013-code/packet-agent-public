"""Start Packet Tracer with the loader .pkt and wait until loader.js answers.

Usage:
    python start_pt.py                 # uses packet_agent_ouhuku.pkt
    python start_pt.py --pkt other.pkt
    python start_pt.py --prestart      # hotkey launcher: load in the background, then minimize

What a person used to do by hand, and what this does instead (verified 2026-11-10):
- Starting Packet Tracer and opening the .pkt: `explorer.exe <pkt>` opens it with the .pkt file
  association. Going through explorer starts Packet Tracer as a normal (not admin) process even
  when this script runs elevated.
- Turning on scripting and running loader.js: neither is needed. On opening a .pkt that has a
  File Script Module, Packet Tracer asks "This file requires script access to Cisco Packet
  Tracer's IPC functionalities ... Do you want to grant it access?" (Yes/No). After Yes,
  loader.js starts by itself (its top-level code runs) and answers through out/cmd.js.
  This script presses Yes, but only on that exact question and only for the file it opened.
- Maximizing: the window is maximized if it is not already.

Safety: if Packet Tracer is already running but the loader does not answer (for example, a
person's own file is open), this stops and changes nothing. It never closes Packet Tracer.
"""
import ctypes
import subprocess
import sys
import time
from pathlib import Path

from screen import OUT, dpi_aware, is_locked

HERE = Path(__file__).resolve().parent
DEFAULT_PKT = HERE / "packet_agent_ouhuku.pkt"
GRANT_TEXT = "requires script access to Cisco Packet Tracer"
PRESTART_FLAG = OUT / "prestart.flag"  # exists while a --prestart run is loading Packet Tracer


def arg(flag, default=None):
    if flag in sys.argv:
        i = sys.argv.index(flag)
        if i + 1 < len(sys.argv):
            return sys.argv[i + 1]
    return default


def loader_alive(timeout=3.0):
    """True if loader.js answers a harmless query within `timeout` seconds.

    Unlike send_cmd.run, this removes its cmd.js on timeout, so a loader that starts later
    does not run a stale command.
    """
    cmd, tmp, res = OUT / "cmd.js", OUT / "cmd.tmp", OUT / "result.txt"
    OUT.mkdir(exist_ok=True)
    res.unlink(missing_ok=True)
    tmp.write_text("ipc.network().getDeviceCount()", encoding="utf-8")
    tmp.replace(cmd)
    end = time.time() + timeout
    while time.time() < end:
        time.sleep(0.3)
        if res.exists() and res.read_text(encoding="utf-8", errors="replace").startswith("OK"):
            return True
    cmd.unlink(missing_ok=True)
    return False


class _ProcessEntry(ctypes.Structure):
    _fields_ = [("dwSize", ctypes.c_ulong), ("cntUsage", ctypes.c_ulong),
                ("th32ProcessID", ctypes.c_ulong), ("th32DefaultHeapID", ctypes.c_size_t),
                ("th32ModuleID", ctypes.c_ulong), ("cntThreads", ctypes.c_ulong),
                ("th32ParentProcessID", ctypes.c_ulong), ("pcPriClassBase", ctypes.c_long),
                ("dwFlags", ctypes.c_ulong), ("szExeFile", ctypes.c_wchar * 260)]


def pt_pids():
    """PIDs of PacketTracer.exe, from a Toolhelp snapshot (no child process).

    This used to run `tasklist` every 0.25 s. From pythonw (the hotkey's --prestart) each call
    opened a console, i.e. a Windows Terminal window flashing open and shut dozens of times,
    and Packet Tracer took 50 s to load instead of 23-32 s (2026-12-04)."""
    k32 = ctypes.windll.kernel32
    k32.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    snap = k32.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
    pids, e = set(), _ProcessEntry()
    e.dwSize = ctypes.sizeof(_ProcessEntry)
    try:
        ok = k32.Process32FirstW(ctypes.c_void_p(snap), ctypes.byref(e))
        while ok:
            if e.szExeFile.lower() == "packettracer.exe":
                pids.add(e.th32ProcessID)
            ok = k32.Process32NextW(ctypes.c_void_p(snap), ctypes.byref(e))
    finally:
        k32.CloseHandle(ctypes.c_void_p(snap))
    return pids


def pt_running():
    return bool(pt_pids())


def main_windows():
    """Packet Tracer's main window(s), found with Win32 (EnumWindows) and wrapped for UIA.

    Desktop(backend="uia").windows() walks every window on the desktop and blocked for up to
    11 s while Packet Tracer was loading (2026-11-25); EnumWindows takes milliseconds.
    """
    from pywinauto import Desktop
    pids = pt_pids()
    if not pids:
        return []
    user32 = ctypes.windll.user32
    found = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def cb(hwnd, _):
        pid = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in pids and user32.IsWindowVisible(hwnd):
            buf = ctypes.create_unicode_buffer(512)
            user32.GetWindowTextW(hwnd, buf, 512)
            if buf.value.startswith("Cisco Packet Tracer"):  # not the "PacketTracer" splash
                found.append(hwnd)
        return True

    user32.EnumWindows(cb, 0)
    return [Desktop(backend="uia").window(handle=h).wrapper_object() for h in found]


def message_boxes(win):
    """(text, box) of each Qt message box inside the main window."""
    boxes = []
    for box in win.descendants(class_name="QMessageBox"):
        text = " ".join(lbl.window_text() for lbl in box.descendants(class_name="QLabel"))
        boxes.append((text, box))
    return boxes


def grant_if_asked(win):
    """Press Yes on the script-access question. Returns the text of any other message box."""
    others = []
    try:
        for text, box in message_boxes(win):
            if GRANT_TEXT in text:
                box.descendants(title="Yes", control_type="Button")[0].invoke()
                print("granted script access (Yes)", flush=True)
            else:
                others.append(text)
    except Exception as e:  # the window is still being built, or the box just closed
        print(f"(dialog check retried: {type(e).__name__})", flush=True)
    return others


def maximize(win):
    user32 = ctypes.windll.user32
    hwnd = win.handle
    if not user32.IsZoomed(hwnd):
        user32.ShowWindow(hwnd, 3)  # SW_MAXIMIZE
        print("maximized the window", flush=True)


def start(pkt, timeout=180):
    dpi_aware()
    running = pt_running()
    if running and loader_alive():
        print("loader already answering: nothing to do", flush=True)
        wins = main_windows()
        if wins:
            maximize(wins[0])
        return 0
    if running:
        # A --prestart run (started by the hotkey launcher) may still be loading Packet Tracer:
        # wait for it instead of giving up after 10 s.
        wait_end = time.time() + 10
        if PRESTART_FLAG.exists() and time.time() - PRESTART_FLAG.stat().st_mtime < timeout:
            wait_end = PRESTART_FLAG.stat().st_mtime + timeout
            print("a prestart is still loading Packet Tracer: waiting for it", flush=True)
        while True:
            # Maybe the question is still waiting from an earlier start; answer only that one.
            for w in main_windows():
                if pkt.name in w.window_text() or w.window_text() == "Cisco Packet Tracer":
                    grant_if_asked(w)
            if loader_alive(timeout=2) or time.time() > wait_end:
                break
        if loader_alive(timeout=3):
            maximize(main_windows()[0])
            print("loader answering", flush=True)
            return 0
        print("stop: Packet Tracer is running but loader.js does not answer.\n"
              f"Close Packet Tracer (save your work first), or open {pkt} in it, then run again.")
        return 2

    print(f"starting Packet Tracer with {pkt}", flush=True)
    subprocess.Popen(["explorer.exe", str(pkt)])
    end = time.time() + timeout
    reported = set()
    while time.time() < end:
        time.sleep(0.25)
        wins = main_windows()
        if not wins:
            continue
        for text in grant_if_asked(wins[0]):
            if text not in reported:
                reported.add(text)
                print(f"note: another dialog is open (not touched): {text[:300]!r}", flush=True)
        if loader_alive(timeout=2):
            maximize(wins[0])
            print(f"loader answering ({time.time() - end + timeout:.0f}s after start)", flush=True)
            return 0
    print(f"stop: loader.js did not answer within {timeout}s. Look at the Packet Tracer window "
          "(a login or other dialog may be waiting).")
    return 2


def minimize():
    for w in main_windows():
        ctypes.windll.user32.ShowWindow(w.handle, 6)  # SW_MINIMIZE
    print("minimized (prestart): run_assignment maximizes it again", flush=True)


def main():
    if is_locked():
        print("stop: Windows is locked. Unlock the PC first.")
        return 2
    pkt = Path(arg("--pkt", DEFAULT_PKT)).resolve()
    if not pkt.exists():
        print(f"stop: {pkt} not found")
        return 2
    if "--prestart" not in sys.argv:
        return start(pkt)
    # --prestart: started by a hotkey launcher when its key is pressed, while Claude is still
    # reading the assignment. Loads Packet Tracer, then minimizes it so it does not cover Chrome.
    if pt_running():
        dpi_aware()
        if main_windows():  # a real Packet Tracer window: ready (loader) or a person's own file
            print("prestart: Packet Tracer is already open: nothing to do", flush=True)
            return 0
        # Processes but no window: Packet Tracer is still closing (each instance has a second,
        # windowless process that lingers a few seconds; 2026-12-04 the prestart saw it and
        # skipped). Wait for them to end, then start.
        end = time.time() + 30
        while pt_running() and not main_windows() and time.time() < end:
            time.sleep(0.5)
        if pt_running():
            print("prestart: Packet Tracer did not finish closing (or opened): nothing to do", flush=True)
            return 0
        print("prestart: the closing Packet Tracer has ended: starting", flush=True)
    OUT.mkdir(exist_ok=True)
    PRESTART_FLAG.write_text(str(time.time()), encoding="utf-8")
    try:
        code = start(pkt)
    finally:
        PRESTART_FLAG.unlink(missing_ok=True)
    if code == 0:
        minimize()
    return code


if __name__ == "__main__":
    sys.exit(main())
