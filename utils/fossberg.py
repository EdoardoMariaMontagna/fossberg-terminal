#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 The FOSSberg Terminal contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
# Additional terms under section 7 of the AGPL apply: see ADDITIONAL-TERMS.md
"""FOSSberg Terminal tooling. Run 'python3 utils/fossberg.py --help' for the commands."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from fossberg_tools.check import check_repository, check_upstream_tag  # noqa: E402
from fossberg_tools.common import REPO_ROOT, ToolError, load_download, load_pin, tree_digest  # noqa: E402
from fossberg_tools.dco import check_sign_offs  # noqa: E402
from fossberg_tools.fetch import download_archive, fetch  # noqa: E402
from fossberg_tools.inventory import INVENTORY_PATH, check_inventory, read_inventory  # noqa: E402
from fossberg_tools import licences as licence_scan  # noqa: E402
from fossberg_tools.guard import GUARD_PATH, check_guard, read_reviews, scan_tree  # noqa: E402
from fossberg_tools import flatpak  # noqa: E402
from fossberg_tools.patches import apply_series  # noqa: E402
from fossberg_tools.prepare import prepare  # noqa: E402
from fossberg_tools.prune import prune  # noqa: E402
from fossberg_tools.sbom import BUNDLED_PATH, SBOM_PATH, build_sbom, describe_drift, read_bundled, render  # noqa: E402
from fossberg_tools.substitute import read_rules, substitute  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="fossberg.py",
        description="Turn the pinned Fincept Terminal release into FOSSberg Terminal source.",
    )
    commands = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    command = commands.add_parser("prepare", help="fetch, prune, patch and substitute, in that order")
    command.add_argument("tree", type=Path, help="directory to create, e.g. build/src")
    command.add_argument("--dev", action="store_true",
                         help="skip substitution and commit the result, for writing patches")
    command.add_argument("--skip-fetch", action="store_true",
                         help="use an existing pristine tree instead of fetching one")

    command = commands.add_parser("fetch", help="fetch the pinned upstream commit and verify it")
    command.add_argument("tree", type=Path)
    command.add_argument("--no-verify", action="store_true",
                         help="do not compare with the pinned content digest (when updating the pin)")

    command = commands.add_parser("download", help="download an archive from downloads.ini and verify it")
    command.add_argument("name", help="section of downloads.ini, e.g. scancode")
    command.add_argument("dest", type=Path, help="file to write")

    command = commands.add_parser("prune", help="remove the files in pruning.list")
    command.add_argument("tree", type=Path)
    command.add_argument("--dry-run", action="store_true", help="only report what would be removed")

    command = commands.add_parser("patch", help="apply patches/series")
    command.add_argument("tree", type=Path)

    command = commands.add_parser("substitute", help="apply domain_substitution.list")
    command.add_argument("tree", type=Path)
    command.add_argument("--verify", action="store_true",
                         help="change nothing; fail if any upstream domain is present")

    command = commands.add_parser("digest", help="print the content digest of a tree")
    command.add_argument("tree", type=Path)

    command = commands.add_parser("check", help="check the lists, the pin and the patches")
    command.add_argument("--online", action="store_true",
                         help="also confirm that upstream's tag still points to the pinned commit")

    command = commands.add_parser("sbom", help="write the CycloneDX SBOM of a prepared tree, or check it")
    command.add_argument("tree", type=Path)
    command.add_argument("--output", type=Path, default=None,
                         help=f"file to write (default: {SBOM_PATH.as_posix()})")
    command.add_argument("--check", action="store_true",
                         help="change nothing; fail if the file differs from what the tree produces")

    command = commands.add_parser("licences", help="summarise a ScanCode licence scan, or check the summary")
    command.add_argument("scan", type=Path, help="ScanCode JSON output (--license --license-references --strip-root)")
    command.add_argument("--output", type=Path, default=None,
                         help=f"file to write (default: {licence_scan.SUMMARY_PATH.as_posix()})")
    command.add_argument("--check", action="store_true",
                         help="change nothing; fail if the file differs from what the scan produces")

    command = commands.add_parser("flatpak", help="write the Flatpak manifest that builds a prepared tree")
    command.add_argument("tree", type=Path)
    command.add_argument("--output", type=Path, default=None,
                         help=f"file to write (default: build/flatpak/{flatpak.APP_ID}.json)")

    command = commands.add_parser("guard", help="fail on unreviewed binary, minified or generated files and upstream hosts")
    command.add_argument("tree", type=Path)

    command = commands.add_parser("inventory", help="check the non-free inventory against a prepared tree")
    command.add_argument("tree", type=Path)

    command = commands.add_parser("dco", help="check that every commit in BASE..HEAD is signed off")
    command.add_argument("base", help="the commit the branch starts from, e.g. origin/main")
    command.add_argument("head", nargs="?", default="HEAD", help="the last commit to check (default: HEAD)")
    command.add_argument("--repo", type=Path, default=REPO_ROOT,
                         help="repository to check (default: this one)")
    return parser


def run(args: argparse.Namespace) -> int:
    root = REPO_ROOT
    if args.command == "prepare":
        prepare(args.tree, root, dev=args.dev, skip_fetch=args.skip_fetch)
    elif args.command == "fetch":
        pin = load_pin(root)
        digest = fetch(pin.url, pin.commit, args.tree, None if args.no_verify else pin.tree_sha256)
        print(f"Fetched {pin.tag} ({pin.commit}).\ntree_sha256 = {digest}")
    elif args.command == "download":
        entry = load_download(root, args.name)
        download_archive(entry["url"], entry["sha256"], args.dest)
        print(f"Downloaded {args.name} to {args.dest}, SHA-256 verified.")
    elif args.command == "prune":
        removed = prune(args.tree, root / "pruning.list", dry_run=args.dry_run)
        verb = "Would remove" if args.dry_run else "Removed"
        print("\n".join(f"{verb} {entry}" for entry in removed) or "Nothing to remove.")
    elif args.command == "patch":
        applied = apply_series(args.tree, root / "patches")
        print(f"Applied {len(applied)} patch(es).")
    elif args.command == "substitute":
        result = substitute(args.tree, read_rules(root / "domain_substitution.list"), verify=args.verify)
        if args.verify:
            for name, count in sorted(result.changed.items()):
                print(f"{name}: {count}")
            if result.changed:
                print(f"error: upstream domains found in {len(result.changed)} file(s)", file=sys.stderr)
                return 1
            print("No upstream domains found.")
        else:
            print(f"Substituted {sum(result.counts)} occurrence(s) in {len(result.changed)} file(s); "
                  f"skipped {result.binary_files} binary file(s).")
    elif args.command == "digest":
        print(tree_digest(args.tree))
    elif args.command == "check":
        problems = check_repository(root)
        if args.online and not problems:
            try:
                check_upstream_tag(load_pin(root))
            except ToolError as error:
                problems.append(str(error))
        for problem in problems:
            print(f"error: {problem}", file=sys.stderr)
        if problems:
            return 1
        print("The patch set is consistent." + (" Upstream's tag matches the pin." if args.online else ""))
    elif args.command == "sbom":
        output = args.output or root / SBOM_PATH
        sbom = build_sbom(args.tree, root)
        if args.check:
            if not output.is_file():
                raise ToolError(f"{output} does not exist; generate it without --check")
            drift = describe_drift(json.loads(output.read_text(encoding="utf-8")), sbom)
            if drift or output.read_text(encoding="utf-8") != render(sbom):
                print("\n".join(drift) or "~ formatting", file=sys.stderr)
                raise ToolError(
                    f"{output} is out of date: regenerate it with 'fossberg.py sbom TREE' and review the diff"
                )
            print(f"{output} is up to date ({len(sbom['components'])} components).")
        else:
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(render(sbom), encoding="utf-8")
            print(f"Wrote {len(sbom['components'])} components to {output}.")
    elif args.command == "licences":
        output = args.output or root / licence_scan.SUMMARY_PATH
        try:
            scan = json.loads(args.scan.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise ToolError(f"cannot read {args.scan}: {error}") from error
        summary = licence_scan.summarise(scan, root, read_inventory(root / INVENTORY_PATH))
        if args.check:
            if not output.is_file():
                raise ToolError(f"{output} does not exist; generate it without --check")
            drift = licence_scan.describe_drift(json.loads(output.read_text(encoding="utf-8")), summary)
            if drift or output.read_text(encoding="utf-8") != licence_scan.render(summary):
                print("\n".join(drift) or "~ formatting", file=sys.stderr)
                raise ToolError(f"{output} is out of date: regenerate it with 'fossberg.py licences SCAN' and review the diff")
            print(f"{output} is up to date: {summary['files-with-licences']} files with licences, "
                  f"{len(summary['findings'])} findings, all reviewed.")
        else:
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(licence_scan.render(summary), encoding="utf-8")
            print(f"Wrote {output}: {summary['files-with-licences']} files with licences, "
                  f"{len(summary['findings'])} findings, all reviewed.")
    elif args.command == "flatpak":
        output = args.output or root / "build" / "flatpak" / f"{flatpak.APP_ID}.json"
        manifest = flatpak.build_manifest(args.tree, root)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(flatpak.render(manifest), encoding="utf-8")
        print(f"Wrote {output}: {flatpak.APP_ID}, KDE runtime {flatpak.RUNTIME_VERSION}.")
    elif args.command == "guard":
        inventory = read_inventory(root / INVENTORY_PATH)
        bundled = set(read_bundled(root / BUNDLED_PATH))
        findings, pointers = scan_tree(args.tree, bundled)
        problems = check_guard(findings, pointers, read_reviews(root / GUARD_PATH, inventory))
        for problem in problems:
            print(f"error: {problem}", file=sys.stderr)
        if problems:
            print(f"Review each finding in {GUARD_PATH.as_posix()} (see docs/tooling.md).", file=sys.stderr)
            return 1
        counts = {}
        for finding in findings:
            counts[finding.kind] = counts.get(finding.kind, 0) + 1
        summary = ", ".join(f"{count} {kind}" for kind, count in sorted(counts.items())) or "none"
        print(f"Every finding of the blob guard is reviewed: {summary}.")
    elif args.command == "inventory":
        entries = read_inventory(root / INVENTORY_PATH)
        problems = check_inventory(entries, args.tree, root / SBOM_PATH)
        for problem in problems:
            print(f"error: {problem}", file=sys.stderr)
        if problems:
            return 1
        open_entries = sum(entry.status == "open" for entry in entries)
        print(f"The inventory matches the tree: {len(entries)} entries, {open_entries} open.")
    elif args.command == "dco":
        total, problems = check_sign_offs(args.repo, args.base, args.head)
        for problem in problems:
            print(f"error: {problem.commit[:12]} {problem.subject}: {problem.reason}", file=sys.stderr)
        if problems:
            print(
                f"{len(problems)} of {total} commit(s) are not signed off. Add the sign-offs with "
                f"'git rebase --signoff {args.base}', then force-push the branch.",
                file=sys.stderr,
            )
            return 1
        print(f"All {total} commit(s) are signed off.")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return run(args)
    except ToolError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
