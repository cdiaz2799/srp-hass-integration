"""Small helpers shared by tests."""

from homeassistant.components.recorder import get_instance
from homeassistant.core import HomeAssistant


async def wait_recorded(hass: HomeAssistant) -> None:
    """Block until the recorder has written everything queued."""
    await hass.async_block_till_done()
    await hass.async_add_executor_job(get_instance(hass).block_till_done)
    await hass.async_block_till_done()
