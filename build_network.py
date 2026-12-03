"""Packet Agent: build the assignment network through the loader (cmd.js round trip).

Usage (Packet Tracer must be open with loader.js running in the .pkt):
    python build_network.py 9999
    python build_network.py 9999 --skip-build     # only verify an existing network
    python build_network.py S1234567 --reset     # delete every device in the window first
    python build_network.py S1234567 --reset --config out/config_ex_3-4.json  # from extract_config.py
    python build_network.py S1234567 --reset --ex 3-2   # ex_3-2: 1 switch, 4 PCs, 1 server
    python build_network.py S1234567 --reset --ex 4-1   # ex_4-1: 2 ISR4331 + RIP, 2 PCs
    python build_network.py S1234567 --reset --ex p4-1  # 実習4-1: + 2960s, SiteA/SiteB

Flow: validate config -> build -> wait for DHCP (rule-based retry, bounded)
      -> ping -> save topology image -> write out/report.txt
"""
import argparse
import ipaddress
import json
import re
import sys
import time
from pathlib import Path

from send_cmd import OUT, run

# ---- config (the part that Ollama + Pydantic will fill in later) -----------
NETS_TEMPLATE = [
    {
        "cidr": "192.168.51.0/24",
        "rtPort": "GigabitEthernet0/0",
        "rtIp": "192.168.51.254",
        "svrIp": "192.168.51.252",
        "poolStart": "192.168.51.1",
        "poolEnd": "192.168.51.5",
        "svrNo": 1,
        "pcNos": [1, 2, 3],
        "swX": 320,
    },
    {
        "cidr": "192.168.62.0/24",
        "rtPort": "GigabitEthernet0/1",
        "rtIp": "192.168.62.254",
        "svrIp": "192.168.62.252",
        "poolStart": "192.168.62.1",
        "poolEnd": "192.168.62.5",
        "svrNo": 2,
        "pcNos": [4, 5, 6],
        "swX": 950,
    },
]

# ex_3-2: one network, one switch named sw_<sid>_01, 4 PCs, no console cable. The assignment
# gives no DHCP pool, so the server hands out .1-.10 (same approach as ex_3-4).
NETS_3_2 = [
    {
        "cidr": "192.168.180.0/24",
        "rtPort": "GigabitEthernet0/0",
        "rtIp": "192.168.180.254",
        "svrIp": "192.168.180.250",
        "poolStart": "192.168.180.1",
        "poolEnd": "192.168.180.10",
        "svrNo": 1,
        "pcNos": [1, 2, 3, 4],
        "swX": 640,
        "swNo": 1,
    },
]

PROFILES = {
    "3-4": {"nets": NETS_TEMPLATE, "pcs": 6, "console": True},
    "3-2": {"nets": NETS_3_2, "pcs": 4, "console": False},
}

# ex_4-1: two ISR4331 routers (Display Name and hostname Tokyo / Osaka) joined by a crossover
# cable, RIP, one PC per router on a crossover cable plus a console cable (assignment text in
# assignments/ex_4-1.txt). The attached layout drawing is not available, so the ports are an
# assumption: Gi0/0/0 = the PC's LAN, Gi0/0/1 = the link between the routers.
# Cable types (help/default/IpcAPI, LogicalWorkspace::createLink): ETHERNET_CROSS = 8101,
# CONSOLE = 8108 (Packet Tracer stores it as 8102 = the console/rollover cable; checked 2026-11-10).
EX_4_1 = {
    "routers": [
        {"name": "Tokyo", "x": 330, "y": 130, "pc": 1,
         "lan": ["GigabitEthernet0/0/0", "192.168.25.254", "192.168.25.0/24"],
         "wan": ["GigabitEthernet0/0/1", "192.168.8.254", "192.168.8.0/24"]},
        {"name": "Osaka", "x": 830, "y": 130, "pc": 2,
         "lan": ["GigabitEthernet0/0/0", "192.168.6.254", "192.168.6.0/24"],
         "wan": ["GigabitEthernet0/0/1", "192.168.8.253", "192.168.8.0/24"]},
    ],
    "pcs": {"1": ["192.168.25.1", "192.168.25.254"], "2": ["192.168.6.1", "192.168.6.254"]},
    "pc_name": "pc_{sid}_0{n}",
    "switch": None,  # the PC is cabled straight to the router (crossover)
    "rip_v2": True,
}

# 実習課題4-1 (the practice the 【課題4】 .pkt submission asks for; handout
# assignments/attachments/jisshu_4-1.pdf): routers SiteA / SiteB, a 2960 between each router
# and its PC, PCs cl_<sid>-01/02. Ports from the drawing: router Gi0/0/0 - switch Gi0/1,
# PC Fa0 - switch Fa0/1 (straight), Gi0/0/1 - Gi0/0/1 crossover, PC RS 232 - router Console.
# RIP exactly as the handout types it (router rip + network, no "version 2"); saved with write.
P4_1 = {
    "routers": [
        {"name": "SiteA", "x": 330, "y": 110, "pc": 1,
         "lan": ["GigabitEthernet0/0/0", "192.168.1.254", "192.168.1.0/24"],
         "wan": ["GigabitEthernet0/0/1", "192.168.2.254", "192.168.2.0/24"]},
        {"name": "SiteB", "x": 830, "y": 110, "pc": 2,
         "lan": ["GigabitEthernet0/0/0", "192.168.3.254", "192.168.3.0/24"],
         "wan": ["GigabitEthernet0/0/1", "192.168.2.253", "192.168.2.0/24"]},
    ],
    "pcs": {"1": ["192.168.1.1", "192.168.1.254"], "2": ["192.168.3.1", "192.168.3.254"]},
    "pc_name": "cl_{sid}-0{n}",
    "switch": {"model": "2960-24TT", "names": ["Switch1", "Switch2"],
               "rt_port": "GigabitEthernet0/1", "pc_port": "FastEthernet0/1"},
    "rip_v2": False,
}
# ex_5-1 (assignments/ex_5-1.txt, 2026-11-17): the same shape as ex_4-1 with other names and
# addresses, but THE PORTS ARE THE OTHER WAY ROUND. The layout drawing
# (attachments/ex_5-1_haichi.pdf) and the teacher's example (attachments/ex_5-1_rei.pdf, ③④)
# show Gi0/0/1 = the PC's LAN (192.168.100.1) and Gi0/0/0 = between the routers (192.168.110.1).
# The first builds assumed the ex_4-1 ports and were wrong.
EX_5_1 = {
    "routers": [
        # placed as in the drawing: routers side by side, each PC below and outside (pc_x)
        {"name": "Building-1", "x": 480, "y": 130, "pc": 1, "pc_x": 330,
         "lan": ["GigabitEthernet0/0/1", "192.168.100.1", "192.168.100.0/24"],
         "wan": ["GigabitEthernet0/0/0", "192.168.110.1", "192.168.110.0/24"]},
        {"name": "Building-2", "x": 700, "y": 130, "pc": 2, "pc_x": 850,
         "lan": ["GigabitEthernet0/0/1", "192.168.120.1", "192.168.120.0/24"],
         "wan": ["GigabitEthernet0/0/0", "192.168.110.2", "192.168.110.0/24"]},
    ],
    "pcs": {"1": ["192.168.100.2", "192.168.100.1"], "2": ["192.168.120.2", "192.168.120.1"]},
    "pc_name": "pc_{sid}_0{n}",
    "switch": None,
    "rip_v2": True,
    "no_ping_check": True,
}
# ex_5-2 (assignments/ex_5-2.txt, drawing attachments/ex_5-2_haichi.pdf): added to the ex_5-1
# network. Building-3 / Building-6 with pc_03 / pc_04 (Gi0/0/1 = the PC, Gi0/0/0 = between the
# two new routers, as the drawing shows), and a GLC-TE SFP module in Building-2 and Building-3
# whose port GigabitEthernet0/0/2 joins them (192.168.130.0/24). The drawing says "GLC-TC",
# which Packet Tracer does not have; the handout jisshu_5-2.pdf p.4 uses GLC-TE.
EX_5_2_ADD = {
    "routers": [
        # x: far enough right that the names of pc_02 (x 850) and pc_03 do not overlap
        {"name": "Building-3", "x": 1200, "y": 130, "pc": 3, "pc_x": 1060,
         "lan": ["GigabitEthernet0/0/1", "192.168.140.1", "192.168.140.0/24"],
         "wan": ["GigabitEthernet0/0/0", "192.168.150.1", "192.168.150.0/24"],
         "more": [["GigabitEthernet0/0/2", "192.168.130.2", "192.168.130.0/24"]]},
        {"name": "Building-6", "x": 1420, "y": 130, "pc": 4, "pc_x": 1550,
         "lan": ["GigabitEthernet0/0/1", "192.168.160.1", "192.168.160.0/24"],
         "wan": ["GigabitEthernet0/0/0", "192.168.150.2", "192.168.150.0/24"]},
    ],
    "pcs": {"3": ["192.168.140.2", "192.168.140.1"], "4": ["192.168.160.2", "192.168.160.1"]},
    "pc_name": "pc_{sid}_0{n}",
    "switch": None,
    "rip_v2": True,
    "no_ping_check": True,
    "sfp": {"model": "GLC-TE", "routers": ["Building-2", "Building-3"], "port": "GigabitEthernet0/0/2"},
    "sfp_link": ["Building-2", "GigabitEthernet0/0/2", "Building-3", "GigabitEthernet0/0/2"],
    "join": ["Building-2", "192.168.130.1", "192.168.130.0/24"],  # the old router's new port
}

# 実習課題5-1 (handout attachments/jisshu_5-1.pdf; the 【課題5】 .pkt): the shape of 実習4-1 with
# RouterA / RouterB, 172.16 / 17 / 18.0.0/16 (mask 255.255.0.0, PCs too), RIP as typed in the
# handout (no "version 2"). Saved as pt_5-1_<sid>.pkt.
P5_1 = {
    "routers": [
        {"name": "RouterA", "x": 330, "y": 110, "pc": 1,
         "lan": ["GigabitEthernet0/0/0", "172.16.0.1", "172.16.0.0/16"],
         "wan": ["GigabitEthernet0/0/1", "172.17.0.1", "172.17.0.0/16"]},
        {"name": "RouterB", "x": 830, "y": 110, "pc": 2,
         "lan": ["GigabitEthernet0/0/0", "172.18.0.1", "172.18.0.0/16"],
         "wan": ["GigabitEthernet0/0/1", "172.17.0.2", "172.17.0.0/16"]},
    ],
    "pcs": {"1": ["172.16.0.2", "172.16.0.1", "255.255.0.0"], "2": ["172.18.0.2", "172.18.0.1", "255.255.0.0"]},
    "pc_name": "cl_{sid}-0{n}",
    "switch": {"model": "2960-24TT", "names": ["Switch1", "Switch2"],
               "rt_port": "GigabitEthernet0/1", "pc_port": "FastEthernet0/1"},
    "rip_v2": False,
    "no_ping_check": True,
}
# 実習課題5-2 (attachments/jisshu_5-2.pdf): added to 実習5-1. GLC-TE in RouterB only; its
# GigabitEthernet0/0/2 (172.19.0.1) goes by crossover to RouterC's own GigabitEthernet0/0/1
# (172.19.0.2); RouterC Gi0/0/0 (172.20.0.1) - switch - cl_03. The handout's drawing calls the
# new switch "Switch2", a name 実習5-1 already uses, so it is Switch3 here. pt_5-2_<sid>.pkt.
P5_2_ADD = {
    "routers": [
        {"name": "RouterC", "x": 1330, "y": 110, "pc": 3,
         "lan": ["GigabitEthernet0/0/0", "172.20.0.1", "172.20.0.0/16"],
         "wan": ["GigabitEthernet0/0/1", "172.19.0.2", "172.19.0.0/16"]},
    ],
    "pcs": {"3": ["172.20.0.2", "172.20.0.1", "255.255.0.0"]},
    "pc_name": "cl_{sid}-0{n}",
    "switch": {"model": "2960-24TT", "names": ["Switch3"],
               "rt_port": "GigabitEthernet0/1", "pc_port": "FastEthernet0/1"},
    "rip_v2": False,
    "no_ping_check": True,
    "sfp": {"model": "GLC-TE", "routers": ["RouterB"], "port": "GigabitEthernet0/0/2"},
    "sfp_link": ["RouterB", "GigabitEthernet0/0/2", "RouterC", "GigabitEthernet0/0/1"],
    "join": ["RouterB", "172.19.0.1", "172.19.0.0/16"],
}
# ex_6-1 (assignments/ex_6-1.txt, drawing attachments/ex_6-1_haichi.pdf, 2026-11-24): four
# ISR4331 in a row Sapporo - Tokyo - Osaka - Fukuoka, RIP, one PC per router (crossover + console).
# Ports from the drawing: G0/0/0 = the PC on every router; Sapporo G0/0/1 - Tokyo G0/0/1
# (192.168.2.0/24); Tokyo G0/0/2 - Osaka G0/0/1 (4.0/24); Osaka G0/0/2 - Fukuoka G0/0/1 (6.0/24).
# Tokyo and Osaka get an SFP module for G0/0/2 (the drawing says GLC-TC; Packet Tracer has
# GLC-TE, as in ex_5-2). Each PC has its own name prefix (SA_/TO_/OS_/FU_<sid>-01).
EX_6_1 = {
    "routers": [
        {"name": "Sapporo", "x": 360, "y": 130, "pc": 1, "pc_x": 220, "pc_name": "SA_{sid}-01",
         "lan": ["GigabitEthernet0/0/0", "192.168.1.254", "192.168.1.0/24"],
         "wan": ["GigabitEthernet0/0/1", "192.168.2.253", "192.168.2.0/24"]},
        {"name": "Tokyo", "x": 580, "y": 130, "pc": 2, "pc_x": 700, "pc_name": "TO_{sid}-01",
         "lan": ["GigabitEthernet0/0/0", "192.168.3.254", "192.168.3.0/24"],
         "wan": ["GigabitEthernet0/0/1", "192.168.2.254", "192.168.2.0/24"],
         "more": [["GigabitEthernet0/0/2", "192.168.4.254", "192.168.4.0/24"]]},
        {"name": "Osaka", "x": 1020, "y": 130, "pc": 3, "pc_x": 890, "pc_name": "OS_{sid}-01",
         "lan": ["GigabitEthernet0/0/0", "192.168.5.254", "192.168.5.0/24"],
         "wan": ["GigabitEthernet0/0/1", "192.168.4.253", "192.168.4.0/24"],
         "more": [["GigabitEthernet0/0/2", "192.168.6.254", "192.168.6.0/24"]]},
        {"name": "Fukuoka", "x": 1240, "y": 130, "pc": 4, "pc_x": 1380, "pc_name": "FU_{sid}-01",
         "lan": ["GigabitEthernet0/0/0", "192.168.7.254", "192.168.7.0/24"],
         "wan": ["GigabitEthernet0/0/1", "192.168.6.253", "192.168.6.0/24"]},
    ],
    "pcs": {"1": ["192.168.1.100", "192.168.1.254"], "2": ["192.168.3.100", "192.168.3.254"],
            "3": ["192.168.5.100", "192.168.5.254"], "4": ["192.168.7.100", "192.168.7.254"]},
    "pc_name": "pc_{sid}_0{n}",  # not used: every router names its PC
    "switch": None,
    "rip_v2": True,
    "no_ping_check": True,
    "sfp": {"model": "GLC-TE", "routers": ["Tokyo", "Osaka"], "port": "GigabitEthernet0/0/2"},
    # router-to-router crossover links, made after the SFP modules are in
    "links": [["Sapporo", "GigabitEthernet0/0/1", "Tokyo", "GigabitEthernet0/0/1"],
              ["Tokyo", "GigabitEthernet0/0/2", "Osaka", "GigabitEthernet0/0/1"],
              ["Osaka", "GigabitEthernet0/0/2", "Fukuoka", "GigabitEthernet0/0/1"]],
}
CONFIGS_4_1 = {"4-1": EX_4_1, "p4-1": P4_1, "5-1": EX_5_1, "p5-1": P5_1, "6-1": EX_6_1}
ADD_ONS = {"5-2": ("5-1", EX_5_2_ADD), "p5-2": ("p5-1", P5_2_ADD)}  # ex: (base ex, what to add)

# ---- JavaScript templates (ES5 only: var / function). Placeholders are replaced. ----
JS_BUILD = r"""
var SID = __SID__;
var NETS = __NETS__;
var RT_X = __RTX__;
var CONSOLE = __CONSOLE__;
// Labels like "pc_s1234567_01" are about 130 px wide: hosts are 150 px apart (was 100 and the
// labels overlapped in the first submission).
var HOST_STEP = 150;
var BUILD_LOG = [];

function nm(prefix, n) {
  return prefix + "_" + SID + "_0" + n;
}

function safe(label, fn) {
  try {
    fn();
  } catch (e) {
    BUILD_LOG.push(label + " error: " + e);
  }
}

function link(lw, a, pa, b, pb) {
  var ok = lw.createLink(a, pa, b, pb, 8100);
  if (!ok) {
    BUILD_LOG.push("link failed: " + a + ":" + pa + " - " + b + ":" + pb);
  }
  return ok;
}

function buildNet(lw, net, rtName, c, idx) {
  var sw = lw.addDevice(1, "2960-24TT", c.swX, 250);
  // ex_3-4 names no switch: set Switch0/1 so a rebuild after --reset is not Switch2/Switch3
  var swName = c.swNo ? nm("sw", c.swNo) : "Switch" + idx;
  safe("switch name", function () { net.getDevice(sw).setName(swName); sw = swName; });
  var svrName = nm("svr", c.svrNo);
  var sv = lw.addDevice(9, "Server-PT", c.swX - 75 - HOST_STEP, 420);
  net.getDevice(sv).setName(svrName);

  link(lw, rtName, c.rtPort, sw, "FastEthernet0/1");
  link(lw, svrName, "FastEthernet0", sw, "FastEthernet0/2");

  safe("router ip", function () {
    var rp = net.getDevice(rtName).getPort(c.rtPort);
    rp.setIpSubnetMask(c.rtIp, c.mask);
    rp.setPower(true);
  });

  safe("server ip", function () {
    var dev = net.getDevice(svrName);
    dev.getPort("FastEthernet0").setIpSubnetMask(c.svrIp, c.mask);
    dev.setDefaultGateway(c.rtIp);
  });

  safe("dhcp", function () {
    var proc = net.getDevice(svrName).getProcess("DhcpServerMain")
      .getDhcpServerProcessByPortName("FastEthernet0");
    var pool = proc.getPoolAt(0);
    pool.setNetworkAddress(c.netAddr);
    pool.setDefaultRouter(c.rtIp);
    pool.setStartIp(c.poolStart);
    pool.setEndIp(c.poolEnd);
    proc.setEnable(true);
  });

  for (var j = 0; j < c.pcNos.length; j++) {
    var pcName = nm("pc", c.pcNos[j]);
    var pc = lw.addDevice(8, "PC-PT", c.swX - 75 + j * HOST_STEP, 420);
    net.getDevice(pc).setName(pcName);
    link(lw, pcName, "FastEthernet0", sw, "FastEthernet0/" + (3 + j));
    net.getDevice(pcName).getPort("FastEthernet0").setDhcpClientFlag(true);
  }
}

function buildAll() {
  var lw = ipc.appWindow().getActiveWorkspace().getLogicalWorkspace();
  var net = ipc.network();
  var rtName = nm("rt", 1);
  if (net.getDevice(rtName)) {
    return "ALREADY_BUILT";
  }
  var r = lw.addDevice(0, "1941", RT_X, 80);
  net.getDevice(r).setName(rtName);
  for (var i = 0; i < NETS.length; i++) {
    buildNet(lw, net, rtName, NETS[i], i);
  }
  if (CONSOLE) {
    link(lw, rtName, "Console", nm("pc", 1), "RS 232");
  }
  return "BUILT|" + BUILD_LOG.join(" ; ");
}
buildAll();
"""

JS_BUILD_4_1 = r"""
var SID = __SID__;
var CFG = __CFG__;
var LOG = [];
function safe(label, fn) { try { fn(); } catch (e) { LOG.push(label + " error: " + e); } }
function link(lw, a, pa, b, pb, type) {
  if (!lw.createLink(a, pa, b, pb, type)) { LOG.push("link failed: " + a + ":" + pa + " - " + b + ":" + pb); }
}
function addPc(lw, net, r, i) {
  var pcName = (r.pc_name || CFG.pc_name).replace("{sid}", SID).replace("{n}", String(r.pc));
  var pcCfg = CFG.pcs[String(r.pc)];
  var sw = CFG.switch;
  net.getDevice(lw.addDevice(8, "PC-PT", r.pc_x || r.x, r.y + (sw ? 300 : 230))).setName(pcName);
  safe("pc ip", function () {
    var d = net.getDevice(pcName);
    d.getPort("FastEthernet0").setDhcpClientFlag(false);
    d.getPort("FastEthernet0").setIpSubnetMask(pcCfg[0], pcCfg[2] || "255.255.255.0");
    d.setDefaultGateway(pcCfg[1]);
  });
  if (sw) {
    net.getDevice(lw.addDevice(1, sw.model, r.x, r.y + 150)).setName(sw.names[i]);
    link(lw, r.name, r.lan[0], sw.names[i], sw.rt_port, 8100);
    link(lw, pcName, "FastEthernet0", sw.names[i], sw.pc_port, 8100);
  } else {
    link(lw, r.name, r.lan[0], pcName, "FastEthernet0", 8101);
  }
  link(lw, r.name, "Console", pcName, "RS 232", 8108);
}
function build() {
  var lw = ipc.appWindow().getActiveWorkspace().getLogicalWorkspace();
  var net = ipc.network();
  if (net.getDevice(CFG.routers[0].name)) { return "ALREADY_BUILT"; }
  for (var i = 0; i < CFG.routers.length; i++) {
    var r = CFG.routers[i];
    net.getDevice(lw.addDevice(0, "ISR4331", r.x, r.y)).setName(r.name);
    addPc(lw, net, r, i);
  }
  // an add-on with one router is joined by its sfp_link instead; CFG.links: made from Python
  if (CFG.routers.length > 1 && !CFG.links) {
    link(lw, CFG.routers[0].name, CFG.routers[0].wan[0], CFG.routers[1].name, CFG.routers[1].wan[0], 8101);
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
var removed = [];
for (var j = 0; j < names.length; j++) {
  if (names[j].indexOf("Power Distribution") === 0) { continue; }
  if (lw.removeDevice(names[j])) { removed.push(names[j]); }
}
var left = [];
for (var k = 0; k < n.getDeviceCount(); k++) {
  var name = n.getDeviceAt(k).getName();
  if (name.indexOf("Power Distribution") !== 0) { left.push(name); }
}
"removed " + removed.length + " of " + names.length + "; other devices left " + left.length;
"""

JS_GET_IPS = r"""
var names = __NAMES__;
var n = ipc.network();
var out = [];
for (var i = 0; i < names.length; i++) {
  var d = n.getDevice(names[i]);
  if (!d) { out.push(names[i] + "=missing"); continue; }
  out.push(names[i] + "=" + d.getPort("FastEthernet0").getIpAddress());
}
out.join(",");
"""

JS_RENEW = r"""
var names = __NAMES__;
var n = ipc.network();
for (var i = 0; i < names.length; i++) {
  var d = n.getDevice(names[i]);
  if (d) { d.getCommandLine().enterCommand("ipconfig /renew"); }
}
"sent";
"""

JS_DIAG = r"""
var pcs = __PCS__;
var svrs = __SVRS__;
var n = ipc.network();
var out = [];
for (var i = 0; i < pcs.length; i++) {
  var d = n.getDevice(pcs[i]);
  if (!d) { out.push(pcs[i] + ":missing"); continue; }
  var p = d.getPort("FastEthernet0");
  out.push(pcs[i] + ":up=" + p.isPortUp() + ",dhcp=" + p.isDhcpClientOn() + ",ip=" + p.getIpAddress());
}
for (var j = 0; j < svrs.length; j++) {
  var s = n.getDevice(svrs[j]);
  if (!s) { out.push(svrs[j] + ":missing"); continue; }
  var proc = s.getProcess("DhcpServerMain").getDhcpServerProcessByPortName("FastEthernet0");
  out.push(svrs[j] + ":dhcp_on=" + proc.isEnable() + ",ip=" + s.getPort("FastEthernet0").getIpAddress());
}
out.join(" | ");
"""

JS_PING = r"""
ipc.network().getDevice(__SRC__).getCommandLine().enterCommand("ping __DST__");
"sent";
"""

JS_OUTPUT = r"""
ipc.network().getDevice(__SRC__).getCommandLine().getOutput();
"""

JS_IMAGE = (
    'ipc.appWindow().getActiveWorkspace().getLogicalWorkspace()'
    '.getWorkspaceImage("png").join(",")'
)

REPORT = []


def log(msg):
    print(msg)
    REPORT.append(msg)


def make_js_nets(cfg_nets):
    nets = []
    for c in cfg_nets:
        n = ipaddress.ip_network(c["cidr"])
        d = dict(c)
        d["netAddr"] = str(n.network_address)
        d["mask"] = str(n.netmask)
        d.pop("cidr")
        nets.append(d)
    return nets


def validate(sid, cfg_nets, n_pcs=6):
    errors = []
    if not re.fullmatch(r"[A-Za-z0-9]+", sid):
        errors.append("student id must be letters/digits only: " + sid)
    all_pcs = []
    for c in cfg_nets:
        try:
            n = ipaddress.ip_network(c["cidr"])
        except ValueError as e:
            errors.append("bad cidr: " + str(e))
            continue
        if n.prefixlen != 24:
            errors.append(c["cidr"] + ": only /24 is supported (setNetworkMask is unresolved)")
        ips = {}
        for key in ("rtIp", "svrIp", "poolStart", "poolEnd"):
            try:
                ips[key] = ipaddress.ip_address(c[key])
            except ValueError as e:
                errors.append(c["cidr"] + " " + key + ": " + str(e))
        for key, ip in ips.items():
            if ip not in n:
                errors.append(c["cidr"] + ": " + key + " " + str(ip) + " is outside the subnet")
        if "poolStart" in ips and "poolEnd" in ips:
            if ips["poolStart"] > ips["poolEnd"]:
                errors.append(c["cidr"] + ": poolStart is after poolEnd")
            for key in ("rtIp", "svrIp"):
                if key in ips and ips["poolStart"] <= ips[key] <= ips["poolEnd"]:
                    errors.append(c["cidr"] + ": " + key + " is inside the DHCP pool")
            pool_size = int(ips["poolEnd"]) - int(ips["poolStart"]) + 1
            if pool_size < len(c["pcNos"]):
                errors.append(c["cidr"] + ": DHCP pool is smaller than the number of PCs")
        all_pcs.extend(c["pcNos"])
    if sorted(all_pcs) != list(range(1, n_pcs + 1)):
        errors.append(f"pcNos must be 1..{n_pcs} without duplicates: " + str(sorted(all_pcs)))
    return errors


def pc_names(sid, cfg_nets):
    return [f"pc_{sid}_0{n:d}" for c in cfg_nets for n in c["pcNos"]]


def svr_names(sid, cfg_nets):
    return [f"svr_{sid}_0{c['svrNo']:d}" for c in cfg_nets]


def parse_ips(body):
    result = {}
    for item in body.split(","):
        if "=" in item:
            k, v = item.split("=", 1)
            result[k] = v
    return result


def step_build(sid, cfg_nets, console=True):
    rt_x = sum(c["swX"] for c in cfg_nets) // len(cfg_nets)
    code = (
        JS_BUILD.replace("__SID__", json.dumps(sid))
        .replace("__NETS__", json.dumps(make_js_nets(cfg_nets)))
        .replace("__RTX__", str(rt_x))
        .replace("__CONSOLE__", json.dumps(console))
    )
    status, body = run(code, timeout=90)
    log(f"build: {status} {body}")
    if status != "OK":
        return False
    if body == "ALREADY_BUILT":
        log("build: network already exists. skipping (use a fresh .pkt for a clean run)")
        return True
    return body.startswith("BUILT") and " error: " not in body and "link failed" not in body


def step_dhcp(sid, cfg_nets, first_wait=40, tries=8, interval=15):
    pcs = pc_names(sid, cfg_nets)
    log("dhcp: fast forward for the links to come up (was a real wait of %d s)" % first_wait)
    fast_forward(2)
    for i in range(1, tries + 1):
        run(JS_RENEW.replace("__NAMES__", json.dumps(pcs)))
        fast_forward()  # was a real wait of `interval` s
        time.sleep(0.3)
        status, body = run(JS_GET_IPS.replace("__NAMES__", json.dumps(pcs)))
        log(f"dhcp try {i:d}/{tries:d}: {status} {body}")
        if status == "OK":
            ips = parse_ips(body)
            if len(ips) == len(pcs) and all(v not in ("0.0.0.0", "missing") for v in ips.values()):
                return True
    status, body = run(
        JS_DIAG.replace("__PCS__", json.dumps(pcs))
        .replace("__SVRS__", json.dumps(svr_names(sid, cfg_nets)))
    )
    log(f"dhcp diagnosis: {status} {body}")
    return False


def step_ping(sid, cfg_nets):
    src = f"pc_{sid}_01"
    dst = cfg_nets[-1]["svrIp"]  # ex_3-4: the server on the other network
    run(JS_PING.replace("__SRC__", json.dumps(src)).replace("__DST__", dst))
    fast_forward()  # was a real 15 s
    time.sleep(0.3)
    status, body = run(JS_OUTPUT.replace("__SRC__", json.dumps(src)))
    if status != "OK":
        log(f"ping: could not read output: {status} {body[:200]}")
        return False
    idx = body.rfind("ping " + dst)
    block = body[idx:] if idx >= 0 else body
    replies = block.count("Reply from " + dst)
    log(f"ping {src} -> {dst}: {replies:d} replies")
    return replies >= 3


def step_image():
    status, body = run(JS_IMAGE, timeout=60)
    if status != "OK":
        log("image: " + status + " " + body[:200])
        return False
    data = bytes(int(x) & 0xFF for x in body.split(","))
    path = OUT / "topology.png"
    path.write_bytes(data)
    log(f"image: {path} ({len(data):d} bytes, header {data[:8].hex()})")
    return data[:8].hex() == "89504e470d0a1a0a"


# ---- ex_4-1 -----------------------------------------------------------------
def router_commands(r, rip_v2=True):
    """IOS commands for one 4-1 router: hostname, both ports, RIP. ex_4-1 uses v2 and no
    auto-summary (the assignment leaves the RIP details open, "set what is appropriate");
    the practice p4-1 types only what its handout shows."""
    cmds = ["configure terminal", f"hostname {r['name']}"]
    ports = [r["lan"], r["wan"]] + r.get("more", [])
    for port, ip, cidr in ports:
        mask = str(ipaddress.ip_network(cidr).netmask)
        cmds += [f"interface {port}", f"ip address {ip} {mask}", "no shutdown", "exit"]
    cmds += ["router rip"] + (["version 2", "no auto-summary"] if rip_v2 else [])
    cmds += [f"network {ipaddress.ip_network(p[2]).network_address}" for p in ports]
    cmds += ["end"]
    return cmds


def fast_forward(times=1):
    from build_spec import fast_forward as ff
    ff(times)


def save_cmds():
    # "copy running-config startup-config" asks "Destination filename [startup-config]?":
    # the empty command after it is the Enter that answers (IOS runs them in order, 2026-11-25)
    return ["copy running-config startup-config", ""]


def check_saved_routers(want):
    """want: {name: (hostname, [(port, ip), ...])}. One call reads every router. PASS when the
    hostname and addresses match, the last copy printed [OK] and no "% " error line appeared."""
    js = r"""
var W = __WANT__, R = {};
for (var n in W) {
  var d = ipc.network().getDevice(n), o = String(d.getCommandLine().getOutput());
  var c = o.lastIndexOf("copy running-config startup-config");
  R[n] = {host: String(d.getHostName()),
          ips: W[n].map(function (p) { return String(d.getPort(p).getIpAddress()); }),
          saved: c >= 0 && o.indexOf("[OK]", c) >= 0,
          errors: o.split("\n").filter(function (l) { return /^\s*% /.test(l); })};
}
JSON.stringify(R);
"""
    got = {}
    for _ in range(25):
        status, body = run(js.replace("__WANT__", json.dumps({n: [p for p, _ip in v[1]] for n, v in want.items()})),
                           timeout=60)
        got = json.loads(body) if status == "OK" else {}
        if got and all(g["saved"] for g in got.values()):
            break
        time.sleep(0.2)
    results = {}
    for n, (host, ports) in want.items():
        g = got.get(n, {"host": "", "ips": [], "saved": False, "errors": ["no answer"]})
        log(f"{n}: hostname={g['host']} ips={','.join(g['ips'])} saved={g['saved']} error_lines={g['errors']}")
        results[n] = (g["host"] == host and g["ips"] == [ip for _p, ip in ports]
                      and g["saved"] and not g["errors"])
    return results


def configure_routers_4_1(routers, rip_v2=True):
    """Every router at once (2026-11-25, as build_spec.configure_routers): fast forward through
    the boot, all routers to "#" together, each router's whole list (+ save) in one call, one
    call to check. Was one router after another, one command a second (removed 2026-12-03)."""
    from build_spec import cli_send, cli_state, ready_all

    names = [r["name"] for r in routers]
    t = time.time()
    for _ in range(20):
        state = cli_state(names)
        if len(state) == len(names) and all("[yes/no]:" in out or p.strip().endswith((">", "#"))
                                             for p, out in state.values()):
            break
        fast_forward()
    ready = ready_all(names)
    results = {n: False for n in names if n not in ready}
    for n in results:
        log(f"{n}: could not reach the # prompt")
    cli_send({r["name"]: router_commands(r, rip_v2) + save_cmds() for r in routers if r["name"] in ready})
    want = {r["name"]: (r["name"], [(p[0], p[1]) for p in [r["lan"], r["wan"]] + r.get("more", [])])
            for r in routers if r["name"] in ready}
    results.update(check_saved_routers(want))
    log(f"routers configured in {time.time() - t:.1f} s")
    return results


def step_ping_4_1(sid, cfg, tries=8, interval=15):
    """PC 1 -> PC 2 crosses both routers: passes once RIP has exchanged the routes."""
    src, dst = cfg["pc_name"].format(sid=sid, n=1), cfg["pcs"]["2"][0]
    if cfg.get("no_ping_check"):
        # No ping here: whatever is typed now stays in the console history and shows in the
        # screenshots (grading 2026-11-17: no unrelated output, no errors in a shot). A check
        # from pc_01 left "Request timed out" in ex_5-1 ⑮; a check from the router's console
        # left its pings in ②. shoot_all.py checks the RIP route (④⑩) and the pings (⑭..⑯).
        log("ping check skipped (kept out of the console history); fast forward for RIP (was 60 s)")
        fast_forward(2)
        return True
    for i in range(1, tries + 1):
        run(JS_PING.replace("__SRC__", json.dumps(src)).replace("__DST__", dst))
        fast_forward()  # was a real wait of `interval` s
        time.sleep(0.3)
        status, body = run(JS_OUTPUT.replace("__SRC__", json.dumps(src)))
        block = body[body.rfind("ping " + dst):] if status == "OK" else ""
        replies = block.count("Reply from " + dst)
        log(f"ping try {i:d}/{tries:d} {src} -> {dst}: {replies:d} replies")
        if replies >= 3:
            return True
    return False


def add_sfp(name, model):
    """Put an SFP module into the router's GigabitEthernet0/0/2 cage, as the handout does it:
    power off, insert, power on. The ISR4331's module tree (seen 2026-11-17): root -> slot 0
    (fixed) -> slot 0 (type 32) -> two SFP slots (type 30); index 1 is the 0/0/2 cage
    (slot path "0/0/1"; a crossover link on GigabitEthernet0/0/2 then works)."""
    d = "ipc.network().getDevice(%s)" % json.dumps(name)
    cage = d + ".getRootModule().getModuleAt(0).getModuleAt(0)"
    _, has = run(f"'' + ({cage}.getModuleAt(1) ? 'yes' : 'no')")
    if has.strip() == "yes":
        log(f"{name}: SFP slot already has a module")
        return True
    run(f"{d}.setPower(false); 'off'")
    time.sleep(0.3)  # was 2 / 1 / 3 s; the boot after power on is fast forwarded with the routers
    _, added = run(f"'' + {cage}.addModuleAt({json.dumps(model)}, 1)")
    run(f"{d}.setPower(true); 'on'")
    time.sleep(0.3)
    _, has = run(f"'' + ({cage}.getModuleAt(1) ? 'yes' : 'no')")
    log(f"{name}: {model} added={added.strip()} present={has.strip()}")
    return has.strip() == "yes"


def make_link(a, pa, b, pb, cable=8101):
    """A crossover link a:pa - b:pb (skipped when pa already has one)."""
    status, body = run(
        "var lw = ipc.appWindow().getActiveWorkspace().getLogicalWorkspace();"
        "var d = ipc.network().getDevice(%s); var p = d.getPort(%s);"
        "(p.getLink() ? 'linked already' : 'link=' + lw.createLink(%s, %s, %s, %s, %d))"
        % (json.dumps(a), json.dumps(pa), json.dumps(a), json.dumps(pa),
           json.dumps(b), json.dumps(pb), cable))
    log(f"link {a} {pa} - {b} {pb}: {status} {body}")
    return status == "OK" and body.strip() in ("link=true", "linked already")


def console_config(name, cmds):
    """Type config commands on a router that is already set up, then save. True when no IOS
    error line appeared and the save printed [OK]."""
    import pt_gui

    from build_spec import cli_send

    if not pt_gui.ready_privileged(name):
        log(f"{name}: could not reach the # prompt")
        return False
    before = pt_gui.output(name)
    cli_send({name: cmds + save_cmds()})  # one call (was one command a second, 2026-11-25)
    out = ""
    for _ in range(25):
        out = pt_gui.output(name)
        c = out.rfind("copy running-config startup-config")
        if c >= 0 and "[OK]" in out[c:]:
            break
        time.sleep(0.2)
    new = out[len(before):] if out.startswith(before) else out[out.find(cmds[0], max(0, len(out) - 3000)):]
    invalid = [line for line in new.splitlines() if line.lstrip().startswith("% ")]
    c = out.rfind("copy running-config startup-config")
    saved = c >= 0 and "[OK]" in out[c:]
    log(f"{name}: extra config saved={saved} error_lines={invalid}")
    return saved and not invalid


def main_5_2(args):
    """An add-on (ADD_ONS): the base network (built first with --reset) plus more devices,
    an SFP module and the link on its port. ex_5-2 = ex_5-1 + EX_5_2_ADD, p5-2 = p5-1 + P5_2_ADD."""
    ex = args.ex
    base, cfg = ADD_ONS[ex]
    results = {}
    if args.reset:
        args.ex = base
        results.update({base + " " + k: v for k, v in main_4_1(args).items()})
        args.ex = ex
        if not all(results.values()):
            return results
    status, body = run(JS_BUILD_4_1.replace("__SID__", json.dumps(args.sid))
                       .replace("__CFG__", json.dumps(cfg)), timeout=90)
    log(f"build: {status} {body}")
    results["build"] = (status == "OK" and body.startswith(("BUILT", "ALREADY_BUILT"))
                        and "error" not in body and "link failed" not in body)
    if not results["build"]:
        return results
    sfp = cfg["sfp"]
    for name in sfp["routers"]:
        results["sfp " + name] = add_sfp(name, sfp["model"])
    results["sfp link"] = make_link(*cfg["sfp_link"])
    for n, ok in configure_routers_4_1(cfg["routers"], cfg["rip_v2"]).items():
        results["router " + n] = ok
    name, ip, cidr = cfg["join"]
    mask = str(ipaddress.ip_network(cidr).netmask)
    results["router " + name] = console_config(name, [
        "configure terminal", f"interface {sfp['port']}", f"ip address {ip} {mask}", "no shutdown",
        "exit", "router rip", f"network {ipaddress.ip_network(cidr).network_address}", "end"])
    log("links and RIP: fast forward (was a real 90 s wait)")
    fast_forward(4)
    results["image"] = step_image()
    return results


def main_4_1(args):
    cfg = CONFIGS_4_1[args.ex]
    results = {}
    if args.reset and not args.skip_build:
        status, body = run(JS_RESET, timeout=60)
        log(f"reset: {status} {body}")
        results["reset"] = status == "OK" and body.endswith("other devices left 0")
        if not results["reset"]:
            return results
    if not args.skip_build:
        status, body = run(JS_BUILD_4_1.replace("__SID__", json.dumps(args.sid))
                           .replace("__CFG__", json.dumps(cfg)), timeout=90)
        log(f"build: {status} {body}")
        results["build"] = (status == "OK" and body.startswith("BUILT") and "error" not in body
                            and "link failed" not in body)
        if not results["build"]:
            return results
        if cfg.get("links"):  # ex_6-1: SFP modules first, then the router-to-router links
            for name in cfg["sfp"]["routers"]:
                results["sfp " + name] = add_sfp(name, cfg["sfp"]["model"])
            for a, pa, b, pb in cfg["links"]:
                results[f"link {a}-{b}"] = make_link(a, pa, b, pb)
        for n, ok in configure_routers_4_1(cfg["routers"], cfg["rip_v2"]).items():
            results["router " + n] = ok
        log("links and RIP: fast forward (was a real 40 s wait)")
        fast_forward(2)
    results["ping"] = step_ping_4_1(args.sid, cfg)
    results["image"] = step_image()
    return results


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("sid", help="student number (used in device names)")
    ap.add_argument("--skip-build", action="store_true")
    ap.add_argument("--reset", action="store_true", help="delete every device in the window first")
    ap.add_argument("--config", help="JSON from extract_config.py (default: NETS_TEMPLATE)")
    ap.add_argument("--ex", default="3-4",
                    choices=sorted(PROFILES) + sorted(CONFIGS_4_1) + sorted(ADD_ONS),
                    help="assignment profile (5-2 / p5-2: without --reset they add to the 5-1 / "
                         "p5-1 network that is already in the window)")
    args = ap.parse_args()
    from screen import check_sid
    if check_sid(args.sid):
        log("stop: " + check_sid(args.sid))
        return 1
    from send_cmd import speed_up_loader
    speed_up_loader()  # loader round trips ~1 s -> ~0.05 s (2026-11-25)
    t_start = time.time()
    try:
        return _main(args)
    finally:
        log(f"---- time: {time.time() - t_start:.1f} s")


def _main(args):

    if args.ex in CONFIGS_4_1 or args.ex in ADD_ONS:
        if not re.fullmatch(r"[A-Za-z0-9]+", args.sid):
            log("config error: student id must be letters/digits only: " + args.sid)
            return 1
        results = main_5_2(args) if args.ex in ADD_ONS else main_4_1(args)
        log("---- summary ----")
        for k, v in results.items():
            log(f"{k:<12} {'PASS' if v else 'FAIL'}")
        (OUT / "report.txt").write_text("\n".join(REPORT), encoding="utf-8")
        return 0 if results and all(results.values()) else 2

    profile = PROFILES[args.ex]
    nets = profile["nets"]
    if args.config:
        cfg = json.loads(Path(args.config).read_text(encoding="utf-8"))
        if not cfg.get("ok"):
            log(f"stopped: {args.config} is marked not usable: {cfg.get('problems')}")
            return 1
        nets = cfg["nets"]
        log(f"config: {args.config} ({len(nets)} networks)")

    errors = validate(args.sid, nets, profile["pcs"])
    if errors:
        for e in errors:
            log("config error: " + e)
        return 1

    results = {}
    if args.reset and not args.skip_build:
        status, body = run(JS_RESET, timeout=60)
        log(f"reset: {status} {body}")
        results["reset"] = status == "OK" and body.endswith("other devices left 0")
        if not results["reset"]:
            log("stopped: reset did not remove every device")
            return 2
    if not args.skip_build:
        results["build"] = step_build(args.sid, nets, profile["console"])
        if not results["build"]:
            log("stopped: build failed")
    if args.skip_build or results.get("build"):
        results["dhcp"] = step_dhcp(args.sid, nets)
        if results["dhcp"]:
            results["ping"] = step_ping(args.sid, nets)
        results["image"] = step_image()

    log("---- summary ----")
    for k, v in results.items():
        log(f"{k:<6} {'PASS' if v else 'FAIL'}")
    (OUT / "report.txt").write_text("\n".join(REPORT), encoding="utf-8")
    return 0 if results and all(results.values()) else 2


if __name__ == "__main__":
    sys.exit(main())