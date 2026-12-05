#!/bin/bash
# Small commands on the server as the service user, over SSH. No sudo. Used by the Makefile:
#   remote.sh logs [N]        last N lines of Part-DB's journal (lines mentioning a password are hidden)
#   remote.sh console ARGS    php bin/console ARGS inside the container, as www-data
#   remote.sh start|stop|restart
#   remote.sh dryrun FILE     Quadlet generator dry run of a rendered unit (in a temporary folder, removed afterwards)
#   remote.sh dump-now        run the gateway's dump service now and list the newest Part-DB dumps
#   remote.sh files-backup    run the files backup (part-db-backup.service) now and show its result
#   remote.sh restore-drill   restore the newest files archive into a scratch folder and compare (touches nothing live)
#   remote.sh verify-units F… systemd-analyze verify of rendered user units (in a temporary folder, removed afterwards)
set -euo pipefail
root=$(git -C "$(dirname "$0")" rev-parse --show-toplevel)
inv="$root/local/inventory.ini"
[ -r "$inv" ] || { echo "local/inventory.ini is missing: run  make -C deploy/podman local-setup"; exit 1; }
target=$(awk '/^\[partdb\]/{f=1;next} /^\[/{f=0} f && $1 !~ /^#/ && NF {
  for (i=1;i<=NF;i++) { if ($i ~ /^ansible_host=/) h=substr($i,14); if ($i ~ /^ansible_user=/) u=substr($i,14) }
  print u "@" h; exit }' "$inv")
[ -n "$target" ] && [ "$target" != "@" ] || { echo "no [partdb] host in local/inventory.ini"; exit 1; }
unit=part-db-web
env='export XDG_RUNTIME_DIR=/run/user/$(id -u);'

case "${1:-}" in
  logs)
    n=${2:-100}; [[ "$n" =~ ^[0-9]+$ ]] || { echo "N must be a number"; exit 1; }
    # The first migration prints the initial admin password: such lines are never shown here.
    ssh "$target" "$env journalctl --user -u $unit.service -n $n --no-pager -o short-iso" \
      | sed -E 's/.*[Pp]ass(word)?.*/[line hidden: it mentions a password; read it on the server if you need it]/'
    ;;
  console)
    shift; [ $# -gt 0 ] || { echo 'Give CMD="...", for example: make console CMD="partdb:check-requirements"'; exit 1; }
    tty=-i; [ -t 0 ] && tty=-it
    ssh -t "$target" "$env podman exec $tty --user www-data $unit php bin/console $(printf '%q ' "$@")"
    ;;
  start|stop|restart)
    ssh "$target" "$env systemctl --user $1 $unit.service && systemctl --user is-active $unit.service || true"
    ;;
  dryrun)
    f=${2:?give the rendered unit file}
    d=$(ssh "$target" mktemp -d)
    trap 'ssh "$target" rm -rf "$d"' EXIT
    scp -q "$f" "$target:$d/"
    # Quadlet resolves Network=gateway.network through the network's own unit file, so copies of the gateway's two
    # network files go into the same temporary folder (read only; the originals are not touched).
    ssh "$target" "cp ~/.config/containers/systemd/gateway.network ~/.config/containers/systemd/db.network $d/"
    # Quadlet only checks the files; it writes the generated units to stdout and warnings to stderr.
    ssh "$target" "QUADLET_UNIT_DIRS=$d /usr/libexec/podman/quadlet -dryrun -user"
    ;;
  dump-now)
    ssh "$target" "$env systemctl --user start pg-dump.service && ls -1t /u01/data/backups/postgres/partdb 2>/dev/null | head -3"
    ;;
  files-backup)
    ssh "$target" "$env systemctl --user start part-db-backup.service; rc=\$?; \
      journalctl --user -u part-db-backup.service -n 12 --no-pager -o cat | grep -E '^(backup|FAILED)'; exit \$rc"
    ;;
  restore-drill)
    ssh "$target" "$env mountpoint -q /u01 && PARTDB_DATA_DIR=/u01/data/part-db PARTDB_SCRATCH_DIR=/u01/apps/part-db \
      nice -n 10 /u01/apps/part-db/bin/part-db-backup.sh drill"
    ;;
  verify-units)
    shift; [ $# -gt 0 ] || { echo "give the rendered unit files"; exit 1; }
    d=$(ssh "$target" mktemp -d)
    trap 'ssh "$target" rm -rf "$d"' EXIT
    scp -q "$@" "$target:$d/"
    names=""; for f in "$@"; do names="$names $d/$(basename "$f")"; done
    ssh "$target" "$env systemd-analyze --user verify $names"
    ;;
  *)
    sed -n '2,11p' "$0"; exit 1 ;;
esac
