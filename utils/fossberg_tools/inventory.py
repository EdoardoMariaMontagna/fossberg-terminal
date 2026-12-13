# SPDX-FileCopyrightText: 2026 The FOSSberg Terminal contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
# Additional terms under section 7 of the AGPL apply: see ADDITIONAL-TERMS.md
"""Read and check inventory/non-free.ini, the inventory of non-free parts of the upstream source."""

from __future__ import annotations

import configparser
import json
from dataclasses import dataclass
from pathlib import Path

from .common import ToolError, safe_relative_path

INVENTORY_PATH = Path("inventory") / "non-free.ini"
# The anti-features defined in FREEDOM-POLICY.md.
ANTI_FEATURES = {"NonFreeNet", "TetheredNet", "NonFreeDep", "NonFreeAssets", "Tracking", "RestrictedData"}
REQUIRED = ("title", "policy", "action", "phase", "status", "evidence")
OPTIONAL = ("anti-features", "paths", "sbom")
STATUSES = ("open", "done")


@dataclass(frozen=True)
class Entry:
    name: str
    title: str
    status: str
    phase: int
    paths: tuple[str, ...]
    sbom: tuple[str, ...]
    anti_features: tuple[str, ...]

    def covers(self, relative: str) -> bool:
        """Whether a path of the tree falls under one of this entry's paths."""
        return any(relative == path or (path.endswith("/") and relative.startswith(path)) for path in self.paths)


def read_inventory(path: Path) -> list[Entry]:
    """Parse the inventory and validate every entry's form."""
    if not path.is_file():
        raise ToolError(f"{path} does not exist")
    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read(path, encoding="utf-8")
    except configparser.Error as error:
        raise ToolError(f"{path.name}: {error}") from error
    entries = []
    for name in parser.sections():
        section = parser[name]
        where = f"{path.name}: [{name}]"
        missing = [key for key in REQUIRED if not section.get(key, "").strip()]
        unknown = [key for key in section if key not in REQUIRED + OPTIONAL]
        if missing or unknown:
            raise ToolError(f"{where} lacks {missing or '-'}; unknown keys {unknown or '-'}")
        if section["status"] not in STATUSES:
            raise ToolError(f"{where}: status must be one of {', '.join(STATUSES)}")
        if not section["phase"].isdigit() or not 1 <= int(section["phase"]) <= 6:
            raise ToolError(f"{where}: phase must be a roadmap phase from 1 to 6")
        anti_features = tuple(section.get("anti-features", "").split())
        unknown_features = sorted(set(anti_features) - ANTI_FEATURES)
        if unknown_features:
            raise ToolError(f"{where}: unknown anti-features {unknown_features}")
        paths = tuple(section.get("paths", "").split())
        for entry in paths:
            safe_relative_path(entry.rstrip("/"), where)
        sbom = tuple(section.get("sbom", "").split())
        if not paths and not sbom:
            raise ToolError(f"{where} needs at least one path or sbom reference")
        entries.append(Entry(name, section["title"], section["status"], int(section["phase"]),
                             paths, sbom, anti_features))
    if not entries:
        raise ToolError(f"{path.name} has no entries")
    return entries


def check_inventory(entries: list[Entry], tree: Path, sbom_path: Path) -> list[str]:
    """Problems between the inventory, the prepared tree and the committed SBOM."""
    problems = []
    references = {component["bom-ref"] for component in
                  json.loads(sbom_path.read_text(encoding="utf-8")).get("components", [])}
    for entry in entries:
        for reference in entry.sbom:
            if reference not in references:
                problems.append(f"[{entry.name}]: '{reference}' is not a component of the SBOM")
        if entry.status != "open":
            continue
        for path in entry.paths:
            target = tree / path.rstrip("/")
            exists = target.is_dir() if path.endswith("/") else target.is_file()
            if not exists:
                kind = "directory" if path.endswith("/") else "file"
                problems.append(f"[{entry.name}]: {kind} '{path}' is not in the tree; upstream has changed")
    return problems
