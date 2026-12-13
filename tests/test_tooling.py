# SPDX-FileCopyrightText: 2026 The FOSSberg Terminal contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
# Additional terms under section 7 of the AGPL apply: see ADDITIONAL-TERMS.md
"""Tests for the tooling. Run from the repository root: python3 -m unittest discover -s tests"""

from __future__ import annotations

import difflib
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "utils"))

from fossberg_tools.check import check_repository  # noqa: E402
from fossberg_tools.common import ToolError, load_pin, tree_digest  # noqa: E402
from fossberg_tools.dco import check_sign_offs  # noqa: E402
from fossberg_tools.fetch import download_archive, fetch  # noqa: E402
from fossberg_tools.patches import apply_series, header_problems  # noqa: E402
from fossberg_tools.prepare import prepare  # noqa: E402
from fossberg_tools.prune import prune  # noqa: E402
from fossberg_tools.substitute import read_rules, substitute  # noqa: E402

GIT_ENV = dict(
    os.environ,
    GIT_AUTHOR_NAME="Test", GIT_AUTHOR_EMAIL="test@example.invalid",
    GIT_COMMITTER_NAME="Test", GIT_COMMITTER_EMAIL="test@example.invalid",
    GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
)

API_CPP = (
    'const char* kApi = "https://api.fincept.in/v1";\n'
    'const char* kMail = "support@fincept.in";\n'
    'const char* kAppId = "com.fincept.terminal.core";\n'
    'const char* kOther = "https://notfincept.in/x";\n'
)
UPDATE_CPP = (
    'url1 = "https://github.com/Fincept-Corporation/FinceptTerminal/releases/latest/download/updates.json";\n'
    'url2 = "https://raw.githubusercontent.com/Fincept-Corporation/FinceptTerminal/main/updates.json";\n'
    'url3 = "https://api.github.com/repos/Fincept-Corporation/FinceptTerminal/releases";\n'
    'url4 = "https://github.com/someone-else/project";\n'
)
UPSTREAM_FILES = {
    "src/api.cpp": API_CPP,
    "src/update.cpp": UPDATE_CPP,
    "updates.json": '{"version": "1.0"}\n',
    "README.md": "Visit https://fincept.in.\n",
}
# REUSE-IgnoreStart
PATCH_HEADER = (
    "Description: Test patch.\n"
    "Serves: Freedom Policy rule 7\n"
    "SPDX-License-Identifier: AGPL-3.0-or-later\n\n"
)
# REUSE-IgnoreEnd


def git(*args: str, cwd: Path) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, env=GIT_ENV, check=True, capture_output=True, text=True
    ).stdout


def write_tree(root: Path) -> None:
    for name, content in UPSTREAM_FILES.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    script = root / "scripts" / "run.sh"
    script.parent.mkdir(parents=True, exist_ok=True)
    script.write_text("#!/bin/sh\necho run\n", encoding="utf-8")
    script.chmod(0o755)
    (root / "assets").mkdir(exist_ok=True)
    (root / "assets" / "icon.bin").write_bytes(b"\x89PNG\0\0\x01binary data")


def make_patch(name: str, before: str, after: str) -> str:
    diff = difflib.unified_diff(
        before.splitlines(keepends=True), after.splitlines(keepends=True),
        fromfile=f"a/{name}", tofile=f"b/{name}",
    )
    return PATCH_HEADER + "".join(diff)


class TempCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name).resolve()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def make_upstream(self) -> tuple[Path, str]:
        """A Git repository standing in for upstream; returns its path and commit."""
        upstream = self.tmp / "upstream"
        upstream.mkdir()
        write_tree(upstream)
        git("init", "--quiet", "--initial-branch=main", cwd=upstream)
        git("add", "--all", cwd=upstream)
        git("commit", "--quiet", "--message", "release", cwd=upstream)
        return upstream, git("rev-parse", "HEAD", cwd=upstream).strip()

    def make_layout(self, digest: str, pruning: list[str], patches: dict[str, str]) -> Path:
        """A FOSSberg repository layout with the real rules and flags."""
        root = self.tmp / "layout"
        (root / "patches").mkdir(parents=True)
        (root / "upstream.txt").write_text(f"tag = v1.0.0\ncommit = {'a' * 40}\nrevision = 1\n")
        (root / "downloads.ini").write_text(
            f"[upstream]\ntype = git\nurl = https://example.invalid/upstream.git\ntree_sha256 = {digest}\n"
        )
        (root / "pruning.list").write_text("".join(f"{entry}\n" for entry in pruning))
        shutil.copy(REPO / "domain_substitution.list", root)
        shutil.copy(REPO / "flags.cmake", root)
        (root / "patches" / "series").write_text("".join(f"{name}\n" for name in patches))
        for name, content in patches.items():
            (root / "patches" / name).write_text(content)
        return root

    def plain_tree(self) -> Path:
        tree = self.tmp / "tree"
        tree.mkdir()
        write_tree(tree)
        return tree


class FetchTests(TempCase):
    def test_fetch_checks_out_the_commit_and_digest_matches_source(self) -> None:
        upstream, commit = self.make_upstream()
        dest = self.tmp / "fetched"
        digest = fetch(upstream.as_uri(), commit, dest, None)
        self.assertEqual(digest, tree_digest(upstream))
        self.assertEqual(git("rev-parse", "HEAD", cwd=dest).strip(), commit)
        self.assertTrue(os.access(dest / "scripts" / "run.sh", os.X_OK))

    def test_fetch_rejects_a_wrong_digest(self) -> None:
        upstream, commit = self.make_upstream()
        with self.assertRaisesRegex(ToolError, "does not match the pinned content digest"):
            fetch(upstream.as_uri(), commit, self.tmp / "fetched", "0" * 64)

    def test_fetch_refuses_a_non_empty_destination(self) -> None:
        upstream, commit = self.make_upstream()
        dest = self.tmp / "fetched"
        dest.mkdir()
        (dest / "keep.txt").write_text("work in progress")
        with self.assertRaisesRegex(ToolError, "not empty"):
            fetch(upstream.as_uri(), commit, dest, None)
        self.assertTrue((dest / "keep.txt").exists())


class DownloadTests(TempCase):
    def setUp(self) -> None:
        super().setUp()
        self.source = self.tmp / "archive.tar.gz"
        self.source.write_bytes(b"pretend archive\n" * 1000)
        self.digest = hashlib.sha256(self.source.read_bytes()).hexdigest()

    def test_download_verifies_the_hash(self) -> None:
        dest = self.tmp / "out" / "archive.tar.gz"
        dest.parent.mkdir()
        download_archive(self.source.as_uri(), self.digest, dest)
        self.assertEqual(dest.read_bytes(), self.source.read_bytes())

    def test_a_wrong_hash_leaves_nothing_behind(self) -> None:
        dest = self.tmp / "archive-copy.tar.gz"
        with self.assertRaisesRegex(ToolError, "does not match its pinned SHA-256"):
            download_archive(self.source.as_uri(), "0" * 64, dest)
        self.assertFalse(dest.exists())
        self.assertFalse(dest.with_name(dest.name + ".part").exists())

    def test_an_existing_file_is_not_overwritten(self) -> None:
        with self.assertRaisesRegex(ToolError, "already exists"):
            download_archive(self.source.as_uri(), self.digest, self.source)

    def test_check_validates_every_archive(self) -> None:
        root = self.make_layout("0" * 64, [], {})
        with (root / "downloads.ini").open("a", encoding="utf-8") as handle:
            handle.write("\n[tool]\ntype = archive\npurpose = Test\nurl = http://example.invalid/t.tgz\nsha256 = 1234\n")
        problems = check_repository(root)
        self.assertTrue(any("[tool] needs an https:// 'url'" in problem for problem in problems), problems)


class DigestTests(TempCase):
    def test_digest_ignores_git_but_sees_content_and_exec_bit(self) -> None:
        tree = self.plain_tree()
        original = tree_digest(tree)
        (tree / ".git").mkdir()
        (tree / ".git" / "HEAD").write_text("ref: refs/heads/main\n")
        self.assertEqual(tree_digest(tree), original)
        (tree / "src" / "api.cpp").chmod(0o755)
        changed_mode = tree_digest(tree)
        self.assertNotEqual(changed_mode, original)
        (tree / "src" / "api.cpp").chmod(0o644)
        (tree / "src" / "api.cpp").write_text(API_CPP + "// change\n")
        self.assertNotEqual(tree_digest(tree), original)


class PruneTests(TempCase):
    def test_prune_removes_listed_files(self) -> None:
        tree = self.plain_tree()
        listing = self.tmp / "pruning.list"
        listing.write_text("# comment\nupdates.json\nassets/icon.bin\n")
        prune(tree, listing)
        self.assertFalse((tree / "updates.json").exists())
        self.assertFalse((tree / "assets" / "icon.bin").exists())

    def test_prune_with_a_missing_entry_removes_nothing(self) -> None:
        tree = self.plain_tree()
        listing = self.tmp / "pruning.list"
        listing.write_text("updates.json\nno/such/file\n")
        with self.assertRaisesRegex(ToolError, "no/such/file"):
            prune(tree, listing)
        self.assertTrue((tree / "updates.json").exists())

    def test_prune_rejects_paths_outside_the_tree(self) -> None:
        tree = self.plain_tree()
        (tree / ".git").mkdir()
        (tree / ".git" / "config").write_text("[core]\n")
        (self.tmp / "outside").write_text("not part of the tree\n")
        listing = self.tmp / "pruning.list"
        cases = {
            "../outside": "relative path inside the tree",
            "/etc/hosts": "relative path inside the tree",
            ".git/config": "points into .git",
            "src\\api.cpp": "forward slashes",
        }
        for entry, message in cases.items():
            listing.write_text(entry + "\n")
            with self.assertRaisesRegex(ToolError, message, msg=entry):
                prune(tree, listing)
        self.assertTrue((tree / ".git" / "config").exists())
        self.assertTrue((self.tmp / "outside").exists())


class PatchTests(TempCase):
    def series(self, patches: dict[str, str]) -> Path:
        directory = self.tmp / "patches"
        directory.mkdir()
        (directory / "series").write_text("".join(f"{name}\n" for name in patches))
        for name, content in patches.items():
            (directory / name).write_text(content)
        return directory

    def test_patches_apply_in_order(self) -> None:
        tree = self.plain_tree()
        step1 = API_CPP.replace("kMail", "kLocal = \"http://127.0.0.1\";\nconst char* kMail", 1)
        step2 = step1.replace("127.0.0.1", "localhost")
        directory = self.series({
            "0001-first.patch": make_patch("src/api.cpp", API_CPP, step1),
            "0002-second.patch": make_patch("src/api.cpp", step1, step2),
        })
        applied = apply_series(tree, directory)
        self.assertEqual(len(applied), 2)
        self.assertEqual((tree / "src" / "api.cpp").read_text(), step2)

    def test_a_failing_patch_names_itself(self) -> None:
        tree = self.plain_tree()
        directory = self.series({
            "0001-stale.patch": make_patch("src/api.cpp", API_CPP.replace("v1", "v0"), API_CPP),
        })
        with self.assertRaisesRegex(ToolError, "0001-stale.patch does not apply"):
            apply_series(tree, directory)

    def test_patch_applies_to_a_tree_inside_another_repository(self) -> None:
        outer = self.tmp / "outer"
        outer.mkdir()
        git("init", "--quiet", cwd=outer)
        tree = outer / "build" / "src"
        tree.mkdir(parents=True)
        write_tree(tree)
        changed = API_CPP.replace("v1", "v2")
        directory = self.series({"0001-change.patch": make_patch("src/api.cpp", API_CPP, changed)})
        apply_series(tree, directory)
        self.assertEqual((tree / "src" / "api.cpp").read_text(), changed)

    def test_header_problems_are_reported(self) -> None:
        patch = self.tmp / "bad.patch"
        patch.write_text("Description: no other fields\n\n" + make_patch("x", "a\n", "b\n")[len(PATCH_HEADER):])
        problems = header_problems(patch)
        self.assertIn("header lacks 'Serves:'", problems)
        # REUSE-IgnoreStart
        self.assertIn("header lacks 'SPDX-License-Identifier: AGPL-3.0-or-later'", problems)
        # REUSE-IgnoreEnd


class SubstitutionTests(TempCase):
    def setUp(self) -> None:
        super().setUp()
        self.rules = read_rules(REPO / "domain_substitution.list")

    def test_real_rules_change_upstream_hosts_only(self) -> None:
        tree = self.plain_tree()
        substitute(tree, self.rules)
        api = (tree / "src" / "api.cpp").read_text()
        self.assertIn("https://api.fincept.invalid/v1", api)
        self.assertIn("support@fincept.invalid", api)
        self.assertIn("com.fincept.terminal.core", api)
        self.assertIn("https://notfincept.in/x", api)
        update = (tree / "src" / "update.cpp").read_text()
        self.assertIn("https://github.invalid/Fincept-Corporation/FinceptTerminal/releases", update)
        self.assertIn("https://raw.githubusercontent.invalid/Fincept-Corporation/", update)
        self.assertIn("https://api.github.invalid/repos/Fincept-Corporation/", update)
        self.assertIn("https://github.com/someone-else/project", update)
        self.assertEqual((tree / "assets" / "icon.bin").read_bytes(), b"\x89PNG\0\0\x01binary data")

    def test_substitution_is_idempotent_and_verifiable(self) -> None:
        tree = self.plain_tree()
        self.assertTrue(substitute(tree, self.rules, verify=True).changed)
        first = substitute(tree, self.rules)
        self.assertGreater(sum(first.counts), 0)
        self.assertEqual(substitute(tree, self.rules).changed, {})
        self.assertEqual(substitute(tree, self.rules, verify=True).changed, {})

    def test_verify_changes_nothing(self) -> None:
        tree = self.plain_tree()
        before = tree_digest(tree)
        substitute(tree, self.rules, verify=True)
        self.assertEqual(tree_digest(tree), before)

    def test_binary_files_with_domains_are_errors(self) -> None:
        for payload in (b"\0\0api.fincept.in\0", "\0api.fincept.in".encode("utf-16-le")):
            tree = self.plain_tree()
            (tree / "assets" / "blob.bin").write_bytes(payload)
            with self.assertRaisesRegex(ToolError, "assets/blob.bin"):
                substitute(tree, self.rules)
            shutil.rmtree(tree)

    def test_rules_must_fail_closed_and_be_idempotent(self) -> None:
        listing = self.tmp / "rules.list"
        listing.write_text("example\\.com#example.org\n")
        with self.assertRaisesRegex(ToolError, ".invalid"):
            read_rules(listing)
        listing.write_text("fincept#fincept.invalid\n")
        with self.assertRaisesRegex(ToolError, "matches its own pattern"):
            read_rules(listing)


class CheckAndPrepareTests(TempCase):
    def test_this_repository_is_consistent(self) -> None:
        self.assertEqual(check_repository(REPO), [])
        self.assertEqual(load_pin(REPO).version, load_pin(REPO).tag.removeprefix("v") + "-1")

    def test_check_reports_orphans_and_bad_headers(self) -> None:
        root = self.make_layout("0" * 64, [], {"0001-bad.patch": "Description: x\n\n--- a/x\n+++ b/x\n"})
        (root / "patches" / "stray.patch").write_text(PATCH_HEADER + "--- a/x\n+++ b/x\n")
        problems = check_repository(root)
        self.assertTrue(any("0001-bad.patch: header lacks 'Serves:'" in p for p in problems))
        self.assertTrue(any("stray.patch: not listed" in p for p in problems))

    def test_prepare_end_to_end_and_dev_mode(self) -> None:
        upstream, _ = self.make_upstream()
        changed = API_CPP.replace("v1", "v2")
        root = self.make_layout(
            tree_digest(upstream), ["updates.json"],
            {"0001-change.patch": make_patch("src/api.cpp", API_CPP, changed)},
        )
        silent = lambda message: None  # noqa: E731

        built = self.tmp / "built"
        shutil.copytree(upstream, built, symlinks=True)
        prepare(built, root, skip_fetch=True, log=silent)
        self.assertFalse((built / "updates.json").exists())
        self.assertIn("https://api.fincept.invalid/v2", (built / "src" / "api.cpp").read_text())

        dev = self.tmp / "dev"
        shutil.copytree(upstream, dev, symlinks=True)
        prepare(dev, root, dev=True, skip_fetch=True, log=silent)
        self.assertIn("https://api.fincept.in/v2", (dev / "src" / "api.cpp").read_text())
        self.assertEqual(git("status", "--porcelain", cwd=dev), "")
        self.assertIn("FOSSberg base", git("log", "-1", "--format=%s", cwd=dev))

    def test_prepare_refuses_a_modified_tree(self) -> None:
        upstream, _ = self.make_upstream()
        root = self.make_layout(tree_digest(upstream), [], {})
        (upstream / "src" / "api.cpp").write_text("tampered\n")
        with self.assertRaisesRegex(ToolError, "not pristine"):
            prepare(upstream, root, skip_fetch=True, log=lambda message: None)


class SignOffTests(TempCase):
    def setUp(self) -> None:
        super().setUp()
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        git("init", "--quiet", "--initial-branch=main", cwd=self.repo)
        self.base = self.commit("Base commit, outside the range and not signed off")

    def commit(self, message: str, email: str = "test@example.invalid") -> str:
        subprocess.run(
            ["git", "commit", "--quiet", "--allow-empty", "--message", message],
            cwd=self.repo, env=dict(GIT_ENV, GIT_AUTHOR_EMAIL=email), check=True,
        )
        return git("rev-parse", "HEAD", cwd=self.repo).strip()

    def test_signed_off_commits_pass(self) -> None:
        self.commit("Signed\n\nSigned-off-by: Test <test@example.invalid>")
        self.commit("Address in another case\n\nSigned-off-by: Test <TEST@Example.Invalid>")
        self.assertEqual(check_sign_offs(self.repo, self.base, "HEAD"), (2, []))

    def test_missing_and_foreign_sign_offs_fail(self) -> None:
        unsigned = self.commit("Not signed off")
        foreign = self.commit("Someone else's sign-off\n\nSigned-off-by: Other <other@example.invalid>")
        self.commit("Signed\n\nSigned-off-by: Test <test@example.invalid>")
        total, problems = check_sign_offs(self.repo, self.base, "HEAD")
        self.assertEqual(total, 3)
        reasons = {problem.commit: problem.reason for problem in problems}
        self.assertEqual(set(reasons), {unsigned, foreign})
        self.assertEqual(reasons[unsigned], "no Signed-off-by line")
        self.assertIn("author's address <test@example.invalid>", reasons[foreign])

    def test_merge_commits_are_skipped(self) -> None:
        git("switch", "--quiet", "--create", "side", cwd=self.repo)
        self.commit("On a side branch\n\nSigned-off-by: Test <test@example.invalid>")
        git("switch", "--quiet", "main", cwd=self.repo)
        self.commit("On main\n\nSigned-off-by: Test <test@example.invalid>")
        git("merge", "--quiet", "--no-ff", "--no-edit", "side", cwd=self.repo)
        self.assertEqual(check_sign_offs(self.repo, self.base, "HEAD"), (2, []))

    def test_command_line_explains_how_to_fix(self) -> None:
        self.commit("Not signed off")
        result = subprocess.run(
            [sys.executable, str(REPO / "utils" / "fossberg.py"), "dco", "--repo", str(self.repo), self.base],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("1 of 1 commit(s) are not signed off", result.stderr)
        self.assertIn(f"git rebase --signoff {self.base}", result.stderr)


class CommandLineTests(TempCase):
    def run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(REPO / "utils" / "fossberg.py"), *args],
            capture_output=True, text=True, check=False,
        )

    def test_check_succeeds(self) -> None:
        result = self.run_cli("check")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_verify_fails_on_upstream_domains_without_changing_files(self) -> None:
        tree = self.plain_tree()
        result = self.run_cli("substitute", "--verify", str(tree))
        self.assertEqual(result.returncode, 1)
        self.assertIn("src/api.cpp", result.stdout)
        self.assertIn("api.fincept.in", (tree / "src" / "api.cpp").read_text())

    def test_errors_are_reported_without_a_traceback(self) -> None:
        result = self.run_cli("digest", str(self.tmp / "missing"))
        self.assertEqual(result.returncode, 1)
        self.assertTrue(result.stderr.startswith("error: "), result.stderr)
        self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
