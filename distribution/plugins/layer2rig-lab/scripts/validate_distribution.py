#!/usr/bin/env python3
"""Validate the Layer2Rig Lab plugin package without external dependencies."""

import argparse
import json
import pathlib
import sys


FORBIDDEN_DIRS = {".local", "__pycache__", "artifacts"}
FORBIDDEN_NAMES = {
    ".ds_store",
    "token",
    "token.json",
    "cubism-token.json",
    "cubism-token.txt",
}
FORBIDDEN_SUFFIXES = {".cmo3", ".moc3", ".can3", ".psd", ".pyc"}
TEXT_SUFFIXES = {".json", ".md", ".py", ".yaml", ".yml", ".toml"}
SENSITIVE_JSON_KEYS = {"token", "access_token", "refresh_token"}
REQUIRED_PATHS = {
    ".codex-plugin/plugin.json",
    ".mcp.json",
    "scripts/server.py",
    "scripts/test_server.py",
    "skills/layer2rig-safe-workflow/SKILL.md",
    "skills/layer2rig-safe-workflow/agents/openai.yaml",
    "skills/layer2rig-safe-workflow/references/safety-contract.md",
    "skills/layer2rig-safe-workflow/scripts/verify_frozen_model.py",
}


def contains_sensitive_json_key(value):
    if isinstance(value, dict):
        return any(
            str(key).casefold() in SENSITIVE_JSON_KEYS
            or contains_sensitive_json_key(item)
            for key, item in value.items()
        )
    if isinstance(value, list):
        return any(contains_sensitive_json_key(item) for item in value)
    return False


def parse_args():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "root",
        nargs="?",
        type=pathlib.Path,
        default=pathlib.Path(__file__).resolve().parents[1],
    )
    return parser.parse_args()


def main():
    root = parse_args().root.expanduser().resolve()
    issues = []
    unix_home_marker = "/".join(("", "Users", ""))
    windows_home_marker = "C:" + chr(92) + "Users" + chr(92)
    todo_marker = "[" + "TODO:"

    for relative in sorted(REQUIRED_PATHS):
        if not (root / relative).is_file():
            issues.append(f"missing required file: {relative}")

    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if path.is_symlink():
            issues.append(f"symlink is not allowed: {relative}")
            continue
        if any(part in FORBIDDEN_DIRS for part in relative.parts):
            issues.append(f"forbidden directory content: {relative}")
        if not path.is_file():
            continue
        if path.name.casefold() in FORBIDDEN_NAMES:
            issues.append(f"forbidden file: {relative}")
        if path.suffix.lower() in FORBIDDEN_SUFFIXES:
            issues.append(f"forbidden file type: {relative}")
        if path.name.lower().endswith(".model3.json"):
            issues.append(f"exported model descriptor is not allowed: {relative}")
        if path.suffix.lower() in TEXT_SUFFIXES:
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                issues.append(f"text file is not UTF-8: {relative}")
                continue
            if unix_home_marker in text or windows_home_marker in text:
                issues.append(f"user-specific absolute path: {relative}")
            if todo_marker in text:
                issues.append(f"unfinished placeholder: {relative}")
            if path.suffix.lower() == ".json":
                try:
                    parsed_json = json.loads(text)
                except json.JSONDecodeError:
                    pass
                else:
                    if contains_sensitive_json_key(parsed_json):
                        issues.append(f"authorization token content: {relative}")

    manifest_path = root / ".codex-plugin" / "plugin.json"
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            issues.append(f"invalid plugin manifest: {exc}")
        else:
            if manifest.get("name") != root.name:
                issues.append("plugin name does not match its folder")
            if manifest.get("mcpServers") != "./.mcp.json":
                issues.append("plugin manifest does not reference .mcp.json")
            if manifest.get("skills") != "./skills/":
                issues.append("plugin manifest does not reference ./skills/")

    result = {
        "result": "PASS" if not issues else "FAIL",
        "root": str(root),
        "checkedFileCount": sum(1 for path in root.rglob("*") if path.is_file()),
        "issues": issues,
    }
    print(json.dumps(result, indent=2))
    return 0 if not issues else 1


if __name__ == "__main__":
    sys.exit(main())
