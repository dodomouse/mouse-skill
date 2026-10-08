#!/usr/bin/env python3
"""Remove explicitly selected Wuyong installations without following links."""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
from typing import Any

import provider_manager as manager

ROOT = Path(__file__).resolve().parents[1]
LEGACY_ARCHIFY_COMMIT = "98648ce928d2bda5516ec85b699e0b1ae8530885"
LEGACY_ARCHIFY_VERSIONS = {
    LEGACY_ARCHIFY_COMMIT: "2.15.0",
    "2ab3cae7ac2c2a55d7386ca789d03c4fcd31816c": "3.0.1",
}


def _absolute(value: str | Path) -> Path:
    return Path(os.path.abspath(Path(value).expanduser()))


def _exists(path: Path) -> bool:
    return os.path.lexists(path)


def _same_location(first: Path, second: Path) -> bool:
    return first == second or (_exists(first) and _exists(second) and first.samefile(second))


def _append_root(roots: list[Path], path: Path) -> None:
    _protect_root(path)
    if not any(_same_location(path, existing) for existing in roots):
        roots.append(path)


def _plain_ancestry(path: Path) -> None:
    manager._assert_plain_existing_ancestry(path, "卸载路径")


def _protect_root(path: Path) -> None:
    forbidden = {ROOT, Path(path.anchor), _absolute(Path.home())}
    for name in ("HOME", "USERPROFILE", "CODEX_HOME"):
        if os.environ.get(name):
            forbidden.add(_absolute(os.environ[name]))
    forbidden.update(ROOT.parents)
    same_entity = False
    if _exists(path):
        for protected in forbidden:
            if _exists(protected) and path.samefile(protected):
                same_entity = True
                break
    if path in forbidden or same_entity:
        raise ValueError(f"禁止将源码根、磁盘根或用户主目录作为卸载根：{path}")
    _plain_ancestry(path)
    if _exists(path) and not path.is_dir():
        raise ValueError(f"卸载根不是直接目录：{path}")
    if _exists(path / ".git") or _exists(path / "wuyong-skill-versions.md"):
        raise ValueError(f"源码仓库不能作为卸载根：{path}")


def selected_roots(scope: str, target_root: str | None) -> list[Path]:
    if scope == "all" and target_root:
        raise ValueError("--scope all 不能与 --target-root 同时使用")
    scopes = ("user", "codex-home") if scope == "all" else (scope,)
    roots: list[Path] = []
    for item in scopes:
        path = manager._resolve_target_root(item, target_root)
        if path is not None:
            _append_root(roots, path)
    if scope == "all":
        home = os.environ.get("USERPROFILE") or os.environ.get("HOME")
        if not home:
            raise ValueError("枚举全部安装需要明确用户主目录")
        for path in (_absolute(Path(home) / ".agents/skills"), _absolute(Path(home) / ".codex/skills")):
            _append_root(roots, path)
    return roots


def _json(path: Path) -> dict[str, Any]:
    _plain_ancestry(path)
    if not path.is_file() or path.stat().st_size > 16 * 1024 * 1024:
        raise ValueError(f"归属记录缺失或大小异常：{path}")
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError(f"归属记录不是对象：{path}")
    return value


def _load_module(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ValueError(f"现有身份检查入口不可用：{path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _validate_legacy_archify(managed: Path) -> None:
    manifest = managed / "archify.upstream.json"
    record = _json(manifest)
    upstream = record.get("upstream")
    commit = upstream.get("commit") if isinstance(upstream, dict) else None
    if not isinstance(commit, str) or commit not in LEGACY_ARCHIFY_VERSIONS:
        raise ValueError("旧 Archify 不属于已知固定源码版本")
    package = record.get("package")
    if not isinstance(package, dict) or package.get("version") != LEGACY_ARCHIFY_VERSIONS[commit]:
        raise ValueError("旧 Archify 版本与固定源码提交不符")
    validator = _load_module(
        "_wuyong_uninstall_archify",
        ROOT / "wuyong-task-wizard/internal-modules/wuyong-diagram-designer/scripts/bundled_archify_entrypoint.py",
    )
    try:
        validator.validate_candidate(managed / "archify", manifest, {
            "kind": "installed_companion", "path": ".wuyong-third-party/archify",
            "manifest": ".wuyong-third-party/archify.upstream.json",
            "package_subdirectory": "archify", "required_upstream": "tt-a1i/archify",
            "supported_version": ">=2.15.0,<3.0.2",
        })
    except validator.BundledArchifyError as exc:
        raise ValueError(f"旧 Archify 载荷核对失败：{exc}") from exc


def _rolled_back_transaction(managed: Path, transaction: Path) -> set[str]:
    journal = _json(transaction / manager.TRANSACTION_MARKER)
    transaction_id = str(journal.get("transaction_id") or "")
    if not re.fullmatch(r"[0-9a-f]{32}", transaction_id):
        raise ValueError("遗留事务没有固定身份")
    if transaction.name != f".transaction-{transaction_id[:12]}":
        raise ValueError("遗留事务目录与身份不符")
    if (journal.get("schema_version") != "wuyong-provider-install-transaction/v1"
            or _absolute(str(journal.get("target_root") or "")) != managed.parent
            or _absolute(str(journal.get("transaction_root") or "")) != transaction):
        raise ValueError("遗留事务归属路径不符")
    receipt_name = f"provider-install-failure-{transaction_id}.json"
    receipt = _json(managed / receipt_name)
    if (receipt.get("status") != "rolled-back" or receipt.get("rollback_problems") != []
            or receipt.get("installation_id") != transaction_id
            or _absolute(str(receipt.get("target_root") or "")) != managed.parent):
        raise ValueError("遗留事务未有完成回退的原始记录；保留现场")
    owner_pid = journal.get("owner_pid")
    owner_identity = journal.get("owner_process_start_identity")
    if (type(owner_pid) is not int or owner_pid <= 0
            or not isinstance(owner_identity, str) or not owner_identity.strip()):
        raise ValueError("遗留事务缺少有效的所属进程及启动身份；保留现场")
    status, observed = manager._inspect_process_start_identity(owner_pid)
    if (status not in {"absent", "present"}
            or (status == "present" and (not isinstance(observed, str) or not observed.strip()
                                         or observed == owner_identity))):
        raise ValueError("遗留事务所属进程尚未结束或无法核对")
    return {transaction.name, receipt_name}


def _validate_managed(managed: Path) -> str:
    _plain_ancestry(managed)
    if not managed.is_dir():
        raise ValueError("私有 Provider 根不是直接目录")
    if _exists(managed / manager.INSTALL_LOCK):
        raise ValueError("存在 Provider 安装锁；保留现场，不执行恢复")
    allowed: set[str] = set()
    if _exists(managed / manager.RUNTIME_MANIFEST):
        runtime = _json(managed / manager.RUNTIME_MANIFEST)
        receipt = _json(managed / manager.INSTALL_RECEIPT)
        if (runtime.get("schema_version") != "wuyong-provider-runtime/v1"
                or receipt.get("schema_version") != "wuyong-provider-install-receipt/v1"
                or receipt.get("status") != "success"
                or not runtime.get("installation_id")
                or runtime.get("installation_id") != receipt.get("installation_id")
                or runtime.get("providers") != receipt.get("providers")):
            raise ValueError("Provider 安装回执与运行清单身份不符")
        rows = runtime.get("providers")
        if (not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows)
                or [r.get("id") for r in rows] != list(manager.PROVIDER_IDS)):
            raise ValueError("Provider 集合不完整或重复")
        allowed.update({manager.RUNTIME_MANIFEST, manager.INSTALL_RECEIPT, "metadata",
                        manager.LEGACY_INSTALL_RECEIPT, manager.PREVIOUS_INSTALL})
        cleanup = receipt.get("transaction_cleanup", {})
        if not isinstance(cleanup, dict):
            raise ValueError("Provider 清理记录不是对象")
        for key in ("durable_intent", "durable_result", "durable_warning"):
            if key in cleanup:
                value = cleanup[key]
                if key == "durable_warning" and value is None:
                    continue
                if not isinstance(value, str) or not value.strip():
                    raise ValueError(f"Provider 清理记录路径不是非空字符串：{key}")
                path = _absolute(value)
                if path.parent != managed:
                    raise ValueError("Provider 清理记录路径越界")
                allowed.add(path.name)
        aggregates: dict[Path, set[str]] = {}
        for row in rows:
            target = _absolute(str(row.get("runtime_root") or ""))
            relative = target.relative_to(managed)
            if not manager._is_canonical_provider_relative((manager.MANAGED_DIRECTORY, *relative.parts), row["id"]):
                raise ValueError("Provider 载荷不在既有规范目录")
            if not target.is_dir() or manager._is_indirect(target):
                raise ValueError("Provider 载荷缺失或不是直接目录")
            manager._assert_replaceable_provider_target(managed.parent, row["id"], target)
            allowed.add(relative.parts[0])
            for depth in range(1, len(relative.parts)):
                parent = managed.joinpath(*relative.parts[:depth])
                aggregates.setdefault(parent, set()).add(relative.parts[depth])
        for parent, names in aggregates.items():
            _plain_ancestry(parent)
            if {child.name for child in parent.iterdir()} != names:
                raise ValueError(f"Provider 聚合目录包含未登记子项或缺少载荷，全部保留：{parent}")
        metadata = managed / "metadata"
        _plain_ancestry(metadata)
        expected_metadata = {manager.CATALOG_PATH.name, manager.LOCK_PATH.name, manager.COMPATIBILITY_PATH.name}
        if not metadata.is_dir() or {child.name for child in metadata.iterdir()} != expected_metadata:
            raise ValueError("Provider 元数据目录不符合三份固定记录范围，全部保留")
        for name in expected_metadata:
            _json(metadata / name)
        reason = "四个 Provider 的安装回执与实际私有载荷身份已核对"
    elif _exists(managed / "archify") or _exists(managed / "archify.upstream.json"):
        _validate_legacy_archify(managed)
        allowed.update({"archify", "archify.upstream.json"})
        reason = "旧 Archify 固定源码记录与完整载荷已核对"
    else:
        raise ValueError("私有目录缺少可确认的现代 Provider 或旧 Archify 归属")
    for path in managed.iterdir():
        if path.name.startswith(".transaction-"):
            allowed.update(_rolled_back_transaction(managed, path))
    unknown = {path.name for path in managed.iterdir()} - allowed
    if unknown:
        raise ValueError(f"私有目录存在未确认内容，全部保留：{sorted(unknown)}")
    return reason


def _validate_cli(path: Path) -> str:
    trust = manager._legacy_adapters._PROVIDER_TRUST
    receipt = path / ".wuyong-provider.json"
    trust.validate_cli_provider_receipt(receipt, expected_root=path)
    return "CLI-Anything 固定来源回执与实际文件已核对"


def _validate_ralph(path: Path, codex_home: Path) -> str:
    adapter = manager._legacy_adapters
    expected, _python, executable, receipt_path = adapter._ralph_environment_paths(
        codex_home, "windows" if os.name == "nt" else "posix")
    if path != expected:
        raise ValueError("Ralph 不在固定版本私有环境")
    receipt = _json(receipt_path)
    if (receipt.get("schema_version") != "1.0"
            or receipt.get("provider_id") != "ralph-loop"
            or receipt.get("distribution") != adapter.TRUSTED_RALPH_DISTRIBUTION
            or receipt.get("version") != adapter.TRUSTED_RALPH_VERSION
            or receipt.get("locked_wheel_closure_sha256") != adapter._locked_wheel_closure_sha256()
            or _absolute(str(receipt.get("environment_root") or "")) != path
            or receipt.get("ralph_sha256") != adapter._sha256_file(executable)):
        raise ValueError("Ralph 私有环境回执不符")
    return "Ralph 固定版本私有环境与回执相符"


def _candidate(path: Path, component: str, reason: str) -> dict[str, Any]:
    _plain_ancestry(path.parent)
    if manager._is_indirect(path):
        if component != "skill":
            raise ValueError("私有软件路径不可为链接或重解析点")
        metadata = path.lstat()
        return {"path": str(path), "component": component, "status": "planned",
                "reason": reason, "kind": "link", "identity": [metadata.st_dev, metadata.st_ino],
                "link_target": os.readlink(path),
                "directory_link": bool(getattr(metadata, "st_file_attributes", 0) & 0x10)}
    return {"path": str(path), "component": component, "status": "planned",
            "reason": reason, "kind": "directory", "manifest": manager._tree_cleanup_identity(path)}


def _add(rows: list[dict[str, Any]], path: Path, component: str, validator: Any) -> None:
    if not _exists(path):
        return
    try:
        rows.append(_candidate(path, component, validator()))
    except (OSError, ValueError, manager.ProviderError) as exc:
        rows.append({"path": str(path), "component": component, "status": "blocked", "reason": str(exc)})


def _skill_reason(path: Path) -> str:
    if manager._is_indirect(path):
        return "仅移除用户明确选定的 wuyong 技能链接本身"
    if not path.is_dir() or not (path / "SKILL.md").is_file():
        raise ValueError("同名路径不是含 SKILL.md 的直接技能目录；保留")
    if (path / "SKILL.md").is_symlink():
        raise ValueError("技能声明是间接路径；保留")
    return "用户明确授权的 wuyong 前缀技能目录，包含 SKILL.md"


def build_plan(scope: str, target_root: str | None) -> dict[str, Any]:
    roots = selected_roots(scope, target_root)
    rows: list[dict[str, Any]] = []
    for root in roots:
        if not root.exists():
            rows.append({"path": str(root), "component": "skills-root", "status": "missing", "reason": "安装根不存在，无需卸载"})
            continue
        for path in sorted(root.iterdir()):
            if path.name.startswith("wuyong-"):
                _add(rows, path, "skill", lambda p=path: _skill_reason(p))
        managed = root / manager.MANAGED_DIRECTORY
        _add(rows, managed, "managed-providers", lambda p=managed: _validate_managed(p))
    # Legacy dependencies have a separate canonical root, never a PATH-derived root.
    shared_reason = ""
    if roots and not target_root:
        try:
            for other_root in selected_roots("all", None):
                if any(_same_location(other_root, selected) for selected in roots):
                    continue
                if other_root.exists() and any(p.name.startswith("wuyong-") for p in other_root.iterdir()):
                    shared_reason = f"未选中技能根仍可能使用共享依赖，保留：{other_root}"
                    break
        except (OSError, ValueError, manager.ProviderError):
            shared_reason = "未选中技能根无法安全核对，共享依赖保留"
    codex_roots = [manager._resolve_target_root("codex-home", None)]
    if scope == "all":
        home = os.environ.get("USERPROFILE") or os.environ.get("HOME")
        default_codex = _absolute(Path(home) / ".codex/skills")
        if not any(p is not None and _same_location(default_codex, p) for p in codex_roots):
            codex_roots.append(default_codex)
    for codex_root in codex_roots if roots and not target_root else []:
        if codex_root is None:
            continue
        _protect_root(codex_root)
        cli = codex_root / "cli-anything"
        if _exists(cli) and shared_reason:
            rows.append({"path": str(cli), "component": "cli-anything", "status": "retained", "reason": shared_reason})
        elif _exists(cli) and not _exists(cli / ".wuyong-provider.json"):
            rows.append({"path": str(cli), "component": "cli-anything", "status": "retained",
                         "reason": "独立 CLI-Anything 没有本工程归属回执；保留整个目录"})
        else:
            _add(rows, cli, "cli-anything", lambda: _validate_cli(cli))
        codex_home = codex_root.parent
        ralph, *_ = manager._legacy_adapters._ralph_environment_paths(
            codex_home, "windows" if os.name == "nt" else "posix")
        if _exists(ralph) and shared_reason:
            rows.append({"path": str(ralph), "component": "ralph-loop", "status": "retained", "reason": shared_reason})
        else:
            _add(rows, ralph, "ralph-loop", lambda: _validate_ralph(ralph, codex_home))
    external = shutil.which("ralph")
    if external and roots:
        rows.append({"path": external, "component": "external-ralph", "status": "retained",
                     "reason": "PATH 中的外部 Ralph 不授予卸载归属；全局或 pipx 安装保留"})
    return {"schema_version": "wuyong-uninstall/v1", "scope": scope,
            "roots": [str(p) for p in roots], "items": rows,
            "guidance": "repo 范围不安装或卸载全局技能；请选择 user、codex-home 或显式根" if not roots else ""}


def _check_candidate(row: dict[str, Any]) -> None:
    path = Path(row["path"])
    _plain_ancestry(path.parent)
    if row["kind"] == "link":
        metadata = path.lstat()
        if (not manager._is_indirect(path) or [metadata.st_dev, metadata.st_ino] != row["identity"]
                or os.readlink(path) != row["link_target"]):
            raise ValueError("技能链接身份在删除前改变；保留")
    elif manager._tree_cleanup_identity(path) != row["manifest"]:
        raise ValueError("目录内容或文件身份在删除前改变；保留")


def execute_plan(plan: dict[str, Any], *, dry_run: bool = False) -> dict[str, Any]:
    rows = plan["items"]
    planned = [row for row in rows if row["status"] == "planned"]
    if not any(row["status"] == "blocked" for row in rows):
        # Recheck the entire batch before the first destructive operation.
        for row in planned:
            try:
                _check_candidate(row)
            except (OSError, ValueError, manager.ProviderError) as exc:
                row.update(status="blocked", reason=str(exc))
    if not dry_run and not any(row["status"] == "blocked" for row in rows):
        for row in planned:
            try:
                _check_candidate(row)
                path = Path(row["path"])
                if row["kind"] == "link":
                    # Both operations remove the directory entry, never its target.
                    path.rmdir() if os.name == "nt" and row["directory_link"] and not path.is_symlink() else path.unlink()
                else:
                    manager._remove_tree_exact_manifest(path, row["manifest"], "明确归属的卸载目录")
                row["status"] = "removed"
            except (OSError, ValueError, manager.ProviderError) as exc:
                row.update(status="blocked", reason=str(exc))
                break
    blocked = any(row["status"] == "blocked" for row in rows)
    if blocked:
        for row in rows:
            if row["status"] == "planned":
                row.update(status="retained", reason="其他目标核对或删除失败，本项保留")
    return {**{k: v for k, v in plan.items() if k != "items"}, "dry_run": dry_run,
            "status": "blocked" if blocked else "pass", "exit_code": 1 if blocked else 0,
            "items": [{k: v for k, v in row.items() if k not in {"manifest", "identity", "link_target", "directory_link"}} for row in rows]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="卸载明确归属的吴勇技能和私有依赖；保留其他技能、全局工具及共享缓存。")
    parser.add_argument("--scope", choices=("user", "codex-home", "repo", "all"), default="user")
    parser.add_argument("--target-root")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args(argv)
    try:
        report = execute_plan(build_plan(args.scope, args.target_root), dry_run=args.dry_run)
    except (OSError, ValueError, manager.ProviderError) as exc:
        report = {"status": "blocked", "exit_code": 1, "error": str(exc), "items": []}
    if args.format == "json":
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"卸载结果：{report['status']}")
        for row in report["items"]:
            print(f"{row['status']}: {row['path']} — {row['reason']}")
        if report.get("error") or report.get("guidance"):
            print(report.get("error") or report["guidance"])
    return report["exit_code"]


if __name__ == "__main__":
    raise SystemExit(main())
