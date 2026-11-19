var SID = "XXXX";
function showAll() {
  dprint("======== show ========");
  var net = ipc.network();
  for (var i = 1; i <= 6; i++) {
    var name = "pc_" + SID + "_0" + i;
    var d = net.getDevice(name);
    if (!d) { dprint(name + ": not found"); continue; }
    var p = d.getPort("FastEthernet0");
    dprint(name + ": " + p.getIpAddress() + " / " + p.getSubnetMask() +
           " up=" + p.isPortUp() + " dhcp=" + p.isDhcpClientOn());
  }
}
showAll();
