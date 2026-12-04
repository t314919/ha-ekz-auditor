"""Read through the existing ekz_ha client using its original session."""

from asyncio import Lock
from dataclasses import dataclass, field

UPSTREAM_DOMAIN = "ekz_ha"


@dataclass
class Source:
    entry_id: str
    installations: dict
    client: object = field(repr=False)
    lock: Lock = field(repr=False)


def get_source(hass) -> Source | None:
    """Validate the upstream in-memory interface before borrowing the client."""
    from homeassistant.config_entries import ConfigEntryState

    data = hass.data.get(UPSTREAM_DOMAIN, {})
    entry = data.get("conf")
    coordinator = data.get("coordinator")
    client = getattr(coordinator, "api_client", None)
    installations = getattr(coordinator, "installations", None)
    lock = getattr(coordinator, "_reset_lock", None)
    if (
        entry is None
        or entry.state is not ConfigEntryState.LOADED
        or not isinstance(installations, dict)
        or not isinstance(lock, Lock)
        or not all(
            callable(getattr(client, method, None))
            for method in (
                "get_consumption_daily",
                "get_consumption_15min",
            )
        )
    ):
        return None
    return Source(entry.entry_id, installations, client, lock)


async def fetch(hass, source, installation, start, end):
    """Share upstream’s import lock to avoid concurrent authentication."""
    async with source.lock:
        current = get_source(hass)
        if current is None or current.client is not source.client:
            raise RuntimeError("EKZ source was reloaded")
        daily = await source.client.get_consumption_daily(installation, start, end)
        quarter = await source.client.get_consumption_15min(installation, start, end)
    return daily, quarter
