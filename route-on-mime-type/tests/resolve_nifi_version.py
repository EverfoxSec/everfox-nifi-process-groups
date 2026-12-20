#!/usr/bin/env python3
# Copyright 2025 Everfox
# Licensed under the Apache License, Version 2.0 (see LICENSE.txt)
"""Resolve a NiFi version selector to a concrete apache/nifi image tag.

    resolve_nifi_version.py 2.5.0   -> 2.5.0
    resolve_nifi_version.py latest  -> highest 2.x.y tag on Docker Hub
"""
import json
import re
import sys
import urllib.request

MAJOR = 2
TAG_RE = re.compile(rf"^{MAJOR}\.(\d+)\.(\d+)$")
TAGS_URL = f"https://hub.docker.com/v2/repositories/apache/nifi/tags?page_size=100&name={MAJOR}."


def latest_tag() -> str:
    versions = []
    url = TAGS_URL
    while url:
        req = urllib.request.Request(url, headers={"User-Agent": "nifi-test-version-resolver"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            page = json.load(resp)
        for tag in page.get("results", []):
            m = TAG_RE.match(tag["name"])
            if m:
                versions.append((int(m.group(1)), int(m.group(2))))
        url = page.get("next")
    if not versions:
        raise SystemExit(f"No {MAJOR}.x.y tags found for apache/nifi")
    minor, patch = max(versions)
    return f"{MAJOR}.{minor}.{patch}"


def resolve(selector: str) -> str:
    if selector == "latest":
        return latest_tag()
    if TAG_RE.match(selector):
        return selector
    raise SystemExit(f"Unsupported NiFi version selector '{selector}' (use 'latest' or {MAJOR}.x.y)")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(f"usage: {sys.argv[0]} <latest|{MAJOR}.x.y>")
    print(resolve(sys.argv[1]))
