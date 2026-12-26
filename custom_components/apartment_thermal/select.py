"""Preset and target selector entities."""

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    runtime = hass.data[DOMAIN][entry.entry_id]
    entities = [PresetSelect(runtime, entry)]
    for index, room in enumerate(runtime.settings["rooms"]):
        entities.append(RoomTargetSelect(runtime, entry, index, room))
    async_add_entities(entities)


class PresetSelect(SelectEntity):
    _attr_should_poll = True

    def __init__(self, runtime, entry):
        self.runtime = runtime
        self._attr_unique_id = f"{entry.entry_id}_preset"
        self._attr_name = "Apartment thermal preset"
        self._attr_options = [preset["name"] for preset in runtime.settings["presets"]]
        self._attr_current_option = self._attr_options[0]

    async def async_select_option(self, option: str) -> None:
        index = self._attr_options.index(option)
        self.runtime.set_preset(index)
        self._attr_current_option = option
        self.async_write_ha_state()


class RoomTargetSelect(SelectEntity):
    _attr_should_poll = True

    def __init__(self, runtime, entry, index, room):
        self.runtime = runtime
        self.index = index
        self._attr_unique_id = f"{entry.entry_id}_target_{index}"
        self._attr_name = f"{room['name']} target"
        values = sorted({float(preset["targets"][index])
                         for preset in runtime.settings["presets"]})
        if not values:
            values = [20.0]
        self._attr_options = [str(value) for value in values]
        self._attr_current_option = str(runtime.target[index])

    async def async_select_option(self, option: str) -> None:
        self.runtime.set_target(self.index, float(option))
        self._attr_current_option = option
        self.async_write_ha_state()
