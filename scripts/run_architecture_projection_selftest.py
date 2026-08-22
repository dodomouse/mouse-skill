#!/usr/bin/env python3
"""Selftest generated architecture projection drift and duplicate guards."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile

import build_architecture_projections as projections


ROOT = Path(__file__).resolve().parents[1]


def dump(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_fixture(root: Path) -> None:
    (root / "wuyong-skill-versions.md").write_text(
        "# versions\n\n```json\n"
        + json.dumps(
            {"skills": [{"name": "wuyong-fixture", "path": "wuyong-fixture"}]},
            ensure_ascii=False,
        )
        + "\n```\n",
        encoding="utf-8",
    )
    dump(
        root / "wuyong-fixture/skill.capability.json",
        {
            "invocation": {
                "user_entry": True,
                "model_discoverable": False,
                "internal_only": False,
            },
            "notes": {"human_summary": "Fixture role；generated from canonical metadata。"},
        },
    )
    dump(
        root / "wuyong-task-wizard/internal-modules/registry.json",
        {"modules": [{"module_id": "wuyong-fixture-module", "role": "fixture-support"}]},
    )
    (root / "README.md").write_text(
        "# fixture\n\n## 当前能力面\n\nlegacy content\n\n"
        "## 执行成本合同\n\nbody\n",
        encoding="utf-8",
    )
    (root / "WUYONG_SKILL_CLUSTER.md").write_text(
        "# fixture\n\n## Public discovery\n\nlegacy public\n\n"
        "## Registered internal capabilities\n\nlegacy internal\n\n"
        "## Unregistered deterministic packages\n\nbody\n",
        encoding="utf-8",
    )


def main() -> int:
    real = {
        "ROOT": projections.ROOT,
        "README": projections.README,
        "CLUSTER": projections.CLUSTER,
        "MODULE_REGISTRY": projections.MODULE_REGISTRY,
    }
    real_contents = {
        projections.README: projections.README.read_bytes(),
        projections.CLUSTER: projections.CLUSTER.read_bytes(),
    }
    cases: list[str] = []
    try:
        with tempfile.TemporaryDirectory(prefix="architecture-projection-") as raw:
            root = Path(raw)
            write_fixture(root)
            projections.ROOT = root
            projections.README = root / "README.md"
            projections.CLUSTER = root / "WUYONG_SKILL_CLUSTER.md"
            projections.MODULE_REGISTRY = root / "wuyong-task-wizard/internal-modules/registry.json"

            assert projections.write_projections() == []
            assert projections.check_projections() == []
            cases.append("canonical-generated-projection")

            readme = projections.README.read_text(encoding="utf-8")
            projections.README.write_text(
                readme
                + "\n## Handwritten inventory\n\n"
                + "公开可安装 Skill 共 1 个。\n\n"
                + "| Skill | Invocation |\n| --- | --- |\n"
                + "| `wuyong-fixture` | `USER_ENTRY` |\n",
                encoding="utf-8",
            )
            duplicate = projections.check_projections()
            assert any("handwritten duplicate inventory row" in item for item in duplicate), duplicate
            assert any("handwritten duplicate public Skill count" in item for item in duplicate), duplicate
            cases.append("handwritten-registry-duplicate-blocked")

            assert projections.write_projections(), "generation must fail closed on handwritten duplicate"
            projections.README.write_text(readme, encoding="utf-8")
            assert projections.check_projections() == []

            cluster = projections.CLUSTER.read_text(encoding="utf-8")
            projections.CLUSTER.write_text(
                cluster.replace("`USER_ENTRY`", "`MODEL_DISCOVERABLE`", 1),
                encoding="utf-8",
            )
            drift = projections.check_projections()
            assert any("WUYONG_SKILL_CLUSTER.md generated projection is stale" in item for item in drift), drift
            cases.append("generated-projection-drift-blocked")
    finally:
        projections.ROOT = real["ROOT"]
        projections.README = real["README"]
        projections.CLUSTER = real["CLUSTER"]
        projections.MODULE_REGISTRY = real["MODULE_REGISTRY"]

    for path, content in real_contents.items():
        assert path.read_bytes() == content, f"selftest polluted real file: {path}"
    cases.append("real-documents-unchanged")

    architecture_map = subprocess.run(
        [sys.executable, "wuyong-architecture/selftests/architecture_map_selftest.py"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert architecture_map.returncode == 0, (
        architecture_map.stdout + architecture_map.stderr
    )
    cases.append("architecture-map-contract")
    print(json.dumps({"status": "PASS", "cases": cases}, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
