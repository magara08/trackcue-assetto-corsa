"""Builds the release files into dist/: one zip per app, one with both, checksums and release notes.

    python tools/build.py                 check everything and build
    python tools/build.py --tag v1.0.0    the same, and insist that this is that release

Needs nothing but Python. Once the changelog entry has its date, the same sources always give byte-identical zips.
"""
from __future__ import annotations

import argparse
import configparser
import hashlib
import re
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APPS = ("TrackCueDelta", "TrackCueNotes")
BUNDLE = "TrackCue"
APP_FILES = {".lua", ".ini", ".png"}  # anything else in an app folder is probably there by accident


class BuildError(Exception):
    """Something has to be fixed before a release can be built."""


def read_version(root: Path) -> str:
    """The version shared by every manifest."""
    versions = {}
    for app in APPS:
        # window sections repeat the same name, hence strict=False
        manifest = configparser.ConfigParser(strict=False, interpolation=None, inline_comment_prefixes=(";",))
        manifest.read_string((root / "apps" / "lua" / app / "manifest.ini").read_text("utf-8"))
        versions[app] = manifest.get("ABOUT", "VERSION", fallback="missing")
    if len(set(versions.values())) != 1:
        raise BuildError("the manifests have different versions: " + ", ".join(f"{a} {v}" for a, v in versions.items()))
    version = versions[APPS[0]]
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise BuildError(f"VERSION in the manifests has to look like 1.2.3, not {version}")
    return version


def read_notes(changelog: str, version: str) -> tuple[str, str]:
    """Date (or "Unreleased") and text of one version in CHANGELOG.md."""
    heading = re.search(rf"^## \[{re.escape(version)}\] - (\d{{4}}-\d{{2}}-\d{{2}}|Unreleased)[ \t]*$", changelog, re.M)
    if not heading:
        raise BuildError(f'CHANGELOG.md needs the heading "## [{version}] - YYYY-MM-DD"')
    # the entry ends at the next version or at the link list that closes the file
    text = re.split(r"^(?:## |\[[^\]]+\]: )", changelog[heading.end():], maxsplit=1, flags=re.M)[0].strip()
    if not text:
        raise BuildError(f"the entry for {version} in CHANGELOG.md is empty")
    return heading[1], text


def app_files(root: Path, app: str) -> dict[str, bytes]:
    """Path inside the zip and content of every file of an app, licence included."""
    folder = root / "apps" / "lua" / app
    files = {f"apps/lua/{app}/LICENSE": (root / "LICENSE").read_bytes()}
    for path in folder.rglob("*"):
        if path.is_file():
            if path.suffix not in APP_FILES:
                raise BuildError(f"unexpected file in the app: {path.relative_to(root).as_posix()}")
            files[f"apps/lua/{app}/{path.relative_to(folder).as_posix()}"] = path.read_bytes()
    return files


def file_time(date: str, version: str) -> tuple[int, ...]:
    """Date given to the files in the zips. It has to change with every version: Custom Shaders Patch
    keeps the compiled code of an app and goes on using it while the dates of the files stay the same."""
    if date == "Unreleased":
        return time.localtime()[:6]
    major, minor, patch = map(int, version.split("."))
    return (*map(int, date.split("-")), major % 24, minor % 60, patch % 30 * 2)  # zips store even seconds only


def write_zip(target: Path, files: dict[str, bytes], when: tuple[int, ...]) -> None:
    # Stored, not compressed: compressors differ between Python builds, and these files are tiny
    with zipfile.ZipFile(target, "w", zipfile.ZIP_STORED) as archive:
        for name in sorted(files):
            entry = zipfile.ZipInfo(name, when)
            entry.create_system = 3  # otherwise it records the system it was built on
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, files[name])


def build(root: Path = ROOT, tag: str | None = None) -> list[Path]:
    """Checks the repository and writes the release files. Returns their paths."""
    version = read_version(root)
    if tag is not None and tag != f"v{version}":
        raise BuildError(f"the tag is {tag} but the manifests say {version}")
    date, notes = read_notes((root / "CHANGELOG.md").read_text("utf-8"), version)
    if tag is not None and date == "Unreleased":
        raise BuildError(f"give {version} a date in CHANGELOG.md before releasing it")
    apps = {app: app_files(root, app) for app in APPS}
    when = file_time(date, version)

    dist = root / "dist"
    dist.mkdir(exist_ok=True)
    for old in dist.glob(f"{BUNDLE}*.zip"):  # an earlier version must not slip into the release
        old.unlink()
    zips = [dist / f"{app}-{version}.zip" for app in APPS]
    for target, files in zip(zips, apps.values()):
        write_zip(target, files, when)
    zips.append(dist / f"{BUNDLE}-{version}.zip")
    write_zip(zips[-1], {name: data for files in apps.values() for name, data in files.items()}, when)

    sums = dist / "SHA256SUMS.txt"
    sums.write_text("".join(f"{hashlib.sha256(z.read_bytes()).hexdigest()}  {z.name}\n" for z in zips), "utf-8", newline="\n")
    release_notes = dist / "RELEASE_NOTES.md"
    release_notes.write_text(notes + "\n", "utf-8", newline="\n")
    return [*zips, sums, release_notes]


def main() -> int:
    parser = argparse.ArgumentParser(description="Builds the release files into dist/.")
    parser.add_argument("--tag", help="release tag, such as v1.0.0; it has to match the manifests and a dated changelog entry")
    try:
        paths = build(tag=parser.parse_args().tag)
    except (BuildError, OSError, configparser.Error) as error:
        print(f"build failed: {error}", file=sys.stderr)
        return 1
    for path in paths:
        print(f"{path.stat().st_size:>8}  {path.relative_to(ROOT).as_posix()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
