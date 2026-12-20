# Copyright 2025 Everfox
# Licensed under the Apache License, Version 2.0 (see LICENSE.txt)
"""Thin NiFi 2.x REST API helper used by the test harness."""
from __future__ import annotations

import time
import uuid
from pathlib import Path
from typing import Any, Callable

import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

CLIENT_ID = f"rmt-tests-{uuid.uuid4()}"


class NiFiError(RuntimeError):
    pass


def wait_until(predicate: Callable[[], Any], timeout: float, interval: float = 1.0, what: str = "condition"):
    deadline = time.monotonic() + timeout
    last_exc: Exception | None = None
    while time.monotonic() < deadline:
        try:
            result = predicate()
            if result:
                return result
        except NiFiError:
            raise
        except Exception as exc:  # noqa: BLE001 - retried until timeout
            last_exc = exc
        time.sleep(interval)
    raise TimeoutError(f"Timed out after {timeout}s waiting for {what}" + (f" (last error: {last_exc})" if last_exc else ""))


class NiFiClient:
    def __init__(self, base_url: str, username: str, password: str):
        self.api = base_url.rstrip("/") + "/nifi-api"
        self.username = username
        self.password = password
        self.session = requests.Session()
        # NiFi's generated self-signed certificate cannot be verified. verify is passed on
        # every call because REQUESTS_CA_BUNDLE / CURL_CA_BUNDLE override session.verify.
        self.verify = False

    # ---------------------------------------------------------------- basics
    def login(self, timeout: float = 300) -> None:
        def attempt():
            try:
                r = self.session.post(
                    f"{self.api}/access/token",
                    data={"username": self.username, "password": self.password},
                    timeout=10, verify=self.verify,
                )
            except requests.exceptions.SSLError as exc:
                # EOF/handshake errors are normal while NiFi starts; a failed certificate
                # check will never succeed, so stop instead of retrying until the timeout.
                if "CERTIFICATE_VERIFY_FAILED" in str(exc):
                    raise NiFiError(f"NiFi certificate verification failed (not retried): {exc}") from exc
                raise
            if r.status_code == 201:
                self.session.headers["Authorization"] = f"Bearer {r.text}"
                return True
            return False

        wait_until(attempt, timeout, interval=3, what="NiFi to accept logins")

    def request(self, method: str, path: str, **kwargs) -> Any:
        r = self.session.request(method, f"{self.api}{path}", timeout=60, verify=self.verify, **kwargs)
        if not r.ok:
            raise NiFiError(f"{method} {path} -> {r.status_code}: {r.text}")
        if r.content and "json" in r.headers.get("Content-Type", ""):
            return r.json()
        return r.text

    def get(self, path, **kw):
        return self.request("GET", path, **kw)

    def post(self, path, json=None, **kw):
        return self.request("POST", path, json=json, **kw)

    def put(self, path, json=None, **kw):
        return self.request("PUT", path, json=json, **kw)

    def delete(self, path, **kw):
        return self.request("DELETE", path, **kw)

    def version(self) -> str:
        return self.get("/flow/about")["about"]["version"]

    def root_id(self) -> str:
        return self.get("/flow/process-groups/root")["processGroupFlow"]["id"]

    @staticmethod
    def _rev(entity: dict) -> dict:
        return {"clientId": CLIENT_ID, "version": entity["revision"]["version"]}

    # --------------------------------------------------------- process groups
    def upload_process_group(self, parent_id: str, flow_file: Path, name: str) -> dict:
        with flow_file.open("rb") as fh:
            return self.post(
                f"/process-groups/{parent_id}/process-groups/upload",
                files={"file": (flow_file.name, fh, "application/json")},
                data={
                    "groupName": name,
                    "positionX": "0",
                    "positionY": "0",
                    "clientId": CLIENT_ID,
                    "disconnectedNodeAcknowledged": "false",
                },
            )

    def process_group(self, pg_id: str) -> dict:
        return self.get(f"/process-groups/{pg_id}")

    def set_process_group_state(self, pg_id: str, state: str) -> None:
        self.put(f"/flow/process-groups/{pg_id}", {"id": pg_id, "state": state})

    def descendant_processors(self, pg_id: str) -> list[dict]:
        return self.get(f"/process-groups/{pg_id}/processors", params={"includeDescendantGroups": "true"})["processors"]

    def connections(self, pg_id: str) -> list[dict]:
        return self.get(f"/process-groups/{pg_id}/connections")["connections"]

    def input_ports(self, pg_id: str) -> list[dict]:
        return self.get(f"/process-groups/{pg_id}/input-ports")["inputPorts"]

    def output_ports(self, pg_id: str) -> list[dict]:
        return self.get(f"/process-groups/{pg_id}/output-ports")["outputPorts"]

    def delete_process_group(self, pg_id: str) -> None:
        pg = self.process_group(pg_id)
        self.delete(f"/process-groups/{pg_id}", params={"version": pg["revision"]["version"], "clientId": CLIENT_ID})

    # ------------------------------------------------------------- processors
    def create_processor(self, pg_id: str, ptype: str, name: str, properties: dict | None = None,
                         auto_terminate: list[str] | None = None, scheduling_period: str | None = None,
                         position: tuple[float, float] = (0, 0)) -> dict:
        config: dict[str, Any] = {"properties": properties or {}}
        if auto_terminate:
            config["autoTerminatedRelationships"] = auto_terminate
        if scheduling_period:
            config["schedulingPeriod"] = scheduling_period
        return self.post(f"/process-groups/{pg_id}/processors", {
            "revision": {"clientId": CLIENT_ID, "version": 0},
            "component": {"type": ptype, "name": name, "config": config,
                          "position": {"x": position[0], "y": position[1]}},
        })

    def processor(self, proc_id: str) -> dict:
        return self.get(f"/processors/{proc_id}")

    def set_processor_state(self, proc_id: str, state: str) -> None:
        proc = self.processor(proc_id)
        self.put(f"/processors/{proc_id}/run-status", {"revision": self._rev(proc), "state": state})

    def wait_processor_stopped(self, proc_id: str, timeout: float = 30) -> None:
        def stopped():
            p = self.processor(proc_id)
            return p["status"]["runStatus"] in ("Stopped", "Invalid", "Disabled") and \
                p["status"]["aggregateSnapshot"].get("activeThreadCount", 0) == 0
        wait_until(stopped, timeout, interval=0.5, what=f"processor {proc_id} to stop")

    def clear_processor_state(self, proc_id: str) -> None:
        self.post(f"/processors/{proc_id}/state/clear-requests", {})

    # ------------------------------------------------------------ connections
    def connect(self, pg_id: str, source: dict, destination: dict, relationships: list[str] | None = None) -> dict:
        component: dict[str, Any] = {"source": source, "destination": destination}
        if relationships:
            component["selectedRelationships"] = relationships
        return self.post(f"/process-groups/{pg_id}/connections", {
            "revision": {"clientId": CLIENT_ID, "version": 0},
            "component": component,
        })

    def queued_count(self, conn_id: str) -> int:
        conn = self.get(f"/connections/{conn_id}")
        return int(conn["status"]["aggregateSnapshot"]["flowFilesQueued"])

    def drop_queue(self, conn_id: str, timeout: float = 30) -> None:
        req = self.post(f"/flowfile-queues/{conn_id}/drop-requests")["dropRequest"]
        try:
            wait_until(lambda: self.get(f"/flowfile-queues/{conn_id}/drop-requests/{req['id']}")["dropRequest"]["finished"],
                       timeout, interval=0.5, what=f"drop of queue {conn_id}")
        finally:
            self.delete(f"/flowfile-queues/{conn_id}/drop-requests/{req['id']}")

    def list_queue(self, conn_id: str, timeout: float = 30) -> list[dict]:
        """Return the attribute maps of every FlowFile queued in a connection."""
        req = self.post(f"/flowfile-queues/{conn_id}/listing-requests")["listingRequest"]
        try:
            listing = wait_until(
                lambda: (lr := self.get(f"/flowfile-queues/{conn_id}/listing-requests/{req['id']}")["listingRequest"])["finished"] and lr,
                timeout, interval=0.5, what=f"listing of queue {conn_id}")
        finally:
            self.delete(f"/flowfile-queues/{conn_id}/listing-requests/{req['id']}")
        return [
            self.get(f"/flowfile-queues/{conn_id}/flowfiles/{ff['uuid']}")["flowFile"]["attributes"]
            for ff in listing.get("flowFileSummaries", [])
        ]

    # ----------------------------------------------------- parameter contexts
    def parameter_context_by_name(self, name: str) -> dict:
        for ctx in self.get("/flow/parameter-contexts")["parameterContexts"]:
            if ctx["component"]["name"] == name:
                return ctx
        raise NiFiError(f"Parameter context '{name}' not found")

    def update_parameters(self, ctx_id: str, values: dict[str, str], timeout: float = 120) -> None:
        ctx = self.get(f"/parameter-contexts/{ctx_id}")
        body = {
            "id": ctx_id,
            "revision": self._rev(ctx),
            "component": {
                "id": ctx_id,
                "parameters": [{"parameter": {"name": k, "value": v, "sensitive": False}} for k, v in values.items()],
            },
        }
        req = self.post(f"/parameter-contexts/{ctx_id}/update-requests", body)["request"]
        path = f"/parameter-contexts/{ctx_id}/update-requests/{req['requestId']}"
        try:
            done = wait_until(lambda: (r := self.get(path)["request"])["complete"] and r,
                              timeout, interval=0.5, what="parameter context update")
        finally:
            self.delete(path)
        if done.get("failureReason"):
            raise NiFiError(f"Parameter update failed: {done['failureReason']}")

    # --------------------------------------------------------------- bulletins
    def bulletins(self, group_id: str | None = None, after: int | None = None) -> list[dict]:
        params: dict[str, Any] = {"limit": 1000}
        if group_id:
            params["groupId"] = group_id
        if after is not None:
            params["after"] = after
        board = self.get("/flow/bulletin-board", params=params)["bulletinBoard"]
        return [b["bulletin"] for b in board.get("bulletins", []) if "bulletin" in b]
