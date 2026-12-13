# SPDX-FileCopyrightText: 2026 The FOSSberg Terminal contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
# Additional terms under section 7 of the AGPL apply: see ADDITIONAL-TERMS.md
"""Tests for the licence scan summary. Run from the repository root: python3 -m unittest discover -s tests"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "utils"))

from fossberg_tools.common import ToolError, load_pin  # noqa: E402
from fossberg_tools.inventory import Entry  # noqa: E402
from fossberg_tools.licences import describe_drift, is_accepted, licence_ids, render, summarise  # noqa: E402

ACCEPTED = {"MIT", "Apache-2.0", "LGPL-3.0-only"}
INVENTORY = [Entry("bridges", "Hosted bridges", "open", 2, ("src/bridges/",), (), ("NonFreeNet",))]


def detection(expression: str) -> dict:
    return {"license_expression_spdx": expression, "license_expression": expression.lower(), "matches": []}


def scan(files: dict[str, list[str]], options: dict | None = None) -> dict:
    return {
        "headers": [{"tool_name": "scancode-toolkit", "tool_version": "33.0.0",
                     "options": options if options is not None else
                     {"--license": True, "--license-references": True, "--strip-root": True}}],
        "license_references": [
            {"key": "mit", "spdx_license_key": "MIT", "category": "Permissive"},
            {"key": "proprietary-license", "spdx_license_key": "LicenseRef-scancode-proprietary-license",
             "category": "Commercial"},
        ],
        "files": [{"path": path, "type": "file", "license_detections": [detection(e) for e in expressions]}
                  for path, expressions in files.items()]
        + [{"path": "src", "type": "directory", "license_detections": []}],
    }


FILES = {
    "src/a.py": ["MIT"],
    "src/b.py": ["LicenseRef-scancode-proprietary-license"],
    "src/c.cpp": ["LicenseRef-qt-commercial OR LGPL-3.0-only"],
    "src/d.cpp": ["MIT AND MS-RL"],
    "src/plain.cpp": [],
}
REVIEWS = """\
[b-reference]
decision = reference
licences = LicenseRef-scancode-proprietary-license
paths =
    src/b.py
reason = Mentions a proprietary edition.

[d-variable]
decision = false-positive
licences = MS-RL
paths =
    src/d.cpp
reason = A variable name.
"""


class ExpressionTests(unittest.TestCase):
    def test_expressions_are_evaluated_with_precedence(self) -> None:
        cases = {
            "MIT": True,
            "MIT AND GPL-2.0-only": False,
            "GPL-2.0-only OR LGPL-3.0-only": True,
            "GPL-2.0-only OR MIT AND Apache-2.0": True,
            "(GPL-2.0-only OR MIT) AND MS-RL": False,
            "(GPL-2.0-only OR MIT) AND Apache-2.0": True,
            "MIT WITH Some-exception": True,
            "GPL-2.0-only WITH Classpath-exception-2.0": False,
        }
        for expression, expected in cases.items():
            self.assertEqual(is_accepted(expression, ACCEPTED), expected, expression)

    def test_malformed_expressions_are_errors(self) -> None:
        for expression in ("MIT AND", "(MIT", "MIT)", "AND MIT", "MIT MIT", ""):
            with self.assertRaisesRegex(ToolError, "malformed", msg=expression):
                is_accepted(expression, ACCEPTED)

    def test_licence_ids_leave_out_operators_and_exceptions(self) -> None:
        self.assertEqual(licence_ids("(GPL-2.0-only WITH Classpath-exception-2.0 OR MIT) AND Apache-2.0"),
                         {"GPL-2.0-only", "MIT", "Apache-2.0"})


class SummaryTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "licences").mkdir()
        for name in ("upstream.txt", "downloads.ini"):
            shutil.copy(REPO / name, self.root / name)
        (self.root / "licences" / "accepted.list").write_text("\n".join(sorted(ACCEPTED)) + "\n")
        self.reviews(REVIEWS)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def reviews(self, text: str) -> None:
        (self.root / "licences" / "reviewed.ini").write_text(text, encoding="utf-8")

    def test_reviewed_findings_are_summarised(self) -> None:
        summary = summarise(scan(FILES), self.root, INVENTORY)
        self.assertEqual(summary["scanned-files"], 5)
        self.assertEqual(summary["files-with-licences"], 4)
        findings = {(f["path"], f["licence"]): f["decision"] for f in summary["findings"]}
        self.assertEqual(findings, {("src/b.py", "LicenseRef-scancode-proprietary-license"): "reference",
                                    ("src/d.cpp", "MS-RL"): "false-positive"})
        licences = {entry["spdx"]: entry for entry in summary["licences"]}
        self.assertEqual((licences["MIT"]["files"], licences["MIT"]["accepted"]), (2, True))
        self.assertEqual(licences["LicenseRef-scancode-proprietary-license"]["category"], "Commercial")
        self.assertEqual(render(summary), render(summarise(scan(FILES), self.root, INVENTORY)))
        self.assertEqual(summary["upstream"]["commit"], load_pin(self.root).commit)

    def test_unreviewed_findings_are_errors(self) -> None:
        self.reviews(REVIEWS.split("[d-variable]")[0])
        with self.assertRaisesRegex(ToolError, "src/d.cpp: MS-RL"):
            summarise(scan(FILES), self.root, INVENTORY)

    def test_stale_and_duplicate_reviews_are_errors(self) -> None:
        files = dict(FILES)
        files["src/d.cpp"] = ["MIT"]
        with self.assertRaisesRegex(ToolError, r"(?s)match no finding.*\[d-variable\] src/d.cpp: MS-RL"):
            summarise(scan(files), self.root, INVENTORY)
        self.reviews(REVIEWS + REVIEWS.replace("[b-reference]", "[again]").split("[d-variable]")[0])
        with self.assertRaisesRegex(ToolError, "reviewed twice"):
            summarise(scan(FILES), self.root, INVENTORY)

    def test_non_free_decisions_must_name_a_covering_inventory_entry(self) -> None:
        files = {"src/bridges/hosted.cpp": ["LicenseRef-scancode-proprietary-license"]}
        review = ("[bridge]\ndecision = non-free\nlicences = LicenseRef-scancode-proprietary-license\n"
                  "paths =\n    {path}\n{inventory}reason = A hosted bridge.\n")
        self.reviews(review.format(path="src/bridges/hosted.cpp", inventory="inventory = bridges\n"))
        summary = summarise(scan(files), self.root, INVENTORY)
        self.assertEqual(summary["findings"][0]["inventory"], "bridges")
        cases = {
            "only of one": review.format(path="src/bridges/hosted.cpp", inventory=""),
            "no inventory entry named 'nosuch'": review.format(path="src/bridges/hosted.cpp",
                                                               inventory="inventory = nosuch\n"),
            "does not cover src/other.cpp": review.format(path="src/other.cpp", inventory="inventory = bridges\n"),
        }
        for message, text in cases.items():
            self.reviews(text)
            with self.assertRaisesRegex(ToolError, message, msg=message):
                summarise(scan(files), self.root, INVENTORY)

    def test_scans_without_the_needed_options_are_rejected(self) -> None:
        with self.assertRaisesRegex(ToolError, "--license-references"):
            summarise(scan(FILES, options={"--license": True, "--strip-root": True}), self.root, INVENTORY)
        other = scan(FILES)
        other["headers"][0]["tool_name"] = "something-else"
        with self.assertRaisesRegex(ToolError, "not a ScanCode Toolkit result"):
            summarise(other, self.root, INVENTORY)

    def test_drift_is_described_by_file(self) -> None:
        before = summarise(scan(FILES), self.root, INVENTORY)
        files = dict(FILES)
        files["src/new.py"] = ["Apache-2.0"]
        after = summarise(scan(files), self.root, INVENTORY)
        self.assertIn("+ src/new.py: Apache-2.0", describe_drift(before, after))
        self.assertEqual(describe_drift(after, after), [])


class RepositoryLicenceTests(unittest.TestCase):
    def test_committed_summary_matches_the_pin_and_has_only_reviewed_findings(self) -> None:
        summary = json.loads((REPO / "licences" / "upstream-scan.json").read_text(encoding="utf-8"))
        pin = load_pin(REPO)
        self.assertEqual(summary["upstream"], {"tag": pin.tag, "commit": pin.commit})
        self.assertTrue(all(finding["decision"] in ("false-positive", "reference", "non-free")
                            for finding in summary["findings"]))


if __name__ == "__main__":
    unittest.main()
