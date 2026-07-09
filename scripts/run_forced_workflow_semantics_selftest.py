#!/usr/bin/env python3
"""Check that wizard routes force workflow runtime preparation by default."""

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


REQUIRED_SNIPPETS = {
    "wuyong-task-wizard/SKILL.md": [
        "forced wizard workflow mode",
        "`$wuyong-task-wizard` instruction-analysis route",
        "`managed-auto-readonly`",
        "workflow_auto_authorization_source=wizard-forced-workflow-runtime",
        "auto_background_runtime=false",
        "auto_agent_execution=false",
    ],
    "wuyong-workflow-runtime/SKILL.md": [
        "Forced Wizard Workflow Mode",
        "`$wuyong-task-wizard` instruction-analysis route",
        "`managed-auto-readonly`",
        "workflow_auto_authorization_source=wizard-forced-workflow-runtime",
        "auto_background_runtime=false",
        "auto_agent_execution=false",
    ],
    "wuyong-workflow-runtime/README.md": [
        "forced wizard workflow mode",
        "instruction-analysis route",
        "`managed-auto-readonly`",
        "workflow_auto_authorization_source=wizard-forced-workflow-runtime",
        "auto_background_runtime=false",
        "auto_agent_execution=false",
    ],
    "wuyong-workflow-runtime/references/runtime-contract.md": [
        "`workflow_execution_mode`",
        "`managed-auto-readonly`",
        "wizard-forced-workflow-runtime",
        "policy / boundary gate",
    ],
    "wuyong-workflow-runtime/references/wizard-integration.md": [
        "forced wizard workflow mode",
        "task-wizard instruction-analysis route",
        "`managed-auto-readonly`",
        "workflow_auto_authorization_source=wizard-forced-workflow-runtime",
    ],
    "wuyong-workflow-runtime/references/workflow-patterns.md": [
        "forced wizard workflow mode",
        "`$wuyong-task-wizard` route",
        "`workflow_execution_mode=managed-auto-readonly`",
        "auto_agent_execution=false",
    ],
    "wuyong-task-wizard/templates/task-wizard-output-template.md": [
        "workflow_execution_mode: managed-auto-readonly",
        "workflow_auto_authorization_source: wizard-forced-workflow-runtime",
    ],
    "wuyong-workflow-runtime/templates/auto-workflow-packet.schema.json": [
        "wizard-forced-workflow-runtime",
    ],
    "wuyong-workflow-runtime/skill.capability.json": [
        "forced-wizard-workflow-mode",
        "wizard-forced-workflow-runtime",
        "managed-auto-readonly preparation mode",
    ],
}


FORBIDDEN_SNIPPETS = {
    "wuyong-task-wizard/SKILL.md": [
        "explicit auto workflow mode",
        "workflow_execution_mode=manual",
    ],
    "wuyong-workflow-runtime/SKILL.md": [
        "Explicit Auto Workflow Mode",
        "workflow_execution_mode=manual",
    ],
    "wuyong-workflow-runtime/README.md": [
        "explicit auto workflow mode",
        "manual / non-background",
    ],
    "wuyong-workflow-runtime/references/runtime-contract.md": [
        "`workflow_execution_mode` default is `manual`",
    ],
    "wuyong-workflow-runtime/references/wizard-integration.md": [
        "explicit-only",
    ],
    "wuyong-workflow-runtime/references/workflow-patterns.md": [
        "`workflow_execution_mode=manual`",
    ],
}


def read_text(repo_relative: str) -> str:
    return (ROOT / repo_relative).read_text(encoding="utf-8")


def main() -> int:
    failures: list[str] = []
    for path, snippets in REQUIRED_SNIPPETS.items():
        text = read_text(path)
        for snippet in snippets:
            if snippet not in text:
                failures.append(f"{path}: missing required snippet: {snippet}")

    for path, snippets in FORBIDDEN_SNIPPETS.items():
        text = read_text(path)
        for snippet in snippets:
            if snippet in text:
                failures.append(f"{path}: forbidden stale manual snippet remains: {snippet}")

    schema = json.loads(read_text("wuyong-workflow-runtime/templates/auto-workflow-packet.schema.json"))
    auth_sources = schema["properties"]["workflow_auto_authorization_source"]["enum"]
    if "wizard-forced-workflow-runtime" not in auth_sources:
        failures.append("auto-workflow-packet.schema.json: missing wizard-forced-workflow-runtime enum")

    capability = json.loads(read_text("wuyong-workflow-runtime/skill.capability.json"))
    features = capability["runtime"]["v1_1_features"]
    if "forced-wizard-workflow-mode" not in features:
        failures.append("skill.capability.json: missing forced-wizard-workflow-mode feature")
    when_to_use = "\n".join(capability["scheduling"]["when_to_use"])
    if "managed-auto-readonly preparation mode" not in when_to_use:
        failures.append("skill.capability.json: missing default managed-auto-readonly scheduling note")

    if failures:
        for failure in failures:
            print(f"FAIL: {failure}")
        return 1

    print("PASS: wizard workflow runtime is forced into managed-auto-readonly preparation by default")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
