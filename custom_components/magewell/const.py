"""Constants for the Magewell Pro Convert integration."""

DOMAIN = "magewell"

DEFAULT_USERNAME = "Admin"
DEFAULT_SCAN_INTERVAL = 30
MIN_SCAN_INTERVAL = 10
MAX_SCAN_INTERVAL = 300

CONF_SCAN_INTERVAL = "scan_interval"

PLATFORMS = ["sensor", "binary_sensor", "select", "switch", "button"]
