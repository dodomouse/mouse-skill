"use strict";

const childProcess = require("child_process");
const fs = require("fs");

function valueAfter(name) {
  const index = process.argv.indexOf(name);
  if (index < 0 || index + 1 >= process.argv.length) throw new Error(`missing ${name}`);
  return process.argv[index + 1];
}

const child = childProcess.spawn(process.execPath, ["-e", "setTimeout(() => {}, 10000)"], {
  stdio: ["ignore", "inherit", "inherit"]
});
child.unref();
fs.writeFileSync(valueAfter("--output"), JSON.stringify({child_pid: child.pid, nodes: [], edges: []}), "utf8");
process.exit(0);
