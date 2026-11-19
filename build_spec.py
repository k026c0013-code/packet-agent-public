"""Build an assignment network from a declarative spec (devices, cables, addresses, services).

Usage (Packet Tracer open with loader.js answering; see start_pt.py):
    python build_spec.py s1234567 --ex 2-1       # 演習課題 (screenshots -> shoot_all.py --ex 2-1)
    python build_spec.py s1234567 --ex p3-4      # 実習課題 (workspace .pkt -> save_pkt.py)
    python build_spec.py s1234567 --ex 3-3 --keep   # do not delete the devices first

Specs come from the assignment texts and the attached layout drawings / handouts in
assignments/attachments/ (not included in this repository). "{sid}" is the student id.
Routers are configured through their console (CLI), exactly the commands of the handouts:
hostname (when given), each port's address + no shutdown, then `write`.
Cable types (LogicalWorkspace::createLink): 8100 straight, 8101 cross, 8108 console.
Device types (addDevice): 0 router, 1 switch, 8 PC, 9 server.
"""
import argparse
import ipaddress
import json
import re
import sys
import time

from send_cmd import OUT, run

STRAIGHT, CROSS, CONSOLE = 8100, 8101, 8108
M24 = "255.255.255.0"


def pc(name, x, y):
    return {"name": name, "kind": 8, "model": "PC-PT", "x": x, "y": y}


def server(name, x, y):
    return {"name": name, "kind": 9, "model": "Server-PT", "x": x, "y": y}


def router(name, x, y, model="1941"):
    return {"name": name, "kind": 0, "model": model, "x": x, "y": y}


def switch(name, x, y):
    return {"name": name, "kind": 1, "model": "2960-24TT", "x": x, "y": y}


SPECS = {
    # 【演習課題2-1】2台のPCの直結: PCs cabled directly (cross), 192.168.1.100 / .101 /24
    "2-1": {
        "devices": [pc("pc_{sid}_01", 420, 300), pc("pc_{sid}_02", 640, 300)],
        "links": [["pc_{sid}_01", "FastEthernet0", "pc_{sid}_02", "FastEthernet0", CROSS]],
        "static": {"pc_{sid}_01": ["192.168.1.100", M24, ""],
                   "pc_{sid}_02": ["192.168.1.101", M24, ""]},
        "pings": [["pc_{sid}_01", "192.168.1.101"]],
    },
    # 【演習課題2-3】サーバーの導入: 2960 "Switch0", 4 PCs on DHCP (Fa0/1-4 as in 1-2), server
    # on Fa0/5 = 192.168.8.254/24 with DHCP (serverPool .1-.100, /24) and HTTP/HTTPS, index.html
    # gets the two lines of the attached edit sheet.
    "2-3": {
        "devices": [switch("Switch0", 560, 150), server("svr_{sid}_01", 900, 150)]
        + [pc(f"pc_{{sid}}_0{i}", 250 + (i - 1) * 200, 360) for i in range(1, 5)],
        "links": [["svr_{sid}_01", "FastEthernet0", "Switch0", "FastEthernet0/5", STRAIGHT]]
        + [[f"pc_{{sid}}_0{i}", "FastEthernet0", "Switch0", f"FastEthernet0/{i}", STRAIGHT]
           for i in range(1, 5)],
        "static": {"svr_{sid}_01": ["192.168.8.254", M24, ""]},
        "dhcp_servers": {"svr_{sid}_01": {"net": "192.168.8.0", "mask": M24, "gw": "0.0.0.0",
                                          "start": "192.168.8.1", "max": 100}},
        "dhcp_clients": [f"pc_{{sid}}_0{i}" for i in range(1, 5)],
        "http": {"svr_{sid}_01": ["<p>学籍番号：{sid}</p>", "<p>最終更新日：{date}</p>"]},
        "pings": [["pc_{sid}_01", "192.168.8.254"]],
    },
    # 【演習課題3-1】ルーターの導入: 1941 Gi0/0 - PC Fa0 (cross), 192.168.69.0/24
    "3-1": {
        "devices": [router("rt_{sid}_01", 380, 250), pc("pc_{sid}_01", 640, 250)],
        "links": [["rt_{sid}_01", "GigabitEthernet0/0", "pc_{sid}_01", "FastEthernet0", CROSS]],
        "static": {"pc_{sid}_01": ["192.168.69.1", M24, "192.168.69.254"]},
        "routers": {"rt_{sid}_01": {"hostname": "rt_{sid}_01",
                                    "ports": [["GigabitEthernet0/0", "192.168.69.254", M24]]}},
        "pings": [["pc_{sid}_01", "192.168.69.254"]],
    },
    # 【演習課題3-3】2つのネットワークの接続: 1941 Gi0/0 - pc_01, Gi0/1 - pc_02, all cross
    "3-3": {
        "devices": [router("rt_{sid}_01", 520, 130), pc("pc_{sid}_01", 360, 330),
                    pc("pc_{sid}_02", 680, 330)],
        "links": [["rt_{sid}_01", "GigabitEthernet0/0", "pc_{sid}_01", "FastEthernet0", CROSS],
                  ["rt_{sid}_01", "GigabitEthernet0/1", "pc_{sid}_02", "FastEthernet0", CROSS]],
        "static": {"pc_{sid}_01": ["192.168.30.1", M24, "192.168.30.254"],
                   "pc_{sid}_02": ["192.168.60.1", M24, "192.168.60.254"]},
        "routers": {"rt_{sid}_01": {"hostname": "rt_{sid}_01",
                                    "ports": [["GigabitEthernet0/0", "192.168.30.254", M24],
                                              ["GigabitEthernet0/1", "192.168.60.254", M24]]}},
        "pings": [["pc_{sid}_01", "192.168.60.1"]],
    },
    # 〔実習課題3-1〕ルーターの導入 (pt_3-1_<sid>): rt-01 Gi0/0 192.168.3.254, cl_<sid>-01 .200
    "p3-1": {
        "devices": [pc("cl_{sid}-01", 360, 250), router("rt-01", 640, 250)],
        "links": [["rt-01", "GigabitEthernet0/0", "cl_{sid}-01", "FastEthernet0", CROSS]],
        "static": {"cl_{sid}-01": ["192.168.3.200", M24, "192.168.3.254"]},
        "routers": {"rt-01": {"ports": [["GigabitEthernet0/0", "192.168.3.254", M24]]}},
        "pings": [["cl_{sid}-01", "192.168.3.254"]],
    },
    # 〔実習課題3-2〕ルーターとスイッチの併用 (pt_3-2_<sid>): rt-01 Gi0/0 192.168.31.254 -
    # switch Gi0/1, 4 PCs on DHCP, sv_<sid>-01 192.168.31.250 with DHCP. The handout gives no
    # switch ports for the hosts or pool: PCs Fa0/1-4, server Fa0/5, pool .1 x 50, gw .254.
    "p3-2": {
        "devices": [router("rt-01", 560, 70), switch("Switch0", 560, 210),
                    server("sv_{sid}-01", 950, 210)]
        + [pc(f"cl_{{sid}}-0{i}", 250 + (i - 1) * 200, 380) for i in range(1, 5)],
        "links": [["rt-01", "GigabitEthernet0/0", "Switch0", "GigabitEthernet0/1", STRAIGHT],
                  ["sv_{sid}-01", "FastEthernet0", "Switch0", "FastEthernet0/5", STRAIGHT]]
        + [[f"cl_{{sid}}-0{i}", "FastEthernet0", "Switch0", f"FastEthernet0/{i}", STRAIGHT]
           for i in range(1, 5)],
        "static": {"sv_{sid}-01": ["192.168.31.250", M24, "192.168.31.254"]},
        "dhcp_servers": {"sv_{sid}-01": {"net": "192.168.31.0", "mask": M24, "gw": "192.168.31.254",
                                         "start": "192.168.31.1", "max": 50}},
        "dhcp_clients": [f"cl_{{sid}}-0{i}" for i in range(1, 5)],
        "routers": {"rt-01": {"ports": [["GigabitEthernet0/0", "192.168.31.254", M24]]}},
        "pings": [["cl_{sid}-01", "192.168.31.250"], ["cl_{sid}-01", "192.168.31.254"]],
    },
    # 〔実習課題3-3〕2つのネットワークの接続 (pt_3-3_<sid>): rt-01 Gi0/0 .3.254 / Gi0/1 .5.254
    "p3-3": {
        "devices": [router("rt-01", 520, 130), pc("cl_{sid}-01", 360, 330),
                    pc("cl_{sid}-02", 680, 330)],
        "links": [["rt-01", "GigabitEthernet0/0", "cl_{sid}-01", "FastEthernet0", CROSS],
                  ["rt-01", "GigabitEthernet0/1", "cl_{sid}-02", "FastEthernet0", CROSS]],
        "static": {"cl_{sid}-01": ["192.168.3.1", M24, "192.168.3.254"],
                   "cl_{sid}-02": ["192.168.5.1", M24, "192.168.5.254"]},
        "routers": {"rt-01": {"ports": [["GigabitEthernet0/0", "192.168.3.254", M24],
                                        ["GigabitEthernet0/1", "192.168.5.254", M24]]}},
        "pings": [["cl_{sid}-01", "192.168.3.254"], ["cl_{sid}-01", "192.168.5.1"]],
    },
    # 〔実習課題3-4〕スイッチを使用した2つのネットワークの接続 (pt_3-4_<sid>): rt-01 (hostname
    # rt-01) Gi0/0 .7.254 - Switch0 Gi0/1, Gi0/1 .8.254 - Switch1 Gi0/1; PCs Fa0/1-3, servers
    # Fa0/4 (.251, DHCP serverPool .1 x 5); console rt-01 - cl_<sid>-01; all else straight.
    "p3-4": {
        "devices": [router("rt-01", 560, 60), switch("Switch0", 330, 200),
                    switch("Switch1", 790, 200), server("sv_{sid}-01", 120, 200),
                    server("sv_{sid}-02", 1000, 200)]
        + [pc(f"cl_{{sid}}-0{i}", 160 + (i - 1) * 150 + (90 if i > 3 else 0), 360)
           for i in range(1, 7)],
        "links": [["rt-01", "GigabitEthernet0/0", "Switch0", "GigabitEthernet0/1", STRAIGHT],
                  ["rt-01", "GigabitEthernet0/1", "Switch1", "GigabitEthernet0/1", STRAIGHT],
                  ["sv_{sid}-01", "FastEthernet0", "Switch0", "FastEthernet0/4", STRAIGHT],
                  ["sv_{sid}-02", "FastEthernet0", "Switch1", "FastEthernet0/4", STRAIGHT],
                  ["rt-01", "Console", "cl_{sid}-01", "RS 232", CONSOLE]]
        + [[f"cl_{{sid}}-0{i}", "FastEthernet0", "Switch0" if i <= 3 else "Switch1",
            f"FastEthernet0/{(i - 1) % 3 + 1}", STRAIGHT] for i in range(1, 7)],
        "static": {"sv_{sid}-01": ["192.168.7.251", M24, "192.168.7.254"],
                   "sv_{sid}-02": ["192.168.8.251", M24, "192.168.8.254"]},
        "dhcp_servers": {
            "sv_{sid}-01": {"net": "192.168.7.0", "mask": M24, "gw": "192.168.7.254",
                            "start": "192.168.7.1", "max": 5},
            "sv_{sid}-02": {"net": "192.168.8.0", "mask": M24, "gw": "192.168.8.254",
                            "start": "192.168.8.1", "max": 5}},
        "dhcp_clients": [f"cl_{{sid}}-0{i}" for i in range(1, 7)],
        "routers": {"rt-01": {"hostname": "rt-01",
                              "ports": [["GigabitEthernet0/0", "192.168.7.254", M24],
                                        ["GigabitEthernet0/1", "192.168.8.254", M24]]}},
        "pings": [["cl_{sid}-01", "192.168.7.251"], ["cl_{sid}-01", "192.168.8.254"],
                  ["cl_{sid}-01", "192.168.8.251"]],
    },
}

JS_BUILD = r"""
var CFG = __CFG__;
var LOG = [];
function safe(label, fn) { try { fn(); } catch (e) { LOG.push(label + " error: " + e); } }
function build() {
  var lw = ipc.appWindow().getActiveWorkspace().getLogicalWorkspace();
  var net = ipc.network();
  var i, d, k;
  for (i = 0; i < CFG.devices.length; i++) {
    d = CFG.devices[i];
    if (net.getDevice(d.name)) { LOG.push("exists: " + d.name); continue; }
    var made = lw.addDevice(d.kind, d.model, d.x, d.y);
    safe("name " + d.name, function () { net.getDevice(made).setName(d.name); });
  }
  for (i = 0; i < CFG.links.length; i++) {
    var l = CFG.links[i];
    if (!lw.createLink(l[0], l[1], l[2], l[3], l[4])) { LOG.push("link failed: " + l.join(" ")); }
  }
  for (k in CFG.static) {
    (function (name, s) {
      safe("ip " + name, function () {
        var dev = net.getDevice(name);
        var p = dev.getPort("FastEthernet0");
        p.setDhcpClientFlag(false);
        p.setIpSubnetMask(s[0], s[1]);
        if (s[2]) { dev.setDefaultGateway(s[2]); }
      });
    })(k, CFG.static[k]);
  }
  // DHCP clients are switched on later, one at a time (renew_until): all at once, the server
  // leased the same address twice (p3-4, 2026-11-10)
  for (k in CFG.dhcp_servers) {
    (function (name, c) {
      safe("dhcp server " + name, function () {
        var proc = net.getDevice(name).getProcess("DhcpServerMain")
          .getDhcpServerProcessByPortName("FastEthernet0");
        var pool = proc.getPoolAt(0);
        pool.setNetworkMask(c.net, c.mask);
        pool.setDefaultRouter(c.gw);
        pool.setStartIp(c.start);
        pool.setEndIp(c.end);  // setMaxUsers left the next address stuck: .2 leased twice (p3-4, 2026-11-10)
        proc.setEnable(true);
      });
    })(k, CFG.dhcp_servers[k]);
  }
  for (k in CFG.http) {
    (function (name, lines) {
      safe("http " + name, function () {
        var dev = net.getDevice(name);
        var http = dev.getProcess("HttpServer");
        var page = String(http.getPage("index.html"));
        var add = lines.join("\n") + "\n";
        if (page.indexOf(lines[0]) < 0) {
          var at = page.lastIndexOf("</html>");
          page = at >= 0 ? page.substring(0, at) + add + page.substring(at) : page + add;
          http.setPageContents("index.html", page);
        }
        http.setEnable(true);
        try { dev.getProcess("HttpsServer").setHttpsEnable(true); } catch (e) { LOG.push("https: " + e); }
      });
    })(k, CFG.http[k]);
  }
  return "BUILT|" + LOG.join(" ; ");
}
build();
"""

JS_RESET = r"""
var lw = ipc.appWindow().getActiveWorkspace().getLogicalWorkspace();
var n = ipc.network();
var names = [];
for (var i = 0; i < n.getDeviceCount(); i++) { names.push(n.getDeviceAt(i).getName()); }
var removed = 0;
for (var j = 0; j < names.length; j++) {
  if (names[j].indexOf("Power Distribution") === 0) { continue; }
  if (lw.removeDevice(names[j])) { removed++; }
}
var left = 0;
for (var k = 0; k < n.getDeviceCount(); k++) {
  if (n.getDeviceAt(k).getName().indexOf("Power Distribution") !== 0) { left++; }
}
"removed " + removed + "; left " + left;
"""


def fill(obj, sid, date):
    """Replace {sid} / {date} in every string of the spec."""
    if isinstance(obj, str):
        return obj.replace("{sid}", sid).replace("{date}", date)
    if isinstance(obj, list):
        return [fill(x, sid, date) for x in obj]
    if isinstance(obj, dict):
        return {fill(k, sid, date): fill(v, sid, date) for k, v in obj.items()}
    return obj


def configure_router(name, cfg):
    """Console commands of the handouts: [hostname], each port, write. Returns PASS/FAIL."""
    import pt_gui

    for _ in range(60):  # wait for the boot to reach the setup question (see build_network)
        if "[yes/no]:" in pt_gui.output(name) or pt_gui.prompt(name).strip().endswith((">", "#")):
            break
        time.sleep(1)
    if not pt_gui.ready_privileged(name):
        print(f"{name}: could not reach the # prompt")
        return False
    cmds = ["configure terminal"]
    if cfg.get("hostname"):
        cmds.append(f"hostname {cfg['hostname']}")
    for port, ip, mask in cfg["ports"]:
        cmds += [f"interface {port}", f"ip address {ip} {mask}", "no shutdown", "exit"]
    cmds.append("end")
    for cmd in cmds:
        pt_gui.send(name, cmd)
        time.sleep(1.0)
    pt_gui.send(name, "")
    time.sleep(1.0)
    pt_gui.send(name, "write")
    time.sleep(4)
    out = pt_gui.output(name)
    _, host = run(f"ipc.network().getDevice({json.dumps(name)}).getHostName()")
    got = []
    for port, ip, _mask in cfg["ports"]:
        _, v = run(f"ipc.network().getDevice({json.dumps(name)}).getPort({json.dumps(port)}).getIpAddress()")
        got.append(v.strip())
    saved = "[OK]" in out[-300:]
    errors = [line for line in out.splitlines() if line.lstrip().startswith("% Invalid")]
    want_host = cfg.get("hostname") or host.strip()
    print(f"{name}: hostname={host.strip()} ips={got} saved={saved} errors={errors}")
    return (host.strip() == want_host and got == [p[1] for p in cfg["ports"]]
            and saved and not errors)


def renew_until(clients, tries=8, interval=15):
    """Turn on DHCP one PC at a time and wait for its address before the next one: when the
    PCs asked together, the Packet Tracer server leased the same address twice (2026-11-10)."""
    def ip_of(c):
        _, v = run(f"ipc.network().getDevice({json.dumps(c)}).getPort('FastEthernet0').getIpAddress()")
        return v.strip()

    ips = {}
    for c in clients:
        run(f"ipc.network().getDevice({json.dumps(c)}).getPort('FastEthernet0').setDhcpClientFlag(true); 'ok'")
        for i in range(tries):
            time.sleep(3 if i == 0 else interval)
            ips[c] = ip_of(c)
            if ips[c] and ips[c] != "0.0.0.0":
                break
            run(f"ipc.network().getDevice({json.dumps(c)}).getCommandLine().enterCommand('ipconfig /renew'); 'ok'")
        print(f"dhcp {c}: {ips[c]}", flush=True)
    good = [v for v in ips.values() if v and v != "0.0.0.0"]
    return len(good) == len(clients) and len(set(good)) == len(good)


def ping_ok(src, dst, tries=6, interval=12):
    for i in range(1, tries + 1):
        run(f"ipc.network().getDevice({json.dumps(src)}).getCommandLine().enterCommand('ping {dst}'); 'ok'")
        time.sleep(interval)
        _, body = run(f"ipc.network().getDevice({json.dumps(src)}).getCommandLine().getOutput()")
        block = body[body.rfind("ping " + dst):]
        replies = block.count("Reply from " + dst)
        print(f"ping {src} -> {dst} try {i}: {replies} replies", flush=True)
        if replies >= 3:
            return True
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("sid")
    ap.add_argument("--ex", required=True, choices=sorted(SPECS))
    ap.add_argument("--keep", action="store_true", help="do not delete the existing devices")
    args = ap.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9]+", args.sid):
        print("student id must be letters/digits only")
        return 1
    spec = {"static": {}, "dhcp_clients": [], "dhcp_servers": {}, "http": {}, "routers": {},
            "pings": []}
    spec.update(SPECS[args.ex])
    spec = fill(spec, args.sid, time.strftime("%Y/%-m/%-d") if sys.platform != "win32"
                else time.strftime("%Y/%#m/%#d"))
    for ip in [s[0] for s in spec["static"].values()]:
        ipaddress.ip_address(ip)  # catch typos in the spec

    results = {}
    if not args.keep:
        status, body = run(JS_RESET, timeout=60)
        print("reset:", status, body)
        results["reset"] = status == "OK" and body.endswith("left 0")
        if not results["reset"]:
            return 2
    for c in spec["dhcp_servers"].values():
        c["end"] = str(ipaddress.ip_address(c["start"]) + c["max"] - 1)
    js_cfg = {k: spec[k] for k in ("devices", "links", "static", "dhcp_clients", "dhcp_servers", "http")}
    status, body = run(JS_BUILD.replace("__CFG__", json.dumps(js_cfg, ensure_ascii=False)), timeout=90)
    print("build:", status, body)
    results["build"] = status == "OK" and body.startswith("BUILT") and "error" not in body \
        and "failed" not in body
    for name, cfg in spec["routers"].items():
        results["router " + name] = configure_router(name, cfg)
    print("waiting 40 s for the links (switch ports take ~30 s)", flush=True)
    time.sleep(40)
    if spec["dhcp_clients"]:
        results["dhcp"] = renew_until(spec["dhcp_clients"])
    for src, dst in spec["pings"]:
        results[f"ping {src}->{dst}"] = ping_ok(src, dst)
    status, body = run('ipc.appWindow().getActiveWorkspace().getLogicalWorkspace()'
                       '.getWorkspaceImage("png").join(",")', timeout=60)
    if status == "OK":
        (OUT / "topology.png").write_bytes(bytes(int(x) & 0xFF for x in body.split(",")))
    results["image"] = status == "OK"
    print("---- summary")
    for k, v in results.items():
        print(f"{'PASS' if v else 'FAIL'}  {k}")
    return 0 if all(results.values()) else 2


if __name__ == "__main__":
    sys.exit(main())
