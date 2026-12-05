#!/bin/bash
# Backup of Part-DB's files (phase P6): the attachments and generated images, NOT the database (the gateway's nightly
# dump covers that). Installed by deploy.yml as <apps>/bin/part-db-backup.sh and run by part-db-backup.service.
#
#   part-db-backup.sh backup   archive uploads/ and media/ into backups/part-db-files-<UTC time>.tar.gz, then prune
#   part-db-backup.sh drill    restore the newest archive into a scratch folder and compare it with the live folders
#   part-db-backup.sh list     the archives, newest first
#
# Settings (environment, set in the service unit): PARTDB_DATA_DIR (default /u01/data/part-db), PARTDB_SCRATCH_DIR
# (where the drill unpacks; default /u01/apps/part-db), KEEP_DAILY (14), KEEP_MONTHLY (12).
# Every archive holds MANIFEST.sha256: the checksum of every file at backup time, so a restore can be checked.
# Touches only backups/ (writes and prunes its own part-db-files-* archives) and a scratch folder it removes again.
# Runs on the server (GNU tools) and on a Mac (BSD tools) for the tests in bin/backup-test.sh.
set -euo pipefail
umask 027

data=${PARTDB_DATA_DIR:-/u01/data/part-db}
scratch_parent=${PARTDB_SCRATCH_DIR:-/u01/apps/part-db}
keep_daily=${KEEP_DAILY:-14}
keep_monthly=${KEEP_MONTHLY:-12}
out=$data/backups
pattern='^part-db-files-[0-9]{8}T[0-9]{6}Z\.tar\.gz$'
folders=(uploads media)

if command -v sha256sum >/dev/null; then sum=(sha256sum); else sum=(shasum -a 256); fi
fail() { echo "FAILED: $*" >&2; exit 1; }
archives() { ls -1 "$out" 2>/dev/null | grep -E "$pattern" | LC_ALL=C sort -r || true; }
# "<checksum>  <path>" for every file below uploads/ and media/, sorted by path. Run inside a folder holding both.
manifest() { find "${folders[@]}" -type f -exec "${sum[@]}" {} + | LC_ALL=C sort -k2; }

check_folders() {
  [[ "$keep_daily" =~ ^[0-9]+$ && "$keep_monthly" =~ ^[0-9]+$ ]] || fail "KEEP_DAILY and KEEP_MONTHLY must be numbers"
  for f in "${folders[@]}" backups; do [ -d "$data/$f" ] || fail "$data/$f is missing (is the data disk mounted?)"; done
}

# Keep the newest KEEP_DAILY archives and, for each of the newest KEEP_MONTHLY months, the month's oldest archive.
# Prints the names to delete. Pure name logic: the time is part of the name.
to_prune() {
  archives | awk -v d="$keep_daily" -v m="$keep_monthly" '
    { name[NR] = $0; month = substr($0, 15, 6)
      if (!(month in oldest)) order[++months] = month
      oldest[month] = NR }                       # newest first, so the last one seen is the oldest of its month
    END { for (i = 1; i <= NR && i <= d; i++) keep[i] = 1
          for (j = 1; j <= months && j <= m; j++) keep[oldest[order[j]]] = 1
          for (i = 1; i <= NR; i++) if (!(i in keep)) print name[i] }'
}

do_backup() {
  check_folders
  local ts name files size
  ts=$(date -u +%Y%m%dT%H%M%SZ)
  name="part-db-files-$ts.tar.gz"
  [ ! -e "$out/$name" ] || fail "$name exists already"
  stage=$(mktemp -d "$out/.stage.XXXXXX")
  tmp="$out/.$name.partial"
  trap 'rm -rf "${stage:-}" "${tmp:-}"' EXIT   # globals: the trap runs after the function returned
  (cd "$data" && manifest) > "$stage/MANIFEST.sha256"
  tar -czf "$tmp" -C "$stage" MANIFEST.sha256 -C "$data" "${folders[@]}"
  mv "$tmp" "$out/$name"
  files=$(wc -l < "$stage/MANIFEST.sha256" | tr -d ' ')
  size=$(du -k "$out/$name" | cut -f1)
  echo "backup: $name written ($files files, ${size} KiB)"
  local pruned=0 old
  while IFS= read -r old; do
    [ -n "$old" ] || continue
    rm -f -- "${out:?}/$old"; pruned=$((pruned + 1)); echo "backup: pruned $old"
  done < <(to_prune)
  echo "backup: OK ($(archives | wc -l | tr -d ' ') archive(s) kept, $pruned pruned; keep $keep_daily daily, $keep_monthly monthly)"
}

do_drill() {
  check_folders
  local newest archive_files extracted live_now older
  newest=$(archives | head -1)
  [ -n "$newest" ] || fail "no archive in $out yet (run the backup first)"
  [ -d "$scratch_parent" ] || fail "scratch folder parent $scratch_parent is missing"
  scratch=$(mktemp -d "$scratch_parent/restore-drill.XXXXXX")
  trap 'rm -rf "${scratch:-}"' EXIT
  echo "drill: restoring $newest into a scratch folder (the live folders are not touched)"
  tar -xzf "$out/$newest" -C "$scratch" || fail "the archive could not be unpacked"
  [ -f "$scratch/MANIFEST.sha256" ] || fail "MANIFEST.sha256 is missing in the archive"
  for f in "${folders[@]}"; do mkdir -p "$scratch/$f"; done   # an empty folder may not be in the archive

  # 1. Integrity: every restored file has the checksum it had at backup time, and nothing is missing or extra.
  archive_files=$(wc -l < "$scratch/MANIFEST.sha256" | tr -d ' ')
  extracted=$(cd "$scratch" && find "${folders[@]}" -type f | wc -l | tr -d ' ')
  (cd "$scratch" && "${sum[@]}" -c --status MANIFEST.sha256) || fail "checksums of the restored files do not match"
  [ "$extracted" = "$archive_files" ] || fail "restored $extracted files, the manifest lists $archive_files"
  echo "drill: integrity OK: $extracted files restored, all checksums match the manifest"

  # 2. Against the live folders. Files changed after the archive was written are expected; a live file that is older
  #    than the archive but missing from it (or different) means the backup missed it.
  (cd "$data" && manifest) > "$scratch/LIVE.sha256"
  (cd "$data" && find "${folders[@]}" -type f ! -newer "$out/$newest") | LC_ALL=C sort > "$scratch/OLDER"
  live_now=$(wc -l < "$scratch/LIVE.sha256" | tr -d ' ')
  older=$(awk '
    FILENAME ~ /OLDER$/ { old[$0] = 1; next }
    FILENAME ~ /MANIFEST/ { h = $1; sub(/^[^ ]+  /, ""); backup[$0] = h; next }
    { h = $1; sub(/^[^ ]+  /, ""); live[$0] = h }
    END {
      for (p in live) {
        if (p in backup) { if (live[p] == backup[p]) same++; else if (p in old) bad++; else changed++ }
        else if (p in old) bad++; else added++ }
      for (p in backup) if (!(p in live)) removed++
      printf "%d %d %d %d %d", same, changed, added, removed, bad }
  ' "$scratch/OLDER" "$scratch/MANIFEST.sha256" "$scratch/LIVE.sha256")
  read -r same changed added removed bad <<<"$older"
  echo "drill: live folders: $live_now files; in the archive and unchanged: $same; changed since: $changed;" \
       "new since: $added; removed since: $removed"
  [ "$bad" = 0 ] || fail "$bad live file(s) older than the archive are missing from it or differ"
  echo "DRILL_OK $newest"
}

case "${1:-}" in
  backup) do_backup ;;
  drill) do_drill ;;
  list) archives ;;
  prune-preview) to_prune ;;   # for the tests
  *) sed -n '5,8p' "$0"; exit 2 ;;
esac
