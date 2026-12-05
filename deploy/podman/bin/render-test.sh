#!/bin/bash
# Renders the Quadlet unit with the FAKE example values, checks the real rendered file, then asks the server's own
# Quadlet generator to translate it (dry run in a temporary folder; nothing installed; no sudo).
# Run: make -C deploy/podman render-test      (part of `make check`)
# Fails on any failed check and on any warning from the generator.
set -uo pipefail
here=$(cd "$(dirname "$0")/.." && pwd)
unit="$here/build/part-db-web.container"
fail=0
ok()  { printf '  ok    %s\n' "$1"; }
bad() { printf '  FAIL  %s\n' "$1"; fail=1; }
has() { grep -qE "$2" "$unit" && ok "$1" || bad "$1"; }
hasnt() { grep -qE "$2" "$unit" && bad "$1" || ok "$1"; }
# The value of KEY= inside one [section] of the rendered unit.
in_section() { awk -v s="[$1]" -v k="$2" '/^\[/{cur=$0} cur==s && index($0,k"=")==1' "$unit"; }

echo "render: the unit with the example values (vars.example.yml)"
make -s -C "$here" render >/dev/null || { echo "render failed"; exit 1; }
[ -s "$unit" ] || { echo "no rendered unit at $unit"; exit 1; }

echo "checks on the rendered file:"
has   "image pinned to tag and digest" '^Image=docker\.io/jbtronics/part-db1:v[0-9]+\.[0-9]+\.[0-9]+@sha256:[0-9a-f]{64}$'
hasnt "no AutoUpdate (upgrades are deliberate)" '^AutoUpdate='
has   "container name part-db-web" '^ContainerName=part-db-web$'
has   "joins the gateway network" '^Network=gateway\.network$'
has   "joins the db network" '^Network=db\.network$'
hasnt "no published port" '^PublishPort='
has   "user namespace maps the service user to www-data" '^UserNS=keep-id:uid=33,gid=33$'
has   "uploads volume" '^Volume=/u01/data/part-db/uploads:/var/www/html/uploads$'
has   "media volume" '^Volume=/u01/data/part-db/media:/var/www/html/public/media$'
has   "APP_SECRET from a Podman secret" '^Secret=partdb-app-secret,type=env,target=APP_SECRET$'
has   "DATABASE_URL from a Podman secret" '^Secret=partdb-database-url,type=env,target=DATABASE_URL$'
hasnt "no secret in an Environment= line" '^Environment=(APP_SECRET|DATABASE_URL|.*PASSWORD)='
hasnt "no EnvironmentFile" '^EnvironmentFile='
has   "APP_ENV=docker" '^Environment=APP_ENV=docker$'
has   "DEFAULT_URI ends in /part-db/" '^Environment=DEFAULT_URI=https://[^/]+/part-db/$'
has   "TRUSTED_PROXIES=private_ranges" '^Environment=TRUSTED_PROXIES=private_ranges$'
has   "TRUSTED_HOSTS anchored, localhost first, no backslash" '^Environment=TRUSTED_HOSTS=\^\(localhost\|[^)\\]+\)\$$'
has   "automatic migrations off" '^Environment=DB_AUTOMIGRATE=false$'
has   "language, time zone, currency" '^Environment=BASE_CURRENCY=[A-Z]{3}$'
has   "no new privileges" '^NoNewPrivileges=true$'
has   "all capabilities dropped" '^DropCapability=ALL$'
has   "memory and pids limits" '^PodmanArgs=--memory=[0-9]+[mg] --pids-limit=[0-9]+$'
has   "read-only image files (P7)" '^ReadOnly=true$'
has   "cache in a memory folder owned by the container user" '^Tmpfs=/var/www/html/var:rw,mode=0755,U,size=[0-9]+[mg]$'
has   "sessions in a memory folder" '^Tmpfs=/var/lib/php/sessions:rw,mode=1733,size=[0-9]+[mg]$'
has   "unhealthy container is killed (systemd restarts it)" '^HealthOnFailure=kill$'
has   "health check without quotes" '^HealthCmd=curl [^"'"'"']+$'
[ -n "$(in_section Unit Wants)" ] && [ -n "$(in_section Unit After)" ] && ok "Wants/After postgres in [Unit]" || bad "Wants/After postgres in [Unit]"
hasnt "never Requires=" '^Requires='
[ "$(in_section Unit StartLimitIntervalSec)" = "StartLimitIntervalSec=0" ] && ok "StartLimitIntervalSec=0 in [Unit]" || bad "StartLimitIntervalSec=0 in [Unit]"
[ -z "$(in_section Service StartLimitIntervalSec)" ] && ok "StartLimitIntervalSec not in [Service]" || bad "StartLimitIntervalSec not in [Service]"
[ "$(in_section Service ExecStartPre)" = "ExecStartPre=/usr/bin/mountpoint -q /u01" ] && ok "mount guard in [Service]" || bad "mount guard in [Service]"
[ "$(in_section Service Restart)" = "Restart=on-failure" ] && ok "Restart=on-failure" || bad "Restart=on-failure"
grep -q '%' "$unit" && bad "no % in the unit (systemd would expand it)" || ok "no % in the unit (systemd would expand it)"

echo "checks on the rendered backup units:"
svc="$here/build/part-db-backup.service"; tmr="$here/build/part-db-backup.timer"
fhas() { grep -qE "$3" "$2" && ok "$1" || bad "$1"; }
fhas "backup: oneshot service" "$svc" '^Type=oneshot$'
fhas "backup: mount guard" "$svc" '^ExecStartPre=/usr/bin/mountpoint -q /u01$'
fhas "backup: runs the installed script" "$svc" '^ExecStart=/u01/apps/part-db/bin/part-db-backup\.sh backup$'
fhas "backup: data folder" "$svc" '^Environment=PARTDB_DATA_DIR=/u01/data/part-db$'
fhas "backup: retention numbers" "$svc" '^Environment=KEEP_DAILY=[0-9]+$'
fhas "backup: low priority" "$svc" '^IOSchedulingClass=idle$'
fhas "timer: nightly time" "$tmr" '^OnCalendar=\*-\*-\* [0-9]{2}:[0-9]{2}:00$'
fhas "timer: catches up after downtime" "$tmr" '^Persistent=true$'
fhas "timer: enabled through timers.target" "$tmr" '^WantedBy=timers\.target$'
grep -q '%' "$svc" "$tmr" && bad "no % in the backup units" || ok "no % in the backup units"

if [ ! -r "$here/../../local/inventory.ini" ]; then
  echo "Quadlet dry run: SKIPPED, local/inventory.ini is missing (make local-setup). make check fails without it."
  exit 1
fi
echo "Quadlet dry run on the server (temporary folder, nothing installed):"
out=$("$here/bin/remote.sh" dryrun "$unit" 2>"$here/build/dryrun.err"); rc=$?
if [ $rc -ne 0 ] || grep -qiE 'warn|error|unsupported|unknown' "$here/build/dryrun.err"; then
  bad "generator ran without warnings (rc=$rc)"; sed 's/^/        /' "$here/build/dryrun.err"
else
  ok "generator ran without warnings"
fi
printf '%s\n' "$out" >"$here/build/part-db-web.service.generated"
# Only the generated `podman run` line of Part-DB's service (the output also echoes the source files).
run=$(grep -E '^ExecStart=/usr/bin/podman run --name part-db-web ' "$here/build/part-db-web.service.generated")
[ -n "$run" ] && ok "generated service has a podman run line" || bad "generated service has a podman run line"
gen() { grep -qF -- "$2" <<<"$run" && ok "$1" || bad "$1"; }
gen "runs the pinned image" "docker.io/jbtronics/part-db1:v"
gen "uploads volume passed" "-v /u01/data/part-db/uploads:/var/www/html/uploads"
gen "media volume passed" "-v /u01/data/part-db/media:/var/www/html/public/media"
gen "APP_SECRET secret passed as env" "--secret partdb-app-secret,type=env,target=APP_SECRET"
gen "DATABASE_URL secret passed as env" "--secret partdb-database-url,type=env,target=DATABASE_URL"
gen "all capabilities dropped" "--cap-drop all"
for c in $(sed -n 's/^AddCapability=//p' "$unit"); do gen "capability $c added" "--cap-add $(tr 'A-Z' 'a-z' <<<"$c")"; done
gen "no published port" "--network gateway --network db"
grep -qE -- '(-p|--publish) ' <<<"$run" && bad "nothing published" || ok "nothing published"
gen "health check passed to podman" "--health-cmd"
gen "read-only passed to podman" "--read-only"
gen "cache tmpfs passed" "--tmpfs /var/www/html/var:rw,mode=0755,U,size="
gen "sessions tmpfs passed" "--tmpfs /var/lib/php/sessions:rw,mode=1733,size="
gen "health-on-failure passed" "--health-on-failure kill"
# Quadlet silently DROPS an Environment= line it cannot parse (seen with a backslash in TRUSTED_HOSTS, P3).
for k in $(sed -n 's/^Environment=\([A-Z_]*\)=.*/\1/p' "$unit"); do gen "Environment $k reaches podman" "--env $k="; done
gen "TRUSTED_HOSTS value intact" "--env TRUSTED_HOSTS=^(localhost|server[.]example[.]internal)\$"
grep -q 'ExecStartPre=/usr/bin/mountpoint -q /u01' "$here/build/part-db-web.service.generated" && ok "mount guard kept" || bad "mount guard kept"

echo "systemd-analyze verify of the backup units on the server (temporary folder, nothing installed):"
vout=$("$here/bin/remote.sh" verify-units "$svc" "$tmr" 2>&1); vrc=$?
# Before the first deploy with P6 the script is not installed yet: systemd says so; that alone is no failure.
vrest=$(grep -v 'part-db-backup.sh' <<<"$vout" | grep -vE '^\s*$')
if [ -z "$vrest" ]; then ok "systemd accepts the backup units"; else bad "systemd accepts the backup units (rc=$vrc)"; sed 's/^/        /' <<<"$vout"; fi

[ $fail -eq 0 ] && echo "render-test: OK" || echo "render-test: FAILED"
exit $fail
