<!--
SPDX-FileCopyrightText: 2026 The FOSSberg Terminal contributors
SPDX-License-Identifier: AGPL-3.0-or-later
Additional terms under section 7 of the AGPL apply: see ADDITIONAL-TERMS.md
-->

# Roadmap

*Last updated: 13 December 2026. Upstream reference: Fincept Terminal [v4.5.3][tag] (18 November 2026), which the patch set targets, and `main` at [`2ab7fe8`][base] (10 December 2026), which was audited.*

This roadmap explains what FOSSberg Terminal sets out to achieve and in what order. It is a plan, not a promise of dates. Durations are estimates for a small volunteer team.

## Where we start from

Fincept Terminal is a native C++20 and Qt 6 desktop terminal with an embedded Python 3.11 runtime, released under AGPL-3.0-or-later. An audit of upstream `main` at `2ab7fe8` found:

- **A clean source tree.** There are about 5,000 files, no submodules and no compiled libraries or executables in the repository.
- **Non-free or tethering parts that arrive later**, in three ways:
  - at build time: CMake downloads a prebuilt yt-dlp executable;
  - in CI: Qt is installed prebuilt through aqtinstall;
  - at first run: the terminal downloads the uv binary, a standalone CPython build and around 130 packages from PyPI, including binary wheels.
- **A mandatory account.** The terminal shows only its sign-in screen until the user has authenticated against Fincept's API.
- **An open-core model.** According to [upstream's README][readme], Fincept develops a closed-source Enterprise edition daily and publishes the open edition about once a month.
- **Contribution terms that make contributions the property of Fincept Corporation** ([`.github/CONTRIBUTING.md`][contrib]). This is why FOSSberg does not send substantial patches upstream: they would become Fincept's property.

### Inventory

The machine-checked version of this table is [`inventory/non-free.ini`](inventory/non-free.ini): CI fails when one of its paths disappears from upstream or a licence finding is not covered by it.

| Area | What upstream does | FOSSberg action |
|---|---|---|
| Identity | Sign-in to a Fincept account is required ([`WindowFrame_Auth.cpp`][auth]). Google sign-in and MFA go through `api.fincept.in`. | Local profile. Keep the local PIN lock. |
| Telemetry | [`UsageReporter`][usage] sends usage reports while the user is signed in. By its own description, a report covers time per screen, active time, device facts and counts of problems. [`ClientInfo`][clientinfo] adds `X-Fincept-Install` and `X-Fincept-Run` headers to requests to the Fincept API. | Remove entirely. |
| Fincept cloud | The client calls dozens of endpoints on `api.fincept.in` ([`AppConfig.cpp`][appconfig]): a chat and LLM proxy, remote QuantLib, macro data billed in Fincept credits, maritime data, news, entitlements, checkout and support tickets. | Disable and hide, then replace with local equivalents (phase 4). |
| Default AI provider | A database migration adds `fincept-llm` as an LLM provider ([`v002_llm_chat.cpp`][llm]). | No default vendor. Suggest a local endpoint at set-up. |
| Updates | The update feed [`updates.json`][updates] is signed with Fincept's key. | Use our own signed feed, or leave updates to package managers. |
| Downloads | A prebuilt yt-dlp executable is fetched at build time ([`CMakeLists.txt`][cmake]). uv, CPython and wheels are fetched at first run ([`PythonSetupManager.cpp`][pysetup]). | Build from source, use distribution packages, or ship an offline bundle built in CI. |
| Bundled assets | [`klinecharts.min.js`][kline] (Apache-2.0) and a [`web3.js`][web3] bundle of `@solana/web3.js` ship prebuilt. The repository has no package manifest or lockfile to rebuild them. `natural_earth.bin` comes with its generator ([`build_natural_earth.py`][ne]), but not with the public-domain GeoJSON it is built from. | Rebuild the bundles from source with pinned lockfiles. Regenerate the map at build time from pinned downloads. |
| Proprietary bridges | MT4 is reached through [MetaAPI][metaapi] (metaapi.cloud) and MT5 through [TickerAll][tickerall]: hosted services that sit between the user and the broker and hold the account's credentials. TickerAll stands in for the proprietary, Windows-only `MetaTrader5` Python package, which upstream does not use. | Remove from the default build (see phase 5). |
| Third-party data | `yfinance` is subject to Yahoo's terms. Exchange data has redistribution limits, as upstream's README itself warns. | Label with anti-features. Prefer open sources by default. |
| Identity sent to third parties | 37 files, 36 of them Python data scripts, tell third-party services that they are Fincept Terminal, giving a `fincept.in` contact. Examples are [SEC EDGAR][sec] and OpenStreetMap's [Nominatim][nominatim]; both services ask for the contact of whoever makes the requests. | One User-Agent set by the user, with their own contact where a service requires one. |
| Branding | Fincept trade marks, icons, the `com.fincept.terminal.core` installer ID and strings in 11 translations. | Full rebrand, with a separate settings directory so that both terminals can coexist. |
| Alpha Arena | Live mode is geofenced ([`Geofence.h`][geofence]). | Assess before touching: the restriction may exist for regulatory reasons. |

## Phases

### Phase 0: foundations (in progress)

- [x] Repository, licence and founding documents
- [x] [Freedom Policy](FREEDOM-POLICY.md): the written definition of what is not free
- [x] [Name Policy](NAME-POLICY.md) and the [additional terms](ADDITIONAL-TERMS.md) under section 7 of the AGPL
- [x] [Contribution rules](CONTRIBUTING.md): DCO sign-off, no CLA, no assignment
- [x] `main` changes only through pull requests with passing checks; CI checks every sign-off; milestones group work by phase
- [ ] Mirrors on a Forgejo instance, to be decided later

### Phase 1: tooling (about 1–2 months)

The repository layout is modelled on ungoogled-chromium:

```
upstream.txt               upstream tag and commit this revision applies to
patches/series             order in which patches are applied
patches/fossberg/          one patch, one intent
pruning.list               files removed before building
domain_substitution.list   api.fincept.in → api.fincept.invalid, and so on
downloads.ini              every external source, with URL and SHA-256
flags.cmake                CMake options, e.g. FINCEPT_DOWNLOAD_YTDLP=OFF
utils/                     prune, substitute, apply, check
```

- [x] Scripts that fetch, prune, substitute domains and apply the series to a pristine upstream checkout, with tests and CI ([docs/tooling.md](docs/tooling.md))
- [x] Software bill of materials in CycloneDX 1.6: C++ dependencies fetched with FetchContent, build-time and first-run downloads, system libraries, Python requirements and bundled JavaScript, with CI failing when it is out of date ([`sbom/`](sbom/), [docs/tooling.md](docs/tooling.md#software-bill-of-materials))
- [x] Licence scanning: this repository is REUSE-compliant, and ScanCode scans the prepared upstream source, with every finding reviewed ([`licences/`](licences/)). A versioned inventory of non-free parts, checked against the source ([`inventory/non-free.ini`](inventory/non-free.ini)). For v4.5.3, no upstream file is under a non-free licence: the 31 findings are 22 false positives and 9 mere references. What is not free in upstream lies in its services and downloads, not in its licences.
- [x] **Blob guard**: CI fails on any binary, minified file, file of generated data or Fincept host that nobody has reviewed, and on any Git LFS pointer ([`guard/reviewed.ini`](guard/reviewed.ini), [docs/tooling.md](docs/tooling.md#blob-guard)). For v4.5.3 it reviews 36 findings: 19 binaries, 7 files of generated data and 10 links in upstream's README files. Two of them are new inventory entries: the offline map, generated without its source data, and an unused IMF dataflow list.
- [ ] **Zero phone-home test**: the built terminal runs on an isolated network behind a logging proxy. It goes from first start to the dashboard and must open no connection without user action.

### Phase 2: FOSSberg 0.1, "de-Fincepted" (about 2–3 months)

**Build first.** Before any patch, CI builds the prepared source from source and offline, with Flatpak against the KDE runtime, and runs upstream's smoke test. A patch counts as verified only once the terminal still builds and starts. A cold build takes about an hour on a hosted runner and about 6 minutes with the compiler cache, which is kept between runs ([docs/tooling.md](docs/tooling.md#building)).

Patches, in this order:

1. Remove telemetry. This is the first patch because it is small enough to prove the pipeline end to end. **Done** ([`0001-remove-telemetry.patch`](patches/fossberg/0001-remove-telemetry.patch)): the usage reporter never starts, and requests to the Fincept API no longer carry the installation id, the run id or the descriptive User-Agent.
2. Local identity: no sign-in required. **Done** ([`0002-local-identity.patch`](patches/fossberg/0002-local-identity.patch)): the terminal starts as the local identity of the active profile and keeps the PIN lock; a forgotten PIN is reset by erasing it with every saved credential.
3. Neutralise the updater. **Done** ([`0005-neutralise-updater.patch`](patches/fossberg/0005-neutralise-updater.patch)): the terminal never checks Fincept's feed, which the domain substitution did not reach, and leaves updates to the package manager it was installed with.
4. Disable and hide Fincept cloud features, pricing and checkout. Drop the `fincept-llm` provider. In five parts:
   - 4a. No requests to Fincept's API by default. **Done** ([`0006-no-fincept-api-by-default.patch`](patches/fossberg/0006-no-fincept-api-by-default.patch)): the API base address is empty unless an operator sets it, the HTTP client refuses API paths without one before any lookup, and nothing that starts on its own asks Fincept's API, such as the health probe or the symbol sync.
   - 4b. Hide the features that need Fincept's API. **Done** ([`0007-hide-fincept-cloud-features.patch`](patches/fossberg/0007-hide-fincept-cloud-features.patch)): one list, consulted by the screen router, menus, search, dashboard and docs, hides seven screens, six dashboard tiles and the cloud panels inside local screens, until phase 4 brings local replacements.
   - 4c. Remove plans, credits, checkout and the promotions of Fincept's paid editions. **Done** ([`0008-no-plans-or-promotions.patch`](patches/fossberg/0008-no-plans-or-promotions.patch)): nothing offers, prices or promotes Fincept's plans, credits, checkout or its proprietary Enterprise edition, and Plans & Pricing cannot be reached.
   - 4d. Drop the `fincept-llm` provider. **Done** ([`0009-no-default-ai-provider.patch`](patches/fossberg/0009-no-default-ai-provider.patch)): no AI provider is configured by default, Fincept's LLM service is no longer offered or used as a fallback, and every AI feature says when no model is configured and points to the provider settings.
   - 4e. Remove the Crypto Center and Fincept's `$FNCPT` token. **Done** ([`0010-remove-fncpt-token.patch`](patches/fossberg/0010-remove-fncpt-token.patch)): the Crypto Center, the Solana wallet behind it, the token's tiers and fee discount and the "Fincept (Demo)" prediction-market exchange are pruned, and nothing downloads Jupiter's token list at start any more.
5. Rebrand, with a separate settings directory. In four parts:
   - 5a. FOSSberg's own identity. **Done** ([`0011-edition-identity.patch`](patches/fossberg/0011-edition-identity.patch)): the data folder, settings store, app id, desktop id, executable and MCP server name are FOSSberg's, so FOSSberg Terminal and Fincept Terminal can be installed side by side, and FOSSberg no longer takes over Fincept's data folder and settings on its first start.
   - 5b. The visible name: FOSSberg Terminal throughout the interface and its translations.
   - 5c. FOSSberg's own information and legal pages.
   - 5d. FOSSberg's icon, with the desktop entry and AppStream file that use it.
6. Make yt-dlp optional, using the system copy when present.
7. Move proprietary bridges out of the default build.
8. Lock the Python environment for the offline bundle, and make it honour the system's trust store. Upstream's requirements leave 76 of 138 packages as version ranges or unpinned, and CPython is downloaded without a pinned checksum, so today two installations made on different days can differ.
9. Follow the system's proxy settings. Small and independent of the other patches, it comes right after patch 2, because behind a firm's proxy the terminal otherwise reaches nothing ([operator deployments](docs/design/operator-deployments.md#transport)). **Done** ([`0004-follow-system-proxy.patch`](patches/fossberg/0004-follow-system-proxy.patch)): Qt follows the system's settings, loopback is never proxied, and CI checks both with `--selftest-system-proxy`.

**Exit criteria:**
- the zero phone-home test passes;
- no Fincept endpoint is reachable from the build;
- the Linux build is reproducible from source.

**First channel:** Flatpak. Upstream already ships [`packaging/flatpak`][flatpak], and Flathub's build-from-source rules are a useful discipline.

### Phase 3: release train (continuous, from month 3)

- Versions follow upstream: `4.5.3-1`, `4.5.3-2` and so on.
- On each upstream tag, CI:
  1. fetches the release;
  2. prunes and substitutes;
  3. applies the series;
  4. runs the guards;
  5. builds for Linux, macOS and Windows;
  6. runs the zero phone-home test;
  7. drafts a release.

  A patch that no longer applies opens a rebase issue automatically.
- The target is a FOSSberg release within 7–14 days of each upstream tag. Upstream currently ships roughly monthly: 4.5.0 on 1 September, 4.5.1 on 13 October, 4.5.2 on 9 November and 4.5.3 on 18 November 2026.
- Releases are signed with FOSSberg's own keys. macOS notarisation and Windows code signing carry recurring costs that need funding.
- Updates come from package managers. Systems without one, such as Windows and macOS, may get a FOSSberg update feed, signed with FOSSberg's key and off unless the user turns it on.

### Phase 4: local replacements for cloud features (months 4–9)

| Fincept cloud feature | Free, local replacement |
|---|---|
| Chat and LLM proxy | Any OpenAI-compatible endpoint, such as Ollama, llama.cpp server or vLLM; the user's own keys for any cloud provider |
| Remote QuantLib | QuantLib-Python in the embedded runtime |
| News | Local RSS and Atom feeds; VADER sentiment, already bundled upstream |
| Macro data billed in credits | Public APIs: FRED, ECB Data Portal, Eurostat, IMF, OECD |
| Profile sync | Local export and import; optionally, WebDAV or S3 storage run by the user |

### Phase 5: modularity (months 6–12)

Upstream already has the seams, and we use them rather than invent new ones.

- **Brokers.** The [`IBroker`][ibroker] interface becomes the plugin boundary. Most of upstream's adapters target Indian brokers; for European users, only IBKR and Saxo are relevant today. Candidates:
  - [ib_async][ib_async] (BSD-2-Clause) for TWS and IB Gateway;
  - [CCXT][ccxt] (MIT, already a dependency) for crypto exchanges;
  - FIX through QuickFIX for institutional set-ups. Its Apache-1.1-style licence, with an acknowledgement clause and naming restrictions, is generally considered incompatible with the GPL family, so it would run as a separate process.
- **Data.** [`data_connectors.json`][connectors] becomes the basis for declarative data plugins.
  - [OpenBB][openbb] serves as a Python data provider. Its Apache-2.0 licence allows it to be combined with AGPL code.
  - Local databases: DuckDB, SQLite, PostgreSQL or TimescaleDB, QuestDB.
  - Not ArcticDB: its Business Source License is not a free licence.
- **AI and tools.** The MCP subsystem ([`src/mcp`][mcp]) becomes the common bus for AI agents and external tools.
- **Extensions.** Each extension has a manifest with an `anti_features` field, which the interface shows to the user (see the [Freedom Policy](FREEDOM-POLICY.md#anti-features)).
- **Proprietary client software.** Bridges that need it stay out of this repository. Whether any are offered at all, in a separate and clearly labelled repository, will be decided case by case. The project will never ship a proprietary cloud of its own.

### Phase 6: enterprise grade (months 9–18)

- **Security.** Broker credentials in the operating system's keychain (upstream already has `SecureStorage`), order audit logs, a kill switch and risk limits. Upstream's `OrderRiskGate` and `OrderApprovalRule` are the starting point.
- **Centrally manageable builds.** Policy files in the spirit of Chromium's enterprise policies, and packages for device management. Sign-in with OpenID Connect, client certificates for mutual TLS, and manual or enforced proxy settings for operators ([operator deployments](docs/design/operator-deployments.md)).
- **FOSSberg Hub.** An optional, self-hosted hub for teams, with shared watchlists, research notes and an AI gateway, reached through the `api/base_url` setting that upstream already supports. It is run by the team that uses it, never by the project, and the AGPL's network clause applies to it.
- **Record keeping.** Exports that help professional users meet their own record-keeping duties, without the software ever giving investment advice.

### Contingency: hard fork

Code already published under AGPL-3.0-or-later stays free for good. However, Fincept's contribution terms give it ownership of the contributions it receives, so it can publish future versions under other terms, or stop publishing. FOSSberg becomes a hard fork if any of the following happens:

- upstream misses three monthly releases in a row;
- upstream changes the licence of new releases;
- rebasing costs more than the project can sustain.

## Decisions taken

- **Patch at the boundaries rather than delete.** Upstream changes quickly: its macOS installer grew from 81 MB (4.0.3, May 2026) to 271 MB (4.5.3, November 2026). Large deletions conflict at every rebase. Small patches at the seams (authentication, HTTP client, updater) and CMake options that leave modules out of the build do not.
- **Proprietary bridges leave the default build.** They are not kept quietly.
- **Python comes as an offline bundle** built in CI, with online installation as an option.
- **No substantial patches go upstream**, because of upstream's contribution terms. Bug reports to upstream are still welcome.
- **GitHub first.** Mirrors are a later decision.
- **Operators bring their own network; connections use open standards.** A team or provider may run the terminal against its own infrastructure. The client keeps one base address and no per-service endpoints: each operator routes requests in its own gateway. Every connection to an operator uses an open, documented standard, and nothing points at an operator by default ([operator deployments](docs/design/operator-deployments.md)).

## Risks

- **Rebase cost.** Mitigated by small patches, the blob guard and automated rebase issues.
- **Names.** If the project's name is ever challenged, renaming is cheap, because repository redirects keep old links working. "Fincept" is used only to identify the upstream software.
- **Data terms.** Free code does not make data free, so connectors carry labels.
- **Funding.** CI for three operating systems and code-signing certificates cost money.
- **Upstream strategy.** Under an open-core model, some features may only ever appear in the closed edition.

[tag]: https://github.com/Fincept-Corporation/FinceptTerminal/releases/tag/v4.5.3
[base]: https://github.com/Fincept-Corporation/FinceptTerminal/tree/2ab7fe8463a52b2e51937cf69c38739901fdd92a
[readme]: https://github.com/Fincept-Corporation/FinceptTerminal/blob/2ab7fe8463a52b2e51937cf69c38739901fdd92a/README.md
[contrib]: https://github.com/Fincept-Corporation/FinceptTerminal/blob/2ab7fe8463a52b2e51937cf69c38739901fdd92a/.github/CONTRIBUTING.md
[auth]: https://github.com/Fincept-Corporation/FinceptTerminal/blob/2ab7fe8463a52b2e51937cf69c38739901fdd92a/fincept-qt/src/app/WindowFrame_Auth.cpp
[usage]: https://github.com/Fincept-Corporation/FinceptTerminal/blob/2ab7fe8463a52b2e51937cf69c38739901fdd92a/fincept-qt/src/core/telemetry/UsageReporter.h
[clientinfo]: https://github.com/Fincept-Corporation/FinceptTerminal/blob/2ab7fe8463a52b2e51937cf69c38739901fdd92a/fincept-qt/src/core/telemetry/ClientInfo.h
[appconfig]: https://github.com/Fincept-Corporation/FinceptTerminal/blob/2ab7fe8463a52b2e51937cf69c38739901fdd92a/fincept-qt/src/core/config/AppConfig.cpp
[llm]: https://github.com/Fincept-Corporation/FinceptTerminal/blob/2ab7fe8463a52b2e51937cf69c38739901fdd92a/fincept-qt/src/storage/sqlite/migrations/v002_llm_chat.cpp
[updates]: https://github.com/Fincept-Corporation/FinceptTerminal/blob/2ab7fe8463a52b2e51937cf69c38739901fdd92a/updates.json
[cmake]: https://github.com/Fincept-Corporation/FinceptTerminal/blob/2ab7fe8463a52b2e51937cf69c38739901fdd92a/fincept-qt/CMakeLists.txt#L4661
[pysetup]: https://github.com/Fincept-Corporation/FinceptTerminal/blob/2ab7fe8463a52b2e51937cf69c38739901fdd92a/fincept-qt/src/python/PythonSetupManager.cpp
[kline]: https://github.com/Fincept-Corporation/FinceptTerminal/blob/2ab7fe8463a52b2e51937cf69c38739901fdd92a/fincept-qt/resources/charts/vendor/klinecharts.min.js
[web3]: https://github.com/Fincept-Corporation/FinceptTerminal/blob/2ab7fe8463a52b2e51937cf69c38739901fdd92a/fincept-qt/resources/wallet/vendor/web3.js
[ne]: https://github.com/Fincept-Corporation/FinceptTerminal/blob/2ab7fe8463a52b2e51937cf69c38739901fdd92a/fincept-qt/resources/maps/build_natural_earth.py
[metaapi]: https://github.com/Fincept-Corporation/FinceptTerminal/tree/2ab7fe8463a52b2e51937cf69c38739901fdd92a/fincept-qt/src/trading/brokers/metaapi
[tickerall]: https://github.com/Fincept-Corporation/FinceptTerminal/tree/2ab7fe8463a52b2e51937cf69c38739901fdd92a/fincept-qt/src/trading/brokers/tickerall
[sec]: https://github.com/Fincept-Corporation/FinceptTerminal/blob/2ab7fe8463a52b2e51937cf69c38739901fdd92a/fincept-qt/scripts/sec_data.py
[nominatim]: https://github.com/Fincept-Corporation/FinceptTerminal/blob/2ab7fe8463a52b2e51937cf69c38739901fdd92a/fincept-qt/scripts/nominatim_data.py
[geofence]: https://github.com/Fincept-Corporation/FinceptTerminal/blob/2ab7fe8463a52b2e51937cf69c38739901fdd92a/fincept-qt/src/screens/alpha_arena/panels/Geofence.h
[flatpak]: https://github.com/Fincept-Corporation/FinceptTerminal/tree/2ab7fe8463a52b2e51937cf69c38739901fdd92a/fincept-qt/packaging/flatpak
[ibroker]: https://github.com/Fincept-Corporation/FinceptTerminal/blob/2ab7fe8463a52b2e51937cf69c38739901fdd92a/fincept-qt/src/trading/BrokerInterface.h
[connectors]: https://github.com/Fincept-Corporation/FinceptTerminal/blob/2ab7fe8463a52b2e51937cf69c38739901fdd92a/fincept-qt/resources/data_connectors.json
[mcp]: https://github.com/Fincept-Corporation/FinceptTerminal/tree/2ab7fe8463a52b2e51937cf69c38739901fdd92a/fincept-qt/src/mcp
[ib_async]: https://github.com/ib-api-reloaded/ib_async
[ccxt]: https://github.com/ccxt/ccxt
[openbb]: https://github.com/OpenBB-finance/OpenBB
