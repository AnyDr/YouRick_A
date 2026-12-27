"""Versioned, isolated BENCH profiles; no runtime or hardware authority."""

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
