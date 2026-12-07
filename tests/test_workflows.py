"""The CI and release workflows must stay consistent with the repository layout."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
CI_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "ci.yml"
RELEASE_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "release.yml"

# Repository paths that run commands reference; each must exist.
REPO_PATHS = [
    "scripts/package.py",
    "lib/pyeasycontrols",
    "lib/pyeasycontrols/src/pyeasycontrols/__init__.py",
    "requirements_dev.txt",
    "custom_components/helios_easycontrols/manifest.json",
    "CHANGELOG.md",
]


def _load(path: Path) -> dict[str, Any]:
    """Parse a workflow file and return its jobs mapping."""
    with path.open(encoding="utf-8") as handle:
        data = yaml.safe_load(handle)
    assert isinstance(data, dict)
    jobs = data["jobs"]
    assert isinstance(jobs, dict)
    return jobs


def _steps(job: dict[str, Any], uses: str) -> dict[str, Any]:
    """Return the step of a job that uses the given action."""
    for step in job["steps"]:
        if step.get("uses") == uses:
            return step
    msg = f"no step using {uses}"
    raise AssertionError(msg)


def _run_commands(jobs: dict[str, Any]) -> list[str]:
    commands: list[str] = []
    for job in jobs.values():
        for step in job.get("steps", []):
            run = step.get("run")
            if isinstance(run, str):
                commands.append(run)
    return commands


def test_ci_job_names() -> None:
    """The CI workflow holds exactly the five expected jobs."""
    jobs = _load(CI_WORKFLOW)
    assert set(jobs) == {"lint", "test", "library", "hassfest", "hacs"}
    assert {job["name"] for job in jobs.values()} == {
        "Lint (ruff)",
        "Type check and tests (Home Assistant)",
        "pyeasycontrols on Python ${{ matrix.python }}",
        "hassfest",
        "HACS validation",
    }


def test_ci_lint_pins_the_ruff_version() -> None:
    """The lint job runs the ruff version requirements_dev.txt pins."""
    pinned = next(
        line.split("==", 1)[1]
        for line in (REPO_ROOT / "requirements_dev.txt").read_text(encoding="utf-8").splitlines()
        if line.startswith("ruff==")
    )
    step = _steps(_load(CI_WORKFLOW)["lint"], "astral-sh/ruff-action@v4.1.0")
    assert step["with"]["version"] == pinned


def test_ci_python_versions() -> None:
    """The gates run on Home Assistant's Python 3.14; the library matrix
    carries the same version, so newer interpreters can be added later."""
    jobs = _load(CI_WORKFLOW)
    setup = _steps(jobs["test"], "actions/setup-python@v7")
    assert setup["with"]["python-version"] == "3.14"
    assert jobs["library"]["strategy"]["matrix"]["python"] == ["3.14"]


def test_ci_library_job_installs_pytest_socket() -> None:
    """The library tests use the socket_enabled fixture, which needs
    pytest-socket; without it every test errors outside the Home Assistant
    test plugin."""
    jobs = _load(CI_WORKFLOW)
    installs = [
        step["run"] for step in jobs["library"]["steps"] if isinstance(step.get("run"), str)
    ]
    assert any("pytest-socket" in command for command in installs)


def test_library_license_matches_repository() -> None:
    """The wheel carries the licence through lib/pyeasycontrols/LICENSE;
    the copy must stay byte-identical to the repository LICENSE."""
    root_license = REPO_ROOT / "LICENSE"
    lib_license = REPO_ROOT / "lib" / "pyeasycontrols" / "LICENSE"
    assert lib_license.is_file()
    assert lib_license.read_bytes() == root_license.read_bytes()


def test_release_job_names() -> None:
    """The release workflow builds the integration zip and publishes the library."""
    jobs = _load(RELEASE_WORKFLOW)
    assert set(jobs) == {"integration", "library"}
    assert jobs["integration"]["name"] == "Integration release"
    assert jobs["library"]["name"] == "pyeasycontrols to PyPI"
    assert jobs["library"]["environment"] == "pypi"
    assert jobs["integration"]["permissions"] == {"contents": "write"}
    assert jobs["library"]["permissions"] == {"id-token": "write"}


def test_workflow_run_paths_exist() -> None:
    """Every repository path a run command references is present."""
    found: set[str] = set()
    for workflow in (CI_WORKFLOW, RELEASE_WORKFLOW):
        assert workflow.is_file()
        for command in _run_commands(_load(workflow)):
            for rel in REPO_PATHS:
                if rel in command:
                    found.add(rel)
                    assert (REPO_ROOT / rel).exists(), f"{workflow.name} references missing {rel}"
    # Every path must be referenced at least once, or the check above is vacuous.
    assert found == set(REPO_PATHS)
