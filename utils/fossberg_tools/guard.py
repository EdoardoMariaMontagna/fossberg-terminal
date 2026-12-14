# SPDX-FileCopyrightText: 2026 The FOSSberg Terminal contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
# Additional terms under section 7 of the AGPL apply: see ADDITIONAL-TERMS.md
"""The blob guard: find binary, minified and generated files, and upstream hosts, that nobody has reviewed.

Each finding must be covered by a review in guard/reviewed.ini. Files are pinned
by SHA-256, so a changed binary is a new finding. A review that matches nothing
is an error, and so is a Git LFS pointer, which stands for content the tree
does not contain. Material identified in sbom/bundled.ini is pinned there and
is not reviewed twice.
"""

from __future__ import annotations

import configparser
import hashlib
import os
import re
from dataclasses import dataclass
from pathlib import Path

from .common import HEX64, ToolError, safe_relative_path
from .inventory import Entry

GUARD_PATH = Path("guard") / "reviewed.ini"
CONTENT_CLASSES = ("binary", "minified", "generated-data")
CLASSES = (*CONTENT_CLASSES, "endpoint")
DECISIONS = ("accepted", "tracked")
BINARY_PROBE = 8192
LFS_POINTER = b"version https://git-lfs.github.com/spec/"
CODE_SUFFIXES = (".js", ".mjs", ".cjs", ".css")
MINIFIED_LINE = 1000
GENERATED_SIZE = 100 * 1024
GENERATED_SHARE = 0.9
# A host after a URL scheme or an '@', with at least one dot: '@FINCEPT_VERSION@' is not a host.
HOST = re.compile(rb"(?i)(?:\b[a-z][a-z0-9+.-]*://|@)((?:[a-z0-9-]+\.)+[a-z0-9-]+)")
UPSTREAM_HOST = re.compile(r"fincept|quantcept", re.IGNORECASE)


@dataclass(frozen=True)
class Finding:
    kind: str
    path: str
    detail: str  # SHA-256 for content classes, the host for endpoints


@dataclass(frozen=True)
class Review:
    name: str
    kind: str
    decision: str
    inventory: str
    items: tuple[tuple[str, str], ...]


def _covered_by_bundled(relative: str, bundled: set[str]) -> bool:
    return any(relative == entry or relative.startswith(entry.rstrip("/") + "/") for entry in bundled)


def scan_tree(tree: Path, bundled: set[str]) -> tuple[list[Finding], list[str]]:
    """Every finding in the tree, and the Git LFS pointers it contains."""
    findings: list[Finding] = []
    pointers: list[str] = []
    for directory, dirnames, filenames in os.walk(tree):
        dirnames[:] = sorted(name for name in dirnames if name != ".git")
        for name in sorted(filenames):
            path = Path(directory) / name
            if path.is_symlink() or not path.is_file():
                continue
            relative = path.relative_to(tree).as_posix()
            data = path.read_bytes()
            if data.startswith(LFS_POINTER):
                pointers.append(relative)
                continue
            identified = _covered_by_bundled(relative, bundled)
            digest = hashlib.sha256(data).hexdigest()
            if b"\0" in data[:BINARY_PROBE]:
                if not identified:
                    findings.append(Finding("binary", relative, digest))
                continue
            longest = max((len(line) for line in data.split(b"\n")), default=0)
            if not identified:
                if path.suffix in CODE_SUFFIXES and (".min." in name or longest > MINIFIED_LINE):
                    findings.append(Finding("minified", relative, digest))
                elif len(data) >= GENERATED_SIZE and longest >= GENERATED_SHARE * len(data):
                    findings.append(Finding("generated-data", relative, digest))
            hosts = {match.group(1).decode("ascii").lower().rstrip(".") for match in HOST.finditer(data)}
            for host in sorted(hosts):
                if UPSTREAM_HOST.search(host) and not host.endswith(".invalid"):
                    findings.append(Finding("endpoint", relative, host))
    return findings, pointers


def read_reviews(path: Path, inventory: list[Entry]) -> list[Review]:
    if not path.is_file():
        raise ToolError(f"{path} does not exist")
    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read(path, encoding="utf-8")
    except configparser.Error as error:
        raise ToolError(f"{path.name}: {error}") from error
    reviews = []
    for name in parser.sections():
        section = parser[name]
        where = f"{path.name}: [{name}]"
        required = ("class", "decision", "reason", "items")
        missing = [key for key in required if not section.get(key, "").strip()]
        unknown = [key for key in section if key not in (*required, "inventory")]
        if missing or unknown:
            raise ToolError(f"{where} lacks {missing or '-'}; unknown keys {unknown or '-'}")
        kind, decision = section["class"], section["decision"]
        if kind not in CLASSES:
            raise ToolError(f"{where}: class must be one of {', '.join(CLASSES)}")
        if decision not in DECISIONS:
            raise ToolError(f"{where}: decision must be one of {', '.join(DECISIONS)}")
        items = []
        for line in section["items"].strip().splitlines():
            parts = line.split()
            if len(parts) != 2:
                raise ToolError(f"{where}: each item is '<path> <{'host' if kind == 'endpoint' else 'sha256'}>'")
            safe_relative_path(parts[0], where)
            if kind in CONTENT_CLASSES and not HEX64.fullmatch(parts[1]):
                raise ToolError(f"{where}: '{parts[1]}' is not a SHA-256")
            items.append((parts[0], parts[1].lower()))
        linked = section.get("inventory", "").strip()
        if (decision == "tracked") != bool(linked):
            raise ToolError(f"{where}: 'inventory' names the inventory entry of a tracked decision, and only of one")
        if linked:
            entry = next((item for item in inventory if item.name == linked), None)
            if entry is None:
                raise ToolError(f"{where}: no inventory entry named '{linked}'")
            outside = [item_path for item_path, _ in items if not entry.covers(item_path)]
            if outside:
                raise ToolError(f"{where}: inventory entry '{linked}' does not cover {', '.join(outside)}")
        reviews.append(Review(name, kind, decision, linked, tuple(items)))
    return reviews


def check_guard(findings: list[Finding], pointers: list[str], reviews: list[Review]) -> list[str]:
    """Problems: LFS pointers, unreviewed or changed findings, and reviews that match nothing."""
    problems = [f"{path}: a Git LFS pointer, not the file's content; the tree is incomplete" for path in pointers]
    reviewed: dict[tuple[str, str, str], str] = {}
    for review in reviews:
        for path, detail in review.items:
            key = (review.kind, path, detail)
            if key in reviewed:
                problems.append(f"[{review.name}]: {path} {detail} is reviewed twice")
            reviewed[key] = review.name
    found = {(finding.kind, finding.path, finding.detail) for finding in findings}
    reviewed_paths = {(kind, path) for kind, path, _ in reviewed}
    for finding in findings:
        if (finding.kind, finding.path, finding.detail) in reviewed:
            continue
        if finding.kind in CONTENT_CLASSES and (finding.kind, finding.path) in reviewed_paths:
            problems.append(f"{finding.path}: {finding.kind} file changed since it was reviewed (SHA-256 {finding.detail})")
        else:
            problems.append(f"{finding.path}: unreviewed {finding.kind} ({finding.detail})")
    for key, name in sorted(reviewed.items()):
        if key not in found and not (key[0] in CONTENT_CLASSES and any(
                f.kind == key[0] and f.path == key[1] for f in findings)):
            problems.append(f"[{name}]: {key[1]} ({key[0]}) matches no finding; remove the review")
    return problems
