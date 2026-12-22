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
- **`sbom/bundled.ini`**: third-party material that upstream keeps in its own tree, identified by hand and pinned by SHA-256 (see below).
- **`sbom/fossberg-terminal.cdx.json`**: the generated software bill of materials. Do not edit it by hand.

## Software bill of materials

```sh
python3 utils/fossberg.py sbom build/src           # write sbom/fossberg-terminal.cdx.json
python3 utils/fossberg.py sbom build/src --check   # fail if the committed file is out of date
```

The SBOM is a [CycloneDX 1.6](https://cyclonedx.org/specification/overview/) document listing everything the prepared source obtains from elsewhere:

| Category | Where it is found | Pinned by |
|---|---|---|
| `upstream` | `upstream.txt`, `downloads.ini` | Commit and content digest |
| `cmake-fetchcontent` | `FetchContent_Declare` in CMake files | Commit; a tag or URL is an error |
| `build-download` | `file(DOWNLOAD ...)` in CMake files: yt-dlp | SHA-256 per platform. Marked *excluded* while `flags.cmake` turns the download off. |
| `system` | `find_package` in CMake files | Provided by the build environment; Qt's version from CMake |
| `first-run-download` | uv and CPython in the terminal's C++ source | SHA-256 for uv; none upstream for CPython |
| `python` | Every `requirements*.txt` file | Version specifiers, as declared |
| `bundled` | JavaScript files and `third_party/` directories | SHA-256 recorded in `sbom/bundled.ini` |

Every parser stops at what it does not understand: a FetchContent pinned to a tag, an unknown download, a requirement that is not a plain one, or bundled material without an entry in `sbom/bundled.ini`. A changed bundled file stops it too, until someone has checked the new content and updated its entry. The output is deterministic: it has no timestamp, and its serial number derives from its content. When upstream changes a dependency, the change therefore shows up in the pull request's diff. CI fails if the committed file was not regenerated.

## The non-free inventory

[`inventory/non-free.ini`](../inventory/non-free.ini) lists the parts of the upstream source that are not free or break the [Freedom Policy](../FREEDOM-POLICY.md). Each entry records:

- the policy at stake and the anti-features involved;
- the paths and SBOM components concerned;
- what FOSSberg does about it, and in which roadmap phase;
- whether that is still `open` or `done`.

```sh
python3 utils/fossberg.py inventory build/src
```

The command checks the inventory against a prepared tree. Every path of an open entry must still exist, so a file that upstream moves or renames shows up as a problem instead of silently escaping the inventory. Every SBOM reference must name a component of the committed SBOM. A patch that fixes an entry sets it to `done` in the same pull request.

## Blob guard

```sh
python3 utils/fossberg.py guard build/src
```

The guard runs on the **prepared** tree, after substitution, and reports four kinds of finding:

| Class | What it finds |
|---|---|
| `binary` | A file with a NUL byte in its first 8 KiB |
| `minified` | JavaScript or CSS with a line over 1,000 characters, or with `.min.` in its name |
| `generated-data` | A file of at least 100 KiB that sits almost entirely on one line |
| `endpoint` | A host naming Fincept or Quantcept, after a URL scheme or an `@`, that does not end in `.invalid` |

Each finding must be reviewed in [`guard/reviewed.ini`](../guard/reviewed.ini), with one of two decisions:

- `accepted`, with the reason;
- `tracked`, naming the entry of the non-free inventory that deals with it.

Reviews work as follows:

- Files are pinned by SHA-256, so a changed binary must be reviewed again.
- A review that matches nothing is an error.
- A Git LFS pointer is always an error, because it stands for content that the tree does not contain.
- Material identified in `sbom/bundled.ini` is pinned there and not reviewed twice.

Run on the pristine tree, before substitution, the guard reports more than a hundred Fincept hosts. That is the point: it is the second net behind substitution, and it catches a new Fincept domain that no substitution rule covers yet.

## Licence scan

CI scans the prepared source with [ScanCode Toolkit](https://github.com/aboutcode-org/scancode-toolkit), pinned by SHA-256 in `downloads.ini`. The scan takes about 15 minutes. CI then checks the result:

```sh
python3 utils/fossberg.py licences scancode.json           # write licences/upstream-scan.json
python3 utils/fossberg.py licences scancode.json --check   # fail on an unreviewed finding or an outdated summary
```

How each detection is judged:

- A detection is **accepted** when its SPDX expression can be satisfied by the licences in [`licences/accepted.list`](../licences/accepted.list): free, and compatible with AGPL-3.0-or-later. An `OR` needs one accepted alternative; an `AND` needs all of its parts.
- Every other licence in a detection is a **finding**. Each finding must be reviewed in [`licences/reviewed.ini`](../licences/reviewed.ini) as one of:
  - `false-positive`: the words matched are not about licensing;
  - `reference`: the text mentions a licence but is not under it;
  - `non-free`: a real problem. The review names the entry of the non-free inventory that deals with it.
- A review that no longer matches a finding is an error too, so the reviews cannot go stale.

The committed summary lists, for every file in which ScanCode found a licence, the expressions it detected. When upstream adds or changes a licence, the pull request's diff therefore shows it. CI keeps the raw scan as an artifact named `scancode-<commit>` for 30 days; `gh run download` fetches it.

To scan locally, use Linux on x86-64 with Python 3.12. The macOS build of the application needs Rosetta.

```sh
TREE="$PWD/build/src"
python3 utils/fossberg.py download scancode /tmp/scancode.tar.gz
mkdir /tmp/scancode && tar -xzf /tmp/scancode.tar.gz -C /tmp/scancode --strip-components 1
rm -rf "$TREE/.git"
cd /tmp/scancode && ./scancode --license --license-references --strip-root --processes 4 --json /tmp/scan.json "$TREE"
```

## Copyright and licence of this repository

Every file of this repository states its copyright and licence, as the [REUSE Specification](https://reuse.software/spec-3.3/) requires. Most files carry an SPDX header; [`REUSE.toml`](../REUSE.toml) covers the few that cannot. CI runs `reuse lint`, installing REUSE from [`ci/requirements-reuse.txt`](../ci/requirements-reuse.txt), a lock pinned by hash. Example headers that the tooling searches for belong between `REUSE-IgnoreStart` and `REUSE-IgnoreEnd` markers.

## Building

The prepared source is built with [Flatpak](https://flatpak.org/), against the KDE runtime, whose Qt Flathub builds from source. `fossberg.py flatpak` writes the manifest:

- the C++ dependencies come from the SBOM, so they are listed in one place only;
- flatpak-builder fetches them at their pinned commits;
- the build itself runs without network access, so it cannot download anything undeclared.

On Linux, with `flatpak-builder` and `org.kde.Sdk//6.11` and `org.kde.Platform//6.11` installed from Flathub:

```sh
python3 utils/fossberg.py prepare build/src
python3 utils/fossberg.py flatpak build/src --output build/flatpak/manifest.json
flatpak-builder --force-clean --ccache build/flatpak/app build/flatpak/manifest.json
flatpak-builder --run build/flatpak/app build/flatpak/manifest.json \
  env QT_QPA_PLATFORM=offscreen fossberg-terminal --smoke-test
flatpak-builder --run build/flatpak/app build/flatpak/manifest.json \
  env QT_QPA_PLATFORM=offscreen fossberg-terminal --selftest-system-proxy
```

The fourth command is upstream's smoke test: it starts the terminal headless, builds every screen and exits. The last one is FOSSberg's proxy self-test. It points the proxy variables at a stand-in proxy on 127.0.0.1, then checks that requests to other hosts go through it and that loopback is reached directly. No connection leaves the machine.

The manifest keeps upstream's Flatpak permissions with one exception. It drops `--talk-name=org.freedesktop.Flatpak`, which would let the terminal run commands on the host outside its sandbox. The application ID is `io.github.EdoardoMariaMontagna.FOSSbergTerminal`, and the binary is `fossberg-terminal`. The desktop entry, AppStream file and icon are not shipped yet: they come with FOSSberg's icon (roadmap, patch 5d).

**In CI**, the Build workflow runs all of this whenever something the build depends on changes (the lists, the pin, the patches or the tooling), on pushes to `main` and on request.

- **Duration.** A cold build takes about an hour on a hosted runner (41 to 63 minutes so far); with the compiler cache, about 6 minutes.
- **Cache.** The compiler cache is kept between runs, even after a failed or timed-out build, and each run reports how much it saved. A pull request can use the cache of `main`, but not the cache of another pull request.
- **Smoke test and proxy self-test.** `flatpak-builder --run` needs rofiles-fuse, which does not work in the CI container, so CI runs the same commands through `flatpak build --with-appdir`.
- **Pins.** The Flathub CI image is pinned by digest.

## Writing a patch

1. Prepare a development tree. It is pruned and patched but not substituted, and committed as "FOSSberg base":

   ```sh
   python3 utils/fossberg.py prepare --dev build/dev
   ```

2. Change the source in `build/dev`.
3. Write the header, then append the diff:

   <!-- REUSE-IgnoreStart -->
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
   <!-- REUSE-IgnoreEnd -->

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

4. Review every new finding of the [blob guard](#blob-guard) and, once CI has scanned the new release, every new licence finding (see [Licence scan](#licence-scan)). Update the non-free inventory.
5. Regenerate the SBOM and review its diff. Each new or changed dependency is something the new release brings in:

   ```sh
   python3 utils/fossberg.py sbom build/new
   git diff sbom/
   ```

## Limits

- **Substitution is a safety net, not the fix.** A domain built at run time from pieces is not caught. Features that talk to upstream's servers are disabled by patches, and the zero phone-home test (roadmap, phase 1) will catch what both miss.
- **Identifiers change too.** A string such as `support@fincept.in` in a translatable message becomes `support@fincept.invalid`. Qt's translation sources are substituted in the same way, so their keys stay consistent.

## Tests

```sh
python3 -m unittest discover -s tests
```

The tests build a small stand-in upstream repository and need no network access. CI runs `check`, the tests, `check --online` and a full `prepare` on every push and pull request. On pull requests it also runs `dco`, which checks that every commit is signed off (see [CONTRIBUTING.md](../CONTRIBUTING.md)).
