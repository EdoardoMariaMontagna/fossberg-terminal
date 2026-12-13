# SPDX-FileCopyrightText: 2026 The FOSSberg Terminal contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
# Additional terms under section 7 of the AGPL apply: see ADDITIONAL-TERMS.md
"""Read, validate and apply the patch series."""

from __future__ import annotations

import re
from pathlib import Path

from .common import ToolError, read_list, run_git, safe_relative_path

# Fields every patch header must carry, before the first line of the diff.
# REUSE-IgnoreStart
REQUIRED_HEADER_FIELDS = ("Description:", "Serves:", "SPDX-License-Identifier: AGPL-3.0-or-later")
# REUSE-IgnoreEnd
DIFF_START = re.compile(r"^(diff --git |--- |Index: )", re.MULTILINE)


def read_series(patches_dir: Path) -> list[Path]:
    """Return the patches listed in patches/series, in order, checking that each exists."""
    series = patches_dir / "series"
    patches: list[Path] = []
    for number, entry in read_list(series):
        relative = safe_relative_path(entry, f"series:{number}")
        patch = patches_dir / relative
        if patch in patches:
            raise ToolError(f"series:{number}: '{entry}' is listed twice")
        if not patch.is_file():
            raise ToolError(f"series:{number}: '{entry}' does not exist")
        patches.append(patch)
    return patches


def header_problems(patch: Path) -> list[str]:
    """Return what is missing from a patch's header, if anything."""
    text = patch.read_text(encoding="utf-8")
    match = DIFF_START.search(text)
    if match is None:
        return ["contains no diff"]
    header = text[: match.start()]
    return [f"header lacks '{field}'" for field in REQUIRED_HEADER_FIELDS if field not in header]


def orphan_patches(patches_dir: Path) -> list[Path]:
    """Return .patch files under patches/ that the series does not list."""
    listed = set(read_series(patches_dir))
    return sorted(path for path in patches_dir.rglob("*.patch") if path not in listed)


def apply_series(tree: Path, patches_dir: Path) -> list[Path]:
    """Apply every patch in order. Stop at the first one that does not apply cleanly."""
    patches = read_series(patches_dir)
    for patch in patches:
        name = patch.relative_to(patches_dir).as_posix()
        # The ceiling keeps Git from discovering an enclosing repository (such
        # as this one, when the tree lives in build/), so that its configuration
        # and attributes cannot change how patches are applied.
        arguments = ["apply", "--whitespace=nowarn", str(patch.resolve())]
        try:
            run_git(["apply", "--check", *arguments[1:]], cwd=tree, ceiling=tree.resolve().parent)
        except ToolError as error:
            raise ToolError(f"{name} does not apply cleanly:\n{error}") from error
        run_git(arguments, cwd=tree, ceiling=tree.resolve().parent)
    return patches
