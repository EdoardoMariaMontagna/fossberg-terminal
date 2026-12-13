# SPDX-FileCopyrightText: 2026 The FOSSberg Terminal contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
# Additional terms under section 7 of the AGPL apply: see ADDITIONAL-TERMS.md
"""Replace upstream's domains with unresolvable ones, and verify that none remain."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from .common import ToolError, read_list

# A file with a NUL byte in its first 8 KiB is treated as binary.
BINARY_PROBE = 8192


@dataclass(frozen=True)
class Rule:
    line: int
    pattern: re.Pattern[bytes]
    replacement: bytes


@dataclass
class Result:
    counts: list[int]
    changed: dict[str, int] = field(default_factory=dict)
    binary_files: int = 0


def read_rules(list_path: Path) -> list[Rule]:
    """Parse domain_substitution.list and check each rule's invariants."""
    rules = []
    for number, entry in read_list(list_path):
        where = f"{list_path.name}:{number}"
        pattern, separator, replacement = entry.rpartition("#")
        if not separator or not pattern or not replacement:
            raise ToolError(f"{where}: expected '<pattern>#<replacement>'")
        try:
            compiled = re.compile(pattern.encode("utf-8"))
        except re.error as error:
            raise ToolError(f"{where}: invalid regular expression: {error}") from error
        target = replacement.encode("utf-8")
        if b".invalid" not in target:
            raise ToolError(f"{where}: the replacement must use the .invalid top-level domain")
        if compiled.search(target):
            raise ToolError(f"{where}: the replacement matches its own pattern")
        rules.append(Rule(number, compiled, target))
    if not rules:
        raise ToolError(f"{list_path.name} contains no rules")
    return rules


def iter_files(tree: Path):
    """Yield every regular file in the tree, outside .git, in a stable order."""
    for directory, dirnames, filenames in os.walk(tree):
        dirnames[:] = sorted(name for name in dirnames if name != ".git")
        for name in sorted(filenames):
            path = Path(directory) / name
            if not path.is_symlink() and path.is_file():
                yield path


def substitute(tree: Path, rules: list[Rule], verify: bool = False) -> Result:
    """Apply the rules to every text file, or with 'verify', only report matches.

    A binary file that contains a match, including as UTF-16 text, is an error:
    it cannot be substituted safely and has to be pruned or patched instead.
    """
    result = Result(counts=[0] * len(rules))
    binary_hits = []
    for path in iter_files(tree):
        data = path.read_bytes()
        relative = path.relative_to(tree).as_posix()
        if b"\0" in data[:BINARY_PROBE]:
            result.binary_files += 1
            flattened = data.replace(b"\0", b"")
            if any(rule.pattern.search(data) or rule.pattern.search(flattened) for rule in rules):
                binary_hits.append(relative)
            continue
        new = data
        total = 0
        for index, rule in enumerate(rules):
            new, count = rule.pattern.subn(rule.replacement, new)
            result.counts[index] += count
            total += count
        if total:
            result.changed[relative] = total
            if not verify:
                path.write_bytes(new)
    if binary_hits:
        listed = "\n".join(f"  {name}" for name in binary_hits)
        raise ToolError(f"binary files contain upstream domains and must be pruned or patched:\n{listed}")
    return result
