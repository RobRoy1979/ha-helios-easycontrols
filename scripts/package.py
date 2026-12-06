"""Build the installable integration package.

Produces ``build/helios_easycontrols/`` (a ready-to-copy integration
directory) and ``dist/helios_easycontrols.zip`` (the same content at the
zip root, as HACS ``zip_release`` and manual installation expect). The
pyeasycontrols library is vendored into ``_vendor/pyeasycontrols`` so the
package also works on Home Assistant instances that cannot install it
from PyPI; the integration prefers an installed pyeasycontrols and falls
back to the vendored copy.

    python3 scripts/package.py [--no-vendor]
"""

from __future__ import annotations

import argparse
import shutil
import sys
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SOURCE = REPO_ROOT / "custom_components" / "helios_easycontrols"
LIBRARY = REPO_ROOT / "lib" / "pyeasycontrols" / "src" / "pyeasycontrols"
DEFAULT_STAGING = REPO_ROOT / "build" / "helios_easycontrols"
DEFAULT_ZIP = REPO_ROOT / "dist" / "helios_easycontrols.zip"
IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo", ".mypy_cache")

_VENDORED_INIT = '"""Vendored copy of pyeasycontrols (not installed on the target)."""\n'


def build(
    vendor: bool = True,
    staging: Path | None = None,
    zip_path: Path | None = None,
    source: Path | None = None,
) -> Path:
    """Assemble the staging directory and the zip; return the staging directory.

    ``staging``, ``zip_path`` and ``source`` default to the repository's
    ``build/`` and ``dist/`` folders and to ``custom_components/
    helios_easycontrols``; the tests pass temporary paths instead. Caches
    (``__pycache__``, ``*.pyc``, ``.mypy_cache``) are left out of both.
    """
    staging = DEFAULT_STAGING if staging is None else staging
    zip_path = DEFAULT_ZIP if zip_path is None else zip_path
    source = SOURCE if source is None else source
    if not source.is_dir():
        msg = f"{source} does not exist"
        raise SystemExit(msg)
    if staging.exists():
        shutil.rmtree(staging)
    shutil.copytree(source, staging, ignore=IGNORE)
    # A previously vendored copy inside the source tree must never leak in.
    shutil.rmtree(staging / "_vendor", ignore_errors=True)
    if vendor:
        target = staging / "_vendor" / "pyeasycontrols"
        shutil.copytree(LIBRARY, target, ignore=IGNORE)
        shutil.copy2(REPO_ROOT / "LICENSE", target / "LICENSE")
        (staging / "_vendor" / "__init__.py").write_text(_VENDORED_INIT, encoding="utf-8")

    zip_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(staging.rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(staging).as_posix())
    return staging


def main() -> int:
    """Command line entry point."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--no-vendor", action="store_true", help="do not bundle pyeasycontrols")
    args = parser.parse_args()
    staging = build(vendor=not args.no_vendor)
    files = sum(1 for path in staging.rglob("*") if path.is_file())
    target = DEFAULT_ZIP.relative_to(REPO_ROOT)
    print(f"{staging.relative_to(REPO_ROOT)}/ ({files} files) -> {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
