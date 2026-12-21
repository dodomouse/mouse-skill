"""Fetch detached, pinned upstream sources outside the skill installation tree."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
HOME = Path(os.environ.get("MOUSE_MEDIA_HOME", "~/.local/share/mouse-skill/media")).expanduser().resolve()
LOCK = json.loads((ROOT / "media.lock.json").read_text(encoding="utf-8"))


def git(directory, *args):
    return subprocess.check_output(["git", "-C", directory, *args], text=True).strip()


def verify(repo, spec):
    if (repo.is_symlink() or not (repo / ".git").is_dir()
            or git(repo, "remote", "get-url", "origin") != spec["url"]
            or git(repo, "rev-parse", "HEAD") != spec["commit"]
            or git(repo, "status", "--porcelain", "--untracked-files=no")):
        raise SystemExit(f"Missing, modified or unexpected checkout: {repo}. Choose a clean MOUSE_MEDIA_HOME.")


def checkout(name, spec, install):
    target = HOME / name
    if install and not target.exists():
        with tempfile.TemporaryDirectory(dir=HOME) as tmp:
            repo = Path(tmp) / name
            repo.mkdir()
            git(repo, "init", "-q")
            git(repo, "remote", "add", "origin", spec["url"])
            git(repo, "fetch", "--no-tags", "--depth=1", "origin", spec["commit"])
            git(repo, "checkout", "--detach", spec["commit"])
            verify(repo, spec)
            repo.rename(target)
    verify(target, spec)
    print(name, spec["version"], spec["commit"], target)


def node_runtime(install):
    src = ROOT / "locks/media"
    target = HOME / "node"
    if install and not target.exists():
        with tempfile.TemporaryDirectory(dir=HOME) as tmp:
            build = Path(tmp) / "node"
            build.mkdir()
            for filename in ("package.json", "package-lock.json"):
                shutil.copyfile(src / filename, build / filename)
            subprocess.run([shutil.which("npm") or "npm", "ci", "--ignore-scripts",
                            "--no-fund", "--no-audit"], cwd=build, check=True)
            # npm ci skips upstream lifecycle scripts, including ffprobe's chmod.
            if os.name == "posix":
                for binary in build.glob("node_modules/@ffprobe-installer/*/ffprobe"):
                    binary.chmod(binary.stat().st_mode | 0o100)
            build.rename(target)
    for filename in ("package.json", "package-lock.json"):
        if not (target / filename).is_file() or (target / filename).read_bytes() != (src / filename).read_bytes():
            raise SystemExit(f"Missing or mismatched {target / filename}. Use a clean MOUSE_MEDIA_HOME.")
    for dep, version in json.loads((src / "package.json").read_text())["dependencies"].items():
        if json.loads((target / "node_modules" / dep / "package.json").read_text())["version"] != version:
            raise SystemExit(f"Unexpected version of {dep}")
    print("Video dependencies verified", target)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["setup", "verify"])
    parser.add_argument("--only", choices=["video", "voice"])
    args = parser.parse_args()
    install = args.action == "setup"
    if install:
        HOME.mkdir(exist_ok=True, parents=True)
    for name, spec in LOCK.items():
        if not args.only or args.only == ("voice" if name == "VoiceStudio" else "video"):
            checkout(name, spec, install)
    if args.only != "voice":
        node_runtime(install)


if __name__ == "__main__":
    main()
