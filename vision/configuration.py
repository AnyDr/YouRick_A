"""First registered operational parameter; Vision is its application owner."""
from libraries.configuration import SelectionDefinition, SelectionStore
from vision.capture_profiles import DEFAULT_OPERATIONAL_PRESET, OPERATIONAL_PRESETS

CAPTURE_PRESET = SelectionDefinition(
    config_id="vision.capture.preset",
    domain="OPERATIONAL",
    owner="vision",
    values=tuple(entry.key for entry in OPERATIONAL_PRESETS),
    default=DEFAULT_OPERATIONAL_PRESET,
    roles=("INSPECTOR", "DEVELOPER"),
    apply_class="IDLE_ONLY",
)


def capture_selection(directory):
    """Runtime composition supplies the dedicated NVMe state directory."""
    return SelectionStore(directory, CAPTURE_PRESET)
