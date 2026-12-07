# Invoice import tool. Use from the repository root:  make -C tools/invoice-import <target>   (help lists them)
PYTHON ?= python3
PY     := .venv/bin/python
ROOT   := $(shell git rev-parse --show-toplevel)

.PHONY: help venv test test-samples test-partdb check clean

help: ## list the targets
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-13s %s\n", $$1, $$2}'

$(PY): pyproject.toml
	@$(PYTHON) bin/check-python.py
	$(PYTHON) -m venv .venv
	$(PY) -m pip install --quiet --disable-pip-version-check -e '.[dev]'
	@touch $(PY)

venv: $(PY) ## create .venv with the tool and its test dependencies

test: $(PY) ## run the tests (synthetic documents only)
	$(PY) -m pytest -q

test-samples: $(PY) ## check real documents in INVOICE_SAMPLES_DIR/<Supplier>/ (default local/samples); output stays on this Mac
	INVOICE_SAMPLES_DIR="$${INVOICE_SAMPLES_DIR:-$(ROOT)/local/samples}" $(PY) -m pytest -q -m samples

test-partdb: $(PY) ## integration test against the throw-away Part-DB of local/spike (up.sh, setup.py first)
	PARTDB_TEST_URL="$${PARTDB_TEST_URL:-http://127.0.0.1:8089/}" \
	PARTDB_TEST_TOKEN_FILE="$${PARTDB_TEST_TOKEN_FILE:-$(ROOT)/local/spike/api-token}" \
	PARTDB_TEST_ADMIN_PASSWORD_FILE="$${PARTDB_TEST_ADMIN_PASSWORD_FILE:-$(ROOT)/local/spike/admin-password}" \
	$(PY) -m pytest -q -m partdb

check: ## gitleaks over this folder, then the fork's token check
	gitleaks dir --no-banner --redact --log-level warn --exit-code 1 .
	$(ROOT)/deploy/podman/bin/pre-commit --scan-tracked

clean: ## remove .venv, caches and build output of this folder
	rm -rf .venv .pytest_cache build partdb_invoice_import.egg-info
	find partdb_invoice_import tests -name __pycache__ -type d -prune -exec rm -r {} +
