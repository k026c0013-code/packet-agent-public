var LOADER_DIR = "C:/path/to/packet-agent/out";  // set to this repo's out folder (forward slashes)
var g_loaderTimer;
var g_loaderBusy = false;

function runCode(code) {
  return eval(code);
}

function loaderWrite(name, text) {
  ipc.systemFileManager().writePlainTextToFile(LOADER_DIR + "/" + name, text);
}

function loaderTick() {
  if (g_loaderBusy) { return; }
  var fm = ipc.systemFileManager();
  var cmdFile = LOADER_DIR + "/cmd.js";
  try {
    if (!fm.fileExists(cmdFile)) { return; }
    g_loaderBusy = true;
    var code = fm.getFileContents(cmdFile);
    fm.removeFile(cmdFile);
    try {
      var r = String(runCode(code));
      loaderWrite("result.txt", "OK\n" + r + "\nEND");
    } catch (e) {
      loaderWrite("result.txt", "ERROR\n" + e + "\nEND");
    }
  } catch (e2) {
    dprint("loader error: " + e2);
  }
  g_loaderBusy = false;
}

if (!g_loaderTimer) {
  g_loaderTimer = setInterval(loaderTick, 1000);
  dprint("loader started");
}

function cleanUp() {
  if (g_loaderTimer) {
    clearInterval(g_loaderTimer);
    g_loaderTimer = null;
  }
  dprint("loader stopped");
}
