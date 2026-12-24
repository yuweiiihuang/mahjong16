"""Check a release tag against pyproject.toml and print its CHANGELOG.md section."""
from __future__ import annotations

import argparse
from pathlib import Path
import re
import tomllib


ROOT = Path(__file__).resolve().parents[1]
# Players and hosts need these three answers before every upgrade.
REQUIRED = ("規則", "舊局續打", "退回上一版")


def project_version(root: Path = ROOT) -> str:
    """Return the version from pyproject.toml, the only place it is maintained."""
    return tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]


def release_notes(tag: str, root: Path = ROOT) -> str:
    """Return the changelog section for tag, rejecting a wrong version or missing answers."""
    version = project_version(root)
    if tag != f"v{version}":
        raise ValueError(f"Tag {tag} does not match version {version} in pyproject.toml")
    changelog = (root / "CHANGELOG.md").read_text(encoding="utf-8")
    sections = re.split(r"^## +(.+)$", changelog, flags=re.MULTILINE)
    notes = dict(zip((title.strip() for title in sections[1::2]), sections[2::2])).get(tag)
    if notes is None:
        raise ValueError(f"CHANGELOG.md has no '## {tag}' section")
    missing = [name for name in REQUIRED
               if not re.search(rf"^- \*\*{name}\*\*：[^\S\n]*\S", notes, flags=re.MULTILINE)]
    if missing:
        raise ValueError(f"The {tag} changelog does not answer: {'、'.join(missing)}")
    return notes.strip() + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("tag", nargs="?", help="Release tag, such as v0.2.0")
    group.add_argument("--version", action="store_true", help="Only print the project version")
    args = parser.parse_args()
    try:
        print(project_version() if args.version else release_notes(args.tag), end="")
    except ValueError as error:
        parser.exit(1, f"{error}\n")
