#!/bin/bash
# Guided Part-DB upgrade, part 1 (on this Mac; touches no server). Phase P6, docs/fork/upgrade.md.
#
#   upgrade.sh TAG              checks the new release, then puts it on a branch upgrade/part-db-TAG (one commit)
#   upgrade.sh TAG --rehearse   the same checks, changes nothing (also allowed for the version deployed now)
#
# Checks, in order; any failure stops it and nothing is changed:
#   1. the git tree is clean, the branch is deploy and equal to origin/deploy (not for a rehearsal); TAG is newer
#      than the pinned tag;
#   2. upstream knows the tag (after `make sync`): lists database migrations and docs/upgrade changes in between;
#   3. the multi-arch digest of TAG from Docker Hub, and that it holds a linux/amd64 image (the server's);
#   4. pg_dump in the new image is the same or newer than the server's PostgreSQL;
#   5. the invoice-import contract check against the new image (bin/invoice-import-contract.sh).
# Part 2 (pull request, deploy, verify, rollback) is printed at the end and described in docs/fork/upgrade.md.
set -euo pipefail
root=$(git -C "$(dirname "$0")" rev-parse --show-toplevel)
vars="$root/deploy/podman/group_vars/all.yml"
bin="$root/deploy/podman/bin"

tag=${1:-}
rehearse=no; [ "${2:-}" = "--rehearse" ] && rehearse=yes
[[ "$tag" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "Give the new release tag: make -C deploy/podman upgrade TAG=v2.22.0 [REHEARSE=1]"; exit 2; }
value() { awk -v k="$1:" '$1 == k {print $2}' "$vars" | tr -d '"'; }
repo=$(value partdb_image_repo); old_tag=$(value partdb_image_tag); old_digest=$(value partdb_image_digest)
pg_server=$(value db_server_version)
step() { echo; echo "== $*"; }
stop() { echo "STOPPED: $*"; echo "Nothing was changed."; exit 1; }

step "1. git and version"
if [ "$rehearse" = no ]; then   # a rehearsal changes nothing, so it may run on any branch
  [ -z "$(git -C "$root" status --porcelain)" ] || stop "the git tree has uncommitted changes"
  branch=$(git -C "$root" branch --show-current)
  [ "$branch" = deploy ] || stop "switch to the deploy branch first (now on $branch)"
  git -C "$root" fetch -q origin deploy
  [ "$(git -C "$root" rev-parse deploy)" = "$(git -C "$root" rev-parse origin/deploy)" ] \
    || stop "deploy differs from origin/deploy: git pull (or push) first"
fi
newest=$(printf '%s\n%s\n' "$old_tag" "$tag" | sort -V | tail -1)
if [ "$tag" = "$old_tag" ] || [ "$newest" != "$tag" ]; then
  [ "$rehearse" = yes ] || stop "$tag is not newer than the deployed $old_tag (REHEARSE=1 checks it anyway)"
  echo "   rehearsal with $tag (deployed: $old_tag)"
else
  echo "   $old_tag -> $tag"
fi
upgrade_branch="upgrade/part-db-$tag"
if [ "$rehearse" = no ] && git -C "$root" rev-parse -q --verify "refs/heads/$upgrade_branch" >/dev/null; then
  stop "the branch $upgrade_branch exists already"
fi

step "2. what upstream changed ($old_tag -> $tag)"
git -C "$root" fetch -q upstream --tags 2>/dev/null || echo "   (could not fetch upstream; using the tags already here)"
if git -C "$root" rev-parse -q --verify "refs/tags/$tag" >/dev/null && git -C "$root" rev-parse -q --verify "refs/tags/$old_tag" >/dev/null; then
  migrations=$(git -C "$root" diff --name-only --diff-filter=A "$old_tag" "$tag" -- migrations | wc -l | tr -d ' ')
  echo "   new database migrations: $migrations$( [ "$migrations" = 0 ] || echo "  (the deploy takes a dump first and migrates; rollback then needs that dump)")"
  docs=$(git -C "$root" diff --name-only "$old_tag" "$tag" -- docs/upgrade)
  if [ -n "$docs" ]; then echo "   upgrade notes changed: READ THEM before deploying:"; sed 's/^/     /' <<<"$docs"; else echo "   upgrade notes (docs/upgrade): unchanged"; fi
else
  echo "   tag $tag or $old_tag is not in this clone: run  make -C deploy/podman sync  first, or read the notes online"
fi
echo "   release notes: https://github.com/Part-DB/Part-DB-server/releases/tag/$tag"

step "3. image digest from Docker Hub"
name=${repo#docker.io/}
token=$(curl -fsS "https://auth.docker.io/token?service=registry.docker.io&scope=repository:$name:pull" \
  | python3 -I -c 'import json, sys; print(json.load(sys.stdin)["token"])') || stop "Docker Hub did not answer"
digest=$(curl -fsSI -H "Authorization: Bearer $token" \
  -H 'Accept: application/vnd.oci.image.index.v1+json, application/vnd.docker.distribution.manifest.list.v2+json' \
  "https://registry-1.docker.io/v2/$name/manifests/$tag" | tr -d '\r' | awk 'tolower($1) == "docker-content-digest:" {print $2}') \
  || stop "Docker Hub does not know $repo:$tag"
[[ "$digest" =~ ^sha256:[0-9a-f]{64}$ ]] || stop "no digest for $repo:$tag"
podman info >/dev/null 2>&1 || stop "Podman is not running on this Mac: podman machine start"
podman manifest inspect "$repo@$digest" > "${TMPDIR:-/tmp}/partdb-upgrade-index.json" 2>/dev/null || stop "could not read the image index"
python3 -I - "${TMPDIR:-/tmp}/partdb-upgrade-index.json" <<'EOF' || stop "the image has no linux/amd64 variant (the server needs it)"
import json, sys
index = json.load(open(sys.argv[1]))
sys.exit(0 if any(m.get("platform", {}).get("os") == "linux" and m.get("platform", {}).get("architecture") == "amd64"
                  for m in index.get("manifests", [])) else 1)
EOF
rm -f "${TMPDIR:-/tmp}/partdb-upgrade-index.json"
echo "   $repo:$tag = $digest (multi-arch, has linux/amd64)"
[ "$tag" != "$old_tag" ] || [ "$digest" = "$old_digest" ] || stop "the digest of $tag changed on Docker Hub since it was pinned: find out why before going on"

step "4. pg_dump in the new image vs. PostgreSQL $pg_server on the server"
podman pull -q "$repo@$digest" >/dev/null
pg_image=$(podman run --rm --entrypoint pg_dump "$repo@$digest" --version | sed -nE 's/.* ([0-9]+)(\.[0-9]+)*.*/\1/p' | head -1)
[ -n "$pg_image" ] || stop "no pg_dump in the image"
[ "$pg_image" -ge "$pg_server" ] || stop "pg_dump $pg_image in the image is older than PostgreSQL $pg_server: backups from inside Part-DB would fail"
echo "   pg_dump $pg_image >= $pg_server: OK"

step "5. invoice-import contract check (a throw-away Part-DB on this Mac, about a minute)"
"$bin/invoice-import-contract.sh" "$repo@$digest" || stop "the contract check failed: fix the tool first or stay on $old_tag"

if [ "$rehearse" = yes ]; then
  echo; echo "REHEARSAL OK: every check passed for $tag. Nothing was changed."; exit 0
fi

step "6. the version bump on branch $upgrade_branch"
git -C "$root" switch -q -c "$upgrade_branch"
sed -i.bak -E "s/^partdb_image_tag: .*/partdb_image_tag: $tag/; s/^partdb_image_digest: .*/partdb_image_digest: $digest/" "$vars"
rm -f "$vars.bak"
git -C "$root" diff --stat
git -C "$root" commit -q -am "Upgrade Part-DB to $tag" -m "Checked with make upgrade: digest from Docker Hub (linux/amd64 present), pg_dump $pg_image >= $pg_server, invoice-import contract OK. New migrations: ${migrations:-unknown}."
echo "   committed on $upgrade_branch"
fork=$(gh repo set-default --view 2>/dev/null || true)
case "$fork" in */Part-DB-server) [ "${fork%%/*}" != Part-DB ] || fork="" ;; *) fork="" ;; esac
cat <<EOF

UPGRADE PREPARED. Next (docs/fork/upgrade.md, part 2):
  make -C deploy/podman check
  git push -u origin $upgrade_branch
  gh pr create --repo ${fork:-<fork-owner>/Part-DB-server} --base deploy --fill      (in the fork only, never upstream)
  merge it, then:  git switch deploy && git pull
  make -C deploy/podman backup-now           # fresh database dump and files archive
  make -C deploy/podman deploy-check         # rehearsal
  make -C deploy/podman deploy               # dump, migrate, health check
  make -C deploy/podman status               # verify; then log in and open a part with an attachment
If it goes wrong:  make -C deploy/podman rollback   (see docs/fork/upgrade.md, "Rollback")
EOF
