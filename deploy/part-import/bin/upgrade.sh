#!/bin/bash
# Upgrade of the part-import image, part 1 (on this Mac; installs nothing on the server). Phase PI10,
# docs/fork/part-import.md, "Upgrading".
#
#   upgrade.sh              newest Python base image and packages, tested, on a branch upgrade/part-import-<date>
#   upgrade.sh --rehearse   the same, but everything is put back at the end (allowed on any branch)
#
# Steps; any failure stops it and puts the two files back:
#   1. the git tree is clean, the branch is deploy and equal to origin/deploy (a rehearsal: only the two files clean);
#   2. the newest image of the same Python series (3.13.x) from Docker Hub, pinned by digest, into the Containerfile;
#   3. the newest packages that fit pyproject.toml, into requirements.lock;
#   4. the tests: `make check`, and the contract check (tool tests, live tests, the web app in its container);
#   5. one commit on a branch. Part 2 (pull request, build, deploy) is printed at the end.
set -euo pipefail
here=$(cd "$(dirname "$0")/.." && pwd)
root=$(git -C "$here" rev-parse --show-toplevel)
containerfile=deploy/part-import/Containerfile
lock=deploy/part-import/requirements.lock
rehearse=no
case "${1:-}" in "") ;; --rehearse) rehearse=yes ;; *) sed -n '2,14p' "$0"; exit 2 ;; esac
cd "$root"
step() { echo; echo "== $*"; }
stop() { echo "STOPPED: $*"; exit 1; }

step "1. git"
[ -z "$(git status --porcelain -- "$containerfile" "$lock")" ] || stop "$containerfile or $lock has uncommitted changes"
if [ "$rehearse" = no ]; then
  [ -z "$(git status --porcelain)" ] || stop "the git tree has uncommitted changes"
  [ "$(git branch --show-current)" = deploy ] || stop "switch to the deploy branch first"
  git fetch -q origin deploy
  [ "$(git rev-parse deploy)" = "$(git rev-parse origin/deploy)" ] || stop "deploy differs from origin/deploy: git pull (or push) first"
  branch="upgrade/part-import-$(date +%Y-%m-%d)"
  ! git rev-parse -q --verify "refs/heads/$branch" >/dev/null || stop "the branch $branch exists already"
fi
podman info >/dev/null 2>&1 || stop "Podman is not running on this Mac: podman machine start"
echo "   OK"
# From here on the two files change: put them back unless a commit was made.
committed=no
put_back() { [ "$committed" = yes ] || git checkout -q -- "$containerfile" "$lock"; }
trap put_back EXIT

step "2. the Python base image"
old=$(sed -nE 's/^FROM ([^ ]+) AS build$/\1/p' "$containerfile")
old_tag=${old#*:}; old_tag=${old_tag%@*}
series=$(sed -nE 's/^([0-9]+\.[0-9]+)\..*/\1/p' <<<"$old_tag")
[ -n "$series" ] || stop "cannot read the Python version from $containerfile"
new=$(curl -fsS -m 30 'https://hub.docker.com/v2/repositories/library/python/tags?name=slim-trixie&page_size=100' \
  | python3 -I -c '
import json, re, sys
found = []
for t in json.load(sys.stdin)["results"]:
    m = re.fullmatch(re.escape(sys.argv[1]) + r"\.(\d+)-slim-trixie", t["name"])
    archs = {i.get("architecture") for i in t.get("images", [])}
    if m and {"amd64", "arm64"} <= archs and re.fullmatch(r"sha256:[0-9a-f]{64}", t.get("digest") or ""):
        found.append((int(m.group(1)), t["name"] + "@" + t["digest"]))
print(max(found)[1])' "$series") || stop "Docker Hub did not answer as expected"
new="docker.io/library/python:$new"
newest=$(printf '%s\n%s\n' "$old_tag" "$(sed -E 's/^[^:]*:([^@]*)@.*/\1/' <<<"$new")" | sort -V | tail -1)
[ "$old" = "$new" ] || [ "${new#*"$newest"}" != "$new" ] || stop "Docker Hub's newest is older than the pinned $old_tag"
if [ "$old" = "$new" ]; then echo "   unchanged: $old_tag is the newest"; else
  echo "   ${old#*python:} -> ${new#*python:}"
  python3 -I -c '
import sys
path, old, new = sys.argv[1:]
text = open(path).read()
assert text.count(old) == 2, "expected the base image twice"
open(path, "w").write(text.replace(old, new))' "$containerfile" "$old" "$new"
fi

step "3. the Python packages"
"$here/bin/lock.sh" >/dev/null || stop "the packages could not be resolved"
git diff -U0 -- "$lock" | grep -E '^[+-][a-zA-Z]' | sed 's/^/   /' || echo "   unchanged"

step "4. tests (several minutes)"
make -s -C "$here" check || stop "make check failed"
make -s -C deploy/podman invoice-import-contract || stop "the contract check failed"

if [ "$rehearse" = yes ]; then
  echo; echo "REHEARSAL OK. Nothing was changed."; exit 0
fi
if [ -z "$(git status --porcelain -- "$containerfile" "$lock")" ]; then
  cat <<'EOF'

NOTHING NEW: base image and packages are the newest already, and all tests pass.
To put the current code on the server:
  make -C deploy/part-import build deploy-check
  make -C deploy/part-import deploy
EOF
  exit 0
fi

step "5. the commit on $branch"
git switch -q -c "$branch"
git commit -q -m "Upgrade the part-import image" \
  -m "Newest Python base image and packages. Checked with make upgrade: make check and the contract check passed." \
  -- "$containerfile" "$lock"
committed=yes
cat <<EOF
   committed on $branch

UPGRADE PREPARED. Next:
  git push -u origin $branch
  gh pr create --repo <fork-owner>/Part-DB-server --base deploy --fill      (in the fork only, never upstream)
  merge it, then:  git switch deploy && git pull
  make -C deploy/part-import build deploy-check
  make -C deploy/part-import deploy
  make -C deploy/part-import status
If it goes wrong:  make -C deploy/part-import rollback
EOF
