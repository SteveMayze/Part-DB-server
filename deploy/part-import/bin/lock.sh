#!/bin/bash
# Recomputes requirements.lock: installs the tool with [web] into the pinned base image (a throw-away container on
# this Mac) and writes the exact versions pip chose. Run: make -C deploy/part-import lock; then review the diff.
set -euo pipefail
here=$(cd "$(dirname "$0")/.." && pwd)
root=$(git -C "$here" rev-parse --show-toplevel)
base=$(sed -n 's/^FROM \([^ ]*\) AS build$/\1/p' "$here/Containerfile")
[ -n "$base" ] || { echo "no 'FROM ... AS build' line in the Containerfile"; exit 1; }
out="$here/requirements.lock"
{
  sed -n '1,2p' "$out"
  # The Podman machine cannot see every Mac folder, so the files are streamed in (COPYFILE_DISABLE: no macOS extras).
  (cd "$root/tools/invoice-import" && COPYFILE_DISABLE=1 tar -c --exclude __pycache__ pyproject.toml README.md partdb_invoice_import) \
    | podman run --rm -i "$base" sh -c 'mkdir /tmp/s && tar -x -C /tmp/s && python -m venv /tmp/v >/dev/null \
        && /tmp/v/bin/pip install -q --disable-pip-version-check "/tmp/s[web]" >/dev/null \
        && /tmp/v/bin/pip freeze --exclude partdb-invoice-import'
} >"$out.new"
mv "$out.new" "$out"
git -C "$root" diff --stat -- "$out"
echo "lock: written; review the diff, then commit and build."
