"""Helpers for Packet Tracer device windows and device consoles.

Verified pieces (see HANDOFF.md):
- the screen point of a device = view area left/top + getCenterX/Y + DY; DY was -40 in exp14
  and 0 in exp16 (depends on the view scroll), so open_device tries both
- tabs are UIA TabItems named Physical / Config / Desktop / CLI / ... (exp15)
- the PC Desktop app is a UIA Button named "Command\\nPrompt" (exp15/exp16)
- commands sent with getCommandLine().enterCommand appear in the GUI too (manual check)
- --More-- is turned with enterCommand(" ") (exp10)
- exp16: closing with WM_CLOSE and waiting for the prompt as "command finished" both work
  (ipconfig /renew, ping, show ip route, show running-config)
"""
import ctypes
import json
import time

from screen import (
    bring_to_front,
    capture_window,
    dpi_aware,
    find_view_rect,
    find_windows,
    root_window_at,
)
from send_cmd import run

# Vertical correction for the click point. exp14 needed -40 but on 2026-10-25 (view not
# scrolled) the icon was exactly at getCenterY, so it depends on the view scroll: try each.
DY_TRIES = (0, 0, -40)  # the first click right after a focus change is sometimes lost

INFO_JS = r"""
var aw = ipc.appWindow();
var lw = aw.getActiveWorkspace().getLogicalWorkspace();
var d = ipc.network().getDevice(__NAME__);
var out = {};
function t(key, fn) { try { out[key] = String(fn()); } catch (e) { out[key] = "error: " + e; } }
t("viewW", function () { return aw.getMainViewAreaWidth(); });
t("viewH", function () { return aw.getMainViewAreaHeight(); });
t("zoom", function () { return lw.getCurrentZoom(); });
t("cx", function () { return d.getCenterXCoordinate(); });
t("cy", function () { return d.getCenterYCoordinate(); });
t("x", function () { return d.getXCoordinate(); });
t("y", function () { return d.getYCoordinate(); });
JSON.stringify(out);
"""


def q(s):
    return json.dumps(s)


# ---------------------------------------------------------------- console (via loader)
def output(dev):
    status, body = run(f"String(ipc.network().getDevice({q(dev)}).getCommandLine().getOutput());", timeout=60)
    return body if status == "OK" else ""


def prompt(dev):
    status, body = run(f"ipc.network().getDevice({q(dev)}).getCommandLine().getPrompt();")
    return body if status == "OK" else ""


def send(dev, cmd):
    return run(f"ipc.network().getDevice({q(dev)}).getCommandLine().enterCommand({q(cmd)}); 'sent';")


def run_command(dev, cmd, timeout=60, ff=False):
    """Type a command, turn --More-- pages, and wait until the prompt comes back.

    ff=True fast forwards the simulation clock right after the command: a ping then ends in
    about 0.4 s instead of ~10 s, with the same output (checked 2026-11-25).
    Returns the text that the command added to the console (may be partial on timeout).
    """
    before = output(dev)
    first = prompt(dev).strip()  # read before sending: right after, it can be a --More-- state
    send(dev, cmd)
    if ff:
        run("ipc.appWindow().getRealtimeToolbar().fastForwardTime(); 'ff'")
    def added_text(now):
        # The console keeps only ~4700 characters: once full, the text does not grow and
        # now[len(before):] stayed empty, so every command waited the whole 60 s timeout
        # (2026-11-25, ex_6-3: 68 s per router batch). Take the text from the command's own
        # line instead when the old text is no longer the start of the new one.
        if now.startswith(before):
            return now[len(before):]
        i = now.rfind(cmd) if cmd.strip() else -1
        if i < 0 or now == before:
            return ""
        return now[now.rfind("\n", 0, i) + 1:]

    start = time.time()
    wait = 0.03  # was 1.0 s; IOS answers within the enterCommand call (2026-11-25)
    while time.time() - start < timeout:
        time.sleep(wait)
        wait = 0.15  # a PC ping / renew takes simulated time
        now = output(dev)
        if now.rstrip().endswith("--More--"):  # only a pending page; an old one is still in the text
            send(dev, " ")
            continue
        added = added_text(now)
        wants = {first, prompt(dev).strip()} - {""}  # the prompt may change (hostname, enable)
        if len(added) > len(cmd) + 2 and any(now.rstrip().endswith(w) for w in wants):
            return added
    return added_text(output(dev))


def dialog_pending(text):
    """True if the last "[yes/no]:" question in the console has no answer typed after it.

    On a freshly built router a "%LINEPROTO-5-UPDOWN ..." line can be printed right after the
    question (2026-10-25), so the question is not at the end of the output.
    """
    i = text.rfind("[yes/no]:")
    if i < 0:
        return False
    after = text[i + len("[yes/no]:"):]
    if after.lstrip(" ").startswith(("no", "yes")):
        return False  # the answer is echoed on the question line
    return "Press RETURN" not in after and not after.rstrip().endswith((">", "#"))


def ready_privileged(dev, timeout=60):
    """Bring a router/switch console to the privileged prompt ("...#").

    Handles the initial configuration dialog of a new router (exp9; answered "no"), the idle
    lock ("Press RETURN to get started", seen 2026-10-25 after the console sat idle) and user
    mode ("...>"). Returns the prompt, or "" when it did not get there.
    """
    start = time.time()
    while time.time() - start < timeout:
        p = prompt(dev).strip()
        if p.endswith("#"):
            return p
        if dialog_pending(output(dev)):
            send(dev, "no")
            time.sleep(1.0)  # was 5 / 1.5 / 3 s; 1 / 0.3 / 0.5 s worked for 5 routers (2026-11-25)
        elif p.endswith(">"):
            send(dev, "enable")
            time.sleep(0.3)
        else:  # idle lock or an empty prompt: press Enter
            send(dev, "")
            time.sleep(0.5)
    return ""


# ---------------------------------------------------------------- windows
def pt_window():
    dpi_aware()
    # With a file open the title is "Cisco Packet Tracer - C:\...\x.pkt" (seen 2026-11-10 when
    # start_pt.py opened the .pkt); device windows have other titles.
    wins = [w for w in find_windows("Cisco Packet Tracer")
            if w.title == "Cisco Packet Tracer" or w.title.startswith("Cisco Packet Tracer - ")]
    # the largest: a note being edited is a 150x25 window titled "Cisco Packet Tracer" (2026-11-25)
    return max(wins, key=lambda w: w.width * w.height) if wins else None


def activate(w):
    # Retry: twice on 2026-11-24 (ex_6-1, ex_6-2) a window with an empty title could not be
    # brought to the front once and the whole run stopped; the next run went through.
    for _ in range(3):
        if bring_to_front(w):
            return
        time.sleep(1.5)
    raise RuntimeError(f"could not bring '{w.title}' to the front")


def mouse_click(x, y):
    # Qt sometimes ignores a click right after the cursor jumps: arrive with a few real
    # move events, settle, then hold the button briefly.
    # Release first, before moving: on 2026-10-25 a button-up was lost, Packet Tracer still
    # saw the button held, and the next cursor move dragged pc_02 onto pc_03.
    user32 = ctypes.windll.user32
    # Waits halved on 2026-11-25 (0.66 s -> 0.33 s a click); the order of the steps is kept.
    user32.mouse_event(0x0004, 0, 0, 0, 0)  # left up
    time.sleep(0.05)
    user32.SetCursorPos(int(x) - 3, int(y) - 3)
    for _ in range(3):
        time.sleep(0.03)
        user32.mouse_event(0x0001, 1, 1, 0, 0)  # MOUSEEVENTF_MOVE (relative)
    time.sleep(0.15)
    user32.mouse_event(0x0002, 0, 0, 0, 0)  # left down
    time.sleep(0.05)
    user32.mouse_event(0x0004, 0, 0, 0, 0)  # left up


def device_info(name):
    status, body = run(INFO_JS.replace("__NAME__", q(name)))
    if status != "OK":
        raise RuntimeError(f"device info failed: {status} {body}")
    return json.loads(body)


def restore_position(name, info):
    """Move the device back if a click turned into a drag. Returns True if it had moved."""
    now = device_info(name)
    if (now["x"], now["y"]) == (info["x"], info["y"]):
        return False
    run(f"ipc.network().getDevice({q(name)}).moveToLocation({info['x']}, {info['y']});")
    print(f"WARNING: {name} was dragged to ({now['x']}, {now['y']}); moved back to ({info['x']}, {info['y']})")
    return True


_VIEW_CACHE = {}


def device_point(name, pt, info=None):
    info = info or device_info(name)
    view_w, view_h = float(info["viewW"]), float(info["viewH"])
    zoom = float(info["zoom"])
    if zoom > 5:
        zoom /= 100.0
    elif zoom <= 0:
        zoom = 1.0
    # find_view_rect walks the UIA tree (0.4-0.8 s); the workspace shot asked it 30 times for
    # ex_6-3 (2026-11-25). Same window place and view size within a minute -> same rectangle.
    key = (pt._hWnd, pt.left, pt.top, pt.width, pt.height, view_w, view_h)
    hit = _VIEW_CACHE.get(key)
    if hit and time.time() - hit[1] < 60:
        rect = hit[0]
    else:
        rect = None
        for attempt in range(3):  # once "not found" stopped a run (2026-11-25); the next try worked
            rect, _err, _ = find_view_rect(pt, view_w, view_h)
            if rect is not None:
                break
            ctypes.windll.user32.SetCursorPos(pt.left + pt.width // 2, pt.top + 12)  # no tooltip
            time.sleep(0.5)
        if rect is not None:
            _VIEW_CACHE.clear()
            _VIEW_CACHE[key] = (rect, time.time())
    if rect is None:
        raise RuntimeError("workspace view area not found")
    k = rect.width() / view_w
    return rect.left + float(info["cx"]) * zoom * k, rect.top + float(info["cy"]) * zoom * k


LW = "ipc.appWindow().getActiveWorkspace().getLogicalWorkspace()"


def tool_state():
    """LogicalWorkspace.getState(): 0 with the Select tool (2 seen with Place Note)."""
    status, body = run(LW + ".getState()")
    return body.strip() if status == "OK" else ""


def ensure_select_tool():
    """Make the workspace tool "Select (Esc)". With "Place Note (N)" active (a stray N key,
    2026-11-25) a click to open a device started a note instead (its editor, a small window
    titled "Cisco Packet Tracer" too, was taken for the main window). Clicks the toolbar's
    Select box (UIA CheckBox). Returns True when the tool is Select afterwards.
    (getCanvasNoteIds() is NOT a count of user notes: it gave 68 with the ex_6-3 network and 0
    on an empty workspace, so nothing here deletes "notes" — that could remove labels.)"""
    if tool_state() == "0":
        return True
    from pywinauto import Desktop

    pt = pt_window()
    activate(pt)
    win = Desktop(backend="uia").window(handle=pt._hWnd)
    for el in win.descendants(control_type="CheckBox"):
        if el.element_info.name == "Select (Esc)":
            el.click_input()
            time.sleep(0.3)
            break
    state = tool_state()
    print(f"select tool: state {state}")
    return state == "0"


def clear_selection(pt):
    """Click an empty corner of the workspace (bottom left of the view) with the Select tool:
    the last clicked device stayed selected and showed pale in the workspace shot (SV2,
    2026-11-25)."""
    if not ensure_select_tool():
        return False
    status, body = run("ipc.appWindow().getMainViewAreaWidth() + ',' + ipc.appWindow().getMainViewAreaHeight()")
    view_w, view_h = (float(v) for v in body.split(","))
    rect, _err, _ = find_view_rect(pt, view_w, view_h)
    if rect is None:
        return False
    # (left + 15, bottom - 15) was not on the Packet Tracer window (2026-11-25: root_window_at
    # said no, nothing was clicked, and SV6 stayed pale in ①); try points further in
    for dx, dy in ((60, 60), (120, 100), (200, 140)):
        x, y = rect.left + dx, rect.bottom - dy
        if root_window_at(x, y) == pt._hWnd:
            mouse_click(x, y)
            time.sleep(0.2)
            return True
    print("clear_selection: no empty point of the workspace was on the Packet Tracer window")
    return False


def open_device(name, timeout=6.0):
    """Open the device window by clicking its icon (no-op if it is already open)."""
    if find_windows(name):
        return True
    if tool_state() not in ("0", ""):
        ensure_select_tool()
    pt = pt_window()
    if pt is None:
        raise RuntimeError("Packet Tracer window not found")
    activate(pt)
    t = time.time()
    info = device_info(name)
    x, y = device_point(name, pt, info)
    print(f"device center ({x:.0f}, {y:.0f}) found in {time.time() - t:.1f}s")
    for dy in DY_TRIES:
        activate(pt)  # make sure nothing came in front meanwhile
        if root_window_at(x, y + dy) != pt._hWnd:
            raise RuntimeError("the click point is not on the Packet Tracer window; not clicking")
        mouse_click(x, y + dy)
        start = time.time()
        while time.time() - start < timeout:
            time.sleep(0.1)  # was 0.5 s, then 1.0 s (2026-11-25: waits were 72-87 % of a shot)
            if find_windows(name):
                print(f"window opened with dy={dy}")
                time.sleep(0.2)
                restore_position(name, info)
                return True
        restore_position(name, info)
    return False


def uia_window(name):
    from pywinauto import Desktop

    wins = find_windows(name)
    if not wins:
        raise RuntimeError("window not open: " + name)
    activate(wins[0])
    return Desktop(backend="uia").window(handle=wins[0]._hWnd)


def click_control(name, title, control_type, timeout=3.0):
    """Click a control by its name. Whitespace is normalized: the PC Desktop buttons are
    named with a line break ("Command\\nPrompt", "IP\\nConfiguration")."""
    win = uia_window(name)
    start = time.time()
    while True:
        for el in win.descendants(control_type=control_type):
            if " ".join(el.element_info.name.split()) == title:
                el.click_input()
                time.sleep(0.2)  # was 1.2 s, then 0.35; what comes next looks for its control again
                return True
        if time.time() - start >= timeout:
            return False
        time.sleep(0.2)


def scroll_to_bottom(name, notches=60):
    """Wheel down over the middle of the device window so the newest console output is shown."""
    wins = find_windows(name)
    if not wins:
        return False
    w = wins[0]
    activate(w)
    x, y = w.left + w.width // 2, w.top + w.height // 2
    if root_window_at(x, y) != w._hWnd:
        return False
    user32 = ctypes.windll.user32
    user32.SetCursorPos(x, y)
    time.sleep(0.2)
    for _ in range(notches):
        user32.mouse_event(0x0800, 0, 0, -120 & 0xFFFFFFFF, 0)  # MOUSEEVENTF_WHEEL, one notch down
    time.sleep(0.5)
    return True


def scroll_to_line(name, ending):
    """Router/switch CLI: scroll so the last line ending with `ending` is the top line.

    The CLI is a UIA Edit (class CCommandLine) whose Value is the shown text, and its
    QScrollBar has RangeValue in pixels: line height = (maximum + view height) / lines.
    Mouse-wheel counting was tried first and landed a few lines off. (2026-10-25)
    """
    win = uia_window(name)
    ed = win.child_window(class_name="CCommandLine", control_type="Edit")
    if not ed.exists(timeout=2):
        return False
    # A PC window can have a second QScrollBar (the Desktop tab's own scroll area, seen
    # 2026-11-17): take the one that sits inside the console's rectangle.
    er = ed.wrapper_object().rectangle()
    bars = [b for b in win.descendants(class_name="QScrollBar", control_type="ScrollBar")
            if er.top - 5 <= b.rectangle().top and b.rectangle().bottom <= er.bottom + 5]
    if not bars:
        return False
    lines = ed.wrapper_object().iface_value.CurrentValue.split("\n")
    hits = [i for i, line in enumerate(lines) if line.rstrip().endswith(ending)]
    if not hits:
        return False
    sbw = bars[0]
    rv = sbw.iface_range_value
    line_h = (rv.CurrentMaximum + sbw.rectangle().height()) / len(lines)
    rv.SetValue(max(0.0, min(rv.CurrentMaximum, hits[-1] * line_h)))
    time.sleep(0.8)
    return True


def scroll_command_to_top(name, ending, prompt):
    """Scroll a console (PC Terminal / Command Prompt, router CLI) so that the last line ending
    with `ending` is its top line. Returns the screen y just below that command's output (the
    next prompt line included when it is a bare prompt), or None when it cannot be done, e.g.
    fewer lines follow the command than the view shows.

    The teacher's example (attachments/ex_5-1_rei.pdf, 2026-11-17) shows each screenshot as
    title bar + tabs + app title + the command and its output only: scroll like this, then cut
    the shot at the returned y. Line height = (scroll maximum + view height) // lines; the rest
    is the document margin (Terminal: 3808 px for 200 lines = 19 px and 4 px on each side).
    """
    win = uia_window(name)
    eds = []
    for el in win.descendants(control_type="Edit"):
        try:
            text = el.iface_value.CurrentValue
        except Exception:  # noqa: BLE001 - not every Edit has a value
            continue
        if ending in text:
            eds.append((el, text))
    if not eds:
        print("scroll_command_to_top: no console text with", repr(ending),
              [e.element_info.class_name for e in win.descendants(control_type="Edit")])
        return None
    ed, text = eds[0]
    er = ed.rectangle()
    bars = [b for b in win.descendants(class_name="QScrollBar", control_type="ScrollBar")
            if er.top - 5 <= b.rectangle().top and b.rectangle().bottom <= er.bottom + 5
            and b.rectangle().height() > b.rectangle().width()]
    if not bars:
        print("scroll_command_to_top: no scroll bar in the console (output shorter than the view)")
        return None
    lines = text.split("\n")
    hits = [i for i, line in enumerate(lines) if line.rstrip().endswith(ending)]
    if not hits:
        return None
    hit = hits[-1]
    bar = bars[0]
    rv = bar.iface_range_value
    total = rv.CurrentMaximum + bar.rectangle().height()
    line_h = int(total // len(lines))
    # Long lines wrap on screen (ex_6-1, 2026-11-24: the 122-char IOS boot banner line was still
    # in the Terminal and every shot came out one row too high). The document then has more rows
    # than the text has lines: find the column count that explains the extra rows and count the
    # wrapped rows before the command.
    rows = [1] * len(lines)
    extra = int(round((total - 8) / line_h)) - len(lines)
    if extra > 0:
        est = int((er.width() - bar.rectangle().width()) / 10.2)
        # only near the estimate: the text/document mismatch below must not pass for a wrap
        fits = [c for c in range(est - 15, est + 16)
                if sum(max(1, -(-len(l.rstrip("\r")) // c)) - 1 for l in lines) == extra]
        if fits:
            cols = min(fits, key=lambda c: abs(c - est))
            rows = [max(1, -(-len(l.rstrip("\r")) // cols)) for l in lines]
            print(f"scroll_command_to_top: {extra} wrapped row(s), {cols} columns")
    vhit = sum(rows[:hit])
    # % line_h: the text sometimes has one line more or less than the document (2026-11-17,
    # ex_5-2 ③⑤⑥⑦), which moved the margin by half a line and cut the shots mid-line.
    margin = ((total - line_h * sum(rows)) % line_h) / 2
    lead = 3  # px kept above the command line
    value = margin + vhit * line_h - lead
    if value > rv.CurrentMaximum + 0.5:
        print(f"scroll_command_to_top: only {len(lines) - hit} lines from the command; cannot reach the top")
        return None
    rv.SetValue(max(0.0, value))
    time.sleep(0.15)
    end = next((j for j in range(hit + 1, len(lines)) if lines[j].startswith(prompt)), None)
    if end is None:
        return None
    n = sum(rows[hit:end]) + (1 if lines[end].strip() == prompt else 0)
    return int(bar.rectangle().top + lead + n * line_h + 1)  # +5 showed the top of the next line


def grab(left, top, width, height, filename):
    """Save a screen rectangle as out/<filename>."""
    import mss
    import mss.tools

    from screen import OUT

    sct_class = getattr(mss, "MSS", None) or mss.mss
    with sct_class() as sct:
        img = sct.grab({"left": int(left), "top": int(top), "width": int(width), "height": int(height)})
    path = OUT / filename
    mss.tools.to_png(img.rgb, img.size, output=str(path))
    return path


def capture_cropped(name, filename, ending, prompt):
    """Shoot the open device window from its title bar down to the end of one command's
    output (see scroll_command_to_top). Falls back to the whole window. Returns (path, cropped)."""
    bottom = scroll_command_to_top(name, ending, prompt)
    w = find_windows(name)[0]
    activate(w)
    # Park the cursor on the middle of the title bar: at width - 200 it sat on the minimize
    # button and its tooltip ("最小化") showed in the shots (2026-11-17).
    ctypes.windll.user32.SetCursorPos(w.left + w.width // 2, w.top + 12)
    time.sleep(0.15)
    if bottom is None or not (w.top + 150 < bottom <= w.top + w.height):
        return capture_window(name, filename), False
    # The window rectangle includes the invisible resize border (about 12 px left and right at
    # 150 %): what is behind the window showed there (bits of the workspace, 2026-11-17).
    edge = 12
    return grab(w.left + edge, w.top + 1, w.width - 2 * edge, bottom - w.top - 1, filename), True


def ensure_size(name, width=1072, height=953):
    """Give the device window its usual size. Packet Tracer remembers a changed size for the
    next device windows: after a resize experiment (2026-11-17) every window opened 600 px
    tall, which hid the tab row and cut the app's title bar in the shots."""
    for w in find_windows(name):
        if abs(w.height - height) > 5 or abs(w.width - width) > 5:
            ctypes.windll.user32.SetWindowPos(w._hWnd, 0, 0, 0, width, height, 0x0002 | 0x0004)
            time.sleep(1.0)
            print(f"window resized from {w.width}x{w.height} to {width}x{height}")


def close_device(name):
    for w in find_windows(name):
        ctypes.windll.user32.PostMessageW(w._hWnd, 0x0010, 0, 0)  # WM_CLOSE
    end = time.time() + 2.0  # was a fixed 1.0 s
    while find_windows(name) and time.time() < end:
        time.sleep(0.05)
    time.sleep(0.15)  # the workspace repaints where the window was
    return not find_windows(name)


def is_host(name):
    return name.startswith(("pc_", "svr_"))


def close_applet(name):
    """Close the open Desktop app (Terminal, Command Prompt) of a PC: its "close" button."""
    win = uia_window(name)
    for el in win.descendants(control_type="Button"):
        if el.element_info.name == "close":
            el.click_input()
            time.sleep(0.3)
            return True
    return False


def capture_terminal(pc, filename, top_line=None):
    """Shoot the PC's Terminal app (console cable to a router), then close the app and window.

    Verified 2026-11-10 (ISR4331 + PC on a console cable): the Terminal shows the router's
    console line itself, including everything sent with the router's
    getCommandLine().enterCommand, so commands are run through the loader and only the shot is
    taken here. Desktop -> "Terminal" opens "Terminal Configuration" first; its OK (default
    9600 8N1) opens the session. The app is closed afterwards so that a later ping shot on the
    same PC finds the "Command Prompt" button.
    """
    if not open_device(pc):
        print("could not open the window of", pc)
        return None
    ensure_size(pc)
    print("Desktop tab:", click_control(pc, "Desktop", "TabItem"))
    print("an open app closed first:", close_applet(pc))  # e.g. a Command Prompt left open
    print("Terminal button:", click_control(pc, "Terminal", "Button"))
    print("Terminal Configuration OK:", click_control(pc, "OK", "Button"))
    time.sleep(0.6)
    print("scrolled to bottom:", scroll_to_bottom(pc))
    if top_line:
        print("scrolled to the command line:", scroll_to_line(pc, top_line))
    path = capture_window(pc, filename)
    print("captured:", path)
    print("Terminal closed:", close_applet(pc))
    print("closed:", close_device(pc))
    return path


def capture_device(name, filename, keep=False, top_line=None):
    """Open the device window on its console view, scroll to the newest output and save it.

    PCs/servers: Desktop tab -> Command Prompt button (absent when the prompt is already shown).
    Routers/switches: CLI tab. Returns the saved path, or None if the window did not open.
    """
    if not open_device(name):
        print("could not open the window of", name)
        return None
    ensure_size(name)
    if is_host(name):
        print("Desktop tab:", click_control(name, "Desktop", "TabItem"))
        pressed = click_control(name, "Command Prompt", "Button", timeout=1.5)
        print("Command Prompt button:", pressed, "(False is fine if the prompt was already open)")
    else:
        print("CLI tab:", click_control(name, "CLI", "TabItem"))
    time.sleep(0.6)
    print("scrolled to bottom:", scroll_to_bottom(name))
    if top_line:
        print("scrolled to the command line:", scroll_to_line(name, top_line))
    path = capture_window(name, filename)
    print("captured:", path)
    if not keep:
        print("closed:", close_device(name))
    return path


def capture_dhcp(server, filename, close=True):
    """ex_6-3 ②: the server's Services tab -> DHCP page (the serverPool settings), whole window.
    Returns (path, text the page shows through UIA) or (None, ""). close=False leaves the
    window to the caller (pt_control.PT hides it instead, 2026-11-25)."""
    if not open_device(server):
        print("could not open the window of", server)
        return None, ""
    ensure_size(server)
    print("Services tab:", click_control(server, "Services", "TabItem"))
    hit = False
    # the left list of the Services tab is QToolButtons that UIA shows as CheckBox (2026-11-25)
    for kind in ("CheckBox", "ListItem", "Button"):
        if click_control(server, "DHCP", kind, timeout=1.0):
            print("DHCP item:", kind)
            hit = True
            break
    if not hit:
        print("DHCP item not found")
    time.sleep(0.3)
    texts = []
    for el in uia_window(server).descendants():
        try:
            t = el.window_text()
        except Exception:
            continue
        if t and len(t) < 200:
            texts.append(t)
    w = find_windows(server)[0]
    activate(w)
    ctypes.windll.user32.SetCursorPos(w.left + w.width // 2, w.top + 12)
    time.sleep(0.3)
    path = capture_window(server, filename)
    if close:
        print("closed:", close_device(server))
    return path, "\n".join(texts)


def capture_web(pc, url, filename, close=True, expect=None):
    """ex_2-3 item 7: Desktop -> Web Browser, open `url`, shoot the window.

    Returns (path, text of the page as UIA shows it) so the caller can check the content.
    """
    if not open_device(pc):
        print("could not open the window of", pc)
        return None, ""
    print("Desktop tab:", click_control(pc, "Desktop", "TabItem"))
    print("an open app closed first:", close_applet(pc))
    print("Web Browser button:", click_control(pc, "Web Browser", "Button"))
    # A new browser freezes all of Packet Tracer for about 7 s (2026-11-25: the first UIA query
    # took 7-8 s, and a fast forward sent meanwhile also waited 7 s), every time it opens.
    # Nothing found to avoid it; the loop below just waits for the URL box.
    win = uia_window(pc)
    edits = []
    end = time.time() + 4.0  # was a fixed 1.0 s
    while not edits and time.time() < end:
        edits = [e for e in win.descendants(control_type="Edit") if e.is_visible()]
        if not edits:
            time.sleep(0.2)
    print("edits:", [(e.element_info.class_name, e.window_text()[:40]) for e in edits])
    if not edits:
        return None, ""
    url_box = edits[0]
    url_box.set_edit_text(url)
    go = click_control(pc, "Go", "Button")
    print("Go:", go)
    # was a fixed 4 s: fast forward the clock (the page comes in simulated time), then read the
    # page text until it stops changing
    run("ipc.appWindow().getRealtimeToolbar().fastForwardTime(); 'ff'")

    def page_text():
        texts = []
        for el in win.descendants():
            try:
                t = el.window_text()
            except Exception:
                continue
            if t and len(t) < 400:
                texts.append(t)
        return "\n".join(texts)

    page, last = "", None
    end = time.time() + 8.0
    while time.time() < end:
        page = page_text()
        if expect and expect in page:  # the text the caller checks for: no second read needed
            break
        if page == last and "Packet Tracer" in page:
            break
        last = page
        time.sleep(0.3)
    path = capture_window(pc, filename)
    print("captured:", path)
    print("browser closed:", close_applet(pc))
    if close:
        print("closed:", close_device(pc))
    return path, page
