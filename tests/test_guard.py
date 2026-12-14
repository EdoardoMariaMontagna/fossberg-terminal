# SPDX-FileCopyrightText: 2026 The FOSSberg Terminal contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
# Additional terms under section 7 of the AGPL apply: see ADDITIONAL-TERMS.md
"""Tests for the blob guard. Run from the repository root: python3 -m unittest discover -s tests"""

from __future__ import annotations

import hashlib
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "utils"))

from fossberg_tools.common import ToolError  # noqa: E402
from fossberg_tools.guard import check_guard, read_reviews, scan_tree  # noqa: E402
from fossberg_tools.inventory import Entry, read_inventory  # noqa: E402

GENERATED = b'{"rows":[' + b",".join(b'{"x":%d}' % i for i in range(12000)) + b"]}\n"
FILES = {
    "assets/logo.png": b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR",
    "web/app.min.js": b"var a=1;\n",
    "web/bundle.js": b"var b=" + b"1+" * 700 + b"1;\n",
    "web/readable.js": b"function f() {\n  return 1;\n}\n",
    "data/dump.json": GENERATED,
    "data/config.json": b'{"prompt": "' + b"a" * 3000 + b'"}\n',
    "src/client.cpp": (b'auto api = "https://api.newfincept.com/v1";\n'
                       b'auto mail = "support@fincept.invalid";\n'
                       b'auto version = "@FINCEPT_VERSION@";\n'
                       b'auto other = "https://example.org/";\n'),
    "vendor/lib.min.js": b"var c=2;\n",
    "third_party/qzip/qzip.bin": b"\0zip",
}
INVENTORY = [Entry("generated", "Generated data", "open", 2, ("data/",), (), ())]


def sha(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


class GuardTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.tree = self.tmp / "tree"
        for name, content in FILES.items():
            path = self.tree / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        self.bundled = {"vendor/lib.min.js", "third_party/qzip"}
        self.reviews_path = self.tmp / "reviewed.ini"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def scan(self):
        return scan_tree(self.tree, self.bundled)

    def reviews(self, text: str):
        self.reviews_path.write_text(text, encoding="utf-8")
        return read_reviews(self.reviews_path, INVENTORY)

    def full_reviews(self, dump_digest: str | None = None) -> str:
        return f"""\
[logo]
class = binary
decision = accepted
reason = A logo.
items =
    assets/logo.png {sha(FILES["assets/logo.png"])}

[scripts]
class = minified
decision = accepted
reason = Built elsewhere.
items =
    web/app.min.js {sha(FILES["web/app.min.js"])}
    web/bundle.js {sha(FILES["web/bundle.js"])}

[dump]
class = generated-data
decision = tracked
inventory = generated
reason = Tracked.
items =
    data/dump.json {dump_digest or sha(GENERATED)}

[host]
class = endpoint
decision = accepted
reason = A test host.
items =
    src/client.cpp api.newfincept.com
"""

    def test_scan_classifies_files_and_hosts(self) -> None:
        findings, pointers = self.scan()
        found = {(f.kind, f.path) for f in findings}
        self.assertEqual(found, {
            ("binary", "assets/logo.png"),
            ("minified", "web/app.min.js"),
            ("minified", "web/bundle.js"),
            ("generated-data", "data/dump.json"),
            ("endpoint", "src/client.cpp"),
        })
        endpoint = next(f for f in findings if f.kind == "endpoint")
        self.assertEqual(endpoint.detail, "api.newfincept.com")
        self.assertEqual(pointers, [])

    def test_reviewed_findings_pass(self) -> None:
        findings, pointers = self.scan()
        self.assertEqual(check_guard(findings, pointers, self.reviews(self.full_reviews())), [])

    def test_unreviewed_changed_and_stale_are_problems(self) -> None:
        (self.tree / "assets" / "new.ico").write_bytes(b"\0\0\x01\0icon")
        (self.tree / "assets" / "logo.png").write_bytes(FILES["assets/logo.png"] + b"changed")
        (self.tree / "web" / "bundle.js").unlink()
        findings, pointers = self.scan()
        problems = check_guard(findings, pointers, self.reviews(self.full_reviews()))
        self.assertTrue(any(p.startswith("assets/new.ico: unreviewed binary") for p in problems), problems)
        self.assertTrue(any(p.startswith("assets/logo.png: binary file changed since it was reviewed") for p in problems))
        self.assertTrue(any("web/bundle.js (minified) matches no finding" for p in problems), problems)
        self.assertEqual(len(problems), 3, problems)

    def test_an_item_reviewed_twice_is_a_problem(self) -> None:
        duplicate = self.full_reviews() + (
            "\n[logo-again]\nclass = binary\ndecision = accepted\nreason = Again.\n"
            f"items =\n    assets/logo.png {sha(FILES['assets/logo.png'])}\n"
        )
        findings, pointers = self.scan()
        problems = check_guard(findings, pointers, self.reviews(duplicate))
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("assets/logo.png", problems[0])
        self.assertIn("is reviewed twice", problems[0])

    def test_git_lfs_pointers_are_always_problems(self) -> None:
        (self.tree / "assets" / "big.zip").write_bytes(
            b"version https://git-lfs.github.com/spec/v1\noid sha256:" + b"a" * 64 + b"\nsize 123\n")
        findings, pointers = self.scan()
        self.assertEqual(pointers, ["assets/big.zip"])
        problems = check_guard(findings, pointers, self.reviews(self.full_reviews()))
        self.assertEqual(problems, ["assets/big.zip: a Git LFS pointer, not the file's content; the tree is incomplete"])

    def test_tracked_reviews_must_name_a_covering_inventory_entry(self) -> None:
        base = self.full_reviews()
        inventory = INVENTORY + [Entry("elsewhere", "Elsewhere", "open", 2, ("src/",), (), ())]
        cases = {
            "only of one": base.replace("inventory = generated\n", ""),
            "no inventory entry named 'nosuch'": base.replace("inventory = generated", "inventory = nosuch"),
            "does not cover data/dump.json": base.replace("inventory = generated", "inventory = elsewhere"),
        }
        for message, text in cases.items():
            self.reviews_path.write_text(text, encoding="utf-8")
            with self.assertRaisesRegex(ToolError, message, msg=message):
                read_reviews(self.reviews_path, inventory)
        accepted_with_inventory = base.replace("[logo]\nclass = binary\ndecision = accepted\n",
                                               "[logo]\nclass = binary\ndecision = accepted\ninventory = generated\n")
        with self.assertRaisesRegex(ToolError, "only of one"):
            self.reviews(accepted_with_inventory)

    def test_malformed_reviews_are_rejected(self) -> None:
        base = self.full_reviews()
        digest = sha(FILES["assets/logo.png"])
        cases = {
            "class must be one of": base.replace("class = binary", "class = blob"),
            "decision must be one of": base.replace("decision = accepted", "decision = ignored", 1),
            "is not a SHA-256": base.replace(digest, "1234"),
            "each item is": base.replace(f"assets/logo.png {digest}", "assets/logo.png"),
            "relative path inside the tree": base.replace("assets/logo.png", "../logo.png"),
            "lacks \\['reason'\\]": base.replace("reason = A logo.\n", ""),
        }
        for message, text in cases.items():
            with self.assertRaisesRegex(ToolError, message, msg=message):
                self.reviews(text)


class RepositoryGuardTests(unittest.TestCase):
    def test_reviews_of_this_repository_are_valid(self) -> None:
        inventory = read_inventory(REPO / "inventory" / "non-free.ini")
        reviews = read_reviews(REPO / "guard" / "reviewed.ini", inventory)
        self.assertGreaterEqual(sum(len(review.items) for review in reviews), 30)


if __name__ == "__main__":
    unittest.main()
