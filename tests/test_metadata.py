"""Local packaging checks; the remote HACS Action is separate."""

import json
import tomllib
from pathlib import Path

ROOT = Path(__file__).parents[1]
DOMAIN = "yandex_transport_plus"
COMPONENT = ROOT / "custom_components" / DOMAIN


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_hacs_layout_and_release_metadata():
    manifests = list((ROOT / "custom_components").glob("*/manifest.json"))
    assert manifests == [COMPONENT / "manifest.json"]
    manifest = read_json(manifests[0])
    assert manifest["domain"] == DOMAIN
    assert manifest["version"] == (ROOT / "VERSION").read_text().strip()
    with (ROOT / "pyproject.toml").open("rb") as project:
        assert manifest["version"] == tomllib.load(project)["project"]["version"]
    assert {"name", "documentation", "issue_tracker", "codeowners", "version"} <= manifest.keys()
    assert read_json(ROOT / "hacs.json")["homeassistant"] == "2026.12.0"
    assert "Copyright (c) 2026 Gakuzi" in (ROOT / "LICENSE").read_text()


def test_translations_have_matching_structure():
    def paths(value, prefix=()):
        if isinstance(value, dict):
            return {p for key, child in value.items() for p in paths(child, (*prefix, key))}
        return {prefix}

    assert read_json(COMPONENT / "strings.json") == read_json(COMPONENT / "translations/en.json")
    assert paths(read_json(COMPONENT / "translations/en.json")) == paths(
        read_json(COMPONENT / "translations/ru.json")
    )
