const { spawn } = require("node:child_process");
const path = require("node:path");

const electronBin = require("electron");
const env = { ...process.env };
delete env.ELECTRON_RUN_AS_NODE;

const child = spawn(electronBin, [path.resolve(__dirname, "..")], {
  stdio: "inherit",
  env,
});
child.on("exit", (code) => process.exit(code ?? 0));
