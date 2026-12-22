<!--
SPDX-FileCopyrightText: 2026 The FOSSberg Terminal contributors
SPDX-License-Identifier: AGPL-3.0-or-later
Additional terms under section 7 of the AGPL apply: see ADDITIONAL-TERMS.md
-->

# Operator deployments

This note answers a question studied before patch 2 of phase 2, local identity: can FOSSberg Terminal run against someone's own infrastructure, alongside the local accounts that are the default? It records what upstream already offers, what is missing and the decisions taken.

An **operator** is whoever deploys the terminal for other people and runs the services it connects to. It may be a firm's IT department, a team running the FOSSberg Hub of phase 6, or a provider offering the terminal as a service.

All upstream paths below refer to Fincept Terminal v4.5.3, the release pinned in [`upstream.txt`](../../upstream.txt).

## Decisions

Taken on 17 December 2026.

1. **Local identity first.** Patch 2 gives the terminal a local identity: no account and no sign-in. It is the default and, for now, the only identity. Its design leaves room for an operator's identity provider later.
2. **No per-service endpoints in the client.** The terminal reaches an operator through one base address. Each operator routes requests to its own back ends in its own infrastructure, for example with a reverse proxy or an API gateway, and designs its network as it sees fit. Routing rules kept in the client would have to be carried through every upstream release; rules kept in a gateway cost the patch set nothing.
3. **Open standards for every connection.** Where the terminal connects to an operator, it uses open, documented standards, so that connecting is simple and nobody depends on one vendor's protocol. The table under [Open standards](#open-standards) lists them.
4. **Nothing points at an operator by default.** Without explicit configuration, the terminal connects to no operator and to no Fincept host. Every Fincept address is replaced by an unresolvable one under `.invalid`, so a call that a patch misses fails closed.

## What upstream already provides

| Seam | Where | What an operator can do with it |
|---|---|---|
| The `api/base_url` and `api/cloud_base_url` settings | [`AppConfig.cpp`][appconfig] | Point every service that talks to "the API" at its own address: chat, macro data, maritime data, news, remote QuantLib, geopolitics, the LLM proxy and sync. Sixteen files read it, and every relative request of the HTTP client resolves against it. |
| System-wide defaults | [`AppSettings.h`][appsettings] | The settings store is opened in user scope, and Qt falls back to the system-wide store for every key the user has not set: `/etc/xdg` on Linux, `HKEY_LOCAL_MACHINE` on Windows, `/Library/Preferences` on macOS. An operator can ship defaults without changing any code. |
| Edition identity | [`EditionIdentity.h`][edition], CMake options `FINCEPT_EDITION_*` | Build an edition with its own name, data folder, settings store, desktop entry and Flatpak id, from CMake options and the packaging files CMake checks them against. |
| Data Sources | [`screens/data_sources`][datasources] | Connectors for relational, time-series and NoSQL databases, data warehouses, streaming interfaces (REST, WebSocket, gRPC, Kafka), cloud storage and files. Connections can be exported and imported. Secrets are left out of the file, or encrypted under a passphrase (PBKDF2 and AES-256-GCM) when the user chooses to include them, so an operator can hand its users a ready file of connections. |
| A base address per AI provider | the `llm_configs` table, [`v002_llm_chat.cpp`][llm] | Point the terminal at an operator's AI gateway. |
| MCP | [`src/mcp`][mcp] | Connect the terminal to an operator's MCP servers. The terminal is also an MCP server for agents on the same machine, bound to 127.0.0.1 and protected by a bearer token. |
| Loopback redirect listeners | [`GoogleDesktopLogin.h`][google], [`RedirectServer.h`][redirect], [`LoopbackGuard.h`][loopback] | Sign in through the browser, with a redirect to a listener on 127.0.0.1 that refuses cross-site requests. This is the shape of OAuth 2.0 for native apps ([RFC 8252][rfc8252]), on which an OpenID Connect sign-in can be built. |
| Environment variables | `FINCEPT_MAP_IMAGERY_HOST`, `FINCEPT_DATA_DIR` | Point the map imagery (NASA GIBS tiles) at a mirror, and keep a separate data folder. Upstream's `FINCEPT_UPDATE_MANIFEST_URL` no longer applies: the terminal does not update itself, and operators distribute updates with their own package management (patch 3). |

## What is missing

1. **Upstream's protocol is not an open standard.** A server behind `api/base_url` must speak Fincept's own API: sign-in, one-time codes, profile, subscription and credits. That API is not documented, changes with upstream releases and includes billing. Under decision 3, FOSSberg will not ask operators to reimplement it.
2. **TLS.** The embedded Python ignores the system's trust store: `requests` and `httpx`, used by some 200 scripts, verify against certifi's bundle. A firm's private certificate authority therefore works for the C++ side but not for the scripts. There are no client certificates for mutual TLS. See [Transport](#transport).
3. **Proxy.** Qt reads no proxy settings unless the application enables the system configuration, which upstream does not do, as its own comment in `PythonSetupManager.cpp` notes. Only the Python set-up reads the proxy environment variables, so behind a proxy the rest of the terminal reaches nothing. See [Transport](#transport).
4. **Enforced settings.** The system-wide values are defaults, and users can override them. Settings an operator can enforce need the policy files of phase 6.
5. **Flatpak.** Where Qt looks for the system-wide store inside the Flatpak sandbox is still to be checked. It may be the runtime's own read-only folder, in which case operators would set defaults through an edition of their own or, later, through a policy file.

## Open standards

| Connection | Standard | Status |
|---|---|---|
| Identity | OpenID Connect on OAuth 2.0: authorisation code with PKCE ([RFC 7636][rfc7636]) and a loopback redirect ([RFC 8252][rfc8252]) | Phase 6. Works with any compliant provider, such as Keycloak, Authentik or a firm's directory, and builds on the loopback listeners above. |
| Transport | TLS with the system's trust store; X.509 client certificates for mutual TLS; the system's proxy configuration | See [Transport](#transport). |
| AI | The OpenAI-compatible chat API | Already supported per provider. It is a de facto interface rather than a formal standard, implemented by free servers such as Ollama, llama.cpp and vLLM, and by most gateways. |
| Tools and agents | Model Context Protocol | Already in upstream. |
| Data | Databases through their native protocols; REST described with OpenAPI; WebSocket; gRPC; Kafka | Already covered by Data Sources. |
| Sync and storage | WebDAV ([RFC 4918][rfc4918]) and S3-compatible object storage | Phase 4. |
| News | RSS and Atom ([RFC 4287][rfc4287]) | Phase 4. |
| Brokers | FIX, or a broker's own published API behind the `IBroker` interface | Phase 5. |
| Configuration | Policy files in JSON, described by a published JSON Schema | Phase 6. |
| FOSSberg Hub | A documented API, described with OpenAPI | Phase 6. |

## Transport

The terminal follows the system for trust and for proxies. It adds no settings of its own until the policy files of phase 6.

**TLS.** FOSSberg implements no trust store, no certificate settings and no pinning. A private certificate authority is installed in the operating system by the user or the operator, with each system's own tools and device management. Trust is the system's job, and code that manages trust on its own is a common source of security flaws. FOSSberg makes sure that every part of the terminal honours the system's store:

- Qt reads the system's store on every platform.
- The embedded Python gets [truststore][truststore] (MIT), which makes Python's `ssl` use the system's store, with patch 8 of phase 2, the locked Python environment.
- Inside the Flatpak sandbox, the host's trust store has to reach the runtime; this is still to be checked.
- Client certificates for mutual TLS come with the policy files of phase 6, which say which certificate to present to which host.

**Proxy.** A small patch enables Qt's system proxy configuration: the system settings on Windows and macOS, including automatic configuration, and the standard `http_proxy`, `https_proxy`, `all_proxy` and `no_proxy` variables on Linux. Qt reads only the lower-case names of the variables. The embedded Python already passes those variables on; `requests` and `httpx` honour them, and `aiohttp` does when a script asks it to (`trust_env`).

- Loopback is never proxied: the MCP server, the redirect listeners and local AI servers such as Ollama. Qt itself reaches `localhost` and 127.0.0.0/8 directly, whatever the settings say. Hosts on the local network, such as an AI server on another machine, follow `no_proxy` like any other host.
- A self-test, `--selftest-system-proxy`, proves both in CI. It uses a stand-in proxy and a stand-in service on 127.0.0.1, so no connection leaves the machine.
- In the Flatpak sandbox, the variables reach the terminal. Desktop proxy settings reach it only through the proxy portal of xdg-desktop-portal, a later step.
- Manual and enforced proxy settings come with the policy files of phase 6.
- It is patch 9 of phase 2, [`0004-follow-system-proxy.patch`](../../patches/fossberg/0004-follow-system-proxy.patch), done right after patch 2, because behind a firm's proxy the terminal otherwise reaches nothing.

## Consequences for the patch set

- **Patch 2, local identity.** The local identity replaces the sign-in, not the network layer. `api/base_url` and the HTTP client's rule of sending credentials only to that host stay as they are.
- **Patch 4, Fincept cloud.** The features that need Fincept's own API are disabled and hidden, as planned. The base address and the HTTP layer stay in place for the FOSSberg Hub and its documented API.
- **Patch 5, rebrand.** Part 5a makes every `FINCEPT_EDITION_*` name a CMake cache variable with FOSSberg's value as its default, because upstream derived them all from `Fincept` prefixes that no option could change. An operator names its own edition by setting them (`-D` or a `-C` file) and by giving the Linux desktop entry, the AppStream file, the Flatpak desktop file and `scripts/fincept_paths.py` the same names, which CMake checks.
- **Phase 6.** OpenID Connect sign-in, client certificates for mutual TLS, manual and enforced proxy settings, and policy files.
- **Transparency.** When an operator configures destinations on its users' behalf, the terminal shows the user where it connects, so that rule 7 of the [Freedom Policy](../../FREEDOM-POLICY.md) holds in substance.

## Constraints

- **Freedom Policy.** An operator's servers are chosen by whoever deploys the terminal, never by the project and never by default (rules 7, 8 and 9).
- **Name Policy.** Nobody may offer the terminal as a hosted service under the FOSSberg name ([Name Policy](../../NAME-POLICY.md)). An operator names its own edition, which the edition identity reduces to a build option.
- **AGPL.** An operator that gives its users a modified build must offer them its source. One that runs a modified terminal for users who reach it over a network, for example on remote desktops, must offer them the source as well (section 13). Servers that do not run FOSSberg code are not affected.

## To check

- Where Qt looks for the system-wide settings store inside the Flatpak sandbox.
- Whether the Flatpak sandbox sees the host's trust store.

[appconfig]: https://github.com/Fincept-Corporation/FinceptTerminal/blob/63a7ed6457d4dbbf6de6c5641e6227dbbe1e9974/fincept-qt/src/core/config/AppConfig.cpp
[appsettings]: https://github.com/Fincept-Corporation/FinceptTerminal/blob/63a7ed6457d4dbbf6de6c5641e6227dbbe1e9974/fincept-qt/src/core/config/AppSettings.h
[edition]: https://github.com/Fincept-Corporation/FinceptTerminal/blob/63a7ed6457d4dbbf6de6c5641e6227dbbe1e9974/fincept-qt/src/core/config/EditionIdentity.h
[datasources]: https://github.com/Fincept-Corporation/FinceptTerminal/tree/63a7ed6457d4dbbf6de6c5641e6227dbbe1e9974/fincept-qt/src/screens/data_sources
[llm]: https://github.com/Fincept-Corporation/FinceptTerminal/blob/63a7ed6457d4dbbf6de6c5641e6227dbbe1e9974/fincept-qt/src/storage/sqlite/migrations/v002_llm_chat.cpp
[mcp]: https://github.com/Fincept-Corporation/FinceptTerminal/tree/63a7ed6457d4dbbf6de6c5641e6227dbbe1e9974/fincept-qt/src/mcp
[google]: https://github.com/Fincept-Corporation/FinceptTerminal/blob/63a7ed6457d4dbbf6de6c5641e6227dbbe1e9974/fincept-qt/src/auth/GoogleDesktopLogin.h
[redirect]: https://github.com/Fincept-Corporation/FinceptTerminal/blob/63a7ed6457d4dbbf6de6c5641e6227dbbe1e9974/fincept-qt/src/trading/auth/RedirectServer.h
[loopback]: https://github.com/Fincept-Corporation/FinceptTerminal/blob/63a7ed6457d4dbbf6de6c5641e6227dbbe1e9974/fincept-qt/src/auth/LoopbackGuard.h
[rfc4287]: https://www.rfc-editor.org/rfc/rfc4287
[rfc4918]: https://www.rfc-editor.org/rfc/rfc4918
[rfc7636]: https://www.rfc-editor.org/rfc/rfc7636
[rfc8252]: https://www.rfc-editor.org/rfc/rfc8252
[truststore]: https://github.com/sethmlarson/truststore
