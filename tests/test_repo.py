"""Rules for the repository itself: consistent apps, clean text files, nothing that must not be published."""
import configparser
import hashlib
import os
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
APPS = ROOT / "apps" / "lua"
IGNORED = {"__pycache__", "dist", "venv"}  # and hidden folders other than .github
IMAGES = ("apps/lua/*/icon.png", "docs/images/*.png")
# Laps, tracks, game assets and archives have no place here
FORBIDDEN_TYPES = {".csv", ".ai", ".kn5", ".acd", ".ksanim", ".zip", ".7z", ".rar", ".exe", ".dll"}
FORBIDDEN_TEXT = {
    "user folder": re.compile(r"(?:\b[A-Za-z]:[\\/]+|/)(?:Users|home)[\\/]+\w", re.I),
    "path on somebody's PC": re.compile(r"\b[A-Za-z]:[\\/]+(?!Program Files)\w"),
    "email address": re.compile(r"\b[\w.+-]*\w@\w[\w-]*\.\w+"),
}
# Working titles from before the first release, as SHA-256 so that this list does not repeat them.
# Compared with every word and every pair of neighbouring words, in lower case and joined.
RETIRED_NAMES = {"6b755bd8807e84c7", "2499fd953e838343", "2d754eeae8ae444a"}


def repo_files() -> list[Path]:
    found = []
    for folder, folders, names in os.walk(ROOT):
        folders[:] = [f for f in folders if f not in IGNORED and (f == ".github" or not f.startswith("."))]
        found += [Path(folder, n) for n in names]
    return sorted(found)


FILES = repo_files()
TEXT_FILES = [p for p in FILES if not any(p.relative_to(ROOT).full_match(i) for i in IMAGES)]


def name(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def about(app: str) -> dict[str, str]:
    # window sections repeat the same name, hence strict=False
    manifest = configparser.ConfigParser(strict=False, interpolation=None, inline_comment_prefixes=(";",))
    manifest.read_string((APPS / app / "manifest.ini").read_text("utf-8"))
    return dict(manifest["ABOUT"])


def test_both_apps_share_the_same_routes_module():
    assert (APPS / "TrackCueDelta/routes.lua").read_bytes() == (APPS / "TrackCueNotes/routes.lua").read_bytes()


def test_manifests_agree():
    delta, notes = about("TrackCueDelta"), about("TrackCueNotes")
    assert delta["version"] == notes["version"]
    for manifest in delta, notes:
        assert manifest["author"] == "magara08"
        assert manifest["url"] == "https://github.com/magara08/trackcue-assetto-corsa"
        assert manifest["required_version"] == "3465"


def test_links_between_documents_resolve_and_the_index_is_complete():
    index = ROOT / "dev-docs" / "README.md"
    for document in [*ROOT.glob("*.md"), *index.parent.glob("*.md")]:
        for link in re.findall(r"\]\(([^)\s]+)\)", document.read_text("utf-8")):
            if "://" not in link and not link.startswith("#"):
                assert (document.parent / link.split("#")[0]).exists(), f"{name(document)}: {link}"
    for document in index.parent.glob("*.md"):
        assert document == index or f"({document.name})" in index.read_text("utf-8"), f"{document.name} is not in the index"


@pytest.mark.parametrize("path", FILES, ids=name)
def test_type_can_be_published(path):
    assert path.suffix.lower() not in FORBIDDEN_TYPES


@pytest.mark.parametrize("path", TEXT_FILES, ids=name)
def test_text_file_is_clean(path):
    data = path.read_bytes()
    assert b"\0" not in data, "binary file in an unexpected place"
    assert not data.startswith(b"\xef\xbb\xbf"), "starts with a BOM"
    assert b"\r" not in data, "has Windows line endings"
    text = data.decode("utf-8")
    for what, pattern in FORBIDDEN_TEXT.items():
        found = pattern.search(text)
        assert not found, f"{what}: {found[0]}"
    words = re.findall(r"[^\W\d_]+", text.lower())
    for word in {*words, *map("".join, zip(words, words[1:]))}:
        assert hashlib.sha256(word.encode()).hexdigest()[:16] not in RETIRED_NAMES, f"retired name: {word}"
