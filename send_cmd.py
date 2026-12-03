import json
import time
from pathlib import Path

OUT = Path(__file__).resolve().parent / "out"
POLL = 0.02  # was 0.5 s (a sleep before every look): with the fast loader timer that was most of a call


_seq = [0]


def _run_once(code, timeout):
    cmd, tmp, res = OUT / "cmd.js", OUT / "cmd.tmp", OUT / "result.txt"
    if res.exists():
        res.unlink()
    tmp.write_text(code, encoding="utf-8")
    tmp.replace(cmd)
    end = time.time() + timeout
    while time.time() < end:
        time.sleep(POLL)
        if res.exists():
            try:
                text = res.read_text(encoding="utf-8", errors="replace")
            except OSError:  # still being written by Packet Tracer
                continue
            if text.endswith("\nEND"):
                status, _, body = text[:-4].partition("\n")
                return status, body
    return "TIMEOUT", ""


def run(code, timeout=30):
    """Run JavaScript in Packet Tracer through the loader; returns (status, text).

    Sometimes Packet Tracer reads cmd.js as empty (3 of 300 calls, 2026-11-25; probably the
    virus scanner holding the new file) and answers "undefined": the command was lost, not run.
    So the code goes inside a JSON string, and its answer (or its error) comes back behind a
    number. No number means nothing ran (empty file: "undefined"; a cut file: a syntax error
    of the outer line, so the inner code never runs half), and it is sent again. The inner
    eval is direct, in the same scope as before."""
    status, body = "TIMEOUT", ""
    for _ in range(5):
        _seq[0] += 1
        tag = "#%d#" % _seq[0]
        wrapped = ("try { %s + String(eval(%s)); } catch (e) { %s + '\\u0001' + e; }"
                   % (json.dumps(tag), json.dumps(code), json.dumps(tag)))
        t = time.time()
        status, body = _run_once(wrapped, timeout)
        if time.time() - t > 3:
            print(f"[send_cmd] slow answer {time.time() - t:.1f} s ({status}) for {code[:80]!r}", flush=True)
        if status == "TIMEOUT":
            return status, body
        if status == "OK" and body.startswith(tag):
            body = body[len(tag):]
            if body.startswith("\x01"):
                return "ERROR", body[1:]
            return status, body
    return status, body


def speed_up_loader(ms=30):
    """The loader in the .pkt looks for cmd.js once a second (pt_scripts/loader.js). Restart its
    timer at `ms` for this Packet Tracer session only (the .pkt is not changed; 2026-11-25:
    5 round trips 4.6 s -> about 0.3 s). Safe to call again."""
    return run("clearInterval(g_loaderTimer); g_loaderTimer = setInterval(loaderTick, %d); 'fast'" % ms)


if __name__ == "__main__":
    print(run("ipc.network().getDeviceCount()"))
    status, body = run(
        'ipc.appWindow().getActiveWorkspace().getLogicalWorkspace().getWorkspaceImage("png").join(",")'
    )
    if status == "OK":
        data = bytes(int(x) & 0xFF for x in body.split(","))
        (OUT / "topo_from_cmd.png").write_bytes(data)
        print("image bytes:", len(data), data[:8].hex())
    else:
        print(status, body[:200])
