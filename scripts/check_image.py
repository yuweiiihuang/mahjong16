"""Check that a table image holds only tracked repository files and no private data.

Private settings, accounts and hand records are never tracked, so /app has to match Git exactly.
"""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import re
import subprocess
import tarfile
from typing import IO


ROOT = Path(__file__).resolve().parents[1]
# The host mounts records and secrets here when it starts the container.
EMPTY = ("home/", "run/secrets/", "tmp/", "var/lib/mahjong16/")
PRIVATE = re.compile(r"(^|/)\.env[^/]*$|\.sqlite3?(-\w+)?$|(^|/)(stage|pocket|gateway)\.env$")
MEOWCATS = {"bridge", "LICENSE", "source.tar.gz", "entrypoint.sh"}


def tracked_files(root: Path = ROOT) -> dict[str, str]:
    """Map every tracked path to its Git blob ID."""
    listing = subprocess.check_output(["git", "-C", str(root), "ls-files", "-sz"], text=True)
    entries = (entry.split("\t", 1) for entry in listing.split("\0") if entry)
    return {path: meta.split()[1] for meta, path in entries}


def blob_id(content: bytes) -> str:
    """Hash content the way Git does."""
    return hashlib.sha1(b"blob %d\0" % len(content) + content).hexdigest()


def problems(filesystem: IO[bytes], tracked: dict[str, str], advanced: bool = False) -> list[str]:
    """List every unexpected file in an exported container filesystem."""
    found, app_files, meowcats = [], 0, set()
    with tarfile.open(fileobj=filesystem, mode="r|") as archive:
        for member in archive:
            path = member.name.removeprefix("./")
            if member.isdir():
                continue
            if path.startswith(EMPTY) or PRIVATE.search(path):
                found.append(f"private data location: /{path}")
            elif path.startswith("app/") and not path.startswith("app/.venv/"):
                app_files += 1
                source = path.removeprefix("app/")
                content = archive.extractfile(member).read() if member.isfile() else b""
                if tracked.get(source) != blob_id(content):
                    found.append(f"not the tracked file: /{path}")
            elif path.startswith("opt/"):
                name = path.removeprefix("opt/meowcats/")
                if name in MEOWCATS:
                    meowcats.add(name)
                elif not name.startswith("runtime/"):
                    found.append(f"unexpected file: /{path}")
    if not app_files:
        found.append("no application files in /app")
    if meowcats != (MEOWCATS if advanced else set()):
        # LGPL-2.1 requires the license and matching source to ship with the binary.
        found.append(f"unexpected MeowCaTS contents: {sorted(meowcats)}")
    return found


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image")
    parser.add_argument("--advanced", action="store_true", help="Expect the MeowCaTS files")
    args = parser.parse_args()
    container = subprocess.check_output(["docker", "create", args.image], text=True).strip()
    try:
        with subprocess.Popen(["docker", "export", container], stdout=subprocess.PIPE) as export:
            found = problems(export.stdout, tracked_files(), args.advanced)
        if export.returncode:
            raise SystemExit("docker export failed")
    finally:
        subprocess.run(["docker", "rm", container], check=True, stdout=subprocess.DEVNULL)
    if found:
        raise SystemExit("\n".join(found))
    print(f"{args.image} holds only tracked files.")


if __name__ == "__main__":
    main()
