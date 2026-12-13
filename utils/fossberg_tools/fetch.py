# SPDX-FileCopyrightText: 2026 The FOSSberg Terminal contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
# Additional terms under section 7 of the AGPL apply: see ADDITIONAL-TERMS.md
"""Fetch the pinned upstream commit into a fresh directory and verify it."""

from __future__ import annotations

import hashlib
import urllib.error
import urllib.request
from pathlib import Path

from .common import ToolError, run_git, tree_digest

# Line endings must not depend on the platform, or the content digest would too.
CHECKOUT_CONFIG = {"core.autocrlf": "false", "core.eol": "lf"}


def fetch(url: str, commit: str, dest: Path, expected_digest: str | None) -> str:
    """Check out exactly 'commit' from 'url' into 'dest' and return its content digest.

    'dest' must not exist or must be empty. When 'expected_digest' is given, a
    mismatch is an error: the source is not what the pin says it is.
    """
    if dest.exists() and (not dest.is_dir() or any(dest.iterdir())):
        raise ToolError(f"{dest} already exists and is not empty: remove it or choose another directory")
    dest.mkdir(parents=True, exist_ok=True)

    run_git(["init", "--quiet", str(dest)])
    for key, value in CHECKOUT_CONFIG.items():
        run_git(["config", key, value], cwd=dest)
    # Fetch the commit itself, not the tag: tags can be moved, commits cannot.
    run_git(["fetch", "--quiet", "--depth", "1", "--no-tags", url, commit], cwd=dest)
    run_git(["-c", "advice.detachedHead=false", "checkout", "--quiet", "FETCH_HEAD"], cwd=dest)

    head = run_git(["rev-parse", "HEAD"], cwd=dest).strip()
    if head != commit:
        raise ToolError(f"fetched {head}, but the pin is {commit}")

    digest = tree_digest(dest)
    if expected_digest is not None and digest != expected_digest:
        raise ToolError(
            "the fetched source does not match the pinned content digest\n"
            f"  expected {expected_digest}\n  got      {digest}"
        )
    return digest


def download_archive(url: str, sha256: str, dest: Path) -> None:
    """Download 'url' to 'dest' and verify its SHA-256. Nothing is left behind on a mismatch."""
    if dest.exists():
        raise ToolError(f"{dest} already exists")
    partial = dest.with_name(dest.name + ".part")
    digest = hashlib.sha256()
    request = urllib.request.Request(url, headers={"User-Agent": "fossberg-tooling"})
    try:
        with urllib.request.urlopen(request, timeout=60) as response, partial.open("wb") as output:
            while chunk := response.read(1 << 20):
                digest.update(chunk)
                output.write(chunk)
    except (urllib.error.URLError, OSError) as error:
        partial.unlink(missing_ok=True)
        raise ToolError(f"cannot download {url}: {error}") from error
    if digest.hexdigest() != sha256:
        partial.unlink()
        raise ToolError(f"{url} does not match its pinned SHA-256\n  expected {sha256}\n  got      {digest.hexdigest()}")
    partial.replace(dest)
