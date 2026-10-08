#!/usr/bin/env node
"use strict";

// Reviewed short-lifecycle bridge for CodeGraph 1.6.2. It deliberately calls
// only the public library API and never enters install/watch/daemon/MCP paths.
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");

async function main() {
  if (process.argv.length !== 4 && process.argv.length !== 6) throw new Error("expected managed module and workspace arguments, with an optional fixture query");
  const fixtureQuery = process.argv.length === 6 ? process.argv[5] : null;
  if (fixtureQuery !== null && (process.argv[4] !== "--fixture-query" || !fixtureQuery || fixtureQuery.length > 128)) {
    throw new Error("invalid fixture query arguments");
  }
  const modulePath = fs.realpathSync(process.argv[2]);
  const workspace = fs.realpathSync(process.argv[3]);
  if (!modulePath.endsWith(".js") && !modulePath.endsWith(".cjs")) throw new Error("managed CodeGraph module identity is invalid");
  if (workspace === path.parse(workspace).root || workspace === fs.realpathSync(os.homedir())) throw new Error("refusing to index a filesystem or user-home root");
  const imported = require(modulePath);
  const CodeGraph = imported.default || imported.CodeGraph || imported;
  if (!CodeGraph || typeof CodeGraph.init !== "function" || typeof CodeGraph.isInitialized !== "function" || typeof CodeGraph.recreate !== "function") {
    throw new Error("CodeGraph public API is unavailable");
  }
  const graph = CodeGraph.isInitialized(workspace)
    ? await CodeGraph.recreate(workspace)
    : await CodeGraph.init(workspace, { index: false });
  try {
    if (!graph || typeof graph.indexAll !== "function") throw new Error("CodeGraph indexAll API is unavailable");
    const result = await graph.indexAll();
    if (!result || result.success !== true) throw new Error("CodeGraph indexing reported failure");
    const output = {
      status: "success",
      filesIndexed: result.filesIndexed,
      nodesCreated: result.nodesCreated,
      edgesCreated: result.edgesCreated,
    };
    if (fixtureQuery !== null) {
      if (typeof graph.getNodesByName !== "function") throw new Error("CodeGraph exact symbol query API is unavailable");
      const matches = graph.getNodesByName(fixtureQuery);
      const matchedNames = Array.isArray(matches)
        ? matches.map((item) => item && item.name).filter(Boolean)
        : [];
      if (!matchedNames.some((name) => String(name) === fixtureQuery)) {
        throw new Error(`CodeGraph query did not return the indexed fixture symbol: ${JSON.stringify({ ...output, query: fixtureQuery, matchedNames })}`);
      }
      output.query = fixtureQuery;
      output.matchedNames = matchedNames;
    }
    process.stdout.write(JSON.stringify(output));
  } finally {
    if (graph && typeof graph.destroy === "function") await graph.destroy();
  }
}

main().catch((error) => {
  process.stderr.write(String(error && error.stack ? error.stack : error));
  process.exitCode = 1;
});
