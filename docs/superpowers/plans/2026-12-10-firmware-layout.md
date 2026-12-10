# SBE1V1K Firmware Layout Implementation Plan

> **For agentic workers:** Use superpowers:subagent-driven-development or superpowers:executing-plans to implement and verify this plan.

**Goal:** Reject incompatible images before destructive writes while keeping all configured plugins.

**Architecture:** A device-only runtime helper detects the actual eMMC layout. A separate Python validator reports compatible layouts for produced sysupgrade images. CI and releases consume that report.

**Tech Stack:** Python standard library, POSIX shell, existing GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-12-10-firmware-layout-design.md`

## Global Constraints

- Do not remove or disable plugins or dependencies.
- Do not mutate a real device, its partitions, bootloader, or environment.
- Mainline kernel/rootfs limits are 7/122 MiB; large limits are 32/1024 MiB, with 1 GiB total HTTP upload cap.
- Fail closed on unknown layouts, source integration drift, malformed tar, or unsupported board.
- Preserve hardware DTS and all unrelated boards.

## Review Focus

- Large upgrade accidentally writing the still-present 0:HLOS partition.
- Missing or duplicate tar entries, bad CONTROL, truncated payloads, or size exceeding one member despite acceptable total.
- Incorrect detection from labels alone or masked command failures before destructive operations.
- Release republishing older artifacts without a compatibility report.
- Package list changes or claims of unperformed hardware/build validation.

## Task 1 Runtime upgrade guard

Files: `files/lib/upgrade/sbe1v1k.sh`, `Scripts/integrate_storage.py`, `Tests/test_storage_upgrade.py` and test fixtures.

- [x] Write and run failing tests for exact mainline/large routing, unknown geometry and oversized/malformed tar refusal before write, preserved Arista behavior, and integration drift/idempotency.
- [x] Implement a separate helper and `integrate_storage.integrate(source: Path)` for the upstream platform file. Keep dependencies available in sysupgrade ramfs.
- [x] Run targeted tests and report the callable shell interface to integration owner.

## Task 2 Built-image compatibility validator

Files: `Scripts/firmware_layout.py`, `Tests/test_firmware_layout.py`.

- [x] Write and run failing tests for image structure, BOARD, member type/order/duplicates/truncation, FIT and SquashFS magic, individual limits and 1 GiB total cap.
- [x] Implement `inspect_sysupgrade(path: Path) -> dict`, raising ValueError if malformed or compatible with no supported profile. Return schema_version, image, device, kernel_bytes, rootfs_bytes, image_bytes, compatible_layouts and per-layout limits/reasons.
- [x] Run tests and inspect the user's existing tar to show mainline refused and large capacity accepted, without implying runtime compatibility for old images.

## Task 3 Pipeline and release integration

Files: workflow WRT-CORE, collect_artifacts, release_notes, pipeline/release tests, README and docs/DEVICE.

- [x] Add tests for compatibility-report collection, early storage integration before configure/build/cache, new release warning and legacy-report behavior.
- [x] Wire storage integration, call validator during verification, copy report into artifacts/build records, show compatible layouts prominently in notes.
- [x] Document the migration requirement and existing firmware limitations without instructing automatic repartition.
- [x] Run the Windows suite and shell syntax checks; complete independent review. Windows: 167 tests, 3 baseline Bash-discovery errors and 5 platform skips. New tests passed.
- [ ] Publish the reviewable branch/PR and verify the complete Linux CHECK workflow.

Runtime protection covers exact layout, archive framing, basic payload headers and capacity. Host CI additionally checks the FIT default kernel and embedded-image hashes. No package selection, firmware build, device write or migration was performed during implementation.
