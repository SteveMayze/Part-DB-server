#!/bin/bash
# Small commands on the server as the service user, over SSH. No sudo. Used by the Makefile:
#   remote.sh logs [N]          last N lines of the app's journal (without the host name; IP addresses: <ip>)
#   remote.sh start|stop|restart
#   remote.sh dryrun FILE       Quadlet generator dry run of a rendered unit (in a temporary folder, removed afterwards)
#   remote.sh build TAG         build the image localhost/part-import-web:TAG from the committed files (git archive)
#   remote.sh secrets [WHAT]    create the missing secrets, or replace one: WHAT = token | password | key (prompts
#                               run ON THE SERVER; nothing secret passes this Mac's command line or screen)
set -euo pipefail
here=$(cd "$(dirname "$0")/.." && pwd)
root=$(git -C "$here" rev-parse --show-toplevel)
inv="$root/local/inventory.ini"
[ -r "$inv" ] || { echo "local/inventory.ini is missing: run  make -C deploy/podman local-setup"; exit 1; }
target=$(awk '/^\[partdb\]/{f=1;next} /^\[/{f=0} f && $1 !~ /^#/ && NF {
  for (i=1;i<=NF;i++) { if ($i ~ /^ansible_host=/) h=substr($i,14); if ($i ~ /^ansible_user=/) u=substr($i,14) }
  print u "@" h; exit }' "$inv")
[ -n "$target" ] && [ "$target" != "@" ] || { echo "no [partdb] host in local/inventory.ini"; exit 1; }
unit=part-import-web
env='export XDG_RUNTIME_DIR=/run/user/$(id -u);'

# Copies one of files/*.sh into a fresh temporary folder on the server and prints the folder.
send_script() {
  local d
  d=$(ssh "$target" mktemp -d)
  scp -q "$here/files/$1" "$target:$d/"
  printf '%s' "$d"
}

case "${1:-}" in
  logs)
    n=${2:-100}; [[ "$n" =~ ^[0-9]+$ ]] || { echo "N must be a number"; exit 1; }
    ssh "$target" "$env journalctl --user -u $unit.service -n $n --no-pager --no-hostname -o short-iso" \
      | sed -E 's/[0-9]{1,3}(\.[0-9]{1,3}){3}/<ip>/g'
    ;;
  start|stop|restart)
    ssh "$target" "$env systemctl --user $1 $unit.service && systemctl --user is-active $unit.service || true"
    ;;
  dryrun)
    f=${2:?give the rendered unit file}
    d=$(ssh "$target" mktemp -d)
    trap 'ssh "$target" rm -r -- "$d"' EXIT
    scp -q "$f" "$target:$d/"
    # Quadlet resolves Network=gateway.network through the network's own unit file: a copy goes into the same folder.
    ssh "$target" "cp ~/.config/containers/systemd/gateway.network $d/"
    ssh "$target" "QUADLET_UNIT_DIRS=$d /usr/libexec/podman/quadlet -dryrun -user"
    ;;
  build)
    tag=${2:?give the image tag (the commit)}
    [[ "$tag" =~ ^[0-9a-f]{12}$ ]] || { echo "the tag must be a 12-character commit id"; exit 1; }
    d=$(send_script part-import-build.sh)
    trap 'ssh "$target" rm -r -- "$d"' EXIT
    # Only committed files leave this Mac: the tool, the Containerfile and the lock file of commit $tag.
    git -C "$root" archive --format=tar "$tag" tools/invoice-import deploy/part-import/Containerfile \
        deploy/part-import/requirements.lock \
      | ssh "$target" "$env bash $d/part-import-build.sh $tag"
    ;;
  secrets)
    what=${2:-missing}
    case "$what" in missing|token|password|key) ;; *) echo "WHAT must be token, password or key"; exit 1 ;; esac
    d=$(send_script part-import-secrets.sh)
    trap 'ssh "$target" rm -r -- "$d"' EXIT
    # -t: the prompts need the server's terminal; what you type goes to the server only, never into a command line.
    ssh -t "$target" "$env bash $d/part-import-secrets.sh $what"
    ;;
  *)
    sed -n '2,9p' "$0"; exit 1 ;;
esac
