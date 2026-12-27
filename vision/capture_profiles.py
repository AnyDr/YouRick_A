"""Immutable camera recipes; catalogue membership is not execution authority."""

from dataclasses import dataclass, replace

from vision.provider import CaptureProfile

# Bench observations only, not qualified production illumination settings.
# Never change an existing ID/revision: it is part of durable request identity.
L09 = CaptureProfile("L09_BENCH", 1, (4608, 2592), 50000,
                     1.1228070259094238, (2.30, 1.35))
L09B = CaptureProfile("L09B_BENCH", 1, (4608, 2592), 50000,
                      1.1228070259094238, (2.72, 1.10))

# Separate identity: actual diagnostic exposure uses the already measured
# L09 settings, without qualifying a production lighting/camera preset.
L09_DIAGNOSTIC = CaptureProfile("L09_DIAGNOSTIC", 1, (4608, 2592), 50000,
                                1.1228070259094238, (2.30, 1.35))

_BENCH_PROFILES = (L09, L09B)


def select_bench_profile(enabled: bool, selection: str | None = None) -> CaptureProfile | None:
    """Resolve once at startup, using an exact ID@revision; default is legacy L09."""
    if not enabled:
        if selection is not None:
            raise ValueError("--bench-profile requires --bench-capture")
        return None
    if selection is None:
        return L09
    for profile in _BENCH_PROFILES:
        if selection == f"{profile.preset_id}@{profile.revision}":
            return profile
    raise ValueError("unsupported bench capture profile or revision")


# Permanent recipe identities, separate from historical BENCH and R03.C
# diagnostic receipts. Parameters come from CAM01_Bench_Test_Report L05/L09/L09B.
# These names describe purpose, not measured speed or defect-resolution gains.
L05_AUTO = replace(L09, preset_id="L05_AUTO", colour_gains=None)
L09_FAST = replace(L09, preset_id="L09_FAST")
L09B_QUALITY = replace(L09B, preset_id="L09B_QUALITY")


@dataclass(frozen=True)
class OperationalPreset:
    profile: CaptureProfile
    label: str
    reference: str
    purpose: str

    @property
    def key(self):
        return f"{self.profile.preset_id}@{self.profile.revision}"


OPERATIONAL_PRESETS = (
    OperationalPreset(L05_AUTO, "Auto · Automatic WB", "L05",
                      "Automatic white balance; fixed exposure and gain."),
    OperationalPreset(L09_FAST, "Fast · 4500 K", "L09",
                      "Direct single-frame JPEG reference; avoid extra enhancement."),
    OperationalPreset(L09B_QUALITY, "Quality · 6500 K", "L09B",
                      "RAW processing reference; preserve original and derivative provenance."),
)
DEFAULT_OPERATIONAL_PRESET = OPERATIONAL_PRESETS[1].key


def operational_preset(selection: str) -> OperationalPreset:
    """Resolve only a registered immutable operational identity; never a BENCH alias."""
    for entry in OPERATIONAL_PRESETS:
        if selection == entry.key:
            return entry
    raise ValueError("unsupported operational capture preset or revision")
