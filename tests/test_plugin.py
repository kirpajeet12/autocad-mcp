"""Cursor plugin packaging: manifest, mcp.json, logo and skills follow the plugin reference
(https://cursor.com/docs/reference/plugins) and the Marketplace submission checklist."""

from __future__ import annotations

import json
import re
import tomllib
import xml.etree.ElementTree as ET
from pathlib import Path, PurePosixPath

import pytest

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = json.loads((ROOT / ".cursor-plugin" / "plugin.json").read_text(encoding="utf-8"))
MCP = json.loads((ROOT / "mcp.json").read_text(encoding="utf-8"))
PYPROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))

NAME_RE = re.compile(r"^[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?$")
KEBAB_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?$")
VAR_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")
BUILTIN_VARS = {"CURSOR_PLUGIN_ROOT", "CLAUDE_PLUGIN_ROOT"}
KNOWN_FIELDS = {"name", "description", "version", "author", "homepage", "repository", "license",
                "keywords", "logo", "rules", "agents", "skills", "commands", "hooks",
                "mcpServers", "variables"}
PATH_FIELDS = ("logo", "rules", "agents", "skills", "commands", "hooks", "mcpServers")
SCHEMA_KEYWORDS = {"type", "title", "description", "default", "enum", "const", "properties",
                   "required", "items", "minLength", "maxLength", "pattern", "minimum",
                   "maximum", "exclusiveMinimum", "exclusiveMaximum", "minItems", "maxItems"}


def _relative_paths(value):
    items = value if isinstance(value, list) else [value]
    return [v for v in items if isinstance(v, str) and not v.startswith(("http://", "https://"))]


def _assert_safe_relative(path: str):
    p = PurePosixPath(path.replace("\\", "/"))
    assert not p.is_absolute() and not re.match(r"^[A-Za-z]:", path), f"absolute path: {path}"
    assert ".." not in p.parts, f"path leaves the plugin: {path}"
    assert (ROOT / p).exists(), f"missing: {path}"


def _frontmatter(text: str) -> dict[str, str]:
    lines = text.splitlines()
    assert lines and lines[0].strip() == "---", "missing YAML frontmatter"
    end = lines.index("---", 1)
    fields: dict[str, str] = {}
    key = None
    for line in lines[1:end]:
        if line[:1].isspace() and key:
            fields[key] += " " + line.strip()
        elif ":" in line:
            key, _, value = line.partition(":")
            key = key.strip()
            fields[key] = value.strip()
    return fields


def test_manifest_fields():
    assert set(MANIFEST) <= KNOWN_FIELDS, set(MANIFEST) - KNOWN_FIELDS
    assert NAME_RE.match(MANIFEST["name"])
    assert MANIFEST["version"] == PYPROJECT["project"]["version"]
    assert SEMVER_RE.match(MANIFEST["version"])
    assert len(MANIFEST["description"]) >= 40
    assert MANIFEST["author"]["name"].strip()
    for field in ("homepage", "repository"):
        assert MANIFEST[field].startswith("https://")
    assert MANIFEST["keywords"] and all(isinstance(k, str) and k == k.lower()
                                        for k in MANIFEST["keywords"])


def test_license_field_matches_the_license_file():
    files = [ROOT / n for n in ("LICENSE", "LICENSE.md", "LICENSE.txt") if (ROOT / n).is_file()]
    assert ("license" in MANIFEST) == bool(files), "license field and LICENSE file go together"
    if files:
        assert MANIFEST["license"] == CLAUDE["license"] == PYPROJECT["project"]["license"]
        if files[0].read_text(encoding="utf-8").startswith("MIT License"):
            assert MANIFEST["license"] == "MIT"


# ---------- Claude plugin (.claude-plugin/, .mcp.json) next to the Cursor one ----------

CLAUDE = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
CLAUDE_MCP = json.loads((ROOT / ".mcp.json").read_text(encoding="utf-8"))
USER_CONFIG_RE = re.compile(r"\$\{user_config\.([A-Za-z_][A-Za-z0-9_]*)\}")


def test_one_version_for_both_plugins():
    assert MANIFEST["version"] == CLAUDE["version"] == PYPROJECT["project"]["version"]


def test_claude_mcp_launches_the_console_script():
    scripts = PYPROJECT["project"]["scripts"]
    declared = set(CLAUDE.get("userConfig", {}))
    for cfg in CLAUDE_MCP["mcpServers"].values():
        assert cfg["command"] == "uv"
        args = cfg["args"]
        assert args[0] == "run" and args[-1] in scripts
        assert args[args.index("--directory") + 1] == "${CLAUDE_PLUGIN_ROOT}"
        used = {v for s in cfg.get("env", {}).values() for v in USER_CONFIG_RE.findall(s)}
        assert used <= declared, f"undeclared user_config: {used - declared}"


def test_claude_icon_exists():
    assert (ROOT / CLAUDE["icon"]).is_file()


def test_manifest_paths_are_relative_and_exist():
    for field in PATH_FIELDS:
        for path in _relative_paths(MANIFEST.get(field, [])):
            _assert_safe_relative(path)


def test_logo_is_a_committed_svg():
    logo = MANIFEST["logo"]
    assert logo.endswith(".svg")
    _assert_safe_relative(logo)
    root = ET.parse(ROOT / logo).getroot()
    assert root.tag == "{http://www.w3.org/2000/svg}svg"
    assert root.get("viewBox")


def test_mcp_servers_launch_the_console_script():
    servers = MCP["mcpServers"]
    assert servers, "mcp.json declares no servers"
    scripts = PYPROJECT["project"]["scripts"]
    for name, cfg in servers.items():
        assert KEBAB_RE.match(name)
        assert cfg["command"] == "uv"
        args = cfg["args"]
        assert args[:2] == ["run", "--quiet"]
        assert args[args.index("--directory") + 1] == "${CURSOR_PLUGIN_ROOT}"
        assert args[-1] in scripts


def _mcp_strings():
    for cfg in MCP["mcpServers"].values():
        yield cfg.get("command", "")
        yield from cfg.get("args", [])
        yield from cfg.get("env", {}).values()
        yield cfg.get("cwd", "")
        yield cfg.get("url", "")
        yield from cfg.get("headers", {}).values()


def test_variables_declared_exactly_once_used():
    used = {v for s in _mcp_strings() for v in VAR_RE.findall(s)} - BUILTIN_VARS
    schema = MANIFEST.get("variables", {"type": "object", "properties": {}})
    assert schema["type"] == "object"
    declared = set(schema.get("properties", {}))
    assert used <= declared, f"undeclared variables: {used - declared}"
    assert declared <= used, f"declared but unused variables: {declared - used}"

    def keywords(node):
        assert set(node) <= SCHEMA_KEYWORDS, set(node) - SCHEMA_KEYWORDS
        for child in node.get("properties", {}).values():
            keywords(child)
    keywords(schema)


def test_no_plugin_root_variables_from_other_standards():
    for s in _mcp_strings():
        assert "${PLUGIN_ROOT}" not in s and "${PLUGIN_DATA}" not in s


SKILLS = sorted((ROOT / "skills").glob("*/SKILL.md"))


def test_skills_exist():
    assert SKILLS


@pytest.mark.parametrize("skill", SKILLS, ids=lambda p: p.parent.name)
def test_skill_frontmatter(skill):
    fields = _frontmatter(skill.read_text(encoding="utf-8"))
    assert KEBAB_RE.match(fields.get("name", "")), fields
    assert fields["name"] == skill.parent.name
    assert len(fields.get("description", "")) >= 40
