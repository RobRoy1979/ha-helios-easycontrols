"""Shared fixtures for the integration tests.

The ``pytest-homeassistant`` plugin loads its entry point for every session
and blocks ``socket.socket`` (the HA test harness default). Sockets are
re-enabled here for the whole test directory: the simulated fan listens on
127.0.0.1. Custom integrations load by default.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from pathlib import Path

import pytest
from pytest_homeassistant.syrupy import HomeAssistantSnapshotExtension
from syrupy.assertion import SnapshotAssertion

from pyeasycontrols.testing import FakeEasyControls

#: Recorded values of a KWL EC 300 W R (easyControls 2.26), anonymised.
FIXTURE_PATH = Path(__file__).parent / "fixtures" / "kwl_ec_300w_r.json"


@pytest.fixture(autouse=True)
def local_sockets_allowed(socket_enabled: None) -> None:
    """Allow loopback sockets for the simulated fan."""


@pytest.fixture
async def fake_fan() -> AsyncGenerator[FakeEasyControls]:
    """A simulated fan pre-loaded with the recorded fixture values."""
    fan = FakeEasyControls.from_fixture(FIXTURE_PATH)
    await fan.start()
    yield fan
    await fan.stop()


@pytest.fixture
def snapshot(snapshot: SnapshotAssertion) -> SnapshotAssertion:
    """Return the snapshot assertion with the Home Assistant serializer.

    The conftest-level fixture guarantees the extension is applied no
    matter which plugin's bare ``snapshot`` fixture pytest resolves: the
    extension replaces timestamps, contexts and registry ids with matchers
    so snapshots stay stable between runs.
    """
    return snapshot.use_extension(HomeAssistantSnapshotExtension)
