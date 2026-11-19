"""Start Packet Tracer with the loader .pkt and wait until loader.js answers.

Usage:
    python start_pt.py                 # uses packet_agent_ouhuku.pkt
    python start_pt.py --pkt other.pkt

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


def pt_running():
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq PacketTracer.exe", "/NH"],
                         capture_output=True, text=True, errors="replace").stdout
    return "PacketTracer.exe" in out


def main_windows():
    from pywinauto import Desktop
    return [w for w in Desktop(backend="uia").windows() if w.class_name() == "CAppWindow"]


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
    if loader_alive():
        print("loader already answering: nothing to do", flush=True)
        wins = main_windows()
        if wins:
            maximize(wins[0])
        return 0
    if pt_running():
        # Maybe the question is still waiting from an earlier start; answer only that one.
        for w in main_windows():
            if pkt.name in w.window_text() or w.window_text() == "Cisco Packet Tracer":
                grant_if_asked(w)
        if loader_alive(timeout=10):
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
        time.sleep(2)
        wins = main_windows()
        if not wins:
            continue
        for text in grant_if_asked(wins[0]):
            if text not in reported:
                reported.add(text)
                print(f"note: another dialog is open (not touched): {text[:300]!r}", flush=True)
        if loader_alive(timeout=3):
            maximize(main_windows()[0])
            print(f"loader answering ({time.time() - end + timeout:.0f}s after start)", flush=True)
            return 0
    print(f"stop: loader.js did not answer within {timeout}s. Look at the Packet Tracer window "
          "(a login or other dialog may be waiting).")
    return 2


def main():
    if is_locked():
        print("stop: Windows is locked. Unlock the PC first.")
        return 2
    pkt = Path(arg("--pkt", DEFAULT_PKT)).resolve()
    if not pkt.exists():
        print(f"stop: {pkt} not found")
        return 2
    return start(pkt)


if __name__ == "__main__":
    sys.exit(main())
