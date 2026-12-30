"""tools/build.py on a small made-up repository."""
import hashlib
import zipfile
from pathlib import Path

import pytest

import build

CHANGELOG = """# Changelog

## [Unreleased]

## [1.2.3] - 2026-02-01

### Fixed

- Something, see [the docs](https://example.org).

## [1.2.2] - 2026-01-01

- Older.

[1.2.3]: https://example.org/v1.2.3
"""


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    (tmp_path / "LICENSE").write_text("licence", "utf-8")
    (tmp_path / "CHANGELOG.md").write_text(CHANGELOG, "utf-8")
    for app in build.APPS:
        folder = tmp_path / "apps" / "lua" / app
        folder.mkdir(parents=True)
        (folder / f"{app}.lua").write_text("-- app", "utf-8")
        (folder / "manifest.ini").write_text("[ABOUT]\nVERSION = 1.2.3\n[WINDOW_...]\nID = a\n[WINDOW_...]\nID = b\n", "utf-8")
    return tmp_path


def edit(path: Path, old: str, new: str) -> None:
    text = path.read_text("utf-8")
    assert old in text
    path.write_text(text.replace(old, new), "utf-8")


def test_files_and_layout(repo):
    names = [p.name for p in build.build(repo, "v1.2.3")]
    assert names == ["TrackCueDelta-1.2.3.zip", "TrackCueNotes-1.2.3.zip", "TrackCue-1.2.3.zip", "SHA256SUMS.txt", "RELEASE_NOTES.md"]
    delta, notes, both = (zipfile.ZipFile(repo / "dist" / n).namelist() for n in names[:3])
    assert delta == [f"apps/lua/TrackCueDelta/{f}" for f in ("LICENSE", "TrackCueDelta.lua", "manifest.ini")]
    assert both == delta + notes


def test_checksums(repo):
    build.build(repo)
    lines = (repo / "dist" / "SHA256SUMS.txt").read_text("utf-8").splitlines()
    assert len(lines) == 3
    for line in lines:
        digest, name = line.split("  ")
        assert digest == hashlib.sha256((repo / "dist" / name).read_bytes()).hexdigest()


def test_same_sources_same_zips(repo):
    first = [p.read_bytes() for p in build.build(repo)]
    for path in (repo / "apps").rglob("*.lua"):
        path.touch()
    assert [p.read_bytes() for p in build.build(repo)] == first


def dates(repo: Path) -> set:
    return {e.date_time for p in build.build(repo) if p.suffix == ".zip" for e in zipfile.ZipFile(p).infolist()}


def test_every_version_has_its_own_file_dates(repo):
    """Custom Shaders Patch keeps running the old code of an app whose files keep their dates."""
    first = dates(repo)
    assert first == {(2026, 2, 1, 1, 2, 6)}
    for app in build.APPS:
        edit(repo / "apps" / "lua" / app / "manifest.ini", "1.2.3", "1.2.4")
    edit(repo / "CHANGELOG.md", "## [1.2.3]", "## [1.2.4]")  # released on the same day
    assert dates(repo).isdisjoint(first)


def test_undated_entry_uses_the_time_of_the_build(repo):
    edit(repo / "CHANGELOG.md", "2026-02-01", "Unreleased")
    assert min(dates(repo))[0] >= 2026


def test_notes_are_the_entry_of_this_version_only(repo):
    build.build(repo)
    notes = (repo / "dist" / "RELEASE_NOTES.md").read_text("utf-8")
    assert notes == "### Fixed\n\n- Something, see [the docs](https://example.org).\n"


def test_zips_of_an_earlier_version_are_removed(repo):
    (repo / "dist").mkdir()
    (repo / "dist" / "TrackCue-1.2.2.zip").touch()
    build.build(repo)
    assert not (repo / "dist" / "TrackCue-1.2.2.zip").exists()


def test_undated_entry_builds_but_cannot_be_released(repo):
    edit(repo / "CHANGELOG.md", "2026-02-01", "Unreleased")
    build.build(repo)
    with pytest.raises(build.BuildError, match="date"):
        build.build(repo, "v1.2.3")


@pytest.mark.parametrize("tag", ["v1.2.4", "1.2.3", "v1.2.3-rc1", ""])
def test_wrong_tag(repo, tag):
    with pytest.raises(build.BuildError, match="tag"):
        build.build(repo, tag)


@pytest.mark.parametrize("version", ["1.2.4", ""])
def test_versions_that_differ(repo, version):
    edit(repo / "apps/lua/TrackCueNotes/manifest.ini", "1.2.3", version)
    with pytest.raises(build.BuildError, match="different versions"):
        build.build(repo)


def test_version_with_two_parts(repo):
    for app in build.APPS:
        edit(repo / "apps" / "lua" / app / "manifest.ini", "1.2.3", "1.2")
    with pytest.raises(build.BuildError, match="1.2.3"):
        build.build(repo)


def test_missing_or_empty_changelog_entry(repo):
    edit(repo / "CHANGELOG.md", "## [1.2.3]", "## [1.2.9]")
    with pytest.raises(build.BuildError, match="heading"):
        build.build(repo)
    (repo / "CHANGELOG.md").write_text("## [1.2.3] - 2026-02-01\n\n## [1.2.2] - 2026-01-01\n\n- Older.\n", "utf-8")
    with pytest.raises(build.BuildError, match="empty"):
        build.build(repo)


def test_stray_file_in_an_app(repo):
    (repo / "apps/lua/TrackCueDelta/best.csv").touch()
    with pytest.raises(build.BuildError, match="best.csv"):
        build.build(repo)
