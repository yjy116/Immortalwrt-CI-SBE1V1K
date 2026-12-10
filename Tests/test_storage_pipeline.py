"""Keep real image layout evidence attached to build and release outputs."""
from argparse import Namespace
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'Scripts'))
from collect_artifacts import DEVICE, IMAGE_SUFFIXES, REQUIRED_PACKAGES, collect, verify_images
from release_notes import render_notes
from test_firmware_layout import make_valid_sysupgrade


def image_tar(path, kernel_bytes=512, root_bytes=96):
    return make_valid_sysupgrade(path, kernel_size=kernel_bytes, rootfs_size=root_bytes)


class StoragePipelineTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.target = Path(self.temporary.name)
        self.images = []
        for suffix in IMAGE_SUFFIXES:
            path = self.target / ('immortalwrt-qualcommbe-ipq95xx-askey_sbe1v1k' + suffix)
            if 'sysupgrade' in suffix:
                image_tar(path, kernel_bytes=8 * 1024 * 1024)
                self.sysupgrade = path
            else:
                path.write_bytes(b'non-upgrade fixture')
            self.images.append({'name': path.name, 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()})
        self.profile()
        packages = REQUIRED_PACKAGES | {'kernel', 'luci-app-homeproxy'}
        (self.target / 'firmware.manifest').write_text('\n'.join(f'{name} - 1' for name in packages))

    def profile(self):
        (self.target / 'profiles.json').write_text(json.dumps({'profiles': {DEVICE: {'images': self.images}}}))

    def test_collect_verification_reports_large_only_for_oversized_mainline_kernel(self):
        report = verify_images(self.target, 'no')
        self.assertIsInstance(report, dict)
        self.assertEqual(report['compatible_layouts'], ['large'])
        self.assertEqual(report['kernel_bytes'], 8 * 1024 * 1024)
        self.assertTrue(report['layouts']['mainline']['reasons'])

    def test_valid_hash_does_not_make_malformed_sysupgrade_acceptable(self):
        self.sysupgrade.write_bytes(b'not a tar')
        for image in self.images:
            if image['name'] == self.sysupgrade.name:
                image['sha256'] = hashlib.sha256(self.sysupgrade.read_bytes()).hexdigest()
        self.profile()
        with self.assertRaises(ValueError):
            verify_images(self.target, 'no')

    def notes(self, report=None, guarded=False):
        args = Namespace(artifacts=self.target, repository='owner/repo', tag='tag')
        plan = {
            'source': {'repository': 'https://github.com/owner/source', 'branch': 'owrt', 'commit': 'a' * 40},
            'wifi': 'no', 'build_time': '2026-12-10', 'ci_commit': 'b' * 40, 'run_id': 1,
            'firmware': [{'original': item['name'], 'name': item['name'], 'size': 1} for item in self.images],
            'assets': [{'original': 'config.txt', 'name': 'config.txt'}],
            'checksum_file': 'SHA256SUMS', 'firmware_layout': report,
            'storage_guard': guarded,
        }
        return render_notes(args, plan)

    def test_release_prominently_marks_large_requirement_and_unverified_hardware(self):
        report = {'compatible_layouts': ['large'], 'kernel_bytes': 8111796,
                  'rootfs_bytes': 217710592, 'image_bytes': 225833226}
        notes = self.notes(report, guarded=True)
        self.assertIn('需要 large 大分区布局', notes)
        self.assertIn('7.74 MiB', notes)
        self.assertIn('207.62 MiB', notes)
        self.assertLess(notes.index('需要 large'), notes.index('源码：'))
        self.assertIn('不代表实机验证', notes)
        self.assertIn('当前正在运行的旧系统', notes)
        self.assertIn('首次安装', notes)

    def test_legacy_release_cannot_claim_runtime_upgrade_support(self):
        report = {'compatible_layouts': ['large'], 'kernel_bytes': 8111796,
                  'rootfs_bytes': 217710592, 'image_bytes': 225833226}
        notes = self.notes(report)
        self.assertIn('没有分区升级保护记录', notes)
        self.assertIn('不能据此确认 large 布局下的系统内升级安全', notes)

    def test_missing_layout_report_is_explicit(self):
        self.assertIn('缺少分区兼容性报告', self.notes())

    def test_collection_keeps_source_records_separate_from_post_build_evidence(self):
        source = self.target / 'source'
        target = source / 'bin/targets/qualcommbe/ipq95xx'
        target.mkdir(parents=True)
        for path in self.target.iterdir():
            if path.is_file():
                shutil.copy2(path, target / path.name)
        for name in ('.config', 'ci-source.json', 'ci-feeds.json', 'ci-packages.json', 'ci-diffconfig.txt'):
            (source / name).write_text('{}\n')
        records = source / 'ci-build'
        records.mkdir()
        for name in ('backend-components', 'package-integration', 'local-packages', 'storage-integration', 'cache',
                     'build-identity', 'device-defaults', 'ttyd-integration'):
            (records / (name + '.json')).write_text('{}\n')
        receipt = {'schema': 1, 'image': self.sysupgrade.name, 'image_sha256': 'a' * 64,
                   'files': {'lib/upgrade/sbe1v1k.sh': 'b' * 64}}
        with patch('collect_artifacts.verify_local_packages'), patch(
                'collect_artifacts.verify_storage', return_value=receipt) as verify, patch(
                'collect_artifacts.find_unsquashfs', return_value=Path('/usr/bin/unsquashfs')) as select:
            for config_only in (True, False):
                args = Namespace(source=source, output=self.target / str(config_only),
                                 wifi='no', config_only=config_only)
                collect(args)
                self.assertTrue((args.output / 'ci-storage-integration.json').is_file())
                for name in ('build-identity', 'device-defaults', 'ttyd-integration'):
                    filename = f'ci-{name}.json'
                    record = args.output / filename
                    self.assertTrue(record.is_file())
                    digest = hashlib.sha256(record.read_bytes()).hexdigest()
                    self.assertIn(f'{digest}  {filename}\n', (args.output / 'SHA256SUMS-CI').read_text())
                if config_only:
                    verify.assert_not_called()
                    select.assert_not_called()
                    self.assertFalse((args.output / 'ci-storage-verification.json').exists())
                    self.assertFalse((args.output / 'ci-firmware-layout.json').exists())
                else:
                    select.assert_called_once_with(source)
                    verify.assert_called_once_with(target, records / 'storage-integration.json',
                                                   Path('/usr/bin/unsquashfs'))
                    self.assertEqual(json.loads((args.output / 'ci-storage-verification.json').read_text()), receipt)
                    self.assertEqual(json.loads((args.output / 'ci-firmware-layout.json').read_text())['compatible_layouts'], ['large'])
                    checksums = (args.output / 'SHA256SUMS-CI').read_text()
                    for name in ('ci-firmware-layout.json', 'ci-storage-verification.json'):
                        digest = hashlib.sha256((args.output / name).read_bytes()).hexdigest()
                        self.assertIn(f'{digest}  {name}\n', checksums)


if __name__ == '__main__':
    unittest.main()
