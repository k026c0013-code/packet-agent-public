var SID = "XXXX";

var NETS = [
  { rtPort: "GigabitEthernet0/0", rtIp: "192.168.51.254", mask: "255.255.255.0",
    svrIp: "192.168.51.252", netAddr: "192.168.51.0",
    poolStart: "192.168.51.1", poolEnd: "192.168.51.5",
    svrNo: 1, pcNos: [1, 2, 3], swX: 250 },
  { rtPort: "GigabitEthernet0/1", rtIp: "192.168.62.254", mask: "255.255.255.0",
    svrIp: "192.168.62.252", netAddr: "192.168.62.0",
    poolStart: "192.168.62.1", poolEnd: "192.168.62.5",
    svrNo: 2, pcNos: [4, 5, 6], swX: 650 }
];

function nm(prefix, n) {
  return prefix + "_" + SID + "_0" + n;
}

function safe(label, fn) {
  try {
    fn();
  } catch (e) {
    dprint(label + " error: " + e);
  }
}

function buildNet(lw, net, rtName, c) {
  var sw = lw.addDevice(1, "2960-24TT", c.swX, 250);
  var svrName = nm("svr", c.svrNo);
  var sv = lw.addDevice(9, "Server-PT", c.swX - 150, 420);
  net.getDevice(sv).setName(svrName);

  lw.createLink(rtName, c.rtPort, sw, "FastEthernet0/1", 8100);
  lw.createLink(svrName, "FastEthernet0", sw, "FastEthernet0/2", 8100);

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
    var pc = lw.addDevice(8, "PC-PT", c.swX - 50 + j * 100, 420);
    net.getDevice(pc).setName(pcName);
    lw.createLink(pcName, "FastEthernet0", sw, "FastEthernet0/" + (3 + j), 8100);
    net.getDevice(pcName).getPort("FastEthernet0").setDhcpClientFlag(true);
  }
}

function main() {
  dprint("start");
  var lw = ipc.appWindow().getActiveWorkspace().getLogicalWorkspace();
  var net = ipc.network();

  var rtName = nm("rt", 1);
  if (net.getDevice(rtName)) {
    dprint("already built. nothing done.");
    return;
  }

  var r = lw.addDevice(0, "1941", 450, 80);
  net.getDevice(r).setName(rtName);

  for (var i = 0; i < NETS.length; i++) {
    buildNet(lw, net, rtName, NETS[i]);
  }

  var ok = lw.createLink(rtName, "Console", nm("pc", 1), "RS 232", 8100);
  dprint("console link = " + ok);
  dprint("build done");
}

function cleanUp() {
  dprint("stop");
}
