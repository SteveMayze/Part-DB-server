#!/bin/bash
# Renders the Quadlet unit with the FAKE example values, checks the real rendered file, then asks the server's own
# Quadlet generator to translate it (dry run in a temporary folder; nothing installed; no sudo).
# Run: make -C deploy/part-import render-test      (part of `make check`). Fails on any failed check or warning.
set -uo pipefail
here=$(cd "$(dirname "$0")/.." && pwd)
unit="$here/build/part-import-web.container"
fail=0
ok()  { printf '  ok    %s\n' "$1"; }
bad() { printf '  FAIL  %s\n' "$1"; fail=1; }
has() { grep -qE "$2" "$unit" && ok "$1" || bad "$1"; }
hasnt() { grep -qE "$2" "$unit" && bad "$1" || ok "$1"; }
in_section() { awk -v s="[$1]" -v k="$2" '/^\[/{cur=$0} cur==s && index($0,k"=")==1' "$unit"; }

echo "render: the unit with the example values"
make -s -C "$here" render TAG=0123456789ab >/dev/null || { echo "render failed"; exit 1; }
[ -s "$unit" ] || { echo "no rendered unit at $unit"; exit 1; }

echo "checks on the rendered file:"
has   "image built locally from a commit" '^Image=localhost/part-import-web:[0-9a-f]{12}$'
has   "never pulled (there is no registry)" '^Pull=never$'
hasnt "no AutoUpdate" '^AutoUpdate='
has   "container name part-import-web" '^ContainerName=part-import-web$'
has   "joins the gateway network" '^Network=gateway\.network$'
[ "$(grep -c '^Network=' "$unit")" = 1 ] && ok "only the gateway network (not db)" || bad "only the gateway network (not db)"
hasnt "no published port" '^PublishPort='
for s in part-import-partdb-token:partdb-token part-import-password-hash:password-hash part-import-secret-key:secret-key; do
  has "secret ${s%%:*} mounted as a file for the app user only" \
      "^Secret=${s%%:*},type=mount,target=/run/secrets/${s##*:},uid=10001,gid=10001,mode=0400$"
done
hasnt "no secret as an environment variable" '^Secret=.*type=env'
hasnt "no secret value in an Environment= line" '^Environment=[A-Z_]*(TOKEN|PASSWORD|SECRET|KEY)[A-Z_]*=[^/]'
hasnt "no EnvironmentFile" '^EnvironmentFile='
has   "token read from its file" '^Environment=PART_IMPORT_TOKEN_FILE=/run/secrets/partdb-token$'
has   "Part-DB over the internal network" '^Environment=PART_IMPORT_PARTDB_URL=http://part-db-web:80/$'
has   "public Part-DB address for links" '^Environment=PART_IMPORT_PARTDB_PUBLIC_URL=https://[^/]+/part-db/$'
has   "prefix /part-import" '^Environment=PART_IMPORT_PREFIX=/part-import$'
hasnt "cookie Secure not switched off" '^Environment=PART_IMPORT_COOKIE_SECURE='
has   "uploads in the memory folder" '^Environment=PART_IMPORT_UPLOAD_DIR=/uploads$'
has   "mapping mounted read-only" '^Volume=/u01/apps/part-import/mapping\.yaml:/config/mapping\.yaml:ro$'
[ "$(grep -c '^Volume=' "$unit")" = 1 ] && ok "no other volume (no data folder)" || bad "no other volume (no data folder)"
has   "read-only image files" '^ReadOnly=true$'
has   "uploads tmpfs with a size cap, owned by the app user" '^Tmpfs=/uploads:rw,mode=0700,U,size=[0-9]+[mg]$'
has   "no new privileges" '^NoNewPrivileges=true$'
has   "all capabilities dropped" '^DropCapability=ALL$'
hasnt "none added back" '^AddCapability='
has   "memory and pids limits" '^PodmanArgs=--memory=[0-9]+[mg] --pids-limit=[0-9]+$'
has   "health check without quotes" '^HealthCmd=python -m partdb_invoice_import\.web\.health$'
has   "unhealthy container is killed (systemd restarts it)" '^HealthOnFailure=kill$'
hasnt "independent of Part-DB: no Requires=" '^Requires='
hasnt "independent of Part-DB: no Wants/After on it" '^(Wants|After|BindsTo)=.*part-db'
[ "$(in_section Unit StartLimitIntervalSec)" = "StartLimitIntervalSec=0" ] && ok "StartLimitIntervalSec=0 in [Unit]" || bad "StartLimitIntervalSec=0 in [Unit]"
[ -z "$(in_section Service StartLimitIntervalSec)" ] && ok "StartLimitIntervalSec not in [Service]" || bad "StartLimitIntervalSec not in [Service]"
[ "$(in_section Service ExecStartPre)" = "ExecStartPre=/usr/bin/mountpoint -q /u01" ] && ok "mount guard in [Service]" || bad "mount guard in [Service]"
[ "$(in_section Service Restart)" = "Restart=on-failure" ] && ok "Restart=on-failure" || bad "Restart=on-failure"
grep -q '%' "$unit" && bad "no % in the unit (systemd would expand it)" || ok "no % in the unit (systemd would expand it)"

if [ ! -r "$here/../../local/inventory.ini" ]; then
  echo "Quadlet dry run: SKIPPED, local/inventory.ini is missing (make -C deploy/podman local-setup). check fails."
  exit 1
fi
echo "Quadlet dry run on the server (temporary folder, nothing installed):"
out=$("$here/bin/remote.sh" dryrun "$unit" 2>"$here/build/dryrun.err"); rc=$?
if [ $rc -ne 0 ] || grep -qiE 'warn|error|unsupported|unknown' "$here/build/dryrun.err"; then
  bad "generator ran without warnings (rc=$rc)"; sed 's/^/        /' "$here/build/dryrun.err"
else
  ok "generator ran without warnings"
fi
printf '%s\n' "$out" >"$here/build/part-import-web.service.generated"
run=$(grep -E '^ExecStart=/usr/bin/podman run --name part-import-web ' "$here/build/part-import-web.service.generated")
[ -n "$run" ] && ok "generated service has a podman run line" || bad "generated service has a podman run line"
gen() { grep -qF -- "$2" <<<"$run" && ok "$1" || bad "$1"; }
gen "runs the local image" "localhost/part-import-web:0123456789ab"
gen "never pulls" "--pull never"
gen "gateway network only" "--network gateway"
grep -qF -- "--network db" <<<"$run" && bad "not on the db network" || ok "not on the db network"
grep -qE -- '(-p|--publish) ' <<<"$run" && bad "nothing published" || ok "nothing published"
gen "token secret as a file" "--secret part-import-partdb-token,type=mount,target=/run/secrets/partdb-token,uid=10001,gid=10001,mode=0400"
gen "hash secret as a file" "--secret part-import-password-hash,type=mount,target=/run/secrets/password-hash,uid=10001,gid=10001,mode=0400"
gen "key secret as a file" "--secret part-import-secret-key,type=mount,target=/run/secrets/secret-key,uid=10001,gid=10001,mode=0400"
gen "mapping volume read-only" "-v /u01/apps/part-import/mapping.yaml:/config/mapping.yaml:ro"
gen "read-only passed to podman" "--read-only"
gen "uploads tmpfs passed" "--tmpfs /uploads:rw,mode=0700,U,size="
gen "all capabilities dropped" "--cap-drop all"
grep -qF -- "--cap-add" <<<"$run" && bad "no capability added" || ok "no capability added"
gen "no new privileges" "--security-opt=no-new-privileges"
gen "memory limit" "--memory="
gen "health check passed to podman" "--health-cmd"
gen "health-on-failure passed" "--health-on-failure kill"
# Quadlet silently DROPS an Environment= line it cannot parse (seen in Part-DB's P3).
for k in $(sed -n 's/^Environment=\([A-Z_]*\)=.*/\1/p' "$unit"); do gen "Environment $k reaches podman" "--env $k="; done
grep -q 'ExecStartPre=/usr/bin/mountpoint -q /u01' "$here/build/part-import-web.service.generated" && ok "mount guard kept" || bad "mount guard kept"
grep -qE '^(Requires|Wants|After)=.*part-db-web' "$here/build/part-import-web.service.generated" && bad "generated service independent of Part-DB" || ok "generated service independent of Part-DB"

[ $fail -eq 0 ] && echo "render-test: OK" || echo "render-test: FAILED"
exit $fail
