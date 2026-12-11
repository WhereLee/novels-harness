from __future__ import annotations

import json

from bookfriend.harness.api import (
    BASE_PROJECTION_KEYS,
    EXTENSION_PROJECTION_KEYS,
    EXTENSIONS,
    PROJECTION_KEYS,
    view_schema,
)
from bookfriend.harness.projection.registry import default_registry
from bookfriend.harness.subagent import subagent_registry


def test_project_keys_split_matches_default_and_subagent_registries():
    base_keys = {projection.key for projection in default_registry().projections}
    subagent_keys = {
        projection.key for projection in subagent_registry().projections
    }
    assert base_keys == set(BASE_PROJECTION_KEYS)
    assert subagent_keys - base_keys == {"subagentCatalog", "subagentRun"}
    assert subagent_keys <= set(PROJECTION_KEYS)
    assert set(PROJECTION_KEYS) == set(BASE_PROJECTION_KEYS) | set(
        EXTENSION_PROJECTION_KEYS
    )


def test_contract_extensions_pin_the_subagent_keys():
    activations = EXTENSIONS["activations"]
    assert activations["owner"] == "V1-08"
    assert activations["keys"] == ["subagentCatalog", "subagentRun"]
    for key in activations["keys"]:
        assert activations["viewSchemas"][key] == view_schema(key, 1)
    assert activations["implementedIn"] == "V1-08a"
    assert EXTENSIONS["jobs"]["owner"] == "V1-09"
    assert set(activations["keys"]) | set(EXTENSIONS["jobs"]["keys"]) == set(
        EXTENSION_PROJECTION_KEYS
    )


def test_fixture_keeps_the_base_contract_and_declares_the_extension():
    fixture = json.loads(
        open("docs/harness-v1/V1-06-contract.json", encoding="utf-8").read()
    )
    assert set(fixture["projections"]) == set(BASE_PROJECTION_KEYS)
    assert fixture["extensions"] == EXTENSIONS
    assert fixture["extensions"]["activations"]["keys"] == [
        "subagentCatalog",
        "subagentRun",
    ]
    assert fixture["extensions"]["jobs"]["keys"] == ["jobCatalog"]


def test_subagent_projection_state_versions():
    projections = {
        projection.key: projection
        for projection in subagent_registry().projections
        if projection.key in {"subagentCatalog", "subagentRun"}
    }
    assert set(projections) == {"subagentCatalog", "subagentRun"}
    for projection in projections.values():
        assert projection.state_version == 1
