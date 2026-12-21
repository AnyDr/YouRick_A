# Operator HUD — development handover

## Current checkpoint · 21 December 2026

- D02.A–C approved; D02.D planned visual screen set implemented in 0.1.11-dev. Owner supplied iPad screenshots for HUD-00–09. No operational qualification.
- [Screen index and current visual references](../docs/en/20_Operator_HUD.md).
- [Implementation contracts and environment evidence](../docs/Build_Development/01_Operator_HUD/ImplementationContracts.md).
- [Preview verification and detailed gaps](../docs/Build_Development/01_Operator_HUD/PreviewVerification.md). [Exact prior implementation handover](https://github.com/AnyDr/YouRick_A/blob/3fc5048a1d6f64240ce3ff8193d93010634ca192/web/Developing.md).
- [Detailed design and progress index](../docs/Build_Development/01_Operator_HUD/Developing.md).

## D02.D.02 — Data Registry foundation

- Canonical [registry](../contracts/data_registry.json), schema version 1 / registry revision 1: 15 Computing and Network Data IDs. Logical types: boolean, integer, float, string, enum and object. Unit null means dimensionless/unspecified. Initial periodic interval 1000 ms, freshness limit 3000 ms, provisional until measured.
- [Reader and validation](backend/app/data_registry.py): strict metadata, unique IDs/JSON keys, supported versions/policies, finite interoperable JSON values, explicit null, immutable metadata and no coercion. Integer values are limited to the exact browser JSON safe-integer range. Object validation checks JSON compatibility, not yet specific domain-object fields. PREVIEW_READ is metadata only, not a permission grant.
- Isolated [unit checks](tests/test_data_registry.py): 10 tests passed on the development executor (Python 3.12.16); target checks pending. From repo root: `PYTHONPATH=web/backend python -B -m unittest discover -s web/tests -p test_data_registry.py -v`.
- No runtime wiring, API or screen changes. Existing OS endpoints remain untouched; CPU utilization/cores and other value normalization will be connected in the LIVE integration block. Fan RPM is registered as integer; normalization must be explicit. No physical commands, TEST fixture, role/lease, SDH or new dependencies. Data Validity, Source and Freshness behavior are next, then TEST fixture and shared State Store. Update policies are metadata only at this stage.

## Next work

1. Complete D02.D data foundation blocks 03–09 in agreed order. Owner-deferred Viewer refinements and agreed direct media entry; visual regression, especially tray LIGHT/status overlap and scroll boundaries.
2. Session/role/lease, shared data validity and independent protective/critical event path.
3. Mission START/PAUSE/FINISH/context semantics; offline Turbine Catalogue and separate metadata/media sync design.
4. Actual subsystem data/commands, camera/video/storage and configuration registry integration. G1–G3 and physical tests remain open. No automatic replay or fake readiness.

## Update rule

Keep this handover current; record historical evidence in Git and Engineering History, screen-specific requirements in chapter 20. Build and target verification by owner. No runtime change in the registry foundation block.
