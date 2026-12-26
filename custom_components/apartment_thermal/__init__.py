"""Home Assistant setup for the apartment thermal controller."""

from __future__ import annotations

import logging
import time

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.event import async_track_time_interval

from .const import DOMAIN, PLATFORMS
from .furnace_policy import decide
from .rounding import rounded_percent
from .settings import validate_settings
from .thermal import build_design

_LOGGER = logging.getLogger(__name__)


class ThermalRuntime:
    """One sample-period runtime shared by all integration entities."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.settings = dict(entry.data)
        validate_settings(self.settings)
        self.design = build_design(self.settings)
        rooms = self.settings["rooms"]
        self.target = [preset["targets"] for preset in self.settings["presets"]][0][:]
        self.estimated = self.target[:] + self.target[:]
        self.enabled = False
        self.status = "disabled"
        self.health = True
        self.desired_valves = [0.0] * len(rooms)
        self.observed_valves = [0.0] * len(rooms)
        self.observed_furnace = "off"
        self.furnace_started = None
        self.last_started = None
        self.last_stopped = None
        self.listeners = []

    def set_enabled(self, enabled: bool) -> None:
        self.enabled = enabled
        if not enabled:
            self.status = "disabled"

    def set_preset(self, preset_index: int) -> None:
        if 0 <= preset_index < len(self.settings["presets"]):
            self.target = list(self.settings["presets"][preset_index]["targets"])

    def set_target(self, index: int, target: float) -> None:
        if 0 <= index < len(self.target):
            self.target[index] = target

    async def async_start(self) -> None:
        import datetime

        self.listeners.append(
            async_track_time_interval(
                self.hass,
                self.async_sample,
                datetime.timedelta(seconds=self.settings["sample_seconds"]),
            )
        )

    async def async_stop(self) -> None:
        for unsub in self.listeners:
            unsub()
        self.listeners.clear()

    def _float_state(self, entity_id: str) -> float | None:
        state = self.hass.states.get(entity_id)
        if state is None or state.state in ("unknown", "unavailable"):
            return None
        try:
            return float(state.state)
        except (TypeError, ValueError):
            return None

    def _furnace_state(self) -> str | None:
        state = self.hass.states.get(self.settings["furnace"])
        return None if state is None else state.state.lower()

    def _elapsed_on_off(self, now: float) -> tuple[float, float]:
        if self.observed_furnace == "on":
            start = self.furnace_started if self.furnace_started is not None else now
            return now - start, 0.0
        if self.last_stopped is None:
            return 0.0, 0.0
        return 0.0, now - self.last_stopped

    async def async_sample(self, _now) -> None:
        rooms = self.settings["rooms"]
        measured = [self._float_state(room["sensor"]) for room in rooms]
        outside = self._float_state(self.settings["outside"])
        self.observed_furnace = self._furnace_state()
        now = time.monotonic()

        if outside is None or any(value is None for value in measured):
            self.health = False
            self.status = "fault"
            await self.hass.services.async_call(
                "switch", "turn_off",
                {"entity_id": self.settings["furnace"]},
                blocking=False,
            )
            self.desired_valves = [0.0] * len(rooms)
            return

        if not self.enabled:
            self.health = True
            self.status = "disabled"
            self.desired_valves = [0.0] * len(rooms)
            return

        import numpy as np

        target = np.asarray(self.target, dtype=float)
        outside_value = float(outside)
        measured_array = np.asarray(measured, dtype=float)

        if not hasattr(self, "first_sample"):
            self.estimated = list(target) + list(target + self.design.radiator_resistance *
                                                np.asarray([0.0] * len(rooms)))
            self.first_sample = True

        applied = np.asarray(self.observed_valves, dtype=float) / 100.0
        if self.observed_furnace != "on":
            applied = np.zeros(len(rooms))
        estimated_array = np.asarray(self.estimated, dtype=float)
        predicted = self.design.advance(
            estimated_array,
            applied,
            outside_value,
            measured_array,
        )
        self.estimated = [float(value) for value in predicted]

        heating = self.design.control(predicted, target, outside_value)
        heating = np.clip(heating, 0.0, 1.0)
        desired = [rounded_percent(float(value * 100.0),
                                   self.settings["rounding_increment"])
                   for value in heating]
        self.desired_valves = desired

        observed = []
        for room in rooms:
            value = self._float_state(room["valve"])
            observed.append(value)
        if any(value is None for value in observed):
            self.health = False
            self.observed_valves = [0.0] * len(rooms)
        else:
            self.health = True
            self.observed_valves = [float(value) for value in observed]

        elapsed_on, elapsed_off = self._elapsed_on_off(now)
        elapsed = elapsed_on if self.observed_furnace == "on" else elapsed_off
        decision = decide(
            enabled=self.enabled,
            healthy=self.health,
            observed_furnace=self.observed_furnace,
            elapsed_seconds=elapsed,
            desired_valves=desired,
            observed_valves=self.observed_valves,
            threshold=self.settings["threshold"],
            min_on=float(self.settings["min_on_seconds"]),
            max_on=float(self.settings["max_on_seconds"]),
            min_off=float(self.settings["min_off_seconds"]),
            reduce_actuation=self.settings["reduce_valve_actuation"],
        )
        self.status = decision.status

        if decision.valves is not None:
            for room, valve in zip(rooms, decision.valves, strict=True):
                await self.hass.services.async_call(
                    "number", "set_value",
                    {"entity_id": room["valve"], "value": valve},
                    blocking=False,
                )
        if decision.furnace is not None:
            if decision.furnace == "on":
                await self.hass.services.async_call(
                    "switch", "turn_on",
                    {"entity_id": self.settings["furnace"]},
                    blocking=False,
                )
                self.furnace_started = now
                self.last_started = now
            else:
                await self.hass.services.async_call(
                    "switch", "turn_off",
                    {"entity_id": self.settings["furnace"]},
                    blocking=False,
                )
                self.last_stopped = now
                self.furnace_started = None


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up the integration from a config entry."""
    runtime = ThermalRuntime(hass, entry)
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = runtime
    await runtime.async_start()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(async_reload_entry))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        runtime = hass.data[DOMAIN].pop(entry.entry_id)
        await runtime.async_stop()
    return unload_ok


async def async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)
