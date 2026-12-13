# SPDX-FileCopyrightText: 2026 The FOSSberg Terminal contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
# Additional terms under section 7 of the AGPL apply: see ADDITIONAL-TERMS.md
"""Check that every commit in a range is signed off under the Developer Certificate of Origin."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from .common import run_git

SIGN_OFF = re.compile(r"^(?P<name>\S.*?)\s*<(?P<email>[^<>\s]+)>$")
# Fields separated by NUL, sign-offs by US, commits by RS.
LOG_FORMAT = "%H%x00%ae%x00%s%x00%(trailers:key=Signed-off-by,valueonly,separator=%x1f)%x1e"


@dataclass(frozen=True)
class Problem:
    commit: str
    subject: str
    reason: str


def check_sign_offs(repo: Path, base: str, head: str) -> tuple[int, list[Problem]]:
    """Return how many commits are in base..head and which of them are not signed off.

    Merge commits are skipped. A commit passes when one of its Signed-off-by
    trailers carries the commit author's e-mail address.
    """
    output = run_git(["log", "--no-merges", f"--format={LOG_FORMAT}", f"{base}..{head}"], cwd=repo)
    records = [record.strip("\n") for record in output.split("\x1e") if record.strip()]
    problems = []
    for record in records:
        commit, author_email, subject, trailers = record.split("\x00")
        emails = set()
        for value in filter(None, (item.strip() for item in trailers.split("\x1f"))):
            match = SIGN_OFF.match(value)
            if match:
                emails.add(match.group("email").lower())
        if not trailers.strip():
            reason = "no Signed-off-by line"
        elif author_email.lower() not in emails:
            reason = f"no Signed-off-by line carries the author's address <{author_email}>"
        else:
            continue
        problems.append(Problem(commit, subject, reason))
    return len(records), problems
