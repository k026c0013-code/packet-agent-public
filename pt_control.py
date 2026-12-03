"""PT: one thin control layer over Packet Tracer's device windows (HANDOFF section 46, 2026-11-25).

What it adds to the pt_gui functions it uses:
- Windows are hidden (DeviceDialog.setVisible(false)), not closed. A hidden window comes back in
  ~0.17 s (a click opens a new one in 1.5-1.7 s): retakes in the same Packet Tracer session.
  The state is read from Packet Tracer itself (DialogManager.getDialog(name) is null once a
  window is closed or its device deleted), so nothing goes stale between runs.
- One place per screen: show(dev, screen) for cli / term / cmd / dhcp / web.
- One retry: a window that does not open is tried once more after putting the Select tool
  back (with a stray Place Note tool a click started a note and opened nothing, 2026-11-25).
- A log of every operation (device, action, method, ms, ok, retries), saved next to the shots.
"""
import json
import time

import pt_gui
from screen import find_windows
from send_cmd import run

DM = "ipc.appWindow().getDialogManager()"


class PT:
    def __init__(self):
        self.log = []
        self.screen = {}  # device -> what this run last put on its window (cli / term / cmd ...)
        self._hiding = set()  # hidden with setVisible(false), not yet seen gone

    # ------------------------------------------------------------ log
    def _record(self, dev, action, method, t0, ok, retries=0):
        e = {"device": dev, "action": action, "method": method,
             "ms": int((time.time() - t0) * 1000), "ok": bool(ok), "retries": retries}
        self.log.append(e)
        return e

    def save_log(self, path):
        path.write_text(json.dumps(self.log, ensure_ascii=False, indent=1), encoding="utf-8")
        by = {}
        for e in self.log:
            k = f"{e['action']}/{e['method']}"
            n, ms = by.get(k, (0, 0))
            by[k] = (n + 1, ms + e["ms"])
        print("[ops] " + ", ".join(f"{k}: {n} x {ms / max(n, 1) / 1000:.2f} s" for k, (n, ms) in sorted(by.items())))

    # ------------------------------------------------------------ windows
    def has_dialog(self, dev):
        status, body = run(f"{DM}.getDialog({json.dumps(dev)}) ? 'yes' : 'no'")
        return status == "OK" and body.strip() == "yes"

    def open(self, dev):
        """Show the device's window: already shown -> nothing; hidden -> setVisible(true);
        none -> click its icon (pt_gui.open_device). One retry with the Select tool restored."""
        t0 = time.time()
        if find_windows(dev):
            self._record(dev, "open", "already shown", t0, True)
            return True
        # one call: show it if Packet Tracer still has the window (was: ask, then show)
        status, body = run(f"var d = {DM}.getDialog({json.dumps(dev)}); "
                           "d ? (d.setVisible(true), 'shown') : 'none'")
        if status == "OK" and body.strip() == "shown":
            end = time.time() + 1.5
            while not find_windows(dev) and time.time() < end:
                time.sleep(0.02)
            if find_windows(dev):
                time.sleep(0.1)  # first paint
                self._record(dev, "open", "hidden window shown", t0, True)
                return True
        self._wait_hidden()  # the click needs the workspace under it (hide() does not wait)
        for attempt in (0, 1):
            if attempt:
                pt_gui.ensure_select_tool()
            if pt_gui.open_device(dev):
                self._record(dev, "open", "click", t0, True, attempt)
                return True
        self._record(dev, "open", "click", t0, False, 1)
        return False

    def hide(self, dev):
        """setVisible(false) instead of WM_CLOSE, in one call and without waiting for the window
        to go (0.58 s -> about 0.1 s, 2026-11-25): the next thing that needs the workspace (a
        click to open a device, the workspace shot) waits for it (_wait_hidden). Falls back to
        closing when Packet Tracer has no such window."""
        t0 = time.time()
        status, body = run(f"var d = {DM}.getDialog({json.dumps(dev)}); "
                           "d ? (d.setVisible(false), 'hidden') : 'none'")
        if status == "OK" and body.strip() == "hidden":
            self._hiding.add(dev)
            self._record(dev, "hide", "setVisible(false)", t0, True)
            return True
        ok = pt_gui.close_device(dev)
        self._record(dev, "hide", "WM_CLOSE", t0, ok)
        return ok

    def _wait_hidden(self, timeout=1.5):
        end = time.time() + timeout
        while any(find_windows(d) for d in self._hiding) and time.time() < end:
            time.sleep(0.02)
        if self._hiding:
            time.sleep(0.1)  # the workspace repaints where the windows were
        self._hiding.clear()

    def hide_all(self, names):
        for n in names:
            if find_windows(n):
                self.hide(n)
        self._wait_hidden()

    # ------------------------------------------------------------ screens
    def show(self, dev, screen):
        """Open the window and bring up one screen of it. Returns True when it is up.
        cli: the router's CLI tab. term: Desktop > Terminal (console cable). cmd: Desktop >
        Command Prompt. (dhcp and web are whole flows: capture_dhcp / capture_web.)"""
        t0 = time.time()
        if not self.open(dev):
            return False
        pt_gui.ensure_size(dev)
        if screen == "cli":
            ok = pt_gui.click_control(dev, "CLI", "TabItem")
        else:
            ok = pt_gui.click_control(dev, "Desktop", "TabItem")
            if self.screen.get(dev) != screen:
                # whatever app a hidden window still shows (Terminal / Command Prompt / Web)
                pt_gui.close_applet(dev)
            if screen == "term":
                ok = pt_gui.click_control(dev, "Terminal", "Button") or self.screen.get(dev) == "term"
                pt_gui.click_control(dev, "OK", "Button", timeout=1.0)  # Terminal Configuration
            elif screen == "cmd":
                # False when the prompt is already up (the button is behind it)
                ok = pt_gui.click_control(dev, "Command Prompt", "Button", timeout=1.5) or True
        time.sleep(0.3)
        self.screen[dev] = screen
        self._record(dev, "show " + screen, "uia", t0, ok)
        return ok

    def leave(self, dev, screen):
        """After the shots: close the Terminal app (a later Command Prompt shot needs the
        Desktop buttons), then hide the window."""
        if screen == "term":
            pt_gui.close_applet(dev)
            self.screen.pop(dev, None)
        self.hide(dev)

    def dhcp(self, server, filename):
        t0 = time.time()
        if not self.open(server):
            self._record(server, "dhcp", "-", t0, False)
            return None, ""
        path, text = pt_gui.capture_dhcp(server, filename, close=False)
        self.hide(server)
        self._record(server, "dhcp", "uia", t0, path is not None)
        return path, text

    def web(self, pc, url, filename, expect=None):
        t0 = time.time()
        if not self.open(pc):
            self._record(pc, "web", "-", t0, False)
            return None, ""
        path, page = pt_gui.capture_web(pc, url, filename, close=False, expect=expect)
        self.screen.pop(pc, None)
        self.hide(pc)
        self._record(pc, "web", "uia", t0, path is not None)
        return path, page
