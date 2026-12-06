"""Single import point for the pyeasycontrols library.

The integration is shipped as a zip that vendors a copy of the library
under ``_vendor``, so it also runs on Home Assistant instances that
cannot install ``pyeasycontrols`` from PyPI. In development and in tests
the installed package is used; only the packaged integration falls back
to the vendored copy. The ``exceptions`` and ``protocol`` submodules are
re-exported here because the integration reaches them through this
module (``protocol`` is not imported by the package ``__init__``).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import pyeasycontrols
    from pyeasycontrols import exceptions, protocol
else:
    try:
        import pyeasycontrols
        from pyeasycontrols import exceptions, protocol
    except ImportError:  # pragma: no cover - only in the packaged integration
        from ._vendor import pyeasycontrols  # type: ignore[import-not-found]
        from ._vendor.pyeasycontrols import exceptions, protocol  # type: ignore[import-not-found]

# The three names above are the module's public surface for the rest of
# the integration; ``__all__`` marks them as intentional re-exports.
__all__ = ["exceptions", "protocol", "pyeasycontrols"]
