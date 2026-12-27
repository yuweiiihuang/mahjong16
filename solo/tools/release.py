"""Keep the releases a static host serves, so that a page left open still finds its own files.

python solo/tools/release.py add [SITE LIVE]     put a built site beside the earlier ones
python solo/tools/release.py use NAME [LIVE]     make the home page open that release
python solo/tools/release.py list [LIVE]         oldest first; * marks the one in use

Every release sits in LIVE/site/r/NAME, where NAME comes from its contents. Upload LIVE/site after
`add` and again after `use`: a visitor can then never get a page whose files are not there yet.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
import shutil
import sys

SOLO = Path(__file__).resolve().parents[1]
KEEP = 5  # Releases besides the new one and the one in use. Each is about 5 MB and 120 files.


def digest(site: Path) -> str:
    """Name a site after the path and contents of every file."""
    total = hashlib.sha256()
    for path in sorted(p for p in site.rglob('*') if p.is_file()):
        data = path.read_bytes()
        total.update(f'{path.relative_to(site).as_posix()}\0{len(data)}\0'.encode() + data)
    return total.hexdigest()[:12]


def names(live: Path) -> list[str]:
    """Releases, oldest first."""
    listed = live / 'releases'
    return listed.read_text().split() if listed.exists() else []


def in_use(live: Path) -> str | None:
    """The release the home page opens."""
    index = live / 'site/index.html'
    if not index.exists():
        return None
    return next((n for n in names(live) if index.read_bytes() == page(live, n).read_bytes()), None)


def page(live: Path, name: str) -> Path:
    """The home page of a release, kept out of the folder that is served."""
    return live / 'pages' / f'{name}.html'


def add(site: Path, live: Path) -> str:
    """Copy a built site in and drop the oldest releases. The home page stays as it was."""
    html = (site / 'index.html').read_text('utf-8')
    if html.count('<head>') != 1:
        raise SystemExit('index.html needs one <head>.')
    # Name the copy, not the source, and move it in whole.
    copy = live / 'incoming'
    shutil.rmtree(copy, ignore_errors=True)
    shutil.copytree(site, copy)
    name = digest(copy)
    (copy / 'index.html').unlink()
    target = live / 'site/r' / name
    if target.exists():
        shutil.rmtree(copy)
    else:
        target.parent.mkdir(parents=True, exist_ok=True)
        copy.rename(target)
    page(live, name).parent.mkdir(parents=True, exist_ok=True)
    # Every address in the page and its scripts is relative, so this one line moves them all.
    page(live, name).write_text(html.replace('<head>', f'<head><base href="/r/{name}/">'), 'utf-8')
    shutil.copy(SOLO / 'cloudflare/_headers', live / 'site/_headers')
    order = [n for n in names(live) if n != name] + [name]
    current = in_use(live)
    old = [n for n in order[:-1] if n != current]
    dropped = old[:max(0, len(old) - KEEP)]
    (live / 'releases').write_text('\n'.join(n for n in order if n not in dropped) + '\n')
    for gone in dropped:
        shutil.rmtree(live / 'site/r' / gone, ignore_errors=True)
        page(live, gone).unlink(missing_ok=True)
    return name


def use(name: str, live: Path) -> None:
    """Point the home page at a release that is already here."""
    if name not in names(live):
        raise SystemExit(f'No release {name}. Here: {" ".join(names(live))}')
    shutil.copy(page(live, name), live / 'site/index.html')


if __name__ == '__main__':
    command, *rest = sys.argv[1:] or ['']
    default = SOLO / 'out/live'
    if command == 'add':
        built, folder = map(Path, rest or [SOLO / 'out/site', default])
        print(add(built, folder))
    elif command == 'use' and rest:
        use(rest[0], Path(rest[1]) if len(rest) > 1 else default)
    elif command == 'list':
        folder = Path(rest[0]) if rest else default
        for release in names(folder):
            print(release, '*' if release == in_use(folder) else '')
    else:
        sys.exit(__doc__)
