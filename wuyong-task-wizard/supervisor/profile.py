"""Local project profile helpers for the single-machine Supervisor CLI."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .models import utc_now_iso


PROFILE_NAME_RE = re.compile(r"^[A-Za-z0-9_.-]+$")


class ProfileManager:
    """Read and write local project profiles under .wuyong/profiles."""

    def __init__(self, repo_root: Path):
        self.repo_root = repo_root.expanduser().resolve()
        self.profile_root = self.repo_root / ".wuyong" / "profiles"

    def init_profile(self, profile_name: str = "default", session_root: str | None = None) -> dict[str, Any]:
        name = self._validate_profile_name(profile_name)
        path = self._profile_path(name)
        now = utc_now_iso()
        existing: dict[str, Any] = {}
        if path.exists():
            try:
                existing = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                existing = {}
        data = {
            "schema_version": "1.0",
            "profile_name": name,
            "repo_root": str(self.repo_root),
            "session_root": session_root or ".wuyong/supervisor/sessions",
            "default_allowed_paths": ["."],
            "default_forbidden_paths": [
                ".git/**",
                ".wuyong/supervisor/**",
                "codex_context/**/*.json",
                "codex_context/**/*.log",
            ],
            "validation_commands": [["python", "-c", "print('supervisor validation pass')"]],
            "created_at": existing.get("created_at") or now,
            "updated_at": now,
            "local_only": True,
            "single_machine": True,
        }
        self.profile_root.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        return {"status": "initialized", "profile": data, "path": str(path)}

    def list_profiles(self) -> dict[str, Any]:
        profiles = []
        if self.profile_root.exists():
            for path in sorted(self.profile_root.glob("*.json")):
                try:
                    data = json.loads(path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    continue
                if isinstance(data, dict) and PROFILE_NAME_RE.match(str(data.get("profile_name") or "")):
                    profiles.append(
                        {
                            "profile_name": data.get("profile_name"),
                            "path": str(path),
                            "repo_root": data.get("repo_root"),
                            "session_root": data.get("session_root"),
                            "local_only": data.get("local_only", True),
                        }
                    )
        return {"profile_root": str(self.profile_root), "profiles": profiles, "profile_count": len(profiles)}

    def show_profile(self, profile_name: str = "default") -> dict[str, Any]:
        name = self._validate_profile_name(profile_name)
        path = self._profile_path(name)
        if not path.exists():
            raise LookupError("profile not found")
        data = json.loads(path.read_text(encoding="utf-8"))
        return {"profile": data, "path": str(path)}

    def _profile_path(self, profile_name: str) -> Path:
        path = self.profile_root / f"{profile_name}.json"
        try:
            path.resolve().relative_to(self.profile_root.resolve())
        except ValueError as exc:
            raise ValueError("invalid profile path") from exc
        return path

    def _validate_profile_name(self, profile_name: str) -> str:
        name = str(profile_name or "default")
        if name in {".", ".."} or "/" in name or "\\" in name or ".." in name:
            raise ValueError("invalid profile name")
        if not PROFILE_NAME_RE.match(name):
            raise ValueError("invalid profile name")
        return name
