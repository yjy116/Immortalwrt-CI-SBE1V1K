# SBE1V1K firmware layout compatibility

The user's current recovery reports the factory-compatible 43-partition layout: kernel `0:HLOS` has 7 MiB and `rootfs` 122 MiB. Their 2026-12-10 sysupgrade contains an 8,111,796-byte FIT kernel and 217,710,592-byte SquashFS root, exceeding both limits. The source CI checks hashes/packages but not these capacities; upstream runtime upgrades always select `0:HLOS`, including after a large-layout migration.

## Intent and constraints

- Preserve every configured plugin and dependency. The user requires an occupancy list and their explicit choice before any removal.
- Support the recovery project's mainline (7/122 MiB) and large (32/1024 MiB) layouts without changing DTS, calibration, bootloader, GPT, or running devices automatically.
- Recognize layouts by actual labels and geometry, reject unknown layouts and oversized or malformed sysupgrade images before writes, and select `kernel` only on large.
- Validate built tar members and publish a machine-readable compatibility report plus human-readable required layout. An image with no compatible layout must fail CI.
- Do not claim actual hardware boot or full firmware compilation merely from unit tests.

## Approaches

Reducing packages could fit mainline but changes requested functionality and still requires addressing kernel size; no packages will be removed. Merely increasing upload limits cannot fit partitions. The selected implementation adds runtime layout detection and build-time compatibility reporting, retaining all packages and enabling deliberate use with a correctly migrated large layout. Migration remains a separate user decision requiring backups.

## Components

1. A dedicated SBE1V1K shell upgrade helper with read-only layout/image preflight. Integrate into the exact upstream Askey branches; preserve Arista and unrelated boards. Guard both platform_check_image and the actual upgrade entry.
2. Python tar validation/reporting during artifact collection; accept matching BOARD, unique CONTROL/kernel/root, FIT/SquashFS magic, and compute member limits plus total recovery cap. No archive extraction to filesystem.
3. Release notes surface report findings next to download instructions; legacy artifacts explicitly lack validation. Documentation explains factory rootfs and initramfs are not HTTP system upgrade inputs.

## Validation

Synthetic real tar files cover missing/duplicate/wrong-board/nonregular/truncated/oversize payloads and exact boundaries. Shell tests use fixture sysfs/block metadata and stub only destructive commands to prove refusal causes zero writes and routing selects the correct real helper. Integration tests exercise fail-closed patching/idempotency on upstream fixtures. Check the user's actual tar locally, run full repository tests, then review the diff independently. No device is flashed as part of these checks.
