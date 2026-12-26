"""Hardware enable switch."""

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    async_add_entities([FurnaceEnableSwitch(hass, entry)])


class FurnaceEnableSwitch(SwitchEntity):
    _attr_should_poll = False
    _attr_icon = "mdi:heating-coil"

    def __init__(self, hass, entry):
        self.hass = hass
        self.runtime = hass.data[DOMAIN][entry.entry_id]
        self._attr_unique_id = f"{entry.entry_id}_enable"
        self._attr_name = "Apartment thermal control enabled"
        self._attr_is_on = False

    async def async_turn_on(self, **kwargs) -> None:
        self.runtime.set_enabled(True)
        self._attr_is_on = True
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs) -> None:
        self.runtime.set_enabled(False)
        self._attr_is_on = False
        self.async_write_ha_state()
