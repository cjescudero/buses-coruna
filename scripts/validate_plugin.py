#!/usr/bin/env python3
"""Dependency-free Agent Plugins v1.0.0 package preflight."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
PLUGIN_SCHEMA = "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json"
MCP_SCHEMA = "https://agent-plugins.org/schemas/1.0.0/mcp.schema.json"
NAME_RE = re.compile(r"^(?!.*(?:--|\.\.))[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?$")
SKILL_NAME_RE = re.compile(r"^(?!.*--)[a-z0-9](?:[a-z0-9-]*[a-z0-9])?$")


class ValidationError(Exception):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValidationError(message)


def load_json(path: Path) -> dict[str, Any]:
    require(path.is_file(), f"missing regular file: {path.relative_to(ROOT)}")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValidationError(f"invalid JSON in {path.relative_to(ROOT)}: {exc}") from exc
    require(isinstance(value, dict), f"{path.name} must contain an object")
    return value


def validate_plugin_manifest() -> None:
    manifest = load_json(ROOT / "plugin.json")
    allowed = {
        "$schema", "name", "version", "description", "author", "homepage",
        "repository", "license", "keywords", "extensions",
    }
    require(set(manifest) <= allowed, f"unknown plugin.json fields: {sorted(set(manifest) - allowed)}")
    require(manifest.get("$schema") == PLUGIN_SCHEMA, "plugin.json uses the wrong schema")
    name = manifest.get("name")
    require(isinstance(name, str) and len(name) <= 64 and NAME_RE.fullmatch(name) is not None,
            "plugin name violates v1.0.0 constraints")
    for key in ("version", "description", "homepage", "repository", "license"):
        require(key not in manifest or isinstance(manifest[key], str), f"plugin.json {key} must be a string")
    if "author" in manifest:
        author = manifest["author"]
        require(isinstance(author, dict), "plugin.json author must be an object")
        require(set(author) <= {"name", "email", "url"}, "plugin.json author has unknown fields")
        require(all(isinstance(value, str) for value in author.values()), "author values must be strings")
    if "keywords" in manifest:
        require(isinstance(manifest["keywords"], list) and
                all(isinstance(item, str) for item in manifest["keywords"]),
                "plugin.json keywords must be an array of strings")
    if "extensions" in manifest:
        require(isinstance(manifest["extensions"], dict) and
                all(isinstance(value, dict) for value in manifest["extensions"].values()),
                "plugin.json extensions values must be objects")


def contained(path: Path, base: Path) -> bool:
    try:
        path.resolve().relative_to(base.resolve())
        return True
    except ValueError:
        return False


def validate_mcp() -> None:
    config = load_json(ROOT / "mcp.json")
    require(set(config) == {"$schema", "mcpServers"}, "mcp.json permits only $schema and mcpServers")
    require(config["$schema"] == MCP_SCHEMA, "mcp.json uses the wrong schema")
    servers = config["mcpServers"]
    require(isinstance(servers, dict), "mcpServers must be an object")
    for server_name, server in servers.items():
        require(isinstance(server_name, str) and isinstance(server, dict), "invalid MCP server entry")
        server_type = server.get("type")
        if server_type == "stdio":
            allowed = {"type", "command", "args", "env", "cwd"}
            require(set(server) <= allowed, f"{server_name}: unknown stdio fields")
            command = server.get("command")
            require(isinstance(command, str) and command, f"{server_name}: command is required")
            if command.startswith("./"):
                require(contained(ROOT / command[2:], ROOT), f"{server_name}: command escapes plugin root")
            require("args" not in server or isinstance(server["args"], list) and
                    all(isinstance(item, str) for item in server["args"]),
                    f"{server_name}: args must be strings")
            env = server.get("env", {})
            require(isinstance(env, dict) and all(isinstance(key, str) and isinstance(value, str)
                                                  for key, value in env.items()),
                    f"{server_name}: env must contain strings")
            require(not ({"PLUGIN_ROOT", "PLUGIN_DATA"} & set(env)),
                    f"{server_name}: reserved environment variable override")
            cwd = server.get("cwd")
            if cwd is not None:
                require(isinstance(cwd, str), f"{server_name}: cwd must be a string")
                if cwd.startswith("./"):
                    require(contained(ROOT / cwd[2:], ROOT), f"{server_name}: cwd escapes plugin root")
                else:
                    require(cwd == "${PLUGIN_ROOT}" or cwd.startswith("${PLUGIN_ROOT}/") or
                            cwd == "${PLUGIN_DATA}" or cwd.startswith("${PLUGIN_DATA}/"),
                            f"{server_name}: invalid cwd form")
        elif server_type in {"streamable-http", "sse"}:
            require(set(server) <= {"type", "url", "headers"}, f"{server_name}: unknown HTTP fields")
            require(isinstance(server.get("url"), str) and server["url"], f"{server_name}: url is required")
            headers = server.get("headers", {})
            require(isinstance(headers, dict) and all(isinstance(value, str) for value in headers.values()),
                    f"{server_name}: headers must contain strings")
        else:
            raise ValidationError(f"{server_name}: unsupported MCP transport {server_type!r}")


def frontmatter_value(text: str, key: str) -> str | None:
    match = re.search(rf"(?m)^{re.escape(key)}:\s*(.+?)\s*$", text)
    if not match:
        return None
    return match.group(1).strip().strip("'\"")


def validate_skills() -> None:
    skills_dir = ROOT / "skills"
    require(skills_dir.is_dir(), "skills must be a directory")
    skill_dirs = sorted(item for item in skills_dir.iterdir() if item.is_dir())
    require(skill_dirs, "no skills discovered")
    for directory in skill_dirs:
        skill_file = directory / "SKILL.md"
        require(skill_file.is_file(), f"{directory.name}: missing SKILL.md")
        text = skill_file.read_text(encoding="utf-8")
        require(text.startswith("---\n") and "\n---\n" in text[4:], f"{directory.name}: invalid frontmatter")
        name = frontmatter_value(text, "name")
        description = frontmatter_value(text, "description")
        require(name == directory.name, f"{directory.name}: frontmatter name mismatch")
        require(name is not None and len(name) <= 64 and SKILL_NAME_RE.fullmatch(name) is not None,
                f"{directory.name}: invalid skill name")
        require(description is not None and 1 <= len(description) <= 1024,
                f"{directory.name}: invalid description")


def validate_package_paths() -> None:
    for path in ROOT.rglob("*"):
        if path.is_symlink():
            require(contained(path, ROOT), f"symlink escapes plugin root: {path.relative_to(ROOT)}")
    required_runtime = (
        "mcp-server/dist/main.js",
        "mcp-server/dist/mcp-app.html",
        "mcp-server/data/transit-catalog.json",
    )
    for relative in required_runtime:
        require((ROOT / relative).is_file(), f"missing MCP runtime file: {relative}")
    for schema_name, schema_id in (("plugin.schema.json", PLUGIN_SCHEMA), ("mcp.schema.json", MCP_SCHEMA)):
        schema = load_json(ROOT / "schemas" / "1.0.0" / schema_name)
        require(schema.get("$id") == schema_id, f"vendored {schema_name} has the wrong id")


def main() -> int:
    try:
        validate_plugin_manifest()
        validate_mcp()
        validate_skills()
        validate_package_paths()
    except ValidationError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print("Agent Plugins v1.0.0 preflight passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
