var SID = "XXXX";
function renewAll() {
  var net = ipc.network();
  for (var i = 1; i <= 6; i++) {
    var name = "pc_" + SID + "_0" + i;
    var d = net.getDevice(name);
    if (!d) { dprint(name + ": not found"); continue; }
    d.getCommandLine().enterCommand("ipconfig /renew");
  }
  dprint("renew sent");
}
renewAll();
