"""Shared fixtures for the pyeasycontrols tests.

The ``pytest-homeassistant-custom-component`` plugin is loaded via its entry
point and blocks ``socket.socket`` in every test of the session. The
library tests need loopback TCP for the transport and client tests, so they
re-enable sockets for their duration (the in-process test server only binds
to 127.0.0.1 on an ephemeral port).
"""

import pytest


@pytest.fixture(autouse=True)
def local_sockets_allowed(socket_enabled: None) -> None:
    """Allow loopback sockets for the duration of each library test."""
