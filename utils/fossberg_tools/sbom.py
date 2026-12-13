# SPDX-FileCopyrightText: 2026 The FOSSberg Terminal contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
# Additional terms under section 7 of the AGPL apply: see ADDITIONAL-TERMS.md
"""Build a CycloneDX software bill of materials (SBOM) for a prepared upstream tree.

Most components are discovered by parsing upstream's own declarations: CMake's
FetchContent, find_package and file(DOWNLOAD), the uv and CPython versions the
terminal downloads on first run, and the Python requirement files. Material
that upstream keeps inside its tree is identified by hand in sbom/bundled.ini.
Every parser stops at what it does not understand, so the SBOM cannot silently
miss a dependency.
"""

from __future__ import annotations

import configparser
import hashlib
import json
import os
import re
import uuid
from pathlib import Path

from .common import HEX40, HEX64, REPO_ROOT, ToolError, load_pin, read_list, tree_digest

SPEC_VERSION = "1.6"
SBOM_PATH = Path("sbom") / "fossberg-terminal.cdx.json"
BUNDLED_PATH = Path("sbom") / "bundled.ini"
PROJECT_URL = "https://github.com/EdoardoMariaMontagna/fossberg-terminal"
# Stated in upstream's README; it is also FOSSberg Terminal's licence.
LICENCE = "AGPL-3.0-or-later"

CATEGORY_ORDER = ["upstream", "cmake-fetchcontent", "build-download", "system", "first-run-download",
                  "python", "bundled"]


def _property(name: str, value: str) -> dict[str, str]:
    return {"name": f"fossberg:{name}", "value": value}


def _licences(expression: str) -> list[dict]:
    if not expression:
        return []
    if re.fullmatch(r"[A-Za-z0-9.+-]+", expression):
        return [{"license": {"id": expression}}]
    return [{"expression": expression}]


def _github_purl(url: str, version: str) -> str | None:
    match = re.fullmatch(r"https://github\.com/([^/]+)/([^/]+?)(?:\.git)?/?", url)
    return f"pkg:github/{match.group(1)}/{match.group(2)}@{version}" if match else None


def _walk(tree: Path):
    for directory, dirnames, filenames in os.walk(tree):
        dirnames[:] = sorted(name for name in dirnames if name != ".git")
        for name in sorted(filenames):
            yield Path(directory) / name


def _where(path: Path, tree: Path, line: int | None = None) -> str:
    relative = path.relative_to(tree).as_posix()
    return f"{relative}:{line}" if line else relative


# ── CMake ────────────────────────────────────────────────────────────────────

def strip_cmake_comment(line: str) -> str:
    """Remove a CMake line comment, keeping any '#' inside double quotes."""
    in_quotes = escaped = False
    for index, char in enumerate(line):
        if escaped:
            escaped = False
        elif char == "\\":
            escaped = True
        elif char == '"':
            in_quotes = not in_quotes
        elif char == "#" and not in_quotes:
            return line[:index]
    return line


def cmake_files(tree: Path) -> list[Path]:
    return [path for path in _walk(tree) if path.name == "CMakeLists.txt" or path.suffix == ".cmake"]


DECLARE = re.compile(r"(?i)\bFetchContent_Declare\s*\(")


def parse_fetchcontent(path: Path, tree: Path) -> list[dict]:
    """Components for every FetchContent_Declare in a CMake file. Each must be pinned to a commit."""
    lines = path.read_text(encoding="utf-8").splitlines()
    components = []
    number = 0
    while number < len(lines):
        code = strip_cmake_comment(lines[number])
        match = DECLARE.search(code)
        if not match:
            number += 1
            continue
        start = number
        body = [(number, code[match.end():], lines[number])]
        depth = 1 + body[0][1].count("(") - body[0][1].count(")")
        while depth > 0:
            number += 1
            if number >= len(lines):
                raise ToolError(f"{_where(path, tree, start + 1)}: unterminated FetchContent_Declare")
            code = strip_cmake_comment(lines[number])
            depth += code.count("(") - code.count(")")
            body.append((number, code, lines[number]))
        text = " ".join(code for _, code, _ in body)
        tokens = text[: text.rfind(")")].split()
        where = _where(path, tree, start + 1)
        if not tokens:
            raise ToolError(f"{where}: FetchContent_Declare without a name")
        name, arguments = tokens[0], tokens[1:]
        if "URL" in arguments:
            raise ToolError(f"{where}: {name} is fetched by URL; teach the SBOM generator about it")

        def value(keyword: str) -> str:
            if keyword not in arguments or arguments.index(keyword) + 1 >= len(arguments):
                raise ToolError(f"{where}: {name} has no {keyword}")
            return arguments[arguments.index(keyword) + 1].strip('"')

        repository, commit = value("GIT_REPOSITORY"), value("GIT_TAG")
        if not HEX40.fullmatch(commit):
            raise ToolError(f"{where}: {name} is pinned to '{commit}', not to a commit")
        # The version label is the comment on the line whose code sets GIT_TAG.
        label = ""
        for _, code, raw in body:
            if re.search(r"\bGIT_TAG\b", code) and raw[len(code):].startswith("#"):
                label = raw[len(code) + 1:].strip()
        component = {
            "type": "library",
            "bom-ref": f"cmake:{name}",
            "name": name,
            "version": label or commit,
            "externalReferences": [{"type": "vcs", "url": f"{repository}#{commit}"}],
            "properties": [_property("category", "cmake-fetchcontent"), _property("commit", commit),
                           _property("declared-in", where)],
        }
        purl = _github_purl(repository, commit)
        if purl:
            component["purl"] = purl
        components.append(component)
        number += 1
    return components


def parse_find_packages(files: list[Path], tree: Path) -> list[dict]:
    """One component per package found with find_package: provided by the build environment."""
    packages: dict[str, dict] = {}
    qt_version = ""
    pattern = re.compile(r"(?i)\bfind_package\s*\(([^)]*)\)")
    for path in files:
        text = "\n".join(strip_cmake_comment(line) for line in path.read_text(encoding="utf-8").splitlines())
        found = re.search(r"\bset\(\s*FINCEPT_QT_VERSION\s+([0-9.]+)\s*\)", text)
        if found:
            qt_version = found.group(1)
        for match in pattern.finditer(text):
            tokens = match.group(1).split()
            name = tokens[0]
            entry = packages.setdefault(name, {"modules": set(), "required": False, "where": []})
            entry["where"].append(_where(path, tree, text.count("\n", 0, match.start()) + 1))
            entry["required"] |= "REQUIRED" in tokens
            if "COMPONENTS" in tokens:
                entry["modules"].update(
                    token for token in tokens[tokens.index("COMPONENTS") + 1:]
                    if not token.isupper() and not token.startswith("$")
                )
    components = []
    for name, entry in packages.items():
        component = {
            "type": "library",
            "bom-ref": f"system:{name}",
            "name": name,
            "scope": "required" if entry["required"] else "optional",
            "properties": [_property("category", "system"), _property("provided-by", "build environment"),
                           _property("declared-in", ", ".join(entry["where"]))],
        }
        if name == "Qt6" and qt_version:
            component["version"] = qt_version
        if entry["modules"]:
            component["properties"].append(_property("modules", " ".join(sorted(entry["modules"]))))
        components.append(component)
    return components


def parse_build_downloads(files: list[Path], tree: Path, flags: Path) -> list[dict]:
    """The yt-dlp executable CMake downloads at configure time; any other download is an error."""
    components = []
    for path in files:
        text = "\n".join(strip_cmake_comment(line) for line in path.read_text(encoding="utf-8").splitlines())
        for match in re.finditer(r"(?i)\bfile\s*\(\s*DOWNLOAD\s+\"?([^\"\s)]+)", text):
            where = _where(path, tree, text.count("\n", 0, match.start()) + 1)
            if match.group(1) != "${FINCEPT_YTDLP_URL}":
                raise ToolError(f"{where}: CMake downloads '{match.group(1)}'; teach the SBOM generator about it")
            version = re.search(r'set\(FINCEPT_YTDLP_VERSION\s+"([^"]+)"', text)
            url = re.search(r'set\(FINCEPT_YTDLP_URL\s+"([^"]+)"', text)
            assets = re.findall(
                r'set\(FINCEPT_YTDLP_ASSET\s+"([^"]+)"\)\s*set\(FINCEPT_YTDLP_SHA256\s+"([0-9a-f]{64})"\)', text
            )
            if not (version and url and assets):
                raise ToolError(f"{where}: cannot read yt-dlp's version, URL and checksums")
            references = []
            for asset, digest in assets:
                address = url.group(1).replace("${FINCEPT_YTDLP_VERSION}", version.group(1))
                address = address.replace("${FINCEPT_YTDLP_ASSET}", asset)
                references.append({"type": "distribution", "url": address,
                                   "hashes": [{"alg": "SHA-256", "content": digest}]})
            disabled = re.search(r"set\(\s*FINCEPT_DOWNLOAD_YTDLP\s+OFF\b", flags.read_text(encoding="utf-8"))
            component = {
                "type": "application",
                "bom-ref": "build-download:yt-dlp",
                "name": "yt-dlp",
                "version": version.group(1),
                "purl": f"pkg:github/yt-dlp/yt-dlp@{version.group(1)}",
                "externalReferences": references,
                "properties": [_property("category", "build-download"), _property("declared-in", where)],
            }
            if disabled:
                component["scope"] = "excluded"
                component["properties"].append(_property("status", "not downloaded: flags.cmake sets FINCEPT_DOWNLOAD_YTDLP OFF"))
            components.append(component)
    return components


# ── First-run downloads ──────────────────────────────────────────────────────

UV_URL = "https://github.com/astral-sh/uv/releases/download/%1/%2"


def parse_first_run_downloads(tree: Path) -> list[dict]:
    """uv and CPython, which the terminal downloads on first run."""
    # The application's own sources: tests may mention download URLs that the terminal never fetches.
    sources = [path for path in _walk(tree)
               if path.suffix in (".cpp", ".h") and "src" in path.relative_to(tree).parts]
    texts = {path: path.read_text(encoding="utf-8", errors="replace") for path in sources}
    releases = set()
    for path, text in texts.items():
        for literal in re.findall(r'"(https://[^"]*/releases/download/[^"]*)"', text):
            if literal != UV_URL:
                raise ToolError(f"{_where(path, tree)}: the terminal downloads '{literal}'; teach the SBOM generator about it")
            releases.add(path)
    if not releases:
        raise ToolError("cannot find where the terminal downloads uv; teach the SBOM generator about the change")
    joined = "\n".join(texts[path] for path in sorted(texts))
    uv_version = re.search(r'kUvVersion\s*=\s*"([^"]+)"', joined)
    python_version = re.search(r'kPythonVersion\s*=\s*"([^"]+)"', joined)
    assets = re.findall(r'\{\s*"(uv-[^"]+\.(?:zip|tar\.gz))",\s*"[^"]+",\s*"([0-9a-f]{64})"\s*\}', joined)
    if not (uv_version and python_version and assets):
        raise ToolError("cannot read the uv and CPython versions or uv's checksums from the terminal's source")
    where = ", ".join(_where(path, tree) for path in sorted(releases))
    uv = {
        "type": "application",
        "bom-ref": "first-run:uv",
        "name": "uv",
        "version": uv_version.group(1),
        "purl": f"pkg:github/astral-sh/uv@{uv_version.group(1)}",
        "externalReferences": [
            {"type": "distribution",
             "url": UV_URL.replace("%1", uv_version.group(1)).replace("%2", asset),
             "hashes": [{"alg": "SHA-256", "content": digest}]}
            for asset, digest in sorted(assets)
        ],
        "properties": [_property("category", "first-run-download"), _property("declared-in", where)],
    }
    cpython = {
        "type": "application",
        "bom-ref": "first-run:cpython",
        "name": "CPython",
        "version": python_version.group(1),
        "properties": [_property("category", "first-run-download"),
                       _property("installed-by", "uv, from its managed Python downloads; no checksum is pinned upstream")],
    }
    return [uv, cpython]


# ── Python requirements ──────────────────────────────────────────────────────

REQUIREMENT = re.compile(
    r"^(?P<name>[A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:\[(?P<extras>[^\]]*)\])?\s*"
    r"(?P<spec>(?:===|==|!=|~=|<=|>=|<|>)[^;]*)?(?:;\s*(?P<marker>.+))?$"
)


def parse_requirements(tree: Path) -> list[dict]:
    """One component per distinct requirement across every requirements*.txt file."""
    merged: dict[str, dict] = {}
    files = [path for path in _walk(tree) if re.fullmatch(r"requirements.*\.txt", path.name)]
    for path in files:
        for number, entry in read_list(path):
            line = re.split(r"\s+#", entry, maxsplit=1)[0].strip()
            where = _where(path, tree, number)
            if line.startswith("-") or "://" in line or re.search(r"\s@\s", line):
                raise ToolError(f"{where}: '{line}' is not a plain requirement; teach the SBOM generator about it")
            match = REQUIREMENT.match(line)
            if not match:
                raise ToolError(f"{where}: cannot parse '{line}'")
            name = re.sub(r"[-_.]+", "-", match.group("name")).lower()
            spec = re.sub(r"\s+", "", match.group("spec") or "")
            marker = (match.group("marker") or "").strip()
            reference = f"pypi:{name}{spec}" + (f";{marker}" if marker else "")
            entry_data = merged.setdefault(reference, {"name": name, "spec": spec, "marker": marker,
                                                       "extras": set(), "files": set()})
            entry_data["files"].add(path.relative_to(tree).as_posix())
            if match.group("extras"):
                entry_data["extras"].update(extra.strip() for extra in match.group("extras").split(","))
    components = []
    for reference, data in merged.items():
        component = {"type": "library", "bom-ref": reference, "name": data["name"]}
        exact = re.fullmatch(r"===?([^,*]+)", data["spec"])
        if exact:
            component["version"] = exact.group(1)
            component["purl"] = f"pkg:pypi/{data['name']}@{exact.group(1)}"
        properties = [_property("category", "python"),
                      _property("version-specifier", data["spec"] or "unpinned"),
                      _property("requirements", ", ".join(sorted(data["files"])))]
        if data["marker"]:
            properties.append(_property("marker", data["marker"]))
        if data["extras"]:
            properties.append(_property("extras", ", ".join(sorted(data["extras"]))))
        component["properties"] = properties
        components.append(component)
    return components


# ── Bundled material ─────────────────────────────────────────────────────────

BUNDLED_REQUIRED = ("name", "version", "sha256", "evidence")
BUNDLED_OPTIONAL = ("purl", "licence", "origin")


def read_bundled(path: Path) -> dict[str, dict[str, str]]:
    """Read and validate sbom/bundled.ini."""
    if not path.is_file():
        raise ToolError(f"{path} does not exist")
    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read(path, encoding="utf-8")
    except configparser.Error as error:
        raise ToolError(f"{path.name}: {error}") from error
    entries = {}
    for section in parser.sections():
        entry = dict(parser[section])
        missing = [key for key in BUNDLED_REQUIRED if not entry.get(key)]
        unknown = [key for key in entry if key not in BUNDLED_REQUIRED + BUNDLED_OPTIONAL]
        if missing or unknown:
            raise ToolError(f"{path.name}: [{section}] lacks {missing or '-'}; unknown keys {unknown or '-'}")
        if not HEX64.fullmatch(entry["sha256"]):
            raise ToolError(f"{path.name}: [{section}] sha256 must be 64 lowercase hexadecimal characters")
        entries[section] = entry
    return entries


def bundled_targets(tree: Path) -> set[str]:
    """Paths that must be identified in bundled.ini: JavaScript files and third_party/ directories."""
    targets = set()
    for path in _walk(tree):
        relative = path.relative_to(tree)
        if path.suffix in (".js", ".mjs"):
            targets.add(relative.as_posix())
        parts = relative.parts
        if "third_party" in parts[:-1]:
            index = parts.index("third_party")
            if index + 2 <= len(parts) - 1:
                targets.add("/".join(parts[: index + 2]))
    return targets


def parse_bundled(tree: Path, bundled: dict[str, dict[str, str]]) -> list[dict]:
    unknown = sorted(bundled_targets(tree) - set(bundled))
    if unknown:
        listed = "\n".join(f"  {name}" for name in unknown)
        raise ToolError(f"bundled third-party material not identified in {BUNDLED_PATH.as_posix()}:\n{listed}")
    components = []
    for relative, entry in sorted(bundled.items()):
        target = tree / relative
        if target.is_dir():
            digest = tree_digest(target)
        elif target.is_file():
            digest = hashlib.sha256(target.read_bytes()).hexdigest()
        else:
            raise ToolError(f"{BUNDLED_PATH.as_posix()}: [{relative}] is not in the tree; remove or update the entry")
        if digest != entry["sha256"]:
            raise ToolError(
                f"{relative} has changed (SHA-256 {digest}); check what it now contains, "
                f"then update {BUNDLED_PATH.as_posix()}"
            )
        component = {
            "type": "library",
            "bom-ref": f"bundled:{relative}",
            "name": entry["name"],
            "version": entry["version"],
            "properties": [_property("category", "bundled"), _property("path", relative),
                           _property("evidence", entry["evidence"])],
        }
        if target.is_file():
            component["hashes"] = [{"alg": "SHA-256", "content": digest}]
        else:
            component["properties"].append(_property("tree-sha256", digest))
        if entry.get("purl"):
            component["purl"] = entry["purl"]
        if entry.get("licence"):
            component["licenses"] = _licences(entry["licence"])
        if entry.get("origin"):
            component["externalReferences"] = [{"type": "website", "url": entry["origin"]}]
        components.append(component)
    return components


# ── Assembly ─────────────────────────────────────────────────────────────────

def _category(component: dict) -> str:
    return next(p["value"] for p in component["properties"] if p["name"] == "fossberg:category")


def build_sbom(tree: Path, root: Path = REPO_ROOT) -> dict:
    """The SBOM of a prepared (or pristine) upstream tree, as a JSON-ready dictionary."""
    pin = load_pin(root)
    if not tree.is_dir():
        raise ToolError(f"{tree} is not a directory")
    files = cmake_files(tree)
    upstream = {
        "type": "application",
        "bom-ref": "upstream:fincept-terminal",
        "name": "Fincept Terminal",
        "version": pin.tag.removeprefix("v"),
        "licenses": _licences(LICENCE),
        "externalReferences": [{"type": "vcs", "url": f"{pin.url}#{pin.commit}"}],
        "properties": [_property("category", "upstream"), _property("commit", pin.commit),
                       _property("tree-sha256", pin.tree_sha256)],
    }
    purl = _github_purl(pin.url, pin.commit)
    if purl:
        upstream["purl"] = purl
    components = [upstream]
    for path in files:
        components.extend(parse_fetchcontent(path, tree))
    components.extend(parse_build_downloads(files, tree, root / "flags.cmake"))
    components.extend(parse_find_packages(files, tree))
    components.extend(parse_first_run_downloads(tree))
    components.extend(parse_requirements(tree))
    components.extend(parse_bundled(tree, read_bundled(root / BUNDLED_PATH)))

    references = [component["bom-ref"] for component in components]
    duplicates = sorted({reference for reference in references if references.count(reference) > 1})
    if duplicates:
        raise ToolError(f"duplicate components: {', '.join(duplicates)}")
    components.sort(key=lambda c: (CATEGORY_ORDER.index(_category(c)), c["name"].lower(), c["bom-ref"]))

    canonical = json.dumps(components, sort_keys=True, separators=(",", ":")).encode("utf-8")
    serial = uuid.uuid5(uuid.NAMESPACE_URL, f"{PROJECT_URL}/sbom/{pin.version}/{hashlib.sha256(canonical).hexdigest()}")
    return {
        "bomFormat": "CycloneDX",
        "specVersion": SPEC_VERSION,
        "serialNumber": f"urn:uuid:{serial}",
        "version": 1,
        "metadata": {
            "tools": {"components": [{"type": "application", "name": "fossberg.py sbom",
                                      "externalReferences": [{"type": "vcs", "url": PROJECT_URL}]}]},
            "component": {
                "type": "application",
                "bom-ref": "fossberg-terminal",
                "name": "FOSSberg Terminal",
                "version": pin.version,
                "licenses": _licences(LICENCE),
                "externalReferences": [{"type": "vcs", "url": PROJECT_URL}],
            },
            "properties": [_property("upstream-tag", pin.tag), _property("upstream-commit", pin.commit)],
        },
        "components": components,
        "dependencies": [{"ref": "fossberg-terminal", "dependsOn": [c["bom-ref"] for c in components]}],
    }


def render(sbom: dict) -> str:
    return json.dumps(sbom, indent=2, ensure_ascii=False) + "\n"


def describe_drift(old: dict, new: dict) -> list[str]:
    """Human-readable differences between two SBOMs, by component."""
    before = {c["bom-ref"]: c for c in old.get("components", [])}
    after = {c["bom-ref"]: c for c in new.get("components", [])}
    lines = [f"+ {ref}" for ref in sorted(after.keys() - before.keys())]
    lines += [f"- {ref}" for ref in sorted(before.keys() - after.keys())]
    lines += [f"~ {ref}" for ref in sorted(before.keys() & after.keys()) if before[ref] != after[ref]]
    if not lines and old != new:
        lines.append("~ metadata")
    return lines
