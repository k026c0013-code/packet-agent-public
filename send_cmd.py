import time
from pathlib import Path

OUT = Path(__file__).resolve().parent / "out"


def run(code, timeout=30):
    cmd, tmp, res = OUT / "cmd.js", OUT / "cmd.tmp", OUT / "result.txt"
    if res.exists():
        res.unlink()
    tmp.write_text(code, encoding="utf-8")
    tmp.replace(cmd)
    for _ in range(timeout * 2):
        time.sleep(0.5)
        if res.exists():
            text = res.read_text(encoding="utf-8", errors="replace")
            if text.endswith("\nEND"):
                status, _, body = text[:-4].partition("\n")
                return status, body
    return "TIMEOUT", ""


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