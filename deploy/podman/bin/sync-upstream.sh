#!/usr/bin/env bash
# Bring the fork up to date with upstream Part-DB (CLAUDE.md, section 4). Plain-language guide: docs/fork/upstream-sync.md
#
#   deploy/podman/bin/sync-upstream.sh           fetch, fast-forward master, merge master into deploy, push both to origin
#   deploy/podman/bin/sync-upstream.sh --check   fetch and report only; changes no branch and pushes nothing
#
# Safety rules built in:
#   - refuses to run if the working tree has uncommitted or untracked changes;
#   - refuses if upstream's push URL is not DISABLED, or if origin is upstream itself;
#   - refuses if master is not an ancestor of upstream/master (master must be a pure mirror);
#   - pushes only to origin, never anywhere else;
#   - on a merge conflict it aborts the merge and stops, leaving deploy as it was.
# Syncing does not change the server: the deployed version is the pinned image tag (docs/fork/upgrade.md).

set -euo pipefail

UPSTREAM_URL_PART='Part-DB/Part-DB-server'

# The script itself is a tracked file that disappears while master is checked out, so run from a temporary copy.
if [ -z "${PARTDB_SYNC_COPY:-}" ]; then
    copy=$(mktemp "${TMPDIR:-/tmp}/sync-upstream.XXXXXX")
    cp "$0" "$copy"
    PARTDB_SYNC_COPY=$copy exec bash "$copy" "$@"
fi
trap 'rm -f "$PARTDB_SYNC_COPY"' EXIT

CHECK_ONLY=0
case "${1:-}" in
    --check) CHECK_ONLY=1 ;;
    "") ;;
    *) echo "usage: $0 [--check]" >&2; exit 2 ;;
esac

die() { printf 'sync-upstream: STOP: %s\n' "$*" >&2; exit 1; }
step() { printf '\n==> %s\n' "$*"; }

cd "$(git rev-parse --show-toplevel)"

step "Checking that it is safe to run"
[ -z "$(git status --porcelain)" ] || die "the working tree has changes. Commit or stash them first (git status shows them)."
git remote get-url upstream >/dev/null 2>&1 || die "there is no 'upstream' remote. See docs/fork/README.md, first-time setup."
[ "$(git remote get-url --push upstream)" = "DISABLED" ] ||
    die "upstream's push URL is not DISABLED. Fix: git remote set-url --push upstream DISABLED"
case "$(git remote get-url origin)" in
    *"$UPSTREAM_URL_PART"*) die "origin points at upstream. This script only ever pushes to the fork." ;;
esac
git show-ref --verify --quiet refs/heads/master || die "there is no local master branch."
git show-ref --verify --quiet refs/heads/deploy || die "there is no local deploy branch."
start_branch=$(git symbolic-ref --quiet --short HEAD || true)
[ -n "$start_branch" ] || die "HEAD is detached. Switch to a branch first (git switch deploy)."
echo "ok: tree clean, upstream is fetch-only, origin is the fork, started on '$start_branch'"

step "Fetching upstream (with tags)"
git fetch upstream --tags --prune

git merge-base --is-ancestor master upstream/master ||
    die "master has commits that upstream does not have, so it is no longer a mirror. Do not force anything: ask."

version=$(git show upstream/master:VERSION 2>/dev/null | tr -d '[:space:]' || true)
tag=$(git describe --tags --abbrev=0 upstream/master 2>/dev/null || echo "no tag")
behind=$(git rev-list --count master..upstream/master)
echo "upstream/master: version ${version:-unknown} (latest tag $tag), master is $behind commit(s) behind"

if [ "$CHECK_ONLY" -eq 1 ]; then
    pending=$(git rev-list --count deploy..upstream/master)
    echo "deploy is missing $pending upstream commit(s). Nothing changed (--check)."
    exit 0
fi

back_to_start() { git switch --quiet "$start_branch" 2>/dev/null || true; }
trap 'back_to_start; rm -f "$PARTDB_SYNC_COPY"' EXIT

step "Fast-forwarding master to upstream/master"
git switch --quiet master
git merge --ff-only upstream/master
git push origin master --tags

step "Merging master into deploy"
git switch --quiet deploy
if ! git merge --no-ff master -m "Merge upstream master (${version:-$tag})"; then
    git merge --abort || true
    die "the merge had a conflict, so it was undone and deploy is unchanged. See docs/fork/upstream-sync.md, 'If there is a conflict'."
fi
git push origin deploy

step "Done"
echo "Merged upstream version ${version:-unknown} ($tag). The server is unchanged: upgrading is a separate step (docs/fork/upgrade.md)."
