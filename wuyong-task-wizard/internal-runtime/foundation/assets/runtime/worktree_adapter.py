from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import runtime_core


WORKTREE_RISK_SIGNALS = {
    "dirty-workspace",
    "parallel-writes",
    "high-risk-change",
    "explicit-isolation",
}


def _git_available() -> bool:
    return shutil.which("git") is not None


def _run(args: list[str], cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(args, cwd=str(cwd), text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def _load_refs(path: Path) -> list:
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        refs = data.get("refs", [])
        return refs if isinstance(refs, list) else []
    return []


def decide_isolation(write_candidate: bool, risk_signals: list[str]) -> dict:
    normalized = sorted({signal for signal in risk_signals if signal})
    recognized = sorted(set(normalized) & WORKTREE_RISK_SIGNALS)
    isolation = "worktree" if write_candidate and recognized else "current-workspace"
    return {
        "status": "OK",
        "write_candidate": write_candidate,
        "risk_signals": normalized,
        "recognized_risk_signals": recognized,
        "isolation": isolation,
        "worktree_required": isolation == "worktree",
        "reason": "risk-driven-isolation" if recognized else "ordinary-write-candidate",
    }


def plan(repo: Path, refs_path: Path, mode: str) -> dict:
    refs = _load_refs(refs_path)
    if not _git_available():
        return {"status": "skipped-worktree-git-unavailable", "mode": mode, "refs": refs}
    return {"status": "OK", "mode": mode, "repo": str(repo.resolve()), "planned_refs": [{"ref": ref, "mode": "readonly-scan"} for ref in refs]}


def create_readonly(repo: Path, ref: str, artifact_root: Path | None = None, runtime_root: Path | None = None, policy_decision: str = "", confirmed_readonly_scan: bool = False) -> dict:
    if policy_decision != "allow" and not confirmed_readonly_scan:
        return {
            "status": "blocked",
            "error_code": "policy_decision_required",
            "message": "worktree create-readonly requires --policy-decision allow or --confirmed-readonly-scan",
            "recoverability": "request-policy-decision",
        }
    if not _git_available():
        return {"status": "skipped-worktree-git-unavailable", "ref": ref}
    repo = repo.resolve()
    sha = _run(["git", "rev-parse", ref], repo)
    if sha.returncode != 0:
        return {"status": "FAIL", "error_code": "git_ref_not_found", "message": sha.stderr.strip(), "recoverability": "check-ref"}
    commit = sha.stdout.strip()
    worktree_id = "wt-" + hashlib.sha1(f"{repo}:{commit}".encode()).hexdigest()[:12]
    resolved_runtime_root = runtime_core.resolve_runtime_root(runtime_root, artifact_root)
    root = resolved_runtime_root / "worktrees"
    path = root / worktree_id
    root.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        add = _run(["git", "worktree", "add", "--detach", str(path), commit], repo)
        if add.returncode != 0:
            return {"status": "FAIL", "error_code": "git_worktree_add_failed", "message": add.stderr.strip(), "recoverability": "inspect-repo"}
    record = {"status": "OK", "worktree_id": worktree_id, "source_repo": str(repo), "source_ref": ref, "commit_sha": commit, "worktree_path": str(path), "mode": "read-only", "readonly_semantics": "policy-level-read-only-not-os-immutable-sandbox", "cleanup_policy": "cleanup-plan-then-policy-gated-cleanup", "evidence_links": []}
    runtime_core.record_worktree(record, resolved_runtime_root)
    return record


def cleanup_plan(worktree_id: str, runtime_root: Path | None = None) -> dict:
    record = runtime_core.load_worktree(worktree_id, runtime_root)
    if not record:
        return {"status": "needs_user_decision", "error_code": "worktree_record_missing", "worktree_id": worktree_id, "message": "No worktree record found in runtime.sqlite", "recoverability": "inspect-runtime-or-cleanup-manually"}
    candidate_path = Path(record["worktree_path"]).resolve()
    root = runtime_core.resolve_runtime_root(runtime_root) / "worktrees"
    in_runtime_root = root.resolve() in candidate_path.parents or candidate_path == root.resolve()
    return {
        "status": "OK",
        "worktree_id": worktree_id,
        "candidate_path": str(candidate_path),
        "destructive": True,
        "requires_policy_decision": True,
        "recommended_command": f"git -C {record['source_repo']} worktree remove {candidate_path}",
        "runtime_root_boundary_ok": in_runtime_root,
        "recoverability": "run-cleanup-with-policy-decision-allow",
    }


def cleanup(worktree_id: str, runtime_root: Path | None = None, policy_decision: str = "") -> dict:
    if policy_decision != "allow":
        return {"status": "blocked", "error_code": "policy_decision_required", "message": "worktree cleanup requires --policy-decision allow", "recoverability": "request-policy-decision"}
    record = runtime_core.load_worktree(worktree_id, runtime_root)
    if not record:
        return {"status": "needs_user_decision", "error_code": "worktree_record_missing", "worktree_id": worktree_id, "message": "No worktree record found in runtime.sqlite", "recoverability": "inspect-runtime-or-cleanup-manually"}
    candidate_path = Path(record["worktree_path"]).resolve()
    root = runtime_core.resolve_runtime_root(runtime_root) / "worktrees"
    if root.resolve() not in candidate_path.parents:
        return {"status": "blocked", "error_code": "worktree_path_outside_runtime_root", "message": str(candidate_path), "recoverability": "manual-review-required"}
    remove = _run(["git", "worktree", "remove", str(candidate_path)], Path(record["source_repo"]))
    if remove.returncode != 0:
        return {"status": "FAIL", "error_code": "git_worktree_remove_failed", "message": remove.stderr.strip(), "recoverability": "inspect-worktree"}
    runtime_core.update_worktree_status(worktree_id, "removed", runtime_root)
    return {"status": "OK", "worktree_id": worktree_id, "removed_path": str(candidate_path)}
