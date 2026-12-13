# SPDX-FileCopyrightText: 2026 The FOSSberg Terminal contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
# Additional terms under section 7 of the AGPL apply: see ADDITIONAL-TERMS.md
"""Helpers shared by every step of the tooling."""

from __future__ import annotations

import configparser
import hashlib
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

REPO_ROOT = Path(__file__).resolve().parents[2]

HEX40 = re.compile(r"[0-9a-f]{40}")
HEX64 = re.compile(r"[0-9a-f]{64}")


class ToolError(Exception):
    """An error the user can act on. The command line prints it without a traceback."""


def read_list(path: Path) -> list[tuple[int, str]]:
    """Return (line number, entry) for every line that is neither blank nor a comment."""
    if not path.is_file():
        raise ToolError(f"{path} does not exist")
    entries = []
    with path.open(encoding="utf-8") as handle:
        for number, line in enumerate(handle, start=1):
            stripped = line.strip()
            if stripped and not stripped.startswith("#"):
                entries.append((number, stripped))
    return entries


def read_key_values(path: Path) -> dict[str, str]:
    """Read a file of 'key = value' lines."""
    values: dict[str, str] = {}
    for number, entry in read_list(path):
        key, separator, value = entry.partition("=")
        key = key.strip()
        if not separator or not key:
            raise ToolError(f"{path.name}:{number}: expected 'key = value'")
        if key in values:
            raise ToolError(f"{path.name}:{number}: '{key}' is set twice")
        values[key] = value.strip()
    return values


def safe_relative_path(entry: str, where: str) -> PurePosixPath:
    """Validate a path from a list file: relative, inside the tree and outside .git."""
    if "\\" in entry:
        raise ToolError(f"{where}: use forward slashes in '{entry}'")
    path = PurePosixPath(entry)
    if path.is_absolute() or ".." in path.parts or not path.parts:
        raise ToolError(f"{where}: '{entry}' must be a relative path inside the tree")
    if path.parts[0] == ".git":
        raise ToolError(f"{where}: '{entry}' points into .git")
    return path


@dataclass(frozen=True)
class UpstreamPin:
    """The upstream release this revision of FOSSberg Terminal applies to."""

    tag: str
    commit: str
    revision: int
    url: str
    tree_sha256: str

    @property
    def version(self) -> str:
        return f"{self.tag.removeprefix('v')}-{self.revision}"


def load_pin(root: Path = REPO_ROOT) -> UpstreamPin:
    """Read upstream.txt and the [upstream] section of downloads.ini, and validate both."""
    upstream = read_key_values(root / "upstream.txt")
    expected = {"tag", "commit", "revision"}
    if set(upstream) != expected:
        raise ToolError(f"upstream.txt must set exactly: {', '.join(sorted(expected))}")
    if not HEX40.fullmatch(upstream["commit"]):
        raise ToolError("upstream.txt: 'commit' must be a full 40-character commit hash")
    if not upstream["revision"].isdigit() or int(upstream["revision"]) < 1:
        raise ToolError("upstream.txt: 'revision' must be a positive whole number")

    downloads = read_downloads(root)
    if "upstream" not in downloads:
        raise ToolError("downloads.ini has no [upstream] section")
    source = downloads["upstream"]
    if source.get("type") != "git":
        raise ToolError("downloads.ini: [upstream] must have 'type = git'")
    if not source.get("url", "").startswith("https://"):
        raise ToolError("downloads.ini: [upstream] needs an https:// 'url'")
    if not HEX64.fullmatch(source.get("tree_sha256", "")):
        raise ToolError("downloads.ini: [upstream] needs a 64-character 'tree_sha256'")

    return UpstreamPin(
        tag=upstream["tag"],
        commit=upstream["commit"],
        revision=int(upstream["revision"]),
        url=source["url"],
        tree_sha256=source["tree_sha256"],
    )


def read_downloads(root: Path = REPO_ROOT) -> dict[str, dict[str, str]]:
    """Read downloads.ini into a plain dictionary of sections."""
    path = root / "downloads.ini"
    if not path.is_file():
        raise ToolError(f"{path} does not exist")
    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read(path, encoding="utf-8")
    except configparser.Error as error:
        raise ToolError(f"downloads.ini: {error}") from error
    return {section: dict(parser[section]) for section in parser.sections()}


def load_download(root: Path, name: str) -> dict[str, str]:
    """Read and validate one archive from downloads.ini."""
    downloads = read_downloads(root)
    if name == "upstream" or name not in downloads:
        archives = ", ".join(sorted(section for section in downloads if section != "upstream"))
        raise ToolError(f"downloads.ini has no archive '{name}' (archives: {archives or 'none'})")
    return validate_archive(name, downloads[name])


def validate_archive(name: str, entry: dict[str, str]) -> dict[str, str]:
    if entry.get("type") != "archive":
        raise ToolError(f"downloads.ini: [{name}] must have 'type = archive'")
    if not entry.get("url", "").startswith("https://"):
        raise ToolError(f"downloads.ini: [{name}] needs an https:// 'url'")
    if not HEX64.fullmatch(entry.get("sha256", "")):
        raise ToolError(f"downloads.ini: [{name}] needs a 64-character 'sha256'")
    if not entry.get("purpose"):
        raise ToolError(f"downloads.ini: [{name}] needs a 'purpose'")
    return entry


def tree_digest(tree: Path) -> str:
    """SHA-256 over every file in the tree, ignoring .git.

    Each entry contributes its POSIX path, its kind (file or symbolic link), whether
    it is executable and the SHA-256 of its content (or of the link target). The
    result depends only on content, not on Git's object format or on timestamps.
    """
    if not tree.is_dir():
        raise ToolError(f"{tree} is not a directory")
    records: list[tuple[bytes, bytes]] = []
    for directory, dirnames, filenames in os.walk(tree):
        dirnames[:] = [name for name in dirnames if name != ".git"]
        base = Path(directory)
        for name in [*dirnames, *filenames]:
            if name == ".git":
                continue
            path = base / name
            relative = path.relative_to(tree).as_posix().encode("utf-8", "surrogateescape")
            if path.is_symlink():
                target = os.readlink(path).encode("utf-8", "surrogateescape")
                records.append((relative, b"l\0-\0" + hashlib.sha256(target).hexdigest().encode()))
            elif path.is_file():
                executable = b"x" if path.stat().st_mode & 0o111 else b"-"
                content = hashlib.sha256(path.read_bytes()).hexdigest().encode()
                records.append((relative, b"f\0" + executable + b"\0" + content))
    overall = hashlib.sha256()
    for relative, record in sorted(records):
        overall.update(relative + b"\0" + record + b"\n")
    return overall.hexdigest()


def run_git(args: list[str], cwd: Path | None = None, ceiling: Path | None = None) -> str:
    """Run Git and return its standard output, raising ToolError on failure.

    With 'ceiling', Git does not look for a repository above that directory, so an
    enclosing repository's configuration and attributes do not apply.
    """
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    if ceiling is not None:
        env["GIT_CEILING_DIRECTORIES"] = str(ceiling.resolve())
    try:
        result = subprocess.run(
            ["git", *args], cwd=cwd, env=env, capture_output=True, text=True, check=False
        )
    except FileNotFoundError as error:
        raise ToolError("Git is not installed or not on PATH") from error
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()
        raise ToolError(f"git {' '.join(args[:2])} failed:\n{detail}")
    return result.stdout
