# Copyright 2025 Everfox
# Licensed under the Apache License, Version 2.0 (see LICENSE.txt)
"""pytest fixtures: import route-on-mime-type into a running NiFi and drive it.

Environment:
  NIFI_URL               default https://localhost:8443
  NIFI_USERNAME          default admin
  NIFI_PASSWORD          default nifi-test-password-123
  NIFI_TEST_INPUT_DIR    host dir mounted at NIFI_CONTAINER_INPUT_DIR (default tests/.runtime/input)
  NIFI_CONTAINER_INPUT_DIR   default /opt/test/input
  NIFI_CUSTOM_MIME_FILE  path inside NiFi to the custom MIME definitions (default /opt/test/custom-mime-types.xml)
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from pathlib import Path

import pytest

import fixtures
from nifi_client import CLIENT_ID, NiFiClient, NiFiError, wait_until

TESTS_DIR = Path(__file__).resolve().parent
PG_DIR = TESTS_DIR.parent
FLOW_FILE = PG_DIR / "route-on-mime-type.json"
PARAMETER_CONTEXT = "mime-types"
INPUT_PORT = "Data"
OUTPUT_PORTS = ("Archived Data", "Structured Data", "Unstructured Data", "Unhandled Data Types")

NIFI_URL = os.environ.get("NIFI_URL", "https://localhost:8443")
NIFI_USERNAME = os.environ.get("NIFI_USERNAME", "admin")
NIFI_PASSWORD = os.environ.get("NIFI_PASSWORD", "nifi-test-password-123")
HOST_INPUT_DIR = Path(os.environ.get("NIFI_TEST_INPUT_DIR", TESTS_DIR / ".runtime" / "input"))
CONTAINER_INPUT_DIR = os.environ.get("NIFI_CONTAINER_INPUT_DIR", "/opt/test/input")
CUSTOM_MIME_FILE = os.environ.get("NIFI_CUSTOM_MIME_FILE", "/opt/test/custom-mime-types.xml")


@dataclass
class RoutingResult:
    """Where each input file ended up: filename -> {port name: mime.type}."""
    routes: dict[str, dict[str, str]] = field(default_factory=dict)
    error_bulletins: list[str] = field(default_factory=list)
    invalid_count: int = 0
    validation_errors: list[str] = field(default_factory=list)

    def ports(self, filename: str) -> set[str]:
        return set(self.routes.get(filename, {}))

    def summary(self) -> dict[str, list[str]]:
        return {f: sorted(p) for f, p in sorted(self.routes.items())}


class Harness:
    """Root-canvas harness: ListFile -> FetchFile -> [route-on-mime-type] -> 4 stopped sinks."""

    def __init__(self, client: NiFiClient, input_files: list[str]):
        self.client = client
        self.input_files = input_files
        self.root = client.root_id()
        try:
            client.parameter_context_by_name(PARAMETER_CONTEXT)
        except NiFiError:
            pass
        else:
            raise RuntimeError(
                f"NiFi at {NIFI_URL} already has a '{PARAMETER_CONTEXT}' parameter context; the import would reuse "
                "it and the tests would overwrite and delete it. Use a dedicated NiFi instance.")
        self.created_processors: list[str] = []
        self.pg_id = client.upload_process_group(self.root, FLOW_FILE, "route-on-mime-type (under test)")["id"]
        self.param_ctx_id = client.parameter_context_by_name(PARAMETER_CONTEXT)["id"]

        std = "org.apache.nifi.processors.standard."
        self.list_file = client.create_processor(
            self.root, std + "ListFile", "List test input",
            properties={"Input Directory": CONTAINER_INPUT_DIR, "Recurse Subdirectories": "false"},
            scheduling_period="1 sec", position=(0, -400))["id"]
        self.fetch_file = client.create_processor(
            self.root, std + "FetchFile", "Fetch test input",
            properties={"Completion Strategy": "None"},
            auto_terminate=["not.found", "permission.denied", "failure"], position=(0, -200))["id"]
        self.created_processors += [self.list_file, self.fetch_file]

        ports_in = {p["component"]["name"]: p["id"] for p in client.input_ports(self.pg_id)}
        ports_out = {p["component"]["name"]: p["id"] for p in client.output_ports(self.pg_id)}
        assert INPUT_PORT in ports_in, f"input port {INPUT_PORT!r} missing: {sorted(ports_in)}"
        assert set(OUTPUT_PORTS) <= set(ports_out), f"output ports missing: {sorted(ports_out)}"

        proc = lambda pid: {"id": pid, "groupId": self.root, "type": "PROCESSOR"}  # noqa: E731
        self.ingest_connections = [
            client.connect(self.root, proc(self.list_file), proc(self.fetch_file), ["success"])["id"],
            client.connect(self.root, proc(self.fetch_file),
                           {"id": ports_in[INPUT_PORT], "groupId": self.pg_id, "type": "INPUT_PORT"}, ["success"])["id"],
        ]
        # Each output port feeds a sink that is never started, so FlowFiles stay queued for inspection.
        self.output_connections: dict[str, str] = {}
        for i, name in enumerate(OUTPUT_PORTS):
            sink = client.create_processor(self.root, "org.apache.nifi.processors.attributes.UpdateAttribute",
                                           f"Sink: {name}", auto_terminate=["success"], position=(i * 400 - 600, 600))["id"]
            self.created_processors.append(sink)
            self.output_connections[name] = client.connect(
                self.root, {"id": ports_out[name], "groupId": self.pg_id, "type": "OUTPUT_PORT"}, proc(sink))["id"]

    # ----------------------------------------------------------------------
    def _internal_connections(self) -> list[str]:
        return [c["id"] for c in self.client.connections(self.pg_id)]

    def stop(self) -> None:
        self.client.set_processor_state(self.list_file, "STOPPED")
        self.client.set_processor_state(self.fetch_file, "STOPPED")
        self.client.set_process_group_state(self.pg_id, "STOPPED")
        for pid in (self.list_file, self.fetch_file):
            self.client.wait_processor_stopped(pid)
        for p in self.client.descendant_processors(self.pg_id):
            self.client.wait_processor_stopped(p["id"])

    def reset(self) -> None:
        self.stop()
        for conn in [*self.ingest_connections, *self.output_connections.values(), *self._internal_connections()]:
            self.client.drop_queue(conn)
        self.client.clear_processor_state(self.list_file)

    def _validation_errors(self) -> list[str]:
        return [f"{p['component']['name']}: {e}" for p in self.client.descendant_processors(self.pg_id)
                for e in p["component"].get("validationErrors") or []]

    def teardown(self) -> None:
        """Remove everything the harness created so the NiFi instance can be reused."""
        self.reset()
        c = self.client
        for conn in [*self.ingest_connections, *self.output_connections.values()]:
            ent = c.get(f"/connections/{conn}")
            c.delete(f"/connections/{conn}", params={"version": ent["revision"]["version"], "clientId": CLIENT_ID})
        for pid in self.created_processors:
            ent = c.processor(pid)
            c.delete(f"/processors/{pid}", params={"version": ent["revision"]["version"], "clientId": CLIENT_ID})
        c.delete_process_group(self.pg_id)
        ctx = c.get(f"/parameter-contexts/{self.param_ctx_id}")
        c.delete(f"/parameter-contexts/{self.param_ctx_id}",
                 params={"version": ctx["revision"]["version"], "clientId": CLIENT_ID})

    def _routed_total(self) -> int:
        return sum(self.client.queued_count(c) for c in self.output_connections.values())

    def _in_flight(self) -> int:
        return sum(self.client.queued_count(c) for c in [*self.ingest_connections, *self._internal_connections()])

    def run(self, params: dict[str, str], expected_total: int, timeout: float = 120) -> RoutingResult:
        self.reset()
        self.client.update_parameters(self.param_ctx_id, params)
        invalid = int(self.client.process_group(self.pg_id)["invalidCount"])
        if invalid:
            return RoutingResult(invalid_count=invalid, validation_errors=self._validation_errors())
        last_bulletin = max((b["id"] for b in self.client.bulletins()), default=0)

        self.client.set_process_group_state(self.pg_id, "RUNNING")
        self.client.set_processor_state(self.fetch_file, "RUNNING")
        self.client.set_processor_state(self.list_file, "RUNNING")
        try:
            wait_until(lambda: self._routed_total() >= expected_total and self._in_flight() == 0,
                       timeout, interval=1, what=f"{expected_total} FlowFiles to be routed")
            time.sleep(2)  # catch any stragglers / unexpected extra clones
        except TimeoutError:
            pass  # assertions below report what was (not) routed
        finally:
            self.stop()

        result = RoutingResult(invalid_count=invalid)
        for port, conn in self.output_connections.items():
            for attrs in self.client.list_queue(conn):
                result.routes.setdefault(attrs.get("filename"), {})[port] = attrs.get("mime.type")
        result.error_bulletins = [
            f"{b.get('sourceName')}: {b.get('message')}"
            for b in self.client.bulletins(group_id=self.pg_id, after=last_bulletin)
            if b.get("level") == "ERROR"
        ]
        return result


def pytest_collection_modifyitems(config, items):
    # Keep each scenario's tests together so the scenario runs once.
    items.sort(key=lambda item: 0 if "flow_definition" in item.nodeid else 1)


@pytest.fixture(scope="session")
def input_files() -> list[str]:
    return fixtures.write(HOST_INPUT_DIR)


@pytest.fixture(scope="session")
def nifi() -> NiFiClient:
    client = NiFiClient(NIFI_URL, NIFI_USERNAME, NIFI_PASSWORD)
    client.login()
    print(f"\nTesting against NiFi {client.version()} at {NIFI_URL}")
    return client


@pytest.fixture(scope="session")
def harness(nifi, input_files):
    h = Harness(nifi, input_files)
    yield h
    if os.environ.get("NIFI_KEEP_HARNESS") != "1":  # set to inspect the canvas after a run
        h.teardown()


@pytest.fixture(scope="session")
def run_scenario(harness):
    """Run each named scenario once per session and cache the result."""
    cache: dict[str, RoutingResult] = {}

    def run(name: str, params: dict[str, str], expected: dict[str, set[str]]) -> RoutingResult:
        if name not in cache:
            missing = set(harness.input_files) - set(expected)
            assert not missing, f"scenario {name} has no expectation for {sorted(missing)}"
            cache[name] = harness.run(params, expected_total=sum(len(p) for p in expected.values()))
        return cache[name]

    return run
