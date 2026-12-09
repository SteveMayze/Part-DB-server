#!/bin/bash
# Runs ON THE SERVER as the service user (started by `make -C deploy/part-import build`). No sudo.
# Reads a tar archive of the committed build files from standard input and builds localhost/part-import-web:<tag>.
# Temporary files go to /u01 (the data disk), not to the small system disk; the finished image is stored by Podman.
set -euo pipefail
tag=${1:?tag}
apps=/u01/apps/part-import
image=localhost/part-import-web:$tag

mountpoint -q /u01 || { echo "REFUSED: /u01 is not mounted"; exit 1; }
mkdir -p "$apps/build-tmp"
chmod 0750 "$apps"
ctx=$(mktemp -d "$apps/build-tmp/context-XXXXXX")
cleanup() { rm -r -- "$ctx"; }
trap cleanup EXIT
tar -x -C "$ctx"

echo "free space before the build: system disk $(df -h --output=avail / | tail -1 | tr -d ' '), /u01 $(df -h --output=avail /u01 | tail -1 | tr -d ' ')"
if podman image exists "$image"; then
  echo "the image $image exists already (built before from the same commit): nothing to build"
else
  # The build pulls only the pinned base image (docker.io) and the locked packages (the Python package index).
  TMPDIR="$apps/build-tmp" podman build --pull=missing --tag "$image" --file "$ctx/deploy/part-import/Containerfile" "$ctx"
fi
echo "built: $image"
echo "image id: $(podman image inspect --format '{{.Id}}' "$image")"
echo "size: $(podman image inspect --format '{{.Size}}' "$image" | awk '{printf "%.0f MB", $1/1000000}')"
echo "free space after the build: system disk $(df -h --output=avail / | tail -1 | tr -d ' '), /u01 $(df -h --output=avail /u01 | tail -1 | tr -d ' ')"
