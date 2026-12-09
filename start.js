#!/usr/bin/env node
// Offer Tracker - cross-platform launcher.
// `npm start` (or `node start.js`) picks the startup script for the current OS.
const { spawn } = require("child_process");
const path = require("path");

const ROOT = __dirname;

let cmd;
let args;
if (process.platform === "win32") {
  // .bat files must go through cmd.exe; running from ROOT avoids quoting paths with spaces
  cmd = process.env.ComSpec || "cmd.exe";
  args = ["/d", "/c", "windows-start.bat"];
} else if (process.platform === "darwin") {
  cmd = "bash";
  args = [path.join(ROOT, "mac-start.sh")];
} else {
  console.error(`[ERROR] Unsupported platform: ${process.platform} (only macOS and Windows are supported)`);
  process.exit(1);
}

const child = spawn(cmd, args, { cwd: ROOT, stdio: "inherit" });

// Ctrl+C reaches the child directly (same console / process group); stay alive so the
// child's own cleanup (stopping the backend) finishes before the terminal prompt returns.
for (const sig of ["SIGINT", "SIGTERM", "SIGHUP"]) {
  process.on(sig, () => {});
}

child.on("error", (err) => {
  console.error(`[ERROR] Failed to run ${cmd}: ${err.message}`);
  process.exit(1);
});
child.on("exit", (code, signal) => {
  process.exit(code ?? (signal ? 1 : 0));
});
