#!/bin/sh
# Unit tests in a throwaway container: repo mounted read-only, /data is an empty
# tmpfs, so tests can never see or touch the live ism-data volume.
set -eu
cd "$(dirname "$0")/.."
docker compose build ism
IMAGE=$(docker compose config --images ism)
docker run --rm --tmpfs /data --tmpfs /tmp -v "$PWD:/src:ro" -w /src \
  -e PYTHONDONTWRITEBYTECODE=1 --entrypoint sh "$IMAGE" -c \
  'pip install -q --disable-pip-version-check --root-user-action=ignore pytest >/dev/null && python -m pytest -p no:cacheprovider -q tests/test_monitor.py tests/test_lanscan.py tests/test_router_hosts.py tests/test_settings.py "$@"' sh "$@"
