#!/usr/bin/env python3
"""Synthetic report mutations test required-result rejection, without Providers.

These fixtures exercise only the acceptance consumer.  They are never reported
as real installation, recovery or platform capability evidence.
"""
from __future__ import annotations

import copy
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import types
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("provider_acceptance_under_test", ROOT / "scripts/provider_acceptance.py")
acceptance = importlib.util.module_from_spec(spec)
spec.loader.exec_module(acceptance)


class RequiredResultTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="provider-acceptance-contract-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.repo = self.root / "repository"
        (self.repo / "external-projects").mkdir(parents=True)
        self.artifacts = self.root / "artifacts"
        self.artifacts.mkdir()
        self.lock_payload = json.loads((ROOT / "external-projects/provider-lock.json").read_text())
        (self.repo / "external-projects/provider-lock.json").write_text(json.dumps(self.lock_payload))
        self.lock = {row["id"]: row for row in self.lock_payload["providers"]}
        self.lock_digest = acceptance.canonical_digest(self.lock_payload)
        self.source = {"head_sha": "a" * 40, "head_tree": "b" * 40, "worktree_tree": "c" * 40,
                       "content_sha256": "sha256:" + "d" * 64, "file_count": 1, "files": [{"path": "source.py", "sha256": "e" * 64}]}
        self.skills = [{"name": "wuyong-test", "path": "wuyong-test", "version": "1.0.0", "description": "fixture"}]
        self.payloads = {"wuyong-test": {"file_count": 1, "total_bytes": 3, "manifest_digest": "sha256:" + "f" * 64}}
        self.host = {"os": "Darwin", "release": "fixture", "version": "fixture", "arch": "arm64", "python": "3.12.0", "node": "v22.0.0", "host": "synthetic-report-fixture"}
        self.provenance = {"schema_version": acceptance.PROVENANCE_SCHEMA, "artifact_root": str(self.artifacts), "source": self.source,
                           "host": self.host, "ci": None, "provider_lock_digest": self.lock_digest,
                           "public_skills": self.skills, "public_skill_payloads": self.payloads}
        self.put("source-provenance.json", self.provenance)
        self.provenance_hash = acceptance.digest((self.artifacts / "source-provenance.json").read_bytes())
        self.installation_id = "provider-install:fixture-current"
        self.providers = {}
        for provider, row in self.lock.items():
            self.providers[provider] = {"id": provider, "active_version": row["version"], "provider_source_revision": row["git_commit"],
                                       "adapter_version": row["adapter_version"], "execution_protocol": "real-fixture-report-only",
                                       "executable_sha256": "0" * 64, "interpreter_sha256": "" if provider in {"xerj", "moli"} else "1" * 64,
                                       **({key: "2" * 64 for key in ("library_entry_sha256", "library_interpreter_sha256", "platform_package_manifest_sha256", "platform_launcher_sha256", "platform_cli_entry_sha256", "platform_kernel_sha256")} if provider == "codegraph" else {}), "resolution": "managed", "installation_id": self.installation_id}
            self.put(f"installation/provider-{provider}-receipt.json", {"installation_id": self.installation_id,
                     "provider_id": provider, "lock_digest": self.lock_digest, "provider_version": row["version"],
                     "provider_source_revision": row["git_commit"], "adapter_version": row["adapter_version"]})
            self.put(f"provider-resolve-{provider}.json", {"status": "pass", "provider": self.providers[provider]})
        self.runtime = {"installation_id": self.installation_id, "lock_digest": self.lock_digest, "providers": list(self.providers.values())}
        for name in ("first", "second", "final"):
            self.put(f"provider-runtime-{name}.json", self.runtime)
        self.doctor = {"status": "pass", "checks": []}
        for provider in acceptance.PROVIDERS:
            receipt = self.receipt(provider, "handshake")
            receipt["artifacts"] = []
            if provider == "graphify":
                receipt["artifacts"] = [{**self.put(f"doctor-artifacts/{kind}.json", {"provider_id": provider, "fixture": kind}), "kind": kind}
                                        for kind in ("provider-raw-output", "provider-candidate-bundle")]
            health = {"schema_version": "wuyong-provider-health/v1", "provider_id": provider, "provider_version": self.lock[provider]["version"],
                      "status": "healthy", "checks": {key: True for key in ("bounded_complete_output", "handshake_identity_matches", "handshake_success",
                         "identity_checked", "network_observation_honest", "no_background_process", "runtime_resolved")}}
            self.doctor["checks"].append({"provider_id": provider, "status": "pass", "resolution": "managed", "health": health, "receipt": receipt})
        self.put("provider-doctor.json", self.doctor)
        self.put("provider-list.json", {"status": "pass", "installation_id": self.installation_id, "providers": [{"id": p} for p in acceptance.PROVIDERS]})
        cross = {"status": "pass", "public_skill_count": 1, "provider_ids": list(acceptance.PROVIDERS), "provider_brands_public": False,
                 "old_archify_path_compatible": True, "provider_cli_checks": [{"command": command, "exit_code": 0, "timed_out": False,
                 "truncated": False, "background_processes_started": False} for command in ["list", "doctor", *[f"resolve {p}" for p in acceptance.PROVIDERS]]]}
        self.put("provider-install-receipt.json", {"status": "success", "installation_id": self.installation_id, "skills": self.skills,
                 "cross_verification": cross, "skill_install_started_after_provider_commit": True,
                 "provider_install_order": list(acceptance.PROVIDERS),
                 "providers": [{"id": p, "health_status": "healthy"} for p in acceptance.PROVIDERS],
                 "legacy_providers": {"providers": [{"provider_id": "cli-anything", "required": True, "status": "installed"}]}})
        self.put("provider-installed-identity.json", {"status": "PASS", "installation_id": self.installation_id, "skills": self.payloads})
        self.put("provider-same-lock-noop.json", {"operation": "same-lock-no-op", "writes": []})
        self.put("provider-idempotency.json", {"status": "PASS", "provider_identity_stable": True})
        expected_names = ("root-dry-run", "fresh-root-check", "fresh-provider-check", "root-install-first", "provider-e2e",
                          "root-install-second", "same-lock-noop", "root-check-final", "provider-manager-selftest", "real-recovery", "side-effect-compare")
        self.put("command-results.json", {"status": "PASS", "commands": [{"name": name, "argv": ["synthetic-fixture"],
                 "exit_code": 1 if name.startswith("fresh-") else 0, "timed_out": False, "output_truncated": False} for name in expected_names]})
        self.make_e2e()
        self.make_recovery()
        self.probe = acceptance._load("provider_side_effect_probe")
        baseline = {"schema_version": self.probe.SCHEMA_VERSION, "repository": str(self.repo), "home": str(self.root / "home"),
                    "process_path_sha256": "0" * 64, "persistent_path": {"kind": "profile-hashes"},
                    "python": {"executable": "/fixture/python", "base_prefix": "/fixture", "user_base": "/fixture/user", "user_site": "/fixture/site", "packages": []},
                    "npm": {"status": "available", "executable": "/fixture/npm", "root": "/fixture/node_modules", "packages": []},
                    "configuration_roots": {"home": str(self.root / "home"), "appdata": "/fixture/appdata", "localappdata": "/fixture/localappdata"},
                    "configuration_files": {key: {"status": "missing"} for key in [*("home:" + value for value in self.probe.HOME_CONFIGURATION_PATHS),
                                            *("appdata:" + value for value in self.probe.ROAMING_CONFIGURATION_PATHS), *("localappdata:" + value for value in self.probe.LOCAL_CONFIGURATION_PATHS)]},
                    "git_hooks": {}, "effective_git_hooks": {"status": "available", "path": "/fixture/hooks", "directory_status": "missing", "files": {},
                                          "core_hooks_path": {"status": "unset", "sha256": acceptance.digest(b"")}},
                    "powershell_profiles": {"status": "not-applicable"}, "provider_named_processes": []}
        baseline_ref = self.put("global-side-effect-baseline.json", baseline)
        self.put("global-side-effect-comparison.json", {**self.probe.compare(baseline, baseline), "baseline_sha256": baseline_ref["sha256"], "current_snapshot": baseline})
        self.reseal()
        self.addCleanup(mock.patch.stopall)
        mock.patch.object(acceptance, "source_identity", return_value=self.source).start()
        mock.patch.object(acceptance, "_ci_identity", return_value=None).start()
        mock.patch.object(acceptance, "_load", side_effect=lambda name, root=None: self.probe if name == "provider_side_effect_probe" else types.SimpleNamespace(_public_skill_rows=lambda root: self.skills)).start()
        mock.patch.object(acceptance, "_formal_full_plan", return_value={"external-project-registry-selftest": True, "all-skill-selftests": True}).start()

    def put(self, name, value):
        path = self.artifacts / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
        payload = path.read_bytes()
        return {"path": name, "sha256": acceptance.digest(payload), "bytes": len(payload)}

    def get(self, name):
        return json.loads((self.artifacts / name).read_text())

    def receipt(self, provider, capability):
        row = self.lock[provider]
        return {"schema_version": "wuyong-provider-receipt/v1", "provider_id": provider, "capability": capability,
                "installation_id": self.installation_id, "provider_version": row["version"], "provider_source_revision": row["git_commit"],
                "adapter_version": row["adapter_version"], "lock_digest": self.lock_digest, "status": "success", "exit_code": 0,
                "truncated": False, "background_processes_started": False, "network_policy": "offline", "run_id": f"provider-run:{provider}:{capability}"}

    def make_e2e(self):
        checks = []
        raw_root = self.artifacts / "raw"
        for provider, capability in sorted(acceptance.CAPABILITIES):
            receipt = self.receipt(provider, capability)
            bundle = {"schema_version": "wuyong-provider-candidate-bundle/v1", "provider_id": provider, "provider_receipt_id": receipt["run_id"],
                      "candidate_nodes": [{"wuyong_status": "candidate"}]}
            if (provider, capability) == ("graphify", "document-extraction"):
                bundle["candidate_nodes"] = []
                bundle["evidence_observations"] = []
                for index, filename in enumerate(("business-rule.md", "workflow.md", "business-rule.pdf")):
                    source = self.artifacts / "fixture" / filename
                    source.parent.mkdir(exist_ok=True)
                    source.write_text("采集业务规则")
                    bundle["evidence_observations"].append({"id": f"source:{index}", "kind": "provider-source-document", "provider_receipt_id": receipt["run_id"],
                                                           "source_path": str(source), "content_sha256": acceptance.digest(source.read_bytes())})
                    bundle["candidate_nodes"].append({"wuyong_status": "candidate", "provider_extraction_status": "extracted", "source_file": str(source),
                                                       "source_reference": {"workspace_relative_path": filename, "locator": "P1" if filename.endswith("pdf") else "L1"},
                                                       "evidence_ids": [f"source:{index}"], "label": "采集业务规则", "text_excerpt": "业务规则"})
            if (provider, capability) == ("code-review-graph", "diff-impact"):
                source = self.artifacts / "fixture/service.py"
                source.parent.mkdir(exist_ok=True)
                source.write_text("def execute(): pass\n")
                bundle["candidate_nodes"] = [{"wuyong_status": "candidate", "name": "execute", "file_path": str(source)}]
                bundle["candidate_impacts"] = [{"wuyong_status": "candidate"}]
                bundle["candidate_test_gaps"] = [{"wuyong_status": "candidate"}]
                receipt["input_revision"] = {"base": "HEAD~1", "head": "HEAD"}
            bundle_ref = self.put(f"raw/{provider}-{capability}/candidate-bundle.json", bundle)
            receipt["artifacts"] = [{**bundle_ref, "kind": "provider-candidate-bundle"}]
            if (provider, capability) == ("code-review-graph", "build"):
                state_root = self.artifacts / "raw/build-state"
                state_root.mkdir(parents=True, exist_ok=True)
                (state_root / "graph.db").write_bytes(b"synthetic-index")
                state_ref = self.put("raw/build-state/state.json", {"status": "current", "provider_id": provider, "installation_id": self.installation_id})
                receipt["artifacts"] = [{"kind": "provider-project-index", "path": str(state_root), "state_receipt": state_ref["path"]}]
            self.put(f"raw/{provider}-{capability}/provider-receipt.json", receipt)
            checks.append({"provider": provider, "capability": capability, "receipt": receipt, "source_anchors": True, "chinese_text": True,
                           "markdown_candidates": 2, "pdf_candidates": 1, "semantic_enrichment": "not-requested", "candidate_nodes": 2,
                           "candidate_edges": 1, "graph_database_bytes": len(b"synthetic-index"), "state_status": "current", "actual_changed_files": ["service.py"], "candidate_impacts": 1, "candidate_test_gaps": 1, "matched_symbol": "execute", "start_line": 1, "checks_passed": 1, "composition_status": "pass"})
        for row in checks:
            if (row["provider"], row["capability"]) == ("code-review-graph", "diff-impact"):
                row["candidate_nodes"] = 1
        persisted = [self.put(f"durable/summary-{i}.json", {"fixture": i}) for i in range(6)]
        xerj = self.make_xerj("durable")
        persisted.extend(xerj.pop("persisted_artifacts"))
        moli = self.make_moli("durable")
        persisted.extend(moli.pop("persisted_artifacts"))
        summary = self.put("durable/provider-e2e-summary.json", {"status": "PASS"})
        self.put("provider-e2e.json", {"status": "PASS", "installation_id": self.installation_id, "source_provenance_sha256": self.provenance_hash,
                 "checks": checks, "persisted_artifacts": persisted, "persisted_summary": summary, "raw_provider_artifacts": str(raw_root), **xerj, **moli})

    def make_moli(self, relative):
        source, output = self.artifacts / relative / "moli-fixture.html", self.artifacts / relative / "moli-output.md"
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text('<p>not-rendered</p><script>["MOLI","JS","READY"].join("-")</script>')
        output.write_text("MOLI-JS-READY\n")
        def reference(path):
            return {"path": path.relative_to(self.artifacts).as_posix(), "bytes": path.stat().st_size, "sha256": acceptance.digest(path.read_bytes())}
        locked = self.lock["moli"]
        result = {"schema_version": "wuyong-moli-browser-smoke/v1", "provider": "moli", "status": "PASS", "cleanup": "complete",
                  "installation_id": self.installation_id, "provider_version": locked["version"], "provider_source_revision": locked["git_commit"],
                  "adapter_version": locked["adapter_version"], "lock_digest": self.lock_digest, "exit_code": 0,
                  "background_processes_started": False, "javascript_marker": "MOLI-JS-READY", "source": reference(source), "output": reference(output)}
        return {"moli_fetch": result, "persisted_artifacts": [self.put(f"{relative}/moli-browser-summary.json", result)]}

    def make_xerj(self, relative):
        source = self.artifacts / relative / "source/service.py"
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text("def execute(value): return value.strip()\n")
        locked = self.lock["xerj"]
        result = {"schema_version": "wuyong-local-search/v1", "provider": "xerj", "status": "ok", "cleanup": "complete",
                  "installation_id": self.installation_id, "provider_version": locked["version"],
                  "provider_source_revision": locked["git_commit"], "adapter_version": locked["adapter_version"],
                  "lock_digest": self.lock_digest, "passages": [{"path": "service.py", "line": 1,
                  "text": source.read_text(), "source_sha256": acceptance.digest(source.read_bytes()),
                  "freshness": "current-at-query", "authority": "retrieval-candidate"}]}
        return {"xerj_search": result, "xerj_source_root": source.parent.relative_to(self.artifacts).as_posix(),
                "persisted_artifacts": [self.put(f"{relative}/xerj-search-summary.json", result)]}

    def make_recovery(self):
        doctor = self.put("recovery/doctor.json", self.doctor)
        resolutions = {p: self.put(f"recovery/resolve-{p}.json", {"status": "pass", "provider": row}) for p, row in self.providers.items()}
        smoke_checks = []
        for provider, capability in sorted(acceptance.SMOKE_CAPABILITIES):
            receipt = self.receipt(provider, capability)
            receipt["run_id"] += ":recovery"
            bundle = {"provider_id": provider, "provider_receipt_id": receipt["run_id"],
                      "candidate_nodes": [{"name": "execute", "file_path": "service.js", "start_line": 1, "wuyong_status": "candidate"}],
                      "validation_receipt": {"ok": True, "checks": [{"ok": True}], "composition": {"status": "pass", "summary": {"errors": 0}}}}
            bundle_ref = self.put(f"recovery/runtime/{provider}-{capability}/candidate-bundle.json", bundle)
            raw_ref = self.put(f"recovery/runtime/{provider}-{capability}/raw.json", {"status": "success", "filesIndexed": 1, "nodesCreated": 1})
            receipt["artifacts"] = [{**bundle_ref, "kind": "provider-candidate-bundle"}, {**raw_ref, "kind": "provider-raw-output"}]
            self.put(f"recovery/runtime/{provider}-{capability}/provider-receipt.json", receipt)
            smoke_checks.append({"provider": provider, "capability": capability, "receipt": receipt, "status": "PASS", "matched_symbol": "execute",
                                 "relative_file": "service.js", "start_line": 1, "checks_passed": 1, "composition_status": "pass"})
        xerj, moli = self.make_xerj("recovery"), self.make_moli("recovery")
        persisted = xerj.pop("persisted_artifacts") + moli.pop("persisted_artifacts")
        smoke = self.put("recovery/smoke.json", {"status": "PASS", "installation_id": self.installation_id,
                         "checks": smoke_checks, "persisted_artifacts": persisted, **xerj, **moli})
        identity = self.put("recovery/identity.json", {"installation_id": self.installation_id, "lock_digest": self.lock_digest,
                            "providers": list(self.providers.values()),
                            "skills": {name: {"payload": payload, "root_identity": [1, 2], "root_mode": 0o755, "marker_sha256": "1" * 64} for name, payload in self.payloads.items()},
                            "metadata": {name: {"sha256": "2" * 64, "identity": [1, 3], "mode": 0o644} for name in ("provider-runtime.json", "provider-install-receipt.json")}})
        scenarios = []
        for index in range(5):
            name = f"R{index}"
            stages = {"R1": "provider-stage-before-publication", "R2": "cross-verification-after-provider-and-skill-commit", "R3": "previous-snapshot-promoted"}
            row = {"id": name, "executed": True, "status": "PASS", "stage": stages.get(name, "baseline-or-final"), "expected_failure": name in stages,
                   "exit_code": 1 if name in stages else 0, "recovery_status": "pass", "installation_id_before": self.installation_id,
                   "installation_id_after": self.installation_id, "identity_before": identity, "identity_after": identity,
                   "identity_restoration": "historical-snapshot-reconstruction" if name in {"R3", "R4"} else "exact", "inode_changes": [],
                   "post_recovery": {"status": "PASS", "doctor": doctor, "resolutions": resolutions, "capability_e2e": smoke}}
            if name in stages:
                command = {"exit_code": 1, "process_tree_closed": True, "error": ""}
                if name in {"R1", "R2"}:
                    message = "injected provider stage failure: graphify" if name == "R1" else "injected cross verification failure"
                    failure = {"schema_version": "wuyong-provider-install-failure/v1", "status": "rolled-back", "error": message,
                               "rollback_problems": [], "installation_id": "provider-install:candidate"}
                    stage = self.put(f"recovery/{name}-stage.json", {"status": "blocked", "error": json.dumps(failure)})
                    row.update(expected_error=message, stage_evidence=stage)
                    if name == "R1":
                        empty = self.put("recovery/empty.json", {**command, "outputs": {"stdout": stage}})
                        row.update(empty_root_failure=empty, public_skills_update_started=False)
                else:
                    command.update(interrupted=True, pause={"state": "previous-snapshot-promoted"},
                                   journal={"state": "snapshot-promoted", "previous_snapshot_present": True, "initial_installation_present": True, "transaction_id": "candidate"})
                    row.update(expected_error="owned process tree interrupted", process_tree_closed=True,
                               recovery_command=self.put("recovery/reentry.json", {"exit_code": 0, "process_tree_closed": True, "error": ""}))
                row["failure_command"] = self.put(f"recovery/{name}-command.json", command)
                if name == "R3":
                    row["stage_evidence"] = row["failure_command"]
            scenarios.append(row)
        self.put("provider-real-recovery.json", {"status": "PASS", "installation_id": self.installation_id,
                 "source_provenance_sha256": self.provenance_hash,
                 "source_provenance": {"path": "source-provenance.json", "sha256": self.provenance_hash}, "scenarios": scenarios})

    def reseal(self):
        files = []
        for path in sorted(self.artifacts.rglob("*")):
            if path.is_file() and path.name != "provider-artifact-manifest.json":
                payload = path.read_bytes()
                files.append({"path": path.relative_to(self.artifacts).as_posix(), "bytes": len(payload), "sha256": acceptance.digest(payload)})
        self.put("provider-artifact-manifest.json", {"schema_version": acceptance.MANIFEST_SCHEMA, "status": "sealed", "installation_id": self.installation_id,
                                                   "files": files, "total_bytes": sum(row["bytes"] for row in files)})

    def validate(self, **kwargs):
        return acceptance.validate(self.repo, self.artifacts, expected_head="a" * 40, **kwargs)

    def mutate(self, name, update):
        report = self.get(name)
        update(report)
        self.put(name, report)
        self.reseal()

    def test_complete_synthetic_report_is_accepted(self):
        self.assertEqual(self.validate()["status"], "PASS")

    def test_moli_browser_identity_cleanup_and_rendered_evidence_are_required(self):
        report = self.get("provider-e2e.json")
        evidence = acceptance.Evidence(self.artifacts, self.provenance)
        acceptance._moli_browser(report, evidence, self.lock, self.lock_digest)
        for field, value in (("status", "SKIP"), ("exit_code", 1), ("cleanup", "unknown"),
                             ("provider_version", "0.0.0"), ("background_processes_started", True)):
            damaged = copy.deepcopy(report)
            damaged["moli_fetch"][field] = value
            with self.subTest(field=field), self.assertRaises(acceptance.AcceptanceError):
                acceptance._moli_browser(damaged, evidence, self.lock, self.lock_digest)
        damaged = copy.deepcopy(report)
        damaged.pop("moli_fetch")
        with self.assertRaises(acceptance.AcceptanceError):
            acceptance._moli_browser(damaged, evidence, self.lock, self.lock_digest)

    def test_moli_static_or_forged_output_is_rejected(self):
        report = self.get("provider-e2e.json")
        result = report["moli_fetch"]
        output = self.artifacts / result["output"]["path"]
        output.write_text("not-rendered\n")
        result["output"].update({"bytes": output.stat().st_size, "sha256": acceptance.digest(output.read_bytes())})
        report["persisted_artifacts"] = [row for row in report["persisted_artifacts"] if not row["path"].endswith("moli-browser-summary.json")]
        report["persisted_artifacts"].append(self.put("durable/moli-browser-summary.json", result))
        with self.assertRaisesRegex(acceptance.AcceptanceError, "rendered JavaScript"):
            acceptance._moli_browser(report, acceptance.Evidence(self.artifacts, self.provenance), self.lock, self.lock_digest)

    def test_xerj_query_identity_cleanup_and_evidence_are_required(self):
        report = self.get("provider-e2e.json")
        evidence = acceptance.Evidence(self.artifacts, self.provenance)
        acceptance._xerj_search(report, evidence, self.lock, self.lock_digest)
        for field, value in (("status", "empty"), ("cleanup", "unverified"),
                             ("installation_id", "other-installation"), ("provider_version", "latest"),
                             ("lock_digest", "sha256:" + "0" * 64)):
            damaged = copy.deepcopy(report)
            damaged["xerj_search"][field] = value
            with self.subTest(field=field), self.assertRaises(acceptance.AcceptanceError):
                acceptance._xerj_search(damaged, evidence, self.lock, self.lock_digest)
        damaged = copy.deepcopy(report)
        damaged.pop("xerj_search")
        with self.assertRaisesRegex(acceptance.AcceptanceError, "result missing"):
            acceptance._xerj_search(damaged, evidence, self.lock, self.lock_digest)

    def test_xerj_passage_digest_is_bound_to_actual_source(self):
        report = self.get("provider-e2e.json")
        source = self.artifacts / report["xerj_source_root"] / "service.py"
        source.write_text("def changed_source(): pass\n")
        with self.assertRaisesRegex(acceptance.AcceptanceError, "source digest"):
            acceptance._xerj_search(report, acceptance.Evidence(self.artifacts, self.provenance), self.lock, self.lock_digest)

    def test_xerj_summary_and_source_path_cannot_be_forged(self):
        for path in ("../service.py", "\\outside\\service.py", "\\\\server\\share\\service.py", "C:\\service.py"):
            report = self.get("provider-e2e.json")
            report["xerj_search"]["passages"][0]["path"] = path
            # Update the persisted bytes too: traversal must fail even if two claims agree.
            summary = self.put("durable/xerj-search-summary.json", report["xerj_search"])
            report["persisted_artifacts"] = [row for row in report["persisted_artifacts"]
                                             if not row["path"].endswith("xerj-search-summary.json")] + [summary]
            with self.subTest(path=path), self.assertRaisesRegex(acceptance.AcceptanceError, "path escapes"):
                acceptance._xerj_search(report, acceptance.Evidence(self.artifacts, self.provenance), self.lock, self.lock_digest)

    def test_missing_required_report_fails_even_if_other_logs_exist(self):
        (self.artifacts / "provider-doctor.json").unlink()
        self.reseal()
        with self.assertRaisesRegex(acceptance.AcceptanceError, "required named report missing"):
            self.validate()

    def test_empty_required_report_fails(self):
        (self.artifacts / "provider-doctor.json").write_bytes(b"")
        self.reseal()
        with self.assertRaisesRegex(acceptance.AcceptanceError, "empty"):
            self.validate()

    def test_zero_exit_skip_is_rejected(self):
        self.mutate("provider-e2e.json", lambda row: row.update(status="SKIP"))
        with self.assertRaisesRegex(acceptance.AcceptanceError, "must be PASS"):
            self.validate()

    def test_missing_capability_is_rejected(self):
        self.mutate("provider-e2e.json", lambda row: row["checks"].pop())
        with self.assertRaisesRegex(acceptance.AcceptanceError, "required Provider capabilities"):
            self.validate()

    def test_empty_checks_are_rejected(self):
        self.mutate("provider-e2e.json", lambda row: row.update(checks=[]))
        with self.assertRaisesRegex(acceptance.AcceptanceError, "empty"):
            self.validate()

    def test_old_source_sha_is_rejected(self):
        with self.assertRaisesRegex(acceptance.AcceptanceError, "old source SHA"):
            acceptance.validate(self.repo, self.artifacts, expected_head="0" * 40)

    def test_corrupt_digest_is_rejected(self):
        (self.artifacts / "provider-doctor.json").write_text('{"status":"pass"}')
        with self.assertRaisesRegex(acceptance.AcceptanceError, "digest mismatch"):
            self.validate()

    def test_unexecuted_real_scenario_is_rejected(self):
        self.mutate("provider-real-recovery.json", lambda row: row["scenarios"][2].update(executed=False))
        with self.assertRaisesRegex(acceptance.AcceptanceError, "unexecuted"):
            self.validate()

    def test_same_lock_noop_cannot_claim_real_failure(self):
        self.mutate("recovery/R2-stage.json", lambda row: row.update(status="success", operation="same-lock-no-op"))
        # Change the reference too, proving semantic verification rejects it.
        report = self.get("provider-real-recovery.json")
        payload = (self.artifacts / "recovery/R2-stage.json").read_bytes()
        report["scenarios"][2]["stage_evidence"]["sha256"] = acceptance.digest(payload)
        report["scenarios"][2]["stage_evidence"]["bytes"] = len(payload)
        self.put("provider-real-recovery.json", report)
        self.reseal()
        with self.assertRaisesRegex(acceptance.AcceptanceError, "no-op or success"):
            self.validate()

    def test_artifact_traversal_is_rejected(self):
        report = self.get("provider-artifact-manifest.json")
        report["files"][0]["path"] = "../outside.json"
        self.put("provider-artifact-manifest.json", report)
        with self.assertRaisesRegex(acceptance.AcceptanceError, "traversal"):
            self.validate()

    def test_artifact_symlink_is_rejected(self):
        target = self.artifacts / "provider-doctor.json"
        outside = self.root / "doctor.json"
        target.rename(outside)
        try:
            target.symlink_to(outside)
        except OSError as exc:
            self.skipTest(f"platform cannot create symlink fixture: {exc}")
        with self.assertRaisesRegex(acceptance.AcceptanceError, "indirect"):
            self.validate()

    def test_current_side_effect_capture_is_required(self):
        self.mutate("global-side-effect-comparison.json", lambda row: row.pop("current_snapshot"))
        with self.assertRaisesRegex(acceptance.AcceptanceError, "current side-effect snapshot missing"):
            self.validate()

    def test_changed_worktree_cannot_hide_behind_same_head(self):
        changed = copy.deepcopy(self.source)
        changed["content_sha256"] = "sha256:" + "0" * 64
        with mock.patch.object(acceptance, "source_identity", return_value=changed):
            with self.assertRaisesRegex(acceptance.AcceptanceError, "current actual worktree"):
                self.validate()

    def test_commit_after_tests_can_reuse_exact_content(self):
        committed = copy.deepcopy(self.source)
        committed.update(head_sha="1" * 40, head_tree=self.source["worktree_tree"])
        with mock.patch.object(acceptance, "source_identity", return_value=committed):
            result = acceptance.validate(self.repo, self.artifacts, expected_head="1" * 40)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["captured_head_sha"], "a" * 40)
        self.assertEqual(result["source_sha"], "1" * 40)

    def test_forged_ci_identity_is_rejected_on_native_host(self):
        self.mutate("source-provenance.json", lambda row: row.update(ci={"head_sha": "a" * 40, "run_id": "1", "run_attempt": "1", "job": "fake", "repository": "x/y"}))
        with self.assertRaisesRegex(acceptance.AcceptanceError, "CI identity"):
            self.validate()

    def test_timed_out_command_cannot_be_hidden_by_pass_report(self):
        self.mutate("command-results.json", lambda row: row["commands"][3].update(timed_out=True))
        with self.assertRaisesRegex(acceptance.AcceptanceError, "timed out"):
            self.validate()


    def refresh_reference(self, report_name, update):
        report = self.get(report_name)
        update(report)
        def repair(value):
            if isinstance(value, dict):
                if "path" in value and "sha256" in value:
                    path = self.artifacts / value["path"]
                    if path.is_file():
                        payload = path.read_bytes()
                        value.update(sha256=acceptance.digest(payload), bytes=len(payload))
                for child in value.values():
                    repair(child)
            elif isinstance(value, list):
                for child in value:
                    repair(child)
        repair(report)
        self.put(report_name, report)
        self.reseal()

    def test_recovery_identity_cannot_be_reduced_to_equal_empty_claims(self):
        self.put("recovery/identity.json", {"installation_id": self.installation_id})
        self.refresh_reference("provider-real-recovery.json", lambda row: None)
        with self.assertRaisesRegex(acceptance.AcceptanceError, "recovery identity"):
            self.validate()

    def test_recovery_smoke_artifact_reference_cannot_escape(self):
        smoke = self.get("recovery/smoke.json")
        smoke["checks"][0]["receipt"]["artifacts"].append({"path": "../../outside.json", "sha256": "0" * 64})
        self.put("recovery/smoke.json", smoke)
        self.refresh_reference("provider-real-recovery.json", lambda row: None)
        with self.assertRaisesRegex(acceptance.AcceptanceError, "traversal"):
            self.validate()

    def test_empty_independent_collectors_cannot_satisfy_compare(self):
        empty = {"schema_version": self.probe.SCHEMA_VERSION, **{key: {} for key in ("python", "npm", "configuration_files", "git_hooks", "effective_git_hooks", "provider_named_processes")}}
        baseline = self.put("global-side-effect-baseline.json", empty)
        self.put("global-side-effect-comparison.json", {**self.probe.compare(empty, empty), "baseline_sha256": baseline["sha256"], "current_snapshot": empty})
        self.reseal()
        with self.assertRaisesRegex(acceptance.AcceptanceError, "snapshot field set"):
            self.validate()

    def test_empty_raw_diff_candidates_cannot_hide_behind_summary(self):
        name = "raw/code-review-graph-diff-impact/candidate-bundle.json"
        bundle = self.get(name)
        bundle.update(candidate_nodes=[], candidate_edges=[], candidate_impacts=[], candidate_test_gaps=[])
        self.put(name, bundle)
        self.refresh_reference("raw/code-review-graph-diff-impact/provider-receipt.json", lambda row: None)
        self.refresh_reference("provider-e2e.json", lambda row: None)
        with self.assertRaisesRegex(acceptance.AcceptanceError, "diff candidates/impacts/test gaps"):
            self.validate()



    def test_consumer_only_update_retains_two_distinct_source_identities(self):
        old = copy.deepcopy(self.source)
        old["files"] = [{"path": "scripts/provider_acceptance.py", "mode": "100644", "sha256": "1" * 64}]
        current = copy.deepcopy(old)
        current["files"][0]["sha256"] = "2" * 64
        current["content_sha256"] = "sha256:" + "2" * 64
        current["worktree_tree"] = "2" * 40
        delta = acceptance._source_correspondence(old, current, acceptance.CONSUMER_FILES, "installation/E2E")
        self.assertEqual(delta, [{"path": "scripts/provider_acceptance.py", "before": old["files"][0], "after": current["files"][0]}])
        self.assertEqual(old["files"][0]["sha256"], "1" * 64)

    def test_product_and_other_producers_cannot_use_consumer_update(self):
        for name in ("scripts/provider_manager.py", "scripts/provider_e2e.py", "scripts/provider_side_effect_probe.py",
                     ".github/workflows/provider-platform-e2e.yml", "scripts/provider_recovery_e2e.py", "test/test_other.py"):
            old = copy.deepcopy(self.source)
            old["files"] = [{"path": name, "mode": "100644", "sha256": "1" * 64}]
            current = copy.deepcopy(old)
            current["files"][0]["sha256"] = "2" * 64
            with self.subTest(path=name), self.assertRaisesRegex(acceptance.AcceptanceError, "outside the acceptance-consumer/stage boundary"):
                acceptance._source_correspondence(old, current, acceptance.CONSUMER_FILES, "recovery")

    def test_recovery_producer_delta_requires_a_new_exact_stage_source(self):
        name = "scripts/provider_recovery_e2e.py"
        old = copy.deepcopy(self.source)
        old["files"] = [{"path": name, "mode": "100644", "sha256": "1" * 64}]
        current = copy.deepcopy(old)
        current["files"][0]["sha256"] = "2" * 64
        with self.assertRaises(acceptance.AcceptanceError):
            acceptance._source_correspondence(old, current, acceptance.CONSUMER_FILES, "installation/E2E")
        with self.assertRaises(acceptance.AcceptanceError):
            acceptance._source_correspondence(old, current, acceptance.CONSUMER_FILES, "recovery")
        self.assertEqual(acceptance._source_correspondence(current, current, acceptance.CONSUMER_FILES, "recovery"), [])

    def test_consumer_update_cannot_delete_files_or_change_modes(self):
        old = copy.deepcopy(self.source)
        old["files"] = [{"path": "scripts/provider_acceptance.py", "mode": "100644", "sha256": "1" * 64}]
        for rows in ([], [{**old["files"][0], "mode": "100755"}]):
            current = copy.deepcopy(old)
            current["files"] = rows
            with self.assertRaises(acceptance.AcceptanceError):
                acceptance._source_correspondence(old, current, acceptance.CONSUMER_FILES, "installation/E2E")

    def snapshot_identity(self):
        before = self.get("recovery/identity.json")
        after, changes = copy.deepcopy(before), []
        for group, name, field in [("metadata", name, "identity") for name in before["metadata"]] + [("skills", name, "root_identity") for name in before["skills"]]:
            old = after[group][name][field][1]
            after[group][name][field][1] += 100
            changes.append({"path": f"{group}/{name}/{field}", "before": old, "after": old + 100})
        reference = self.put("recovery/restored-identity.json", after)
        self.mutate("provider-real-recovery.json", lambda row: [scenario.update(identity_after=reference, inode_changes=sorted(changes, key=lambda item: item["path"])) for scenario in row["scenarios"][3:]])

    def test_snapshot_copy_inode_reconstruction_is_accepted(self):
        self.snapshot_identity()
        self.assertEqual(self.validate()["status"], "PASS")

    def test_snapshot_reconstruction_cannot_change_modes_device_or_payload(self):
        self.snapshot_identity()
        original = self.get("recovery/restored-identity.json")
        updates = [lambda row: row["metadata"]["provider-runtime.json"].update(mode=0o600),
                   lambda row: row["metadata"]["provider-runtime.json"]["identity"].__setitem__(0, 9),
                   lambda row: row["skills"]["wuyong-test"].update(root_mode=0o700),
                   lambda row: row["skills"]["wuyong-test"].update(marker_sha256="9" * 64),
                   lambda row: row["providers"][0].update(executable_sha256="9" * 64)]
        for update in updates:
            row = copy.deepcopy(original)
            update(row)
            self.put("recovery/restored-identity.json", row)
            self.refresh_reference("provider-real-recovery.json", lambda report: None)
            with self.subTest(update=update), self.assertRaises(acceptance.AcceptanceError):
                self.validate()

    def test_snapshot_inode_changes_must_be_complete_and_exact(self):
        self.snapshot_identity()
        self.mutate("provider-real-recovery.json", lambda row: row["scenarios"][3]["inode_changes"].pop())
        with self.assertRaisesRegex(acceptance.AcceptanceError, "unproved snapshot"):
            self.validate()

    def test_pre_snapshot_scenario_cannot_claim_inode_reconstruction(self):
        self.snapshot_identity()
        self.mutate("provider-real-recovery.json", lambda row: row["scenarios"][2].update(
            identity_after=row["scenarios"][3]["identity_after"], identity_restoration="historical-snapshot-reconstruction",
            inode_changes=row["scenarios"][3]["inode_changes"]))
        with self.assertRaises(acceptance.AcceptanceError):
            self.validate()

    def test_r4_must_preserve_exact_r3_restored_identity(self):
        self.snapshot_identity()
        self.mutate("provider-real-recovery.json", lambda row: row["scenarios"][4].update(identity_after=row["scenarios"][0]["identity_after"], inode_changes=[]))
        with self.assertRaisesRegex(acceptance.AcceptanceError, "R4 changed"):
            self.validate()

    def set_source_delta(self, paths):
        old = copy.deepcopy(self.source)
        old["files"] = [{"path": name, "mode": "100644", "sha256": "1" * 64} for name in sorted({"source.py", *paths})]
        current = copy.deepcopy(old)
        for row in current["files"]:
            if row["path"] in paths:
                row["sha256"] = "2" * 64
        current.update(content_sha256="sha256:" + "2" * 64, worktree_tree="2" * 40)
        self.source.clear()
        self.source.update(current)
        self.provenance = copy.deepcopy(self.provenance)
        self.provenance["source"] = old
        self.put("source-provenance.json", self.provenance)
        self.provenance_hash = acceptance.digest((self.artifacts / "source-provenance.json").read_bytes())
        self.mutate("provider-e2e.json", lambda row: row.update(source_provenance_sha256=self.provenance_hash))
        self.mutate("provider-real-recovery.json", lambda row: row.update(source_provenance_sha256=self.provenance_hash,
                    source_provenance={"path": "source-provenance.json", "sha256": self.provenance_hash}))

    def recovery_stage(self, source=None):
        for path in list(self.artifacts.rglob("*")):
            if path.is_file() and path.relative_to(self.artifacts).parts[0] in {"recovery", "doctor-artifacts"}:
                target = self.artifacts / "stage" / path.relative_to(self.artifacts)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(path.read_bytes())
        provenance = copy.deepcopy(self.provenance)
        provenance.update(source=copy.deepcopy(source if source is not None else self.source), artifact_root=str(self.artifacts / "stage"))
        ref = self.put("stage/source-provenance.json", provenance)
        report = self.get("provider-real-recovery.json")
        report.update(source_provenance_sha256=ref["sha256"], source_provenance={"path": "source-provenance.json", "sha256": ref["sha256"]})
        self.put("stage/provider-real-recovery.json", report)
        self.reseal()
        return "stage/provider-real-recovery.json"

    def formal_proof(self):
        refs = {}
        for name, timestamp in (("source_before", "2026-09-07T00:00:00+00:00"), ("source_after", "2026-09-07T00:02:00+00:00")):
            path = f"formal/{name}/source-provenance.json"
            provenance = copy.deepcopy(self.provenance)
            provenance.update(source=copy.deepcopy(self.source), captured_at=timestamp, artifact_root=str((self.artifacts / path).parent))
            refs[name] = self.put(path, provenance)
        refs["result"] = self.put("formal/full.json", {"status": "PASS", "required_checks_complete": True,
            "checks": [{"name": name, "required": True, "status": "PASS", "returncode": 0} for name in ("external-project-registry-selftest", "all-skill-selftests")],
            "metadata": {"python_version": self.host["python"], "platform": "fixture-platform", "registry_skill_count": 1},
            "coverage": {"required": {"complete": True, "incomplete": [], "applicable": 2, "passed": 2}, "reconciliation": {"complete": True}}})
        self.put("formal/full.stderr.log", {"fixture": "raw stderr"})
        refs["command"] = self.put("formal/command.json", {"command": ["python", "scripts/run_all_checks.py.source", "--mode", "full", "--format", "json"],
            "exit_code": 0, "output_truncated": False, "head_sha": self.source["head_sha"], "architecture": "arm64", "os": "fixture-platform",
            "stdout": "full.json", "stderr": "full.stderr.log", "started_at": "2026-09-07T00:00:01+00:00", "finished_at": "2026-09-07T00:01:59+00:00"})
        self.put("formal/proof.json", refs)
        self.reseal()
        return "formal/proof.json"

    def test_dedicated_recovery_stage_proves_later_driver_delta(self):
        self.set_source_delta(acceptance.RECOVERY_FILES)
        stage = self.recovery_stage()
        result = self.validate(recovery_report=stage)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual({row["path"] for row in result["installation_source_delta"]}, acceptance.RECOVERY_FILES)
        self.assertEqual(result["recovery_source_delta"], [])

    def test_old_recovery_producer_cannot_satisfy_new_stage(self):
        self.set_source_delta(acceptance.RECOVERY_FILES)
        stage = self.recovery_stage(source=self.provenance["source"])
        with self.assertRaisesRegex(acceptance.AcceptanceError, "recovery source differs"):
            self.validate(recovery_report=stage)

    def test_scoped_recovery_cannot_change_host_or_product_source(self):
        self.set_source_delta({"scripts/provider_manager.py"})
        stage = self.recovery_stage()
        with self.assertRaises(acceptance.AcceptanceError):
            self.validate(recovery_report=stage)

    def test_two_declared_test_leaf_deltas_require_current_successful_full_proof(self):
        self.set_source_delta(acceptance.FORMAL_TEST_FILES)
        with self.assertRaises(acceptance.AcceptanceError):
            self.validate()
        proof = self.formal_proof()
        self.assertEqual(self.validate(formal_full_evidence=proof)["status"], "PASS")

    def test_formal_full_rejects_missing_skip_reclassified_or_failed_checks(self):
        proof = self.formal_proof()
        original = self.get("formal/full.json")
        updates = [lambda row: row["checks"].pop(), lambda row: row["checks"][0].update(status="SKIP"),
                   lambda row: row["checks"][0].update(required=False), lambda row: row["checks"][0].update(returncode=1),
                   lambda row: row.update(status="FAIL"), lambda row: row.update(checks=[])]
        for update in updates:
            report = copy.deepcopy(original)
            update(report)
            self.put("formal/full.json", report)
            self.refresh_reference(proof, lambda row: None)
            with self.subTest(update=update), self.assertRaises(acceptance.AcceptanceError):
                self.validate(formal_full_evidence=proof)

    def test_formal_full_rejects_source_drift_and_wrong_host(self):
        proof = self.formal_proof()
        original = self.get("formal/source_after/source-provenance.json")
        for key, value in (("source", {**self.source, "worktree_tree": "9" * 40}), ("host", {**self.host, "arch": "x86_64"})):
            altered = copy.deepcopy(original)
            altered[key] = value
            self.put("formal/source_after/source-provenance.json", altered)
            self.refresh_reference(proof, lambda row: None)
            with self.assertRaises(acceptance.AcceptanceError):
                self.validate(formal_full_evidence=proof)

    def test_formal_full_rejects_bad_digest_and_unbracketed_capture(self):
        proof = self.formal_proof()
        self.mutate(proof, lambda row: row["result"].update(sha256="0" * 64))
        with self.assertRaisesRegex(acceptance.AcceptanceError, "digest mismatch"):
            self.validate(formal_full_evidence=proof)
        self.refresh_reference(proof, lambda row: None)
        self.mutate("formal/command.json", lambda row: row.update(started_at="2026-09-06T00:00:01+00:00"))
        self.refresh_reference(proof, lambda row: None)
        with self.assertRaisesRegex(acceptance.AcceptanceError, "bracket"):
            self.validate(formal_full_evidence=proof)

    def test_only_declared_formal_test_leaf_can_differ(self):
        self.set_source_delta({"test/test_other.py"})
        proof = self.formal_proof()
        with self.assertRaises(acceptance.AcceptanceError):
            self.validate(formal_full_evidence=proof)

    def test_formal_full_must_cover_both_current_test_leaves(self):
        self.set_source_delta(acceptance.FORMAL_TEST_FILES)
        proof = self.formal_proof()
        for name in ("source_before", "source_after"):
            self.mutate(f"formal/{name}/source-provenance.json", lambda row: row.update(source=self.provenance["source"]))
        self.refresh_reference(proof, lambda row: None)
        with self.assertRaisesRegex(acceptance.AcceptanceError, "formal full source differs"):
            self.validate(formal_full_evidence=proof)

    def test_formal_full_proof_rejects_escaped_reference(self):
        proof = self.formal_proof()
        self.mutate(proof, lambda row: row["result"].update(path="../../outside.json"))
        with self.assertRaisesRegex(acceptance.AcceptanceError, "traversal"):
            self.validate(formal_full_evidence=proof)

    def test_formal_full_keeps_legal_nested_platform_skips(self):
        proof = self.formal_proof()
        self.mutate("formal/full.json", lambda row: row.update(coverage_complete=False,
                    platform_coverage={"not_applicable_checks": ["install-scope-windows-selftest"]}))
        self.refresh_reference(proof, lambda row: None)
        self.assertEqual(self.validate(formal_full_evidence=proof)["formal_full"]["status"], "PASS")

    def test_formal_full_allows_only_later_consumer_updates(self):
        self.set_source_delta(acceptance.CONSUMER_FILES)
        proof = self.formal_proof()
        for row in self.source["files"]:
            if row["path"] in acceptance.CONSUMER_FILES:
                row["sha256"] = "3" * 64
        self.source.update(content_sha256="sha256:" + "3" * 64, worktree_tree="3" * 40)
        result = self.validate(formal_full_evidence=proof)
        self.assertEqual({row["path"] for row in result["formal_full"]["source_delta"]}, acceptance.CONSUMER_FILES)



    def test_initial_doctor_artifact_escape_is_rejected(self):
        self.mutate("provider-doctor.json", lambda row: row["checks"][0]["receipt"]["artifacts"][0].update(path="../../outside.json"))
        with self.assertRaisesRegex(acceptance.AcceptanceError, "traversal"):
            self.validate()

    def test_doctor_top_level_artifact_escape_is_rejected(self):
        self.mutate("provider-doctor.json", lambda row: row.update(
            diagnostic_artifact={"path": "../../outside.json", "sha256": "0" * 64}))
        with self.assertRaisesRegex(acceptance.AcceptanceError, "traversal"):
            self.validate()

    def test_initial_doctor_deleted_artifact_is_rejected(self):
        (self.artifacts / "doctor-artifacts/provider-raw-output.json").unlink()
        self.reseal()
        with self.assertRaises(acceptance.AcceptanceError):
            self.validate()

    def test_initial_doctor_bad_artifact_digest_is_rejected(self):
        self.mutate("provider-doctor.json", lambda row: row["checks"][0]["receipt"]["artifacts"][0].update(sha256="0" * 64))
        with self.assertRaisesRegex(acceptance.AcceptanceError, "digest mismatch"):
            self.validate()

    def test_initial_doctor_missing_digest_cannot_hide_reference(self):
        self.mutate("provider-doctor.json", lambda row: row["checks"][0]["receipt"]["artifacts"][0].pop("sha256"))
        with self.assertRaisesRegex(acceptance.AcceptanceError, "lacks path or digest"):
            self.validate()

    def test_recovery_doctor_artifact_escape_is_rejected(self):
        self.mutate("recovery/doctor.json", lambda row: row["checks"][0]["receipt"]["artifacts"][0].update(path="../../outside.json"))
        self.refresh_reference("provider-real-recovery.json", lambda row: None)
        with self.assertRaisesRegex(acceptance.AcceptanceError, "traversal"):
            self.validate()

    def test_recovery_doctor_bad_artifact_digest_is_rejected(self):
        self.mutate("recovery/doctor.json", lambda row: row["checks"][0]["receipt"]["artifacts"][0].update(sha256="0" * 64))
        self.refresh_reference("provider-real-recovery.json", lambda row: None)
        with self.assertRaisesRegex(acceptance.AcceptanceError, "digest mismatch"):
            self.validate()

    def test_doctor_cannot_omit_all_required_handshake_artifacts(self):
        self.mutate("provider-doctor.json", lambda row: row["checks"][0]["receipt"].update(artifacts=[]))
        with self.assertRaisesRegex(acceptance.AcceptanceError, "required raw/candidate artifacts missing"):
            self.validate()

    def test_doctor_cannot_replace_raw_report_with_opaque_summary(self):
        self.mutate("provider-doctor.json", lambda row: row.update(checks=[], raw_log={"path": "raw.log", "sha256": "0" * 64}))
        with self.assertRaises(acceptance.AcceptanceError):
            self.validate()



class ActualSourceIdentityTests(unittest.TestCase):
    def test_real_macos_full_plan_uses_only_applicable_formal_checks(self):
        plan = acceptance._formal_full_plan(ROOT, "Darwin")
        self.assertTrue(plan["external-project-registry-selftest"])
        self.assertTrue(plan["all-skill-selftests"])
        self.assertNotIn("install-scope-windows-selftest", plan)
        self.assertNotIn("temp-install", plan)

    def test_worktree_tree_hash_is_git_compatible_and_detects_untracked_source(self):
        with tempfile.TemporaryDirectory(prefix="provider-source-identity-") as raw:
            repo = Path(raw).resolve()
            env = {**os.environ, "GIT_AUTHOR_NAME": "fixture", "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
                   "GIT_COMMITTER_NAME": "fixture", "GIT_COMMITTER_EMAIL": "fixture@example.invalid"}
            def git(*args, input=None):
                result = subprocess.run(["git", "-C", str(repo), *args], input=input, capture_output=True, env=env, check=True)
                return result.stdout.decode().strip()
            git("init", "--quiet")
            (repo / "source.py").write_bytes(b"print('source')\n")
            git("add", "source.py")
            tree = git("write-tree")
            commit = git("commit-tree", tree, "-m", "detached synthetic source identity fixture")
            # Detached fixture identity: no task branch is created or checked out.
            (repo / ".git/HEAD").write_text(commit + "\n")
            clean = acceptance.source_identity(repo)
            self.assertEqual(clean["head_tree"], tree)
            self.assertEqual(clean["worktree_tree"], tree)
            (repo / "new-test.py").write_bytes(b"assert True\n")
            changed = acceptance.source_identity(repo)
            self.assertEqual(changed["head_sha"], commit)
            self.assertNotEqual(changed["worktree_tree"], clean["worktree_tree"])
            self.assertEqual(changed["file_count"], 2)
            (repo / "codex_artifact").mkdir()
            (repo / "codex_artifact/report.json").write_text("{}")
            self.assertEqual(acceptance.source_identity(repo), changed)
            # The real repository tracks some runtime archives. Their full HEAD
            # tree remains distinct from the explicitly filtered source tree.
            git("add", "new-test.py", "codex_artifact/report.json")
            full_tree = git("write-tree")
            next_commit = git("commit-tree", full_tree, "-p", commit, "-m", "detached fixture with tracked archive")
            (repo / ".git/HEAD").write_text(next_commit + "\n")
            committed = acceptance.source_identity(repo)
            self.assertEqual(committed["head_tree"], full_tree)
            self.assertNotEqual(committed["head_tree"], committed["source_projection_tree"])
            self.assertEqual(committed["head_source_projection_tree"], committed["source_projection_tree"])
            self.assertEqual(committed["source_projection_tree"], changed["worktree_tree"])


if __name__ == "__main__":
    unittest.main()
