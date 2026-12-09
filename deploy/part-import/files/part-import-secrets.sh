#!/bin/bash
# Runs ON THE SERVER as the service user (started by `make -C deploy/part-import secrets`). No sudo. OWNER'S STEP.
# Creates the three Podman secrets of the part-import web app (ADR 0011):
#   part-import-secret-key     random, made here; signs the login cookie (replacing it logs everybody out)
#   part-import-partdb-token   the web app's own API token of the Part-DB user `importer`, pasted at a prompt
#   part-import-password-hash  the hash of the admin password, typed at a prompt (twice); the password is not kept
# Argument: missing (default: create only what is missing) | token | password | key (replace that one).
# Values travel only through pipes and a private memory folder; nothing is printed, nothing is on a command line.
set -euo pipefail
what=${1:-missing}
key=part-import-secret-key token=part-import-partdb-token hash=part-import-password-hash
unit=part-import-web.service
changed=0

wanted() {  # wanted <secret> <word>: replace it when asked for by name, or create it when missing
  [ "$what" = "$2" ] || { [ "$what" = missing ] && ! podman secret exists "$1"; }
}

if wanted "$key" key; then
  head -c 48 /dev/urandom | base64 -w0 | podman secret create --replace "$key" - >/dev/null
  echo "$key: created"; changed=1
else
  echo "$key: kept"
fi

if wanted "$token" token; then
  echo "Part-DB: log in as importer, then user menu -> Settings -> API tokens -> new token, level 'Edit'."
  echo "Name it so you recognise it (e.g. 'part-import web'); copy it once shown."
  IFS= read -rsp "Paste the API token (nothing is shown): " value; echo
  case "$value" in
    ''|*[[:space:]]*) echo "REFUSED: empty or contains spaces; nothing was changed."; exit 2 ;;
  esac
  [ ${#value} -ge 20 ] || { echo "REFUSED: too short for a Part-DB token; nothing was changed."; exit 2; }
  printf '%s' "$value" | podman secret create --replace "$token" - >/dev/null
  unset value
  echo "$token: stored"; changed=1
else
  echo "$token: kept"
fi

if wanted "$hash" password; then
  image=$(podman images --format '{{.Repository}}:{{.Tag}}' localhost/part-import-web | head -1)
  [ -n "$image" ] || { echo "REFUSED: no part-import image yet; run  make -C deploy/part-import build  first."; exit 2; }
  # A private memory folder (tmpfs under /run/user) for the moment between the prompt and `podman secret create`.
  dir=$(mktemp -d "$XDG_RUNTIME_DIR/part-import-XXXXXX")
  cleanup() { rm -r -- "$dir"; }
  trap cleanup EXIT
  # The image's own tool asks for the password twice and writes only its hash. No network, no capabilities.
  podman run --rm -it --network none --read-only --cap-drop all --user 0:0 -v "$dir:/out" "$image" \
    python -m partdb_invoice_import.web.passwd /out/password-hash
  podman secret create --replace "$hash" "$dir/password-hash" >/dev/null
  echo "$hash: stored"; changed=1
else
  echo "$hash: kept"
fi

if [ $changed -eq 1 ] && systemctl --user is-active --quiet "$unit"; then
  systemctl --user restart "$unit"
  echo "restarted $unit, so it reads the new secret(s)"
fi
