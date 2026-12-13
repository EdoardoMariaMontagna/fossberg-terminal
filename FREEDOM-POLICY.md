<!--
SPDX-FileCopyrightText: 2026 The FOSSberg Terminal contributors
SPDX-License-Identifier: AGPL-3.0-or-later
Additional terms under section 7 of the AGPL apply: see ADDITIONAL-TERMS.md
-->

# Freedom Policy

This document defines what FOSSberg Terminal means by *free*, and what may and may not ship in its default build. It draws on four sources:

- the [Free Software Definition][fsd];
- the [GNU Free System Distribution Guidelines][fsdg];
- the [Debian Free Software Guidelines][dfsg];
- [F-Droid's anti-features][fdroid].

## The default build

1. **Free software only.** Every component is under a licence that is free by both the Free Software Definition and the Debian guidelines. Where a component is combined with the terminal, its licence must be compatible with AGPL-3.0-or-later.
2. **Built from source.** Every binary is built from its preferred form for modification. Prebuilt executables and libraries, minified or bundled JavaScript and generated data do not ship without their source and the generator that produced them. Build tools such as compilers, CMake and Qt's tools must themselves be free.
3. **Pinned downloads.** Anything fetched during the build is listed in `downloads.ini` with its URL and SHA-256, and is subject to the same rules.
4. **Free assets.** Fonts, icons, sounds, maps and datasets are under free licences, with their sources where applicable.
5. **No account.** No feature of the default build requires an account with anyone.
6. **No tracking.** Nothing is sent anywhere: no telemetry, usage reports, crash reports, identifying headers or unique installation identifiers.
7. **No unrequested connections.** The terminal connects only to destinations the user has configured, and only for purposes the user has enabled. This includes update checks, which stay off unless the user turns them on.
8. **No preferred vendor.** No remote service is pre-selected, bundled or promoted. The user chooses and configures every broker, data source and AI provider, and can replace each one.
9. **No centre.** Nothing depends on a server run by the project, and the project runs none.

## Connecting to third-party services

Brokers, exchanges, data vendors and AI providers are, almost always, proprietary services. Free code may connect to them, in the same way that a free web browser may visit any website, provided that:

- the connector is free software and needs no proprietary client library;
- the user configures it explicitly, with their own credentials;
- the connector declares the relevant anti-features below, and the user sees them before enabling it.

A connector that needs proprietary client software, such as a closed SDK or a binary-only package, does not belong in this repository.

## Anti-features

The labels below are adapted from F-Droid. Extensions and connectors declare them in their manifest, and the interface shows them.

| Anti-feature | Meaning |
|---|---|
| `NonFreeNet` | Relies on a proprietary network service, such as a broker, a data vendor or a cloud AI |
| `TetheredNet` | Relies on a service run by the software's own upstream vendor |
| `NonFreeDep` | Requires non-free software to work |
| `NonFreeAssets` | Contains assets under non-free licences |
| `Tracking` | Reports activity or identifying information to a third party |
| `RestrictedData` | The data obtained is subject to terms that limit its use or redistribution |

Nothing labelled `TetheredNet`, `NonFreeDep`, `NonFreeAssets` or `Tracking` ships in the default build.

## Enforcement

CI checks these rules wherever a machine can: the blob guard, domain substitution, the zero phone-home test and licence scanning. Review covers everything else. A patch that breaks a rule is a bug, whatever else it fixes.

## Exceptions

There are none in the default build. If the rules ever need to change, the change is made to this document, in public, before any code that depends on it.

[fsd]: https://www.gnu.org/philosophy/free-sw.html
[fsdg]: https://www.gnu.org/distros/free-system-distribution-guidelines.html
[dfsg]: https://www.debian.org/social_contract#guidelines
[fdroid]: https://f-droid.org/docs/Anti-Features/
