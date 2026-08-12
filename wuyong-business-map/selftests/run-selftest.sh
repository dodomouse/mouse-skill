#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
FIXTURE="$ROOT/selftests/fixtures/minimal-business-kb"

python3 "$ROOT/scripts/business_kb_inventory.py" --kb-root "$FIXTURE" --format json
python3 "$ROOT/scripts/business_source_lint.py" --source-registry "$FIXTURE/sources/source-registry.yml" --format json
python3 "$ROOT/scripts/business_claim_lint.py" --claims "$FIXTURE/graph/claim-source-map.jsonl" --source-registry "$FIXTURE/sources/source-registry.yml" --format json
python3 "$ROOT/scripts/business_graph_validate.py" --ontology "$FIXTURE/graph/ontology.yml" --nodes "$FIXTURE/graph/nodes.jsonl" --edges "$FIXTURE/graph/edges.jsonl" --format json
python3 "$ROOT/scripts/business_kb_validate.py" --kb-root "$FIXTURE" --format json
python3 "$ROOT/scripts/consolidated_intake_selftest.py"
python3 "$ROOT/scripts/business_context_projection_selftest.py"
python3 "$ROOT/scripts/business_map_lifecycle_selftest.py"
python3 "$ROOT/scripts/business_map_cli_e2e_selftest.py"
python3 "$ROOT/scripts/business_map_acceptance_matrix_selftest.py"
python3 "$ROOT/scripts/business_kb_bootstrap_selftest.py"
python3 "$ROOT/scripts/business_graph_ir_adapter_selftest.py"
