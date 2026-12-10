# The part-import web app on the server (ADR 0011). Run from the repository root:  make -C deploy/part-import <target>
# Server targets connect as the service user over SSH and NEVER use sudo. Guide: docs/fork/part-import.md.
# Shared with deploy/podman: the server and user (local/inventory.ini, local/vars.yml) and its Ansible installation.

SHELL := /bin/bash
BIN := $(CURDIR)/bin
LOCAL := $(CURDIR)/../../local
VENV := $(CURDIR)/../podman/.venv-infra
# The image tag is the commit: only committed files are built and deployed.
TAG ?= $(shell git rev-parse --short=12 HEAD)
ANSIBLE_ENV := ANSIBLE_CONFIG=$(CURDIR)/ansible.cfg
ANSIBLE := $(ANSIBLE_ENV) $(VENV)/bin/ansible-playbook -i $(LOCAL)/inventory.ini $(if $(wildcard $(LOCAL)/vars.yml),-e @$(LOCAL)/vars.yml) -e partimport_image_tag=$(TAG)
ANSIBLE_LOCAL := $(ANSIBLE_ENV) $(VENV)/bin/ansible-playbook -i $(CURDIR)/inventory.example.ini -e partimport_image_tag=$(TAG)
PLAYBOOKS := deploy status rollback render

.PHONY: help check secret-scan lint syntax render render-test container-test lock \
        build secrets deploy-check deploy status logs start stop restart rollback upgrade

help: ## list the targets
	@grep -E '^[a-z-]+:.*## ' $(firstword $(MAKEFILE_LIST)) | sed -E 's/:.*## /\t/' | expand -t 16

# ---- checks (change nothing on the server) ----------------------------------------------------------------------
secret-scan: ## gitleaks over this folder (tracked and new files)
	@cd ../.. && git ls-files -co --exclude-standard -- deploy/part-import | grep -v '^deploy/part-import/build/' \
	  | while read -r f; do cat "$$f"; echo; done | gitleaks stdin --no-banner --redact --exit-code 1 >/dev/null 2>&1 \
	  && echo "secret-scan: OK, gitleaks found nothing." \
	  || { echo "secret-scan: gitleaks found something; run: gitleaks dir --redact --verbose deploy/part-import"; exit 1; }

lint: ## yamllint over the playbooks and variables, bash -n over the scripts
	@$(VENV)/bin/yamllint -d '{extends: default, rules: {line-length: {max: 130, level: warning}, truthy: {check-keys: false}, comments-indentation: disable, document-start: disable}}' \
	  *.yml group_vars/*.yml && for s in bin/*.sh files/*.sh; do bash -n "$$s" || exit 1; done && echo "lint: OK"

syntax: ## ansible-playbook --syntax-check for every playbook
	@for p in $(PLAYBOOKS); do $(ANSIBLE_LOCAL) --syntax-check $$p.yml >/dev/null || { echo "syntax: $$p.yml FAILED"; exit 1; }; echo "syntax: $$p.yml OK"; done

render: ## render the unit with the example values into deploy/part-import/build/
	@$(ANSIBLE_LOCAL) render.yml >/dev/null && echo "rendered: build/part-import-web.container"

render-test: ## render, check the rendered file, Quadlet generator dry run on the server (read only)
	@$(BIN)/render-test.sh

check: secret-scan lint syntax render-test ## everything above; must pass before a commit
	@$(CURDIR)/../podman/bin/pre-commit --scan-tracked
	@echo "check: ALL PASSED"

container-test: ## build the image on this Mac and run it read-only, no capabilities, against the throw-away Part-DB
	@$(BIN)/container-test.sh

lock: ## recompute requirements.lock in the pinned base image (then review the diff, commit, build)
	@$(BIN)/lock.sh

upgrade: ## on this Mac: newest base image and packages, tested, on a branch (REHEARSE=1: put back)
	@$(BIN)/upgrade.sh $(if $(REHEARSE),--rehearse)

# ---- server (as the service user; no sudo) ------------------------------------------------------------------------
build: ## build the image of the current commit ON THE SERVER (temporary files on /u01)
	@test -z "$$(git status --porcelain)" || echo "note: uncommitted changes are NOT built; the image is commit $(TAG)"
	@$(BIN)/remote.sh build $(TAG)

secrets: ## OWNER: create the missing secrets (prompts on the server); WHAT=token|password|key replaces one
	@$(BIN)/remote.sh secrets $(or $(WHAT),missing)

deploy-check: ## rehearse a deploy: ansible --check --diff (changes nothing)
	$(ANSIBLE) deploy.yml --check --diff

deploy: ## deploy or update the app (the image of the current commit must be built)
	$(ANSIBLE) deploy.yml

status: ## read-only overview: secrets (names), service, container, read-only, capabilities, memory, ports
	@$(ANSIBLE) status.yml

logs: ## last N lines of the app's log (N=100); IP addresses hidden
	@$(BIN)/remote.sh logs $(or $(N),100)

start: ## start the app
	@$(BIN)/remote.sh start
stop: ## stop the app (Part-DB is not affected)
	@$(BIN)/remote.sh stop
restart: ## restart the app
	@$(BIN)/remote.sh restart

rollback: ## go back to the previous image (asks you to type ROLLBACK)
	@printf 'This goes back to the previously deployed part-import image. Type ROLLBACK to continue: '; read a; test "$$a" = ROLLBACK
	$(ANSIBLE) rollback.yml -e confirm=ROLLBACK
