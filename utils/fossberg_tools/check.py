# SPDX-FileCopyrightText: 2026 The FOSSberg Terminal contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
# Additional terms under section 7 of the AGPL apply: see ADDITIONAL-TERMS.md
"""Consistency checks on the patch set itself, without touching an upstream tree."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Callable

from .common import ToolError, UpstreamPin, load_pin, read_downloads, read_list, run_git, validate_archive
from .patches import header_problems, orphan_patches, read_series
from .guard import GUARD_PATH, read_reviews
from .inventory import INVENTORY_PATH, read_inventory
from .licences import ACCEPTED_PATH, REVIEWED_PATH, read_accepted, read_reviewed
from .prune import read_pruning_list
from .sbom import BUNDLED_PATH, read_bundled
from .substitute import read_rules

CMAKE_CACHE_ENTRY = re.compile(
    r'set\(\s*[A-Z][A-Z0-9_]*\s+\S+\s+CACHE\s+(BOOL|STRING|PATH|FILEPATH)\s+"[^"]*"\s*\)'
)


def check_flags(path: Path) -> None:
    for number, entry in read_list(path):
        if not CMAKE_CACHE_ENTRY.fullmatch(entry):
            raise ToolError(f"{path.name}:{number}: expected set(NAME VALUE CACHE TYPE \"description\")")


def check_repository(root: Path) -> list[str]:
    """Return every problem found in the lists, the pin and the patches."""
    problems: list[str] = []

    def attempt(step: Callable[[], object]) -> None:
        try:
            step()
        except ToolError as error:
            problems.append(str(error))

    attempt(lambda: load_pin(root))
    attempt(lambda: [validate_archive(name, entry) for name, entry in read_downloads(root).items()
                     if name != "upstream"])
    attempt(lambda: read_pruning_list(root / "pruning.list"))
    attempt(lambda: read_rules(root / "domain_substitution.list"))
    attempt(lambda: check_flags(root / "flags.cmake"))
    attempt(lambda: read_bundled(root / BUNDLED_PATH))
    attempt(lambda: read_inventory(root / INVENTORY_PATH))
    attempt(lambda: read_accepted(root / ACCEPTED_PATH))
    attempt(lambda: read_reviews(root / GUARD_PATH, read_inventory(root / INVENTORY_PATH)))
    attempt(lambda: read_reviewed(root / REVIEWED_PATH, read_inventory(root / INVENTORY_PATH)))

    patches_dir = root / "patches"
    try:
        for patch in read_series(patches_dir):
            name = patch.relative_to(patches_dir).as_posix()
            problems.extend(f"patches/{name}: {problem}" for problem in header_problems(patch))
        for orphan in orphan_patches(patches_dir):
            problems.append(f"patches/{orphan.relative_to(patches_dir).as_posix()}: not listed in patches/series")
    except ToolError as error:
        problems.append(str(error))
    return problems


def check_upstream_tag(pin: UpstreamPin) -> None:
    """Confirm that upstream's tag still points to the pinned commit. Needs network access."""
    output = run_git(["ls-remote", "--tags", pin.url])
    refs = {}
    for line in output.splitlines():
        commit, _, ref = line.partition("\t")
        refs[ref] = commit
    # An annotated tag has a peeled entry, '<tag>^{}', naming the commit itself.
    commit = refs.get(f"refs/tags/{pin.tag}^{{}}") or refs.get(f"refs/tags/{pin.tag}")
    if commit is None:
        raise ToolError(f"upstream has no tag {pin.tag}")
    if commit != pin.commit:
        raise ToolError(
            f"upstream tag {pin.tag} now points to {commit}, but upstream.txt pins {pin.commit}: "
            "the tag has been moved and the release needs review"
        )
