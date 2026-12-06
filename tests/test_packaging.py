"""Tests for the release metadata (manifest, HACS) and the packaging script."""

from __future__ import annotations

import importlib.util
import json
import shutil
import sys
import zipfile
from pathlib import Path

import pyeasycontrols

REPO_ROOT = Path(__file__).resolve().parents[1]
MANIFEST = REPO_ROOT / "custom_components" / "helios_easycontrols" / "manifest.json"
HACS_JSON = REPO_ROOT / "hacs.json"
PACKAGE_SCRIPT = REPO_ROOT / "scripts" / "package.py"
REPO_URL = "https://github.com/robroy1979/ha-helios-easycontrols"


def _load_script() -> object:
    """Import scripts/package.py by path; it is a standalone script, not a package."""
    spec = importlib.util.spec_from_file_location("helios_package_script", PACKAGE_SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _manifest() -> dict[str, object]:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def test_manifest_metadata() -> None:
    """The manifest carries the repository, the owner and the library pin."""
    manifest = _manifest()
    assert manifest["domain"] == "helios_easycontrols"
    assert manifest["name"] == "Helios easyControls"
    assert manifest["documentation"] == REPO_URL
    assert manifest["issue_tracker"] == f"{REPO_URL}/issues"
    assert manifest["codeowners"] == ["@robroy1979"]
    assert manifest["loggers"] == ["pyeasycontrols"]
    assert manifest["dhcp"] == [{"macaddress": "804B20*"}]
    assert manifest["config_flow"] is True
    assert manifest["integration_type"] == "device"
    assert manifest["iot_class"] == "local_polling"


def test_manifest_key_order() -> None:
    """hassfest expects domain and name first, the remaining keys alphabetically."""
    with MANIFEST.open(encoding="utf-8") as handle:
        keys = [key for key, _ in json.load(handle, object_pairs_hook=list)]
    assert keys[:2] == ["domain", "name"]
    assert keys[2:] == sorted(keys[2:])


def test_requirements_pin_matches_library_version() -> None:
    """The manifest pin equals the installed library version (single source)."""
    assert _manifest()["requirements"] == [f"pyeasycontrols=={pyeasycontrols.__version__}"]


def test_hacs_metadata() -> None:
    """HACS installs the release zip and renders the README."""
    hacs = json.loads(HACS_JSON.read_text(encoding="utf-8"))
    assert hacs["name"] == "Helios easyControls"
    assert hacs["homeassistant"] == "2026.10.0"
    assert hacs["zip_release"] is True
    assert hacs["filename"] == "helios_easycontrols.zip"
    assert hacs["render_readme"] is True


def _build(tmp_path: Path, vendor: bool) -> Path:
    """Run the packaging script into temporary folders; return the zip path."""
    script = _load_script()
    staging = tmp_path / "build"
    zip_path = tmp_path / "dist" / "helios_easycontrols.zip"
    assert script.build(vendor=vendor, staging=staging, zip_path=zip_path) == staging
    assert zip_path.is_file()
    return zip_path


def test_zip_layout_with_vendor(tmp_path: Path) -> None:
    """The zip holds the integration at its root plus the vendored library."""
    with zipfile.ZipFile(_build(tmp_path, vendor=True)) as archive:
        names = set(archive.namelist())
    assert {"manifest.json", "__init__.py", "translations/en.json", "translations/hu.json"} <= names
    assert {
        "_vendor/__init__.py",
        "_vendor/pyeasycontrols/__init__.py",
        "_vendor/pyeasycontrols/LICENSE",
    } <= names
    assert not any("__pycache__" in name or name.endswith(".pyc") for name in names)


def test_zip_without_vendor(tmp_path: Path) -> None:
    """--no-vendor builds the integration without the bundled library."""
    with zipfile.ZipFile(_build(tmp_path, vendor=False)) as archive:
        names = archive.namelist()
    assert "manifest.json" in names
    assert not any(name.startswith("_vendor/") for name in names)


def test_caches_in_the_source_tree_are_left_out(tmp_path: Path) -> None:
    """Stale caches copied into the source tree never reach the zip."""
    source = tmp_path / "custom_components" / "helios_easycontrols"
    shutil.copytree(
        REPO_ROOT / "custom_components" / "helios_easycontrols",
        source,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".mypy_cache"),
    )
    (source / "__pycache__").mkdir()
    (source / "__pycache__" / "x.cpython-314.pyc").write_bytes(b"\x00")
    (source / ".mypy_cache").mkdir()
    (source / ".mypy_cache" / "x").write_text("stale", encoding="utf-8")
    script = _load_script()
    staging = tmp_path / "build"
    zip_path = tmp_path / "dist" / "helios_easycontrols.zip"
    assert script.build(vendor=False, staging=staging, zip_path=zip_path, source=source) == staging
    with zipfile.ZipFile(zip_path) as archive:
        names = archive.namelist()
    assert "manifest.json" in names
    assert not any("__pycache__" in name or name.endswith(".pyc") for name in names)
    assert not any(name.startswith(".mypy_cache") for name in names)


def test_vendored_library_is_importable(tmp_path: Path) -> None:
    """The vendored copy loads on its own and matches the installed version."""
    zip_path = _build(tmp_path, vendor=True)
    with zipfile.ZipFile(zip_path) as archive:
        archive.extractall(tmp_path / "extract")
    vendor_dir = tmp_path / "extract" / "_vendor" / "pyeasycontrols"
    spec = importlib.util.spec_from_file_location(
        "vendored_pyeasycontrols_check",
        vendor_dir / "__init__.py",
        submodule_search_locations=[str(vendor_dir)],
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
        assert module.__version__ == pyeasycontrols.__version__
        assert module.EasyControlsClient is not None
    finally:
        sys.modules.pop(spec.name, None)
