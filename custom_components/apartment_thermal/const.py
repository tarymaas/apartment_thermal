"""Constants for the apartment thermal controller."""

DOMAIN = "apartment_thermal"
PLATFORMS = ["select", "sensor", "switch"]
PRESETS = ("home", "eco", "away", "sleep", "comfort")
DEFAULT_TARGETS = (21.0, 19.0, 17.0, 18.0, 22.0)
MAX_ROOMS = 8
