# SPDX-FileCopyrightText: 2026 The FOSSberg Terminal contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
# Additional terms under section 7 of the AGPL apply: see ADDITIONAL-TERMS.md
"""Remove the files in pruning.list from the upstream tree."""

from __future__ import annotations

from pathlib import Path, PurePosixPath

from .common import ToolError, read_list, safe_relative_path


def read_pruning_list(list_path: Path) -> list[PurePosixPath]:
    """Validate pruning.list and return its entries."""
    entries: list[PurePosixPath] = []
    seen: set[PurePosixPath] = set()
    for number, entry in read_list(list_path):
        path = safe_relative_path(entry, f"{list_path.name}:{number}")
        if path in seen:
            raise ToolError(f"{list_path.name}:{number}: '{entry}' is listed twice")
        seen.add(path)
        entries.append(path)
    return entries


def prune(tree: Path, list_path: Path, dry_run: bool = False) -> list[PurePosixPath]:
    """Delete every listed file. Nothing is deleted unless every entry exists."""
    entries = read_pruning_list(list_path)
    missing = []
    for entry in entries:
        target = tree / entry
        if target.is_dir() and not target.is_symlink():
            raise ToolError(f"'{entry}' is a directory: list the files to remove instead")
        if not (target.is_file() or target.is_symlink()):
            missing.append(entry)
    if missing:
        listed = "\n".join(f"  {entry}" for entry in missing)
        raise ToolError(
            f"these entries of {list_path.name} are not in the tree; upstream has changed "
            f"and the list needs review:\n{listed}"
        )
    if not dry_run:
        for entry in entries:
            (tree / entry).unlink()
    return entries
