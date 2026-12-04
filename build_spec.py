"""Build an assignment network from a declarative spec (devices, cables, addresses, services).

Usage (Packet Tracer open with loader.js answering; see start_pt.py):
    python build_spec.py S1234567 --ex 2-1       # 演習課題 (screenshots -> shoot_all.py --ex 2-1)
    python build_spec.py S1234567 --ex p3-4      # 実習課題 (workspace .pkt -> save_pkt.py)
    python build_spec.py S1234567 --ex 3-3 --keep   # do not delete the devices first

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

from send_cmd import OUT, run, speed_up_loader

STRAIGHT, CROSS, CONSOLE = 8100, 8101, 8108
# Serial cable: the FIRST port given to createLink is the DCE end (checked 2026-12-01 with two
# 819HGW: A Serial0 "DCE V.35", B "DTE V.35"), i.e. the Serial DCE cable plugged in from A.
SERIAL_DCE = 8106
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
    # 〔実習課題7-1〕スタティックルートとシリアル接続 (pt_7-1_<sid>, handout jisshu_7-1.pdf):
    # EastRT / WestRT (display name = hostname) joined Serial0 - Serial0 with the Serial DCE
    # cable from EastRT (DCE: clock rate 64000, bandwidth 64), 172.16.0.0/16 (.254 / .253).
    # G0 - Switch G0/1; PC Fa0 - Switch Fa0/1; console RT - PC RS 232. Static routes as on p.5.
    # Assumption: the handout's "819GW" for WestRT is taken as 819HGW (Packet Tracer 9.0 has
    # only 819HGW and 819HG-4G-IOX; "819GW" is read as the H dropped). Switch names as drawn.
    "p7-1": {
        "devices": [router("EastRT", 380, 110, "819HGW"), router("WestRT", 760, 110, "819HGW"),
                    switch("Switch1", 380, 250), switch("Switch2", 760, 250),
                    pc("cle_{sid}-01", 300, 400), pc("clw_{sid}-02", 840, 400)],
        "links": [["EastRT", "Serial0", "WestRT", "Serial0", SERIAL_DCE],
                  ["EastRT", "GigabitEthernet0", "Switch1", "GigabitEthernet0/1", STRAIGHT],
                  ["WestRT", "GigabitEthernet0", "Switch2", "GigabitEthernet0/1", STRAIGHT],
                  ["cle_{sid}-01", "FastEthernet0", "Switch1", "FastEthernet0/1", STRAIGHT],
                  ["clw_{sid}-02", "FastEthernet0", "Switch2", "FastEthernet0/1", STRAIGHT],
                  ["EastRT", "Console", "cle_{sid}-01", "RS 232", CONSOLE],
                  ["WestRT", "Console", "clw_{sid}-02", "RS 232", CONSOLE]],
        "static": {"cle_{sid}-01": ["192.168.1.1", M24, "192.168.1.254"],
                   "clw_{sid}-02": ["192.168.2.1", M24, "192.168.2.254"]},
        "routers": {
            "EastRT": {"hostname": "EastRT",
                       "ports": [["GigabitEthernet0", "192.168.1.254", M24],
                                 ["Serial0", "172.16.0.254", "255.255.0.0"]],
                       "if_extra": {"Serial0": ["clock rate 64000", "bandwidth 64"]},
                       "extra": ["ip route 192.168.2.0 255.255.255.0 172.16.0.253"]},
            "WestRT": {"hostname": "WestRT",
                       "ports": [["GigabitEthernet0", "192.168.2.254", M24],
                                 ["Serial0", "172.16.0.253", "255.255.0.0"]],
                       "extra": ["ip route 192.168.1.0 255.255.255.0 172.16.0.254"]}},
        "pings": [["cle_{sid}-01", "192.168.2.1"], ["clw_{sid}-02", "192.168.1.1"]],
    },
}


def _spec_6_2():
    """【演習課題6-2】RIPによるルーティング② (assignments/ex_6-2.txt, drawing
    attachments/ex_6-2_haichi.pdf, 2026-11-24). CenterRT (4331) joins 本社 / 東京 / 大阪;
    each site: router G0/1 - switch G0/1 (straight), switch F0/1 - PC F0 (straight), PC RS 232 -
    router Console. Router links (cross): CenterRT G0/0/0 - RT_Honsya G0/0 (172.18/16),
    CenterRT G0/0/2 - RT_Tokyo G0/2 (172.16/16), CenterRT G0/0/1 - RT_Osaka G0/2 (172.17/16),
    RT_Tokyo G0/0 - RT_Sapporo G0/0 (192.168.2/24: the text says 大阪と札幌間, but the drawing
    and the .253 port list only fit Tokyo - Sapporo), RT_Osaka G0/0 - RT_Fukuoka G0/0 (.5/24).
    Hosts .50, routers .254 except the .253 ports the text lists. The text writes both
    RT_Honnsya (device list) and RT_Honsya (addresses, ③, drawing): RT_Honsya is used. The
    drawing's "RT-Fukuoka" is RT_Fukuoka as in the text. RIP v2, no auto-summary."""
    M16 = "255.255.0.0"
    G = "GigabitEthernet"
    # name, model, (x, y), PC prefix, switch, LAN third octet, extra ports
    sites = [
        ("RT_Honsya", "1941", (900, 110), "PC", "SW-01", 0, (1020, 200), (1150, 130),
         [[G + "0/0", "172.18.0.253", M16]]),
        ("RT_Sapporo", "1941", (190, 300), "PCSA", "SWSA-01", 1, (300, 390), (100, 470),
         [[G + "0/0", "192.168.2.253", M24]]),
        ("RT_Tokyo", "2911", (565, 300), "PCTO", "SWTO-01", 3, (665, 390), (500, 470),
         [[G + "0/0", "192.168.2.254", M24], [G + "0/2", "172.16.0.253", M16]]),
        ("RT_Osaka", "2911", (955, 310), "PCOS", "SWOS-01", 4, (850, 400), (1040, 470),
         [[G + "0/0", "192.168.5.254", M24], [G + "0/2", "172.17.0.253", M16]]),
        ("RT_Fukuoka", "1941", (1330, 310), "PCFU", "SWFU-01", 6, (1225, 390), (1430, 470),
         [[G + "0/0", "192.168.5.253", M24]]),
    ]
    devices = [router("CenterRT", 745, 220, "ISR4331")]
    links = [["CenterRT", G + "0/0/0", "RT_Honsya", G + "0/0", CROSS],
             ["CenterRT", G + "0/0/2", "RT_Tokyo", G + "0/2", CROSS],
             ["CenterRT", G + "0/0/1", "RT_Osaka", G + "0/2", CROSS],
             ["RT_Tokyo", G + "0/0", "RT_Sapporo", G + "0/0", CROSS],
             ["RT_Osaka", G + "0/0", "RT_Fukuoka", G + "0/0", CROSS]]
    static, routers = {}, {}
    routers["CenterRT"] = {"hostname": "CenterRT", "rip": True,
                           "ports": [[G + "0/0/0", "172.18.0.254", M16],
                                     [G + "0/0/1", "172.17.0.254", M16],
                                     [G + "0/0/2", "172.16.0.254", M16]]}
    for name, model, (x, y), pre, sw, lan, (sx, sy), (px, py), extra in sites:
        pcn = pre + "_{sid}-01"
        devices += [router(name, x, y, model), switch(sw, sx, sy), pc(pcn, px, py)]
        links += [[name, G + "0/1", sw, G + "0/1", STRAIGHT],
                  [pcn, "FastEthernet0", sw, "FastEthernet0/1", STRAIGHT],
                  [name, "Console", pcn, "RS 232", CONSOLE]]
        static[pcn] = [f"192.168.{lan}.50", M24, f"192.168.{lan}.254"]
        routers[name] = {"hostname": name, "rip": True,
                         "ports": [[G + "0/1", f"192.168.{lan}.254", M24]] + extra}
    return {"devices": devices, "links": links, "static": static, "routers": routers,
            "rip_wait": 60}


SPECS["6-2"] = _spec_6_2()

# 6-3 and new exercises: exercises.py (the network is EX[...]["network"], 2026-11-25)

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
  // DHCP clients are switched on later, one at a time (renew_parallel): all at once, the server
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
        // ...but setEndIp alone leaves "Max User" at 245 on the DHCP page (ex_6-3 ②, 2026-11-25:
        // the text asks for the range .11-.13). With the PCs renewed one at a time (renew_parallel)
        // max users = the pool size is safe; c.maxUsers is set only by specs that ask for it.
        if (c.maxUsers) { pool.setMaxUsers(c.maxUsers); }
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
  var off = CFG.http_off || [];  // ex_6-3: Web only on the one server the text names
  for (i = 0; i < off.length; i++) {
    (function (name) {
      safe("http off " + name, function () {
        var dev = net.getDevice(name);
        dev.getProcess("HttpServer").setEnable(false);
        try { dev.getProcess("HttpsServer").setHttpsEnable(false); } catch (e) { LOG.push("https off: " + e); }
      });
    })(off[i]);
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


def all_specs():
    """SPECS plus the networks written in exercises.py (imported here: exercises imports this
    module for the device helpers)."""
    from exercises import EX

    return {**SPECS, **{k: e["network"] for k, e in EX.items() if e.get("network")}}


def fill(obj, sid, date):
    """Replace {sid} / {date} in every string of the spec ({sid}: screen.name_id)."""
    from screen import name_id
    sid = name_id(sid)
    if isinstance(obj, str):
        return obj.replace("{sid}", sid).replace("{date}", date)
    if isinstance(obj, list):
        return [fill(x, sid, date) for x in obj]
    if isinstance(obj, dict):
        return {fill(k, sid, date): fill(v, sid, date) for k, v in obj.items()}
    return obj


def fast_forward(times=1):
    """Packet Tracer's "Fast Forward Time" (the realtime toolbar's ⏩): each call moves the
    simulation clock about 30 s on at once (measured 2026-11-24: 6446555 -> 6476638 ms in 1 s).
    Used instead of real waits for router boot, link-up / spanning tree, DHCP and RIP."""
    for _ in range(times):
        run("ipc.appWindow().getRealtimeToolbar().fastForwardTime(); 'ff'")


def router_cmds(cfg):
    cmds = ["configure terminal"]
    if cfg.get("hostname"):
        cmds.append(f"hostname {cfg['hostname']}")
    for port, ip, mask in cfg["ports"]:
        cmds += [f"interface {port}"] + cfg.get("if_extra", {}).get(port, [])
        cmds += [f"ip address {ip} {mask}", "no shutdown", "exit"]
    if cfg.get("rip"):  # ex_6-2: v2 + no auto-summary, every connected network
        cmds += ["router rip", "version 2", "no auto-summary"]
        cmds += [f"network {ipaddress.ip_network(f'{ip}/{mask}', strict=False).network_address}"
                 for _port, ip, mask in cfg["ports"]]
    cmds += cfg.get("extra", [])  # p7-1: ip route ...
    return cmds + ["end"]


def check_router(name, cfg):
    import pt_gui

    out = pt_gui.output(name)
    _, host = run(f"ipc.network().getDevice({json.dumps(name)}).getHostName()")
    got = []
    for port, _ip, _mask in cfg["ports"]:
        _, v = run(f"ipc.network().getDevice({json.dumps(name)}).getPort({json.dumps(port)}).getIpAddress()")
        got.append(v.strip())
    saved = "[OK]" in out[-300:]
    errors = [line for line in out.splitlines() if line.lstrip().startswith("% Invalid")]
    want_host = cfg.get("hostname") or host.strip()
    print(f"{name}: hostname={host.strip()} ips={got} saved={saved} errors={errors}")
    return (host.strip() == want_host and got == [p[1] for p in cfg["ports"]]
            and saved and not errors)


JS_CLI_STATE = r"""
var N = __NAMES__, R = {};
N.forEach(function (n) {
  var c = ipc.network().getDevice(n).getCommandLine();
  var o = String(c.getOutput());
  R[n] = [String(c.getPrompt()), o.slice(-600)];
});
JSON.stringify(R);
"""

JS_CLI_SEND = r"""
var L = __LISTS__, k = 0;
for (var n in L) {
  var c = ipc.network().getDevice(n).getCommandLine();
  L[n].forEach(function (x) { c.enterCommand(x); k++; });
}
'sent ' + k;
"""

JS_ROUTER_CHECK = r"""
var W = __WANT__, R = {};
for (var n in W) {
  var d = ipc.network().getDevice(n), o = String(d.getCommandLine().getOutput());
  var ips = W[n].map(function (p) { return String(d.getPort(p).getIpAddress()); });
  var errs = o.split("\n").filter(function (l) { return /^\s*% (Invalid|Incomplete|Ambiguous)/.test(l); });
  var w = o.lastIndexOf("#write");
  R[n] = {host: String(d.getHostName()), ips: ips, saved: w >= 0 && o.indexOf("[OK]", w) >= 0, errors: errs};
}
JSON.stringify(R);
"""


def cli_state(names):
    """{name: (prompt, last 600 characters of the console)} for many devices in one call."""
    status, body = run(JS_CLI_STATE.replace("__NAMES__", json.dumps(list(names))), timeout=60)
    return json.loads(body) if status == "OK" else {}


def cli_send(lists):
    """Type several commands into several consoles in one call. Packet Tracer runs each
    enterCommand to the end before the next (checked 2026-11-25: configure terminal ->
    interface -> description -> end -> show running-config in one call, all in order)."""
    return run(JS_CLI_SEND.replace("__LISTS__", json.dumps(lists, ensure_ascii=False)), timeout=60)


def ready_all(names, timeout=90):
    """pt_gui.ready_privileged for every router at once: one call reads all consoles, one call
    answers them (the setup question -> "no", "Press RETURN" -> Enter, ">" -> enable).
    Before 2026-11-25 this was one router after another, 19 s each."""
    import pt_gui

    start = time.time()
    not_before = {n: 0.0 for n in names}
    while time.time() - start < timeout:
        state = cli_state(names)
        todo = {}
        now = time.time()
        for n in names:
            p, out = state.get(n, ["", ""])
            p = p.strip()
            if p.endswith("#") or now < not_before[n]:
                continue
            if pt_gui.dialog_pending(out):
                todo[n], wait = ["no"], 1.0
            elif p.endswith(">"):
                todo[n], wait = ["enable"], 0.3
            else:  # idle lock / "Press RETURN to get started" / still printing
                todo[n], wait = [""], 0.5
            not_before[n] = now + wait
        if all(state.get(n, [""])[0].strip().endswith("#") for n in names):
            return list(names)
        if todo:
            cli_send(todo)
        time.sleep(0.2)
    state = cli_state(names)
    return [n for n in names if state.get(n, [""])[0].strip().endswith("#")]


def configure_routers(routers, gap=0.6):
    """All routers at once. 2026-11-24: command i to every router in turn (102 s for 6-3 in
    loader round trips). 2026-11-25: one call reads all consoles, one call sends every router
    its whole list (they run in order), one call checks: a few seconds."""
    t = time.time()
    rounds = 0
    for _ in range(20):
        state = cli_state(routers)
        if all("[yes/no]:" in out or p.strip().endswith((">", "#")) for p, out in state.values()) \
                and len(state) == len(routers):
            break
        fast_forward()
        rounds += 1
    print(f"  [time] boot wait {time.time() - t:.1f} s ({rounds} fast forwards)", flush=True)
    t = time.time()
    results = {}
    ready = ready_all(list(routers))
    for n in routers:
        if n not in ready:
            print(f"{n}: could not reach the # prompt")
            results["router " + n] = False
    print(f"  [time] all routers to the # prompt {time.time() - t:.1f} s", flush=True)
    t = time.time()
    cli_send({n: router_cmds(routers[n]) + ["write"] for n in ready})
    print(f"  [time] commands to all routers {time.time() - t:.1f} s", flush=True)
    t = time.time()
    want = {n: [p[0] for p in routers[n]["ports"]] for n in ready}
    for _ in range(25):
        status, body = run(JS_ROUTER_CHECK.replace("__WANT__", json.dumps(want)), timeout=60)
        got = json.loads(body) if status == "OK" else {}
        if got and all(g["saved"] for g in got.values()):
            break
        time.sleep(0.2)
    for n in ready:
        g = got.get(n, {"host": "", "ips": [], "saved": False, "errors": ["no answer"]})
        cfg = routers[n]
        print(f"{n}: hostname={g['host']} ips={g['ips']} saved={g['saved']} errors={g['errors']}")
        results["router " + n] = (g["host"] == (cfg.get("hostname") or g["host"])
                                  and g["ips"] == [p[1] for p in cfg["ports"]]
                                  and g["saved"] and not g["errors"])
    print(f"  [time] write + check {time.time() - t:.1f} s", flush=True)
    return results


def dhcp_groups(clients, links, servers):
    """Clients grouped by the DHCP server on their switch. Within a group they still ask one at
    a time (a server leased one address twice when its PCs asked together, 2026-11-10); groups
    on different servers ask at the same time. A client with no server on its switch (relay)
    goes into one shared group, so those stay one at a time."""
    switch_of = {}
    for a, _pa, b, _pb, *_ in links:
        switch_of.setdefault(a, set()).add(b)
        switch_of.setdefault(b, set()).add(a)
    groups = {}
    for c in clients:
        sv = sorted(s for s in servers for sw in switch_of.get(c, ()) if s in switch_of.get(sw, ()))
        groups.setdefault(sv[0] if len(sv) == 1 else "", []).append(c)
    return list(groups.values())


JS_DHCP_ON = r"""
__NAMES__.forEach(function (n) {
  ipc.network().getDevice(n).getPort('FastEthernet0').setDhcpClientFlag(true);
}); 'on';
"""

JS_IPS = r"""
var R = {};
__NAMES__.forEach(function (n) { R[n] = String(ipc.network().getDevice(n).getPort('FastEthernet0').getIpAddress()); });
JSON.stringify(R);
"""

JS_RENEW = r"""
__NAMES__.forEach(function (n) { ipc.network().getDevice(n).getCommandLine().enterCommand('ipconfig /renew'); }); 'renew';
"""


def renew_parallel(groups, tries=8):
    """DHCP for several groups at once (one PC at a time within a group): each round turns on DHCP for the next PC of
    every group, fast forwards the clock once and reads every address in one call."""
    queues = [list(g) for g in groups]
    ips, waited = {}, {}
    heads = []
    while any(queues) or heads:
        new = []
        for q in queues:
            if q and not any(h in q[:1] for h in heads) and q[0] not in waited:
                new.append(q[0])
        if new:
            run(JS_DHCP_ON.replace("__NAMES__", json.dumps(new)))
            for c in new:
                waited[c] = 0
            heads += new
        fast_forward()
        status, body = run(JS_IPS.replace("__NAMES__", json.dumps(heads)))
        got = json.loads(body) if status == "OK" else {}
        retry = []
        for c in list(heads):
            ip = got.get(c, "")
            if ip and ip != "0.0.0.0":
                ips[c] = ip
                heads.remove(c)
                for q in queues:
                    if q and q[0] == c:
                        q.pop(0)
                print(f"dhcp {c}: {ip}", flush=True)
                continue
            waited[c] += 1
            if waited[c] >= tries:
                print(f"dhcp {c}: no address", flush=True)
                ips[c] = ""
                heads.remove(c)
                for q in queues:
                    if q and q[0] == c:
                        q.pop(0)
            else:
                retry.append(c)
        if retry:
            run(JS_RENEW.replace("__NAMES__", json.dumps(retry)))
    good = [v for v in ips.values() if v]
    total = sum(len(g) for g in groups)
    return len(good) == total and len(set(good)) == len(good)


def ping_ok(src, dst, tries=6, interval=12):
    """Ping until 3+ replies. Reads the output every 0.5 s and moves on as soon as the ping
    has finished ("Ping statistics"), instead of always sleeping `interval` s (2026-12-04:
    the fixed 12 s x 3 tries was 36 of the 41 s of a build). `interval` is now the cap."""
    get = f"ipc.network().getDevice({json.dumps(src)}).getCommandLine().getOutput()"
    for i in range(1, tries + 1):
        run(f"ipc.network().getDevice({json.dumps(src)}).getCommandLine().enterCommand('ping {dst}'); 'ok'")
        fast_forward()  # as shoot_all's pings (pt_gui.run_command ff=True): the ping ends at once
        t, block = time.time(), ""
        while time.time() - t < interval:
            time.sleep(0.5)
            _, body = run(get)
            block = body[body.rfind("ping " + dst):]
            if "Ping statistics" in block or "Lost =" in block:
                break
        replies = block.count("Reply from " + dst)
        print(f"ping {src} -> {dst} try {i}: {replies} replies ({time.time() - t:.1f} s)", flush=True)
        if replies >= 3:
            return True
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("sid")
    ap.add_argument("--ex", required=True, choices=sorted(all_specs()))
    ap.add_argument("--keep", action="store_true", help="do not delete the existing devices")
    args = ap.parse_args()
    from screen import check_sid
    if check_sid(args.sid):
        print("stop: " + check_sid(args.sid))
        return 1
    if not re.fullmatch(r"[A-Za-z0-9]+", args.sid):
        print("student id must be letters/digits only")
        return 1
    spec = {"static": {}, "dhcp_clients": [], "dhcp_servers": {}, "http": {}, "routers": {},
            "pings": [], "rip_wait": 0}
    spec.update(all_specs()[args.ex])
    spec = fill(spec, args.sid, time.strftime("%Y/%-m/%-d") if sys.platform != "win32"
                else time.strftime("%Y/%#m/%#d"))
    for ip in [s[0] for s in spec["static"].values()]:
        ipaddress.ip_address(ip)  # catch typos in the spec

    results = {}
    t_start = time.time()
    speed_up_loader()
    if not args.keep:
        status, body = run(JS_RESET, timeout=60)
        print("reset:", status, body)
        results["reset"] = status == "OK" and body.endswith("left 0")
        if not results["reset"]:
            return 2
    for c in spec["dhcp_servers"].values():
        c["end"] = str(ipaddress.ip_address(c["start"]) + c["max"] - 1)
    js_cfg = {k: spec[k] for k in ("devices", "links", "static", "dhcp_clients", "dhcp_servers", "http")}
    js_cfg["http_off"] = spec.get("http_off", [])
    # ex_7-2: an SFP port has no link until its module is in, so those links come after add_sfp
    sfp = spec.get("sfp")
    late = []
    if sfp:
        on_sfp = lambda l: (l[0] in sfp["routers"] and l[1] == sfp["port"]) or \
            (l[2] in sfp["routers"] and l[3] == sfp["port"])  # noqa: E731
        late = [l for l in spec["links"] if on_sfp(l)]
        js_cfg["links"] = [l for l in spec["links"] if not on_sfp(l)]
    status, body = run(JS_BUILD.replace("__CFG__", json.dumps(js_cfg, ensure_ascii=False)), timeout=90)
    print("build:", status, body)
    results["build"] = status == "OK" and body.startswith("BUILT") and "error" not in body \
        and "failed" not in body
    if sfp:
        from build_network import add_sfp, make_link
        for name in sfp["routers"]:
            results["sfp " + name] = add_sfp(name, sfp["model"])
        for l in late:
            results["link " + " ".join(l[:4])] = make_link(*l)
    times = {"reset + devices + cables": time.time() - t_start}
    t = time.time()
    results.update(configure_routers(spec["routers"]))
    times["routers"] = time.time() - t
    print(f"routers configured in {times['routers']:.0f} s", flush=True)
    t = time.time()
    # links (switch ports ~30 s) and RIP: fast forward instead of the old real 40 s (+ rip_wait)
    fast_forward(2 + (spec.get("rip_wait", 0) + 29) // 30)
    times["links + RIP wait"] = time.time() - t
    t = time.time()
    if spec["dhcp_clients"]:
        results["dhcp"] = renew_parallel(dhcp_groups(spec["dhcp_clients"], spec["links"],
                                                     spec["dhcp_servers"]))
    times["dhcp"] = time.time() - t
    for src, dst in spec["pings"]:
        results[f"ping {src}->{dst}"] = ping_ok(src, dst)
    status, body = run('ipc.appWindow().getActiveWorkspace().getLogicalWorkspace()'
                       '.getWorkspaceImage("png").join(",")', timeout=60)
    if status == "OK":
        (OUT / "topology.png").write_bytes(bytes(int(x) & 0xFF for x in body.split(",")))
    results["image"] = status == "OK"
    times["total"] = time.time() - t_start
    print("---- summary")
    for k, v in results.items():
        print(f"{'PASS' if v else 'FAIL'}  {k}")
    print("---- time")
    for k, v in times.items():
        print(f"{v:6.0f} s  {k}")
    return 0 if all(results.values()) else 2


if __name__ == "__main__":
    sys.exit(main())
