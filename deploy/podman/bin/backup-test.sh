#!/bin/bash
# Tests of files/part-db-backup.sh on this Mac, in temporary folders only (part of `make check`). Phase P6.
# Proves: an archive holds every file and its manifest; the drill passes on it, notices files changed or added
# afterwards without failing, and FAILS on a damaged archive and on a file the backup missed; retention keeps
# 14 daily and 12 monthly archives by name; nothing outside backups/ is written.
set -uo pipefail
here=$(cd "$(dirname "$0")/.." && pwd)
script="$here/files/part-db-backup.sh"
fail=0
ok()  { printf '  ok    %s\n' "$1"; }
bad() { printf '  FAIL  %s\n' "$1"; fail=1; }
check() { if eval "$2"; then ok "$1"; else bad "$1"; fi; }

work=$(mktemp -d "${TMPDIR:-/tmp}/part-db-backup-test.XXXXXX")
trap 'rm -rf "$work"' EXIT
export PARTDB_DATA_DIR="$work/data" PARTDB_SCRATCH_DIR="$work/apps"
mkdir -p "$work/data/uploads/attachments/part" "$work/data/media/cache" "$work/data/backups" "$work/apps"
printf 'invoice one' > "$work/data/uploads/attachments/part/invoice one.pdf"
printf 'photo' > "$work/data/media/cache/thumb.png"
printf 'other' > "$work/data/uploads/attachments/part/b.txt"
run() { bash "$script" "$@" > "$work/out" 2>&1; }

echo "backup and drill (temporary folders):"
run backup; check "backup exits 0" "[ $? = 0 ]"
archive=$(bash "$script" list | head -1)
check "archive named part-db-files-<UTC>.tar.gz" "[[ '$archive' =~ ^part-db-files-[0-9]{8}T[0-9]{6}Z\.tar\.gz$ ]]"
check "archive lists the manifest and both folders" \
  "tar -tzf '$work/data/backups/$archive' | grep -qx MANIFEST.sha256 && tar -tzf '$work/data/backups/$archive' | grep -q '^uploads/' && tar -tzf '$work/data/backups/$archive' | grep -q '^media/'"
check "manifest has 3 files (a name with a space too)" \
  "[ \$(tar -xzOf '$work/data/backups/$archive' MANIFEST.sha256 | wc -l) -eq 3 ] && tar -xzOf '$work/data/backups/$archive' MANIFEST.sha256 | grep -q 'invoice one.pdf'"
check "no leftovers in backups/" "[ \$(ls -A '$work/data/backups' | wc -l) -eq 1 ]"
run drill; check "drill passes" "[ $? = 0 ] && grep -q '^DRILL_OK ' '$work/out' && grep -q 'unchanged: 3' '$work/out'"
check "drill removes its scratch folder" "[ -z \"\$(ls -A '$work/apps')\" ]"

sleep 1; printf 'new' > "$work/data/uploads/attachments/part/later.pdf"; printf 'edited' > "$work/data/media/cache/thumb.png"
run drill; check "files changed or added after the backup are reported, not failed" \
  "[ $? = 0 ] && grep -q 'changed since: 1' '$work/out' && grep -q 'new since: 1' '$work/out'"

missed="$work/data/uploads/attachments/part/missed.pdf"
printf 'missed' > "$missed"; touch -t 202001010000 "$missed"
run drill; check "a file older than the archive but not in it fails the drill" "[ $? != 0 ] && grep -q 'missing from it or differ' '$work/out'"
rm -f "$missed"

cp "$work/data/backups/$archive" "$work/good.tgz"
mkdir "$work/x" && tar -xzf "$work/good.tgz" -C "$work/x" && printf 'tampered' > "$work/x/uploads/attachments/part/b.txt"
tar -czf "$work/data/backups/$archive" -C "$work/x" MANIFEST.sha256 uploads media
run drill; check "a damaged archive fails the drill" "[ $? != 0 ] && grep -q 'checksums of the restored files do not match' '$work/out'"
cp "$work/good.tgz" "$work/data/backups/$archive"

echo "retention (names only):"
rm -f "$work/data/backups"/*
# 400 daily archives from 2029-01-01 on (one per day), the newest last.
python3 -I - "$work/data/backups" <<'EOF'
import sys, datetime, pathlib
d = datetime.date(2029, 1, 1)
for i in range(400):
    pathlib.Path(sys.argv[1], f"part-db-files-{(d + datetime.timedelta(days=i)).strftime('%Y%m%d')}T024500Z.tar.gz").touch()
EOF
touch "$work/data/backups/unrelated.txt" "$work/data/backups/part-db-files-latest.tar.gz"
keep=$(bash "$script" list | grep -vxF -f <(bash "$script" prune-preview))
check "keeps 14 daily + 11 more monthly = 25" "[ \$(wc -l <<<'$keep') -eq 25 ]"
check "keeps the newest 14 days" "[ \"\$(head -14 <<<'$keep' | tail -1)\" = part-db-files-20300122T024500Z.tar.gz ]"
check "keeps the first archive of each of the newest 12 months" \
  "[ \$(grep -c '01T024500Z' <<<'$keep') -eq 12 ] && grep -q 20290301T024500Z <<<'$keep' && ! grep -q 20290201T024500Z <<<'$keep'"
mkdir -p "$work/data/uploads" "$work/data/media"
KEEP_DAILY=3 KEEP_MONTHLY=2 bash "$script" backup > "$work/out" 2>&1
check "backup prunes by the rule and keeps unrelated files" \
  "[ \$(bash '$script' list | wc -l) -eq 5 ] && [ -e '$work/data/backups/unrelated.txt' ] && [ -e '$work/data/backups/part-db-files-latest.tar.gz' ]"
check "refuses a missing data folder" "! PARTDB_DATA_DIR='$work/none' bash '$script' backup >/dev/null 2>&1"

[ $fail = 0 ] && echo "backup-test: OK" || { echo "backup-test: FAILED"; exit 1; }
