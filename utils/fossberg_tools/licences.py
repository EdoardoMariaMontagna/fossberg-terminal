# SPDX-FileCopyrightText: 2026 The FOSSberg Terminal contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
# Additional terms under section 7 of the AGPL apply: see ADDITIONAL-TERMS.md
"""Summarise a ScanCode licence scan and check that every finding has been reviewed.

A detection is accepted when its SPDX expression is satisfied by the licences in
licences/accepted.list: an OR needs one accepted alternative, an AND needs all of
its parts. Every licence of a detection that is not accepted is a finding, and
each finding must be covered by a review in licences/reviewed.ini: a false
positive, a mere reference to a licence, or a non-free part, in which case the
review names the entry of the non-free inventory that deals with it. A review
that no longer matches a finding is an error.
"""

from __future__ import annotations

import configparser
import json
import re
from dataclasses import dataclass
from pathlib import Path

from .common import ToolError, load_pin, read_list, safe_relative_path
from .inventory import Entry

ACCEPTED_PATH = Path("licences") / "accepted.list"
REVIEWED_PATH = Path("licences") / "reviewed.ini"
SUMMARY_PATH = Path("licences") / "upstream-scan.json"
DECISIONS = ("false-positive", "reference", "non-free")
REQUIRED_OPTIONS = ("--license", "--license-references", "--strip-root")
TOKEN = re.compile(r"\(|\)|[A-Za-z0-9.+:-]+")
OPERATORS = {"AND", "OR", "WITH"}


def read_accepted(path: Path) -> set[str]:
    accepted: set[str] = set()
    for number, entry in read_list(path):
        if not re.fullmatch(r"[A-Za-z0-9.+-]+(:[A-Za-z0-9.+-]+)?", entry):
            raise ToolError(f"{path.name}:{number}: '{entry}' is not an SPDX licence identifier")
        if entry in accepted:
            raise ToolError(f"{path.name}:{number}: '{entry}' is listed twice")
        accepted.add(entry)
    return accepted


def licence_ids(expression: str) -> set[str]:
    """The licence identifiers in an SPDX expression, without operators and exceptions."""
    tokens = TOKEN.findall(expression)
    ids = set()
    for index, token in enumerate(tokens):
        if token in "()" or token.upper() in OPERATORS:
            continue
        if index > 0 and tokens[index - 1].upper() == "WITH":
            continue
        ids.add(token)
    return ids


def is_accepted(expression: str, accepted: set[str]) -> bool:
    """Evaluate an SPDX expression: AND binds tighter than OR; an exception never makes a licence worse."""
    tokens = TOKEN.findall(expression)
    position = 0

    def expect_more() -> None:
        if position >= len(tokens):
            raise ToolError(f"malformed licence expression: '{expression}'")

    def parse_or() -> bool:
        nonlocal position
        value = parse_and()
        while position < len(tokens) and tokens[position].upper() == "OR":
            position += 1
            value = parse_and() or value
        return value

    def parse_and() -> bool:
        nonlocal position
        value = parse_atom()
        while position < len(tokens) and tokens[position].upper() == "AND":
            position += 1
            value = parse_atom() and value
        return value

    def parse_atom() -> bool:
        nonlocal position
        expect_more()
        token = tokens[position]
        position += 1
        if token == "(":
            value = parse_or()
            expect_more()
            if tokens[position] != ")":
                raise ToolError(f"malformed licence expression: '{expression}'")
            position += 1
            return value
        if token == ")" or token.upper() in OPERATORS:
            raise ToolError(f"malformed licence expression: '{expression}'")
        if position < len(tokens) and tokens[position].upper() == "WITH":
            position += 2
        return token in accepted

    result = parse_or()
    if position != len(tokens):
        raise ToolError(f"malformed licence expression: '{expression}'")
    return result


@dataclass(frozen=True)
class Review:
    name: str
    decision: str
    licences: frozenset[str]
    paths: tuple[str, ...]
    inventory: str


def read_reviewed(path: Path, inventory: list[Entry]) -> list[Review]:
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
        required = ("decision", "licences", "paths", "reason")
        missing = [key for key in required if not section.get(key, "").strip()]
        unknown = [key for key in section if key not in (*required, "inventory")]
        if missing or unknown:
            raise ToolError(f"{where} lacks {missing or '-'}; unknown keys {unknown or '-'}")
        if section["decision"] not in DECISIONS:
            raise ToolError(f"{where}: decision must be one of {', '.join(DECISIONS)}")
        paths = tuple(section["paths"].split())
        for entry in paths:
            safe_relative_path(entry, where)
        linked = section.get("inventory", "").strip()
        if (section["decision"] == "non-free") != bool(linked):
            raise ToolError(f"{where}: 'inventory' names the inventory entry of a non-free decision, and only of one")
        if linked:
            entry = next((item for item in inventory if item.name == linked), None)
            if entry is None:
                raise ToolError(f"{where}: no inventory entry named '{linked}'")
            outside = [path for path in paths if not entry.covers(path)]
            if outside:
                raise ToolError(f"{where}: inventory entry '{linked}' does not cover {', '.join(outside)}")
        reviews.append(Review(name, section["decision"], frozenset(section["licences"].split()), paths, linked))
    return reviews


def _check_header(scan: dict) -> str:
    headers = scan.get("headers") or [{}]
    header = headers[0]
    if header.get("tool_name") != "scancode-toolkit":
        raise ToolError("not a ScanCode Toolkit result")
    options = header.get("options", {})
    missing = [option for option in REQUIRED_OPTIONS if not options.get(option)]
    if missing:
        raise ToolError(f"the scan was run without {', '.join(missing)}")
    return f"scancode-toolkit {header.get('tool_version', '?')}"


def summarise(scan: dict, root: Path, inventory: list[Entry]) -> dict:
    """The deterministic summary of a scan; raises ToolError on any finding nobody has reviewed."""
    tool = _check_header(scan)
    accepted = read_accepted(root / ACCEPTED_PATH)
    reviews = read_reviewed(root / REVIEWED_PATH, inventory)
    pin = load_pin(root)

    categories: dict[str, str] = {}
    for reference in scan.get("license_references", []):
        for key in [reference.get("spdx_license_key"), *reference.get("other_spdx_license_keys", [])]:
            if key:
                categories[key] = reference.get("category", "")

    files = [entry for entry in scan.get("files", []) if entry.get("type") == "file"]
    expressions_by_path: dict[str, list[str]] = {}
    counts: dict[str, set[str]] = {}
    findings: dict[tuple[str, str], str] = {}
    for entry in files:
        expressions = sorted({detection["license_expression_spdx"]
                              for detection in entry.get("license_detections") or []})
        if not expressions:
            continue
        path = entry["path"]
        expressions_by_path[path] = expressions
        for expression in expressions:
            for licence in licence_ids(expression):
                counts.setdefault(licence, set()).add(path)
            if not is_accepted(expression, accepted):
                for licence in sorted(licence_ids(expression) - accepted):
                    findings.setdefault((path, licence), expression)

    reviewed_pairs: dict[tuple[str, str], Review] = {}
    for review in reviews:
        for path in review.paths:
            for licence in review.licences:
                if (path, licence) in reviewed_pairs:
                    raise ToolError(f"{path}: {licence} is reviewed twice")
                reviewed_pairs[(path, licence)] = review
    stale = sorted(pair for pair in reviewed_pairs if pair not in findings)
    if stale:
        listed = "\n".join(f"  [{reviewed_pairs[pair].name}] {pair[0]}: {pair[1]}" for pair in stale)
        raise ToolError(f"reviews in {REVIEWED_PATH.as_posix()} that match no finding; remove them:\n{listed}")

    results = []
    uncovered = []
    for (path, licence), expression in sorted(findings.items()):
        review = reviewed_pairs.get((path, licence))
        if review is None:
            uncovered.append(f"  {path}: {licence}  (detected as {expression})")
            continue
        result = {"path": path, "licence": licence, "expression": expression,
                  "decision": review.decision, "review": review.name}
        if review.inventory:
            result["inventory"] = review.inventory
        results.append(result)
    if uncovered:
        listed = "\n".join(uncovered)
        raise ToolError(
            f"licence findings that nobody has reviewed; add them to {REVIEWED_PATH.as_posix()}:\n{listed}"
        )

    return {
        "tool": tool,
        "upstream": {"tag": pin.tag, "commit": pin.commit},
        "scanned-files": len(files),
        "files-with-licences": len(expressions_by_path),
        "licences": [
            {"spdx": licence, "category": categories.get(licence, "unknown"),
             "accepted": licence in accepted, "files": len(paths)}
            for licence, paths in sorted(counts.items())
        ],
        "findings": results,
        "files": dict(sorted(expressions_by_path.items())),
    }


def render(summary: dict) -> str:
    return json.dumps(summary, indent=2, ensure_ascii=False) + "\n"


def describe_drift(old: dict, new: dict) -> list[str]:
    lines = []
    before, after = old.get("files", {}), new.get("files", {})
    lines += [f"+ {path}: {', '.join(after[path])}" for path in sorted(after.keys() - before.keys())]
    lines += [f"- {path}" for path in sorted(before.keys() - after.keys())]
    lines += [f"~ {path}: {', '.join(after[path])}" for path in sorted(before.keys() & after.keys())
              if before[path] != after[path]]
    for key in ("tool", "upstream", "scanned-files", "findings", "licences"):
        if old.get(key) != new.get(key):
            lines.append(f"~ {key}")
    return lines
