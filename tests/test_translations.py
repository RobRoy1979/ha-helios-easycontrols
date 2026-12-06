"""Placeholder consistency tests over the translation files.

``strings.json`` (the source), ``translations/en.json`` and
``translations/hu.json`` carry every user-visible string. HA substitutes
``{name}`` placeholders by name, so a string whose placeholders differ
from its English counterpart renders broken. A previous edit also wrote
``[drift]``-style tokens instead of ``{drift}``; these tests fail on both
problems for every string of all three files.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

#: The translation files of the integration, relative to the package.
_FILES = ("strings.json", "translations/en.json", "translations/hu.json")

_INTEGRATION_DIR = (
    Path(__file__).resolve().parent.parent / "custom_components" / "helios_easycontrols"
)

#: ``{name}`` placeholders and the ``[word]`` tokens that look like one.
_PLACEHOLDER = re.compile(r"\{(\w+)\}")
_BRACKETED = re.compile(r"\[[a-z_]+\]")


def _load(relative: str) -> Any:
    """Load one of the translation files as parsed JSON."""
    with (_INTEGRATION_DIR / relative).open(encoding="utf-8") as file:
        return json.load(file)


def _flatten(data: Any, prefix: str = "") -> dict[str, str]:
    """Flatten the JSON into dotted string paths, skipping non-string leaves."""
    result: dict[str, str] = {}
    if isinstance(data, dict):
        for key, value in data.items():
            path = f"{prefix}.{key}" if prefix else str(key)
            result.update(_flatten(value, path))
    elif isinstance(data, str):
        result[prefix] = data
    return result


@pytest.mark.parametrize("relative", _FILES)
def test_no_bracketed_placeholder_lookalikes(relative: str) -> None:
    """No string contains a ``[word]`` token that is meant to be a placeholder."""
    for path, text in _flatten(_load(relative)).items():
        match = _BRACKETED.search(text)
        assert match is None, f"{relative}: {path} contains {match.group(0)!r}, not a placeholder"


def test_hu_placeholders_match_en() -> None:
    """Every Hungarian string uses exactly the placeholders of its English one."""
    english = _flatten(_load("translations/en.json"))
    hungarian = _flatten(_load("translations/hu.json"))
    assert set(hungarian) == set(english), (
        "the Hungarian file's string set differs from the English one"
    )
    for path, text in english.items():
        assert set(_PLACEHOLDER.findall(hungarian[path])) == set(_PLACEHOLDER.findall(text)), (
            f"{path}: the Hungarian placeholders differ from the English ones"
        )
