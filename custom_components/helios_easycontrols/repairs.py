"""Repair fix flows of the Helios easyControls integration.

The only fixable issue is the clock drift: the controller's clock differs
from the Home Assistant time by more than the threshold. The fix flow
syncs the controller's clock with :meth:`pyeasycontrols.
EasyControlsClient.sync_clock`; Home Assistant deletes the issue when the
flow finishes. The long connection failure issue has no fix flow - the
user must fix the power, the network or the configuration first.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import probatio
from homeassistant.components.repairs import RepairsFlow
from homeassistant.config_entries import ConfigEntryState
from homeassistant.util import dt as dt_util

from ._lib import pyeasycontrols
from .const import clock_drift_issue_id

if TYPE_CHECKING:
    from homeassistant.components.repairs.models import RepairsFlowResult
    from homeassistant.core import HomeAssistant

#: The confirm step has no fields; the form exists so the user confirms
#: the sync explicitly instead of it happening on opening the issue.
CONFIRM_SCHEMA = probatio.Schema({})


class ClockDriftFixFlow(RepairsFlow):
    """Fix flow of the clock drift issue: write the HA time to the fan."""

    def __init__(self, entry_id: str, drift: str) -> None:
        """Remember which config entry's fan to sync and the drift to show."""
        self._entry_id = entry_id
        self._drift = drift

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> RepairsFlowResult:  # noqa: ARG002 - HA flow API signature
        """Go straight to the confirmation step."""
        return await self.async_step_confirm()

    async def async_step_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> RepairsFlowResult:
        """Show the confirmation form, sync the clock on submit."""
        if user_input is None:
            return self.async_show_form(
                step_id="confirm",
                data_schema=CONFIRM_SCHEMA,
                description_placeholders={"drift": self._drift},
            )
        entry = self.hass.config_entries.async_get_entry(self._entry_id)
        if entry is None or entry.state is not ConfigEntryState.LOADED:
            return self.async_abort(reason="entry_not_loaded")
        coordinator = entry.runtime_data
        if coordinator is None:
            return self.async_abort(reason="entry_not_loaded")
        try:
            await coordinator.client.sync_clock(dt_util.now())
        except pyeasycontrols.EasyControlsError:
            return self.async_abort(reason="cannot_connect")
        return self.async_create_entry(data={})


async def async_create_fix_flow(
    hass: HomeAssistant,  # noqa: ARG001 - HA repairs API signature
    issue_id: str,
    data: dict[str, Any] | None,
) -> RepairsFlow | None:
    """Return the fix flow for an issue of this integration."""
    if not issue_id.startswith(clock_drift_issue_id("")):
        return None
    entry_id = (data or {}).get("entry_id")
    if not isinstance(entry_id, str):
        return None
    # Issues raised before the drift was stored in their data show "?".
    drift = (data or {}).get("drift")
    return ClockDriftFixFlow(entry_id, drift if isinstance(drift, str) else "?")
