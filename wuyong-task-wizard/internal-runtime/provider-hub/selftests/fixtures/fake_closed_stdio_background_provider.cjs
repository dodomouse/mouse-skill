"use strict";

const childProcess = require("child_process");
const fs = require("fs");
const path = require("path");

function valueAfter(name) {
  const index = process.argv.indexOf(name);
  if (index < 0 || index + 1 >= process.argv.length) throw new Error(`missing ${name}`);
  return process.argv[index + 1];
}

const output = valueAfter("--output");
const child = childProcess.spawn(process.execPath, ["-e", "setTimeout(() => {}, 10000)"], {
  detached: process.platform === "win32",
  stdio: "ignore"
});
child.unref();
fs.writeFileSync(path.join(path.dirname(output), "closed-child.pid"), String(child.pid), "utf8");
fs.writeFileSync(output, JSON.stringify({nodes: [], edges: []}), "utf8");
process.exit(0);
