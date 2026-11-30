#!/bin/bash
# Writes local/inventory.ini and local/vars.yml from local/tokens.env, so nobody has to type the real values.
# Run from anywhere: make -C deploy/podman local-setup
# Existing files are never overwritten (delete one first to regenerate it). Prints no real value.
set -euo pipefail
root=$(git -C "$(dirname "$0")" rev-parse --show-toplevel)
tokens="$root/local/tokens.env"
[ -r "$tokens" ] || { echo "local/tokens.env is missing: see docs/fork/README.md, step 3."; exit 1; }
# shellcheck disable=SC1090
set -a; . "$tokens"; set +a
: "${SERVER_HOST:?SERVER_HOST is empty in local/tokens.env}"
: "${SERVICE_USER:?SERVICE_USER is empty in local/tokens.env}"
umask 077

if [ -e "$root/local/inventory.ini" ]; then
  echo "local/inventory.ini exists, left unchanged."
else
  cat >"$root/local/inventory.ini" <<EOF
# Written by deploy/podman/bin/local-setup.sh from local/tokens.env. Never tracked.
[partdb]
server ansible_host=$SERVER_HOST ansible_user=$SERVICE_USER
EOF
  echo "wrote local/inventory.ini"
fi

if [ -e "$root/local/vars.yml" ]; then
  echo "local/vars.yml exists, left unchanged."
else
  short=${SERVER_HOST%%.*}
  cat >"$root/local/vars.yml" <<EOF
---
# Written by deploy/podman/bin/local-setup.sh from local/tokens.env. Never tracked.
# Overrides deploy/podman/group_vars/all.yml. See deploy/podman/vars.example.yml.
partdb_public_host: $SERVER_HOST
EOF
  if [ "$short" != "$SERVER_HOST" ]; then
    printf '# Uncomment if the browser also uses the short name:\n# partdb_extra_hosts:\n#   - %s\n' "$short" >>"$root/local/vars.yml"
  fi
  echo "wrote local/vars.yml"
fi
