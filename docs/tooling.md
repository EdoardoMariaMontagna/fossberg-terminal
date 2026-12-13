<!--
SPDX-FileCopyrightText: 2026 The FOSSberg Terminal contributors
SPDX-License-Identifier: AGPL-3.0-or-later
Additional terms under section 7 of the AGPL apply: see ADDITIONAL-TERMS.md
-->

# Tooling

The tooling turns the Fincept Terminal release pinned in [`upstream.txt`](../upstream.txt) into FOSSberg Terminal source. It needs Python 3.10 or later and Git, and nothing else.

## Quick start

```sh
python3 utils/fossberg.py prepare build/src
```

This command does the following, in order:

1. fetches the pinned upstream commit and verifies it;
2. removes the files in `pruning.list`;
3. applies `patches/series`;
4. replaces upstream's domains with unresolvable ones;
5. checks that none remain.

The `build/` directory is ignored by Git. Run `python3 utils/fossberg.py --help` for every command.

## The steps

| Step | Command | Reads | Guarantees |
|---|---|---|---|
| Fetch | `fetch TREE` | `upstream.txt`, `downloads.ini` | Exactly the pinned commit, with a content digest equal to `tree_sha256` |
| Prune | `prune TREE` | `pruning.list` | Every listed file is removed. If any entry is missing, nothing is removed. |
| Patch | `patch TREE` | `patches/series` | Patches apply cleanly and in order. The first failure stops the run. |
| Substitute | `substitute TREE` | `domain_substitution.list` | No upstream domain is left in any text file. A binary file that contains one is an error. |

`prepare` runs the four steps in this order and finishes with `substitute --verify`. As in ungoogled-chromium, patches are written against the pruned source *before* substitution. A patch author therefore sees upstream's real code.

`check` validates the pin, the lists and the patch headers without touching a tree. `check --online` also confirms that upstream's tag still points to the pinned commit.

## Files

Comments start with `#` in every file.

- **`upstream.txt`**: `tag`, `commit` and `revision`. The release version is the tag without its `v`, then the revision: `4.5.3-1`.
- **`downloads.ini`**: every external source. `[upstream]` has `type = git`, the `url`, and `tree_sha256`. The digest is SHA-256 over each file's path, kind, executable bit and content. It does not depend on Git's object format.
- **`pruning.list`**: one path per line, relative to the root of the upstream tree. A file is added together with whatever makes its removal safe.
- **`domain_substitution.list`**: `<regular expression>#<replacement>`, split at the last `#`. Every replacement must use the `.invalid` top-level domain, which never resolves, and must not match its own rule.
- **`patches/series`**: the patches, in order, relative to `patches/`.
- **`flags.cmake`**: an initial CMake cache, used as `cmake -C flags.cmake ...`.

## Writing a patch

1. Prepare a development tree. It is pruned and patched but not substituted, and committed as "FOSSberg base":

   ```sh
   python3 utils/fossberg.py prepare --dev build/dev
   ```

2. Change the source in `build/dev`.
3. Write the header, then append the diff:

   ```sh
   cat > patches/fossberg/0001-short-name.patch <<'EOF'
   Description: What the patch does, in one sentence.
   Serves: Freedom Policy rule 6; roadmap phase 2
   SPDX-FileCopyrightText: 2026 The FOSSberg Terminal contributors
   SPDX-License-Identifier: AGPL-3.0-or-later
   Additional terms under section 7 of the AGPL apply: see ADDITIONAL-TERMS.md

   EOF
   git -C build/dev diff >> patches/fossberg/0001-short-name.patch
   ```

4. Add `fossberg/0001-short-name.patch` to `patches/series`.
5. Check the patch set, then prepare a fresh tree:

   ```sh
   python3 utils/fossberg.py check
   rm -rf build/src && python3 utils/fossberg.py prepare build/src
   ```

## Moving to a new upstream release

1. In `upstream.txt`, set the new `tag` and the commit it points to, and reset `revision` to 1. For an annotated tag, `git ls-remote --tags <url>` shows the commit on the line ending in `^{}`.
2. Fetch without verification and record the printed digest as `tree_sha256` in `downloads.ini`:

   ```sh
   python3 utils/fossberg.py fetch --no-verify build/new
   ```

3. Confirm the pin, then prepare the fetched tree:

   ```sh
   python3 utils/fossberg.py check --online
   python3 utils/fossberg.py prepare --skip-fetch build/new
   ```

   Fix the pruning entries and patches that no longer apply until this succeeds.

## Limits

- **Substitution is a safety net, not the fix.** A domain built at run time from pieces is not caught. Features that talk to upstream's servers are disabled by patches, and the zero phone-home test (roadmap, phase 1) will catch what both miss.
- **Identifiers change too.** A string such as `support@fincept.in` in a translatable message becomes `support@fincept.invalid`. Qt's translation sources are substituted in the same way, so their keys stay consistent.

## Tests

```sh
python3 -m unittest discover -s tests
```

The tests build a small stand-in upstream repository and need no network access. CI runs `check`, the tests, `check --online` and a full `prepare` on every push and pull request. On pull requests it also runs `dco`, which checks that every commit is signed off (see [CONTRIBUTING.md](../CONTRIBUTING.md)).
