from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable


VERSION_REGISTRY = "wuyong-skill-versions.md"
CAPABILITY_FILENAME = "skill.capability.json"


def read_text(path: Path, *, root: Path | None = None, encoding: str = "utf-8-sig") -> str:
    try:
        text = path.read_text(encoding=encoding)
    except UnicodeDecodeError:
        fallback = read_tracked_text(path, root or path.parent)
        if fallback is not None:
            return fallback
        raise
    if "\x00" in text:
        fallback = read_tracked_text(path, root or path.parent)
        if fallback is not None:
            return fallback
    return text


def read_tracked_text(path: Path, root: Path) -> str | None:
    try:
        rel_path = path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return None
    for ref in (f":{rel_path}", f"HEAD:{rel_path}"):
        content = subprocess.run(
            ["git", "show", ref],
            cwd=root,
            text=True,
            encoding="utf-8",
            errors="strict",
            capture_output=True,
            check=False,
        )
        if content.returncode == 0:
            return content.stdout
    return None


def extract_fenced_json_document(text: str, source_name: str = "document") -> str:
    match = re.search(r"```json\s*(\{.*?\})\s*```", text, flags=re.DOTALL)
    if not match:
        raise ValueError(f"{source_name} does not contain a fenced JSON registry")
    return match.group(1)


def load_version_registry_document(root: Path, registry_path: str | Path = VERSION_REGISTRY) -> dict[str, Any]:
    path = root / registry_path
    return json.loads(extract_fenced_json_document(read_text(path, root=root), Path(registry_path).name))


@dataclass(frozen=True)
class SkillRecord:
    name: str
    path: str
    version: str
    description: str = ""

    @classmethod
    def from_mapping(cls, item: dict[str, Any]) -> "SkillRecord":
        return cls(
            name=str(item.get("name") or ""),
            path=str(item.get("path") or ""),
            version=str(item.get("version") or ""),
            description=str(item.get("description") or ""),
        )


class SkillRegistry:
    """Read-only query layer over repo-managed discoverable skill metadata."""

    def __init__(self, root: Path, document: dict[str, Any]):
        self.root = root
        self.document = document
        skills = document.get("skills", [])
        if not isinstance(skills, list):
            raise ValueError("registry.skills must be a list")
        self._entries = [dict(item) for item in skills if isinstance(item, dict)]
        self.records = [SkillRecord.from_mapping(item) for item in self._entries]
        self._by_name = {record.name: record for record in self.records if record.name}

    @classmethod
    def load(cls, root: Path) -> "SkillRegistry":
        return cls(root.resolve(), load_version_registry_document(root.resolve()))

    def __iter__(self) -> Iterable[SkillRecord]:
        return iter(self.records)

    def get(self, name: str) -> SkillRecord | None:
        return self._by_name.get(name)

    def entries(self) -> list[dict[str, Any]]:
        return [dict(item) for item in self._entries]

    def entry_map(self) -> dict[str, dict[str, Any]]:
        return {str(item["name"]): dict(item) for item in self._entries if item.get("name")}

    def names(self) -> list[str]:
        return [record.name for record in self.records if record.name]

    def paths(self) -> list[str]:
        return [record.path for record in self.records if record.path]

    def skill_dir(self, record_or_name: SkillRecord | str) -> Path:
        record = record_or_name if isinstance(record_or_name, SkillRecord) else self.get(record_or_name)
        if record is None:
            raise KeyError(f"unknown skill: {record_or_name}")
        return self.root / record.path

    def version_at(self, record_or_name: SkillRecord | str | Path) -> str:
        skill_path = record_or_name if isinstance(record_or_name, Path) else self.skill_dir(record_or_name)
        version_file = skill_path / "VERSION"
        if not version_file.exists():
            return "MISSING"
        return read_text(version_file, root=self.root).strip() or "MISSING"

    def capability_path(self, record_or_name: SkillRecord | str) -> Path:
        return self.skill_dir(record_or_name) / CAPABILITY_FILENAME

    def capability(self, record_or_name: SkillRecord | str) -> dict[str, Any] | None:
        path = self.capability_path(record_or_name)
        if not path.exists():
            return None
        return json.loads(read_text(path, root=self.root))

    def iter_capabilities(self) -> Iterable[tuple[SkillRecord, Path, dict[str, Any] | None]]:
        for record in self.records:
            path = self.capability_path(record)
            yield record, path, self.capability(record) if path.exists() else None

    def source_files(self, record: SkillRecord) -> list[Path]:
        skill_path = self.root / record.path
        filenames = ("SKILL.md", "VERSION", CAPABILITY_FILENAME, "README.md")
        return [skill_path / filename for filename in filenames if (skill_path / filename).exists()]
