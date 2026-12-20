#!/usr/bin/env bash
# Copyright 2025 Everfox
# Licensed under the Apache License, Version 2.0 (see LICENSE.txt)
#
# Engine-agnostic (Podman or Docker) lifecycle for the NiFi test container.
#
#   nifi-container.sh start <nifi-tag>
#   nifi-container.sh stop
#   nifi-container.sh logs
#   nifi-container.sh collect-logs <dir>
#   nifi-container.sh engine
#
# Engine selection: $CONTAINER_ENGINE if set, else podman if on PATH, else docker.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PG_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

CONTAINER_NAME="${NIFI_CONTAINER_NAME:-nifi-rmt-test}"
NIFI_PORT="${NIFI_PORT:-8443}"
NIFI_USERNAME="${NIFI_USERNAME:-admin}"
NIFI_PASSWORD="${NIFI_PASSWORD:-nifi-test-password-123}"
INPUT_DIR="${NIFI_TEST_INPUT_DIR:-${SCRIPT_DIR}/.runtime/input}"
CUSTOM_MIME_FILE="${PG_DIR}/example-custom-mime-types.xml"

select_engine() {
    if [[ -n "${CONTAINER_ENGINE:-}" ]]; then
        case "${CONTAINER_ENGINE}" in
            podman|docker) ;;
            *) echo "CONTAINER_ENGINE must be 'podman' or 'docker' (got '${CONTAINER_ENGINE}')" >&2; exit 2 ;;
        esac
        if ! command -v "${CONTAINER_ENGINE}" >/dev/null 2>&1; then
            echo "CONTAINER_ENGINE=${CONTAINER_ENGINE} but '${CONTAINER_ENGINE}' is not on PATH" >&2
            exit 2
        fi
        echo "${CONTAINER_ENGINE}"
    elif command -v podman >/dev/null 2>&1; then
        echo podman
    elif command -v docker >/dev/null 2>&1; then
        echo docker
    else
        echo "Neither podman nor docker found on PATH" >&2
        exit 2
    fi
}

ENGINE="$(select_engine)"

cmd_start() {
    local tag="${1:?usage: $0 start <nifi-tag>}"
    local image="docker.io/apache/nifi:${tag}"
    echo "Using container engine: ${ENGINE}" >&2
    echo "Starting ${image} as ${CONTAINER_NAME} on https://localhost:${NIFI_PORT}" >&2

    mkdir -p "${INPUT_DIR}"
    # World-readable so the container's nifi user (uid 1000) can read fixtures
    # under rootless Podman user-namespace mapping.
    chmod a+rX "${INPUT_DIR}" "${CUSTOM_MIME_FILE}"

    "${ENGINE}" rm -f "${CONTAINER_NAME}" >/dev/null 2>&1 || true
    "${ENGINE}" run -d \
        --name "${CONTAINER_NAME}" \
        -p "${NIFI_PORT}:8443" \
        -e "SINGLE_USER_CREDENTIALS_USERNAME=${NIFI_USERNAME}" \
        -e "SINGLE_USER_CREDENTIALS_PASSWORD=${NIFI_PASSWORD}" \
        -e "NIFI_WEB_HTTPS_HOST=0.0.0.0" \
        -e "NIFI_WEB_PROXY_HOST=localhost:${NIFI_PORT},127.0.0.1:${NIFI_PORT}" \
        -v "${INPUT_DIR}:/opt/test/input:ro,z" \
        -v "${CUSTOM_MIME_FILE}:/opt/test/custom-mime-types.xml:ro,z" \
        "${image}" >/dev/null
}

cmd_stop() {
    "${ENGINE}" rm -f "${CONTAINER_NAME}" >/dev/null 2>&1 || true
}

cmd_logs() {
    "${ENGINE}" logs "${CONTAINER_NAME}"
}

cmd_collect_logs() {
    local dir="${1:?usage: $0 collect-logs <dir>}"
    mkdir -p "${dir}"
    "${ENGINE}" logs "${CONTAINER_NAME}" >"${dir}/container.log" 2>&1 || true
    "${ENGINE}" cp "${CONTAINER_NAME}:/opt/nifi/nifi-current/logs/nifi-app.log" "${dir}/nifi-app.log" 2>/dev/null || true
}

case "${1:-}" in
    start) shift; cmd_start "$@" ;;
    stop) cmd_stop ;;
    logs) cmd_logs ;;
    collect-logs) shift; cmd_collect_logs "$@" ;;
    engine) echo "${ENGINE}" ;;
    *) echo "usage: $0 {start <tag>|stop|logs|collect-logs <dir>|engine}" >&2; exit 2 ;;
esac
