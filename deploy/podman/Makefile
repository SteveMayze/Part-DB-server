# Fork deployment helpers. Run from the repository root:  make -C deploy/podman <target>
# Routine targets connect to the server as the service user over SSH and NEVER use sudo.
# Guide: docs/fork/deployment.md.

SHELL := /bin/bash
HOOKS_DIR := $(shell git rev-parse --absolute-git-dir)/hooks
BIN := $(CURDIR)/bin
VENV := $(CURDIR)/.venv-infra
LOCAL := $(CURDIR)/../../local
ANSIBLE_ENV := ANSIBLE_CONFIG=$(CURDIR)/ansible.cfg
# Real runs: real inventory and real values from local/ (never tracked).
ANSIBLE := $(ANSIBLE_ENV) $(VENV)/bin/ansible-playbook -i $(LOCAL)/inventory.ini $(if $(wildcard $(LOCAL)/vars.yml),-e @$(LOCAL)/vars.yml)
# Local runs: fake example values only (or VARS=<file>).
ANSIBLE_LOCAL := $(ANSIBLE_ENV) $(VENV)/bin/ansible-playbook -i $(CURDIR)/inventory.example.ini -e @$(or $(VARS),$(CURDIR)/vars.example.yml)
PLAYBOOKS := deploy status rollback render

.PHONY: help hooks ansible-setup local-setup token-scan secret-scan lint syntax render render-test backup-test check \
        deploy deploy-check status logs console start stop restart backup-now restore-drill rollback upgrade \
        sync sync-check invoice-import-contract

help: ## list the targets
	@grep -E '^[a-z-]+:.*## ' $(firstword $(MAKEFILE_LIST)) | sed -E 's/:.*## /\t/' | expand -t 16

# ---- one-time setup on the Mac ---------------------------------------------------------------------------------
hooks: ## install the pre-commit and commit-msg guards into .git/hooks
	@command -v gitleaks >/dev/null || { echo "gitleaks is missing: brew install gitleaks"; exit 1; }
	@for h in pre-commit commit-msg; do \
	  t="$(HOOKS_DIR)/$$h"; \
	  if [ -e "$$t" ] && ! cmp -s "$(BIN)/pre-commit" "$$t"; then \
	    cp -p "$$t" "$$t.bak.$$(date +%Y%m%d%H%M%S)"; echo "backed up the old $$h hook next to it"; fi; \
	  install -m 0755 "$(BIN)/pre-commit" "$$t"; echo "installed $$h"; \
	done

ansible-setup: ## install Ansible into deploy/podman/.venv-infra (git-ignored through .git/info/exclude)
	python3 -m venv $(VENV) && $(VENV)/bin/pip install --quiet ansible-core yamllint
	@$(VENV)/bin/ansible-playbook --version | head -1

local-setup: ## write local/inventory.ini and local/vars.yml from local/tokens.env (never overwrites)
	@$(BIN)/local-setup.sh

# ---- checks (change nothing) -------------------------------------------------------------------------------------
token-scan: ## check the fork's own files (changed since the branch point with upstream) for real values
	@$(BIN)/pre-commit --scan-tracked

secret-scan: ## gitleaks over the fork's own files (tracked and new)
	@cd ../.. && git ls-files -co --exclude-standard -- CLAUDE.md docs/fork docs/prompts deploy/podman \
	  | grep -vE '^deploy/podman/(build|\.venv-infra)/' | while read -r f; do cat "$$f"; echo; done \
	  | gitleaks stdin --no-banner --redact --exit-code 1 >/dev/null 2>&1 \
	  && echo "secret-scan: OK, gitleaks found nothing." \
	  || { echo "secret-scan: gitleaks found something that looks like a secret. Run it by hand to see where:"; \
	       echo "  gitleaks dir --redact --verbose deploy/podman docs/fork docs/prompts"; exit 1; }

lint: ## yamllint over the playbooks and variables
	@$(VENV)/bin/yamllint -d '{extends: default, rules: {line-length: {max: 130, level: warning}, truthy: {check-keys: false}, comments-indentation: disable, document-start: disable}}' \
	  *.yml group_vars/*.yml vars.example.yml && echo "lint: OK"

syntax: ## ansible-playbook --syntax-check for every playbook
	@for p in $(PLAYBOOKS); do $(ANSIBLE_LOCAL) --syntax-check $$p.yml >/dev/null || { echo "syntax: $$p.yml FAILED"; exit 1; }; echo "syntax: $$p.yml OK"; done

render: ## render the unit with the example values into deploy/podman/build/ (VARS=<file> for others)
	@$(ANSIBLE_LOCAL) render.yml >/dev/null && echo "rendered: build/part-db-web.container"

render-test: ## render, check the rendered file, Quadlet generator dry run on the server (read only)
	@$(BIN)/render-test.sh

backup-test: ## test the files backup script on this Mac (temporary folders only)
	@$(BIN)/backup-test.sh

check: token-scan secret-scan lint syntax backup-test render-test ## everything above; must pass before a commit
	@echo "check: ALL PASSED"

# ---- server (as the service user; no sudo) ----------------------------------------------------------------------
deploy-check: ## rehearse a deploy: ansible --check --diff (changes nothing)
	$(ANSIBLE) deploy.yml --check --diff

deploy: ## deploy or update Part-DB (dump before migrating, migrate, wait for healthy)
	$(ANSIBLE) deploy.yml

status: ## read-only overview: networks, secrets (names), database, service, container, versions
	@$(ANSIBLE) status.yml

logs: ## last N lines of Part-DB's log (N=100); lines mentioning a password are hidden
	@$(BIN)/remote.sh logs $(or $(N),100)

console: ## run a Part-DB console command: make console CMD="partdb:users:list"
	@$(BIN)/remote.sh console $(CMD)

start: ## start Part-DB
	@$(BIN)/remote.sh start
stop: ## stop Part-DB
	@$(BIN)/remote.sh stop
restart: ## restart Part-DB
	@$(BIN)/remote.sh restart

backup-now: ## back up now: database dump (the gateway's dump service), then the files archive
	@$(BIN)/remote.sh dump-now
	@$(BIN)/remote.sh files-backup

restore-drill: ## restore the newest files archive into a scratch folder and compare with the live files
	@$(BIN)/remote.sh restore-drill

rollback: ## go back to the previous image (asks you to type ROLLBACK)
	@printf 'This goes back to the previously deployed Part-DB image. Type ROLLBACK to continue: '; read a; test "$$a" = ROLLBACK
	$(ANSIBLE) rollback.yml -e confirm=ROLLBACK

invoice-import-contract: ## before an upgrade: invoice import vs. IMAGE=repo:tag on this Mac (default: pinned)
	@$(BIN)/invoice-import-contract.sh "$(IMAGE)"

upgrade: ## guided upgrade, part 1 on this Mac: make upgrade TAG=v2.22.0 (REHEARSE=1: checks only); docs/fork/upgrade.md
	@$(BIN)/upgrade.sh "$(TAG)" $(if $(REHEARSE),--rehearse)

# ---- upstream sync (P0) --------------------------------------------------------------------------------------
sync: ## sync the fork with upstream (fast-forward master, merge into deploy, push to origin)
	@$(BIN)/sync-upstream.sh

sync-check: ## fetch upstream and report only, change nothing
	@$(BIN)/sync-upstream.sh --check
