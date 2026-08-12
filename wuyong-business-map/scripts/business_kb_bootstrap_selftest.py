#!/usr/bin/env python3
from __future__ import annotations

import importlib.util
import tempfile
from pathlib import Path


SCRIPT = Path(__file__).with_name("business_kb_bootstrap.py")
SPEC = importlib.util.spec_from_file_location("business_kb_bootstrap", SCRIPT)
assert SPEC and SPEC.loader
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def _repository(parent: Path, name: str = "project") -> Path:
    root = parent / name
    root.mkdir()
    (root / ".git").mkdir()
    return root


def main() -> int:
    symlink_case = "SKIP(platform privilege unavailable)"
    with tempfile.TemporaryDirectory(prefix="business-kb-bootstrap-") as temporary:
        # macOS exposes /var as a system symlink to /private/var. Resolve the
        # harness root so the boundary test exercises project links, not that
        # platform alias.
        parent = Path(temporary).resolve()
        repository = _repository(parent)

        first = MODULE.bootstrap_business_kb(repository)
        assert first["status"] == "pass"
        assert first["selection_reason"] == "project-default"
        assert "requires_user_confirmation" not in first
        assert first["user_interactions"] == 0
        assert len(MODULE.BOOTSTRAP_FILES) == 14
        assert sorted(first["created"]) == sorted(MODULE.BOOTSTRAP_FILES)
        default_root = repository / ".business-map"
        for relative_path in MODULE.BOOTSTRAP_FILES:
            assert (default_root / relative_path).is_file(), relative_path

        readme = default_root / "README.md"
        readme.write_text("# User-owned narrative\n", encoding="utf-8")
        second = MODULE.bootstrap_business_kb(repository)
        assert second["selection_reason"] == "single-existing-config"
        assert "README.md" in second["existing_preserved"]
        assert readme.read_text(encoding="utf-8") == "# User-owned narrative\n"

        ambiguous_repository = _repository(parent, "ambiguous")
        for name in ("kb-one", "kb-two"):
            candidate = ambiguous_repository / name
            candidate.mkdir()
            (candidate / "kb-config.yml").write_text("target_kb:\n  root: .\n", encoding="utf-8")
        try:
            MODULE.resolve_target_root(ambiguous_repository)
        except MODULE.BootstrapAmbiguityError:
            pass
        else:
            raise AssertionError("equally credible roots must remain a genuine ambiguity")

        external = parent / "external-kb"
        try:
            MODULE.resolve_target_root(repository, external)
        except MODULE.BootstrapBoundaryError:
            pass
        else:
            raise AssertionError("unspecified repository-external root must remain blocked")
        external_result = MODULE.bootstrap_business_kb(
            repository,
            external,
            external_root_specified_by_user=True,
        )
        assert external_result["status"] == "pass"
        assert (external / "kb-config.yml").is_file()

        no_touch_repository = _repository(parent, "no-touch")
        try:
            MODULE.bootstrap_business_kb(
                no_touch_repository,
                no_touch_paths=[Path(".business-map")],
            )
        except MODULE.BootstrapBoundaryError as exc:
            assert "no_touch" in str(exc)
        else:
            raise AssertionError("no_touch Business Map root must remain blocked")
        assert not (no_touch_repository / ".business-map").exists()

        rollback_repository = _repository(parent, "rollback")
        original_atomic_create = MODULE._atomic_create
        call_count = 0

        def fail_after_four(path, content, validate):
            nonlocal call_count
            call_count += 1
            if call_count == 5:
                raise OSError("injected bootstrap failure")
            return original_atomic_create(path, content, validate)

        MODULE._atomic_create = fail_after_four
        try:
            try:
                MODULE.bootstrap_business_kb(rollback_repository)
            except OSError as exc:
                assert "injected bootstrap failure" in str(exc)
            else:
                raise AssertionError("injected bootstrap failure must propagate")
        finally:
            MODULE._atomic_create = original_atomic_create
        rollback_root = rollback_repository / ".business-map"
        assert not any((rollback_root / relative).exists() for relative in MODULE.BOOTSTRAP_FILES)

        escape_repository = _repository(parent, "escape")
        escape_root = parent / "escape-target"
        escape_root.mkdir()
        try:
            (escape_repository / ".business-map").symlink_to(
                escape_root,
                target_is_directory=True,
            )
        except OSError:
            pass
        else:
            try:
                MODULE.bootstrap_business_kb(escape_repository)
            except MODULE.BootstrapBoundaryError:
                pass
            else:
                raise AssertionError("symlinked Business Map root escaped the repository")
            assert not (escape_root / "kb-config.yml").exists()
            symlink_case = "PASS"

    print(f"Business KB bootstrap selftest: PASS (14 artifacts + rollback + 5 boundaries; symlink={symlink_case})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
