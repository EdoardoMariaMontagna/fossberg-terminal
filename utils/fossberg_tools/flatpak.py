# SPDX-FileCopyrightText: 2026 The FOSSberg Terminal contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
# Additional terms under section 7 of the AGPL apply: see ADDITIONAL-TERMS.md
"""Write a Flatpak manifest that builds a prepared tree from source, offline, against the KDE runtime.

The C++ dependencies come from the SBOM, so they are listed in one place only;
flatpak-builder fetches each at its pinned commit before the build, which then
runs without network access. Qt comes from the KDE runtime, which Flathub
builds from source. The manifest names the prepared tree by absolute path, so
it is written for one machine and is not committed.
"""

from __future__ import annotations

import json
from pathlib import Path

from .common import REPO_ROOT, ToolError, load_pin
from .sbom import build_sbom

APP_ID = "io.github.EdoardoMariaMontagna.FOSSbergTerminal"
RUNTIME_VERSION = "6.11"

# Upstream's Flatpak permissions, less --talk-name=org.freedesktop.Flatpak,
# which lets an application run commands on the host outside its sandbox, and
# less a reports folder named after Fincept, which the rebrand will revisit.
FINISH_ARGS = [
    "--share=network",
    "--share=ipc",
    "--socket=wayland",
    "--socket=fallback-x11",
    "--device=dri",
    "--socket=pulseaudio",
    "--persist=.local/share",
    "--talk-name=org.freedesktop.Notifications",
    "--talk-name=org.kde.StatusNotifierWatcher",
]

# As in upstream's manifest: development files and upstream's own desktop
# integration, which the rebrand will replace, are not shipped.
CLEANUP = [
    "/include",
    "/lib64",
    "/lib/cmake",
    "/lib/pkgconfig",
    "*.a",
    "/bin/md2html",
    "/share/man",
    "/share/applications/fincept-terminal-community.desktop",
    "/share/metainfo/fincept-terminal-community.appdata.xml",
    "/share/icons/hicolor/256x256/apps/fincept-terminal-community.png",
    "/share/fincept-terminal/uninstall.sh",
    "/share/fincept-terminal/plugins",
]


def fetchcontent_dependencies(sbom: dict) -> list[tuple[str, str, str]]:
    """(name, repository, commit) for every CMake FetchContent component of the SBOM."""
    dependencies = []
    for component in sbom["components"]:
        properties = {p["name"]: p["value"] for p in component.get("properties", [])}
        if properties.get("fossberg:category") != "cmake-fetchcontent":
            continue
        reference = next((r["url"] for r in component.get("externalReferences", []) if r["type"] == "vcs"), "")
        repository, _, commit = reference.partition("#")
        if not repository or commit != properties.get("fossberg:commit"):
            raise ToolError(f"the SBOM has no repository and commit for {component['name']}")
        dependencies.append((component["name"], repository, commit))
    if not dependencies:
        raise ToolError("the SBOM lists no FetchContent dependencies")
    return sorted(dependencies, key=lambda item: item[0].lower())


def build_manifest(tree: Path, root: Path = REPO_ROOT) -> dict:
    """The manifest for building 'tree', a prepared upstream tree."""
    load_pin(root)
    if not (tree / "fincept-qt" / "CMakeLists.txt").is_file():
        raise ToolError(f"{tree} is not a prepared upstream tree")
    dependencies = fetchcontent_dependencies(build_sbom(tree, root))

    configure = [
        "-DCMAKE_BUILD_TYPE=Release",
        "-DCMAKE_INSTALL_PREFIX=/app",
        # As flatpak-builder passes for CMake modules: the runtime looks for
        # libraries in /app/lib, and upstream's cleanup removes /app/lib64.
        "-DCMAKE_INSTALL_LIBDIR=lib",
        # Build against the runtime's Qt, as upstream's own Flatpak does.
        "-DFINCEPT_QT_PIN_MODE=ANY",
        "-DFETCHCONTENT_FULLY_DISCONNECTED=ON",
        *[f"-DFETCHCONTENT_SOURCE_DIR_{name.upper()}=$SRC/vendor/{name.lower()}" for name, _, _ in dependencies],
    ]
    vendored = [
        {"type": "git", "url": repository, "commit": commit, "dest": f"vendor/{name.lower()}"}
        for name, repository, commit in dependencies
    ]

    return {
        "id": APP_ID,
        "runtime": "org.kde.Platform",
        "runtime-version": RUNTIME_VERSION,
        "sdk": "org.kde.Sdk",
        "command": "FinceptTerminal",
        "finish-args": FINISH_ARGS,
        "cleanup": CLEANUP,
        "modules": [
            {
                "name": "fossberg-terminal",
                "buildsystem": "simple",
                "build-options": {
                    "env": {
                        # flatpak-builder --ccache puts a ccache link first in PATH, so
                        # ccache cannot tell that the compiler is GCC. As "other" it
                        # treats GCC like Clang and never reuses the precompiled header,
                        # whose output differs from build to build: every file that
                        # includes it then misses the cache.
                        "CCACHE_COMPILERTYPE": "gcc",
                    },
                },
                "build-commands": [
                    "SRC=$(pwd)\ncmake -C fossberg-flags.cmake -B _build -S fincept-qt -G Ninja " + " ".join(configure),
                    "cmake --build _build --parallel",
                    "cmake --install _build",
                ],
                "sources": [
                    {"type": "dir", "path": str(tree.resolve()), "skip": [".git"]},
                    *vendored,
                    {"type": "file", "path": str((root / "flags.cmake").resolve()),
                     "dest-filename": "fossberg-flags.cmake"},
                ],
            },
        ],
    }


def render(manifest: dict) -> str:
    return json.dumps(manifest, indent=2) + "\n"
