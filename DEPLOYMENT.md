# YORIK-A — Unified deployment

## Purpose and boundary

Use `deployment/install.py` for ordinary updates of the installed Pi runtime.
One installer owns the release lifecycle; the subsystem owns its implementation
and qualification. A release supplies **which artifacts** changed, not another
installer or a new sequence of shell commands.

The first version targets the currently commissioned Registry 11 system. It
reuses existing release primitives and the proven coordinated systemd owner
lifecycle instead of introducing a deployment daemon, service, package manager,
dependency DSL or UI. Historical installers and immutable release archives remain
available as evidence, not as the normal update workflow.

## Supported scope

- Existing native Motion, SCH, SDH, SSM, System Monitor and Robot Logic executables.
- Existing Core/SCH runtime modules, Vision, Storage, shared libraries and Logger
  modules; select a source path once to update its existing installed copies.
- Existing generated Python Protobuf bindings and Web backend/frontend trees.
- The existing coordinated core owner cohort is stopped and started in its
  established order. Logger is included only when a selected artifact belongs to
  it; its ledger is retained. Outside owners, data, CAN and unit configuration
  must not change. The retained Logger must be active with a live PID; the
  network boot and operator isolation oneshots must be active with PID 0 after
  completion (`RemainAfterExit=yes`). Unit layout and retained bytes remain checked.
- Peripheral readiness is relative to verified, frozen CAM01 evidence, not
  forced physical presence of every implemented device. Storage retains the
  existing strict READY/capacity checks. Active Vision with a fresh, valid
  `UNAVAILABLE / DEVICE_NOT_FOUND` observation (device not owned, preview
  stopped, capture not ready) is an admissible initial baseline. A READY
  camera must remain READY; a baseline missing device may stay missing or
  recover to READY after the exchange. Unknown/stale evidence, other faults,
  inactive owners and generation mismatches still refuse readiness. Staging
  reports `camera_before`; if that state changes before apply, cancel and
  restage the existing qualified artifacts. Older archived releases retain
  their implicit strict READY requirement. This is not capture qualification
  or a new permission to use unavailable hardware.

The fixed artifact catalog in the installer is the single permitted mapping.
Do not add arbitrary paths, command hooks or new deployment profiles. Add a
mapping only when real implementation requires it and review the corresponding
owner/consumer and tests. New destinations, fresh commissioning, systemd/OS/CAN/
network changes, Registry revision or persistent-data migration are separately
approved changes; do not pretend they are ordinary artifact replacement.

## Release sequence

1. **Build and qualify** as the normal user. Use the affected subsystem's
   existing build and risk-based tests. Keep `source-head`, selected outputs
   and `qualification.log` in the build directory (last line: the agreed
   successful qualification marker). No installed mutation.
2. **Describe** the release with an ID, selected artifact keys and the actual
   evidence. The generated JSON contains the source commit, hashes and marker;
   it is not a script and contains no destinations or executable commands.
   The current B6 descriptor imports its existing full, immutable build receipt.
3. **Stage** with sudo. Verify source/qualification, installed parent and
   retained files, independently regenerate bindings, check unit layout,
   authority, CAN configuration and ledger. Freeze old/new bytes and hashes in
   a root-owned archive; return the exact scope and inventory approval hash.
   No live service stop or installed exchange.
4. **Apply**, only with the approved inventory hash and a secured bench.
   Recheck baseline and owner generations; fence admission/restarts, stop
   owners in order, require explicit retirement where applicable, replace files
   and trees locally and atomically while consumers are stopped, start in
   dependency order, verify readiness, fresh ownership, receipts and retained
   files. Remove maintenance gates only after success.
5. **Status / rollback**. A failed operation stays fenced where possible, with
   explicit failure reported; it does not automatically retry, enable Motion or
   run rollback. Investigate and approve rollback using the same frozen old
   artifacts and owner lifecycle. If even fencing/retirement fails, stop and
   resolve that failure before considering recovery. A staged but unapplied
   release can be cancelled. Physical/functional acceptance is separate.

The archive and current pointer live under `/var/lib/yorik-releases/`. The
first transaction validates the already APPLIED KISS archive as its parent,
then each transaction relies on the last unified manifest. No historical archive
is rewritten. Preserve receipts; no automatic deletion/cleanup policy is added.
Do not move HEAD, manually exchange artifacts or run historical release scripts
while a transaction is outstanding. Rollback uses the same checkout and current
transaction; it is not an arbitrary historical downgrade.

## Commands

From the repository on the Pi, use the normal-user checkout and existing build
procedure. Example (a qualified Motion-only binary update, not a build command):

```bash
python3 -B deployment/install.py describe \
  --build "$BUILD" --id motion-fix-01 --artifacts motion \
  --marker '=== QUALIFICATION COMPLETE ===' > "$BUILD/release.json"
sudo /usr/bin/python3 -I -B deployment/install.py stage \
  --build "$BUILD" --manifest "$BUILD/release.json"
```

Choose artifact keys from the catalog; use `web` for the two Web trees and
`binding/NAME` for an affected existing generated binding. The selected scope
must cover all changed consumers, not merely files that happen to compile.
Qualification receipts are owner-supplied evidence, not CI attestations.

After reviewing stage output and securing the bench, substitute the actual
approval hash for `$APPROVAL`:

```bash
sudo /usr/bin/python3 -I -B deployment/install.py apply \
  --approved-inventory "$APPROVAL" --bench-secured
sudo /usr/bin/python3 -I -B deployment/install.py status
```

If explicitly approved after investigation:

```bash
sudo /usr/bin/python3 -I -B deployment/install.py rollback \
  --approved-inventory "$APPROVAL" --bench-secured
# For an unapplied stage only:
sudo /usr/bin/python3 -I -B deployment/install.py cancel \
  --approved-inventory "$APPROVAL"
```

## Current qualification

B6 is the first planned live use, with the owner-qualified isolated build
identified by `deployment/release_manifest.json`. Use that descriptor as-is
with the actual build directory, not the example `describe` command.
Source-level installer tests: `python3 -B -m unittest discover -s tests -p test_installer.py`.
Owner reported B6 target staging and apply/readiness successful (YORIK_RELEASE_READY,
actuation_qualified: false). Rollback and physical acceptance remain unperformed.
For subsequent changes, generate a fresh descriptor from the qualified new build;
never reuse the B6 descriptor. The existing motion authority and physical bench procedures remain
mandatory. Future release profiles must earn target qualification proportional
to their changes. Do not equate installer READY with physical motion PASS.
