# Copyright 2025 Everfox
# Licensed under the Apache License, Version 2.0 (see LICENSE.txt)
"""Static checks on route-on-mime-type.json; no NiFi instance required."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

FLOW_FILE = Path(__file__).resolve().parent.parent / "route-on-mime-type.json"
OUTPUT_PORTS = {"Archived Data", "Structured Data", "Unstructured Data", "Unhandled Data Types"}
PARAMETERS = {"archive-mime-types", "structured-mime-types", "unstructured-mime-types", "custom-mime-type-definitions"}
ROUTES = {"Archives": "Archived Data", "Structured": "Structured Data",
          "Unstructured": "Unstructured Data", "unmatched": "Unhandled Data Types"}


@pytest.fixture(scope="module")
def flow() -> dict:
    return json.loads(FLOW_FILE.read_text())


@pytest.fixture(scope="module")
def contents(flow) -> dict:
    return flow["flowContents"]


def processor(contents, name):
    return next(p for p in contents["processors"] if p["name"] == name)


def test_ports(contents):
    assert [p["name"] for p in contents["inputPorts"]] == ["Data"]
    assert {p["name"] for p in contents["outputPorts"]} == OUTPUT_PORTS


def test_parameter_context(flow, contents):
    assert contents["parameterContextName"] == "mime-types"
    params = {p["name"] for p in flow["parameterContexts"]["mime-types"]["parameters"]}
    assert params == PARAMETERS
    assert not any(p["sensitive"] for p in flow["parameterContexts"]["mime-types"]["parameters"])


def test_every_route_is_connected(contents):
    router = processor(contents, "RouteOnMimeType")
    assert router["autoTerminatedRelationships"] == []
    wired = {
        rel: c["destination"]["name"]
        for c in contents["connections"] if c["source"]["id"] == router["identifier"]
        for rel in c["selectedRelationships"]
    }
    assert wired == ROUTES


def test_pipeline_order(contents):
    edges = {(c["source"]["name"], c["destination"]["name"]) for c in contents["connections"]}
    assert {("Data", "IdentifyMimeType"), ("IdentifyMimeType", "SetMimeTypeAttributes"),
            ("SetMimeTypeAttributes", "RouteOnMimeType")} <= edges


def test_identify_uses_custom_definitions_parameter(contents):
    props = processor(contents, "IdentifyMimeType")["properties"]
    assert props["Custom MIME Configuration"] == "#{custom-mime-type-definitions}"
    assert props["config-strategy"] == "Merge"


def test_custom_definitions_default_is_not_blank(flow):
    # IdentifyMimeType's Merge strategy rejects a blank Custom MIME Configuration (issue #2).
    param = next(p for p in flow["parameterContexts"]["mime-types"]["parameters"]
                 if p["name"] == "custom-mime-type-definitions")
    assert param["value"] == "<mime-info/>"


def test_only_apache_nifi_bundles(contents):
    assert {p["bundle"]["group"] for p in contents["processors"]} == {"org.apache.nifi"}
    assert not contents.get("controllerServices")
