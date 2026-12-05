# Quality gates for the Helios easyControls integration.
# Run them from the repository root; no Docker involved.

.PHONY: lint type test check

lint:
	ruff check .
	ruff format --check .

type:
	mypy

test:
	pytest --cov --cov-report=term-missing

check: lint type test