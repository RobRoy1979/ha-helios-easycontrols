"""Shared fixtures for the integration tests.

The ``pytest-homeassistant-custom-component`` plugin loads its entry point
for every session: it blocks ``socket.socket`` (the HA test harness default)
and only loads integrations from ``custom_components`` when the
``enable_custom_integrations`` fixture is used. Both are re-enabled here for
the whole test directory: the simulated fan listens on 127.0.0.1, and every
test sets up the ``helios_easycontrols`` entry.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from pathlib import Path

import pytest

from pyeasycontrols.testing import FakeEasyControls

#: Recorded values of a KWL EC 300 W R (easyControls 2.26), anonymised.
FIXTURE_PATH = Path(__file__).parent / "fixtures" / "kwl_ec_300w_r.json"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Load the custom_components directory in every test."""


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
