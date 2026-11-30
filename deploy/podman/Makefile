# Fork deployment helpers. Run from the repository root:  make -C deploy/podman <target>
# Phase P0 provides the guards and the upstream sync; phase P3 adds the deployment targets.

SHELL := /bin/bash
HOOKS_DIR := $(shell git rev-parse --absolute-git-dir)/hooks
BIN := $(CURDIR)/bin

.PHONY: help hooks token-scan sync sync-check

help: ## list the targets
	@grep -E '^[a-z-]+:.*## ' $(firstword $(MAKEFILE_LIST)) | sed -E 's/:.*## /\t/' | expand -t 14

hooks: ## install the pre-commit and commit-msg guards into .git/hooks
	@command -v gitleaks >/dev/null || { echo "gitleaks is missing: brew install gitleaks"; exit 1; }
	@for h in pre-commit commit-msg; do \
	  t="$(HOOKS_DIR)/$$h"; \
	  if [ -e "$$t" ] && ! cmp -s "$(BIN)/pre-commit" "$$t"; then \
	    cp -p "$$t" "$$t.bak.$$(date +%Y%m%d%H%M%S)"; echo "backed up the old $$h hook next to it"; fi; \
	  install -m 0755 "$(BIN)/pre-commit" "$$t"; echo "installed $$h"; \
	done

token-scan: ## check the fork's own files (all that differ from upstream) for real values
	@$(BIN)/pre-commit --scan-tracked

sync: ## sync the fork with upstream (fast-forward master, merge into deploy, push to origin)
	@$(BIN)/sync-upstream.sh

sync-check: ## fetch upstream and report only, change nothing
	@$(BIN)/sync-upstream.sh --check
