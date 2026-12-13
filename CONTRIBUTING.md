<!--
SPDX-FileCopyrightText: 2026 The FOSSberg Terminal contributors
SPDX-License-Identifier: AGPL-3.0-or-later
Additional terms under section 7 of the AGPL apply: see ADDITIONAL-TERMS.md
-->

# Contributing to FOSSberg Terminal

Thank you for helping. A few rules keep the project free and the patch set maintainable.

## Language

Everything the project writes is in British English: documentation, code comments, commit messages, issues and any user-interface strings that FOSSberg adds.

Do not rewrite upstream's strings only to change their spelling. Qt translations are keyed on the source strings, so a spelling change breaks every translation of that string and adds a conflict at every rebase.

## Licence and copyright: no CLA, no assignment

- By contributing, you license your contribution under AGPL-3.0-or-later, with the [additional terms](ADDITIONAL-TERMS.md) under section 7. Contributions come in under the same terms as the project goes out.
- You keep your copyright. The project asks for no Contributor Licence Agreement and no assignment, and never will.
- Sign off every commit with `git commit -s`. The sign-off certifies the [Developer Certificate of Origin 1.1][dco]. Use a name you are known by and a working e-mail address; GitHub's noreply address is fine.
- CI checks every commit in a pull request for a `Signed-off-by` line carrying the commit author's e-mail address. To check your branch before pushing, run `python3 utils/fossberg.py dco origin/main`. To add missing sign-offs, run `git rebase --signoff origin/main`, then force-push your branch.

## Pull requests

- **Work on a short-lived branch**, in your fork or, if you have write access, in this repository. Name it as you like.
- **One pull request, one intent.** Link it to a roadmap item or an issue. A fix that belongs to no item is welcome too.
- **`main` changes only through pull requests whose checks pass**: the tests, a full prepare of the upstream source and the sign-off check. Nobody pushes to `main` directly, maintainers included.
- **Pull requests are merged with a merge commit.** This keeps every signed-off commit exactly as its author wrote it. Squashing and rebasing on merge are disabled.
- **Milestones** group pull requests by roadmap phase.

## AI-assisted contributions

These are allowed. The person who signs off is responsible for the contribution: they must have reviewed it, understood it and have the right to submit it. Credit the tool in a `Co-authored-by` trailer or in the pull request description.

## How patches are written

[docs/tooling.md](docs/tooling.md#writing-a-patch) gives the commands step by step.

- **One patch, one intent.** A patch that removes telemetry does not also rename a button.
- **Patch at the boundaries.** Prefer a small change at a seam, such as authentication, the HTTP client or the updater, or a CMake option, over deleting large parts of upstream. Deletions conflict at every rebase.
- **Explain yourself.** Every patch has a header that says what it does and why, and names the [Freedom Policy](FREEDOM-POLICY.md) rule or [roadmap](ROADMAP.md) item it serves.
- **Mark new files.** New files carry the SPDX header given in [ADDITIONAL-TERMS.md](ADDITIONAL-TERMS.md#notice-in-source-files).
- **Stay free.** Every patch must comply with the Freedom Policy.

## Upstream

Fincept Terminal's contribution terms make contributions the property of Fincept Corporation. To keep FOSSberg's work under the AGPL, with its contributors' copyright intact, the project does not send substantial patches upstream. Reporting upstream bugs as issues is welcome.

## Security

Report vulnerabilities privately, through **Report a vulnerability** under this repository's *Security* tab, and not in public issues. Broker credentials are at stake.

[dco]: https://developercertificate.org/
