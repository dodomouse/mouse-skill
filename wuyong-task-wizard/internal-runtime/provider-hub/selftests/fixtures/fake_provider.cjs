"use strict";

const fs = require("fs");

function valueAfter(name) {
  const index = process.argv.indexOf(name);
  if (index < 0 || index + 1 >= process.argv.length) throw new Error(`missing ${name}`);
  return process.argv[index + 1];
}

const request = JSON.parse(fs.readFileSync(valueAfter("--request"), "utf8"));
const output = valueAfter("--output");
if (request.capability === "symbol-search") {
  setTimeout(() => process.exit(0), 5000);
} else if (request.capability === "callers") {
  fs.writeFileSync(output, "{bad", "utf8");
} else if (request.capability === "status") {
  process.stdout.write("x".repeat(2 * 1024 * 1024));
  fs.writeFileSync(output, JSON.stringify({nodes: [], edges: []}), "utf8");
} else {
  fs.writeFileSync(output, JSON.stringify({
    nodes: [{id: "provider:n1", status: "INFERRED", label: "Start acquisition", evidence_ids: ["e1"]}],
    edges: [], communities: [{id: "c1"}], confidence: [{value: 0.99}],
    evidence_observations: [{id: "e1", kind: "source-symbol", locator: "src/service.py:1"}]
  }), "utf8");
}
