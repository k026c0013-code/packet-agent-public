"""Take the 20 evidence screenshots of the assignment (HANDOFF section 22-1) in one go.

Usage (loader.js running, the network built, Packet Tracer maximized, Select mode,
nobody touching the mouse or keyboard until it finishes):
    python shoot_all.py 9999                 # all of 1..20
    python shoot_all.py 9999 --only 12,17    # retake some items
    python shoot_all.py 9999 --no-router-setup
    python shoot_all.py S1234567 --ex 3-2    # ex_3-2: items 1..7 (see plan_3_2)
    python shoot_all.py S1234567 --ex 4-1    # ex_4-1: items 1..23 (see plan_4_1)
    python shoot_all.py S1234567 --ex 2-1    # also 2-3, 3-1, 3-3 (networks from build_spec.py)

 1      workspace + whoami in this PC's own Command Prompt (real desktop screenshot)
 2-7    pc_01..06: ipconfig /renew
 8-11   rt_01: show ip route / show ip interface brief / show running-config / show startup-config
 12-16  pc_01 -> pc_02, pc_03, svr_01, 192.168.51.254, 192.168.62.254
 17-20  pc_01 -> pc_04, pc_05, pc_06, svr_02
Ping rule: if the first run has "Request timed out", run it again and shoot the second run.

Before the shots the router gets its hostname (requirement 3) and running-config is saved
to startup-config (needed for item 11). Images and manifest.json (item, file, command,
output, PASS/FAIL) go to out/evidence_<sid>/.
"""
import ctypes
import ctypes.wintypes
import json
import re
import subprocess
import sys
import time
from pathlib import Path

import mss
import mss.tools

import pt_gui
from screen import OUT, bring_to_front, evidence_dir, find_windows, is_locked, keep_awake


def arg(flag, default=None):
    if flag in sys.argv:
        i = sys.argv.index(flag)
        if i + 1 < len(sys.argv):
            return sys.argv[i + 1]
    return default


def device_names():
    status, body = pt_gui.run(
        "var n = ipc.network(); var o = []; "
        "for (var i = 0; i < n.getDeviceCount(); i++) { o.push(n.getDeviceAt(i).getName()); } o.join(',');"
    )
    return body.split(",") if status == "OK" else []


def host_ip(dev):
    status, body = pt_gui.run(
        f"ipc.network().getDevice({pt_gui.q(dev)}).getPort('FastEthernet0').getIpAddress();"
    )
    return body.strip() if status == "OK" else ""


# ---------------------------------------------------------------- router
def prepare_router(rt):
    """Set the hostname and save running-config to startup-config (commands from exp10)."""
    if not pt_gui.ready_privileged(rt):
        print("router: could not reach the # prompt")
        return False
    _, name = pt_gui.run(f"ipc.network().getDevice({pt_gui.q(rt)}).getHostName()")
    if name.strip() != rt:
        for cmd in ("configure terminal", "hostname " + rt, "end"):
            pt_gui.send(rt, cmd)
            time.sleep(1.5)
    pt_gui.send(rt, "copy running-config startup-config")
    time.sleep(3)
    if "Destination filename" in pt_gui.output(rt)[-200:]:
        pt_gui.send(rt, "")  # accept [startup-config]
        time.sleep(4)
    _, name = pt_gui.run(f"ipc.network().getDevice({pt_gui.q(rt)}).getHostName()")
    ok = name.strip() == rt and "[OK]" in pt_gui.output(rt)[-300:]
    print(f"router: hostname={name.strip()} saved={'[OK]' in pt_gui.output(rt)[-300:]}")
    return ok


# ---------------------------------------------------------------- item 1
def top_windows():
    """{hwnd: title} of visible top-level windows."""
    import pygetwindow as gw

    return {w._hWnd: w.title for w in gw.getAllWindows() if w.title and w.width > 0}


def shoot_whoami(path):
    """Workspace + this PC's own Command Prompt running whoami, as one desktop screenshot.

    - conhost.exe is started explicitly: with Windows Terminal as the default terminal a plain
      `cmd` may open as a tab of an existing Terminal window, and closing it could close that.
    - the title is set to the usual "コマンド プロンプト". Windows adds "管理者: " in front when
      this script runs elevated (Claude Code did on 2026-10-25); run it from a normal shell
      for the submission. (runas /trustlevel kept "管理者:" and added a long note, so not used.)
    - "whoami" is typed into the window with WM_CHAR, which bypasses the Japanese IME, so the
      shot shows the prompt, the typed command and its output like a manual run.
    """
    user32 = ctypes.windll.user32
    before = set(top_windows())
    subprocess.Popen(
        ["conhost.exe", "cmd.exe", "/k", "title コマンド プロンプト& mode con: cols=72 lines=10"],
        cwd=str(Path.home()),
    )
    hwnd = None
    for _ in range(30):
        time.sleep(0.5)
        new = {h: t for h, t in top_windows().items() if h not in before and ("cmd.exe" in t or "コマンド プロンプト" in t)}
        if new:
            hwnd = next(iter(new))
            break
    if hwnd is None:
        print("whoami window did not appear")
        return None, ""
    time.sleep(1.5)  # let `mode con` resize it

    pt_gui.activate(pt_gui.pt_window())
    rect = ctypes.wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    w, h = rect.right - rect.left, rect.bottom - rect.top
    sw, sh = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
    x, y = sw - w - 40, sh - h - 220  # bottom right, over the empty part of the workspace
    user32.SetWindowPos(hwnd, 0, x, y, 0, 0, 0x0001 | 0x0004)  # SWP_NOSIZE | SWP_NOZORDER

    import pygetwindow as gw

    win = next(g for g in gw.getAllWindows() if g._hWnd == hwnd)
    if not bring_to_front(win, settle=0.5):
        print("warning: whoami window is not in front")
    # Not reliable: on 2026-10-27 the shot showed "smartwhoami" (and "^[" + "hoami" when an Esc
    # was sent first). Check item 1 by eye, or take it by hand (HANDOFF section 24).
    for ch in "whoami\r":
        user32.PostMessageW(hwnd, 0x0102, ord(ch), 0)  # WM_CHAR
        time.sleep(0.05)
    time.sleep(1.5)
    user32.SetCursorPos(x + w // 2, y + 10)  # park the cursor on its title bar (no tooltips)
    time.sleep(0.5)

    sct_class = getattr(mss, "MSS", None) or mss.mss
    with sct_class() as sct:
        img = sct.grab(sct.monitors[1])
    mss.tools.to_png(img.rgb, img.size, output=str(path))
    who = subprocess.run(["whoami"], capture_output=True, text=True, check=False).stdout.strip()
    user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE: only this conhost window
    time.sleep(1.5)  # item 2 failed to open its window when clicked while this was closing
    return path, who


# ---------------------------------------------------------------- items 2..20
def renew(dev):
    """ipconfig /renew; once more if the address is still 0.0.0.0 (HANDOFF section 5)."""
    out = ""
    for attempt in (1, 2):
        out = pt_gui.run_command(dev, "ipconfig /renew", ff=True)
        m = re.search(r"IP Address\.*: (\S+)", out)
        ip = m.group(1) if m else ""
        if ip and ip != "0.0.0.0":
            return out, attempt, True, f"IP {ip}"
        time.sleep(5)
    return out, 2, False, "no address (0.0.0.0)"


def ipconfig(dev):
    """Plain ipconfig (ex_3-2 items 2-5); the build step already ran ipconfig /renew."""
    out = pt_gui.run_command(dev, "ipconfig")
    m = re.search(r"IP(?:v4)? Address\.*: (\S+)", out)
    ip = m.group(1) if m else ""
    if ip and ip != "0.0.0.0":
        return out, 1, True, f"IP {ip}"
    return out, 1, False, "no address (0.0.0.0)"


def ping(dev, target, twice=False):
    """Ping; if the first run has a timeout, ping again and keep the second run (assignment rule).
    twice=True always runs it twice (ex_3-3 item 9: "⑨を2回実行し、2回目")."""
    out = pt_gui.run_command(dev, "ping " + target, ff=True)
    attempts = 1
    if twice or "Request timed out" in out:
        out = pt_gui.run_command(dev, "ping " + target, ff=True)
        attempts = 2
    m = re.search(r"Sent = (\d+), Received = (\d+), Lost = (\d+)", out)
    if not m:
        return out, attempts, False, "no ping statistics"
    sent, recv, lost = map(int, m.groups())
    note = f"sent {sent} received {recv} lost {lost}"
    return out, attempts, lost == 0 and recv > 0, note


def show(rt, cmd):
    """Checks the content, not only that a prompt came back: on 2026-10-25 a run passed items
    8-11 with the hostname still "Router" and "startup-config is not present"."""
    out = pt_gui.run_command(rt, cmd)
    problems = []
    if not out.rstrip().endswith(rt + "#"):
        problems.append(f"prompt is not {rt}#")
    if "% Invalid" in out or "not present" in out:
        problems.append("error in output")
    if "config" in cmd and f"hostname {rt}" not in out:
        problems.append(f"no 'hostname {rt}'")
    return out, 1, not problems, "; ".join(problems)


def term_show(pc, rt, cmd):
    """ex_4-1: a show command on the router, seen in the PC's Terminal (console cable).

    The command goes in through the router's console line (the Terminal shows that same
    line). Checks the content: prompt, no IOS error, and what each command must show.
    """
    pt_gui.ready_privileged(rt)
    # A fresh prompt first: a %LINEPROTO message printed after the last prompt left the command
    # line without "Tokyo#" in the shot (2026-11-10)
    pt_gui.send(rt, "")
    out = pt_gui.run_command(rt, cmd)
    # run_command sometimes returned early with an empty or cut output (2026-11-17, ⑥⑩⑬), and
    # once the command line itself was missing from the console. Read the console again until
    # it is quiet and ends with the prompt; type the command again if its line is not there.
    # Never type the command again here: a retry tripled the output and pushed the first
    # commands out of the Terminal's 200 lines (2026-11-17). Only read the console again.
    last = None
    for _ in range(150):
        time.sleep(0.1)  # was 1.0 s x 15; two equal reads in a row = quiet
        full = pt_gui.output(rt)
        if full and full == last and full.rstrip().endswith(rt + "#"):
            break
        last = full
    i = full.rfind(rt + "#" + cmd)
    if i >= 0:
        out = full[i:]
    return check_show(rt, cmd, out)


def show_block(full, rt, cmd):
    """The text of the last `rt#cmd` in a console, up to and including the next `rt#` prompt."""
    i = full.rfind(rt + "#" + cmd)
    if i < 0:
        return ""
    j = full.find("\n" + rt + "#", i + len(rt) + 1 + len(cmd))
    return full[i:] if j < 0 else full[i:j + 1 + len(rt) + 1]


def cli_steps(lists):
    """Type command k into every console at once, turn every --More-- page, then command k+1.
    One call per step (+ one per page turn) for all routers together. Packet Tracer's IOS has
    no `terminal length 0` (2026-11-25: "% Invalid input"), so long output stops at --More--
    and the next command's first letter would turn the page ("how ip protocols")."""
    from build_spec import cli_send

    js_more = ("var R = []; __N__.forEach(function (n) { if (/--More--\\s*$/.test(String("
               "ipc.network().getDevice(n).getCommandLine().getOutput()))) R.push(n); }); JSON.stringify(R)")
    for k in range(max((len(v) for v in lists.values()), default=0)):
        cli_send({rt: [cmds[k]] for rt, cmds in lists.items() if k < len(cmds)})
        for _ in range(30):
            status, body = pt_gui.run(js_more.replace("__N__", json.dumps(list(lists))))
            more = json.loads(body) if status == "OK" else []
            if not more:
                break
            cli_send({rt: [" "] for rt in more})


def term_show_all(batches):
    """term_show for many routers at once (2026-11-25): every router to "#" together, the show
    commands step by step on all routers together (cli_steps), one call reads every console,
    the same checks as term_show. Was ~2.6 s per router, one call per read/send.
    batches: {rt: [cmd, ...]}. Returns {rt: {cmd: (out, attempts, ok, note)}}."""
    from build_spec import ready_all

    ready = set(ready_all(list(batches)))
    # a bare prompt before every command, as term_show sent it: a %LINEPROTO message after the
    # last prompt cut "Tokyo#" (2026-11-10), and each shot ends on a bare prompt line (⑦ of
    # ex_6-3 lost it when only the first command had one, 2026-11-25)
    cli_steps({rt: [x for c in cmds for x in ("", c)] for rt, cmds in batches.items() if rt in ready})
    status, body = pt_gui.run("var R = {}; " + json.dumps(list(batches)) + ".forEach(function (n) {"
                              " R[n] = String(ipc.network().getDevice(n).getCommandLine().getOutput()); });"
                              " JSON.stringify(R)", timeout=60)
    full = json.loads(body) if status == "OK" else {}
    results = {}
    for rt, cmds in batches.items():
        results[rt] = {}
        for cmd in cmds:
            if rt not in ready:
                results[rt][cmd] = ("", 1, False, f"{rt}: could not reach the # prompt")
            else:
                results[rt][cmd] = check_show(rt, cmd, show_block(full.get(rt, ""), rt, cmd))
    return results


def check_show(rt, cmd, out):
    problems = []
    if not out:
        problems.append("command not found in the console")
    if not out.rstrip().endswith(rt + "#"):
        problems.append(f"prompt is not {rt}#")
    if "% Invalid" in out or "% Incomplete" in out or "% Ambiguous" in out:
        problems.append("error in output")
    expect = {
        "section hostname": [f"hostname {rt}"],
        # "0/" covers both ISR4331 (Gi0/0/0) and 1941 / 2911 (Gi0/0) port names (ex_6-2)
        # (819HGW of ex_7-1: "GigabitEthernet0", no slash)
        "section interface": ["interface GigabitEthernet0", "ip address"],
        "brief": ["GigabitEthernet0/0/0", "up"],
        "g0/0/0": ["GigabitEthernet0/0/0 is up, line protocol is up"],
        "g0/0/1": ["GigabitEthernet0/0/1 is up, line protocol is up"],
    }
    if "show ip route" in cmd and "R    " not in out and "S    " not in out:
        problems.append("no learned route (R / S)")  # RIP (4-1..6-3) or static (7-1)
    for key, needles in expect.items():
        if key in cmd:
            problems += [f"no '{n.strip()}'" for n in needles if n not in out]
    return out, 1, not problems, "; ".join(problems)


SHOW_4_1 = ("show running-config | section hostname", "show running-config | section interface",
            "show ip route", "show ip interface brief", "show interfaces g0/0/0",
            "show interfaces g0/0/1")


def plan_4_1(sid, ips):
    """Captions follow the wording of the ex_4-1 assignment (assignments/ex_4-1.txt)."""
    pc1, pc2 = f"pc_{sid}_01", f"pc_{sid}_02"
    items = [(1, "構成したネットワークのワークスペースとwhoamiコマンドの実行結果", "whoami", None, None)]
    no = 2
    for pc, rt in ((pc1, "Tokyo"), (pc2, "Osaka")):
        for cmd in SHOW_4_1:
            items.append((no, f"{pc}のTerminalを使用して{rt}へ接続し、{cmd}を実行した結果",
                          "term", pc, (rt, cmd)))
            no += 1
    pings = [(pc1, "同じネットワークのデフォルトゲートウェイ", "192.168.25.254"),
             (pc1, "192.168.8.254", "192.168.8.254"), (pc1, "192.168.8.253", "192.168.8.253"),
             (pc1, "192.168.6.254", "192.168.6.254"), (pc1, pc2, "192.168.6.1"),
             (pc2, "同じネットワークのデフォルトゲートウェイ", "192.168.6.254"),
             (pc2, "192.168.8.253", "192.168.8.253"), (pc2, "192.168.8.254", "192.168.8.254"),
             (pc2, "192.168.25.254", "192.168.25.254"), (pc2, pc1, "192.168.25.1")]
    for src, label, ip in pings:
        items.append((no, f"{src}から{label}へ疎通確認を行った結果", "ping", src, ip))
        no += 1
    return items


# The wording of the ex_5-1 assignment for each show command (double spaces as in the text).
SHOW_5_1_TEXT = ("show  running-config |  section  hostname", "show  running-config |  section  interface",
                 "show ip route", "show ip interface brief", "show interfaces  g0/0/0",
                 "show interfaces  g0/0/1")


def plan_5_1(sid, ips):
    """【演習課題5-1】 (assignments/ex_5-1.txt): ① is the workspace only (no whoami in the text),
    ②..⑬ as ex_4-1 on Building-1 / Building-2, then three pings.

    The captions quote the assignment as it is, "pc_XXXX_01" included: the teacher's example
    (attachments/ex_5-1_rei.pdf) does, and the grading asks for captions taken from the text.
    """
    pc1, pc2 = f"pc_{sid}_01", f"pc_{sid}_02"
    items = [(1, "構成したネットワークのワークスペース", "workspace", None, None)]
    no = 2
    for n, pc, rt in ((1, pc1, "Building-1"), (2, pc2, "Building-2")):
        for cmd, text in zip(SHOW_4_1, SHOW_5_1_TEXT):
            items.append((no, f"pc_XXXX_0{n}のTerminalを使用して{rt}へ接続し、\n　{text}を実行した結果",
                          "term", pc, (rt, cmd)))
            no += 1
    items += [
        (14, "pc_XXXX_01から同じネットワークの\n　デフォルトゲートウェイへ疎通確認を行った結果", "ping", pc1, "192.168.100.1"),
        (15, "pc_XXXX_01からpc_XXXX_02へ疎通確認を行った結果", "ping", pc1, "192.168.120.2"),
        (16, "pc_XXXX_02から同じネットワークの\n　デフォルトゲートウェイへ疎通確認を行った結果", "ping", pc2, "192.168.120.1"),
    ]
    return items


def plan_5_2(sid, ips):
    """【演習課題5-2】 (assignments/ex_5-2.txt). Captions as in the text (its ⑧..⑩ write the
    target as "pc_XXXX-02" with a hyphen)."""
    pc = {n: f"pc_{sid}_0{n}" for n in (1, 2, 3, 4)}
    term = "pc_XXXX_0{n}のTerminalを使用して{rt}へ接続し、\n　{text}を実行した結果"
    items = [(1, "構成したネットワークのワークスペース", "workspace", None, None)]
    for no, n, rt in ((2, 1, "Building-1"), (3, 2, "Building-2"), (4, 3, "Building-3"), (5, 4, "Building-6")):
        items.append((no, term.format(n=n, rt=rt, text="show ip route"), "term", pc[n], (rt, "show ip route")))
    items.append((6, term.format(n=3, rt="Building-3", text=SHOW_5_1_TEXT[0]), "term", pc[3],
                  ("Building-3", SHOW_4_1[0])))
    items.append((7, term.format(n=4, rt="Building-6", text=SHOW_5_1_TEXT[1]), "term", pc[4],
                  ("Building-6", SHOW_4_1[1])))
    for no, n, ip in ((8, 2, "192.168.120.2"), (9, 3, "192.168.140.2"), (10, 4, "192.168.160.2")):
        items.append((no, f"pc_XXXX_01からpc_XXXX-0{n}へ疎通確認を行った結果", "ping", pc[1], ip))
    return items


# 6-1, 6-2, 6-3 (and new exercises): exercises.py (2026-11-25)


def shoot_workspace(path, devices=None, ptc=None):
    """The workspace as a screenshot (no whoami window). With `devices`, only the part of the
    workspace around those devices (the teacher's ex_5-1 example shows just the network).
    With ptc (pt_control.PT) the device windows are hidden instead of closed."""
    for n in device_names():  # no device dialog over the workspace
        if find_windows(n):
            ptc.hide(n) if ptc else pt_gui.close_device(n)
    if ptc:
        ptc._wait_hidden()
    pt = pt_gui.pt_window()
    pt_gui.activate(pt)
    print("selection cleared:", pt_gui.clear_selection(pt))
    time.sleep(0.6)
    sct_class = getattr(mss, "MSS", None) or mss.mss
    with sct_class() as sct:
        region = sct.monitors[1]
        if devices:
            pts = [pt_gui.device_point(d, pt) for d in devices]
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            left, top = int(min(xs) - 140), int(min(ys) - 60)
            region = {"left": max(left, pt.left), "top": max(top, pt.top),
                      "width": int(max(xs) + 140) - left, "height": int(max(ys) + 85) - top}
            ctypes.windll.user32.SetCursorPos(region["left"] + region["width"] + 150, region["top"] + region["height"] + 150)
            time.sleep(0.5)
        img = sct.grab(region)
    mss.tools.to_png(img.rgb, img.size, output=str(path))
    return path


def pc_list(sid, spec):
    if spec.get("pc_names"):
        return spec["pc_names"](sid)
    return [f"pc_{sid}_0{i}" for i in range(1, spec["pcs"] + 1)]


def run_cropped(sid, ex, spec, folder, only):
    """ex_5-1 style (teacher's example, 2026-11-17): every shot shows the window from its title
    bar down to the end of one command's output, nothing else.

    A console cannot be cleared, and the view cannot scroll past its end, so the command line
    reaches the top only when enough lines follow it. So: run ALL the commands of a console
    first, then scroll back to each command and shoot down to the end of its output.
    """
    t0 = time.time()
    manifest = {}
    if only and (folder / "manifest.json").exists():  # --only: keep the other items
        manifest = {e["no"]: e for e in json.loads((folder / "manifest.json").read_text(encoding="utf-8"))}
    rel = lambda f: str(f.relative_to(OUT))  # noqa: E731

    def record(no, title, dev, cmd, path, attempts, ok, note, out):
        ok = bool(ok and path is not None)
        manifest[no] = {"no": no, "title": title, "device": dev, "command": cmd,
                        "file": str(path) if path else None, "attempts": attempts,
                        "ok": ok, "note": note, "output": out}
        print(f"{no:02d} -> {'PASS' if ok else 'FAIL'} ({note}) [{time.time() - t0:.0f} s from start]", flush=True)
        # saved after every shot: a crash at ⑭ of ex_6-2 (2026-11-24) lost ①..⑬
        (folder / "manifest.json").write_text(
            json.dumps([manifest[k] for k in sorted(manifest)], ensure_ascii=False, indent=2), encoding="utf-8")

    plan_items = spec["plan"](sid, {})
    by_pc = {}
    gui_items = []  # workspace / dhcp / web: screen only
    for no, title, kind, dev, extra in plan_items:
        if only and no not in only:
            continue
        if kind in ("workspace", "dhcp", "web"):
            gui_items.append((no, title, kind, dev, extra))
        else:
            by_pc.setdefault((dev, kind), []).append((no, title, extra))

    # The router console keeps only about 105 lines (measured 2026-11-17: 105 lines, 4671
    # chars), and the six show commands print about 120: run in one go, the first three were
    # gone before the shots. So two batches per router, each followed by a filler that gives
    # the last command of the batch the ~39 lines it needs below it to reach the top of a
    # 953 px window (show interfaces = 33 lines, show ip protocols = 21).
    term_batches = []
    first_filler = spec.get("filler", "show interfaces g0/0/0")  # 1941 / 2911 have no g0/0/0
    for (pc, kind), entries in by_pc.items():
        if kind in ("term", "cli"):  # cli: the router's own CLI tab (ex_6-2 ②, CenterRT)
            term_batches.append((pc, kind, entries[:4], first_filler))
            term_batches.append((pc, kind, entries[4:], "show ip protocols"))
    term_batches = [b for b in term_batches if b[2]]

    def batch_commands(pc, entries, filler):
        rt = entries[0][2][0]
        results = {no: term_show(pc, rt, cmd) for no, _t, (_rt, cmd) in entries}
        pt_gui.send(rt, "")  # a bare prompt line ends the last command's shot (as in the example)
        pt_gui.run_command(rt, filler)
        pt_gui.run_command(rt, "show arp")  # a few lines more: ⑤⑪ were one line short without it
        if spec.get("filler"):  # show ip protocols is shorter than show interfaces (ex_6-2)
            pt_gui.run_command(rt, "show ip interface brief")
        return results

    def ping_commands(pc, entries):
        results = {}
        for no, _t, ip in entries:  # all pings first
            results[no] = ping(pc, ip)
            pt_gui.send(pc, "")  # a bare "C:\>" line ends the shot (as in the example)
            time.sleep(0.2)
        # Lines after the last ping, so that it can be scrolled to the top too (cut off the shot).
        pt_gui.run_command(pc, "ipconfig /all")
        pt_gui.run_command(pc, "ipconfig")
        return results

    # Commands first, all of them, then only screen work (the user's idea, 2026-11-25: the shots
    # waited for the commands of the next device). Every console is separate, so the commands
    # of one device do not disturb the shots of another. Only a second batch on the same
    # router must wait: it would push the first batch out of that console.
    t_cmd = time.time()
    pre = {}
    first = {}  # the first batch of each router: all routers in a few calls (term_show_all)
    for i, (pc, kind, entries, filler) in enumerate(term_batches):
        first.setdefault(entries[0][2][0], i)
    if first:
        shown = term_show_all({term_batches[i][2][0][2][0]: [cmd for _no, _t, (_rt, cmd) in term_batches[i][2]]
                               for i in first.values()})
        fill = ["", "show arp"] + (["show ip interface brief"] if spec.get("filler") else [])
        # a bare prompt ends the last command's shot; then the filler lines below it
        cli_steps({rt: [fill[0], term_batches[i][3]] + fill[1:] for rt, i in first.items()})
        for rt, i in first.items():
            pre[("term", i)] = {no: shown[rt][cmd] for no, _t, (_rt, cmd) in term_batches[i][2]}
    print(f"[time] router commands: {time.time() - t_cmd:.1f} s", flush=True)
    ping_pre = {pc: ping_commands(pc, entries) for (pc, kind), entries in by_pc.items() if kind == "ping"}
    print(f"[time] all commands first: {time.time() - t_cmd:.1f} s", flush=True)

    # Screen work through pt_control.PT (HANDOFF 46): windows hidden, not closed (a retake in the
    # same Packet Tracer session shows them again in ~0.17 s), one place per screen, one retry.
    from pt_control import PT
    ptc = PT()

    for no, title, kind, dev, extra in gui_items:
        if kind == "workspace":
            file = folder / f"{no:02d}_workspace.png"
            extra = spec["ws_extra"](sid) if spec.get("ws_extra") else []  # servers at the edge
            path = shoot_workspace(file, spec["routers"] + pc_list(sid, spec) + extra, ptc)
            record(no, title, None, "", path, 1, True, "workspace (network part)", "")
        elif kind == "dhcp":  # ex_6-3 ②: the server's DHCP page
            file = folder / f"{no:02d}_dhcp_{dev}.png"
            for attempt in (1, 2):
                path, text = ptc.dhcp(dev, rel(file))
                ok = path is not None and ".11" in text and "serverPool" in text
                if ok:
                    break
            record(no, title, dev, "Services > DHCP", path, attempt, ok,
                   "dhcp page" if ok else "DHCP page not confirmed (serverPool / .11)", text[:500])
        elif kind == "web":  # ex_6-3 ⑤: the PC's Web Browser
            file = folder / f"{no:02d}_web_{dev}.png"
            for attempt in (1, 2):
                path, page = ptc.web(dev, extra, rel(file), expect="作業者")
                ok = path is not None and "作業者" in page
                if ok:
                    break
            record(no, title, dev, "browser " + extra, path, attempt, ok,
                   "page shown" if ok else "page text not confirmed (作業者)", page[:500])

    def shoot_console(dev, screen, shots):
        """shots: [(no, title, command line, prompt, result, cmd)]. One retry for the shots
        that did not crop (the window shown again first)."""
        todo = list(shots)
        done = set()
        for attempt in (1, 2):
            if not ptc.show(dev, screen):
                print("could not bring up", screen, "on", dev)
                continue
            left = []
            for no, title, line, prompt, (out, attempts, ok, note), cmd in todo:
                file = folder / f"{no:02d}_{'ping' if screen == 'cmd' else screen}_{dev}.png"
                path, cropped = pt_gui.capture_cropped(dev, rel(file), line, prompt)
                if not cropped and attempt == 1:
                    left.append((no, title, line, prompt, (out, attempts, ok, note), cmd))
                    continue
                record(no, title, dev, cmd, path, attempts, ok and cropped,
                       (note + "; " if note else "") + ("cropped" if cropped else "NOT cropped (whole window)")
                       + ("; shot retried" if attempt == 2 else ""), out)
                done.add(no)
            ptc.leave(dev, screen)
            if not left:
                return
            todo = left
        for no, title, _line, _p, (out, attempts, _ok, note), cmd in todo:  # window never came up
            if no not in done:
                record(no, title, dev, cmd, None, attempts, False, "window did not come up", out)

    for i, (pc, kind, entries, filler) in enumerate(term_batches):
        rt = entries[0][2][0]
        results = pre.get(("term", i)) or batch_commands(pc, entries, filler)
        shoot_console(pc, kind, [(no, title, cmd, rt + "#", results[no], cmd)
                                 for no, title, (_rt, cmd) in entries])

    for (pc, kind), entries in by_pc.items():
        if kind == "ping":
            shoot_console(pc, "cmd", [(no, title, "ping " + ip, "C:\\>", ping_pre[pc][no], "ping " + ip)
                                      for no, title, ip in entries])

    ptc.save_log(folder / "ops_log.json")
    (folder / "manifest.json").write_text(
        json.dumps([manifest[k] for k in sorted(manifest)], ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n===== summary")
    for k in sorted(manifest):
        e = manifest[k]
        print(f"{k:02d} {'PASS' if e['ok'] else 'FAIL'}  {e['note']}  {e['file']}")
    return 0 if len(manifest) == len(plan_items) and all(e["ok"] for e in manifest.values()) else 2


def plan(sid, ips):
    pc = [f"pc_{sid}_0{i}" for i in range(1, 7)]
    svr = [f"svr_{sid}_0{i}" for i in (1, 2)]
    rt = f"rt_{sid}_01"
    items = [(1, "ネットワークのワークスペースと、自分のPCのコマンドプロンプトでの whoami の実行結果",
              "whoami", None, None)]
    for i in range(6):
        items.append((2 + i, f"{pc[i]} のコマンドプロンプトで ipconfig /renew", "renew", pc[i], None))
    for i, cmd in enumerate(("show ip route", "show ip interface brief",
                             "show running-config", "show startup-config")):
        items.append((8 + i, f"{rt} のCLIで {cmd}", "show", rt, cmd))
    targets = [(pc[1], ips.get(pc[1], "")), (pc[2], ips.get(pc[2], "")),
               (svr[0], "192.168.51.252"), ("デフォルトゲートウェイ", "192.168.51.254"),
               ("192.168.62.0/24 のデフォルトゲートウェイ", "192.168.62.254"),
               (pc[3], ips.get(pc[3], "")), (pc[4], ips.get(pc[4], "")),
               (pc[5], ips.get(pc[5], "")), (svr[1], "192.168.62.252")]
    for i, (label, ip) in enumerate(targets):
        items.append((12 + i, f"{pc[0]} から {label}({ip})への疎通確認", "ping", pc[0], ip))
    return items


def plan_3_2(sid, ips):
    """Captions follow the wording of the ex_3-2 assignment."""
    pc = [f"pc_{sid}_0{i}" for i in range(1, 5)]
    svr, rt = f"svr_{sid}_01", f"rt_{sid}_01"
    items = [(1, "構成したネットワークのワークスペースとwhoamiコマンドの実行結果", "whoami", None, None)]
    for i in range(4):
        items.append((2 + i, f"{pc[i]}のCommand Promptでipconfigを実行した結果", "ipconfig", pc[i], None))
    items.append((6, f"{pc[0]}から{svr}へ疎通確認を行った結果", "ping", pc[0], "192.168.180.250"))
    items.append((7, f"{pc[0]}から{rt}へ疎通確認を行った結果", "ping", pc[0], "192.168.180.254"))
    return items


def _first(sid):
    return [(1, "構成したネットワークのワークスペースとwhoamiコマンドの実行結果", "whoami", None, None)]


def plan_2_1(sid, ips):
    """【演習課題2-1】 (captions as in the assignment; its ④ says "kXXXcXXXX_02", the PC name)."""
    pc1, pc2 = f"pc_{sid}_01", f"pc_{sid}_02"
    return _first(sid) + [
        (2, f"{pc1}のCommand Promptでipconfigを実行した結果", "ipconfig", pc1, None),
        (3, f"{pc2}のCommand Promptでipconfigを実行した結果", "ipconfig", pc2, None),
        (4, f"{pc1}から{pc2}へ疎通確認を行った結果", "ping", pc1, "192.168.1.101")]


def plan_2_3(sid, ips):
    """【演習課題2-3】: renew on 4 PCs, ping the server, the server's page in pc_01's browser."""
    pcs = [f"pc_{sid}_0{i}" for i in range(1, 5)]
    svr = f"svr_{sid}_01"
    items = _first(sid)
    for i, p in enumerate(pcs):
        items.append((2 + i, f"{p}のCommand Promptでipconfig /renewを実行した結果", "renew", p, None))
    items.append((6, f"{pcs[0]}から{svr}へ疎通確認を行った結果", "ping", pcs[0], "192.168.8.254"))
    items.append((7, f"{pcs[0]}のWebブラウザから{svr}へ接続した結果", "web", pcs[0],
                  "http://192.168.8.254"))
    return items


def plan_3_1(sid, ips):
    pc1, rt = f"pc_{sid}_01", f"rt_{sid}_01"
    return _first(sid) + [
        (2, f"{pc1}のCommand Promptでipconfigを実行した結果", "ipconfig", pc1, None),
        (3, f"{pc1}から{rt}へ疎通確認を行った結果", "ping", pc1, "192.168.69.254")]


def plan_3_3(sid, ips):
    """【演習課題3-3】. ⑤⑥ may show only the Gi0/0 and Gi0/1 interface part: the shot starts at
    that line. ⑨ is always run twice (the assignment says so)."""
    pc1, pc2, rt = f"pc_{sid}_01", f"pc_{sid}_02", f"rt_{sid}_01"
    iface = "interface GigabitEthernet0/0"
    return _first(sid) + [
        (2, f"{pc1}のCommand Promptでipconfigを実行した結果", "ipconfig", pc1, None),
        (3, f"{pc2}のCommand Promptでipconfigを実行した結果", "ipconfig", pc2, None),
        (4, f"{rt}のCLIでshow ip routeを実行した結果", "show", rt, "show ip route"),
        (5, f"{rt}のCLIでshow running-configを実行した結果", "show", rt, "show running-config", iface),
        (6, f"{rt}のCLIでshow startup-configを実行した結果", "show", rt, "show startup-config", iface),
        (7, f"{pc1}から同じネットワークのデフォルトゲートウェイへ疎通確認を行った結果", "ping", pc1,
         "192.168.30.254"),
        (8, f"{pc1}から192.168.60.0/24のデフォルトゲートウェイへ疎通確認を行った結果", "ping", pc1,
         "192.168.60.254"),
        (9, f"{pc1}から{pc2}へ疎通確認を行った結果", "ping2", pc1, "192.168.60.1")]


# per assignment: hosts to check, item plan, whether the router needs hostname + save
EXERCISES = {
    "3-4": {"pcs": 6, "svrs": 2, "switches": [], "plan": plan, "router_setup": True},
    "3-2": {"pcs": 4, "svrs": 1, "switches": ["sw_{sid}_01"], "plan": plan_3_2, "router_setup": False},
    # ex_4-1: build_network.py already set the hostnames, addresses and RIP and saved them
    "4-1": {"pcs": 2, "svrs": 0, "switches": [], "routers": ["Tokyo", "Osaka"], "plan": plan_4_1,
            "router_setup": False},
    "5-1": {"pcs": 2, "svrs": 0, "switches": [], "routers": ["Building-1", "Building-2"],
            "plan": plan_5_1, "router_setup": False, "cropped": True},
    "5-2": {"pcs": 4, "svrs": 0, "switches": [],
            "routers": ["Building-1", "Building-2", "Building-3", "Building-6"],
            "plan": plan_5_2, "router_setup": False, "cropped": True},
    # built by build_spec.py (hostnames, addresses and `write` already done there)
    "2-1": {"pcs": 2, "svrs": 0, "switches": [], "routers": [], "plan": plan_2_1, "router_setup": False},
    "2-3": {"pcs": 4, "svrs": 1, "switches": ["Switch0"], "routers": [], "plan": plan_2_3,
            "router_setup": False},
    "3-1": {"pcs": 1, "svrs": 0, "switches": [], "plan": plan_3_1, "router_setup": False},
    "3-3": {"pcs": 2, "svrs": 0, "switches": [], "plan": plan_3_3, "router_setup": False},
}
# one table per exercise from 6-1 on (exercises.py)
from exercises import EX as _EX, shoot_spec as _shoot_spec  # noqa: E402

EXERCISES.update({_k: _shoot_spec(_e) for _k, _e in _EX.items()})


def main():
    if len(sys.argv) < 2 or sys.argv[1].startswith("--"):
        print(__doc__)
        return 1
    sid = sys.argv[1]
    from screen import check_sid
    if check_sid(sid):
        print("stop: " + check_sid(sid))
        return 1
    only = {int(x) for x in arg("--only", "").split(",") if x.strip()}
    ex = arg("--ex", "3-4")
    spec = EXERCISES[ex]
    if spec.get("routers_fn"):  # router names that carry the student number (ex_6-3)
        spec = dict(spec, routers=spec["routers_fn"](sid))
    rt = f"rt_{sid}_01"
    folder = evidence_dir(sid, ex)
    folder.mkdir(parents=True, exist_ok=True)

    if is_locked():
        print("stop: Windows is locked. Unlock the PC first.")
        return 2
    keep_awake()  # a long run once ended on the lock screen; released when the process exits
    from send_cmd import speed_up_loader
    speed_up_loader()  # loader round trips ~1 s -> ~0.03 s (2026-11-25)
    print("select tool:", pt_gui.ensure_select_tool())
    names = device_names()
    pcs = pc_list(sid, spec)
    routers = spec.get("routers", [rt])
    need = (routers + pcs + [f"svr_{sid}_0{i}" for i in range(1, spec["svrs"] + 1)]
            + [s.format(sid=sid) for s in spec["switches"]])
    missing = [n for n in need if n not in names]
    if missing:
        print("stop: not in this Packet Tracer window:", ", ".join(missing))
        return 2
    for n in need:  # start from a clean screen
        if find_windows(n):
            pt_gui.close_device(n)

    if spec.get("cropped"):
        return run_cropped(sid, ex, spec, folder, only)

    setup = (spec["router_setup"] and "--no-router-setup" not in sys.argv
             and (not only or only & {8, 9, 10, 11}))
    if setup and not prepare_router(rt):  # hostname (requirement 3) and startup-config (item 11)
        print("stop: router setup failed; nothing was shot")
        return 2

    manifest_path = folder / "manifest.json"
    manifest = {}
    if manifest_path.exists():
        manifest = {e["no"]: e for e in json.loads(manifest_path.read_text(encoding="utf-8"))}

    ips = {p: host_ip(p) for p in pcs}  # DHCP order varies
    print("PC addresses:", ips)

    for no, title, kind, dev, extra, *opt in spec["plan"](sid, ips):
        if only and no not in only:
            continue
        print(f"\n===== {no:02d} {title}")
        start = time.time()
        file = folder / f"{no:02d}_{kind}{'_' + dev if dev else ''}.png"
        cmd = {"renew": "ipconfig /renew", "ipconfig": "ipconfig", "show": extra,
               "ping": f"ping {extra}", "ping2": f"ping {extra} (x2)", "web": f"browser {extra}",
               "term": extra[1] if kind == "term" else "", "workspace": ""}.get(kind, "whoami")
        if kind == "workspace":
            path = shoot_workspace(file)
            out, attempts, ok, note = "", 1, path is not None, "workspace only"
        elif kind == "whoami":
            path, who = shoot_whoami(file)
            out, attempts, ok, note = who, 1, bool(path and who), f"whoami = {who}"
        elif kind == "web":
            path, out = pt_gui.capture_web(dev, extra, str(file.relative_to(OUT)))
            attempts = 1
            ok = path is not None and "Cisco Packet Tracer" in out and sid in out
            note = "page shown" if ok else f"page text: {out[:120]!r}"
        elif kind == "term":
            rt_name, show_cmd = extra
            out, attempts, ok, note = term_show(dev, rt_name, show_cmd)
            # put the command line on top: the output of section interface / show interfaces
            # is long, and the console history above it (boot messages, setup) is not wanted
            path = pt_gui.capture_terminal(dev, str(file.relative_to(OUT)), top_line=show_cmd)
        else:
            if kind == "show":
                pt_gui.ready_privileged(dev)
                out, attempts, ok, note = show(dev, extra)
            elif kind == "renew":
                out, attempts, ok, note = renew(dev)
            elif kind == "ipconfig":
                out, attempts, ok, note = ipconfig(dev)
            elif kind == "ping2":
                out, attempts, ok, note = ping(dev, extra, twice=True)
            elif not extra or extra == "0.0.0.0":
                out, attempts, ok, note = "", 0, False, "target has no IP address"
            else:
                out, attempts, ok, note = ping(dev, extra)
            # show running/startup-config are longer than the view: put the command line on
            # top so it is clear which one was run (otherwise both show only the tail)
            top = opt[0] if opt else (extra if kind == "show" and "config" in extra else None)
            path = (pt_gui.capture_device(dev, str(file.relative_to(OUT)), top_line=top)
                    if attempts else None)
        ok = ok and path is not None
        manifest[no] = {"no": no, "title": title, "device": dev, "command": cmd,
                        "file": str(path) if path else None, "attempts": attempts,
                        "ok": ok, "note": note, "output": out}
        print(f"-> {'PASS' if ok else 'FAIL'} ({note}, attempts {attempts}, {time.time() - start:.0f}s)")
        manifest_path.write_text(json.dumps([manifest[k] for k in sorted(manifest)],
                                            ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n===== summary")
    for k in sorted(manifest):
        e = manifest[k]
        print(f"{k:02d} {'PASS' if e['ok'] else 'FAIL'}  {e['note']}  {e['file']}")
    return 0 if all(e["ok"] for e in manifest.values()) else 2


if __name__ == "__main__":
    sys.exit(main())
