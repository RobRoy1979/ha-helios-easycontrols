# Quality gates for the Helios easyControls integration.
# Run them from the repository root; no Docker involved.

.PHONY: lint type test check package

lint:
	ruff check .
	ruff format --check .

type:
	mypy

test:
	pytest --cov --cov-report=term-missing

check: lint type test

# Build the release zip (build/ + dist/); see scripts/package.py.
package:
	python3 scripts/package.py