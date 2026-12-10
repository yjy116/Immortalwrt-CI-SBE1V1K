import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import unittest
import zlib
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts"))
FIXTURE = ROOT / "Tests/fixtures/sbe1v1k_upstream_platform.sh"
PLATFORM = Path("target/linux/qualcommbe/ipq95xx/base-files/lib/upgrade/platform.sh")
DIR = "sysupgrade-askey_sbe1v1k"
CONTROL = b"BOARD=askey_sbe1v1k\n"
FIT = struct.pack(">10I", 0xD00DFEED, 40, 0, 0, 0, 17, 16, 0, 0, 0)
SQUASHFS = bytearray(96)
SQUASHFS[:4] = b"hsqs"
struct.pack_into("<H", SQUASHFS, 28, 4)
struct.pack_into("<Q", SQUASHFS, 40, 96)
FILES = [("CONTROL", CONTROL), ("kernel", FIT), ("root", bytes(SQUASHFS))]
BUSYBOX = os.environ.get("SBE_TEST_BUSYBOX")
SHELL = [BUSYBOX, "ash"] if BUSYBOX else [shutil.which("sh") or "sh"]


def write_tar(path, files=FILES, fmt=tarfile.USTAR_FORMAT):
    with tarfile.open(path, "w", format=fmt) as image:
        directory = tarfile.TarInfo(DIR)
        directory.type = tarfile.DIRTYPE
        image.addfile(directory)
        for name, data in files:
            info = tarfile.TarInfo(f"{DIR}/{name}")
            if data is None:
                info.type = tarfile.SYMTYPE
                info.linkname = "other"
                image.addfile(info)
            else:
                info.size = len(data)
                image.addfile(info, io.BytesIO(data))


class StorageUpgradeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.tree = Path(self.tmp.name)
        self.platform = self.tree / PLATFORM
        self.platform.parent.mkdir(parents=True)
        shutil.copyfile(FIXTURE, self.platform)
        self.helper = self.platform.with_name("sbe1v1k.sh")
        self.record = self.tree / "ci-build/storage-integration.json"
        self.module_path = ROOT / "Scripts/integrate_storage.py"
        self.assertTrue(self.module_path.is_file(), "Missing storage integration")
        import integrate_storage
        self.integration = integrate_storage

    def test_integration_repeatable_and_fails_closed_on_drift(self):
        self.integration.integrate(self.tree)
        result = self.platform.read_bytes(), self.helper.read_bytes(), self.record.read_bytes()
        self.integration.integrate(self.tree)
        self.assertEqual(result, (self.platform.read_bytes(), self.helper.read_bytes(), self.record.read_bytes()))
        files = json.loads(self.record.read_text())["files"]
        self.assertEqual(files["lib/upgrade/platform.sh"], hashlib.sha256(result[0]).hexdigest())
        self.assertEqual(files["lib/upgrade/sbe1v1k.sh"], hashlib.sha256(result[1]).hexdigest())
        for drift in (FIXTURE.read_text().replace("arista,c-460", "arista,new-device"),
                      FIXTURE.read_text().replace("platform_do_upgrade()", "renamed_upgrade()"),
                      self.platform.read_text().replace("sbe1v1k_do_upgrade", "unsafe_upgrade")):
            with self.subTest(drift=drift):
                self.platform.write_bytes(drift.encode())
                with self.assertRaises(ValueError):
                    self.integration.integrate(self.tree)
                self.assertEqual(drift, self.platform.read_text())

    def test_bind_verified_files_to_sysupgrade_root_and_factory(self):
        self.integration.integrate(self.tree)
        (self.tree / "device-squashfs-factory.bin").write_bytes(b"hsqs")
        image = self.tree / "device-squashfs-sysupgrade.bin"
        write_tar(image)
        def extract(args, **kwargs):
            self.assertEqual(str(args[0]), "unsquashfs")
            self.assertEqual(args[1], "-cat")
            root = Path(args[2])
            if root.name != "device-squashfs-factory.bin":
                self.assertEqual(root.read_bytes(), FILES[-1][1])
            self.assertIn(args[3], ("lib/upgrade/platform.sh", "lib/upgrade/sbe1v1k.sh"))
            return subprocess.CompletedProcess(args, 0, (self.platform.parent / Path(args[3]).name).read_bytes())
        with patch.object(subprocess, "run", side_effect=extract) as invoked:
            receipt = self.integration.verify_storage(self.tree, self.record, Path("unsquashfs"))
            self.assertEqual(invoked.call_count, 4)
            self.assertEqual(receipt, {"schema": 1, "image": image.name,
                                       "image_sha256": hashlib.sha256(image.read_bytes()).hexdigest(),
                                       "files": json.loads(self.record.read_text())["files"]})
        def stale_sysupgrade(args, **kwargs):
            result = extract(args)
            if Path(args[2]).name != "device-squashfs-factory.bin":
                result.stdout = b"old platform or missing helper"
            return result
        with patch.object(subprocess, "run", side_effect=stale_sysupgrade):
            with self.assertRaises(ValueError):
                self.integration.verify_storage(self.tree, self.record, Path("unsquashfs"))
        with patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0, b"old file")):
            with self.assertRaises(ValueError):
                self.integration.verify_storage(self.tree, self.record, Path("unsquashfs"))
        self.record.write_text('{"schema": 1, "files": {}}')
        with self.assertRaises(ValueError):
            self.integration.verify_storage(self.tree, self.record, Path("unsquashfs"))

    def prepare_shell(self):
        self.integration.integrate(self.tree)
        # The fixture supplies sysfs and block-node presence. All tar and geometry
        # checks run in the production shell. The last possible write is recorded.
        fixture_helper = self.helper.read_text().replace("/sys/class/block", "sys")
        (self.tree / "helper.sh").write_bytes(fixture_helper.encode())
        shutil.copyfile(self.platform, self.tree / "platform.sh")
        (self.tree / "sys").mkdir()
        self.image = self.tree / "image.bin"
        write_tar(self.image)

    def partition(self, n, label, start, size, disk="mmcblk0"):
        directory = self.tree / f"sys/{disk}p{n}"
        directory.mkdir(exist_ok=True)
        for name, value in (("uevent", f"PARTNAME={label}"), ("size", size), ("start", start)):
            (directory / name).write_bytes(f"{value}\n".encode())

    def layout(self, large):
        self.partition(25, "0:HLOS", 81954, 14336)
        self.partition(26, "0:HLOS_1", 96290, 14336)
        parts = ([(27, "chainloader", 110626, 8192), (28, "kernel", 118818, 65536),
                  (29, "rootfs", 184354, 2097152), (30, "rootfs_data", 2281506, 13000000)] if large
                 else [(27, "rootfs", 110626, 249856), (29, "rootfs_data", 610338, 1048576),
                       (40, "rsvd_2", 5201954, 65536)])
        for part in parts:
            self.partition(*part)

    def invoke(self, hook, root="/dev/mmcblk0p27", board="askey,sbe1v1k", image="image.bin"):
        action = r'''
. ./platform.sh
. ./helper.sh
cmdline_get_var() { printf '%s\n' "$ROOT_ARG"; }
board_name() { echo "$BOARD"; }
sbe1v1k_block_node() { [ -d "sys/$1" ]; }
emmc_do_upgrade() {
    # Upstream passes its single tar path unquoted to emmc_upgrade_tar.
    set -- $1
    [ "$#" -eq 1 ] && [ "$1" = "$IMAGE_NAME" ] || return 1
    printf '%s|%s|%s|%s|%s|%s\n' "$CI_KERNPART" "$CI_ROOTPART" "$CI_DATAPART" "$EMMC_KERN_DEV" "$EMMC_ROOT_DEV" "$EMMC_DATA_DEV" >> writes
}
emmc_copy_config() { echo config >> writes; }
"$HOOK" "$IMAGE_NAME"
rc=$?
# Upstream do_stage2 ignores platform_do_upgrade return and still copies config.
if [ "$HOOK" = platform_do_upgrade ] && [ "$rc" != 0 ]; then platform_copy_config; fi
exit "$rc"
'''
        return subprocess.run(SHELL + ["-c", action], cwd=self.tree, text=True, capture_output=True,
                              env={**os.environ, "ROOT_ARG": root, "BOARD": board, "HOOK": hook, "IMAGE_NAME": image})

    def refused(self, root="/dev/mmcblk0p27"):
        for hook in ("platform_check_image", "platform_do_upgrade"):
            result = self.invoke(hook, root=root)
            self.assertNotEqual(result.returncode, 0, result.stderr)
            self.assertFalse((self.tree / "writes").exists())

    def test_route_mainline_large_and_preserve_arista(self):
        self.prepare_shell()
        self.layout(False)
        for large, root, kernel_label, kernel, fs, data in (
            (False, "/dev/mmcblk0p27", "0:HLOS", 25, 27, 29),
            (True, "PARTLABEL=rootfs", "kernel", 28, 29, 30),
        ):
            if large:
                shutil.rmtree(self.tree / "sys")
                (self.tree / "sys").mkdir()
                self.layout(True)
                write_tar(self.image, fmt=tarfile.GNU_FORMAT)
            check = self.invoke("platform_check_image", root)
            self.assertEqual(check.returncode, 0, check.stderr)
            self.assertFalse((self.tree / "writes").exists())
            run = self.invoke("platform_do_upgrade", root)
            self.assertEqual(run.returncode, 0, run.stderr)
            writes = self.tree / "writes"
            self.assertEqual(writes.read_text().strip(), f"{kernel_label}|rootfs|rootfs_data|/dev/mmcblk0p{kernel}|/dev/mmcblk0p{fs}|/dev/mmcblk0p{data}")
            writes.unlink()
        other = self.invoke("platform_do_upgrade", board="arista,c-460")
        self.assertEqual(other.returncode, 0, other.stderr)
        self.assertEqual((self.tree / "writes").read_text().strip(), "0:HLOS|rootfs|rootfs_data|||")

    def test_unknown_root_or_ambiguous_geometry_refused_before_writes(self):
        self.prepare_shell()
        self.layout(True)
        self.refused("/dev/mmcblk0p27")
        self.partition(29, "rootfs", 184355, 2097152)
        self.refused("PARTLABEL=rootfs")
        self.partition(29, "rootfs", 184354, 2097152)
        self.partition(1, "rootfs", 1, 20, disk="mmcblk1")
        self.refused("PARTLABEL=rootfs")
        self.partition(2, "kernel", 1, 20)
        self.refused("/dev/mmcblk0p29")

    def test_bad_members_or_layout_refused_before_writes(self):
        self.prepare_shell()
        self.layout(False)
        for files in (
            FILES + [FILES[-1]], FILES[:2], [FILES[1], FILES[0], FILES[2]],
            [("CONTROL", b"BOARD=other\n"), *FILES[1:]],
            [("CONTROL", CONTROL + b"SBE1V1K_LAYOUT=large\n"), *FILES[1:]],
            [FILES[0], ("kernel", None), FILES[2]],
            [FILES[0], ("kernel", b"bad!"), FILES[2]],
            [*FILES[:2], ("root", b"bad!")],
            [FILES[0], ("kernel", FIT[:4]), FILES[2]],
            [*FILES[:2], ("root", b"hsqs")],
            [FILES[0], ("kernel", FIT + bytes(7 * 1024**2 + 1 - len(FIT))), FILES[2]],
        ):
            with self.subTest(names=[n for n, _ in files]):
                write_tar(self.image, files)
                self.refused()
        write_tar(self.image)
        with self.image.open("r+b") as out:
            out.truncate(3200)
        self.refused()

    def test_validated_filename_reaches_upstream_with_whitespace_and_globs(self):
        self.prepare_shell()
        self.layout(False)
        self.image.rename(self.tree / "backup [1].bin")
        (self.tree / "backup 1.bin").write_bytes(b"wrong file")
        result = self.invoke("platform_do_upgrade", image="backup [1].bin")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.tree / "writes").exists())

    def test_rejects_noncanonical_octal_header_before_writes(self):
        self.prepare_shell()
        self.layout(False)
        with self.image.open("r+b") as image:
            header = bytearray(image.read(512))
            header[124] = 32
            header[148:156] = b" " * 8
            header[148:156] = f"{sum(header):06o}\0 ".encode()
            image.seek(0)
            image.write(header)
        self.refused()

    def test_accepts_control_without_trailing_newline_and_old_regular_type(self):
        self.prepare_shell()
        self.layout(False)
        write_tar(self.image, [("CONTROL", CONTROL.rstrip(b"\n")), *FILES[1:]])
        with self.image.open("r+b") as image:
            image.seek(1536)
            header = bytearray(image.read(512))
            header[156] = 0
            header[148:156] = b" " * 8
            header[148:156] = f"{sum(header):06o}\0 ".encode()
            image.seek(1536)
            image.write(header)
        result = self.invoke("platform_check_image")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_rejects_bad_tar_version_even_with_recalculated_checksum(self):
        self.prepare_shell()
        self.layout(False)
        with self.image.open("r+b") as image:
            header = bytearray(image.read(512))
            header[263:265] = b"99"
            header[148:156] = b" " * 8
            header[148:156] = f"{sum(header):06o}\0 ".encode()
            image.seek(0)
            image.write(header)
        self.refused()

    def test_check_all_trailer_bounds_before_invoking_fwtool(self):
        self.prepare_shell()
        action = """
. ./helper.sh
fwtool() { echo "$2" >> calls; }
sbe1v1k_tail image.bin 0 "$(wc -c < image.bin)"
"""
        calls = self.tree / "calls"
        for name, chunks, accepted in (
            ("minimal metadata", [(1, bytes(8))], True),
            ("maximum metadata and signature", [(1, bytes(8 + 30 * 1024)), (0, bytes(1024))], True),
            ("zero-length signature", [(0, b"")], True),
            ("short metadata behind signature", [(1, bytes(7)), (0, b"signature")], False),
            ("oversized metadata", [(1, bytes(8 + 30 * 1024 + 1))], False),
            ("oversized signature", [(0, bytes(1025))], False),
            ("wrong metadata version", [(1, b"\x01" + bytes(7))], False),
            ("wrong trailer order", [(0, b"signature"), (1, bytes(8))], False),
            ("duplicate metadata", [(1, bytes(8)), (1, bytes(8))], False),
        ):
            with self.subTest(case=name):
                data = bytes(1024)
                for kind, payload in chunks:
                    data += payload
                    data += struct.pack(">4sIB3xI", b"FWx0", zlib.crc32(data) ^ 0xffffffff,
                                        kind, 16 + len(payload))
                self.image.write_bytes(data)
                calls.unlink(missing_ok=True)
                result = subprocess.run(SHELL + ["-c", action], cwd=self.tree, capture_output=True)
                self.assertEqual(result.returncode == 0, accepted, result.stderr)
                self.assertEqual(calls.exists(), accepted)
                if accepted:
                    self.assertCountEqual(calls.read_text().splitlines(),
                                          ["-i" if kind else "-s" for kind, _ in chunks])
