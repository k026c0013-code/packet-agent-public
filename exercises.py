"""One table per 演習課題: network, shots, report title (2026-11-25).

Adding a new exercise = one entry in EX below. Nothing else to edit:
  - build_spec.py builds `network` (same format as build_spec.SPECS) when builder is "spec";
    builder "network" means build_network.py with its own profile of the same name
    (CONFIGS_4_1 / ADD_ONS, e.g. 6-1).
  - shoot_all.py takes the device lists and the shot groups from here.
  - make_report.py takes the title, the item count, and the circled marks from here.
  - run_assignment.py picks the builder from here: one command for the whole exercise.

Shot groups: (mark, heading, rows). Each row is (sub, kind, device, extra):
  - caption of the first row = mark + heading + "\\n　　" + sub; later rows = "　　" + sub
    (the teacher's example: the circled number only on the first shot of a group);
    sub None = a one-line caption (mark + heading), e.g. ① the workspace.
  - kind: workspace / cli (router's own CLI tab) / term (PC Terminal -> router console) /
    ping / dhcp (server's Services > DHCP) / web (PC's Web Browser); see shoot_all.run_cropped.
  - device / extra: "{sid}" is replaced by the student number (upper case, S1234567).
    cli / term: extra = (router, command). ping: extra = address. web: extra = URL.
Captions keep the assignment's wording, "XXXX" included (the teacher's example does too).
"""
from build_spec import CONSOLE, CROSS, M24, STRAIGHT, pc, router, server, switch

# show commands and how the assignments write them (double spaces as in the texts)
HOSTNAME, INTERFACE, ROUTE = ("show running-config | section hostname",
                              "show running-config | section interface", "show ip route")
TEXT = {HOSTNAME: "show  running-config |  section  hostname",
        INTERFACE: "show  running-config |  section  interface", ROUTE: "show ip route"}
WORKSPACE = ("①", "構成したネットワークのワークスペース", [(None, "workspace", None, None)])


def fill(obj, sid):
    from screen import name_id
    sid = name_id(sid)
    if isinstance(obj, str):
        return obj.replace("{sid}", sid)
    if isinstance(obj, (list, tuple)):
        return type(obj)(fill(x, sid) for x in obj)
    return obj


def make_plan(groups, sid):
    """[(no, caption, kind, device, extra)] numbered 1.. in the order of the groups."""
    items, no = [], 1
    for mark, head, rows in groups:
        for j, (sub, kind, dev, extra) in enumerate(rows):
            if sub is None:
                title = f"{mark}{head}"
            elif j == 0:
                title = f"{mark}{head}\n　　{sub}"
            else:
                title = f"　　{sub}"
            items.append((no, title, kind, fill(dev, sid), fill(extra, sid)))
            no += 1
    return items


def three_shows(dev, rt, kind="term"):
    """route, hostname, interface: the three commands of ex_6-1 / 6-2, one shot each."""
    return [(TEXT[c], kind, dev, (rt, c)) for c in (ROUTE, HOSTNAME, INTERFACE)]


def shoot_spec(e):
    """The entry in the form shoot_all.EXERCISES uses."""
    s = {"pcs": len(e["pcs"]), "svrs": 0, "switches": e.get("switches", []),
         "pc_names": lambda sid: fill(e["pcs"], sid),
         "routers_fn": lambda sid: fill(e["routers"], sid), "routers": [],
         "plan": lambda sid, ips: make_plan(e["groups"], sid),
         "router_setup": False, "cropped": True}
    # only keys that are set: run_cropped uses spec.get("filler", <default>), and a key holding
    # None hid that default (6-1 lost its filler lines and ③④ could not be cropped, 2026-11-25)
    if e.get("ws_extra"):
        s["ws_extra"] = lambda sid: fill(e["ws_extra"], sid)
    if e.get("filler"):
        s["filler"] = e["filler"]
    return s


EX = {}

# ---------------------------------------------------------------- 6-1
_PC61 = (("SA", "Sapporo", "192.168.1.100"), ("TO", "Tokyo", "192.168.3.100"),
         ("OS", "Osaka", "192.168.5.100"), ("FU", "Fukuoka", "192.168.7.100"))
EX["6-1"] = {
    "title": "【演習課題6-1】RIPによるルーティング①",
    "builder": "network",  # build_network.EX_6_1 (ISR4331 + SFP modules)
    "routers": [r for _p, r, _ip in _PC61],
    "pcs": [f"{p}_{{sid}}-01" for p, _r, _ip in _PC61],
    "groups": [WORKSPACE] + [
        ("②③④⑤"[i], f"{p}_XXXX-01のTerminalを使用して{rt}へ接続し、\n　以下のコマンドラインを実行した結果",
         three_shows(f"{p}_{{sid}}-01", rt)) for i, (p, rt, _ip) in enumerate(_PC61)] + [
        ("⑥", "SA_XXXX-01から他の3台のPCへ疎通確認を行った結果",
         [(f"{p}_XXXX-01({ip})", "ping", "SA_{sid}-01", ip) for p, _rt, ip in _PC61[1:]])],
}

# ---------------------------------------------------------------- 6-2
_PC62 = (("PC", "RT_Honsya", "192.168.0.50"), ("PCSA", "RT_Sapporo", "192.168.1.50"),
         ("PCTO", "RT_Tokyo", "192.168.3.50"), ("PCOS", "RT_Osaka", "192.168.4.50"),
         ("PCFU", "RT_Fukuoka", "192.168.6.50"))
EX["6-2"] = {
    "title": "【演習課題6-2】RIPによるルーティング②",
    "builder": "spec",  # build_spec.SPECS["6-2"]
    "routers": ["CenterRT"] + [r for _p, r, _ip in _PC62],
    "pcs": [f"{p}_{{sid}}-01" for p, _r, _ip in _PC62],
    "switches": ["SW-01", "SWSA-01", "SWTO-01", "SWOS-01", "SWFU-01"],
    "filler": "show ip protocols",
    "groups": [WORKSPACE, ("②", "CenterRTのIOSで以下のコマンドラインを実行した結果",
                           three_shows("CenterRT", "CenterRT", "cli"))] + [
        ("③④⑤⑥⑦"[i],
         # the text's ⑦ says FU_XXXX-01 (not PCFU)
         f"{'FU' if p == 'PCFU' else p}_XXXX-01のTerminalを使用して{rt}へ接続し、\n　以下のコマンドラインを実行した結果",
         three_shows(f"{p}_{{sid}}-01", rt)) for i, (p, rt, _ip) in enumerate(_PC62)] + [
        ("⑧", "PC_XXXX-01から他の4台のPCへ疎通確認を行った結果",
         [(f"{p}_XXXX-01({ip})", "ping", "PC_{sid}-01", ip) for p, _rt, ip in _PC62[1:]])],
}

# ---------------------------------------------------------------- 6-3
AUTHOR_6_3 = "氏名"  # your name: shown as 作業者 on the 6-3 web page
_B63 = (1, 2, 3, 6, 12)


def _net_6_3():
    """【演習課題6-3】第6回までの学習のまとめ (assignments/ex_6-3.txt, drawing
    attachments/ex_6-3_haichi.pdf, index.html attachments/ex_6-3_index.pdf, 2026-11-24).
    Buildings 1, 2, 3, 6, 12 in a chain 1-2-3-6-12; each: RT$_<sid>, SW$_<sid>-01, three PCs
    PC$_<sid>-01..03 (DHCP), SV$_<sid>-01 (.1, DHCP serverPool .11-.13). Choices left to us
    (the text: decide what is not specified):
    - routers by port count ("過不足なく"): buildings 1 and 12 need two ports -> 1941;
      2, 3, 6 need three -> 2911. Gi0/0 = the LAN (switch Gi0/1), Gi0/1 = toward the lower
      building, Gi0/2 = toward the higher one.
    - addresses: router LAN .254; on a link the lower building .254, the higher .253.
      Link ④ is written "2号館と3号館" in the drawing's box but drawn 6 - 12: 6 - 12 it is.
    - switch 2960-24TT: router Gi0/1, PCs Fa0/1-3, server Fa0/4. PC-01 RS 232 - router Console.
    - HTTP only on SV3 (the drawing: Web only on building 3); HTTP/HTTPS off on the others.
    - RIP v2, no auto-summary."""
    G = "GigabitEthernet"
    links_net = {(1, 2): 100, (2, 3): 101, (3, 6): 102, (6, 12): 103}
    devices, links, static, routers, servers = [], [], {}, {}, {}
    clients, http_off = [], []
    for i, b in enumerate(_B63):
        # Names are ~150 px wide: two rows, 170 px apart in a row (first try, 100 px in one
        # row, overlapped PC-03 / server / the next PC-01 and cut PC1-01 at the left edge)
        # (second try: the cables to PC-02 and the server crossed the end of PC-03's name)
        # (third try: the screen shows x up to about 1870, and SV12's name was cut at 1888)
        x0 = 70 + i * 350
        rt, sw, sv = f"RT{b}_{{sid}}", f"SW{b}_{{sid}}-01", f"SV{b}_{{sid}}-01"
        pcs = [f"PC{b}_{{sid}}-0{n}" for n in (1, 2, 3)]
        model = "1941" if b in (1, 12) else "2911"
        devices += [router(rt, x0 + 127, 110, model), switch(sw, x0 + 127, 240)]
        devices += [pc(pcs[0], x0, 370), pc(pcs[1], x0 + 80, 460), pc(pcs[2], x0 + 180, 370),
                    server(sv, x0 + 275, 460)]
        links += [[rt, G + "0/0", sw, G + "0/1", STRAIGHT],
                  [sv, "FastEthernet0", sw, "FastEthernet0/4", STRAIGHT],
                  [rt, "Console", pcs[0], "RS 232", CONSOLE]]
        links += [[p, "FastEthernet0", sw, f"FastEthernet0/{n + 1}", STRAIGHT] for n, p in enumerate(pcs)]
        static[sv] = [f"192.168.{b}.1", M24, f"192.168.{b}.254"]
        servers[sv] = {"net": f"192.168.{b}.0", "mask": M24, "gw": f"192.168.{b}.254",
                       "start": f"192.168.{b}.11", "max": 3, "maxUsers": 3}
        clients += pcs
        if b != 3:
            http_off.append(sv)
        ports = [[G + "0/0", f"192.168.{b}.254", M24]]
        if i > 0:  # toward the lower building: this one is the higher end (.253)
            ports.append([G + "0/1", f"192.168.{links_net[(_B63[i - 1], b)]}.253", M24])
        if i < len(_B63) - 1:
            n = links_net[(b, _B63[i + 1])]
            ports.append([G + ("0/2" if i > 0 else "0/1"), f"192.168.{n}.254", M24])
            links.append([rt, G + ("0/2" if i > 0 else "0/1"), f"RT{_B63[i + 1]}_{{sid}}", G + "0/1", CROSS])
        routers[rt] = {"hostname": rt, "rip": True, "ports": ports}
    return {"devices": devices, "links": links, "static": static, "routers": routers,
            "dhcp_servers": servers, "dhcp_clients": clients, "http_off": http_off,
            "http": {"SV3_{sid}-01": ["<p>作業日：{date}</p>", f"<p>作業者：{{sid}}{AUTHOR_6_3}</p>"]},
            "rip_wait": 60}


EX["6-3"] = {
    "title": "【演習課題6-3】第6回までの学習のまとめ",
    "builder": "spec",
    "network": _net_6_3(),
    "routers": [f"RT{b}_{{sid}}" for b in _B63],
    "pcs": [f"PC{b}_{{sid}}-0{n}" for b in _B63 for n in (1, 2, 3)],
    "switches": [f"SW{b}_{{sid}}-01" for b in _B63],
    "ws_extra": [f"SV{b}_{{sid}}-01" for b in _B63],  # servers at the edge of the workspace shot
    "filler": "show ip protocols",
    # ⑥: PC1-02 -> PC$-03 of the other four buildings (.13: the PCs get .11, .12, .13 in the
    # order 01, 02, 03; checked after the build)
    "groups": [
        WORKSPACE,
        ("②", "各サーバーのDHCPサービスの構成内容",
         [(f"SV{b}_XXXX-01（{b}号館）", "dhcp", f"SV{b}_{{sid}}-01", None) for b in _B63]),
        ("③", "各ルーターの機器名(hostname)",
         [(f"RT{b}_XXXX（{b}号館）", "cli", f"RT{b}_{{sid}}", (f"RT{b}_{{sid}}", HOSTNAME)) for b in _B63]),
        ("④", "各ルーターのルーティングテーブル",
         [(f"RT{b}_XXXX（{b}号館）", "cli", f"RT{b}_{{sid}}", (f"RT{b}_{{sid}}", ROUTE)) for b in _B63]),
        ("⑤", "各NWのPCのWebBrowserから3号館のServerへ接続した結果",
         [(f"PC{b}_XXXX-01（{b}号館）", "web", f"PC{b}_{{sid}}-01", "http://192.168.3.1") for b in _B63]),
        ("⑥", "１号館のNWのPCから他の4つのNWのPCへ疎通確認を行った結果",
         [(f"PC1_XXXX-02 → PC{b}_XXXX-03（192.168.{b}.13）", "ping", "PC1_{sid}-02", f"192.168.{b}.13")
          for b in _B63[1:]]),
    ],
}

# ---------------------------------------------------------------- 7-1
def _net_7_1():
    """【演習課題7-1】スタティックルートとシリアル接続 (assignments/ex_7-1.txt, drawing
    attachments/ex_7-1_haichi.pdf, 2026-12-01). Same shape as 実習7-1 (build_spec.SPECS["p7-1"]):
    two 819HGW joined Serial0 - Serial0 by the Serial DCE cable from RTA-01 (clock rate 64000,
    bandwidth 64), 172.31.0.0/16 (.254 / .253); G0 - switch G0/1; PC Fa0 - switch Fa0/1;
    console RT - PC. NW-A 192.168.110.0/24, NW-B 192.168.120.0/24, PCs .100, router LAN .254.
    Static routes as in 実習7-1. The drawing names NW-B's PC "PCB_XXXX-02", the text (names
    and shot ③) "PCB_XXXX-01": the text wins."""
    from build_spec import SERIAL_DCE
    pa, pb = "PCA_{sid}-01", "PCB_{sid}-01"
    return {
        "devices": [router("RTA-01", 380, 110, "819HGW"), router("RTB-01", 760, 110, "819HGW"),
                    switch("SWA-01", 380, 250), switch("SWB-01", 760, 250),
                    pc(pa, 300, 400), pc(pb, 840, 400)],
        "links": [["RTA-01", "Serial0", "RTB-01", "Serial0", SERIAL_DCE],
                  ["RTA-01", "GigabitEthernet0", "SWA-01", "GigabitEthernet0/1", STRAIGHT],
                  ["RTB-01", "GigabitEthernet0", "SWB-01", "GigabitEthernet0/1", STRAIGHT],
                  [pa, "FastEthernet0", "SWA-01", "FastEthernet0/1", STRAIGHT],
                  [pb, "FastEthernet0", "SWB-01", "FastEthernet0/1", STRAIGHT],
                  ["RTA-01", "Console", pa, "RS 232", CONSOLE],
                  ["RTB-01", "Console", pb, "RS 232", CONSOLE]],
        "static": {pa: ["192.168.110.100", M24, "192.168.110.254"],
                   pb: ["192.168.120.100", M24, "192.168.120.254"]},
        "routers": {
            "RTA-01": {"hostname": "RTA-01",
                       "ports": [["GigabitEthernet0", "192.168.110.254", M24],
                                 ["Serial0", "172.31.0.254", "255.255.0.0"]],
                       "if_extra": {"Serial0": ["clock rate 64000", "bandwidth 64"]},
                       "extra": ["ip route 192.168.120.0 255.255.255.0 172.31.0.253"]},
            "RTB-01": {"hostname": "RTB-01",
                       "ports": [["GigabitEthernet0", "192.168.120.254", M24],
                                 ["Serial0", "172.31.0.253", "255.255.0.0"]],
                       "extra": ["ip route 192.168.110.0 255.255.255.0 172.31.0.254"]}},
        "pings": [[pa, "192.168.120.100"]],
    }


SERIAL0 = "show running-config | section Serial0"
TEXT[SERIAL0] = "show  running-config |  section  Serial0"

EX["7-1"] = {
    "title": "【演習課題7-1】スタティックルートとシリアル接続",
    "builder": "spec",
    "network": _net_7_1(),
    "routers": ["RTA-01", "RTB-01"],
    "pcs": ["PCA_{sid}-01", "PCB_{sid}-01"],
    "switches": ["SWA-01", "SWB-01"],
    "filler": "show interfaces GigabitEthernet0",  # the 819HGW has no g0/0/0
    "groups": [
        WORKSPACE,
        ("②", "PCA_XXXX-01のTerminalを使用してRTA-01へ接続し、\n　以下のコマンドラインを実行した結果",
         three_shows("PCA_{sid}-01", "RTA-01") + [(TEXT[SERIAL0], "term", "PCA_{sid}-01", ("RTA-01", SERIAL0))]),
        ("③", "PCB_XXXX-01のTerminalを使用してRTB-01へ接続し、\n　以下のコマンドラインを実行した結果",
         three_shows("PCB_{sid}-01", "RTB-01")),
        ("④", "PCA_XXXX-01からPCB_XXXX-01へ疎通確認を行った結果",
         [(None, "ping", "PCA_{sid}-01", "192.168.120.100")]),
    ],
}

# ---------------------------------------------------------------- 7-2
def _net_7_2():
    """【演習課題7-2】スタティックルーティング (assignments/ex_7-2.txt, drawing
    attachments/ex_7-2_haichi.pdf, reference attachments/ex_7-2_sanko.pdf, 2026-12-01).
    Four ISR4331: RTK-01 - RTK-02 (172.17.2.0/24), RTH-01 - RTH-02 (172.18.2.0/24),
    RTK-01 G0/0/2 - RTH-01 G0/0/2 (172.16.1.0/24, GLC-TE in both, "モジュールを装着"), all
    crossover. Each router G0/0/0 = its LAN (switch G0/1), PC Fa0 - switch Fa0/1, console RT - PC.
    Hosts .1, routers .254 / .253 as the text's table. Static routes: every network a router is
    not on, via the neighbour (as the reference's RT1/RT2/RT3, which list the link networks too).
    The text's typos are read by the drawing: the 172.18.x PCs are PCHC_/PCHU_ (as in shots
    ④⑤), the switches SWHC-01 / SWHU-01 (as in the router lines), "ネットワークを4つ"."""
    G = "GigabitEthernet0/0/"
    lans = {"RTK-01": ("SWKC-01", "PCKC_{sid}-01", "172.17.1"), "RTK-02": ("SWKU-01", "PCKU_{sid}-01", "172.17.3"),
            "RTH-01": ("SWHC-01", "PCHC_{sid}-01", "172.18.1"), "RTH-02": ("SWHU-01", "PCHU_{sid}-01", "172.18.3")}
    # router: (x, y) of the router; the drawing has H on the left, K on the right
    pos = {"RTH-01": (520, 90), "RTH-02": (520, 330), "RTK-01": (900, 90), "RTK-02": (900, 330)}
    links_ip = [("RTK-01", "1", "RTK-02", "1", "172.17.2"), ("RTH-01", "1", "RTH-02", "1", "172.18.2"),
                ("RTK-01", "2", "RTH-01", "2", "172.16.1")]
    devices, links, static, ports = [], [], {}, {r: [] for r in lans}
    for rt, (sw, pc_, net) in lans.items():
        x, y = pos[rt]
        side = -1 if rt.startswith("RTH") else 1  # switch and PC go outward
        devices += [router(rt, x, y, "ISR4331"), switch(sw, x + side * 170, y),
                    pc(pc_, x + side * 340, y)]
        links += [[rt, G + "0", sw, "GigabitEthernet0/1", STRAIGHT],
                  [pc_, "FastEthernet0", sw, "FastEthernet0/1", STRAIGHT],
                  [rt, "Console", pc_, "RS 232", CONSOLE]]
        static[pc_] = [f"{net}.1", M24, f"{net}.254"]
        ports[rt].append([G + "0", f"{net}.254", M24])
    for a, pa, b, pb, net in links_ip:
        links.append([a, G + pa, b, G + pb, CROSS])
        ports[a].append([G + pa, f"{net}.254", M24])
        ports[b].append([G + pb, f"{net}.253", M24])
    nets = [f"{n}.0" for n in ("172.17.1", "172.17.2", "172.17.3", "172.18.1", "172.18.2", "172.18.3", "172.16.1")]
    hop = {"RTK-01": {"172.17.3.0": "172.17.2.253", "*": "172.16.1.253"},
           "RTK-02": {"*": "172.17.2.254"},
           "RTH-01": {"172.18.3.0": "172.18.2.253", "*": "172.16.1.254"},
           "RTH-02": {"*": "172.18.2.254"}}
    routers = {}
    for rt in lans:
        mine = {p[1].rsplit(".", 1)[0] + ".0" for p in ports[rt]}
        extra = [f"ip route {n} {M24} {hop[rt].get(n, hop[rt]['*'])}" for n in nets if n not in mine]
        routers[rt] = {"hostname": rt, "ports": ports[rt], "extra": extra}
    return {"devices": devices, "links": links, "static": static, "routers": routers,
            "sfp": {"model": "GLC-TE", "routers": ["RTK-01", "RTH-01"], "port": G + "2"},
            "pings": [["PCKC_{sid}-01", "172.17.3.1"], ["PCKC_{sid}-01", "172.18.1.1"],
                      ["PCKC_{sid}-01", "172.18.3.1"]]}


STATIC = "show ip route static"
TEXT[STATIC] = "show ip route static"
_PC72 = (("PCKC", "RTK-01", "172.17.1.1"), ("PCKU", "RTK-02", "172.17.3.1"),
         ("PCHC", "RTH-01", "172.18.1.1"), ("PCHU", "RTH-02", "172.18.3.1"))
EX["7-2"] = {
    "title": "【演習課題7-2】スタティックルーティング",
    "builder": "spec",
    "network": _net_7_2(),
    "routers": [r for _p, r, _ip in _PC72],
    "pcs": [f"{p}_{{sid}}-01" for p, _r, _ip in _PC72],
    "switches": ["SWKC-01", "SWKU-01", "SWHC-01", "SWHU-01"],
    "groups": [WORKSPACE] + [
        ("②③④⑤"[i], f"{p}_XXXX-01のTerminalを使用して{rt}へ接続し、\n　以下のコマンドラインを実行した結果",
         [(TEXT[c], "term", f"{p}_{{sid}}-01", (rt, c)) for c in (STATIC, HOSTNAME, INTERFACE)])
        for i, (p, rt, _ip) in enumerate(_PC72)] + [
        ("⑥", "PCKC_XXXX-01から他のネットワークの3台のPCへ疎通確認を行った結果",
         [(f"{p}_XXXX-01({ip})", "ping", "PCKC_{sid}-01", ip) for p, _rt, ip in _PC72[1:]])],
}
