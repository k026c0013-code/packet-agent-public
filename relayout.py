"""Move the devices of a build_spec network to the positions its spec has now, and remove the
canvas drawings (notes, ellipses, rectangles, lines, polygons) from the workspace.

Usage: python relayout.py <sid> --ex 6-3

Why (2026-11-24, ex_6-3): the first layout had overlapping device names, and a few stray marks
from a toolbar mix-up were left on the canvas (deleting devices does not remove them). Moving
devices keeps the configuration, so the network does not have to be built again.
"""
import argparse
import json
import sys
import time

import build_spec
from send_cmd import run

JS = r"""
var CFG = __CFG__;
var lw = ipc.appWindow().getActiveWorkspace().getLogicalWorkspace();
var net = ipc.network();
var moved = 0, missing = [], removed = 0;
for (var i = 0; i < CFG.length; i++) {
  var d = net.getDevice(CFG[i].name);
  if (!d) { missing.push(CFG[i].name); continue; }
  d.moveToLocation(CFG[i].x, CFG[i].y);
  moved++;
}
var kinds = ["getCanvasNoteIds", "getCanvasEllipseIds", "getCanvasRectIds", "getCanvasLineIds",
             "getCanvasPolygonIds"];
for (var k = 0; k < kinds.length; k++) {
  var ids = lw[kinds[k]]();
  for (var j = 0; j < ids.length; j++) { if (lw.removeCanvasItem(ids[j])) { removed++; } }
}
"moved " + moved + "; missing " + missing.join(",") + "; canvas items removed " + removed;
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("sid")
    specs = build_spec.all_specs()
    ap.add_argument("--ex", required=True, choices=sorted(specs))
    args = ap.parse_args()
    spec = build_spec.fill(specs[args.ex], args.sid, time.strftime("%Y/%#m/%#d"))
    cfg = [{"name": d["name"], "x": d["x"], "y": d["y"]} for d in spec["devices"]]
    status, body = run(JS.replace("__CFG__", json.dumps(cfg, ensure_ascii=False)), timeout=60)
    print(status, body)
    status, img = run('ipc.appWindow().getActiveWorkspace().getLogicalWorkspace()'
                      '.getWorkspaceImage("png").join(",")', timeout=60)
    if status == "OK":
        (build_spec.OUT / "topology.png").write_bytes(bytes(int(x) & 0xFF for x in img.split(",")))
        print("image: out/topology.png")
    return 0 if status == "OK" and "missing ;" in body else 2


if __name__ == "__main__":
    sys.exit(main())
