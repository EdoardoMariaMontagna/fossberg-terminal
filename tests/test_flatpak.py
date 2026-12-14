# SPDX-FileCopyrightText: 2026 The FOSSberg Terminal contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
# Additional terms under section 7 of the AGPL apply: see ADDITIONAL-TERMS.md
"""Tests for the Flatpak manifest generator. Run from the repository root: python3 -m unittest discover -s tests"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "utils"))

from fossberg_tools import flatpak  # noqa: E402
from fossberg_tools.common import ToolError  # noqa: E402


def component(name: str, repository: str, commit: str, category: str = "cmake-fetchcontent") -> dict:
    return {
        "name": name,
        "externalReferences": [{"type": "vcs", "url": f"{repository}#{commit}"}],
        "properties": [{"name": "fossberg:category", "value": category},
                       {"name": "fossberg:commit", "value": commit}],
    }


SBOM = {"components": [
    component("QXlsx", "https://github.com/QtExcel/QXlsx.git", "a" * 40),
    component("md4c", "https://github.com/mity/md4c.git", "b" * 40),
    component("Fincept Terminal", "https://github.com/Fincept-Corporation/FinceptTerminal.git", "c" * 40, "upstream"),
]}


class ManifestTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tree = Path(self._tmp.name) / "src"
        (self.tree / "fincept-qt").mkdir(parents=True)
        (self.tree / "fincept-qt" / "CMakeLists.txt").write_text("project(FinceptTerminal)\n")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def manifest(self, sbom: dict = SBOM) -> dict:
        with mock.patch.object(flatpak, "build_sbom", return_value=sbom):
            return flatpak.build_manifest(self.tree, REPO)

    def test_dependencies_come_from_the_sbom_and_build_offline(self) -> None:
        manifest = self.manifest()
        self.assertEqual((manifest["runtime"], manifest["runtime-version"]), ("org.kde.Platform", flatpak.RUNTIME_VERSION))
        md4c_module, main = manifest["modules"]
        self.assertEqual(md4c_module["sources"], [{"type": "git", "url": "https://github.com/mity/md4c.git",
                                                   "commit": "b" * 40}])
        configure = main["build-commands"][0]
        self.assertIn("-C fossberg-flags.cmake", configure)
        self.assertIn("-DFETCHCONTENT_FULLY_DISCONNECTED=ON", configure)
        self.assertIn("-DFINCEPT_QT_PIN_MODE=ANY", configure)
        self.assertIn("-DFETCHCONTENT_SOURCE_DIR_QXLSX=$SRC/vendor/qxlsx", configure)
        self.assertIn("-DFETCHCONTENT_SOURCE_DIR_MD4C=$SRC/vendor/md4c", configure)
        self.assertNotIn("YTDLP_EXE", configure)
        sources = main["sources"]
        self.assertEqual(sources[0], {"type": "dir", "path": str(self.tree.resolve()), "skip": [".git"]})
        self.assertEqual([s.get("dest") for s in sources[1:-1]], ["vendor/md4c", "vendor/qxlsx"])
        self.assertEqual(sources[-1]["dest-filename"], "fossberg-flags.cmake")
        self.assertTrue(Path(sources[-1]["path"]).samefile(REPO / "flags.cmake"))

    def test_no_permission_to_run_commands_on_the_host(self) -> None:
        self.assertNotIn("--talk-name=org.freedesktop.Flatpak", self.manifest()["finish-args"])

    def test_output_is_deterministic(self) -> None:
        self.assertEqual(flatpak.render(self.manifest()), flatpak.render(self.manifest()))
        json.loads(flatpak.render(self.manifest()))

    def test_inconsistent_inputs_are_errors(self) -> None:
        without_md4c = {"components": [c for c in SBOM["components"] if c["name"] != "md4c"]}
        with self.assertRaisesRegex(ToolError, "no md4c"):
            self.manifest(without_md4c)
        mismatched = json.loads(json.dumps(SBOM))
        mismatched["components"][0]["properties"][1]["value"] = "d" * 40
        with self.assertRaisesRegex(ToolError, "no repository and commit for QXlsx"):
            self.manifest(mismatched)
        with self.assertRaisesRegex(ToolError, "no FetchContent dependencies"):
            self.manifest({"components": [SBOM["components"][2]]})
        (self.tree / "fincept-qt" / "CMakeLists.txt").unlink()
        with self.assertRaisesRegex(ToolError, "not a prepared upstream tree"):
            self.manifest()


class RepositoryManifestTests(unittest.TestCase):
    def test_the_committed_sbom_yields_every_fetchcontent_dependency(self) -> None:
        sbom = json.loads((REPO / "sbom" / "fossberg-terminal.cdx.json").read_text(encoding="utf-8"))
        names = [name for name, _, _ in flatpak.fetchcontent_dependencies(sbom)]
        self.assertEqual(names, ["ed25519", "md4c", "QGeoView", "QtADS", "QXlsx"])


if __name__ == "__main__":
    unittest.main()
