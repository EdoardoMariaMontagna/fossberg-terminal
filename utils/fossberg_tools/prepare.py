# SPDX-FileCopyrightText: 2026 The FOSSberg Terminal contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
# Additional terms under section 7 of the AGPL apply: see ADDITIONAL-TERMS.md
"""Run every step, in order, to turn the pinned upstream release into FOSSberg source."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from .common import REPO_ROOT, ToolError, load_pin, run_git, tree_digest
from .fetch import fetch
from .patches import apply_series
from .prune import prune
from .substitute import read_rules, substitute

BASE_AUTHOR = ["-c", "user.name=FOSSberg tooling", "-c", "user.email=tooling@fossberg.invalid"]


def prepare(
    tree: Path,
    root: Path = REPO_ROOT,
    dev: bool = False,
    skip_fetch: bool = False,
    log: Callable[[str], None] = print,
) -> None:
    """Fetch, prune, patch and substitute.

    With 'dev', substitution is skipped and the result is committed in the tree's
    own repository, so that new patches can be written as a diff against it.
    """
    pin = load_pin(root)
    if skip_fetch:
        log(f"Checking that {tree} is pristine Fincept Terminal {pin.tag}...")
        digest = tree_digest(tree)
        if digest != pin.tree_sha256:
            raise ToolError(
                f"{tree} is not pristine upstream {pin.tag} (content digest {digest}); "
                "fetch a fresh tree instead"
            )
    else:
        log(f"Fetching Fincept Terminal {pin.tag} ({pin.commit[:12]})...")
        fetch(pin.url, pin.commit, tree, pin.tree_sha256)
        log("Fetched and verified against the pinned content digest.")

    removed = prune(tree, root / "pruning.list")
    log(f"Pruned {len(removed)} file(s).")
    applied = apply_series(tree, root / "patches")
    log(f"Applied {len(applied)} patch(es).")

    if dev:
        if not (tree / ".git").is_dir():
            raise ToolError(f"{tree} has no Git repository to commit the base to")
        run_git(["add", "--all"], cwd=tree)
        run_git(
            [*BASE_AUTHOR, "-c", "commit.gpgsign=false", "commit", "--quiet", "--allow-empty",
             "--message", f"FOSSberg base: Fincept Terminal {pin.tag}, pruned and patched"],
            cwd=tree,
        )
        log("Development tree ready. Substitution was skipped: write new patches as diffs against HEAD.")
        return

    rules = read_rules(root / "domain_substitution.list")
    result = substitute(tree, rules)
    log(f"Substituted {sum(result.counts)} occurrence(s) in {len(result.changed)} file(s).")
    leftover = substitute(tree, rules, verify=True)
    if leftover.changed:
        listed = "\n".join(f"  {name}" for name in sorted(leftover.changed))
        raise ToolError(f"upstream domains remain after substitution:\n{listed}")
    log(f"FOSSberg Terminal {pin.version} source is ready in {tree}.")
