.PHONY: help install lint format typecheck test test-e2e cov check serve bench docs playground docker clean

PY ?= python

help:  ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-12s %s\n", $$1, $$2}'

install:  ## Install the package with dev extras
	$(PY) -m pip install -e ".[dev]"

lint:  ## Ruff lint and format check
	$(PY) -m ruff check src tests benchmarks scripts
	$(PY) -m ruff format --check src tests benchmarks scripts

format:  ## Apply ruff fixes and formatting
	$(PY) -m ruff check --fix src tests benchmarks scripts
	$(PY) -m ruff format src tests benchmarks scripts

typecheck:  ## Strict mypy
	$(PY) -m mypy

test:  ## Unit, API and property tests (no browser)
	$(PY) -m pytest -m "not e2e and not slow"

test-e2e:  ## Browser tests (needs Playwright + Chromium)
	$(PY) -m pytest -m e2e

cov:  ## Tests with branch coverage (fails under 90%)
	$(PY) -m pytest -m "not e2e" --cov --cov-report=term-missing

check: lint typecheck cov  ## Everything CI runs on one Python version

serve:  ## Run the API and UI on port 8000
	ppe serve --reload

bench:  ## Run the benchmark suite
	$(PY) -m benchmarks.run

docs:  ## Build the docs site into site/ (needs the docs extra)
	$(PY) scripts/gen_docs.py
	$(PY) -m mkdocs build --strict

playground:  ## Build the in-browser playground into site/playground
	$(PY) scripts/build_playground.py --out site/playground

docker:  ## Build and run the container on port 8000
	docker compose up --build

clean:  ## Remove build output and caches
	rm -rf build dist site .pytest_cache .mypy_cache .ruff_cache .coverage htmlcov .hypothesis
