# Copyright 2025 Everfox
# Licensed under the Apache License, Version 2.0 (see LICENSE.txt)
"""End-to-end routing tests for route-on-mime-type against a live NiFi."""
from __future__ import annotations

import pytest

from conftest import CUSTOM_MIME_FILE

ARCHIVED, STRUCTURED, UNSTRUCTURED, UNHANDLED = (
    "Archived Data", "Structured Data", "Unstructured Data", "Unhandled Data Types")

CUSTOM_TYPE = "application/example-manifest-package+zip"

ARCHIVE_TYPES = ["application/zip", "application/x-tar", "application/gzip"]
STRUCTURED_TYPES = ["application/json", "application/xml", "text/csv", r"application/example-manifest-package\+zip"]
UNSTRUCTURED_TYPES = ["application/pdf", "text/plain"]


def params(archive=ARCHIVE_TYPES, structured=STRUCTURED_TYPES, unstructured=UNSTRUCTURED_TYPES,
           custom=CUSTOM_MIME_FILE) -> dict[str, str]:
    return {
        "archive-mime-types": "\n".join(archive),
        "structured-mime-types": "\n".join(structured),
        "unstructured-mime-types": "\n".join(unstructured),
        "custom-mime-type-definitions": custom,
    }


# mime.type IdentifyMimeType assigns to each fixture with the custom definitions loaded.
DETECTED_MIME_TYPES = {
    "sample.json": "application/json",
    "UPPER.JSON": "application/json",
    "sample.xml": "application/xml",
    "sample.csv": "text/csv",
    "sample.pdf": "application/pdf",
    "sample.txt": "text/plain",
    "plain.zip": "application/zip",
    "sample.tar": "application/x-tar",
    "sample.tar.gz": "application/gzip",
    "manifest.zip": CUSTOM_TYPE,
    "manifest-late.zip": "application/zip",
    "image.png": "image/png",
    "random.bin": "application/octet-stream",
    "empty.dat": "application/octet-stream",
}

DEFAULT_ROUTES = {
    "sample.json": {STRUCTURED},
    "UPPER.JSON": {STRUCTURED},
    "sample.xml": {STRUCTURED},
    "sample.csv": {STRUCTURED},
    "sample.pdf": {UNSTRUCTURED},
    "sample.txt": {UNSTRUCTURED},
    "plain.zip": {ARCHIVED},
    "sample.tar": {ARCHIVED},
    "sample.tar.gz": {ARCHIVED},
    "manifest.zip": {STRUCTURED},
    "manifest-late.zip": {ARCHIVED},
    "image.png": {UNHANDLED},
    "random.bin": {UNHANDLED},
    "empty.dat": {UNHANDLED},
}

SCENARIOS = {
    "default": (params(), DEFAULT_ROUTES),
    # README: '+' must be escaped; unescaped it is a regex quantifier and never matches.
    "unescaped-plus": (
        params(structured=[t.replace("\\+", "+") for t in STRUCTURED_TYPES]),
        {**DEFAULT_ROUTES, "manifest.zip": {UNHANDLED}},
    ),
    # Without the custom definitions the manifest package is just a ZIP.
    # Currently fails: IdentifyMimeType uses config-strategy "Merge", which NiFi only accepts
    # with a non-blank "Custom MIME Configuration", so the group is invalid when the
    # custom-mime-type-definitions parameter is left at its shipped default of "".
    "no-custom-definitions": (
        params(custom=""),
        {**DEFAULT_ROUTES, "manifest.zip": {ARCHIVED}},
    ),
    # RouteOnAttribute "Route to Property name" clones to every matching output.
    "overlap": (
        params(unstructured=UNSTRUCTURED_TYPES + ["application/json"]),
        {**DEFAULT_ROUTES, "sample.json": {STRUCTURED, UNSTRUCTURED}, "UPPER.JSON": {STRUCTURED, UNSTRUCTURED}},
    ),
    # Empty lists must not match anything (matches('()') only matches an empty mime.type).
    "empty-lists": (
        params(archive=[], structured=[], unstructured=[]),
        {name: {UNHANDLED} for name in DEFAULT_ROUTES},
    ),
}

KNOWN_FAILURES = {
    "no-custom-definitions": "IdentifyMimeType is invalid when custom-mime-type-definitions is empty "
                             "(config-strategy Merge requires a Custom MIME Configuration)",
}


def _mark(scenario: str, *values):
    marks = [pytest.mark.xfail(reason=KNOWN_FAILURES[scenario], strict=True)] if scenario in KNOWN_FAILURES else []
    return pytest.param(*values, marks=marks, id=":".join(values))


CASES = [_mark(scenario, scenario, filename) for scenario, (_, routes) in SCENARIOS.items() for filename in routes]


@pytest.mark.parametrize("scenario,filename", CASES)
def test_routes_to_expected_ports(run_scenario, scenario, filename):
    scenario_params, expected = SCENARIOS[scenario]
    result = run_scenario(scenario, scenario_params, expected)
    assert result.invalid_count == 0, f"invalid components: {result.validation_errors}"
    assert result.ports(filename) == expected[filename], (
        f"{filename} (mime.type={result.routes.get(filename)}) routed to {sorted(result.ports(filename))}, "
        f"expected {sorted(expected[filename])}\nall routes: {result.summary()}"
    )


@pytest.mark.parametrize("filename", sorted(DETECTED_MIME_TYPES))
def test_detected_mime_type(run_scenario, filename):
    scenario_params, expected = SCENARIOS["default"]
    result = run_scenario("default", scenario_params, expected)
    assert set(result.routes.get(filename, {}).values()) == {DETECTED_MIME_TYPES[filename]}


@pytest.mark.parametrize("scenario", [_mark(s, s) for s in SCENARIOS])
def test_scenario_health(run_scenario, scenario):
    scenario_params, expected = SCENARIOS[scenario]
    result = run_scenario(scenario, scenario_params, expected)
    assert result.invalid_count == 0, f"invalid components after setting parameters: {result.validation_errors}"
    assert not result.error_bulletins, f"ERROR bulletins: {result.error_bulletins}"
    unexpected = set(result.routes) - set(expected)
    assert not unexpected, f"unexpected FlowFiles routed: {sorted(unexpected)}"
