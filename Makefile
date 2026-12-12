.PHONY: help install lint format typecheck test test-e2e cov check serve bench docs clean

PY ?= python

help:  ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-12s %s\n", $$1, $$2}'

install:  ## Install the package with dev extras
	$(PY) -m pip install -e ".[dev]"

lint:  ## Ruff lint and format check
	$(PY) -m ruff check src tests benchmarks
	$(PY) -m ruff format --check src tests benchmarks

format:  ## Apply ruff fixes and formatting
	$(PY) -m ruff check --fix src tests benchmarks
	$(PY) -m ruff format src tests benchmarks

typecheck:  ## Strict mypy
	$(PY) -m mypy

test:  ## Unit, API and property tests (no browser)
	$(PY) -m pytest -m "not e2e and not slow"

test-e2e:  ## Browser tests (needs Playwright + Chromium)
	$(PY) -m pytest -m e2e

cov:  ## Tests with branch coverage (fails under 90%)
	$(PY) -m pytest -m "not e2e" --cov --cov-report=term-missing

check: lint typecheck cov  ## Everything CI runs on one Python version

serve:  ## Run the API and UI on port 8200
	$(PY) -m uvicorn ppe.api.main:app --reload --port 8200

bench:  ## Run the benchmark suite
	$(PY) -m benchmarks.run

docs:  ## Build the docs site
	$(PY) -m mkdocs build --strict

clean:  ## Remove build output and caches
	rm -rf build dist site .pytest_cache .mypy_cache .ruff_cache .coverage htmlcov .hypothesis
