"""Diagnostics download: what the receiver reported, for bug reports.

Many models were never tested on real hardware, so this snapshot of the
library's state is the most useful thing to attach to an issue.
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant

from . import PioneerConfigEntry

TO_REDACT = {CONF_HOST, "mac_addr", "unique_id"}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: PioneerConfigEntry
) -> dict[str, Any]:
    """Return entry settings and the receiver state (address and MAC redacted)."""
    return async_redact_data(
        {
            "entry": {
                "data": dict(entry.data),
                "options": dict(entry.options),
                "unique_id": entry.unique_id,
            },
            "receiver": entry.runtime_data.diagnostics(),
        },
        TO_REDACT,
    )
