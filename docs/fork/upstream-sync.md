# Taking in new upstream versions

"Upstream" is the original Part-DB repository. From time to time it gets new commits and releases. The script
`deploy/podman/bin/sync-upstream.sh` copies them into the fork. **It does not change the running server**: the server
runs the image version pinned in the deployment files, and upgrading it is a separate, deliberate step
(`docs/fork/upgrade.md`, written in phase P6).

## Run it

From the repository root, with no uncommitted changes:

```sh
make -C deploy/podman sync-check   # what this does: fetches upstream and reports how far behind the fork is; changes nothing
make -C deploy/podman sync         # what this does: brings master and deploy up to date and pushes both to the fork
```

Normal output of `sync` ends with
`Merged upstream version 2.x.y (v2.x.y). The server is unchanged ...`. If there was nothing new, git says
`Already up to date.` and `Everything up-to-date`. That is fine.

## What it does, step by step

1. **Safety checks.** It stops if you have uncommitted or untracked files, if `upstream` could be pushed to (its push
   address must be `DISABLED`), or if `origin` is upstream itself.
2. `git fetch upstream --tags --prune` downloads upstream's new commits and release tags. Nothing changes yet.
3. It checks that `master` has no commit of its own (`master` must be an exact mirror). If it has, it stops.
4. `git switch master`, `git merge --ff-only upstream/master`: moves `master` forward to upstream's latest
   commit. "Fast-forward only" means it can only move forward, never mix histories.
5. `git push origin master --tags` publishes that to the fork on GitHub (never anywhere else).
6. `git switch deploy`, `git merge --no-ff master -m "Merge upstream master (<version>)"`: adds upstream's changes to
   the fork's branch as one merge commit. A merge (not a rebase) is used because `deploy` is published.
7. `git push origin deploy`, then it switches back to the branch you started on.

## If it stops

| Message | What it means | What to do |
|---|---|---|
| `the working tree has changes` | You have uncommitted or untracked files. | `git status`; commit or stash them, run again. |
| `upstream's push URL is not DISABLED` | The safety lock on upstream is missing. | `git remote set-url --push upstream DISABLED`, run again. |
| `master has commits that upstream does not have` | Someone committed to `master`. | Stop. Do not force anything; ask for help. |
| `git push` is rejected | The fork on GitHub has commits your clone lacks. | `git fetch origin`, look at `git log origin/deploy`, ask before forcing anything. |

## If there is a conflict

Because the fork only **adds** files, a conflict means upstream changed a file that the fork also changed. Every such
file is listed in [FORK_CHANGES.md](FORK_CHANGES.md) (today: none). The script undoes the half-finished merge, so
`deploy` is unchanged. To finish by hand:

```sh
git switch deploy
git merge --no-ff master -m "Merge upstream master (<version>)"   # shows the conflicting files
git checkout --theirs -- <file>       # take upstream's version of each conflicting file ("theirs" = master here)
# re-apply the fork's small change to <file> as described in FORK_CHANGES.md, then:
git add <file>
git commit                            # finishes the merge
git push origin deploy
```

If in doubt, `git merge --abort` puts everything back as it was.
