# SPDX-FileCopyrightText: 2026 The FOSSberg Terminal contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
# Additional terms under section 7 of the AGPL apply: see ADDITIONAL-TERMS.md
"""Tests for the non-free inventory. Run from the repository root: python3 -m unittest discover -s tests"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "utils"))

from fossberg_tools.common import ToolError  # noqa: E402
from fossberg_tools.inventory import check_inventory, read_inventory  # noqa: E402

ENTRY = """\
[telemetry]
title = Usage reports
anti-features = Tracking
policy = rule 6
paths =
    src/telemetry/
    src/config.cpp
action = Remove.
phase = 2
status = {status}
evidence = Seen in the source.

[bundle]
title = Prebuilt bundle
policy = rule 2
sbom =
    bundled:lib.js
action = Rebuild from source.
phase = 2
status = open
evidence = No lockfile.
"""


class InventoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.tree = self.tmp / "tree"
        (self.tree / "src" / "telemetry").mkdir(parents=True)
        (self.tree / "src" / "config.cpp").write_text("// config\n")
        self.sbom = self.tmp / "sbom.json"
        self.sbom.write_text(json.dumps({"components": [{"bom-ref": "bundled:lib.js"}]}))
        self.inventory = self.tmp / "non-free.ini"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def read(self, text: str):
        self.inventory.write_text(text, encoding="utf-8")
        return read_inventory(self.inventory)

    def test_this_repository_inventory_is_valid(self) -> None:
        entries = read_inventory(REPO / "inventory" / "non-free.ini")
        self.assertGreaterEqual(len(entries), 10)
        self.assertTrue(all(entry.paths or entry.sbom for entry in entries))

    def test_a_consistent_inventory_passes_and_covers_paths(self) -> None:
        entries = self.read(ENTRY.format(status="open"))
        self.assertEqual(check_inventory(entries, self.tree, self.sbom), [])
        telemetry = entries[0]
        self.assertTrue(telemetry.covers("src/telemetry/Reporter.cpp"))
        self.assertTrue(telemetry.covers("src/config.cpp"))
        self.assertFalse(telemetry.covers("src/config.cpp.orig"))
        self.assertFalse(telemetry.covers("src/telemetryx/a.cpp"))

    def test_missing_paths_matter_only_while_open(self) -> None:
        (self.tree / "src" / "config.cpp").unlink()
        problems = check_inventory(self.read(ENTRY.format(status="open")), self.tree, self.sbom)
        self.assertEqual(problems, ["[telemetry]: file 'src/config.cpp' is not in the tree; upstream has changed"])
        self.assertEqual(check_inventory(self.read(ENTRY.format(status="done")), self.tree, self.sbom), [])

    def test_unknown_sbom_references_are_problems(self) -> None:
        self.sbom.write_text(json.dumps({"components": []}))
        problems = check_inventory(self.read(ENTRY.format(status="open")), self.tree, self.sbom)
        self.assertIn("[bundle]: 'bundled:lib.js' is not a component of the SBOM", problems)

    def test_malformed_entries_are_rejected(self) -> None:
        good = ENTRY.format(status="open")
        cases = {
            "unknown anti-features": good.replace("anti-features = Tracking", "anti-features = Spying"),
            "status must be one of": good.replace("status = open", "status = maybe", 1),
            "phase must be a roadmap phase": good.replace("phase = 2", "phase = 9", 1),
            "needs at least one path or sbom reference": good.replace("sbom =\n    bundled:lib.js\n", ""),
            "must be a relative path inside the tree": good.replace("src/config.cpp", "../config.cpp"),
            "lacks \\['evidence'\\]": good.replace("evidence = No lockfile.\n", ""),
            "unknown keys \\['owner'\\]": good.replace("phase = 2\n", "phase = 2\nowner = someone\n", 1),
        }
        for message, text in cases.items():
            with self.assertRaisesRegex(ToolError, message, msg=message):
                self.read(text)


if __name__ == "__main__":
    unittest.main()
