# SPDX-FileCopyrightText: 2026 The FOSSberg Terminal contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
# Additional terms under section 7 of the AGPL apply: see ADDITIONAL-TERMS.md
"""Tests for the SBOM generator. Run from the repository root: python3 -m unittest discover -s tests"""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "utils"))

from fossberg_tools.common import ToolError, load_pin  # noqa: E402
from fossberg_tools.sbom import build_sbom, describe_drift, read_bundled, render  # noqa: E402

HASH_A, HASH_B, HASH_C = "a" * 64, "b" * 64, "c" * 64
LIB_JS = "/* lib v1.0.0, MIT */\nwindow.lib = {};\n"

CMAKE = f"""\
set(FINCEPT_QT_VERSION 6.8.3)
find_package(Qt6 ${{_FINCEPT_QT_VER_ARGS}} REQUIRED COMPONENTS
    Widgets Network)
find_package(Qt6 ${{_FINCEPT_QT_VER_ARGS}} QUIET COMPONENTS WebSockets)
find_package(OpenSSL REQUIRED)
include(FetchContent)
FetchContent_Declare(
    md4c
    # A stray ) and the word GIT_TAG in a comment must not confuse the parser
    GIT_REPOSITORY https://github.com/mity/md4c.git
    GIT_TAG        729e6b8b320caa96328968ab27d7db2235e4fb47  # release-0.5.2
    # Nor may a later comment about GIT_TAG change the version label
)
set(FINCEPT_YTDLP_VERSION "2026.03.17" CACHE STRING "Pinned yt-dlp release")
if(WIN32)
    set(FINCEPT_YTDLP_ASSET  "yt-dlp.exe")
    set(FINCEPT_YTDLP_SHA256 "{HASH_A}")
else()
    set(FINCEPT_YTDLP_ASSET  "yt-dlp_linux")
    set(FINCEPT_YTDLP_SHA256 "{HASH_B}")
endif()
set(FINCEPT_YTDLP_URL
    "https://github.com/yt-dlp/yt-dlp/releases/download/${{FINCEPT_YTDLP_VERSION}}/${{FINCEPT_YTDLP_ASSET}}")
file(DOWNLOAD
    "${{FINCEPT_YTDLP_URL}}"
    "${{CMAKE_BINARY_DIR}}/yt-dlp")
"""
SETUP_H = 'static constexpr const char* kPythonVersion = "3.11.9";\nstatic constexpr const char* kUvVersion = "0.7.12";\n'
SETUP_CPP = (
    'const QUrl url(QStringLiteral("https://github.com/astral-sh/uv/releases/download/%1/%2"));\n'
    f'return {{"uv-x86_64-unknown-linux-musl.tar.gz", "uv-x86_64-unknown-linux-musl",\n        "{HASH_C}"}};\n'
)
REQUIREMENTS_A = (
    "# A comment\n"
    "numpy==1.26.4\n"
    "pandas>=2.0,<3  # an inline comment\n"
    "requests[socks]>=2.31\n"
    'torch==2.5.1; sys_platform != "darwin"\n'
    "six\n"
)


class SbomTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name).resolve()
        self.tree = self.tmp / "tree"
        files = {
            "fincept-qt/CMakeLists.txt": CMAKE,
            "fincept-qt/src/python/Setup.h": SETUP_H,
            "fincept-qt/src/python/Setup.cpp": SETUP_CPP,
            "fincept-qt/resources/requirements-a.txt": REQUIREMENTS_A,
            "fincept-qt/resources/requirements-b.txt": "numpy==1.26.4\n",
            "fincept-qt/resources/vendor/lib.js": LIB_JS,
            # Tests may name downloads the terminal never makes; they must not count.
            "fincept-qt/tests/tst_download.cpp": 'auto u = "https://example.invalid/releases/download/1/x";\n',
        }
        for name, content in files.items():
            path = self.tree / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        self.root = self.tmp / "layout"
        (self.root / "sbom").mkdir(parents=True)
        for name in ("upstream.txt", "downloads.ini", "flags.cmake"):
            shutil.copy(REPO / name, self.root / name)
        self.write_bundled({"fincept-qt/resources/vendor/lib.js": LIB_JS})

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def write_bundled(self, entries: dict[str, str]) -> None:
        sections = []
        for path, content in entries.items():
            digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
            sections.append(
                f"[{path}]\nname = lib\nversion = 1.0.0\nlicence = MIT\nsha256 = {digest}\n"
                "evidence = Stated in the file's header.\n"
            )
        (self.root / "sbom" / "bundled.ini").write_text("\n".join(sections), encoding="utf-8")

    def components(self) -> dict[str, dict]:
        return {c["bom-ref"]: c for c in build_sbom(self.tree, self.root)["components"]}

    @staticmethod
    def prop(component: dict, name: str) -> str | None:
        return next((p["value"] for p in component["properties"] if p["name"] == f"fossberg:{name}"), None)

    def test_every_kind_of_dependency_is_listed(self) -> None:
        components = self.components()
        md4c = components["cmake:md4c"]
        self.assertEqual(md4c["version"], "release-0.5.2")
        self.assertEqual(md4c["purl"], "pkg:github/mity/md4c@729e6b8b320caa96328968ab27d7db2235e4fb47")

        ytdlp = components["build-download:yt-dlp"]
        self.assertEqual(ytdlp["scope"], "excluded")
        self.assertEqual([r["hashes"][0]["content"] for r in ytdlp["externalReferences"]], [HASH_A, HASH_B])
        self.assertTrue(ytdlp["externalReferences"][1]["url"].endswith("/2026.03.17/yt-dlp_linux"))

        qt = components["system:Qt6"]
        self.assertEqual((qt["version"], qt["scope"]), ("6.8.3", "required"))
        self.assertEqual(self.prop(qt, "modules"), "Network WebSockets Widgets")

        uv = components["first-run:uv"]
        self.assertEqual(uv["version"], "0.7.12")
        self.assertEqual(uv["externalReferences"][0]["hashes"][0]["content"], HASH_C)
        self.assertEqual(components["first-run:cpython"]["version"], "3.11.9")

        numpy = components["pypi:numpy==1.26.4"]
        self.assertEqual(numpy["purl"], "pkg:pypi/numpy@1.26.4")
        self.assertEqual(self.prop(numpy, "requirements"),
                         "fincept-qt/resources/requirements-a.txt, fincept-qt/resources/requirements-b.txt")
        pandas = components["pypi:pandas>=2.0,<3"]
        self.assertNotIn("version", pandas)
        self.assertEqual(self.prop(components["pypi:requests>=2.31"], "extras"), "socks")
        self.assertEqual(self.prop(components['pypi:torch==2.5.1;sys_platform != "darwin"'], "marker"),
                         'sys_platform != "darwin"')
        self.assertEqual(self.prop(components["pypi:six"], "version-specifier"), "unpinned")

        lib = components["bundled:fincept-qt/resources/vendor/lib.js"]
        self.assertEqual(lib["licenses"], [{"license": {"id": "MIT"}}])

    def test_output_is_deterministic(self) -> None:
        first = render(build_sbom(self.tree, self.root))
        second = render(build_sbom(self.tree, self.root))
        self.assertEqual(first, second)
        sbom = json.loads(first)
        self.assertNotIn("timestamp", sbom["metadata"])
        self.assertEqual(sbom["metadata"]["component"]["version"], load_pin(self.root).version)

    def test_fetchcontent_must_pin_a_commit(self) -> None:
        path = self.tree / "fincept-qt" / "CMakeLists.txt"
        path.write_text(CMAKE.replace("729e6b8b320caa96328968ab27d7db2235e4fb47", "release-0.5.2"))
        with self.assertRaisesRegex(ToolError, "not to a commit"):
            build_sbom(self.tree, self.root)

    def test_fetchcontent_by_url_is_an_error(self) -> None:
        path = self.tree / "fincept-qt" / "CMakeLists.txt"
        path.write_text(CMAKE + "FetchContent_Declare(\n    zlib\n    URL https://example.invalid/zlib.tar.gz\n)\n")
        with self.assertRaisesRegex(ToolError, "zlib is fetched by URL"):
            build_sbom(self.tree, self.root)

    def test_unknown_downloads_are_errors(self) -> None:
        cmake = self.tree / "fincept-qt" / "CMakeLists.txt"
        cmake.write_text(CMAKE + 'file(DOWNLOAD "https://example.invalid/blob.bin" "${OUT}")\n')
        with self.assertRaisesRegex(ToolError, "CMake downloads 'https://example.invalid/blob.bin'"):
            build_sbom(self.tree, self.root)
        cmake.write_text(CMAKE)
        source = self.tree / "fincept-qt" / "src" / "Model.cpp"
        source.write_text('auto u = "https://github.com/x/y/releases/download/1/model.bin";\n')
        with self.assertRaisesRegex(ToolError, "the terminal downloads"):
            build_sbom(self.tree, self.root)

    def test_unsupported_requirements_are_errors(self) -> None:
        requirements = self.tree / "fincept-qt" / "resources" / "requirements-a.txt"
        for line in ("-r other.txt", "pkg @ https://example.invalid/pkg.whl", "git+https://example.invalid/x"):
            requirements.write_text(line + "\n")
            with self.assertRaisesRegex(ToolError, "not a plain requirement", msg=line):
                build_sbom(self.tree, self.root)

    def test_bundled_material_must_be_identified_and_unchanged(self) -> None:
        new = self.tree / "fincept-qt" / "resources" / "vendor" / "other.min.js"
        new.write_text("/* other */\n")
        with self.assertRaisesRegex(ToolError, "other.min.js"):
            build_sbom(self.tree, self.root)
        new.unlink()
        (self.tree / "fincept-qt" / "third_party" / "zlib").mkdir(parents=True)
        (self.tree / "fincept-qt" / "third_party" / "zlib" / "zlib.c").write_text("/* zlib */\n")
        with self.assertRaisesRegex(ToolError, "fincept-qt/third_party/zlib"):
            build_sbom(self.tree, self.root)
        shutil.rmtree(self.tree / "fincept-qt" / "third_party")
        (self.tree / "fincept-qt" / "resources" / "vendor" / "lib.js").write_text(LIB_JS + "// changed\n")
        with self.assertRaisesRegex(ToolError, "has changed"):
            build_sbom(self.tree, self.root)
        (self.tree / "fincept-qt" / "resources" / "vendor" / "lib.js").unlink()
        with self.assertRaisesRegex(ToolError, "not in the tree"):
            build_sbom(self.tree, self.root)

    def test_drift_is_described_by_component(self) -> None:
        before = build_sbom(self.tree, self.root)
        requirements = self.tree / "fincept-qt" / "resources" / "requirements-b.txt"
        requirements.write_text("numpy==1.26.4\nscipy==1.14.1\n")
        after = build_sbom(self.tree, self.root)
        drift = describe_drift(before, after)
        self.assertIn("+ pypi:scipy==1.14.1", drift)
        self.assertEqual(describe_drift(after, after), [])


class RepositorySbomTests(unittest.TestCase):
    def test_bundled_ini_is_valid(self) -> None:
        self.assertEqual(len(read_bundled(REPO / "sbom" / "bundled.ini")), 2)

    def test_committed_sbom_matches_the_pin(self) -> None:
        sbom = json.loads((REPO / "sbom" / "fossberg-terminal.cdx.json").read_text(encoding="utf-8"))
        pin = load_pin(REPO)
        self.assertEqual(sbom["metadata"]["component"]["version"], pin.version)
        properties = {p["name"]: p["value"] for p in sbom["metadata"]["properties"]}
        self.assertEqual(properties["fossberg:upstream-commit"], pin.commit)


if __name__ == "__main__":
    unittest.main()
