#!/usr/bin/env bash
# Contract check of the invoice import against a Part-DB image (phase I6, docs/fork/upgrade.md).
#
#   invoice-import-contract.sh [IMAGE]     default: the pinned image of group_vars/all.yml (repo@digest)
#
# Starts a throw-away Part-DB from IMAGE on this Mac only (127.0.0.1:8091, container partdb-contract, one anonymous volume),
# prepares it (admin password, an `importer` user in group "users" with API access, an Edit token), then runs
#   1. the tool's own tests (golden CSV files and the unit tests),
#   2. the live tests: CSV import through "Tools -> Import parts" and plan/apply through the API,
#   3. the part-import web app (PI10): its image is built on this Mac and run as on the server, then login, upload,
#      plan and apply through it (deploy/part-import/bin/container-test.sh),
# and removes the container again, also when a step fails. Secrets stay in a private temporary folder that is
# deleted at the end; nothing is printed. Exit code 0 = the image keeps the contract.
set -euo pipefail

root=$(git -C "$(dirname "$0")" rev-parse --show-toplevel)
vars="$root/deploy/podman/group_vars/all.yml"
tool="$root/tools/invoice-import"
name=partdb-contract
port=8091
url="http://127.0.0.1:$port/"

if [ $# -gt 0 ] && [ -n "$1" ]; then
  image=$1
else
  image="$(awk '/^partdb_image_repo:/{print $2}' "$vars")@$(awk '/^partdb_image_digest:/{print $2}' "$vars")"
fi
case "$image" in
  *[!A-Za-z0-9./:@_-]*) echo "IMAGE contains unexpected characters: $image"; exit 2 ;;
esac

[ -x "$tool/.venv/bin/python" ] || { echo "First: make -C tools/invoice-import venv"; exit 2; }
[ -x "$root/deploy/podman/.venv-infra/bin/ansible-playbook" ] || { echo "First: make -C deploy/podman ansible-setup"; exit 2; }
podman info >/dev/null 2>&1 || { echo "Podman is not running: podman machine start"; exit 2; }
if podman container exists "$name"; then
  echo "A container $name exists already (an earlier run was interrupted?). Remove it: podman rm -f $name"; exit 2
fi

work=$(mktemp -d "${TMPDIR:-/tmp}/partdb-contract.XXXXXX")
chmod 700 "$work"
cleanup() {
  podman rm -f -v "$name" >/dev/null 2>&1 || true   # -v: also its anonymous volume
  rm -f "$work/admin-password" "$work/importer-password" "$work/importer-token"
  rmdir "$work" 2>/dev/null || true
}
trap cleanup EXIT

echo "== image: $image"
podman pull -q "$image" >/dev/null
# TRUSTED_HOSTS as on the server: Part-DB refuses every other host name, also its own container name (found in PI9).
# Read-only with the same memory folders as the server (P7, ADR 0010): a new version that writes elsewhere fails here.
podman run -d --name "$name" -p "127.0.0.1:$port:80" -v /var/www/html/var/db \
  --read-only --tmpfs /var/www/html/var:rw,mode=0755,U,size=256m --tmpfs /var/lib/php/sessions:rw,mode=1733,size=64m \
  -e APP_ENV=docker \
  -e TRUSTED_HOSTS='^(localhost|127[.]0[.]0[.]1|server[.]example[.]internal)$' \
  -e DATABASE_URL='sqlite:///%kernel.project_dir%/var/db/app.db' \
  -e DB_AUTOMIGRATE=true \
  -e DEFAULT_LANG=en -e DEFAULT_TIMEZONE=Europe/Berlin -e BASE_CURRENCY=EUR \
  -e CHECK_FOR_UPDATES=0 \
  "$image" >/dev/null

code=000
for _ in $(seq 1 90); do
  code=$(curl -s -o /dev/null -w '%{http_code}' "${url}en/login" || true)
  [ "$code" = 200 ] && break
  sleep 2
done
[ "$code" = 200 ] || { echo "Part-DB did not start (login page: HTTP $code). Last log lines:"; podman logs --tail 20 "$name" 2>&1 | sed -E 's/.*[Pp]ass(word)?.*/[line hidden]/'; exit 1; }
echo "   Part-DB $(podman image inspect "$image" --format '{{index .Labels "org.opencontainers.image.version"}}' 2>/dev/null) is up"

# The first start prints the initial admin password into the log: take it from there, straight into a private file.
(umask 077; podman logs "$name" 2>&1 | sed -nE 's/.*[Pp]assword[^:]*: *([^ ]+).*/\1/p' | tail -1 | tr -d '\n' > "$work/admin-password")
[ -s "$work/admin-password" ] || { echo "The initial admin password was not found in the log."; exit 1; }

echo "== prepare: admin, user importer (group users + API), Edit token"
"$tool/.venv/bin/python" -I "$tool/bin/prepare-partdb.py" --url "$url" --dir "$work"

echo "== 1. tool tests (golden CSV files, unit tests)"
make -s -C "$tool" test
echo "== 2. live tests against $image"
PARTDB_TEST_URL="$url" PARTDB_TEST_TOKEN_FILE="$work/importer-token" PARTDB_TEST_ADMIN_PASSWORD_FILE="$work/admin-password" \
  "$tool/.venv/bin/python" -m pytest -q -m partdb --rootdir "$tool" "$tool/tests"
echo "== 3. the part-import web app in its container against $image"
PART_IMPORT_TEST_PARTDB_CONTAINER="$name" PART_IMPORT_TEST_PARTDB_URL="$url" \
  PART_IMPORT_TEST_PARTDB_TOKEN_FILE="$work/importer-token" "$root/deploy/part-import/bin/container-test.sh"
echo "== CONTRACT OK: $image"
