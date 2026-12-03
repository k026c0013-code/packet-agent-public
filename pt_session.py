"""Close / reopen Packet Tracer between runs, and check a saved .pkt.

    python pt_session.py close              # close PT; answers No to "save your work?"
    python pt_session.py check out/x.pkt    # close PT, open x.pkt, report any question, close

Used between practice builds: after save_pkt.py the open file is the new .pkt and loader.js
no longer answers, so the next build needs start_pt.py again (2026-11-10).
"""
import ctypes
import subprocess
import sys
import time
from pathlib import Path

from start_pt import main_windows, message_boxes, pt_running


def close(timeout=90):
    for w in main_windows():
        ctypes.windll.user32.PostMessageW(w.handle, 0x0010, 0, 0)  # WM_CLOSE
    end = time.time() + timeout
    while time.time() < end:
        time.sleep(1.5)
        if not pt_running():
            return True
        for w in main_windows():
            for text, box in message_boxes(w):
                if "save your work" in text:
                    box.descendants(title="No", control_type="Button")[0].invoke()
    return not pt_running()


def check(pkt, timeout=120):
    """Open pkt and return the texts of the message boxes shown (empty = no question)."""
    if not close():
        return ["could not close Packet Tracer"]
    subprocess.Popen(["explorer.exe", str(pkt)])
    end = time.time() + timeout
    while time.time() < end:
        time.sleep(2)
        wins = [w for w in main_windows() if w.window_text().endswith(pkt.name)]
        if wins:
            time.sleep(12)  # the script-access question comes a little after the title
            texts = [t for t, _ in message_boxes(wins[0])]
            from screen import bring_to_front
            try:  # 2026-12-01: the terminal was in front and the shot showed no network
                bring_to_front(type("W", (), {"_hWnd": wins[0].handle})())  # wants a pygetwindow-like object
                time.sleep(1)
            except Exception as e:
                print("could not bring Packet Tracer to the front:", e)
            import mss
            import mss.tools
            from screen import OUT
            with (getattr(mss, "MSS", None) or mss.mss)() as sct:
                img = sct.grab(sct.monitors[1])
            shot = OUT / f"check_{pkt.stem}.png"
            mss.tools.to_png(img.rgb, img.size, output=str(shot))
            print("screen:", shot)
            return texts
    return ["file did not open"]


if __name__ == "__main__":
    if sys.argv[1:2] == ["close"]:
        print("closed" if close() else "still running")
    elif sys.argv[1:2] == ["check"]:
        texts = check(Path(sys.argv[2]).resolve())
        print("OK: no question on opening" if not texts else f"FAIL: {texts}")
        close()
        sys.exit(1 if texts else 0)
