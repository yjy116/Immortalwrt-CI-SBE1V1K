"""Resolve OpenWrt's renamed tool and exercise real SquashFS extraction on CI."""
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts"))
import collect_artifacts
from integrate_storage import verify_storage


class UnsquashfsSelectionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.source = Path(self.temp.name)
        self.host = self.source / "staging_dir/host/bin"
        self.host.mkdir(parents=True)
        self.system = self.source / "system-unsquashfs"
        self.system.touch()

    def select(self, help_for):
        def help_output(command, **kwargs):
            self.assertEqual(command[1:], ["-help"])
            output = help_for.get(Path(command[0]), b"old tool without cat support")
            if isinstance(output, Exception):
                raise output
            return subprocess.CompletedProcess(command, 0, output)
        with patch("collect_artifacts.shutil.which", return_value=str(self.system)), patch(
                "collect_artifacts.subprocess.run", side_effect=help_output):
            return collect_artifacts.find_unsquashfs(self.source)

    def test_prefers_upstream_renamed_compatible_tool(self):
        renamed = self.host / "unsquashfs4"
        renamed.touch()
        (self.host / "unsquashfs").touch()
        self.assertEqual(self.select({renamed: b"\t-cat\tcat files to stdout\n"}), renamed)

    def test_missing_build_tool_uses_system_package(self):
        self.assertEqual(self.select({self.system: b"-cat cat files\n"}), self.system)

    def test_unsupported_or_unexecutable_build_tools_use_system(self):
        renamed = self.host / "unsquashfs4"
        legacy = self.host / "unsquashfs"
        renamed.touch()
        legacy.touch()
        self.assertEqual(self.select({renamed: b"-catastrophe is not cat support\n",
            legacy: OSError("not executable"),
            self.system: b"-cat cat files\n"}), self.system)

    def test_compatible_legacy_build_tool_is_supported(self):
        legacy = self.host / "unsquashfs"
        legacy.touch()
        self.assertEqual(self.select({legacy: b"-cat cat files\n"}), legacy)

    def test_missing_capability_fails_closed(self):
        with self.assertRaisesRegex(RuntimeError, "squashfs-tools"):
            self.select({})


@unittest.skipIf(os.name == "nt", "Real SquashFS tools run in the Ubuntu CHECK job")
class RealSquashfsVerificationTests(unittest.TestCase):
    def test_xz_factory_and_sysupgrade_are_read_and_tampering_is_rejected(self):
        mksquashfs = shutil.which("mksquashfs")
        self.assertIsNotNone(mksquashfs, "Install squashfs-tools; this test must run on Linux")
        with tempfile.TemporaryDirectory() as temporary:
            tree = Path(temporary)
            source = tree / "source"
            rootfs = tree / "rootfs"
            target = tree / "target"
            target.mkdir()
            files = {name: (ROOT / path).read_bytes() for name, path in (
                ("lib/upgrade/sbe1v1k.sh", "files/lib/upgrade/sbe1v1k.sh"),
                ("lib/upgrade/platform.sh", "Tests/fixtures/sbe1v1k_upstream_platform.sh"))}
            for name, content in files.items():
                path = rootfs / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(content)
            hashes = {name: hashlib.sha256(content).hexdigest() for name, content in files.items()}
            record = tree / "storage-integration.json"
            record.write_text(json.dumps({"schema": 1, "files": hashes}))
            factory = target / "device-squashfs-factory.bin"
            def squash(destination):
                subprocess.run([mksquashfs, str(rootfs), str(destination), "-comp", "xz",
                                "-noappend", "-processors", "1", "-no-progress"],
                               check=True, capture_output=True, timeout=15)
            squash(factory)
            image = target / "device-squashfs-sysupgrade.bin"
            def upgrade(root):
                with tarfile.open(image, "w", format=tarfile.USTAR_FORMAT) as archive:
                    member = tarfile.TarInfo("sysupgrade-askey_sbe1v1k/root")
                    content = root.read_bytes()
                    member.size = len(content)
                    archive.addfile(member, io.BytesIO(content))
            upgrade(factory)
            tool = collect_artifacts.find_unsquashfs(source)
            receipt = verify_storage(target, record, tool)
            self.assertEqual(receipt["files"], hashes)
            self.assertEqual(receipt["image_sha256"], hashlib.sha256(image.read_bytes()).hexdigest())
            (rootfs / "lib/upgrade/sbe1v1k.sh").write_bytes(b"unprotected upgrade\n")
            changed = tree / "changed.squashfs"
            squash(changed)
            upgrade(changed)
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                verify_storage(target, record, tool)


if __name__ == "__main__":
    unittest.main()
