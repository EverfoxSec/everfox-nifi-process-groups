#!/usr/bin/env bash
# Copyright 2025 Everfox
# Licensed under the Apache License, Version 2.0 (see LICENSE.txt)
#
# Run the route-on-mime-type test suite locally in a throwaway NiFi container.
#
#   ./run-tests.sh [2.5.0|latest|both|<2.x.y>] [extra pytest args...]
#
# Uses podman if present, else docker; override with CONTAINER_ENGINE=docker.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "${SCRIPT_DIR}"

SELECTOR="${1:-both}"
shift || true

case "${SELECTOR}" in
    both) SELECTORS=(2.5.0 latest) ;;
    *) SELECTORS=("${SELECTOR}") ;;
esac

PYTHON="${PYTHON:-python3}"
if [[ ! -x .venv/bin/python ]]; then
    echo "Creating virtualenv in ${SCRIPT_DIR}/.venv" >&2
    "${PYTHON}" -m venv .venv
fi
.venv/bin/python -m pip install -q --disable-pip-version-check -r requirements.txt

./nifi-container.sh engine >/dev/null  # fail early if no engine is available
trap './nifi-container.sh stop' EXIT

declare -a SUMMARY=()
STATUS=0
for selector in "${SELECTORS[@]}"; do
    version="$(.venv/bin/python -I resolve_nifi_version.py "${selector}")"
    echo "=== NiFi ${version} (${selector}) using $(./nifi-container.sh engine) ===" >&2
    ./nifi-container.sh start "${version}"
    if .venv/bin/python -m pytest -p no:cacheprovider --junitxml="results-${version}.xml" "$@"; then
        SUMMARY+=("PASS  NiFi ${version} (${selector})")
    else
        SUMMARY+=("FAIL  NiFi ${version} (${selector}) - logs in .runtime/logs-${version}")
        ./nifi-container.sh collect-logs ".runtime/logs-${version}"
        STATUS=1
    fi
    ./nifi-container.sh stop
done

echo >&2
printf '%s\n' "${SUMMARY[@]}" >&2
exit "${STATUS}"
