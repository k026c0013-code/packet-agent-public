"""Save the open workspace as a submission .pkt that opens without the script-access question.

Usage (Packet Tracer open with loader.js answering, network already built):
    python save_pkt.py out/pt_4-1_s1234567.pkt
    python save_pkt.py out/pt_4-1_s1234567.pkt --force    # overwrite an existing file
    python save_pkt.py out/pt_4-1_s1234567.pkt --verify   # then close PT and reopen the file

Steps (each verified by hand on 2026-11-10, HANDOFF sections 28-29):
 1. through the loader, remove loader.js from the file (setTimeout, so the answer is written
    first). The loader keeps running in memory, but nothing below needs it.
 2. Extensions -> Scripting -> Edit File Script Module ...: General tab, untick the 11 permission
    boxes (the question comes from these, not from the script), Info tab Save, close.
 3. File -> Save As ...: full path into the file name box, Save.
The open file becomes the new .pkt; packet_agent_ouhuku.pkt itself is never saved. Without
loader.js in memory after a restart, run start_pt.py again before the next build.
"""
import subprocess
import sys
import time
from pathlib import Path

from screen import dpi_aware, is_locked
from send_cmd import run
from start_pt import loader_alive, main_windows, message_boxes, pt_running

HERE = Path(__file__).resolve().parent
PERMS = ["Application", "Activity", "File Operations", "Change User Interface", "Multiuser", "IPC",
         "Get Network Info", "Change Network Info", "Simulation", "User Preferences",
         "Miscellaneous UI"]


def menu(win, *path, attempts=4):
    """Open nested menus and invoke the last item. A submenu sometimes is not there yet
    (2026-11-10, first run): close the menus with Esc and start over."""
    import pywinauto.keyboard as kb

    for attempt in range(attempts):
        for i, title in enumerate(path):
            items = [m for m in win.descendants(control_type="MenuItem") if m.window_text() == title]
            if not items:
                break
            if i < len(path) - 1:
                items[0].expand()
            else:
                items[0].invoke()
                time.sleep(0.8)
                return
            time.sleep(0.8 + 0.5 * attempt)
        print(f"(menu {' > '.join(path)}: retry {attempt + 1})", flush=True)
        win.set_focus()
        kb.send_keys("{ESC}{ESC}{ESC}")
        time.sleep(1.0)
    raise RuntimeError(f"menu not found: {' > '.join(path)}")


def wait_for(fn, timeout=10.0, step=0.5):
    end = time.time() + timeout
    while time.time() < end:
        value = fn()
        if value:
            return value
        time.sleep(step)
    return None


def remove_loader():
    status, body = run('String(ipc.appWindow().getActiveFile().getScriptIDs())')
    print(f"scripts before: {status} {body!r}", flush=True)
    if status == "OK" and "loader.js" in body:
        run('setTimeout(function () { ipc.appWindow().getActiveFile().removeScript("loader.js"); }, '
            '1500); "scheduled"')
        time.sleep(4)
    status, body = run('String(ipc.appWindow().getActiveFile().getScriptIDs()) + "|"', timeout=10)
    print(f"scripts after: {status} {body!r}", flush=True)
    return status == "OK" and body == "|"


def clear_permissions(win):
    from pywinauto import Desktop

    menu(win, "Extensions", "Scripting", "Edit File Script Module ...")
    dlg = wait_for(lambda: next((x for x in Desktop(backend="uia").windows()
                                 if x.class_name() == "CScriptingInterface"), None))
    if dlg is None:
        print("stop: the File Script Module window did not open")
        return False
    [t for t in dlg.descendants(control_type="TabItem") if t.window_text() == "General"][0].select()
    time.sleep(1)
    boxes = {c.window_text(): c for c in dlg.descendants(control_type="CheckBox")
             if c.window_text() in PERMS}
    if len(boxes) != len(PERMS):
        print(f"stop: found {len(boxes)} of {len(PERMS)} permission boxes: {sorted(boxes)}")
        return False
    for box in boxes.values():
        if box.get_toggle_state():
            box.toggle()
            time.sleep(0.2)
    left = [name for name, box in boxes.items() if box.get_toggle_state()]
    print(f"permissions still on: {left}", flush=True)
    [t for t in dlg.descendants(control_type="TabItem") if t.window_text() == "Info"][0].select()
    time.sleep(0.8)
    [b for b in dlg.descendants(control_type="Button") if b.window_text() == "Save"][0].invoke()
    time.sleep(1.5)
    dlg.close()
    time.sleep(1.5)
    return not left


def save_as(win, target):
    menu(win, "File", "Save As ...")
    dlg = wait_for(lambda: next((x for x in win.descendants(control_type="Window")
                                 if x.window_text() == "Save File"), None))
    if dlg is None:
        print("stop: the Save File dialog did not open")
        return False
    edit = [e for e in dlg.descendants(control_type="Edit") if e.element_info.automation_id == "1001"][0]
    edit.set_edit_text(str(target))
    time.sleep(0.5)
    [b for b in dlg.descendants(control_type="Button") if b.window_text().startswith("保存")][0].invoke()
    ok = wait_for(lambda: target.exists() and any(w.window_text().endswith(target.name)
                                                   for w in main_windows()), timeout=20)
    if not ok:
        print("stop: the file was not saved (an overwrite or other question may be open)")
        return False
    print(f"saved {target} ({target.stat().st_size} bytes)", flush=True)
    return True


def verify(target, timeout=120):
    """Close Packet Tracer, reopen the file, and check that no question comes up."""
    win = main_windows()[0]
    try:
        win.close()
    except Exception as e:  # COMError seen on 2026-11-10, but the close still went ahead
        print(f"(close raised {type(e).__name__}; waiting anyway)", flush=True)
    if wait_for(lambda: not pt_running(), timeout=60, step=2) is None:
        print("stop: Packet Tracer did not exit (a question may be open). Look at the window.")
        return False
    subprocess.Popen(["explorer.exe", str(target)])
    loaded = wait_for(lambda: next((w for w in main_windows()
                                    if w.window_text().endswith(target.name)), None),
                      timeout=timeout, step=2)
    if loaded is None:
        print("stop: the file did not open")
        return False
    time.sleep(10)  # the script-access question comes a little after the title changes
    boxes = [text for text, _ in message_boxes(loaded)]
    if boxes:
        print(f"FAIL: a question came up on opening: {[b[:200] for b in boxes]}")
        return False
    print("reopened: no question. Check the network in the window yourself.", flush=True)
    return True


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(args) != 1:
        print(__doc__)
        return 1
    target = Path(args[0]).resolve()
    if target.suffix != ".pkt":
        print("stop: the target must end in .pkt")
        return 1
    if target == (HERE / "packet_agent_ouhuku.pkt").resolve():
        print("stop: never overwrite the loader file")
        return 1
    if target.exists() and "--force" not in sys.argv:
        print(f"stop: {target} exists (use --force to overwrite)")
        return 1
    if is_locked():
        print("stop: Windows is locked. Unlock the PC first.")
        return 2
    dpi_aware()
    if not loader_alive():
        print("stop: loader.js does not answer (run start_pt.py and build_network.py first)")
        return 2
    target.unlink(missing_ok=True)
    wins = main_windows()
    if not wins:
        print("stop: Packet Tracer window not found")
        return 2
    if not remove_loader():
        print("stop: loader.js is still in the file")
        return 2
    if not clear_permissions(wins[0]) or not save_as(main_windows()[0], target):
        return 2
    if "--verify" in sys.argv and not verify(target):
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
