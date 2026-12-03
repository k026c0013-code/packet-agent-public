"""One command for the whole assignment: config -> build -> screenshots -> Word/PDF.

Usage (nobody touching the PC while it runs):
    python run_assignment.py S1234567 --ex 6-3   # any exercise; the builder comes from exercises.py
    python run_assignment.py S1234567
    python run_assignment.py S1234567 --assignment assignments/ex_3-4.txt   # config by the LLM
    python run_assignment.py S1234567 --keep-network                       # skip the rebuild
    python run_assignment.py S1234567 --no-start   # Packet Tracer already set up by hand

Steps (each one stops the run when it fails; nothing is reported as done unless it passed):
 0. start_pt.py: start Packet Tracer with packet_agent_ouhuku.pkt, answer Yes to its
    script-access question (loader.js then starts by itself), maximize. Skipped if the loader
    already answers.
 1. (with --assignment) extract_config.py: LLM -> checked config JSON
 2. build_network.py --reset: delete every device in the window, build, DHCP, ping, image
 3. shoot_all.py: router setup + items 1..20 (one retake round for FAIL items)
 4. make_report.py: out/ex_3-4_<sid>.docx and .pdf
The last step, submitting the PDF, is for a person (HANDOFF section 1).
"""
import json
import subprocess
import sys
import time
from pathlib import Path

from screen import OUT, evidence_dir, is_locked

PY = sys.executable


def arg(flag, default=None):
    if flag in sys.argv:
        i = sys.argv.index(flag)
        if i + 1 < len(sys.argv):
            return sys.argv[i + 1]
    return default


def step(name, cmd):
    print(f"\n######## {name}: {' '.join(cmd)}", flush=True)
    start = time.time()
    code = subprocess.call([PY, "-u", *cmd])
    print(f"######## {name}: {'OK' if code == 0 else f'FAILED (exit {code})'} in {time.time() - start:.0f}s",
          flush=True)
    return code == 0


def main():
    if len(sys.argv) < 2 or sys.argv[1].startswith("--"):
        print(__doc__)
        return 1
    sid = sys.argv[1]
    from screen import check_sid
    if check_sid(sid):
        print("stop: " + check_sid(sid))
        return 1
    if is_locked():
        print("stop: Windows is locked. Unlock the PC first.")
        return 2

    if "--no-start" not in sys.argv and not step("start", ["start_pt.py"]):
        return 2

    ex = arg("--ex", "3-4")
    exf = ["--ex", ex]
    # which builder: exercises.py says it; older ones: build_spec.SPECS, else build_network
    import build_spec
    from exercises import EX
    builder = EX[ex]["builder"] if ex in EX else ("spec" if ex in build_spec.SPECS else "network")
    build = (["build_spec.py", sid, *exf] if builder == "spec"
             else ["build_network.py", sid, "--reset", *exf])
    assignment = arg("--assignment")
    if assignment:
        if not step("extract", ["extract_config.py", assignment]):
            return 2
        build += ["--config", str(OUT / f"config_{Path(assignment).stem}.json")]
    if "--keep-network" not in sys.argv and not step("build", build):
        return 2
    if not step("shoot", ["shoot_all.py", sid, *exf]):
        manifest = json.loads((evidence_dir(sid, ex) / "manifest.json").read_text(encoding="utf-8"))
        failed = [str(e["no"]) for e in manifest if not e["ok"]]
        if not failed or not step("retake", ["shoot_all.py", sid, *exf, "--only", ",".join(failed),
                                             "--no-router-setup"]):
            return 2
    if not step("report", ["make_report.py", sid, *exf]):
        return 2
    print(f"\nDone. Check {OUT / f'ex_{ex}_{sid.lower()}.pdf'} yourself before submitting.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
