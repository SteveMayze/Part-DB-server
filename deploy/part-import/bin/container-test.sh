#!/bin/bash
# PI7 item 6: build the image on this Mac and run it with the settings of the REAL rendered unit (read-only, no
# capabilities, secrets as files, memory folder for uploads, limits, health check) against the throw-away Part-DB,
# then drive login, upload, plan and apply through it (bin/container-test.py) as the gateway will (prefix stripped,
# X-Forwarded-Prefix and -Proto set). Everything it creates is removed at the end. Nothing touches the server.
# Needs: the Podman machine running, the throw-away Part-DB container `partdb-spike`, tools/invoice-import/.venv.
set -uo pipefail
here=$(cd "$(dirname "$0")/.." && pwd)
root=$(git -C "$here" rev-parse --show-toplevel)
unit="$here/build/part-import-web.container"
py="$root/tools/invoice-import/.venv/bin/python"
image=localhost/part-import-web:pi7-test
name=pi7-part-import
net=pi7-test
# The Part-DB to test against: the throw-away one, or the one the contract check started (invoice-import-contract.sh).
spike=${PART_IMPORT_TEST_PARTDB_CONTAINER:-partdb-spike}
partdb_url=${PART_IMPORT_TEST_PARTDB_URL:-http://127.0.0.1:8089/}
token_file=${PART_IMPORT_TEST_PARTDB_TOKEN_FILE:-$root/local/spike/api-token}
port=8092
fail=0
ok()  { printf '  ok    %s\n' "$1"; }
bad() { printf '  FAIL  %s\n' "$1"; fail=1; }

podman container exists "$spike" || { echo "the throw-away Part-DB container $spike is missing"; exit 1; }
[ -x "$py" ] || { echo "tools/invoice-import/.venv is missing: make -C tools/invoice-import venv"; exit 1; }
make -s -C "$here" render TAG=0123456789ab >/dev/null || { echo "render failed"; exit 1; }

ctx=$(mktemp -d)
mapdir=$(mktemp -d "$HOME/.part-import-test-XXXXXX")   # under $HOME: the Podman machine can mount it
cleanup() {
  podman rm -f "$name" >/dev/null 2>&1
  for s in partdb-token password-hash secret-key; do podman secret rm "pi7-$s" >/dev/null 2>&1; done
  podman network disconnect "$net" "$spike" >/dev/null 2>&1
  podman network rm "$net" >/dev/null 2>&1
  podman rmi "$image" >/dev/null 2>&1
  rm -r -- "$ctx" "$mapdir"
}
trap cleanup EXIT

echo "build: the image from the working tree (tracked and new files; the server builds the commit)"
git -C "$root" ls-files -co --exclude-standard -- tools/invoice-import deploy/part-import/Containerfile \
    deploy/part-import/requirements.lock | (cd "$root" && COPYFILE_DISABLE=1 tar -c -T -) | tar -x -C "$ctx"
podman build --quiet --tag "$image" --file "$ctx/deploy/part-import/Containerfile" "$ctx" >/dev/null \
  && ok "image built" || { bad "image built"; exit 1; }

echo "secrets (test values only): the throw-away token, a random password, a random key"
password=$("$py" -c "import secrets; print(secrets.token_urlsafe(18))")
podman secret create "pi7-partdb-token" - <"$token_file" >/dev/null
PW="$password" "$py" -c "import os; from werkzeug.security import generate_password_hash as g; print(g(os.environ['PW']), end='')" \
  | podman secret create "pi7-password-hash" - >/dev/null
"$py" -c "import secrets; print(secrets.token_urlsafe(48), end='')" | podman secret create "pi7-secret-key" - >/dev/null
printf '{}\n' >"$mapdir/mapping.yaml"

echo "network: $net with the throw-away Part-DB (as part-db-web shares the gateway network on the server)"
podman network create "$net" >/dev/null && podman network connect "$net" "$spike"

# The podman run arguments, translated from the rendered unit (only the Part-DB address, the secret names, the
# mapping file's place and the network differ; a port is published on 127.0.0.1 for this test only).
args=(--name "$name" --network "$net" -p "127.0.0.1:$port:8000")
while IFS= read -r line; do
  key=${line%%=*}; value=${line#*=}
  case "$key" in
    Secret) args+=(--secret "pi7-${value#part-import-}") ;;
    Environment)
      case "$value" in
        PART_IMPORT_PARTDB_URL=*) args+=(-e "PART_IMPORT_PARTDB_URL=http://$spike:80/") ;;
        *) args+=(-e "$value") ;;
      esac ;;
    Volume) args+=(-v "$mapdir/mapping.yaml:${value#*:}") ;;
    Tmpfs) args+=(--tmpfs "$value") ;;
    ReadOnly) [ "$value" = true ] && args+=(--read-only) ;;
    NoNewPrivileges) [ "$value" = true ] && args+=(--security-opt no-new-privileges) ;;
    DropCapability) args+=(--cap-drop "$value") ;;
    AddCapability) args+=(--cap-add "$value") ;;
    PodmanArgs) read -r -a extra <<<"$value"; args+=("${extra[@]}") ;;
    HealthCmd) args+=(--health-cmd "$value") ;;
  esac
done < <(sed -n '/^\[Container\]/,/^\[/p' "$unit" | grep -E '^[A-Za-z]+=')
podman run -d "${args[@]}" "$image" >/dev/null && ok "container started" || { bad "container started"; exit 1; }

for _ in $(seq 1 30); do podman healthcheck run "$name" >/dev/null 2>&1 && break; sleep 1; done
podman healthcheck run "$name" >/dev/null 2>&1 && ok "health check passes" || bad "health check passes"

echo "the running container:"
[ "$(podman inspect --format '{{.HostConfig.ReadonlyRootfs}}' "$name")" = true ] && ok "read-only image files" || bad "read-only image files"
capeff=$(podman exec "$name" sh -c 'grep CapEff /proc/1/status' | awk '{print $2}')
[ "$capeff" = 0000000000000000 ] && ok "no capabilities at all (CapEff $capeff)" || bad "no capabilities at all (CapEff $capeff)"
capbnd=$(podman exec "$name" sh -c 'grep CapBnd /proc/1/status' | awk '{print $2}')
[ "$capbnd" = 0000000000000000 ] && ok "none can be gained (CapBnd $capbnd)" || bad "none can be gained (CapBnd $capbnd)"
[ "$(podman exec "$name" id -u)" = 10001 ] && ok "runs as user 10001, not root" || bad "runs as user 10001, not root"
podman exec "$name" sh -c 'touch /opt/x' >/dev/null 2>&1 && bad "image files cannot be written" || ok "image files cannot be written"
podman exec "$name" sh -c 'touch /uploads/x && rm /uploads/x' >/dev/null 2>&1 && ok "uploads memory folder writable" || bad "uploads memory folder writable"
[ "$(podman exec "$name" sh -c 'stat -c %a /run/secrets/partdb-token')" = 400 ] && ok "secret files readable by the app user only" || bad "secret files readable by the app user only"
podman exec "$name" sh -c 'env' | grep -qiE 'tcp_|scrypt:|pbkdf2:' && bad "no secret value in the environment" || ok "no secret value in the environment"

[ "$(podman exec "$name" python -m partdb_invoice_import.web.health --partdb 2>/dev/null)" = yes ] && ok "reaches Part-DB by its internal address" || bad "reaches Part-DB by its internal address"

echo "the pages through the container (as the gateway will call them):"
PART_IMPORT_TEST_URL="http://127.0.0.1:$port" PART_IMPORT_TEST_PASSWORD="$password" \
PART_IMPORT_TEST_PARTDB="$partdb_url" PART_IMPORT_TEST_TOKEN_FILE="$token_file" \
  "$py" "$here/bin/container-test.py" || fail=1

echo "after the test:"
logs=$(podman logs "$name" 2>&1)
grep -qE 'plan: 1 document\(s\)' <<<"$logs" && ok "the app logged the plan (counts only)" || bad "the app logged the plan (counts only)"
grep -qE '8[0-9]{7}|TSTCT|ctest\.pdf|tcp_' <<<"$logs" && bad "logs carry no document data or token" || ok "logs carry no document data or token"
[ -z "$(podman exec "$name" ls -A /uploads)" ] && ok "uploads deleted after apply" || bad "uploads deleted after apply"
echo "  memory in use: $(podman stats --no-stream --format '{{.MemUsage}}' "$name"); processes: $(podman stats --no-stream --format '{{.PIDs}}' "$name")"

[ $fail -eq 0 ] && echo "container-test: OK" || echo "container-test: FAILED"
exit $fail
