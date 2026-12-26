"""Diagnostic sensors for the thermal controller."""

from homeassistant.components.sensor import SensorEntity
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
    entities = [ControllerStatusSensor(runtime, entry)]
    for index, room in enumerate(runtime.settings["rooms"]):
        entities.append(RoomTargetSensor(runtime, entry, index, room))
        entities.append(RoomDemandSensor(runtime, entry, index, room))
        entities.append(RadiatorEstimateSensor(runtime, entry, index, room))
    async_add_entities(entities)


class ControllerStatusSensor(SensorEntity):
    _attr_should_poll = True

    def __init__(self, runtime, entry):
        self.runtime = runtime
        self._attr_unique_id = f"{entry.entry_id}_status"
        self._attr_name = "Apartment thermal controller status"

    @property
    def native_value(self):
        return self.runtime.status


class RoomTargetSensor(SensorEntity):
    _attr_should_poll = True
    _attr_native_unit_of_measurement = "°C"

    def __init__(self, runtime, entry, index, room):
        self.runtime = runtime
        self.index = index
        self._attr_unique_id = f"{entry.entry_id}_target_sensor_{index}"
        self._attr_name = f"{room['name']} target temperature"

    @property
    def native_value(self):
        return self.runtime.target[self.index]


class RoomDemandSensor(SensorEntity):
    _attr_should_poll = True
    _attr_native_unit_of_measurement = "%"

    def __init__(self, runtime, entry, index, room):
        self.runtime = runtime
        self.index = index
        self._attr_unique_id = f"{entry.entry_id}_demand_{index}"
        self._attr_name = f"{room['name']} demand"

    @property
    def native_value(self):
        return self.runtime.desired_valves[self.index]


class RadiatorEstimateSensor(SensorEntity):
    _attr_should_poll = True
    _attr_native_unit_of_measurement = "°C"

    def __init__(self, runtime, entry, index, room):
        self.runtime = runtime
        self.index = index
        self._attr_unique_id = f"{entry.entry_id}_radiator_estimate_{index}"
        self._attr_name = f"{room['name']} radiator estimate"

    @property
    def native_value(self):
        return self.runtime.estimated[len(self.runtime.target) + self.index]
