"""A release must name one version, answer the upgrade questions and ship no private files."""

import io
import tarfile

import pytest

from scripts.check_image import blob_id, problems
from scripts.release_notes import release_notes


SECTION = """## v1.2.0

- **規則**：沒變。
- **舊局續打**：可以。
- **退回上一版**：可以。

修正內容。

## v1.1.0

舊版內容。
"""


def project(tmp_path, changelog=SECTION, version="1.2.0"):
    (tmp_path / "pyproject.toml").write_text(f'[project]\nversion = "{version}"\n')
    (tmp_path / "CHANGELOG.md").write_text("# 變更紀錄\n\n" + changelog, encoding="utf-8")
    return tmp_path


def test_notes_contain_only_the_tagged_version(tmp_path):
    notes = release_notes("v1.2.0", project(tmp_path))
    assert "修正內容" in notes and "舊版內容" not in notes


@pytest.mark.parametrize("tag", ["v1.1.0", "1.2.0", "v1.2.0-test"])
def test_tag_must_match_the_project_version(tmp_path, tag):
    with pytest.raises(ValueError, match="does not match version 1.2.0"):
        release_notes(tag, project(tmp_path))


def test_version_without_a_changelog_section_is_rejected(tmp_path):
    with pytest.raises(ValueError, match="no '## v1.3.0' section"):
        release_notes("v1.3.0", project(tmp_path, version="1.3.0"))


@pytest.mark.parametrize("name", ["規則", "舊局續打", "退回上一版"])
def test_every_upgrade_question_needs_an_answer(tmp_path, name):
    lines = [f"- **{name}**：" if line.startswith(f"- **{name}**") else line
             for line in SECTION.splitlines()]
    with pytest.raises(ValueError, match=name):
        release_notes("v1.2.0", project(tmp_path, "\n".join(lines)))


def filesystem(files):
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w") as archive:
        for path, content in files.items():
            info = tarfile.TarInfo(path)
            info.size = len(content)
            archive.addfile(info, io.BytesIO(content))
    stream.seek(0)
    return stream


APP = {"app/app/web.py": b"table", "app/.venv/lib/rich.py": b"dependency", "etc/passwd": b"base"}
TRACKED = {"app/web.py": blob_id(b"table")}
MEOWCATS = {f"opt/meowcats/{name}": b"" for name in
            ("bridge", "LICENSE", "source.tar.gz", "entrypoint.sh", "runtime/config.ini")}


def test_image_with_only_tracked_files_passes():
    assert problems(filesystem(APP), TRACKED) == []
    assert problems(filesystem(APP | MEOWCATS), TRACKED, advanced=True) == []


@pytest.mark.parametrize("path", [
    "app/app/notes.txt", "app/data/hands.sqlite3", "var/lib/mahjong16/hands.sqlite3",
    "run/secrets/access_password", "app/.venv/stage.env", "srv/.env", "opt/private/key.txt",
])
def test_untracked_or_private_file_is_reported(path):
    found = problems(filesystem(APP | {path: b"private"}), TRACKED)
    assert len(found) == 1 and path in found[0]


def test_modified_tracked_file_is_reported():
    assert problems(filesystem(APP | {"app/app/web.py": b"changed"}), TRACKED) == [
        "not the tracked file: /app/app/web.py"]


def test_advanced_image_must_ship_license_and_source():
    del (files := APP | MEOWCATS)["opt/meowcats/source.tar.gz"]
    assert "MeowCaTS" in problems(filesystem(files), TRACKED, advanced=True)[0]
    assert "MeowCaTS" in problems(filesystem(APP | MEOWCATS), TRACKED)[0]
