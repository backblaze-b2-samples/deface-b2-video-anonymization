# Every target except install runs inside the uv-managed environment of this repo.
# RUN: run id for cleanup (default: every run recorded under PREFIX on this machine).
# PREFIX: root prefix in the bucket for test and demo (default: a fresh
#   deface-b2-video-anonymization/<UTC time>-<4 hex>/). KEEP=1: demo keeps what it wrote.
PREFIX ?=
KEEP ?=

.PHONY: setup install test test-offline demo cleanup

setup:
	uv sync --frozen

install:
	uv tool install --editable .

# Offline unit tests plus the end-to-end test against real B2 (skipped without the role keys).
test:
	uv run pytest -q $(if $(PREFIX),--prefix $(PREFIX),)

# Offline unit tests only (what CI runs; no credentials).
test-offline:
	uv run pytest -m "not b2" -q

demo:
	uv run b2-face-anonymize demo $(if $(PREFIX),--prefix $(PREFIX),) $(if $(KEEP),--keep,)

cleanup:
	@test -n "$(PREFIX)" || { echo "usage: make cleanup PREFIX=<prefix> [RUN=<run id>]  (without RUN: every run recorded under PREFIX)" >&2; exit 2; }
	uv run b2-face-anonymize cleanup --prefix $(PREFIX) $(if $(RUN),--run $(RUN),--all)
