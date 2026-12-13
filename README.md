<!--
SPDX-FileCopyrightText: 2026 The FOSSberg Terminal contributors
SPDX-License-Identifier: AGPL-3.0-or-later
Additional terms under section 7 of the AGPL apply: see ADDITIONAL-TERMS.md
-->

# FOSSberg Terminal

**A free, local-first trading desk.**

FOSSberg Terminal is a patch set that follows every release of [Fincept Terminal][upstream] and progressively removes the parts that are not free software, the parts that phone home and the parts that tie users to a single vendor's cloud. Think of it as [ungoogled-chromium][ungoogled] for finance.

> **Status: pre-alpha.** There is no code yet. This repository holds the project's founding documents: what we are building, why, and the rules we hold ourselves to. Start with the [roadmap](ROADMAP.md).

## Why

Professional trading software tends to come with strings attached: a mandatory account, usage reports, a vendor cloud that features quietly depend on, data and AI billed through the vendor.

Fincept Terminal is a capable AGPL-licensed terminal. It is native C++ and Qt, it embeds a Python runtime and it has more than twenty broker adapters. Its open edition, however, requires signing in to a Fincept account before it can be used. It also reports usage to Fincept and routes many features through Fincept's own API.

FOSSberg Terminal keeps the interface and the engineering and removes the strings. Power users should be able to bring their own broker accounts, data sources, databases and AI models into one familiar, local interface. They should be able to control it, inspect it and change it, with nothing in between.

## Principles

These are commitments, not aspirations. Every patch is judged against them, as set out in the [Freedom Policy](FREEDOM-POLICY.md).

1. **No account.** The terminal starts and works without signing in to anything.
2. **No phone-home.** No telemetry, no usage reports, no identifying headers. The terminal opens no network connection that the user has not asked for or configured.
3. **No centre.** The project does not run a server of its own and never will. There is no FOSSberg cloud, no FOSSberg account and no FOSSberg subscription.
4. **No proprietary cloud by default.** No remote service is preferred, pre-selected or bundled. Brokers, data vendors and AI providers are chosen and configured by the user, and each one can be replaced.
5. **Free software only in the default build.** Every component is free software, built from its source. No binaries, minified bundles or generated files ship without their source and their generator.
6. **Local first.** Local AI models, local databases, local analytics. Remote services are optional.
7. **Nobody can close it.** There is no CLA and no copyright assignment. Contributors keep their copyright, so no single party, the founder included, holds the rights needed to take the code proprietary.

## How it works

FOSSberg Terminal is not a hard fork. Like ungoogled-chromium, it is a set of small, reviewable patches applied to each upstream release, plus tooling that:

- prunes files that must not ship;
- replaces Fincept domains with unresolvable ones under `.invalid`, so that anything the patches miss fails closed instead of phoning home;
- pins every external download by URL and SHA-256;
- fails the build when upstream adds binaries, minified files or Fincept endpoints;
- runs a *zero phone-home* test, in which the built terminal starts on an isolated network and must not open any connection of its own accord.

Releases are versioned after upstream: `4.5.3-1` is the first FOSSberg revision of Fincept Terminal 4.5.3.

To prepare the source yourself, you need Python 3.10 or later and Git:

```sh
python3 utils/fossberg.py prepare build/src
```

See [docs/tooling.md](docs/tooling.md) for every step and for how to write a patch.

## Licence

FOSSberg Terminal is licensed under the **GNU Affero General Public License, version 3 or (at your option) any later version**. See [LICENSE](LICENSE).

Material added by the FOSSberg Terminal project carries the additional terms permitted by section 7 of the AGPL, set out in [ADDITIONAL-TERMS.md](ADDITIONAL-TERMS.md). Under those terms:

- the founder attribution in [NOTICE](NOTICE) must be preserved;
- modified versions must be marked as different;
- no trade mark rights in the name are granted.

These terms protect the project's identity. They place no restriction on using, studying, sharing or changing the code.

## The name

"FOSSberg" and "FOSSberg Terminal" are not registered trade marks. The [Name Policy](NAME-POLICY.md) sets out how they may be used. In short, you may talk about the project freely, and you should ship a modified version under a name of your own.

FOSSberg Terminal was founded by Edoardo Maria Montagna.

## Relationship with Fincept

FOSSberg Terminal is an independent project. It is not affiliated with, endorsed by or sponsored by Fincept Corporation. "Fincept" and "Fincept Terminal" are trade marks of Fincept Corporation. They are used here only to identify the upstream software that this project modifies.

## Contributing

Contributions are welcome: see [CONTRIBUTING.md](CONTRIBUTING.md). The project is written in British English throughout.

[upstream]: https://github.com/Fincept-Corporation/FinceptTerminal
[ungoogled]: https://github.com/ungoogled-software/ungoogled-chromium
